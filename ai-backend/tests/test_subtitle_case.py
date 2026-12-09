"""Subtitles in capitals, in sentence case: the shared vectors (`ai/subtitle_case_vectors.json`, also read by UtubotSubtitleCaseTest.java),
the whole-track rule, the detection thresholds, and the film subtitle path (`webvtt_of`) that hands the TV sentence-case cues."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from utubot.films import webvtt
from utubot.subtitle_case import is_all_caps, learn_names, normalize_all

VECTORS = json.loads(
    (Path(__file__).resolve().parents[2] / "ai" / "subtitle_case_vectors.json").read_text("utf-8")
)


@pytest.mark.parametrize("case", VECTORS["vectors"], ids=[v["name"] for v in VECTORS["vectors"]])
def test_shared_cue_vectors(case):
    assert normalize_all([case["in"]], case["lang"], case.get("names"))[0] == case["out"]


@pytest.mark.parametrize("case", VECTORS["tracks"], ids=[t["name"] for t in VECTORS["tracks"]])
def test_shared_track_vectors(case):
    assert normalize_all(case["in"], case["lang"]) == case["out"]


@pytest.mark.parametrize(
    "case", VECTORS["detection"], ids=[d["name"] for d in VECTORS["detection"]]
)
def test_shared_detection_thresholds(case):
    assert is_all_caps(case["text"]) is case["caps"]


def test_a_mixed_case_track_is_never_changed():
    texts = ["Hello there.", "How are you?", "I AM FINE"]
    assert normalize_all(texts, "en") == texts


def test_a_track_without_an_eligible_cue_is_judged_cue_by_cue():
    assert normalize_all(["OK.", "HELLO THERE, FRIEND."], "en") == ["OK.", "Hello there, friend."]


def test_names_are_learned_from_the_mixed_case_cues_of_the_title():
    learned = learn_names(["We met Sarah today.", "SARAH IS LATE NOW."])
    assert learned == {"sarah": "Sarah"}
    assert (
        normalize_all(["SARAH IS LATE NOW.", "WE ARE HERE NOW."], "en", learned)[0]
        == "Sarah is late now."
    )


def test_the_server_path_hands_the_tv_sentence_case_cues():
    cues = [(1.0, 2.0, "HELLO THERE, FRIEND."), (3.0, 4.0, "[MUSIC PLAYING]")]
    texts = normalize_all([text for _, _, text in cues], "en")
    body = webvtt([(s, e, t) for (s, e, _), t in zip(cues, texts, strict=True)])
    assert "Hello there, friend." in body
    assert "[MUSIC PLAYING]" in body
    assert "00:00:01.000 --> 00:00:02.000" in body
