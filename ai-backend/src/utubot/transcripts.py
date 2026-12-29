from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree

import httpx
import yt_dlp

from .config import Config
from .db import METADATA_ONLY, Database
from .llm import BACKGROUND, INTERACTIVE, parse_retry_after
from .youtube import (
    CLASS_CAPTIONS,
    CLASS_METADATA,
    FETCH_CLASSES,
    REASON_EMPTY,
    REASON_EMPTY_TRACK,
    REASON_FORBIDDEN_MEDIA,
    REASON_INCOMPLETE,
    REASON_NETWORK,
    REASON_OFFLINE,
    YoutubeCooldown,
    YoutubeDelayed,
    YoutubeError,
    YoutubeGate,
    YoutubeOffline,
    YoutubeVideoError,
    classify_failure,
    classify_status,
    each_player,
    ytdlp_runtime_options,
)

log = logging.getLogger("utubot.transcripts")

TIMESTAMP_BLOCK_S = 20
SOURCE_CAPTIONS = "youtube_captions"
SOURCE_ASR = "asr"
STORED = "stored"
NO_CAPTIONS_REPORTED = "no_captions"
ORIGIN_CLIENT = "client"  # captions a client (TV, extension) uploaded instead of a yt-dlp fetch
VIDEO_URL = "https://www.youtube.com/watch?v={}"
HTTP_ERROR_FLOOR = 400
CAPTION_MANUAL = "manual"
CAPTION_AUTO = "auto"
MS_PER_S = 1000.0
ROLLING_MIN_WORDS = 2  # a repeated run this long is a rolling repeat whatever its times
HOLD_FAILED = "failed"
HOLD_DELAYED = "delayed"
TAG_RE = re.compile(r"<[^>]+>")
VTT_TIME_RE = re.compile(
    r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})"
)


@dataclass
class Transcript:
    video_id: str
    text: str
    lang: str | None
    source: str
    meta: dict[str, Any] = field(default_factory=dict)
    engine: str | None = None
    model: str | None = None
    segments: list[tuple[float, float, str]] | None = None
    words: list[tuple[float, str]] | None = None  # YouTube's own word starts, when it gave offsets
    caption_kind: str | None = (
        None  # CAPTION_MANUAL / CAPTION_AUTO; None for a row stored before it was kept
    )
    origin: str | None = None  # ORIGIN_CLIENT when a client uploaded the captions, else None


@dataclass
class FetchResult:
    meta: dict[str, Any]
    text: str | None
    lang: str | None
    answered: tuple[str, ...] | None = None
    segments: list[tuple[float, float, str]] | None = None
    words: list[tuple[float, str]] | None = None
    caption_kind: str | None = None


# A complete yt-dlp answer that lists no caption track says the video has none: the caption class
# has nothing left to refuse, so it counts as answered too (else a probe on such a video would leave
# the class half-open and the next probe would follow at once).
ANSWERED_NO_CAPTIONS = (CLASS_METADATA, CLASS_CAPTIONS)

Fetcher = Callable[[str], Awaitable[FetchResult]]
Extractor = Callable[[str], dict[str, Any]]


class NoCaptions(RuntimeError):
    """YouTube lists no usable captions for this video. An expected outcome, not a failure."""

    expected = True

    def __init__(self, video_id: str):
        super().__init__("no captions")
        self.video_id = video_id


