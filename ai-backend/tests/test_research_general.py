"""Phone research without a TV: a general question is answered from the question alone. An empty, `away` or stale screen
gives no screen lines; the cache key holds the screen whenever a screen exists; the prompts do not assume a TV;
sessions and follow-ups work with no screen. Synthetic fixtures, no network."""

from __future__ import annotations

from tests.test_research import ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from tests.test_screens import PLAYER
from utubot.research import WRITE_SYSTEM, cache_key

AWAY_STATE = {"screen": "away"}


def writer_messages(fake):
    return fake.messages_of["write"]


async def test_an_empty_screen_gives_no_screen_lines_and_says_so_in_the_steps(env, world):  # noqa: F811
    view = await finished(env, (await ask(env, "what am I watching?"))["id"])
    assert view["status"] == "done"
    assert "answering from the question alone" in view["steps"][0]["text"]
    assert "Screen:" not in writer_messages(world)[1]["content"]


async def test_an_away_screen_gives_no_screen_lines(env, world):  # noqa: F811
    await with_tv(env, AWAY_STATE)
    view = await finished(env, (await ask(env, "what am I watching?"))["id"])
    assert view["status"] == "done"
    assert "answering from the question alone" in view["steps"][0]["text"]
    assert "Screen:" not in writer_messages(world)[1]["content"]


async def test_a_ten_minute_old_screen_gives_no_screen_lines(env, world):  # noqa: F811
    await with_tv(env, PLAYER)
    env.svc.db.execute("UPDATE screen_state SET received_at=received_at-601")
    view = await finished(env, (await ask(env, "what am I watching?"))["id"])
    assert view["status"] == "done"
    assert "answering from the question alone" in view["steps"][0]["text"]
    assert "Screen:" not in writer_messages(world)[1]["content"]


async def test_a_state_with_no_screen_kind_gives_no_screen_lines(env, world):  # noqa: F811
    await with_tv(env, {"title": "A video", "position_s": 10})
    view = await finished(env, (await ask(env, "what am I watching?"))["id"])
    assert "answering from the question alone" in view["steps"][0]["text"]
    assert "Screen:" not in writer_messages(world)[1]["content"]


async def test_an_old_screen_at_the_onset_gives_no_screen_lines(env, world):  # noqa: F811
    await with_tv(env, PLAYER)
    env.svc.db.execute("UPDATE screen_state SET received_at=received_at-601")
    env.svc.db.execute(
        "UPDATE screen_history SET received_at=received_at-601, changed_at=changed_at-601"
    )
    accepted = await ask(env, "what am I watching?", onset_ago_ms=0)
    view = await finished(env, accepted["id"])
    assert "answering from the question alone" in view["steps"][0]["text"]
    assert "Screen:" not in writer_messages(world)[1]["content"]


async def test_a_fresh_screen_still_gives_screen_lines(env, world):  # noqa: F811
    await with_tv(env, PLAYER)
    env.svc.db.execute("UPDATE screen_state SET received_at=received_at-599")
    view = await finished(env, (await ask(env, "what am I watching?"))["id"])
    assert "On screen: A video" in view["steps"][0]["text"]
    assert "Screen: player" in writer_messages(world)[1]["content"]


def test_a_screen_is_in_the_cache_key_whenever_it_exists():
    early = {**PLAYER, "position_s": 73.4}
    late = {**PLAYER, "position_s": 900.0}
    question = "what is the capital of France?"
    assert cache_key(question, early, "quick", 30) != cache_key(question, late, "quick", 30)
    assert cache_key(question, early, "quick", 30) != cache_key(question, {}, "quick", 30)
    assert cache_key(question, {}, "quick", 30) == cache_key(question, {}, "quick", 30)


def test_an_on_screen_question_keeps_its_position_in_the_cache_key():
    early = {**PLAYER, "position_s": 73.4}
    late = {**PLAYER, "position_s": 900.0}
    question = "what am I watching?"
    assert cache_key(question, early, "quick", 30) != cache_key(question, late, "quick", 30)


def test_the_writer_prompt_does_not_assume_a_tv():
    assert "on their TV" not in WRITE_SYSTEM
    assert "research assistant" in WRITE_SYSTEM
    assert "The screen context is optional" in WRITE_SYSTEM


async def test_a_general_question_with_no_screen_never_mentions_a_tv_in_the_prompt(env, world):  # noqa: F811
    await finished(env, (await ask(env, "how does a kettle descale?"))["id"])
    for message in writer_messages(world):
        assert "on their TV" not in message["content"]
    assert "on their TV" not in WRITE_SYSTEM


async def test_an_on_screen_question_still_gets_the_screen(env, world):  # noqa: F811
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, "what am I watching?"))["id"])
    assert view["status"] == "done"
    assert "Screen: player" in writer_messages(world)[1]["content"]


async def test_two_general_questions_without_a_screen_share_a_session(env, world):  # noqa: F811
    first = await finished(env, (await ask(env, "capital of France?"))["id"])
    second = await finished(env, (await ask(env, "and of Spain?"))["id"])
    assert first["session_id"] == second["session_id"]
    assert first["status"] == second["status"] == "done"


async def test_a_follow_up_without_a_screen_links_to_the_last_general_question(env, world):  # noqa: F811
    first = await finished(env, (await ask(env, "who built the harbour bridge?"))["id"])
    follow = await finished(env, (await ask(env, "why is that?"))["id"])
    assert follow["parent_id"] == first["id"]
    assert follow["status"] == "done"
