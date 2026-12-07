"""Tools a research answer can call (`ai/CONTRACT.md`, "Phone research"): today `frames`, which grabs pictures at exact
positions of a range and describes them in one vision call. Each tool takes its sources as callables so it is pure
and tested without the server; the agent loop (C4) wires them to `ScreenFrames` and the gateway client."""

from __future__ import annotations

import base64
import math
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from .llm import extract_json
from .screens import FrameUnavailable, clock_text
from .vision_strip import contact_sheet, pillow_available
from .youtube import YoutubeError

FRAMES_SYSTEM = (
    "You look at pictures of what a viewer sees on a TV. Each picture is labelled with its time in the video. Describe"
    " each one factually in at most 3 sentences: who or what is shown, readable text, the setting. Say 'unknown' for"
    ' what the picture does not show. Answer only with a JSON list of objects with keys "n" (the picture\'s number,'
    ' from 1) and "description".'
)
FRAMES_NOTE = "The pictures below run in time order; picture n is at the time given in its label."
ERR_RANGE = "the range is empty or not a number"
ERR_COUNT = "count must be a whole number of at least 1"
ERR_NO_PICTURE = "no picture of the range could be taken"
ERR_NO_CONTACT_SHEET = "the picture library is not installed for one contact sheet"

Grab = Callable[[float], Awaitable[bytes]]
Describe = Callable[[list[dict[str, Any]]], Awaitable[str]]


@dataclass(frozen=True)
class FrameWindow:
    """The span the pictures are spread over, after the duration and the spoiler clamp."""

    start: float
    end: float
    clamped: bool


def frame_window(
    start_s: float,
    end_s: float,
    *,
    duration_s: float | None = None,
    no_future_at: float | None = None,
) -> FrameWindow:
    """`[start_s, end_s]` clamped to 0, to the duration when known and to the pause when `no_future_at` is set (a
    watch-along question reads nothing after the position). Raises ValueError for a range that is empty after that."""
    if not (math.isfinite(start_s) and math.isfinite(end_s)):
        raise ValueError(ERR_RANGE)
    lo, hi = max(0.0, start_s), end_s
    if duration_s and duration_s > 0:
        hi = min(hi, duration_s)
    if no_future_at is not None:
        hi = min(hi, no_future_at)
    if hi <= lo:
        raise ValueError(ERR_RANGE)
    clamped = (lo, hi) != (start_s, end_s)
    return FrameWindow(lo, hi, clamped)


def frame_positions(window: FrameWindow, count: int) -> list[float]:
    """`count` positions spread evenly over the window, first and last included (the middle when count is 1), exact to
    the millisecond and in time order; positions that repeat are dropped."""
    if count == 1:
        raw = [(window.start + window.end) / 2]
    else:
        step = (window.end - window.start) / (count - 1)
        raw = [window.start + index * step for index in range(count)]
    out: list[float] = []
    for at in raw:
        at = round(at, 3)
        if at not in out:
            out.append(at)
    return out


@dataclass(frozen=True)
class GrabbedFrame:
    at_s: float
    jpeg: bytes


async def grab_frames(
    grab: Grab, positions: Sequence[float]
) -> tuple[list[GrabbedFrame], list[float]]:
    """The frames that could be grabbed, in position order, and the positions that failed (a missing picture is not an
    error for the others: each position stands alone)."""
    got: list[GrabbedFrame] = []
    failed: list[float] = []
    for at in positions:
        try:
            got.append(GrabbedFrame(at, await grab(at)))
        except (FrameUnavailable, YoutubeError):
            failed.append(at)
    return got, failed


