from __future__ import annotations

import hashlib

import pytest

from tests.conftest import OTHER_TOKEN, PASSWORD, anon_client
from utubot.db import Database
from utubot.llm import INTERACTIVE
from utubot.userproviders import (
    KEY_HASH_PREFIX,
    USER_PROVIDER,
    PerUserUsage,
    UserBudgetError,
    UserProvider,
    UserProviders,
    bind_call,
    current_user,
    current_user_provider,
    unbind_call,
)

VID = "abcdefghijk"


async def browser(env, user: str = "owner"):
    """A browser session for `user`: sets a password, logs in, returns the cookie client and CSRF."""
    env.svc.webauth.set_password(user, PASSWORD)
    client = anon_client(env)
    csrf = (
        await client.post("/v1/auth/login", json={"username": user, "password": PASSWORD})
    ).json()["csrf"]
    return client, {"X-CSRF-Token": csrf}


async def device_token(env, user: str = "owner"):
    """A paired TV token for `user`, via a browser-created pairing code."""
    client, headers = await browser(env, user)
    code = (await client.post("/v1/me/pair", headers=headers)).json()["code"]
    tv = await anon_client(env).post("/v1/pair", json={"code": code, "device": "Den TV"})
    return tv.json()["token"]


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# --- the store -----------------------------------------------------------------------------


def test_set_describe_and_remove_roundtrip():
    db = Database(":memory:")
    ups = UserProviders(db)
    # nothing stored yet
    assert ups.describe("owner") is None and ups.get_live("owner") is None
    doc = ups.set("owner", "https://models.example.com", "pk-secret")
    # describe shows the host and a short key fingerprint, never the key
    assert doc == {
        "host": "https://models.example.com",
        "key_sha256": _sha("pk-secret")[:KEY_HASH_PREFIX],
        "model": "",
    }
    assert ups.get_live("owner") == ("https://models.example.com", "pk-secret", "")
    # a second set replaces the first
    ups.set("owner", "https://other.example.com", "pk-two")
    assert ups.get_live("owner") == ("https://other.example.com", "pk-two", "")
    assert ups.remove("owner") is True and ups.remove("owner") is False
    assert ups.describe("owner") is None


def test_set_rejects_a_base_url_without_a_scheme():
    db = Database(":memory:")
    ups = UserProviders(db)
    for bad in (
        "",
        "   ",
        "no-scheme",
        "ftp",
        "just-a-token",
        "ftp://h.example.com",
        "file:///etc/passwd",
        "https://",
    ):
        with pytest.raises(ValueError):
            ups.set("owner", bad, "pk-secret")
    assert ups.describe("owner") is None  # nothing was stored


def test_describe_never_returns_the_key():
    db = Database(":memory:")
    ups = UserProviders(db)
    ups.set("owner", "https://h.example.com", "super-secret-key")
    doc = ups.describe("owner")
    assert "super-secret-key" not in str(doc)
    assert doc["host"] == "https://h.example.com"
    assert doc["key_sha256"] == _sha("super-secret-key")[:KEY_HASH_PREFIX]


def test_list_reports_which_users_have_an_upstream():
    db = Database(":memory:")
    ups = UserProviders(db)
    ups.set("owner", "https://h.example.com", "pk")
    ups.set("partner", "https://h.example.com", "pk")
    assert sorted(ups.list()) == ["owner", "partner"]
    ups.remove("partner")
    assert ups.list() == ["owner"]


# --- per-request context -------------------------------------------------------------------


def test_bind_call_scopes_the_user_and_provider():
    assert current_user() is None and current_user_provider() is None
    tokens = bind_call("owner", UserProvider("https://h.example.com", "pk"))
    assert current_user() == "owner"
    assert current_user_provider() == UserProvider("https://h.example.com", "pk")
    unbind_call(tokens)
    assert current_user() is None and current_user_provider() is None


def test_user_provider_is_the_router_identity():
    # the LLM router treats a bound upstream as this synthetic provider, not an [llm.providers] key
    assert USER_PROVIDER == "self"


# --- per-user daily usage ------------------------------------------------------------------


