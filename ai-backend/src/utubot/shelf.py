"""The later shelf: a user's videos grouped by where they stand in the slow pipeline.

A video a viewer asked about can take minutes (HQ captions, a transcript, a director's cut), so
they should not have to wait on the request that started it. This read-only view gathers what
that user already asked for, one item per video, and groups it as ``waiting`` (queued, or a cut
waiting on its transcript), ``processing`` (a job or cut building) or ``ready`` (a result they
can open now). Every source is filtered by user: jobs, cut requests and inbox results.

Nothing is stored here and nothing reaches YouTube or a model. The groups keep the order
waiting, processing, ready, and each is newest change first.
"""

from __future__ import annotations

from typing import Any

from .captions.jobs import KIND_CAPTIONS, KIND_TRANSCRIPT
from .db import Database
from .inbox import KIND_CAPTIONS as INBOX_CAPTIONS
from .inbox import KIND_CUT as INBOX_CUT
from .inbox import KIND_RESEARCH as INBOX_RESEARCH
from .inbox import KIND_SUMMARY as INBOX_SUMMARY
from .inbox import THUMBNAIL_URL
from .transcripts import TranscriptService

STATE_WAITING = "waiting"
STATE_PROCESSING = "processing"
STATE_READY = "ready"
GROUP_ORDER = (STATE_WAITING, STATE_PROCESSING, STATE_READY)

JOB_WAITING = ("queued",)
JOB_PROCESSING = ("running",)
JOB_READY = ("ready",)
CUT_WAITING = ("waiting", "needs_transcript")
CUT_PROCESSING = ("building",)
CUT_READY = ("ready",)
INBOX_KINDS = (INBOX_CUT, INBOX_SUMMARY, INBOX_RESEARCH, INBOX_CAPTIONS)


class ShelfService:
    """One item per video the user has in the slow pipeline, grouped by its state."""

    def __init__(self, db: Database, transcripts: TranscriptService):
        self.db, self.transcripts = db, transcripts

    def groups(self, user: str, limit: int) -> list[dict[str, Any]]:
        """The user's videos in the shelf, grouped waiting, processing, ready.

        ``limit`` caps the number of videos across all groups. Every group is present, even when
        empty, so a client can render stable headings.
        """
        videos: dict[str, dict[str, Any]] = {}
        waiting: set[str] = set()
        processing: set[str] = set()
        ready: set[str] = set()

        def entry(video_id: str) -> dict[str, Any]:
            return videos.setdefault(
                video_id,
                {
                    "video_id": video_id,
                    "title": None,
                    "thumbnail": None,
                    "duration_s": None,
                    "updated_at": 0.0,
                    "progress": 0.0,
                    "summary": False,
                    "captions": False,
                    "cuts": False,
                    "research": False,
                },
            )

        def touch(video_id: str, changed_at: float | None) -> dict[str, Any]:
            item = entry(video_id)
            if changed_at and changed_at > item["updated_at"]:
                item["updated_at"] = changed_at
            return item

        job_rows = self.db.all(
            "SELECT video_id,title,status,progress,updated_at FROM jobs"
            " WHERE user=? AND kind IN (?,?) ORDER BY updated_at DESC, created_at DESC",
            [user, KIND_CAPTIONS, KIND_TRANSCRIPT],
        )
        for row in job_rows:
            video_id = row["video_id"]
            item = touch(video_id, row["updated_at"])
            if item["title"] is None and row["title"]:
                item["title"] = row["title"]
            status = row["status"]
            if status in JOB_WAITING:
                waiting.add(video_id)
            elif status in JOB_PROCESSING:
                processing.add(video_id)
                item["progress"] = max(item["progress"], float(row["progress"] or 0.0))
            elif status in JOB_READY:
                ready.add(video_id)
                item["captions"] = True

        cut_states = (*CUT_WAITING, *CUT_PROCESSING, *CUT_READY)
        cut_rows = self.db.all(
            "SELECT video_id,state,progress,updated_at FROM cut_requests"
            f" WHERE user=? AND state IN ({','.join('?' * len(cut_states))})"
            " ORDER BY updated_at DESC, created_at DESC",
            [user, *cut_states],
        )
        for row in cut_rows:
            video_id = row["video_id"]
            item = touch(video_id, row["updated_at"])
            state = row["state"]
            if state in CUT_WAITING:
                waiting.add(video_id)
            elif state in CUT_PROCESSING:
                processing.add(video_id)
                item["progress"] = max(item["progress"], float(row["progress"] or 0.0))
            elif state in CUT_READY:
                ready.add(video_id)
                item["cuts"] = True

        inbox_rows = self.db.all(
            "SELECT video_id,kind,title,length_s,thumbnail,created_at FROM inbox"
            f" WHERE user=? AND dismissed=0 AND kind IN ({','.join('?' * 4)})"
            " ORDER BY created_at DESC, id DESC",
            [user, *INBOX_KINDS],
        )
        for row in inbox_rows:
            video_id = row["video_id"]
            item = touch(video_id, row["created_at"])
            ready.add(video_id)
            if item["title"] is None and row["title"]:
                item["title"] = row["title"]
            if item["thumbnail"] is None and row["thumbnail"]:
                item["thumbnail"] = row["thumbnail"]
            if item["duration_s"] is None and row["length_s"] is not None:
                item["duration_s"] = row["length_s"]
            kind = row["kind"]
            if kind == INBOX_SUMMARY:
                item["summary"] = True
            elif kind == INBOX_RESEARCH:
                item["research"] = True
            elif kind == INBOX_CAPTIONS:
                item["captions"] = True
            elif kind == INBOX_CUT:
                item["cuts"] = True

        grouped: dict[str, list[dict[str, Any]]] = {state: [] for state in GROUP_ORDER}
        for video_id, item in videos.items():
            if video_id in processing:
                state = STATE_PROCESSING
            elif video_id in waiting:
                state = STATE_WAITING
            elif video_id in ready:
                state = STATE_READY
            else:
                continue
            meta = self.transcripts.cached_meta(video_id) or {}
            if meta.get("title"):
                item["title"] = meta["title"]
            if meta.get("thumbnail") or meta.get("thumbnail_url"):
                item["thumbnail"] = meta.get("thumbnail") or meta.get("thumbnail_url")
            if meta.get("duration_s") is not None:
                item["duration_s"] = meta["duration_s"]
            if not item["thumbnail"]:
                item["thumbnail"] = THUMBNAIL_URL.format(video_id=video_id)
            if not item["title"]:
                item["title"] = video_id
            item["state"] = state
            grouped[state].append(item)

        remaining = max(limit, 0)
        out = []
        for state in GROUP_ORDER:
            items = grouped[state]
            items.sort(key=lambda item: (-item["updated_at"], item["video_id"]))
            take = max(remaining, 0)
            kept = items[:take]
            remaining -= len(kept)
            out.append({"state": state, "videos": kept})
        return out
