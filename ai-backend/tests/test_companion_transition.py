"""The task state machine (ai/COMPANION_PLAN.md, section 6.2).

``transition`` is the only place a task's status/next_*/step change meaning. These tests drive every
event through it and check the result and the events it emits, and they pin the invariant the CHECK
constraint on ``companion_tasks`` stores: an open task always leaves with a ``next_kind`` set, and a
terminal task leaves with none and a finished time.
"""

from __future__ import annotations

import pytest

from utubot.companion.models import (
    AUDIENCE_SCREEN,
    CONTEXT_REQUEST_EVENT,
    TASK_QUESTION_EVENT,
    TASK_STATE_EVENT,
    EventName,
    NEXT_RUN,
    NEXT_SCHEDULED,
    NEXT_WAITING_DEVICE,
    NEXT_WAITING_OWNER,
    PHASE_CANCELLED,
    PHASE_LOOKING,
    PHASE_QUEUED,
    PHASE_THINKING,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_OPEN,
)
from utubot.companion.transition import Event, RunSpec, TaskState, transition

STEPS = ("need_context", "gather", "answer", "report")
SPEC = RunSpec(steps=STEPS, max_attempts=3, context_ttl_s=15.0, question_ttl_s=30.0, deadline_s=60.0)
NOW = 1_000_000.0


def _open(step: str = "need_context", next_kind: str = NEXT_WAITING_DEVICE, **kw) -> TaskState:
    base = dict(status=STATUS_OPEN, next_kind=next_kind, next_ref="req1", next_at=NOW + 15_000,
                step=step, attempts=0, finished_at=None, error_class=None, error_text=None)
    base.update(kw)
    return TaskState(**base)


def _run(state: TaskState, name: str, **payload) -> tuple[TaskState, list]:
    return transition(state, Event(name, payload), SPEC, NOW)


def test_created_waits_for_the_screen_and_requests_context():
    state, emissions = _run(_open(step=""), EventName.CREATED, request_id="req1", ttl_s=15.0)
    assert state.status == STATUS_OPEN
    assert state.next_kind == NEXT_WAITING_DEVICE
    assert state.next_ref == "req1"
    assert state.next_at == NOW + 15_000
    assert len(emissions) == 1
    emission = emissions[0]
    assert emission.type == CONTEXT_REQUEST_EVENT
    assert emission.audience == AUDIENCE_SCREEN
    assert emission.expires_at_ms == NOW + 15_000
    assert emission.body["parts"] == ["screen", "recent"]


def test_context_received_advances_from_need_context_to_gather():
    state, emissions = _run(_open(step="need_context", next_kind=NEXT_WAITING_DEVICE),
                            EventName.CONTEXT_RECEIVED)
    assert state.step == "gather"
    assert state.next_kind == NEXT_RUN
    assert state.next_ref == "gather"
    assert emissions[0].type == TASK_STATE_EVENT
    assert emissions[0].body["phase"] == PHASE_LOOKING


@pytest.mark.parametrize("done_step,next_step,phase",
    [("need_context", "gather", PHASE_LOOKING), ("gather", "answer", PHASE_THINKING), ("answer", "report", PHASE_THINKING)])
def test_step_done_moves_to_the_next_step(done_step, next_step, phase):
    state = _open(step=done_step, next_kind=NEXT_RUN, next_ref=done_step)
    new, emissions = transition(state, Event(EventName.STEP_DONE, {"step": done_step}), SPEC, NOW)
    assert new.next_kind == NEXT_RUN
    assert new.step == next_step
    assert emissions[0].type == TASK_STATE_EVENT
    assert emissions[0].body["phase"] == phase


def test_the_final_step_done_ends_the_task_done():
    state = _open(step="report", next_kind=NEXT_RUN, next_ref="report")
    new, emissions = transition(state, Event(EventName.STEP_DONE, {"step": "report"}), SPEC, NOW)
    assert new.status == STATUS_DONE
    assert new.next_kind is None
    assert new.finished_at == NOW
    assert emissions == []


