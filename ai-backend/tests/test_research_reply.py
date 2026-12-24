"""Phone research: the writer's reply is read tolerantly (fences, prose, truncation, trailing commas, single quotes)
and never shown as raw JSON; plain words that are JSON keys survive the cleanup. Pure functions, no network."""

from __future__ import annotations

import json
import sys

import pytest

from utubot.research_reply import (
    REPAIR_FAILED,
    clean_text,
    extract_text,
    looks_like_json,
    parse_reply,
    sanitise_spoken,
)

PAGE_URL = "https://news.example/story"
OWNER_SPOKEN = "Honestly, the sources here say the Marnukh scene is at the start of the episode."
OWNER_REPLY = (
    '{"spoken":"' + OWNER_SPOKEN + '","blocks":[{"type":"text","markdown":"The sources here [1] say'
    ' the Marnukh scene."},{"type":"links","items":[{"title":"Story","url":"' + PAGE_URL + '"}]}]}'
)

BROKEN = {
    "truncated_mid_string": OWNER_REPLY[: OWNER_REPLY.index("Marnukh scene.")],
    "truncated_in_links": OWNER_REPLY[: OWNER_REPLY.index('"Story"') + 12],
    "fenced": "```json\n" + OWNER_REPLY + "\n```",
    "trailing_commas": OWNER_REPLY.replace('"}]}]', '"},]}]').replace('"}]}', '"}],}'),
    "single_quotes": OWNER_REPLY.replace('"', "'"),
    "extra_prose": "Sure, here is the answer you asked for:\n" + OWNER_REPLY + "\nHope this helps!",
    "nested_blocks_cut_off": OWNER_REPLY[: OWNER_REPLY.index('"items"') + 30],
    "prose_then_object": "Answer follows. " + OWNER_REPLY,
    "unclosed_fence": "```json\n" + OWNER_REPLY,
    "object_with_comment_line": "// reply\n" + OWNER_REPLY,
}


def test_the_owners_reply_shape_gives_the_spoken_line_and_the_text_not_the_json():
    spoken, markdown = extract_text(OWNER_REPLY)
    assert spoken == OWNER_SPOKEN and markdown == "The sources here [1] say the Marnukh scene."
    parsed = parse_reply(OWNER_REPLY)
    assert parsed.doc["spoken"] == OWNER_SPOKEN and parsed.problem is None


def test_a_cut_reply_is_parsed_but_marked_truncated():
    parsed = parse_reply(BROKEN["truncated_mid_string"])
    assert parsed.truncated is True
    assert parsed.doc["spoken"].startswith("Honestly")


def test_the_spoken_line_is_sanitised():
    text = 'Sure: {"type": "text", "markdown": "Go to https://x.example/a now [2]." } ok'
    spoken = sanitise_spoken(text, 400)
    for bad in ("{", "}", "type", "markdown", "http", "[2]"):
        assert bad not in spoken
    assert "now" in spoken
    assert len(sanitise_spoken("word " * 200, 50)) <= 50


def test_looks_like_json_catches_the_owners_screenshot_text():
    assert looks_like_json(OWNER_REPLY)
    assert looks_like_json('  "spoken": "x"')
    assert not looks_like_json("The bridge opened in 1932.")


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_every_broken_reply_reads_as_words_or_as_nothing(name):
    raw = BROKEN[name]
    cleaned = clean_text(raw, 400)
    spoken = sanitise_spoken(extract_text(raw)[0] or "", 400)
    for text in (cleaned, spoken):
        for bad in ("{", "}", '"spoken"', '"blocks"', '"markdown"'):
            assert bad not in text, (name, text)


def test_plain_words_that_are_json_keys_survive_the_spoken_cleanup():
    text = (
        "The type of bridge is an arch. The blocks are stone. "
        "The spoken word is clear. Markdown is a format."
    )
    assert sanitise_spoken(text, 400) == text


def test_plain_words_that_are_json_keys_survive_the_display_cleanup():
    text = (
        "The type of bridge is an arch. The blocks are stone. "
        "The spoken word is clear. Markdown is a format."
    )
    assert clean_text(text, 400) == text
    assert clean_text("Blood type: O. See the blocks: A and B.", 400).count("type: O") == 1
    assert "blocks: A" in clean_text("Blood type: O. See the blocks: A and B.", 400)


def test_json_shaped_keys_are_removed_from_the_spoken_line():
    assert (
        sanitise_spoken('{"spoken": "The type is arch.", "type": "text"}', 400)
        == "The type is arch."
    )


def test_json_shaped_keys_are_removed_from_display_text():
    cleaned = clean_text("{'spoken': 'Hello there', 'blocks': []}", 400)
    assert "Hello there" in cleaned and "spoken" not in cleaned


def test_a_missing_repair_library_reads_as_no_object(monkeypatch):
    monkeypatch.setitem(sys.modules, "json_repair", None)
    parsed = parse_reply(BROKEN["single_quotes"])
    assert parsed.doc is None and parsed.problem == REPAIR_FAILED


def test_an_empty_or_missing_reply_has_a_problem():
    for raw in (None, "  "):
        parsed = parse_reply(raw)
        assert parsed.doc is None and parsed.problem is not None


def test_the_owners_json_is_still_valid_python_and_reads_back():
    assert (
        json.loads(OWNER_REPLY)["blocks"][0]["markdown"]
        == "The sources here [1] say the Marnukh scene."
    )
