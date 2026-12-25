"""The sampled audio windows of a film, for subtitle auto-sync (`subsync-autosync` plan, 2.3).

`plan_windows` says where the windows of a film lie and how long each one is (shrunk by the byte budget);
`extract_window` cuts one window of the film through a `FilmSeekProxy` address into a 16 kHz mono WAV, the
centre channel for a 5.1 (or wider) track and a plain downmix otherwise. The proxy's byte cap is the hard limit on
what the film costs; this module never reads the film itself.
"""

from __future__ import annotations

import math
import wave
from dataclasses import dataclass
from pathlib import Path

from .screens import BUDGET, FILM_FORMATS, FILM_PROTOCOLS, FilmSeekProxy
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
START_ALIGN = "aresample=first_pts=0"
SHORT = "short"
SHORT_FRACTION = 0.9
FFMPEG_TIMEOUT_S = 45.0
FFMPEG_THREADS = 1


class AudioWindowError(RuntimeError):
    """A window could not be cut; the message is fixed and never holds an address."""


class AudioWindowTruncated(AudioWindowError):
    """A window came back shorter than planned (or empty): `reason` is `budget` when the byte cap was spent, else `short`.

    `seconds` is the audio that did arrive; the WAV stays at the target so the caller can decide what to do with it.
    """

    def __init__(self, reason: str, seconds: float):
        super().__init__(f"the film audio window is truncated ({reason})")
        self.reason = reason
        self.seconds = seconds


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
    timeout_s: float | None = FFMPEG_TIMEOUT_S,
    proxy: FilmSeekProxy | None = None,
) -> Path:
    """The window as a 16 kHz mono WAV at `target`. Blocking; ffmpeg's output never leaves here.

    `url` must be a loopback `FilmSeekProxy` address (`proxy`, when given, is the same proxy: its spent byte cap is
    how a short window is told from a failed one): ffmpeg may speak only http and tcp to it and read only the plain
    containers of a film. `-ss` before `-i` seeks in the film's own timeline, so a container start offset keeps the
    window aligned with the film; `aresample=first_pts=0` starts the samples at the window's own zero even when the
    film's audio begins late.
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
        "-af",
        f"{CENTRE_FILTER},{START_ALIGN}" if channels >= CENTRE_MIN_CHANNELS else START_ALIGN,
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        "-y",
        str(target),
    ]
    target.unlink(missing_ok=True)
    failed = False
    try:
        ffmpeg.run(args, threads=FFMPEG_THREADS, timeout_s=timeout_s)
    except (ffmpeg.FfmpegError, OSError):
        failed = True
    spent = proxy is not None and proxy.reason == BUDGET
    if failed and not spent:
        raise AudioWindowError("the film audio window could not be read") from None
    frames = _frames(target)
    planned = round(window.length_s * SAMPLE_RATE)
    if frames > 0 and frames >= SHORT_FRACTION * planned:
        return target
    raise AudioWindowTruncated(BUDGET if spent else SHORT, frames / SAMPLE_RATE)


def _frames(path: Path) -> int:
    """The audio frames a WAV holds; 0 when there is no file or no readable WAV (ffmpeg writes an empty one)."""
    try:
        with wave.open(str(path), "rb") as fh:
            return fh.getnframes()
    except (wave.Error, EOFError, OSError):
        return 0
