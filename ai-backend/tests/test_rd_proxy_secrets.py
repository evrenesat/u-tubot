"""The Real-Debrid proxy secrets: checked, host-only hint, delivered to the paired TV, never logged or stored in clear."""

from __future__ import annotations

import logging

import pytest

from tests.test_device_settings import setup_tv
from tests.test_secrets import KEY, put, raw_db_bytes
from utubot import secretstore as ss

BAD_PROXY_ADDRESSES = (
    "ftp://h:1",
    "http://nohost",
    "http://h:1/path",
    "home.example:1080",
    "socks5://:1",
)


@pytest.fixture
def cfg(cfg, monkeypatch):
    cfg.settings_sync.enabled = True
    monkeypatch.setenv(cfg.security.secrets_key_env, KEY)
    return cfg


async def test_the_proxy_address_is_checked_and_bad_addresses_are_refused(env):
    for bad in BAD_PROXY_ADDRESSES:
        with pytest.raises(ss.InvalidSecret):
            ss.check_secret("films_rd_proxy_url", bad)
        r = await put(env, "films_rd_proxy_url", bad)
        assert r.status_code == 400
        assert r.json()["error"] == "must be http://host:port or socks5://host:port"
    listing = (await env.client.get("/v1/me/secrets")).json()["secrets"]
    proxy = next(s for s in listing if s["key"] == "films_rd_proxy_url")
    assert proxy["set"] is False
    for good, host in (
        ("socks5://home.example:1080", "home.example"),
        ("http://192.168.1.2:3128/", "192.168.1.2"),
    ):
        assert ss.check_secret("films_rd_proxy_url", good) == good
        r = await put(env, "films_rd_proxy_url", good)
        assert r.status_code == 200 and r.json()["set"] is True and r.json()["last4"] == host


async def test_a_short_proxy_user_and_password_are_accepted(env):
    assert ss.check_secret("films_rd_proxy_user", "rd") == "rd"
    assert ss.check_secret("films_rd_proxy_password", "x") == "x"
    for name, value in (
        ("films_rd_proxy_user", "rd"),
        ("films_rd_proxy_password", "x"),
    ):
        r = await put(env, name, value)
        assert r.status_code == 200 and r.json()["set"] is True and r.json()["last4"] == ""


def test_the_proxy_hint_is_only_the_host_and_nothing_of_the_login():
    assert ss.hint_of("films_rd_proxy_url", "socks5://home.example:1080") == "home.example"
    assert ss.hint_of("films_rd_proxy_user", "owner") == ""
    assert ss.hint_of("films_rd_proxy_password", "hunter22") == ""


async def test_the_three_proxy_secrets_arrive_at_the_paired_tv_and_none_stays_in_the_database(env):
    _, tv = await setup_tv(env)
    values = {
        "films_rd_proxy_url": "socks5://home.example:1080",
        "films_rd_proxy_user": "rd-CANARY-user-0123456789",
        "films_rd_proxy_password": "rd-CANARY-pass-0123456789",
    }
    for name, value in values.items():
        r = await put(env, name, value)
        assert r.status_code == 200 and value not in r.text
    r = await tv.get("/v1/device/secrets", params={"have": 0})
    assert r.status_code == 200
    got = r.json()["secrets"]
    for name, value in values.items():
        assert got[name] == value
    assert got["films_rd_proxy_required"] == "1"
    raw = raw_db_bytes(env)
    for value in values.values():
        assert value.encode() not in raw


async def test_a_malformed_address_is_a_400_and_me_secrets_still_says_not_set(env):
    r = await put(env, "films_rd_proxy_url", "home.example:1080")
    assert r.status_code == 400
    assert r.json()["error"] == "must be http://host:port or socks5://host:port"
    listing = (await env.client.get("/v1/me/secrets")).json()["secrets"]
    proxy = next(s for s in listing if s["key"] == "films_rd_proxy_url")
    assert proxy["set"] is False


async def test_a_missing_master_key_is_503_and_nothing_of_the_proxy_is_logged(env, caplog):
    caplog.set_level(logging.DEBUG)
    store = ss.SecretStore(env.svc.db, None)
    env.svc.secrets = store
    env.svc.device_settings.secrets = store
    values = (
        ("films_rd_proxy_url", "socks5://home.example:1080"),
        ("films_rd_proxy_user", "rd-CANARY-user-0123456789"),
        ("films_rd_proxy_password", "rd-CANARY-pass-0123456789"),
    )
    for name, value in values:
        r = await put(env, name, value)
        assert r.status_code == 503 and "not set up" in r.json()["error"]
        assert value not in caplog.text
    assert (await env.client.get("/v1/me/secrets")).json() == {"available": False, "secrets": []}
    assert env.svc.db.all("SELECT * FROM user_secrets") == []
    raw = raw_db_bytes(env)
    for _, value in values:
        assert value.encode() not in raw