@pytest.mark.parametrize("klass", ["engine_busy", "engine_error"])
def test_transient_failure_schedules_a_retry_when_attempts_remain(klass):
    state = _open(step="answer", next_kind=NEXT_RUN, next_ref="answer", attempts=1)
    new, emissions = transition(state, Event(EventName.STEP_FAILED, {"step": "answer", "klass": klass}), SPEC, NOW)
    assert new.status == STATUS_OPEN
    assert new.next_kind == NEXT_SCHEDULED
    assert new.attempts == 2
    assert new.next_at > NOW
    assert emissions[0].body["phase"] == PHASE_QUEUED


@pytest.mark.parametrize("klass", ["engine_busy", "engine_error"])
def test_transient_failure_past_max_attempts_fails_with_the_class(klass):
    state = _open(step="answer", next_kind=NEXT_RUN, next_ref="answer", attempts=3)
    new, emissions = transition(state, Event(EventName.STEP_FAILED, {"step": "answer", "klass": klass}), SPEC, NOW)
    assert new.status == STATUS_FAILED
    assert new.next_kind is None
    assert new.error_class == klass
    assert new.error_text
    assert emissions == []


def test_non_transient_failure_ends_the_task_immediately():
    state = _open(step="gather", next_kind=NEXT_RUN, next_ref="gather", attempts=0)
    new, _ = transition(state, Event(EventName.STEP_FAILED, {"step": "gather", "klass": "device_offline"}), SPEC, NOW)
    assert new.status == STATUS_FAILED
    assert new.error_class == "device_offline"
    assert "not connected" in new.error_text


def test_device_timeout_continues_with_what_the_task_has():
    state = _open(step="need_context", next_kind=NEXT_WAITING_DEVICE, next_ref="req1")
    new, emissions = transition(state, Event(EventName.DEVICE_TIMEOUT), SPEC, NOW)
    assert new.step == "gather"
    assert new.next_kind == NEXT_RUN
    assert emissions[0].body["phase"] == PHASE_LOOKING


def test_deadline_restarts_a_scheduled_step():
    scheduled = _open(step="answer", next_kind=NEXT_SCHEDULED, next_ref="answer", next_at=NOW, attempts=2)
    new, emissions = transition(scheduled, Event(EventName.DEADLINE), SPEC, NOW)
    assert new.status == STATUS_OPEN
    assert new.next_kind == NEXT_RUN
    assert new.attempts == 2
    assert emissions == []


def test_deadline_on_a_non_scheduled_task_changes_nothing():
    state = _open(step="gather", next_kind=NEXT_RUN, next_ref="gather")
    new, emissions = transition(state, Event(EventName.DEADLINE), SPEC, NOW)
    assert new is state
    assert emissions == []


def test_question_created_waits_for_the_owner_and_emits_a_question():
    state = _open(step="answer", next_kind=NEXT_RUN, next_ref="answer")
    new, emissions = transition(state, Event(EventName.QUESTION_CREATED,
                                    {"question_id": "q1", "text": "which one?", "default_option": "",
                                     "deadline_at": NOW + 30_000}), SPEC, NOW)
    assert new.status == STATUS_OPEN
    assert new.next_kind == NEXT_WAITING_OWNER
    assert new.next_ref == "q1"
    emission = emissions[0]
    assert emission.type == TASK_QUESTION_EVENT
    assert emission.needs_receipt is True
    assert emission.audience != AUDIENCE_SCREEN
    assert emission.body["question_id"] == "q1"


def test_question_answered_advances_with_a_thanks():
    waiting = _open(step="answer", next_kind=NEXT_WAITING_OWNER, next_ref="q1")
    new, emissions = transition(waiting, Event(EventName.QUESTION_ANSWERED, {"step": "answer"}), SPEC, NOW)
    assert new.next_kind == NEXT_RUN
    assert new.step == "answer"
    assert emissions[0].type == TASK_STATE_EVENT
    assert emissions[0].body == {"phase": PHASE_THINKING, "message": "Thanks"}


