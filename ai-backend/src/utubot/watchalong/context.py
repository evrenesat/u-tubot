"""What a persona knows about a video, and the one place that decides how much of it may be used.

Every row of `context_items` carries `knows_until_s`: the latest video position its text depends on. `visible`
returns only rows with `knows_until_s <= seen_until_s`, where `seen_until_s` is the highest position the viewer
has reached while playing. It is the only function that reads the text of these rows: a prompt, an answer and a
remark are all built from what it returns. `tests/test_wa_no_spoiler.py` greps the package for any other reader.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..db import Database

KIND_CAPTION = "caption"
KIND_TRANSCRIPT = "transcript"
KIND_SCENE = "scene"
KIND_DIGEST = "digest"
KIND_FACT = "fact"
KIND_KEY_MOMENT = "key_moment"
KINDS = (KIND_CAPTION, KIND_TRANSCRIPT, KIND_SCENE, KIND_DIGEST, KIND_FACT, KIND_KEY_MOMENT)
SOURCE_CAPTIONS = "captions"
SOURCE_FRAME = "frame"
SOURCE_CUT = "watched-cut"
SOURCE_PREWATCH = "prewatch"
SKIPPED_NOTE = "[a part from {start} to {end} was skipped]"


@dataclass(frozen=True)
class Item:
    id: int
    kind: str
    start_s: float
    end_s: float
    knows_until_s: float
    text: str
    source: str


def clock(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _overlaps(item_start: float, item_end: float, skipped: Iterable[Sequence[float]]) -> bool:
    return any(item_start < b and item_end > a for a, b in skipped)


class ContextStore:
    def __init__(self, db: Database, clock_fn=time.time):
        self.db = db
        self.clock = clock_fn

    def add(
        self,
        subject_key: str,
        kind: str,
        start_s: float,
        end_s: float,
        text: str,
        *,
        knows_until_s: float | None = None,
        source: str = "",
        settings_key: str = "",
        slot: int = 0,
    ) -> bool:
        """Store one row (once: the same kind, start, source and settings key is kept as it is). `knows_until_s`
        defaults to the end: a row never knows more than the part of the video it describes."""
        if kind not in KINDS:
            raise ValueError(f"unknown context kind {kind}")
        text = " ".join(str(text).split())
        if not text:
            return False
        knows = max(end_s, knows_until_s if knows_until_s is not None else end_s)
        return (
            self.db.execute_rc(
                "INSERT OR IGNORE INTO context_items(subject_key,kind,start_s,end_s,knows_until_s,text,source,"
                "settings_key,slot,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                [
                    subject_key,
                    kind,
                    start_s,
                    end_s,
                    knows,
                    text,
                    source,
                    settings_key,
                    slot,
                    self.clock(),
                ],
            )
            > 0
        )

    def visible(
        self,
        subject_key: str,
        seen_until_s: float,
        *,
        kinds: Sequence[str] | None = None,
        skipped: Iterable[Sequence[float]] = (),
        since_s: float | None = None,
    ) -> list[Item]:
        """The rows the viewer has lived through, in time order. Rows inside a skipped part are left out."""
        marks = ["knows_until_s <= ?", "subject_key = ?"]
        args: list = [seen_until_s, subject_key]
        if kinds:
            marks.append("kind IN (" + ",".join("?" * len(kinds)) + ")")
            args.extend(kinds)
        if since_s is not None:
            marks.append("end_s >= ?")
            args.append(since_s)
        rows = self.db.all(
            "SELECT id,kind,start_s,end_s,knows_until_s,text,source FROM context_items WHERE "
            + " AND ".join(marks)
            + " ORDER BY start_s, id",
            args,
        )
        skipped = [tuple(pair) for pair in skipped]
        return [
            Item(
                int(r["id"]),
                r["kind"],
                float(r["start_s"]),
                float(r["end_s"]),
                float(r["knows_until_s"]),
                r["text"],
                r["source"],
            )
            for r in rows
            if not _overlaps(float(r["start_s"]), float(r["end_s"]), skipped)
        ]

    def heard_until(self, subject_key: str, upto_s: float) -> float | None:
        """Where the heard speech reaches: the latest end of a spoken line (caption or transcript) that starts by
        `upto_s`, a number and never a text; None when no spoken line starts by then."""
        row = self.db.one(
            "SELECT MAX(end_s) AS e FROM context_items WHERE subject_key=? AND kind IN (?,?) AND start_s<=?",
            [subject_key, KIND_CAPTION, KIND_TRANSCRIPT, upto_s],
        )
        return float(row["e"]) if row and row["e"] is not None else None

    def has(self, subject_key: str, kind: str, start_s: float, source: str = "") -> bool:
        """Whether a row exists (no text leaves this call): lets a resumed job skip finished chunks."""
        row = self.db.one(
            "SELECT 1 AS n FROM context_items WHERE subject_key=? AND kind=? AND start_s=? AND source=?",
            [subject_key, kind, start_s, source],
        )
        return row is not None

    def last_end(self, subject_key: str, kind: str, source: str = "") -> float:
        """The end of the latest row of a kind (a number, not a text)."""
        row = self.db.one(
            "SELECT MAX(end_s) AS e FROM context_items WHERE subject_key=? AND kind=? AND source=?",
            [subject_key, kind, source],
        )
        return float(row["e"]) if row and row["e"] is not None else 0.0

    def forget(self, subject_key: str) -> int:
        return self.db.execute_rc("DELETE FROM context_items WHERE subject_key=?", [subject_key])

    def sweep(self, older_than: float) -> list[str]:
        """Forget every video whose newest note is older than `older_than`; returns the videos (so their jobs go too)."""
        rows = self.db.all(
            "SELECT subject_key FROM context_items GROUP BY subject_key HAVING MAX(created_at) < ?",
            [older_than],
        )
        subjects = [r["subject_key"] for r in rows]
        for subject in subjects:
            self.forget(subject)
        return subjects


def line_of(item: Item) -> str:
    """One log line of an item: its time and text. A caption is the spoken line; the rest say what they are."""
    stamp = f"[{clock(item.start_s)}]"
    if item.kind in (KIND_CAPTION, KIND_TRANSCRIPT):
        return f"{stamp} {item.text}"
    label = {
        KIND_SCENE: "on screen",
        KIND_DIGEST: "summary",
        KIND_FACT: "fact",
        KIND_KEY_MOMENT: "key moment",
    }[item.kind]
    return f"{stamp} ({label}) {item.text}"


def skipped_note(start_s: float, end_s: float) -> str:
    return SKIPPED_NOTE.format(start=clock(start_s), end=clock(end_s))
