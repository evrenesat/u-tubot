from __future__ import annotations

import asyncio

import httpx
import pytest
from pydantic import ValidationError

from tests.mock_openai import MockOpenAI
from utubot.config import Config, LLMConfig, LLMRoute, LLMTask, ProviderConfig
from utubot.db import Database
from utubot.llm import BACKGROUND, INTERACTIVE, LLMBusyError, LLMClient, LLMError
from utubot.llm_routes import RouteUsage

MSGS = [{"role": "user", "content": "hello"}]


def _cloud_cfg(cfg: Config) -> Config:
    cfg.llm.providers["gateway"] = ProviderConfig(base_url="http://mock/v1")
    cfg.llm.cloud_aliases = ["gateway:utubot"]
    return cfg


def _route(cfg: Config, name: str, **kw) -> None:
    cfg.llm.tasks[name] = LLMRoute(**kw)


@pytest.fixture
def db() -> Database:
    return Database(":memory:")


@pytest.fixture
def client(cfg: Config, mock_llm: MockOpenAI):
    cfg.llm.retry_base_s = 0.01
    cfg.llm.retry_max_s = 0.05
    cfg.llm.retry_max_attempts = 1
    return LLMClient(cfg, transport=httpx.ASGITransport(app=mock_llm.app))


def test_route_resolves_its_alias_and_fallback(cfg: Config):
    _route(cfg, "question", alias="heavy", fallback=["backup"], priority="interactive")
    base = LLMTask(model="worker", max_tokens=600)
    task = cfg.llm.route_task("question", base)
    assert task.model == "heavy"
    assert task.fallback == ["backup"]
    assert task.route == "question"
    assert task.max_tokens == 600


def test_unrouted_task_is_untouched(cfg: Config):
    base = LLMTask(model="worker", max_tokens=600)
    assert cfg.llm.route_task("question", base) is base


def test_route_priority_maps_to_queue_class(client, cfg: Config):
    _route(cfg, "question", alias="heavy", priority="interactive")
    _route(cfg, "cuts", alias="heavy", priority="background")
    interactive = client.route_priority(
        cfg.llm.route_task("question", LLMTask(model="x")), BACKGROUND
    )
    background = client.route_priority(cfg.llm.route_task("cuts", LLMTask(model="x")), INTERACTIVE)
    assert interactive == INTERACTIVE
    assert background == BACKGROUND


def test_route_timeout_is_the_default_deadline(client, cfg: Config):
    _route(cfg, "question", alias="heavy", timeout_s=17.0)
    task = cfg.llm.route_task("question", LLMTask(model="x"))
    assert client._route_deadline(task, None) == 17.0
    assert client._route_deadline(task, 5.0) == 5.0


def test_cloud_alias_refused_for_personal_route(cfg: Config):
    _cloud_cfg(cfg)
    with pytest.raises(ValidationError, match="may not use cloud alias"):
        LLMConfig(
            providers=cfg.llm.providers,
            cloud_aliases=["gateway:utubot"],
            tasks={"insight": LLMRoute(alias="gateway:utubot", cloud_ok=True, personal=True)},
        )


def test_cloud_fallback_refused_without_cloud_ok(cfg: Config):
    _cloud_cfg(cfg)
    with pytest.raises(ValidationError, match="may not use cloud alias"):
        LLMConfig(
            providers=cfg.llm.providers,
            cloud_aliases=["gateway:utubot"],
            tasks={"triage": LLMRoute(alias="heavy", fallback=["gateway:utubot"])},
        )


def test_cloud_alias_allowed_for_public_cloud_ok_route(cfg: Config):
    _cloud_cfg(cfg)
    llm = LLMConfig(
        providers=cfg.llm.providers,
        cloud_aliases=["gateway:utubot"],
        tasks={"proofread": LLMRoute(alias="heavy", fallback=["gateway:utubot"], cloud_ok=True)},
    )
    assert llm.tasks["proofread"].fallback == ["gateway:utubot"]


