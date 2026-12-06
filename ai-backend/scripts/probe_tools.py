#!/usr/bin/env python3
"""Probe which gateway aliases answer OpenAI-style tool calls (checkpoint A1 of the research agent plan).

Opt-in, not run in CI: it calls the model gateway. Each alias gets three single-tool requests (`get_time`) for
the latency median and the tool-call and argument checks, then one request that asks for two calls at once
(parallel tool calls). The result is a Markdown table on stdout.

    cd ai-backend
    uv run python scripts/probe_tools.py --alias utubot --alias fast

Providers, base urls and key env vars come from `[llm.providers.*]` in the config (`UTUBOT_CONFIG`, else
`./config.toml`). A key is read from the env var named there and is never printed. Aliases come from `--alias`
(`provider:model` or a bare model) and from every `[llm.<task>]` table when no `--alias` is given.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utubot.config import Config, load_config  # noqa: E402

TASK_NAMES = (
    "triage",
    "summary",
    "glance",
    "answer",
    "analysis",
    "captions",
    "smart",
    "cuts",
    "cuts_vision",
    "playback_boundary",
    "changelog",
)
TOOL = {
    "type": "function",
    "function": {
        "name": "get_time",
        "description": "Current local time in an IANA time zone.",
        "parameters": {
            "type": "object",
            "properties": {
                "timezone": {"type": "string", "description": "IANA time zone, e.g. Europe/Berlin"}
            },
            "required": ["timezone"],
        },
    },
}
SINGLE_PROMPT = "What time is it in Europe/Berlin? Use the get_time tool."
PARALLEL_PROMPT = (
    "What time is it in Europe/Berlin and in Asia/Tokyo? Call get_time for each of the two places."
)
SINGLE_RUNS = 3
MAX_TOKENS = 512


@dataclass
class Sample:
    latency_s: float
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


@dataclass
class Row:
    alias: str
    provider: str
    tool_calls: str
    args_valid: str
    parallel: str
    p50_s: str
    error: str


def split_alias(cfg: Config, raw: str, default: str) -> tuple[str, str]:
    """`provider:model` when the prefix names a configured provider, else the default provider."""
    prefix, sep, rest = raw.partition(":")
    if sep and prefix in cfg.llm.providers:
        return prefix, rest
    return default, raw


def aliases_from_config(cfg: Config) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    default = cfg.llm.default_provider
    for name in TASK_NAMES:
        task = getattr(cfg.llm, name, None)
        if task is None or not getattr(task, "model", None):
            continue
        for raw in [task.model, *task.fallback]:
            target = split_alias(cfg, raw, task.provider or default)
            if target[0] in cfg.llm.providers and target not in out:
                out.append(target)
    return out


def alias_targets(cfg: Config, names: list[str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for raw in names:
        target = split_alias(cfg, raw, cfg.llm.default_provider)
        if target[0] in cfg.llm.providers and target not in out:
            out.append(target)
    return out


def _tool_names(sample: Sample) -> list[str]:
    return [str((tc.get("function") or {}).get("name", "")) for tc in sample.tool_calls]


def _args_valid(call: dict[str, Any]) -> bool:
    raw = (call.get("function") or {}).get("arguments")
    if not isinstance(raw, str):
        return False
    try:
        return isinstance(json.loads(raw), dict)
    except ValueError:
        return False


async def ask(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    model: str,
    prompt: str,
    timeout_s: float,
) -> Sample:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "tools": [TOOL],
        "tool_choice": "auto",
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
    }
    started = time.perf_counter()
    try:
        resp = await client.post(url, json=body, headers=headers, timeout=timeout_s)
    except httpx.HTTPError as exc:
        return Sample(time.perf_counter() - started, error=type(exc).__name__)
    latency = time.perf_counter() - started
    if resp.status_code >= 400:
        return Sample(latency, error=f"http {resp.status_code}")
    try:
        message = resp.json()["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        return Sample(latency, error="malformed answer")
    calls = message.get("tool_calls") or []
    if not isinstance(calls, list):
        calls = []
    return Sample(latency, tool_calls=[c for c in calls if isinstance(c, dict)])


async def probe_alias(
    client: httpx.AsyncClient,
    cfg: Config,
    provider: str,
    model: str,
    timeout_s: float,
) -> Row:
    pc = cfg.llm.providers[provider]
    url = pc.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    key = cfg.api_key(provider)
    if key:
        headers["Authorization"] = f"Bearer {key}"

    singles = [
        await ask(client, url, headers, model, SINGLE_PROMPT, timeout_s) for _ in range(SINGLE_RUNS)
    ]
    parallel = await ask(client, url, headers, model, PARALLEL_PROMPT, timeout_s)

    answered = [s for s in singles if s.error is None]
    with_call = [s for s in answered if _tool_names(s).count("get_time")]
    calls = [c for s in answered for c in s.tool_calls]
    valid = sum(1 for c in calls if _args_valid(c))

    if not answered:
        tool_calls = "no"
    elif len(with_call) == len(singles):
        tool_calls = f"yes ({len(with_call)}/{len(singles)})"
    elif with_call:
        tool_calls = f"partial ({len(with_call)}/{len(singles)})"
    else:
        tool_calls = "no"

    if not calls:
        args_valid = "no"
    else:
        args_valid = f"{'yes' if valid == len(calls) else 'no'} ({valid}/{len(calls)})"

    if parallel.error is not None:
        parallel_cell = "error"
    else:
        n = len(_tool_names(parallel))
        parallel_cell = f"yes ({n})" if n >= 2 else f"no ({n})"

    p50 = f"{statistics.median(s.latency_s for s in answered):.2f}" if answered else "-"

    errors = sorted({s.error for s in [*singles, parallel] if s.error})
    return Row(
        alias=model,
        provider=provider,
        tool_calls=tool_calls,
        args_valid=args_valid,
        parallel=parallel_cell,
        p50_s=p50,
        error=", ".join(errors) or "-",
    )


def markdown(rows: list[Row]) -> str:
    lines = [
        "| alias | provider | tool_calls | args valid JSON | parallel | p50 latency s (3 calls) | error |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r.alias} | {r.provider} | {r.tool_calls} | {r.args_valid} | {r.parallel} | {r.p50_s} | {r.error} |"
        )
    return "\n".join(lines)


async def run(
    cfg: Config,
    targets: list[tuple[str, str]],
    timeout_s: float,
    transport: httpx.AsyncBaseTransport | None,
) -> list[Row]:
    rows: list[Row] = []
    async with httpx.AsyncClient(transport=transport) as client:
        for provider, model in targets:
            rows.append(await probe_alias(client, cfg, provider, model, timeout_s))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--config", default=None, help="config file (default: UTUBOT_CONFIG or ./config.toml)"
    )
    parser.add_argument("--alias", action="append", default=[], help="alias to probe, repeatable")
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds per request")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    targets = alias_targets(cfg, args.alias) if args.alias else aliases_from_config(cfg)
    if args.alias and len(targets) < len(args.alias):
        print("an alias names a provider that is not configured", file=sys.stderr)
        return 2
    if not targets:
        print("no aliases to probe: pass --alias or name models in [llm.<task>]", file=sys.stderr)
        return 2
    rows = asyncio.run(run(cfg, targets, args.timeout, None))
    print(markdown(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
