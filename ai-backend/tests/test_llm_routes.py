"""Route config (`[llm.tasks.<name>]`, `[llm].cloud_aliases`): slice 1 of UTB-1099.

Slice 2 (the client obeys the route) appends below. Later slices append their tests here.
"""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest
from pydantic import ValidationError

from tests.conftest import OTHER_TOKEN, anon_client
from utubot.config import Config, LLMConfig, LLMRoute, LLMTask, ProviderConfig
from utubot.db import Database
from utubot.feature import SWEEP_INTERVAL_S
from utubot.llm import BACKGROUND, INTERACTIVE, PROMPT_CHARS_PER_TOKEN, LLMClient, LLMError
from utubot.llm_routes import (
    ROUTE_FRAMES,
    ROUTE_KEEP_DAYS,
    ROUTE_VISION,
    RouteUsage,
)


def test_route_resolves_its_alias_and_fallback(cfg):
    cfg.llm.tasks["heavy"] = LLMRoute(
        alias="local:big-model", fallback=["local:small-model"], priority="background"
    )
    base = LLMTask(model="worker", max_tokens=900, feature="summary")
    task = cfg.llm.route_task("heavy", base)
    assert task.model == "local:big-model"
    assert task.fallback == ["local:small-model"]
    assert task.route == "heavy"
    assert task.max_tokens == 900
    assert task.feature == "summary"


def test_unrouted_task_is_untouched(cfg):
    base = LLMTask(model="worker")
    assert cfg.llm.route_task("x", base) is base


def test_cloud_alias_refused_for_personal_route():
    with pytest.raises(ValidationError, match="llm.tasks.private"):
        LLMConfig(
            providers={"local": {}, "cloud": {}},
            cloud_aliases=["cloud:big-cloud-model"],
            tasks={
                "private": LLMRoute(alias="cloud:big-cloud-model", personal=True, cloud_ok=True)
            },
        )


def test_cloud_fallback_refused_without_cloud_ok():
    with pytest.raises(ValidationError, match="llm.tasks.local-only"):
        LLMConfig(
            providers={"local": {}, "cloud": {}},
            cloud_aliases=["cloud:big-cloud-model"],
            tasks={
                "local-only": LLMRoute(alias="local:big-model", fallback=["cloud:big-cloud-model"])
            },
        )


def test_cloud_alias_allowed_for_public_cloud_ok_route():
    cfg = LLMConfig(
        providers={"local": {}, "cloud": {}},
        cloud_aliases=["cloud:big-cloud-model"],
        tasks={"fast": LLMRoute(alias="cloud:big-cloud-model", cloud_ok=True)},
    )
    assert cfg.is_cloud("cloud", "big-cloud-model")


def test_tagged_model_alias_is_a_model_not_a_provider():
    # A tagged model (llama3.1:8b) is a model on the default provider, not a provider:model pair:
    # the config loads and split_alias mirrors LLMClient.resolve, so an unconfigured prefix stays
    # part of the model name instead of being refused as an unknown provider.
    cfg = LLMConfig(
        providers={"local": {}, "default": {}},
        default_provider="local",
        tasks={"heavy-local": LLMRoute(alias="llama3.1:8b")},
    )
    assert cfg.split_alias("llama3.1:8b") == ("local", "llama3.1:8b")


def test_tagged_model_in_cloud_aliases_loads():
    cfg = LLMConfig(
        providers={"local": {}, "default": {}},
        default_provider="default",
        cloud_aliases=["kimi-k2:cloud"],
    )
    assert cfg.is_cloud("default", "kimi-k2:cloud")


def test_personal_route_does_not_inherit_the_base_provider(cfg):
    # The route's alias is the whole specification: route_task clears the base task's provider so
    # the pair the privacy rule checked at load is the pair that runs. A bare alias runs on the
    # default provider, which the load rule refuses unless it is on the owner's own network.
    cfg.llm.providers["cloud"] = ProviderConfig()
    cfg.llm.cloud_aliases = ["cloud:big"]
    cfg.llm.tasks["private"] = LLMRoute(alias="big", personal=True)
    task = cfg.llm.route_task("private", LLMTask(model="worker", provider="cloud"))
    assert task.provider is None
    client = LLMClient(cfg)
    assert client.chain(task, None) == [("default", "big")]