def test_unknown_provider_in_route_refused(cfg: Config):
    with pytest.raises(ValidationError, match="unknown provider"):
        LLMConfig(tasks={"triage": LLMRoute(alias="nope:model")})


async def test_personal_route_drops_cloud_fallback_at_runtime(client, cfg, mock_llm):
    """The load check cannot see a per-request model name; the chain filter must still drop the cloud alias."""
    _cloud_cfg(cfg)
    _route(cfg, "insight", alias="heavy", fallback=["gateway:utubot"], personal=True)
    mock_llm.busy_models = {"heavy"}
    task = cfg.llm.route_task("insight", LLMTask(model="heavy"))
    chain = client.chain(task, None)
    assert ("gateway", "utubot") not in chain
    with pytest.raises(LLMBusyError):
        await client.chat(task, MSGS, priority=INTERACTIVE)
    assert all(c["model"] != "utubot" for c in mock_llm.calls)


async def test_cloud_ok_route_keeps_cloud_fallback(client, cfg, mock_llm):
    _cloud_cfg(cfg)
    _route(cfg, "proofread", alias="heavy", fallback=["gateway:utubot"], cloud_ok=True)
    mock_llm.busy_models = {"heavy"}
    task = cfg.llm.route_task("proofread", LLMTask(model="heavy"))
    assert ("gateway", "utubot") in client.chain(task, None)


async def test_fallback_is_recorded_per_route(client, cfg, mock_llm, db: Database):
    """One row per alias attempt: the busy `heavy` attempt is an error, the `utubot` answer is the fallback."""
    _cloud_cfg(cfg)
    _route(cfg, "proofread", alias="heavy", fallback=["gateway:utubot"], cloud_ok=True)
    mock_llm.busy_models = {"heavy"}
    client.routes = RouteUsage(db)
    task = cfg.llm.route_task("proofread", LLMTask(model="heavy"))
    await client.chat(task, MSGS, priority=BACKGROUND)
    table = client.routes.table(["proofread"])["routes"][0]
    assert table["calls"] == 2
    assert table["errors"] == 1
    assert table["fallbacks"] == 1
    assert table["aliases"] == {"gateway:utubot": 1}


async def test_route_row_records_tokens_and_latency(client, cfg, mock_llm, db: Database):
    _route(cfg, "question", alias="heavy", priority="interactive")
    client.routes = RouteUsage(db)
    task = cfg.llm.route_task("question", LLMTask(model="heavy"))
    await client.chat(task, MSGS, priority=INTERACTIVE)
    table = client.routes.table(["question"])["routes"][0]
    assert table["calls"] == 1
    assert table["errors"] == 0
    assert table["p50_ms"] is not None
    assert table["aliases"] == {"heavy": 1}


async def test_failed_call_counts_as_error(client, cfg, mock_llm, db: Database):
    _route(cfg, "question", alias="heavy")
    client.routes = RouteUsage(db)
    mock_llm.fail_status = 400
    task = cfg.llm.route_task("question", LLMTask(model="heavy"))
    with pytest.raises(LLMError):
        await client.chat(task, MSGS)
    table = client.routes.table(["question"])["routes"][0]
    assert table["errors"] == 1
    assert table["calls"] == 1


def test_table_lists_routes_without_calls_as_zero(db: Database):
    usage = RouteUsage(db)
    table = usage.table(["idle"])
    assert table["window_hours"] == 24
    assert table["routes"][0]["calls"] == 0
    assert table["routes"][0]["p50_ms"] is None


def test_table_ignores_calls_older_than_a_day(db: Database):
    usage = RouteUsage(db)
    usage.record(
        "question",
        "heavy",
        fallback_used=False,
        ok=True,
        priority="interactive",
        prompt_tokens=1,
        completion_tokens=1,
        ttft_ms=5,
        total_ms=10,
        queue_ms=0,
    )
    later = 2 * 86400 + __import__("time").time()
    assert usage.table(["question"], now=later)["routes"][0]["calls"] == 0


