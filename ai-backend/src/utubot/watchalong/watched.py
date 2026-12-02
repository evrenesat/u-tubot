"""The parts of a video the viewer has played through, as merged intervals.

`seen_until_s` is the end of the last one. A part before it that was never played (a forward seek jumped over it) is
skipped and stays out of every prompt until the viewer plays it."""

from __future__ import annotations

from collections.abc import Iterable


class Watched:
    def __init__(self, intervals: Iterable[Iterable[float]] = ()):
        self.spans: list[list[float]] = []
        for a, b in intervals:
            self.add(float(a), float(b))

    def add(self, start_s: float, end_s: float) -> None:
        if end_s <= start_s:
            return
        merged: list[list[float]] = []
        a, b = start_s, end_s
        for x, y in self.spans:
            if y < a or x > b:
                merged.append([x, y])
            else:
                a, b = min(a, x), max(b, y)
        merged.append([a, b])
        self.spans = sorted(merged)

    @property
    def end(self) -> float:
        return self.spans[-1][1] if self.spans else 0.0

    def contains(self, start_s: float, end_s: float | None = None) -> bool:
        end_s = start_s if end_s is None else end_s
        return any(x <= start_s and end_s <= y for x, y in self.spans)

    def skipped(self) -> list[list[float]]:
        """The gaps before `end` (from the first played part on)."""
        out: list[list[float]] = []
        for (_, y), (x, _) in zip(self.spans, self.spans[1:], strict=False):
            out.append([y, x])
        return out

    def to_json(self) -> list[list[float]]:
        return [list(s) for s in self.spans]
