"""Speech-to-text pieces of a video: stored as each piece finishes, so a restart repeats only the piece in flight.

A transcript job cuts the audio into pieces of `[captions] asr_part_s` seconds. Each finished piece is one row of
`transcript_parts` (times on the video's timeline). The job orders the pieces from the viewer's position forward,
then the part already passed (`order_spans`), and reads the position again before every piece, so a seek moves the
piece under the playhead to the front. `Coverage` says which stretch of the video has timed lines.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from ..db import Database
from .asr import ASRResult
from .chunking import Span
from .types import Segment


def order_spans(spans: list[Span], focus: float | None) -> list[Span]:
    """The pieces from the piece holding `focus` forward, then the pieces before it; `spans` order without focus."""
    if focus is None or not spans:
        return list(spans)
    first = next((i for i, span in enumerate(spans) if span.end > focus), 0)
    return spans[first:] + spans[:first]


@dataclass(frozen=True)
class Coverage:
    """The stretches of the video that have timed lines, merged and in order."""

    intervals: tuple[tuple[float, float], ...] = ()

    @classmethod
    def of(cls, spans: list[tuple[float, float]]) -> Coverage:
        merged: list[list[float]] = []
        for start, end in sorted(spans):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        return cls(tuple((start, end) for start, end in merged))

    def covers(self, position: float) -> bool:
        return any(start <= position < end for start, end in self.intervals)

    def covered_until(self, position: float) -> float:
        """The end of the covered stretch holding `position`; `position` itself when nothing covers it."""
        for start, end in self.intervals:
            if start <= position < end:
                return end
        return position


class PartStore:
    def __init__(self, db: Database):
        self.db = db

    def starts(self, video_id: str) -> set[float]:
        rows = self.db.all("SELECT start FROM transcript_parts WHERE video_id=?", [video_id])
        return {float(row["start"]) for row in rows}

    def put(self, video_id: str, span: Span, result: ASRResult, job_id: str | None) -> None:
        """Keep one finished piece; `result` times are relative to the piece and are moved onto the video.

        A piece without speech is kept too (`speechless`, no lines), so the job moves on past music or silence.
        """
        lines = [
            [round(seg.start + span.start, 2), round(seg.end + span.start, 2), seg.text]
            for seg in result.segments
        ]
        self.db.execute(
            "INSERT OR REPLACE INTO transcript_parts"
            "(video_id,start,end,lang,engine,model,segments,job_id,speechless) VALUES(?,?,?,?,?,?,?,?,?)",
            [
                video_id,
                round(span.start, 3),
                round(span.end, 3),
                result.language,
                result.engine,
                result.model,
                json.dumps(lines),
                job_id,
                0 if lines else 1,
            ],
        )

    def rows(self, video_id: str) -> list[dict[str, Any]]:
        found = self.db.all(
            "SELECT start,end,lang,engine,model,speechless FROM transcript_parts WHERE video_id=? ORDER BY start",
            [video_id],
        )
        return [dict(row) for row in found]

    def lines(self, video_id: str) -> list[tuple[float, float, str]]:
        found = self.db.all(
            "SELECT segments FROM transcript_parts WHERE video_id=? ORDER BY start", [video_id]
        )
        out: list[tuple[float, float, str]] = []
        for row in found:
            for start, end, text in json.loads(row["segments"] or "[]"):
                out.append((float(start), max(float(end), float(start)), str(text)))
        return out

    def segments(self, video_id: str) -> list[Segment]:
        return [Segment(start, end, text) for start, end, text in self.lines(video_id)]

    def coverage(self, video_id: str) -> Coverage:
        return Coverage.of([(float(r["start"]), float(r["end"])) for r in self.rows(video_id)])
