"""Bounded research agent loop (checkpoint C4 of `research-agent-tools-plan.md`): one multi-step conversation
with the model, using the `TOOLS` registry of `research_tools.py` and a `ToolSession` for one research question.
Each tool-call round executes the model's calls through the session, feeds every result back under the
`tool_result_max_chars` cap, and asks the model again. At most `max_iterations` tool-call rounds run (the
default is 5); a reply with no tool call is the answer, and reaching the cap returns the partial answer
assembled so far. The module is wired into `research.py` only when the `research.agent` flag is on."""

from __future__ import annotations

import json
from typing import Any

from .config import LLMTask
from .llm import INTERACTIVE, LLMClient, LLMError
from .research_tools import TOOLS, ToolSession

DEFAULT_MAX_ITERATIONS = 5
AGENT_SYSTEM = (
    "You research a question about what a viewer is watching on a TV. Call the tools you need: search the web, read "
    "pages, read captions, transcribe speech, look at frames or read the screen. Read only pages whose URLs you saw "
    "in the question, a search result or a page you read. Use as few calls as possible. When you have enough, reply "
    "with the answer in plain text and call no tool in that reply."
)
PARTIAL_ANSWER_TEXT = "The research agent stopped before it could answer."


def openai_tools(tools: tuple[dict[str, Any], ...] = TOOLS) -> list[dict[str, Any]]:
    """The registry wrapped as OpenAI function schemas (`type: function`, `function: {name, description, parameters}`)."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
        }
        for spec in tools
    ]


def _arguments_text(call: Any) -> str:
    """The arguments string put in the assistant message, keeping what the model sent when it is a string."""
    if isinstance(call.raw_arguments, str) and call.raw_arguments.strip():
        return call.raw_arguments
    return json.dumps(call.arguments or {}, ensure_ascii=False)


def _tool_content(result: Any, cap: int) -> str:
    """The JSON text of one tool result, at most `cap` characters: a long text field is cut and marked truncated."""
    raw = json.dumps(result, ensure_ascii=False)
    if len(raw) <= cap:
        return raw
    if isinstance(result, dict) and isinstance(result.get("text"), str):
        head = {**result, "text": ""}
        overhead = len(json.dumps(head, ensure_ascii=False)) + 1
        keep = max(0, cap - overhead)
        head["text"] = result["text"][:keep]
        head["truncated"] = True
        return json.dumps(head, ensure_ascii=False)
    return raw[:cap]


def _partial_text(results: list[dict[str, Any]], cap: int) -> str:
    """Whatever answer the executed tools can give when the model produced no text before the cap."""
    pieces: list[str] = []
    for entry in results:
        out = entry.get("result")
        if not isinstance(out, dict):
            continue
        text = out.get("text")
        if isinstance(text, str) and text.strip():
            pieces.append(text.strip())
            continue
        hits = out.get("results")
        if isinstance(hits, list):
            lines = [
                f"{item.get('title') or item.get('url')} ({item.get('url')})"
                for item in hits
                if isinstance(item, dict) and item.get("url")
            ]
            if lines:
                pieces.append("\n".join(lines))
            continue
        lines = out.get("lines")
        if isinstance(lines, list):
            spoken = [
                str(line.get("text") or "").strip()
                for line in lines
                if isinstance(line, dict) and line.get("text")
            ]
            if spoken:
                pieces.append("\n".join(spoken))
            continue
        frames = out.get("frames")
        if isinstance(frames, list):
            seen = [
                str(frame.get("description") or "").strip()
                for frame in frames
                if isinstance(frame, dict) and frame.get("description")
            ]
            if seen:
                pieces.append("\n".join(seen))
            continue
        state = out.get("state")
        if isinstance(state, dict):
            name = state.get("title") or state.get("video_id") or state.get("film")
            if isinstance(name, str) and name.strip():
                pieces.append(name.strip())
    return "\n\n".join(pieces)[:cap]


async def run_agent(
    session: ToolSession,
    llm: LLMClient,
    task: LLMTask,
    messages: list[dict[str, Any]],
    *,
    max_iterations: int | None = None,
    model: str | None = None,
    max_tokens: int | None = None,
    priority: int = INTERACTIVE,
    feature: str | None = None,
) -> dict[str, Any]:
    """Run the bounded tool conversation for one question and return the answer dict it assembled.

    `messages` starts the conversation (system prompt and the question/context); the loop copies it and appends
    each assistant tool call and its tool results. A reply with no tool call ends the loop with its text. A
    reply with tool calls runs one tool-call round through `session.call` until `max_iterations` rounds have run
    (default `DEFAULT_MAX_ITERATIONS`); a further request for tools stops with `capped=True` and the partial text
    from the model or the executed tools. Every tool refusal is kept as a tool message and never raises.

    The returned dict carries `text`, `spoken`, `blocks`, `iterations` (tool-call rounds run), `tool_calls`,
    `capped` and `results` (`{"name", "arguments", "result"}` per executed call)."""
    rc = session.cfg.research
    limit = DEFAULT_MAX_ITERATIONS if max_iterations is None else max(0, int(max_iterations))
    convo = [dict(message) for message in messages]
    tools = openai_tools()
    cap = rc.tool_result_max_chars
    iterations = 0
    tool_calls = 0
    results: list[dict[str, Any]] = []
    partial = ""
    capped = False
    final = ""
    while True:
        try:
            reply = await llm.chat_result(
                task,
                convo,
                model=model,
                max_tokens=max_tokens,
                priority=priority,
                tools=tools,
                tool_choice="auto",
                feature=feature,
            )
        except LLMError:
            if partial or results:
                final = partial or _partial_text(results, rc.text_max_chars)
                break
            raise
        text = (reply.text or "").strip()
        if text:
            partial = text
        calls = reply.tool_calls or []
        if not calls:
            final = text or partial or _partial_text(results, rc.text_max_chars)
            break
        if iterations >= limit:
            capped = True
            final = partial or _partial_text(results, rc.text_max_chars)
            break
        assistant_calls: list[dict[str, Any]] = []
        for index, call in enumerate(calls):
            call_id = call.id or f"call_{tool_calls + index + 1}"
            assistant_calls.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": _arguments_text(call)},
                }
            )
        convo.append(
            {"role": "assistant", "content": reply.text or None, "tool_calls": assistant_calls}
        )
        for item, call in zip(assistant_calls, calls, strict=True):
            tool_calls += 1
            if call.error:
                out = {"ok": False, "reason": "bad_arguments", "error": call.error}
            else:
                out = await session.call(call.name, call.arguments)
            results.append({"name": call.name, "arguments": call.arguments, "result": out})
            convo.append(
                {"role": "tool", "tool_call_id": item["id"], "content": _tool_content(out, cap)}
            )
        iterations += 1
    if not final:
        final = PARTIAL_ANSWER_TEXT
    text = final[: rc.text_max_chars]
    spoken = " ".join(text.split())[: rc.spoken_max_chars]
    return {
        "text": text,
        "spoken": spoken,
        "blocks": [{"type": "text", "markdown": text}],
        "iterations": iterations,
        "tool_calls": tool_calls,
        "capped": capped,
        "results": results,
    }
