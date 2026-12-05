"""Spoken answers by level: the short answer first, the medium and full levels built from the page, the framing check,
the voice cues and the writer's rule. Pure functions with fixture answers; no network, no model."""

from __future__ import annotations

import pytest

from utubot import research
from utubot import research_spoken as spoken
from utubot.config import ResearchConfig

RC = ResearchConfig()

BRIDGE = {
    "spoken_short": "The harbour bridge opened in 1932.",
    "blocks": [
        {
            "type": "text",
            "markdown": "The bridge opened in **1932** [1]. It spans 503 metres across the harbour [1]. "
            "Its steel arch took eight years to build.\n\n## Why it matters\n\nIt links two shores [1].",
        },
        {"type": "heading", "text": "Why it matters"},
        {"type": "card", "title": "Harbour Bridge", "subtitle": "Sydney", "facts": []},
        {
            "type": "text",
            "markdown": "- It carries trains and cars.\n- It is painted every few years.",
        },
        {"type": "links", "items": [{"title": "Story", "url": "https://news.example/story"}]},
    ],
}

WATCHING = {
    "spoken_short": "You're watching Stargate SG-1, season one, episode nineteen.",
    "blocks": [{"type": "text", "markdown": "The episode is Cold Lazarus."}],
}

NOT_FOUND = {
    "spoken_short": "I could not find who built this.",
    "blocks": [{"type": "text", "markdown": "Nothing on screen names the builder."}],
}


def test_the_short_level_is_the_direct_answer_and_starts_with_the_answer():
    text = spoken.speech_text(BRIDGE, "short", RC)
    assert text == "The harbour bridge opened in 1932."
    first = spoken.sentences(text)[0]
    assert "1932" in first and "question" not in first.casefold()


@pytest.mark.parametrize(
    "opener",
    [
        "You're watching the bridge.",
        "you are watching the bridge.",
        "You're paused on the bridge.",
        "As an AI, I think it is the bridge.",
    ],
)
def test_a_framing_opener_is_rejected_unless_the_question_asks_for_it(opener):
    problems = spoken.framing_problems(opener, "who built this bridge?", RC)
    assert problems and "framing" in problems[0]


def test_a_framing_opener_is_allowed_when_the_question_asks_what_is_playing():
    assert spoken.framing_problems(WATCHING["spoken_short"], "what is playing?", RC) == []
    assert spoken.framing_problems(WATCHING["spoken_short"], "what am I watching?", RC) == []


def test_an_honest_not_found_sentence_is_never_repaired():
    assert spoken.framing_problems(NOT_FOUND["spoken_short"], "who built this?", RC) == []


def test_a_long_short_answer_is_rejected():
    rc = ResearchConfig(spoken_short_max_chars=60)
    problems = spoken.framing_problems("The answer is long. " * 6, "who?", rc)
    assert any("longer than 60" in p for p in problems)


def test_the_medium_level_adds_the_key_facts_of_the_first_text_block_and_the_cards():
    text = spoken.speech_text(BRIDGE, "medium", RC)
    assert text.startswith("The harbour bridge opened in 1932.")
    assert "It spans 503 metres across the harbour." in text
    assert "Its steel arch took eight years to build." in text
    assert "Harbour Bridge, Sydney." in text
    assert "It carries trains" not in text and "Next:" not in text


def test_the_medium_level_skips_sentences_already_said_and_cuts_at_a_sentence():
    answer = {
        "spoken_short": "It spans 503 metres.",
        "blocks": [
            {"type": "text", "markdown": "It spans 503 metres. Its arch is steel. It was painted."}
        ],
    }
    assert (
        spoken.speech_text(answer, "medium", RC)
        == "It spans 503 metres. Its arch is steel. It was painted."
    )
    rc = ResearchConfig(spoken_medium_max_chars=50)
    cut = spoken.speech_text(answer, "medium", rc)
    assert cut == "It spans 503 metres. Its arch is steel."
    assert len(cut) <= 50


