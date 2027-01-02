"""Which Continue watching list each paired device last got, and which devices are behind.

Every fetch of ``GET /v1/films/continue`` by a paired device records the answer's ``seq`` and the fetch time
(``record``). ``behind`` names the devices whose stored ``seq`` is lower than the newest progress ``seq`` of their
user for longer than the wait and that were used since that change; a revoked token or a device not used since the
change is off and is not named. ``consistency_findings`` turns those devices into findings with a plain sentence,
and ``ConsistencyCheck`` runs that daily for every active user's devices. It never changes a progress row.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from typing import Any

from .db import Database

log = logging.getLogger(__name__)

SECONDS_PER_MINUTE = 60.0
SECONDS_PER_HOUR = 3600.0
SECONDS_PER_DAY = 86400.0
MS_PER_S = 1000


def wait_ms(hours: float) -> int:
    """The wait in milliseconds, from the config's hours."""
    return int(hours * SECONDS_PER_HOUR * MS_PER_S)


def describe_age(age_ms: int) -> str:
    """The age of a device's last fetch in plain words, matching the admin Services page."""
    seconds = max(0, int(age_ms / MS_PER_S))
    if seconds < SECONDS_PER_MINUTE:
        return "just now"
    if seconds < SECONDS_PER_HOUR:
        return f"{round(seconds / SECONDS_PER_MINUTE)} min ago"
    if seconds < SECONDS_PER_DAY:
        hours = round(seconds / SECONDS_PER_HOUR)
        return f"{hours} hour ago" if hours == 1 else f"{hours} hours ago"
    days = round(seconds / SECONDS_PER_DAY)
    return f"{days} day ago" if days == 1 else f"{days} days ago"


def finding_message(entry: dict[str, Any]) -> str:
    """One plain sentence naming the device, its missed changes and how long since its last fetch."""
    missed = int(entry["missed"])
    changes = "change" if missed == 1 else "changes"
    return (
        f"TV {entry['device']} shows a list from {describe_age(entry['age_ms'])}, "
        f"missing {missed} {changes}."
    )


def record(db: Database, user: str, device_id: str, seq: int, now_ms: int) -> None:
    """Store the seq a paired device was just given and the time of this fetch (a 304 counts too)."""
    db.execute(
        "INSERT INTO film_continue_seen(user, device_id, seq, at_ms) VALUES(?,?,?,?)"
        " ON CONFLICT(user, device_id) DO UPDATE SET seq=excluded.seq, at_ms=excluded.at_ms",
        [user, device_id, seq, now_ms],
    )


def behind(db: Database, now_ms: int, after_ms: int) -> list[dict[str, Any]]:
    """The devices that have stayed behind longer than ``after_ms``: name, age of their last fetch and missed changes.

    A device is behind when its stored seq is below its user's newest progress seq, the newest progress change is
    older than ``after_ms``, and the device token still exists and was used since that change (``last_used`` is
    seconds; the change is in ms). A revoked token or a device not used since the change is off.
    """
    tops = db.all(
        "SELECT p.user AS user, p.seq AS top_seq, MAX(p.updated_ms) AS changed_ms"
        " FROM film_progress p"
        " JOIN (SELECT user, MAX(seq) AS top_seq FROM film_progress GROUP BY user) top"
        " ON top.user=p.user AND top.top_seq=p.seq"
        " GROUP BY p.user"
    )
    out: list[dict[str, Any]] = []
    for top in tops:
        user = top["user"]
        top_seq = int(top["top_seq"])
        changed_ms = int(top["changed_ms"] or 0)
        if top_seq <= 0 or now_ms - changed_ms <= after_ms:
            continue
        rows = db.all(
            "SELECT s.device_id, t.device AS name, s.seq AS seen_seq, s.at_ms AS seen_at_ms,"
            " t.last_used AS last_used FROM film_continue_seen s"
            " JOIN device_tokens t ON t.id=s.device_id AND t.user=s.user"
            " WHERE s.user=? AND s.seq<?",
            [user, top_seq],
        )
        for row in rows:
            last_used = row["last_used"]
            if last_used is None or float(last_used) * MS_PER_S < changed_ms:
                continue
            out.append(
                {
                    "user": user,
                    "device_id": row["device_id"],
                    "device": row["name"],
                    "age_ms": max(0, now_ms - int(row["seen_at_ms"])),
                    "missed": top_seq - int(row["seen_seq"]),
                }
            )
    out.sort(key=lambda entry: (-entry["age_ms"], entry["device"], entry["device_id"]))
    return out


def consistency_findings(
    db: Database, now_ms: int, after_ms: int, users: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """One finding per device behind the newest progress beyond ``after_ms``, from ``behind``.

    Each finding keeps the device's fields (`user`, `device_id`, `device`, `age_ms`, `missed`) and adds a plain
    `message` naming the device, its missed changes and the age of its last fetch. With ``users`` only those
    active accounts are reported; without it every account with progress rows is checked. No finding when all
    devices are within the wait.
    """
    active = None if users is None else set(users)
    out: list[dict[str, Any]] = []
    for entry in behind(db, now_ms, after_ms):
        if active is not None and entry["user"] not in active:
            continue
        out.append({**entry, "message": finding_message(entry)})
    return out


def check_consistency(svc: Any, now_ms: int | None = None) -> list[dict[str, Any]]:
    """Run the consistency check now for every active user's devices, log each finding and return them."""
    now = int(time.time() * MS_PER_S) if now_ms is None else now_ms
    after_ms = wait_ms(svc.cfg.films.continue_seen_wait_hours)
    found = consistency_findings(svc.db, now, after_ms, svc.auth.user_names())
    for entry in found:
        log.warning("continue consistency: %s", entry["message"])
    return found


class ConsistencyCheck:
    """The daily job's check: runs ``check_consistency`` at most once per ``[films] continue_seen_check_s``."""

    def __init__(self, svc: Any):
        self.svc = svc
        self._last_s: float | None = None

    def due(self, now_s: float) -> bool:
        """Whether the configured check interval has passed since the last run (a first run is due at once)."""
        if self._last_s is None:
            return True
        return now_s - self._last_s >= self.svc.cfg.films.continue_seen_check_s

    def run(self, now_ms: int | None = None) -> list[dict[str, Any]]:
        """Run the check and mark it done for the interval; returns the findings."""
        now = int(time.time() * MS_PER_S) if now_ms is None else now_ms
        self._last_s = now / MS_PER_S
        return check_consistency(self.svc, now_ms=now)
