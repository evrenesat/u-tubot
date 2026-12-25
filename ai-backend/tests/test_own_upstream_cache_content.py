from __future__ import annotations

import httpx

from tests.conftest import OTHER_TOKEN
from utubot.content import summary_task_key
from utubot.llm import INTERACTIVE
from utubot.userproviders import UserProvider, bind_call, cache_scope, unbind_call

VID = "abcdefghijk"


def use_own_upstream(env, user: str) -> None:
    env.svc.user_providers.set(user, "https://models.example.com/v1", f"pk-{user}")


def partner_client(env) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )


async def test_own_upstream_summary_not_stored_in_shared_cache(env):
    use_own_upstream(env, "owner")
    r = await env.client.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 5000})
    assert r.json()["status"] == "ready"
    assert env.svc.db.one("SELECT 1 FROM summaries WHERE video_id=?", [VID]) is None

    partner = partner_client(env)
    try:
        calls_before = len(env.llm.calls)
        r2 = await partner.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 5000})
        assert r2.json()["status"] == "ready"
        assert len(env.llm.calls) > calls_before
    finally:
        await partner.aclose()


async def test_an_own_upstream_caller_does_not_read_the_shared_summary(env):
    partner = partner_client(env)
    try:
        r1 = await partner.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 5000})
        assert r1.json()["status"] == "ready"

        use_own_upstream(env, "owner")
        calls_before = len(env.llm.calls)
        r2 = await env.client.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 5000})
        assert r2.json()["status"] == "ready"
        assert len(env.llm.calls) > calls_before
        assert env.llm.requests[-1]["auth"] == "Bearer pk-owner"
    finally:
        await partner.aclose()


async def test_an_own_upstream_insight_is_not_stored_or_served(env):
    use_own_upstream(env, "owner")
    r = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert r.json()["status"] == "ready"
    assert env.svc.db.one("SELECT 1 FROM insights WHERE video_id=?", [VID]) is None

    partner = partner_client(env)
    try:
        calls_before = len(env.llm.calls)
        r2 = await partner.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
        assert r2.json()["status"] == "ready"
        assert len(env.llm.calls) > calls_before
    finally:
        await partner.aclose()


async def test_an_own_upstream_insight_does_not_read_the_shared_insight(env):
    partner = partner_client(env)
    try:
        r1 = await partner.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
        assert r1.json()["status"] == "ready"

        use_own_upstream(env, "owner")
        calls_before = len(env.llm.calls)
        r2 = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
        assert r2.json()["status"] == "ready"
        assert len(env.llm.calls) > calls_before
    finally:
        await partner.aclose()


async def test_own_upstream_ask_answer_is_scoped_per_user(env):
    use_own_upstream(env, "owner")
    body = {"question": "How many?", "wait_ms": 5000}
    r1 = await env.client.post(f"/v1/videos/{VID}/ask", json=body)
    assert r1.json()["status"] == "ready"

    partner = partner_client(env)
    try:
        calls_before = len(env.llm.calls)
        r2 = await partner.post(f"/v1/videos/{VID}/ask", json=body)
        assert r2.json()["status"] == "ready"
        assert len(env.llm.calls) > calls_before
    finally:
        await partner.aclose()


async def test_own_upstream_condensed_not_stored(env):
    env.cfg.summary.token_budget = 200
    env.cfg.summary.chunk_tokens = 100
    env.fetcher.text = "\n".join(f"[00:{i:02d}] line {i} " + "word " * 20 for i in range(40))

    use_own_upstream(env, "owner")
    r = await env.client.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 10000})
    assert r.json()["status"] == "ready"
    assert env.svc.db.one("SELECT 1 FROM condensed WHERE video_id=?", [VID]) is None

    partner = partner_client(env)
    try:
        r2 = await partner.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 10000})
        assert r2.json()["status"] == "ready"
        row = env.svc.db.one("SELECT 1 FROM condensed WHERE video_id=?", [VID])
        assert row is not None
    finally:
        await partner.aclose()


async def test_own_upstream_schedule_long_returns_false(env):
    from utubot.config import UserPolicy

    env.cfg.summary.auto_long = True
    use_own_upstream(env, "owner")
    tokens = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        result = env.svc.content.schedule_long("owner", UserPolicy(), VID, {}, "builtin/panel")
        assert result is False
    finally:
        unbind_call(tokens)


def test_summary_task_key_unbound():
    key = summary_task_key(VID, "k", "h", "en", INTERACTIVE)
    assert key == ("summary", VID, "k", "h", "en")


def test_cache_scope_unbound_and_bound():
    assert cache_scope() == ""
    tokens = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        assert cache_scope() == "|user=owner"
    finally:
        unbind_call(tokens)
