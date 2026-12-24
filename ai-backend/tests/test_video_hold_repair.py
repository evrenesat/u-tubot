"""Holds written by the old false "unavailable" fault are dropped once, when the database first opens."""

from __future__ import annotations

import time

from utubot.db import Database

HOLDS = (
    ("aaaaaaaaaaa", "failed", "unavailable"),
    ("bbbbbbbbbbb", "failed", "private"),
    ("ccccccccccc", "delayed", "unavailable"),
)


def put_holds(db: Database, until: float) -> None:
    for video, kind, reason in HOLDS:
        db.execute(
            "INSERT OR REPLACE INTO video_holds(video_id,kind,reason,until) VALUES(?,?,?,?)",
            [video, kind, reason, until],
        )


def held(db: Database) -> set[str]:
    return {row["video_id"] for row in db.all("SELECT video_id FROM video_holds")}


def test_failed_unavailable_holds_are_dropped_once_and_other_holds_stay(tmp_path):
    path = tmp_path / "t.sqlite"
    db = Database(path)
    db.execute("DELETE FROM migrations_done")
    put_holds(db, time.time() + 900)
    db.close()

    again = Database(path)
    assert held(again) == {"bbbbbbbbbbb", "ccccccccccc"}
    put_holds(again, time.time() + 900)
    again.close()

    third = Database(path)
    assert held(third) == {"aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"}, (
        "a true hold survives the next opening"
    )
