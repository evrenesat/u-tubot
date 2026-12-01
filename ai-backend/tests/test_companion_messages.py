"""The device-to-server lane: :meth:`CompanionStore.ingest` (ai/COMPANION_PLAN.md, section 4).

This is the bus the phone and the TV push messages onto. The rules these pin are the ones the plan
calls out in section 4.3 and the critical invariants: a message is accepted, rejected or (for a
question answered twice) a duplicate; the same message sent again returns the *first* answer and
changes nothing; every reject is a clear reason; and the tunables in ``[companion]`` bound what a
client can put on the bus. Tests drive the store directly so they do not depend on the app or auth.
"""

from __future__ import annotations

import pytest

from utubot.companion.context import snapshot_bytes
from utubot.companion.models import (
    CONTEXT_SNAPSHOT,
    CONTEXT_REQUEST_EVENT,
    QUESTION_ANSWER,
    RECEIPT,
    TASK_CANCEL,
    TASK_CREATE,
    ContextSnapshot,
    Envelope,
    QuestionAnswer,
    Receipt,
    TaskCancel,
    TaskCreate,
)
from utubot.companion.skills import ContextNeeds, Skill, SkillRegistry
from utubot.companion.store import CompanionStore
from utubot.config import CompanionConfig
from utubot.db import Database

USER = "owner"
DEVICE = "dev:tv1"
PHONE = "dev:phone1"
SCREEN_ROLE = "screen"  # the role half of the AUDIENCE_SCREEN ("role:screen") event audience
STEPS = ("need_context", "gather", "answer", "report")


def _registry() -> SkillRegistry:
    return SkillRegistry(
        [
            Skill(
                id="what_am_i_seeing",
                title="What am I seeing?",
                input_kind="optional",
                context=ContextNeeds(screen=True, playback=True, recent=True, screen_optional=True),
                steps=STEPS,
            ),
            Skill(
                id="ask_me",
                title="Ask me",
                input_kind="required",
                context=ContextNeeds(),
                steps=STEPS,
            ),
        ]
    )


def _make_store(tmp_path, **companion) -> CompanionStore:
    cfg = CompanionConfig()
    for key, value in companion.items():
        setattr(cfg, key, value)
    store = CompanionStore(cfg, Database(":memory:"), _registry())
    return store


def _create(store, msg_id: str = "m1", skill: str = "what_am_i_seeing", input: str = "this video") -> Envelope:
    return Envelope(msg_id=msg_id, type=TASK_CREATE, task_create=TaskCreate(skill=skill, input=input))


def test_a_task_create_is_accepted_and_waits_for_the_screen(store):
    answer = store.ingest(DEVICE, USER, _create(store))
    assert answer["status"] == "accepted"
    assert answer["task_id"]

    task = store.get_task(USER, answer["task_id"])
    assert task["status"] == "open"
    assert task["next_kind"] == "waiting_device"
    assert task["step"] == "need_context"
    assert task["input"]["skill"] == "what_am_i_seeing"

    # The screen is asked for a context request; a screen-role device sees it, a controller does not.
    screen_events = store.read_events(USER, 0, {SCREEN_ROLE}, "tv1")
    assert screen_events and screen_events[-1]["type"] == CONTEXT_REQUEST_EVENT
    assert screen_events[-1]["body"]["ttl_s"] == 15.0
    assert store.read_events(USER, 0, {"controller"}, "tv1") == []


def test_the_same_message_twice_returns_the_first_answer_and_changes_nothing(store):
    first = store.ingest(DEVICE, USER, _create(store, msg_id="dup"))
    second = store.ingest(DEVICE, USER, _create(store, msg_id="dup"))
    assert second == first
    assert len(store.list_tasks(USER, open_only=True, limit=50)) == 1


def test_a_batch_sent_twice_changes_nothing(store):
    batch = [
        _create(store, msg_id="b1"),
        Envelope(msg_id="b2", type=RECEIPT, receipt=Receipt(state="shown")),
    ]
    first = [store.ingest(DEVICE, USER, env) for env in batch]
    second = [store.ingest(DEVICE, USER, env) for env in batch]
    assert first == second
    assert len(store.list_tasks(USER, open_only=True, limit=50)) == 1


