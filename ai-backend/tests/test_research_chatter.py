"""Phone research: the user's words lead. A remark that is not a question is acknowledged in one sentence with no model
call; the transcript is cleaned (repeats, trailing dots, filler, cut-off words); the screen is used only when the question
refers to it."""

from __future__ import annotations

import json

import pytest

from tests.test_research import ask, finished, speech_ready, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot import research
from utubot.config import ResearchConfig
from utubot.research import (
    CHATTER_ANSWER,
    CHATTER_RULE,
    SCREEN_BACKGROUND_RULE,
    WRITE_SYSTEM,
    clean_question,
    is_asr_loop,
    is_chatter,
    refers_to_screen,
)

LOOP = "I'm just testing, I'm just testing, I'm just test..."
FILM = {
    "screen": "film",
    "film": {"id": "imdb:tt2", "name": "Blade Runner 2099"},
    "title": "Blade Runner 2099",
    "position_s": 73.4,
}


@pytest.mark.parametrize(
    "text,expected",
    [
        (LOOP, "I'm just testing"),
        ("I'm just testing", "I'm just testing"),
        ("um okay so who plays him", "who plays him"),
        ("uh, what is the capital of France", "what is the capital of France"),
        ("what is the capital of France", "what is the capital of France"),
        ("hello there hello there hello there", "hello there"),
        ("who plays the the the the captain", "who plays the the the the captain"),
        ("who plays him, who plays him, who plays him", "who plays him"),
        ("tell me about the bri", "tell me about the bri"),
        ("tell me about the bridge bri", "tell me about the bridge"),
        ("Ask me anything...", "Ask me anything"),
        ("two copies: hi there hi there", "two copies: hi there hi there"),
    ],
)
def test_the_transcript_is_cleaned_before_anything_else(text, expected):
    assert clean_question(text) == expected


def test_a_transcript_made_only_of_one_repeated_phrase_is_an_asr_loop():
    assert is_asr_loop(LOOP)
    assert is_asr_loop("hello there hello there hello there")
    assert not is_asr_loop("hello hello hello")
    assert not is_asr_loop("who plays him")
    assert not is_asr_loop("who plays him, who plays him")
    assert not is_asr_loop("what is the capital of France")


@pytest.mark.parametrize(
    "question,expected",
    [
        ("who plays him", True),
        ("what is this scene", True),
        ("what am I watching", True),
        ("what is the capital of France", False),
        ("how do I descale a kettle", False),
        ("Bu kim?", True),
        ("bu film ne", True),
        ("Fransa'nın başkenti neresi", False),
    ],
)
def test_a_question_refers_to_the_screen_only_by_its_words(question, expected):
    assert refers_to_screen(question) is expected


def test_chatter_is_matched_as_a_whole_text_of_phrases():
    phrases = ResearchConfig().chatter_phrases
    assert is_chatter(LOOP, phrases)
    assert is_chatter("hello, can you hear me", phrases)
    assert is_chatter("Okay, hi", phrases)
    assert not is_chatter("hello who plays him", phrases)
    assert not is_chatter("", phrases)


def test_the_default_chatter_list_has_the_owner_phrases():
    phrases = ResearchConfig().chatter_phrases
    for phrase in (
        "testing",
        "test",
        "hello",
        "hi",
        "hey",
        "can you hear me",
        "are you there",
        "one two three",
        "okay",
    ):
        assert phrase in phrases


def test_the_writer_prompt_carries_the_background_and_chatter_rules():
    assert SCREEN_BACKGROUND_RULE in WRITE_SYSTEM
    assert CHATTER_RULE in WRITE_SYSTEM
    assert "Answer exactly what the user said, in their language." in WRITE_SYSTEM
    assert "Never describe the screen unless asked." in WRITE_SYSTEM
    assert CHATTER_ANSWER in WRITE_SYSTEM


async def test_a_test_remark_with_a_film_on_screen_gets_one_sentence_and_no_search(env, world):  # noqa: F811
    await env.client.post("/v1/device/screen", json=FILM)
    accepted = await ask(env, LOOP)
    view = await finished(env, accepted["id"])
    assert view["status"] == "done"
    assert view["answer"]["spoken"] == CHATTER_ANSWER
    assert view["answer"]["blocks"] == [{"type": "text", "markdown": CHATTER_ANSWER}]
    assert world.kinds() == []
    assert not [u for u in world.requests if "/search" in u]
    assert view["question"] == "I'm just testing"
    assert view["steps"][0]["text"].startswith("Asked: \"I'm just testing")


async def test_a_loop_transcript_is_stored_cleaned_with_its_raw_text_and_marked(env, world):  # noqa: F811
    accepted = await ask(env, LOOP)
    assert accepted["mode"] == "accurate"
    view = await finished(env, accepted["id"])
    assert view["question"] == "I'm just testing"
    row = env.svc.research.db.one(
        "SELECT raw_question, asr_loop FROM research_tasks WHERE id=?", [int(accepted["id"])]
    )
    assert row["raw_question"] == LOOP and row["asr_loop"] == 1


