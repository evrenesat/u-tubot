"""UTB-739-1: the spoken stop phrase is found at the end of a transcript and removed."""

from __future__ import annotations

from utubot.stopphrase import strip_stop_phrase

DEFAULTS = ["send it jarvis", "goodbye jarvis"]


def test_tail_phrase_is_removed():
    assert strip_stop_phrase("what is the capital of France send it jarvis", DEFAULTS) == (
        "what is the capital of France",
        True,
    )


def test_final_punctuation_and_capitals():
    assert strip_stop_phrase("What is it? Send it, Jarvis.", DEFAULTS) == ("What is it?", True)


def test_name_word_may_be_close():
    assert strip_stop_phrase("what is it send it jarvus", DEFAULTS) == ("what is it", True)
    assert strip_stop_phrase("what is it send it jervis", DEFAULTS) == ("what is it", True)


def test_a_very_different_name_does_not_match():
    assert strip_stop_phrase("what is it send it jar", DEFAULTS) == (
        "what is it send it jar",
        False,
    )
    assert strip_stop_phrase("what is it send it service", DEFAULTS) == (
        "what is it send it service",
        False,
    )


def test_a_phrase_in_the_middle_is_not_stripped():
    text = "send it jarvis and then call him"
    assert strip_stop_phrase(text, DEFAULTS) == (text, False)


def test_the_longer_phrase_wins():
    assert strip_stop_phrase("what is it send it jarvis", ["jarvis", "send it jarvis"]) == (
        "what is it",
        True,
    )


def test_empty_inputs():
    assert strip_stop_phrase("", DEFAULTS) == ("", False)
    assert strip_stop_phrase("what is it", []) == ("what is it", False)
    assert strip_stop_phrase("what is it", ["", "  "]) == ("what is it", False)


def test_a_text_that_is_only_the_phrase():
    assert strip_stop_phrase("Send it, Jarvis.", DEFAULTS) == ("", True)


def test_turkish_dotted_i_does_not_raise():
    assert strip_stop_phrase("İstanbul'un capitali nedir send it jarvis", DEFAULTS) == (
        "İstanbul'un capitali nedir",
        True,
    )
