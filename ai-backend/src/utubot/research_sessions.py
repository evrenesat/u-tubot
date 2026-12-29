"""Research sessions: one conversation per subject (a YouTube video, a film, or the day's other questions).

A task joins the user's session for its subject; a follow-up names the task it follows (`parent_id`), so a
session holds a tree of questions. See `ai/CONTRACT.md` ("Phone research")."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from .db import Database
from .screens import about_of

DEFAULT_QUESTION = "What am I seeing?"
KIND_VIDEO = "video"
KIND_FILM = "film"
KIND_OTHER = "other"
VIDEO_THUMB = "https://i.ytimg.com/vi/{id}/mqdefault.jpg"
OTHER_TITLE = "Other questions"
SESSION_TITLE_MAX = 200
SESSIONS_LIMIT_MAX = 100
BACKFILL_BATCH = 500


def subject_of(
    state: dict[str, Any], now: float, utc_offset_min: int = 0
) -> tuple[str, str | None, str]:
    """`(kind, subject id, key)` of what a screen snapshot is about; the day of `other` is the user's (UTC by default)."""
    film = state.get("film") if isinstance(state.get("film"), dict) else {}
    if state.get("screen") == "film" or (film and film.get("id")):
        if film.get("id"):
            return KIND_FILM, str(film["id"]), f"{KIND_FILM}:{film['id']}"
    video = state.get("video_id") if state.get("screen") == "player" else None
    if isinstance(video, str) and video:
        return KIND_VIDEO, video, f"{KIND_VIDEO}:{video}"
    zone = timezone(timedelta(minutes=utc_offset_min)) if utc_offset_min else UTC
    day = datetime.fromtimestamp(now, zone).strftime("%Y-%m-%d")
    return KIND_OTHER, None, f"{KIND_OTHER}:{day}"


def _title_of(kind: str, state: dict[str, Any], key: str) -> str:
    film = state.get("film") if isinstance(state.get("film"), dict) else {}
    name = state.get("title") or film.get("name")
    if kind == KIND_OTHER or not name:
        return f"{OTHER_TITLE} {key.split(':', 1)[1]}" if kind == KIND_OTHER else key
    return str(name)[:SESSION_TITLE_MAX]


