from __future__ import annotations

import json
from pathlib import Path

import pytest

from utubot.config import CutsConfig, PlaybackConfig
from utubot.cuts import Unit, build_units, parse_chapters
from utubot.playback.candidates import (
    KIND_CHAPTER,
    KIND_SENTENCE_GAP,
    build_candidates,
    transcript_window,
)

FIXTURES = Path(__file__).parent / "fixtures" / "playback"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _units(segments: list) -> list[Unit]:
    rows = [(float(s), float(e), str(t)) for s, e, t in segments]
    return build_units(rows, CutsConfig(), rolling=False)


def _cands(units, **kw):
    kw.setdefault("onset_s", 0.0)
    kw.setdefault("cfg", PlaybackConfig())
    return build_candidates(units, **kw)


def test_debate_gaps_are_pauses_and_sentence_ends():
    units = _units(_load("debate.json")["segments"])
    got = _cands(units)
    times = [c.time_s for c in got]
    assert all(c.kind == KIND_SENTENCE_GAP for c in got)
    # 12.5 ends a unit with no punctuation and a 1.6 s pause follows: a gap at 12.5
    assert 12.5 in times
    # 22.0 ends a sentence, the pause after it is 0.5 s: below the sentence pause, no gap
    assert 22.0 not in times and 26.0 in times
    strengths = {c.time_s: c.strength for c in got}
    # the 4 s pause after 26.0 is stronger than the 1.6 s pause after 12.5
    assert strengths[26.0] > strengths[12.5]


def test_strength_grows_with_pause():
    units = [Unit(1, 0.0, 1.0, "a b"), Unit(2, 3.0, 4.0, "c d"), Unit(3, 10.0, 11.0, "e f")]
    got = {c.time_s: c.strength for c in _cands(units)}
    # pauses of 2.0 s (after 1.0) and 6.0 s (after 4.0): the longer pause is stronger
    assert set(got) == {1.0, 4.0}
    assert got[4.0] > got[1.0]


def test_monologue_without_pauses_has_no_gaps():
    units = _units(_load("monologue.json")["segments"])
    assert _cands(units) == []


def test_empty_transcript_gives_empty_list():
    assert _cands([]) == []
    assert _cands(None, words=None, chapters=None) == []
    assert _cands([], words=[], chapters=[]) == []


def test_candidates_are_after_onset_and_inside_horizon():
    units = _units(_load("debate.json")["segments"])
    cfg = PlaybackConfig(horizon_s=20.0)
    got = build_candidates(units, onset_s=10.0, cfg=cfg)
    assert got, "debate has gaps after 10 s"
    assert all(10.0 < c.time_s <= 30.0 for c in got)
    assert [c.time_s for c in got] == sorted(c.time_s for c in got)


def test_horizon_default_is_config_value():
    assert PlaybackConfig().horizon_s == 600.0
    assert PlaybackConfig().gap_min_s == 1.2
    assert PlaybackConfig().max_candidates == 40


def test_max_candidates_cap():
    units = [Unit(i, i * 3.0, i * 3.0 + 1.0, f"x{i}.") for i in range(1, 30)]
    got = _cands(units, cfg=PlaybackConfig(max_candidates=5))
    assert len(got) == 5
    assert [c.time_s for c in got] == sorted(c.time_s for c in got)


def test_dedupe_within_one_second():
    units = [Unit(1, 0.0, 1.0, "a."), Unit(2, 3.0, 3.5, "b."), Unit(3, 5.0, 6.0, "c.")]
    got = _cands(units, cfg=PlaybackConfig(dedupe_s=3.0))
    times = [c.time_s for c in got]
    for a, b in zip(times, times[1:], strict=False):
        assert b - a >= 3.0


def test_shot_cut_snaps_candidate_and_adds_detail():
    units = [Unit(1, 0.0, 4.0, "a b"), Unit(2, 5.5, 6.0, "c d")]
    got = _cands(units, shot_cuts=[4.2])
    assert len(got) == 1
    assert got[0].time_s == pytest.approx(4.2)
    assert "shot_cut" in got[0].detail
    plain = _cands(units)
    assert got[0].strength > plain[0].strength


