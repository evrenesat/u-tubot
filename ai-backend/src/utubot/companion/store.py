"""The companion store: the database side of the task lane (ai/COMPANION_PLAN.md, sections 5 and 6).

Two jobs, both built on one rule — a state change and the events it produces are written together:

* :meth:`ingest` takes one device envelope idempotently. ``(device_key, msg_id)`` is inserted into
  ``companion_seen`` in the same transaction as the effect, so a message sent twice has one effect.
* :meth:`apply_trigger` is the only writer of a task's ``status``/``next_*``/``step`` columns; it runs
  the pure :func:`transition` and appends the resulting ``companion_events`` rows in the same
  transaction (the transactional outbox). A test greps for any other writer.

Events are read by a device from its own cursor (``after``); advancing the cursor is the cumulative
acknowledgement that drives "delivered to the TV". A per-user event wakes a held long poll.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from . import models as m
from .context import build_snapshot, snapshot_bytes
from .skills import SkillRegistry
from .transition import Event as TriggerEvent
from .transition import RunSpec, transition
from .util import ulid

SECONDS_PER_DAY = 86400


class CompanionError(Exception):
    """A companion request error with an HTTP status, raised by the store and mapped by the routes."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _now_ms() -> float:
    return time.time() * 1000.0


def _state_from_task(row: Any) -> Any:
    from .transition import TaskState

    return TaskState(
        status=row["status"],
        next_kind=row["next_kind"],
        next_ref=row["next_ref"],
        next_at=row["next_at"],
        step=row["step"],
        attempts=row["attempts"],
        finished_at=row["finished_at"],
        error_class=row["error_class"],
        error_text=row["error_text"],
    )


