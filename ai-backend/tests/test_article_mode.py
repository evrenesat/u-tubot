"""`article` is a research mode the API accepts, stores and echoes; it runs the Accurate pipeline until its own lane
lands (UTB-1034), so it never shares an answer with an Accurate one. Synthetic fixtures, no network."""

from __future__ import annotations

from tests.test_research import ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot.research import detect_mode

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
