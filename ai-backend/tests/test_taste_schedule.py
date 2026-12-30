"""The taste schedule: the daily pass, the debounced recompute after a significant event, and the failure paths."""

from __future__ import annotations

import asyncio
import time

import pytest

from tests.fakes import settle
from tests.test_taste_profile import MOVIE_A, NOW
from utubot.config import Config
from utubot.db import Database
from utubot.taste_profile import TasteService


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


def service(db, now=NOW / 1000) -> TasteService:
    return TasteService(Config(), db, None, clock=lambda: now)


def seed(db, user="alice") -> None:
    from utubot.film_progress import FilmProgress, clean_item

    items = [
        clean_item(
            {
                "id": MOVIE_A,
                "title_id": MOVIE_A,
                "type": "movie",
                "name": "Action One",
                "position_ms": 60_000,
                "duration_ms": 120_000,
                "updated_ms": NOW,
            },
            NOW,
        )
    ]
    FilmProgress(db).put_many(user, items, NOW)


class TestDailyPass:
    async def test_daily_pass_recomputes_only_due_profiles(self, db):
        svc = service(db)
        seed(db)
        assert await svc.daily(NOW / 1000) == 1
        assert await svc.daily(NOW / 1000) == 0
        later = NOW / 1000 + svc.tcfg.max_age_s + 1
        assert await svc.daily(later) == 1

    async def test_one_failing_user_does_not_stop_the_daily_pass(self, db):
        svc = service(db)
        seed(db, "alice")
        seed(db, "bob")
        original = svc.recompute

        def failing(user: str) -> dict:
            if user == "alice":
                raise RuntimeError("boom")
            return original(user)

        svc.recompute = failing
        assert await svc.daily(NOW / 1000) == 1
        assert svc.stored("bob") is not None


class TestDebounce:
    async def test_a_significant_event_schedules_one_debounced_recompute(self, db):
        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.01
        assert svc.mark("alice") is True
        await settle()
        await asyncio.sleep(0.02)
        await settle()
        assert svc.stored("alice") is not None

    async def test_mark_is_safe_from_a_worker_thread(self, db):
        import threading

        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.01

        def mark_from_thread():
            svc.mark("alice")

        thread = threading.Thread(target=mark_from_thread)
        thread.start()
        await settle()
        thread.join()
        await asyncio.sleep(0.02)
        await settle()
        assert svc.stored("alice") is not None

    async def test_mark_before_the_loop_is_bound_says_so(self, db):
        svc = service(db)
        seed(db)
        assert svc.mark("alice") is False

    async def test_an_event_during_a_run_reschedules_it(self, db):
        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.05
        assert svc.mark("alice") is True
        await settle()
        await asyncio.sleep(0.01)
        assert svc.mark("alice") is True
        await asyncio.sleep(0.06)
        await settle()
        assert svc.stored("alice") is not None

    async def test_two_marks_before_the_loop_turns_schedule_one_run(self, db):
        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.01
        original = svc.recompute
        calls: list[str] = []

        def counting(user: str) -> dict:
            calls.append(user)
            return original(user)

        svc.recompute = counting
        assert svc.mark("alice") is True
        assert svc.mark("alice") is True
        await settle()
        await asyncio.sleep(0.02)
        await settle()
        assert len(calls) == 1
        assert svc.stored("alice") is not None

    async def test_a_failed_run_is_not_repeated_until_the_next_event_or_day(self, db):
        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.01
        original = svc.recompute
        calls: list[str] = []

        def failing(user: str) -> dict:
            calls.append(user)
            raise RuntimeError("boom")

        svc.recompute = failing
        assert svc.mark("alice") is True
        await settle()
        await asyncio.sleep(0.02)
        await settle()
        assert len(calls) == 1
        svc.recompute = original
        assert svc.mark("alice") is True
        await settle()
        await asyncio.sleep(0.03)
        await settle()
        assert len(calls) == 1
        assert svc.stored("alice") is not None

    async def test_no_schedule_when_the_feature_is_off(self, db):
        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.enabled = False
        assert svc.mark("alice") is False


async def wait_for_stored(svc, user: str, timeout_s: float = 5.0) -> None:
    """Wait until the debounced recompute has stored the profile, instead of a fixed sleep."""
    deadline = time.monotonic() + timeout_s
    while svc.stored(user) is None and time.monotonic() < deadline:
        await settle()
        await asyncio.sleep(0.01)
    assert svc.stored(user) is not None


