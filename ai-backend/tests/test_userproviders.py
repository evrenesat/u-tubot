from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from tests.conftest import OTHER_TOKEN, PASSWORD, TOKEN, anon_client
from tests.test_wa_stream import sse
from utubot import secretstore as ss
from utubot.config import Config, LLMTask
from utubot.db import Database
from utubot.llm import INTERACTIVE, LLMClient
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


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


async def browser(env, user="owner"):
    """Sign in with a password and return (client, headers_with_csrf)."""
    if not env.svc.webauth.has_password(user):
        env.svc.webauth.set_password(user, PASSWORD)
    client = anon_client(env)
    resp = await client.post("/v1/auth/login", json={"username": user, "password": PASSWORD})
    assert resp.status_code == 200
    return client, {"X-CSRF-Token": resp.json()["csrf"]}


async def device_token(env, user="owner"):
    """Pair a device for `user` and return the device token string."""
    headers = {"Authorization": f"Bearer {TOKEN if user == 'owner' else OTHER_TOKEN}"}
    code = (await env.client.post("/v1/me/pair", headers=headers)).json()["code"]
    paired = await anon_client(env).post("/v1/pair", json={"code": code, "device": "Test Device"})
    return paired.json()["token"]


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


# --- per-user limits -----------------------------------------------------------------------


def test_per_user_limits_use_the_override_then_the_global():
    from utubot.config import Config, UserConfig

    cfg = Config()
    cfg.usage.user_budget_usd = 10.0
    cfg.usage.user_requests_per_min = 100
    cfg.users = [
        UserConfig(name="owner", admin=True),  # no override -> the global value
        UserConfig(name="limited", user_budget_usd=1.0, user_requests_per_min=5),  # their own cap
    ]
    # an override wins over the global ceiling
    assert cfg.per_user_budget("limited") == 1.0
    assert cfg.per_user_requests_per_min("limited") == 5
    # a user with no override falls back to the server-wide value
    assert cfg.per_user_budget("owner") == 10.0
    assert cfg.per_user_requests_per_min("owner") == 100
    # an unknown or anonymous name also falls back to the global
    assert cfg.per_user_budget(None) == 10.0
    assert cfg.per_user_requests_per_min("nobody") == 100


def test_a_users_toml_override_applies_to_a_user_declared_in_config(tmp_path):
    from utubot.config import Config, UserConfig, resolve_users

    cfg = Config()
    cfg.usage.user_budget_usd = 10.0
    cfg.usage.user_requests_per_min = 100
    cfg.server.data_dir = str(tmp_path)
    # alice is declared in config.toml (no per-user cap); users.toml adds one.
    cfg.declared_users = [UserConfig(name="owner", admin=True), UserConfig(name="alice")]
    (tmp_path / "users.toml").write_text(
        '[[users]]\nname = "alice"\nuser_budget_usd = 0.5\nuser_requests_per_min = 3\n'
    )
    cfg.users = resolve_users(cfg, cfg.declared_users)
    assert cfg.per_user_budget("alice") == 0.5
    assert cfg.per_user_requests_per_min("alice") == 3
    # the config.toml-only user still follows the global.
    assert cfg.per_user_budget("owner") == 10.0
    assert cfg.per_user_requests_per_min("owner") == 100


def test_a_users_toml_override_defaults_to_the_declared_value_when_omitted(tmp_path):
    from utubot.config import Config, UserConfig, resolve_users

    cfg = Config()
    cfg.usage.user_budget_usd = 10.0
    cfg.server.data_dir = str(tmp_path)
    # alice carries a per-user budget from config.toml; users.toml only adds a request cap.
    cfg.declared_users = [UserConfig(name="alice", user_budget_usd=2.0)]
    (tmp_path / "users.toml").write_text('[[users]]\nname = "alice"\nuser_requests_per_min = 7\n')
    cfg.users = resolve_users(cfg, cfg.declared_users)
    alice = next(u for u in cfg.users if u.name == "alice")
    assert alice.user_budget_usd == 2.0
    assert alice.user_requests_per_min == 7
    assert cfg.per_user_budget("alice") == 2.0
    assert cfg.per_user_requests_per_min("alice") == 7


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
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1/", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["host"] == "https://models.example.com"
    assert body["key_sha256"] == _sha("pk-owner")[:KEY_HASH_PREFIX]
    assert body["configured"] is True
    # the key itself never travels back to the client
    assert "pk-owner" not in body


