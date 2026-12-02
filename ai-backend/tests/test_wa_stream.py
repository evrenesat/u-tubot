"""The streamed, measured model call that watch along adds to the model client (no real service: an httpx mock)."""

from __future__ import annotations

import json

import httpx
import pytest

from utubot.config import Config, LLMTask
from utubot.db import Database
from utubot.llm import INTERACTIVE, LLMBusyError, LLMClient, LLMError


def sse(*chunks: dict) -> bytes:
    return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()


def client(tmp_path, handler) -> LLMClient:
    cfg = Config()
    cfg.llm.providers["default"].base_url = "http://mock/v1"
    return LLMClient(cfg, transport=httpx.MockTransport(handler), db=Database(tmp_path / "t.db"))


TASK = LLMTask(model="watch-talk", max_tokens=50, feature="watch_talk")


async def test_the_stream_is_read_and_measured(tmp_path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["session"] = request.headers.get("x-session-id")
        return httpx.Response(
            200,
            content=sse(
                {"choices": [{"delta": {"role": "assistant"}}]},
                {"choices": [{"delta": {"content": "Hel"}}]},
                {"choices": [{"delta": {"content": "lo"}, "finish_reason": "stop"}]},
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 120,
                        "completion_tokens": 2,
                        "prompt_tokens_details": {"cached_tokens": 100},
                    },
                },
            ),
        )

    llm = client(tmp_path, handler)
    got = await llm.stream_complete(
        TASK,
        [{"role": "user", "content": "hi"}],
        model="watch-talk",
        priority=INTERACTIVE,
        feature="watch_talk",
        session_id="wa-1",
        max_tokens=9,
    )
    assert got.text == "Hello" and got.alias == "watch-talk"
    assert (got.prompt_tokens, got.cached_tokens, got.completion_tokens) == (120, 100, 2)
    assert got.ttft_ms is not None and got.total_ms >= got.ttft_ms and got.queue_ms >= 0
    assert seen["body"]["stream"] is True and seen["body"]["stream_options"] == {
        "include_usage": True
    }
    assert seen["body"]["max_tokens"] >= 9 and seen["session"] == "wa-1"
    stats = llm.features.usage.stats("watch_talk", "watch-talk", 1)
    assert stats["calls"] == 1 and stats["prompt_tokens"] == 120


async def test_thinking_is_stripped_and_a_missing_usage_is_zero(tmp_path):
    llm = client(
        tmp_path,
        lambda r: httpx.Response(
            200, content=sse({"choices": [{"delta": {"content": "<think>x</think>Answer"}}]})
        ),
    )
    got = await llm.stream_complete(TASK, [{"role": "user", "content": "hi"}], model="watch-talk")
    assert got.text == "Answer" and got.prompt_tokens == 0 and got.cached_tokens == 0


@pytest.mark.parametrize("status", [429, 502, 503, 504])
async def test_a_busy_answer_is_not_retried_and_never_fails_over(tmp_path, status):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(status)

    llm = client(tmp_path, handler)
    task = TASK.model_copy(update={"fallback": ["other"]})
    with pytest.raises(LLMBusyError):
        await llm.stream_complete(task, [{"role": "user", "content": "hi"}], model="watch-talk")
    assert len(calls) == 1


async def test_a_hard_error_and_a_dead_connection_are_llm_errors(tmp_path):
    llm = client(tmp_path, lambda r: httpx.Response(400))
    with pytest.raises(LLMError):
        await llm.stream_complete(TASK, [{"role": "user", "content": "hi"}], model="watch-talk")

    def dead(request):
        raise httpx.ConnectError("no route")

    llm = client(tmp_path, dead)
    with pytest.raises(LLMBusyError):
        await llm.stream_complete(TASK, [{"role": "user", "content": "hi"}], model="watch-talk")


async def test_the_model_classes_of_the_gateway_list_are_read(tmp_path):
    llm = client(
        tmp_path,
        lambda r: httpx.Response(
            200,
            json={
                "data": [{"id": "a", "class": "local"}, {"id": "b", "class": "cloud"}, {"id": "c"}]
            },
        ),
    )
    assert await llm.list_model_classes("default", 1.0) == {"a": "local", "b": "cloud"}
    broken = client(tmp_path, lambda r: httpx.Response(500))
    with pytest.raises(LLMError):
        await broken.list_model_classes("default", 1.0)
