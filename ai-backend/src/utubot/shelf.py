"""The later shelf: a user's videos whose slow work is still waiting or processing.

A video a viewer asked about can take minutes (HQ captions, a transcript, a director's cut), so
they should not have to wait on the request that started it. This read-only view gathers what
that user is still waiting for, one item per video, and groups it as ``waiting`` (queued, or a cut
waiting on its transcript) or ``processing`` (a job or cut building). Every source is filtered by
user: jobs and cut requests.

A video leaves the shelf once none of its requested work is waiting or processing (finished work
is in the Inbox and Processed), and a video the viewer has watched never appears. Failed or
cancelled work is not listed. The only watched record is ``video_watched``, written from the TV's
player reports (see ``ScreenStore``).

Nothing is stored here and nothing reaches YouTube or a model. The groups keep the order
waiting, processing, and each is newest change first.
"""

from __future__ import annotations

from typing import Any

from .captions.jobs import KIND_CAPTIONS, KIND_TRANSCRIPT
from .db import Database
from .inbox import THUMBNAIL_URL
from .transcripts import TranscriptService

STATE_WAITING = "waiting"
STATE_PROCESSING = "processing"
GROUP_ORDER = (STATE_WAITING, STATE_PROCESSING)

JOB_WAITING = ("queued",)
JOB_PROCESSING = ("running",)
CUT_WAITING = ("waiting", "needs_transcript")
CUT_PROCESSING = ("building",)


class ShelfService:
    """One item per video the user has in the slow pipeline and not yet watched, grouped by its state."""

    def __init__(self, db: Database, transcripts: TranscriptService):
        self.db, self.transcripts = db, transcripts

    def groups(self, user: str, limit: int) -> list[dict[str, Any]]:
        """The user's unwatched videos still waiting or processing, grouped waiting, processing.

        ``limit`` caps the number of videos across all groups. Both groups are present, even when
        empty, so a client can render stable headings.
        """
        videos: dict[str, dict[str, Any]] = {}
        waiting: set[str] = set()
        processing: set[str] = set()

        def entry(video_id: str, changed_at: float | None) -> dict[str, Any]:
            item = videos.setdefault(
                video_id,
                {
                    "video_id": video_id,
                    "title": None,
                    "thumbnail": None,
                    "duration_s": None,
                    "updated_at": 0.0,
                    "progress": 0.0,
                },
            )
            if changed_at and changed_at > item["updated_at"]:
                item["updated_at"] = changed_at
            return item

        job_states = (*JOB_WAITING, *JOB_PROCESSING)
        job_rows = self.db.all(
            "SELECT video_id,title,status,progress,updated_at FROM jobs"
            f" WHERE user=? AND kind IN (?,?) AND status IN ({','.join('?' * len(job_states))})"
            " ORDER BY updated_at DESC, created_at DESC",
            [user, KIND_CAPTIONS, KIND_TRANSCRIPT, *job_states],
        )
        for row in job_rows:
            video_id = row["video_id"]
            item = entry(video_id, row["updated_at"])
            if item["title"] is None and row["title"]:
                item["title"] = row["title"]
            if row["status"] in JOB_WAITING:
                waiting.add(video_id)
            else:
                processing.add(video_id)
                item["progress"] = max(item["progress"], float(row["progress"] or 0.0))

        cut_states = (*CUT_WAITING, *CUT_PROCESSING)
        cut_rows = self.db.all(
            "SELECT video_id,state,progress,updated_at FROM cut_requests"
            f" WHERE user=? AND state IN ({','.join('?' * len(cut_states))})"
            " ORDER BY updated_at DESC, created_at DESC",
            [user, *cut_states],
        )
        for row in cut_rows:
            video_id = row["video_id"]
            item = entry(video_id, row["updated_at"])
            if row["state"] in CUT_WAITING:
                waiting.add(video_id)
            else:
                processing.add(video_id)
                item["progress"] = max(item["progress"], float(row["progress"] or 0.0))

        watched = {
            row["video_id"]
            for row in self.db.all("SELECT video_id FROM video_watched WHERE user=?", [user])
        }

        grouped: dict[str, list[dict[str, Any]]] = {state: [] for state in GROUP_ORDER}
        for video_id, item in videos.items():
            if video_id in watched:
                continue
            if video_id in processing:
                state = STATE_PROCESSING
            elif video_id in waiting:
                state = STATE_WAITING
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
            kept = items[:remaining]
            remaining -= len(kept)
            out.append({"state": state, "videos": kept})
        return out