async def test_their_upstream_routes_the_next_call(env):
    client, hdrs = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://user-models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    # the analysis call authenticated with the user's own key, not the server default
    assert env.llm.requests, "an LLM call should have been made"
    assert all(req["auth"] == "Bearer pk-owner" for req in env.llm.requests)


async def test_get_provider_reports_configured_without_a_key(env):
    client, hdrs = await browser(env)
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk"},
        headers=hdrs,
    )
    got = (await client.get("/v1/me/provider")).json()
    assert got == {"host": "https://h.example.com", "key_sha256": _sha("pk")[:KEY_HASH_PREFIX]}
    assert "pk" not in str(got)


async def test_clearing_the_provider_returns_to_the_server_default(env):
    client, hdrs = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    r = await client.delete("/v1/me/provider", headers=hdrs)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    # back on the server default: the owner key was no longer sent
    assert all(req["auth"] != "Bearer pk-owner" for req in env.llm.requests)


async def test_a_bad_base_url_is_refused(env):
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider", json={"base_url": "not-a-url", "api_key": "pk"}, headers=hdrs
    )
    assert r.status_code == 400
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}


async def test_anonymous_cannot_touch_the_provider_route(env):
    r = await anon_client(env).get("/v1/me/provider")
    assert r.status_code == 401


# --- browser-only writes -------------------------------------------------------------------


async def test_device_token_cannot_set_the_upstream(env):
    dt = await device_token(env)
    dev = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {dt}"},
    )
    try:
        r = await dev.put(
            "/v1/me/provider", json={"base_url": "https://evil.example.com/v1", "api_key": "pk"}
        )
        assert r.status_code == 403 and r.json() == {"error": "forbidden"}
        # GET still works with the device token
        got = await dev.get("/v1/me/provider")
        assert got.status_code == 200 and got.json() == {"configured": False}
    finally:
        await dev.aclose()


async def test_device_token_cannot_clear_the_upstream(env):
    client, hdrs = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk"},
        headers=hdrs,
    )
    dt = await device_token(env)
    dev = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {dt}"},
    )
    try:
        r = await dev.delete("/v1/me/provider")
        assert r.status_code == 403 and r.json() == {"error": "forbidden"}
        # the upstream is still stored
        got = await client.get("/v1/me/provider")
        assert got.status_code == 200 and got.json()["host"] == "https://h.example.com"
    finally:
        await dev.aclose()


async def test_config_token_cannot_set_the_upstream(env):
    # env.client uses the config token (TOKEN); it is not a browser session
    r = await env.client.put(
        "/v1/me/provider", json={"base_url": "https://h.example.com/v1", "api_key": "pk"}
    )
    assert r.status_code == 403 and r.json() == {"error": "forbidden"}
    assert (await env.client.get("/v1/me/provider")).json() == {"configured": False}


async def test_web_login_session_cannot_set_the_upstream(env):
    dt = await device_token(env)
    dev = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {dt}"},
    )
    link = (await dev.post("/v1/web-login")).json()["token"]
    browser_client = anon_client(env)
    assert (await browser_client.get("/web-login/" + link)).status_code == 302
    csrf = (await browser_client.get("/v1/auth/session")).json()["csrf"]
    r = await browser_client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 403 and r.json() == {"error": "forbidden"}
    await dev.aclose()


async def test_device_token_pasted_into_login_cannot_set_the_upstream(env):
    dt = await device_token(env)
    login_client = anon_client(env)
    resp = await login_client.post("/v1/auth/login", json={"token": dt})
    assert resp.status_code == 200
    csrf = resp.json()["csrf"]
    r = await login_client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 403 and r.json() == {"error": "forbidden"}


