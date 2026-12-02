"""Resolve the video behind a card or a playing video: its transcript body and fresh metadata, bounded in time.

Only the network-facing part of a question's context lives here: the transcript (cache, then one shared fetch through
`TranscriptService.get` under `[research] resolve_timeout_s`), the condensed text of a long transcript
(`ContentService.condensed` under `condense_timeout_s`) and a background refresh of stale metadata through the gate.
A failure never becomes a guess: it becomes a gap with a fixed public text (no URL, no exception text).
Plan: `ai/RESEARCH_CONTEXT_PLAN.md` sections 2.5 and 2.4, item 1.3.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from .config import Config
from .content import truncate_smart
from .contextpack import (
    INTENT_FACT,
    INTENT_PICK,
    INTENT_SO_FAR,
    INTENT_SUMMARIZE,
    INTENT_VISUAL,
    SUBJECT_CARD,
    SUBJECT_VIDEO,
    Subject,
)
from .llm import BACKGROUND, INTERACTIVE
from .transcripts import (
    SOURCE_CAPTIONS,
    NoCaptions,
    Transcript,
    TranscriptService,
    segments_to_text,
)
from .videoref import VIDEO_ID_RE
from .youtube import (
    CLASS_METADATA,
    YoutubeCooldown,
    YoutubeDelayed,
    YoutubeError,
    YoutubeOffline,
    YoutubeVideoError,
)

log = logging.getLogger("utubot.contextfetch")

MODE_ACCURATE = "accurate"
BODY_INTENTS = frozenset({INTENT_SUMMARIZE, INTENT_SO_FAR, INTENT_FACT, INTENT_PICK, INTENT_VISUAL})
RESOLVED_SUBJECTS = frozenset({SUBJECT_VIDEO, SUBJECT_CARD})
KIND_TRANSCRIPT = "transcript"
KIND_WINDOW = "transcript_window"
KIND_CONDENSED = "condensed"
WHAT_TRANSCRIPT = "transcript"
WHAT_CONDENSED = "condensed transcript"
WHAT_SO_FAR = "transcript up to now"
REASON_NO_TIMINGS = "the captions have no timings"
REASON_NO_CAPTIONS = "this video has no captions"
REASON_LIMITED = "YouTube is limiting captions right now"
REASON_TOO_LONG = "it took too long"
REASON_UNREADABLE = "the video could not be read"
WHAT_DETAILS = "video details"
REASON_CONDENSE = "the long transcript could not be condensed in time"
SECONDS_PER_MINUTE = 60


@dataclass
class Resolution:
    """What one question could read about its subject. `body` is None when the text is missing; `gaps` say why."""

    meta: dict[str, Any] = field(default_factory=dict)
    body: dict[str, Any] | None = None
    gaps: list[dict[str, str]] = field(default_factory=list)
    step: str | None = None


class ContextFetcher:
    """Resolves a card or video subject for the research pipeline. Keeps the metadata refreshes it started."""

    def __init__(self, cfg: Config, transcripts: TranscriptService, content: Any, clock=time.time):
        self.cfg = cfg
        self.transcripts = transcripts
        self.content = content
        self.clock = clock
        self._refreshing: dict[str, asyncio.Task[None]] = {}
        self._refresh_tried: dict[str, float] = {}
        self._condensing: dict[str, asyncio.Task[str]] = {}

    async def resolve(self, subject: Subject, intent: str, mode: str = "") -> Resolution:
        out = Resolution()
        if (
            subject.kind not in RESOLVED_SUBJECTS
            or not subject.id
            or not VIDEO_ID_RE.match(subject.id)
        ):
            return out
        video_id = subject.id
        wants_body = intent in BODY_INTENTS
        transcript = await self._transcript(video_id, out) if wants_body else None
        if not self.transcripts.cached_meta(video_id) and not _body_timed_out(out):
            await self._details(video_id, out)
        if not _body_timed_out(out):
            self._maybe_refresh(video_id)
        out.meta = dict(self.transcripts.cached_meta(video_id) or {})
        if transcript is None:
            return out
        if intent == INTENT_SO_FAR and (subject.position_s is None or not transcript.segments):
            out.gaps.append({"what": WHAT_SO_FAR, "reason": REASON_NO_TIMINGS})
            return out
        budget = (
            self.cfg.research.pack_body_accurate_chars
            if mode == MODE_ACCURATE
            else self.cfg.research.pack_body_quick_chars
        )
        text, kind, covers = self._window(transcript, intent, subject.position_s)
        out.body = await self._body(transcript, text, kind, covers, budget, out)
        if out.body is not None:
            out.step = _step_line(transcript)
        return out

    async def _transcript(self, video_id: str, out: Resolution) -> Transcript | None:
        hit = self.transcripts.cached(video_id)
        if hit is not None:
            return hit
        try:
            return await asyncio.wait_for(
                self.transcripts.get(video_id, INTERACTIVE),
                timeout=self.cfg.research.resolve_timeout_s,
            )
        except TimeoutError:
            out.gaps.append({"what": WHAT_TRANSCRIPT, "reason": REASON_TOO_LONG})
        except NoCaptions:
            out.gaps.append({"what": WHAT_TRANSCRIPT, "reason": REASON_NO_CAPTIONS})
        except (YoutubeOffline, YoutubeVideoError) as exc:
            out.gaps.append({"what": WHAT_TRANSCRIPT, "reason": exc.message})
        except (YoutubeCooldown, YoutubeDelayed):
            out.gaps.append({"what": WHAT_TRANSCRIPT, "reason": REASON_LIMITED})
        except YoutubeError:
            out.gaps.append({"what": WHAT_TRANSCRIPT, "reason": REASON_UNREADABLE})
        except Exception as exc:
            log.warning("transcript fetch failed: %s", type(exc).__name__)
            out.gaps.append({"what": WHAT_TRANSCRIPT, "reason": REASON_UNREADABLE})
        return None

    async def _details(self, video_id: str, out: Resolution) -> None:
        """No stored metadata yet: one bounded metadata request, shared with any later question for the same video."""
        if self.transcripts.meta_fetcher is None:
            out.gaps.append({"what": WHAT_DETAILS, "reason": REASON_UNREADABLE})
            return
        task = self._meta_task(video_id, INTERACTIVE)
        await asyncio.wait({task}, timeout=self.cfg.research.resolve_timeout_s)
        if self.transcripts.cached_meta(video_id):
            return
        reason = REASON_UNREADABLE if task.done() else REASON_TOO_LONG
        out.gaps.append({"what": WHAT_DETAILS, "reason": reason})

    def _window(
        self, transcript: Transcript, intent: str, position_s: float | None
    ) -> tuple[str, str, list[float] | None]:
        """The whole transcript; for `so_far` only the lines up to the playhead (the caller checks the timings)."""
        if intent == INTENT_SO_FAR and position_s is not None and transcript.segments:
            upto = [
                (start, text) for start, _end, text in transcript.segments if start <= position_s
            ]
            return segments_to_text(upto), KIND_WINDOW, [0.0, float(position_s)]
        return transcript.text, KIND_TRANSCRIPT, None

    async def _body(
        self,
        transcript: Transcript,
        text: str,
        kind: str,
        covers: list[float] | None,
        budget: int,
        out: Resolution,
    ) -> dict[str, Any] | None:
        if not text:
            out.gaps.append({"what": WHAT_TRANSCRIPT, "reason": REASON_NO_CAPTIONS})
            return None
        if len(text) > budget and kind == KIND_TRANSCRIPT:
            task = self._condense_task(transcript)
            await asyncio.wait({task}, timeout=self.cfg.research.condense_timeout_s)
            if not task.done():
                out.gaps.append({"what": WHAT_CONDENSED, "reason": REASON_CONDENSE})
                return None
            try:
                text = task.result()
            except Exception as exc:
                log.warning("condensing failed: %s", type(exc).__name__)
                out.gaps.append({"what": WHAT_CONDENSED, "reason": REASON_CONDENSE})
                return None
            kind = KIND_CONDENSED
        return {
            "kind": kind,
            "text": truncate_smart(text, budget),
            "lang": transcript.lang,
            "source": transcript.source,
            "covers_s": covers,
        }

    def _condense_task(self, transcript: Transcript) -> asyncio.Task[str]:
        """The one running condensing per video; a question that stops waiting leaves it running for the next."""
        video_id = transcript.video_id
        task = self._condensing.get(video_id)
        if task is None:
            task = asyncio.ensure_future(self.content.condensed(transcript, INTERACTIVE))
            self._condensing[video_id] = task

            def done(finished: asyncio.Task[str]) -> None:
                self._condensing.pop(video_id, None)
                if not finished.cancelled():
                    finished.exception()

            task.add_done_callback(done)
        return task

    def _maybe_refresh(self, video_id: str) -> None:
        """Stale metadata (older than `meta_max_age_s`, or without subscriber count) is refreshed in the background.

        One request per video per `transcripts.meta_retry_s` at most, through the gate; it is never awaited.
        """
        if (
            self.transcripts.meta_fetcher is None
            or video_id in self._refreshing
            or not self._stale(video_id)
        ):
            return
        self._refresh_tried[video_id] = self.clock()
        self._meta_task(video_id, BACKGROUND)

    def _meta_task(self, video_id: str, priority: int) -> asyncio.Task[None]:
        """The one running metadata request for a video; a caller that stops waiting leaves it running."""
        task = self._refreshing.get(video_id)
        if task is None:
            task = asyncio.ensure_future(self._refresh(video_id, priority))
            self._refreshing[video_id] = task
            task.add_done_callback(lambda _t: self._refreshing.pop(video_id, None))
        return task

    def _stale(self, video_id: str) -> bool:
        if not self.transcripts.gate.healthy(CLASS_METADATA):
            return False
        now = self.clock()
        if (
            now - self._refresh_tried.get(video_id, float("-inf"))
            < self.cfg.transcripts.meta_retry_s
        ):
            return False
        row = self.transcripts.db.one(
            "SELECT fetched_at FROM video_meta WHERE video_id=?", [video_id]
        )
        if row is None:
            return False
        meta = self.transcripts.cached_meta(video_id) or {}
        too_old = now - float(row["fetched_at"]) > self.cfg.research.meta_max_age_s
        return too_old or meta.get("subscriber_count") is None

    async def _refresh(self, video_id: str, priority: int) -> None:
        fetch = self.transcripts.meta_fetcher
        try:
            result = await self.transcripts.gate.run(
                lambda: fetch(video_id), priority, key=video_id, classes=(CLASS_METADATA,)
            )
            self.transcripts.store_meta(video_id, result.meta)
        except YoutubeError as exc:
            log.info("metadata refresh ended: %s", type(exc).__name__)
        except Exception as exc:
            log.warning("metadata refresh failed: %s", type(exc).__name__)


def _body_timed_out(out: Resolution) -> bool:
    return {"what": WHAT_TRANSCRIPT, "reason": REASON_TOO_LONG} in out.gaps


def _step_line(transcript: Transcript) -> str:
    source = "captions" if transcript.source == SOURCE_CAPTIONS else "transcript"
    minutes = round(float(transcript.meta.get("duration_s") or 0) / SECONDS_PER_MINUTE)
    length = f", {minutes} minutes" if minutes else ""
    lang = f", {transcript.lang}" if transcript.lang else ""
    return f"Reading the video: {source}{length}{lang}"
