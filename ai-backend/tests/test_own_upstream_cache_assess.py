from __future__ import annotations

import json
import time

import httpx

from tests.conftest import OTHER_TOKEN
from utubot.assess import OWN_DEEP_MAX, topics_hash
from utubot.llm import LLMError
from utubot.models import BatchTaskRequest, BatchVideo
from utubot.userproviders import CACHE_SCOPE_MARK, UserProvider, bind_call, unbind_call

VID = "abcdefghijk"
SCOPED_QUESTION = "Scoped question?"


def vid(i, title, **kw):
    return {"video_id": f"vid{i:08d}", "title": title, **kw}


def use_own_upstream(env, user: str) -> None:
    env.svc.user_providers.set(user, "https://models.example.com/v1", "pk-" + user)


def partner_client(env) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )


def partner_shares_owner_topics(env) -> None:
    """The partner's topic list becomes the owner's, so both key triage with the same topics hash
    and the shared row is one an own-upstream owner would otherwise read."""
    owner = next(u for u in env.cfg.users if u.name == "owner")
    partner = next(u for u in env.cfg.users if u.name == "partner")
    partner.policy.hide_topics = list(owner.policy.hide_topics)
    partner.policy.mark_topics = list(owner.policy.mark_topics)


def insert_triage(env, video_id: str, topics_hash_value: str, question: str) -> None:
    env.svc.db.execute(
        "INSERT OR REPLACE INTO triage(video_id,topics_hash,json,created_at) VALUES(?,?,?,?)",
        [video_id, topics_hash_value, json.dumps({"title_question": question}), time.time()],
    )


async def test_an_own_upstream_triage_is_not_stored_for_others(env):
    partner_shares_owner_topics(env)
    use_own_upstream(env, "owner")
    videos = [vid(1, "A normal tutorial")]
    r = await env.client.post(
        "/v1/assess", json={"videos": videos, "section": "home", "wait_ms": 2000}
    )
    assert r.status_code == 200
    rows = env.svc.db.all(
        "SELECT topics_hash FROM triage WHERE video_id=?", [videos[0]["video_id"]]
    )
    assert rows
    assert all(CACHE_SCOPE_MARK in row["topics_hash"] for row in rows)

    partner = partner_client(env)
    try:
        calls_before = len(env.llm.calls)
        r2 = await partner.post(
            "/v1/assess", json={"videos": videos, "section": "home", "wait_ms": 2000}
        )
        assert r2.status_code == 200
        assert len(env.llm.calls) > calls_before
    finally:
        await partner.aclose()


async def test_an_own_upstream_caller_does_not_read_the_shared_triage(env):
    partner_shares_owner_topics(env)
    partner = partner_client(env)
    try:
        r1 = await partner.post(
            "/v1/assess", json={"videos": [vid(1, "A normal tutorial")], "wait_ms": 2000}
        )
        assert r1.status_code == 200

        use_own_upstream(env, "owner")
        r2 = await env.client.post(
            "/v1/assess", json={"videos": [vid(1, "A normal tutorial")], "wait_ms": 2000}
        )
        assert r2.status_code == 200
        assert env.llm.requests[-1]["auth"] == "Bearer pk-owner"
    finally:
        await partner.aclose()


async def test_an_own_upstream_deep_analysis_is_kept_in_memory(env):
    tokens = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        await env.svc.assessor._deep_analysis(VID, {"title_question": "Why?"}, 900)
    finally:
        unbind_call(tokens)
    assert env.svc.db.one("SELECT 1 FROM deep WHERE video_id=?", [VID]) is None

    tokens = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        deep = env.svc.assessor._deep(VID)
        assert deep is not None and deep["answer_short"] == "Yes, since v3."
    finally:
        unbind_call(tokens)

    tokens = bind_call("partner", UserProvider("https://models.example.com/v1", "pk-partner"))
    try:
        assert env.svc.assessor._deep(VID) is None
    finally:
        unbind_call(tokens)
    assert env.svc.assessor._deep(VID) is None


