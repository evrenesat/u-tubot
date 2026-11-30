"""The companion task lane (ai/COMPANION_PLAN.md, checkpoints 1 and 2).

A durable task bus between phone, TV and the backend: tasks are stored in the backend database, each
device reads the events for itself from its own cursor, and a message sent twice has one effect. A
skill model sits on top of it ("What am I seeing?", and later "Ask about this", research, ...). See
``transition.py`` (the state machine), ``store.py`` (the bus and the transactional outbox),
``runner.py`` (the loop that moves tasks forward) and ``routes.py`` (the HTTP surface).
"""

from __future__ import annotations

from . import models
from .context import build_snapshot
from .routes import install_companion_routes
from .service import CompanionService
from .skills import REGISTRY, SkillRegistry
from .store import CompanionStore
from .transition import RunSpec, TaskState, transition

__all__ = [
    "models",
    "build_snapshot",
    "CompanionService",
    "install_companion_routes",
    "REGISTRY",
    "SkillRegistry",
    "CompanionStore",
    "RunSpec",
    "TaskState",
    "transition",
]
