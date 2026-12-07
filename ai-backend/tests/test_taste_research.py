"""The taste brief through the research service: present for a taste question, absent for a factual one, and absent when
the writer's routed chain names a cloud alias. Synthetic fixtures and a mock model only; nothing leaves the test."""

from __future__ import annotations

import json

from tests.test_research import ask, finished, world  # noqa: F401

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
