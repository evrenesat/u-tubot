"""The taste brief through the research service: present for a taste question, absent for a factual one, and absent when
the writer's routed chain names a cloud alias. Synthetic fixtures and a mock model only; nothing leaves the test."""

from __future__ import annotations

import json

from tests.test_research import ask, finished, with_tv, world  # noqa: F401
from utubot.config import ResearchConfig
from utubot.research import TASTE_KEY, Found, conform_language

BRIEF = "Mostly movie, genres Action and Thriller."
TASTE_HEAD = "The user's taste (their own watching, for this answer only):"


async def stored_brief(env, text=BRIEF):
    taste = env.svc.taste
    taste.db.execute(
        "INSERT INTO taste_profiles(user,computed_at,version,source_counts,profile,brief)"
        " VALUES(?,?,?,?,?,?) ON CONFLICT(user) DO UPDATE SET brief=excluded.brief",
        ["owner", 1.0, 1, "{}", json.dumps({"version": 1}), text],
    )


def write_prompt(world):  # noqa: F811
    return world.messages_of["write"][1]["content"]


async def test_a_taste_question_gets_the_brief_in_the_writer_prompt(env, world):  # noqa: F811
    await stored_brief(env)
    env.svc.taste._classes = {"default": {"worker": "local"}}
    view = await finished(env, (await ask(env, "what should I watch tonight?"))["id"])
    assert view["status"] == "done"
    assert TASTE_HEAD in write_prompt(world)
    assert BRIEF in write_prompt(world)


async def test_a_factual_question_gets_no_brief(env, world):  # noqa: F811
    await stored_brief(env)
    env.svc.taste._classes = {"default": {"worker": "local"}}
    view = await finished(env, (await ask(env, "who built this bridge?"))["id"])
    assert view["status"] == "done"
    assert TASTE_HEAD not in write_prompt(world)


async def test_a_cloud_alias_in_the_writer_chain_withholds_the_brief(env, world, monkeypatch):  # noqa: F811
    await stored_brief(env)
    env.svc.taste._classes = {"default": {"worker": "local", "cloud-model": "cloud"}}
    env.svc.cfg.research.accurate_model = "cloud-model"
    view = await finished(env, (await ask(env, "what should I watch tonight?"))["id"])
    assert view["status"] == "done"
    assert TASTE_HEAD not in write_prompt(world)


async def test_a_fallback_to_a_cloud_alias_withholds_the_brief(env, world, monkeypatch):  # noqa: F811
    await stored_brief(env)
    env.svc.taste._classes = {"default": {"worker": "local", "backup": "cloud"}}
    env.svc.cfg.llm.answer.fallback = ["backup"]
    view = await finished(env, (await ask(env, "what should I watch tonight?"))["id"])
    assert view["status"] == "done"
    assert TASTE_HEAD not in write_prompt(world)


async def test_an_answer_written_with_a_brief_is_not_reused_from_the_cache(env, world):  # noqa: F811
    await stored_brief(env)
    env.svc.taste._classes = {"default": {"worker": "local"}}
    first = await finished(env, (await ask(env, "what should I watch tonight?"))["id"])
    assert first["status"] == "done" and first["cached"] is False
    calls = len(world.calls)
    second = await finished(env, (await ask(env, "what should I watch tonight?"))["id"])
    assert second["cached"] is False and len(world.calls) > calls


def test_the_taste_flag_survives_the_language_clean_up():
    answer = {
        "spoken": "One line.",
        "blocks": [{"type": "text", "markdown": "One line."}],
        TASTE_KEY: True,
    }
    out = conform_language(answer, "en", ("en",), ResearchConfig(), Found(), "q")
    assert out[TASTE_KEY] is True


async def test_the_brief_is_not_in_any_step_text_or_log(env, world, caplog):  # noqa: F811
    await stored_brief(env)
    env.svc.taste._classes = {"default": {"worker": "local"}}
    with caplog.at_level("INFO"):
        view = await finished(env, (await ask(env, "what should I watch tonight?"))["id"])
    assert view["status"] == "done"
    steps = " ".join(step["text"] for step in view["steps"])
    assert "Using your viewing history" in steps
    assert BRIEF not in steps
    logged = " ".join(record.getMessage() for record in caplog.records)
    assert BRIEF not in logged


async def test_the_taste_question_is_the_viewers_words_not_the_rewrite(env, world):  # noqa: F811
    await stored_brief(env)
    env.svc.taste._classes = {"default": {"worker": "local"}}
    await with_tv(env)
    world.resolve_reply = json.dumps(
        {"about_screen": True, "question": "what should I watch tonight?"}
    )
    view = await finished(env, (await ask(env, "who is this?"))["id"])
    assert view["status"] == "done"
    assert TASTE_HEAD not in write_prompt(world)
