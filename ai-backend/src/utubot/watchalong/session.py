"""One watch-along session: the persona, the viewer's playhead and what the persona has been told so far.

`tick` is the loop body: read the playhead, move `seen_until_s`, release scheduled remarks, feed captions and a frame
into the context, and, when the gate allows, decide whether to say something. Everything the persona says comes from
`ContextStore.visible` (the spoiler rule) or from the append-only prefix built from the same rows."""

from __future__ import annotations

import asyncio
import json
import logging
import math
from dataclasses import dataclass
from typing import Any

from .. import speed
from ..llm import BACKGROUND, INTERACTIVE, LLMError, extract_json
from ..playback_subject import KIND_FILM, KIND_OTHER, KIND_VIDEO, PlaybackSubject, subject_of
from ..research import ResearchRefused
from ..screens import FrameUnavailable
from ..transcripts import SOURCE_ASR
from ..youtube import YoutubeError
from .budget import ROLE_TALKER, ROLE_WATCHER
from .commands import LESS, MORE, QUIET, session_command
from .context import (
    KIND_CAPTION,
    KIND_DIGEST,
    KIND_FACT,
    KIND_KEY_MOMENT,
    KIND_SCENE,
    KIND_TRANSCRIPT,
    SOURCE_CAPTIONS,
    SOURCE_FRAME,
    clock,
    line_of,
    skipped_note,
)
from .deps import Deps
from .engine import BudgetExceeded, EngineBusy
from .gate import decide_gate, threshold
from .hearing import (
    DROP_BELOW,
    DROP_LATE,
    DROP_NO_GAP_TEXT,
    DROP_QUIET,
    HEARD_NONE,
    HEARD_PARTIAL,
    HEARD_READY,
    REASON_NO_TRANSCRIPT,
    TV_WAIT_LINE,
    Heard,
    catching_up_line,
    gap_words,
    gate_text,
    heard_kind,
    heard_line,
    heard_state,
    language_name,
    resolver_line,
    threshold_words,
)
from .prefix import BOUNDARY, LOG_HEADER, Prefix
from .probe import choose_strategy
from .prompts import (
    ANSWER_TAIL,
    ASKED_AT_LINE,
    DECISION_TAIL,
    FRAME_SYSTEM,
    REPAIR_TAIL,
    REWRITE_TAIL,
    RULES,
    SPOILER_GUARD,
    render_traits,
)
from .schedule import find_gap, speech_duration_s
from .store import (
    KIND_ANSWER,
    KIND_NOTE,
    KIND_QUESTION,
    KIND_REMARK,
    KIND_RESEARCH,
    ROLE_PERSONA,
    ROLE_VIEWER,
    SPEECH_FAILED,
    SPEECH_NONE,
    SPEECH_PENDING,
    SPEECH_READY,
    STATE_DROPPED,
    STATE_RELEASED,
    STATE_SCHEDULED,
    STATE_SHOWN,
    STATE_TEXT,
)
from .watched import Watched

log = logging.getLogger("utubot.watchalong")

WATCHING, QUIET_STATE, OFF = "watching", "quiet", "off"
DEPTH_LISTEN, DEPTH_GLANCE = "listen", "glance"
LIVE, PREWATCH = "live", "prewatch"
INTEREST_MAX = 1.0
NOTE_MAX = 120
RECENT_REMARKS = 3
TALK_DELTA_LIMIT = 100
FRAME_PROMPT = "Describe this picture."
NO_NOTES = "(nothing has happened yet)"
NO_TRANSCRIPT_PLAYER = "No transcript for this player"
SPOKEN_FORMS = {
    QUIET: "Okay, I will keep quiet.",
    MORE: "Okay, I will say more.",
    LESS: "Okay, I will say less.",
}
PURPOSE_DECISION, PURPOSE_ANSWER, PURPOSE_FRAME, PURPOSE_PRIME, PURPOSE_REWRITE = (
    "decision",
    "answer",
    "frame",
    "prime",
    "rewrite",
)
PRIME_TAIL = "Reply with one word: ok"
ANSWER_EXPIRY_S = 3600
NO_GAP_SPEAK = "speak"
BUDGET_USED_TEXT = "The budget for model calls is used up, so I cannot answer right now."


@dataclass(frozen=True)
class Playhead:
    subject: PlaybackSubject
    position_s: float
    reported_s: float
    rev: int
    received_at: float


