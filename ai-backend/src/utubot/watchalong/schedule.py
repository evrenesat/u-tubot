"""When a remark may be spoken: never over dialogue.

The only look ahead is `find_gap`, and it takes caption timings as numbers (start, end) and nothing else, so it cannot
carry text from after the playhead."""

from __future__ import annotations

from collections.abc import Sequence


def speech_duration_s(text: str, chars_per_s: float) -> float:
    return len(text) / chars_per_s


def find_gap(
    timings: Sequence[tuple[float, float]],
    position_s: float,
    duration_s: float,
    margin_s: float,
    late_max_s: float,
) -> float | None:
    """The earliest video position from `position_s` where speech of `duration_s` fits between spoken lines with
    `margin_s` to spare, at most `late_max_s` ahead; None when there is none."""
    candidate = position_s
    horizon = position_s + late_max_s
    for start, end in sorted(timings):
        if end <= candidate:
            continue
        if start >= candidate + duration_s + margin_s:
            break
        candidate = max(candidate, end + margin_s / 2)
        if candidate > horizon:
            return None
    return candidate if candidate <= horizon else None
