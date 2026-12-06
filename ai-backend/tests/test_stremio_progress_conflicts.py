"""The Stremio pull rule of progress conflicts: a base snapshot per playable id, parking in ask, the larger position in furthest."""

from __future__ import annotations

import copy
import json

import httpx
import pytest

from tests.test_stremio import item_at
from tests.test_stremio_progress import progress_row
from tests.test_stremio_sync import Datastore, connect, env_user, put
from utubot import secretstore as ss
from utubot.film_progress import FilmProgress, ProgressPrefs, StremioBase, clean_item
from utubot.film_states import WANT_TO_WATCH
from utubot.stremio_sync import StremioStateSync, iso_from_ms

FILM = "tt0111161"
OTHER = "tt0068646"
MIN = 60_000
MOVIE_LEN = 100 * MIN
NOW = 1_800_000_000_000
T1 = NOW - 4 * 3_600_000
T2 = NOW - 2 * 3_600_000
T3 = NOW - 3_600_000


@pytest.fixture
def cfg(cfg, monkeypatch):
    monkeypatch.setenv(cfg.security.secrets_key_env, ss.new_master_key())
    return cfg


def stremio(last_ms, offset, *, name="Shawshank"):
    return item_at(
        FILM,
        "movie",
        name,
        "2026-11-20T19:30:00.000Z",
        state={
            "lastWatched": iso_from_ms(last_ms),
            "timeOffset": offset,
            "duration": MOVIE_LEN,
        },
    )


def row(env):
    return FilmProgress(env.svc.db).rows(env_user(env)).get(FILM)


def base(env):
    return StremioBase(env.svc.db).rows(env_user(env)).get(FILM)


def raw_row(**kw):
    item = {
        "id": FILM,
        "title_id": FILM,
        "type": "movie",
        "name": "Shawshank",
        "position_ms": 10 * MIN,
        "duration_ms": MOVIE_LEN,
        "updated_ms": NOW,
        "device": "TV 1",
    }
    item.update(kw)
    return item


def conflicts(env):
    return FilmProgress(env.svc.db).conflicts(env_user(env))


def set_mode(env, mode):
    ProgressPrefs(env.svc.db).set_conflict_mode(env_user(env), mode)


async def sync_stremio(env, item, now=NOW):
    return await StremioStateSync(env.svc).reconcile(env_user(env), [item], now)


def connect_store(env, items):
    store = Datastore(items)
    env.svc.stremio_transport = store.transport()
    return store


async def first_pull(env, *, offset=5 * MIN):
    """Stremio's position is pulled first, so the base holds Stremio at T1 and the server row at T1."""
    item = stremio(T1, offset)
    await connect(env, [item])
    await sync_stremio(env, item, T1 + 1_000)
    return item


class TestBase:
    async def test_after_a_sync_the_base_equals_both_sides(self, env):
        await first_pull(env, offset=5 * MIN)
        assert base(env) == {
            "stremio_last_watched": T1,
            "stremio_offset_ms": 5 * MIN,
            "server_updated_ms": T1,
            "seen_ms": T1 + 1_000,
        }
        assert row(env)["updated_ms"] == T1

    async def test_a_title_without_a_position_on_either_side_has_no_base_row(self, env):
        item = stremio(T1, 0)
        await connect(env, [item])
        await sync_stremio(env, item, NOW)
        assert base(env) is None


