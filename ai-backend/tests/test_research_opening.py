"""Phone research (UTB-669-2): the spoken line answers the question first. A first attempt that opens with "you are
watching" or with the title on the screen is asked once more, the second answer is always kept, and a model error on
that one repeat never loses the first. Offline fakes only: the writer is the fake of tests/test_research.py."""

from __future__ import annotations

import json
import logging

from tests.test_research import PAGE_URL, ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot import research

HER = {"screen": "player", "title": "Her", "video_id": "abcdefghijk", "position_s": 73.4}
SONG = "quick: who sings this song?"
SG = {
    "screen": "film",
    "film": {"id": "imdb:tt2", "name": "Blade Runner"},
    "title": "Blade Runner 2049",
    "position_s": 73.4,
}
SG_ASKED = "Who plays him?"
DOCUMENT = {"title": "The film", "subtitle": "", "hero_image": "frame", "markdown": ""}


def answer(spoken: str) -> dict:
    """A reply that passes the schema: one text block citing the one source and the links block itself."""
    return {
        "spoken": spoken,
        "blocks": [
            {"type": "text", "markdown": f"{spoken} [1]."},
            {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
        ],
        "document": {**DOCUMENT, "markdown": f"{spoken} [1]."},
    }


OPENS_WITH_STOCK = answer("You are watching a film about a lonely man who writes letters.")
OPENS_WITH_TITLE = answer("Her is a film about a lonely man who writes letters.")
ANSWERS_FIRST = answer("Spike Jonze wrote and directed it.")
GIVES_UP = answer("I cannot tell which film this is from the sources; please name it.")


# ---- the rule, on its own ------------------------------------------------------------------------------------------


def test_you_are_watching_is_a_problem():
    for spoken in (
        "You are watching a film about a lonely man.",
        "You're watching a film about a lonely man.",
        "You\u2019re watching a film about a lonely man.",
        "YOU ARE WATCHING a film about a lonely man.",
    ):
        assert research.opening_problem(spoken, ()) == research.OPENING_PROBLEM
    assert research.opening_problem("Spike Jonze wrote and directed it.", ()) is None


def test_this_is_the_episode_is_a_problem():
    for spoken in (
        "This is the episode where the message arrives.",
        "This is an episode about a lonely man.",
        "This is the video of the bridge.",
        "This is the film he watches.",
    ):
        assert research.opening_problem(spoken, ()) == research.OPENING_PROBLEM
    assert research.opening_problem("The message arrives in 2001.", ()) is None


def test_the_title_in_the_first_sentence_is_a_problem():
    assert (
        research.opening_problem(OPENS_WITH_TITLE["spoken"], ("Her",)) == research.OPENING_PROBLEM
    )


def test_the_pronoun_her_is_not_the_title():
    assert research.opening_problem("She told her friend about it.", ("Her",)) is None


def test_the_title_in_the_second_sentence_is_allowed():
    spoken = "Spike Jonze wrote and directed it. Her is a film about a lonely man."
    assert research.opening_problem(spoken, ("Her",)) is None


def test_a_name_with_an_apostrophe_is_matched():
    assert (
        research.opening_problem("O'Brien plays the lead.", ("O'Brien",))
        == research.OPENING_PROBLEM
    )
    assert research.opening_problem("Someone else plays the lead.", ("O'Brien",)) is None


def test_a_short_name_is_ignored():
    assert research.opening_problem("It is about Jo.", ("Jo",)) is None


# ---- the names of the screen ----------------------------------------------------------------------------------------


def test_no_names_for_a_browse_screen():
    for state in ({"screen": "home", "title": "Home"}, {"screen": "browse", "title": "Home"}):
        assert research._names_for(state, "who sings this song?") == ()


def test_no_names_when_the_question_asks_the_title():
    assert (
        research._names_for({"screen": "player", "title": "Her"}, "What is this video called?")
        == ()
    )


def test_a_name_the_question_contains_is_left_out():
    assert (
        research._names_for({"screen": "player", "title": "Her"}, "Who plays the lead in Her?")
        == ()
    )


def test_film_screen_uses_film_name_and_title():
    assert research._names_for(SG, SG_ASKED) == ("Blade Runner", "Blade Runner 2049")


# ---- the writer asks once more -------------------------------------------------------------------------------------


async def test_the_writer_is_asked_again_once(env, world):  # noqa: F811
    await with_tv(env, HER)
    world.replies = [json.dumps(OPENS_WITH_STOCK), json.dumps(ANSWERS_FIRST)]
    view = await finished(env, (await ask(env, SONG))["id"])
    assert view["status"] == "done"
    assert world.kinds().count("write") == 2
    assert view["answer"]["spoken"] == ANSWERS_FIRST["spoken"]


async def test_the_second_reply_is_kept_when_it_still_opens_the_same_way(
    env,
    world,  # noqa: F811
    caplog,
):
    await with_tv(env, HER)
    world.replies = [json.dumps(OPENS_WITH_STOCK), json.dumps(OPENS_WITH_TITLE)]
    caplog.set_level(logging.INFO, logger="utubot.research")
    view = await finished(env, (await ask(env, SONG))["id"])
    assert view["status"] == "done"
    assert world.kinds().count("write") == 2
    assert view["answer"]["spoken"] == OPENS_WITH_TITLE["spoken"]
    assert f"research opening kept: {int(view['id'])}" in caplog.text


async def test_an_llm_error_on_the_repeat_keeps_the_first_answer(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    await with_tv(env, HER)
    world.replies = [json.dumps(OPENS_WITH_STOCK)]
    real = world.chat
    writes: list[list] = []

    async def chat(task, messages, **kwargs):
        if messages[0]["content"].startswith("You answer a viewer"):
            writes.append(messages)
            if len(writes) > 1:
                raise research.LLMError("model down")
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", chat)
    view = await finished(env, (await ask(env, SONG))["id"])
    assert view["status"] == "done"
    assert len(writes) == 2
    assert view["answer"]["spoken"] == OPENS_WITH_STOCK["spoken"]


async def test_both_write_calls_get_the_names(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, SG)
    world.replies = [json.dumps(GIVES_UP), json.dumps(ANSWERS_FIRST)]
    seen: list = []
    real = env.svc.research._write

    async def spy(*args, **kwargs):
        seen.append(kwargs.get("names"))
        return await real(*args, **kwargs)

    monkeypatch.setattr(env.svc.research, "_write", spy)
    view = await finished(env, (await ask(env, SG_ASKED))["id"])
    assert view["status"] == "done"
    assert view["answer"]["spoken"] == ANSWERS_FIRST["spoken"]
    assert len(seen) == 2 and seen[0] == seen[1] == ("Blade Runner", "Blade Runner 2049")


def test_the_opening_rules_change_the_prompt_version(monkeypatch):
    for part in ("OPENING_RE_SOURCE", "OPENING_PROBLEM", "MIN_NAME_CHARS", "IDENTITY_RE_SOURCE"):
        assert part in research.PROMPT_PARTS
    before = research.PROMPT_VERSION
    monkeypatch.setattr(research, "OPENING_PROBLEM", "another rule for the opening")
    assert research.prompt_version() != before
