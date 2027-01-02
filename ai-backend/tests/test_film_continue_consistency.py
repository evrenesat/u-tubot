"""The daily consistency check of Continue watching cursors across devices (UTB-4226)."""

from __future__ import annotations

import logging
import time

from tests.test_film_continue_seen import (
    HOUR_MS,
    NOW_MS,
    WAIT_MS,
    device,
    make_db,
    progress,
    record,
)
from tests.test_voice_api import pair_device
from utubot.film_continue_seen import (
    ConsistencyCheck,
    behind,
    check_consistency,
    consistency_findings,
)


def test_all_devices_within_the_wait_produce_no_finding():
    db = make_db()
    progress(db, "owner", 5, NOW_MS)
    device(db, "tv-a", "owner", "TV living room", NOW_MS + 60_000)
    device(db, "tv-b", "owner", "TV bedroom", NOW_MS + 60_000)
    record(db, "owner", "tv-a", 5, NOW_MS - HOUR_MS)
    record(db, "owner", "tv-b", 4, NOW_MS - HOUR_MS)

    assert consistency_findings(db, NOW_MS + WAIT_MS, WAIT_MS, ["owner"]) == []


def test_a_device_behind_produces_a_finding_with_name_missed_and_age():
    db = make_db()
    progress(db, "owner", 5, NOW_MS)
    device(db, "tv-a", "owner", "TV living room", NOW_MS + 60_000)
    record(db, "owner", "tv-a", 2, NOW_MS - HOUR_MS)

    now = NOW_MS + WAIT_MS + 1
    found = consistency_findings(db, now, WAIT_MS, ["owner"])
    assert len(found) == 1
    entry = found[0]
    assert entry["user"] == "owner" and entry["device_id"] == "tv-a"
    assert entry["device"] == "TV living room"
    assert entry["missed"] == 3
    assert entry["age_ms"] == now - (NOW_MS - HOUR_MS)
    assert "TV living room" in entry["message"]
    assert "3 changes" in entry["message"]
    assert "1 day ago" in entry["message"]


def test_the_check_reuses_behind_and_keeps_its_fields():
    db = make_db()
    progress(db, "owner", 5, NOW_MS)
    device(db, "tv-a", "owner", "TV living room", NOW_MS + 60_000)
    record(db, "owner", "tv-a", 2, NOW_MS - HOUR_MS)
    now = NOW_MS + WAIT_MS + 1

    expected = behind(db, now, WAIT_MS)
    found = consistency_findings(db, now, WAIT_MS, ["owner"])
    assert [{key: entry[key] for key in expected[0]} for entry in found] == expected


def test_only_active_users_devices_are_reported():
    db = make_db()
    progress(db, "owner", 5, NOW_MS)
    progress(db, "gone", 7, NOW_MS)
    device(db, "tv-a", "owner", "TV living room", NOW_MS + 60_000)
    device(db, "tv-gone", "gone", "Old TV", NOW_MS + 60_000)
    record(db, "owner", "tv-a", 2, NOW_MS - HOUR_MS)
    record(db, "gone", "tv-gone", 2, NOW_MS - HOUR_MS)
    now = NOW_MS + WAIT_MS + 1

    found = consistency_findings(db, now, WAIT_MS, ["owner"])
    assert [entry["device"] for entry in found] == ["TV living room"]
    assert len(consistency_findings(db, now, WAIT_MS, None)) == 2


async def test_the_scheduled_check_logs_and_returns_each_finding(env, caplog):
    device_id, token = await pair_device(env, "Living room TV")
    now_ms = int(time.time() * 1000)
    progress(env.svc.db, "owner", 5, now_ms - WAIT_MS - 1)
    env.svc.db.execute(
        "UPDATE device_tokens SET last_used=? WHERE id=?", [(now_ms - WAIT_MS) / 1000.0, device_id]
    )
    record(env.svc.db, "owner", device_id, 4, now_ms - WAIT_MS - HOUR_MS)

    with caplog.at_level(logging.WARNING, logger="utubot.film_continue_seen"):
        found = check_consistency(env.svc, now_ms=now_ms)

    assert len(found) == 1
    entry = found[0]
    assert entry["device"] == "Living room TV" and entry["missed"] == 1
    assert "Living room TV" in entry["message"] and "1 change" in entry["message"]
    assert any("Living room TV" in record.getMessage() for record in caplog.records)


def test_the_scheduled_check_runs_once_per_configured_interval(env):
    checker = ConsistencyCheck(env.svc)
    now_s = 1_800_000_000.0
    interval_s = env.svc.cfg.films.continue_seen_check_s

    assert checker.due(now_s) is True
    checker.run(now_ms=int(now_s * 1000))
    assert checker.due(now_s) is False
    assert checker.due(now_s + interval_s - 1) is False
    assert checker.due(now_s + interval_s) is True


async def test_the_admin_route_surfaces_the_findings(env):
    device_id, token = await pair_device(env, "Living room TV")
    now_ms = int(time.time() * 1000)
    progress(env.svc.db, "owner", 5, now_ms - WAIT_MS - 1)
    env.svc.db.execute(
        "UPDATE device_tokens SET last_used=? WHERE id=?", [(now_ms - WAIT_MS) / 1000.0, device_id]
    )
    record(env.svc.db, "owner", device_id, 4, now_ms - WAIT_MS - HOUR_MS)

    got = await env.client.get("/v1/admin/continue-consistency")
    assert got.status_code == 200, got.text
    findings = got.json()["findings"]
    assert len(findings) == 1
    assert findings[0]["device"] == "Living room TV" and findings[0]["missed"] == 1
    assert "Living room TV" in findings[0]["message"]


async def test_the_daily_loop_runs_the_consistency_check(env, monkeypatch, caplog):
    device_id, token = await pair_device(env, "Living room TV")
    now_ms = int(time.time() * 1000)
    progress(env.svc.db, "owner", 5, now_ms - WAIT_MS - 1)
    env.svc.db.execute(
        "UPDATE device_tokens SET last_used=? WHERE id=?", [(now_ms - WAIT_MS) / 1000.0, device_id]
    )
    record(env.svc.db, "owner", device_id, 4, now_ms - WAIT_MS - HOUR_MS)

    from utubot.stremio_library import FilmsLibrary

    class StopLoop(Exception):
        pass

    async def noop(*args, **kwargs):
        return 0

    async def fake_sleep(seconds):
        raise StopLoop

    async def noop_close():
        pass

    monkeypatch.setattr(env.svc.taste, "mark", lambda user: False)
    monkeypatch.setattr(env.svc.taste, "close", noop_close)
    monkeypatch.setattr(env.svc.film_episodes, "refresh_due", noop)
    monkeypatch.setattr(env.svc.film_ratings, "refresh_daily", noop)
    monkeypatch.setattr(env.svc.taste, "daily", noop)
    monkeypatch.setattr("utubot.stremio_library.asyncio.sleep", fake_sleep)

    with caplog.at_level(logging.WARNING, logger="utubot.film_continue_seen"):
        try:
            await FilmsLibrary(env.svc).run()
        except StopLoop:
            pass

    assert any("Living room TV" in record.getMessage() for record in caplog.records)
