"""The engine time watch along may use in an hour, and what each level of use switches off.

Pre-watch stops first, then the picture depth drops, then remarks stop. A viewer's question always passes."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..config import Config
from ..db import Database
from .settings import WatchSettings

WINDOW_S = 3600.0
MS = 1000.0
ROLE_WATCHER = "watcher"
ROLE_PLANNER = "planner"
ROLE_TALKER = "talker"
ROLE_RESEARCHER = "researcher"


@dataclass
class BudgetState:
    limit_s: float
    used_s: float
    per_role_s: dict[str, float] = field(default_factory=dict)
    caps_s: dict[str, float] = field(default_factory=dict)
    prewatch_ok: bool = True
    pictures_ok: bool = True
    remarks_ok: bool = True

    def view(self) -> dict:
        return {
            "limit_s": round(self.limit_s, 1),
            "used_s": round(self.used_s, 1),
            "share": round(self.used_s / self.limit_s, 3) if self.limit_s else 1.0,
            "per_role_s": {k: round(v, 1) for k, v in self.per_role_s.items()},
            "caps_s": {k: round(v, 1) for k, v in self.caps_s.items()},
            "prewatch": self.prewatch_ok,
            "pictures": self.pictures_ok,
            "remarks": self.remarks_ok,
        }


class Budget:
    def __init__(self, cfg: Config, db: Database, settings: WatchSettings, clock=time.time):
        self.cfg, self.db, self.settings, self.clock = cfg, db, settings, clock

    def state(self, user: str) -> BudgetState:
        wa = self.cfg.watchalong
        limit = float(self.settings.get(user)["engine_s_per_hour"])
        rows = self.db.all(
            "SELECT role, COALESCE(SUM(total_ms),0) AS ms FROM role_calls WHERE user=? AND at>=? GROUP BY role",
            [user, self.clock() - WINDOW_S],
        )
        per_role = {r["role"]: float(r["ms"]) / MS for r in rows}
        used = sum(per_role.values())
        caps = {
            ROLE_WATCHER: limit * wa.shares.watcher,
            ROLE_PLANNER: limit * wa.shares.planner,
            ROLE_TALKER: limit * wa.shares.talker,
        }
        over = {role: per_role.get(role, 0.0) >= cap for role, cap in caps.items()}
        return BudgetState(
            limit,
            used,
            per_role,
            caps,
            prewatch_ok=limit > 0
            and not over[ROLE_PLANNER]
            and used < limit * wa.prewatch_stop_share,
            pictures_ok=limit > 0 and not over[ROLE_WATCHER] and used < limit * wa.depth_drop_share,
            remarks_ok=limit > 0 and not over[ROLE_TALKER] and used < limit,
        )

    def allows(self, user: str, role: str) -> bool:
        """Whether a background call of this role may start."""
        state = self.state(user)
        return {
            ROLE_WATCHER: state.pictures_ok,
            ROLE_PLANNER: state.prewatch_ok,
            ROLE_TALKER: state.remarks_ok,
        }.get(role, state.remarks_ok)