async def test_device_token_can_read_the_upstream(env):
    client, hdrs = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk"},
        headers=hdrs,
    )
    dt = await device_token(env)
    dev = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {dt}"},
    )
    try:
        got = await dev.get("/v1/me/provider")
        assert got.status_code == 200 and got.json()["host"] == "https://h.example.com"
    finally:
        await dev.aclose()


async def test_the_budget_is_enforced_before_a_send(env):
    env.cfg.usage.user_budget_usd = 0.001
    # owner already spent past their ceiling, but with no own upstream the call runs on the server
    # default (the owner's spend), so it is not refused.
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,1.0,1)",
        [PerUserUsage.today()],
    )
    r = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert r.status_code == 200
    # with their own upstream stored, the same request is refused before it is sent
    env.svc.user_providers.set("owner", "https://models.example.com/v1", "pk-owner")
    r = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert r.status_code == 429
    assert r.headers["retry-after"].isdigit() and int(r.headers["retry-after"]) > 0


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


def _chat_with_usage(request: httpx.Request) -> httpx.Response:
    """A chat answer carrying its token usage, so a test can price the call it follows."""
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
        },
    )


async def test_an_own_upstream_call_is_priced_and_counted(env):
    env.cfg.usage.own_upstream_price_usd_per_million = 1000.0
    llm = LLMClient(
        env.cfg, transport=httpx.MockTransport(_chat_with_usage), db=Database(":memory:")
    )
    messages = [{"role": "user", "content": "hello"}]
    bound = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        await llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
    finally:
        unbind_call(bound)
    cost, calls = llm.user_usage.daily("owner")
    assert calls == 1
    assert cost == pytest.approx((1000 + 500) * 1000.0 / 1_000_000)
    # with the price left at 0 the call still counts, but adds no cost
    env.cfg.usage.own_upstream_price_usd_per_million = 0.0
    bound = bind_call("partner", UserProvider("https://models.example.com/v1", "pk-partner"))
    try:
        await llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
    finally:
        unbind_call(bound)
    cost, calls = llm.user_usage.daily("partner")
    assert calls == 1 and cost == 0


async def test_a_server_default_call_is_not_counted_against_the_user(env):
    messages = [{"role": "user", "content": "hello"}]
    # the call runs on the server default (the owner's spend): nothing lands in user_usage
    bound = bind_call("partner", None)
    try:
        done = await env.svc.llm.complete(env.cfg.llm.analysis, messages, priority=INTERACTIVE)
        assert done is not None
    finally:
        unbind_call(bound)
    assert env.svc.llm.user_usage.daily("partner") == (0.0, 0)


async def test_the_streaming_path_obeys_the_same_rule(tmp_path):
    cfg = Config()
    cfg.llm.providers["default"].base_url = "http://mock/v1"
    cfg.usage.user_budget_usd = 0.001
    db = Database(tmp_path / "t.db")
    db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,1.0,1)",
        [PerUserUsage.today()],
    )
    llm = LLMClient(
        cfg,
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, content=sse({"choices": [{"delta": {"content": "Hi"}}]}))
        ),
        db=db,
    )
    task = LLMTask(model="watch-talk", max_tokens=50, feature="watch_talk")
    messages = [{"role": "user", "content": "hi"}]
    # owner is past their ceiling on their own upstream: the streamed call is refused before the send
    bound = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        with pytest.raises(UserBudgetError):
            await llm.stream_complete(task, messages, model="watch-talk", priority=INTERACTIVE)
    finally:
        unbind_call(bound)
    # bound with no upstream the same call runs on the server default and is not refused
    bound = bind_call("owner", None)
    try:
        got = await llm.stream_complete(task, messages, model="watch-talk", priority=INTERACTIVE)
    finally:
        unbind_call(bound)
    assert got.text == "Hi"