def test_bare_alias_on_a_cloud_default_provider_is_refused():
    # The hole review r1 measured: one cloud endpoint as `default_provider`, `cloud_aliases` left
    # empty, and a bare route alias — the pair that runs is (cloud, alias), which the
    # owner-declared list cannot see. The provider's own address refuses it at load.
    with pytest.raises(ValidationError, match="llm.tasks.heavy"):
        LLMConfig(
            providers={"local": {}, "cloud": ProviderConfig(base_url="https://llm.example.org/v1")},
            default_provider="cloud",
            summary=LLMTask(model="worker", provider="local"),
            tasks={"heavy": LLMRoute(alias="llama3.1:8b")},
        )


def test_cloud_provider_allowed_when_the_route_says_cloud_ok(cfg):
    cfg.llm.providers["cloud"] = ProviderConfig(base_url="https://llm.example.org/v1")
    cfg.llm.default_provider = "cloud"
    cfg.llm.tasks["fast"] = LLMRoute(alias="fast-model", cloud_ok=True)
    task = cfg.llm.route_task("fast", LLMTask(model="worker"))
    assert LLMClient(cfg).chain(task, None) == [("cloud", "fast-model")]


def test_personal_route_stays_local_even_with_cloud_ok():
    with pytest.raises(ValidationError, match="personal route stays local"):
        LLMConfig(
            providers={"cloud": ProviderConfig(base_url="https://llm.example.org/v1")},
            default_provider="cloud",
            tasks={"private": LLMRoute(alias="big", personal=True, cloud_ok=True)},
        )


def test_route_on_a_private_or_localhost_provider_is_allowed():
    urls = (
        "http://192.168.1.50:11434/v1",
        "http://ollama.local:11434/v1",
        "http://localhost:11434/v1",
    )
    for base_url in urls:
        cfg = LLMConfig(
            providers={"local": ProviderConfig(base_url=base_url)},
            default_provider="local",
            tasks={"heavy": LLMRoute(alias="llama3.1:8b", fallback=["fast"])},
        )
        assert cfg.provider_is_local("local")
        assert cfg.route_task("heavy", LLMTask(model="worker")).model == "llama3.1:8b"


def test_route_fallback_on_a_cloud_provider_is_refused():
    with pytest.raises(ValidationError, match="llm.tasks.heavy"):
        LLMConfig(
            providers={"local": {}, "cloud": ProviderConfig(base_url="https://llm.example.org/v1")},
            tasks={"heavy": LLMRoute(alias="local:big", fallback=["cloud:big"])},
        )


def test_empty_route_alias_is_refused():
    with pytest.raises(ValidationError):
        LLMRoute(alias="")


def test_route_priority_is_the_queue_name_and_nothing_else():
    # `priority` is not a fourth name for the two queue classes: they are `llm.INTERACTIVE`/
    # `llm.BACKGROUND`, printed by `captions.events.PRIORITY_NAMES`.
    from utubot import llm as llm_module
    from utubot.captions.events import PRIORITY_NAMES

    assert PRIORITY_NAMES[llm_module.INTERACTIVE] == "interactive"
    assert PRIORITY_NAMES[llm_module.BACKGROUND] == "background"
    assert LLMRoute(alias="x", priority="interactive").priority == "interactive"
    with pytest.raises(ValidationError):
        LLMRoute(alias="x", priority="prime")


def test_route_deadline_and_prompt_cap_must_be_positive():
    assert LLMRoute(alias="x", timeout_s=30.0, max_prompt_tokens=1).timeout_s == 30.0
    with pytest.raises(ValidationError):
        LLMRoute(alias="x", timeout_s=0)
    with pytest.raises(ValidationError):
        LLMRoute(alias="x", max_prompt_tokens=0)


def test_routed_task_resolves_end_to_end(cfg):
    cfg.llm.providers["local"] = ProviderConfig()
    cfg.llm.tasks["heavy"] = LLMRoute(alias="local:big-model", fallback=["local:small-model"])
    task = cfg.llm.route_task("heavy", LLMTask(model="worker", feature="summary"))
    client = LLMClient(cfg)
    assert client.chain(task, None) == [("local", "big-model"), ("local", "small-model")]