def vision_content(
    question: str, frames: Sequence[GrabbedFrame], *, multi_image: bool, sheet: bytes | None = None
) -> list[dict[str, Any]]:
    """The user content of the one vision call: the question, then the pictures (one per image, or the one contact
    sheet of them when the model takes one image)."""
    words = f"Question: {question}\n{FRAMES_NOTE}"
    content: list[dict[str, Any]] = [{"type": "text", "text": words}]
    if multi_image:
        for number, frame in enumerate(frames, 1):
            content.append(
                {"type": "text", "text": f"Picture {number} at {clock_text(frame.at_s)}:"}
            )
            content.append({"type": "image_url", "image_url": {"url": _data_url(frame.jpeg)}})
    elif sheet is not None:
        content.append(
            {
                "type": "text",
                "text": f"Contact sheet of {len(frames)} pictures, left to right, numbered 1 to {len(frames)}, each labelled"
                " with its time.",
            }
        )
        content.append({"type": "image_url", "image_url": {"url": _data_url(sheet)}})
    return content


def contact_sheet_of(frames: Sequence[GrabbedFrame], width: int) -> bytes:
    """One JPEG of the frames side by side, each labelled with its time (needs Pillow; the caller checks)."""
    return contact_sheet([(clock_text(frame.at_s), frame.jpeg) for frame in frames], width)


def parse_descriptions(reply: str, count: int) -> list[str | None]:
    """One description per picture (None where the reply has none): the model's JSON list keyed by picture number."""
    try:
        data = extract_json(reply)
    except ValueError:
        return [None] * count
    out: list[str | None] = [None] * count
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            number, text = item.get("n"), item.get("description")
            if isinstance(number, int) and 1 <= number <= count and isinstance(text, str):
                out[number - 1] = " ".join(text.split())[:600]
    return out


async def frames(
    question: str,
    start_s: float,
    end_s: float,
    count: int,
    *,
    grab: Grab,
    vision: Describe,
    cap: int,
    multi_image: bool,
    frame_width: int,
    duration_s: float | None = None,
    no_future_at: float | None = None,
) -> dict[str, Any]:
    """Pictures of `[start_s, end_s]` at `count` exact positions (at most `cap`), described by ONE vision call.

    `grab(at)` returns the JPEG at `at` seconds (the screen frame service at exact positions) and raises
    FrameUnavailable or YoutubeError for a missing picture; `vision(content)` makes the one model call and returns its
    text. Partial grab failures are reported per position and do not stop the others. With no picture at all the
    model is not called. A bad range or count returns `error` and grabs nothing.
    """
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        return {"error": ERR_COUNT}
    try:
        window = frame_window(
            float(start_s), float(end_s), duration_s=duration_s, no_future_at=no_future_at
        )
    except (TypeError, ValueError):
        return {"error": ERR_RANGE}
    asked = min(count, cap)
    positions = frame_positions(window, asked)
    got, failed = await grab_frames(grab, positions)
    result: dict[str, Any] = {
        "range_s": [window.start, window.end],
        "requested": count,
        "count": asked,
        "capped": asked < count,
        "clamped": window.clamped,
        "failed_s": failed,
        "frames": [],
    }
    if not got:
        result["error"] = ERR_NO_PICTURE
        return result
    sheet = None
    if not multi_image:
        if not pillow_available():
            result["error"] = ERR_NO_CONTACT_SHEET
            return result
        sheet = contact_sheet_of(got, frame_width)
    reply = await vision(vision_content(question, got, multi_image=multi_image, sheet=sheet))
    descriptions = parse_descriptions(reply, len(got))
    result["frames"] = [
        {"at_s": frame.at_s, "time": clock_text(frame.at_s), "description": text}
        for frame, text in zip(got, descriptions, strict=True)
    ]
    if all(text is None for text in descriptions):
        result["text"] = reply.strip()
    return result


def screen_grabber(frames_service: Any, state: dict[str, Any]) -> Grab:
    """`grab` over the screen's frame service: the exact picture of `state` at each position (films and YouTube alike,
    as the question's strip takes them)."""

    async def grab(at: float) -> bytes:
        return await frames_service.frame({**state, "position_s": at}, exact=True)

    return grab


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