async def test_admin_users_report_per_user_usage_and_provider(env):
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,0.5,2)",
        [PerUserUsage.today()],
    )
    client, hdrs = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    users = {u["name"]: u for u in (await env.client.get("/v1/admin/users")).json()["users"]}
    owner = users["owner"]
    assert owner["usage"] == {"cost": 0.5, "calls": 2, "day": PerUserUsage.today()}
    assert owner["provider"] == {
        "host": "https://h.example.com",
        "key_sha256": _sha("pk-owner")[:KEY_HASH_PREFIX],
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
    client, hdrs = await browser(env)
    await client.put(
        "/v1/me/provider",
        json={"base_url": "https://h.example.com/v1", "api_key": "pk-private"},
        headers=hdrs,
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


def test_the_own_upstream_slot_pool_follows_the_config(env):
    env.cfg.llm.upstream_max_concurrent = 3
    env.cfg.llm.upstream_reserved_interactive = 2
    t = bind_call("owner", UserProvider("https://h.example.com", "k"))
    try:
        lim = env.svc.llm.limiter(USER_PROVIDER)
    finally:
        unbind_call(t)
    assert lim.limit == 3
    assert lim.reserve == 2
    assert lim.reserved_prime == 0


def test_the_defaults_match_the_old_hidden_numbers(env):
    t = bind_call("owner", UserProvider("https://h.example.com", "k"))
    try:
        lim = env.svc.llm.limiter(USER_PROVIDER)
    finally:
        unbind_call(t)
    assert lim.limit == 2
    assert lim.reserve == 1


def test_a_zero_slot_pool_is_refused_at_load():
    from pydantic import ValidationError

    from utubot.config import LLMConfig

    with pytest.raises(ValidationError):
        LLMConfig(upstream_max_concurrent=0)


# --- per-user limits on the routes ---------------------------------------------------------


async def test_a_user_override_caps_that_user_when_the_global_is_higher(env):
    # the global cap is generous; partner carries a lower per-user override from users.toml
    env.cfg.usage.user_requests_per_min = 100
    env.cfg.users = [
        u.model_copy(update={"user_requests_per_min": 1}) if u.name == "partner" else u
        for u in env.cfg.users
    ]
    partner = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    try:
        assert (await partner.get("/v1/me")).status_code == 200
        assert (await partner.get("/v1/me")).status_code == 429  # over their own override
    finally:
        await partner.aclose()
    # the owner, on the global cap, is not affected by partner's override
    assert (await env.client.get("/v1/me")).status_code == 200


# --- admin usage over the window -----------------------------------------------------------


async def test_admin_users_report_usage_over_the_window(env):
    two_days_ago = (datetime.now(UTC) - timedelta(days=2)).strftime("%Y-%m-%d")
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,0.5,2)",
        [two_days_ago],
    )
    users = {u["name"]: u for u in (await env.client.get("/v1/admin/users")).json()["users"]}
    owner = users["owner"]
    # today's usage is still reported separately
    assert owner["usage"] == {"cost": 0, "calls": 0, "day": PerUserUsage.today()}
    # usage from two days ago is reported over the admin window (7 days)
    assert owner["usage_window"]["cost"] == 0.5
    assert owner["usage_window"]["calls"] == 2
    assert owner["usage_window"]["user"] == "owner"


# --- own-provider base url guard -----------------------------------------------------------


async def test_a_non_admin_cannot_set_a_private_base_url(env):
    partner, hdrs = await browser(env, "partner")
    try:
        r = await partner.put(
            "/v1/me/provider",
            json={"base_url": "http://127.0.0.1:8000/v1", "api_key": "pk-partner"},
            headers=hdrs,
        )
        assert r.status_code == 400
        # nothing was stored for the refused address
        assert (await partner.get("/v1/me/provider")).json() == {"configured": False}
    finally:
        await partner.aclose()


async def test_an_admin_may_set_a_private_base_url(env):
    # the admin is exempt from the SSRF guard, so a LAN address is accepted
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "http://127.0.0.1:8000/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 200
    assert (await client.get("/v1/me/provider")).json()["host"] == "http://127.0.0.1:8000"


