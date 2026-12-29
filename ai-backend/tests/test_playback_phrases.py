"""The fixed skip phrases (UTB-762 checkpoint 4): the table, the accents, the numbers, the cap."""

from __future__ import annotations

import pytest

from utubot.config import PlaybackConfig
from utubot.playback import phrases
from utubot.playback.phrases import Phrase
from utubot.playback.resolver import KINDS

MAX_S = PlaybackConfig().say_skip_max_s
SPM = PlaybackConfig().seconds_per_minute

# every phrase of every table, with the kind it must give
KIND_PHRASES = [
    ("skip this scene", "scene"),
    ("skip the scene", "scene"),
    ("next scene", "scene"),
    ("bu sahneyi atla", "scene"),
    ("sahneyi atla", "scene"),
    ("sla deze scene over", "scene"),
    ("sla de scene over", "scene"),
    ("skip the intro", "intro"),
    ("giris atla", "intro"),
    ("girisi atla", "intro"),
    ("sla de intro over", "intro"),
    ("skip the recap", "recap"),
    ("ozeti atla", "recap"),
    ("sla de samenvatting over", "recap"),
    ("skip the credits", "credits"),
    ("jenerigi atla", "credits"),
    ("sla de aftiteling over", "credits"),
    ("skip the sponsor", "sponsor"),
    ("reklami atla", "sponsor"),
    ("sla de reclame over", "sponsor"),
]

SECONDS_PHRASES = [
    ("skip 2 minutes", 120.0),
    ("skip 1 minute", 60.0),
    ("skip 30 seconds", 30.0),
    ("skip 1 second", 1.0),
    ("120 saniye atla", 120.0),
    ("3 dakika atla", 180.0),
    ("sla 90 seconden over", 90.0),
    ("sla 2 minuten over", 120.0),
]


@pytest.mark.parametrize("text,kind", KIND_PHRASES)
def test_every_phrase_of_every_table(text, kind):
    assert phrases.parse(text) == Phrase(kind=kind, seconds=None)
    assert kind in KINDS


@pytest.mark.parametrize("text,seconds", SECONDS_PHRASES)
def test_every_number_phrase(text, seconds):
    assert phrases.parse(text) == Phrase(kind=None, seconds=seconds)


def test_skip_two_minutes_is_two_minutes():
    assert phrases.parse("Skip 2 minutes") == Phrase(kind=None, seconds=120.0)


@pytest.mark.parametrize("text", ["skip", "skip it", "these guys are talking", "", "   ", "next"])
def test_a_sentence_that_is_not_a_skip_gives_none(text):
    assert phrases.parse(text) is None


@pytest.mark.parametrize(
    "text,kind",
    [
        ("Skip This Scene", "scene"),
        ("  skip   the   scene.  ", "scene"),
        ("bu SAHNEYI atla", "scene"),
        ("GIRIŞ atla", "intro"),
        ("giriş atla", "intro"),
        ("ÖZETİ atla", "recap"),
        ("JENERİĞİ atla", "credits"),
        ("REKLAMI atla", "sponsor"),
        ("Sla deze scene over!", "scene"),
    ],
)
def test_case_and_accents_do_not_matter(text, kind):
    assert phrases.parse(text) == Phrase(kind=kind, seconds=None)


def test_a_number_written_out_is_not_a_skip():
    assert phrases.parse("iki dakika atla") is None
    assert phrases.parse("skip two minutes") is None


def test_a_phrase_inside_a_longer_sentence_is_still_found():
    assert phrases.parse("these guys are politicians talking, skip this scene") == Phrase(
        kind="scene", seconds=None
    )
    assert phrases.parse("Ok, skip 2 minutes from here please") == Phrase(kind=None, seconds=120.0)


def test_more_than_the_cap_is_not_a_skip():
    assert phrases.parse(f"skip {int(MAX_S / SPM) + 1} minutes") is None
    assert phrases.parse(f"skip {int(MAX_S / SPM)} minutes") == Phrase(kind=None, seconds=MAX_S)


def test_the_cap_is_the_one_passed():
    pb = PlaybackConfig(say_skip_max_s=60.0)
    assert phrases.parse("skip 5 minutes", pb) is None
    assert phrases.parse("skip 1 minute", pb) == Phrase(kind=None, seconds=60.0)


def test_the_default_cap_is_the_config_default():
    assert phrases.parse(f"skip {int(MAX_S / SPM) + 1} minutes") is None
    assert phrases.parse("skip 1 minute") == Phrase(kind=None, seconds=SPM)


def test_the_minute_unit_is_the_config_one():
    """The conversion and the explanation read the same `[playback] seconds_per_minute`."""
    pb = PlaybackConfig(seconds_per_minute=90.0)
    assert phrases.parse("skip 2 minutes", pb) == Phrase(kind=None, seconds=180.0)
    assert phrases.parse("skip 2 minutes") == Phrase(kind=None, seconds=120.0)


@pytest.mark.parametrize(
    "text", ["skip 0 seconds", "skip 0 minutes", "0 saniye atla", "sla 0 seconden over"]
)
def test_zero_is_not_a_skip(text):
    """A skip of nothing is not a skip: the answer would be a seek back to the same position."""
    assert phrases.parse(text) is None
