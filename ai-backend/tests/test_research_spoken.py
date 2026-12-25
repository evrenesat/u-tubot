"""Spoken answers by level: the short answer first, the medium and full levels built from the page.
Pure functions with fixture answers; no network, no model."""

from __future__ import annotations

import pytest

from utubot import research_spoken as spoken
from utubot.config import ResearchConfig

RC = ResearchConfig()

GOOD = {
    "spoken": "It is the harbour bridge, opened in 1932.",
    "blocks": [
        {"type": "text", "markdown": "The bridge opened in **1932** [1]."},
        {
            "type": "card",
            "title": "Harbour Bridge",
            "subtitle": "Sydney",
            "facts": [],
        },
    ],
}


def test_short_is_the_writer_line_unchanged():
    levels = spoken.build_levels(GOOD, RC)
    assert levels["short"] == "It is the harbour bridge, opened in 1932."


def test_medium_adds_the_first_text_block_and_the_card_captions():
    levels = spoken.build_levels(GOOD, RC)
    assert (
        levels["medium"]
        == "It is the harbour bridge, opened in 1932. The bridge opened in 1932. Harbour Bridge, Sydney."
    )


def test_medium_skips_a_sentence_already_said_and_stops_at_a_sentence_end():
    answer = {
        "spoken": "It spans 503 metres.",
        "blocks": [
            {"type": "text", "markdown": "It spans 503 metres. Its arch is steel. It was painted."}
        ],
    }
    rc = ResearchConfig(spoken_medium_max_chars=50)
    levels = spoken.build_levels(answer, rc)
    assert levels["medium"] == "It spans 503 metres. Its arch is steel."
    assert len(levels["medium"]) <= 50


def test_full_reads_every_block_in_page_order():
    answer = {
        "spoken": "The harbour bridge opened in 1932.",
        "blocks": [
            {"type": "text", "markdown": "It spans 503 metres across the harbour."},
            {"type": "heading", "text": "Why it matters"},
            {"type": "card", "title": "Harbour Bridge", "subtitle": "Sydney"},
            {"type": "quote", "text": "A marvel of engineering."},
            {
                "type": "table",
                "columns": ["Name", "Opened"],
                "rows": [["Harbour Bridge", "1932"]],
            },
            {"type": "timeline", "items": [{"t": "1:13", "label": "The arch is built"}]},
            {"type": "links", "items": [{"title": "Story", "url": "https://example.com"}]},
        ],
    }
    levels = spoken.build_levels(answer, RC)
    text = levels["full"]
    assert "It spans 503 metres across the harbour." in text
    assert "Next: Why it matters." in text
    assert "Harbour Bridge, Sydney." in text
    assert "A marvel of engineering." in text
    assert "Name: Harbour Bridge, Opened: 1932." in text
    assert "At 1:13, The arch is built." in text
    assert "Story" not in text


def test_full_over_the_limit_keeps_whole_sentences_and_ends_with_more_on_the_page():
    answer = {
        "spoken": "The harbour bridge opened in 1932.",
        "blocks": [
            {
                "type": "text",
                "markdown": "It spans 503 metres. Its arch is steel. It was painted every few years.",
            },
        ],
    }
    rc = ResearchConfig(spoken_full_max_chars=100)
    levels = spoken.build_levels(answer, rc)
    text = levels["full"]
    assert text.endswith("There is more on the page.")
    assert len(text) <= 100


def test_full_limit_is_the_smaller_of_the_setting_and_the_cap():
    answer = {
        "spoken": "The harbour bridge opened in 1932.",
        "blocks": [
            {"type": "text", "markdown": "It spans 503 metres. Its arch is steel."},
        ],
    }
    rc = ResearchConfig(spoken_full_max_chars=200)
    levels = spoken.build_levels(answer, rc, cap=100)
    assert len(levels["full"]) <= 100


def test_a_spoiler_block_is_in_no_level():
    answer = {
        "spoken": "The harbour bridge opened in 1932.",
        "blocks": [
            {"type": "text", "markdown": "It spans 503 metres."},
            {"type": "spoiler", "markdown": "The secret reveal is here."},
        ],
    }
    levels = spoken.build_levels(answer, RC)
    for level in ("short", "medium", "full"):
        assert "secret reveal" not in levels[level]


def test_clean_removes_citations_links_urls_markup_and_spells_symbols():
    markdown = "See [the site](https://example.com/x) or https://example.com/y [2] **now** `code` & 50% done."
    cleaned = spoken.clean(markdown)
    assert "[" not in cleaned
    assert "]" not in cleaned
    assert "**" not in cleaned
    assert "`" not in cleaned
    assert "http" not in cleaned
    assert "%" not in cleaned
    assert "&" not in cleaned
    assert "the site" in cleaned
    assert "50 percent" in cleaned