def parse_json_object(text: str) -> dict[str, Any] | None:
    try:
        doc = extract_json(text)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def clean_say(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def optional_text(value: Any, limit: int) -> str | None:
    text = clean_say(value, limit)
    return text or None


class WatchSession:
    def __init__(self, deps: Deps, row: Any, persona: dict[str, Any]):
        self.d = deps
        self.id: str = row["id"]
        self.user: str = row["user"]
        self.device_id: str | None = row["device_id"]
        self.persona = persona
        self.persona_version: int = int(row["persona_version"])
        self.state: str = row["state"]
        self.depth_setting: str = row["depth"]
        self.strategy_setting: str = row["strategy"]
        self.strategy_used: str = row["strategy_used"] or LIVE
        self.strategy_reason: str = row["strategy_reason"]
        self.frame_s: int = int(row["frame_s"])
        self.talk_delta: int = int(row["talk_delta"])
        self.bias: float = float(row["threshold_bias"])
        self.quiet_until: float | None = row["quiet_until"]
        self.subject_key: str = row["subject_key"]
        self.video_id: str = row["video_id"]
        self.subject_kind: str = self.subject_key.partition(":")[0]
        self.watched = Watched(json.loads(row["watched_json"]))
        self.seen_until_s: float = max(float(row["seen_until_s"]), self.watched.end)
        self.cursor: float | None = None
        self.log_from_s = 0.0
        self.last_poll_at = self.d.now()
        self.probe_fails = 0
        self.probe_failed_at = -math.inf
        self.roles: dict[str, str] = json.loads(row["roles_json"])
        self.started_at: float = float(row["started_at"])
        self.alive = True
        # runtime
        self.title = ""
        self.duration_s: float | None = None
        self.prefix: Prefix | None = None
        self.position_s = self.seen_until_s
        self.paused = False
        self.have_tv = False
        self.last_rev: int | None = None
        self.last_reported: tuple[float, float] | None = None
        self._fed: set[tuple[float, float]] = set()
        self.new_chars = 0
        self.last_frame_s: float | None = None
        self.last_decision_s: float | None = None
        self.last_remark_s: float | None = None
        self.last_prime_chars = 0
        self.last_seen_tv_at = self.d.now()
        self.decision_running = False
        self.vision_failures = 0
        self.vision_off = False
        self.depth_note = ""
        self.gate_reason: str | None = None
        self._segments: list[tuple[float, float, str]] | None = None
        self._segments_from_parts = False
        self._tv_lines: dict[float, str] = {}
        self._heard_source: tuple[str, str | None, str | None, str | None] | None = None
        self.transcript_row: dict[str, Any] = {}
        self._segments_checked: float = -math.inf
        self._tasks: set[asyncio.Task] = set()
        self._talker = asyncio.Lock()
        self._probe_task: asyncio.Task | None = None
        self._prewatch_task: asyncio.Task | None = None
        self._resolve_task: asyncio.Task | None = None
        self._resolve_at: float = -math.inf
        self._ask_tasks: set[asyncio.Task] = set()
        self.prewatch: Any = None
        self.heard: Heard = Heard(HEARD_NONE, None, REASON_NO_TRANSCRIPT, "")
        self.reloaded_at: float | None = None
        self.reloaded_from: int | None = None

    # -- persistence

    def save(self) -> None:
        self.d.db.execute(
            "UPDATE room_sessions SET persona_version=?,state=?,depth=?,strategy=?,strategy_used=?,"
            "strategy_reason=?,frame_s=?,talk_delta=?,threshold_bias=?,quiet_until=?,subject_key=?,video_id=?,"
            "seen_until_s=?,skipped_json=?,watched_json=?,roles_json=?,ended_at=? WHERE id=?",
            [
                self.persona_version,
                self.state,
                self.depth_setting,
                self.strategy_setting,
                self.strategy_used,
                self.strategy_reason,
                self.frame_s,
                self.talk_delta,
                self.bias,
                self.quiet_until,
                self.subject_key,
                self.video_id,
                self.seen_until_s,
                json.dumps(self.skipped),
                json.dumps(self.watched.to_json()),
                json.dumps(self.roles),
                None if self.alive else self.d.now(),
                self.id,
            ],
        )

    # -- the pieces of a session

    @property
    def skipped(self) -> list[list[float]]:
        return self.watched.skipped()

    @property
    def wa(self):
        return self.d.cfg.watchalong

    def effective_depth(self) -> str:
        """What the session looks at now: the chosen depth, one level lower while the engine is busy or the
        hour's picture time is used, and `listen` when no picture model answers."""
        settings = self.d.settings.get(self.user)
        wanted = self.depth_setting or self.persona["depth"] or settings["depth"]
        if wanted == DEPTH_LISTEN:
            return DEPTH_LISTEN
        if self.vision_off:
            self.depth_note = "pictures are off: no picture model answered"
            return DEPTH_LISTEN
        if self.d.engine.busy(self.user):
            self.depth_note = "pictures paused: the engine is busy"
            return DEPTH_LISTEN
        if not self.d.budget.allows(self.user, ROLE_WATCHER):
            self.depth_note = "pictures paused: this hour's picture time is used"
            return DEPTH_LISTEN
        self.depth_note = ""
        return DEPTH_GLANCE

    def frame_interval_s(self) -> int:
        """Seconds between two pictures: an explicit interval wins, else the owner's setting under
        their `analysis_speed` (fast looks less often, accurate more often), inside the allowed range."""
        settings = self.d.settings.get(self.user)
        explicit = self.frame_s or self.persona["frame_s"]
        if explicit:
            return explicit
        wa = self.d.cfg.watchalong
        return speed.frame_interval(
            self.d.settings.analysis_speed(self.user),
            int(settings["frame_s"]),
            wa.glance_frame_min_s,
            wa.glance_frame_max_s,
        )

    def system_text(self) -> str:
        p = self.persona
        parts = [
            f"Your name is {p['name']}.",
            p["system_prompt"],
            render_traits(p["traits"]),
            RULES,
        ]
        if p["language"] != "en":
            parts.append(f"Speak in the language with code {p['language']}.")
        title = self.title or "(unknown)"
        length = f", {clock(self.duration_s)} long" if self.duration_s else ""
        parts.append(f"The video is titled: {json.dumps(title, ensure_ascii=False)}{length}.")
        if self.subject_kind != KIND_VIDEO:
            parts.append(SPOILER_GUARD)
        return "\n\n".join(x for x in parts if x)

    def new_prefix(self) -> Prefix:
        return Prefix(self.system_text(), self.wa.chars_per_token, self.wa.prefix_max_tokens)

    def segments(self) -> list[tuple[float, float, str]]:
        """Timed transcript lines of the video, from the cache only (looked at again after `caption_retry_s`). A film
        with nothing stored is heard from the subtitle lines the TV sent (`_tv_lines`)."""
        now = self.d.now()
        if self._reload_due() and now - self._segments_checked >= self.wa.caption_retry_s:
            self._segments_checked = now
            found = self.d.transcripts.cached(self.video_id) if self.video_id else None
            full = found.segments if found is not None and found.segments else []
            lines = full or (self.d.parts.lines(self.video_id) if self.video_id else [])
            if lines:
                self._segments = sorted(
                    ((float(s), max(float(e), float(s)), str(t)) for s, e, t in lines),
                    key=lambda seg: seg[0],
                )
                self._segments_from_parts = not full
                self._heard_source = (
                    (found.source, found.caption_kind, found.origin, found.lang)
                    if full
                    else (SOURCE_ASR, None, None, self._parts_lang())
                )
        if not self._segments and self.subject_kind == KIND_FILM and self._tv_lines:
            return self._tv_line_segments()
        return self._segments or []

    def _tv_line_segments(self) -> list[tuple[float, float, str]]:
        """The subtitle lines the TV sent as timed lines: one runs to the next line's start or `film_line_s`,
        whichever is first, and the last one to `film_line_s`."""
        times = sorted(self._tv_lines)
        out: list[tuple[float, float, str]] = []
        for i, start in enumerate(times):
            nxt = times[i + 1] if i + 1 < len(times) else start + self.wa.film_line_s
            out.append((start, min(nxt, start + self.wa.film_line_s), self._tv_lines[start]))
        return out

    def _parts_lang(self) -> str | None:
        rows = self.d.parts.rows(self.video_id)
        return rows[-1]["lang"] if rows else None

    def _reload_due(self) -> bool:
        """Lines are read again while there are none, while they are only pieces (the rest comes later), and while
        the video's transcript job runs."""
        if self._segments is None or self._segments_from_parts:
            return True
        return (
            bool(self.video_id) and bool(self.d.jobs_active) and self.d.jobs_active(self.video_id)
        )

    def timings(self) -> list[tuple[float, float]]:
        return [(s, e) for s, e, _ in self.segments()]

    def caption_block(self) -> tuple[float | None, bool]:
        """(the seconds until YouTube asks the server again for the caption class, whether the video is known to have
        no captions). Read from the gate and the cache: no request is sent from here. Only a YouTube video is under
        YouTube's caption limit; a film or another player never is."""
        if not self.video_id or self.subject_kind != KIND_VIDEO:
            return None, False
        transcripts = self.d.transcripts
        no_captions = bool(transcripts.no_captions(self.video_id))
        gate = getattr(transcripts, "gate", None)
        blocked_for_s = None
        if (
            gate is not None
            and gate.state("captions") != "closed"
            and not gate.interactive_ok("captions")
        ):
            blocked_for_s = float(gate.cooldown_remaining("captions"))
        return blocked_for_s, no_captions

    def hear(self, position_s: float) -> Heard:
        """What the persona has heard up to the playhead (`hearing.py`). Caption and transcript rows only, as numbers."""
        wa = self.wa
        if self.subject_kind == KIND_OTHER:
            return Heard(HEARD_NONE, None, REASON_NO_TRANSCRIPT, NO_TRANSCRIPT_PLAYER)
        until = self.d.ctx.heard_until(self.subject_key, position_s) if self.subject_key else None
        if self.video_id and self.d.parts is not None:
            cover = self.d.parts.coverage(self.video_id)
            if cover.covers(position_s):
                until = max(until or 0.0, cover.covered_until(position_s))
        blocked_for_s, no_captions = self.caption_block()
        have_segments = bool(self.segments())
        return heard_state(
            position_s=position_s,
            heard_until_s=until,
            tolerance_s=wa.gap_tolerance_s,
            have_video=bool(self.video_id),
            have_segments=have_segments,
            waiting=self.subject_kind == KIND_VIDEO and not have_segments and not no_captions,
            blocked_for_s=blocked_for_s,
            no_captions=no_captions and until is None,
        )

    # -- playhead

    def playhead(self) -> Playhead | None:
        latest = self.d.screens.latest(self.user, self.device_id)
        if latest is None:
            return None
        subject = subject_of(latest["state"])
        if subject is None:
            return None
        paused = subject.paused
        if not paused and float(latest["age_s"]) > self.wa.tv_stale_s:
            return None
        reported = subject.position_s
        age = min(float(latest["age_s"]), self.wa.extrapolate_max_s)
        position = reported if paused else reported + age
        if subject.duration_s:
            position = min(position, subject.duration_s)
        received = self.d.screens.clock() - float(latest["age_s"])
        return Playhead(subject, position, reported, int(latest["rev"]), received)

    def _new_subject(self, ph: Playhead) -> None:
        subject = ph.subject
        self._cancel(self._resolve_task)
        self._resolve_task = None
        self._resolve_at = -math.inf
        self.subject_key = subject.context_key
        self.video_id = subject.media_id or ""
        self.subject_kind = subject.kind
        self.title = subject.title
        self.duration_s = subject.duration_s
        self.watched = Watched([[0.0, ph.position_s]])
        self._segments = None
        self._segments_from_parts = False
        self._tv_lines = {}
        self._heard_source = None
        self.transcript_row = {}
        self._segments_checked = -math.inf
        self._fed = set()
        self.last_reported = None
        self.last_rev = None
        self.cursor = ph.position_s
        self.seen_until_s = ph.position_s
        self.log_from_s = max(0.0, ph.position_s - self.wa.epoch_keep_s)
        self.last_frame_s = None
        self.last_decision_s = None
        self.last_remark_s = None
        self.new_chars = 0
        self.prefix = self.new_prefix()
        if ph.position_s > self.wa.epoch_keep_s:
            self.prefix.append(0.0, "(you joined while the video was already playing)")
        self._cancel(self._prewatch_task)
        self._prewatch_task = None
        self.strategy_used, self.strategy_reason = LIVE, ""
        self.save()

    def _restore_prefix(self) -> None:
        """After a restart: the log is rebuilt from the stored notes (a new epoch, one planned cache miss)."""
        self.prefix = self.new_prefix()
        keep_from = max(0.0, self.seen_until_s - self.wa.epoch_keep_s)
        for item in self.visible(
            kinds=[KIND_CAPTION, KIND_TRANSCRIPT, KIND_SCENE], since_s=keep_from
        ):
            self.prefix.append(item.start_s, line_of(item))
        self.log_from_s = keep_from
        self._fed = {
            (start, end) for start, end, _ in self.segments() if self.watched.contains(start, end)
        }
        self.cursor = self.position_s

    def _focus_transcript(self, ph: Playhead) -> None:
        """A seek: the speech-to-text job reads the new position first (its next piece is the one there)."""
        if ph.subject.media_id == self.video_id and self.d.jobs_focus is not None:
            self.d.jobs_focus(ph.subject.media_id, ph.reported_s)

    def _advance(self, ph: Playhead) -> None:
        """Move what the viewer has played. A seek (a report far from where playing would be) ends the played
        part and starts another; a part jumped over is skipped until the viewer plays it."""
        wa = self.wa
        if ph.rev != self.last_rev:
            if self.last_reported is not None:
                prev_pos, prev_at = self.last_reported
                expected = (
                    prev_pos if self.paused else prev_pos + max(0.0, ph.received_at - prev_at)
                )
                if abs(ph.reported_s - expected) > wa.seek_jump_s:
                    self.cursor = ph.reported_s
                    self._focus_transcript(ph)
            self.last_rev = ph.rev
            self.last_reported = (ph.reported_s, ph.received_at)
        self.paused = ph.subject.paused
        self.position_s = ph.position_s
        if self.cursor is None:
            self.cursor = ph.position_s
        if ph.position_s > self.cursor:
            self.watched.add(self.cursor, ph.position_s)
        self.cursor = ph.position_s
        self.seen_until_s = self.watched.end

    # -- the loop body

    async def tick(self) -> None:
        if not self.alive or self.state == OFF:
            return
        now = self.d.now()
        if self.state == QUIET_STATE and self.quiet_until is not None and now >= self.quiet_until:
            self.state, self.quiet_until = WATCHING, None
        if now - self.last_poll_at > self.wa.poll_idle_end_s:
            self.stop()
            return
        ph = self.playhead()
        if ph is None:
            self.have_tv = False
            if now - self.last_seen_tv_at > self.wa.session_idle_end_s:
                self.stop()
            return
        self.have_tv = True
        self.last_seen_tv_at = now
        self.title = self.title or ph.subject.title
        self.duration_s = ph.subject.duration_s or self.duration_s
        if ph.subject.context_key != self.subject_key:
            self._new_subject(ph)
        if self.prefix is None:
            self._restore_prefix()
        before = self.seen_until_s
        self._advance(ph)
        self._check_persona()
        self._resolve_strategy()
        self._resolve_transcript()
        self._take_tv_lines()
        self._feed_captions()
        self.heard = self.hear(self.position_s)
        if self.reloaded_at is not None and now - self.reloaded_at > self.wa.reload_notice_s:
            self.reloaded_at = None
            self.d.changed()
        self._release_scheduled(ph)
        self._maybe_frame()
        self._maybe_prewatch()
        self._maybe_decide()
        self._maybe_prime()
        if self.seen_until_s != before:
            self.save()

    # -- persona edits: a new version starts a new epoch

    def _check_persona(self) -> None:
        """A saved version takes effect at the next tick: the prompt, the voice and the traits of the new version."""
        current = self.d.personas.get(self.user, self.persona["id"])
        if current is None or current["version"] == self.persona_version:
            return
        previous = self.persona_version
        self.persona, self.persona_version = current, current["version"]
        self.reloaded_at, self.reloaded_from = self.d.now(), previous
        if self.prefix is not None:
            self.prefix.system = self.system_text()
            self.prefix.epoch += 1
        self.save()
        self.d.changed()

    # -- strategy

    def setting_strategy(self) -> str:
        return (
            self.strategy_setting
            or self.persona["strategy"]
            or self.d.settings.get(self.user)["strategy"]
        )

    def _resolve_strategy(self) -> None:
        wanted = self.setting_strategy()
        if wanted in (LIVE, PREWATCH):
            used, why = wanted, "chosen by you"
        else:
            alias = self.d.roles.resolve("talker", self.roles, self.persona["roles"]).alias
            result = self.d.prober.fresh(alias)
            used, why = choose_strategy(result, self.wa.live_ttft_ms)
            if result is None:
                self._start_probe()
        if (used, why) != (self.strategy_used, self.strategy_reason):
            self.strategy_used, self.strategy_reason = used, why
            self.save()
            self.d.changed()

    def _start_probe(self) -> None:
        if self._probe_task is not None and not self._probe_task.done():
            return
        wait = min(
            self.wa.probe_retry_max_s, self.wa.probe_retry_s * 2 ** max(0, self.probe_fails - 1)
        )
        if self.probe_fails and self.d.now() - self.probe_failed_at < wait:
            return
        resolved = self.d.roles.resolve("talker", self.roles, self.persona["roles"])

        async def probe() -> None:
            try:
                await self.d.prober.run(resolved, self.user, self.id)
                self.probe_fails = 0
            except (EngineBusy, BudgetExceeded, LLMError):
                self.probe_fails += 1
                self.probe_failed_at = self.d.now()
            finally:
                self.d.changed()

        self._probe_task = self._spawn(probe())

    def _maybe_prewatch(self) -> None:
        if self.strategy_used != PREWATCH or self.prewatch is None or not self.subject_key:
            return
        if self._prewatch_task is None or self._prewatch_task.done():
            job = self.prewatch.view(self.subject_key, self.depth_setting or DEPTH_GLANCE)
            if job is not None and job["state"] in ("done", "failed"):
                return
            self._prewatch_task = self._spawn(self.prewatch.run(self), kind="prewatch")

    def _resolve_transcript(self) -> None:
        """Ask the transcript resolver for this video once while it has no timed lines (its own retries pace it)."""
        if self.subject_kind != KIND_VIDEO or not self.video_id or self.segments():
            return
        now = self.d.now()
        if now < self._resolve_at or self._resolving():
            return
        self._resolve_at = now + self.wa.caption_retry_s
        self._resolve_task = self._spawn(
            self._resolve(self.video_id, self.subject_key), kind="transcript"
        )

    async def _resolve(self, video_id: str, subject: str) -> None:
        resolution = await self.d.sources.ensure(video_id, self.user, tv_playing=self.have_tv)
        if subject != self.subject_key:
            return
        self.transcript_row = {
            **self.d.sources.row(video_id),
            "state": resolution.state,
            "reason": resolution.reason,
        }
        if self.d.jobs_focus is not None:
            self.d.jobs_focus(video_id, self.position_s)
        self._segments_checked = -math.inf
        if self.segments():
            self.d.changed()

    # -- feeding the context

    def _log(self, start_s: float, text: str) -> None:
        if self.prefix is not None:
            self.prefix.append(start_s, text)
            self.new_chars += len(text)

    def _take_tv_lines(self) -> None:
        """Keep the subtitle lines the TV reported around the playhead (`film.subtitles_near`: `{t_s, text}`) of a
        film: with nothing stored for it they are what the persona hears. A time already kept stays as it is, and
        over `film_lines_max` lines the earliest times go."""
        if self.subject_kind != KIND_FILM:
            return
        latest = self.d.screens.latest(self.user, self.device_id)
        film = ((latest or {}).get("state") or {}).get("film") or {}
        for line in film.get("subtitles_near") or []:
            if not isinstance(line, dict):
                continue
            t_s, text = line.get("t_s"), line.get("text")
            if (
                isinstance(t_s, bool)
                or not isinstance(t_s, int | float)
                or not isinstance(text, str)
                or not text
            ):
                continue
            self._tv_lines.setdefault(float(t_s), text)
        keep = self.wa.film_lines_max
        if len(self._tv_lines) > keep:
            self._tv_lines = {t: self._tv_lines[t] for t in sorted(self._tv_lines)[-keep:]}

    def _feed_captions(self) -> None:
        """Every line the viewer has played through, once; the log only gets lines from `log_from_s` on."""
        for start, end, text in self.segments():
            if (start, end) in self._fed or not self.watched.contains(start, end):
                continue
            self._fed.add((start, end))
            self.d.ctx.add(self.subject_key, KIND_CAPTION, start, end, text, source=SOURCE_CAPTIONS)
            if start >= self.log_from_s:
                self._log(start, f"[{clock(start)}] {' '.join(text.split())}")

    def _maybe_frame(self) -> None:
        if not self.video_id or self.have_tv is False or self.paused:
            return
        if self.effective_depth() != DEPTH_GLANCE:
            return
        step = self.d.cfg.screens.frame_position_step_s
        position = math.floor(self.position_s / step) * step
        every = self.frame_interval_s()
        if self.last_frame_s is not None and 0 <= position - self.last_frame_s < every:
            return
        if any(t for t in self._tasks if getattr(t, "kind", "") == PURPOSE_FRAME and not t.done()):
            return
        self.last_frame_s = position
        self._spawn(self._describe_frame(position, self.subject_key), kind=PURPOSE_FRAME)

    async def _describe_frame(self, position: float, subject: str) -> None:
        state = self.frame_state(position)
        if state is None:
            return
        try:
            jpeg = await self.d.frames.frame(state)
        except (FrameUnavailable, YoutubeError):
            self._vision_failed()
            return
        import base64

        image = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        resolved = self.d.roles.resolve("watcher", self.roles, self.persona["roles"])
        messages = [
            {"role": "system", "content": FRAME_SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": FRAME_PROMPT},
                    {"type": "image_url", "image_url": {"url": image}},
                ],
            },
        ]
        try:
            got = await self.d.engine.call(
                resolved,
                messages,
                user=self.user,
                room_session_id=self.id,
                purpose=PURPOSE_FRAME,
                max_tokens=self.wa.vision_max_tokens,
                session_id=f"wa-frame-{self.id}",
            )
        except (EngineBusy, BudgetExceeded):
            self.last_frame_s = None
            return
        except LLMError:
            self._vision_failed()
            return
        text = clean_say(got.text, self.wa.frame_max_chars)
        if not text or subject != self.subject_key:
            return
        self.vision_failures = 0
        self.d.ctx.add(subject, KIND_SCENE, position, position, text, source=SOURCE_FRAME)
        if not any(a <= position < b for a, b in self.skipped):
            self._log(position, f"[{clock(position)}] (on screen) {text}")

    def frame_state(self, position: float) -> dict[str, Any] | None:
        """What the frame grabber needs. A film's address is only on the TV's latest state; with none, there is no picture."""
        if self.subject_kind == KIND_FILM:
            latest = self.d.screens.latest(self.user, self.device_id)
            film = (latest or {}).get("state", {}).get("film") or {}
            if film.get("id") != self.video_id or not film.get("stream_url"):
                return None
            return {"screen": "film", "film": dict(film), "position_s": position}
        return {"screen": "player", "video_id": self.video_id, "position_s": position}

    def _vision_failed(self) -> None:
        self.vision_failures += 1
        if self.vision_failures >= self.wa.vision_failures_max:
            self.vision_off = True

    # -- what the persona has to go on

    def visible(self, **kw):
        """The notes the viewer has lived through. The one reader (see `context.py`)."""
        return self.d.ctx.visible(self.subject_key, self.seen_until_s, skipped=self.skipped, **kw)

    def assembled_context(self) -> str:
        """Pre-watch prompts: the digests and facts so far, then the last minutes word for word."""
        wa = self.wa
        notes = self.visible(kinds=[KIND_DIGEST, KIND_FACT, KIND_KEY_MOMENT])
        recent = self.visible(
            kinds=[KIND_CAPTION, KIND_TRANSCRIPT, KIND_SCENE],
            since_s=max(0.0, self.seen_until_s - wa.epoch_keep_s),
        )
        lines = [line_of(i) for i in notes]
        body = "Summary of what has happened so far:\n" + ("\n".join(lines) if lines else NO_NOTES)
        body += "\n\nThe last minutes:\n" + (
            "\n".join(line_of(i) for i in recent) if recent else NO_NOTES
        )
        for a, b in self.skipped:
            body += "\n" + skipped_note(a, b)
        return LOG_HEADER + "\n" + body

    def messages(self, tail: str) -> tuple[list[dict[str, str]], int | None]:
        """The prompt of a call and the epoch it belongs to (live) or None (pre-watch)."""
        if self.strategy_used == LIVE and self.prefix is not None:
            return self.prefix.render(tail), self.prefix.epoch
        system = self.prefix.system if self.prefix else self.system_text()
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": self.assembled_context() + BOUNDARY + tail},
        ], None

    # -- deciding

    def _maybe_decide(self) -> None:
        wa = self.wa
        persona = self.persona
        self.gate_reason = decide_gate(
            state=self.state,
            position_s=self.position_s,
            last_remark_position_s=self.last_remark_s,
            cooldown_s=persona["cooldown_s"],
            last_decision_position_s=self.last_decision_s,
            decision_interval_s=wa.decision_interval_s,
            new_chars=self.new_chars,
            min_new_chars=wa.decision_min_new_chars,
            decision_running=self.decision_running,
            remarks_ok=self.d.budget.state(self.user).remarks_ok,
            engine_busy=self.d.engine.busy(self.user),
            video_paused=self.paused,
            heard_reason=None if self.heard.state == HEARD_READY else self.heard.reason,
        )
        if self.gate_reason is None and self.prefix is not None:
            self.decision_running = True
            self._spawn(self._decide(), kind=PURPOSE_DECISION)

    async def _decide(self) -> None:
        wa = self.wa
        try:
            assert self.prefix is not None
            position = self.position_s
            if self.strategy_used == LIVE and self.prefix.full():
                await self._roll_epoch()
            recent = self.d.utter.recent_remarks(self.id, RECENT_REMARKS)
            tail = DECISION_TAIL.format(
                position=clock(position),
                recent=" | ".join(recent) if recent else "none yet",
                max_chars=wa.remark_max_chars,
            )
            resolved = self.d.roles.resolve("talker", self.roles, self.persona["roles"])
            doc = None
            async with self._talker:
                for attempt in range(2):
                    messages, epoch = self.messages(
                        tail if attempt == 0 else tail + "\n\n" + REPAIR_TAIL
                    )
                    got = await self.d.engine.call(
                        resolved,
                        messages,
                        user=self.user,
                        room_session_id=self.id,
                        purpose=PURPOSE_DECISION,
                        max_tokens=wa.decision_max_tokens,
                        session_id=f"wa-{self.id}",
                        prefix_epoch=epoch,
                        json_mode=True,
                    )
                    doc = parse_json_object(got.text)
                    if doc is not None:
                        break
            self.last_decision_s = position
            self.new_chars = 0
            if doc is not None:
                self._handle_decision(doc, position)
        except (EngineBusy, BudgetExceeded):
            pass
        except LLMError as exc:
            log.warning("a watch-along decision failed: %s", type(exc).__name__)
        finally:
            self.decision_running = False
            self.d.changed()

    async def _roll_epoch(self) -> None:
        """The log is full: the older lines become one summary (one planned cache miss), the last minutes stay."""
        assert self.prefix is not None
        older = self.prefix.older_than(self.position_s, self.wa.epoch_keep_s)
        summary = None
        digests = self.visible(kinds=[KIND_DIGEST])
        if digests:
            summary = " ".join(i.text for i in digests)
        elif older and self.prewatch is not None:
            summary = await self.prewatch.compact(self, [text for _, text in older])
        self.prefix.roll(summary, self.position_s, self.wa.epoch_keep_s)

    def _handle_decision(self, doc: dict[str, Any], position: float) -> None:
        wa = self.wa
        if self.state != WATCHING:
            return
        say = clean_say(doc.get("say"), wa.remark_max_chars)
        interest = doc.get("interest")
        interest = (
            max(0.0, min(INTEREST_MAX, float(interest)))
            if isinstance(interest, int | float) and not isinstance(interest, bool)
            else 0.0
        )
        note = optional_text(doc.get("note"), NOTE_MAX)
        research = optional_text(doc.get("research"), wa.remark_max_chars)
        fact = optional_text(doc.get("fact_check"), wa.remark_max_chars)
        bar = threshold(
            self.persona["talkativeness"],
            self.talk_delta,
            self.bias,
            wa.threshold_high,
            wa.threshold_low,
        )
        if say and interest >= bar:
            self._schedule(
                say, KIND_REMARK, position, interest=interest, note=note, source=self.strategy_used
            )
            self.last_remark_s = position
        elif say:
            self.d.utter.add(
                self.user,
                self.id,
                ROLE_PERSONA,
                KIND_REMARK,
                say,
                STATE_DROPPED,
                source=self.strategy_used,
                persona_id=self.persona["id"],
                persona_version=self.persona_version,
                video_id=self.video_id,
                position_s=position,
                interest=interest,
                note=note,
                drop_reason=DROP_BELOW,
            )
        query = fact if fact and self.persona["research"]["fact_check"] else research
        if query and say and interest >= bar:
            self._start_research(query, position, reply_to=None, background=True)

    # -- scheduling and speech

    def _schedule(
        self,
        text: str,
        kind: str,
        position: float,
        *,
        interest: float | None = None,
        note: str | None = None,
        source: str = "",
        research_task_id: int | None = None,
        reply_to: int | None = None,
        immediate: bool = False,
    ) -> int | None:
        """Put a remark where it does not talk over the video: in a gap between spoken lines (only their timings
        are looked at), at once when the video is paused, as text when there is no gap in time."""
        wa = self.wa
        if self.state != WATCHING and reply_to is None:
            return None
        duration = speech_duration_s(text, wa.chars_per_s)
        speak_at: float | None
        drop: str | None = None
        if immediate or self.paused:
            speak_at = position
        elif not self.timings():
            speak_at = None
        else:
            speak_at = find_gap(
                self.timings(),
                position,
                duration,
                wa.gap_margin_s,
                min(wa.gap_wait_s, wa.late_max_s),
            )
            if speak_at is None and self.persona.get("no_gap_mode", NO_GAP_SPEAK) == NO_GAP_SPEAK:
                speak_at = position
            if speak_at is None:
                drop = DROP_NO_GAP_TEXT
        speech_on = self.d.voice.available()
        if speak_at is None:
            state = STATE_TEXT
        elif immediate and not speech_on:
            state = STATE_RELEASED
        else:
            state = STATE_SCHEDULED
        uid = self.d.utter.add(
            self.user,
            self.id,
            ROLE_PERSONA,
            kind,
            text,
            state,
            source=source,
            persona_id=self.persona["id"],
            persona_version=self.persona_version,
            video_id=self.video_id,
            position_s=position,
            interest=interest,
            note=note,
            speak_at=speak_at,
            expires=position + (ANSWER_EXPIRY_S if immediate else wa.late_max_s),
            speech_state=SPEECH_PENDING if speech_on and state != STATE_TEXT else SPEECH_NONE,
            research_task_id=research_task_id,
            reply_to=reply_to,
            drop_reason=drop if state == STATE_TEXT else None,
        )
        if speech_on and state != STATE_TEXT:
            self._spawn(self._speak(uid, text, publish=immediate), kind="speech")
        return uid

    async def _speak(self, uid: int, text: str, *, publish: bool = False) -> None:
        """Make the voice. An answer is published when its voice is ready (or has failed), so a page never meets an
        answer whose audio is still on its way."""
        try:
            audio = await self.d.voice.speak(
                text, self.persona["voice_id"], self.persona["language"]
            )
            self.d.speech_files.write(uid, audio)
            self.d.utter.set_speech(uid, SPEECH_READY)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("watch-along speech failed: %s", type(exc).__name__)
            self.d.utter.set_speech(uid, SPEECH_FAILED)
        if publish:
            self.d.utter.release(self.user, uid, STATE_RELEASED)

    def _release_scheduled(self, ph: Playhead) -> None:
        wa = self.wa
        for row in self.d.utter.scheduled(self.id):
            position = ph.position_s
            if self.state != WATCHING and row["kind"] != KIND_ANSWER:
                self.d.utter.release(
                    self.user, int(row["id"]), STATE_DROPPED, drop_reason=DROP_QUIET
                )
                continue
            if position > float(row["expires_position"]):
                self.d.utter.release(
                    self.user, int(row["id"]), STATE_DROPPED, drop_reason=DROP_LATE
                )
                continue
            if position + wa.release_lead_s < float(row["speak_at_position"]):
                continue
            waiting = (
                row["speech_state"] == SPEECH_PENDING
                and self.d.now() - float(row["at"]) < wa.speech_wait_s
            )
            if waiting:
                continue
            ready = row["speech_state"] in (SPEECH_READY, SPEECH_NONE)
            if (
                row["kind"] != KIND_ANSWER
                and row["reply_to"] is None
                and not self.paused
                and position > float(row["speak_at_position"]) + wa.release_lead_s
            ):
                # the voice made it wait: the planned gap may be gone, so look at the dialogue again
                gap = find_gap(
                    self.timings(),
                    position,
                    speech_duration_s(row["text"], wa.chars_per_s),
                    wa.gap_margin_s,
                    min(wa.gap_wait_s, wa.late_max_s),
                )
                if gap is None and self.persona.get("no_gap_mode", NO_GAP_SPEAK) == NO_GAP_SPEAK:
                    gap = position
                if gap is None:
                    self.d.utter.release(
                        self.user, int(row["id"]), STATE_TEXT, drop_reason=DROP_NO_GAP_TEXT
                    )
                    continue
                if gap > position + wa.release_lead_s:
                    self.d.utter.reschedule(int(row["id"]), gap)
                    continue
            self.d.utter.release(self.user, int(row["id"]), STATE_RELEASED if ready else STATE_TEXT)

    # -- prime

    def _maybe_prime(self) -> None:
        wa = self.wa
        if self.strategy_used != LIVE or self.prefix is None or wa.prime_min_new_chars <= 0:
            return
        if self.decision_running or self._talker.locked() or self.d.engine.busy(self.user):
            return
        logged = sum(len(t) for _, t in self.prefix.entries)
        if logged - self.last_prime_chars < wa.prime_min_new_chars:
            return
        resolved = self.d.roles.resolve("talker", self.roles, self.persona["roles"])
        result = self.d.prober.fresh(resolved.alias)
        if (
            result is None
            or not result.cache_capable
            or not self.d.budget.allows(self.user, ROLE_TALKER)
        ):
            return
        self.last_prime_chars = logged
        self._spawn(self._prime(resolved), kind=PURPOSE_PRIME)

    async def _prime(self, resolved) -> None:
        """Send the prefix with a one-word reply so the engine has already read the new lines when a question arrives."""
        assert self.prefix is not None
        try:
            async with self._talker:
                await self.d.engine.call(
                    resolved,
                    self.prefix.render(PRIME_TAIL),
                    user=self.user,
                    room_session_id=self.id,
                    purpose=PURPOSE_PRIME,
                    max_tokens=1,
                    session_id=f"wa-{self.id}",
                    prefix_epoch=self.prefix.epoch,
                )
        except (EngineBusy, BudgetExceeded, LLMError):
            return

    # -- research and fact-check remarks

    def _start_research(
        self, query: str, position: float, *, reply_to: int | None, background: bool
    ) -> None:
        if background and self.state != WATCHING:
            return
        allowance = self.persona["research"]["per_hour"]
        used = self.d.utter.count_since(self.id, KIND_RESEARCH, self.d.now() - 3600)
        pending = self.d.db.one(
            "SELECT COUNT(*) AS n FROM research_tasks WHERE user=? AND background=1 AND status IN ('queued','working')",
            [self.user],
        )
        if allowance <= 0 or used + (int(pending["n"]) if pending else 0) >= allowance:
            return
        try:
            accepted = self.d.research.submit(
                self.user,
                query,
                "quick",
                self.device_id,
                None,
                None,
                0,
                no_future=True,
                background=background,
            )
        except ResearchRefused:
            return
        self._spawn(
            self._await_research(int(accepted["id"]), query, position, reply_to), kind="research"
        )

    async def _await_research(
        self, task_id: int, query: str, position: float, reply_to: int | None
    ) -> None:
        wa = self.wa
        deadline = self.d.now() + self.d.cfg.research.timeout_s
        began = self.d.now()
        row = None
        while self.alive and self.d.now() < deadline:
            row = self.d.db.one("SELECT status, answer FROM research_tasks WHERE id=?", [task_id])
            if row is None or row["status"] in ("done", "failed", "cancelled"):
                break
            await asyncio.sleep(wa.research_poll_s)
        if row is None or row["status"] != "done" or not row["answer"]:
            return
        self.d.engine.record_research(self.user, self.id, self.d.now() - began)
        if self.state != WATCHING and reply_to is None:
            return
        try:
            spoken = json.loads(row["answer"]).get("spoken") or ""
        except ValueError:
            return
        say = await self._rewrite(spoken, position, urgent=reply_to is not None)
        if say:
            self._schedule(
                say,
                KIND_RESEARCH,
                self.position_s,
                source="research",
                research_task_id=task_id,
                reply_to=reply_to,
                immediate=reply_to is not None,
            )

    async def _rewrite(self, spoken: str, position: float, *, urgent: bool) -> str:
        """The persona says what the web check found, in its own voice, in a sentence or two."""
        resolved = self.d.roles.resolve("talker", self.roles, self.persona["roles"])
        tail = REWRITE_TAIL.format(
            position=clock(position), facts=spoken[: self.wa.answer_max_chars]
        )
        messages, epoch = self.messages(tail)
        try:
            got = await self.d.engine.call(
                resolved,
                messages,
                user=self.user,
                room_session_id=self.id,
                purpose=PURPOSE_REWRITE,
                max_tokens=self.wa.decision_max_tokens,
                priority=INTERACTIVE if urgent else BACKGROUND,
                session_id=f"wa-{self.id}",
                prefix_epoch=epoch,
                json_mode=True,
            )
        except (EngineBusy, BudgetExceeded, LLMError):
            return clean_say(spoken, self.wa.remark_max_chars)
        doc = parse_json_object(got.text)
        return clean_say(doc.get("say") if doc else got.text, self.wa.remark_max_chars)

    # -- questions

    def _position_at_onset(self, onset_ago_ms: float | None) -> float | None:
        """Where this video was when the viewer began to speak, or None when the TV did not show it then."""
        found = self.d.screens.onset_state(self.user, self.device_id, onset_ago_ms, "page")
        if found is None:
            return None
        subject = subject_of(found[0].state)
        if subject is None or subject.context_key != self.subject_key:
            return None
        return subject.position_s

    def ask(self, text: str, source: str, onset_ago_ms: float | None = None) -> dict[str, Any]:
        """Take a question. A short control phrase ("quiet", "more") is applied at once; anything else is answered
        from what the persona already knows, with one model call and no fetch first."""
        text = " ".join(text.split())
        command = session_command(text)
        if command:
            return self.control(command, from_text=text)
        asked_at = self._position_at_onset(onset_ago_ms)
        qid = self.d.utter.add(
            self.user,
            self.id,
            ROLE_VIEWER,
            KIND_QUESTION,
            text,
            STATE_SHOWN,
            source=source,
            video_id=self.video_id,
            position_s=self.position_s if asked_at is None else asked_at,
        )
        task = self._spawn(self._answer(qid, text, asked_at), kind="ask")
        self._ask_tasks.add(task)
        return {"id": qid, "command": None}

    def control(self, command: str, *, from_text: str = "") -> dict[str, Any]:
        wa = self.wa
        if command == QUIET:
            self.state = QUIET_STATE
            self.quiet_until = self.d.now() + wa.quiet_default_s
        elif command == MORE:
            self.state, self.quiet_until = WATCHING, None
            self.talk_delta = min(TALK_DELTA_LIMIT, self.talk_delta + wa.talk_step)
        elif command == LESS:
            self.talk_delta = max(-TALK_DELTA_LIMIT, self.talk_delta - wa.talk_step)
        self.save()
        qid = None
        if from_text:
            qid = self.d.utter.add(
                self.user,
                self.id,
                ROLE_VIEWER,
                KIND_QUESTION,
                from_text,
                STATE_SHOWN,
                source="text",
                video_id=self.video_id,
                position_s=self.position_s,
            )
            self.d.utter.add(
                self.user,
                self.id,
                ROLE_PERSONA,
                KIND_NOTE,
                SPOKEN_FORMS[command],
                STATE_SHOWN,
                persona_id=self.persona["id"],
                persona_version=self.persona_version,
                reply_to=qid,
                video_id=self.video_id,
                position_s=self.position_s,
            )
        self.d.changed()
        return {"id": qid, "command": command}

    async def _answer(self, qid: int, question: str, asked_at: float | None = None) -> None:
        wa = self.wa
        resolved = self.d.roles.resolve("talker", self.roles, self.persona["roles"])
        tail = (
            ASKED_AT_LINE.format(position=clock(asked_at)) if asked_at is not None else ""
        ) + ANSWER_TAIL.format(
            position=clock(self.position_s),
            question=json.dumps(question, ensure_ascii=False),
            max_chars=wa.answer_max_chars,
        )
        say, query = "", None
        try:
            messages, epoch = self.messages(tail)
            got = await self.d.engine.call(
                resolved,
                messages,
                user=self.user,
                room_session_id=self.id,
                purpose=PURPOSE_ANSWER,
                max_tokens=wa.answer_max_tokens,
                priority=INTERACTIVE,
                session_id=f"wa-{self.id}",
                prefix_epoch=epoch,
                json_mode=True,
            )
            doc = parse_json_object(got.text)
            say = clean_say(doc.get("say") if doc else got.text, wa.answer_max_chars)
            query = optional_text(doc.get("research"), wa.remark_max_chars) if doc else None
        except BudgetExceeded:
            say = BUDGET_USED_TEXT
        except (EngineBusy, LLMError) as exc:
            log.warning("a watch-along answer failed: %s", type(exc).__name__)
        if not say:
            say = "Sorry, I could not answer that just now."
            query = None
        speech_on = self.d.voice.available()
        uid = self.d.utter.add(
            self.user,
            self.id,
            ROLE_PERSONA,
            KIND_ANSWER,
            say,
            STATE_SCHEDULED if speech_on else STATE_RELEASED,
            source=self.strategy_used,
            persona_id=self.persona["id"],
            persona_version=self.persona_version,
            video_id=self.video_id,
            position_s=self.position_s,
            speak_at=self.position_s,
            expires=self.position_s + ANSWER_EXPIRY_S,
            speech_state=SPEECH_PENDING if speech_on else SPEECH_NONE,
            reply_to=qid,
        )
        if speech_on:
            self._spawn(self._speak(uid, say, publish=True), kind="speech")
        if query:
            self._start_research(query, self.position_s, reply_to=qid, background=False)

    # -- controls of the page

    def update(self, patch: dict[str, Any]) -> None:
        wa = self.wa
        if "state" in patch:
            if patch["state"] == QUIET_STATE:
                seconds = patch.get("quiet_s") or wa.quiet_default_s
                self.state = QUIET_STATE
                self.quiet_until = self.d.now() + min(int(seconds), wa.quiet_max_s)
            elif patch["state"] == WATCHING:
                self.state, self.quiet_until = WATCHING, None
        talk = patch.get("talk")
        if talk in (MORE, LESS):
            self.control(talk)
        if "depth" in patch:
            self.depth_setting = patch["depth"]
        if "strategy" in patch:
            self.strategy_setting = patch["strategy"]
        if "frame_s" in patch:
            self.frame_s = patch["frame_s"]
        self.save()
        self.d.changed()

    def stop(self) -> None:
        self.alive = False
        self.state = OFF
        for task in list(self._tasks):
            self._cancel(task)
        self.save()
        self.d.changed()

    # -- tasks

    def _spawn(self, coro, kind: str = ""):
        task = asyncio.create_task(self._guard(coro))
        task.kind = kind  # type: ignore[attr-defined]
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    @staticmethod
    async def _guard(coro) -> None:
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("a watch-along task failed")

    @staticmethod
    def _cancel(task: asyncio.Task | None) -> None:
        if task is not None and not task.done():
            task.cancel()

    async def settle(self) -> None:
        """Wait for the model calls and speech jobs now running (not the pre-watch loop, which waits for the video)."""
        while True:
            running = [t for t in self._tasks if t is not self._prewatch_task and not t.done()]
            if not running:
                return
            await asyncio.gather(*running, return_exceptions=True)

    # -- the view of a session

    def reload_notice(self) -> str | None:
        """'Updated to v3' for a few minutes after the persona changed mid-watch."""
        if self.reloaded_at is None or self.d.now() - self.reloaded_at > self.wa.reload_notice_s:
            return None
        return f"Updated to v{self.persona_version}"

    def rules_view(self) -> dict[str, str]:
        """How often the persona talks, in words: the same threshold and gap the gate uses."""
        p = self.persona
        bar = threshold(
            p["talkativeness"],
            self.talk_delta,
            self.bias,
            self.wa.threshold_high,
            self.wa.threshold_low,
        )
        return {"threshold": threshold_words(bar), "gap": gap_words(float(p["cooldown_s"]))}

    def heard_status(self) -> str:
        """The 2.4 status line: what is heard, from the remembered source of the lines and the playhead. Reads no
        database: the source is kept when the lines are loaded, the resolver's row once per run."""
        until = self.heard.heard_until_s
        if until is not None and self.heard.state == HEARD_PARTIAL:
            return catching_up_line(until, self.position_s)
        if until is not None and self._heard_source is not None:
            source, caption_kind, origin, lang = self._heard_source
            kind, which = heard_kind(source, caption_kind, origin)
            return heard_line(kind, which, lang, until)
        if self.video_id and not self._segments:
            if self._resolving() and self.have_tv:
                return TV_WAIT_LINE
            line = resolver_line(
                self.transcript_row.get("state"), self.transcript_row.get("reason")
            )
            if line:
                return line
        return self.heard.text

    def _resolving(self) -> bool:
        return self._resolve_task is not None and not self._resolve_task.done()

    def view(self) -> dict[str, Any]:
        budget = self.d.budget.state(self.user)
        job = (
            self.prewatch.view(self.subject_key, self.depth_setting or DEPTH_GLANCE)
            if self.prewatch is not None and self.subject_key
            else None
        )
        return {
            "id": self.id,
            "state": self.state,
            "quiet_until": self.quiet_until,
            "persona": {
                "id": self.persona["id"],
                "name": self.persona["name"],
                "version": self.persona_version,
                "notice": self.reload_notice(),
                "language": language_name(self.persona["language"]),
                "rules": self.rules_view(),
            },
            "heard": {
                "state": self.heard.state,
                "heard_until_s": self.heard.heard_until_s,
                "reason": self.heard.reason,
                "text": self.heard.text,
                "gate_text": gate_text(self.gate_reason),
                "line": self.heard_status(),
            },
            "video": {
                "id": self.video_id,
                "title": self.title,
                "position_s": round(self.position_s, 1),
            },
            "subject": {"kind": self.subject_kind, "title": self.title},
            "note": self.heard.text,
            "tv": self.have_tv,
            "seen_until_s": round(self.seen_until_s, 1),
            "skipped": self.skipped,
            "depth": {
                "setting": self.depth_setting
                or self.persona["depth"]
                or self.d.settings.get(self.user)["depth"],
                "effective": self.effective_depth(),
                "note": self.depth_note,
                "frame_s": self.frame_interval_s(),
            },
            "strategy": {
                "setting": self.setting_strategy(),
                "used": self.strategy_used,
                "why": self.strategy_reason,
            },
            "talk_delta": self.talk_delta,
            "gate": self.gate_reason,
            "budget": budget.view(),
            "busy_s": round(self.d.engine.busy_for_s(self.user), 1),
            "prewatch": job,
            "captions": bool(self._segments),
            "speech": self.d.voice.available(),
            "started_at": self.started_at,
        }
