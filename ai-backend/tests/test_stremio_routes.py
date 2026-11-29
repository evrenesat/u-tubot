"""The Stremio routes: login keeps the auth key, import reads the library (both await the client)."""

from __future__ import annotations

import pytest

from tests.test_stremio import Library, Login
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

    payload = {"libraryItem": {"tt0111161": {"type": "movie", "name": "Shawshank"}}}
    env.svc.stremio_transport = Library(payload).transport()
    r = await env.client.post("/v1/films/stremio/import")
    assert r.status_code == 200, r.text


async def test_a_refused_login_is_a_clear_error_not_a_500(env):
    env.svc.stremio_transport = Login(status="ERR", auth="", error="wrong password").transport()
    r = await env.client.post(
        "/v1/films/stremio/login", json={"email": "owner@example.com", "password": "bad"}
    )
    assert 400 <= r.status_code < 500 or r.status_code == 502, r.text
    assert "error" in r.json()
