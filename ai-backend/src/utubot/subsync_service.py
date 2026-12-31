"""The subtitle sync job: listen to the film through the guarded proxy, store what was said, and answer
every failure with one line (checkpoint a2 of the `subsync-autosync` plan).

One job listens to a few sampled windows of a film through a single `FilmSeekProxy` (the byte cap is
the hard limit on what the film costs), transcribes each window with the caption chain's speech to
text, matches the words against the cues of one subtitle file (`subsync.text_anchors`) and fits a
line (`subsync_fit.fit`). What was heard is kept as evidence per release (`film_audio_evidence`) and
the verdict per subtitle file (`film_subtitle_sync`); both tables are shared by all users, being
facts about two files.

`start` runs at most one job server-wide (`[films] sync.max_jobs`): a second film is answered
`busy`, the same release joins the running job, and the whole job is under `job_timeout_s`.
`status` answers the same body from the running job, the stored result or the stored evidence; jobs
live in memory, so after a restart `status` answers `none` unless the result is stored.

`fit_all` scores every subtitle of the picker's list against the evidence already stored for the
release, without listening to the film at all (no proxy, no window, no speech to text): the words
that were heard are matched against each subtitle's cues and fitted, and every verdict is stored as
the sync of that file would have stored it. `{"evidence": false, "subtitles": []}` when nothing was
heard of the release yet, else `{"evidence": true, "best": <id|null>, "subtitles": [...]}`, `best`
being the confident verdict with the most anchors.

The body of every answer, from `start` and `status` alike:

    {"state": "none"|"running"|"done"|"failed",
     "reason": <str|null>, "message": <str>,
     "verdict": <str|null>, "offset_ms": <int|null>, "scale": <float|null>,
     "confidence": <str|null>}

The failure reasons (plan section 4, rows 6 to 15): `busy`, `subtitle_unavailable`, `no_audio`,
`tracks_unreadable`, `budget`, `stream_refused`, `window_failed`, `asr_failed`, `timeout`,
`failed`. Each maps from `proxy.reason`, `SliceUnavailable(NO_AUDIO)`, `ASRError`, `TimeoutError`
or `FilmRefused`, and every one has a fixed line for the viewer. No answer and no log line ever
carries an address; one log line per finished job carries the seconds, the bytes read, the windows,
the anchors and the verdict.
"""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import logging
import tempfile
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path

from .captions.asr import ASRBackend, ASRError
from .captions.types import Cue, Word
from .config import Config
from .db import Database
from .films import FilmRefused, FilmSource, FilmSubtitles
from .llm import INTERACTIVE
from .research_transcribe import (
    NO_AUDIO,
    AudioTrack,
    SliceUnavailable,
    _alpha2,
    pick_track,
    probe_film_tracks,
)
from .screens import BUDGET, FilmSeekProxy
from .subsync import text_anchors
from .subsync_audio import (
    AudioWindowError,
    AudioWindowTruncated,
    Window,
    extract_window,
    plan_windows,
)
from .subsync_fit import (
    CONF_HIGH,
    CONF_LOW,
    IN_SYNC,
    SHIFT,
    UNCERTAIN,
    SyncResult,
    fit,
)
from .urlguard import Resolver, system_resolver

log = logging.getLogger(__name__)

STATE_NONE = "none"
STATE_RUNNING = "running"
STATE_DONE = "done"
STATE_FAILED = "failed"

# The failure reasons of the body (`reason`), rows 6 to 15 of plan section 4.
REASON_BUSY = "busy"
REASON_SUBTITLE = "subtitle_unavailable"
REASON_NO_AUDIO = "no_audio"
REASON_TRACKS = "tracks_unreadable"
REASON_BUDGET = "budget"
REASON_STREAM = "stream_refused"
REASON_WINDOW = "window_failed"
REASON_ASR = "asr_failed"
REASON_TIMEOUT = "timeout"
REASON_FAILED = "failed"
REASON_MESSAGES = {
    REASON_BUSY: "Another film is being synced right now; try again in a moment.",
    REASON_NO_AUDIO: "This film has no audio track, so its subtitles cannot be checked.",
    REASON_TRACKS: "The film's audio tracks could not be read.",
    REASON_BUDGET: "The film is too large to check within the byte limit of a sync.",
    REASON_STREAM: "The film stream could not be read for syncing.",
    REASON_WINDOW: "A window of the film could not be read.",
    REASON_ASR: "Speech to text failed for this film.",
    REASON_TIMEOUT: "Checking the subtitles against the film took too long; nothing was changed.",
    REASON_FAILED: "The subtitles could not be checked against the film; nothing was changed.",
}

