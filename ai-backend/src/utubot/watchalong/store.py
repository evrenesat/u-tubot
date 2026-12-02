"""Utterances: what the persona said, what the viewer asked, and the order a page reads them in (`seq`)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from ..db import Database

ROLE_PERSONA, ROLE_VIEWER = "persona", "viewer"
KIND_REMARK, KIND_ANSWER, KIND_RESEARCH, KIND_QUESTION, KIND_NOTE = (
    "remark",
    "answer",
    "research",
    "question",
    "note",
)
STATE_SCHEDULED = "scheduled"
STATE_RELEASED = "released"
STATE_TEXT = "text"
STATE_DROPPED = "dropped"
STATE_SHOWN = "shown"
SPEECH_NONE, SPEECH_PENDING, SPEECH_READY, SPEECH_FAILED = "none", "pending", "ready", "failed"
FEEDBACK = ("good", "bad", "late")
DAY_S = 86400


def view(row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "seq": row["seq"],
        "kind": row["kind"],
        "role": row["role"],
        "text": row["text"],
        "state": row["state"],
        "drop_reason": row["drop_reason"],
        "position_s": row["position_s"],
        "interest": row["interest"],
        "note": row["note"],
        "speech": row["speech_state"],
        "research_task_id": row["research_task_id"],
        "reply_to": row["reply_to"],
        "source": row["source"],
        "at": float(row["at"]),
        "feedback": row["feedback"],
    }


class Utterances:
    def __init__(self, db: Database, clock=time.time, on_change: Callable[[], None] | None = None):
        self.db, self.clock, self.on_change = db, clock, on_change or (lambda: None)

    def add(
        self,
        user: str,
        session_id: str,
        role: str,
        kind: str,
        text: str,
        state: str,
        *,
        source: str = "",
        persona_id: str | None = None,
        persona_version: int | None = None,
        video_id: str | None = None,
        position_s: float | None = None,
        interest: float | None = None,
        note: str | None = None,
        drop_reason: str | None = None,
        speak_at: float | None = None,
        expires: float | None = None,
        speech_state: str = SPEECH_NONE,
        research_task_id: int | None = None,
        reply_to: int | None = None,
    ) -> int:
        new_id = self.db.execute_id(
            "INSERT INTO utterances(user,room_session_id,at,role,kind,source,text,persona_id,persona_version,video_id,"
            "position_s,interest,note,state,drop_reason,speak_at_position,expires_position,speech_state,"
            "research_task_id,reply_to) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                user,
                session_id,
                self.clock(),
                role,
                kind,
                source,
                text,
                persona_id,
                persona_version,
                video_id,
                position_s,
                interest,
                note,
                state,
                drop_reason,
                speak_at,
                expires,
                speech_state,
                research_task_id,
                reply_to,
            ],
        )
        if state != STATE_SCHEDULED:
            self._publish(user, new_id)
        return new_id

    def _publish(self, user: str, utterance_id: int) -> None:
        self.db.execute(
            "UPDATE utterances SET seq=(SELECT COALESCE(MAX(seq),0)+1 FROM utterances WHERE user=?) WHERE id=?",
            [user, utterance_id],
        )
        self.on_change()

    def release(
        self, user: str, utterance_id: int, state: str, *, drop_reason: str | None = None
    ) -> None:
        self.db.execute(
            "UPDATE utterances SET state=?, drop_reason=COALESCE(?, drop_reason) WHERE id=?",
            [state, drop_reason, utterance_id],
        )
        self._publish(user, utterance_id)

    def reschedule(self, utterance_id: int, speak_at: float) -> None:
        self.db.execute(
            "UPDATE utterances SET speak_at_position=? WHERE id=?", [speak_at, utterance_id]
        )

    def set_speech(self, utterance_id: int, state: str) -> None:
        self.db.execute("UPDATE utterances SET speech_state=? WHERE id=?", [state, utterance_id])
        self.on_change()

    def get(self, user: str, utterance_id: int):
        return self.db.one("SELECT * FROM utterances WHERE id=? AND user=?", [utterance_id, user])

    def since(
        self, user: str, session_id: str | None, after: int, limit: int
    ) -> list[dict[str, Any]]:
        marks, args = ["user=?", "seq>?"], [user, after]
        if session_id:
            marks.append("room_session_id=?")
            args.append(session_id)
        rows = self.db.all(
            "SELECT * FROM utterances WHERE " + " AND ".join(marks) + " ORDER BY seq LIMIT ?",
            [*args, limit],
        )
        return [view(r) for r in rows]

    def scheduled(self, session_id: str):
        return self.db.all(
            "SELECT * FROM utterances WHERE room_session_id=? AND state=? ORDER BY id",
            [session_id, STATE_SCHEDULED],
        )

    def recent_remarks(self, session_id: str, limit: int) -> list[str]:
        rows = self.db.all(
            "SELECT text FROM utterances WHERE room_session_id=? AND role=? AND kind IN (?,?,?) AND state IN (?,?,?)"
            " ORDER BY id DESC LIMIT ?",
            [
                session_id,
                ROLE_PERSONA,
                KIND_REMARK,
                KIND_ANSWER,
                KIND_RESEARCH,
                STATE_RELEASED,
                STATE_TEXT,
                STATE_SCHEDULED,
                limit,
            ],
        )
        return [r["text"] for r in reversed(rows)]

    def recent_questions(self, session_id: str, limit: int) -> list[str]:
        rows = self.db.all(
            "SELECT text FROM utterances WHERE room_session_id=? AND role=? AND kind=?"
            " ORDER BY id DESC LIMIT ?",
            [session_id, ROLE_VIEWER, KIND_QUESTION, limit],
        )
        return [r["text"] for r in reversed(rows)]

    def set_feedback(self, user: str, utterance_id: int, feedback: str) -> bool:
        return (
            self.db.execute_rc(
                "UPDATE utterances SET feedback=? WHERE id=? AND user=? AND role=?",
                [feedback, utterance_id, user, ROLE_PERSONA],
            )
            > 0
        )

    def count_since(self, session_id: str, kind: str, since: float) -> int:
        row = self.db.one(
            "SELECT COUNT(*) AS n FROM utterances WHERE room_session_id=? AND kind=? AND at>=?",
            [session_id, kind, since],
        )
        return int(row["n"]) if row else 0

    def active_questions(self, session_id: str) -> int:
        row = self.db.one(
            "SELECT COUNT(*) AS n FROM utterances q WHERE q.room_session_id=? AND q.kind=? AND NOT EXISTS("
            "SELECT 1 FROM utterances a WHERE a.reply_to=q.id)",
            [session_id, KIND_QUESTION],
        )
        return int(row["n"]) if row else 0

    def prune(self, keep_days: int) -> list[int]:
        cutoff = self.clock() - keep_days * DAY_S
        ids = [
            int(r["id"]) for r in self.db.all("SELECT id FROM utterances WHERE at < ?", [cutoff])
        ]
        self.db.execute("DELETE FROM utterances WHERE at < ?", [cutoff])
        return ids
