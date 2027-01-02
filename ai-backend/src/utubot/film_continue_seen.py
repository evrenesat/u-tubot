"""Which Continue watching list each paired device last got, and which devices are behind.

Every fetch of ``GET /v1/films/continue`` by a paired device records the answer's ``seq`` and the fetch time
(``record``). ``behind`` names the devices whose stored ``seq`` is lower than the newest progress ``seq`` of their
user for longer than the wait and that were used since that change; a revoked token or a device not used since the
change is off and is not named. It never changes a progress row.
"""

from __future__ import annotations

from typing import Any

from .db import Database

SECONDS_PER_HOUR = 3600.0
MS_PER_S = 1000


def wait_ms(hours: float) -> int:
    """The wait in milliseconds, from the config's hours."""
    return int(hours * SECONDS_PER_HOUR * MS_PER_S)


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
