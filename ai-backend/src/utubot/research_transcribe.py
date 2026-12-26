"""The research agent's `transcribe(start, end)`: speech to text of one slice of the title that is playing.

A film is read through `FilmSeekProxy` (the same loopback range proxy as the frame grabs and the subtitle sync): ffprobe
reads the container header to find the viewer's audio track, then `extract_window` cuts only the byte ranges of the slice
into a 16 kHz mono WAV. A YouTube video gives its audio stream address (through `YoutubeGate`, the media class) and ffmpeg
seeks that address to the slice. Either WAV goes to the speech-to-text backend of `captions/asr.py`; the timed lines come
back in the title's own time (absolute seconds).

A slice is at most `[research] transcribe_slice_s` long, a question may transcribe `transcribe_total_s` in all, and
`no_future` (the default) never reads past the playback position. Failures are fixed phrases; no address leaves this module.
"""

from __future__ import annotations

import asyncio
import functools
import json
import math
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .captions.asr import ASRBackend, ASRError, normalize_language
from .captions.types import Segment
from .config import Config
from .llm import BACKGROUND, INTERACTIVE
from .screens import (
    FILM_FORMATS,
    FILM_PROTOCOLS,
    PLAYLIST_SUFFIXES,
    REMOTE_PROTOCOLS,
    FilmSeekProxy,
    StreamSource,
    _header_block,
    youtube_stream,
)
from .subsync_audio import AudioWindowError, AudioWindowTruncated, Window, extract_window
from .urlguard import Resolver, system_resolver
from .videoref import VIDEO_ID_RE
from .watch import ffmpeg
from .youtube import CLASS_MEDIA, YoutubeError, YoutubeGate, media_clients

SAMPLE_RATE = 16000
FFMPEG_THREADS = 1
YOUTUBE_AUDIO_FORMAT = "bestaudio/best"
ISO3 = {
    "en": ("eng",),
    "tr": ("tur",),
    "de": ("deu", "ger"),
    "fr": ("fra", "fre"),
    "es": ("spa",),
    "it": ("ita",),
    "pt": ("por",),
    "nl": ("nld", "dut"),
}
PLAYING_SCREENS = ("player", "film")
NOTHING_PLAYING = "nothing is playing"
BAD_RANGE = "the range is empty or not a number"
RANGE_NOT_PLAYED = "the range is after the playback position"
BUDGET_SPENT = "the transcription budget for this question is spent"
PLAYLIST_REFUSED = "this stream is a playlist and cannot be sliced"
TRACKS_UNREADABLE = "the film's audio tracks could not be read"
NO_AUDIO = "the title has no audio track"
SLICE_FAILED = "the audio slice could not be read"
YOUTUBE_DOWN = "YouTube could not be reached just now"
ASR_FAILED = "speech to text failed for this slice"
ASR_TIMEOUT = "speech to text took too long for this slice"


class SliceUnavailable(RuntimeError):
    """A slice could not be transcribed; the message is a fixed phrase, never an address."""


@dataclass(frozen=True)
class AudioTrack:
    index: int
    channels: int
    language: str | None


@dataclass(frozen=True)
class Cut:
    """A slice on disk: the track's language (None when untagged) and the seconds that arrived when the window came
    back short (None when it is whole)."""

    language: str | None
    seconds: float | None = None


class TranscribeBudget:
    """The seconds one question may transcribe in all; `take` grants what is left."""

    def __init__(self, total_s: float):
        self.remaining = max(float(total_s), 0.0)

    def take(self, seconds: float) -> float:
        granted = min(max(seconds, 0.0), self.remaining)
        self.remaining -= granted
        return granted

    def refund(self, seconds: float) -> None:
        self.remaining += max(seconds, 0.0)


@dataclass
class TranscribeDeps:
    """What the tool reaches: the configuration, the speech-to-text chain and, for YouTube, the gate that paces it.

    `youtube_source` (tests and offline runs) replaces the yt-dlp lookup of the audio stream address."""

    cfg: Config
    asr: ASRBackend
    gate: YoutubeGate | None = None
    resolver: Resolver = system_resolver
    youtube_source: Callable[[str], Awaitable[StreamSource]] | None = None


def _iso3_forms(language: str) -> set[str]:
    return {language, *ISO3.get(language, ())}


def _alpha2(language: str | None) -> str | None:
    """The two-letter code of a container's three-letter language tag (`eng` -> `en`); unknown tags pass through."""
    if not language:
        return None
    for code, forms in ISO3.items():
        if language in forms:
            return code
    return language


def pick_track(tracks: list[AudioTrack], language: str | None) -> AudioTrack:
    """The first track whose language tag is `language`, else the first track (the container's default)."""
    if language:
        wanted = _iso3_forms(language)
        for track in tracks:
            if track.language and track.language.lower() in wanted:
                return track
    return tracks[0]