def test_tagged_bare_alias_resolves_on_default_provider(cfg):
    cfg.llm.tasks["local-tag"] = LLMRoute(alias="llama3.1:8b")
    task = cfg.llm.route_task("local-tag", LLMTask(model="worker"))
    client = LLMClient(cfg)
    assert client.chain(task, None) == [("default", "llama3.1:8b")]


def test_route_timeout_defaults_to_none():
    assert LLMRoute(alias="x").timeout_s is None


def test_explicit_model_and_feature_override_beat_the_route_alias(cfg, monkeypatch):
    cfg.llm.tasks["summary"] = LLMRoute(alias="local:routed-model")
    task = cfg.llm.route_task("summary", LLMTask(model="worker", feature="summary"))
    client = LLMClient(cfg)
    assert client.effective_model(task, "mine", None) == "mine"
    monkeypatch.setattr(client.features, "override_for", lambda feature: "admin-alias")
    assert client.effective_model(task, None, "summary") == "admin-alias"
    assert client.effective_model(task, None, None) == "local:routed-model"


def test_config_example_loads(example_config):
    assert example_config.llm.cloud_aliases == []
    assert example_config.llm.tasks == {}


# --- slice 2: the client obeys the route (privacy, priority, deadline, prompt cap) ---

MSGS = [{"role": "user", "content": "hello"}]


def _client(cfg: Config, mock_llm) -> LLMClient:
    cfg.llm.retry_base_s = 0.01
    cfg.llm.retry_max_s = 0.05
    cfg.llm.retry_max_attempts = 1
    return LLMClient(cfg, transport=httpx.ASGITransport(app=mock_llm.app))


def _route(cfg: Config, name: str, **kw) -> None:
    cfg.llm.tasks[name] = LLMRoute(**kw)


def test_interactive_route_promotes_and_background_route_never_demotes(cfg):
    # An interactive route promotes a background caller; a background route keeps an interactive
    # caller's priority (the cut engine passes INTERACTIVE when the viewer is waiting), never demotes.
    _route(cfg, "question", alias="heavy", priority="interactive")
    _route(cfg, "cuts", alias="heavy", priority="background")
    client = LLMClient(cfg)
    question = cfg.llm.route_task("question", LLMTask(model="heavy"))
    cuts = cfg.llm.route_task("cuts", LLMTask(model="heavy"))
    assert client.route_priority(question, BACKGROUND) == INTERACTIVE
    assert client.route_priority(cuts, INTERACTIVE) == INTERACTIVE
    assert client.route_priority(cuts, BACKGROUND) == BACKGROUND
    # an unknown route keeps the caller's priority unchanged
    unknown = LLMTask(model="worker", route="nope")
    assert client.route_priority(unknown, INTERACTIVE) == INTERACTIVE


def test_route_timeout_is_the_default_deadline(cfg):
    _route(cfg, "question", alias="heavy", timeout_s=17.0)
    task = cfg.llm.route_task("question", LLMTask(model="x"))
    client = LLMClient(cfg)
    assert client._route_deadline(task, None) == 17.0
    assert client._route_deadline(task, 5.0) == 5.0


def test_caller_deadline_beats_route_timeout(cfg):
    _route(cfg, "question", alias="heavy", timeout_s=17.0)
    task = cfg.llm.route_task("question", LLMTask(model="x"))
    client = LLMClient(cfg)
    assert client._route_deadline(task, 3.0) == 3.0


def test_route_without_timeout_keeps_the_priority_default(cfg):
    _route(cfg, "question", alias="heavy")
    task = cfg.llm.route_task("question", LLMTask(model="x"))
    client = LLMClient(cfg)
    assert client._route_deadline(task, None) is None
    # and end to end: with no route timeout the priority default applies
    assert client.deadline_for(INTERACTIVE, client._route_deadline(task, None)) == (
        cfg.llm.deadline_interactive_s
    )


def test_personal_route_drops_cloud_target_named_per_request(cfg):
    # The load check cannot see a per-request model name; the chain filter must still drop it.
    cfg.llm.providers["cloud"] = ProviderConfig()
    cfg.llm.cloud_aliases = ["cloud:big"]
    _route(cfg, "insight", alias="local:heavy", personal=True)
    task = cfg.llm.route_task("insight", LLMTask(model="worker"))
    client = LLMClient(cfg)
    assert ("cloud", "big") not in client.chain(task, "cloud:big")


