"""GET/PUT /v1/me/taste: the body checks (unknown kind, long key, too many excludes, non-bool flags), clear, exclude
replace, and per-user isolation. Synthetic ids only."""

from __future__ import annotations

import httpx
import pytest

from tests.conftest import OTHER_TOKEN
from tests.test_taste_profile import MOVIE_A, MOVIE_B
from utubot.config import TasteConfig
from utubot.taste_routes import check_body

CFG = TasteConfig()


@pytest.fixture(autouse=True)
def no_debounce(env):
    env.cfg.taste.debounce_s = 0.0


def partner(env):
    return httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )


async def test_get_returns_the_view_with_no_profile_yet(env):
    r = await env.client.get("/v1/me/taste")
    assert r.status_code == 200
    body = r.json()
    assert body["enabled"] is True
    assert body["profile"] is None
    assert body["brief"] == ""
    assert body["exclude"] == {"title": [], "channel": []}


async def test_get_needs_a_signed_in_user(env):
    anon = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    assert (await anon.get("/v1/me/taste")).status_code == 401


async def test_put_switches_the_profile_off_and_on(env):
    r = await env.client.put("/v1/me/taste", json={"enabled": False})
    assert r.status_code == 200
    assert r.json()["enabled"] is False
    assert (await env.client.put("/v1/me/taste", json={"enabled": True})).json()["enabled"] is True


async def test_put_replaces_the_exclusion_list_it_names(env):
    await env.client.put("/v1/me/taste", json={"exclude": {"title": [MOVIE_A, MOVIE_B]}})
    r = await env.client.put("/v1/me/taste", json={"exclude": {"title": [MOVIE_B]}})
    assert r.json()["exclude"] == {"title": [MOVIE_B], "channel": []}
    keep = await env.client.put("/v1/me/taste", json={"exclude": {"channel": ["UCabc"]}})
    assert keep.json()["exclude"] == {"title": [MOVIE_B], "channel": ["UCabc"]}


async def test_put_clear_deletes_the_stored_profile(env):
    env.svc.taste.db.execute(
        "INSERT INTO taste_profiles(user,computed_at,version,source_counts,profile,brief)"
        " VALUES(?,?,?,?,?,?)",
        ["owner", 1.0, 1, "{}", "{}", "x"],
    )
    r = await env.client.put("/v1/me/taste", json={"clear": True})
    assert r.status_code == 200
    assert r.json()["profile"] is None and r.json()["brief"] == ""
    assert env.svc.taste.stored("owner") is None


async def test_one_user_never_sees_another_users_exclusions(env):
    await env.client.put("/v1/me/taste", json={"exclude": {"title": [MOVIE_A]}})
    async with partner(env) as other:
        r = await other.get("/v1/me/taste")
        assert r.json()["exclude"] == {"title": [], "channel": []}
        await other.put("/v1/me/taste", json={"enabled": False})
    mine = (await env.client.get("/v1/me/taste")).json()
    assert mine["exclude"]["title"] == [MOVIE_A]
    assert mine["enabled"] is True


async def test_a_bad_body_writes_nothing(env):
    await env.client.put("/v1/me/taste", json={"exclude": {"title": [MOVIE_A]}})
    r = await env.client.put(
        "/v1/me/taste", json={"enabled": False, "exclude": {"title": [MOVIE_B, 7]}}
    )
    assert r.status_code == 400
    assert r.json()["error"].startswith("exclude.title")
    after = (await env.client.get("/v1/me/taste")).json()
    assert after["enabled"] is True
    assert after["exclude"]["title"] == [MOVIE_A]


async def test_a_body_that_is_not_an_object_is_refused(env):
    r = await env.client.put(
        "/v1/me/taste", content=b"[1, 2]", headers={"content-type": "application/json"}
    )
    assert r.status_code == 400


async def test_a_put_while_the_profile_is_switched_off_still_stores(env):
    env.cfg.taste.enabled = False
    await env.client.put("/v1/me/taste", json={"enabled": False, "exclude": {"title": [MOVIE_A]}})
    r = await env.client.get("/v1/me/taste")
    assert r.status_code == 200
    body = r.json()
    assert body["enabled"] is False
    assert body["exclude"]["title"] == [MOVIE_A]


async def test_a_user_never_reads_another_users_profile(env):
    env.svc.taste.db.execute(
        "INSERT INTO taste_profiles(user,computed_at,version,source_counts,profile,brief)"
        " VALUES(?,?,?,?,?,?)",
        ["owner", 1.0, 1, "{}", '{"secret": true}', "mine"],
    )
    async with partner(env) as other:
        body = (await other.get("/v1/me/taste")).json()
    assert body["profile"] is None
    assert body["brief"] == ""


def test_check_body_accepts_a_good_body():
    enabled, exclude, clear, refresh = check_body(
        {
            "enabled": False,
            "exclude": {"title": [" a "], "channel": ["UC1"]},
            "clear": True,
            "refresh": True,
        },
        CFG,
    )
    assert enabled is False
    assert exclude == {"title": ["a"], "channel": ["UC1"]}
    assert clear is True and refresh is True


def test_check_body_refuses_an_unknown_kind():
    assert "title or channel" in check_body({"exclude": {"video": ["x"]}}, CFG)


def test_check_body_refuses_a_long_key():
    long_key = "x" * (CFG.max_key_chars + 1)
    assert "characters" in check_body({"exclude": {"title": [long_key]}}, CFG)


def test_check_body_refuses_too_many_excludes():
    cfg = TasteConfig(max_exclude=2)
    assert "up to 2" in check_body({"exclude": {"title": ["a", "b", "c"]}}, cfg)


def test_check_body_refuses_a_blank_key():
    assert "characters" in check_body({"exclude": {"channel": ["   "]}}, CFG)


def test_check_body_refuses_non_bool_flags():
    assert "enabled" in check_body({"enabled": "no"}, CFG)
    assert "enabled" in check_body({"enabled": 0}, CFG)
    assert "clear and refresh" in check_body({"clear": "yes"}, CFG)
    assert "clear and refresh" in check_body({"refresh": 1}, CFG)


def test_check_body_refuses_an_exclude_that_is_not_an_object():
    assert "object" in check_body({"exclude": ["a"]}, CFG)


def test_check_body_empty_body_changes_nothing():
    assert check_body({}, CFG) == (None, {}, False, False)