@pytest.mark.parametrize("continue_,final", [(True, NEXT_RUN), (False, STATUS_CANCELLED)])
def test_question_defaulted_continues_or_cancels(continue_, final):
    waiting = _open(step="answer", next_kind=NEXT_WAITING_OWNER, next_ref="q1")
    payload = {"continue": continue_}
    if continue_:
        payload["step"] = "answer"
    new, emissions = transition(waiting, Event(EventName.QUESTION_DEFAULTED, payload), SPEC, NOW)
    if continue_:
        assert new.status == STATUS_OPEN
        assert new.next_kind == NEXT_RUN
        assert emissions[0].body["phase"] == PHASE_THINKING
    else:
        assert new.status == STATUS_CANCELLED
        assert new.next_kind is None
        assert emissions[0].body["phase"] == PHASE_CANCELLED


def test_cancel_ends_the_task_cancelled():
    state = _open(step="answer", next_kind=NEXT_RUN, next_ref="answer")
    new, emissions = transition(state, Event(EventName.CANCEL), SPEC, NOW)
    assert new.status == STATUS_CANCELLED
    assert new.next_kind is None
    assert new.finished_at == NOW
    assert emissions[0].body["phase"] == PHASE_CANCELLED


@pytest.mark.parametrize(
    "name,payload",
    [
        (EventName.CREATED, {"request_id": "req1", "ttl_s": 15.0}),
        (EventName.CONTEXT_RECEIVED, {}),
        (EventName.STEP_DONE, {"step": "gather"}),
        (EventName.STEP_FAILED, {"step": "answer", "klass": "device_offline"}),
        (EventName.DEVICE_TIMEOUT, {}),
        (EventName.DEADLINE, {}),
        (EventName.QUESTION_CREATED, {"question_id": "q1", "text": "which?", "default_option": "", "deadline_at": NOW + 30_000}),
        (EventName.QUESTION_ANSWERED, {"step": "answer"}),
        (EventName.QUESTION_DEFAULTED, {"continue": True, "step": "answer"}),
        (EventName.CANCEL, {}),
    ],
)
def test_an_open_task_always_leaves_with_a_next_kind(name, payload):
    """The CHECK invariant: no branch leaves an open task with a ``next_kind`` unset."""
    for start in (_open(step="need_context"), _open(step="gather", next_kind=NEXT_RUN, next_ref="gather"),
                  _open(step="answer", next_kind=NEXT_WAITING_OWNER, next_ref="q1"),
                  _open(step="answer", next_kind=NEXT_SCHEDULED, next_ref="answer", next_at=NOW)):
        new, _ = transition(start, Event(name, payload), SPEC, NOW)
        if new.status == STATUS_OPEN:
            assert new.next_kind is not None, f"{name} left {start.step} open with no next kind"


def test_a_closed_task_ignores_every_event():
    for name in [EventName.STEP_DONE, EventName.CONTEXT_RECEIVED, EventName.CANCEL, EventName.QUESTION_ANSWERED]:
        closed = TaskState(status=STATUS_DONE, next_kind=None, next_ref=None, next_at=None,
                           step="report", attempts=0, finished_at=NOW, error_class=None, error_text=None)
        new, emissions = transition(closed, Event(name), SPEC, NOW)
        assert new is closed
        assert emissions == []


def test_unknown_event_leaves_the_task_unchanged():
    state = _open(step="gather", next_kind=NEXT_RUN, next_ref="gather")
    new, emissions = transition(state, Event("made.up.event", {}), SPEC, NOW)
    assert new is state
    assert emissions == []


def test_question_answered_uses_the_eventName_constant():
    # A guard so the internal event name the machine reads matches the wire event type it writes.
    assert EventName.QUESTION_ANSWERED == "question_answered"
    assert TASK_QUESTION_EVENT == "task.question"
    assert TASK_STATE_EVENT == "task.state"
