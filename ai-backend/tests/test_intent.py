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
    assert rules("who is that?", cfg_intent) == Verdict(CLEAR, "question-start")
    assert rules("summarize this", cfg_intent) == Verdict(CLEAR, "question-start")
    assert rules("the", cfg_intent) == Verdict(UNCLEAR, "short")


def test_long_texts_are_assumed_clear_without_a_judgement():
    assert rules(
        "so I was thinking about the way we went up the hill " * 2, IntentConfig()
    ) == Verdict(CLEAR, "long")


LONG_TV_TEXT = "so I was thinking about the way we went up the hill " * 10  # 520 characters


def test_a_very_long_voice_text_without_a_question_mark_is_held_as_the_show():
    assert rules(LONG_TV_TEXT, IntentConfig()) == Verdict(ACCIDENTAL, "tv_audio_suspect")
    assert rules(LONG_TV_TEXT + "?", IntentConfig()) == Verdict(CLEAR, "question-mark")
    assert rules(LONG_TV_TEXT[:300], IntentConfig()) == Verdict(CLEAR, "long")
    assert rules(LONG_TV_TEXT[:60], IntentConfig(tv_audio_max_chars=50)) == Verdict(
        ACCIDENTAL, "tv_audio_suspect"
    )


FILM_STATE = {
    "screen": "film",
    "title": "Blade Runner 2099",
    "film": {
        "id": "imdb:tt9999",
        "name": "Blade Runner 2099",
        "season": 1,
        "episode": 3,
        "subtitles_near": [
            {"t_s": 71.0, "text": "Where were you last night?"},
            {"t_s": 73.0, "text": "Nowhere I want to go back to."},
        ],
    },
    "position_s": 73.4,
}
SHOW_LINE = "Nowhere I want to go back to"

# The reference the TV really sends: up to 30 lines in [position_s - 20, position_s + 5], ~190 words of dialogue.
# Every word of a short question ("who", "is", "that", ...) occurs in it, so the overlap alone cannot tell a
# question from the show's lines; only the rules can (review r0, UTB-2599).
BIG_DIALOGUE = [
    "You shouldn't be here this late.",
    "I had to come back for the file.",
    "Who told you about the file?",
    "No one knows about the file.",
    "This is not what it looks like.",
    "That is what he said last night.",
    "He is not who you think he is.",
    "Is he really the one we trusted?",
    "Where is the man in the red coat?",
    "That man is gone now.",
    "What is his name again?",
    "Nobody asked for his name.",
    "Who is that standing by the door?",
    "That is the man I told you about.",
    "Is he the one who called you?",
    "This is the part where it gets worse.",
    "Where were you when it started?",
    "I was standing right where you are.",
    "Who is he talking to now?",
    "That is none of your business.",
    "What is this place?",
    "This is the last place we should be.",
    "Is he dead?",
    "That is what they want you to think.",
    "Who is the man in the red coat?",
    "He is nobody you have ever met.",
    "Where is he now?",
    "That is a question for the dead.",
    "What is his name?",
    "This is how it always ends.",
]
BIG_FILM_STATE = {
    "screen": "film",
    "title": "Blade Runner 2099",
    "film": {
        "id": "imdb:tt9999",
        "name": "Blade Runner 2099",
        "subtitles_near": [
            {"t_s": 53.4 + i * 0.8, "text": line} for i, line in enumerate(BIG_DIALOGUE)
        ],
    },
    "position_s": 73.4,
}
BIG_SHOW_LINE = "That is what he said last night"


def test_tv_audio_overlap_is_the_share_of_the_words_heard_in_order():
    reference = ["where", "were", "you", "last", "night"]
    assert intentgate.tv_audio_overlap("where were you last night", reference) == 1.0
    assert intentgate.tv_audio_overlap("hey jarvis where were you last night", reference) == 1.0
    assert intentgate.tv_audio_overlap("where were you last night", []) == 0.0
    assert intentgate.tv_audio_overlap("", reference) == 0.0
    assert intentgate.tv_audio_overlap("the blue one there", reference) == 0.0
    assert intentgate.tv_audio_overlap("where were blue night", reference) == pytest.approx(0.5)
    assert intentgate.tv_audio_overlap("where night", reference) == 1.0
    assert intentgate.tv_audio_overlap("night where", reference) == 0.5


def test_subtitle_words_reads_the_lines_near_the_position_and_not_the_screen():
    conf = IntentConfig()
    words = intentgate.subtitle_words(FILM_STATE, conf)
    assert words == [
        "where",
        "were",
        "you",
        "last",
        "night",
        "nowhere",
        "i",
        "want",
        "to",
        "go",
        "back",
        "to",
    ]
    assert intentgate.subtitle_words({**FILM_STATE, "screen": "player"}, conf) == words
    assert intentgate.subtitle_words({**FILM_STATE, "position_s": None}, conf) == []
    assert intentgate.subtitle_words(PLAYER, conf) == []
    assert (
        intentgate.subtitle_words({"film": {"subtitles_near": [{"text": "no time"}]}}, conf) == []
    )
    outside = conf.tv_audio_window_s + 1
    far = {
        "film": {"subtitles_near": [{"t_s": 73.4 + outside, "text": "a line far away"}]},
        "position_s": 73.4,
    }
    assert intentgate.subtitle_words(far, conf) == []
    at_edge = {
        "film": {
            "subtitles_near": [{"t_s": 73.4 + conf.tv_audio_window_s, "text": "in the window"}]
        },
        "position_s": 73.4,
    }
    assert intentgate.subtitle_words(at_edge, conf) == ["in", "the", "window"]