def test_cloud_ok_route_keeps_cloud_fallback(cfg):
    cfg.llm.providers["cloud"] = ProviderConfig()
    cfg.llm.cloud_aliases = ["cloud:big"]
    _route(cfg, "proofread", alias="local:heavy", fallback=["cloud:big"], cloud_ok=True)
    task = cfg.llm.route_task("proofread", LLMTask(model="worker"))
    client = LLMClient(cfg)
    assert ("cloud", "big") in client.chain(task, None)


def test_chain_left_empty_raises_before_send(cfg, mock_llm):
    # A personal route whose only target is a cloud alias named per request: the chain empties and
    # the call is refused before any send, naming the route.
    cfg.llm.providers["cloud"] = ProviderConfig()
    cfg.llm.cloud_aliases = ["cloud:big"]
    _route(cfg, "insight", alias="local:heavy", personal=True)
    task = cfg.llm.route_task("insight", LLMTask(model="worker"))
    client = _client(cfg, mock_llm)

    async def run() -> None:
        with pytest.raises(LLMError, match="no alias this route may use: insight"):
            await client.complete(task, MSGS, model="cloud:big")

    asyncio.run(run())
    assert mock_llm.calls == []


async def test_chat_result_uses_the_route_timeout(cfg, mock_llm):
    _route(cfg, "summary", alias="heavy", timeout_s=300.0)
    task = cfg.llm.route_task("summary", LLMTask(model="heavy"))
    client = _client(cfg, mock_llm)
    seen = []
    real = client.complete

    async def spy(*args, **kw):
        seen.append(kw["deadline_at"])
        return await real(*args, **kw)

    client.complete = spy
    loop = asyncio.get_running_loop()
    before = loop.time()
    await client.chat_result(task, MSGS)
    after = loop.time()
    assert len(seen) == 1 and before + 300.0 <= seen[0] <= after + 300.0

    seen.clear()
    before = loop.time()
    await client.chat_result(task, MSGS, deadline_s=5.0)
    after = loop.time()
    assert len(seen) == 1 and before + 5.0 <= seen[0] <= after + 5.0


async def test_prompt_over_max_prompt_tokens_is_refused_before_send(cfg, mock_llm):
    _route(cfg, "condense", alias="heavy", max_prompt_tokens=10)
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    client = _client(cfg, mock_llm)
    with pytest.raises(LLMError, match="max_prompt_tokens"):
        await client.complete(task, [{"role": "user", "content": "x" * 100}])
    assert mock_llm.calls == []


async def test_prompt_within_limit_is_sent(cfg, mock_llm):
    _route(cfg, "condense", alias="heavy", max_prompt_tokens=10)
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    client = _client(cfg, mock_llm)
    # 40 chars / PROMPT_CHARS_PER_TOKEN = 10 tokens: at the limit, not over it.
    await client.complete(task, [{"role": "user", "content": "x" * (10 * PROMPT_CHARS_PER_TOKEN)}])
    assert len(mock_llm.calls) == 1


async def test_route_without_limit_sends_a_large_prompt(cfg, mock_llm):
    _route(cfg, "condense", alias="heavy")
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    client = _client(cfg, mock_llm)
    await client.complete(task, [{"role": "user", "content": "x" * 100000}])
    assert len(mock_llm.calls) == 1


async def test_image_parts_do_not_count(cfg, mock_llm):
    # A picture part is not text: the cap counts the text of `{"type": "text"}` parts only.
    _route(cfg, "describe", alias="heavy", max_prompt_tokens=10)
    task = cfg.llm.route_task("describe", LLMTask(model="heavy"))
    client = _client(cfg, mock_llm)
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "x" * (10 * PROMPT_CHARS_PER_TOKEN)},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
            ],
        }
    ]
    await client.complete(task, messages)
    assert len(mock_llm.calls) == 1


async def test_chat_json_does_not_retry_a_refused_prompt(cfg, mock_llm):
    # A refused prompt fails once, loudly: chat_json re-raises it without a nudge round.
    _route(cfg, "condense", alias="heavy", max_prompt_tokens=10)
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    client = _client(cfg, mock_llm)
    with pytest.raises(LLMError, match="max_prompt_tokens"):
        await client.chat_json(task, [{"role": "user", "content": "x" * 100}])
    assert mock_llm.calls == []


