"""The spoken answer's sentences: the first one is cut at a clause so the voice starts after a few words, and a
sentence without a clause mark stays whole. Pure rules, no service (`ai/CONTRACT.md`, "Server speech")."""

from __future__ import annotations

from utubot.research_speech import FIRST_SEGMENT_MAX_CHARS, first_clause, split_sentences

PLAIN = "It is the harbour bridge, opened in 1932."
LONG_WITH_A_MARK = "a" * 100 + ", " + "b" * 60 + "."
LONG_WITHOUT_A_MARK = "c" * 200 + "."


def test_a_long_first_sentence_is_cut_at_a_clause():
    assert FIRST_SEGMENT_MAX_CHARS == 120
    assert split_sentences(LONG_WITH_A_MARK, 400, FIRST_SEGMENT_MAX_CHARS) == [
        "a" * 100 + ",",
        "b" * 60 + ".",
    ]
    assert first_clause(LONG_WITH_A_MARK, FIRST_SEGMENT_MAX_CHARS) == [
        "a" * 100 + ",",
        "b" * 60 + ".",
    ]


def test_a_first_sentence_without_a_mark_stays_whole():
    assert split_sentences(LONG_WITHOUT_A_MARK, 400, FIRST_SEGMENT_MAX_CHARS) == [
        LONG_WITHOUT_A_MARK
    ]
    assert first_clause(LONG_WITHOUT_A_MARK, FIRST_SEGMENT_MAX_CHARS) == [LONG_WITHOUT_A_MARK]


def test_only_the_first_sentence_is_cut_at_a_clause():
    second = "d" * 100 + ", " + "e" * 60 + "."
    assert split_sentences(f"{LONG_WITH_A_MARK} {second}", 400, FIRST_SEGMENT_MAX_CHARS) == [
        "a" * 100 + ",",
        "b" * 60 + ".",
        second,
    ]


def test_a_short_first_sentence_and_no_limit_keep_the_words():
    assert split_sentences(PLAIN, 400, FIRST_SEGMENT_MAX_CHARS) == [PLAIN]
    assert split_sentences(LONG_WITH_A_MARK, 400) == [LONG_WITH_A_MARK]
    assert split_sentences("One. Two! Three?", 400, FIRST_SEGMENT_MAX_CHARS) == [
        "One.",
        "Two!",
        "Three?",
    ]


def test_a_long_sentence_still_is_cut_at_a_space_when_it_has_to_be():
    assert split_sentences("f" * 500, 400, FIRST_SEGMENT_MAX_CHARS) == ["f" * 400, "f" * 100]
