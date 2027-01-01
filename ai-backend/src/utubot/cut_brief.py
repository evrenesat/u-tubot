"""Custom cut by voice: the brief of what to keep, what to leave out and how long.

The viewer's words become a small `CutBrief` through a model that answers JSON only, and a finished
cut is checked against that brief by a second model. This module is pure: it makes no model call,
reads no database and imports nothing from `cuts.py`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

MAX_KEEP = 6
MAX_DROP = 6
MAX_ENTRY_CHARS = 160
MAX_READING_CHARS = 240
MAX_PROBLEM_CHARS = 300
CHECK_LINE_CHARS = 160
CHECK_MAX_LINES = 400

BRIEF_SYSTEM = (
    "You read a viewer's request for a custom cut of a video and turn it into a brief. "
    "A cut only removes parts of the video and never changes the order of what remains. "
    "Do not invent wishes the viewer did not express. "
    "Answer with JSON only: "
    '{"reading": str, "keep": [str], "drop": [str], "target_s": int or null, "needs_picture": bool}. '
    "reading is one sentence saying what the viewer wants; keep and drop are short plain phrases; "
    "target_s is null unless the viewer named a length; needs_picture is true only when the request "
    "needs the picture to be understood."
)

CHECK_SYSTEM = (
    "You check a finished cut against the viewer's brief. "
    "The cut may only have removed parts of the video and must keep their order. "
    "Report whether the cut satisfies what the viewer asked to keep, leave out and how long it should be. "
    "Answer with JSON only: "
    '{"ok": bool, "problem": str}. '
    "When ok is true, problem is empty; when ok is false, problem is one short plain sentence "
    "saying what is wrong with the cut."
)


@dataclass(frozen=True)
class CutBrief:
    reading: str
    keep: tuple[str, ...]
    drop: tuple[str, ...]
    target_s: int | None
    needs_picture: bool


def _entries(value: Any, limit: int) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    entries: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if not text:
            continue
        entries.append(text[:MAX_ENTRY_CHARS])
        if len(entries) == limit:
            break
    return tuple(entries)


def _target(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    seconds = int(round(value))
    return seconds if seconds > 0 else None


def parse_brief(data: Any) -> CutBrief:
    if not isinstance(data, dict):
        raise ValueError("The brief is not a JSON object.")
    raw_reading = data.get("reading")
    reading = raw_reading.strip() if isinstance(raw_reading, str) else ""
    if not reading:
        raise ValueError("The brief has no reading sentence.")
    reading = reading[:MAX_READING_CHARS]
    keep = _entries(data.get("keep"), MAX_KEEP)
    drop = _entries(data.get("drop"), MAX_DROP)
    target_s = _target(data.get("target_s"))
    if not keep and not drop and target_s is None:
        raise ValueError("The brief names nothing to keep or leave out and no length.")
    return CutBrief(
        reading=reading,
        keep=keep,
        drop=drop,
        target_s=target_s,
        needs_picture=bool(data.get("needs_picture")),
    )


def _clock(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    minutes, rest = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{rest:02d}"
    return f"{minutes}:{rest:02d}"


def brief_messages(
    words: str,
    meta: dict[str, Any],
    chapters: list[tuple[float, str]],
    duration_s: float,
) -> list[dict[str, str]]:
    title = meta.get("title", "")
    channel = meta.get("channel", "")
    chapter_lines = "\n".join(f"{_clock(start)} {name}" for start, name in chapters)
    if not chapter_lines:
        chapter_lines = "(none)"
    user = (
        f"Viewer's request: {words}\n\n"
        f"Video title: {title}\n"
        f"Channel: {channel}\n"
        f"Duration: {int(round(duration_s))} seconds ({_clock(duration_s)})\n"
        f"Chapters:\n{chapter_lines}\n\n"
        "Rules:\n"
        "- A cut only removes parts of the video; it never changes the order of what remains.\n"
        "- target_s is null unless the viewer named a length in seconds.\n"
        "- Do not invent wishes the viewer did not say.\n"
        "- Answer with JSON only, using exactly the keys "
        '{"reading", "keep", "drop", "target_s", "needs_picture"}.'
    )
    return [
        {"role": "system", "content": BRIEF_SYSTEM},
        {"role": "user", "content": user},
    ]


def brief_instruction(words: str, brief: CutBrief) -> str:
    lines = [words, "", f"Understood as: {brief.reading}"]
    if brief.keep:
        lines.append("Keep: " + ", ".join(brief.keep))
    if brief.drop:
        lines.append("Leave out: " + ", ".join(brief.drop))
    return "\n".join(lines)


def _clip_lines(lines: list[str], limit: int) -> list[str]:
    clipped = [str(line)[:CHECK_LINE_CHARS] for line in lines]
    if len(clipped) <= limit:
        return clipped
    last = len(clipped) - 1
    span = limit - 1
    return [clipped[round(i * last / span)] for i in range(limit)]


def check_messages(
    words: str,
    brief: CutBrief,
    kept_lines: list[str],
    dropped_lines: list[str],
) -> list[dict[str, str]]:
    kept = _clip_lines(kept_lines, CHECK_MAX_LINES)
    dropped = _clip_lines(dropped_lines, CHECK_MAX_LINES)
    user = (
        f"{brief_instruction(words, brief)}\n\n"
        "Lines kept in the cut:\n"
        + "\n".join(kept)
        + "\n\nLines left out of the cut:\n"
        + "\n".join(dropped)
        + "\n\nAnswer with JSON only: "
        '{"ok": bool, "problem": str}.'
    )
    return [
        {"role": "system", "content": CHECK_SYSTEM},
        {"role": "user", "content": user},
    ]


def parse_check(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    ok = data.get("ok")
    if ok is True:
        return None
    if ok is not False:
        return None
    problem = data.get("problem")
    if not isinstance(problem, str):
        return None
    problem = problem.strip()
    if not problem:
        return None
    return problem[:MAX_PROBLEM_CHARS]
