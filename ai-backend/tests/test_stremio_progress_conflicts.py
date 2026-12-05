"""The Stremio pull rule of progress conflicts: a base snapshot per playable id, parking in ask, the larger position in furthest."""

from __future__ import annotations

import httpx
import pytest

from tests.test_stremio import item_at
from tests.test_stremio_progress import progress_row
from tests.test_stremio_sync import connect, env_user
from utubot import secretstore as ss
from utubot.film_progress import FilmProgress, ProgressPrefs, StremioBase
from utubot.stremio_sync import StremioStateSync, iso_from_ms

FILM = "tt0111161"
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


def conflicts(env):
    return FilmProgress(env.svc.db).conflicts(env_user(env))


def set_mode(env, mode):
    ProgressPrefs(env.svc.db).set_conflict_mode(env_user(env), mode)


async def sync_stremio(env, item, now=NOW):
    return await StremioStateSync(env.svc).reconcile(env_user(env), [item], now)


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
