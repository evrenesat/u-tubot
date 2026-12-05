"""The sampled audio windows of a film, for subtitle auto-sync (`subsync-autosync` plan, 2.3).

`plan_windows` says where the windows of a film lie and how long each one is (shrunk by the byte budget);
`extract_window` cuts one window of the film through a `FilmSeekProxy` address into a 16 kHz mono WAV, the
centre channel for a 5.1 (or wider) track and a plain downmix otherwise. The proxy's byte cap is the hard limit on
what the film costs; this module never reads the film itself.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from .screens import FILM_FORMATS, FILM_PROTOCOLS
from .watch import ffmpeg

SYNC_BUDGET_BYTES = 2 * 1024**3
WINDOW_LONG_S = 90.0
WINDOW_MIN_S = 40.0
LONG_FILM_S = 60 * 60
PERCENTS_LONG = (8, 24, 40, 56, 72, 88)
PERCENTS_SHORT = (10, 35, 60, 85)
SAMPLE_RATE = 16000
CENTRE_MIN_CHANNELS = 6
CENTRE_FILTER = "pan=mono|c0=FC"
FFMPEG_TIMEOUT_S = 45.0
FFMPEG_THREADS = 1


class AudioWindowError(RuntimeError):
    """A window could not be cut; the message is fixed and never holds an address."""


@dataclass(frozen=True)
class Window:
    percent: int
    start_s: float
    length_s: float


def plan_windows(
    duration_s: float,
    size_bytes: int | None = None,
    budget_bytes: int = SYNC_BUDGET_BYTES,
) -> list[Window]:
    """The windows of a film of `duration_s`, centred on their percent of the length.

    The window length is `WINDOW_LONG_S` unless the byte budget needs less: with the film's bytes per second
    known, every window of the plan together may read at most `budget_bytes`, clamped to `WINDOW_MIN_S`..`WINDOW_LONG_S`.
    """
    if not math.isfinite(duration_s) or duration_s <= 0:
        return []
    percents = PERCENTS_LONG if duration_s >= LONG_FILM_S else PERCENTS_SHORT
    length = WINDOW_LONG_S
    if size_bytes and size_bytes > 0:
        bytes_per_s = size_bytes / duration_s
        length = budget_bytes / (len(percents) * bytes_per_s)
        length = min(max(length, WINDOW_MIN_S), WINDOW_LONG_S)
    length = math.floor(min(length, duration_s) * 1000) / 1000
    windows = []
    for percent in percents:
        start = duration_s * percent / 100 - length / 2
        start = min(max(start, 0.0), duration_s - length)
        windows.append(Window(percent, math.floor(start * 1000) / 1000, length))
    return windows


def extract_window(
    url: str,
    window: Window,
    *,
    channels: int,
    target: Path,
    audio_index: int = 0,
    timeout_s: float = FFMPEG_TIMEOUT_S,
) -> Path:
    """The window as a 16 kHz mono WAV at `target`. Blocking; ffmpeg's output never leaves here.

    `url` must be a loopback `FilmSeekProxy` address: ffmpeg may speak only http and tcp to it and read only the
    plain containers of a film. `-ss` before `-i` seeks in the film's own timeline, so a container start offset
    keeps the window aligned with the film.
    """
    args = [
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-ss",
        f"{window.start_s:.3f}",
        "-protocol_whitelist",
        FILM_PROTOCOLS,
        "-format_whitelist",
        FILM_FORMATS,
        "-i",
        url,
        "-t",
        f"{window.length_s:.3f}",
        "-map",
        f"0:a:{audio_index}",
        "-vn",
        "-sn",
        *(["-af", CENTRE_FILTER] if channels >= CENTRE_MIN_CHANNELS else []),
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        "-y",
        str(target),
    ]
    try:
        ffmpeg.run(args, threads=FFMPEG_THREADS, timeout_s=timeout_s)
    except ffmpeg.FfmpegError:
        raise AudioWindowError("the film audio window could not be read") from None
    except OSError:
        raise AudioWindowError("the film audio window could not be read") from None
    if not target.is_file() or target.stat().st_size <= 44:
        raise AudioWindowError("the film audio window is empty")
    return target