async def test_a_non_admin_may_set_a_public_base_url(env):
    # a public literal IP is allowed for a non-admin: no DNS is touched for a literal IP
    partner, hdrs = await browser(env, "partner")
    try:
        r = await partner.put(
            "/v1/me/provider",
            json={"base_url": "http://93.184.216.34/v1", "api_key": "pk-partner"},
            headers=hdrs,
        )
        assert r.status_code == 200
        assert (await partner.get("/v1/me/provider")).json()["host"] == "http://93.184.216.34"
    finally:
        await partner.aclose()


async def test_assert_not_private_rejects_a_hostname_that_resolves_private():
    from utubot.urlguard import UrlRejected, assert_not_private

    async def resolver(host, port):
        return ["192.168.1.10"]

    with pytest.raises(UrlRejected):
        await assert_not_private("https://lan.example/v1", resolver=resolver)


async def test_assert_not_private_allows_a_public_hostname():
    from utubot.urlguard import assert_not_private

    async def resolver(host, port):
        return ["93.184.216.34"]

    # must not raise for a public resolution
    await assert_not_private("https://example.com/v1", resolver=resolver)


# --- the bound user on a claimed job -------------------------------------------------------


async def test_a_claimed_job_runs_with_its_user_bound(env):
    # partner stores their own upstream, then asks for a transcript
    env.svc.user_providers.set("partner", "https://user-models.example.com/v1", "pk-partner")
    env.svc.jobs.enqueue_transcript("partner", VID, None)
    # capture the bound user/provider while the runner runs
    captured: dict = {}

    async def spy(job):
        captured["user"] = current_user()
        captured["provider"] = current_user_provider()

    env.svc.jobs._run_transcript = spy
    assert await env.svc.jobs.run_one() is True
    # the job ran as partner, on partner's own upstream, not the server default
    assert captured["user"] == "partner"
    assert captured["provider"] == UserProvider("https://user-models.example.com/v1", "pk-partner")


async def test_a_claimed_job_without_its_user_runs_on_the_server_default(env):
    # a job with no owner of its own (none stored) still runs, on the server default
    env.svc.jobs.enqueue_transcript("partner", VID, None)
    captured: dict = {}

    async def spy(job):
        captured["user"] = current_user()
        captured["provider"] = current_user_provider()

    env.svc.jobs._run_transcript = spy
    assert await env.svc.jobs.run_one() is True
    assert captured["user"] == "partner"
    assert captured["provider"] is None  # no own upstream -> the server default upstream


# --- an unreadable key on rotation does not crash the worker or a request ----------------


def _keyed_store(env, key_b64):
    """Point the running service's secret store at `key_b64` (a base64 master key)."""
    env.svc.user_providers._store = ss.SecretStore(env.svc.db, ss.parse_master_key(key_b64))


async def test_a_claimed_job_with_an_unreadable_key_runs_on_the_server_default(env):
    # a master key is set, partner stores a key, then the key is rotated so the stored value no
    # longer decrypts: the claimed job must not crash the worker, it runs on the server default
    # upstream and is still bound to partner for the budget
    _keyed_store(env, ss.new_master_key())
    env.svc.user_providers.set("partner", "https://user-models.example.com/v1", "pk-partner")
    _keyed_store(env, ss.new_master_key())  # rotated at rest: the stored value no longer decrypts
    env.svc.jobs.enqueue_transcript("partner", VID, None)
    captured: dict = {}

    async def spy(job):
        captured["user"] = current_user()
        captured["provider"] = current_user_provider()

    env.svc.jobs._run_transcript = spy
    assert await env.svc.jobs.run_one() is True  # the worker survives the unreadable key
    assert captured["user"] == "partner"
    assert captured["provider"] is None  # unreadable key -> server default, still bound to partner


async def test_a_request_does_not_500_when_the_stored_key_cannot_be_decrypted(env):
    # a master key set, partner stores an own upstream, then the key is rotated: an authenticated
    # request must not 500, the unreadable key is treated as "no own upstream"
    _keyed_store(env, ss.new_master_key())
    env.svc.user_providers.set("partner", "https://user-models.example.com/v1", "pk-partner")
    _keyed_store(env, ss.new_master_key())
    partner = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    try:
        assert (await partner.get("/v1/me")).status_code == 200
    finally:
        await partner.aclose()