def fmt_ts(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def segments_to_text(segments: list[tuple[float, str]]) -> str:
    lines: list[str] = []
    block_start = -TIMESTAMP_BLOCK_S
    current: list[str] = []
    for start, text in segments:
        text = " ".join(text.split())
        if not text:
            continue
        if start - block_start >= TIMESTAMP_BLOCK_S:
            if current:
                lines.append(" ".join(current))
            block_start = start
            current = [f"[{fmt_ts(start)}]"]
        current.append(text)
    if current:
        lines.append(" ".join(current))
    return "\n".join(lines)


def _load_segments(raw: str | None) -> list[tuple[float, float, str]] | None:
    """The `(start, end, text)` rows stored next to a transcript, else None."""
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [(float(row[0]), float(row[1]), str(row[2])) for row in data if len(row) >= 3] or None


def parse_json3(raw: str) -> list[tuple[float, float, str]]:
    """`(start, end, text)` rows of a timedtext json3 answer.

    An event lasts `dDurationMs`; when it names none, the row ends where the next begins (or has no
    end, which `caption_cues` fills).
    """
    data = json.loads(raw)
    out: list[tuple[float, float, str]] = []
    for event in data.get("events", []):
        segs = event.get("segs")
        if not segs:
            continue
        text = "".join(seg.get("utf8", "") for seg in segs).replace("\n", " ").strip()
        if text:
            start = event.get("tStartMs", 0) / 1000.0
            duration = (event.get("dDurationMs") or 0) / 1000.0
            out.append((start, start + duration if duration > 0 else start, text))
    return out


def parse_json3_words(raw: str) -> list[tuple[float, str]]:
    """`(start, word)` pairs of a json3 answer whose segments carry `tOffsetMs`, else `[]`.

    The start of a word is `tStartMs + tOffsetMs` (a segment without an offset starts with its
    event). A track none of whose segments has an offset (manual tracks) gives nothing. Rolling
    captions repeat the end of the previous event at the start of the next one: a prefix of an event
    that equals the suffix of the one before (two or more words, or one at the same time) is dropped.
    """
    data = json.loads(raw)
    out: list[tuple[float, str]] = []
    offsets = False
    previous: list[tuple[float, str]] = []
    for event in data.get("events", []):
        base = event.get("tStartMs", 0)
        current: list[tuple[float, str]] = []
        for seg in event.get("segs") or []:
            text = (seg.get("utf8") or "").strip()
            offsets = offsets or "tOffsetMs" in seg
            if text:
                current.append(((base + (seg.get("tOffsetMs") or 0)) / MS_PER_S, text))
        skip = _repeated_prefix(previous, current)
        out.extend(pair for pair in current[skip:] if not out or out[-1] != pair)
        if current:
            previous = current
    return out if offsets else []


def _repeated_prefix(previous: list[tuple[float, str]], current: list[tuple[float, str]]) -> int:
    """How many leading words of `current` repeat the tail of `previous`."""
    for k in range(min(len(previous), len(current)), 0, -1):
        same = [a[1] for a in previous[-k:]] == [b[1] for b in current[:k]]
        if same and (k >= ROLLING_MIN_WORDS or previous[-1][0] == current[0][0]):
            return k
    return 0


def track_kind_of(info: dict[str, Any], name: str | None) -> str:
    """Whether the picked track is an authored one (`subtitles`) or YouTube's automatic one."""
    manual = {key.lower() for key in (info.get("subtitles") or {})}
    return CAPTION_MANUAL if name and name.lower() in manual else CAPTION_AUTO


def _load_words(raw: str | None) -> list[tuple[float, str]] | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [(float(row[0]), str(row[1])) for row in data if len(row) >= 2] or None


def parse_vtt(raw: str) -> list[tuple[float, float, str]]:
    out: list[tuple[float, float, str]] = []
    last = ""
    for block in re.split(r"\n\s*\n", raw.replace("\r", "")):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = VTT_TIME_RE.search(line)
            if not m:
                continue
            h, mi, s, ms = (int(m.group(1) or 0), int(m.group(2)), int(m.group(3)), int(m.group(4)))
            start = h * 3600 + mi * 60 + s + ms / 1000
            h2, mi2, s2, ms2 = (
                int(m.group(5) or 0),
                int(m.group(6)),
                int(m.group(7)),
                int(m.group(8)),
            )
            end = h2 * 3600 + mi2 * 60 + s2 + ms2 / 1000
            text = " ".join(TAG_RE.sub("", ln).strip() for ln in lines[i + 1 :]).strip()
            if text and text != last:
                out.append((start, max(end, start), text))
                last = text
            break
    return out


def parse_srv3(raw: str) -> list[tuple[float, float, str]]:
    """`(start, end, text)` rows of a timedtext srv3 answer (`<p t= d=>` paragraphs of `<s>` words)."""
    root = ElementTree.fromstring(raw)
    out: list[tuple[float, float, str]] = []
    for para in root.iter("p"):
        text = " ".join("".join(para.itertext()).split())
        if text:
            start = int(para.get("t") or 0) / MS_PER_S
            out.append((start, start + int(para.get("d") or 0) / MS_PER_S, text))
    return out


def pick_track(info: dict[str, Any], prefer: str) -> tuple[list[dict], str] | None:
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    lang = (info.get("language") or prefer or "en").lower()
    base = lang.split("-")[0]

    def lookup(table: dict, keys: list[str]) -> tuple[list[dict], str] | None:
        for key in keys:
            for name, formats in table.items():
                if name.lower() == key and formats:
                    return formats, name
        return None

    hit = lookup(manual, [lang, base])
    if hit:
        return hit
    hit = lookup(auto, [f"{lang}-orig", f"{base}-orig", lang, base])
    if hit:
        return hit
    for name, formats in manual.items():
        if formats and name != "live_chat":
            return formats, name
    for name, formats in auto.items():
        if formats and name.endswith("-orig"):
            return formats, name
    return None


def pick_format(formats: list[dict]) -> dict | None:
    for ext in ("json3", "vtt", "srv3"):
        for fmt in formats:
            if fmt.get("ext") == ext and fmt.get("url"):
                return fmt
    return None


def info_complete(info: dict[str, Any]) -> bool:
    """A full yt-dlp answer: a throttled or partial one lacks the formats list."""
    return bool(info.get("id")) and bool(info.get("title")) and bool(info.get("formats"))


def degraded_tracks(info: dict[str, Any]) -> bool:
    """Caption languages listed without any format: YouTube answered, but only in part."""
    for table in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        for name, formats in table.items():
            if name != "live_chat" and not formats:
                return True
    return False


META_CHAPTERS_MAX = 40
META_TAGS_MAX = 15
META_CHAPTER_TITLE_MAX_CHARS = 200


def _chapters_of(info: dict[str, Any]) -> list[dict[str, Any]] | None:
    chapters: list[dict[str, Any]] = []
    for chapter in info.get("chapters") or []:
        if not isinstance(chapter, dict):
            continue
        start, title = chapter.get("start_time"), chapter.get("title")
        if isinstance(start, bool) or not isinstance(start, int | float):
            continue
        if isinstance(title, str):
            chapters.append(
                {"start_s": float(start), "title": title[:META_CHAPTER_TITLE_MAX_CHARS]}
            )
        if len(chapters) == META_CHAPTERS_MAX:
            break
    return chapters or None


def extract_meta(info: dict[str, Any]) -> dict[str, Any]:
    return {
        "video_id": info.get("id"),
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "channel_id": info.get("channel_id"),
        "duration_s": info.get("duration"),
        "description": (info.get("description") or "")[:2000],
        "language": info.get("language"),
        "is_live": bool(info.get("is_live")),
        "subscriber_count": info.get("channel_follower_count"),
        "view_count": info.get("view_count"),
        "like_count": info.get("like_count"),
        "upload_date": info.get("upload_date"),
        "channel_verified": info.get("channel_is_verified"),
        "chapters": _chapters_of(info),
        "categories": list(info.get("categories") or [])[:META_TAGS_MAX] or None,
        "tags": list(info.get("tags") or [])[:META_TAGS_MAX] or None,
    }


class YoutubeFetcher:
    """Metadata and caption text through yt-dlp and httpx. Failures are classified, never raw.

    Pacing and the circuit breaker live in `YoutubeGate`, which `TranscriptService` wraps around
    every call.
    """

    def __init__(
        self,
        cfg: Config,
        extract: Extractor | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.cfg = cfg
        self._extract_fn: Extractor | None = extract
        self._transport = transport

    def _each_client(self, video_id: str) -> Iterator[dict[str, Any]]:
        """The raw yt-dlp answers of the caption clients, one request per step.

        `process=False` skips yt-dlp's format selection: a missing download format is never raised
        (this call reads metadata and caption tracks, never a stream), and a video that is
        unavailable, private, members-only or age-gated still raises its own error."""
        base_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "socket_timeout": self.cfg.transcripts.fetch_timeout_s,
            **ytdlp_runtime_options(self.cfg.youtube),
        }
        if self.cfg.transcripts.cookies_file:
            base_opts["cookiefile"] = self.cfg.transcripts.cookies_file

        def run(player: str) -> dict[str, Any]:
            opts = {
                **base_opts,
                "extractor_args": {"youtube": {"player_client": [player]}},
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(VIDEO_URL.format(video_id), download=False, process=False)

        return each_player(
            run, self.cfg.youtube.caption_clients, self.cfg.youtube.forbidden_backoff_s
        )

    def _extract(self, video_id: str) -> dict[str, Any]:
        """The answer of the first caption client."""
        return next(self._each_client(video_id))

    def _answers(self, video_id: str) -> Iterator[dict[str, Any]]:
        if self._extract_fn is None:
            return self._each_client(video_id)
        return self._injected(video_id)

    def _injected(self, video_id: str) -> Iterator[dict[str, Any]]:
        assert self._extract_fn is not None
        yield self._extract_fn(video_id)

    def _next_answer(self, answers: Iterator[dict[str, Any]]) -> dict[str, Any] | None:
        """The next client's answer, classified when it fails; None when the clients are used up."""
        try:
            return next(answers, None)
        except yt_dlp.utils.YoutubeDLError as exc:
            raise classify_failure(
                exc, self.cfg.youtube.network_retry_s, klass=CLASS_METADATA
            ) from None

    async def _download_track(self, url: str) -> str:
        retry_s = self.cfg.youtube.network_retry_s
        try:
            async with httpx.AsyncClient(
                timeout=self.cfg.transcripts.fetch_timeout_s, transport=self._transport
            ) as http:
                resp = await http.get(url, follow_redirects=True)
        except httpx.HTTPError:
            raise YoutubeDelayed(REASON_NETWORK, retry_s) from None
        problem = classify_status(
            resp.status_code,
            retry_s,
            parse_retry_after(resp.headers.get("retry-after")),
            media=True,
            klass=CLASS_CAPTIONS,
        )
        if problem is not None:
            raise problem
        if resp.status_code >= HTTP_ERROR_FLOOR:
            raise YoutubeError(f"caption download http {resp.status_code}")
        if not resp.text.strip():
            raise YoutubeDelayed(REASON_EMPTY, retry_s)
        return resp.text

    async def meta(self, video_id: str) -> FetchResult:
        """The video's metadata alone (one yt-dlp request, no caption download)."""
        if self.cfg.youtube.offline:
            raise YoutubeOffline(CLASS_METADATA)
        answers = self._answers(video_id)
        info = await asyncio.to_thread(self._next_answer, answers)
        if not (info and info.get("id") and info.get("title")):
            raise YoutubeDelayed(REASON_INCOMPLETE, self.cfg.youtube.network_retry_s)
        return FetchResult(extract_meta(info), None, None, answered=(CLASS_METADATA,))

    async def __call__(self, video_id: str) -> FetchResult:
        """Metadata and caption text, asking the caption clients in order until one gives the text.

        A client that lists no track, or whose track downloads empty, is followed by the next one.
        This is one fetch for the gate, whatever the number of clients asked; the clients are
        `forbidden_backoff_s` apart."""
        retry_s = self.cfg.youtube.network_retry_s
        if self.cfg.youtube.offline:
            # The offline dev-proxy mode: never reach YouTube; the fixture fetcher answers instead.
            raise YoutubeOffline(CLASS_METADATA)
        answers = self._answers(video_id)
        outcome = _Outcome()
        while (info := await asyncio.to_thread(self._next_answer, answers)) is not None:
            found = await self._read_answer(info, outcome)
            if found is not None:
                return found
        return outcome.result(retry_s, self.cfg.transcripts.empty_track_retry_s)

    async def _read_answer(self, info: dict[str, Any], outcome: _Outcome) -> FetchResult | None:
        """The result when this client's answer holds the caption text, else None (note it in `outcome`)."""
        if not info_complete(info):
            outcome.incomplete = True
            return None
        meta = extract_meta(info)
        outcome.meta = outcome.meta or meta
        track = pick_track(info, self.cfg.transcripts.default_language)
        if not track:
            outcome.degraded = outcome.degraded or degraded_tracks(info)
            return None
        formats, lang = track
        fmt = pick_format(formats)
        if not fmt:
            outcome.lang = outcome.lang or lang
            return None
        try:
            raw = await self._download_track(fmt["url"])
        except YoutubeDelayed as exc:
            if exc.reason != REASON_EMPTY:
                raise
            outcome.empty_download = True
            return None
        segments = parse_json3(raw) if fmt["ext"] == "json3" else parse_vtt(raw)
        words = parse_json3_words(raw) if fmt["ext"] == "json3" else []
        text = segments_to_text([(start, text) for start, _end, text in segments])
        if not text:
            outcome.empty_track = True
            return None
        return FetchResult(
            meta,
            text,
            lang,
            segments=segments or None,
            words=words or None,
            caption_kind=track_kind_of(info, lang),
        )


@dataclass
class _Outcome:
    """What the caption clients said, when none of them gave the text."""

    meta: dict[str, Any] | None = None
    lang: str | None = None
    incomplete: bool = False
    degraded: bool = False
    empty_download: bool = False
    empty_track: bool = False

    def result(self, retry_s: float, empty_track_retry_s: float) -> FetchResult:
        if self.empty_download:
            raise YoutubeDelayed(REASON_EMPTY, retry_s)
        if self.empty_track:
            raise YoutubeDelayed(REASON_EMPTY_TRACK, empty_track_retry_s)
        if self.meta is None or self.degraded:
            raise YoutubeDelayed(REASON_INCOMPLETE, retry_s)
        return FetchResult(self.meta, None, self.lang, answered=ANSWERED_NO_CAPTIONS)


class _UploadedMeanwhile(Exception):
    """A client uploaded the captions while the fetch waited for its slot: nothing to fetch."""

    def __init__(self, transcript: Transcript):
        super().__init__("captions uploaded by a client")
        self.transcript = transcript


class TranscriptService:
    """Transcript cache in front of YouTube: one fetch per video per TTL, always through the gate."""

    def __init__(
        self,
        cfg: Config,
        db: Database,
        fetcher: Fetcher | None = None,
        gate: YoutubeGate | None = None,
    ):
        self.cfg = cfg
        self.db = db
        self.gate = gate or YoutubeGate(cfg.youtube, db)
        self.fetcher: Fetcher = fetcher or YoutubeFetcher(cfg)
        self.meta_fetcher: Fetcher | None = getattr(self.fetcher, "meta", None)
        self._meta_tried: dict[str, float] = {}
        self._length_tasks: dict[str, asyncio.Task[None]] = {}
        self._inflight: dict[str, asyncio.Task[Transcript]] = {}
        self._client_arrivals: dict[str, asyncio.Event] = {}
        self._probe: asyncio.Task[None] | None = None

    def cached_meta(self, video_id: str) -> dict[str, Any] | None:
        return self.db.get_json("video_meta", "video_id=?", [video_id])

    def store_meta(self, video_id: str, meta: dict[str, Any]) -> None:
        clean = {k: v for k, v in meta.items() if v is not None and k != "is_subscribed"}
        existing = self.cached_meta(video_id) or {}
        existing.pop("is_subscribed", None)
        self.db.execute(
            "INSERT OR REPLACE INTO video_meta(video_id,json,fetched_at) VALUES(?,?,?)",
            [video_id, json.dumps({**existing, **clean}), time.time()],
        )

    def cached(self, video_id: str) -> Transcript | None:
        row = self.db.one("SELECT * FROM transcripts WHERE video_id=?", [video_id])
        if not row or not row["text"] or row["source"] == METADATA_ONLY:
            return None
        expired = time.time() - row["fetched_at"] > self.cfg.transcripts.cache_ttl_s
        # Speech-to-text costs real effort and captions the TV sent cannot be refetched when YouTube
        # refuses the server, so neither expires; only captions the server fetched itself do.
        if expired and row["source"] != SOURCE_ASR and row["origin"] != ORIGIN_CLIENT:
            return None
        return Transcript(
            video_id,
            row["text"],
            row["lang"],
            row["source"],
            self.cached_meta(video_id) or {},
            row["engine"],
            row["model"],
            segments=_load_segments(row["segments"]),
            words=_load_words(row["words"]),
            caption_kind=row["caption_kind"],
            origin=row["origin"],
        )

    def no_captions(self, video_id: str) -> bool:
        """True while a recent check found no captions. Expires; never permanent."""
        row = self.db.one("SELECT checked_at FROM no_captions WHERE video_id=?", [video_id])
        return (
            bool(row) and time.time() - row["checked_at"] <= self.cfg.transcripts.no_captions_ttl_s
        )

    def hold(self, video_id: str) -> dict[str, Any] | None:
        """A remembered per-video outcome that must not be re-fetched yet, else None."""
        row = self.db.one(
            "SELECT kind, reason, until FROM video_holds WHERE video_id=?", [video_id]
        )
        if row is None or row["until"] <= time.time():
            return None
        return dict(row)

    def _record_hold(self, video_id: str, kind: str, reason: str, seconds: float) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO video_holds(video_id,kind,reason,until) VALUES(?,?,?,?)",
            [video_id, kind, reason, time.time() + seconds],
        )

    def record_failure(self, video_id: str, reason: str) -> None:
        """Remember that this video cannot be read (private, members-only, too long, ...).

        An offline miss is not remembered: a missing fixture cassette says nothing about the
        video, so the next attempt — with a cassette recorded, or offline mode off — starts clean.
        """
        if reason == REASON_OFFLINE:
            return
        self._record_hold(video_id, HOLD_FAILED, reason, self.cfg.transcripts.video_failure_ttl_s)

    def clear_failures(self, video_id: str) -> int:
        """Forget what was remembered about a failed or empty fetch of this video (Retry).

        Removes the failure/delay hold and the "no captions" memory; stored transcripts stay.
        Returns how many memories were dropped.
        """
        dropped = self.db.execute_rc("DELETE FROM video_holds WHERE video_id=?", [video_id])
        dropped += self.db.execute_rc("DELETE FROM no_captions WHERE video_id=?", [video_id])
        return dropped

    def forbidden_refusal(self, video_id: str) -> bool:
        """True while this video's download was refused (HTTP 403), remembered as a failure.

        A refused download is not a block: the audio can still stand in, and a cut can wait for the
        TV's own captions instead of failing. Expires with the hold (`video_failure_ttl_s`)."""
        held = self.hold(video_id)
        return (
            held is not None
            and held["kind"] == HOLD_FAILED
            and held["reason"] == REASON_FORBIDDEN_MEDIA
        )

    @staticmethod
    def _audio_can_help(held: dict[str, Any]) -> bool:
        return held["kind"] == HOLD_FAILED and YoutubeVideoError(held["reason"]).can_transcribe

    @staticmethod
    def _hold_error(held: dict[str, Any]) -> YoutubeError:
        if held["kind"] == HOLD_FAILED:
            return YoutubeVideoError(held["reason"])
        return YoutubeDelayed(held["reason"], max(0.0, held["until"] - time.time()))

    def store_asr(
        self,
        video_id: str,
        text: str,
        lang: str | None,
        *,
        engine: str | None = None,
        model: str | None = None,
        segments: list[tuple[float, float, str]] | None = None,
        job_id: str | None = None,
        replace: bool = False,
    ) -> bool:
        """Keep an ASR transcript unless the video has fresh stored YouTube captions.

        A transcript stored first stays: ASR does not replace usable captions, and captions fetched
        later do not replace ASR (`_fetch`). Captions older than `cache_ttl_s` are no longer used
        (`cached`), so the ASR transcript replaces them. A `replace` transcript was asked for
        explicitly and overwrites anything stored. Returns False when nothing was stored.
        `segments` are `(start_s, end_s, text)` rows kept next to the text with the engine and
        model that produced them; `job_id` is the job that made it (for its delivery log).
        """
        now = time.time()
        params = [
            video_id,
            lang,
            SOURCE_ASR,
            text,
            now,
            engine,
            model,
            json.dumps(segments) if segments else None,
            job_id,
        ]
        where = ""
        if not replace:
            where = " WHERE transcripts.source != ? OR transcripts.fetched_at < ?"
            params += [SOURCE_CAPTIONS, now - self.cfg.transcripts.cache_ttl_s]
        stored = self.db.execute_rc(
            "INSERT INTO transcripts(video_id,lang,source,text,fetched_at,engine,model,segments,job_id)"
            " VALUES(?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(video_id) DO UPDATE SET lang=excluded.lang, source=excluded.source,"
            " text=excluded.text, fetched_at=excluded.fetched_at, engine=excluded.engine,"
            " model=excluded.model, segments=excluded.segments, job_id=excluded.job_id,"
            " words=NULL, caption_kind=NULL, origin=NULL" + where,
            params,
        )
        if stored:
            self.db.execute("DELETE FROM no_captions WHERE video_id=?", [video_id])
            self.db.execute("DELETE FROM video_holds WHERE video_id=?", [video_id])
        return bool(stored)

    def client_no_captions(self, video_id: str) -> str:
        """A client reports that the video has no caption track. Marks it `no_captions` (expires like a
        fetch's answer) unless captions are already kept for it; returns `no_captions` or `kept_existing`.

        The arrival event of the video is set afterwards, so everyone waiting for the client's upload
        (`wait_for_client_captions`) goes on at once to its next source instead of sitting out the wait.
        """
        if self.cached(video_id) is not None:
            return "kept_existing"
        self.db.execute(
            "INSERT OR REPLACE INTO no_captions(video_id,checked_at) VALUES(?,?)",
            [video_id, time.time()],
        )
        arrival = self._client_arrivals.pop(video_id, None)
        if arrival is not None:
            arrival.set()
        return NO_CAPTIONS_REPORTED

    def store_client_captions(
        self,
        video_id: str,
        text: str,
        lang: str | None,
        caption_kind: str,
        *,
        segments: list[tuple[float, float, str]] | None = None,
        words: list[tuple[float, str]] | None = None,
    ) -> str:
        """Keep captions a client uploaded, like a fetch would, marked `origin = client`.

        Returns why nothing was stored (`kept_asr`, `kept_manual`, `kept_existing`) or `stored`.
        Fresh stored captions stay when they are manual (an automatic upload never replaces them) or
        when the upload brings nothing better (same kind); a speech-recognition transcript stays too.
        A stored copy of an old row without a kind is replaced. Real captions clear the "no captions"
        and failure memories of the video.
        """
        kept = self.cached(video_id)
        if kept is not None:
            if kept.source == SOURCE_ASR:
                return "kept_asr"
            if kept.caption_kind == CAPTION_MANUAL and caption_kind == CAPTION_AUTO:
                return "kept_manual"
            if kept.caption_kind is not None and not (
                kept.caption_kind == CAPTION_AUTO and caption_kind == CAPTION_MANUAL
            ):
                return "kept_existing"
        self.db.execute(
            "INSERT INTO transcripts(video_id,lang,source,text,fetched_at,segments,words,caption_kind,origin)"
            " VALUES(?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(video_id) DO UPDATE SET lang=excluded.lang, source=excluded.source,"
            " text=excluded.text, fetched_at=excluded.fetched_at, engine=NULL, model=NULL,"
            " segments=excluded.segments, words=excluded.words, caption_kind=excluded.caption_kind,"
            " origin=excluded.origin, job_id=NULL",
            [
                video_id,
                lang,
                SOURCE_CAPTIONS,
                text,
                time.time(),
                json.dumps(segments) if segments else None,
                json.dumps(words) if words else None,
                caption_kind,
                ORIGIN_CLIENT,
            ],
        )
        self.db.execute("DELETE FROM no_captions WHERE video_id=?", [video_id])
        self.db.execute("DELETE FROM video_holds WHERE video_id=?", [video_id])
        arrival = self._client_arrivals.pop(video_id, None)
        if arrival is not None:
            arrival.set()
        return STORED

    async def wait_for_client_captions(self, video_id: str, seconds: float) -> bool:
        """Wait up to `seconds` for a client (the TV) to upload this video's captions; True when timed lines came.

        Uses the same arrival event as a running fetch, so an upload ends the wait at once and YouTube is
        not asked meanwhile.
        """
        arrival = self._client_arrivals.setdefault(video_id, asyncio.Event())
        try:
            await asyncio.wait_for(arrival.wait(), seconds)
        except TimeoutError:
            return False
        found = self.cached(video_id)
        return bool(found and found.segments)

    async def get(
        self,
        video_id: str,
        priority: int = INTERACTIVE,
        recheck: bool = False,
        want_words: bool = False,
    ) -> Transcript:
        """The transcript, fetched at most once per TTL.

        `want_words`: a captions row stored before the caption kind and word offsets were kept
        (`caption_kind IS NULL`) counts as a miss and is fetched once more through the gate; when
        YouTube does not answer (delayed, cooling down) that old row is returned as it is.

        Raises `NoCaptions` (cached for `no_captions_ttl_s`), `YoutubeVideoError` (this video cannot
        be read) or `YoutubeDelayed` (transient). Background callers wait while the breaker is open;
        interactive ones get `YoutubeCooldown`. `recheck` ignores the "no captions" memory, for a
        caller about to spend real effort on a video it believes has none.
        """
        hit = self.cached(video_id)
        if hit and not (want_words and self._lacks_kind(hit)):
            return hit
        if hit is None:
            return await self._get_fetched(video_id, priority, recheck)
        # a stored row without words is good enough: the refetch is only tried while YouTube is
        # healthy, and any failure of it leaves the row as it is (never the audio-only path)
        if not self.gate.healthy(*FETCH_CLASSES):
            return hit
        try:
            return await self._get_fetched(video_id, priority, recheck)
        except (YoutubeError, NoCaptions):
            return hit

    @staticmethod
    def _lacks_kind(found: Transcript) -> bool:
        return found.source == SOURCE_CAPTIONS and found.caption_kind is None

    async def _get_fetched(self, video_id: str, priority: int, recheck: bool) -> Transcript:
        held = self.hold(video_id)
        if held and not (recheck and self._audio_can_help(held)):
            raise self._hold_error(held)
        if not recheck and self.no_captions(video_id):
            raise NoCaptions(video_id)
        task = self._inflight.get(video_id)
        if task is None:
            task = asyncio.create_task(self._fetch(video_id, priority))
            self._inflight[video_id] = task
            task.add_done_callback(lambda _t: self._inflight.pop(video_id, None))
            task.add_done_callback(lambda _t: self._client_arrivals.pop(video_id, None))
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
        elif priority == INTERACTIVE:
            if not self.gate.interactive_ok(*FETCH_CLASSES):
                raise YoutubeCooldown(
                    self.gate.cooldown_remaining(*FETCH_CLASSES)
                    or self.cfg.youtube.captions_probe_retry_s,
                    CLASS_CAPTIONS,
                )
            self.gate.promote(video_id)
        return await self._await_fetch(video_id, task)

    async def _await_fetch(self, video_id: str, task: asyncio.Task[Transcript]) -> Transcript:
        """The running fetch's answer, or at once the captions a client uploads while it waits.

        A fetch may sit in the gate (pacing, a cooling breaker) for a long time; an upload ends the
        wait without touching YouTube, and the fetch itself then stands down (`_fetch_unless_uploaded`).
        """
        arrival = self._client_arrivals.setdefault(video_id, asyncio.Event())
        waiting = asyncio.ensure_future(arrival.wait())
        fetched = asyncio.ensure_future(asyncio.shield(task))
        try:
            await asyncio.wait({waiting, fetched}, return_when=asyncio.FIRST_COMPLETED)
            if not fetched.done():
                uploaded = self.cached(video_id)
                if uploaded is not None:
                    return uploaded
            return await fetched
        finally:
            waiting.cancel()
            fetched.cancel()

    async def _fetch_unless_uploaded(self, video_id: str) -> FetchResult:
        kept = self.cached(video_id)
        if kept is not None and kept.origin == ORIGIN_CLIENT:
            raise _UploadedMeanwhile(kept)
        return await self.fetcher(video_id)

    async def ensure_length(
        self, video_id: str, priority: int = INTERACTIVE, wait_s: float | None = None
    ) -> None:
        """Learn a video's length (and whether it is live) when nothing knows it yet.

        One paced request of the `metadata` class, only while that class is healthy; the answer is
        stored with the video's metadata. A video with a known length, a live one, or one tried within
        `transcripts.meta_retry_s` is left alone. Never raises: the caller carries on with what it has.

        The request runs as its own task, one per video: the caller waits for it at most `wait_s`
        seconds (None waits for it), and a task still running then finishes on its own and stores the
        length for the next call. A caller that gives up never cancels it.
        """
        task = self._length_tasks.get(video_id)
        if task is None:
            if not self._wants_length(video_id):
                return
            task = asyncio.create_task(self._learn_length(video_id, priority))
            self._length_tasks[video_id] = task
            task.add_done_callback(lambda _t: self._length_tasks.pop(video_id, None))
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
        elif priority == INTERACTIVE:
            self.gate.promote(video_id)
        await asyncio.wait({task}, timeout=wait_s)

    def _wants_length(self, video_id: str) -> bool:
        meta = self.cached_meta(video_id) or {}
        if meta.get("duration_s") or meta.get("is_live") or self.meta_fetcher is None:
            return False
        if (
            time.time() - self._meta_tried.get(video_id, -math.inf)
            < self.cfg.transcripts.meta_retry_s
        ):
            return False
        return self.gate.healthy(CLASS_METADATA) and not self.hold(video_id)

    async def _learn_length(self, video_id: str, priority: int) -> None:
        now = time.time()
        self._meta_tried = {
            vid: at
            for vid, at in self._meta_tried.items()
            if now - at < self.cfg.transcripts.meta_retry_s
        }
        self._meta_tried[video_id] = now
        fetch = self.meta_fetcher
        if fetch is None:
            return
        try:
            result = await self.gate.run(
                lambda: fetch(video_id), priority, key=video_id, classes=(CLASS_METADATA,)
            )
            self.store_meta(video_id, result.meta)
        except YoutubeVideoError as exc:
            self.record_failure(video_id, exc.reason)
        except YoutubeError as exc:
            log.info("metadata fetch ended: %s", type(exc).__name__)
        except Exception:
            # Anything else (a yt-dlp bug, a parse error) must not fail the caller's request; the
            # `_meta_tried` stamp stops a retry loop.
            log.warning("metadata fetch failed", exc_info=True)

    def probe_captions(self, video_id: str) -> bool:
        """After a caption cooldown, send the one background request that decides the next step.

        Interactive requests never probe a class that just came out of a cooldown (the gate refuses
        them), so the first caller that finds it half-open asks for this video's captions in the
        background. The answer closes the class or opens it again; either way the caller carries on
        with the audio. Returns True when a probe was started.
        """
        if not self.gate.probe_pending() or (self._probe is not None and not self._probe.done()):
            return False
        if self.cached(video_id) or self.hold(video_id) or self.no_captions(video_id):
            return False
        try:
            self._probe = asyncio.get_running_loop().create_task(self._probe_run(video_id))
        except RuntimeError:
            return False
        return True

    async def _probe_run(self, video_id: str) -> None:
        try:
            await self.get(video_id, BACKGROUND)
        except Exception as exc:
            log.info("caption probe ended: %s", type(exc).__name__)

    async def _fetch(self, video_id: str, priority: int) -> Transcript:
        try:
            result = await self.gate.run(
                lambda: self._fetch_unless_uploaded(video_id),
                priority,
                key=video_id,
                classes=FETCH_CLASSES,
            )
        except _UploadedMeanwhile as uploaded:
            return uploaded.transcript
        except YoutubeVideoError as exc:
            self.record_failure(video_id, exc.reason)
            raise
        except YoutubeDelayed as exc:
            if exc.reason == REASON_EMPTY_TRACK:
                self._record_hold(video_id, HOLD_DELAYED, exc.reason, exc.retry_after_s)
            raise
        self.store_meta(video_id, result.meta)
        if not result.text:
            self.db.execute(
                "INSERT OR REPLACE INTO no_captions(video_id,checked_at) VALUES(?,?)",
                [video_id, time.time()],
            )
            self.db.execute(
                "DELETE FROM transcripts WHERE video_id=? AND source=?", [video_id, SOURCE_CAPTIONS]
            )
            raise NoCaptions(video_id)
        stored = self.db.execute_rc(
            "INSERT INTO transcripts(video_id,lang,source,text,fetched_at,segments,words,caption_kind)"
            " VALUES(?,?,?,?,?,?,?,?)"
            " ON CONFLICT(video_id) DO UPDATE SET lang=excluded.lang, source=excluded.source,"
            " text=excluded.text, fetched_at=excluded.fetched_at, engine=NULL, model=NULL,"
            " segments=excluded.segments, words=excluded.words, caption_kind=excluded.caption_kind,"
            " origin=NULL, job_id=NULL WHERE transcripts.source != ?",
            [
                video_id,
                result.lang,
                SOURCE_CAPTIONS,
                result.text,
                time.time(),
                json.dumps(result.segments) if result.segments else None,
                json.dumps(result.words) if result.words else None,
                result.caption_kind,
                SOURCE_ASR,
            ],
        )
        self.db.execute("DELETE FROM no_captions WHERE video_id=?", [video_id])
        if not stored:
            kept = self.cached(video_id)
            if kept is not None:
                return kept
        return Transcript(
            video_id,
            result.text,
            result.lang,
            SOURCE_CAPTIONS,
            self.cached_meta(video_id) or {},
            segments=result.segments,
            words=result.words,
            caption_kind=result.caption_kind,
        )
