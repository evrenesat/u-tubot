"""The per-user inbox of AI results.

Every requested result that becomes ready is one inbox result row: a ready director's cut, a ready
summary or TL;DR, a ready research answer (insight) or done HQ captions. Each result is stored as
one row when it becomes ready (see :meth:`InboxService.add`). The old flat view
(:meth:`InboxService.list`) shows them newest first with an unread/read state; the grouped view
(:meth:`InboxService.list_videos`) folds all results of one video into one tile, with the newest
result dating it. Read and dismiss are per user, so the phone, the browser extension and the TV
share the same inbox.

The grouping happens on read: rows already in the table fold at once, and the old flat answer keeps
working for clients that predate grouping. The grouped tile also carries what is still being made
for that video (jobs and cuts in waiting or building), read from the same slow-pipeline rows the
Later shelf uses, so the client can show its progress beside the ready results.

This is a small append-mostly table: a row is written once when a result is ready, read is a
timestamp and dismiss soft-deletes it. Nothing here reaches YouTube or a model.
"""

from __future__ import annotations

import json
import time
from typing import Any

from .captions.jobs import KIND_CAPTIONS, KIND_TRANSCRIPT
from .db import Database
from .llm import INTERACTIVE

# The result kinds the inbox holds. Each maps to one way the client opens the outcome: a cut
# starts playing with that cut, the text answers (summary, research) open and auto-scroll, and
# done captions open the video with the HQ track.
KIND_CUT = "cut"
KIND_SUMMARY = "summary"
KIND_RESEARCH = "research"

# The kinds the viewer asked for on purpose and had to wait for (UTB-3550): they come first in a
# tile's results and raise the unread count. Quick summaries sit below as the quieter "also looked
# at" part and never raise the unread count.
DELIBERATE_KINDS = (KIND_CUT, KIND_RESEARCH, KIND_CAPTIONS)

# The thumbnail an inbox item shows on its tile. The metadata carried with the result usually has
# one; fall back to YouTube's own image for the video, like the processed list (see processed.py).
THUMBNAIL_URL = "https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"

# The states the slow pipeline is still working on: a job queued or running, a cut waiting (also
# for its transcript) or building. Same states as the Later shelf (shelf.py).
JOB_PENDING = ("queued", "running")
CUT_PENDING = ("waiting", "needs_transcript", "building")
JOB_WAITING = ("queued",)
CUT_WAITING = ("waiting", "needs_transcript")


def thumbnail_for(meta: dict[str, Any] | None, video_id: str) -> str | None:
    """The tile thumbnail for a result: the metadata's, else YouTube's image for the video."""
    if meta:
        return meta.get("thumbnail") or meta.get("thumbnail_url")
    return THUMBNAIL_URL.format(video_id=video_id)