def test_an_unknown_skill_is_rejected_with_a_reason(store):
    answer = store.ingest(DEVICE, USER, _create(store, skill="nope"))
    assert answer == {"status": "rejected", "error": "unknown skill 'nope'"}
    assert store.list_tasks(USER, open_only=True, limit=50) == []


def test_a_required_input_skill_without_input_is_rejected(store):
    answer = store.ingest(DEVICE, USER, _create(store, skill="ask_me", input=""))
    assert answer["status"] == "rejected"
    assert "needs a question" in answer["error"]


def test_a_snapshot_to_a_task_not_waiting_is_rejected(store):
    answer = store.ingest(DEVICE, USER, Envelope(
        msg_id="s1", type=CONTEXT_SNAPSHOT, task_id="ghost", context_snapshot=ContextSnapshot()))
    assert answer == {"status": "rejected", "error": "no task is waiting for a snapshot"}


def test_a_snapshot_moves_the_waiting_task_from_need_context_to_gather(store):
    task_id = store.ingest(DEVICE, USER, _create(store))["task_id"]
    answer = store.ingest(DEVICE, USER, Envelope(
        msg_id="s2", type=CONTEXT_SNAPSHOT, task_id=task_id,
        context_snapshot=ContextSnapshot(device_id="tv1", playback={"source": "yt", "id": "v", "title": "T"})))
    assert answer["status"] == "accepted"
    task = store.get_task(USER, task_id)
    assert task["step"] == "gather"
    assert task["next_kind"] == "run"


def test_an_answer_to_an_unknown_task_is_rejected(store):
    answer = store.ingest(PHONE, USER, Envelope(
        msg_id="a1", type=QUESTION_ANSWER, task_id="ghost", question_answer=QuestionAnswer(option="yes")))
    assert answer == {"status": "rejected", "error": "unknown task"}


def test_a_receipt_is_accepted_and_idempotent(store):
    env = Envelope(msg_id="r1", type=RECEIPT, task_id="t1", receipt=Receipt(state="shown"))
    assert store.ingest(DEVICE, USER, env) == {"status": "accepted"}
    assert store.ingest(DEVICE, USER, env) == {"status": "accepted"}


def test_cancelling_an_open_task_marks_it_finished(store):
    task_id = store.ingest(DEVICE, USER, _create(store))["task_id"]
    answer = store.ingest(DEVICE, USER, Envelope(msg_id="k1", type=TASK_CANCEL, task_id=task_id, task_cancel=TaskCancel()))
    assert answer["status"] == "accepted"
    task = store.get_task(USER, task_id)
    assert task["status"] == "cancelled"
    assert task["finished_at"] is not None


def test_too_many_open_tasks_are_rejected_by_the_limit(tmp_path):
    store = _make_store(tmp_path, max_open_tasks_per_user=1)
    try:
        store.ingest(DEVICE, USER, _create(store, msg_id="x1"))
        answer = store.ingest(DEVICE, USER, _create(store, msg_id="x2"))
        assert answer == {"status": "rejected", "error": "too many open tasks"}
    finally:
        store.db.close()


def test_an_oversized_snapshot_is_rejected_by_the_limit(tmp_path):
    store = _make_store(tmp_path, max_snapshot_bytes=100)
    try:
        task_id = store.ingest(DEVICE, USER, _create(store, msg_id="c9"))["task_id"]
        answer = store.ingest(DEVICE, USER, Envelope(
            msg_id="s9", type=CONTEXT_SNAPSHOT, task_id=task_id, context_snapshot=ContextSnapshot()))
        assert snapshot_bytes(ContextSnapshot()) > 100
        assert answer == {"status": "rejected", "error": "the snapshot is too large"}
    finally:
        store.db.close()


@pytest.fixture
def store(tmp_path):
    store = _make_store(tmp_path)
    yield store
    store.db.close()