async def test_interactive_does_not_queue_behind_background_on_its_alias(
    client, cfg, mock_llm, db: Database
):
    """With `max_concurrent` 2 and one slot reserved for interactive, background work holds one slot and queues the
    rest. An interactive call on the same alias takes the reserved slot while that background call is still held:
    it is answered before the gate opens, so it never waits behind background work."""
    cfg.llm.providers["default"].max_concurrent = 2
    cfg.llm.providers["default"].reserved_interactive = 1
    cfg.llm.providers["default"].reserved_prime = 0
    _route(cfg, "cuts", alias="heavy", priority="background")
    _route(cfg, "question", alias="heavy", priority="interactive")
    client.routes = RouteUsage(db)
    gate = asyncio.Event()
    first_bg_held = asyncio.Event()

    async def hold(body):
        if body["max_tokens"] == 777 + 2048:
            first_bg_held.set()
            await gate.wait()

    mock_llm.hold = hold
    bg_task = cfg.llm.route_task("cuts", LLMTask(model="heavy", max_tokens=777))
    fg_task = cfg.llm.route_task("question", LLMTask(model="heavy"))
    bg = [asyncio.create_task(client.chat(bg_task, MSGS)) for _ in range(2)]
    await asyncio.wait_for(first_bg_held.wait(), 5)
    fg_answer = await asyncio.wait_for(client.chat(fg_task, MSGS), 5)
    assert fg_answer
    assert not gate.is_set()
    gate.set()
    await asyncio.gather(*bg)
    assert len(db.all("SELECT id FROM llm_route_calls WHERE route='cuts'")) == 2
    assert db.one("SELECT alias FROM llm_route_calls WHERE route='question'")["alias"] == "heavy"


def test_interactive_and_background_on_one_alias_use_separate_pools(client, cfg):
    _route(cfg, "cuts", alias="heavy", priority="background")
    _route(cfg, "question", alias="heavy", priority="interactive")
    bg = cfg.llm.route_task("cuts", LLMTask(model="heavy"))
    fg = cfg.llm.route_task("question", LLMTask(model="heavy"))
    assert client.pool_for(bg, "default", "heavy") == client.pool_for(fg, "default", "heavy")
    assert client.pool_for(LLMTask(model="heavy"), "default", "heavy") is None


def test_interactive_and_background_routes_use_separate_pools(client, cfg):
    _route(cfg, "cuts", alias="heavy", priority="background")
    _route(cfg, "question", alias="utubot", priority="interactive")
    bg = cfg.llm.route_task("cuts", LLMTask(model="heavy"))
    fg = cfg.llm.route_task("question", LLMTask(model="utubot"))
    assert client.pool_for(bg, "default", "heavy") != client.pool_for(fg, "default", "utubot")


async def test_prompt_over_max_prompt_tokens_is_refused_before_send(client, cfg, mock_llm):
    _route(cfg, "condense", alias="heavy", max_prompt_tokens=10)
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    with pytest.raises(LLMError, match="max_prompt_tokens"):
        await client.chat(task, [{"role": "user", "content": "x" * 100}])
    assert mock_llm.calls == []


async def test_prompt_within_max_prompt_tokens_is_sent(client, cfg, mock_llm):
    _route(cfg, "condense", alias="heavy", max_prompt_tokens=10)
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    await client.chat(task, [{"role": "user", "content": "x" * 20}])
    assert len(mock_llm.calls) == 1


async def test_unlimited_route_sends_large_prompt(client, cfg, mock_llm):
    _route(cfg, "condense", alias="heavy")
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    await client.chat(task, [{"role": "user", "content": "x" * 100000}])
    assert len(mock_llm.calls) == 1


async def test_route_table_admin_endpoint_lists_routes(env):
    env.cfg.llm.tasks["question"] = LLMRoute(alias="heavy", priority="interactive", timeout_s=30.0)
    res = await env.client.get("/v1/admin/llm-routes")
    assert res.status_code == 200
    row = next(r for r in res.json()["routes"] if r["route"] == "question")
    assert row["alias"] == "heavy"
    assert row["priority"] == "interactive"
    assert row["calls"] == 0
    assert "api_key" not in res.text and "Bearer" not in res.text
