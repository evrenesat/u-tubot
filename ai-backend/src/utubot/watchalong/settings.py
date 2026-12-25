"""The viewer's quick global settings for watch along: depth, strategy, picture interval and the hourly engine budget."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from .. import speed
from ..config import Config
from ..db import Database
from .personas import PersonaInvalid, clean_depth, clean_frame_s, clean_strategy

KEYS = ("depth", "strategy", "frame_s", "engine_s_per_hour")


class WatchSettings:
    def __init__(self, cfg: Config, db: Database, clock=time.time):
        self.cfg, self.db, self.clock = cfg, db, clock
        self.speed_of: Callable[[str], str] | None = None

    def analysis_speed(self, user: str) -> str:
        """The owner's `analysis_speed` (`balanced` when no lookup is wired)."""
        return speed.clean(self.speed_of(user)) if self.speed_of else speed.DEFAULT

    def defaults(self) -> dict[str, Any]:
        wa = self.cfg.watchalong
        return {
            "depth": "glance",
            "strategy": "auto",
            "frame_s": wa.glance_frame_s,
            "engine_s_per_hour": wa.engine_s_per_hour,
        }

    def get(self, user: str) -> dict[str, Any]:
        row = self.db.one("SELECT json FROM watch_settings WHERE user=?", [user])
        stored = json.loads(row["json"]) if row else {}
        return {**self.defaults(), **{k: v for k, v in stored.items() if k in KEYS}}

    def put(self, user: str, patch: Any) -> dict[str, Any]:
        if not isinstance(patch, dict) or set(patch) - set(KEYS):
            raise PersonaInvalid("settings are " + ", ".join(KEYS))
        wa = self.cfg.watchalong
        current = self.get(user)
        if "depth" in patch:
            current["depth"] = clean_depth(patch["depth"]) or "glance"
        if "strategy" in patch:
            current["strategy"] = clean_strategy(patch["strategy"]) or "auto"
        if "frame_s" in patch:
            current["frame_s"] = clean_frame_s(self.cfg, patch["frame_s"]) or wa.glance_frame_s
        if "engine_s_per_hour" in patch:
            value = patch["engine_s_per_hour"]
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value <= wa.engine_s_per_hour_max
            ):
                raise PersonaInvalid(
                    f"engine_s_per_hour is a whole number from 0 to {wa.engine_s_per_hour_max}"
                )
            current["engine_s_per_hour"] = value
        self.db.execute(
            "INSERT INTO watch_settings(user,json,updated_at) VALUES(?,?,?)"
            " ON CONFLICT(user) DO UPDATE SET json=excluded.json, updated_at=excluded.updated_at",
            [user, json.dumps(current), self.clock()],
        )
        return current
