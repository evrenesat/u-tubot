"""Phone research spoilers: the writer is told the position is the present, a spoiler block is accepted only in its own
block, its words never leak into the spoken line or the other blocks, and the spoken answer never reads it."""

from __future__ import annotations

import json

import pytest

from tests.test_research import GOOD, PAGE_URL, World, ask, finished
from utubot.research import (
    SPOILER_TYPE,
    WRITE_SYSTEM,
    Found,
    ResearchConfig,
    Source,
    document_from_blocks,
    fallback_answer,
    speakable,
    spoiler_leaks,
    validate_answer,
)


@pytest.fixture
def world(env, monkeypatch):
    return World(env, monkeypatch)


SECRET = "the keeper is revealed to be the father in the last scene"
WARNING = "Spoiler about the ending"
SPOILER_BLOCK = {"type": "spoiler", "warning": WARNING, "markdown": SECRET}


def _found() -> Found:
    return Found([Source("Story", PAGE_URL, "s")], {})


def _check(blocks, spoken="The keeper is the lighthouse operator."):
    return validate_answer(
        {"spoken": spoken, "blocks": blocks, "document": {"title": "T", "markdown": "Lead."}},
        ResearchConfig(),
        _found(),
    )


def test_the_rule_names_the_block_and_the_present_position():
    assert "the position they are at" in WRITE_SYSTEM
    assert (
        '{"type":"spoiler","warning":"one short line, no spoiler words","markdown":"..."}'
        in WRITE_SYSTEM
    )
    assert "spoken" in WRITE_SYSTEM and "never in text" in WRITE_SYSTEM
    assert "that device" in WRITE_SYSTEM


def test_a_spoiler_block_is_accepted_and_kept_as_its_own_block():
    ok, problems = _check(
        [
            {"type": "text", "markdown": "The keeper runs the light [1]."},
            {"type": "links", "items": [{"url": PAGE_URL}]},
            SPOILER_BLOCK,
        ]
    )
    assert problems == []
    assert ok["blocks"][-1] == {"type": SPOILER_TYPE, "warning": WARNING, "markdown": SECRET}


def test_a_spoiler_block_needs_its_warning_and_markdown():
    ok, problems = _check(
        [
            {"type": "text", "markdown": "A [1]."},
            {"type": "links", "items": [{"url": PAGE_URL}]},
            {"type": "spoiler", "markdown": SECRET},
        ]
    )
    assert ok is None and any("warning" in p for p in problems)


def test_spoiler_words_in_the_spoken_line_are_a_problem_and_the_repair_path_applies():
    ok, problems = _check(
        [
            {"type": "text", "markdown": "The keeper runs the light [1]."},
            {"type": "links", "items": [{"url": PAGE_URL}]},
            SPOILER_BLOCK,
        ],
        spoken=f"Watch out: {SECRET}.",
    )
    assert ok is None and any("spoiler" in p for p in problems)


def test_spoiler_words_in_a_text_block_or_the_document_are_a_problem():
    leaked_text = [
        {"type": "text", "markdown": f"Look: {SECRET} [1]."},
        {"type": "links", "items": [{"url": PAGE_URL}]},
        SPOILER_BLOCK,
    ]
    assert _check(leaked_text)[0] is None
    answer = {"spoken": "x", "blocks": [SPOILER_BLOCK]}
    assert spoiler_leaks(answer, {"markdown": f"Lead. {SECRET}."}) != []
    assert spoiler_leaks(answer, {"markdown": "Lead only."}) == []


def test_a_short_common_phrase_in_a_spoiler_is_not_a_leak():
    answer = {
        "spoken": "Keep the lamp lit.",
        "blocks": [
            {
                "type": "spoiler",
                "warning": "A reveal",
                "markdown": "The keeper climbs the stairs at dusk.",
            }
        ],
    }
    assert spoiler_leaks(answer, {"markdown": "The lamp is lit at dusk, as always."}) == []


@pytest.mark.parametrize(
    "spoiler, leaked",
    [
        ("Snape kills Dumbledore.", "Snape kills Dumbledore."),
        ("Snape kills Dumbledore.", "Yes, Snape kills Dumbledore in the end."),
        ("Snape kills Dumbledore.", "Snape kills Dumbledore [1]."),
        ("Snape kills Dumbledore.", "Dumbledore dies: snape kills dumbledore."),
        ("Snape is Dumbledore's killer", "Remember: Snape is Dumbledore's killer."),
        ("Dumbledore dies", "Remember that Dumbledore dies."),
    ],
)
def test_a_short_spoiler_repeated_outside_its_block_is_a_leak(spoiler, leaked):
    answer = {
        "spoken": "A short answer.",
        "blocks": [
            {"type": "text", "markdown": leaked},
            {"type": "spoiler", "warning": "A reveal", "markdown": spoiler},
        ],
    }
    assert spoiler_leaks(answer, None) != []
    spoken_leak = {
        "spoken": leaked,
        "blocks": [{"type": "spoiler", "warning": "A reveal", "markdown": spoiler}],
    }
    assert spoiler_leaks(spoken_leak, None) != []


