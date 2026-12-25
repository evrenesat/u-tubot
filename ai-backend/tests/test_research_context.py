"""Phone research context: the whole captions of the title sized to the answering alias's window, the other episodes of
the series, a stable prefix shared by every question on one title, and the spoiler zone after the position. Synthetic
captions only, no network."""

from __future__ import annotations

from utubot.research_context import (
    AFTER_HEAD,
    BEFORE_HEAD,
    BUDGET_NOTE,
    CUT_NOTE,
    NO_CAPTIONS_NOTE,
    CaptionLine,
    Episode,
    before_block,
    budget_chars,
    stable_context,
)

HOUR_S = 3600
LINE_S = 4.0
THREE_HOURS = [
    CaptionLine(i * LINE_S, f"Line {i} " + "words " * 12) for i in range(int(3 * HOUR_S / LINE_S))
]
TWIST = "The keeper is the father and he was never at the lighthouse."


def test_the_budget_is_the_window_share_minus_the_answer_reserve_in_characters():
    assert budget_chars(1_000_000, 0.6, 8000, 4) == (600_000 - 8000) * 4
    assert budget_chars(100_000, 0.3, 8000, 4) == (30_000 - 8000) * 4
    assert budget_chars(1000, 0.1, 8000, 4) == 0


def test_a_three_hour_transcript_fits_a_million_token_window():
    budget = budget_chars(1_000_000, 0.6, 8000, 4)
    text = stable_context(THREE_HOURS[:-1], [THREE_HOURS[-1]], [], budget, 0)
    assert "Line 0 " in text
    assert "Line 899 " in text
    assert "(the oldest captions" not in text
    assert len(text) <= budget


def test_a_small_window_keeps_the_newest_before_text_and_drops_the_oldest():
    budget = budget_chars(32_000, 0.6, 8000, 4)
    before = THREE_HOURS[:600]
    text = stable_context(before, [], [], budget, 0)
    assert len(text) <= budget
    assert "[00:00] Line 0 " not in text
    assert f"Line {len(before) - 1} " in text
    assert "(the oldest captions before the position are left out" in text
    kept = [line for line in before if f"] {line.text}" in text]
    assert kept and kept[0].start > before[0].start


def test_order_is_before_then_the_fenced_spoiler_zone_then_other_episodes():
    before = [CaptionLine(10, "before the position")]
    after = [CaptionLine(90, "a reveal later")]
    other = Episode("S01E02", "The second", [CaptionLine(5, "earlier episode line")])
    text = stable_context(before, after, [other], 100_000, 4)
    assert text.index(BEFORE_HEAD) < text.index(AFTER_HEAD) < text.index("S01E02")
    fenced = text[text.index(AFTER_HEAD) :]
    assert fenced.count("```") == 2
    assert "[01:30] a reveal later" in fenced
    assert "[00:10] before the position" in text[: text.index(AFTER_HEAD)]


def test_the_spoiler_zone_is_never_read_into_the_before_text():
    text = stable_context([CaptionLine(10, "x")], [CaptionLine(90, "reveal")], [], 100_000, 0)
    assert "reveal" not in text[: text.index(AFTER_HEAD)]


def test_other_episodes_come_previous_first_then_the_rest_nearest_first_and_are_capped():
    episodes = [
        Episode("S01E02", "Previous", [CaptionLine(0, "prev")]),
        Episode("S01E01", "Older", [CaptionLine(0, "older")]),
        Episode("S01E04", "Next", [CaptionLine(0, "next")]),
    ]
    text = stable_context([], [], episodes, 100_000, 2)
    assert text.index("S01E02") < text.index("S01E01")
    assert "S01E04" not in text
    assert "Other episode of this series, S01E02 Previous" in text


def test_the_spoiler_zone_names_the_rule_in_the_writer_prompt_and_the_after_text_is_fenced():
    text = stable_context([], [CaptionLine(90, TWIST)], [], 100_000, 0)
    assert "never state or hint at anything from here" in text
    assert "hidden spoiler block" in text
    assert text.count("```") == 2
    assert TWIST in text[text.index("```") :]


def test_the_spoiler_zone_never_pushes_the_context_past_the_budget():
    after = [CaptionLine(90 + i, "reveal " * 20) for i in range(400)]
    for budget in (500, 2000, 9000):
        text = stable_context([], after, [], budget, 0)
        assert len(text) <= budget


def test_a_budget_too_small_for_any_line_says_so_and_is_not_the_no_captions_note():
    text = stable_context([CaptionLine(10, "x" * 200)], [], [], 60, 0)
    assert text == ""
    assert BUDGET_NOTE != NO_CAPTIONS_NOTE


def test_the_cut_note_is_printed_when_lines_are_left_out_and_the_budget_holds_it():
    lines = [CaptionLine(i, f"line {i}") for i in range(50)]
    budget = len(BEFORE_HEAD) + 1 + len(CUT_NOTE) + 1 + 6 * 16
    text = before_block(lines, budget)
    assert len(text) <= budget
    assert CUT_NOTE in text
    assert "[00:49] line 49" in text


def test_no_cut_note_when_every_line_fits():
    lines = [CaptionLine(i, f"line {i}") for i in range(3)]
    assert CUT_NOTE not in before_block(lines, 10_000)


def test_a_quick_answer_gets_a_smaller_stable_block_than_an_accurate_one_on_the_same_title():
    lines = [CaptionLine(i * LINE_S, f"Line {i} " + "words " * 12) for i in range(3000)]
    quick = budget_chars(100_000, 0.3, 8000, 4)
    accurate = budget_chars(100_000, 0.6, 8000, 4)
    small = stable_context(lines, [], [], quick, 0)
    large = stable_context(lines, [], [], accurate, 0)
    assert len(small) <= quick < accurate
    assert len(small) < len(large)


def test_the_cap_keeps_the_nearest_episode_after_the_position_not_the_furthest():
    episodes = [
        Episode("S01E04", "Next", [CaptionLine(0, "next")]),
        Episode("S02E10", "Far", [CaptionLine(0, "far")]),
    ]
    text = stable_context([], [], episodes, 100_000, 1)
    assert "S01E04" in text and "S02E10" not in text


def test_nothing_in_gives_the_empty_string():
    text = stable_context([], [], [], 100_000, 4)
    assert text == ""


def test_max_other_zero_adds_no_episode():
    episodes = [Episode("S01E02", "The second", [CaptionLine(5, "earlier episode line")])]
    text = stable_context([], [], episodes, 100_000, 0)
    assert "S01E02" not in text


def test_an_episode_without_lines_adds_no_heading():
    episodes = [Episode("S01E02", "The second", [])]
    text = stable_context([], [], episodes, 100_000, 4)
    assert text == ""