def test_per_user_usage_accumulates_and_reports_today():
    db = Database(":memory:")
    usage = PerUserUsage(db)
    assert usage.for_user("owner") == {"cost": 0, "calls": 0, "day": PerUserUsage.today()}
    usage.add("owner", 0.003)
    usage.add("owner", 0.004)
    assert usage.daily("owner") == (0.007, 2)
    assert usage.for_user("owner")["cost"] == 0.007
    # another user's usage does not bleed in
    usage.add("partner", 1.23)
    assert usage.daily("owner") == (0.007, 2)
    assert usage.daily("partner") == (1.23, 1)


def test_per_user_usage_ignores_anonymous_and_zero_calls():
    db = Database(":memory:")
    usage = PerUserUsage(db)
    usage.add(None, 0.5)  # no caller -> nothing stored
    usage.add("owner", 0.0, calls=0)  # a zero call count is dropped
    assert usage.daily("owner") == (0.0, 0)


def test_per_user_usage_for_admin_groups_by_user_over_a_window():
    db = Database(":memory:")
    usage = PerUserUsage(db)
    usage.add("owner", 0.5)
    usage.add("owner", 0.25)
    usage.add("partner", 2.0)
    rows = {r["user"]: r for r in usage.for_admin(7)}
    assert rows["owner"]["cost"] == 0.75 and rows["owner"]["calls"] == 2
    assert rows["partner"]["cost"] == 2.0


def test_user_budget_error_reports_seconds_to_midnight():
    err = UserBudgetError("over budget")
    assert err.status == 429
    assert 1 <= err.retry_after_s <= 86_400


# --- additive schema -----------------------------------------------------------------------


def test_a_database_from_before_the_user_tables_opens(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE transcripts(video_id TEXT PRIMARY KEY, lang TEXT, source TEXT NOT NULL,"
        " text TEXT NOT NULL, fetched_at REAL NOT NULL)"
    )
    conn.execute("INSERT INTO transcripts VALUES('vid','en','asr','words',1.0)")
    conn.commit()
    conn.close()
    db = Database(path)
    assert db.one("SELECT lang FROM transcripts WHERE video_id='vid'")["lang"] == "en"
    UserProviders(db).set("owner", "https://h.example.com", "pk")
    PerUserUsage(db).add("owner", 0.5)
    assert db.one("SELECT cost FROM user_usage WHERE user='owner'")["cost"] == 0.5


def test_the_database_file_is_owner_only(tmp_path):
    path = tmp_path / "keys.db"
    Database(path)
    assert path.stat().st_mode & 0o777 == 0o600


# --- routes --------------------------------------------------------------------------------


async def test_a_user_can_store_their_own_upstream(env):
    client, headers = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1/", "api_key": "pk-owner"},
        headers=headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["host"] == "https://models.example.com"
    assert body["key_sha256"] == _sha("pk-owner")[:KEY_HASH_PREFIX]
    assert body["configured"] is True
    # the key itself never travels back to the client
    assert "pk-owner" not in body


async def test_their_upstream_routes_the_next_call(env):
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://user-models.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    # the analysis call authenticated with the user's own key, not the server default
    assert env.llm.requests, "an LLM call should have been made"
    assert all(req["auth"] == "Bearer pk-owner" for req in env.llm.requests)


async def test_get_provider_reports_configured_without_a_key(env):
    assert (await env.client.get("/v1/me/provider")).json() == {"configured": False}
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk"},
        headers=headers,
    )
    got = (await env.client.get("/v1/me/provider")).json()
    assert got == {
        "host": "https://h.example.com",
        "key_sha256": _sha("pk")[:KEY_HASH_PREFIX],
        "model": "",
    }
    assert "pk" not in str(got)


async def test_clearing_the_provider_returns_to_the_server_default(env):
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    r = await client.delete("/v1/me/provider", headers=headers)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert (await env.client.get("/v1/me/provider")).json() == {"configured": False}
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    # back on the server default: the owner key was no longer sent
    assert all(req["auth"] != "Bearer pk-owner" for req in env.llm.requests)


async def test_a_bad_base_url_is_refused(env):
    client, headers = await browser(env)
    r = await client.put(
        "/v1/me/provider", json={"base_url": "not-a-url", "api_key": "pk"}, headers=headers
    )
    assert r.status_code == 400
    assert (await env.client.get("/v1/me/provider")).json() == {"configured": False}


