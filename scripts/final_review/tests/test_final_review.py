"""The final reviewer: its request, its retries on a large diff and its no-verdict report (utubot-final-review)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
LOADER = importlib.machinery.SourceFileLoader("final_review", str(HERE / "utubot-final-review"))
SPEC = importlib.util.spec_from_loader("final_review", LOADER)
final_review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(final_review)

PULL = {
    "title": "Big change",
    "head": {"ref": "feat/x"},
    "base": {"ref": "main"},
    "body": "Does the thing.",
}
VERDICT = "VERDICT: APPROVE\n- nothing found"


def make_diff(files: int, lines_per_file: int = 60) -> str:
    parts = []
    for index in range(files):
        parts.append(
            f"diff --git a/file{index}.py b/file{index}.py\n--- a/file{index}.py\n+++ b/file{index}.py\n"
        )
        parts.append(f"@@ -1,{lines_per_file} +1,{lines_per_file} @@\n")
        parts.extend(f"+line {row} of file {index}\n" for row in range(lines_per_file))
    return "".join(parts)


def reply(text: str, finish: str = "stop", completion: int = 100) -> dict:
    return {
        "choices": [{"message": {"content": text}, "finish_reason": finish}],
        "usage": {
            "prompt_tokens": 40_000,
            "completion_tokens": completion,
            "total_tokens": 40_000 + completion,
        },
    }


@pytest.fixture
def forge(monkeypatch):
    monkeypatch.setattr(final_review, "skill_text", lambda: "SKILL")
    state = {"diff": make_diff(3)}

    def fake_get(path: str, accept: str = "application/json") -> str:
        return state["diff"] if path.endswith(".diff") else json.dumps(PULL)

    monkeypatch.setattr(final_review, "forge_get", fake_get)
    return state


@pytest.fixture
def modelgate(monkeypatch):
    state: dict = {"calls": [], "replies": []}

    def fake_ask(body: dict) -> dict:
        state["calls"].append(body)
        return state["replies"].pop(0) if state["replies"] else reply(VERDICT)

    monkeypatch.setattr(final_review, "ask", fake_ask)
    return state


def prompt_of(call: dict) -> str:
    return call["messages"][1]["content"]


def test_the_request_has_reasoning_off_and_the_larger_answer_cap(forge, modelgate):
    final_review.review("evrenesat/u-tubot", 723)
    call = modelgate["calls"][0]
    assert call["model"] == final_review.MODEL_ALIAS
    assert call["reasoning_effort"] == "none"
    assert call["max_tokens"] == 24_000 > 16_000
    assert "SKILL" in call["messages"][0]["content"]
    prompt = prompt_of(call)
    assert prompt.startswith("Pull request evrenesat/u-tubot#723: Big change")
    assert "Branch feat/x into main." in prompt
    assert "Does the thing." in prompt


def test_a_verdict_on_the_first_answer_sends_one_request(forge, modelgate):
    modelgate["replies"] = [reply("VERDICT: CHANGES\n- major: x")]
    assert final_review.review("evrenesat/u-tubot", 723).startswith("VERDICT: CHANGES")
    assert len(modelgate["calls"]) == 1


def test_an_empty_answer_is_retried_once_on_a_smaller_diff(forge, modelgate):
    forge["diff"] = make_diff(200)
    modelgate["replies"] = [reply("", "length", 24_000), reply(VERDICT)]
    assert final_review.review("evrenesat/u-tubot", 723) == VERDICT
    first, second = (prompt_of(call) for call in modelgate["calls"])
    assert len(second) < len(first)
    assert len(second) <= final_review.RETRY_DIFF_MAX_CHARS
    assert "carried no verdict" in second
    assert "carried no verdict" not in first


def test_cut_at_file_stops_on_a_file_header():
    diff = make_diff(50)
    shown = final_review.cut_at_file(diff, 5_000)
    assert 0 < len(shown) <= 5_000
    assert diff[len(shown) :].startswith("diff --git ")
    assert final_review.file_count(shown) < final_review.file_count(diff)
    assert final_review.cut_at_file(diff, len(diff) + 10) == diff


def test_file_count_ignores_the_header_text_inside_a_file():
    diff = make_diff(2) + "+diff --git a/patch.txt b/patch.txt\n"
    assert final_review.file_count(diff) == 2
    assert final_review.file_count(make_diff(1)) == 1


def test_a_file_larger_than_the_window_is_cut_straight_at_the_limit():
    huge = "diff --git a/big.json b/big.json\n" + '+{"key": "value"}\n' * 60_000
    shown = final_review.cut_at_file(huge + make_diff(3), 100_000)
    assert len(shown) == 100_000
    assert final_review.file_count(shown) == 1


def test_a_diff_over_the_window_is_cut_and_said_so(forge, modelgate):
    forge["diff"] = make_diff(200)
    final_review.review("evrenesat/u-tubot", 723)
    prompt = prompt_of(modelgate["calls"][0])
    shown = final_review.cut_at_file(forge["diff"], final_review.DIFF_MAX_CHARS)
    assert shown in prompt
    assert "The diff above is partial" in prompt


def test_a_missing_verdict_reports_the_finish_reason_and_the_tokens(forge, modelgate, capsys):
    modelgate["replies"] = [reply("", "length", 24_000), reply("", "length", 24_000)]
    with pytest.raises(SystemExit) as exit_info:
        final_review.review("evrenesat/u-tubot", 723)
    message = str(exit_info.value)
    assert "the reviewer gave no verdict" in message
    assert "finish_reason=length" in message
    assert "completion_tokens=24000" in message
    assert len(modelgate["calls"]) == 2
    logged = capsys.readouterr().err
    assert logged.count("final-review: attempt") == 2
    assert "finish_reason=length" in logged and "answer_chars=0" in logged
