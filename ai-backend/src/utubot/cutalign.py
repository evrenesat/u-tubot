"""Carrying a film cut from one release to another by aligning their subtitles.

Two releases of one film have the same dialogue on different clocks: a different cut of the intro, a
frame-rate change (23.976 against 25) or a few seconds of leader. Matching the cue texts of the two
subtitle files gives a straight-line map `new = scale * old + offset`; the kept ranges of the cut are
mapped through it. A fit is accepted only when enough cues agree and the leftover error is small, so a
different edit of the film is refused and the cut is built again with the model instead.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from typing import Any

Cue = tuple[float, float, str]

MIN_TEXT_CHARS = 10  # shorter lines ("Yes.", "Okay.") repeat and match by chance
REFIT_ROUNDS = 6
OUTLIER_FLOOR_S = 1.0
OUTLIER_MAD_FACTOR = 4.0
MS = 1000.0
WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


class AlignRefused(ValueError):
    """The two subtitle files do not line up; `message` says why in plain words."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Fit:
    scale: float
    offset_s: float
    matches: int
    inliers: int
    median_error_ms: int
    p95_error_ms: int

    def apply(self, seconds: float) -> float:
        return self.scale * seconds + self.offset_s

    def as_dict(self) -> dict[str, Any]:
        return {
            "scale": round(self.scale, 6),
            "offset_ms": int(round(self.offset_s * MS)),
            "matches": self.matches,
            "inliers": self.inliers,
            "median_error_ms": self.median_error_ms,
            "p95_error_ms": self.p95_error_ms,
        }


def normalize(text: str) -> str:
    return " ".join(WORD_RE.findall(text.lower()))


def match_cues(old: list[Cue], new: list[Cue]) -> list[tuple[float, float]]:
    """`(old start, new start)` for every cue text that is long enough and occurs once in each file."""

    def unique(cues: list[Cue]) -> dict[str, float]:
        seen: dict[str, float] = {}
        dropped: set[str] = set()
        for start, _end, text in cues:
            key = normalize(text)
            if len(key) < MIN_TEXT_CHARS:
                continue
            if key in seen:
                dropped.add(key)
            seen[key] = start
        return {key: start for key, start in seen.items() if key not in dropped}

    left, right = unique(old), unique(new)
    return sorted((left[key], right[key]) for key in left.keys() & right.keys())


def _line(pairs: list[tuple[float, float]]) -> tuple[float, float]:
    n = len(pairs)
    mean_x = sum(x for x, _ in pairs) / n
    mean_y = sum(y for _, y in pairs) / n
    var = sum((x - mean_x) ** 2 for x, _ in pairs)
    if var <= 0:
        raise AlignRefused("The matching lines of the two subtitle files all share one time.")
    slope = sum((x - mean_x) * (y - mean_y) for x, y in pairs) / var
    return slope, mean_y - slope * mean_x


def _robust_start(pairs: list[tuple[float, float]]) -> tuple[float, float]:
    """A first line that outliers cannot drag away: median slope of far-apart pairs, median offset."""
    step = max(1, len(pairs) // 4)
    slopes = [
        (pairs[i + step][1] - pairs[i][1]) / (pairs[i + step][0] - pairs[i][0])
        for i in range(len(pairs) - step)
        if pairs[i + step][0] > pairs[i][0]
    ]
    if not slopes:
        raise AlignRefused("The matching lines of the two subtitle files all share one time.")
    slope = statistics.median(slopes)
    return slope, statistics.median(y - slope * x for x, y in pairs)


def fit_cues(old: list[Cue], new: list[Cue], cfg: Any) -> Fit:
    """The line that maps the old file's clock onto the new one, or `AlignRefused`."""
    pairs = match_cues(old, new)
    if len(pairs) < cfg.align_min_matches:
        raise AlignRefused(
            f"Only {len(pairs)} lines of the two subtitle files match, too few to line them up."
        )
    kept = pairs
    scale, offset = _robust_start(pairs)
    for _ in range(REFIT_ROUNDS):
        residuals = [abs(y - (scale * x + offset)) for x, y in pairs]
        mad = statistics.median(abs(r - statistics.median(residuals)) for r in residuals)
        limit = max(OUTLIER_FLOOR_S, OUTLIER_MAD_FACTOR * mad)
        inside = [pair for pair, r in zip(pairs, residuals, strict=True) if r <= limit]
        if len(inside) < cfg.align_min_matches:
            raise AlignRefused("The two subtitle files do not follow one steady clock.")
        if inside == kept:
            break
        kept = inside
        scale, offset = _line(kept)
    errors = sorted(abs(y - (scale * x + offset)) * MS for x, y in kept)
    median = int(round(statistics.median(errors)))
    p95 = int(round(errors[min(len(errors) - 1, int(0.95 * len(errors)))]))
    fit = Fit(scale, offset, len(pairs), len(kept), median, p95)
    smaller = min(len(old), len(new))
    if not cfg.align_scale_min <= scale <= cfg.align_scale_max:
        raise AlignRefused(f"The two releases differ in speed by a factor of {scale:.3f}.")
    if len(kept) < cfg.align_min_inlier_share * min(len(pairs), smaller):
        raise AlignRefused("Too many matching lines sit at other times: another edit of the film.")
    if median > cfg.align_max_median_error_ms or p95 > cfg.align_max_p95_error_ms:
        raise AlignRefused(
            f"The subtitle files line up only to within {p95 / MS:.1f} s, not close enough to carry a cut."
        )
    return fit


def map_ranges(ranges: list[tuple[int, int]], fit: Fit, duration_ms: int) -> list[tuple[int, int]]:
    """Kept ranges (ms) moved onto the new clock, clipped to the new length; empty ones dropped."""
    mapped = []
    for start, end in ranges:
        new_start = max(0, int(round(fit.apply(start / MS) * MS)))
        new_end = min(duration_ms, int(round(fit.apply(end / MS) * MS)))
        if new_end > new_start:
            mapped.append((new_start, new_end))
    return mapped