class TestRule:
    async def test_no_base_is_the_old_rule(self, env):
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        item = stremio(T3, 40 * MIN)
        await connect(env, [item])
        result, _ = await sync_stremio(env, item)
        assert conflicts(env) == []
        assert (row(env)["position_ms"], row(env)["device"]) == (40 * MIN, "Stremio")
        assert result.progress_parked == 0

    async def test_only_stremio_changed_is_sequential_not_a_conflict(self, env):
        await first_pull(env, offset=5 * MIN)
        result, _ = await sync_stremio(env, stremio(T3, 40 * MIN))
        assert conflicts(env) == []
        assert row(env)["position_ms"] == 40 * MIN and result.progress_parked == 0

    async def test_only_the_server_changed_is_sequential_not_a_conflict(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        result, changes = await sync_stremio(env, stremio(T1, 5 * MIN))
        assert conflicts(env) == [] and result.progress_parked == 0
        assert row(env)["position_ms"] == 20 * MIN
        assert changes[0]["state"]["timeOffset"] == 20 * MIN

    async def test_both_changed_with_a_gap_is_parked_in_ask(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        result, _ = await sync_stremio(env, stremio(T3, 40 * MIN))
        assert result.progress_parked == 1
        [parked] = conflicts(env)
        assert parked["id"] == FILM
        assert parked["mine"]["device"] == "Stremio" and parked["mine"]["position_ms"] == 40 * MIN
        assert parked["theirs"]["device"] == "TV 1" and parked["theirs"]["position_ms"] == 20 * MIN
        assert (row(env)["position_ms"], row(env)["device"]) == (20 * MIN, "TV 1")

    async def test_a_parked_conflict_is_not_parked_again_or_redated(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        item = stremio(T3, 40 * MIN)
        await sync_stremio(env, item)
        [first] = conflicts(env)
        result, _ = await sync_stremio(env, item, NOW + 5_000)
        assert result.progress_parked == 0
        assert conflicts(env) == [first]

    async def test_furthest_takes_the_larger_stremio_position(self, env):
        set_mode(env, "furthest")
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        _, changes = await sync_stremio(env, stremio(T3, 40 * MIN))
        assert conflicts(env) == []
        assert (row(env)["position_ms"], row(env)["device"], row(env)["updated_ms"]) == (
            40 * MIN,
            "Stremio",
            NOW,
        )
        assert changes == []

    async def test_furthest_pushes_the_larger_server_position_to_stremio(self, env):
        set_mode(env, "furthest")
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=50 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        result, changes = await sync_stremio(env, stremio(T3, 40 * MIN))
        assert conflicts(env) == []
        assert (row(env)["position_ms"], row(env)["device"]) == (50 * MIN, "TV 1")
        assert row(env)["updated_ms"] == NOW
        assert len(changes) == 1 and changes[0]["state"]["timeOffset"] == 50 * MIN
        assert result.progress_pushed == 1

    async def test_newest_keeps_the_old_rule_and_never_parks(self, env):
        set_mode(env, "newest")
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        result, _ = await sync_stremio(env, stremio(T3, 40 * MIN))
        assert conflicts(env) == [] and result.progress_parked == 0
        assert (row(env)["position_ms"], row(env)["device"]) == (40 * MIN, "Stremio")

    @pytest.mark.parametrize(
        "server_pos, stremio_pos",
        [
            (20 * MIN, 20 * MIN + 30_000),
            (20_000, 40 * MIN),
        ],
        ids=["gap-under-60s", "position-under-30s"],
    )
    async def test_a_small_gap_or_a_short_position_is_no_conflict(
        self, env, server_pos, stremio_pos
    ):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=server_pos,
            duration=MOVIE_LEN,
            updated=T2,
        )
        result, _ = await sync_stremio(env, stremio(T3, stremio_pos))
        assert conflicts(env) == [] and result.progress_parked == 0

    async def test_a_resolved_conflict_is_pushed_and_not_parked_again(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        item = stremio(T3, 40 * MIN)
        await sync_stremio(env, item)
        FilmProgress(env.svc.db).resolve(env_user(env), FILM, "mine", NOW + 1_000)
        result, changes = await sync_stremio(env, item, NOW + 2_000)
        assert conflicts(env) == [] and result.progress_parked == 0
        assert row(env)["position_ms"] == 40 * MIN
        assert len(changes) == 1 and changes[0]["state"]["timeOffset"] == 40 * MIN

    async def test_a_resolved_theirs_choice_keeps_the_server_position(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        item = stremio(T3, 40 * MIN)
        await sync_stremio(env, item)
        FilmProgress(env.svc.db).resolve(env_user(env), FILM, "theirs", NOW + 1_000)
        result, changes = await sync_stremio(env, item, NOW + 2_000)
        assert conflicts(env) == [] and result.progress_parked == 0
        assert row(env)["position_ms"] == 20 * MIN
        assert changes[0]["state"]["timeOffset"] == 20 * MIN


class TestSafety:
    async def test_a_stremio_error_leaves_the_base_untouched(self, env):
        set_mode(env, "furthest")
        await first_pull(env, offset=5 * MIN)
        before = StremioBase(env.svc.db).rows(env_user(env))
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=50 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        item = stremio(T3, 40 * MIN)
        await connect(env, [item])
        env.svc.stremio_transport = httpx.MockTransport(lambda r: httpx.Response(500, text="down"))
        result = await StremioStateSync(env.svc).sync(env_user(env), [item], NOW)
        assert result.error
        assert StremioBase(env.svc.db).rows(env_user(env)) == before

    async def test_another_user_has_no_base_and_no_conflict(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T2,
        )
        await sync_stremio(env, stremio(T3, 40 * MIN))
        assert StremioBase(env.svc.db).rows("someone-else") == {}
        assert FilmProgress(env.svc.db).conflicts("someone-else") == []
        assert ProgressPrefs(env.svc.db).conflict_mode("someone-else") == "ask"


SHOW = "tt0903747"
EP_LEN = 45 * MIN


def episode_stremio(last_ms, offset, video_id):
    return item_at(
        SHOW,
        "series",
        "Show",
        "2026-11-20T19:30:00.000Z",
        state={
            "lastWatched": iso_from_ms(last_ms),
            "timeOffset": offset,
            "duration": EP_LEN,
            "video_id": video_id,
        },
    )


class TestParkedNeverPushed:
    async def test_a_newly_parked_conflict_is_not_pushed_and_keeps_the_base(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T3 + 1_000,
        )
        old_base = base(env)
        result, changes = await sync_stremio(env, stremio(T2, 40 * MIN))
        assert result.progress_parked == 1
        assert result.progress_pushed == 0
        assert changes == []
        [parked] = conflicts(env)
        assert parked["mine"]["position_ms"] == 40 * MIN
        assert parked["theirs"]["position_ms"] == 20 * MIN
        assert base(env) == old_base
        assert row(env)["position_ms"] == 20 * MIN

    async def test_a_parked_title_pushes_nothing_when_the_server_is_newer(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T3,
        )
        result, changes = await sync_stremio(env, stremio(T2, 40 * MIN))
        assert result.progress_parked == 1
        assert changes == []
        assert result.progress_pushed == 0

    async def test_a_parked_episode_is_not_overwritten_by_another_episode_of_the_title(self, env):
        set_mode(env, "ask")
        ep_one = f"{SHOW}:1:1"
        ep_two = f"{SHOW}:1:2"
        first = episode_stremio(T1, 5 * MIN, ep_one)
        await connect(env, [first])
        await sync_stremio(env, first, T1 + 1_000)
        progress_row(
            env,
            item_id=ep_one,
            title_id=SHOW,
            kind="series",
            position=20 * MIN,
            duration=EP_LEN,
            updated=T3,
            season=1,
            episode=1,
        )
        progress_row(
            env,
            item_id=ep_two,
            title_id=SHOW,
            kind="series",
            position=10 * MIN,
            duration=EP_LEN,
            updated=T3 + 1,
            season=1,
            episode=2,
        )
        result, changes = await sync_stremio(env, episode_stremio(T2, 40 * MIN, ep_one))
        parked = FilmProgress(env.svc.db).open_conflicts(env_user(env))
        assert list(parked) == [ep_one]
        assert result.progress_parked == 1
        assert all(change["state"].get("video_id") != ep_two for change in changes)
        assert all(change["state"].get("timeOffset") != 10 * MIN for change in changes)
        assert all(change["state"].get("timeOffset") != 40 * MIN for change in changes)


def failing_push(env, item, *, during_get=None):
    """A fake Stremio: ``datastoreGet`` returns the item (after ``during_get`` ran), ``datastorePut`` answers 500."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("datastorePut"):
            return httpx.Response(500, text="down")
        if during_get is not None:
            during_get()
        return httpx.Response(200, json={"result": [item]})

    env.svc.stremio_transport = httpx.MockTransport(handler)


def fake_stremio(env, item, *, during_get=None, put_ok=True):
    """A fake Stremio: ``during_get`` runs inside ``datastoreGet`` (a resolve landing while the sync fetches), the
    put answers success or 500 and every put body is recorded."""
    puts: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("datastorePut"):
            puts.append(json.loads(request.content))
            if put_ok:
                return httpx.Response(200, json={"result": {"success": True}})
            return httpx.Response(500, text="down")
        if during_get is not None:
            during_get()
        return httpx.Response(200, json={"result": [item]})

    env.svc.stremio_transport = httpx.MockTransport(handler)
    return puts


def pushed_item(puts):
    return puts[-1]["changes"][0]


class TestResolveDuringFetch:
    async def park_then_resolve_during_fetch(self, env):
        set_mode(env, "ask")
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T3,
        )
        await sync_stremio(env, stremio(T2, 40 * MIN))
        assert [c["id"] for c in conflicts(env)] == [FILM]
        resolved_at = NOW + 1_000
        puts = fake_stremio(
            env,
            stremio(T2, 40 * MIN),
            during_get=lambda: FilmProgress(env.svc.db).resolve(
                env_user(env), FILM, "theirs", resolved_at
            ),
        )
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert not result.error and len(puts) == 1
        assert pushed_item(puts)["state"]["timeOffset"] == 20 * MIN
        assert base(env)["stremio_offset_ms"] == 20 * MIN
        assert conflicts(env) == []
        return pushed_item(puts)

    async def test_a_tv_move_after_a_successful_push_is_pushed_in_ask(self, env):
        pushed = await self.park_then_resolve_during_fetch(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=25 * MIN,
            duration=MOVIE_LEN,
            updated=NOW + 70_000,
        )
        puts = fake_stremio(env, copy.deepcopy(pushed))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 80_000)
        assert not result.error and result.progress_parked == 0
        assert conflicts(env) == []
        assert len(puts) == 1 and pushed_item(puts)["state"]["timeOffset"] == 25 * MIN

    async def test_a_tv_rewind_after_a_successful_push_is_not_undone_in_furthest(self, env):
        pushed = await self.park_then_resolve_during_fetch(env)
        set_mode(env, "furthest")
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=NOW + 70_000,
        )
        puts = fake_stremio(env, copy.deepcopy(pushed))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 80_000)
        assert not result.error
        assert len(puts) == 1 and pushed_item(puts)["state"]["timeOffset"] == 5 * MIN
        assert row(env)["position_ms"] == 5 * MIN


class TestFailedFetch:
    async def test_a_failed_library_fetch_makes_no_put_and_no_base_write(self, env, monkeypatch):
        set_mode(env, "ask")
        await first_pull(env, offset=5 * MIN)
        writes = []
        monkeypatch.setattr(StremioBase, "restore", lambda *a, **k: writes.append("restore"))
        monkeypatch.setattr(StremioBase, "save", lambda *a, **k: writes.append("save"))
        before = StremioBase(env.svc.db).rows(env_user(env))
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T3,
        )
        puts = fake_stremio(env, stremio(T2, 40 * MIN))
        env.svc.stremio_transport = httpx.MockTransport(lambda r: httpx.Response(500, text="down"))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert puts == []
        assert writes == []
        assert StremioBase(env.svc.db).rows(env_user(env)) == before


class TestRestore:
    async def test_a_resolve_during_a_failed_push_is_not_undone(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T3,
        )
        await sync_stremio(env, stremio(T2, 40 * MIN))
        assert [c["id"] for c in conflicts(env)] == [FILM]
        resolved_at = NOW + 1_000

        def resolve_during_fetch():
            FilmProgress(env.svc.db).resolve(env_user(env), FILM, "theirs", resolved_at)

        failing_push(env, stremio(T2, 40 * MIN), during_get=resolve_during_fetch)
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert base(env)["seen_ms"] == resolved_at
        assert base(env)["server_updated_ms"] == resolved_at
        assert base(env)["stremio_last_watched"] == T2
        assert row(env)["position_ms"] == 20 * MIN
        assert conflicts(env) == []

        store = connect_store(env, [stremio(T2, 40 * MIN)])
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 2_000)
        assert not result.error and result.progress_parked == 0
        assert conflicts(env) == []
        assert store.puts

    async def test_a_failed_push_restores_the_base_it_had(self, env):
        await first_pull(env, offset=5 * MIN)
        before = base(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T3,
        )
        failing_push(env, stremio(T1, 5 * MIN))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert base(env) == before


def failing_put_during(env, item, *, during_put=None):
    """A fake Stremio: ``datastoreGet`` returns the item, ``datastorePut`` runs ``during_put`` and answers 500."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("datastorePut"):
            if during_put is not None:
                during_put()
            return httpx.Response(500, text="down")
        return httpx.Response(200, json={"result": [item]})

    env.svc.stremio_transport = httpx.MockTransport(handler)


class TestPulledTitleAfterAFailedPut:
    async def failed_put_after_a_pull(self, env, mode):
        """The film is pulled to Stremio's 20 min; a different title is pushed and the put fails."""
        set_mode(env, mode)
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=T1,
        )
        put(env, OTHER, WANT_TO_WATCH, True, NOW - 1_000, name="Other")
        failing_put_during(env, stremio(T2, 20 * MIN))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert row(env)["position_ms"] == 20 * MIN
        assert base(env) == {
            "stremio_last_watched": T2,
            "stremio_offset_ms": 20 * MIN,
            "server_updated_ms": T2,
            "seen_ms": NOW,
        }

    @pytest.mark.parametrize(
        "mode, later_offset, expected",
        [("ask", 45 * MIN, 45 * MIN), ("furthest", 10 * MIN, 10 * MIN)],
    )
    async def test_a_stremio_move_after_a_failed_put_is_not_a_false_conflict(
        self, env, mode, later_offset, expected
    ):
        await self.failed_put_after_a_pull(env, mode)
        store = connect_store(env, [stremio(T3, later_offset)])
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 2_000)
        assert not result.error
        assert result.progress_parked == 0
        assert conflicts(env) == []
        assert row(env)["position_ms"] == expected
        assert store.puts

    async def test_a_pulled_title_in_the_failed_put_gets_the_fetched_copy_as_its_base(self, env):
        set_mode(env, "ask")
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=T1,
        )
        put(env, FILM, WANT_TO_WATCH, False, T3, name="Shawshank")
        failing_put_during(env, stremio(T2, 20 * MIN))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert row(env)["position_ms"] == 20 * MIN
        assert base(env) == {
            "stremio_last_watched": T2,
            "stremio_offset_ms": 20 * MIN,
            "server_updated_ms": T2,
            "seen_ms": NOW,
        }

    async def test_a_stremio_move_after_a_pulled_title_in_a_failed_put_is_not_a_false_conflict(
        self, env
    ):
        set_mode(env, "ask")
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=T1,
        )
        put(env, FILM, WANT_TO_WATCH, False, T3, name="Shawshank")
        failing_put_during(env, stremio(T2, 20 * MIN))
        await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        store = connect_store(env, [stremio(T3, 45 * MIN)])
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 2_000)
        assert not result.error
        assert result.progress_parked == 0
        assert conflicts(env) == []
        assert row(env)["position_ms"] == 45 * MIN
        assert store.puts


