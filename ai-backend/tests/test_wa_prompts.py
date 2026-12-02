"""The prompt rewrite: trait steps, the question check on remarks, the language rule and the tail of a decision."""

from __future__ import annotations

import json

from tests.wa_helpers import HIGH, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.watchalong.prompts import (
    RULES,
    TRAIT_STEPS,
    render_traits,
    trait_step,
)
from utubot.watchalong.session import asks_question

QUESTION = json.dumps(
    {
        "interest": 0.99,
        "say": "Who built the bridge?",
        "note": "q",
        "research": None,
        "fact_check": None,
    }
)


def test_each_trait_has_five_steps_chosen_by_value():
    assert [trait_step(v) for v in (0, 20, 21, 40, 41, 60, 61, 80, 81, 100)] == [
        0,
        0,
        1,
        1,
        2,
        2,
        3,
        3,
        4,
        4,
    ]
    for steps in TRAIT_STEPS.values():
        assert len(steps) == 5 and len(set(steps)) == 5


def test_a_trait_renders_the_sentence_of_its_step_and_nothing_else_is_guessed():
    text = render_traits({"humor": 0, "skepticism": 100, "warmth": 60, "formality": 41})
    assert TRAIT_STEPS["humor"][0] in text
    assert TRAIT_STEPS["skepticism"][4] in text
    assert TRAIT_STEPS["warmth"][2] in text
    assert TRAIT_STEPS["formality"][2] in text


def test_the_rules_forbid_questions_picture_talk_and_guessing_the_future():
    assert "question mark" in RULES and "describe the picture" in RULES.lower()
    assert "later in the video" in RULES and "Silence is a good answer" in RULES


def test_a_remark_that_ends_in_a_question_is_detected():
    assert asks_question({"say": "Who built the bridge?"})
    assert not asks_question({"say": "The bridge opened in 1973."})
    assert not asks_question({"say": ""})


async def test_a_question_remark_is_repaired_once_and_then_a_statement_is_spoken(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [QUESTION, HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    decisions = stage.script.of("decision")
    assert len(decisions) == 2
    assert "question mark" in decisions[1].text
    released = [i for i in (await stage.events())["items"] if i["state"] == "released"]
    assert [i["text"] for i in released] == ["That is a bold claim about bridges."]


async def test_a_question_that_comes_back_twice_is_held_back_with_the_reason_question(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [QUESTION]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    assert len(stage.script.of("decision")) >= 2
    items = (await stage.events())["items"]
    remarks = [i for i in items if i["kind"] == "remark"]
    assert remarks and {(i["state"], i["drop_reason"]) for i in remarks} == {
        ("dropped", "question")
    }
    assert stage.voice.spoken == []


async def test_the_decision_tail_holds_the_language_and_the_viewers_questions(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(20)
    await env.client.post(
        "/v1/me/watch/ask", json={"text": "Who is the man with the hat?", "source": "text"}
    )
    await stage.wa.settle()
    await stage.play(140)
    texts = [c.text for c in stage.script.of("decision")]
    assert any("The viewer's recent questions: Who is the man with the hat?" in t for t in texts)
    assert all("language with code en" in t for t in texts)


async def test_auto_language_is_the_default_and_a_code_is_used_as_it_is(env, stage):
    assert (await env.client.get("/v1/me/personas")).json()["items"][0]["language"] == "auto"
    session = await stage.start(depth="listen", strategy="live")
    assert session["state"] == "watching"
    assert stage.session().language() == "en"
    await env.client.put("/v1/me/personas/mira", json={"language": "tr"})
    await stage.play(10)
    assert stage.session().language() == "tr"
    assert "Speak in the language with code tr." in stage.session().prefix.system


async def test_a_persona_language_must_be_auto_or_a_code(env):
    ok = await env.client.put("/v1/me/personas/mira", json={"language": "auto"})
    assert ok.status_code == 200
    bad = await env.client.put("/v1/me/personas/mira", json={"language": "english please"})
    assert bad.status_code == 400


async def test_the_voice_list_reports_the_languages_the_speech_can_say(env):
    body = (await env.client.get("/v1/me/personas")).json()
    assert body["voice_languages"] == ["en"]
    voices = (await env.client.get("/v1/me/voices")).json()
    assert all(v["languages"] == ["en"] for v in voices["items"])