def test_a_list_item_without_an_end_mark_is_a_sentence():
    markdown = "- First item\n- Second item\n- Third item"
    sentences = spoken.sentences(markdown)
    assert len(sentences) == 3
    assert all(s.endswith(".") for s in sentences)


def test_an_empty_short_line_gives_no_levels():
    answer = {"spoken": "", "blocks": [{"type": "text", "markdown": "Some text."}]}
    levels = spoken.build_levels(answer, RC)
    assert levels == {}


def test_a_malformed_block_is_skipped_and_the_rest_is_read():
    answer = {
        "spoken": "The harbour bridge opened in 1932.",
        "blocks": [
            {"type": "text", "markdown": "It spans 503 metres."},
            {"type": "card"},
            {"type": "text", "markdown": "Its arch is steel."},
        ],
    }
    levels = spoken.build_levels(answer, RC)
    assert "It spans 503 metres." in levels["full"]
    assert "Its arch is steel." in levels["full"]


def test_off_and_unknown_details_read_as_medium():
    answer = {
        "spoken": "The harbour bridge opened in 1932.",
        "blocks": [
            {"type": "text", "markdown": "It spans 503 metres."},
            {"type": "card", "title": "Harbour Bridge", "subtitle": "Sydney"},
        ],
    }
    levels = spoken.build_levels(answer, RC)
    answer_with_levels = {**answer, spoken.LEVELS_KEY: levels}
    assert spoken.spoken_for(answer_with_levels, "off") == ""
    assert spoken.spoken_for(answer_with_levels, "unknown") == levels["medium"]


def test_spoken_for_falls_back_to_the_spoken_line_when_an_old_answer_has_no_levels():
    answer = {
        "spoken": "The harbour bridge opened in 1932.",
        "blocks": [{"type": "text", "markdown": "It spans 503 metres."}],
    }
    assert spoken.spoken_for(answer, "short") == "The harbour bridge opened in 1932."
    assert spoken.spoken_for(answer, "medium") == "The harbour bridge opened in 1932."
    assert spoken.spoken_for(answer, "full") == "The harbour bridge opened in 1932."


def test_cut_short_leaves_a_fitting_text_alone():
    text = "It is blue. And big."
    assert spoken.cut_short(text, 400) == text


def test_cut_short_keeps_whole_sentences():
    text = "It is the Sydney harbour bridge. It opened in 1932. It spans 503 metres across the harbour."
    assert spoken.cut_short(text, 55) == "It is the Sydney harbour bridge. It opened in 1932."
    assert spoken.cut_short(text, 40) == "It is the Sydney harbour bridge."


def test_cut_short_of_one_long_sentence_cuts_at_a_space():
    text = "word " * 30
    cut = spoken.cut_short(text, 50)
    assert cut == " ".join(["word"] * 10)
    assert spoken.cut_short("alpha, beta, gamma, delta epsilon", 20) == "alpha, beta, gamma"


def test_cut_short_is_never_empty_for_a_non_empty_text():
    assert spoken.cut_short("", 10) == ""
    assert spoken.cut_short("supercalifragilistic", 5) == "supercalifragilistic"


# ---- spoken cues (UTB-682-5): a cue at the start or the end sets how much is read back ----------------


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("briefly, who built this bridge", ("short", "who built this bridge")),
        ("who built this bridge in short", ("short", "who built this bridge")),
        ("Who built this bridge? Quickly.", ("short", "Who built this bridge")),
    ],
)
def test_a_short_cue_at_the_start_or_the_end_is_found_and_removed(question, expected):
    assert spoken.spoken_cue(question, RC) == expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("tell me everything about this film", ("full", "about this film")),
        ("who is he, in detail", ("full", "who is he")),
    ],
)
def test_a_full_cue_is_found(question, expected):
    assert spoken.spoken_cue(question, RC) == expected


def test_the_longest_cue_wins():
    rc = ResearchConfig(spoken_short_cues=["in detail"], spoken_full_cues=["in"])
    assert spoken.spoken_cue("in detail who built this", rc) == ("short", "who built this")


def test_a_cue_in_the_middle_is_not_a_cue():
    assert spoken.spoken_cue("what does in detail mean here", RC) is None
    assert spoken.spoken_cue("a Quickly Band review", RC) is None


def test_a_cue_is_found_ignoring_case_and_extra_spaces():
    assert spoken.spoken_cue("  BRIEFLY   who built it ", RC) == ("short", "who built it")
    assert spoken.spoken_cue("Tell   Me Everything about this film", RC) == (
        "full",
        "about this film",
    )


def test_no_cue_gives_none():
    assert spoken.spoken_cue("who built this bridge", RC) is None
    assert spoken.spoken_cue("", RC) is None


def test_empty_cue_lists_find_nothing():
    rc = ResearchConfig(spoken_short_cues=[], spoken_full_cues=[])
    assert spoken.spoken_cue("briefly, who built this bridge", rc) is None
    assert spoken.spoken_cue("who is he, in detail", rc) is None