class TestResolveDuringFailedPut:
    async def test_a_resolve_during_a_failing_put_is_not_undone(self, env):
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=20 * MIN,
            duration=MOVIE_LEN,
            updated=T3,
        )
        await sync_stremio(env, stremio(T2, 40 * MIN))
        assert [c["id"] for c in conflicts(env)] == [FILM]
        resolved_at = NOW + 1_000
        put(env, FILM, WANT_TO_WATCH, False, NOW - 1_000, name="Shawshank")

        def resolve_during_put():
            FilmProgress(env.svc.db).resolve(env_user(env), FILM, "theirs", resolved_at)

        failing_put_during(env, stremio(T2, 40 * MIN), during_put=resolve_during_put)
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert base(env)["seen_ms"] == resolved_at
        assert base(env)["server_updated_ms"] == resolved_at
        assert base(env)["stremio_last_watched"] == T2
        assert row(env)["position_ms"] == 20 * MIN
        assert conflicts(env) == []

        store = connect_store(env, [stremio(T2, 40 * MIN)])
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 2_000)
        assert not result.error and result.progress_parked == 0
        assert conflicts(env) == []
        assert store.puts


class TestPulledPlayableAfterAFailedPut:
    @pytest.mark.parametrize(
        "mode, expected",
        [("ask", 40 * MIN), ("furthest", 40 * MIN)],
    )
    async def test_an_unsent_episode_position_is_not_marked_synced_by_a_failed_put(
        self, env, mode, expected
    ):
        """Episode 2 is pulled, episode 1 (40 min on the TV) is pushed and the put fails: episode 1's base stays the
        one it had, so Stremio's later move of episode 1 is a conflict (ask) or the larger position wins (furthest)."""
        set_mode(env, mode)
        ep_one = f"{SHOW}:1:1"
        ep_two = f"{SHOW}:1:2"
        first = episode_stremio(T1, 5 * MIN, ep_one)
        await connect(env, [first])
        await sync_stremio(env, first, T1 + 1_000)
        progress_row(
            env,
            item_id=ep_one,
            title_id=SHOW,
            kind="series",
            position=40 * MIN,
            duration=EP_LEN,
            updated=T3,
            season=1,
            episode=1,
        )
        failing_put_during(env, episode_stremio(T2, 20 * MIN, ep_two))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert FilmProgress(env.svc.db).rows(env_user(env))[ep_two]["position_ms"] == 20 * MIN
        assert StremioBase(env.svc.db).rows(env_user(env))[ep_one]["stremio_offset_ms"] == 5 * MIN

        store = connect_store(env, [episode_stremio(T3, 12 * MIN, ep_one)])
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 2_000)
        assert not result.error
        assert FilmProgress(env.svc.db).rows(env_user(env))[ep_one]["position_ms"] == expected
        if mode == "ask":
            assert [c["id"] for c in conflicts(env)] == [ep_one]
        else:
            assert conflicts(env) == []
            assert pushed_item(store.puts)["state"]["timeOffset"] == 40 * MIN