def test_a_short_spoiler_is_not_a_leak_when_its_words_are_not_all_there():
    answer = {
        "spoken": "Snape teaches potions.",
        "blocks": [
            {"type": "text", "markdown": "Snape teaches potions [1]."},
            {"type": "spoiler", "warning": "A reveal", "markdown": "Snape kills Dumbledore."},
        ],
    }
    assert spoiler_leaks(answer, {"markdown": "Dumbledore runs the school."}) == []


def test_two_leaky_replies_leave_no_leak_in_blocks_or_spoken():
    leaky = json.dumps(
        {
            "spoken": f"Careful, {SECRET}.",
            "blocks": [
                {"type": "text", "markdown": f"The keeper runs the light. {SECRET}. [1]"},
                {"type": "text", "markdown": "The lamp is lit every night [1]."},
                {"type": "links", "items": [{"url": PAGE_URL}]},
                SPOILER_BLOCK,
            ],
        }
    )
    answer = fallback_answer(leaky, _found(), ResearchConfig(), "q")
    texts = [b["markdown"] for b in answer["blocks"] if b["type"] == "text"]
    assert all(SECRET not in t for t in texts)
    assert SECRET not in answer["spoken"]
    assert "lamp" in texts[0] and "keeper" not in texts[0]
    assert spoiler_leaks(answer, document_from_blocks(answer, _found(), "q")) == []


def test_a_fallback_with_only_leaking_text_gives_a_safe_note():
    leaky = json.dumps(
        {
            "spoken": SECRET,
            "blocks": [
                {"type": "text", "markdown": SECRET},
                SPOILER_BLOCK,
            ],
        }
    )
    answer = fallback_answer(leaky, _found(), ResearchConfig(), "q")
    assert SECRET not in json.dumps(_public(answer), ensure_ascii=False)
    assert [b["markdown"] for b in answer["blocks"] if b["type"] == SPOILER_TYPE] == [SECRET]


def test_the_spoken_answer_is_never_read_from_a_spoiler_block():
    blocks = [
        {"type": "spoiler", "warning": WARNING, "markdown": SECRET},
        {"type": "text", "markdown": "The keeper runs the light [1]."},
        {"type": "links", "items": [{"url": PAGE_URL}]},
    ]
    ok, problems = validate_answer(
        {"blocks": blocks, "document": {"title": "T", "markdown": "Lead."}},
        ResearchConfig(),
        _found(),
    )
    assert problems == []
    assert "reveal" not in ok["spoken"] and SECRET not in ok["spoken"]
    assert speakable("The keeper runs the light.", 200) == "The keeper runs the light."


def test_a_spoiler_block_never_becomes_article_text():
    answer = {
        "spoken": "x",
        "blocks": [{"type": "text", "markdown": "Opening."}, SPOILER_BLOCK],
    }
    assert SECRET not in document_from_blocks(answer, _found(), "q")["markdown"]


def test_a_fallback_text_never_carries_the_spoiler_block():
    raw = json.dumps(
        {"spoken": "x", "blocks": [{"type": "text", "markdown": "Plain."}, SPOILER_BLOCK]}
    )
    answer = fallback_answer(raw, _found(), ResearchConfig(), "q")
    assert SECRET not in answer["blocks"][0]["markdown"]
    assert SECRET not in answer["spoken"]


async def test_a_leaking_reply_is_repaired_once(env, world):
    leaking = {
        "spoken": f"Careful, {SECRET}.",
        "blocks": [
            {"type": "text", "markdown": "The keeper runs the light [1]."},
            {"type": "links", "items": [{"url": PAGE_URL}]},
            SPOILER_BLOCK,
        ],
        "document": GOOD["document"],
    }
    world.replies = [json.dumps(leaking), json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert world.kinds().count("write") == 2
    assert "spoiler" in world.last_messages[-1]["content"]
    assert view["answer"]["spoken"].startswith(GOOD["spoken"])
    assert SECRET not in view["answer"]["spoken"]


def _public(answer):
    """Everything of an answer a viewer sees without opening a spoiler."""
    return {
        **answer,
        "blocks": [b for b in answer["blocks"] if b["type"] != SPOILER_TYPE],
    }


async def test_two_leaking_replies_keep_the_spoiler_and_drop_the_reveal_elsewhere(env, world):
    leaking = {
        "spoken": f"Careful, {SECRET}.",
        "blocks": [
            {"type": "text", "markdown": f"The keeper runs the light. {SECRET} [1]."},
            {"type": "links", "items": [{"url": PAGE_URL}]},
            SPOILER_BLOCK,
        ],
        "document": GOOD["document"],
    }
    world.replies = [json.dumps(leaking), json.dumps(leaking)]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert world.kinds().count("write") == 2
    assert SECRET not in json.dumps(_public(view["answer"]), ensure_ascii=False)
    assert SECRET not in view["answer"]["spoken"]
    spoilers = [b for b in view["answer"]["blocks"] if b["type"] == SPOILER_TYPE]
    assert [b["markdown"] for b in spoilers] == [SECRET]
    text = next(b["markdown"] for b in view["answer"]["blocks"] if b["type"] == "text")
    assert "keeper runs the light" in text
