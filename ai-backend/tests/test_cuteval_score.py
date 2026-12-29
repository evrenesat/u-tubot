from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from utubot.config import Config, CutEvalConfig
from utubot.cuteval.score import (
    Scene,
    boundary_errors,
    boundary_summary,
    collateral_s_per_hour,
    merge_spans,
    overlap_ms,
    precision,
    recall_weighted,
    removed_share,
    score_cut,
    worst_leak,
)

CFG = CutEvalConfig()
VIOLENCE = "violence"
SCENE_3 = Scene(10_000, 20_000, 3, VIOLENCE)


def test_merge_spans_sorts_joins_touching_and_drops_empty():
    spans = [(9_000, 8_000), (5_000, 5_000), (0, 2_000), (2_000, 3_000), (7_000, 9_000)]
    assert merge_spans(spans) == [(0, 3_000), (7_000, 9_000)]
    assert merge_spans([]) == []


def test_overlap_ms_counts_the_merged_coverage_once():
    skips = [(0, 6_000), (4_000, 10_000)]
    assert overlap_ms((0, 10_000), skips) == 10_000
    assert overlap_ms((12_000, 15_000), skips) == 0
    assert overlap_ms((0, 10_000), []) == 0


def test_a_scene_removed_whole_is_caught():
    skips = [(10_000, 20_000)]
    assert removed_share(SCENE_3, skips) == 1.0
    assert recall_weighted([SCENE_3], skips, CFG) == 1.0
    assert worst_leak([SCENE_3], skips, CFG) == 0
    assert boundary_errors([SCENE_3], skips, CFG) == [(0, 0)]
    assert boundary_summary([(0, 0)], CFG) == {"n": 1, "median_abs_ms": 0.0, "within_ok": 1.0}


def test_score_cut_of_a_scene_removed_whole():
    score = score_cut([SCENE_3], [(10_000, 20_000)], CFG, 600_000)
    assert set(score) == {
        "recall",
        "worst_leak",
        "precision",
        "collateral_s_per_hour",
        "boundary",
    }
    assert score["recall"] == 1.0
    assert score["worst_leak"] == 0
    assert score["precision"] == 1.0
    assert score["collateral_s_per_hour"] == 0.0
    assert score["boundary"] == {"n": 1, "median_abs_ms": 0.0, "within_ok": 1.0}


def test_half_a_scene_is_below_caught_frac():
    scene = Scene(10_000, 20_000, 2, VIOLENCE)
    skips = [(10_000, 15_000)]
    assert removed_share(scene, skips) == 0.5
    assert recall_weighted([scene], skips, CFG) == 0.5
    assert worst_leak([scene], skips, CFG) == 2
    assert boundary_errors([scene], skips, CFG) == []
    assert boundary_summary([], CFG) == {"n": 0, "median_abs_ms": None, "within_ok": None}


def test_intensity_weights_scale_the_recall():
    mild = Scene(0, 4_000, 1, VIOLENCE)
    severe = Scene(10_000, 13_000, 3, VIOLENCE)
    skips = [(10_000, 13_000)]
    expected = 4 * 3_000 / (4 * 3_000 + 1 * 4_000)
    assert recall_weighted([mild, severe], skips, CFG) == pytest.approx(expected)
    assert worst_leak([mild, severe], skips, CFG) == 1


def test_a_skip_away_from_every_scene_is_collateral():
    scenes = [Scene(10_000, 20_000, 2, VIOLENCE)]
    duration_ms = 3_600_000
    skips = [(100_000, 103_000)]
    assert precision(scenes, skips, CFG) == 0.0
    assert precision(scenes, skips, CFG) < 1.0
    assert collateral_s_per_hour(scenes, skips, CFG, duration_ms) == pytest.approx(
        3 * 3600 / (duration_ms / 1000)
    )


def test_a_skip_hanging_over_a_scene_edge_is_half_collateral():
    scenes = [Scene(10_000, 20_000, 2, VIOLENCE)]
    skips = [(18_000, 26_000)]
    assert precision(scenes, skips, CFG) == 0.5
    assert collateral_s_per_hour(scenes, skips, CFG, 3_600_000) == pytest.approx(4.0)


def test_boundary_errors_are_signed_and_summarised():
    skips = [(8_500, 20_500)]
    assert boundary_errors([SCENE_3], skips, CFG) == [(-1_500, 500)]
    assert boundary_summary([(-1_500, 500)], CFG) == {
        "n": 1,
        "median_abs_ms": 1_000.0,
        "within_ok": 1.0,
    }
    assert boundary_summary([(-3_000, 0)], CFG)["within_ok"] == 0.5
    assert boundary_summary([(-3_000, -2_500)], CFG)["within_ok"] == 0.0


def test_the_skip_with_the_largest_overlap_gives_the_boundary():
    scene = Scene(10_000, 20_000, 3, VIOLENCE)
    skips = [(9_500, 15_000), (15_500, 20_500)]
    assert merge_spans(skips) == [(9_500, 15_000), (15_500, 20_500)]
    assert removed_share(scene, skips) == pytest.approx(0.95)
    assert worst_leak([scene], skips, CFG) == 0
    assert boundary_errors([scene], skips, CFG) == [(-500, -5_000)]


def test_nothing_labelled_and_nothing_removed():
    assert recall_weighted([], [(0, 1_000)], CFG) is None
    assert recall_weighted([Scene(5_000, 5_000, 3, VIOLENCE)], [(0, 10_000)], CFG) is None
    assert removed_share(Scene(5_000, 5_000, 3, VIOLENCE), [(0, 10_000)]) == 0.0
    assert worst_leak([Scene(5_000, 5_000, 3, VIOLENCE)], [], CFG) == 0
    assert precision([SCENE_3], [], CFG) is None
    assert collateral_s_per_hour([SCENE_3], [], CFG, 600_000) == 0.0


def test_overlapping_skips_are_not_counted_twice():
    scene = Scene(0, 10_000, 3, VIOLENCE)
    skips = [(0, 6_000), (4_000, 10_000)]
    assert merge_spans(skips) == [(0, 10_000)]
    assert removed_share(scene, skips) == 1.0
    assert recall_weighted([scene], skips, CFG) == 1.0
    assert precision([scene], skips, CFG) == 1.0
    assert boundary_errors([scene], skips, CFG) == [(0, 0)]


def test_intensity_weights_hold_one_per_level():
    with pytest.raises(ValidationError):
        CutEvalConfig(intensity_weights=[1.0, 2.0])
    with pytest.raises(ValidationError):
        CutEvalConfig(intensity_weights=[1.0, 2.0, 4.0, 8.0])
    with pytest.raises(ValueError):
        recall_weighted([Scene(0, 1_000, 4, VIOLENCE)], [(0, 1_000)], CFG)


def test_config_and_example_carry_the_same_cut_eval_defaults():
    assert Config().cut_eval.caught_frac == 0.8
    assert Config().cut_eval.intensity_weights == [1.0, 2.0, 4.0]
    assert Config().cut_eval.boundary_ok_s == 2.0
    assert Config().cut_eval.pad_s == 2.0
    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    section = tomllib.loads(example.read_text())["cut_eval"]
    defaults = CutEvalConfig().model_dump()
    assert set(section) == set(defaults)
    for key, value in section.items():
        assert defaults[key] == value, key
