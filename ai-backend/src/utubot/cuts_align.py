"""Carry a film cut across releases by aligning their subtitles, without a model.

A cut is built for one release (one stream file) and its kept ranges are milliseconds of that
release. When the same title plays on another release whose length differs, rebuilding the cut
with the model is the slow way. The two releases share subtitles: the same lines, on screen a
little later or earlier, shifted by a frame-rate change (23.976<->25 shows up as the scale) and a
start offset. This module fits that shift from cues the two subtitle files have in common, maps the
cut's kept ranges through it, and reports how well the fit holds so the caller can trust it or fall
back to a rebuild.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict, deque
from dataclasses import dataclass

# (stream, subtitle) frame rates whose mix-up shifts a subtitle's timing by their ratio.
FRAME_RATE_PAIRS: tuple[tuple[float, float], ...] = ((25.0, 23.976), (25.0, 24.0), (24.0, 23.976))
TOKEN_RE = re.compile(r"[a-z0-9]+")
# Two releases of the same film rarely print a line character for character, so a line is matched
# by its words alone: punctuation and markup stripped here, words kept in order.
PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
# Words that say nothing about a line, so a match counts the story words, not the grammar.
NOISE_TOKENS = frozenset(
    {
        "the",
        "and",
        "to",
        "of",
        "a",
        "an",
        "in",
        "on",
        "at",
        "for",
        "with",
        "is",
        "are",
        "was",
        "were",
        "it",
        "he",
        "she",
        "they",
        "i",
        "you",
        "we",
        "his",
        "her",
        "their",
        "that",
        "this",
        "these",
        "those",
        "but",
        "or",
        "so",
        "as",
        "by",
        "from",
        "up",
        "out",
    }
)


@dataclass
class CutAlignment:
    """How a cut was mapped from one release to another, and whether the fit is trustworthy."""

    parts: list[list[int]]  # kept ranges in the target timeline, [start_ms, end_ms]
    offset_s: float
    scale: float
    error_s: float
    matched: int
    from_release_key: str


def clean_cue(text: str) -> str:
    """Lowercase, markup and punctuation stripped and words joined: the identity two releases share for a line."""
    lines = [PUNCT_RE.sub("", line).strip().lower() for line in (text or "").splitlines()]
    return " ".join(line for line in lines if line)


def _tokens(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text) if len(t) > 1 and t not in NOISE_TOKENS}


def texts_agree(a: str, b: str, min_share: float = 0.6) -> bool:
    """Two cue texts match when their story tokens largely agree: an exact line, or the same ones.

    Subtitles of two releases rarely match character for character, so a line counts as the same
    when the tokens it keeps (grammar words dropped) are at least `min_share` alike.
    """
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    overlap = len(ta & tb)
    return overlap / min(len(ta), len(tb)) >= min_share


def _least_squares(points: tuple[list[float], list[float]]) -> tuple[float, float, float]:
    """`y = a + b*x` and the RMS residual, for paired times in seconds."""
    xs, ys = points
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        # Every source time is the same: no scale to learn, the offset is the mean target time.
        return my, 1.0, 0.0
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    b = num / denom
    a = my - b * mx
    residual = math.sqrt(sum((ys[i] - (a + b * xs[i])) ** 2 for i in range(n)) / n)
    return a, b, residual


def _fit_scale_ok(scale: float, slack: float) -> bool:
    """A scale of about 1.0 (same frame rate) or of a frame-rate ratio; anything else is a bad fit."""
    ratios = [1.0] + [hi / lo for hi, lo in FRAME_RATE_PAIRS]
    return any(abs(scale - ratio) < slack for ratio in ratios)


def _map_parts(
    parts: list[tuple[int, int]], offset_ms: float, scale: float, target_duration_ms: int
) -> list[list[int]]:
    """Map the kept ranges through the fit, clamp to the target, merge the seams, drop the rest."""
    mapped: list[tuple[int, int]] = []
    for start_ms, end_ms in parts:
        new_start = offset_ms + scale * start_ms
        new_end = offset_ms + scale * end_ms
        new_start = max(0, min(new_start, target_duration_ms))
        new_end = max(0, min(new_end, target_duration_ms))
        if new_end > new_start:
            mapped.append((int(round(new_start)), int(round(new_end))))
    mapped.sort()
    merged: list[list[int]] = []
    for start, end in mapped:
        if merged and start - merged[-1][1] <= 500:  # a seam under half a second closes
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def match_cues(
    source_cues: list[tuple[float, float, str]], target_cues: list[tuple[float, float, str]]
) -> list[tuple[float, float]]:
    """`(source_start_s, target_start_s)` of the cues the two files share, in time order."""
    by_text: dict[str, deque[float]] = defaultdict(deque)
    for start, _end, text in target_cues:
        by_text[clean_cue(text)].append(start)
    pairs: list[tuple[float, float]] = []
    for start, _end, text in source_cues:
        key = clean_cue(text)
        queue = by_text.get(key)
        if not queue:
            continue
        # The earliest unused target line with this text: both files run the story in order.
        pairs.append((start, queue.popleft()))
    return pairs


def align_cut_to_stream(
    source_cues: list[tuple[float, float, str]],
    target_cues: list[tuple[float, float, str]],
    parts: list[tuple[int, int]],
    source_duration_ms: int | None,
    target_duration_ms: int,
    *,
    min_matches: int,
    max_error_s: float,
    scale_slack: float,
    from_release_key: str,
) -> CutAlignment | None:
    """Map a cut from one release's timeline to another by aligning their subtitles.

    Fits `t_target = offset + scale * t_source` from the cues the two subtitle files share (a
    frame-rate change such as 23.976<->25 shows up as the scale), maps the kept ranges, and checks
    the fit. Returns `None` when there are too few matched cues, the fit error is too large, or the
    scale is not one the frame-rate pairs explain, so the caller falls back to a rebuild.
    """
    pairs = match_cues(source_cues, target_cues)
    if len(pairs) < min_matches:
        return None
    xs: list[float] = [p[0] for p in pairs]
    ys: list[float] = [p[1] for p in pairs]
    offset_s, scale, error_s = _least_squares((xs, ys))
    if error_s > max_error_s:
        return None
    if not _fit_scale_ok(scale, scale_slack):
        return None
    offset_ms = offset_s * 1000.0
    return CutAlignment(
        parts=_map_parts(parts, offset_ms, scale, target_duration_ms),
        offset_s=round(offset_s, 3),
        scale=round(scale, 5),
        error_s=round(error_s, 3),
        matched=len(pairs),
        from_release_key=from_release_key,
    )