async def test_the_deep_memory_cache_is_bounded(env):
    tokens = bind_call("owner", UserProvider("https://models.example.com/v1", "pk-owner"))
    try:
        for i in range(OWN_DEEP_MAX + 1):
            await env.svc.assessor._deep_analysis(f"vid{i:08d}", {"title_question": "Why?"}, 900)
    finally:
        unbind_call(tokens)
    assert len(env.svc.assessor._own_deep) <= OWN_DEEP_MAX


async def test_the_title_question_skips_a_scoped_triage_row(env):
    video = BatchVideo(
        video_id=VID, tasks=[BatchTaskRequest(task="summary")], title="A plain title"
    )
    insert_triage(env, VID, topics_hash([], None) + CACHE_SCOPE_MARK + "owner", "Scoped question?")
    assert env.svc.batch._title_question(VID, video) is None

    insert_triage(env, VID, topics_hash([], None), "Shared question?")
    assert env.svc.batch._title_question(VID, video) == "Shared question?"


async def test_the_server_triage_key_is_unchanged(env):
    partner = partner_client(env)
    try:
        r = await partner.post(
            "/v1/assess", json={"videos": [vid(1, "A normal tutorial")], "wait_ms": 2000}
        )
        assert r.status_code == 200
    finally:
        await partner.aclose()
    row = env.svc.db.one(
        "SELECT 1 FROM triage WHERE video_id=? AND topics_hash=?",
        [f"vid{1:08d}", topics_hash([], None)],
    )
    assert row is not None


async def test_the_summary_title_question_skips_a_scoped_triage_row(env):
    insert_triage(env, VID, topics_hash([], None) + CACHE_SCOPE_MARK + "owner", SCOPED_QUESTION)
    assert env.svc.content._title_question(VID) == ""

    insert_triage(env, VID, topics_hash([], None), "Shared question?")
    assert env.svc.content._title_question(VID) == "Shared question?"


async def test_the_shared_summary_prompt_carries_no_scoped_question(env):
    insert_triage(env, VID, topics_hash([], None) + CACHE_SCOPE_MARK + "owner", SCOPED_QUESTION)
    partner = partner_client(env)
    try:
        r = await partner.get(
            f"/v1/videos/{VID}/summary", params={"prompt": "panel", "wait_ms": 5000}
        )
        assert r.json()["status"] == "ready"
    finally:
        await partner.aclose()
    prompts = [m["content"] for c in env.llm.calls for m in c["messages"]]
    assert any("Question the title poses" in p for p in prompts), "the panel prompt never ran"
    assert not any(SCOPED_QUESTION in p for p in prompts)


def fail_the_analysis(env) -> None:
    """Fail only the deep-analysis call, so one tier 2 job ends as a remembered failure."""
    original = env.svc.llm.chat_json

    async def boom(task, messages, **kwargs):
        if messages[0]["content"].startswith("You analyse a YouTube video"):
            raise LLMError("boom")
        return await original(task, messages, **kwargs)

    env.svc.llm.chat_json = boom


async def test_a_tier2_failure_is_cleared_by_retry(env):
    fail_the_analysis(env)
    question = {"video_id": VID, "title": "Does it work?", "duration_s": 900}
    registry = env.svc.assessor.tier2

    use_own_upstream(env, "owner")
    r = await env.client.post("/v1/assess", json={"videos": [question], "wait_ms": 2000})
    assert r.status_code == 200
    await env.svc.assessor.drain()
    assert registry._failures, "the own-upstream analysis failure was never remembered"
    assert env.svc.artifacts.retry(VID)["analysis"] == 1
    assert not registry._failures

    partner = partner_client(env)
    try:
        r = await partner.post("/v1/assess", json={"videos": [question], "wait_ms": 2000})
        assert r.status_code == 200
    finally:
        await partner.aclose()
    await env.svc.assessor.drain()
    assert registry._failures, "the server analysis failure was never remembered"
    assert env.svc.artifacts.retry(VID)["analysis"] == 1
    assert not registry._failures