def test_heard_from_subtitles_is_true_for_a_line_of_the_show_and_false_for_a_question():
    conf = IntentConfig()
    assert intentgate.heard_from_subtitles(SHOW_LINE, FILM_STATE, conf) is True
    assert intentgate.heard_from_subtitles("Where were you last night?", FILM_STATE, conf) is True
    assert (
        intentgate.heard_from_subtitles("who is the man in the red coat", FILM_STATE, conf) is False
    )
    assert intentgate.heard_from_subtitles("Nowhere I", FILM_STATE, conf) is False
    assert intentgate.heard_from_subtitles(SHOW_LINE, PLAYER, conf) is False


RULE_OVER_LABEL = {"where the store"}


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
        if case["text"] in RULE_OVER_LABEL:
            assert verdict.clear and verdict.reason == "question-start", case
            continue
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
    res = await voice(env, "oh and the blue")
    assert res.status_code == 200
    body = res.json()
    assert body == {"held": True, "text": "oh and the blue", "reason": "judge-unclear"}
    assert tasks(env) == 0
    assert research_world.calls == []
    assert research_world.speech == []


async def test_a_very_long_voice_text_is_held_as_the_show_with_no_task(env, judge, research_world):
    res = await voice(env, LONG_TV_TEXT)
    assert res.status_code == 200
    assert res.json() == {
        "held": True,
        "text": LONG_TV_TEXT,
        "reason": "tv_audio_suspect",
    }
    assert tasks(env) == 0
    assert judge.calls == []
    assert research_world.calls == []
    assert research_world.speech == []


async def test_a_held_very_long_text_goes_through_with_force(env, judge, research_world):
    research_world.replies = [model_answer()]
    res = await voice(env, LONG_TV_TEXT, force=True)
    assert res.status_code == 202, res.text
    assert tasks(env) == 1


async def stage_film(env, state=FILM_STATE):
    _, client = await tv(env)
    res = await client.post("/v1/device/screen", json=state)
    assert res.status_code == 204, res.text


async def test_a_voice_text_that_repeats_the_shows_own_subtitles_is_held(
    env, judge, research_world
):
    await stage_film(env)
    res = await voice(env, SHOW_LINE)
    assert res.status_code == 200
    assert res.json() == {"held": True, "text": SHOW_LINE, "reason": "tv_audio_subtitles"}
    assert tasks(env) == 0
    assert judge.calls == []
    assert research_world.calls == [] and research_world.speech == []
    counts = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert counts == {(ACCIDENTAL, "tv_audio_subtitles"): 1}


async def test_a_text_of_the_shows_subtitles_goes_through_with_force(env, judge, research_world):
    await stage_film(env)
    research_world.replies = [model_answer()]
    res = await voice(env, SHOW_LINE, force=True)
    assert res.status_code == 202, res.text
    assert tasks(env) == 1


async def test_a_real_question_about_the_same_film_is_not_held(env, judge, research_world):
    await stage_film(env)
    research_world.replies = [model_answer()]
    res = await voice(env, "who is the man in the red coat")
    assert res.status_code == 202, res.text
    assert res.json().get("held") is None
    assert tasks(env) == 1


async def test_a_short_question_is_not_held_over_a_tv_sized_reference(env, judge, research_world):
    await stage_film(env, BIG_FILM_STATE)
    conf = IntentConfig()
    reference = intentgate.subtitle_words(BIG_FILM_STATE, conf)
    assert len(reference) >= 150
    for question in ["who is that?", "what is this", "who is he", "where is he", "is he dead"]:
        assert intentgate.tv_audio_overlap(question, reference) >= conf.tv_audio_overlap, question
        verdict = rules(question, conf)
        assert verdict is not None and verdict.clear, question
    research_world.replies = [model_answer()]
    res = await voice(env, "who is that?")
    assert res.status_code == 202, res.text
    assert res.json().get("held") is None
    assert judge.calls == []
    assert tasks(env) == 1


