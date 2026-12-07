"""One door for every model call of watch along: alias by role, the hourly budget, the busy back-off and a
`role_calls` row per call (queue wait, time to first token, cached tokens, cost)."""

from __future__ import annotations

import time
from typing import Any

from ..config import Config
from ..db import Database
from ..llm import BACKGROUND, LLMBusyError, LLMClient, LLMError, Measured
from ..userproviders import UserBudgetError, bind_call, unbind_call
from .budget import ROLE_RESEARCHER, Budget
from .roles import (
    CLOUD_FALLBACK_SUFFIX,
    CLOUD_MARK,
    LOCAL,
    SRC_PERSONA,
    SRC_SESSION,
    UNKNOWN,
    Resolved,
    Roles,
)

CLASS_CACHE_S = 300.0


class EngineBusy(RuntimeError):
    """The engine was busy; the caller pauses and does not try another engine."""


class EngineRefused(LLMError):
    """The alias is a cloud engine, or one the gateway does not list and nobody with authority named."""


class BudgetExceeded(RuntimeError):
    """The hour's engine time of this role is used."""


class Engine:
    def __init__(
        self,
        cfg: Config,
        db: Database,
        llm: LLMClient,
        roles: Roles,
        budget: Budget,
        clock=time.time,
    ):
        self.cfg, self.db, self.llm, self.roles, self.budget, self.clock = (
            cfg,
            db,
            llm,
            roles,
            budget,
            clock,
        )
        self._busy_until: dict[str, float] = {}
        self._classes: tuple[float, dict[str, str]] | None = None

    # -- busy

    def busy(self, user: str) -> bool:
        return self._busy_until.get(user, 0.0) > self.clock()

    def busy_for_s(self, user: str) -> float:
        return max(0.0, self._busy_until.get(user, 0.0) - self.clock())

    def note_busy(self, user: str) -> None:
        self._busy_until[user] = self.clock() + self.cfg.watchalong.busy_pause_s

    # -- engine class (local or cloud) as the gateway lists it

    async def class_of(self, alias: str) -> str:
        classes = await self._model_classes()
        bare = (
            alias.partition(":")[2] if alias.partition(":")[0] in self.cfg.llm.providers else alias
        )
        found = classes.get(bare)
        return found if found in (LOCAL, CLOUD_MARK) else UNKNOWN

    async def _model_classes(self) -> dict[str, str]:
        now = self.clock()
        if self._classes and now - self._classes[0] < CLASS_CACHE_S:
            return self._classes[1]
        provider = self.cfg.watchalong.provider or self.cfg.llm.default_provider
        found: dict[str, str] = {}
        try:
            found = await self.llm.list_model_classes(provider, self.cfg.models.timeout_s)
        except LLMError:
            found = (self._classes or (0.0, {}))[1]
        self._classes = (now, found)
        return found

    async def vet(self, resolved: Resolved) -> None:
        """Every call, from any source: never a cloud engine; a session or persona choice must be one the gateway
        lists (the server's own default and an admin's choice are trusted to be what they say)."""
        engine_class = await self.class_of(resolved.alias)
        if engine_class == CLOUD_MARK or resolved.alias.endswith(CLOUD_FALLBACK_SUFFIX):
            raise EngineRefused("watch along runs on local engines only")
        if engine_class == UNKNOWN and resolved.source in (SRC_SESSION, SRC_PERSONA):
            raise EngineRefused("the model gateway does not list that model")

    # -- the call

    async def call(
        self,
        resolved: Resolved,
        messages: list[dict[str, Any]],
        *,
        user: str,
        room_session_id: str = "",
        purpose: str,
        max_tokens: int,
        priority: int = BACKGROUND,
        session_id: str | None = None,
        prefix_epoch: int | None = None,
        json_mode: bool = False,
    ) -> Measured:
        await self.vet(resolved)
        if priority == BACKGROUND:
            if self.busy(user):
                raise EngineBusy("the engine is busy")
            if not self.budget.allows(user, resolved.role):
                raise BudgetExceeded(resolved.role)
        task = self.cfg.llm.route_task(
            "watchalong",
            self.cfg.llm.summary.model_copy(
                update={"model": resolved.alias, "fallback": [], "feature": resolved.feature}
            ),
        )
        tokens = bind_call(user, None)
        began = self.clock()
        try:
            got = await self.llm.stream_complete(
                task,
                messages,
                model=resolved.alias,
                max_tokens=max_tokens,
                priority=priority,
                feature=resolved.feature,
                session_id=session_id,
                json_mode=json_mode,
                deadline_s=self.cfg.watchalong.call_deadline_s,
            )
        except UserBudgetError:
            raise BudgetExceeded("the daily budget of model calls") from None
        except LLMBusyError:
            self._record(
                user, room_session_id, resolved, began, None, purpose, prefix_epoch, ok=False
            )
            self.note_busy(user)
            raise EngineBusy("the engine is busy") from None
        except LLMError:
            self._record(
                user, room_session_id, resolved, began, None, purpose, prefix_epoch, ok=False
            )
            raise
        finally:
            unbind_call(tokens)
        self._record(user, room_session_id, resolved, began, got, purpose, prefix_epoch, ok=True)
        if priority == BACKGROUND and got.queue_ms > self.cfg.watchalong.busy_queue_ms:
            self.note_busy(user)
        return got

    def _record(
        self,
        user: str,
        room_session_id: str,
        resolved: Resolved,
        began: float,
        got: Measured | None,
        purpose: str,
        prefix_epoch: int | None,
        *,
        ok: bool,
    ) -> None:
        total_ms = got.total_ms if got else max(0, int((self.clock() - began) * 1000))
        self.db.execute(
            "INSERT INTO role_calls(user,room_session_id,role,alias,at,queue_ms,ttft_ms,total_ms,prompt_tokens,"
            "cached_tokens,completion_tokens,cost,prefix_epoch,purpose,ok) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                user,
                room_session_id,
                resolved.role,
                got.alias if got else resolved.alias,
                self.clock(),
                got.queue_ms if got else None,
                got.ttft_ms if got else None,
                total_ms,
                got.prompt_tokens if got else 0,
                got.cached_tokens if got else 0,
                got.completion_tokens if got else 0,
                got.cost if got else None,
                prefix_epoch,
                purpose,
                int(ok),
            ],
        )

    def record_research(self, user: str, room_session_id: str, seconds: float) -> None:
        """The engine time of a research task a remark started, counted into the hour."""
        self.db.execute(
            "INSERT INTO role_calls(user,room_session_id,role,alias,at,total_ms,purpose) VALUES(?,?,?,?,?,?,?)",
            [
                user,
                room_session_id,
                ROLE_RESEARCHER,
                "research",
                self.clock(),
                int(seconds * 1000),
                "research",
            ],
        )