async def test_a_chatter_phrase_short_circuits_before_any_model_call(env, world, monkeypatch):  # noqa: F811
    calls = []

    async def spy(task, messages, **kwargs):
        calls.append(messages)
        return "x"

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    view = await finished(env, (await ask(env, "hello"))["id"])
    assert view["answer"]["spoken"] == CHATTER_ANSWER and calls == []


async def test_a_remark_gets_its_levels_and_its_spoken_sentence_read_by_the_server(env, world):  # noqa: F811
    view = await finished(env, (await ask(env, "hello"))["id"])
    assert view["answer"]["spoken_levels"]["short"] == CHATTER_ANSWER
    spoken_view = await speech_ready(env, int(view["id"]))
    assert spoken_view["speech"] == "ready"
    assert " ".join(r["input"] for r in world.speech) == CHATTER_ANSWER


async def test_a_chatter_list_from_config_is_the_one_used(env, world):  # noqa: F811
    env.svc.cfg.research.chatter_phrases = ["ping"]
    view = await finished(env, (await ask(env, "ping ping"))["id"])
    assert view["answer"]["spoken"] == CHATTER_ANSWER and world.kinds() == []
    env.svc.cfg.research.chatter_phrases = ["ping"]
    view = await finished(env, (await ask(env, "hello there"))["id"])
    assert view["answer"]["spoken"] != CHATTER_ANSWER


async def test_the_planner_query_has_no_screen_subject_for_a_question_about_the_world(env, world):  # noqa: F811
    await with_tv(env, FILM)
    world.queries = ["capital of France"]
    view = await finished(env, (await ask(env, "what is the capital of France"))["id"])
    assert view["status"] == "done"
    queries = [u for u in world.requests if "/search" in u]
    assert queries and all("Blade" not in u for u in queries)
    assert "Blade Runner" not in json.dumps(world.last_messages)


async def test_the_planner_sees_no_context_for_a_question_about_the_world(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, FILM)
    seen = []
    real = world.chat

    async def spy(task, messages, **kwargs):
        seen.append(messages)
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    await finished(env, (await ask(env, "how do I descale a kettle"))["id"])
    planner = [m for m in seen if m[0]["content"].startswith("You write web search")]
    assert planner and "Blade Runner" not in json.dumps(planner[0])
    assert "Context:" not in planner[0][1]["content"]


async def test_the_planner_gets_the_screen_for_a_question_that_refers_to_it(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    await with_tv(env, FILM)
    seen = []
    real = world.chat

    async def spy(task, messages, **kwargs):
        seen.append(messages)
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    world.queries = ["Blade Runner 2099 who plays him"]
    await finished(env, (await ask(env, "who plays him"))["id"])
    planner = [m for m in seen if m[0]["content"].startswith("You write web search")]
    assert "Blade Runner 2099" in planner[0][1]["content"]


async def test_no_search_need_means_no_search_and_no_screen_fallback(env, world):  # noqa: F811
    await with_tv(env, FILM)
    world.queries = []
    view = await finished(env, (await ask(env, "what is the capital of France"))["id"])
    assert view["status"] == "done"
    assert not [u for u in world.requests if "/search" in u]
    assert research.NO_SEARCH_NEEDED_TEXT in [s["text"] for s in view["steps"]]


async def test_who_plays_him_with_a_film_on_screen_uses_the_screen_subject(env, world):  # noqa: F811
    await with_tv(env, FILM)
    world.queries = ["Blade Runner 2099 cast"]
    await finished(env, (await ask(env, "who plays him"))["id"])
    queries = [u for u in world.requests if "/search" in u and "categories=general" in u]
    assert queries


async def test_what_am_i_watching_uses_the_screen(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, FILM)
    seen = []
    real = world.chat

    async def spy(task, messages, **kwargs):
        seen.append(messages)
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    world.queries = ["Blade Runner 2099 episode plot"]
    await finished(env, (await ask(env, "what am I watching"))["id"])
    planner = [m for m in seen if m[0]["content"].startswith("You write web search")]
    writer = [m for m in seen if m[0]["content"].startswith("You answer a viewer")]
    assert "Blade Runner 2099" in planner[0][1]["content"]
    assert "Blade Runner 2099" in writer[0][1]["content"]


async def test_a_turkish_question_about_the_world_is_answered_without_the_screen(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    await with_tv(env, FILM)
    seen = []
    real = world.chat

    async def spy(task, messages, **kwargs):
        seen.append(messages)
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    await finished(env, (await ask(env, "Fransa'nın başkenti neresi"))["id"])
    planner = [m for m in seen if m[0]["content"].startswith("You write web search")]
    assert planner and "Blade Runner" not in json.dumps(planner[0])
    writer = [m for m in seen if m[0]["content"].startswith("You answer a viewer")]
    assert writer and "Context:" not in writer[0][1]["content"]


async def test_a_turkish_question_about_the_screen_uses_the_screen(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, FILM)
    seen = []
    real = world.chat

    async def spy(task, messages, **kwargs):
        seen.append(messages)
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    await finished(env, (await ask(env, "bu kim?"))["id"])
    writer = [m for m in seen if m[0]["content"].startswith("You answer a viewer")]
    assert writer and "Blade Runner 2099" in writer[0][1]["content"]
