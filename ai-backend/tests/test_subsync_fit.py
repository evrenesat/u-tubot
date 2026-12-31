"""The subtitle-sync fit (checkpoint a1): anchors to a verdict, the frame-rate ratios, and no change.

The anchors are built by hand (a list per window, `delta = sub_s - film_s`); one test runs the real
`subsync.text_anchors` end to end to pin the convention (offset is minus the median delta at scale 1).
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from utubot.captions.types import Cue, Word
from utubot.config import FilmsConfig, FilmSyncConfig
from utubot.subsync import TextAnchor, _free_scale, fit_anchors, retime, text_anchors
from utubot.subsync_fit import (
    DIFFERENT_CUT,
    IN_SYNC,
    SHIFT,
    UNCERTAIN,
    SyncResult,
    fit,
)

R = 25.0 / 23.976  # the first frame-rate pair's ratio


def _anchor(cue: int, sub_s: float, film_s: float) -> TextAnchor:
    return TextAnchor(cue, sub_s, film_s, 1.0)


def _delta_window(
    deltas: list[float], first_s: float = 5.0, step_s: float = 10.0
) -> list[TextAnchor]:
    """One window: each anchor's film time steps by `step_s`, its cue starts `delta` later."""
    out = []
    for i, delta in enumerate(deltas):
        film_s = first_s + i * step_s
        out.append(_anchor(i, film_s + delta, film_s))
    return out


def _frame_rate_windows(
    n_windows: int, per_window: int, lead_s: float, direction: str
) -> list[list[TextAnchor]]:
    """Windows whose cues sit on the 23.976-against-25 clock: `sub = film * R + lead` (or `/ R`)."""
    windows = []
    cue = 0
    for w in range(n_windows):
        window = []
        for k in range(per_window):
            film_s = w * per_window * 10.0 + k * 10.0 + 5.0
            sub_s = film_s * R + lead_s if direction == "ahead" else film_s / R + lead_s
            window.append(_anchor(cue, sub_s, film_s))
            cue += 1
        windows.append(window)
    return windows


class TestConfig:
    def test_defaults_match_the_plan(self):
        cfg = FilmSyncConfig()
        assert cfg.min_anchors == 12
        assert cfg.min_windows == 2
        assert cfg.inlier_share == 0.7
        assert cfg.tolerance_s == 0.5
        assert cfg.scale_gain == 0.2
        assert cfg.cut_spread_s == 1.5
        assert cfg.dead_band_ms == 250
        assert cfg.max_offset_s == 600.0
        assert cfg.max_median_error_ms == 250
        assert cfg.max_bytes == 2 * 1024 * 1024 * 1024
        assert cfg.window_timeout_s == 45.0
        assert cfg.job_timeout_s == 180.0
        assert cfg.max_jobs == 1
        assert cfg.evidence_max_files == 200

    def test_films_carries_the_sync_config(self):
        assert isinstance(FilmsConfig().sync, FilmSyncConfig)

    def test_example_documents_every_key(self):
        text = (Path(__file__).resolve().parents[1] / "config.example.toml").read_text()
        for name in FilmSyncConfig.model_fields:
            assert f"# {name} =" in text, name


