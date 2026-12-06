"""The tool-calling probe (`scripts/probe_tools.py`) on a fake gateway transport: no network, no key."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import httpx

from utubot.config import Config

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("probe_tools", ROOT / "scripts" / "probe_tools.py")
probe = importlib.util.module_from_spec(SPEC)
sys.modules["probe_tools"] = probe
SPEC.loader.exec_module(probe)


def cfg_with(**tasks: dict) -> Config:
    raw = {
        "llm": {
            "default_provider": "gw",
            "providers": {
                "gw": {"base_url": "http://gateway.test/v1"},
                "local": {"base_url": "http://local.test/v1"},
            },
            **tasks,
        }
    }
    return Config(**raw)


def call(name: str = "get_time", args: str = '{"timezone": "Europe/Berlin"}', idx: int = 0) -> dict:
    return {"id": f"c{idx}", "type": "function", "function": {"name": name, "arguments": args}}


def reply(calls: list[dict] | None = None, content: str = "") -> httpx.Response:
    message: dict = {"role": "assistant", "content": content}
    if calls is not None:
        message["tool_calls"] = calls
    return httpx.Response(200, json={"choices": [{"message": message}]})


class Fake:
    """Routes by the model name in the body; records every request for assertions."""

    def __init__(self, behaviour: dict):
        self.behaviour = behaviour
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        model = body["model"]
        parallel = "Asia/Tokyo" in body["messages"][0]["content"]
        step = self.behaviour[model]
        if isinstance(step, Exception):
            raise step
        if isinstance(step, int):
            return httpx.Response(step, json={"error": "nope"})
        return step(parallel)


def run_probe(cfg: Config, targets: list[tuple[str, str]], fake: Fake) -> list[probe.Row]:
    import asyncio

    transport = httpx.MockTransport(fake)
    return asyncio.run(probe.run(cfg, targets, 5.0, transport))


def test_good_alias_reports_calls_args_and_parallel():
    fake = Fake(
        {"good": lambda parallel: reply([call(idx=0), call(idx=1)] if parallel else [call()])}
    )
    rows = run_probe(cfg_with(), [("gw", "good")], fake)
    row = rows[0]
    assert row.tool_calls == "yes (3/3)"
    assert row.args_valid == "yes (3/3)"
    assert row.parallel == "yes (2)"
    assert row.error == "-"
    assert len(fake.requests) == 4
    body = json.loads(fake.requests[0].content)
    assert body["tools"][0]["function"]["name"] == "get_time"
    assert body["tool_choice"] == "auto"


def test_plain_text_alias_reports_no_calls():
    fake = Fake({"plain": lambda parallel: reply(None, content="It is noon.")})
    row = run_probe(cfg_with(), [("gw", "plain")], fake)[0]
    assert row.tool_calls == "no"
    assert row.args_valid == "no"
    assert row.parallel == "no (0)"
    assert row.p50_s != "-"


def test_malformed_arguments_are_counted_invalid():
    fake = Fake({"bad": lambda parallel: reply([call(args="{not json")])})
    row = run_probe(cfg_with(), [("gw", "bad")], fake)[0]
    assert row.tool_calls == "yes (3/3)"
    assert row.args_valid == "no (0/3)"


def test_arguments_that_are_not_an_object_are_invalid():
    fake = Fake({"list": lambda parallel: reply([call(args="[1, 2]")])})
    row = run_probe(cfg_with(), [("gw", "list")], fake)[0]
    assert row.args_valid == "no (0/3)"


def test_partial_tool_use_is_partial():
    seq = iter(
        [reply([call()]), reply(None, "no tool"), reply([call()]), reply([call(), call(idx=1)])]
    )
    fake = Fake({"flaky": lambda parallel: next(seq)})
    row = run_probe(cfg_with(), [("gw", "flaky")], fake)[0]
    assert row.tool_calls == "partial (2/3)"


def test_http_error_is_reported_and_no_latency():
    fake = Fake({"down": 503})
    row = run_probe(cfg_with(), [("gw", "down")], fake)[0]
    assert row.tool_calls == "no"
    assert row.p50_s == "-"
    assert row.parallel == "error"
    assert row.error == "http 503"


def test_transport_error_is_named_without_url():
    fake = Fake({"gone": httpx.ConnectError("http://secret.host/x?token=abc")})
    row = run_probe(cfg_with(), [("gw", "gone")], fake)[0]
    assert row.error == "ConnectError"
    assert "secret" not in probe.markdown([row])


def test_key_is_sent_from_env_and_not_printed(monkeypatch, capsys):
    monkeypatch.setenv("PROBE_TEST_KEY", "sk-test-123")
    cfg = Config(
        llm={
            "default_provider": "gw",
            "providers": {
                "gw": {"base_url": "http://gateway.test/v1", "api_key_env": "PROBE_TEST_KEY"}
            },
        }
    )
    fake = Fake({"m": lambda parallel: reply([call()])})
    rows = run_probe(cfg, [("gw", "m")], fake)
    assert fake.requests[0].headers["authorization"] == "Bearer sk-test-123"
    assert "sk-test-123" not in probe.markdown(rows)
    assert "sk-test-123" not in capsys.readouterr().out


def test_aliases_come_from_config_tasks_and_fallbacks():
    cfg = cfg_with(
        triage={"model": "fast", "reasoning_effort": "none"},
        answer={"model": "utubot", "provider": "gw", "fallback": ["local:llama3.2:3b"]},
    )
    targets = probe.aliases_from_config(cfg)
    assert ("gw", "fast") in targets
    assert ("gw", "utubot") in targets
    assert ("local", "llama3.2:3b") in targets
    assert len(targets) == len(set(targets))


def test_targets_name_provider_prefix():
    cfg = cfg_with()
    assert probe.alias_targets(cfg, ["local:m1", "m2"]) == [("local", "m1"), ("gw", "m2")]


def test_markdown_table_shape():
    row = probe.Row("utubot", "gw", "yes (3/3)", "yes (3/3)", "yes (2)", "0.84", "-")
    lines = probe.markdown([row]).splitlines()
    assert lines[0].startswith("| alias |")
    assert lines[1].count("|") == lines[0].count("|")
    assert lines[2] == "| utubot | gw | yes (3/3) | yes (3/3) | yes (2) | 0.84 | - |"


def test_main_without_aliases_exits_2(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.toml"
    path.write_text('[llm]\ndefault_provider = "gw"\n')
    assert probe.main(["--config", str(path)]) == 2
    assert "no aliases" in capsys.readouterr().err


def test_wrong_tool_name_is_not_counted():
    fake = Fake({"m": lambda parallel: reply([call(name="other")])})
    row = run_probe(cfg_with(), [("gw", "m")], fake)[0]
    assert row.tool_calls == "no"