async def test_stream_path_refuses_an_oversized_prompt(cfg, mock_llm):
    _route(cfg, "condense", alias="heavy", max_prompt_tokens=10)
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    client = _client(cfg, mock_llm)
    with pytest.raises(LLMError, match="max_prompt_tokens"):
        await client.stream_complete(task, [{"role": "user", "content": "x" * 100}])
    assert mock_llm.calls == []


async def test_unrouted_task_is_untouched_by_all_of_it(cfg, mock_llm):
    # No route: the old path exactly — no priority change, no deadline change, no cap, no filter.
    task = LLMTask(model="worker")
    client = _client(cfg, mock_llm)
    assert client.route_priority(task, INTERACTIVE) == INTERACTIVE
    assert client._route_deadline(task, None) is None
    await client.complete(task, MSGS)
    assert len(mock_llm.calls) == 1


# --- slice 4: every routed call leaves one measurement row ---


@pytest.fixture
def db() -> Database:
    return Database(":memory:")


def _rows(db: Database) -> list[dict]:
    return db.all(
        "SELECT route, alias, fallback_used, ok, priority, prompt_tokens, completion_tokens, "
        "ttft_ms, total_ms, queue_ms FROM llm_route_calls"
    )


def _insert_row(db: Database, ts: float) -> None:
    db.execute(
        "INSERT INTO llm_route_calls(route,ts,alias,fallback_used,ok,priority,prompt_tokens,"
        "completion_tokens,ttft_ms,total_ms,queue_ms) VALUES('question',?,'heavy',0,1,"
        "'background',0,0,NULL,1,0)",
        [ts],
    )


async def test_row_records_alias_tokens_and_time(cfg, mock_llm, db):
    _route(cfg, "question", alias="heavy", priority="interactive")
    client = _client(cfg, mock_llm)
    client.routes = RouteUsage(db)
    task = cfg.llm.route_task("question", LLMTask(model="heavy"))
    await client.complete(task, MSGS, priority=INTERACTIVE)
    rows = _rows(db)
    assert len(rows) == 1
    row = rows[0]
    assert row["route"] == "question"
    assert row["alias"] == "heavy"
    assert row["ok"] == 1
    assert row["fallback_used"] == 0
    assert row["priority"] == "interactive"
    assert row["total_ms"] >= 0
    assert row["queue_ms"] >= 0
    assert row["ttft_ms"] is None  # the non-stream path has no first token
    assert isinstance(row["prompt_tokens"], int)
    assert isinstance(row["completion_tokens"], int)


async def test_fallback_is_recorded_as_fallback_used(cfg, mock_llm, db):
    _route(cfg, "question", alias="heavy", fallback=["light"])
    mock_llm.busy_models = {"heavy"}
    client = _client(cfg, mock_llm)
    client.routes = RouteUsage(db)
    task = cfg.llm.route_task("question", LLMTask(model="heavy"))
    await client.complete(task, MSGS)
    rows = _rows(db)
    assert [r["alias"] for r in rows] == ["heavy", "light"]
    assert [r["ok"] for r in rows] == [0, 1]
    assert [r["fallback_used"] for r in rows] == [0, 1]


async def test_failed_call_counts_as_error(cfg, mock_llm, db):
    _route(cfg, "question", alias="heavy")
    mock_llm.fail_status = 400
    client = _client(cfg, mock_llm)
    client.routes = RouteUsage(db)
    task = cfg.llm.route_task("question", LLMTask(model="heavy"))
    with pytest.raises(LLMError):
        await client.complete(task, MSGS)
    rows = _rows(db)
    assert len(rows) == 1
    assert rows[0]["ok"] == 0
    assert rows[0]["alias"] == "heavy"


async def test_unrouted_call_writes_no_row(cfg, mock_llm, db):
    client = _client(cfg, mock_llm)
    client.routes = RouteUsage(db)
    await client.complete(LLMTask(model="worker"), MSGS)
    assert _rows(db) == []


async def test_refused_prompt_writes_no_row(cfg, mock_llm, db):
    # A refused prompt and an empty chain raise before the loop: no send happened, no row.
    _route(cfg, "condense", alias="heavy", max_prompt_tokens=10)
    client = _client(cfg, mock_llm)
    client.routes = RouteUsage(db)
    task = cfg.llm.route_task("condense", LLMTask(model="heavy"))
    with pytest.raises(LLMError, match="max_prompt_tokens"):
        await client.complete(task, [{"role": "user", "content": "x" * 100}])
    assert _rows(db) == []