def _parse_tracks(doc: str) -> list[AudioTrack]:
    try:
        streams = json.loads(doc).get("streams") or []
        if not isinstance(streams, list):
            raise TypeError("streams is not a list")
        tracks = []
        for position, stream in enumerate(streams):
            tags = stream.get("tags") or {}
            language = tags.get("language") if isinstance(tags, dict) else None
            tracks.append(
                AudioTrack(
                    index=position,
                    channels=int(stream.get("channels") or 0),
                    language=language.lower() if isinstance(language, str) else None,
                )
            )
    except (ValueError, AttributeError, TypeError):
        raise SliceUnavailable(TRACKS_UNREADABLE) from None
    return tracks


async def probe_film_tracks(url: str, timeout_s: float) -> list[AudioTrack]:
    """The audio tracks of a film through its proxy address: ffprobe reads only the container header."""
    args = [
        "ffprobe",
        "-v",
        "error",
        "-protocol_whitelist",
        FILM_PROTOCOLS,
        "-format_whitelist",
        FILM_FORMATS,
        "-select_streams",
        "a",
        "-show_entries",
        "stream=channels:stream_tags=language",
        "-of",
        "json",
        url,
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout_s)
    except (OSError, TimeoutError):
        raise SliceUnavailable(TRACKS_UNREADABLE) from None
    if proc.returncode != 0:
        raise SliceUnavailable(TRACKS_UNREADABLE)
    tracks = _parse_tracks(out.decode("utf-8", errors="replace"))
    if not tracks:
        raise SliceUnavailable(NO_AUDIO)
    return tracks


def _cut_remote_args(source: StreamSource, start: float, length: float, target: Path) -> list[str]:
    headers = _header_block(source.headers)
    return [
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-ss",
        f"{start:.3f}",
        "-protocol_whitelist",
        REMOTE_PROTOCOLS,
        *(["-headers", headers] if headers else []),
        "-i",
        source.url,
        "-t",
        f"{length:.3f}",
        "-vn",
        "-sn",
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        "-y",
        str(target),
    ]


def _cut_remote(source: StreamSource, start: float, length: float, target: Path, timeout_s: float):
    try:
        ffmpeg.run(
            _cut_remote_args(source, start, length, target),
            threads=FFMPEG_THREADS,
            timeout_s=timeout_s,
        )
    except (ffmpeg.FfmpegError, OSError):
        raise SliceUnavailable(SLICE_FAILED) from None
    if not target.is_file() or target.stat().st_size == 0:
        raise SliceUnavailable(SLICE_FAILED)


async def _youtube_source(deps: TranscribeDeps, video_id: Any) -> StreamSource:
    if not isinstance(video_id, str) or not VIDEO_ID_RE.match(video_id):
        raise SliceUnavailable(NOTHING_PLAYING)
    if deps.youtube_source is not None:
        return await deps.youtube_source(video_id)
    if deps.gate is None:
        raise SliceUnavailable(YOUTUBE_DOWN)

    async def resolve() -> StreamSource:
        return await asyncio.to_thread(youtube_stream, deps.cfg, video_id, YOUTUBE_AUDIO_FORMAT)

    try:
        return await deps.gate.run(
            resolve,
            BACKGROUND,
            key=video_id,
            classes=(CLASS_MEDIA,),
            players=media_clients(deps.cfg.youtube.player_clients),
            forbidden_backoff_s=deps.cfg.youtube.forbidden_backoff_s,
        )
    except YoutubeError:
        raise SliceUnavailable(YOUTUBE_DOWN) from None


async def _cut_film(
    deps: TranscribeDeps, url: str, start: float, length: float, language: str | None, target: Path
) -> Cut:
    """The film's slice to `target`, from the viewer's track. A window the byte cap cut short keeps what arrived."""
    cfg = deps.cfg.research
    watched = deps.cfg.cuts.watched
    async with FilmSeekProxy(
        url, watched, deps.resolver, max_bytes=cfg.transcribe_probe_bytes
    ) as probe:
        track = pick_track(
            await probe_film_tracks(probe.url, cfg.transcribe_probe_timeout_s), language
        )
    window = Window(percent=0, start_s=start, length_s=length)
    async with FilmSeekProxy(
        url, watched, deps.resolver, max_bytes=cfg.transcribe_max_bytes
    ) as proxy:
        try:
            await asyncio.to_thread(
                extract_window,
                proxy.url,
                window,
                channels=1,
                target=target,
                audio_index=track.index,
                timeout_s=cfg.transcribe_timeout_s,
                proxy=proxy,
            )
        except AudioWindowTruncated as exc:
            if exc.seconds <= 0:
                raise SliceUnavailable(SLICE_FAILED) from None
            return Cut(_alpha2(track.language), exc.seconds)
        except AudioWindowError:
            raise SliceUnavailable(SLICE_FAILED) from None
    return Cut(_alpha2(track.language))


