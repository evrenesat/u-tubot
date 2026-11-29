"""The Stremio routes: login keeps the auth key, import reads the library (both await the client)."""

from __future__ import annotations

import pytest

from tests.test_stremio import Library, Login, library_item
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