async def test_empty_chain_writes_no_row(cfg, db):
    cfg.llm.providers["cloud"] = ProviderConfig()
    cfg.llm.cloud_aliases = ["cloud:big"]
    _route(cfg, "insight", alias="local:heavy", personal=True)
    client = LLMClient(cfg, db=db)
    task = cfg.llm.route_task("insight", LLMTask(model="worker"))
    with pytest.raises(LLMError, match="no alias this route may use"):
        await client.complete(task, MSGS, model="cloud:big")
    assert _rows(db) == []


async def test_record_failure_does_not_fail_the_call(cfg, mock_llm):
    class BrokenDB:
        def execute(self, sql, params=()):
            raise OSError("database is locked")

        def execute_rc(self, sql, params=()):
            raise OSError("database is locked")

    _route(cfg, "question", alias="heavy")
    client = _client(cfg, mock_llm)
    client.routes = RouteUsage(BrokenDB())  # type: ignore[arg-type]
    task = cfg.llm.route_task("question", LLMTask(model="heavy"))
    assert await client.complete(task, MSGS)  # the call still returns


def test_table_lists_routes_without_calls_as_zero(db):
    table = RouteUsage(db).table(["idle"])
    assert table["window_hours"] == 24
    assert table["routes"][0]["calls"] == 0
    assert table["routes"][0]["p50_ms"] is None


def test_table_ignores_calls_older_than_a_day(db):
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
    later = 2 * 86400 + time.time()
    assert usage.table(["question"], now=later)["routes"][0]["calls"] == 0


def test_old_rows_are_swept(db, monkeypatch):
    usage = RouteUsage(db)
    now = time.time()
    _insert_row(db, now - (ROUTE_KEEP_DAYS + 1) * 86400)  # older than the retention window
    _insert_row(db, now - 60.0)  # newer: kept
    ticks = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: ticks[0])
    usage.record(
        "question",
        "heavy",
        fallback_used=False,
        ok=True,
        priority="background",
        prompt_tokens=0,
        completion_tokens=0,
        ttft_ms=None,
        total_ms=1,
        queue_ms=0,
    )
    # the first record sweeps: the old row is gone, the recent one and the new row stay
    assert len(_rows(db)) == 2
    _insert_row(db, now - (ROUTE_KEEP_DAYS + 1) * 86400)
    usage.record(
        "question",
        "heavy",
        fallback_used=False,
        ok=True,
        priority="background",
        prompt_tokens=0,
        completion_tokens=0,
        ttft_ms=None,
        total_ms=1,
        queue_ms=0,
    )
    # throttled by SWEEP_INTERVAL_S: the second record does not sweep, the old row stays
    assert len(_rows(db)) == 4
    ticks[0] += SWEEP_INTERVAL_S + 1
    usage.record(
        "question",
        "heavy",
        fallback_used=False,
        ok=True,
        priority="background",
        prompt_tokens=0,
        completion_tokens=0,
        ttft_ms=None,
        total_ms=1,
        queue_ms=0,
    )
    # the sweep ran: no row older than the retention window is left
    rows = db.all("SELECT ts FROM llm_route_calls")
    assert len(rows) == 4
    assert all(r["ts"] >= now - ROUTE_KEEP_DAYS * 86400 for r in rows)


def _sse(*chunks: dict) -> bytes:
    return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()