def _range(
    state: dict[str, Any], start_s: Any, end_s: Any, no_future: bool
) -> tuple[float, float, str | None]:
    """The slice to read, clamped to the playback position (`no_future`) and the title's length; with the note of a clamp."""
    start, end = _number(start_s), _number(end_s)
    if start is None or end is None or end <= start:
        raise SliceUnavailable(BAD_RANGE)
    start = max(start, 0.0)
    note = None
    if no_future:
        position = _number(state.get("position_s")) or 0.0
        if start >= position:
            raise SliceUnavailable(RANGE_NOT_PLAYED)
        if end > position:
            end, note = position, "no_future"
    duration = _number(state.get("duration_s"))
    if duration is not None and duration > 0 and end > duration:
        end, note = duration, note or "end_of_title"
    if end <= start:
        raise SliceUnavailable(BAD_RANGE)
    return start, end, note


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def _film_url(state: dict[str, Any]) -> str | None:
    film = state.get("film")
    if not isinstance(film, dict):
        return None
    url = film.get("stream_url")
    return url if isinstance(url, str) and url else None


def _speech_language(language: Any, default: str | None) -> str | None:
    wanted = language if isinstance(language, str) and language else default
    return normalize_language(wanted)


async def transcribe(
    deps: TranscribeDeps,
    state: dict[str, Any],
    start_s: Any,
    end_s: Any,
    *,
    budget: TranscribeBudget,
    no_future: bool = True,
    language: str | None = None,
) -> dict[str, Any]:
    """Timed speech of `[start_s, end_s]` of the title playing in `state`, in the title's own seconds.

    `budget` is the question's own transcription budget (one `TranscribeBudget` per question). The source is resolved
    and checked before any of it is taken; a refused source gives its seconds back.

    Returns `{"ok": True, "start_s", "end_s", "lines": [{"start", "end", "text"}], "language", "clamped"}` or
    `{"ok": False, "error": <fixed phrase>}`. Never raises for a slice that cannot be read.
    """
    cfg = deps.cfg.research
    taken = 0.0
    try:
        if not isinstance(state, dict) or state.get("screen") not in PLAYING_SCREENS:
            raise SliceUnavailable(NOTHING_PLAYING)
        start, end, clamped = _range(state, start_s, end_s, no_future)
        if end - start > cfg.transcribe_slice_s:
            end, clamped = start + cfg.transcribe_slice_s, clamped or "slice"
        language = _speech_language(language, cfg.answer_default_lang)
        url = _film_url(state) if state.get("screen") == "film" else None
        source: StreamSource | None = None
        if url is not None:
            if urlsplit(url).path.lower().endswith(PLAYLIST_SUFFIXES):
                raise SliceUnavailable(PLAYLIST_REFUSED)
        elif isinstance(state.get("video_id"), str):
            source = await _youtube_source(deps, state["video_id"])
        else:
            raise SliceUnavailable(NOTHING_PLAYING)
        wanted = end - start
        taken = budget.take(wanted)
        if taken <= 0:
            raise SliceUnavailable(BUDGET_SPENT)
        if taken < wanted:
            end, clamped = start + taken, clamped or "budget"
        if url is not None:
            cut = functools.partial(_cut_film, deps, url, start, taken, language)
        else:
            cut = functools.partial(_cut_youtube, source, start, taken, cfg)
        return await _speech(deps, cut, start, end, language, clamped)
    except SliceUnavailable as exc:
        budget.refund(taken)
        return {"ok": False, "error": str(exc)}
    except Exception:
        budget.refund(taken)
        return {"ok": False, "error": SLICE_FAILED}


async def _cut_youtube(source: StreamSource, start: float, length: float, cfg, target: Path) -> Cut:
    await asyncio.to_thread(_cut_remote, source, start, length, target, cfg.transcribe_timeout_s)
    return Cut(None)


async def _speech(
    deps: TranscribeDeps,
    cut: Callable[[Path], Awaitable[Cut]],
    start: float,
    end: float,
    language: str | None,
    clamped: str | None,
) -> dict[str, Any]:
    timeout_s = deps.cfg.research.transcribe_timeout_s
    with tempfile.TemporaryDirectory(prefix="research-transcribe-") as scratch:
        wav = Path(scratch) / "slice.wav"
        try:
            async with asyncio.timeout(timeout_s):
                slice_cut = await cut(wav)
                if slice_cut.seconds is not None:
                    end = min(end, start + slice_cut.seconds)
                    clamped = "short"
                result = await deps.asr.transcribe(
                    wav,
                    slice_cut.language or language,
                    _ignore_progress,
                    priority=INTERACTIVE,
                    want_words=False,
                    expected_language=language,
                )
        except TimeoutError:
            return {"ok": False, "error": ASR_TIMEOUT}
        except (ASRError, OSError):
            return {"ok": False, "error": ASR_FAILED}
    return {
        "ok": True,
        "start_s": round(start, 3),
        "end_s": round(end, 3),
        "lines": _lines(result.segments, start, end),
        "language": result.language or slice_cut.language or language,
        "clamped": clamped,
    }


def _ignore_progress(_fraction: float) -> None:
    return None


def _lines(segments: list[Segment], start: float, end: float) -> list[dict[str, Any]]:
    out = []
    for seg in segments:
        text = (seg.text or "").strip()
        if not text:
            continue
        line_start = min(max(start + seg.start, start), end)
        line_end = min(max(start + seg.end, line_start), end)
        out.append({"start": round(line_start, 2), "end": round(line_end, 2), "text": text})
    return out