class CompanionStore:
    def __init__(self, cfg, db: Any, registry: SkillRegistry):
        self.cfg = cfg
        self.db = db
        self.registry = registry
        self._wakes: dict[str, asyncio.Event] = {}

    # ---- idempotent intake ------------------------------------------------------------------

    def ingest(self, device_key: str, user: str, envelope: Any) -> dict[str, Any]:
        msg_id = envelope.msg_id
        now = _now_ms()
        with self.db.transaction() as conn:
            seen = conn.execute(
                "SELECT answer_json FROM companion_seen WHERE device_key=? AND msg_id=?", [device_key, msg_id]
            ).fetchone()
            if seen:
                return json.loads(seen["answer_json"])
            answer = self._ingest_one(conn, device_key, user, envelope, now)
            conn.execute(
                "INSERT INTO companion_seen(device_key,msg_id,answer_json,at) VALUES(?,?,?,?)",
                [device_key, msg_id, json.dumps(answer), now],
            )
        if answer.get("task_id"):
            self.wake(user)
        return answer

    def _ingest_one(self, conn, device_key, user, envelope: Any, now: float) -> dict[str, Any]:
        envelope_type = envelope.type
        if envelope_type == m.TASK_CREATE:
            return self._create_task(conn, device_key, user, envelope, now)
        if envelope_type == m.CONTEXT_SNAPSHOT:
            return self._receive_snapshot(conn, device_key, user, envelope, now)
        if envelope_type == m.QUESTION_ANSWER:
            return self._answer_question(conn, device_key, user, envelope, now)
        if envelope_type == m.RECEIPT:
            return self._record_receipt(conn, device_key, user, envelope, now)
        if envelope_type == m.TASK_CANCEL:
            return self._cancel_task(conn, device_key, user, envelope, now)
        return {"status": "rejected", "error": "unknown message type"}

    def _reject(self, message: str) -> dict[str, Any]:
        return {"status": "rejected", "error": message}

    def _create_task(self, conn, device_key, user, envelope: Any, now: float) -> dict[str, Any]:
        create = envelope.task_create
        if not create:
            return self._reject("a task.create needs a skill")
        skill = self.registry.get(create.skill)
        if not skill:
            return self._reject(f"unknown skill {create.skill!r}")
        hint = (create.input or "").strip()
        if skill.input_kind == "required" and not hint:
            return self._reject(f"{create.skill} needs a question")
        open_count = conn.execute(
            "SELECT COUNT(*) n FROM companion_tasks WHERE user=? AND status='open'", [user]
        ).fetchone()["n"]
        if open_count >= self.cfg.max_open_tasks_per_user:
            return self._reject("too many open tasks")
        task_id = ulid(now / 1000.0)
        req_id = ulid(now / 1000.0 + 1e-6)
        ttl = self.cfg.context_request_ttl_s
        input_json = json.dumps({"skill": skill.id, "input": create.input, "presentation": create.presentation})
        conn.execute(
            "INSERT INTO companion_tasks(id,user,skill,skill_version,origin_device,target_screen,input_json,"
            "status,next_kind,next_ref,next_at,step,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                task_id, user, skill.id, 0, device_key, create.target, input_json, m.STATUS_OPEN,
                m.NEXT_WAITING_DEVICE, req_id, now + ttl * 1000.0, "need_context", now, now,
            ],
        )
        self._insert_event(
            conn, user, task_id, m.CONTEXT_REQUEST_EVENT,
            {"request_id": req_id, "parts": skill.context_parts(), "ttl_s": ttl},
            m.AUDIENCE_SCREEN, False, now + ttl * 1000.0,
        )
        return {"status": "accepted", "task_id": task_id}

    def _receive_snapshot(self, conn, device_key, user, envelope: Any, now: float) -> dict[str, Any]:
        snap = envelope.context_snapshot
        if not snap:
            return self._reject("a context.snapshot needs a body")
        task = self._load_task_conn(conn, user, envelope.task_id)
        if not task or task["status"] != m.STATUS_OPEN or task["step"] != "need_context":
            return self._reject("no task is waiting for a snapshot")
        if snapshot_bytes(snap) > self.cfg.max_snapshot_bytes:
            return self._reject("the snapshot is too large")
        context_id = ulid(now / 1000.0 + 2e-6)
        retention = self._retention_days(conn, user)
        expires = now + retention * SECONDS_PER_DAY * 1000.0 if retention else 0.0
        conn.execute(
            "INSERT INTO companion_contexts(id,user,device_id,task_id,taken_at,body_json,expires_at) VALUES(?,?,?,?,?,?,?)",
            [context_id, user, snap.device_id[:64], envelope.task_id, snap.taken_at_ms or now,
             snap.model_dump_json(), expires],
        )
        conn.execute("UPDATE companion_tasks SET context_id=? WHERE id=?", [context_id, envelope.task_id])
        spec = self._spec_for(task)
        new_state, emissions = transition(_state_from_task(task), TriggerEvent(m.EventName.CONTEXT_RECEIVED), spec, now)
        events = [self._emission_dict(e) for e in emissions]
        self._write_events(conn, user, envelope.task_id, events)
        self._write_state(conn, task["id"], new_state, now)
        self.wake(user)
        return {"status": "accepted"}

    def _answer_question(self, conn, device_key, user, envelope: Any, now: float) -> dict[str, Any]:
        answer = envelope.question_answer
        task = self._load_task_conn(conn, user, envelope.task_id)
        if not task:
            return self._reject("unknown task")
        question = conn.execute(
            "SELECT * FROM companion_questions WHERE task_id=? AND state='open' ORDER BY asked_at LIMIT 1",
            [envelope.task_id],
        ).fetchone()
        if not question:
            return self._reject("no open question for this task")
        rowcount = conn.execute(
            "UPDATE companion_questions SET answer=?, answered_at=?, answered_by=?, state='answered' "
            "WHERE id=? AND state='open'",
            [answer.option, now, device_key[:64], question["id"]],
        ).rowcount
        if rowcount == 0:
            return {"status": "duplicate", "task_id": envelope.task_id}
        skill = self.registry.get(task["skill"])
        step_after = self._step_after(skill, "ask_owner") if skill else None
        if not step_after:
            return {"status": "accepted", "task_id": envelope.task_id}
        spec = self._spec_for(task)
        new_state, emissions = transition(
            _state_from_task(task), TriggerEvent(m.EventName.QUESTION_ANSWERED, {"step": step_after}), spec, now
        )
        events = [self._emission_dict(e) for e in emissions]
        self._write_events(conn, user, envelope.task_id, events)
        self._write_state(conn, task["id"], new_state, now)
        self.wake(user)
        return {"status": "accepted", "task_id": envelope.task_id}

    def _record_receipt(self, conn, device_key, user, envelope: Any, now: float) -> dict[str, Any]:
        # A receipt confirms a card or question left a screen. It is idempotent like every other
        # message: ``ingest`` records the (device_key, msg_id) answer, so this only answers.
        return {"status": "accepted"}

    def _cancel_task(self, conn, device_key, user, envelope: Any, now: float) -> dict[str, Any]:
        task = self._load_task_conn(conn, user, envelope.task_id)
        if not task or task["status"] != m.STATUS_OPEN:
            return self._reject("task is not open")
        conn.execute("DELETE FROM companion_questions WHERE task_id=? AND state='open'", [envelope.task_id])
        spec = self._spec_for(task)
        new_state, emissions = transition(_state_from_task(task), TriggerEvent(m.EventName.CANCEL), spec, now)
        events = [self._emission_dict(e) for e in emissions]
        self._write_events(conn, user, envelope.task_id, events)
        self._write_state(conn, task["id"], new_state, now)
        self.wake(user)
        return {"status": "accepted", "task_id": envelope.task_id}

    # ---- task state (the only writer) -------------------------------------------------------

    def apply_trigger(
        self,
        user: str,
        task_id: str,
        trigger: TriggerEvent,
        spec: RunSpec,
        now: float | None = None,
        extra_events: list[Any] | None = None,
        result_json: str | None = None,
    ) -> Any:
        now = _now_ms() if now is None else now
        with self.db.transaction() as conn:
            task = self._load_task_conn(conn, user, task_id)
            if not task:
                return None
            new_state, emissions = transition(_state_from_task(task), trigger, spec, now)
            events = [self._emission_dict(e) for e in emissions]
            if extra_events:
                events.extend(self._emission_dict(e) for e in extra_events)
            self._write_events(conn, user, task_id, events)
            self._write_state(conn, task_id, new_state, now)
            if result_json is not None:
                conn.execute("UPDATE companion_tasks SET result_json=? WHERE id=?", [result_json, task_id])
            user_for_wake = task["user"]
        self.wake(user_for_wake)
        return new_state

    def _write_state(self, conn, task_id: str, state: Any, now: float) -> None:
        conn.execute(
            "UPDATE companion_tasks SET status=?, next_kind=?, next_ref=?, next_at=?, step=?, attempts=?, "
            "error_class=?, error_text=?, finished_at=?, updated_at=? WHERE id=?",
            [
                state.status, state.next_kind, state.next_ref, state.next_at, state.step, state.attempts,
                state.error_class, state.error_text, state.finished_at, now, task_id,
            ],
        )

    def _write_events(self, conn, user: str, task_id: str, events: list[dict]) -> None:
        for event in events:
            self._insert_event(conn, user, task_id, **event)

    # ---- tasks -----------------------------------------------------------------------------

    def get_task(self, user: str, task_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM companion_tasks WHERE id=? AND user=?", [task_id, user])
        return self._task_row(row) if row else None

    def list_runnable(self, now: float) -> list[dict[str, Any]]:
        """Tasks the runner should act on now: a step to run, or a wait whose deadline has passed."""
        return [
            self._task_row(r)
            for r in self.db.all(
                "SELECT * FROM companion_tasks WHERE status='open' AND ("
                "  next_kind='run' OR "
                "  (next_kind='scheduled' AND next_at<=?) OR "
                "  (next_kind='waiting_device' AND next_at<=?)) "
                "ORDER BY created_at LIMIT 100",
                [now, now],
            )
        ]

    def waiting_owner_due(self, now: float) -> list[dict[str, Any]]:
        """Open tasks waiting on an owner answer whose deadline has passed, in due order."""
        return [
            self._task_row(r)
            for r in self.db.all(
                "SELECT * FROM companion_tasks WHERE status='open' AND next_kind='waiting_owner' AND next_at<=? "
                "ORDER BY next_at",
                [now],
            )
        ]

    def list_tasks(self, user: str, open_only: bool, limit: int) -> list[dict[str, Any]]:
        where = "user=? AND status='open'" if open_only else "user=?"
        rows = self.db.all(
            f"SELECT * FROM companion_tasks WHERE {where} ORDER BY created_at DESC, id DESC LIMIT ?", [user, limit]
        )
        return [self._task_row(r) for r in rows]

    def delete_task(self, user: str, task_id: str) -> bool:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM companion_tasks WHERE id=? AND user=?", [task_id, user]).fetchone()
            if not row:
                return False
            conn.execute("DELETE FROM companion_events WHERE task_id=?", [task_id])
            conn.execute("DELETE FROM companion_questions WHERE task_id=?", [task_id])
            conn.execute("DELETE FROM companion_steps WHERE task_id=?", [task_id])
            conn.execute("DELETE FROM companion_contexts WHERE task_id=?", [task_id])
            conn.execute("DELETE FROM companion_tasks WHERE id=?", [task_id])
            return True

    def delete_all(self, user: str) -> int:
        task_ids = [r["id"] for r in self.db.all("SELECT id FROM companion_tasks WHERE user=?", [user])]
        for task_id in task_ids:
            self.delete_task(user, task_id)
        return self.db.execute_rc("DELETE FROM companion_tasks WHERE user=?", [user])

    # ---- events and cursors ---------------------------------------------------------------

    def read_events(self, user: str, after: int, roles: set[str], device_id: str | None, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT * FROM companion_events WHERE user=? AND seq > ? ORDER BY seq LIMIT ?", [user, after, limit]
        )
        events = []
        for row in rows:
            if not self._audience_matches(row["audience"], roles, device_id):
                continue
            events.append(self._event_row(row))
        return events

    def update_cursor(self, device_key: str, user: str, acked_seq: int, roles: set[str]) -> None:
        self.db.execute(
            "INSERT INTO companion_cursors(device_key,user,acked_seq,roles,polled_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(device_key) DO UPDATE SET acked_seq=excluded.acked_seq, roles=excluded.roles, polled_at=excluded.polled_at",
            [device_key, user, acked_seq, ",".join(sorted(roles)), _now_ms()],
        )

    @staticmethod
    def _audience_matches(audience: str, roles: set[str], device_id: str | None) -> bool:
        if audience == m.AUDIENCE_ALL:
            return True
        if audience.startswith("role:"):
            return audience[5:] in roles
        if audience.startswith("device:"):
            return device_id is not None and audience[7:] == device_id
        return False

    # ---- questions ------------------------------------------------------------------------

    def save_question(
        self, question_id: str, task_id: str, text: str, options: list[str], default_option: str | None, deadline_at: float
    ) -> None:
        self.db.execute(
            "INSERT INTO companion_questions(id,task_id,text,options_json,default_option,state,asked_at,deadline_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            [question_id, task_id, text, json.dumps(options), default_option, "open", _now_ms(), deadline_at],
        )

    def due_questions(self, user: str, now: float) -> list[dict[str, Any]]:
        return self.db.all(
            "SELECT q.* FROM companion_questions q JOIN companion_tasks t ON t.id=q.task_id "
            "WHERE t.user=? AND q.state='open' AND q.deadline_at<=? ORDER BY q.deadline_at LIMIT 50",
            [user, now],
        )

    def set_question_defaulted(self, question_id: str, answer: str | None) -> None:
        self.db.execute(
            "UPDATE companion_questions SET answer=COALESCE(answer, ?), answered_at=?, state='defaulted' WHERE id=?",
            [answer, _now_ms(), question_id],
        )

    def device_context(self, device_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM device_context WHERE device_id=?", [device_id])
        if not row:
            return {"share_screen": False, "share_history": False, "share_frame": False, "consented_at": None}
        return {
            "share_screen": bool(row["share_screen"]),
            "share_history": bool(row["share_history"]),
            "share_frame": bool(row["share_frame"]),
            "consented_at": row["consented_at"],
        }

    def set_device_context(
        self,
        user: str,
        device_id: str,
        *,
        share_screen: bool | None = None,
        share_history: bool | None = None,
        share_frame: bool | None = None,
        consent_version: int | None = None,
    ) -> dict[str, Any]:
        owned = {d["id"] for d in self.db.all("SELECT id FROM device_tokens WHERE user=?", [user])}
        if device_id not in owned:
            raise CompanionError("unknown device", 404)
        current = self.device_context(device_id)
        now = _now_ms()
        share_s = current["share_screen"] if share_screen is None else share_screen
        share_h = current["share_history"] if share_history is None else share_history
        share_f = current["share_frame"] if share_frame is None else share_frame
        consented_at = current["consented_at"]
        version = None
        if (share_s or share_h or share_f) and not current["share_screen"] and not current["share_history"] and not current["share_frame"]:
            if consent_version is None:
                raise CompanionError("consent_version must be shown to the user first", 400)
            version = consent_version
            consented_at = now
        self.db.execute(
            "INSERT INTO device_context(device_id,user,share_screen,share_history,share_frame,consent_version,"
            "consented_at,updated_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET "
            "share_screen=excluded.share_screen, share_history=excluded.share_history, "
            "share_frame=excluded.share_frame, consent_version=COALESCE(excluded.consent_version, consent_version), "
            "consented_at=excluded.consented_at, updated_at=excluded.updated_at",
            [device_id, user, int(share_s), int(share_h), int(share_f), version, consented_at, now],
        )
        return self.device_context(device_id)

    def earliest_seq(self, user: str) -> int:
        row = self.db.one("SELECT MIN(seq) m FROM companion_events WHERE user=?", [user])
        return int(row["m"]) if row and row["m"] is not None else 0

    # ---- contexts -------------------------------------------------------------------------

    def latest_context(self, task_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT body_json FROM companion_contexts WHERE task_id=? ORDER BY taken_at DESC LIMIT 1", [task_id])
        return json.loads(row["body_json"]) if row else None

    # ---- steps ----------------------------------------------------------------------------

    def step_output(self, task_id: str, step: str) -> dict[str, Any] | None:
        row = self.db.one(
            "SELECT output_json, error_class FROM companion_steps WHERE task_id=? AND step=? AND state='finished' "
            "ORDER BY attempt DESC LIMIT 1",
            [task_id, step],
        )
        return json.loads(row["output_json"]) if row and row["output_json"] else None

    def save_step(self, task_id: str, step: str, state: str, output: Any, error_class: str | None = None) -> None:
        attempt = self.db.one(
            "SELECT COALESCE(MAX(attempt), -1) + 1 a FROM companion_steps WHERE task_id=? AND step=?", [task_id, step]
        )["a"]
        self.db.execute(
            "INSERT INTO companion_steps(task_id,step,attempt,state,started_at,ended_at,output_json,error_class) "
            "VALUES(?,?,?,?,?,?,?,?)",
            [task_id, step, attempt, state, _now_ms(), _now_ms(), json.dumps(output or {}), error_class],
        )

    # ---- wake -----------------------------------------------------------------------------

    def wake(self, user: str) -> None:
        event = self._wakes.get(user)
        if event is None:
            event = asyncio.Event()
            self._wakes[user] = event
        event.set()

    def wake_event(self, user: str) -> asyncio.Event | None:
        return self._wakes.get(user)

    # ---- helpers --------------------------------------------------------------------------

    def _spec_for(self, task: Any) -> RunSpec:
        skill = self.registry.get(task["skill"])
        return RunSpec(
            steps=skill.steps if skill else ("need_context", "gather", "answer", "report"),
            max_attempts=self.cfg.max_attempts,
            context_ttl_s=self.cfg.context_request_ttl_s,
            question_ttl_s=self.cfg.question_ttl_s,
            deadline_s=skill.deadline_s if skill else self.cfg.default_deadline_s,
        )

    def spec_for(self, task_id: str) -> RunSpec:
        row = self.db.one("SELECT skill FROM companion_tasks WHERE id=?", [task_id])
        if row is None:
            raise KeyError(f"no task {task_id}")
        return self._spec_for(row)

    def _step_after(self, skill: Any, step: str) -> str | None:
        if not skill:
            return None
        steps = skill.steps
        if step in steps and steps.index(step) + 1 < len(steps):
            return steps[steps.index(step) + 1]
        return None

    def _retention_days(self, conn, user: str) -> int:
        row = conn.execute("SELECT retention_days FROM user_voice WHERE user=?", [user]).fetchone()
        if row is not None and row["retention_days"] is not None:
            return int(row["retention_days"])
        return self.cfg.retention_days

    def _load_task_conn(self, conn, user: str, task_id: str) -> Any | None:
        return conn.execute("SELECT * FROM companion_tasks WHERE id=? AND user=?", [task_id, user]).fetchone()

    def _insert_event(self, conn, user: str, task_id: str, type: str, body: dict, audience: str, needs_receipt: bool, expires_at_ms: float) -> None:
        conn.execute(
            "INSERT INTO companion_events(user,task_id,type,audience,body_json,created_at,expires_at,needs_receipt) "
            "SELECT?,?,?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM companion_tasks WHERE id=?)",
            [user, task_id, type, audience, json.dumps(body), _now_ms(), expires_at_ms, int(bool(needs_receipt)), task_id],
        )

    def _emission_dict(self, emission: Any) -> dict:
        return {
            "type": emission.type,
            "body": emission.body,
            "audience": emission.audience,
            "needs_receipt": emission.needs_receipt,
            "expires_at_ms": emission.expires_at_ms,
        }

    def _event_row(self, row: Any) -> dict[str, Any]:
        return {
            "seq": row["seq"],
            "type": row["type"],
            "task_id": row["task_id"],
            "audience": row["audience"],
            "created_at_ms": row["created_at"],
            "expires_at_ms": row["expires_at"],
            "needs_receipt": bool(row["needs_receipt"]),
            "body": json.loads(row["body_json"]),
        }

    def _task_row(self, row: Any) -> dict[str, Any]:
        return {
            "task_id": row["id"],
            "user": row["user"],
            "skill": row["skill"],
            "status": row["status"],
            "next_kind": row["next_kind"],
            "next_ref": row["next_ref"],
            "step": row["step"],
            "attempts": row["attempts"],
            "error_class": row["error_class"],
            "error_text": row["error_text"],
            "input": json.loads(row["input_json"]),
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "finished_at": row["finished_at"],
        }