# The verdict the fit does not name: the film is spoken in another language than the subtitles.
OTHER_LANGUAGE = "other_language"
OTHER_LANGUAGE_MESSAGE = (
    "The film is spoken in another language than these subtitles, so they cannot be checked."
)

RUNNING_MESSAGE = "The subtitles are being checked against the film."
NONE_MESSAGE = "These subtitles have not been checked against this film yet."

FIT_AFTER_WINDOWS = (
    3  # the verdict is tried from the third window on, and stops at a high confidence
)
KEY_PREFIX = "rel:"


@dataclass(frozen=True)
class WindowEvidence:
    """What one window said: where it lies in the film, the language heard, and the timed words
    (the window's own seconds, the window start added)."""

    start_s: float
    length_s: float
    language: str | None
    words: list[Word]


Listener = Callable[[FilmSeekProxy, AudioTrack, Window], Awaitable[WindowEvidence]]


class _SyncFailed(Exception):
    """A window step gave up with one of the reasons of the body; the message is never an address."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class _Job:
    """One sync job, in memory: the release, the subtitle it is checked against, and the state."""

    file_key: str
    subtitle_sha: str
    stream_url: str
    size_bytes: int | None
    duration_ms: int | None
    audio_lang: str | None
    subtitle_lang: str
    cues: list[tuple[float, float, str]]
    task: asyncio.Task | None = None
    failed: bool = False
    reason: str | None = None
    proxy: FilmSeekProxy | None = None

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done() and not self.failed


def file_key(source: FilmSource, size_bytes: int | None) -> str:
    """The release key the evidence and the verdict are stored under (the release, not the user)."""
    return f"{KEY_PREFIX}{source.video_id}:{size_bytes or 0}"


def _window_order(windows: list[Window]) -> list[Window]:
    """First, last, middle, then the rest: the extremes of the film answer before its middle."""
    if len(windows) < 3:
        return list(windows)
    middle = len(windows) // 2
    order = [windows[0], windows[-1], windows[middle]]
    order.extend(w for i, w in enumerate(windows) if i not in (0, middle, len(windows) - 1))
    return order


def _proxy_reason(proxy: FilmSeekProxy) -> str:
    """The reason of a window the proxy could not feed: the byte cap, a refused stream, the window."""
    if proxy.reason == BUDGET:
        return REASON_BUDGET
    if proxy.reason is not None:
        return REASON_STREAM
    return REASON_WINDOW


def _majority_language(heard: list[WindowEvidence]) -> str | None:
    counts = Counter(evidence.language for evidence in heard if evidence.language)
    return counts.most_common(1)[0][0] if counts else None


def _verdict_message(result: SyncResult) -> str:
    if result.verdict == OTHER_LANGUAGE:
        return OTHER_LANGUAGE_MESSAGE
    return result.message()


def _body(
    state: str, *, reason: str | None = None, message: str = "", result: SyncResult | None = None
) -> dict:
    """The one body shape `start` and `status` answer with (plan section 4)."""
    body = {
        "state": state,
        "reason": reason,
        "message": message,
        "verdict": None,
        "offset_ms": None,
        "scale": None,
        "confidence": None,
    }
    if result is not None:
        body["verdict"] = result.verdict
        body["offset_ms"] = result.offset_ms
        body["scale"] = result.scale
        body["confidence"] = result.confidence
        body["message"] = _verdict_message(result)
    return body


def _fit_row(subtitle: str, result: SyncResult) -> dict:
    """One listed subtitle's row of the `fit_all` answer."""
    return {
        "id": subtitle,
        "verdict": result.verdict,
        "offset_ms": result.offset_ms,
        "scale": result.scale,
        "confidence": result.confidence,
        "anchors": result.anchors,
    }


