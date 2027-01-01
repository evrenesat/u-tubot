"""The two-way sync of the watch position with Stremio's Continue watching (fixtures shaped like the stremio-core types; no real account)."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from tests.test_stremio import item_at, watched_field
from tests.test_stremio_sync import EARLIER, NOW, connect, env_user, states_of
from utubot import secretstore as ss
from utubot.db import Database
from utubot.film_continue import derive_continue
from utubot.film_progress import FilmProgress, clean_item
from utubot.film_states import WANT_TO_WATCH, WATCHED
from utubot.secretstore import SecretsUnavailable
from utubot.stremio import parse_watched_field
from utubot.stremio_sync import (
    PROGRESS_PUSH_MIN_GAP_S,
    StremioStateSync,
    iso_from_ms,
    place_episode,
)


@pytest.fixture
def cfg(cfg, monkeypatch):
    monkeypatch.setenv(cfg.security.secrets_key_env, ss.new_master_key())
    return cfg


FILM = "tt0111161"
SHOW = "tt0944947"
MIN = 60_000
MOVIE_LEN = 100 * MIN
EP_LEN = 45 * MIN
RECENT = iso_from_ms(NOW - 60_000)
OLDER = iso_from_ms(NOW - 3_600_000)


def progress_row(
    env,
    *,
    item_id,
    title_id,
    kind,
    position,
    duration,
    updated,
    name="Name",
    season=None,
    episode=None,
):
    raw = {
        "id": item_id,
        "title_id": title_id,
        "type": kind,
        "name": name,
        "position_ms": position,
        "duration_ms": duration,
        "updated_ms": updated,
        "device": "TV 1",
    }
    if season is not None:
        raw.update(season=season, episode=episode)
    FilmProgress(env.svc.db).put_many(env_user(env), [clean_item(raw, NOW)])


def stremio_item(item_id, kind, name, *, last, offset=0, duration=0, video_id=None, **fields):
    state = {"lastWatched": last, "timeOffset": offset, "duration": duration}
    if video_id is not None:
        state["video_id"] = video_id
    return item_at(item_id, kind, name, EARLIER, state=state, **fields)


def row_of(env, item_id):
    return FilmProgress(env.svc.db).rows(env_user(env)).get(item_id)


class TestPull:
    async def test_a_newer_stremio_position_is_stored_as_stremio(self, env):
        user = env_user(env)
        item = stremio_item(
            FILM, "movie", "Shawshank", last=RECENT, offset=5 * MIN, duration=MOVIE_LEN
        )
        await connect(env, [item])
        result, changes = await StremioStateSync(env.svc).reconcile(user, [item], NOW)
        row = row_of(env, FILM)
        assert (row["position_ms"], row["duration_ms"], row["device"]) == (
            5 * MIN,
            MOVIE_LEN,
            "Stremio",
        )
        assert result.progress_pulled == 1 and changes == []

    async def test_an_older_stremio_position_does_not_replace_a_newer_one_here(self, env):
        user = env_user(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=9 * MIN,
            duration=MOVIE_LEN,
            updated=NOW - 1_000,
        )
        item = stremio_item(
            FILM, "movie", "Shawshank", last=OLDER, offset=5 * MIN, duration=MOVIE_LEN
        )
        await connect(env, [item])
        result, _ = await StremioStateSync(env.svc).reconcile(user, [item], NOW)
        assert row_of(env, FILM)["position_ms"] == 9 * MIN
        assert result.progress_pulled == 0

    async def test_an_episode_is_pulled_under_its_own_video_id(self, env):
        user = env_user(env)
        episode = f"{SHOW}:1:4"
        item = stremio_item(
            SHOW, "series", "Show", last=RECENT, offset=7 * MIN, duration=EP_LEN, video_id=episode
        )
        await connect(env, [item])
        await StremioStateSync(env.svc).reconcile(user, [item], NOW)
        row = row_of(env, episode)
        assert (row["title_id"], row["season"], row["episode"], row["position_ms"]) == (
            SHOW,
            1,
            4,
            7 * MIN,
        )
        assert row_of(env, SHOW) is None

    async def test_a_one_ms_advance_to_the_next_episode_is_no_resume(self, env):
        user = env_user(env)
        item = stremio_item(
            SHOW, "series", "Show", last=RECENT, offset=1, duration=EP_LEN, video_id=f"{SHOW}:1:5"
        )
        await connect(env, [item])
        result, _ = await StremioStateSync(env.svc).reconcile(user, [item], NOW)
        assert result.progress_pulled == 0 and FilmProgress(env.svc.db).rows(user) == {}

    async def test_an_item_outside_continue_watching_is_not_pulled(self, env):
        user = env_user(env)
        item = stremio_item(
            FILM, "movie", "Gone", last=RECENT, offset=5 * MIN, duration=MOVIE_LEN, removed=True
        )
        await connect(env, [item])
        result, _ = await StremioStateSync(env.svc).reconcile(user, [item], NOW)
        assert result.progress_pulled == 0


class TestPush:
    async def test_a_newer_position_here_is_written_into_the_item_and_the_rest_kept(self, env):
        user = env_user(env)
        raw = stremio_item(
            FILM, "movie", "Shawshank", last=OLDER, offset=1 * MIN, duration=MOVIE_LEN
        )
        raw["poster"] = "https://images.example.com/x.jpg"
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=NOW - 1_000,
        )
        result, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        state = item["state"]
        assert state["timeOffset"] == 5 * MIN and state["duration"] == MOVIE_LEN
        assert state["video_id"] == FILM and state["lastWatched"] == iso_from_ms(NOW - 1_000)
        assert item["poster"] == raw["poster"] and item["_id"] == FILM
        assert result.progress_pushed == 1 and raw["state"]["timeOffset"] == 1 * MIN

    async def test_an_equal_time_within_the_tolerance_does_nothing(self, env):
        user = env_user(env)
        last = NOW - 120_000
        raw = stremio_item(
            FILM, "movie", "S", last=iso_from_ms(last), offset=1 * MIN, duration=MOVIE_LEN
        )
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=last + 4_000,
        )
        result, changes = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert changes == [] and result.progress_pushed == 0 and result.progress_pulled == 0

    async def test_an_episode_row_writes_its_own_video_id_to_the_series_item(self, env):
        user = env_user(env)
        raw = stremio_item(
            SHOW,
            "series",
            "Show",
            last=OLDER,
            offset=2 * MIN,
            duration=EP_LEN,
            video_id=f"{SHOW}:1:3",
        )
        progress_row(
            env,
            item_id=f"{SHOW}:1:4",
            title_id=SHOW,
            kind="series",
            position=12 * MIN,
            duration=EP_LEN,
            updated=NOW - 1_000,
            season=1,
            episode=4,
        )
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["video_id"] == f"{SHOW}:1:4"
        assert item["state"]["timeOffset"] == 12 * MIN and item["state"]["duration"] == EP_LEN

    async def test_a_watched_row_zeroes_the_offset_and_counts_as_watched(self, env):
        user = env_user(env)
        raw = stremio_item(FILM, "movie", "S", last=OLDER, offset=1 * MIN, duration=MOVIE_LEN)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=int(MOVIE_LEN * 0.95),
            duration=MOVIE_LEN,
            updated=NOW - 1_000,
        )
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["timeOffset"] == 0 and item["state"]["timesWatched"] == 1
        assert item["state"]["lastWatched"] == iso_from_ms(NOW - 1_000)

    async def test_a_watched_episode_sets_its_bit_and_zeroes_the_offset(self, env):
        user = env_user(env)
        raw = stremio_item(SHOW, "series", "Show", last=OLDER, offset=0, duration=0)
        progress_row(
            env,
            item_id=f"{SHOW}:1:2",
            title_id=SHOW,
            kind="series",
            position=EP_LEN,
            duration=EP_LEN,
            updated=NOW - 1_000,
            season=1,
            episode=2,
        )
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["timeOffset"] == 0

        assert parse_watched_field(item["state"]["watched"]).get(1)

    async def test_a_title_stremio_lacks_is_added_when_it_is_wanted(self, env):
        user = env_user(env)
        states_of(env).set(
            user, FILM, WANT_TO_WATCH, True, type="movie", name="Shawshank", at_ms=1, now_ms=NOW
        )
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=2 * MIN,
            duration=MOVIE_LEN,
            updated=NOW - 1_000,
            name="Shawshank",
        )
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [], NOW)
        assert (
            item["_id"] == FILM
            and item["removed"] is False
            and item["state"]["timeOffset"] == 2 * MIN
        )

    async def test_a_title_stremio_lacks_and_not_wanted_is_added_only_past_the_resume_minimum(
        self, env
    ):
        user = env_user(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=500,
            duration=MOVIE_LEN,
            updated=NOW - 1_000,
            name="S",
        )
        result, changes = await StremioStateSync(env.svc).reconcile(user, [], NOW)
        assert changes == [] and result.progress_pushed == 0

    async def test_a_removal_here_clears_the_offset_in_stremio(self, env):
        user = env_user(env)
        raw = stremio_item(FILM, "movie", "S", last=OLDER, offset=3 * MIN, duration=MOVIE_LEN)
        FilmProgress(env.svc.db).remove(user, FILM, NOW - 1_000)
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["timeOffset"] == 0

    async def test_a_series_title_dismissal_clears_offset_but_keeps_episode_video_id(self, env):
        user = env_user(env)
        episode = f"{SHOW}:1:4"
        progress_row(
            env,
            item_id=episode,
            title_id=SHOW,
            kind="series",
            position=12 * MIN,
            duration=EP_LEN,
            updated=NOW - 60_000,
            name="Show",
            season=1,
            episode=4,
        )
        FilmProgress(env.svc.db).remove(user, SHOW, NOW - 1_000)
        raw = stremio_item(
            SHOW, "series", "Show", last=OLDER, offset=5 * MIN, duration=EP_LEN, video_id=episode
        )
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["timeOffset"] == 0
        assert item["state"].get("video_id") == episode

    async def test_a_really_watched_stremio_episode_still_moves_the_series_to_the_front(self, env):
        user = env_user(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=NOW - 3_600_000,
            name="Film",
        )
        progress_row(
            env,
            item_id=f"{SHOW}:1:2",
            title_id=SHOW,
            kind="series",
            position=10 * MIN,
            duration=EP_LEN,
            updated=NOW - 7_200_000,
            name="Show",
            season=1,
            episode=2,
        )
        film_item = stremio_item(
            FILM,
            "movie",
            "Film",
            last=iso_from_ms(NOW - 3_600_000),
            offset=5 * MIN,
            duration=MOVIE_LEN,
        )
        item = stremio_item(
            SHOW,
            "series",
            "Show",
            last=iso_from_ms(NOW - 60_000),
            offset=12 * MIN,
            duration=EP_LEN,
            video_id=f"{SHOW}:1:4",
        )
        await connect(env, [film_item, item])
        result, _ = await StremioStateSync(env.svc).reconcile(user, [film_item, item], NOW)
        assert result.progress_pulled == 1
        rows = list(FilmProgress(env.svc.db).rows(user).values())
        cards, _ = derive_continue(rows, [], {}, {}, NOW)
        assert [card["title_id"] for card in cards][0] == SHOW

    async def test_three_syncs_leave_a_series_nobody_watches_in_place(self, env):
        user = env_user(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=5 * MIN,
            duration=MOVIE_LEN,
            updated=NOW - 30_000,
            name="Film",
        )
        progress_row(
            env,
            item_id=f"{SHOW}:4:17",
            title_id=SHOW,
            kind="series",
            position=10 * MIN,
            duration=EP_LEN,
            updated=NOW - 3_600_000,
            name="Farscape",
            season=4,
            episode=17,
        )
        newer = NOW - 60_000
        states_of(env).set(
            user,
            SHOW,
            WATCHED,
            True,
            video_id=f"{SHOW}:4:18",
            type="series",
            name="Farscape",
            at_ms=NOW - 600_000,
            now_ms=NOW,
        )
        raw = stremio_item(
            SHOW,
            "series",
            "Farscape",
            last=iso_from_ms(newer),
            offset=5_500,
            duration=30_000,
            video_id=f"{SHOW}:4:20",
        )
        raw["state"]["watched"] = watched_field(f"{SHOW}:4:20", 20, [19])
        film_item = stremio_item(
            FILM,
            "movie",
            "Film",
            last=iso_from_ms(NOW - 10_000),
            offset=5 * MIN,
            duration=MOVIE_LEN,
        )
        await connect(env, [film_item, raw])
        sync = StremioStateSync(env.svc)

        def order():
            rows = list(FilmProgress(env.svc.db).rows(user).values())
            cards, _ = derive_continue(rows, [], {}, {}, NOW)
            return [card["title_id"] for card in cards]

        before = order()
        assert before == [FILM, SHOW]
        first_result, first_changes = await sync.reconcile(user, [film_item, raw], NOW)
        assert first_result.pushed == 1 and len(first_changes) == 1
        pushed = first_changes[0]
        assert pushed["state"]["lastWatched"] == iso_from_ms(newer)
        assert order() == before
        second_result, second_changes = await sync.reconcile(user, [film_item, pushed], NOW + 1_000)
        assert second_result.pushed == 0 and second_changes == []
        assert pushed["state"]["lastWatched"] == iso_from_ms(newer)
        assert order() == before
        third_result, third_changes = await sync.reconcile(user, [film_item, pushed], NOW + 2_000)
        assert third_result.pushed == 0 and third_changes == []
        assert pushed["state"]["lastWatched"] == iso_from_ms(newer)
        assert order() == before


class TestStateWinsOverPosition:
    async def test_a_film_marked_watched_after_a_stop_is_not_resumed_in_stremio(self, env):
        user = env_user(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=40 * MIN,
            duration=MOVIE_LEN,
            updated=NOW - 5_000,
            name="Shawshank",
        )
        states_of(env).set(
            user, FILM, WATCHED, True, type="movie", name="Shawshank", at_ms=NOW - 1_000, now_ms=NOW
        )
        raw = stremio_item(FILM, "movie", "Shawshank", last=OLDER, offset=0, duration=MOVIE_LEN)
        raw["state"]["timesWatched"] = 0
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["timesWatched"] == 1
        assert item["state"]["timeOffset"] == 0
        assert item["state"]["lastWatched"] == iso_from_ms(NOW - 1_000)

    async def test_a_film_unmarked_after_a_finish_stays_unwatched_in_stremio(self, env):
        user = env_user(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=int(MOVIE_LEN * 0.95),
            duration=MOVIE_LEN,
            updated=NOW - 5_000,
            name="Shawshank",
        )
        states_of(env).set(
            user,
            FILM,
            WATCHED,
            False,
            type="movie",
            name="Shawshank",
            at_ms=NOW - 1_000,
            now_ms=NOW,
        )
        raw = stremio_item(FILM, "movie", "Shawshank", last=OLDER, offset=0, duration=MOVIE_LEN)
        raw["state"]["timesWatched"] = 1
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["timesWatched"] == 0

    async def test_a_film_unmarked_in_stremio_during_the_sync_is_not_re_marked(self, env):
        user = env_user(env)
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=int(MOVIE_LEN * 0.95),
            duration=MOVIE_LEN,
            updated=NOW - 5_000,
            name="Shawshank",
        )
        states_of(env).set(
            user,
            FILM,
            WATCHED,
            True,
            type="movie",
            name="Shawshank",
            at_ms=NOW - 10_000,
            now_ms=NOW,
        )
        raw = stremio_item(FILM, "movie", "Shawshank", last=OLDER, offset=0, duration=MOVIE_LEN)
        raw["state"]["timesWatched"] = 0
        raw["_mtime"] = iso_from_ms(NOW - 1_000)
        _, changes = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert all(c["state"].get("timesWatched", 0) == 0 for c in changes)
        assert all(c["state"].get("timeOffset", 0) == 0 for c in changes)

    async def test_an_episode_marked_watched_in_stremio_during_the_sync_keeps_its_offset(self, env):
        user = env_user(env)
        progress_row(
            env,
            item_id=f"{SHOW}:1:2",
            title_id=SHOW,
            kind="series",
            position=18 * MIN,
            duration=EP_LEN,
            updated=NOW - 5_000,
            name="Show",
            season=1,
            episode=2,
        )
        raw = stremio_item(SHOW, "series", "Show", last=OLDER, offset=0, duration=0)
        place_episode(raw["state"], SHOW, 1, 2, True)
        raw["_mtime"] = iso_from_ms(NOW - 1_000)
        _, changes = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert all(c["state"].get("lastWatched") != iso_from_ms(NOW - 5_000) for c in changes)
        assert all(c["state"].get("timeOffset", 0) == 0 for c in changes)


class TestSwitchAndDebounce:
    async def test_a_push_waiting_for_the_timer_is_dropped_when_the_switch_goes_off(self, env):
        env.cfg.films.stremio.push_delay_s = 0.05
        store = await connect(env, [])
        user = env_user(env)
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        progress_row(
            env,
            item_id=FILM,
            title_id=FILM,
            kind="movie",
            position=3 * MIN,
            duration=MOVIE_LEN,
            updated=NOW - 1_000,
            name="Shawshank",
        )
        sync = StremioStateSync(env.svc)
        sync.kick_progress(user)
        sync.prefs.set_enabled(user, False)
        await asyncio.sleep(0.2)
        assert store.puts == []
        assert env.svc.stremio_progress_push[user]["timer"] is None

    async def test_a_state_push_waiting_for_the_timer_is_dropped_when_the_switch_goes_off(
        self, env
    ):
        env.cfg.films.stremio.push_delay_s = 0.05
        store = await connect(env, [])
        user = env_user(env)
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        states_of(env).set(
            user,
            FILM,
            WANT_TO_WATCH,
            True,
            type="movie",
            name="Shawshank",
            at_ms=NOW - 1_000,
            now_ms=NOW,
        )
        sync = StremioStateSync(env.svc)
        sync.kick(user)
        sync.prefs.set_enabled(user, False)
        await asyncio.sleep(0.2)
        assert store.puts == []
        assert user not in sync._timers

    async def test_an_undecryptable_stremio_key_does_not_fail_the_put(self, env, monkeypatch):
        env.cfg.films.stremio.push_delay_s = 0.01
        await connect(env, [])
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})

        def unreadable(user, name):
            raise SecretsUnavailable("a secret was written with another master key")

        monkeypatch.setattr(env.svc.secrets, "get", unreadable)
        r = await env.client.put(
            "/v1/films/progress", json={"items": [_item(position=3 * MIN, updated=NOW - 1_000)]}
        )
        assert r.status_code == 200 and r.json()["stored"] == 1
        assert row_of(env, FILM)["position_ms"] == 3 * MIN

    async def test_the_switch_off_schedules_no_progress_push(self, env):
        await connect(env, [])
        sync = StremioStateSync(env.svc)
        sync.kick_progress(env_user(env))
        assert env.svc.stremio_progress_push == {}

    async def test_two_puts_inside_a_minute_are_one_push(self, env):
        env.cfg.films.stremio.push_delay_s = 0.05
        store = await connect(env, [])
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        await env.client.put(
            "/v1/films/progress",
            json={"items": [_item(position=3 * MIN, updated=NOW - 2_000)]},
        )
        await env.client.put(
            "/v1/films/progress",
            json={"items": [_item(position=4 * MIN, updated=NOW - 1_000)]},
        )
        for _ in range(60):
            if store.puts:
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.2)
        assert len(store.puts) == 1
        [change] = store.puts[0]["changes"]
        assert change["state"]["timeOffset"] == 4 * MIN
        slot = env.svc.stremio_progress_push[env_user(env)]
        assert slot["timer"] is None and slot["last"] is not None
        env.cfg.films.stremio.push_delay_s = 0.05

    async def test_a_put_in_the_minute_after_a_push_waits_for_the_gap(self, env):
        env.cfg.films.stremio.push_delay_s = 0.01
        store = await connect(env, [])
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        await env.client.put(
            "/v1/films/progress", json={"items": [_item(position=3 * MIN, updated=NOW - 2_000)]}
        )
        for _ in range(60):
            if store.puts:
                break
            await asyncio.sleep(0.05)
        await env.client.put(
            "/v1/films/progress", json={"items": [_item(position=4 * MIN, updated=NOW - 1_000)]}
        )
        slot = env.svc.stremio_progress_push[env_user(env)]
        assert slot["timer"] is not None
        assert (
            slot["timer"].when() - asyncio.get_running_loop().time() > PROGRESS_PUSH_MIN_GAP_S - 5
        )
        slot["timer"].cancel()
        slot["timer"] = None

    async def test_a_stremio_error_does_not_fail_the_put_and_is_recorded(self, env):
        env.cfg.films.stremio.push_delay_s = 0.01
        await connect(env, [])
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        env.svc.stremio_transport = httpx.MockTransport(lambda r: httpx.Response(500, text="down"))
        r = await env.client.put(
            "/v1/films/progress", json={"items": [_item(position=3 * MIN, updated=NOW - 1_000)]}
        )
        assert r.status_code == 200 and r.json()["stored"] == 1
        for _ in range(60):
            status = (await env.client.get("/v1/films/stremio/sync")).json()
            if status["last"] is not None:
                break
            await asyncio.sleep(0.05)
        assert status["last"]["error"] and status["last"]["progress_pushed"] == 0


def _item(*, position, updated):
    return {
        "id": FILM,
        "title_id": FILM,
        "type": "movie",
        "name": "Shawshank",
        "position_ms": position,
        "duration_ms": MOVIE_LEN,
        "updated_ms": updated,
        "device": "TV 1",
    }


def test_the_one_time_migration_removes_only_stremio_error_clip_rows(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE film_progress(user TEXT NOT NULL, id TEXT NOT NULL, title_id TEXT NOT NULL,"
        " type TEXT NOT NULL DEFAULT 'movie', name TEXT NOT NULL DEFAULT '', poster TEXT NOT NULL DEFAULT '',"
        " season INTEGER, episode INTEGER, position_ms INTEGER NOT NULL DEFAULT 0,"
        " duration_ms INTEGER NOT NULL DEFAULT 0, updated_ms INTEGER NOT NULL DEFAULT 0,"
        " device TEXT NOT NULL DEFAULT '', removed INTEGER NOT NULL DEFAULT 0,"
        " seq INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user, id))"
    )
    rows = [
        ("u", "bad", "Stremio", 30_000, 5_500, 0),
        ("u", "removed", "Stremio", 30_000, 0, 1),
        ("u", "long", "Stremio", 2_700_000, 5_500, 0),
        ("u", "far", "Stremio", 30_000, 60_000, 0),
        ("u", "tv", "TV 1", 30_000, 5_500, 0),
    ]
    conn.executemany(
        "INSERT INTO film_progress(user,id,title_id,device,duration_ms,position_ms,removed)"
        " VALUES(?,?,'tt0000001',?,?,?,?)",
        rows,
    )
    conn.commit()
    conn.close()
    database = Database(str(path))
    assert [row["id"] for row in database.all("SELECT id FROM film_progress ORDER BY id")] == [
        "far",
        "long",
        "removed",
        "tv",
    ]
    database.close()