async def test_stream_row_records_first_token(cfg, db):
    cfg.llm.providers["default"].base_url = "http://mock/v1"
    transport = httpx.MockTransport(
        lambda r: httpx.Response(
            200,
            content=_sse(
                {"choices": [{"delta": {"content": "Hi"}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ),
        )
    )
    _route(cfg, "watch", alias="talk")
    client = LLMClient(cfg, transport=transport, db=db)
    task = cfg.llm.route_task("watch", LLMTask(model="talk", feature="watch_talk"))
    await client.stream_complete(task, MSGS)
    rows = _rows(db)
    assert len(rows) == 1
    assert rows[0]["ok"] == 1
    assert rows[0]["alias"] == "talk"
    assert rows[0]["ttft_ms"] is not None
    assert rows[0]["queue_ms"] >= 0


async def test_stream_failure_after_send_leaves_a_row(cfg, db):
    # Review r0 finding 1: the call was sent, the provider answers 500 — the row still lands, as an error.
    cfg.llm.providers["default"].base_url = "http://mock/v1"
    transport = httpx.MockTransport(lambda r: httpx.Response(500, json={"error": "boom"}))
    _route(cfg, "watch", alias="talk")
    client = LLMClient(cfg, transport=transport, db=db)
    task = cfg.llm.route_task("watch", LLMTask(model="talk", feature="watch_talk"))
    with pytest.raises(LLMError, match="llm http 500"):
        await client.stream_complete(task, MSGS)
    rows = _rows(db)
    assert len(rows) == 1
    assert rows[0]["ok"] == 0
    assert rows[0]["alias"] == "talk"


async def test_malformed_answer_leaves_a_row(cfg, db):
    # Review r0 finding 2: a 200 whose body holds no choices is sent and answered, so it is measured
    # too — as an error, not as a silent hole in the count.
    cfg.llm.providers["default"].base_url = "http://mock/v1"
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": []}))
    _route(cfg, "question", alias="heavy")
    client = LLMClient(cfg, transport=transport, db=db)
    task = cfg.llm.route_task("question", LLMTask(model="worker"))
    with pytest.raises(LLMError, match="malformed llm response"):
        await client.complete(task, MSGS)
    rows = _rows(db)
    assert len(rows) == 1
    assert rows[0]["ok"] == 0
    assert rows[0]["alias"] == "heavy"


async def test_failure_row_keeps_its_slot_wait(cfg, mock_llm, db):
    # Review r0 finding 3: a call that queued behind another and then failed records the wait, so
    # latency forensics on failed calls do not read 0 ms queued.
    cfg.llm.providers["default"].max_concurrent = 1
    mock_llm.delay_s = 0.3
    mock_llm.fail_status = 400
    _route(cfg, "question", alias="heavy")
    client = _client(cfg, mock_llm)
    client.routes = RouteUsage(db)
    task = cfg.llm.route_task("question", LLMTask(model="heavy"))

    async def one() -> None:
        with pytest.raises(LLMError):
            await client.complete(task, MSGS)

    await asyncio.gather(one(), one())
    rows = _rows(db)
    assert len(rows) == 2
    assert all(r["ok"] == 0 for r in rows)
    assert max(r["queue_ms"] for r in rows) >= 200


async def test_route_table_admin_endpoint_lists_routes(env):
    env.cfg.llm.tasks["question"] = LLMRoute(alias="heavy", priority="interactive", timeout_s=30.0)
    res = await env.client.get("/v1/admin/llm-routes")
    assert res.status_code == 200
    row = next(r for r in res.json()["routes"] if r["route"] == "question")
    assert row["alias"] == "heavy"
    assert row["priority"] == "interactive"
    assert row["calls"] == 0
    assert "api_key" not in res.text and "Bearer" not in res.text


async def test_admin_llm_routes_requires_admin(env):
    anon = anon_client(env)
    assert (await anon.get("/v1/admin/llm-routes")).status_code == 401
    partner = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    assert (await partner.get("/v1/admin/llm-routes")).status_code == 403


async def test_route_table_admin_endpoint_lists_every_route_sorted_and_measured(env):
    env.cfg.llm.tasks["zeta"] = LLMRoute(
        alias="heavy",
        fallback=["backup"],
        priority="background",
        cloud_ok=True,
        personal=False,
        timeout_s=20.0,
        max_prompt_tokens=1000,
    )
    env.cfg.llm.tasks["alpha"] = LLMRoute(alias="fast", personal=True)
    env.svc.llm.routes.record(
        "alpha",
        "fast",
        fallback_used=False,
        ok=True,
        priority="interactive",
        prompt_tokens=10,
        completion_tokens=5,
        ttft_ms=12,
        total_ms=100,
        queue_ms=0,
    )
    res = await env.client.get("/v1/admin/llm-routes")
    assert res.status_code == 200
    body = res.json()
    assert body["window_hours"] == 24
    assert [r["route"] for r in body["routes"]] == ["alpha", "zeta"]
    alpha, zeta = body["routes"]
    assert alpha["personal"] is True
    assert alpha["calls"] == 1
    assert alpha["errors"] == 0
    assert alpha["aliases"] == {"fast": 1}
    assert alpha["p50_ms"] == 100.0
    assert alpha["ttft_p50_ms"] == 12.0
    assert alpha["prompt_tokens"] + alpha["completion_tokens"] == 15
    assert zeta["alias"] == "heavy"
    assert zeta["fallback"] == ["backup"]
    assert zeta["priority"] == "background"
    assert zeta["cloud_ok"] is True
    assert zeta["personal"] is False
    assert zeta["timeout_s"] == 20.0
    assert zeta["max_prompt_tokens"] == 1000
    assert zeta["calls"] == 0
    assert zeta["p50_ms"] is None and zeta["p90_ms"] is None and zeta["ttft_p50_ms"] is None
    for row in body["routes"]:
        assert "api_key" not in row and "base_url" not in row
        assert "prompt" not in row and "answer" not in row
    assert "http://mock/v1" not in res.text
    assert "api_key" not in res.text and "Bearer" not in res.text


# --- slice 8: picture routes stay personal on the vision provider ---


def test_picture_route_not_personal_refused():
    with pytest.raises(ValidationError) as caught:
        LLMConfig(
            providers={"local": ProviderConfig(base_url="http://127.0.0.1:11434/v1")},
            default_provider="local",
            tasks={ROUTE_FRAMES: LLMRoute(alias="heavy")},
        )
    text = str(caught.value)
    assert ROUTE_FRAMES in text and "heavy" in text and "personal" in text


def test_picture_route_alias_on_another_provider_refused():
    with pytest.raises(ValidationError) as caught:
        LLMConfig(
            providers={
                "local": ProviderConfig(base_url="http://127.0.0.1:11434/v1"),
                "other": ProviderConfig(base_url="http://192.168.1.50:11434/v1"),
            },
            default_provider="local",
            cuts_vision=LLMTask(model="vision-worker", provider="local"),
            tasks={ROUTE_VISION: LLMRoute(alias="other:heavy", personal=True)},
        )
    text = str(caught.value)
    assert ROUTE_VISION in text and "other:heavy" in text
    assert "pictures never go to another provider" in text


def test_picture_route_fallback_on_another_provider_refused():
    with pytest.raises(ValidationError) as caught:
        LLMConfig(
            providers={
                "local": ProviderConfig(base_url="http://127.0.0.1:11434/v1"),
                "other": ProviderConfig(base_url="http://192.168.1.50:11434/v1"),
            },
            default_provider="local",
            cuts_vision=LLMTask(model="vision-worker", provider="local"),
            tasks={
                ROUTE_FRAMES: LLMRoute(alias="local:heavy", fallback=["other:heavy"], personal=True)
            },
        )
    text = str(caught.value)
    assert ROUTE_FRAMES in text and "other:heavy" in text
    assert "pictures never go to another provider" in text


def test_picture_route_on_the_vision_provider_loads():
    cfg = LLMConfig(
        providers={
            "local": ProviderConfig(base_url="http://127.0.0.1:11434/v1"),
            "vision": ProviderConfig(base_url="http://192.168.1.50:11434/v1"),
        },
        default_provider="local",
        cuts_vision=LLMTask(model="vision-worker", provider="vision"),
        tasks={
            ROUTE_FRAMES: LLMRoute(alias="vision:heavy", fallback=["vision:small"], personal=True),
            ROUTE_VISION: LLMRoute(alias="vision:heavy", personal=True),
        },
    )
    assert cfg.tasks[ROUTE_FRAMES].alias == "vision:heavy"
    assert cfg.tasks[ROUTE_FRAMES].fallback == ["vision:small"]
    assert cfg.tasks[ROUTE_VISION].alias == "vision:heavy"


def test_picture_route_bare_alias_needs_the_vision_providers_default(cfg):
    # With cuts_vision on another provider, a bare alias resolves to default_provider and is refused.
    cfg.llm.providers["vision"] = ProviderConfig(base_url="http://192.168.1.50:11434/v1")
    cfg.llm.default_provider = "default"
    with pytest.raises(ValidationError, match="llm.tasks.frames"):
        LLMConfig(
            providers=cfg.llm.providers,
            default_provider="default",
            cuts_vision=LLMTask(model="vision-worker", provider="vision"),
            tasks={ROUTE_FRAMES: LLMRoute(alias="heavy", personal=True)},
        )
