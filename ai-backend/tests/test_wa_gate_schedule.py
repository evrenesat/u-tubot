"""The pure parts of a remark: the gate, the threshold, the schedule, the control phrases."""

from __future__ import annotations

import pytest

from utubot.watchalong.commands import session_command
from utubot.watchalong.gate import decide_gate, threshold
from utubot.watchalong.schedule import find_gap, speech_duration_s

OPEN = dict(
    state="watching",
    position_s=100.0,
    last_remark_position_s=None,
    cooldown_s=90,
    last_decision_position_s=None,
    decision_interval_s=30,
    new_chars=500,
    min_new_chars=80,
    decision_running=False,
    remarks_ok=True,
    engine_busy=False,
    video_paused=False,
)


def gate(**kw):
    return decide_gate(**{**OPEN, **kw})


def test_the_gate_names_the_first_reason_to_stay_silent():
    assert gate() is None
    assert gate(state="quiet") == "quiet" and gate(state="off") == "off"
    assert gate(video_paused=True) == "paused"
    assert gate(decision_running=True) == "decision_running"
    assert gate(remarks_ok=False) == "budget"
    assert gate(engine_busy=True) == "busy"
    assert gate(last_remark_position_s=50.0) == "cooldown"
    assert gate(last_remark_position_s=10.0) is None
    assert gate(last_decision_position_s=90.0) == "interval"
    assert gate(new_chars=10) == "nothing_new"


def test_the_cooldown_counts_video_time_and_a_rewind_does_not_block_for_ever():
    assert gate(last_remark_position_s=300.0) is None  # the viewer rewound behind the last remark


def test_threshold_is_linear_from_never_to_most_and_moves_with_more_less_and_feedback():
    high, low = 0.95, 0.35
    assert threshold(0, 0, 0.0, high, low) == pytest.approx(0.95)
    assert threshold(100, 0, 0.0, high, low) == pytest.approx(0.35)
    assert threshold(50, 0, 0.0, high, low) == pytest.approx(0.65)
    assert threshold(50, 15, 0.0, high, low) < threshold(50, 0, 0.0, high, low)
    assert threshold(50, -15, 0.0, high, low) > threshold(50, 0, 0.0, high, low)
    assert threshold(50, 0, 0.1, high, low) == pytest.approx(0.75)
    assert threshold(100, 100, -1.0, high, low) == 0.0 and threshold(0, -100, 1.0, high, low) == 1.0


def test_speech_takes_time_by_its_length():
    assert speech_duration_s("a" * 30, 15.0) == 2.0


def test_find_gap_never_overlaps_a_spoken_line_and_looks_at_numbers_only():
    lines = [(0.0, 2.0), (6.0, 8.0), (12.0, 14.0)]
    assert find_gap(lines, 2.0, 2.0, 0.8, 20.0) == pytest.approx(
        2.0
    )  # the gap after the first line
    assert find_gap(lines, 5.0, 2.0, 0.8, 20.0) == pytest.approx(
        8.4
    )  # 5 to 6 s is too short: after the second
    assert find_gap([(0.0, 100.0)], 10.0, 2.0, 0.8, 20.0) is None  # nobody stops talking
    assert find_gap([], 10.0, 2.0, 0.8, 20.0) == 10.0
    assert (
        find_gap([(0.0, 40.0)], 10.0, 2.0, 0.8, 20.0) is None
    )  # the only gap is later than `late_max_s`
    assert find_gap([(5.0, 7.0)], 6.0, 2.0, 0.8, 20.0) == pytest.approx(
        7.4
    )  # a line already running is waited out


def test_control_phrases_are_short_and_exact():
    assert session_command("Quiet!") == "quiet" and session_command("be quiet, please") is None
    assert session_command("shh") == "quiet" and session_command("More") == "more"
    assert session_command("talk less.") == "less" and session_command("daha az") == "less"
    assert session_command("What does more mean?") is None and session_command("") is None
