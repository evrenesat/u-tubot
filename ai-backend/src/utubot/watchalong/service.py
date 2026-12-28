"""The watch-along service: sessions of the viewers, the loop that ticks them, and what the routes call."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any

from ..captions.parts import PartStore
from ..config import Config
from ..db import Database
from ..feature import median_p90
from ..transcribe import Transcription
from ..transcript_source import TranscriptSources
from .budget import Budget
from .context import ContextStore
from .deps import Deps
from .engine import Engine
from .personas import ALIAS_RE, ROLES, PersonaInvalid, PersonaStore
from .prewatch import PreWatch
from .probe import Prober
from .roles import ROLE_FEATURE, RoleError, Roles
from .session import OFF, QUIET_STATE, WATCHING, WatchSession
from .settings import WatchSettings
from .store import (
    SPEECH_READY,
    Utterances,
)
from .voices import ResearchSpeechEngine, SpeechFiles

log = logging.getLogger("utubot.watchalong")

HOUR_S = 3600.0
WEEK_S = 7 * 86400.0
PRUNE_EVERY_S = 3600.0
SCOPE_SESSION, SCOPE_PERSONA, SCOPE_SERVER = "session", "persona", "server"
SCOPES = (SCOPE_SESSION, SCOPE_PERSONA, SCOPE_SERVER)
FEEDBACK_GOOD, FEEDBACK_BAD, FEEDBACK_LATE = "good", "bad", "late"
FEEDBACK = (FEEDBACK_GOOD, FEEDBACK_BAD, FEEDBACK_LATE)
BIAS_LIMIT = 0.3


class WatchRefused(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class WatchAlongService:
    def __init__(
        self,
        cfg: Config,
        db: Database,
        auth,
        llm,
        screens,
        frames,
        transcripts,
        research,
        transcription: Transcription,
        clock=time.time,
    ):
        self.cfg, self.db, self.auth = cfg, db, auth
        self.research = research
        self.sessions: dict[str, WatchSession] = {}
        self._loop_task: asyncio.Task | None = None
        self._changed = asyncio.Event()
        self.rev = 0
        self._last_prune = 0.0
        self._probe_tasks: set[asyncio.Task] = set()
        settings = WatchSettings(cfg, db, clock)
        settings.speed_of = auth.analysis_speed
        roles = Roles(cfg, llm.features)
        budget = Budget(cfg, db, settings, clock)
        engine = Engine(cfg, db, llm, roles, budget, clock)
        self.deps = Deps(
            cfg=cfg,
            db=db,
            ctx=ContextStore(db, clock),
            personas=PersonaStore(cfg, db, clock),
            roles=roles,
            engine=engine,
            budget=budget,
            settings=settings,
            prober=Prober(cfg, db, engine, clock),
            utter=Utterances(db, clock, self.changed),
            voice=ResearchSpeechEngine(cfg, research),
            speech_files=SpeechFiles(cfg),
            screens=screens,
            frames=frames,
            transcripts=transcripts,
            sources=TranscriptSources(cfg, db, transcripts, transcription, clock),
            jobs_focus=transcription.jobs.set_focus,
            jobs_active=transcription.jobs.transcript_active,
            parts=PartStore(db),
            research=research,
            changed=self.changed,
            clock=clock,
        )
        self.prewatch = PreWatch(self.deps)

    @property
    def enabled(self) -> bool:
        return self.cfg.watchalong.enabled

    def set_clock(self, clock) -> None:
        """Every part reads the time through this one place (tests move it)."""
        d = self.deps
        for part in (d.ctx, d.personas, d.settings, d.budget, d.engine, d.prober, d.utter):
            part.clock = clock
        d.clock = clock

    # -- notification

    def changed(self) -> None:
        self.rev += 1
        event, self._changed = self._changed, asyncio.Event()
        event.set()

    # -- lifecycle

    def start(self) -> None:
        if not self.enabled or self._loop_task is not None:
            return
        self.restore()
        self._loop_task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        task, self._loop_task = self._loop_task, None
        if task is not None:
            task.cancel()
        for sess in self.sessions.values():
            for t in list(sess._tasks):
                t.cancel()
        for t in list(self._probe_tasks):
            t.cancel()
        await asyncio.gather(
            *([task] if task else []),
            *self._probe_tasks,
            *(t for s in self.sessions.values() for t in s._tasks),
            return_exceptions=True,
        )
        self.sessions.clear()

    def restore(self) -> None:
        """Sessions that were running when the server stopped keep running (state, position and skipped parts are stored)."""
        for row in self.db.all(
            "SELECT * FROM room_sessions WHERE ended_at IS NULL AND state<>?", [OFF]
        ):
            persona = self.deps.personas.get(row["user"], row["persona_id"])
            if persona is None:
                continue
            sess = WatchSession(self.deps, row, persona)
            sess.prewatch = self.prewatch
            self.sessions[row["user"]] = sess

    async def _loop(self) -> None:
        wa = self.cfg.watchalong
        while True:
            for sess in list(self.sessions.values()):
                try:
                    await sess.tick()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("a watch-along tick failed")
            self.prune()
            await asyncio.sleep(wa.tick_s)

    async def tick_all(self) -> None:
        for sess in list(self.sessions.values()):
            await sess.tick()

    def prune(self) -> None:
        now = self.deps.now()
        if now - self._last_prune < PRUNE_EVERY_S:
            return
        self._last_prune = now
        cutoff = now - self.cfg.watchalong.keep_days * 86400
        for uid in self.deps.utter.prune(self.cfg.watchalong.keep_days):
            self.deps.speech_files.remove(uid)
        for subject in self.deps.ctx.sweep(cutoff):
            self.db.execute("DELETE FROM prewatch_jobs WHERE subject_key=?", [subject])
        self.db.execute("DELETE FROM role_calls WHERE at < ?", [cutoff])
        self.db.execute(
            "DELETE FROM room_sessions WHERE ended_at IS NOT NULL AND ended_at < ?", [cutoff]
        )
        self.db.execute("DELETE FROM prewatch_jobs WHERE updated_at < ?", [cutoff])

    # -- sessions

    def session_of(self, user: str) -> WatchSession | None:
        sess = self.sessions.get(user)
        return sess if sess and sess.alive else None

    def start_session(self, user: str, body: dict[str, Any], device: str | None) -> dict[str, Any]:
        d = self.deps
        persona = d.personas.get(user, str(body.get("persona") or ""))
        if persona is None or persona["archived"]:
            raise WatchRefused(404, "no such persona")
        patch = self._checked_overrides(body)
        old = self.session_of(user)
        if old is not None:
            old.stop()
        now = d.now()
        sid = uuid.uuid4().hex[:12]
        d.db.execute(
            "INSERT INTO room_sessions(id,user,persona_id,persona_version,device_id,state,depth,strategy,frame_s,"
            "started_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            [
                sid,
                user,
                persona["id"],
                persona["version"],
                device,
                WATCHING,
                patch.get("depth", ""),
                patch.get("strategy", ""),
                patch.get("frame_s", 0),
                now,
            ],
        )
        row = d.db.one("SELECT * FROM room_sessions WHERE id=?", [sid])
        sess = WatchSession(d, row, persona)
        sess.prewatch = self.prewatch
        self.sessions[user] = sess
        self.changed()
        return sess.view()

    def _checked_overrides(self, body: dict[str, Any]) -> dict[str, Any]:
        from .personas import clean_depth, clean_frame_s, clean_strategy

        out: dict[str, Any] = {}
        try:
            if "depth" in body:
                out["depth"] = clean_depth(body["depth"])
            if "strategy" in body:
                out["strategy"] = clean_strategy(body["strategy"])
            if "frame_s" in body:
                out["frame_s"] = clean_frame_s(self.cfg, body["frame_s"])
        except PersonaInvalid as exc:
            raise WatchRefused(400, str(exc)) from None
        return out

    def update_session(self, user: str, body: dict[str, Any]) -> dict[str, Any]:
        sess = self.session_of(user)
        if sess is None:
            raise WatchRefused(409, "no watch-along session is running")
        patch = self._checked_overrides(body)
        wa = self.cfg.watchalong
        state = body.get("state")
        if state is not None and state not in (WATCHING, QUIET_STATE):
            raise WatchRefused(400, "state is watching or quiet")
        if "quiet_s" in body:
            quiet = body["quiet_s"]
            if (
                isinstance(quiet, bool)
                or not isinstance(quiet, int)
                or not 1 <= quiet <= wa.quiet_max_s
            ):
                raise WatchRefused(
                    400, f"quiet_s is a number of seconds from 1 to {wa.quiet_max_s}"
                )
            patch["quiet_s"] = quiet
        if state is not None:
            patch["state"] = state
        talk = body.get("talk")
        if talk is not None:
            if talk not in ("more", "less"):
                raise WatchRefused(400, "talk is more or less")
            patch["talk"] = talk
        sess.update(patch)
        return sess.view()

    def stop_session(self, user: str) -> bool:
        sess = self.session_of(user)
        if sess is None:
            return False
        sess.stop()
        return True

    def status(self, user: str) -> dict[str, Any]:
        sess = self.session_of(user)
        return {
            "enabled": True,
            "session": sess.view() if sess else None,
            "settings": self.deps.settings.get(user),
            "budget": self.deps.budget.state(user).view(),
        }

    # -- events

    def _current_session_id(self, user: str) -> str | None:
        sess = self.sessions.get(user)
        if sess is not None:
            return sess.id
        row = self.db.one(
            "SELECT id FROM room_sessions WHERE user=? ORDER BY started_at DESC LIMIT 1", [user]
        )
        return row["id"] if row else None

    async def events(
        self, user: str, after: int, have: int | None, wait_s: float, disconnected
    ) -> dict[str, Any]:
        wa = self.cfg.watchalong
        sid = self._current_session_id(user)
        deadline = time.monotonic() + wait_s
        while True:
            items = self.deps.utter.since(user, sid, after, wa.events_page_max) if sid else []
            if items or (have is not None and have != self.rev):
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0 or await disconnected():
                break
            waiter = self._changed
            try:
                await asyncio.wait_for(waiter.wait(), timeout=min(remaining, 1.0))
            except TimeoutError:
                pass
        sess = self.session_of(user)
        if sess is not None:
            sess.last_poll_at = self.deps.now()
        return {
            "rev": self.rev,
            "items": items,
            "last": max([after] + [i["seq"] for i in items if i["seq"] is not None]),
            "session": sess.view() if sess else None,
        }

    # -- questions and feedback

    def ask(
        self, user: str, text: str, source: str, onset_ago_ms: float | None = None
    ) -> dict[str, Any]:
        sess = self.session_of(user)
        if sess is None:
            raise WatchRefused(409, "no watch-along session is running")
        wa = self.cfg.watchalong
        text = text.strip()
        if not text:
            raise WatchRefused(400, "the question is empty")
        if len(text) > wa.ask_max_chars:
            raise WatchRefused(400, "the question is too long")
        if source not in ("voice", "text"):
            raise WatchRefused(400, "source is voice or text")
        if self.deps.utter.active_questions(sess.id) >= wa.ask_max_active:
            raise WatchRefused(429, "the persona is still answering your earlier questions")
        return sess.ask(text, source, onset_ago_ms)

    def speech_of(self, user: str, utterance_id: int) -> bytes | None:
        row = self.deps.utter.get(user, utterance_id)
        if row is None or row["speech_state"] != SPEECH_READY:
            return None
        return self.deps.speech_files.read(utterance_id)

    def feedback(self, user: str, utterance_id: int, value: str) -> bool:
        if value not in FEEDBACK:
            raise WatchRefused(400, "feedback is good, bad or late")
        if not self.deps.utter.set_feedback(user, utterance_id, value):
            return False
        sess = self.session_of(user)
        if sess is not None:
            if value in (FEEDBACK_BAD, FEEDBACK_LATE):
                sess.bias = min(BIAS_LIMIT, sess.bias + self.cfg.watchalong.bias_step)
            elif value == FEEDBACK_GOOD:
                sess.bias = max(-BIAS_LIMIT, sess.bias - self.cfg.watchalong.bias_step)
            else:
                return True
            sess.save()
        return True

    # -- roles

    def _role_stats(self, user: str, role: str) -> dict[str, Any]:
        now = self.deps.now()
        rows = self.db.all(
            "SELECT at,total_ms,ttft_ms,queue_ms,prompt_tokens,cached_tokens,completion_tokens,cost,ok FROM role_calls"
            " WHERE user=? AND role=? AND at>=?",
            [user, role, now - WEEK_S],
        )
        hour = [r for r in rows if r["at"] >= now - HOUR_S]
        good = [r for r in hour if r["ok"]]
        med, p90 = median_p90([float(r["total_ms"]) for r in good])
        ttft, _ = median_p90([float(r["ttft_ms"]) for r in good if r["ttft_ms"] is not None])
        queue, _ = median_p90([float(r["queue_ms"]) for r in good if r["queue_ms"] is not None])
        prompt = sum(r["prompt_tokens"] for r in good)
        cached = sum(r["cached_tokens"] for r in good)

        def money(subset) -> float | None:
            costs = [r["cost"] for r in subset if r["cost"] is not None]
            return round(sum(costs), 6) if costs else None

        return {
            "calls": len(hour),
            "failed": len(hour) - len(good),
            "median_ms": round(med) if med is not None else None,
            "p90_ms": round(p90) if p90 is not None else None,
            "ttft_ms": round(ttft) if ttft is not None else None,
            "queue_ms": round(queue) if queue is not None else None,
            "cache_share": round(min(1.0, cached / prompt), 3) if prompt else None,
            "tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in good),
            "engine_s": round(sum(r["total_ms"] for r in hour) / 1000, 1),
            "cost_hour": money(hour),
            "cost_week": money(rows),
        }

    async def roles_view(self, user: str) -> dict[str, Any]:
        d = self.deps
        sess = self.session_of(user)
        persona = sess.persona["roles"] if sess else {}
        out = []
        for role in ROLES:
            resolved = d.roles.resolve(role, sess.roles if sess else None, persona)
            probe = d.prober.stored(resolved.alias) if role == "talker" else None
            out.append(
                {
                    "role": role,
                    "feature": ROLE_FEATURE[role],
                    "alias": resolved.alias,
                    "source": resolved.source,
                    "class": await d.engine.class_of(resolved.alias),
                    "default": d.roles.configured(role),
                    "probe": probe.view() if probe else None,
                    **self._role_stats(user, role),
                }
            )
        rc = self.cfg.research
        return {
            "roles": out,
            "tts": {
                "available": d.voice.available(),
                "model": rc.tts_model if d.voice.available() else None,
            },
            "budget": d.budget.state(user).view(),
        }

    async def vet_roles(self, roles: Any) -> None:
        """A model alias a persona or a session names must be a local engine the gateway lists."""
        if not isinstance(roles, dict):
            return
        for alias in roles.values():
            if not isinstance(alias, str) or not alias:
                continue
            engine_class = await self.deps.engine.class_of(self.deps.roles.qualify(alias))
            try:
                Roles.refuse_cloud(alias, engine_class)
            except RoleError as exc:
                raise WatchRefused(403, str(exc)) from None
            if engine_class == "unknown":
                raise WatchRefused(400, "the model gateway does not list that model")

    async def set_role(
        self, user: str, role: str, alias: str, scope: str, admin: bool, confirm: bool = False
    ) -> dict[str, Any]:
        if role not in ROLES:
            raise WatchRefused(404, "no such role")
        if confirm is not True:
            raise WatchRefused(
                400, "a model switch needs confirm=true: say yes to the change first"
            )
        if scope not in SCOPES:
            raise WatchRefused(400, "scope is session, persona or server")
        if scope == SCOPE_SERVER and not admin:
            raise WatchRefused(403, "only an admin sets the server default")
        if alias and not ALIAS_RE.fullmatch(alias):
            raise WatchRefused(400, "alias is a model name")
        if alias:
            await self.vet_roles({role: alias})
        sess = self.session_of(user)
        if scope == SCOPE_SESSION:
            if sess is None:
                raise WatchRefused(409, "no watch-along session is running")
            if alias:
                sess.roles[role] = alias
            else:
                sess.roles.pop(role, None)
            sess.save()
        elif scope == SCOPE_PERSONA:
            if sess is None:
                raise WatchRefused(409, "no watch-along session is running")
            roles = dict(sess.persona["roles"])
            if alias:
                roles[role] = alias
            else:
                roles.pop(role, None)
            self.deps.personas.update(user, sess.persona["id"], {"roles": roles})
        else:
            if alias:
                self.deps.roles.admin_set(role, alias, user)
            else:
                self.deps.roles.admin_reset(role, user)
        self.changed()
        return await self.roles_view(user)

    def start_probe(self, user: str) -> dict[str, Any]:
        sess = self.session_of(user)
        persona = sess.persona["roles"] if sess else {}
        resolved = self.deps.roles.resolve("talker", sess.roles if sess else None, persona)

        async def run() -> None:
            try:
                await self.deps.prober.run(resolved, user, sess.id if sess else "")
            except Exception as exc:
                log.warning("a watch-along probe failed: %s", type(exc).__name__)
            finally:
                self.changed()

        task = asyncio.create_task(run())
        self._probe_tasks.add(task)
        task.add_done_callback(self._probe_tasks.discard)
        return {"alias": resolved.alias}

    async def settle(self) -> None:
        """Wait for model calls and speech now running (tests)."""
        while True:
            for sess in list(self.sessions.values()):
                await sess.settle()
            running = [t for t in self._probe_tasks if not t.done()]
            if not running:
                return
            await asyncio.gather(*running, return_exceptions=True)
