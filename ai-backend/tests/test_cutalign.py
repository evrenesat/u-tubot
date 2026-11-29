"""Carrying a film cut to another release by aligning the two subtitle files."""

from __future__ import annotations

import pytest

from utubot.config import CutsConfig
from utubot.cutalign import AlignRefused, fit_cues, map_ranges, match_cues, normalize

FPS_SCALE = 25 / 23.976
OFFSET_S = 3.0


def dialogue(count: int = 120, every: float = 9.0):
    return [
        (
            4 + i * every,
            4 + i * every + 3.5,
            f"This is the dialogue of scene number {i} of the film.",
        )
        for i in range(count)
    ]


def moved(cues, scale=FPS_SCALE, offset=OFFSET_S):
    return [(s * scale + offset, e * scale + offset, t) for s, e, t in cues]


CFG = CutsConfig()


class TestMatching:
    def test_text_is_compared_without_case_or_markup(self):
        assert normalize("  <i>Hello,</i> WORLD! ") == "i hello i world"
        assert normalize("Hello, world") == normalize("hello  WORLD")

    def test_short_and_repeated_lines_do_not_match(self):
        old = [
            (1, 2, "Yes."),
            (5, 6, "Where are you going tonight?"),
            (9, 10, "Where are you going tonight?"),
        ]
        new = [(2, 3, "Yes."), (6, 7, "Where are you going tonight?")]
        assert match_cues(old, new) == []


class TestFit:
    def test_an_offset_and_a_frame_rate_scale_are_recovered(self):
        old = dialogue()
        fit = fit_cues(old, moved(old), CFG)
        assert fit.scale == pytest.approx(FPS_SCALE, abs=1e-5)
        assert fit.offset_s == pytest.approx(OFFSET_S, abs=0.01)
        assert fit.inliers == fit.matches == 120
        assert fit.p95_error_ms <= 5

    def test_a_plain_offset_without_scale(self):
        old = dialogue()
        fit = fit_cues(old, moved(old, scale=1.0, offset=-12.5), CFG)
        assert fit.scale == pytest.approx(1.0, abs=1e-6)
        assert fit.offset_s == pytest.approx(-12.5, abs=0.01)

    def test_lines_that_only_one_file_has_are_ignored(self):
        old = dialogue()
        new = moved(old)[10:] + [(2000.0, 2003.0, "A line only the other release carries.")]
        fit = fit_cues(old, new, CFG)
        assert fit.matches == 110

    def test_a_few_wrong_matches_are_thrown_out(self):
        old = dialogue()
        new = moved(old)
        for i in (5, 40, 77):
            s, e, t = new[i]
            new[i] = (s + 400, e + 400, t)
        fit = fit_cues(old, new, CFG)
        assert fit.inliers == 117
        assert fit.scale == pytest.approx(FPS_SCALE, abs=1e-4)

    def test_another_edit_of_the_film_is_refused(self):
        old = dialogue()
        # a scene of 6 minutes was cut out in the middle: two clocks, not one
        new = [
            (s if i < 60 else s - 360, e if i < 60 else e - 360, t)
            for i, (s, e, t) in enumerate(old)
        ]
        with pytest.raises(AlignRefused):
            fit_cues(old, new, CFG)

    def test_a_long_stretch_at_another_time_is_refused_as_another_edit(self):
        old = dialogue()
        new = moved(old, scale=1.0, offset=0.0)
        new = [(s + (120 if 40 <= i < 100 else 0), e, t) for i, (s, e, t) in enumerate(new)]
        with pytest.raises(AlignRefused) as refused:
            fit_cues(old, new, CFG)
        assert refused.value.message

    def test_too_few_matching_lines_are_refused(self):
        old = dialogue(8)
        with pytest.raises(AlignRefused) as refused:
            fit_cues(old, moved(old), CFG)
        assert "too few" in refused.value.message

    def test_a_speed_far_from_one_is_refused(self):
        old = dialogue()
        with pytest.raises(AlignRefused) as refused:
            fit_cues(old, moved(old, scale=1.5), CFG)
        assert "speed" in refused.value.message

    def test_a_loose_fit_is_refused(self):
        old = dialogue()
        new = moved(old)
        new = [(s + (0.9 if i % 2 else -0.9), e, t) for i, (s, e, t) in enumerate(new)]
        with pytest.raises(AlignRefused) as refused:
            fit_cues(old, new, CFG)
        assert "within" in refused.value.message


class TestMapping:
    def test_kept_ranges_follow_the_map_and_are_clipped_to_the_new_length(self):
        old = dialogue()
        fit = fit_cues(old, moved(old), CFG)
        mapped = map_ranges(
            [(10_000, 20_000), (1_090_000, 1_200_000), (2_000_000, 2_100_000)], fit, 1_150_000
        )
        assert mapped[0] == (
            round(10 * FPS_SCALE * 1000 + 3000),
            round(20 * FPS_SCALE * 1000 + 3000),
        )
        assert mapped[1][1] == 1_150_000
        assert len(mapped) == 2  # the range past the end is dropped
