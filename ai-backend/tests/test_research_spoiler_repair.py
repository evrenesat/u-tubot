"""UTB-1238: a good answer whose public text repeats words of its spoiler is repaired, not thrown away. Built from
the live reply to the owner's Stargate SG-1 "2001" question, where two leak rejections made the fallback drop the
spoiler block, the only part that answered him."""

from __future__ import annotations

import json

from tests.test_research import PAGE_URL
from utubot.research import (
    SPOILER_SPOKEN_DEFAULT,
    SPOILER_TYPE,
    Found,
    ResearchConfig,
    Source,
    fallback_answer,
    spoiler_leaks,
    validate_answer,
)

QUESTION = (
    "In Stargate SG-1 Season 5, Episode 10 (2001), which continues Season 4, Episode 16 (2010), will the message"
    " from the future eventually be enough to stop it repeating itself?"
)
SPOILER = (
    "Yes, the warning is enough and the loop breaks. The message from the future arrived before Earth made contact"
    " with the Aschen, so SG-1 keeps digging, the truth about the Volians comes out and the treaty is called off [1]."
)
LEAK = "The treaty is called off because SG-1 keeps digging."


def _found() -> Found:
    return Found([Source("2001 (episode)", PAGE_URL, "s")], {})


def _reply(
    text: str, spoken: str = "The message from the future is the hinge of the episode."
) -> dict:
    return {
        "spoken": spoken,
        "blocks": [
            {"type": "text", "markdown": text},
            {"type": "spoiler", "warning": "The ending, after where you are", "markdown": SPOILER},
            {"type": "links", "items": [{"url": PAGE_URL}]},
        ],
        "document": {"title": "2001", "markdown": text},
    }


def test_the_question_s_own_words_are_not_a_spoiler():
    reply = _reply(
        "Season 4, Episode 16 (2010) sets it up: the message from the future is the hinge [1]."
    )
    ok, problems = validate_answer(reply, ResearchConfig(), _found(), QUESTION)
    assert problems == [] and ok is not None
    assert any(b["type"] == SPOILER_TYPE for b in ok["blocks"])


def test_the_first_leak_asks_for_a_rewrite_and_the_last_is_repaired_keeping_the_spoiler():
    reply = _reply(f"The warning is the hinge of the episode [1]. {LEAK}")
    ok, problems = validate_answer(reply, ResearchConfig(), _found(), QUESTION)
    assert ok is None and problems
    ok, problems = validate_answer(
        reply, ResearchConfig(), _found(), QUESTION, strict_document=False, repair_leaks=True
    )
    assert problems == [] and ok is not None
    assert [b["markdown"] for b in ok["blocks"] if b["type"] == SPOILER_TYPE] == [SPOILER]
    text = next(b["markdown"] for b in ok["blocks"] if b["type"] == "text")
    assert "hinge" in text and "called off" not in text
    assert "called off" not in ok["document"]["markdown"]
    assert spoiler_leaks(ok, ok["document"], QUESTION) == []


def test_a_spoken_line_that_only_leaks_becomes_the_pointer_to_the_spoiler():
    reply = _reply("The warning is the hinge of the episode [1].", spoken=LEAK)
    ok, _ = validate_answer(
        reply, ResearchConfig(), _found(), QUESTION, strict_document=False, repair_leaks=True
    )
    assert ok["spoken"] == SPOILER_SPOKEN_DEFAULT


def test_the_fallback_keeps_a_well_formed_spoiler_hidden():
    raw = json.dumps({**_reply(f"The warning is the hinge [1]. {LEAK}"), "blocks": "broken"})
    assert not [
        b
        for b in fallback_answer(raw, _found(), ResearchConfig())["blocks"]
        if b["type"] == SPOILER_TYPE
    ]
    raw = json.dumps(_reply(f"The warning is the hinge [1]. {LEAK}"))
    answer = fallback_answer(raw, _found(), ResearchConfig(), QUESTION)
    spoilers = [b for b in answer["blocks"] if b["type"] == SPOILER_TYPE]
    assert [b["markdown"] for b in spoilers] == [SPOILER]
    public = (
        json.dumps([b for b in answer["blocks"] if b["type"] != SPOILER_TYPE]) + answer["spoken"]
    )
    assert "called off" not in public
