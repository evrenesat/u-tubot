"""From the text anchors of a few windows to one subtitle-sync verdict (the `subsync-autosync` plan, a1).

Each window of a film gives its anchors (`subsync.text_anchors`): a cue's start on the subtitle clock and the
film time at which that cue's speech begins. The fit tries scale 1 and both directions of every known
frame-rate pair (`films.FRAME_RATE_PAIRS`) as the straight line `new cue time = scale * old + offset_ms`,
keeps the line the most anchors sit on, and answers with a verdict: the subtitles are in sync, they shift
by a known amount (at another frame rate, possibly), the file is a different cut of the film, or nothing
is sure enough to change.

Pure Python, no I/O: the sync job that listens to the film calls this with what the windows said.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from .config import FilmSyncConfig
from .films import FRAME_RATE_PAIRS
from .subsync import TextAnchor

MS = 1000.0

IN_SYNC = "in_sync"
SHIFT = "shift"
DIFFERENT_CUT = "different_cut"
UNCERTAIN = "uncertain"

CONF_HIGH = "high"
CONF_LOW = "low"

SCALE_MIN_WINDOWS = (
    3  # a frame-rate ratio wins over scale 1 only with anchors from this many windows
)


@dataclass(frozen=True)
class SyncResult:
    """What `fit` said: a verdict, the line it stands on, and how much of the file spoke.

    `anchors` is every anchor of the windows, `windows` the windows that gave at least one; the line is
    `new cue time = scale * old + offset_ms` (with scale 1 the offset is minus the median `delta`).
    """

    verdict: str
    offset_ms: int
    scale: float
    confidence: str
    anchors: int
    windows: int
    median_error_ms: int

    def message(self) -> str:
        """One plain line for the viewer: the verdict's own reason, nothing technical."""
        if self.verdict == IN_SYNC:
            return "The subtitles already match the film. Nothing was changed."
        if self.verdict == DIFFERENT_CUT:
            return "This subtitle file is a different cut of the film, so it cannot be synced to this stream."
        if self.verdict == UNCERTAIN:
            return "The subtitles could not be checked against the film closely enough. Nothing was changed."
        gap_s = (
            -self.offset_ms / MS
        )  # the median lead of the subtitles: positive when they run ahead
        ahead = "ahead of the film" if gap_s >= 0 else "behind the film"
        if self.scale != 1.0:
            return (
                f"The subtitles are timed for another frame rate and run {abs(gap_s):g} s {ahead}; "
                "syncing rescales and shifts them."
            )
        move = "earlier" if gap_s >= 0 else "later"
        return f"The subtitles run {abs(gap_s):g} s {ahead}; syncing moves every cue {abs(gap_s):g} s {move}."


@dataclass(frozen=True)
class _Candidate:
    scale: float
    offset_s: float
    share: float
    errors: list[float]  # |scale * sub + offset - film| per anchor, in seconds


def _scales() -> list[float]:
    """Scale 1 and both directions of every known frame-rate pair, without repeats."""
    scales = [1.0]
    for fast, slow in FRAME_RATE_PAIRS:
        scales.extend((fast / slow, slow / fast))
    return list(dict.fromkeys(round(scale, 6) for scale in scales))


def _candidate(anchors: list[TextAnchor], scale: float, tolerance_s: float) -> _Candidate:
    """One line through the anchors: the median offset at this scale and the share on it."""
    offset_s = statistics.median(a.film_s - scale * a.sub_s for a in anchors)
    errors = [abs(scale * a.sub_s + offset_s - a.film_s) for a in anchors]
    share = sum(1 for e in errors if e <= tolerance_s) / len(anchors)
    return _Candidate(scale, offset_s, share, errors)


def fit(windows: list[list[TextAnchor]], cfg: FilmSyncConfig) -> SyncResult:
    """The verdict for one subtitle file from the anchors of its windows (one inner list per window)."""
    groups = [window for window in windows if window]
    anchors = [anchor for window in groups for anchor in window]
    if not anchors:
        return SyncResult(UNCERTAIN, 0, 1.0, CONF_LOW, 0, 0, 0)
    candidates = [_candidate(anchors, scale, cfg.tolerance_s) for scale in _scales()]
    base = candidates[0]  # scale 1
    best = base
    if len(groups) >= SCALE_MIN_WINDOWS:
        for cand in candidates[1:]:
            if cand.share > base.share + cfg.scale_gain and cand.share > best.share:
                best = cand
    offset_ms = int(round(best.offset_s * MS))
    median_error_ms = int(round(statistics.median(best.errors) * MS))
    identity = sum(1 for a in anchors if abs(a.delta) <= cfg.tolerance_s) / len(anchors)
    if len(anchors) < cfg.min_anchors or len(groups) < cfg.min_windows:
        verdict, confidence = UNCERTAIN, CONF_LOW
    elif identity >= cfg.inlier_share:
        verdict, confidence = IN_SYNC, CONF_HIGH
    elif max(cand.share for cand in candidates) < cfg.inlier_share:
        medians = [
            statistics.median(a.film_s - best.scale * a.sub_s for a in window) for window in groups
        ]
        if max(medians) - min(medians) > cfg.cut_spread_s:
            verdict, confidence = DIFFERENT_CUT, CONF_LOW
        else:
            verdict, confidence = UNCERTAIN, CONF_LOW
    elif best.scale == 1.0 and abs(offset_ms) < cfg.dead_band_ms:
        verdict, confidence = IN_SYNC, CONF_HIGH
    elif abs(offset_ms) > cfg.max_offset_s * MS:
        verdict, confidence = UNCERTAIN, CONF_LOW
    elif median_error_ms <= cfg.max_median_error_ms:
        verdict, confidence = SHIFT, CONF_HIGH
    else:
        verdict, confidence = UNCERTAIN, CONF_LOW
    return SyncResult(
        verdict, offset_ms, best.scale, confidence, len(anchors), len(groups), median_error_ms
    )
