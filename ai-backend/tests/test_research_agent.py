"""The bounded research agent loop (checkpoint C4 of `research-agent-tools-plan.md`): the `research.agent` flag
(default off), the tool-call rounds through a `ToolSession`, the iteration cap with the partial answer, tool
refusals and result caps, and the pipeline delegating to the loop only when the flag is on. Offline: scripted
model replies, an in-memory screen store and the app's mock model/transport fixtures."""

from __future__ import annotations

import asyncio
import time

from utubot.config import Config, LLMTask
from utubot.db import Database
from utubot.llm import ChatResult, ToolCall
from utubot.research_agent import (
    DEFAULT_MAX_ITERATIONS,
    openai_tools,
    run_agent,
)
from utubot.research_tools import TOOLS, ToolSession
from utubot.research_transcribe import TranscribeDeps
from utubot.screens import ScreenStore

VID = "abcDEF12345"
TASK = LLMTask(model="utubot", max_tokens=100, temperature=0.0)
MESSAGES = [
    {"role": "system", "content": "Research the question."},
    {"role": "user", "content": "Question: what is on the TV?"},
]


class ScriptedLLM:
    def __init__(self, replies: list[ChatResult]):
        self.replies = list(replies)
        self.calls: list[tuple[list[dict], dict]] = []

    async def chat_result(self, task, messages, **kwargs) -> ChatResult:
        self.calls.append((list(messages), dict(kwargs)))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return reply


def make_session(cfg: Config | None = None, title: str = "Test film") -> ToolSession:
    cfg = cfg or Config()
    db = Database(":memory:")
    store = ScreenStore(cfg, db)
    state = {
        "screen": "player",
        "video_id": VID,
        "title": title,
        "position_s": 60.0,
        "duration_s": 600.0,
        "paused": True,
    }
    store.save("owner", "tv1", state)
    return ToolSession(
        cfg=cfg,
        state=state,
        user="owner",
        user_cfg=None,
        transcripts=None,
        content=None,
        search=None,
        fetcher=None,
        store=store,
        transcribe_deps=TranscribeDeps(cfg, None),
        frames_service=None,
        vision=None,
    )


def tool_reply(name: str = "screen", call_id: str = "c1") -> ChatResult:
    return ChatResult("", False, [ToolCall(call_id, name, {}, "{}")])


async def finished(env, task_id, seconds=5.0):
    deadline = time.monotonic() + seconds
    view = None
    while time.monotonic() < deadline:
        view = (await env.client.get(f"/v1/me/research/{task_id}")).json()
        if view["status"] in ("done", "failed"):
            return view
        await asyncio.sleep(0.03)
    raise AssertionError(view)


async def ask(env, question: str):
    res = await env.client.post("/v1/me/research", json={"question": question, "mode": "auto"})
    assert res.status_code == 202, res.text
    return res.json()


def test_the_agent_flag_defaults_off_and_the_iteration_cap_defaults_to_five():
    cfg = Config()
    assert cfg.research.agent is False
    assert cfg.research.agent_iterations == DEFAULT_MAX_ITERATIONS == 5


def test_the_openai_tool_schemas_wrap_every_registry_entry():
    wrapped = openai_tools()
    assert len(wrapped) == len(TOOLS)
    assert [w["type"] for w in wrapped] == ["function"] * len(TOOLS)
    assert [w["function"]["name"] for w in wrapped] == [spec["name"] for spec in TOOLS]
    assert [w["function"]["parameters"] for w in wrapped] == [
        spec["parameters"] for spec in TOOLS
    ]


async def test_a_tool_call_is_executed_and_its_result_returns_to_the_model():
    session = make_session()
    llm = ScriptedLLM([tool_reply(), ChatResult("The TV plays a test film.", False)])
    run = await run_agent(session, llm, TASK, MESSAGES)
    assert run["text"] == "The TV plays a test film."
    assert run["iterations"] == 1 and run["tool_calls"] == 1 and run["capped"] is False
    assert run["results"][0]["name"] == "screen"
    assert run["results"][0]["result"]["ok"] is True
    assert run["results"][0]["result"]["state"]["title"] == "Test film"
    first_messages, first_kwargs = llm.calls[0]
    assert first_kwargs["tools"] == openai_tools()
    assert first_kwargs["tool_choice"] == "auto"
    second_messages, _ = llm.calls[1]
    assert second_messages[2]["role"] == "assistant"
    assert second_messages[2]["tool_calls"][0]["id"] == "c1"
    assert second_messages[2]["tool_calls"][0]["function"]["name"] == "screen"
    assert second_messages[3]["role"] == "tool"
    assert second_messages[3]["tool_call_id"] == "c1"
    assert "Test film" in second_messages[3]["content"]
    assert len(MESSAGES) == 2 and len(first_messages) == 2  # the caller's messages stay unchanged


