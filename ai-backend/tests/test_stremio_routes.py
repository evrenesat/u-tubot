"""The Stremio routes: login keeps the auth key, import reads the library (both await the client)."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from tests.test_stremio import Library, Login, item_at, library_item
from utubot import secretstore as ss

KEY = ss.new_master_key()


@pytest.fixture
def cfg(cfg, monkeypatch):
    monkeypatch.setenv(cfg.security.secrets_key_env, KEY)
    return cfg


async def test_login_stores_the_auth_key_and_import_reads_the_library(env):
    env.svc.stremio_transport = Login(auth="the-auth-key").transport()
    r = await env.client.post(
        "/v1/films/stremio/login", json={"email": "owner@example.com", "password": "pw"}
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}
    assert (await env.client.get("/v1/films/stremio/status")).json() == {"set": True}

    items = [library_item("tt0111161", "movie", "Shawshank", timeOffset=5_400_000)]
    library = Library(items)
    env.svc.stremio_transport = library.transport()
    r = await env.client.post("/v1/films/stremio/import")
    assert r.status_code == 200, r.text
    assert library.seen["authKey"] == "the-auth-key"
    body = r.json()
    assert body["resume"] == 1
    assert body["unmapped"] == 0
    assert body["items"][0]["id"] == "tt0111161"
    assert body["items"][0]["position_ms"] == 5_400_000


async def test_a_refused_login_is_a_clear_error_not_a_500(env):
    error = {"message": "Wrong passphrase", "code": 2}
    env.svc.stremio_transport = Login(error=error).transport()
    r = await env.client.post(
        "/v1/films/stremio/login", json={"email": "owner@example.com", "password": "bad"}
    )
    assert r.status_code == 400, r.text
    assert r.json() == {"error": "Wrong passphrase"}
    assert (await env.client.get("/v1/films/stremio/status")).json() == {"set": False}


async def connect(env):
    env.svc.stremio_transport = Login(auth="the-auth-key").transport()
    r = await env.client.post(
        "/v1/films/stremio/login", json={"email": "owner@example.com", "password": "pw"}
    )
    assert r.status_code == 200, r.text


def mixed_library():
    series = item_at(
        "tt0944947",
        "series",
        "Show",
        "2026-11-10T10:00:00Z",
        state={"timeOffset": 1, "video_id": "tt0944947:1:2"},
    )
    return [
        item_at("tt0111161", "movie", "Old", "2026-11-01T10:00:00Z", state={"timeOffset": 5000}),
        item_at("tt0068646", "movie", "New", "2026-11-20T10:00:00Z", state={"timeOffset": 9000}),
        series,
        library_item("tt0109830", "movie", "Seen", timesWatched=1),
    ]


async def test_the_library_is_empty_and_not_connected_before_login(env):
    r = await env.client.get("/v1/films/library")
    assert r.status_code == 200
    assert r.json() == {"connected": False, "synced_at": None, "items": [], "continue": []}


async def test_an_import_keeps_the_library_and_the_tv_reads_it_without_stremio(env):
    await connect(env)
    env.svc.stremio_transport = Library(mixed_library()).transport()
    assert (await env.client.post("/v1/films/stremio/import")).status_code == 200

    # The TV's read must not reach Stremio: with no transport it would try the real host.
    env.svc.stremio_transport = httpx.MockTransport(lambda request: pytest.fail("asked Stremio"))
    r = await env.client.get("/v1/films/library")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True
    assert body["synced_at"] > 0
    assert [e["title_id"] for e in body["continue"]][:2] == ["tt0068646", "tt0944947"]
    assert len(body["continue"]) == 3
    assert body["watchlist"] == 3


async def test_a_connected_account_never_read_is_read_on_the_first_get(env):
    await connect(env)
    library = Library(mixed_library())
    env.svc.stremio_transport = library.transport()
    r = await env.client.get("/v1/films/library")
    assert r.status_code == 200, r.text
    assert library.seen["authKey"] == "the-auth-key"
    assert len(r.json()["continue"]) == 3


async def test_the_daily_refresh_reads_only_the_libraries_that_are_due(env):
    from utubot.stremio_library import FilmsLibrary

    await connect(env)
    library = Library(mixed_library())
    env.svc.stremio_transport = library.transport()
    keeper = FilmsLibrary(env.svc)
    assert await keeper.refresh_due() == 1

    library.seen = None
    assert await keeper.refresh_due() == 0
    assert library.seen is None

    day = env.svc.cfg.films.stremio.refresh_interval_s
    assert await keeper.refresh_due(now=time.time() + day + 1) == 1
    assert library.seen is not None


async def test_a_failed_refresh_keeps_the_stored_library(env):
    from utubot.stremio_library import FilmsLibrary

    await connect(env)
    env.svc.stremio_transport = Library(mixed_library()).transport()
    keeper = FilmsLibrary(env.svc)
    await keeper.refresh_due()
    before = keeper.get("test")

    def boom(request):
        raise httpx.ConnectError("down", request=request)

    env.svc.stremio_transport = httpx.MockTransport(boom)
    day = env.svc.cfg.films.stremio.refresh_interval_s
    assert await keeper.refresh_due(now=time.time() + day + 1) == 0
    assert keeper.get("test") == before


async def test_signing_in_again_forgets_the_old_library(env):
    await connect(env)
    env.svc.stremio_transport = Library(mixed_library()).transport()
    await env.client.post("/v1/films/stremio/import")
    await connect(env)
    env.svc.stremio_transport = Library([]).transport()
    body = (await env.client.get("/v1/films/library")).json()
    assert body["continue"] == []


from tests.test_stremio import manifest, meta  # noqa: E402

ADDON = "http://127.0.0.1:9991"
OTHER_ADDON = "http://127.0.0.1:9992"


class Addons:
    """A fake Stremio API and add-ons: login, the collection, and catalog pages by path."""

    def __init__(self, addons, pages=None, failing=()):
        self.addons = addons
        self.pages = pages or {}
        self.failing = set(failing)
        self.collection: dict | None = None
        self.catalog_urls: list[str] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                body = json.loads(request.content)
                if body.get("type") == "Login":
                    return httpx.Response(
                        200, json={"result": {"authKey": "the-auth-key", "user": {}}}
                    )
                if body.get("type") == "AddonCollectionGet":
                    self.collection = body
                    return httpx.Response(200, json={"result": {"addons": self.addons}})
                return httpx.Response(200, json={"result": []})

            self.catalog_urls.append(str(request.url))
            netloc = request.url.netloc.decode()
            if netloc in self.failing:
                raise httpx.ConnectError("down", request=request)
            skip = int(request.url.params.get("skip", "0"))
            metas = self.pages.get(request.url.path, {}).get(skip, [])
            return httpx.Response(200, json={"metas": metas})

        return httpx.MockTransport(handler)


def addon(netloc: str, name: str, catalogs: list[dict]) -> dict:
    return {"transportUrl": netloc + "/manifest.json", "manifest": manifest(name, catalogs)}


async def connect_api(env, addons) -> Addons:
    api = Addons(addons)
    env.svc.stremio_transport = api.transport()
    r = await env.client.post(
        "/v1/films/stremio/login", json={"email": "owner@example.com", "password": "pw"}
    )
    assert r.status_code == 200, r.text
    return api


async def test_the_catalogs_are_empty_without_a_stremio_account(env):
    env.svc.stremio_transport = httpx.MockTransport(lambda request: pytest.fail("asked Stremio"))
    r = await env.client.get("/v1/films/catalogs")
    assert r.status_code == 200, r.text
    assert r.json() == {"connected": False, "synced_at": None, "rows": []}


async def test_the_rows_keep_the_addon_order_and_come_back_without_stremio(env):
    addons = [
        addon(
            ADDON,
            "Cinemeta",
            [
                {"type": "movie", "id": "top", "name": "Popular"},
                {"type": "series", "id": "year", "name": "New series"},
            ],
        )
    ]
    api = await connect_api(env, addons)
    api.pages = {
        "/catalog/movie/top.json": {0: [meta("tt0111161", "movie", "Shawshank")]},
        "/catalog/series/year.json": {
            0: [meta("tt0944947", "series", "Show"), meta("kitsu:1", "series", "Anime")]
        },
    }
    r = await env.client.get("/v1/films/catalogs")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True
    assert body["synced_at"] > 0
    assert [(row["name"], row["type"]) for row in body["rows"]] == [
        ("Popular", "movie"),
        ("New series", "series"),
    ]
    assert [item["id"] for item in body["rows"][0]["items"]] == ["tt0111161"]
    assert [item["id"] for item in body["rows"][1]["items"]] == ["tt0944947"]
    assert api.collection == {
        "type": "AddonCollectionGet",
        "authKey": "the-auth-key",
        "update": True,
    }
    assert "transport" not in body["rows"][0]
    assert "skip" not in body["rows"][0]

    # The kept rows are read without reaching Stremio again until the refresh interval.
    env.svc.stremio_transport = httpx.MockTransport(lambda request: pytest.fail("asked Stremio"))
    again = await env.client.get("/v1/films/catalogs")
    assert again.json()["rows"] == body["rows"]


async def test_a_forced_refresh_reads_the_addons_again(env):
    api = await connect_api(
        env, [addon(ADDON, "Cinemeta", [{"type": "movie", "id": "top", "name": "Popular"}])]
    )
    api.pages = {"/catalog/movie/top.json": {0: [meta("tt0111161", "movie", "Shawshank")]}}
    assert (await env.client.get("/v1/films/catalogs")).status_code == 200
    assert (await env.client.get("/v1/films/catalogs?refresh=1")).status_code == 200
    assert api.catalog_urls == [
        ADDON + "/catalog/movie/top.json",
        ADDON + "/catalog/movie/top.json",
    ]


async def test_a_later_page_is_read_from_the_rows_addon(env):
    first = [meta(f"tt{1000000 + n}", "movie", f"M{n}") for n in range(100)]
    api = await connect_api(
        env,
        [
            addon(
                ADDON,
                "Cinemeta",
                [{"type": "movie", "id": "top", "name": "Popular", "extra": [{"name": "skip"}]}],
            )
        ],
    )
    api.pages = {
        "/catalog/movie/top.json": {
            0: first,
            100: [meta("tt0111161", "movie", "Shawshank")],
        }
    }
    body = (await env.client.get("/v1/films/catalogs")).json()
    row = body["rows"][0]
    assert row["has_more"] is True

    r = await env.client.get("/v1/films/catalogs/page", params={"key": row["key"], "skip": 100})
    assert r.status_code == 200, r.text
    assert [item["id"] for item in r.json()["items"]] == ["tt0111161"]
    assert r.json()["has_more"] is False
    assert api.catalog_urls[-1] == ADDON + "/catalog/movie/top.json?skip=100"

    again = await env.client.get("/v1/films/catalogs/page", params={"key": row["key"], "skip": 0})
    assert len(again.json()["items"]) == 100


async def test_a_down_addon_costs_its_rows_and_nothing_else(env):
    api = await connect_api(
        env,
        [
            addon(OTHER_ADDON, "Down", [{"type": "movie", "id": "top", "name": "Down"}]),
            addon(ADDON, "Up", [{"type": "movie", "id": "top", "name": "Up"}]),
        ],
    )
    api.failing = {OTHER_ADDON.replace("http://", "")}
    api.pages = {"/catalog/movie/top.json": {0: [meta("tt0111161", "movie", "Shawshank")]}}
    body = (await env.client.get("/v1/films/catalogs")).json()
    assert [row["name"] for row in body["rows"]] == ["Up"]


async def test_a_bad_page_is_a_400(env):
    await connect_api(env, [])
    assert (await env.client.get("/v1/films/catalogs/page", params={"skip": 1})).status_code == 400
    assert (
        await env.client.get("/v1/films/catalogs/page", params={"key": "0", "skip": "x"})
    ).status_code == 400
    assert (
        await env.client.get("/v1/films/catalogs/page", params={"key": "0", "skip": 99999})
    ).status_code == 400