class TestRules:
    def test_no_anchors_is_uncertain(self):
        result = fit([[], []], FilmSyncConfig())
        assert result.verdict == UNCERTAIN
        assert result.confidence == "low"
        assert (result.anchors, result.windows) == (0, 0)
        assert result.offset_ms == 0 and result.scale == 1.0 and result.median_error_ms == 0
        assert "Nothing was changed" in result.message()

    def test_too_few_anchors_is_uncertain(self):
        windows = [_delta_window([2.4] * 5), _delta_window([2.4] * 6)]
        result = fit(windows, FilmSyncConfig())
        assert result.verdict == UNCERTAIN
        assert result.anchors == 11

    def test_too_few_windows_is_uncertain_and_empty_ones_do_not_count(self):
        result = fit([_delta_window([2.4] * 12), [], []], FilmSyncConfig())
        assert result.verdict == UNCERTAIN
        assert result.windows == 1

    def test_identity_is_in_sync(self):
        deltas = [0.05, -0.03, 0.02, -0.05, 0.04, -0.02]
        result = fit([_delta_window(deltas), _delta_window(deltas)], FilmSyncConfig())
        assert result.verdict == IN_SYNC
        assert result.confidence == "medium"
        assert result.scale == 1.0
        assert abs(result.offset_ms) <= 50
        assert "Nothing was changed" in result.message()

    def test_constant_shift_is_applied(self):
        deltas = [2.4, 2.42, 2.38, 2.41, 2.39, 2.40]
        result = fit([_delta_window(deltas), _delta_window(deltas)], FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "medium"
        assert result.scale == 1.0
        assert result.offset_ms == -2400
        assert result.message() == (
            "It looks like the subtitles come 2.4 s too late, but this is not certain."
        )

    def test_shift_behind_moves_cues_later(self):
        deltas = [-1.5] * 12
        result = fit([_delta_window(deltas[:6]), _delta_window(deltas[6:])], FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.offset_ms == 1500
        assert "come 1.5 s too early" in result.message()

    def test_only_a_sure_shift_promises_that_the_cues_move(self):
        early = SyncResult(SHIFT, 2_400, 1.0, "high", 36, 4, 0)
        assert early.message() == (
            "The subtitles come 2.4 s too early; syncing moves every cue 2.4 s later."
        )
        late = replace(early, offset_ms=-1_500)
        assert late.message() == (
            "The subtitles come 1.5 s too late; syncing moves every cue 1.5 s earlier."
        )
        assert "syncing" not in replace(early, confidence="medium").message()

    def test_frame_rate_ratio_wins_over_scale_one(self):
        windows = _frame_rate_windows(4, 3, 5.0, "ahead")
        result = fit(windows, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "medium"
        assert result.scale == pytest.approx(23.976 / 25.0, abs=1e-6)
        assert result.offset_ms == pytest.approx(-5.0 * (23.976 / 25.0) * 1000, abs=3)
        assert "frame rate" in result.message()

    def test_the_other_direction_too(self):
        windows = _frame_rate_windows(4, 3, 2.0, "slow")
        result = fit(windows, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.scale == pytest.approx(R, abs=1e-6)
        assert result.offset_ms == pytest.approx(-2.0 * R * 1000, abs=3)

    def test_scale_one_stays_when_the_gain_is_not_reached(self):
        windows = _frame_rate_windows(4, 3, 5.0, "ahead")
        result = fit(windows, FilmSyncConfig(scale_gain=1.0))
        assert result.scale == 1.0
        assert (
            result.verdict == UNCERTAIN
        )  # the scale-1 line does not hold the anchors closely enough

    def test_a_ratio_needs_anchors_from_three_windows(self):
        windows = _frame_rate_windows(2, 6, 5.0, "ahead")
        result = fit(windows, FilmSyncConfig())
        assert result.scale == 1.0
        assert result.verdict == UNCERTAIN

    def test_windows_that_disagree_are_a_different_cut(self):
        windows = [
            _delta_window([0.0] * 6, first_s=5.0),
            _delta_window([3.0] * 6, first_s=205.0),
        ]
        result = fit(windows, FilmSyncConfig())
        assert result.verdict == DIFFERENT_CUT
        assert result.confidence == "low"
        assert "different cut" in result.message()

    def test_scattered_windows_that_agree_are_uncertain(self):
        deltas = [0.5, 0.9, 1.3, 1.7, 2.1, 2.5]
        result = fit(
            [_delta_window(deltas), _delta_window(deltas, first_s=205.0)], FilmSyncConfig()
        )
        assert result.verdict == UNCERTAIN
        assert result.confidence == "low"

    def test_dead_band_changes_nothing(self):
        # the median lead is 0.2 s (below the 250 ms band) but no single delta sits within the
        # 0.5 s tolerance of zero for the identity: 11 at 0.2, 3 at 0.62, 6 at -0.95.
        windows = [
            _delta_window([0.2, 0.2, 0.62, -0.95, 0.2, -0.95]),
            _delta_window([0.2, 0.62, -0.95, 0.2, -0.95, 0.2], first_s=105.0),
            _delta_window([0.2, -0.95, 0.2, 0.62, -0.95, 0.2, 0.2, 0.2], first_s=205.0),
        ]
        result = fit(windows, FilmSyncConfig())
        assert result.verdict == IN_SYNC
        assert result.confidence == "medium"
        assert result.scale == 1.0
        assert result.offset_ms == -200

    def test_an_offset_beyond_max_is_uncertain(self):
        deltas = [700.0, 700.02, 699.98]
        windows = [_delta_window(deltas, first_s=w * 35.0 + 5.0) for w in range(4)]
        result = fit(windows, FilmSyncConfig())
        assert result.verdict == UNCERTAIN
        assert result.offset_ms == pytest.approx(-700000, abs=30)

    def test_a_loose_line_is_uncertain(self):
        deltas = [1.0, 2.0] * 6
        windows = [
            _delta_window(deltas[w * 3 : w * 3 + 3], first_s=w * 35.0 + 5.0) for w in range(4)
        ]
        result = fit(windows, FilmSyncConfig())
        assert result.verdict == UNCERTAIN
        assert result.median_error_ms == 500


class TestResult:
    def test_counts_and_scale_travel_with_the_verdict(self):
        result = fit([_delta_window([2.4] * 6), _delta_window([2.4] * 6)], FilmSyncConfig())
        assert isinstance(result, SyncResult)
        assert result.anchors == 12 and result.windows == 2

    def test_frozen(self):
        result = fit([_delta_window([2.4] * 6), _delta_window([2.4] * 6)], FilmSyncConfig())
        with pytest.raises(FrozenInstanceError):
            result.verdict = SHIFT


def test_the_convention_holds_from_real_text_anchors():
    """The whole chain: cues 2.4 s ahead of the words, `text_anchors`, then `fit` -> offset -2400 ms."""
    cues: list[Cue] = []
    words: list[Word] = []
    for i in range(12):
        text = f"unique phrase number {i} about nothing else"
        start = i * 3.0
        cues.append(Cue(start + 2.4, start + 5.4, [text]))
        for j, token in enumerate(text.split()):
            words.append(Word(start + j * 0.4, start + j * 0.4 + 0.35, token))
    anchors = text_anchors(words, cues)
    assert len(anchors) == 12
    result = fit([anchors[:6], anchors[6:]], FilmSyncConfig())
    assert result.verdict == SHIFT
    assert result.scale == 1.0
    assert result.offset_ms == pytest.approx(-2400, abs=60)


FILM_DURATION_S = 7200.0
TABLE_WINDOWS = 5
TABLE_PER_WINDOW = 6


def _table_windows(builder, n_windows: int = TABLE_WINDOWS, per_window: int = TABLE_PER_WINDOW):
    windows = []
    cue = 0
    for w in range(n_windows):
        window = []
        for k in range(per_window):
            film_s = 30.0 + w * 1400.0 + k * 60.0
            window.append(TextAnchor(cue, builder(w, k, film_s), film_s, 1.0))
            cue += 1
        windows.append(window)
    return windows


class TestAnchorFitTable:
    def test_constant_shift_is_high_confidence(self):
        windows = _table_windows(lambda w, k, film: film + 2.4)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.offset_ms == pytest.approx(-2400, abs=150)
        assert result.confidence == "high"
        assert result.scale == 1.0

    def test_small_shift_is_in_sync(self):
        windows = _table_windows(lambda w, k, film: film + 0.1)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == IN_SYNC
        assert result.confidence == "high"
        assert result.offset_ms == 0
        assert result.scale == 1.0

    def test_frame_rate_ratio_snaps_and_offsets(self):
        ratio = 25.0 / 23.976
        windows = _table_windows(lambda w, k, film: film * ratio + 1.1)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "high"
        assert result.scale == pytest.approx(23.976 / 25.0, abs=1e-6)
        assert result.offset_ms == pytest.approx(-1.1 * (23.976 / 25.0) * 1000, abs=150)

    def test_one_sixth_wrong_anchors_keep_the_offset(self):
        def builder(w, k, film):
            if k == 2:
                return film + 9.0
            return film + 2.4

        windows = _table_windows(builder)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "medium"
        assert result.offset_ms == pytest.approx(-2400, abs=200)

    def test_one_third_wrong_anchors_is_uncertain(self):
        def builder(w, k, film):
            if k in (2, 4):
                return film + 9.0
            return film + 2.4

        windows = _table_windows(builder)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == UNCERTAIN
        assert result.confidence == "low"

    def test_two_step_offsets_are_a_different_cut(self):
        windows = _table_windows(lambda w, k, film: film + (2.4 if w < 2 else 22.0), n_windows=4)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == DIFFERENT_CUT
        cues = [Cue(10.0, 12.0, ["One"]), Cue(20.0, 22.0, ["Two"])]
        moved = retime(cues, result)
        assert [(c.start, c.end) for c in moved] == [(10.0, 12.0), (20.0, 22.0)]
        assert [(c.start, c.end) for c in cues] == [(10.0, 12.0), (20.0, 22.0)]

    def test_one_window_of_three_anchors_is_uncertain_low(self):
        window = [
            TextAnchor(0, 32.4, 30.0, 1.0),
            TextAnchor(1, 92.4, 90.0, 1.0),
            TextAnchor(2, 152.4, 150.0, 1.0),
        ]
        result = fit_anchors([window], FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == UNCERTAIN
        assert result.confidence == "low"

    def test_offset_beyond_max_is_uncertain(self):
        windows = _table_windows(lambda w, k, film: film + 900.0)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == UNCERTAIN

    def test_retime_moves_cues_and_drops_those_before_zero(self):
        windows = _table_windows(lambda w, k, film: film + 2.4)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == SHIFT
        first = Cue(10.0, 12.0, ["One"], words=[Word(10.0, 12.0, "One")])
        second = Cue(0.5, 1.0, ["Two"])
        cues = [first, second]
        moved = retime(cues, result)
        assert len(moved) == 1
        assert moved[0].start == pytest.approx(7.6)
        assert moved[0].end == pytest.approx(9.6)
        assert moved[0].words is None
        assert cues[0].start == 10.0 and cues[0].end == 12.0 and cues[0].words is not None
        assert len(cues) == 2

    def test_three_windows_of_anchors_are_medium_confidence(self):
        windows = _table_windows(lambda w, k, film: film + 2.4, n_windows=3)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "medium"
        assert result.scale == 1.0
        assert result.offset_ms == pytest.approx(-2400, abs=150)

    def test_short_film_constant_shift_keeps_scale_one(self):
        windows = [_delta_window([2.4] * 7, first_s=10.0 + w * 70.0, step_s=8.0) for w in range(4)]
        result = fit_anchors(windows, 300.0, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "high"
        assert result.scale == 1.0
        assert result.offset_ms == pytest.approx(-2400, abs=150)
        moved = retime([Cue(10.0, 12.0, ["One"])], result)
        assert moved[0].start == pytest.approx(7.6)

    def test_four_windows_of_frame_rate_anchors_are_high_confidence(self):
        windows = _frame_rate_windows(4, 7, 0.0, "ahead")
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "high"
        assert result.anchors == 28
        assert result.windows == 4
        assert result.scale == pytest.approx(23.976 / 25.0, abs=1e-6)
        assert result.offset_ms == pytest.approx(0, abs=30)

    def test_scattered_zero_and_three_second_anchors_are_a_different_cut(self):
        windows = [
            _delta_window([0.0] * 6, first_s=5.0),
            _delta_window([0.0] * 6, first_s=205.0),
            _delta_window([3.0] * 6, first_s=405.0),
        ]
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == DIFFERENT_CUT
        assert result.confidence == "low"
        assert result.inlier_share < FilmSyncConfig().inlier_share
        assert "different cut" in result.message()

    def test_p95_outlier_among_twenty_five_anchors_keeps_high_confidence(self):
        def builder(w, k, film):
            return film + (3.0 if w == 4 and k == 4 else 0.1)

        windows = _table_windows(builder, n_windows=5, per_window=5)
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == IN_SYNC
        assert result.confidence == "high"
        assert result.p95_error_ms == 100
        assert result.p95_error_ms < 3000

    def test_jittered_frame_rate_anchors_outside_snap_tolerance_still_fit(self):
        ratio = 25.0 / 23.976
        windows = []
        cue = 0
        for w in range(4):
            window = []
            for k in range(5):
                film_s = w * 200.0 + k * 10.0 + 5.0
                jitter = 0.35 if cue % 2 == 0 else -0.35
                window.append(_anchor(cue, film_s * ratio + 2.0 + jitter, film_s))
                cue += 1
            windows.append(window)
        cfg = FilmSyncConfig()
        free = _free_scale([anchor for window in windows for anchor in window])
        assert free is not None and abs(free - 23.976 / 25.0) > cfg.scale_snap_tolerance
        result = fit_anchors(windows, FILM_DURATION_S, cfg)
        assert result.verdict == SHIFT
        assert result.scale == pytest.approx(23.976 / 25.0, abs=1e-9)

    def test_retime_rescales_and_shifts_with_the_frame_rate(self):
        windows = _frame_rate_windows(4, 7, 2.0, "ahead")
        result = fit_anchors(windows, FILM_DURATION_S, FilmSyncConfig())
        assert result.verdict == SHIFT
        assert result.confidence == "high"
        assert result.scale == pytest.approx(23.976 / 25.0, abs=1e-6)
        assert result.offset_ms == pytest.approx(-2.0 * (23.976 / 25.0) * 1000, abs=3)
        first = Cue(10.0, 12.0, ["One"], words=[Word(10.0, 12.0, "One")])
        second = Cue(0.5, 1.0, ["Two"])
        cues = [first, second]
        moved = retime(cues, result)
        assert len(moved) == 1
        assert moved[0].start == pytest.approx(7.6724, abs=0.01)
        assert moved[0].end == pytest.approx(9.5905, abs=0.01)
        assert moved[0].words is None
        assert cues[0].start == 10.0 and cues[0].end == 12.0 and cues[0].words is not None
        assert len(cues) == 2