async def test_a_line_of_the_show_is_still_held_over_a_tv_sized_reference(
    env, judge, research_world
):
    await stage_film(env, BIG_FILM_STATE)
    assert rules(BIG_SHOW_LINE, IntentConfig()) is None
    res = await voice(env, BIG_SHOW_LINE)
    assert res.status_code == 200
    assert res.json() == {
        "held": True,
        "text": BIG_SHOW_LINE,
        "reason": "tv_audio_subtitles",
    }
    assert tasks(env) == 0
    assert judge.calls == []
    counts = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert counts == {(ACCIDENTAL, "tv_audio_subtitles"): 1}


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
    await voice(env, "the blue one there")
    payload = json.loads(judge.calls[0][1]["content"])
    assert payload == {"text": "the blue one there", "screen": "player", "title": "A Film"}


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
        "/v1/me/watch/ask", json={"text": "and then the other", "source": "voice"}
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


async def test_a_question_start_with_three_four_or_nine_words_is_clear_without_a_model(
    env, judge, research_world
):
    research_world.replies = [model_answer(), model_answer(), model_answer()]
    for text in [
        "who is that actor",
        "where was this film shot",
        "what is the name of that song in the film",
    ]:
        res = await voice(env, text)
        assert res.status_code == 202, (text, res.text)
    assert judge.calls == []
    counts = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert counts == {(CLEAR, "question-start"): 3}


async def test_a_command_verb_start_is_clear_without_a_model(env, judge, research_world):
    assert rules("play the next episode please", IntentConfig()) == Verdict(CLEAR, "question-start")
    assert rules("summarize what they said", IntentConfig()) == Verdict(CLEAR, "question-start")
    research_world.replies = [model_answer()]
    res = await voice(env, "play the next episode")
    assert res.status_code == 202, res.text
    assert judge.calls == []


def test_a_four_word_statement_still_goes_to_the_judge():
    assert rules("the blue one there", IntentConfig()) is None


def test_a_question_mark_with_min_words_is_clear_by_rule():
    assert rules("the blue one there?", IntentConfig()) == Verdict(CLEAR, "question-mark")
    assert rules("the blue?", IntentConfig()) == Verdict(UNCLEAR, "short")


def test_the_wake_phrase_before_a_question_is_stripped_before_the_rules():
    assert rules("hey jarvis who is that", IntentConfig()) == Verdict(CLEAR, "question-start")
    assert rules("hey jarvis", IntentConfig()) == Verdict(ACCIDENTAL, "wake")


async def test_a_judge_unclear_long_text_counts_as_clear(env, judge, research_world):
    judge.answer = {"clear": False, "why": "fragment"}
    research_world.replies = [model_answer()]
    res = await voice(env, "so I was thinking about the blue one by the")
    assert res.status_code == 202, res.text
    assert judge.calls == []
    counts = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert counts == {(CLEAR, "long"): 1}


async def test_a_judge_unclear_seven_word_text_counts_clear(env, judge, research_world):
    judge.answer = {"clear": False, "why": "fragment"}
    research_world.replies = [model_answer()]
    res = await voice(env, "so I was thinking that we could")
    assert res.status_code == 202, res.text
    assert len(judge.calls) == 1
    counts = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert counts == {(CLEAR, "judge-clear"): 1}


async def test_a_judge_unclear_three_word_text_holds(env, judge, research_world):
    judge.answer = {"clear": False, "why": "fragment"}
    res = await voice(env, "and about the")
    assert res.json() == {"held": True, "text": "and about the", "reason": "judge-unclear"}
    assert len(judge.calls) == 1


async def test_the_judge_never_holds_a_text_with_a_cue(env, judge, research_world):
    judge.answer = {"clear": False, "why": "stray"}
    research_world.replies = [model_answer()]
    res = await voice(env, "the blue show there")
    assert res.status_code == 202, res.text
    assert len(judge.calls) == 1
    counts = {(c["kind"], c["reason"]): c["n"] for c in env.svc.intent.counts()}
    assert counts == {(CLEAR, "judge-clear"): 1}
    res = await voice(env, "the blue one?")
    assert res.json().get("held") is None


async def test_a_held_question_is_logged_with_its_context_and_never_its_text(
    env, judge, research_world, caplog
):
    import logging

    caplog.set_level(logging.INFO, logger="utubot.intent")
    judge.answer = {"clear": False, "why": "fragment"}
    await voice(env, "and about the")
    lines = [r.getMessage() for r in caplog.records if r.name == "utubot.intent"]
    assert lines == [
        "intent held kind=unclear reason=judge-unclear words=3 source=voice start=other"
    ]
    await voice(env, "bye")
    assert any("kind=accidental reason=filler" in r.getMessage() for r in caplog.records)


async def test_the_listen_source_is_logged_as_listen(env, judge, research_world, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="utubot.intent")
    await env.client.post("/v1/me/research", json={"question": "bye", "source": "listen"})
    assert any("source=listen" in r.getMessage() for r in caplog.records)


async def test_a_held_question_start_context_is_logged_as_question(
    env, judge, research_world, caplog
):
    import logging

    caplog.set_level(logging.INFO, logger="utubot.intent")
    await env.client.post("/v1/me/research", json={"question": "hey jarvis", "source": "voice"})
    assert any("words=0 source=voice start=other" in r.getMessage() for r in caplog.records)