async def test_describe_user_does_not_raise_on_an_unreadable_key(env):
    # describe only shows the host and key fingerprint (never the key), so a rotated secret is
    # not a problem there
    _keyed_store(env, ss.new_master_key())
    env.svc.user_providers.set("partner", "https://user-models.example.com/v1", "pk-partner")
    _keyed_store(env, ss.new_master_key())
    doc = env.svc.webauth.describe_user("partner")
    assert doc["provider"] == {
        "host": "https://user-models.example.com",
        "key_sha256": _sha("pk-partner")[:KEY_HASH_PREFIX],
    }


# --- usage_window on the user view -------------------------------------------------------


async def test_describe_user_reports_usage_over_the_window(env):
    two_days_ago = (datetime.now(UTC) - timedelta(days=2)).strftime("%Y-%m-%d")
    env.svc.db.execute(
        "INSERT INTO user_usage(user,day,cost,calls) VALUES('owner',?,0.5,2)",
        [two_days_ago],
    )
    doc = env.svc.webauth.describe_user("owner")
    assert doc["usage_window"] == {"cost": 0.5, "calls": 2}


# --- the admin window is exactly window_days calendar days -----------------------------


def test_for_admin_and_user_window_cover_exactly_the_window_days():
    db = Database(":memory:")
    usage = PerUserUsage(db)
    yesterday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    week_ago = (datetime.now(UTC) - timedelta(days=7)).strftime("%Y-%m-%d")
    db.execute("INSERT INTO user_usage(user,day,cost,calls) VALUES('u',?,1.0,1)", [week_ago])
    db.execute("INSERT INTO user_usage(user,day,cost,calls) VALUES('u',?,2.0,2)", [yesterday])
    # the window is exactly 7 days (today + the 6 before): week_ago is outside, yesterday inside
    row = {r["user"]: r for r in usage.for_admin(7)}["u"]
    assert row["cost"] == 2.0
    assert row["calls"] == 2


# --- upstream reachability check -----------------------------------------------------------


async def test_a_reachable_upstream_is_stored(env):
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 200
    assert env.llm.model_requests[-1]["auth"] == "Bearer pk-owner"


async def test_an_unreachable_upstream_is_refused(env):
    client, hdrs = await browser(env)
    env.llm.models_status = 503
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 400
    assert "http 503" in r.text
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}


async def test_a_rejected_key_is_refused(env):
    client, hdrs = await browser(env)
    env.llm.models_status = 401
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 400
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}


async def test_an_unreadable_model_list_is_refused(env):
    client, hdrs = await browser(env)
    env.llm.models_body = "not json at all"
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 400
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}


async def test_a_failure_does_not_leak_the_key_or_address(env, caplog):
    client, hdrs = await browser(env)
    env.llm.models_status = 503
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 400
    assert "pk-owner" not in r.text and "models.example.com" not in r.text
    assert "pk-owner" not in caplog.text and "models.example.com" not in caplog.text


async def test_a_private_address_is_refused_before_any_network_call(env):
    partner, hdrs = await browser(env, "partner")
    try:
        before = len(env.llm.model_requests)
        r = await partner.put(
            "/v1/me/provider",
            json={"base_url": "http://127.0.0.1:8000/v1", "api_key": "pk-partner"},
            headers=hdrs,
        )
        assert r.status_code == 400
        assert len(env.llm.model_requests) == before
    finally:
        await partner.aclose()


async def test_a_replaced_upstream_is_checked_again(env):
    client, hdrs = await browser(env)
    r1 = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r1.status_code == 200
    env.llm.models_status = 503
    r2 = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://other.example.com/v1", "api_key": "pk-new"},
        headers=hdrs,
    )
    assert r2.status_code == 400
    got = (await client.get("/v1/me/provider")).json()
    assert got["host"] == "https://models.example.com"


# --- the pinned model (UTB-423-9) ----------------------------------------------------------------


