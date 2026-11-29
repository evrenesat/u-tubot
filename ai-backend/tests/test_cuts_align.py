"""cuts_align: carry a film cut across a release by aligning the two subtitle files, no model."""

from __future__ import annotations

from utubot.cuts_align import align_cut_to_stream, match_cues, texts_agree


def cues(n: int, *, every: float = 10.0, start: float = 5.0, text="Line {i}"):
    return [(start + i * every, start + i * every + 4.0, text.format(i=i)) for i in range(n)]


def config(**kw):
    return kw


class TestMatch:
    def test_shared_lines_are_paired_in_order(self):
        source = cues(6)
        # Same lines, shifted by 7 s on the target.
        target = [(s + 7, e + 7, t) for s, e, t in source]
        pairs = match_cues(source, target)
        assert len(pairs) == 6
        assert all(round(b - a, 3) == 7.0 for a, b in pairs)

    def test_texts_agree_drops_grammar_but_keeps_the_story_tokens(self):
        assert texts_agree("the quick brown fox jumps", "quick brown fox jumps high")
        assert not texts_agree("the quick brown fox", "a completely different sentence here")
        assert not texts_agree("only words", "with no story tokens left")


class TestSameFrameRate:
    def test_only_an_offset_shifts_the_cut(self):
        # 24 min film, target 24 min too, every line 8 s later.
        source = cues(60, every=24.0)
        target = [(s + 8, e + 8, t) for s, e, t in source]
        parts = [(120_000, 240_000), (480_000, 600_000)]  # two kept ranges of the source
        align = align_cut_to_stream(
            source,
            target,
            parts,
            60 * 24 * 1000,
            60 * 24 * 1000,
            **config(min_matches=4, max_error_s=1.5, scale_slack=0.05),
            from_release_key="A.mkv|1",
        )
        assert align is not None
        assert align.matched == 60
        assert align.scale == 1.0
        assert align.offset_s == 8.0
        assert align.error_s == 0.0
        # The kept ranges shift by the offset, nothing else.
        assert align.parts == [[128_000, 248_000], [488_000, 608_000]]

    def test_a_scale_of_one_within_the_frame_rate_tolerance(self):
        # 23.976 -> 24 stream: the scale is 24/23.976, explained by the frame-rate pairs.
        ratio = 24.0 / 23.976
        source = cues(60, every=24.0)
        target = [(round(s * ratio, 3), round(e * ratio, 3), t) for s, e, t in source]
        align = align_cut_to_stream(
            source,
            target,
            [(0, 300_000)],
            60 * 24 * 1000,
            int(60 * 24 * 1000 * ratio),
            **config(min_matches=4, max_error_s=1.5, scale_slack=0.05),
            from_release_key="B.mkv|1",
        )
        assert align is not None
        assert abs(align.scale - ratio) < 0.001
        assert align.error_s < 0.1


class TestFrameRateChange:
    def test_23_976_to_25_scales_the_cut(self):
        # The source is 23.976 fps, the stream 25 fps: target time = source * 25/23.976.
        ratio = 25.0 / 23.976
        source = cues(80, every=30.0)
        target = [(s * ratio, e * ratio, t) for s, e, t in source]
        parts = [(60 * 1000, 180 * 1000)]  # a 2 min kept range of the source
        align = align_cut_to_stream(
            source,
            target,
            parts,
            int(90 * 1000 * len(source)),
            int(90 * 1000 * len(source) * ratio),
            **config(min_matches=8, max_error_s=1.5, scale_slack=0.05),
            from_release_key="ntsc.mkv|1",
        )
        assert align is not None
        assert align.matched == len(source)
        assert abs(align.scale - ratio) < 1e-4, align.scale
        assert align.error_s < 0.05
        # The kept range is stretched by the same ratio.
        assert align.parts[0][0] == round(60_000 * ratio)
        assert align.parts[0][1] == round(180_000 * ratio)

    def test_offset_and_scale_together(self):
        ratio = 25.0 / 23.976
        offset = 12.0
        source = cues(80, every=30.0)
        target = [(s * ratio + offset, e * ratio + offset, t) for s, e, t in source]
        align = align_cut_to_stream(
            source,
            target,
            [(0, 90_000)],
            None,
            90 * 1000,
            **config(min_matches=8, max_error_s=1.5, scale_slack=0.05),
            from_release_key="c.mkv|1",
        )
        assert align is not None
        assert abs(align.scale - ratio) < 1e-4
        assert abs(align.offset_s - offset) < 0.5


class TestRefusals:
    def test_too_few_matched_cues_are_refused(self):
        source = cues(60)
        # Only three lines keep a matching text on the target; the default asks for four.
        target = [(s + 5, e + 5, f"other {i}") for i, (s, e, t) in enumerate(source)]
        for i in (0, 1, 2):
            target[i] = (target[i][0], target[i][1], source[i][2])
        align = align_cut_to_stream(
            source,
            target,
            [(0, 10_000)],
            None,
            300_000,
            **config(min_matches=4, max_error_s=1.5, scale_slack=0.05),
            from_release_key="d.mkv|1",
        )
        assert align is None

    def test_a_bad_fit_is_refused(self):
        # The target lines share every text with the source but their times zigzag, so no single
        # shift explains them and the residual is large.
        source = cues(40, every=15.0)
        target = []
        for i, (s, e, t) in enumerate(source):
            target.append((s + (200 if i % 2 == 0 else -200), e, t))
        align = align_cut_to_stream(
            source,
            target,
            [(0, 60_000)],
            None,
            600_000,
            **config(min_matches=4, max_error_s=1.5, scale_slack=0.05),
            from_release_key="e.mkv|1",
        )
        assert align is None

    def test_a_scale_no_frame_rate_explains_is_refused(self):
        # A 50 % stretch is not a frame-rate ratio, so it cannot be a real cross-release shift.
        source = cues(60, every=20.0)
        target = [(s * 1.5, e * 1.5, t) for s, e, t in source]
        align = align_cut_to_stream(
            source,
            target,
            [(0, 120_000)],
            None,
            600_000,
            **config(min_matches=8, max_error_s=0.01, scale_slack=0.05),
            from_release_key="f.mkv|1",
        )
        assert align is None


class TestMapping:
    def test_the_ranges_are_clamped_and_merged(self):
        source = cues(60, every=24.0)
        target = [(s + 3, e + 3, t) for s, e, t in source]
        # One range just under half a second after another (they merge), one past the end (clamped).
        parts = [(0, 300_000), (300_200, 420_000), (1_400_000, 1_500_000)]
        align = align_cut_to_stream(
            source,
            target,
            parts,
            1_500_000,
            1_450_000,
            **config(min_matches=4, max_error_s=1.5, scale_slack=0.05),
            from_release_key="g.mkv|1",
        )
        assert align is not None
        assert align.parts[0] == [3_000, 423_000]
        assert align.parts[-1][0] <= 1_450_000 and align.parts[-1][1] == 1_450_000
