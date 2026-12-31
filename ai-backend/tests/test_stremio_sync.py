"""The two-way sync of Want to watch and Watched with Stremio (fixtures shaped like the stremio-core types; no real account)."""

from __future__ import annotations

import json

import httpx
import pytest

from tests.test_films import public
from tests.test_stremio import Login, item_at, library_item, watched_field
from tests.test_stremio_routes import KEY  # noqa: F401 - the secrets key fixture below needs it
from utubot import secretstore as ss
from utubot.config import StremioConfig
from utubot.film_states import LIKED, WANT_TO_WATCH, WATCHED, FilmStates
from utubot.stremio import (
    LibraryItem,
    StremioClient,
    StremioError,
    parse_watched_field,
    watched_episodes,
)
from utubot.stremio_sync import (
    FilmPrefs,
    StremioStateSync,
    decide,
    iso_from_ms,
    new_library_item,
    place_episode,
)

FILM = "tt0111161"
SHOW = "tt0944947"
NOW = 1_800_000_000_000
LATER = "2027-01-15T10:00:00.000Z"  # after NOW
EARLIER = "2026-11-20T19:30:00.000Z"  # before NOW
PUT_URL = "https://api.strem.io/api/datastorePut"


@pytest.fixture
def cfg(cfg, monkeypatch):
    monkeypatch.setenv(cfg.security.secrets_key_env, ss.new_master_key())
    return cfg


class Datastore:
    """A fake Stremio datastore: ``datastoreGet`` returns the items, ``datastorePut`` records the request."""

    def __init__(self, items: list[dict]):
        self.items = items
        self.puts: list[dict] = []
        self.put_path: str | None = None

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)

            if request.url.path.endswith("datastorePut"):
                self.puts.append(body)
                self.put_path = str(request.url)
                return httpx.Response(200, json={"result": {"success": True}})

            return httpx.Response(200, json={"result": self.items})

        return httpx.MockTransport(handler)


async def connect(env, items):
    env.svc.stremio_transport = Login().transport()
    r = await env.client.post(
        "/v1/films/stremio/login", json={"email": "o@example.com", "password": "pw"}
    )
    assert r.status_code == 200, r.text
    store = Datastore(items)
    env.svc.stremio_transport = store.transport()
    return store


def states_of(env):
    return FilmStates(env.svc.db)


def put(env, title, state, on, at, *, video="", type_="movie", name="Name"):
    states_of(env).set(
        "default" if False else env_user(env),
        title,
        state,
        on,
        video_id=video,
        type=type_,
        name=name,
        at_ms=at,
        now_ms=NOW + 10_000,
        origin="web",
    )


def env_user(env):
    return next(iter(env.cfg.users)).name if hasattr(env.cfg, "users") else "u"


class TestPieces:
    def test_the_put_request_is_the_stremio_core_datastore_put(self):
        assert StremioConfig().datastore_put_url == PUT_URL

    async def test_put_library_posts_collection_and_changes_and_needs_success(self):
        seen = {}

        def handler(request):
            seen.update(
                url=str(request.url), method=request.method, body=json.loads(request.content)
            )
            return httpx.Response(200, json={"result": {"success": True}})

        client = StremioClient(
            StremioConfig(), transport=httpx.MockTransport(handler), resolver=public
        )
        change = library_item(FILM, "movie", "Shawshank")
        await client.put_library("KEY", [change])
        assert seen["url"].endswith("/api/datastorePut") and seen["method"] == "POST"
        assert seen["body"] == {"authKey": "KEY", "collection": "libraryItem", "changes": [change]}

        bad = StremioClient(
            StremioConfig(),
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, json={"result": {"ok": 1}})
            ),
            resolver=public,
        )
        with pytest.raises(StremioError):
            await bad.put_library("KEY", [change])

    def test_iso_time_has_the_stremio_shape(self):
        assert iso_from_ms(1_795_978_565_857) == "2026-11-29T18:56:05.857Z"

    def test_a_new_library_item_is_a_non_removed_non_temp_item_with_a_default_state(self):
        item = new_library_item(FILM, "movie", "Shawshank", "https://p/x.jpg", NOW)
        assert item["_id"] == FILM and item["removed"] is False and item["temp"] is False
        assert item["_mtime"] == item["_ctime"] == iso_from_ms(NOW)
        assert item["state"]["timesWatched"] == 0 and item["state"]["watched"] is None
        assert item["posterShape"] == "poster"

    @pytest.mark.parametrize(
        ("ours", "remote_on", "remote_at", "expect"),
        [
            (None, True, 5, "pull"),
            (None, False, 5, None),
            ((True, 10), True, 99, None),
            ((True, 10), False, 20, "pull"),
            ((True, 30), False, 20, "push"),
            ((False, 10), True, 20, "pull"),
            ((False, 30), True, 20, "push"),
            ((True, 30), None, 0, "push"),
            ((False, 30), None, 0, None),
        ],
    )
    def test_the_newest_change_wins(self, ours, remote_on, remote_at, expect):
        assert decide(ours, remote_on, remote_at) == expect

    def test_a_new_watched_field_marks_one_episode_and_decodes_back(self):
        state = {"watched": None}
        assert place_episode(state, SHOW, 1, 3, True)
        field = parse_watched_field(state["watched"])
        assert field.anchor_video == f"{SHOW}:1:3" and field.anchor_length == 3 and field.get(2)
        assert not field.get(0)

    def test_an_episode_is_placed_relative_to_the_anchor_and_other_bits_stay(self):
        state = {"watched": watched_field(f"{SHOW}:1:5", 5, [0, 1, 4])}
        assert place_episode(state, SHOW, 1, 7, True)
        field = parse_watched_field(state["watched"])
        assert (field.anchor_video, field.anchor_length) == (f"{SHOW}:1:7", 7)
        assert [i for i in range(8) if field.get(i)] == [0, 1, 4, 6]
        assert place_episode(state, SHOW, 1, 2, False)
        field = parse_watched_field(state["watched"])
        assert [i for i in range(8) if field.get(i)] == [0, 4, 6]

    def test_an_episode_of_another_season_than_the_anchor_is_not_placed_and_nothing_changes(self):
        original = watched_field(f"{SHOW}:1:5", 5, [0, 4])
        state = {"watched": original}
        assert not place_episode(state, SHOW, 2, 1, True)
        assert state["watched"] == original