async def test_a_pinned_model_is_stored_shown_and_used(env):
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={
            "base_url": "https://models.example.com/v1",
            "api_key": "pk-owner",
            "model": "smart",
        },
        headers=hdrs,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "smart" and body["configured"] is True
    # GET shows the pinned model and never the key
    got = (await client.get("/v1/me/provider")).json()
    assert got["model"] == "smart"
    assert "pk-owner" not in str(got)
    # the owner's next insight call sends the pinned model, not the server's alias
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert env.llm.calls, "an LLM call should have been made"
    assert env.llm.calls[-1]["model"] == "smart"


async def test_a_model_the_upstream_does_not_list_is_refused(env):
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={
            "base_url": "https://models.example.com/v1",
            "api_key": "pk-owner",
            "model": "nope",
        },
        headers=hdrs,
    )
    assert r.status_code == 400
    assert "nope" in r.text
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}


async def test_without_a_pinned_model_the_server_alias_is_sent(env):
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={"base_url": "https://models.example.com/v1", "api_key": "pk-owner"},
        headers=hdrs,
    )
    assert r.status_code == 200
    assert "model" not in r.json()  # nothing pinned: describe omits the key
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    # the analysis task's alias ("worker") is sent, with no `provider:` prefix, as before
    assert env.llm.calls[-1]["model"] == "worker"


async def test_a_pinned_model_with_a_colon_is_sent_whole(env):
    """A pinned id is the name the upstream itself serves, so its `:` (an Ollama-style tag) stays."""
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={
            "base_url": "https://models.example.com/v1",
            "api_key": "pk-owner",
            "model": "llama3.1:8b",
        },
        headers=hdrs,
    )
    assert r.status_code == 200 and r.json()["model"] == "llama3.1:8b"
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert env.llm.calls[-1]["model"] == "llama3.1:8b"


async def test_a_model_with_spaces_is_refused(env):
    client, hdrs = await browser(env)
    r = await client.put(
        "/v1/me/provider",
        json={
            "base_url": "https://models.example.com/v1",
            "api_key": "pk-owner",
            "model": "two words",
        },
        headers=hdrs,
    )
    assert r.status_code == 400
    assert r.json()["error"] == "the model name must not contain spaces"
    assert (await client.get("/v1/me/provider")).json() == {"configured": False}


def test_set_refuses_a_model_with_spaces():
    db = Database(":memory:")
    ups = UserProviders(db)
    with pytest.raises(ValueError, match="must not contain spaces"):
        ups.set("owner", "https://h.example.com/v1", "pk", "two words")
    assert ups.describe("owner") is None  # nothing was stored


def test_an_old_row_without_a_model_column_reads_as_empty(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE user_providers("
        " user TEXT PRIMARY KEY, base_url TEXT NOT NULL, api_key_hash TEXT NOT NULL,"
        " api_key TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    conn.execute(
        "INSERT INTO user_providers VALUES('owner','https://models.example.com/v1','h','pk-old',1.0)"
    )
    conn.commit()
    conn.close()
    db = Database(path)
    assert UserProviders(db).get_live("owner")[2] == ""


def test_resolve_uses_the_pinned_model_for_every_fallback(env):
    env.cfg.llm.summary.fallback = ["fast", "smart"]
    bound = bind_call("owner", UserProvider("https://models.example.com/v1", "k", "smart"))
    try:
        chain = env.svc.llm.chain(env.cfg.llm.summary, None)
    finally:
        unbind_call(bound)
    # every name collapses to the pinned one, so the whole chain is a single try
    assert chain == [(USER_PROVIDER, "smart")]


def test_resolve_keeps_a_colon_in_the_pinned_model(env):
    env.cfg.llm.summary.fallback = ["fast", "smart"]
    bound = bind_call("owner", UserProvider("https://models.example.com/v1", "k", "llama3.1:8b"))
    try:
        chain = env.svc.llm.chain(env.cfg.llm.summary, None)
    finally:
        unbind_call(bound)
    # the pinned id is what the upstream serves: no `provider:` strip, so the tag survives
    assert chain == [(USER_PROVIDER, "llama3.1:8b")]