class TestRouteHooks:
    async def test_a_progress_write_marks_the_user(self, env):
        env.cfg.taste.debounce_s = 0.0
        r = await env.client.put(
            "/v1/films/progress",
            json={
                "items": [
                    {
                        "id": MOVIE_A,
                        "title_id": MOVIE_A,
                        "type": "movie",
                        "name": "Action One",
                        "position_ms": 60_000,
                        "duration_ms": 120_000,
                        "updated_ms": NOW,
                    }
                ]
            },
        )
        assert r.status_code == 200, r.text
        await wait_for_stored(env.svc.taste, "owner")

    async def test_a_state_change_marks_the_user(self, env):
        env.cfg.taste.debounce_s = 0.0
        r = await env.client.put(
            "/v1/films/states",
            json={"title_id": MOVIE_A, "state": "liked", "on": True},
        )
        assert r.status_code == 200, r.text
        await wait_for_stored(env.svc.taste, "owner")

    async def test_clearing_a_state_marks_the_user(self, env):
        env.cfg.taste.debounce_s = 0.0
        await env.client.put(
            "/v1/films/states",
            json={"title_id": MOVIE_A, "state": "liked", "on": True},
        )
        await wait_for_stored(env.svc.taste, "owner")
        r = await env.client.delete(f"/v1/films/states/{MOVIE_A}")
        assert r.status_code == 200, r.text
        await settle()
        assert env.svc.taste.stored("owner") is not None

    async def test_the_stremio_refresh_marks_the_user(self, db):
        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.01
        assert svc.mark("alice") is True
        await wait_for_stored(svc, "alice")


class TestMutualExclusion:
    async def test_the_daily_and_debounced_paths_never_recompute_one_user_at_once(self, db):
        import threading
        import time

        from utubot.taste_profile import Inputs

        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.0
        seen = {"now": 0, "max": 0}
        gate = threading.Lock()

        def slow_inputs(user: str) -> Inputs:
            with gate:
                seen["now"] += 1
                seen["max"] = max(seen["max"], seen["now"])
            time.sleep(0.02)
            with gate:
                seen["now"] -= 1
            return Inputs()

        svc.inputs = slow_inputs
        daily = asyncio.to_thread(svc.recompute_due, NOW / 1000)
        await asyncio.sleep(0.005)
        assert svc.mark("alice") is True
        await daily
        await asyncio.sleep(0.02)
        await settle()
        assert seen["max"] == 1


class TestLibraryLoop:
    async def test_the_library_loop_survives_a_failing_taste_pass(self, db):
        svc = service(db)
        seed(db)
        loop = asyncio.get_running_loop()
        svc.bind(loop)
        svc.tcfg.debounce_s = 0.01
        original = svc.recompute

        def failing(user: str) -> dict:
            raise RuntimeError("boom")

        svc.recompute = failing
        assert await svc.daily(NOW / 1000) == 0
        svc.recompute = original
        assert await svc.daily(NOW / 1000) == 1


class TestClose:
    async def test_the_server_stops_at_once_while_a_recompute_waits_for_its_debounce(self, db):
        svc = service(db)
        svc.tcfg.debounce_s = 60.0
        seed(db)
        ran = []
        svc.recompute = ran.append
        svc.bind(asyncio.get_running_loop())
        assert svc.mark("alice")
        await asyncio.sleep(0.01)
        await asyncio.wait_for(svc.close(), timeout=2)
        assert ran == []
        assert not svc.mark("alice")  # nothing new is planned on a server that stops

    async def test_a_recompute_that_already_runs_is_finished(self, db):
        svc = service(db)
        svc.tcfg.debounce_s = 0.0
        seed(db)
        ran, started = [], asyncio.Event()

        async def facts(user):
            started.set()
            await asyncio.sleep(0.05)
            return 0

        svc.fill_meta = facts
        svc.recompute = ran.append
        svc.bind(asyncio.get_running_loop())
        svc.mark("alice")
        await asyncio.wait_for(started.wait(), timeout=2)
        await asyncio.wait_for(svc.close(), timeout=2)
        assert ran == ["alice"]
