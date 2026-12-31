"""The quick, interactive call sites run under their own named routes (UTB-1099 slice 6).

The eight route names are constants in `llm_routes.py`, each has an example table in
`config.example.toml`, and each call site passes the routed task while keeping its feature. With no
`[llm.tasks.*]` table the task is the old fixed task unchanged.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from tests.test_playback_resolver import FakeLLM, answer, candidate_times, deps_for, make_request
from tests.test_research import ask, finished, with_tv
from tests.test_research_resolve import QUESTION, RESOLVED, SG1, SG_ANSWER, ResolveWorld
from tests.test_screens import tv, wait_for_status
from utubot import llm_routes
from utubot.captions.types import Cue
from utubot.config import Config, CutsConfig, LLMConfig, LLMRoute, LLMTask
from utubot.cuts import CUT_MODEL, cuts_model, cuts_task, routed_cuts_task
from utubot.intentgate import CLEAR, R_JUDGE_ERROR, Verdict
from utubot.llm_routes import (
    ROUTE_ACCURATE_WRITE,
    ROUTE_CONDENSE,
    ROUTE_CUTS,
    ROUTE_DEEP_CHECK,
    ROUTE_FRAMES,
    ROUTE_INSIGHT,
    ROUTE_INTENT,
    ROUTE_NAMES,
    ROUTE_PLAN,
    ROUTE_PRESET,
    ROUTE_PROOFREAD,
    ROUTE_QUESTION,
    ROUTE_QUICK_WRITE,
    ROUTE_RESOLVE,
    ROUTE_SCENE,
    ROUTE_SCREEN_QUESTION,
    ROUTE_SUMMARY,
    ROUTE_TRANSLATE,
    ROUTE_TRIAGE,
    ROUTE_VISION,
    ROUTE_WATCHED_CUT,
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
        assert any(
            re.search(rf"(?:route_task|routed_cuts_task)\([^)]*\b{constant}\b", text, re.S)
            for text in sources
        ), route_name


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
        task.route == ROUTE_ACCURATE_WRITE
        and task.model == "accurate-alias"
        and task.feature == "answer"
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


def _commented_tables(text: str, prefix: str) -> dict[str, dict[str, Any]]:
    """The example tables written as comments in `config.example.toml`, parsed as if enabled."""
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        header = re.match(rf"^\s*#\s*\[{prefix}\.([A-Za-z0-9_-]+)\]", line)
        if header:
            current = header.group(1)
            blocks[current] = [f"[{prefix}.{current}]"]
            continue
        if current is not None:
            if re.match(r"^\s*#\s*[A-Za-z0-9_-]+\s*=", line):
                blocks[current].append(re.sub(r"^\s*#\s?", "", line, count=1))
            else:
                current = None
    out: dict[str, dict[str, Any]] = {}
    for name, lines in blocks.items():
        parsed = tomllib.loads("\n".join(lines))
        node: Any = parsed
        for key in prefix.split("."):
            node = node[key]
        out[name] = node[name]
    return out


def _example_live_llm() -> dict[str, Any]:
    text = (ROOT / "config.example.toml").read_text()
    llm = tomllib.loads(text)["llm"]
    llm["tasks"] = _commented_tables(text, "llm.tasks")
    llm["providers"].update(_commented_tables(text, "llm.providers"))
    alias_line = re.search(r"^\s*#\s*cloud_aliases\s*=\s*(.+)$", text, re.M)
    assert alias_line is not None
    llm["cloud_aliases"] = tomllib.loads("cloud_aliases = " + alias_line.group(1))["cloud_aliases"]
    return llm


def test_personal_routes_in_the_example_have_no_cloud_alias():
    cfg = LLMConfig.model_validate(_example_live_llm())
    for name in (
        ROUTE_TRIAGE,
        ROUTE_INSIGHT,
        ROUTE_WATCHED_CUT,
        ROUTE_FRAMES,
        ROUTE_VISION,
        ROUTE_ACCURATE_WRITE,
    ):
        route = cfg.tasks[name]
        assert route.personal is True
        assert route.fallback == []
        for alias in (route.alias, *route.fallback):
            assert not cfg.is_cloud(*cfg.split_alias(alias)), name


def test_heavy_routes_in_the_example_use_the_local_alias_and_the_branch_numbers():
    cfg = LLMConfig.model_validate(_example_live_llm())
    expected = {
        ROUTE_CUTS: (900.0, 80000),
        ROUTE_WATCHED_CUT: (900.0, 60000),
        ROUTE_FRAMES: (240.0, 16000),
        ROUTE_VISION: (240.0, 16000),
        ROUTE_ACCURATE_WRITE: (600.0, 60000),
    }
    for name, (timeout_s, cap) in expected.items():
        route = cfg.tasks[name]
        assert route.alias == "heavy"
        assert route.priority == "background"
        assert route.timeout_s == timeout_s
        assert route.max_prompt_tokens == cap
    assert cfg.tasks[ROUTE_CUTS].personal is False
    assert cfg.tasks[ROUTE_CUTS].max_prompt_tokens >= CutsConfig().max_input_tokens
    for name in (ROUTE_WATCHED_CUT, ROUTE_FRAMES, ROUTE_VISION, ROUTE_ACCURATE_WRITE):
        assert cfg.tasks[name].personal is True


async def test_triage_uses_the_triage_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_TRIAGE] = LLMRoute(
        alias="triage-alias",
        priority="background",
        timeout_s=120.0,
        max_prompt_tokens=20000,
        personal=True,
    )
    seen: list[LLMTask] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    res = await env.client.post(
        "/v1/assess",
        json={"videos": [{"video_id": VID, "title": "A plain tutorial"}], "wait_ms": 2000},
    )
    assert res.status_code == 200
    assert seen and seen[0].route == ROUTE_TRIAGE
    assert seen[0].model == "triage-alias"
    assert seen[0].feature == env.cfg.llm.triage.feature
    assert env.llm.calls[-1]["model"] == "triage-alias"


async def test_deep_check_uses_the_deep_check_route_and_sends_no_topic_list(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_DEEP_CHECK] = LLMRoute(
        alias="deep-alias",
        priority="background",
        timeout_s=300.0,
        max_prompt_tokens=26000,
        cloud_ok=True,
    )
    seen: list[tuple[LLMTask, list[dict[str, Any]]]] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        seen.append((task, messages))
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    res = await env.client.post(
        "/v1/assess",
        json={
            "videos": [{"video_id": VID, "title": "Does it work?", "duration_s": 900}],
            "wait_ms": 2000,
        },
    )
    assert res.status_code == 200
    await env.svc.assessor.drain()
    deep = [
        (task, messages)
        for task, messages in seen
        if "analyse a YouTube video from its transcript" in messages[0]["content"]
    ]
    assert deep
    task, messages = deep[-1]
    assert task.route == ROUTE_DEEP_CHECK
    assert task.model == "deep-alias"
    assert task.feature == env.cfg.llm.analysis.feature
    prompt = "\n".join(message["content"] for message in messages)
    assert "User topic list" not in prompt
    for topic in (
        *env.cfg.users[0].policy.hide_topics,
        *env.cfg.users[0].policy.mark_topics,
    ):
        assert topic not in prompt


async def test_translate_uses_the_translate_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_TRANSLATE] = LLMRoute(
        alias="translate-alias",
        priority="background",
        timeout_s=300.0,
        max_prompt_tokens=12000,
        cloud_ok=True,
    )
    seen: list[LLMTask] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    cues = [Cue(0.0, 2.0, ["hello world"], None)]
    out = await env.svc.jobs.pipeline.translate(cues, "tr")
    assert out[0].lines == ["T:hello world"]
    assert seen and seen[0].route == ROUTE_TRANSLATE
    assert seen[0].model == "translate-alias"
    assert seen[0].feature == env.cfg.llm.captions.feature


async def test_proofread_uses_the_proofread_route(env, monkeypatch):
    from tests.test_proofread import respond_with_cues

    env.cfg.llm.tasks[ROUTE_PROOFREAD] = LLMRoute(
        alias="proofread-alias",
        priority="background",
        timeout_s=300.0,
        max_prompt_tokens=12000,
        cloud_ok=True,
    )
    respond_with_cues(env.llm, ["Hello there."])
    seen: list[LLMTask] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    out = await env.svc.jobs.pipeline.proofreader.polish(
        VID, [Cue(0.0, 2.0, ["hello there"], None)], "English", {"title": "A title"}
    )
    assert [cue.lines for cue in out] == [["Hello there."]]
    assert seen and seen[0].route == ROUTE_PROOFREAD
    assert seen[0].model == "proofread-alias"
    assert seen[0].feature == env.cfg.llm.captions.feature


async def test_condense_uses_the_condense_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_CONDENSE] = LLMRoute(
        alias="condense-alias",
        priority="background",
        timeout_s=300.0,
        max_prompt_tokens=24000,
        cloud_ok=True,
    )
    env.cfg.summary.token_budget = 200
    env.cfg.summary.chunk_tokens = 100
    env.fetcher.text = "\n".join(f"[00:{i:02d}] line {i} " + "word " * 20 for i in range(40))
    seen: list[tuple[LLMTask, list[dict[str, Any]]]] = []
    original = env.svc.llm.chat_result

    async def spy(task, messages, **kwargs):
        seen.append((task, messages))
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_result", spy)
    res = await env.client.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 10000})
    assert res.json()["status"] == "ready"
    condense = [task for task, messages in seen if "condense one part" in messages[0]["content"]]
    assert condense
    for task in condense:
        assert task.route == ROUTE_CONDENSE
        assert task.model == "condense-alias"
        assert task.feature == env.cfg.llm.analysis.feature


async def test_summary_chat_result_honours_the_route_timeout(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_SUMMARY] = LLMRoute(
        alias="summary-alias",
        priority="background",
        timeout_s=300.0,
        max_prompt_tokens=30000,
        cloud_ok=True,
    )
    seen: list[float] = []
    original = env.svc.llm.complete

    async def spy(task, messages, **kwargs):
        seen.append(kwargs["deadline_at"])
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "complete", spy)
    loop = asyncio.get_running_loop()
    before = loop.time()
    res = await env.client.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 5000})
    after = loop.time()
    assert res.json()["status"] == "ready"
    assert seen and all(before + 300.0 <= deadline <= after + 300.0 for deadline in seen)


async def test_summary_uses_the_summary_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_SUMMARY] = LLMRoute(
        alias="summary-alias",
        priority="background",
        timeout_s=300.0,
        max_prompt_tokens=30000,
        cloud_ok=True,
    )
    seen: list[LLMTask] = []
    original = env.svc.llm.chat_result

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_result", spy)
    res = await env.client.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 5000})
    assert res.json()["status"] == "ready"
    assert seen and seen[-1].route == ROUTE_SUMMARY
    assert seen[-1].model == "summary-alias"
    assert seen[-1].feature == env.cfg.llm.summary.feature


async def test_insight_uses_the_insight_route(env, monkeypatch):
    env.cfg.llm.tasks[ROUTE_INSIGHT] = LLMRoute(
        alias="insight-alias",
        priority="background",
        timeout_s=300.0,
        max_prompt_tokens=26000,
        personal=True,
    )
    seen: list[tuple[LLMTask, list[dict[str, Any]]]] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        seen.append((task, messages))
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    res = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert res.json()["status"] == "ready"
    insight = [
        task
        for task, messages in seen
        if "analyse a YouTube video for a TV viewer" in messages[0]["content"]
    ]
    assert insight
    assert insight[-1].route == ROUTE_INSIGHT
    assert insight[-1].model == "insight-alias"
    assert insight[-1].feature == env.cfg.llm.analysis.feature


async def test_refused_prompt_is_one_attempt_for_triage_proofread_and_translate(env, monkeypatch):
    for name in (ROUTE_TRIAGE, ROUTE_PROOFREAD, ROUTE_TRANSLATE):
        env.cfg.llm.tasks[name] = LLMRoute(alias="fast", priority="background", max_prompt_tokens=1)
    attempts: list[LLMTask] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        attempts.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    before = len(env.llm.calls)

    res = await env.client.post(
        "/v1/assess",
        json={"videos": [{"video_id": VID, "title": "A plain tutorial"}], "wait_ms": 2000},
    )
    await env.svc.assessor.drain()
    assert res.json()["results"][0]["status"] == "pending"
    assert len(attempts) == 1
    assert attempts[0].route == ROUTE_TRIAGE
    assert len(env.llm.calls) == before

    attempts.clear()
    out = await env.svc.jobs.pipeline.proofreader.polish(
        VID, [Cue(0.0, 2.0, ["hello"], None)], "English", {"title": "A title"}
    )
    assert [cue.lines for cue in out] == [["hello"]]
    assert len(attempts) == 1
    assert attempts[0].route == ROUTE_PROOFREAD
    assert len(env.llm.calls) == before

    attempts.clear()
    cues = [Cue(0.0, 2.0, ["hello world"], None)]
    out = await env.svc.jobs.pipeline.translate(cues, "tr")
    assert [cue.lines for cue in out] == [["hello world"]]
    assert len(attempts) == 1
    assert attempts[0].route == ROUTE_TRANSLATE
    assert len(env.llm.calls) == before


async def test_no_route_table_changes_nothing(env, monkeypatch):
    cfg = env.cfg
    assert cfg.llm.tasks == {}

    intent_seen = []
    original_chat_json = env.svc.llm.chat_json

    async def intent_chat_json(task, messages, **kwargs):
        intent_seen.append(task)
        return {"clear": True, "why": "ok"}

    monkeypatch.setattr(env.svc.intent.llm, "chat_json", intent_chat_json)
    await env.svc.intent.judge("my friend and")
    expected_intent = LLMTask(model=cfg.intent.judge_tier, reasoning_effort="none", max_tokens=200)
    assert intent_seen[0].model_dump() == expected_intent.model_dump()
    monkeypatch.setattr(env.svc.intent.llm, "chat_json", original_chat_json)

    req = make_request()
    chosen = candidate_times(req).index(81.0) + 1
    llm = FakeLLM(answer(chosen, 0.9))
    await resolve(req, deps_for(llm, cfg))
    assert llm.calls[0]["task"].model_dump() == cfg.llm.playback_boundary.model_dump()

    content_seen: list[LLMTask] = []
    content_systems: list[str] = []
    original_result = env.svc.llm.chat_result

    async def content_spy(task, messages, **kwargs):
        content_seen.append(task)
        content_systems.append(messages[0]["content"])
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
    res = await env.client.get(f"/v1/videos/{VID}/summary", params={"wait_ms": 5000})
    assert res.json()["status"] == "ready"
    summary_tasks = [
        task
        for task, system in zip(content_seen, content_systems, strict=True)
        if task.feature == "summary"
    ]
    assert summary_tasks and summary_tasks[-1].model_dump() == cfg.llm.summary.model_dump()

    old_budget, old_chunks, old_text = (
        cfg.summary.token_budget,
        cfg.summary.chunk_tokens,
        env.fetcher.text,
    )
    cfg.summary.token_budget = 200
    cfg.summary.chunk_tokens = 100
    env.fetcher.text = "\n".join(f"[00:{i:02d}] line {i} " + "word " * 20 for i in range(40))
    long_vid = "klmnopqrstu"
    res = await env.client.get(
        f"/v1/videos/{long_vid}/summary",
        params={"prompt": "builtin/worth-it", "wait_ms": 10000},
    )
    assert res.json()["status"] == "ready"
    condense_tasks = [
        task
        for task, system in zip(content_seen, content_systems, strict=True)
        if "condense one part" in system
    ]
    assert condense_tasks
    for task in condense_tasks:
        assert task.model_dump() == cfg.llm.analysis.model_dump()
    cfg.summary.token_budget = old_budget
    cfg.summary.chunk_tokens = old_chunks
    env.fetcher.text = old_text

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

    json_seen: list[tuple[LLMTask, list[dict[str, Any]]]] = []
    original_json = env.svc.llm.chat_json

    async def json_spy(task, messages, **kwargs):
        json_seen.append((task, messages))
        return await original_json(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", json_spy)
    res = await env.client.post(
        "/v1/assess",
        json={
            "videos": [{"video_id": VID, "title": "Does it work?", "duration_s": 900}],
            "wait_ms": 2000,
        },
    )
    assert res.status_code == 200
    await env.svc.assessor.drain()
    triage_tasks = [
        task for task, messages in json_seen if "triage YouTube videos" in messages[0]["content"]
    ]
    assert triage_tasks and triage_tasks[-1].model_dump() == cfg.llm.triage.model_dump()
    deep_tasks = [
        task
        for task, messages in json_seen
        if "analyse a YouTube video from its transcript" in messages[0]["content"]
    ]
    assert deep_tasks and deep_tasks[-1].model_dump() == cfg.llm.analysis.model_dump()

    res = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert res.json()["status"] == "ready"
    insight_tasks = [
        task
        for task, messages in json_seen
        if "analyse a YouTube video for a TV viewer" in messages[0]["content"]
    ]
    assert insight_tasks and insight_tasks[-1].model_dump() == cfg.llm.analysis.model_dump()

    out = await env.svc.jobs.pipeline.proofreader.polish(
        VID, [Cue(0.0, 2.0, ["hello"], None)], "English", {"title": "A title"}
    )
    assert [cue.lines for cue in out] == [["hello"]]
    proofread_tasks = [
        task for task, messages in json_seen if "proofread subtitle cues" in messages[0]["content"]
    ]
    assert proofread_tasks and proofread_tasks[-1].model_dump() == cfg.llm.captions.model_dump()

    cues = [Cue(0.0, 2.0, ["hello world"], None)]
    out = await env.svc.jobs.pipeline.translate(cues, "tr")
    assert out[0].lines == ["T:hello world"]
    translate_tasks = [
        task for task, messages in json_seen if "Translate each subtitle" in messages[0]["content"]
    ]
    assert translate_tasks and translate_tasks[-1].model_dump() == cfg.llm.captions.model_dump()

    # Slice 8 sites with no table: the fixed tasks stay unchanged, unrouted.
    base = LLMTask(model="worker", feature="cuts")
    assert routed_cuts_task(cfg, base, ROUTE_CUTS) is base
    assert routed_cuts_task(cfg, base, ROUTE_WATCHED_CUT) is base
    for name in (ROUTE_FRAMES, ROUTE_VISION, ROUTE_ACCURATE_WRITE):
        assert cfg.llm.route_task(name, base) is base


def _cut_segments() -> list[tuple[float, float, str]]:
    segs = []
    at = 0.0
    for i in range(12):
        segs.append((at, at + 2.5, f"Fragment {i} first part"))
        segs.append((at + 2.5, at + 5.0, f"Fragment {i} second part."))
        at += 5.0
    return segs


async def _build_cut(env, *, preset="cut-demo", model=None):
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.transcript_wait_s = 60.0
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.cfg.captions.job_poll_s = 0.02
    env.fetcher.segments = _cut_segments()
    env.fetcher.meta_extra = {"duration_s": 60}
    env.llm.cut_answer = {
        "parts": [{"from": 1, "to": 2, "label": "The demo"}],
        "summary": "The demo.",
        "kept_s": 10,
    }
    payload = {"preset": preset}
    if model is not None:
        payload["model"] = model
    res = await env.client.post(f"/v1/videos/{VID}/cuts", json=payload)
    assert res.status_code == 200, res.text
    request_id = res.json()["request_id"]
    deadline = time.monotonic() + 15.0
    doc: dict[str, Any] = {}
    while time.monotonic() < deadline:
        doc = (await env.client.get(f"/v1/cuts/{request_id}", params={"wait_ms": 500})).json()
        if doc.get("state") in ("ready", "failed"):
            return doc
        await asyncio.sleep(0.02)
    return doc


async def test_cut_model_call_uses_the_cuts_route(env, monkeypatch):
    env.cfg.llm.cuts = LLMTask(model="cutmodel", feature="cuts")
    env.cfg.llm.tasks[ROUTE_CUTS] = LLMRoute(
        alias="cuts-alias",
        fallback=["backup"],
        priority="background",
        timeout_s=900.0,
        max_prompt_tokens=80000,
    )
    seen: list[LLMTask] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    doc = await _build_cut(env)
    assert doc["state"] == "ready"
    assert seen and seen[0].route == ROUTE_CUTS
    assert seen[0].model == "cuts-alias" and seen[0].fallback == ["backup"]
    assert seen[0].feature == "cuts"
    assert env.llm.calls[-1]["model"] == "cuts-alias"
    # The cut document and cache key still say the configured [llm.cuts] model.
    assert doc["cut"]["model"] == "cutmodel"


async def test_viewer_model_choice_wins_over_the_cuts_route(env, monkeypatch):
    env.cfg.llm.cuts = LLMTask(model="cutmodel", fallback=["backup"], feature="cuts")
    env.cfg.cuts.choosable_models = ["cloudmodel"]
    env.cfg.llm.tasks[ROUTE_CUTS] = LLMRoute(alias="cuts-alias", fallback=["backup"])
    seen: list[LLMTask] = []
    original = env.svc.llm.chat_json

    async def spy(task, messages, **kwargs):
        seen.append(task)
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.llm, "chat_json", spy)
    doc = await _build_cut(env, model="cloudmodel")
    assert doc["state"] == "ready"
    assert seen[0].route is None
    assert seen[0].model == "cloudmodel" and seen[0].fallback == []
    assert {c["model"] for c in env.llm.calls} == {"cloudmodel"}
    assert doc["cut"]["model"] == "cloudmodel"


def test_cuts_model_stays_the_configured_model_with_a_cuts_route(cfg):
    cfg.llm.cuts = LLMTask(model="cutmodel", fallback=["backup"])
    cfg.llm.tasks[ROUTE_CUTS] = LLMRoute(alias="heavy", fallback=["fast"])
    assert cuts_model(cfg) == "cutmodel"
    assert cuts_task(cfg).model == "cutmodel"
    assert cuts_task(cfg).route is None


def test_routed_cuts_task_routes_the_default_and_keeps_a_choice_unrouted(cfg):
    cfg.llm.cuts = LLMTask(model="cutmodel", fallback=["backup"])
    cfg.llm.tasks[ROUTE_CUTS] = LLMRoute(alias="heavy", fallback=["fast"])
    cfg.llm.tasks[ROUTE_WATCHED_CUT] = LLMRoute(alias="watched-heavy", personal=True)
    token = CUT_MODEL.set("cutmodel")
    try:
        task = cuts_task(cfg)
        routed = routed_cuts_task(cfg, task, ROUTE_CUTS)
        assert routed.route == ROUTE_CUTS
        assert routed.model == "heavy" and routed.fallback == ["fast"]
        watched = routed_cuts_task(cfg, task, ROUTE_WATCHED_CUT)
        assert watched.route == ROUTE_WATCHED_CUT
        assert watched.model == "watched-heavy"
    finally:
        CUT_MODEL.reset(token)
    token = CUT_MODEL.set("cloudmodel")
    try:
        task = cuts_task(cfg)
        assert task.model == "cloudmodel" and task.fallback == []
        assert routed_cuts_task(cfg, task, ROUTE_CUTS).route is None
        assert routed_cuts_task(cfg, task, ROUTE_WATCHED_CUT).route is None
    finally:
        CUT_MODEL.reset(token)


async def test_frame_description_uses_the_frames_route(cfg):
    cfg.llm.cuts_vision = LLMTask(model="visionmodel", feature="cuts_vision")
    cfg.llm.tasks[ROUTE_FRAMES] = LLMRoute(
        alias="frames-alias",
        fallback=["vision-small"],
        priority="background",
        timeout_s=240.0,
        max_prompt_tokens=16000,
        personal=True,
    )
    seen: list[LLMTask] = []

    class FakeVisionLLM:
        async def chat_result(self, task, messages, **kwargs):
            seen.append(task)
            return SimpleNamespace(text='{"visual_summary": "x"}')

    from utubot.watch.describe import _ask

    await _ask(
        FakeVisionLLM(),
        cfg,
        [{"role": "system", "content": "You describe one moment of a video"}],
        timeout_s=20.0,
    )
    assert seen and seen[0].route == ROUTE_FRAMES
    assert seen[0].model == "frames-alias" and seen[0].fallback == ["vision-small"]
    assert seen[0].feature == "cuts_vision"


def test_picture_routes_in_the_example_are_personal_on_the_default_provider():
    cfg = LLMConfig.model_validate(_example_live_llm())
    for name in (ROUTE_FRAMES, ROUTE_VISION):
        route = cfg.tasks[name]
        assert route.personal is True
        provider, _model = cfg.split_alias(route.alias)
        assert provider == cfg.default_provider
