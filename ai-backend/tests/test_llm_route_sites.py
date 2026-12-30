"""The quick, interactive call sites run under their own named routes (UTB-1099 slice 6).

The eight route names are constants in `llm_routes.py`, each has an example table in
`config.example.toml`, and each call site passes the routed task while keeping its feature. With no
`[llm.tasks.*]` table the task is the old fixed task unchanged.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from tests.test_playback_resolver import FakeLLM, answer, candidate_times, deps_for, make_request
from tests.test_research import ask, finished, with_tv
from tests.test_research_resolve import QUESTION, RESOLVED, SG1, SG_ANSWER, ResolveWorld
from tests.test_screens import tv, wait_for_status
from utubot import llm_routes
from utubot.config import Config, LLMRoute, LLMTask
from utubot.intentgate import CLEAR, R_JUDGE_ERROR, Verdict
from utubot.llm_routes import (
    ROUTE_INTENT,
    ROUTE_NAMES,
    ROUTE_PLAN,
    ROUTE_PRESET,
    ROUTE_QUESTION,
    ROUTE_QUICK_WRITE,
    ROUTE_RESOLVE,
    ROUTE_SCENE,
    ROUTE_SCREEN_QUESTION,
)
from utubot.playback.resolver import REASON_MODEL_DOWN, Deps, resolve

ROOT = Path(__file__).resolve().parents[1]
VID = "abcdefghijk"


def _kind_of(messages: list[dict[str, Any]]) -> str:
    system = messages[0]["content"]
    if system.startswith("You write web search queries"):
        return "plan"
    if system.startswith("You look at one frame"):
        return "vision"
    if system.startswith("You write a short scene brief"):
        return "scene"
    if system.startswith("The viewer is watching what the context shows"):
        return "resolve"
    return "write"


def test_every_route_name_has_an_example_table_and_back():
    text = (ROOT / "config.example.toml").read_text()
    live = tomllib.loads(text).get("llm", {}).get("tasks", {})
    commented = set(re.findall(r"^\s*#\s*\[llm\.tasks\.([A-Za-z0-9_-]+)\]", text, re.M))
    assert set(live) | commented == set(ROUTE_NAMES)


def test_every_route_name_is_used_in_code():
    sources = [p.read_text(encoding="utf-8") for p in (ROOT / "src" / "utubot").rglob("*.py")]
    constants = {
        value: name
        for name, value in vars(llm_routes).items()
        if name.startswith("ROUTE_") and isinstance(value, str)
    }
    for route_name in ROUTE_NAMES:
        constant = constants[route_name]
        assert any(re.search(rf"route_task\(\s*{constant}\b", text) for text in sources), route_name


async def test_intent_gate_calls_the_intent_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_INTENT] = LLMRoute(
        alias="intent-alias", priority="interactive", timeout_s=3.0, max_prompt_tokens=800
    )
    seen = []

    async def chat_json(task, messages, **kwargs):
        seen.append(task)
        return {"clear": False, "why": "ok"}

    monkeypatch.setattr(env.svc.intent.llm, "chat_json", chat_json)
    await env.svc.intent.judge("my friend and")
    assert seen and seen[0].route == ROUTE_INTENT
    assert seen[0].model == "intent-alias"


async def test_resolver_routes_both_rounds_as_preset():
    cfg = Config()
    cfg.llm.tasks[ROUTE_PRESET] = LLMRoute(
        alias="preset-alias", fallback=["backup"], priority="interactive"
    )
    req = make_request()
    chosen = candidate_times(req).index(81.0) + 1
    llm = FakeLLM(json.dumps({"index": 99, "confidence": 0.9, "why": "x"}), answer(chosen, 0.9))
    res = await resolve(req, deps_for(llm, cfg))
    assert res.reason_code == "ok"
    assert len(llm.calls) == 2
    for call in llm.calls:
        task = call["task"]
        assert task.route == ROUTE_PRESET
        assert task.model == "preset-alias"
        assert task.fallback == ["backup"]
        assert task.feature == "playback_boundary"


async def test_question_uses_the_question_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_QUESTION] = LLMRoute(
        alias="question-alias",
        fallback=["heavy"],
        priority="interactive",
        timeout_s=30.0,
        max_prompt_tokens=26000,
    )
    seen = []
    original = env.svc.llm.chat_result

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_result", spy)
    res = await env.client.post(f"/v1/videos/{VID}/ask", json={"question": "Why?", "wait_ms": 5000})
    assert res.json()["status"] == "ready"
    assert seen[0].route == ROUTE_QUESTION
    assert seen[0].model == "question-alias"
    assert seen[0].feature == "answer"
    assert env.llm.calls[-1]["model"] == "question-alias"


async def test_glance_uses_the_preset_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_PRESET] = LLMRoute(
        alias="preset-alias",
        fallback=["heavy"],
        priority="interactive",
        timeout_s=10.0,
        max_prompt_tokens=26000,
    )
    seen = []
    original = env.svc.llm.chat_result

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_result", spy)
    res = await env.client.get(
        f"/v1/videos/{VID}/summary", params={"prompt": "panel", "wait_ms": 5000}
    )
    assert res.json()["status"] == "ready"
    assert seen[0].route == ROUTE_PRESET
    assert seen[0].model == "preset-alias"
    assert seen[0].feature == "glance"
    assert env.llm.calls[-1]["model"] == "preset-alias"


async def test_screen_question_uses_its_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_SCREEN_QUESTION] = LLMRoute(
        alias="screen-alias",
        priority="interactive",
        timeout_s=60.0,
        max_prompt_tokens=8000,
        personal=True,
    )
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "search", "query": "jazz"})
    seen = []

    async def chat(task, messages, **kwargs):
        seen.append(task)
        return "Results for jazz."

    monkeypatch.setattr(env.svc.screen_asks.llm, "chat", chat)
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": "what?"})).json()["id"]
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["status"] == "done"
    assert seen[0].route == ROUTE_SCREEN_QUESTION
    assert seen[0].model == "screen-alias"
    assert seen[0].feature == "summary"


async def test_research_plan_scene_resolve_and_quick_write_use_their_routes(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_RESOLVE] = LLMRoute(
        alias="resolve-alias",
        priority="interactive",
        timeout_s=20.0,
        max_prompt_tokens=4000,
        personal=True,
    )
    env.cfg.llm.tasks[ROUTE_SCENE] = LLMRoute(
        alias="scene-alias",
        priority="interactive",
        timeout_s=20.0,
        max_prompt_tokens=4000,
        personal=True,
    )
    env.cfg.llm.tasks[ROUTE_PLAN] = LLMRoute(
        alias="plan-alias",
        fallback=["heavy"],
        priority="interactive",
        timeout_s=20.0,
        max_prompt_tokens=4000,
    )
    env.cfg.llm.tasks[ROUTE_QUICK_WRITE] = LLMRoute(
        alias="quick-write-alias",
        priority="interactive",
        timeout_s=30.0,
        max_prompt_tokens=8000,
        personal=True,
    )
    # Slice 8 owns the accurate writer route; this slice leaves the accurate path unrouted even when
    # that table exists.
    env.cfg.llm.tasks["accurate_write"] = LLMRoute(alias="accurate-alias")

    world = ResolveWorld(env, monkeypatch)
    tasks_by_kind: dict[str, list[LLMTask]] = {}
    original = env.svc.research.llm.chat

    async def recording(task, messages, **kwargs):
        tasks_by_kind.setdefault(_kind_of(messages), []).append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", recording)
    await with_tv(env, SG1)
    world.resolve_reply = json.dumps(RESOLVED)
    world.queries = ["Stargate SG-1 2001 episode plot"]
    world.replies = [json.dumps(SG_ANSWER)]

    accurate = await finished(env, (await ask(env, QUESTION))["id"])
    assert accurate["status"] == "done"
    quick = await finished(env, (await ask(env, "be quick, who is this?"))["id"])
    assert quick["status"] == "done"

    for kind, route, alias in (
        ("resolve", ROUTE_RESOLVE, "resolve-alias"),
        ("scene", ROUTE_SCENE, "scene-alias"),
        ("plan", ROUTE_PLAN, "plan-alias"),
    ):
        assert tasks_by_kind[kind]
        for task in tasks_by_kind[kind]:
            assert task.route == route
            assert task.model == alias
            assert task.feature == "summary"

    writes = tasks_by_kind["write"]
    assert any(
        task.route is None and task.model == env.cfg.llm.answer.model and task.feature == "answer"
        for task in writes
    )
    assert any(
        task.route == ROUTE_QUICK_WRITE
        and task.model == "quick-write-alias"
        and task.feature == "summary"
        for task in writes
    )


async def test_refused_prompt_still_reaches_each_sites_error_handler(env):
    for name in (ROUTE_INTENT, ROUTE_PRESET, ROUTE_PLAN):
        env.cfg.llm.tasks[name] = LLMRoute(
            alias="fast", priority="interactive", max_prompt_tokens=1
        )
    before = len(env.llm.calls)

    verdict = await env.svc.intent.judge("my friend and")
    assert verdict == Verdict(CLEAR, R_JUDGE_ERROR)

    res = await resolve(make_request(), Deps(cfg=env.cfg, llm=env.svc.llm))
    assert res.gave_up is True
    assert res.reason_code == REASON_MODEL_DOWN

    queries = await env.svc.research._plan(0, None, "who built this bridge", "", None, False)
    assert queries == ["who built this bridge"]
    assert len(env.llm.calls) == before


async def test_no_route_table_changes_nothing(env, monkeypatch):
    cfg = env.cfg
    assert cfg.llm.tasks == {}

    intent_seen = []

    async def intent_chat_json(task, messages, **kwargs):
        intent_seen.append(task)
        return {"clear": True, "why": "ok"}

    monkeypatch.setattr(env.svc.intent.llm, "chat_json", intent_chat_json)
    await env.svc.intent.judge("my friend and")
    expected_intent = LLMTask(model=cfg.intent.judge_tier, reasoning_effort="none", max_tokens=200)
    assert intent_seen[0].model_dump() == expected_intent.model_dump()

    req = make_request()
    chosen = candidate_times(req).index(81.0) + 1
    llm = FakeLLM(answer(chosen, 0.9))
    await resolve(req, deps_for(llm, cfg))
    assert llm.calls[0]["task"].model_dump() == cfg.llm.playback_boundary.model_dump()

    content_seen = []
    original_result = env.svc.llm.chat_result

    async def content_spy(task, messages, **kwargs):
        content_seen.append(task)
        return await original_result(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_result", content_spy)
    res = await env.client.post(f"/v1/videos/{VID}/ask", json={"question": "Why?", "wait_ms": 5000})
    assert res.json()["status"] == "ready"
    assert content_seen[-1].model_dump() == cfg.llm.answer.model_dump()
    res = await env.client.get(
        f"/v1/videos/{VID}/summary", params={"prompt": "panel", "wait_ms": 5000}
    )
    assert res.json()["status"] == "ready"
    assert content_seen[-1].model_dump() == cfg.llm.glance_task().model_dump()

    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "search", "query": "jazz"})
    screen_seen = []

    async def screen_chat(task, messages, **kwargs):
        screen_seen.append(task)
        return "Results."

    monkeypatch.setattr(env.svc.screen_asks.llm, "chat", screen_chat)
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": "what?"})).json()["id"]
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["status"] == "done"
    assert screen_seen[0].model_dump() == cfg.llm.summary.model_dump()

    world = ResolveWorld(env, monkeypatch)
    research_tasks: dict[str, list[LLMTask]] = {}
    original_chat = env.svc.research.llm.chat

    async def research_spy(task, messages, **kwargs):
        research_tasks.setdefault(_kind_of(messages), []).append(task)
        return await original_chat(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", research_spy)
    await with_tv(env, SG1)
    world.resolve_reply = json.dumps(RESOLVED)
    world.queries = ["Stargate SG-1 2001 episode plot"]
    world.replies = [json.dumps(SG_ANSWER)]
    accurate = await finished(env, (await ask(env, QUESTION))["id"])
    assert accurate["status"] == "done"
    quick = await finished(env, (await ask(env, "be quick, who is this?"))["id"])
    assert quick["status"] == "done"

    for kind in ("resolve", "scene", "plan"):
        assert research_tasks[kind]
        for task in research_tasks[kind]:
            assert task.model_dump() == cfg.llm.summary.model_dump()

    accurate_write = cfg.llm.answer.model_copy(update={"max_tokens": cfg.research.write_max_tokens})
    quick_write = cfg.llm.summary.model_copy(update={"max_tokens": cfg.research.write_max_tokens})
    writes = research_tasks["write"]
    assert any(task.model_dump() == accurate_write.model_dump() for task in writes)
    assert any(task.model_dump() == quick_write.model_dump() for task in writes)