def test_shot_cut_out_of_snap_range_does_not_move_candidate():
    units = [Unit(1, 0.0, 4.0, "a b"), Unit(2, 5.5, 6.0, "c d")]
    got = _cands(units, shot_cuts=[9.0])
    assert got[0].time_s == pytest.approx(4.0)
    assert "shot_cut" not in got[0].detail


def test_speaker_turn_adds_strength_and_detail_only():
    units = [Unit(1, 0.0, 4.0, "a b"), Unit(2, 5.5, 6.0, "c d")]
    plain = _cands(units)
    got = _cands(units, speaker_turns=[4.5])
    assert got[0].time_s == plain[0].time_s
    assert "speaker_turn" in got[0].detail
    assert got[0].strength > plain[0].strength


def test_chapter_wins_tie_with_gap_at_same_time():
    units = [Unit(1, 0.0, 4.0, "a b"), Unit(2, 5.5, 6.0, "c d")]
    got = _cands(units, chapters=[(4.0, "Market")])
    assert len(got) == 1
    assert got[0].kind == KIND_CHAPTER
    assert got[0].detail == "Market"


def test_chapters_from_description_and_segments():
    fx = _load("chapters.json")
    chapters = parse_chapters(fx["description"])
    assert chapters == [(0.0, "Intro"), (60.0, "The market"), (120.0, "Closing thoughts")]
    units = _units(fx["segments"])
    got = _cands(units, chapters=chapters)
    kinds = {c.kind for c in got}
    assert KIND_CHAPTER in kinds
    times = [c.time_s for c in got]
    assert 0.0 not in times, "a chapter at the onset is not after it"
    assert 60.0 in times and 120.0 in times


def test_words_only_transcript_gives_gaps_from_word_starts():
    words = [tuple(w) for w in _load("words_only.json")["words"]]
    got = _cands(None, words=words)
    times = [c.time_s for c in got]
    assert all(c.kind == KIND_SENTENCE_GAP for c in got)
    # "plant." (4.6) then next word at 9.0: a pause from the word start, 4.4 s, boundary at 4.6
    assert 4.6 in times
    # "left!" (10.6) then 15.5: a gap at 10.6
    assert 10.6 in times


def test_deterministic_across_runs():
    fx = _load("debate.json")
    units = _units(fx["segments"])
    chapters = parse_chapters(_load("chapters.json")["description"])
    kwargs = {"shot_cuts": [11.8, 40.5], "speaker_turns": [18.1], "chapters": chapters}
    first = _cands(units, **kwargs)
    second = _cands(units, **kwargs)
    assert first == second
    assert [repr(c) for c in first] == [repr(c) for c in second]


def test_window_lines_and_time_range():
    units = _units(_load("debate.json")["segments"])
    lines = transcript_window(units, 30.0, 60.0, 600.0)
    assert lines[0] == "00:00 Welcome to the debate tonight."
    assert lines[-1] == "00:52 Schools need more teachers."
    assert len(lines) == len(units)


def test_window_starts_one_minute_before_onset():
    units = [
        Unit(1, 10.0, 12.0, "early"),
        Unit(2, 100.0, 102.0, "onset"),
        Unit(3, 200.0, 201.0, "late"),
    ]
    lines = transcript_window(units, 100.0, 60.0, 600.0)
    assert lines == ["01:40 onset", "03:20 late"]
    lines = transcript_window(units, 100.0, 30.0, 600.0)
    assert lines == ["01:40 onset", "03:20 late"]


def test_window_is_cut_at_a_line_boundary():
    units = [Unit(i, float(i), float(i) + 1, "word " * 20) for i in range(1, 60)]
    lines = transcript_window(units, 0.0, 0.0, 600.0, max_chars=1000)
    assert lines
    assert sum(len(x) for x in lines) + len(lines) - 1 <= 1000
    assert all(x.endswith("word word word") or x.endswith("word") for x in lines)
    assert len(lines) < 59
    whole = transcript_window(units, 0.0, 0.0, 600.0, max_chars=10**6)
    assert len(whole) == 59
    assert lines == whole[: len(lines)]
