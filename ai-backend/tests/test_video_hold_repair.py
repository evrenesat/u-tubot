"""Holds written by the old false "unavailable" fault are dropped when the database opens."""

from __future__ import annotations

import time

from utubot.db import Database


def test_failed_unavailable_holds_are_dropped_on_open_and_other_holds_stay(tmp_path):
    path = tmp_path / "t.sqlite"
    db = Database(path)
    until = time.time() + 900
    for video, kind, reason in (
        ("aaaaaaaaaaa", "failed", "unavailable"),
        ("bbbbbbbbbbb", "failed", "private"),
        ("ccccccccccc", "delayed", "unavailable"),
    ):
        db.execute(
            "INSERT INTO video_holds(video_id,kind,reason,until) VALUES(?,?,?,?)",
            [video, kind, reason, until],
        )
    db.close()
    again = Database(path)
    kept = {row["video_id"] for row in again.all("SELECT video_id FROM video_holds")}
    assert kept == {"bbbbbbbbbbb", "ccccccccccc"}