class TestReconcile:
    async def test_stremio_changes_come_in_with_the_origin_stremio(self, env):
        items = [
            item_at(FILM, "movie", "Shawshank", EARLIER, state={"timesWatched": 1}),
            item_at(
                SHOW,
                "series",
                "Show",
                EARLIER,
                state={
                    "watched": watched_field(f"{SHOW}:1:3", 3, [0, 2]),
                    "video_id": f"{SHOW}:1:3",
                },
            ),
        ]
        await connect(env, items)
        sync = StremioStateSync(env.svc)
        user = env_user(env)
        result, changes = await sync.reconcile(user, items, NOW)
        assert (result.pulled, changes) == (5, [])
        got = {
            (i["title_id"], i["video_id"], i["state"], i["origin"])
            for i in states_of(env).snapshot(user)["items"]
        }
        assert got == {
            (FILM, "", WANT_TO_WATCH, "stremio"),
            (FILM, "", WATCHED, "stremio"),
            (SHOW, "", WANT_TO_WATCH, "stremio"),
            (SHOW, f"{SHOW}:1:1", WATCHED, "stremio"),
            (SHOW, f"{SHOW}:1:3", WATCHED, "stremio"),
        }

    async def test_a_newer_removal_in_stremio_turns_want_to_watch_off_here(self, env):
        user = env_user(env)
        states_of(env).set(
            user, FILM, WANT_TO_WATCH, True, type="movie", name="S", at_ms=1_000, now_ms=NOW
        )
        items = [item_at(FILM, "movie", "S", EARLIER, removed=True)]
        await connect(env, items)
        await StremioStateSync(env.svc).reconcile(user, items, NOW)
        assert states_of(env).snapshot(user)["items"] == []

    async def test_a_newer_change_here_is_pushed_and_keeps_the_rest_of_the_item(self, env):
        user = env_user(env)
        raw = item_at(
            FILM,
            "movie",
            "Shawshank",
            EARLIER,
            removed=True,
            state={"timeOffset": 4_000_000, "duration": 8_000_000},
        )
        states_of(env).set(
            user, FILM, WANT_TO_WATCH, True, type="movie", name="Shawshank", at_ms=NOW, now_ms=NOW
        )
        states_of(env).set(
            user, FILM, WATCHED, True, type="movie", name="Shawshank", at_ms=NOW, now_ms=NOW
        )
        result, changes = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert (result.pushed, result.pulled) == (2, 0)
        [item] = changes
        assert item["removed"] is False and item["temp"] is False
        assert item["state"]["timesWatched"] == 1 and item["state"]["timeOffset"] == 0
        assert item["state"]["duration"] == 8_000_000 and item["poster"] == raw["poster"]
        assert item["_mtime"] == iso_from_ms(NOW)
        assert raw["removed"] is True  # the fixture is not modified in place

    async def test_unwatching_a_film_resets_the_watch_counters(self, env):
        user = env_user(env)
        raw = item_at(FILM, "movie", "S", EARLIER, state={"timesWatched": 3, "flaggedWatched": 1})
        states_of(env).set(
            user, FILM, WATCHED, True, type="movie", name="S", at_ms=1_000, now_ms=NOW
        )
        states_of(env).set(
            user, FILM, WATCHED, False, type="movie", name="S", at_ms=NOW, now_ms=NOW
        )
        _, changes = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert (
            changes[0]["state"]["timesWatched"] == 0 and changes[0]["state"]["flaggedWatched"] == 0
        )

    async def test_a_title_stremio_does_not_have_is_added_as_a_new_library_item(self, env):
        user = env_user(env)
        states_of(env).set(
            user, FILM, WANT_TO_WATCH, True, type="movie", name="Shawshank", at_ms=NOW, now_ms=NOW
        )
        result, changes = await StremioStateSync(env.svc).reconcile(user, [], NOW)
        assert result.pushed == 1
        assert changes == [{**new_library_item(FILM, "movie", "Shawshank", "", NOW)}]

    async def test_a_title_without_a_known_name_is_skipped_not_invented(self, env):
        user = env_user(env)
        states_of(env).set(user, FILM, WANT_TO_WATCH, True, at_ms=NOW, now_ms=NOW)
        result, changes = await StremioStateSync(env.svc).reconcile(user, [], NOW)
        assert changes == [] and result.skipped == 1

    async def test_liked_and_disliked_never_go_to_stremio(self, env):
        user = env_user(env)
        states_of(env).set(user, FILM, LIKED, True, type="movie", name="S", at_ms=NOW, now_ms=NOW)
        result, changes = await StremioStateSync(env.svc).reconcile(user, [], NOW)
        assert changes == [] and result.pushed == 0

    async def test_an_episode_in_another_season_stays_here_and_is_counted(self, env):
        user = env_user(env)
        raw = item_at(
            SHOW, "series", "Show", EARLIER, state={"watched": watched_field(f"{SHOW}:1:5", 5, [4])}
        )
        states_of(env).set(
            user,
            SHOW,
            WATCHED,
            True,
            video_id=f"{SHOW}:2:1",
            type="series",
            name="Show",
            at_ms=NOW,
            now_ms=NOW,
        )
        result, changes = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert changes == [] and result.skipped == 1

    async def test_a_watched_episode_stremio_cannot_prove_is_pushed_once_and_keeps_the_mark_time(
        self, env
    ):
        user = env_user(env)
        watched_at = NOW - 600_000
        raw = item_at(
            SHOW,
            "series",
            "Farscape",
            EARLIER,
            state={
                "watched": watched_field(f"{SHOW}:4:20", 20, [19]),
                "video_id": f"{SHOW}:4:20",
                "timeOffset": 5_500,
                "duration": 30_000,
                "lastWatched": EARLIER,
            },
        )
        states_of(env).set(
            user,
            SHOW,
            WATCHED,
            True,
            video_id=f"{SHOW}:4:18",
            type="series",
            name="Farscape",
            at_ms=watched_at,
            now_ms=NOW,
        )
        await connect(env, [raw])
        sync = StremioStateSync(env.svc)
        first_result, first_changes = await sync.reconcile(user, [raw], NOW)
        assert first_result.pushed == 1 and len(first_changes) == 1
        pushed = first_changes[0]
        field = parse_watched_field(pushed["state"]["watched"])
        assert field.get(17) and field.get(19)
        assert pushed["state"]["lastWatched"] == iso_from_ms(watched_at)
        assert watched_episodes(LibraryItem.parse(pushed)) == {(4, 20)}
        second_result, second_changes = await sync.reconcile(user, [pushed], NOW + 1_000)
        assert second_result.pushed == 0 and second_changes == []
        assert pushed["state"]["lastWatched"] == iso_from_ms(watched_at)
        third_result, third_changes = await sync.reconcile(user, [pushed], NOW + 2_000)
        assert third_result.pushed == 0 and third_changes == []
        assert pushed["state"]["lastWatched"] == iso_from_ms(watched_at)

    async def test_a_watched_episode_bit_already_in_stremio_is_not_pushed_again(self, env):
        user = env_user(env)
        raw = item_at(
            SHOW,
            "series",
            "Farscape",
            EARLIER,
            state={"watched": watched_field(f"{SHOW}:4:20", 20, [17, 19])},
        )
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
        await connect(env, [raw])
        result, changes = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert result.pushed == 0 and changes == []

    async def test_pushing_a_watched_episode_never_moves_last_watched_to_now(self, env):
        user = env_user(env)
        newer = NOW - 60_000
        raw = item_at(
            SHOW,
            "series",
            "Farscape",
            EARLIER,
            state={
                "watched": watched_field(f"{SHOW}:4:20", 20, [19]),
                "lastWatched": iso_from_ms(newer),
            },
        )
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
        await connect(env, [raw])
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        assert item["state"]["lastWatched"] == iso_from_ms(newer)

    async def test_an_episode_of_the_anchor_season_is_pushed_into_the_bitfield(self, env):
        user = env_user(env)
        raw = item_at(
            SHOW, "series", "Show", EARLIER, state={"watched": watched_field(f"{SHOW}:1:5", 5, [4])}
        )
        states_of(env).set(
            user,
            SHOW,
            WATCHED,
            True,
            video_id=f"{SHOW}:1:2",
            type="series",
            name="Show",
            at_ms=NOW,
            now_ms=NOW,
        )
        _, [item] = await StremioStateSync(env.svc).reconcile(user, [raw], NOW)
        field = parse_watched_field(item["state"]["watched"])
        assert field.get(1) and field.get(4) and field.anchor_video == f"{SHOW}:1:5"


