"""The Stremio routes: login keeps the auth key, import reads the library (both await the client)."""

from __future__ import annotations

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