class InboxService:
    """One item per result that became ready, newest first, with an unread/read state and dismiss."""

    def __init__(self, db: Database):
        self.db = db

    def add(
        self,
        user: str,
        video_id: str,
        kind: str,
        result_id: str,
        *,
        title: str | None = None,
        length_s: int | None = None,
        label: str | None = None,
        prompt_key: str | None = None,
        thumbnail: str | None = None,
        channel: str | None = None,
    ) -> None:
        """Record one result as ready.

        ``(user, kind, video_id, result_id)`` is the item's identity: a result that is reported
        ready more than once (a re-ready, or a client polling again) does not make a second item,
        and the first ``created_at`` is kept. A dismissed item can be brought back: dismiss is
        only a read-only flag (CONTRACT.md), so a result reported ready again after dismiss is
        inserted once more, deduped by the same identity.
        """
        self.db.execute(
            "INSERT INTO inbox(user,video_id,kind,result_id,prompt_key,title,length_s,label,"
            "thumbnail,channel,created_at) SELECT?,?,?,?,?,?,?,?,?,?,? WHERE NOT EXISTS ("
            "SELECT 1 FROM inbox WHERE user=? AND video_id=? AND kind=? AND result_id=? "
            "AND dismissed=0)",
            [
                user,
                video_id,
                kind,
                result_id,
                prompt_key,
                title,
                length_s,
                label,
                thumbnail,
                channel,
                time.time(),
                user,
                video_id,
                kind,
                result_id,
            ],
        )

    def list(self, user: str, limit: int) -> tuple[list[dict[str, Any]], int]:
        """The user's non-dismissed items, newest first, and how many are unread.

        ``read`` is true when the item has been read (``read_at`` set), by any client: the inbox
        and its unread count are shared per user, so reading it on the phone clears the badge on
        the TV.
        """
        rows = self.db.all(
            "SELECT id,video_id,kind,result_id,prompt_key,title,length_s,label,"
            "thumbnail,created_at,read_at FROM inbox WHERE user=? AND dismissed=0 "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            [user, limit],
        )
        items = []
        unread = 0

        for row in rows:
            read = row["read_at"] is not None
            if not read:
                unread += 1
            items.append(self._item(row, read))

        return items, unread

    def list_videos(self, user: str, limit: int) -> tuple[dict[str, Any], int]:
        """The user's inbox grouped one tile per video, deliberate results first, summaries below.

        Returns ``{"videos":[...],"also_looked_at":[...]}``: ``videos`` holds the tiles with at least
        one deliberate result (cut, research, captions) or deliberate work still being made (a
        viewer's cut, an explicit captions job or an interactive transcript), ``also_looked_at`` the
        tiles that only have quick summaries. Both are newest result first; ``limit`` caps the videos
        across both parts, taking deliberate tiles first. The unread count is the number of deliberate
        tiles with an unread deliberate result: summaries never raise it. Existing rows fold here at once.
        """
        rows = self.db.all(
            "SELECT id,video_id,kind,result_id,prompt_key,title,length_s,label,"
            "thumbnail,channel,created_at,read_at FROM inbox WHERE user=? AND dismissed=0 "
            "ORDER BY created_at DESC, id DESC",
            [user],
        )
        by_video: dict[str, list[Any]] = {}
        for row in rows:
            by_video.setdefault(row["video_id"], []).append(row)

        video_ids = list(by_video)
        meta_by_video = self._metadata(video_ids)
        pending_by_video = self._pending(user, video_ids)

        deliberate: list[dict[str, Any]] = []
        also_looked_at: list[dict[str, Any]] = []
        unread = 0

        for video_id, video_rows in by_video.items():
            results = [self._item(row, row["read_at"] is not None) for row in video_rows]
            # Deliberate results first (newest first), quick summaries below (newest first)
            results.sort(
                key=lambda item: (
                    item["kind"] not in DELIBERATE_KINDS,
                    -item["created_at"],
                    -item["id"],
                )
            )
            newest = max(video_rows, key=lambda row: (row["created_at"], row["id"]))
            meta = meta_by_video.get(video_id) or {}
            pending = pending_by_video.get(video_id, [])
            pending_deliberate = False
            for item in pending:
                if item.pop("_deliberate", False):
                    pending_deliberate = True
            tile = self._tile(video_id, results, video_rows, newest, meta, pending)
            has_deliberate = pending_deliberate or any(
                result["kind"] in DELIBERATE_KINDS for result in results
            )
            tile["unread"] = any(not result["read"] for result in results)
            if has_deliberate:
                if any(
                    not result["read"] and result["kind"] in DELIBERATE_KINDS for result in results
                ):
                    unread += 1
                deliberate.append(tile)
            else:
                also_looked_at.append(tile)

        deliberate.sort(key=lambda tile: (-tile["created_at"], tile["video_id"]))
        also_looked_at.sort(key=lambda tile: (-tile["created_at"], tile["video_id"]))

        remaining = max(limit, 0)
        kept_deliberate = deliberate[:remaining]
        remaining -= len(kept_deliberate)
        kept_summaries = also_looked_at[:remaining]
        return {"videos": kept_deliberate, "also_looked_at": kept_summaries}, unread

    def mark_read(self, user: str, ids: list[int]) -> None:
        """Mark the user's own items read (``read_at`` now). Unknown or another user's ids are ignored."""
        if not ids:
            return
        marks = ",".join("?" * len(ids))
        self.db.execute(
            f"UPDATE inbox SET read_at=? WHERE user=? AND dismissed=0 AND id IN ({marks})",
            [time.time(), user, *ids],
        )

    def mark_read_all(self, user: str) -> None:
        """Mark every non-dismissed item of the user read."""
        self.db.execute(
            "UPDATE inbox SET read_at=? WHERE user=? AND dismissed=0 AND read_at IS NULL",
            [time.time(), user],
        )

    def dismiss(self, user: str, ids: list[int]) -> None:
        """Remove the user's own items from the inbox (soft delete)."""
        if not ids:
            return
        marks = ",".join("?" * len(ids))
        self.db.execute(
            f"UPDATE inbox SET dismissed=1, dismissed_at=? WHERE user=? AND id IN ({marks})",
            [time.time(), user, *ids],
        )

    def _metadata(self, video_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not video_ids:
            return {}
        marks = ",".join("?" * len(video_ids))
        rows = self.db.all(
            f"SELECT video_id, json FROM video_meta WHERE video_id IN ({marks})", video_ids
        )
        meta: dict[str, dict[str, Any]] = {}
        for row in rows:
            try:
                value = json.loads(row["json"])
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict):
                meta[row["video_id"]] = value
        return meta

    def _pending(self, user: str, video_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        """What is still being made for each video: queued/running jobs and waiting/building cuts."""
        if not video_ids:
            return {}
        marks = ",".join("?" * len(video_ids))
        out: dict[str, list[dict[str, Any]]] = {}

        job_rows = self.db.all(
            "SELECT id,video_id,kind,lang,status,progress,updated_at,priority FROM jobs"
            f" WHERE user=? AND kind IN (?,?) AND status IN ({','.join('?' * len(JOB_PENDING))})"
            f" AND video_id IN ({marks}) ORDER BY updated_at DESC, created_at DESC",
            [user, KIND_CAPTIONS, KIND_TRANSCRIPT, *JOB_PENDING, *video_ids],
        )
        regen_jobs = self._regen_jobs([row["id"] for row in job_rows])
        for row in job_rows:
            state = "waiting" if row["status"] in JOB_WAITING else "processing"
            label = row["lang"] if row["lang"] and row["lang"] != "auto" else None
            # A captions job is deliberate only when the viewer asked for it (or joined it interactively);
            # the server's own regen job is background work. A transcript job is deliberate only when
            # interactive (someone waits on it), not when the auto policy queued it passively.
            deliberate = row["priority"] == INTERACTIVE
            if row["kind"] == KIND_CAPTIONS:
                deliberate = deliberate or row["id"] not in regen_jobs
            out.setdefault(row["video_id"], []).append(
                {
                    "kind": row["kind"],
                    "state": state,
                    "progress": float(row["progress"] or 0.0),
                    "label": label,
                    "updated_at": row["updated_at"],
                    "_deliberate": deliberate,
                }
            )

        cut_rows = self.db.all(
            "SELECT video_id,state,progress,prompt,preset_id,mode,updated_at,background"
            " FROM cut_requests"
            f" WHERE user=? AND state IN ({','.join('?' * len(CUT_PENDING))})"
            f" AND video_id IN ({marks}) ORDER BY updated_at DESC, created_at DESC",
            [user, *CUT_PENDING, *video_ids],
        )
        for row in cut_rows:
            state = "waiting" if row["state"] in CUT_WAITING else "processing"
            label = row["prompt"] if row["prompt"] and row["prompt"].strip() else row["preset_id"]
            out.setdefault(row["video_id"], []).append(
                {
                    "kind": KIND_CUT,
                    "state": state,
                    "progress": float(row["progress"] or 0.0),
                    "label": label,
                    "mode": row["mode"],
                    "updated_at": row["updated_at"],
                    # A background cut is the server's own (auto preset); only a viewer's request counts.
                    "_deliberate": not row["background"],
                }
            )

        for items in out.values():
            items.sort(key=lambda item: (-item["updated_at"], item["kind"]))
        return out

    def _regen_jobs(self, job_ids: list[str]) -> set[str]:
        """The jobs the server's background captions regeneration queued (`trigger` via regen)."""
        if not job_ids:
            return set()
        marks = ",".join("?" * len(job_ids))
        rows = self.db.all(
            f"SELECT job_id,detail FROM job_events WHERE stage='queued' AND job_id IN ({marks})",
            job_ids,
        )
        regen: set[str] = set()
        for row in rows:
            try:
                detail = json.loads(row["detail"] or "{}")
            except (TypeError, ValueError):
                continue
            trigger = detail.get("trigger") if isinstance(detail, dict) else None
            if isinstance(trigger, dict) and trigger.get("via") == "regen":
                regen.add(row["job_id"])
        return regen

    def _tile(
        self,
        video_id: str,
        results: list[dict[str, Any]],
        video_rows: list[Any],
        newest: Any,
        meta: dict[str, Any],
        pending: list[dict[str, Any]],
    ) -> dict[str, Any]:
        title = (
            meta.get("title")
            or next(
                (
                    row["title"]
                    for row in sorted(video_rows, key=lambda r: (-r["created_at"], -r["id"]))
                    if row["title"]
                ),
                None,
            )
            or video_id
        )
        channel = (
            meta.get("channel")
            or meta.get("uploader")
            or next(
                (
                    row["channel"]
                    for row in sorted(video_rows, key=lambda r: (-r["created_at"], -r["id"]))
                    if row["channel"]
                ),
                None,
            )
        )
        thumbnail = (
            meta.get("thumbnail")
            or meta.get("thumbnail_url")
            or next(
                (
                    row["thumbnail"]
                    for row in sorted(video_rows, key=lambda r: (-r["created_at"], -r["id"]))
                    if row["thumbnail"]
                ),
                None,
            )
            or THUMBNAIL_URL.format(video_id=video_id)
        )
        length = meta.get("duration_s")
        if length is not None:
            try:
                length = int(round(float(length)))
            except (TypeError, ValueError):
                length = None
        if length is None:
            length = next(
                (
                    row["length_s"]
                    for row in sorted(video_rows, key=lambda r: (-r["created_at"], -r["id"]))
                    if row["length_s"]
                ),
                None,
            )
        return {
            "video_id": video_id,
            "title": title,
            "channel": channel,
            "thumbnail": thumbnail,
            "length_s": length,
            "created_at": newest["created_at"],
            "results": results,
            "pending": pending,
        }

    @staticmethod
    def _item(row: Any, read: bool) -> dict[str, Any]:
        return {
            "id": row["id"],
            "video_id": row["video_id"],
            "kind": row["kind"],
            "result_id": row["result_id"],
            "prompt_key": row["prompt_key"],
            "title": row["title"],
            "length_s": row["length_s"],
            "label": row["label"],
            "thumbnail": row["thumbnail"],
            "created_at": row["created_at"],
            "read": read,
        }