def _best_row(rows: list[dict]) -> str | None:
    """The row the TV may apply at once: a confident `in_sync` or `shift`, the most anchors, and on a
    tie the smaller absolute offset."""
    sure = [
        row for row in rows if row["verdict"] in (IN_SYNC, SHIFT) and row["confidence"] == CONF_HIGH
    ]
    if not sure:
        return None
    return min(sure, key=lambda row: (-row["anchors"], abs(row["offset_ms"])))["id"]


def _ignore_progress(_fraction: float) -> None:
    return None


class SubtitleSync:
    """The sync job of one server: it listens, fits, stores and answers (see the module docstring)."""

    def __init__(
        self,
        cfg: Config,
        db: Database,
        films: FilmSubtitles,
        asr: ASRBackend,
        resolver: Resolver = system_resolver,
        listener: Listener | None = None,
    ):
        self._cfg = cfg
        self._db = db
        self._films = films
        self._asr = asr
        self._resolver = resolver
        self._listener = listener
        self._jobs: dict[str, _Job] = {}

    # ---- the two calls --------------------------------------------------------------------------------

    async def start(
        self,
        source: FilmSource,
        file_name: str,
        size_bytes: int | None,
        subtitle: str,
        stream_url: str,
        duration_ms: int | None,
        audio_lang: str | None,
    ) -> dict:
        """Start the sync of one subtitle of one release, and answer the body of section 4.

        A stored result for the same release and subtitle is answered without a job; the same
        release joins its running job; another film while one runs is `busy`.
        """
        key = file_key(source, size_bytes)
        try:
            cues, lang, body = await self._films.cues_of(
                source, file_name=file_name, size_bytes=size_bytes, subtitle=subtitle
            )
        except FilmRefused as exc:
            return _body(STATE_FAILED, reason=REASON_SUBTITLE, message=exc.message)
        sha = hashlib.sha1(body).hexdigest()
        stored = self._read_result(key, sha)
        if stored is not None:
            return _body(STATE_DONE, result=stored)
        job = self._jobs.get(key)
        if job is not None and job.running:
            return _body(STATE_RUNNING, message=RUNNING_MESSAGE)
        if self._running() >= self._cfg.films.sync.max_jobs:
            return _body(STATE_FAILED, reason=REASON_BUSY, message=REASON_MESSAGES[REASON_BUSY])
        job = _Job(
            file_key=key,
            subtitle_sha=sha,
            stream_url=stream_url,
            size_bytes=size_bytes,
            duration_ms=duration_ms,
            audio_lang=audio_lang,
            subtitle_lang=lang,
            cues=cues,
        )
        job.task = asyncio.create_task(self._run(job))
        self._jobs[key] = job
        return _body(STATE_RUNNING, message=RUNNING_MESSAGE)

    async def status(
        self, source: FilmSource, file_name: str, size_bytes: int | None, subtitle: str
    ) -> dict:
        """The body of section 4 for one subtitle: the running job, the stored result, the last
        failure of this process, or `none` (jobs live in memory; a restart answers `none`)."""
        key = file_key(source, size_bytes)
        job = self._jobs.get(key)
        if job is not None and job.running:
            return _body(STATE_RUNNING, message=RUNNING_MESSAGE)
        try:
            _cues, _lang, body = await self._films.cues_of(
                source, file_name=file_name, size_bytes=size_bytes, subtitle=subtitle
            )
        except FilmRefused as exc:
            return _body(STATE_FAILED, reason=REASON_SUBTITLE, message=exc.message)
        sha = hashlib.sha1(body).hexdigest()
        stored = self._read_result(key, sha)
        if stored is not None:
            return _body(STATE_DONE, result=stored)
        if job is not None and job.failed:
            reason = job.reason or REASON_FAILED
            return _body(
                STATE_FAILED,
                reason=reason,
                message=REASON_MESSAGES.get(reason, REASON_MESSAGES[REASON_FAILED]),
            )
        return _body(STATE_NONE, message=NONE_MESSAGE)

    async def fit_all(
        self,
        source: FilmSource,
        file_name: str,
        size_bytes: int | None,
        lang: str | None,
        duration_ms: int | None,
    ) -> dict:
        """Every listed subtitle scored against the evidence already stored for the release (checkpoint
        b1): no film byte is read and no speech engine runs, so the listener is never called.

        `{"evidence": false, "subtitles": []}` when nothing was heard of this release; else
        `{"evidence": true, "best": <id|null>, "subtitles": [{"id","verdict","offset_ms","scale",
        "confidence","anchors"}]}`, each verdict stored as the sync of that file would store it.
        `best` is the confident `in_sync` or `shift` with the most anchors (a tie goes to the smaller
        absolute offset); a subtitle whose file cannot be downloaded is `uncertain`.
        """
        key = file_key(source, size_bytes)
        stored = self._read_evidence(key)
        if stored is None:
            return {"evidence": False, "subtitles": []}
        heard, _heard_lang = stored
        listed = await self._films.listing(
            source,
            file_name=file_name,
            size_bytes=size_bytes,
            preferred_language=lang,
            duration_ms=duration_ms,
            show_all=True,
        )
        rows: list[dict] = []
        for entry in listed.subtitles:
            subtitle = str(entry.get("id") or "")
            if not subtitle:
                continue
            rows.append(
                await self._fit_one(
                    key, heard, source, file_name, size_bytes, subtitle, duration_ms
                )
            )
        return {"evidence": True, "best": _best_row(rows), "subtitles": rows}

    async def _fit_one(
        self,
        key: str,
        heard: list[WindowEvidence],
        source: FilmSource,
        file_name: str,
        size_bytes: int | None,
        subtitle: str,
        duration_ms: int | None,
    ) -> dict:
        """One listed subtitle against the stored words: its cues, the fit, the stored verdict."""
        try:
            cues, _lang, body = await self._films.cues_of(
                source, file_name=file_name, size_bytes=size_bytes, subtitle=subtitle
            )
        except FilmRefused:
            return _fit_row(subtitle, SyncResult(UNCERTAIN, 0, 1.0, CONF_LOW, 0, 0, 0))
        sha = hashlib.sha1(body).hexdigest()
        result = await asyncio.to_thread(self._match, heard, cues, duration_ms)
        self._store_result(key, sha, result)
        return _fit_row(subtitle, result)

    def _match(
        self,
        heard: list[WindowEvidence],
        cues: list[tuple[float, float, str]],
        duration_ms: int | None,
    ) -> SyncResult:
        """The anchors of the stored windows against one subtitle's cues, and the fit (pure CPU work,
        run off the event loop by `_fit_one`)."""
        timed = [Cue(start, end, [text]) for start, end, text in cues]
        duration_s = duration_ms / 1000.0 if duration_ms else None
        return fit(
            [text_anchors(evidence.words, timed) for evidence in heard],
            self._cfg.films.sync,
            duration_s,
        )

    # ---- the job --------------------------------------------------------------------------------------

    def _running(self) -> int:
        return sum(1 for job in self._jobs.values() if job.running)

    async def _run(self, job: _Job) -> None:
        started = time.monotonic()
        heard: list[WindowEvidence] = []
        heard_lang: str | None = None
        result: SyncResult | None = None
        reason: str | None = None
        fresh = False
        try:
            async with asyncio.timeout(self._cfg.films.sync.job_timeout_s):
                stored = self._read_evidence(job.file_key)
                if stored is not None:
                    heard, heard_lang = stored  # the film was read lately: match the stored words
                else:
                    fresh = True  # this job listens to the film, so it keeps what it hears
                    heard, heard_lang = await self._listen_all(job, heard)
                result = self._verdict(job, heard, heard_lang)
        except _SyncFailed as exc:
            reason = exc.reason
        except TimeoutError:
            reason = REASON_TIMEOUT
        except SliceUnavailable as exc:
            reason = REASON_NO_AUDIO if str(exc) == NO_AUDIO else REASON_TRACKS
        except ASRError:
            reason = REASON_ASR
        except FilmRefused:
            reason = REASON_SUBTITLE
        except Exception:
            reason = REASON_FAILED  # never the exception text: it may hold an address
        if fresh and heard:
            self._store_evidence(job, heard, heard_lang)  # a failed job keeps what was heard
        if reason is None and result is not None:
            self._store_result(job.file_key, job.subtitle_sha, result)
        else:
            job.failed = True
            job.reason = reason or REASON_FAILED
            result = None
        elapsed = time.monotonic() - started
        sent = job.proxy.sent if job.proxy is not None else 0
        log.info(
            "subtitle sync %s: %.1fs %dB %d windows %d anchors %s",
            "failed" if reason is not None else "done",
            elapsed,
            sent,
            len(heard),
            result.anchors if result is not None else 0,
            job.reason if reason is not None else result.verdict,
        )

    async def _listen_all(
        self, job: _Job, heard: list[WindowEvidence]
    ) -> tuple[list[WindowEvidence], str | None]:
        """One proxy for the whole job: the tracks, the window plan, then the windows in order."""
        sync = self._cfg.films.sync
        async with FilmSeekProxy(
            job.stream_url, self._cfg.cuts.watched, self._resolver, max_bytes=sync.max_bytes
        ) as proxy:
            job.proxy = proxy
            track = pick_track(
                await probe_film_tracks(proxy.url, sync.window_timeout_s), job.audio_lang
            )
            windows = plan_windows(
                (job.duration_ms or 0) / 1000.0, job.size_bytes, budget_bytes=sync.max_bytes
            )
            if not windows:
                raise _SyncFailed(REASON_FAILED)  # the film's length is not known
            cues = [Cue(start, end, [text]) for start, end, text in job.cues]
            listen = self._listener or functools.partial(self._default_listen, job)
            for number, window in enumerate(_window_order(windows), start=1):
                heard.append(await listen(proxy, track, window))
                if number >= FIT_AFTER_WINDOWS:
                    duration_ms = getattr(job, "duration_ms", None)
                    duration_s = (duration_ms / 1000.0) if duration_ms else None
                    verdict = fit(
                        [text_anchors(evidence.words, cues) for evidence in heard], sync, duration_s
                    )
                    if verdict.verdict in (IN_SYNC, SHIFT) and verdict.confidence == CONF_HIGH:
                        break
            return heard, _alpha2(track.language) or job.audio_lang

    async def _default_listen(
        self, job: _Job, proxy: FilmSeekProxy, track: AudioTrack, window: Window
    ) -> WindowEvidence:
        """The default window step: cut the window through the proxy, transcribe it, place the words."""
        sync = self._cfg.films.sync
        with tempfile.TemporaryDirectory(prefix="subsync-") as scratch:
            wav = Path(scratch) / "window.wav"
            try:
                await asyncio.to_thread(
                    extract_window,
                    proxy.url,
                    window,
                    channels=track.channels,
                    target=wav,
                    audio_index=track.index,
                    timeout_s=sync.window_timeout_s,
                    proxy=proxy,
                )
            except AudioWindowTruncated as exc:
                if exc.seconds <= 0:
                    raise _SyncFailed(
                        REASON_BUDGET if proxy.reason == BUDGET else REASON_WINDOW
                    ) from None
                length = exc.seconds  # the byte cap cut it short: what arrived still speaks
            except AudioWindowError:
                raise _SyncFailed(_proxy_reason(proxy)) from None
            else:
                length = window.length_s
            try:
                said = await self._asr.transcribe(
                    wav,
                    track.language or job.audio_lang,
                    _ignore_progress,
                    priority=INTERACTIVE,
                    want_words=True,
                    expected_language=_alpha2(job.subtitle_lang),
                )
            except ASRError:
                raise _SyncFailed(REASON_ASR) from None
        words = [
            Word(word.start + window.start_s, word.end + window.start_s, word.text)
            for word in said.words
        ]
        return WindowEvidence(window.start_s, length, said.language or track.language, words)

    def _verdict(
        self, job: _Job, heard: list[WindowEvidence], heard_lang: str | None
    ) -> SyncResult:
        """The fit of every window's anchors, and the language check when nothing is sure."""
        cues = [Cue(start, end, [text]) for start, end, text in job.cues]
        duration_ms = getattr(job, "duration_ms", None)
        duration_s = (duration_ms / 1000.0) if duration_ms else None
        result = fit(
            [text_anchors(evidence.words, cues) for evidence in heard],
            self._cfg.films.sync,
            duration_s,
        )
        if result.verdict == UNCERTAIN:
            heard_lang = _majority_language(heard) or heard_lang
            heard_code = _alpha2(heard_lang)
            sub_code = _alpha2(job.subtitle_lang)
            if heard_code and sub_code and heard_code != sub_code:
                result = replace(result, verdict=OTHER_LANGUAGE)
        return result

    # ---- the two shared tables ------------------------------------------------------------------------

    def _read_evidence(self, file_key: str) -> tuple[list[WindowEvidence], str | None] | None:
        row = self._db.one(
            "SELECT audio_lang, evidence_json FROM film_audio_evidence WHERE file_key=?",
            [file_key],
        )
        if row is None:
            return None
        try:
            heard = [
                WindowEvidence(
                    window["start"],
                    window["length"],
                    window.get("language"),
                    [Word(*word) for word in window.get("words", [])],
                )
                for window in json.loads(row["evidence_json"])
            ]
        except (ValueError, TypeError, KeyError):
            return None
        return heard, row["audio_lang"] or None

    def _store_evidence(
        self, job: _Job, heard: list[WindowEvidence], heard_lang: str | None
    ) -> None:
        payload = json.dumps(
            [
                {
                    "start": evidence.start_s,
                    "length": evidence.length_s,
                    "language": evidence.language,
                    "words": [[word.start, word.end, word.text] for word in evidence.words],
                }
                for evidence in heard
            ],
            ensure_ascii=False,
        )
        now = int(time.time() * 1000)
        self._db.execute(
            "INSERT INTO film_audio_evidence(file_key, audio_lang, evidence_json, updated_ms)"
            " VALUES(?,?,?,?) ON CONFLICT(file_key) DO UPDATE SET"
            " audio_lang=excluded.audio_lang, evidence_json=excluded.evidence_json,"
            " updated_ms=excluded.updated_ms",
            [job.file_key, heard_lang or "", payload, now],
        )
        keep = self._cfg.films.sync.evidence_max_files
        stale = self._db.all(
            "SELECT file_key FROM film_audio_evidence ORDER BY updated_ms DESC, rowid DESC"
        )
        for row in stale[keep:]:
            self._db.execute("DELETE FROM film_audio_evidence WHERE file_key=?", [row["file_key"]])

    def _read_result(self, file_key: str, subtitle_sha: str) -> SyncResult | None:
        row = self._db.one(
            "SELECT verdict, offset_ms, scale, confidence, anchors, windows, median_error_ms"
            " FROM film_subtitle_sync WHERE file_key=? AND subtitle_sha=?",
            [file_key, subtitle_sha],
        )
        if row is None:
            return None
        return SyncResult(
            row["verdict"],
            row["offset_ms"],
            row["scale"],
            row["confidence"],
            row["anchors"],
            row["windows"],
            row["median_error_ms"],
        )

    def _store_result(self, file_key: str, subtitle_sha: str, result: SyncResult) -> None:
        now = int(time.time() * 1000)
        self._db.execute(
            "INSERT INTO film_subtitle_sync(file_key, subtitle_sha, verdict, offset_ms, scale,"
            " confidence, anchors, windows, median_error_ms, updated_ms) VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(file_key, subtitle_sha) DO UPDATE SET"
            " verdict=excluded.verdict, offset_ms=excluded.offset_ms, scale=excluded.scale,"
            " confidence=excluded.confidence, anchors=excluded.anchors, windows=excluded.windows,"
            " median_error_ms=excluded.median_error_ms, updated_ms=excluded.updated_ms",
            [
                file_key,
                subtitle_sha,
                result.verdict,
                result.offset_ms,
                result.scale,
                result.confidence,
                result.anchors,
                result.windows,
                result.median_error_ms,
                now,
            ],
        )