class TestFurthestWonPullInAFailedPut:
    async def test_a_rewind_after_a_furthest_pull_in_a_failed_put_is_not_pushed_back(self, env):
        """Base 5 min; the TV moves to 10 min and Stremio to 20 min, so furthest stores 20 (stamped now). The same title
        is in a failed put (a watchlist change), so its base is the fetched copy plus the pulled row. Stremio then
        rewinds to 12 min: the server keeps the pulled 20 and nothing is pushed back over the rewind."""
        set_mode(env, "furthest")
        await first_pull(env, offset=5 * MIN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=10 * MIN,
            duration=MOVIE_LEN,
            updated=T1 + 2_000,
        )
        put(env, FILM, WANT_TO_WATCH, False, T3, name="Shawshank")
        failing_put_during(env, stremio(T2, 20 * MIN))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW)
        assert result.error
        assert row(env)["position_ms"] == 20 * MIN

        rewind_at = NOW + 60_000
        store = connect_store(env, [stremio(rewind_at, 12 * MIN)])
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 120_000)
        assert not result.error
        assert row(env)["position_ms"] == 12 * MIN
        assert conflicts(env) == []
        assert all(
            change["state"].get("timeOffset") != 20 * MIN
            for put_body in store.puts
            for change in put_body["changes"]
        )


