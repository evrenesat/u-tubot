"""The task state machine (ai/COMPANION_PLAN.md, section 6.2).

One pure function, :func:`transition`, is the only place a task's ``status``/``next_*``/``step``
columns change meaning. The store writes exactly those columns through one function (``_apply``); a
test greps for any other writer. The CHECK constraint on ``companion_tasks`` makes "an open task with
no next step" impossible to store, and every branch here keeps that contract true:

* an open task always leaves with a ``next_kind`` set;
* a task that reaches ``done``/``failed``/``cancelled`` leaves with ``next_kind`` null and a
  ``finished_at`` time;
* no question is left waiting: it is answered, defaulted after its deadline, or cancelled with the
  task it belongs to.

The function takes a small :class:`RunSpec` (the skill's ordered steps and the limits from
``[companion]``) and a wall-clock ``now`` in milliseconds; it returns the new state and the list of
``Emission`` objects the store must append to ``companion_events`` in the same transaction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import models as m
from .util import backoff_s


@dataclass(frozen=True)
class RunSpec:
    steps: tuple[str, ...]
    max_attempts: int
    context_ttl_s: float
    question_ttl_s: float
    deadline_s: float


@dataclass
class TaskState:
    status: str
    next_kind: str | None
    next_ref: str | None
    next_at: float | None
    step: str
    attempts: int
    finished_at: float | None
    error_class: str | None
    error_text: str | None

    def _copy(self, **changes: Any) -> "TaskState":
        return TaskState(**{**self.__dict__, **changes})

    def with_run(self, step: str, attempts: int | None = None) -> TaskState:
        return self._copy(status=m.STATUS_OPEN, next_kind=m.NEXT_RUN, next_ref=step,
                          next_at=None, step=step, attempts=attempts if attempts is not None else self.attempts)

    def with_waiting_device(self, ref: str, at: float) -> TaskState:
        return self._copy(status=m.STATUS_OPEN, next_kind=m.NEXT_WAITING_DEVICE, next_ref=ref, next_at=at)

    def with_waiting_owner(self, ref: str, at: float) -> TaskState:
        return self._copy(status=m.STATUS_OPEN, next_kind=m.NEXT_WAITING_OWNER, next_ref=ref, next_at=at)

    def with_scheduled(self, step: str, at: float, attempts: int) -> TaskState:
        return self._copy(status=m.STATUS_OPEN, next_kind=m.NEXT_SCHEDULED, next_ref=step, next_at=at, attempts=attempts)

    def done(self) -> TaskState:
        return self._copy(status=m.STATUS_DONE, next_kind=None, next_ref=None, next_at=None,
                          finished_at=self.finished_at)

    def failed(self, klass: str, text: str, now: float) -> TaskState:
        return self._copy(status=m.STATUS_FAILED, next_kind=None, next_ref=None, next_at=None,
                          finished_at=now, error_class=klass, error_text=text)

    def cancelled(self, now: float) -> TaskState:
        return self._copy(status=m.STATUS_CANCELLED, next_kind=None, next_ref=None, next_at=None,
                          finished_at=now)


@dataclass(frozen=True)
class Emission:
    type: str
    body: dict[str, Any]
    audience: str = m.AUDIENCE_ALL
    needs_receipt: bool = False
    expires_at_ms: float = 0.0


@dataclass(frozen=True)
class Event:
    name: str
    payload: dict[str, Any] = field(default_factory=dict)


def _next_step(step: str, steps: tuple[str, ...]) -> str | None:
    if step in steps:
        index = steps.index(step)
        if index + 1 < len(steps):
            return steps[index + 1]
    return None


def _phase_for_step(step: str) -> str:
    return {m.NEXT_WAITING_DEVICE: m.PHASE_LOOKING, "gather": m.PHASE_LOOKING,
            "answer": m.PHASE_THINKING, "report": m.PHASE_THINKING}.get(step, m.PHASE_LOOKING)


_FAILURE_SENTENCE = {
    m.CLASS_ENGINE_BUSY: "The service is busy, try again.",
    m.CLASS_ENGINE_ERROR: "I hit an error and could not finish.",
    m.CLASS_DEVICE_OFFLINE: "The TV is not connected, so I could not see its screen.",
    m.CLASS_CONSENT_OFF: "Screen context is off for this device; switch it on to let me see the screen.",
    m.CLASS_NO_CONTEXT: "There was nothing on screen to answer from.",
    m.CLASS_TIMEOUT: "I did not hear back in time and gave up.",
    m.CLASS_BAD_INPUT: "That request was not valid.",
}


def _failure_text(klass: str) -> str:
    return _FAILURE_SENTENCE.get(klass, "I could not finish that.")


def _advance(state: TaskState, spec: RunSpec, now: float, next_step: str | None) -> tuple[TaskState, list[Emission]]:
    if next_step is None:
        return state.done(), []
    return state.with_run(next_step), [Emission(m.TaskStateEvent, {"phase": _phase_for_step(next_step)})]


def transition(state: TaskState, event: Event, spec: RunSpec, now: float) -> tuple[TaskState, list[Emission]]:
    name = event.name
    payload = event.payload

    if name == m.EventName.CREATED:
        ttl = payload.get("ttl_s", spec.context_ttl_s)
        parts = payload.get("parts", ["screen", "recent"])
        at = now + ttl * 1000.0
        emission = Emission(m.ContextRequestEvent, {"request_id": payload["request_id"], "parts": parts, "ttl_s": ttl},
                            audience=m.AUDIENCE_SCREEN, expires_at_ms=at)
        return state.with_waiting_device(payload["request_id"], at), [emission]

    if state.status != m.STATUS_OPEN:
        return state, []

    if name == m.EventName.CONTEXT_RECEIVED:
        if state.step == "need_context":
            return _advance(state, spec, now, _next_step("need_context", spec.steps))

    if name == m.EventName.STEP_DONE:
        return _advance(state, spec, now, _next_step(payload["step"], spec.steps))

    if name == m.EventName.STEP_FAILED:
        return _on_failure(state, payload["step"], payload["klass"], now, spec)

    if name == m.EventName.DEVICE_TIMEOUT:
        # The screen did not answer in time; continue with whatever context the task already has.
        return _advance(state, spec, now, _next_step(state.step, spec.steps))

    if name == m.EventName.DEADLINE:
        # A scheduled retry time passed: run the step again.
        if state.next_kind == m.NEXT_SCHEDULED:
            return state.with_run(state.step, attempts=state.attempts), []
        return state, []

    if name == m.EventName.QUESTION_CREATED:
        at = payload["deadline_at"]
        emission = Emission(
            m.TaskQuestionEvent,
            {"question_id": payload["question_id"], "text": payload["text"],
             "options": payload.get("options", []), "default_option": payload.get("default_option"),
             "expires_ms": at},
            audience=m.AUDIENCE_ALL, needs_receipt=True, expires_at_ms=at,
        )
        return state.with_waiting_owner(payload["question_id"], at), [emission]

    if name == m.EventName.QUESTION_ANSWERED:
        return _advance(state, spec, now, payload["step"]), [
            Emission(m.TaskStateEvent, {"phase": m.PHASE_THINKING, "message": "Thanks"})
        ]

    if name == m.EventName.QUESTION_DEFAULTED:
        if payload.get("continue"):
            return _advance(state, spec, now, payload["step"]), [
                Emission(m.TaskStateEvent, {"phase": m.PHASE_THINKING})
            ]
        return state.cancelled(now), [Emission(m.TaskStateEvent, {"phase": m.PHASE_CANCELLED, "message": "No answer"})]

    if name == m.EventName.CANCEL:
        return state.cancelled(now), [Emission(m.TaskStateEvent, {"phase": m.PHASE_CANCELLED, "message": "Cancelled"})]

    return state, []


def _on_failure(state: TaskState, step: str, klass: str, now: float, spec: RunSpec) -> tuple[TaskState, list[Emission]]:
    if klass in m.TRANSIENT_CLASSES and state.attempts < spec.max_attempts:
        attempt = state.attempts + 1
        at = now + backoff_s(attempt) * 1000.0
        return state.with_scheduled(step, at, attempt), [
            Emission(m.TaskStateEvent, {"phase": m.PHASE_QUEUED, "message": "Busy, trying again"})
        ]
    text = _failure_text(klass)
    return state.failed(klass, text, now), []


# Event names the machine understands, kept separate from the wire ``type`` values so the two cannot
# drift. The store maps them to and from ``companion_events.type``.
class EventName:
    CREATED = "created"
    CONTEXT_RECEIVED = "context_received"
    STEP_DONE = "step_done"
    STEP_FAILED = "step_failed"
    DEVICE_TIMEOUT = "device_timeout"
    DEADLINE = "deadline"
    QUESTION_CREATED = "question_created"
    QUESTION_ANSWERED = "question_answered"
    QUESTION_DEFAULTED = "question_defaulted"
    CANCEL = "cancel"
