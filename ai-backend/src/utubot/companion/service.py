"""The companion service: the object the app and the routes share (ai/COMPANION_PLAN.md, section 6).

It holds the store (the database side of the bus), the skill registry, and the runner (the loop that
moves tasks forward). The app builds it once in :func:`build_services` and starts its runner in the
app lifespan.
"""

from __future__ import annotations

from typing import Any

from ..inbox import KIND_ANSWER
from .runner import CompanionRunner
from .skills import REGISTRY
from .store import CompanionStore


class CompanionService:
    def __init__(self, cfg, db: Any, auth: Any, llm: Any, inbox: Any):
        self.cfg = cfg
        self.db = db
        self.auth = auth
        self.llm = llm
        self.inbox = inbox
        self.registry = REGISTRY
        self.store = CompanionStore(cfg.companion, db, self.registry)
        self.runner = CompanionRunner(self)

    def start(self) -> None:
        self.runner.start()

    async def stop(self) -> None:
        await self.runner.stop()