class TestRoutes:
    async def test_the_switch_is_off_by_default_and_a_state_change_does_not_touch_stremio(
        self, env
    ):
        store = await connect(env, [item_at(FILM, "movie", "S", EARLIER)])
        status = (await env.client.get("/v1/films/stremio/sync")).json()
        assert status["enabled"] is False and status["connected"] is True
        assert status["local_only"] == ["liked", "disliked"]
        r = await env.client.put(
            "/v1/films/states",
            json={
                "title_id": SHOW,
                "state": "want_to_watch",
                "on": True,
                "type": "series",
                "name": "Show",
            },
        )
        assert r.status_code == 200
        assert (await env.client.post("/v1/films/stremio/sync")).status_code == 400
        assert store.puts == []

    async def test_turning_the_switch_on_needs_an_account(self, env):
        r = await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        assert r.status_code == 400
        assert (
            await env.client.put("/v1/films/stremio/sync", json={"enabled": "yes"})
        ).status_code == 400

    async def test_sync_now_pushes_a_new_title_with_the_stremio_core_payload_and_pulls_the_rest(
        self, env
    ):
        store = await connect(env, [item_at(FILM, "movie", "Shawshank", EARLIER)])
        await env.client.put(
            "/v1/films/states",
            json={
                "title_id": SHOW,
                "state": "want_to_watch",
                "on": True,
                "type": "series",
                "name": "Show",
            },
        )
        await env.client.put(
            "/v1/films/states", json={"title_id": SHOW, "state": "liked", "on": True}
        )
        assert (await env.client.put("/v1/films/stremio/sync", json={"enabled": True})).json()[
            "enabled"
        ] is True
        r = await env.client.post("/v1/films/stremio/sync")
        assert r.status_code == 200, r.text
        assert r.json()["last"]["pushed"] == 1 and r.json()["last"]["pulled"] == 1
        [put_body] = store.puts
        assert store.put_path.endswith("/api/datastorePut")
        assert set(put_body) == {"authKey", "collection", "changes"}
        assert put_body["authKey"] == "the-auth-key" and put_body["collection"] == "libraryItem"
        [change] = put_body["changes"]
        assert change["_id"] == SHOW and change["type"] == "series" and change["removed"] is False
        assert "liked" not in json.dumps(put_body)
        titles = {
            t["title_id"]: t["states"]
            for t in (await env.client.get("/v1/films/states/titles")).json()["titles"]
        }
        assert titles[FILM] == ["want_to_watch"]

    async def test_a_tv_change_is_pushed_after_the_delay_when_the_switch_is_on(self, env):
        import asyncio

        env.cfg.films.stremio.push_delay_s = 0.0
        store = await connect(env, [])
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        await env.client.put(
            "/v1/films/states",
            json={
                "title_id": FILM,
                "state": "want_to_watch",
                "on": True,
                "type": "movie",
                "name": "Shawshank",
            },
        )
        for _ in range(50):
            if store.puts:
                break
            await asyncio.sleep(0.05)
        assert len(store.puts) == 1 and store.puts[0]["changes"][0]["_id"] == FILM

    async def test_films_open_syncs_only_when_the_last_sync_is_old(self, env):
        store = await connect(env, [item_at(FILM, "movie", "S", EARLIER)])
        await env.client.put("/v1/films/stremio/sync", json={"enabled": True})
        await env.client.post("/v1/films/stremio/import")
        calls = []
        original = store.transport()

        def counting(request):
            calls.append(request.url.path)
            return original.handler(request)

        env.svc.stremio_transport = httpx.MockTransport(counting)
        await env.client.get("/v1/films/library")
        assert calls == []  # just synced: nothing is due
        env.svc.db.execute("UPDATE film_prefs SET synced_at=1")
        await env.client.get("/v1/films/library")
        assert calls and all(path.endswith("datastoreGet") for path in calls)


def test_prefs_default_to_off(env=None):
    from utubot.db import Database

    database = Database(":memory:")
    prefs = FilmPrefs(database)
    assert prefs.enabled("u") is False and prefs.status("u")["last"] is None
    prefs.set_enabled("u", True)
    assert prefs.enabled("u") is True
    database.close()
