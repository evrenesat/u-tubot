"""The gate in front of a remark decision: no model, only reasons to stay silent."""

from __future__ import annotations

from .hearing import (
    REASON_BUDGET,
    REASON_BUSY,
    REASON_COOLDOWN,
    REASON_INTERVAL,
    REASON_NOTHING_NEW,
    REASON_OFF,
    REASON_PAUSED,
    REASON_QUIET,
    REASON_RUNNING,
)


def decide_gate(
    *,
    state: str,
    position_s: float,
    last_remark_position_s: float | None,
    cooldown_s: float,
    last_decision_position_s: float | None,
    decision_interval_s: float,
    new_chars: int,
    min_new_chars: int,
    decision_running: bool,
    remarks_ok: bool,
    engine_busy: bool,
    video_paused: bool,
    heard_reason: str | None = None,
) -> str | None:
    """The first reason not to decide now, or None when a decision may run. The cooldown counts video time,
    so a paused video never earns a remark. `heard_reason` is set while the persona has not heard the speech up to
    the playhead: no remark is made without understanding (`hearing.py`)."""
    if state != "watching":
        return REASON_OFF if state == "off" else REASON_QUIET
    if video_paused:
        return REASON_PAUSED
    if heard_reason is not None:
        return heard_reason
    if decision_running:
        return REASON_RUNNING
    if not remarks_ok:
        return REASON_BUDGET
    if engine_busy:
        return REASON_BUSY
    if last_remark_position_s is not None and 0 <= position_s - last_remark_position_s < cooldown_s:
        return REASON_COOLDOWN
    if (
        last_decision_position_s is not None
        and 0 <= position_s - last_decision_position_s < decision_interval_s
    ):
        return REASON_INTERVAL
    if new_chars < min_new_chars:
        return REASON_NOTHING_NEW
    return None


def threshold(talkativeness: int, delta: int, bias: float, high: float, low: float) -> float:
    """The interest a remark needs: linear from `high` (never talks) to `low` (talks most) over 0..100, moved by
    the viewer's more and less and by feedback."""
    level = max(0, min(100, talkativeness + delta))
    return min(1.0, max(0.0, high + (low - high) * level / 100 + bias))
