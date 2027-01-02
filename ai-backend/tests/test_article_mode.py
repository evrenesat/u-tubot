"""`article` is a research mode the API accepts, stores and echoes; it runs the Accurate pipeline on its own worker
lane at background priority with its own timeout, outside the normal `max_active` count, so it never shares an answer
with an Accurate one. Synthetic fixtures, no network."""

from __future__ import annotations

import asyncio

from tests.test_research import ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot.llm import BACKGROUND, INTERACTIVE
from utubot.research import TOO_LONG_TEXT, detect_mode

QUESTION = "Who built this bridge?"


async def test_article_mode_is_accepted_and_echoed(env, world):  # noqa: F811
    await with_tv(env)
    accepted = await ask(env, QUESTION, mode="article")
    assert accepted["mode"] == "article"
    view = await finished(env, accepted["id"])
    assert view["status"] == "done" and view["mode"] == "article"


async def test_article_runs_the_accurate_pipeline(env, world):  # noqa: F811
    await with_tv(env)
    await finished(env, (await ask(env, QUESTION, mode="accurate"))["id"])
    accurate_kinds = world.kinds()
    world.calls.clear()
    article = await finished(env, (await ask(env, QUESTION, mode="article"))["id"])
    assert article["status"] == "done"
    assert world.kinds() == accurate_kinds and "write" in world.kinds()


async def test_an_article_does_not_share_the_cache_of_an_accurate_answer(env, world):  # noqa: F811
    await with_tv(env)
    first = await finished(env, (await ask(env, QUESTION, mode="accurate"))["id"])
    calls = len(world.calls)
    assert first["cached"] is False
    second = await finished(env, (await ask(env, QUESTION, mode="article"))["id"])
    assert len(world.calls) > calls and second["cached"] is False


def test_auto_never_means_article():
    assert detect_mode("make an article of this", "auto") == ("accurate", "make an article of this")


async def test_an_unknown_mode_is_still_refused(env, world):  # noqa: F811
    bad = await env.client.post("/v1/me/research", json={"question": "q", "mode": "turbo"})
    assert (
        bad.status_code == 400
        and bad.json()["error"] == "mode must be auto, quick, accurate or article"
    )


async def test_an_article_is_not_counted_against_max_active(env, world, monkeypatch):  # noqa: F811
    env.cfg.research.max_active = 1
    original = env.svc.research.run_one

    async def hold_normal(task_id):
        row = env.svc.db.one("SELECT mode FROM research_tasks WHERE id=?", [task_id])
        if row["mode"] == "article":
            await original(task_id)
            return
        await asyncio.Event().wait()

    monkeypatch.setattr(env.svc.research, "run_one", hold_normal)
    article = await ask(env, QUESTION, mode="article")
    assert article["mode"] == "article" and article["status"] == "queued"
    accepted = await ask(env, QUESTION, mode="accurate")
    assert accepted["mode"] == "accurate" and accepted["status"] == "queued"
    refused = await env.client.post("/v1/me/research", json={"question": "q", "mode": "accurate"})
    assert refused.status_code == 429
    done = await finished(env, article["id"])
    assert done["status"] == "done"


async def test_an_article_runs_on_its_own_worker_lane(env, world, monkeypatch):  # noqa: F811
    env.cfg.research.workers = 1
    await env.svc.research.stop()
    env.svc.research.start()
    original = env.svc.research.run_one
    held = asyncio.Event()
    release = asyncio.Event()

    async def hold_normal(task_id):
        row = env.svc.db.one("SELECT mode FROM research_tasks WHERE id=?", [task_id])
        if row["mode"] == "article":
            await original(task_id)
            return
        held.set()
        await release.wait()
        await original(task_id)

    monkeypatch.setattr(env.svc.research, "run_one", hold_normal)
    normal = await ask(env, QUESTION, mode="accurate")
    await asyncio.wait_for(held.wait(), timeout=5)
    article = await finished(env, (await ask(env, QUESTION, mode="article"))["id"])
    assert article["status"] == "done"
    release.set()
    await finished(env, normal["id"])


async def test_an_article_uses_its_own_timeout(env, world, monkeypatch):  # noqa: F811
    env.cfg.research.timeout_s = 0.05
    env.cfg.research.article_timeout_s = 5.0
    original = env.svc.research._pipeline

    async def slow(user, task_id, row):
        await asyncio.sleep(0.2)
        return await original(user, task_id, row)

    monkeypatch.setattr(env.svc.research, "_pipeline", slow)
    accurate = await finished(env, (await ask(env, QUESTION, mode="accurate"))["id"])
    assert accurate["status"] == "failed" and accurate["error"] == TOO_LONG_TEXT
    article = await finished(env, (await ask(env, QUESTION, mode="article"))["id"])
    assert article["status"] == "done"


async def test_article_model_calls_use_background_priority(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    seen: list[int | None] = []
    chat = env.svc.research.llm.chat

    async def record(task, messages, **kwargs):
        seen.append(kwargs.get("priority"))
        return await chat(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", record)
    await finished(env, (await ask(env, QUESTION, mode="accurate"))["id"])
    accurate_priorities = list(seen)
    seen.clear()
    await finished(env, (await ask(env, QUESTION, mode="article"))["id"])
    assert accurate_priorities and all(p == INTERACTIVE for p in accurate_priorities)
    assert seen and all(p == BACKGROUND for p in seen)