async def test_an_upstream_without_a_reachable_model_list_is_refused(env):
    client, headers = await browser(env)
    # the base url reaches the server but its /models is not where the upstream lists them
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com", "api_key": "pk"},
        headers=headers,
    )
    assert r.status_code == 400
    assert (await env.client.get("/v1/me/provider")).json() == {"configured": False}


async def test_a_named_model_not_in_the_list_is_refused(env):
    client, headers = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk", "model": "no-such-model"},
        headers=headers,
    )
    assert r.status_code == 400
    assert (await env.client.get("/v1/me/provider")).json() == {"configured": False}


async def test_a_device_token_cannot_set_the_upstream(env):
    token = await device_token(env)
    r = await anon_client(env).put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-owner"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 403
    # the write was refused, so nothing was stored
    assert (await env.client.get("/v1/me/provider")).json() == {"configured": False}


async def test_a_device_token_cannot_clear_the_upstream(env):
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    token = await device_token(env)
    r = await anon_client(env).delete(
        "/v1/me/provider", headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 403
    assert (await env.client.get("/v1/me/provider")).json()["host"] == "https://h.example.com"


async def test_anonymous_cannot_touch_the_provider_route(env):
    r = await anon_client(env).get("/v1/me/provider")
    assert r.status_code == 401


async def test_the_budget_is_enforced_before_a_send(env):
    env.cfg.usage.user_budget_usd = 0.001
    # owner already spent past their ceiling, so the next call is refused before it is sent. The
    # per-user budget applies to a user's own upstream only, so owner must have one bound and past
    # their ceiling.
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,1.0,1)",
        [PerUserUsage.today()],
    )
    r = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert r.status_code == 429
    assert r.headers["retry-after"].isdigit() and int(r.headers["retry-after"]) > 0


async def test_the_budget_does_not_apply_on_the_server_default(env):
    # without an own upstream a user's calls run on the server default, which the owner pays for:
    # the per-user budget does not apply, so the call is not refused.
    env.cfg.usage.user_budget_usd = 0.001
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,1.0,1)",
        [PerUserUsage.today()],
    )
    r = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert r.status_code == 200


async def test_complete_enforces_the_budget_per_user(env):
    env.cfg.usage.user_budget_usd = 0.001
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,1.0,1)",
        [PerUserUsage.today()],
    )
    messages = [{"role": "user", "content": "hello"}]
    # owner is past their ceiling: the call is refused before it is sent
    bound = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        with pytest.raises(UserBudgetError):
            await env.svc.llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
    finally:
        unbind_call(bound)
    # partner, on a fresh budget, runs the same call on their own upstream
    bound2 = bind_call("partner", UserProvider("https://models.example.com/v1", "pk-partner"))
    try:
        done = await env.svc.llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
        assert done is not None
    finally:
        unbind_call(bound2)


async def test_admin_users_report_per_user_usage_and_provider(env):
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,0.5,2)",
        [PerUserUsage.today()],
    )
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    users = {u["name"]: u for u in (await env.client.get("/v1/admin/users")).json()["users"]}
    owner = users["owner"]
    assert owner["usage"] == {"cost": 0.5, "calls": 2, "day": PerUserUsage.today()}
    assert owner["provider"] == {
        "host": "https://h.example.com",
        "key_sha256": _sha("pk-owner")[:KEY_HASH_PREFIX],
        "model": "",
    }
    # the key itself is never in the admin listing
    assert "pk-owner" not in str(users)


async def test_the_per_user_request_cap_is_enforced(env):
    env.cfg.usage.user_requests_per_min = 2
    # the first requests under the cap are served
    assert (await env.client.get("/v1/me")).status_code == 200
    assert (await env.client.get("/v1/me")).status_code == 200
    # the next request over the cap is refused, with a retry hint so the client backs off
    r = await env.client.get("/v1/me")
    assert r.status_code == 429
    assert r.headers["retry-after"].isdigit() and int(r.headers["retry-after"]) > 0


