"""The gateway client with tools: request body, parsing of tool_calls, and the unchanged path without tools."""

from __future__ import annotations

import json

import httpx

from utubot.config import Config, LLMTask
from utubot.llm import LLMClient, LLMError, parse_tool_call

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "captions",
            "description": "Read the captions of a range.",
            "parameters": {
                "type": "object",
                "properties": {"start": {"type": "number"}, "end": {"type": "number"}},
                "required": ["start", "end"],
            },
        },
    }
]


def _cfg() -> Config:
    conf = Config()
    conf.llm.providers["default"].base_url = "http://gw.test/v1"
    return conf


def _client(reply: dict, seen: list[dict]) -> LLMClient:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=reply)

    return LLMClient(_cfg(), transport=httpx.MockTransport(handler))


def _reply(message: dict, finish: str = "tool_calls") -> dict:
    return {
        "choices": [{"message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


def _call(call_id: str, name: str, arguments) -> dict:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


MESSAGES = [{"role": "user", "content": "what is said at 1:00?"}]
TASK = LLMTask(model="utubot", max_tokens=100, temperature=0.0)


async def test_request_body_carries_tools_and_tool_choice():
    seen: list[dict] = []
    client = _client(_reply({"content": "ok"}, "stop"), seen)
    await client.complete(TASK, MESSAGES, tools=TOOLS, tool_choice="auto")
    body = seen[0]
    assert body["tools"] == TOOLS
    assert body["tool_choice"] == "auto"
    assert body["model"] == "utubot"
    assert body["messages"] == MESSAGES


async def test_request_body_without_tools_is_unchanged():
    seen: list[dict] = []
    client = _client(_reply({"content": "ok"}, "stop"), seen)
    await client.complete(TASK, MESSAGES)
    body = seen[0]
    assert set(body) == {"model", "messages", "max_tokens", "temperature"}
    assert body["max_tokens"] == 100 + client.headroom(TASK)
    assert body["temperature"] == 0.0


async def test_tool_choice_without_tools_is_not_sent():
    seen: list[dict] = []
    client = _client(_reply({"content": "ok"}, "stop"), seen)
    await client.complete(TASK, MESSAGES, tool_choice="auto")
    assert "tool_choice" not in seen[0]
    assert "tools" not in seen[0]


async def test_single_tool_call_is_parsed_with_arguments_and_raw_string():
    seen: list[dict] = []
    reply = _reply(
        {"content": None, "tool_calls": [_call("c1", "captions", '{"start": 0, "end": 60}')]}
    )
    client = _client(reply, seen)
    done = await client.complete(TASK, MESSAGES, tools=TOOLS)
    assert len(done.tool_calls) == 1
    call = done.tool_calls[0]
    assert call.id == "c1"
    assert call.name == "captions"
    assert call.arguments == {"start": 0, "end": 60}
    assert call.raw_arguments == '{"start": 0, "end": 60}'
    assert call.error is None
    assert done.text == ""


async def test_parallel_tool_calls_keep_order_and_ids():
    reply = _reply(
        {
            "content": "",
            "tool_calls": [
                _call("a", "captions", '{"start": 0, "end": 10}'),
                _call("b", "captions", '{"start": 10, "end": 20}'),
                _call("c", "search_web", '{"query": "x"}'),
            ],
        }
    )
    done = await _client(reply, []).complete(TASK, MESSAGES, tools=TOOLS)
    assert [c.id for c in done.tool_calls] == ["a", "b", "c"]
    assert [c.name for c in done.tool_calls] == ["captions", "captions", "search_web"]
    assert done.tool_calls[2].arguments == {"query": "x"}


async def test_malformed_arguments_are_kept_raw_with_an_error_flag():
    reply = _reply({"content": None, "tool_calls": [_call("m", "captions", '{"start": 0, "end"')]})
    done = await _client(reply, []).complete(TASK, MESSAGES, tools=TOOLS)
    call = done.tool_calls[0]
    assert call.arguments is None
    assert call.raw_arguments == '{"start": 0, "end"'
    assert call.error == "arguments are not valid JSON"
    assert call.name == "captions"


async def test_arguments_that_are_not_an_object_are_flagged():
    reply = _reply({"content": None, "tool_calls": [_call("n", "captions", "[1, 2]")]})
    done = await _client(reply, []).complete(TASK, MESSAGES, tools=TOOLS)
    assert done.tool_calls[0].arguments is None
    assert done.tool_calls[0].error == "arguments are not a JSON object"
    assert done.tool_calls[0].raw_arguments == "[1, 2]"


async def test_empty_arguments_string_is_an_empty_object():
    call = parse_tool_call(_call("e", "captions", ""))
    assert call is not None
    assert call.arguments == {}
    assert call.error is None


def test_parse_tool_call_drops_entries_without_a_function_name():
    assert parse_tool_call("nope") is None
    assert parse_tool_call({"id": "x", "function": {"arguments": "{}"}}) is None
    assert parse_tool_call({"id": "x", "function": "captions"}) is None


async def test_chat_result_returns_tool_calls_without_content_instead_of_raising():
    reply = _reply(
        {"content": "", "tool_calls": [_call("c1", "read_page", '{"url": "https://e.test"}')]}
    )
    result = await _client(reply, []).chat_result(TASK, MESSAGES, tools=TOOLS)
    assert result.text == ""
    assert result.truncated is False
    assert [c.name for c in result.tool_calls] == ["read_page"]
    assert result.tool_calls[0].arguments == {"url": "https://e.test"}


async def test_chat_result_with_no_content_and_no_tool_calls_still_raises():
    reply = _reply({"content": ""}, "stop")
    client = _client(reply, [])
    try:
        await client.chat_result(TASK, MESSAGES)
    except LLMError as exc:
        assert "no answer" in str(exc)
    else:
        raise AssertionError("an empty reply must still raise")


async def test_chat_result_without_tools_has_no_tool_calls():
    seen: list[dict] = []
    client = _client(_reply({"content": "plain"}, "stop"), seen)
    result = await client.chat_result(TASK, MESSAGES)
    assert result.text == "plain"
    assert result.tool_calls == []
    assert "tools" not in seen[0]


async def test_old_path_text_reply_has_no_tool_calls():
    done = await _client(_reply({"content": "<think>x</think>hello"}, "stop"), []).complete(
        TASK, MESSAGES
    )
    assert done.text == "hello"
    assert done.tool_calls == []


async def test_malformed_tool_calls_field_raises_as_before():
    reply = _reply({"content": "", "tool_calls": "oops"})
    try:
        await _client(reply, []).complete(TASK, MESSAGES, tools=TOOLS)
    except LLMError as exc:
        assert "malformed" in str(exc)
    else:
        raise AssertionError("a non-list tool_calls must be malformed")