async def test_the_default_cap_stops_the_loop_and_returns_the_partial_answer():
    session = make_session()
    llm = ScriptedLLM([tool_reply(call_id=f"c{n}") for n in range(1, 8)])
    run = await run_agent(session, llm, TASK, MESSAGES)
    assert run["iterations"] == DEFAULT_MAX_ITERATIONS == 5
    assert run["tool_calls"] == 5
    assert run["capped"] is True
    assert len(llm.calls) == 6  # five tool rounds, then the reply that asks for more
    assert "Test film" in run["text"]  # partial assembled from the tool results when the model wrote no text


async def test_the_iteration_cap_is_configurable_and_keeps_partial_model_text():
    session = make_session()
    llm = ScriptedLLM(
        [
            ChatResult(
                "Partial findings.", False, [ToolCall("c1", "screen", {}, "{}")]
            ),
            tool_reply(call_id="c2"),
            tool_reply(call_id="c3"),
            tool_reply(call_id="c4"),
        ]
    )
    run = await run_agent(session, llm, TASK, MESSAGES, max_iterations=2)
    assert run["iterations"] == 2 and run["tool_calls"] == 2
    assert run["capped"] is True
    assert run["text"] == "Partial findings."
    assert len(llm.calls) == 3


async def test_bad_arguments_and_unknown_tools_are_refusals_in_the_loop():
    session = make_session()
    llm = ScriptedLLM(
        [
            ChatResult(
                "",
                False,
                [
                    ToolCall(
                        "bad",
                        "screen",
                        None,
                        '{"screen":',
                        "arguments are not valid JSON",
                    ),
                    ToolCall("unk", "shell", {}, "{}"),
                ],
            ),
            ChatResult("Done.", False),
        ]
    )
    run = await run_agent(session, llm, TASK, MESSAGES)
    assert run["results"][0]["result"]["reason"] == "bad_arguments"
    assert run["results"][1]["result"] == {"ok": False, "reason": "unknown_tool"}
    assert run["tool_calls"] == 2 and run["iterations"] == 1
    assert run["text"] == "Done."


async def test_a_tool_result_sent_to_the_model_is_capped():
    cfg = Config()
    cfg.research.tool_result_max_chars = 200
    session = make_session(cfg, title="A film title " * 100)
    llm = ScriptedLLM([tool_reply(), ChatResult("Answered.", False)])
    await run_agent(session, llm, TASK, MESSAGES)
    tool_message = llm.calls[1][0][3]
    assert tool_message["role"] == "tool"
    assert len(tool_message["content"]) <= 200


async def test_the_old_pipeline_runs_when_the_agent_flag_is_off(env, monkeypatch):
    from utubot import research_agent

    called: list = []

    async def never(*args, **kwargs):
        called.append(args)
        raise AssertionError("the agent loop must not run while the flag is off")

    monkeypatch.setattr(research_agent, "run_agent", never)

    async def chat(task, messages, **kwargs):
        return "The answer is 42."

    monkeypatch.setattr(env.svc.research.llm, "chat", chat)
    assert env.svc.cfg.research.agent is False
    accepted = await ask(env, "quick: what is the answer?")
    view = await finished(env, accepted["id"])
    assert view["status"] == "done"
    assert called == []
    assert "42" in view["answer"]["spoken"]


async def test_the_pipeline_delegates_to_the_agent_loop_when_the_flag_is_on(env, monkeypatch):
    from utubot import research_agent, research_tools

    env.svc.cfg.research.agent = True
    env.svc.cfg.research.agent_iterations = 3
    seen: dict = {}

    async def fake(session, llm, task, messages, **kwargs):
        seen["session"] = session
        seen["kwargs"] = kwargs
        seen["messages"] = messages
        return {"text": "Agent says 42.", "results": []}

    monkeypatch.setattr(research_agent, "run_agent", fake)

    async def chat(task, messages, **kwargs):
        raise AssertionError("the old direct pipeline must not run while the agent flag is on")

    monkeypatch.setattr(env.svc.research.llm, "chat", chat)
    accepted = await ask(env, "quick: what is the answer?")
    view = await finished(env, accepted["id"])
    assert view["status"] == "done"
    assert isinstance(seen["session"], research_tools.ToolSession)
    assert seen["session"].question == "what is the answer?"
    assert seen["kwargs"]["max_iterations"] == 3
    assert any("what is the answer?" in m["content"] for m in seen["messages"])
    assert "Agent says 42." in view["answer"]["spoken"]