class TestRewindAfterAServerWinInAFailedPut:
    async def test_a_server_win_on_a_stremio_row_is_not_marked_synced_by_a_failed_put(self, env):
        """Furthest: Stremio and the server are both at 20 min after a pull. A TV that has not seen the pull posts 10
        min (its base is the pre-pull row); the server keeps 20 and re-stamps the row, still labelled Stremio. Stremio
        rewinds to 12 min and the put that sends the server's 20 fails, so the base must not record 20 as synced:
        Stremio's later 13 min is no overwrite of 20."""
        set_mode(env, "furthest")
        await first_pull(env, offset=5 * MIN)
        await sync_stremio(env, stremio(T2, 20 * MIN), NOW)
        assert row(env)["position_ms"] == 20 * MIN
        tv_post = clean_item(
            raw_row(
                position_ms=10 * MIN,
                updated_ms=NOW + 1_000,
                device="TV 1",
                base_updated_ms=T1 + 1_000,
            ),
            NOW,
        )
        FilmProgress(env.svc.db).put_many(env_user(env), [tv_post], NOW + 2_000)
        assert row(env)["position_ms"] == 20 * MIN
        assert row(env)["device"] == "Stremio"

        failing_put_during(env, stremio(T3 + MIN, 12 * MIN))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 3_000)
        assert result.error
        assert row(env)["position_ms"] == 20 * MIN

        store = connect_store(env, [stremio(NOW + 60_000, 13 * MIN)])
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 61_000)
        assert not result.error
        assert row(env)["position_ms"] == 20 * MIN
        assert all(
            change["state"].get("timeOffset") != 13 * MIN
            for put_body in store.puts
            for change in put_body["changes"]
        )
        assert conflicts(env) == []


class TestIgnoredStremioRowInAFailedPut:
    async def test_an_unwritten_stremio_row_is_not_marked_pulled_when_the_put_fails(
        self, env, monkeypatch
    ):
        """Stremio's 20 min is pulled (the row is Stremio's, at 20 min). A later Stremio copy at 20 min is in the batch,
        but the write leaves the row untouched (seq unchanged). A failed put in that sync must not count the row as
        pulled: the base is the one the failed put restores, not Stremio's copy."""
        set_mode(env, "furthest")
        await first_pull(env, offset=20 * MIN)
        assert row(env)["device"] == "Stremio"
        assert row(env)["position_ms"] == 20 * MIN
        before = base(env)
        monkeypatch.setattr(
            FilmProgress,
            "put_many",
            lambda self, user, items, now_ms=None: {
                "stored": 0,
                "ignored": len(items),
                "seq": 0,
                "conflicts": [],
            },
        )
        put(env, FILM, WANT_TO_WATCH, False, NOW + 5_000, name="Shawshank")
        failing_put_during(env, stremio(T3, 20 * MIN))
        result = await StremioStateSync(env.svc).sync(env_user(env), now_ms=NOW + 6_000)
        assert result.error
        assert base(env) == before