async def test_each_users_calls_use_only_their_own_key(env, caplog):
    messages = [{"role": "user", "content": "hello"}]
    mine = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner-secret"))
    try:
        await env.svc.llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
    finally:
        unbind_call(mine)
    theirs = bind_call(
        "partner", UserProvider("https://models.example.com/v1", "pk-partner-secret")
    )
    try:
        await env.svc.llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
    finally:
        unbind_call(theirs)
    # a user with no upstream of their own never receives anyone else's key
    plain = bind_call("friend", None)
    try:
        await env.svc.llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
    finally:
        unbind_call(plain)
    auths = [req["auth"] for req in env.llm.requests[-3:]]
    assert auths[0] == "Bearer pk-owner-secret"
    assert auths[1] == "Bearer pk-partner-secret"
    assert "secret" not in str(auths[2])
    assert "pk-owner-secret" not in caplog.text and "pk-partner-secret" not in caplog.text


async def test_the_other_users_do_not_see_a_stored_key(env):
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-private"},
        headers=headers,
    )
    admin = await env.client.get("/v1/admin/users")
    assert "pk-private" not in admin.text
    assert "pk-private" not in (await env.client.get("/v1/users")).text


def test_own_upstreams_get_one_limiter_per_user(env):
    t1 = bind_call("owner", UserProvider("https://h.example.com", "k1"))
    try:
        a = env.svc.llm.limiter(USER_PROVIDER)
    finally:
        unbind_call(t1)
    t2 = bind_call("partner", UserProvider("https://h.example.com", "k2"))
    try:
        b = env.svc.llm.limiter(USER_PROVIDER)
    finally:
        unbind_call(t2)
    assert a is not b


async def test_an_own_upstream_insight_is_not_served_to_others(env):
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    owner = (await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})).json()
    assert owner["status"] == "ready" and owner["answer"] == "Yes."
    owner_calls = len(env.llm.calls)
    assert owner_calls
    # Their answer stays out of the shared row the next user would read.
    assert env.svc.db.one("SELECT 1 FROM insights WHERE video_id=?", [VID]) is None
    partner = await anon_client(env).get(
        f"/v1/videos/{VID}/insight",
        params={"wait_ms": 5000},
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    assert partner.json()["status"] == "ready"
    assert len(env.llm.calls) > owner_calls


async def test_an_own_upstream_answer_is_not_served_to_others(env):
    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    asked = {"question": "How many?", "wait_ms": 5000}
    owner = (await env.client.post(f"/v1/videos/{VID}/ask", json=asked)).json()
    assert owner["status"] == "ready" and owner["answer"] == "ANSWER: forty-two"
    owner_calls = len(env.llm.calls)
    partner = await anon_client(env).post(
        f"/v1/videos/{VID}/ask",
        json=asked,
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    assert partner.json()["answer"] == "ANSWER: forty-two"
    assert len(env.llm.calls) > owner_calls


async def test_an_own_upstream_triage_is_not_served_to_others(env):
    from utubot.assess import topics_hash

    client, headers = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=headers,
    )
    video = {"video_id": VID, "title": "Plain video", "channel": "Chan", "duration_s": 60}
    body = {"videos": [video], "wait_ms": 2000}
    assert (await env.client.post("/v1/assess", json=body)).status_code == 200
    owner_calls = len(env.llm.calls)
    assert owner_calls
    shared_hash = topics_hash(["reaction videos", "celebrity gossip"])
    assert (
        env.svc.db.one(
            "SELECT 1 FROM triage WHERE video_id=? AND topics_hash=?", [VID, shared_hash]
        )
        is None
    )
    partner = await anon_client(env).post(
        "/v1/assess", json=body, headers={"Authorization": f"Bearer {OTHER_TOKEN}"}
    )
    assert partner.status_code == 200
    assert len(env.llm.calls) > owner_calls


async def test_a_pinned_upstream_model_round_trips_and_is_used(env):
    client, headers = await browser(env)
    stored = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner", "model": "smart"},
        headers=headers,
    )
    assert stored.json()["model"] == "smart"
    shown = (await env.client.get("/v1/me/provider")).json()
    assert shown["model"] == "smart" and "pk-owner" not in str(shown)
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert env.llm.calls[-1]["model"] == "smart"
