"""Which device last got which Continue watching list and which devices are behind (UTB-4049)."""

from __future__ import annotations

import time

from tests.test_voice_api import as_device, pair_device
from utubot.db import Database
from utubot.film_continue_seen import behind, record, wait_ms

NOW_MS = 1_800_000_000_000
WAIT_HOURS = 24
WAIT_MS = wait_ms(WAIT_HOURS)
HOUR_MS = 3_600_000


def make_db() -> Database:
    return Database(":memory:")


def device(db: Database, device_id: str, user: str, name: str, last_used_ms: int | None) -> None:
    last_used = None if last_used_ms is None else last_used_ms / 1000.0
    db.execute(
        "INSERT INTO device_tokens(id,user,token_sha256,device,created_at,last_used)"
        " VALUES(?,?,?,?,?,?)",
        [device_id, user, "hash-" + device_id, name, NOW_MS / 1000.0, last_used],
    )


def progress(db: Database, user: str, seq: int, updated_ms: int) -> None:
    db.execute(
        "INSERT INTO film_progress(user,id,title_id,type,name,updated_ms,seq)"
        " VALUES(?,?,?,?,?,?,?)",
        [user, f"tt{seq}", f"tt{seq}", "movie", "Synthetic Film", updated_ms, seq],
    )


def test_record_stores_the_seq_and_time_and_updates_a_second_fetch():
    db = make_db()
    record(db, "owner", "tv-a", 1, NOW_MS - HOUR_MS)
    row = db.one("SELECT * FROM film_continue_seen WHERE user=? AND device_id=?", ["owner", "tv-a"])
    assert row["seq"] == 1 and row["at_ms"] == NOW_MS - HOUR_MS

    record(db, "owner", "tv-a", 2, NOW_MS)
    row = db.one("SELECT * FROM film_continue_seen WHERE user=? AND device_id=?", ["owner", "tv-a"])
    assert row["seq"] == 2 and row["at_ms"] == NOW_MS


async def test_a_device_fetch_is_recorded(env):
    device_id, token = await pair_device(env, "Living room TV")
    progress(env.svc.db, "owner", 1, NOW_MS)
    got = await as_device(env, token).get("/v1/films/continue")
    assert got.status_code == 200, got.text

    row = env.svc.db.one(
        "SELECT seq, at_ms FROM film_continue_seen WHERE user=? AND device_id=?",
        ["owner", device_id],
    )
    assert row is not None and row["seq"] == got.json()["seq"] and row["at_ms"] > 0


async def test_a_304_fetch_is_recorded_too(env):
    device_id, token = await pair_device(env, "Living room TV")
    progress(env.svc.db, "owner", 1, NOW_MS)
    tv = as_device(env, token)
    first = await tv.get("/v1/films/continue")
    etag = first.headers["etag"]
    env.svc.db.execute(
        "UPDATE film_continue_seen SET at_ms=1 WHERE user=? AND device_id=?",
        ["owner", device_id],
    )

    again = await tv.get("/v1/films/continue", headers={"If-None-Match": etag})
    assert again.status_code == 304
    row = env.svc.db.one(
        "SELECT seq, at_ms FROM film_continue_seen WHERE user=? AND device_id=?",
        ["owner", device_id],
    )
    assert row["seq"] == first.json()["seq"] and row["at_ms"] > 1


async def test_a_caller_without_a_device_token_is_not_recorded(env):
    progress(env.svc.db, "owner", 1, NOW_MS)
    got = await env.client.get("/v1/films/continue")
    assert got.status_code == 200, got.text
    assert env.svc.db.all("SELECT * FROM film_continue_seen") == []


def test_a_device_behind_for_less_than_the_wait_is_silent_and_named_after_it():
    db = make_db()
    progress(db, "owner", 5, NOW_MS)
    device(db, "tv-a", "owner", "TV living room", NOW_MS + 60_000)
    record(db, "owner", "tv-a", 4, NOW_MS - HOUR_MS)

    assert behind(db, NOW_MS + WAIT_MS, WAIT_MS) == []
    named = behind(db, NOW_MS + WAIT_MS + 1, WAIT_MS)
    assert len(named) == 1
    entry = named[0]
    assert entry["device"] == "TV living room"
    assert entry["age_ms"] == (NOW_MS + WAIT_MS + 1) - (NOW_MS - HOUR_MS)
    assert entry["missed"] == 1


def test_a_revoked_or_unused_device_is_off_and_not_named():
    db = make_db()
    progress(db, "owner", 5, NOW_MS)
    device(db, "tv-a", "owner", "Revoked TV", NOW_MS + 60_000)
    device(db, "tv-b", "owner", "Unused TV", NOW_MS - HOUR_MS)
    record(db, "owner", "tv-a", 4, NOW_MS - HOUR_MS)
    record(db, "owner", "tv-b", 4, NOW_MS - HOUR_MS)
    db.execute("DELETE FROM device_tokens WHERE id=?", ["tv-a"])

    assert behind(db, NOW_MS + WAIT_MS + 1, WAIT_MS) == []


def test_another_users_changes_do_not_count():
    db = make_db()
    progress(db, "owner", 4, NOW_MS)
    progress(db, "partner", 9, NOW_MS)
    device(db, "tv-a", "owner", "TV living room", NOW_MS + 60_000)
    record(db, "owner", "tv-a", 4, NOW_MS - HOUR_MS)

    assert behind(db, NOW_MS + WAIT_MS + 1, WAIT_MS) == []


def test_only_the_device_that_fetched_before_the_change_is_named():
    db = make_db()
    progress(db, "owner", 5, NOW_MS)
    device(db, "tv-before", "owner", "TV living room", NOW_MS + 60_000)
    device(db, "tv-after", "owner", "TV bedroom", NOW_MS + 60_000)
    record(db, "owner", "tv-before", 4, NOW_MS - HOUR_MS)
    record(db, "owner", "tv-after", 5, NOW_MS + HOUR_MS)

    named = behind(db, NOW_MS + WAIT_MS + 1, WAIT_MS)
    assert [entry["device_id"] for entry in named] == ["tv-before"]


async def test_admin_services_names_a_device_that_is_behind(env):
    device_id, token = await pair_device(env, "Living room TV")
    now_ms = int(time.time() * 1000)
    progress(env.svc.db, "owner", 5, now_ms - WAIT_MS - 1)
    env.svc.db.execute(
        "UPDATE device_tokens SET last_used=? WHERE id=?", [(now_ms - WAIT_MS) / 1000.0, device_id]
    )
    record(env.svc.db, "owner", device_id, 4, now_ms - WAIT_MS - HOUR_MS)

    doc = (await env.client.get("/v1/admin/services")).json()
    entries = doc["continue_behind"]
    assert len(entries) == 1
    assert entries[0]["device"] == "Living room TV"
    assert entries[0]["missed"] == 1