def test_the_full_level_reads_every_block_in_page_order_with_headings_and_list_items():
    text = spoken.speech_text(BRIDGE, "full", RC)
    order = [
        "The harbour bridge opened in 1932.",
        "It spans 503 metres across the harbour.",
        "Its steel arch took eight years to build.",
        "It links two shores.",
        "Next: Why it matters.",
        "Harbour Bridge, Sydney.",
        "It carries trains and cars.",
        "It is painted every few years.",
    ]
    positions = [text.index(part) for part in order]
    assert positions == sorted(positions)
    assert "There is more" not in text


def test_the_full_level_is_cut_at_a_sentence_boundary_and_says_there_is_more():
    rc = ResearchConfig(spoken_full_max_chars=100)
    text = spoken.speech_text(BRIDGE, "full", rc)
    assert text.endswith("There is more on the page.")
    assert len(text) <= 100
    body = text[: -len(" There is more on the page.")]
    assert body.endswith(".") and body.startswith("The harbour bridge opened in 1932.")


def test_speech_for_markdown_is_plain_words_with_no_citations_urls_or_symbols():
    answer = {
        "spoken_short": "It is 50% done & free.",
        "blocks": [
            {
                "type": "text",
                "markdown": "See [the site](https://example.com/x) or https://example.com/y [2] **now** `code`.",
            }
        ],
    }
    text = spoken.speech_text(answer, "full", RC)
    for bad in ("[", "]", "**", "`", "http", "%", "&", "example.com"):
        assert bad not in text, bad
    assert "50 percent" in text and "and free" in text and "the site" in text


def test_an_answer_without_a_short_line_takes_its_first_two_sentences_of_text():
    answer = {"blocks": [{"type": "text", "markdown": "One. Two. Three."}]}
    assert spoken.speech_text(answer, "short", RC) == "One. Two."


def test_build_levels_stores_all_three_and_off_keeps_the_short_level_as_the_text():
    levels = spoken.build_levels(BRIDGE, RC)
    assert set(levels) == {"short", "medium", "full"}
    assert spoken.spoken_for(levels, "off") == ""
    assert spoken.spoken_for(levels, "medium") == levels["medium"]
    assert spoken.next_level("short") == "medium" and spoken.next_level("full") is None


def test_the_levels_are_stored_with_the_answer_and_the_answer_says_the_asked_level():
    answer = {**BRIDGE, "blocks": BRIDGE["blocks"]}
    out = research.with_spoken(answer, "short", RC)
    assert out["spoken"] == out[spoken.LEVELS_KEY]["short"] == "The harbour bridge opened in 1932."
    assert research.with_spoken(answer, "full", RC)["spoken"] == out[spoken.LEVELS_KEY]["full"]
    assert research.with_spoken(answer, "off", RC)["spoken"] == out[spoken.LEVELS_KEY]["short"]


@pytest.mark.parametrize(
    ("question", "detail", "expected"),
    [
        ("briefly, who built this", "medium", ("short", "who built this", "briefly")),
        ("who built this, in short", "full", ("short", "who built this", "in short")),
        ("who built this quickly", "medium", ("short", "who built this", "quickly")),
        ("who built this in detail", "short", ("full", "who built this", "in detail")),
        ("read it all: who built this", "off", ("full", "who built this", "read it all")),
        (
            "tell me everything about this bridge",
            "short",
            ("full", "about this bridge", "tell me everything"),
        ),
        ("who built this", "off", ("off", "who built this", "")),
        ("who built this", "full", ("full", "who built this", "")),
        ("is the in detail series good?", "short", ("short", "is the in detail series good?", "")),
        ("a Quickly Band review", "medium", ("medium", "a Quickly Band review", "")),
    ],
)
def test_a_voice_cue_sets_the_level_for_one_question(question, detail, expected):
    assert spoken.resolve_spoken(question, detail, RC) == expected