class SessionStore:
    def __init__(self, db: Database, clock=time.time):
        self.db, self.clock = db, clock

    def join(
        self, user: str, state: dict[str, Any], now: float | None = None, utc_offset_min: int = 0
    ) -> int:
        """The id of the user's session for the screen's subject, created when there is none."""
        now = self.clock() if now is None else now
        kind, subject, key = subject_of(state, now, utc_offset_min)
        row = self.db.one(
            "SELECT id, title FROM research_sessions WHERE user=? AND subject_key=?", [user, key]
        )
        if row is not None:
            if kind != KIND_OTHER and state.get("title") and row["title"] == key:
                self.db.execute(
                    "UPDATE research_sessions SET title=? WHERE id=?",
                    [_title_of(kind, state, key), row["id"]],
                )
            return int(row["id"])
        thumb = VIDEO_THUMB.format(id=subject) if kind == KIND_VIDEO else None
        return self.db.execute_id(
            "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,"
            "updated_at) VALUES(?,?,?,?,?,?,?,?)",
            [user, kind, subject, key, _title_of(kind, state, key), thumb, now, now],
        )

    def touch(self, session_id: int, now: float) -> None:
        self.db.execute("UPDATE research_sessions SET updated_at=? WHERE id=?", [now, session_id])

    def backfill(self) -> int:
        """Give every task made before sessions existed the session of its stored screen snapshot."""
        self.db.execute(
            "UPDATE research_tasks SET question=? WHERE trim(question)=''", [DEFAULT_QUESTION]
        )
        done = 0
        while True:
            rows = self.db.all(
                "SELECT id,user,screen,created_at FROM research_tasks WHERE session_id IS NULL"
                " ORDER BY id LIMIT ?",
                [BACKFILL_BATCH],
            )
            if not rows:
                return done
            for row in rows:
                try:
                    state = json.loads(row["screen"])
                except ValueError:
                    state = {}
                state = state if isinstance(state, dict) else {}
                session = self.join(row["user"], state, float(row["created_at"]))
                self.db.execute(
                    "UPDATE research_tasks SET session_id=? WHERE id=?", [session, row["id"]]
                )
                self.db.execute(
                    "UPDATE research_sessions SET updated_at=MAX(updated_at,?) WHERE id=?",
                    [row["created_at"], session],
                )
                done += 1

    def page(
        self, user: str, limit: int, before: str | None, query: str | None = None
    ) -> dict[str, Any]:
        """Newest-updated sessions first; `next` is the `before` value of the following page (None at the end)."""
        items = self.listing(user, limit, before, query)
        last = items[-1] if len(items) >= limit else None
        return {
            "items": items,
            "next": f"{last['updated_at']!r}_{last['id']}" if last else None,
        }

    def listing(
        self, user: str, limit: int, before: str | None = None, query: str | None = None
    ) -> list[dict[str, Any]]:
        stamp: float | None = None
        last_id = 0
        if before:
            raw_stamp, _, raw_id = before.rpartition("_")
            stamp, last_id = float(raw_stamp), int(raw_id)

        search_clause = ""
        params = [user, stamp, stamp, stamp, last_id]
        if query and query.strip():
            escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            search_clause = " AND EXISTS (SELECT 1 FROM research_tasks t WHERE t.session_id=s.id AND t.question LIKE ? ESCAPE '\\')"
            params.append(f"%{escaped}%")

        params.append(min(limit, SESSIONS_LIMIT_MAX))

        rows = self.db.all(
            "SELECT s.id,s.subject_kind,s.subject_id,s.title,s.thumbnail,s.created_at,s.updated_at,"
            " (SELECT COUNT(*) FROM research_tasks t WHERE t.session_id=s.id) AS n,"
            " (SELECT question FROM research_tasks t WHERE t.session_id=s.id ORDER BY t.id DESC LIMIT 1) AS last_q"
            " FROM research_sessions s WHERE s.user=? AND (? IS NULL OR s.updated_at<? OR (s.updated_at=? AND s.id<?))"
            + search_clause
            + " ORDER BY s.updated_at DESC, s.id DESC LIMIT ?",
            params,
        )
        return [_session_view(r, with_count=True) for r in rows]

    def task_rows(self, user: str, session_id: int) -> tuple[Any, list[Any]] | None:
        """The session row and its task rows (oldest first) for the Markdown export; None when it is not the user's."""
        row = self.db.one(
            "SELECT id,subject_kind,subject_id,title,updated_at FROM research_sessions WHERE id=? AND user=?",
            [session_id, user],
        )
        if row is None:
            return None
        tasks = self.db.all(
            "SELECT id,parent_id,question,mode,status,error,answer,created_at,screen FROM research_tasks"
            " WHERE session_id=? ORDER BY id",
            [session_id],
        )
        return row, tasks

    def detail(self, user: str, session_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            "SELECT id,subject_kind,subject_id,title,thumbnail,created_at,updated_at FROM research_sessions"
            " WHERE id=? AND user=?",
            [session_id, user],
        )
        if row is None:
            return None
        tasks = self.db.all(
            "SELECT id,parent_id,question,mode,status,error,answer,created_at,screen FROM research_tasks"
            " WHERE session_id=? ORDER BY id",
            [session_id],
        )
        nodes: dict[int, dict[str, Any]] = {}
        for t in tasks:
            answer = json.loads(t["answer"]) if t["answer"] else None
            document = (answer or {}).get("document") or {}
            nodes[int(t["id"])] = {
                "id": str(t["id"]),
                "parent_id": str(t["parent_id"]) if t["parent_id"] is not None else None,
                "question": t["question"],
                "mode": t["mode"],
                "status": t["status"],
                "error": t["error"],
                "created_at": float(t["created_at"]),
                "spoken": (answer or {}).get("spoken"),
                "document_title": document.get("title"),
                "about": about_of(json.loads(t["screen"])) if t["screen"] else None,
                "children": [],
            }
        roots: list[dict[str, Any]] = []
        for t in tasks:
            node = nodes[int(t["id"])]
            parent = nodes.get(int(t["parent_id"])) if t["parent_id"] is not None else None
            (parent["children"] if parent else roots).append(node)
        out = _session_view(row, with_count=False)
        out["count"] = len(tasks)
        out["tasks"] = roots
        return out


def _session_view(row, with_count: bool) -> dict[str, Any]:
    out = {
        "id": str(row["id"]),
        "subject_kind": row["subject_kind"],
        "subject_id": row["subject_id"],
        "title": row["title"],
        "thumbnail": row["thumbnail"],
        "created_at": float(row["created_at"]),
        "updated_at": float(row["updated_at"]),
    }
    if with_count:
        out["count"] = int(row["n"])
        out["last_question"] = row["last_q"]
    return out
