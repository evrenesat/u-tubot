"""The intent gate (`intentgate.py`): accidental or partial voice input is held, with no task, no model answer and no speech."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from tests.test_research import GOOD, World, finished
from tests.test_screens import PLAYER, tv
from tests.wa_helpers import VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot import intentgate
from utubot.config import IntentConfig
from utubot.intentgate import ACCIDENTAL, CLEAR, UNCLEAR, Verdict, rules

CASES = json.loads((Path(__file__).parent / "fixtures" / "intent_cases.json").read_text())


class FakeJudge:
    """Stands in for the fast-tier call: scripted answers, a count, and optional failures."""

    def __init__(self, monkeypatch, env, answer=None, error=None, delay=0.0):
        self.answer = answer
        self.error = error
        self.delay = delay
        self.calls: list[list[dict]] = []
        monkeypatch.setattr(env.svc.llm, "chat_json", self.chat_json)

    async def chat_json(self, task, messages, **kwargs):
        self.calls.append(messages)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.answer if self.answer is not None else {"clear": True, "why": "ok"}


@pytest.fixture
def judge(env, monkeypatch):
    return FakeJudge(monkeypatch, env)


@pytest.fixture
def research_world(env, monkeypatch):
    return World(env, monkeypatch)


def model_answer() -> str:
    return json.dumps(GOOD)


async def voice(env, text, **extra):
    return await env.client.post(
        "/v1/me/research", json={"question": text, "mode": "auto", "source": "voice", **extra}
    )


def tasks(env) -> int:
    return int(env.svc.db.one("SELECT COUNT(*) AS n FROM research_tasks")["n"])


def test_rules_decide_filler_and_the_wake_phrase_alone():
    cfg_intent = IntentConfig()
    for text in [
        "",
        "   ",
        "hey jarvis",
        "Jarvis",
        "ok jarvis",
        "thank you",
        "Thanks for watching",
        "you",
        "bye",
    ]:
        verdict = rules(text, cfg_intent)
        assert verdict is not None and verdict.kind == ACCIDENTAL, text


def test_rules_hold_short_fragments_and_clear_question_starts():
    cfg_intent = IntentConfig()
    assert rules("the weather", cfg_intent) == Verdict(UNCLEAR, "short")
    assert rules("my friend", cfg_intent) == Verdict(UNCLEAR, "short")
    assert rules("my friend and", cfg_intent) is None
    assert rules("play it", cfg_intent) == Verdict(CLEAR, "question-start")
    assert rules("who is", cfg_intent) == Verdict(CLEAR, "question-start")
    assert rules("who is that?", cfg_intent) is None
    assert rules("summarize this", cfg_intent) == Verdict(CLEAR, "question-start")
    assert rules("the", cfg_intent) == Verdict(UNCLEAR, "short")


def test_long_texts_are_assumed_clear_without_a_judgement():
    assert rules(
        "so I was thinking about the way we went up the hill " * 2, IntentConfig()
    ) == Verdict(CLEAR, "long")


def test_the_fixture_is_labelled_and_the_rules_never_contradict_it():
    english = [c for c in CASES if c["lang"] == "en"]
    turkish = [c for c in CASES if c["lang"] == "tr"]
    assert len(english) == 70 and len(turkish) == 12
    assert {c["label"] for c in CASES} == {"clear", "unclear"}
    decided = 0
    for case in CASES:
        verdict = rules(case["text"], IntentConfig())
        if verdict is None:
            continue
        decided += 1
        assert verdict.clear == (case["label"] == "clear"), case
    assert decided >= 6


async def test_filler_and_wake_phrase_never_call_the_judge(env, judge, research_world):
    for text in ["thank you", "hey jarvis", "bye"]:
        res = await voice(env, text)
        assert res.status_code == 200 and res.json()["held"] is True
    assert judge.calls == []
    assert tasks(env) == 0


async def test_a_held_voice_question_creates_no_task_no_speech_and_no_model_answer(
    env, judge, research_world
):
    judge.answer = {"clear": False, "why": "fragment"}
    res = await voice(env, "so I was thinking that we")
    assert res.status_code == 200
    body = res.json()
    assert body == {"held": True, "text": "so I was thinking that we", "reason": "judge-unclear"}
    assert tasks(env) == 0
    assert research_world.calls == []
    assert research_world.speech == []


async def test_a_clear_judgement_runs_the_request(env, judge, research_world):
    judge.answer = {"clear": True, "why": "question"}
    research_world.replies = [model_answer()]
    res = await voice(env, "who is he while this plays")
    assert res.status_code == 202, res.text
    assert "held" not in res.json()
    assert tasks(env) == 1


async def test_force_skips_the_gate(env, judge, research_world):
    research_world.replies = [model_answer()]
    res = await voice(env, "the weather", force=True)
    assert res.status_code == 202, res.text
    assert judge.calls == []
    assert tasks(env) == 1


async def test_typed_text_is_never_gated(env, judge, research_world):
    research_world.replies = [model_answer()]
    res = await env.client.post(
        "/v1/me/research", json={"question": "the weather", "mode": "auto", "source": "text"}
    )
    assert res.status_code == 202, res.text
    res = await env.client.post("/v1/me/research", json={"question": "thank you", "mode": "auto"})
    assert res.status_code == 202, res.text
    assert judge.calls == []


async def test_a_judge_timeout_proceeds_as_clear_and_is_counted(env, monkeypatch, research_world):
    env.svc.cfg.intent.judge_timeout_s = 0.05
    FakeJudge(monkeypatch, env, delay=1.0)
    research_world.replies = [model_answer()]
    res = await voice(env, "the weather in the hills")
    assert res.status_code == 202, res.text
    counts = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert counts == {(CLEAR, "judge-timeout"): 1}


async def test_a_judge_error_proceeds_as_clear_and_is_counted(env, monkeypatch, research_world):
    FakeJudge(monkeypatch, env, error=RuntimeError("the model is down"))
    research_world.replies = [model_answer()]
    res = await voice(env, "the weather in the hills")
    assert res.status_code == 202, res.text
    assert {(c["kind"], c["reason"]) for c in env.svc.intent.counts()} == {(CLEAR, "judge-error")}


async def test_a_malformed_judge_answer_counts_as_clear(env, monkeypatch, research_world):
    FakeJudge(monkeypatch, env, answer={"why": "no verdict"})
    research_world.replies = [model_answer()]
    res = await voice(env, "the weather in the hills")
    assert res.status_code == 202, res.text


async def test_the_judge_sees_the_screen_kind_and_title_and_the_text_only(
    env, judge, research_world
):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={**PLAYER, "title": "A Film"})
    research_world.replies = [model_answer()]
    await voice(env, "who is he while this plays")
    payload = json.loads(judge.calls[0][1]["content"])
    assert payload == {"text": "who is he while this plays", "screen": "player", "title": "A Film"}


async def test_a_disabled_gate_never_holds(env, judge, research_world):
    env.svc.cfg.intent.enabled = False
    research_world.replies = [model_answer()]
    res = await voice(env, "thank you")
    assert res.status_code == 202, res.text
    assert judge.calls == []


async def test_the_listen_source_is_gated_too(env, judge, research_world):
    res = await env.client.post("/v1/me/research", json={"question": "bye", "source": "listen"})
    assert res.status_code == 200 and res.json()["held"] is True


async def test_verdict_counters_by_day_kind_and_reason_and_no_text(
    env, judge, research_world, caplog
):
    await voice(env, "bye")
    await voice(env, "thank you")
    judge.answer = {"clear": False, "why": "stray"}
    await voice(env, "and about the")
    rows = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert rows == {(ACCIDENTAL, "filler"): 2, (UNCLEAR, "judge-unclear"): 1}
    assert all("and about" not in r.message for r in caplog.records)


async def test_the_status_page_shows_the_counters(env, judge, research_world):
    await voice(env, "bye")
    res = await env.client.get("/v1/admin/status")
    assert res.status_code == 200
    assert res.json()["intent"][0]["reason"] == "filler"


async def test_a_watch_along_question_is_gated_and_a_command_is_not(env, stage, monkeypatch):  # noqa: F811
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen")
    await stage.play(40)
    judge = FakeJudge(monkeypatch, env, answer={"clear": False, "why": "fragment"})
    calls_before = len(judge.calls)
    res = await env.client.post(
        "/v1/me/watch/ask", json={"text": "and then the other one with the", "source": "voice"}
    )
    assert res.status_code == 200 and res.json()["held"] is True
    assert len(judge.calls) == calls_before + 1
    res = await env.client.post("/v1/me/watch/ask", json={"text": "quiet", "source": "voice"})
    assert res.status_code in (200, 202), res.text
    assert res.json().get("held") is None
    assert len(judge.calls) == calls_before + 1


async def test_a_watch_along_held_question_creates_no_utterance(env, stage, monkeypatch):  # noqa: F811
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen")
    await stage.play(40)
    FakeJudge(monkeypatch, env, answer={"clear": False, "why": "fragment"})
    utterances = env.svc.db.one("SELECT COUNT(*) AS n FROM utterances")["n"]
    res = await env.client.post(
        "/v1/me/watch/ask", json={"text": "and then the", "source": "voice"}
    )
    assert res.json()["held"] is True
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM utterances")["n"] == utterances
    assert tasks(env) == 0


async def test_held_by_gate_passes_typed_and_forced_requests_through(env, judge):
    assert await intentgate.held_by_gate(env.svc, "owner", {"source": "text"}, "bye", None) is None
    assert (
        await intentgate.held_by_gate(
            env.svc, "owner", {"source": "voice", "force": True}, "bye", None
        )
        is None
    )
    assert judge.calls == []


async def test_the_judge_timeout_is_a_timeout_error_not_the_outage_path(env, monkeypatch):
    monkeypatch.setattr(env.svc.llm, "chat_json", lambda *a, **k: asyncio.sleep(10))
    env.svc.cfg.intent.judge_timeout_s = 0.01
    verdict = await env.svc.intent.judge("the weather in the hills")
    assert verdict.clear and verdict.reason == "judge-timeout"


async def test_the_judge_prompt_gives_eight_examples_of_each_kind(env, judge, research_world):
    await voice(env, "the weather in the hills")
    system = judge.calls[0][0]["content"]
    assert system.count('\n- "') == 16
    assert "Clear (8 examples)" in system and "Unclear (8 examples)" in system


async def test_a_blank_voice_turn_is_refused_before_the_gate_and_creates_nothing(
    env, judge, research_world
):
    for blank in ["", "   ", "\n\t"]:
        res = await voice(env, blank)
        assert res.status_code == 400 and res.json() == {"error": "no question"}
    assert judge.calls == [] and tasks(env) == 0
    assert research_world.calls == [] and research_world.speech == []


async def test_a_blank_typed_question_is_refused_unless_default_question_is_set(
    env, judge, research_world
):
    res = await env.client.post("/v1/me/research", json={"question": " ", "mode": "auto"})
    assert res.status_code == 400 and res.json() == {"error": "no question"}
    assert tasks(env) == 0
    ok = await env.client.post(
        "/v1/me/research", json={"question": "", "default_question": True, "mode": "auto"}
    )
    assert ok.status_code == 202
    view = await finished(env, ok.json()["id"])
    assert view["question"] == "What am I seeing?"
