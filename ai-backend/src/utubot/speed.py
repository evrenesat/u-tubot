"""One quality / accuracy / speed setting for the analysis pipelines (`analysis_speed`).

`fast` trades accuracy for time (the fastest speech engine, larger chunks, no re-listen, longer picture
interval, the cheaper vision model); `accurate` does the opposite; `balanced` is the behaviour without the
setting. The value reaches the speech-to-text router through `CURRENT`, bound by the job runner for the
owner of the claimed job, so the captions and transcript code keeps its signatures.
"""

from __future__ import annotations

from contextvars import ContextVar

FAST, BALANCED, ACCURATE = "fast", "balanced", "accurate"
SPEEDS = (FAST, BALANCED, ACCURATE)
DEFAULT = BALANCED

FAST_CHUNK_FACTOR = 1.5
ACCURATE_CHUNK_FACTOR = 0.5
MIN_CHUNK_S = 60.0
FAST_FRAME_FACTOR = 2
ACCURATE_FRAME_FACTOR = 0.5

CURRENT: ContextVar[str] = ContextVar("analysis_speed", default=DEFAULT)


def clean(value: str | None) -> str:
    return value if value in SPEEDS else DEFAULT


def chunk_limit(speed: str, max_chunk_s: float) -> float:
    """The longest chunk for this speed; 0 keeps meaning "no cutting"."""
    if max_chunk_s <= 0:
        return max_chunk_s
    if speed == FAST:
        return max_chunk_s * FAST_CHUNK_FACTOR
    if speed == ACCURATE:
        return max(MIN_CHUNK_S, max_chunk_s * ACCURATE_CHUNK_FACTOR)
    return max_chunk_s


def relisten(speed: str, enabled: bool) -> bool:
    """Fast never re-listens; the other speeds keep the configured re-listen."""
    return enabled and speed != FAST


def frame_interval(speed: str, base_s: int, lowest_s: int, highest_s: int) -> int:
    """The picture interval for this speed, kept inside the allowed range."""
    if speed == FAST:
        value = base_s * FAST_FRAME_FACTOR
    elif speed == ACCURATE:
        value = round(base_s * ACCURATE_FRAME_FACTOR)
    else:
        value = base_s
    return max(lowest_s, min(highest_s, value))


def vision_model(speed: str, balanced: str, fast: str, accurate: str) -> str:
    """The vision model alias for this speed; an empty alias falls back to the balanced one."""
    if speed == FAST and fast:
        return fast
    if speed == ACCURATE and accurate:
        return accurate
    return balanced
