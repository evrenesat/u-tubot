"""From the text anchors of a few windows to one subtitle-sync verdict (checkpoint 2 of the plan).

Each window of a film gives its anchors (`subsync.text_anchors`): a cue's start on the subtitle clock and the
film time at which that cue's speech begins. The fit lives in `subsync.fit_anchors` now: it tries scale 1 and
the known frame-rate ratios as the straight line `new cue time = scale * old + offset_ms`, keeps the line the
most anchors sit on, and answers with a verdict: the subtitles are in sync, they shift by a known amount (at
another frame rate, possibly), the file is a different cut of the film, or nothing is sure enough to change.

Pure Python, no I/O: the sync job that listens to the film calls this with what the windows said. `fit` stays
as the thin adapter over the one fit implementation.
"""

from __future__ import annotations

from .config import FilmSyncConfig
from .subsync import (
    CONF_HIGH,
    CONF_LOW,
    CONF_MEDIUM,
    DIFFERENT_CUT,
    IN_SYNC,
    SHIFT,
    UNCERTAIN,
    SyncResult,
    fit_anchors,
)

__all__ = [
    "CONF_HIGH",
    "CONF_LOW",
    "CONF_MEDIUM",
    "DIFFERENT_CUT",
    "IN_SYNC",
    "SHIFT",
    "UNCERTAIN",
    "SyncResult",
    "fit",
    "fit_anchors",
]


def fit(
    windows: list[list], cfg: FilmSyncConfig, film_duration_s: float | None = None
) -> SyncResult:
    """The verdict for one subtitle file from the anchors of its windows (one inner list per window)."""
    return fit_anchors(windows, film_duration_s, cfg)