def test_a_voice_cue_for_short_does_not_stop_the_speed_cue_from_choosing_quick_mode():
    level, text, _cue = spoken.resolve_spoken("quickly, who built this", "medium", RC)
    assert (level, text) == ("short", "who built this")
    assert research.resolve_mode("quickly, who built this", "auto")[0] == "quick"


def test_the_writer_rule_for_the_short_answer_is_in_the_prompt():
    system = research.WRITE_SYSTEM
    assert "spoken_short is the direct answer to the viewer's question" in system
    assert "The first sentence contains the answer itself" in system
    assert (
        "never begin with what the viewer is watching or paused on unless the question asked what is playing"
        in system
    )
    assert "no apology" in system and "one honest sentence" in system
    assert "friendly, knowledgeable" not in system


def _full_with(block: dict) -> str:
    return spoken.speech_text({"spoken_short": "The answer.", "blocks": [block]}, "full", RC)


def test_full_reads_a_quote_in_full():
    assert _full_with(
        {"type": "quote", "text": "The bridge is a marvel.", "source_url": "https://x.example"}
    ) == ("The answer. The bridge is a marvel.")


def test_full_reads_each_table_row_as_label_value_pairs():
    table = {
        "type": "table",
        "columns": ["Name", "Opened", "Length"],
        "rows": [["Harbour Bridge", "1932", "503 m"], ["Tower", "", "1"]],
    }
    assert _full_with(table) == (
        "The answer. Name: Harbour Bridge, Opened: 1932, Length: 503 m. Name: Tower, Length: 1."
    )


def test_full_reads_timeline_items_in_order():
    timeline = {
        "type": "timeline",
        "items": [{"t": "1:13", "label": "The arch is built"}, {"t": "", "label": "Opening day"}],
    }
    assert _full_with(timeline) == "The answer. At 1:13, The arch is built. Opening day."


def test_full_reads_text_heading_card_quote_table_and_timeline_in_page_order():
    answer = {
        "spoken_short": "The answer.",
        "blocks": [
            {"type": "heading", "text": "History"},
            {"type": "quote", "text": "A quote here."},
            {"type": "table", "columns": ["A"], "rows": [["one"]]},
            {"type": "timeline", "items": [{"t": "0:05", "label": "Start"}]},
            {"type": "card", "title": "Bridge", "subtitle": "Sydney"},
        ],
    }
    text = spoken.speech_text(answer, "full", RC)
    order = ["Next: History.", "A quote here.", "A: one.", "At 0:05, Start.", "Bridge, Sydney."]
    positions = [text.index(part) for part in order]
    assert positions == sorted(positions) and text.startswith("The answer.")


def test_the_medium_level_does_not_read_quotes_or_tables():
    answer = {
        "spoken_short": "The answer.",
        "blocks": [
            {"type": "quote", "text": "A quote here."},
            {"type": "table", "columns": ["A"], "rows": [["one"]]},
        ],
    }
    assert spoken.speech_text(answer, "medium", RC) == "The answer."


@pytest.mark.parametrize(
    "honest",
    [
        "I cannot find who built this bridge.",
        "I can't tell who built this bridge.",
        "I don't know who built this bridge.",
    ],
)
def test_an_honest_sentence_of_not_knowing_is_not_framing(honest):
    assert spoken.framing_problems(honest, "who built this bridge?", RC) == []


def test_a_long_short_line_is_cut_at_a_sentence_end_and_never_dropped():
    rc = ResearchConfig(spoken_short_max_chars=60)
    cut = spoken.cut_short("The bridge opened in 1932. It spans 503 metres across the harbour.", 60)
    assert cut == "The bridge opened in 1932."
    assert (
        spoken.cut_short("one two three four five six seven eight nine ten", 20)
        == "one two three four"
    )
    assert spoken.cut_short("short line.", rc.spoken_short_max_chars) == "short line."
