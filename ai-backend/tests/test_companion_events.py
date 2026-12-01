"""The server-to-device lane: the ``companion_events`` stream the device polls (ai/COMPANION_PLAN.md,
section 4).

A device reads events from its cursor with ``GET /v1/companion/events?after=<seq>`` and is handed the
rows with ``seq > after`` in order. Each event carries an audience the device filters on, and the
stream is the thing a long poll wakes on. These tests drive :meth:`CompanionStore` directly so they do
not depend on the app or auth, and they pin: order, the cursor, audience, and the wake the poll waits
for.
"""

from __future__ import annotations

import pytest

from utubot.companion.models import (
    CONTEXT_REQUEST_EVENT,
    CONTEXT_SNAPSHOT,
    TASK_CREATE,
    TASK_STATE_EVENT,
    ContextSnapshot,
    Envelope,
    TaskCreate,
)
from utubot.companion.skills import ContextNeeds, Skill, SkillRegistry
from utubot.companion.store import CompanionStore
from utubot.config import CompanionConfig
from utubot.db import Database

USER = "owner"
DEVICE = "dev:tv1"
SCREEN_ROLE = "screen"  # the role half of the AUDIENCE_SCREEN ("role:screen") audience
CONTROLLER_ROLE = "controller"
STEPS = ("need_context", "gather", "answer", "report")


def _registry() -> SkillRegistry:
    return SkillRegistry(
        [Skill(id="what_am_i_seeing", title="What am I seeing?", input_kind="optional",
               context=ContextNeeds(screen=True, playback=True, recent=True, screen_optional=True), steps=STEPS)]
    )


@pytest.fixture
def store(tmp_path):
    cfg = CompanionConfig()
    for key, value in {"max_open_tasks_per_user": 5, "context_request_ttl_s": 15.0}.items():
        setattr(cfg, key, value)
    s = CompanionStore(cfg, Database(":memory:"), _registry())
    yield s
    s.db.close()


def _create(store, msg_id: str = "c1") -> Envelope:
    return Envelope(msg_id=msg_id, type=TASK_CREATE, task_create=TaskCreate(skill="what_am_i_seeing", input="this video"))


def _snapshot(store, task_id: str, msg_id: str = "s1") -> Envelope:
    return Envelope(msg_id=msg_id, type=CONTEXT_SNAPSHOT, task_id=task_id,
                    context_snapshot=ContextSnapshot(device_id="tv1", taken_at_ms=1.0))


def _types(events) -> list[str]:
    return [e["type"] for e in events]


def test_a_task_create_emits_a_context_request_for_the_screen(store):
    store.ingest(DEVICE, USER, _create(store))
    events = store.read_events(USER, 0, {SCREEN_ROLE}, "tv1")
    assert _types(events) == [CONTEXT_REQUEST_EVENT]
    assert events[0]["body"]["request_id"]
    assert events[0]["audience"] == "role:screen"
    assert events[0]["needs_receipt"] is False


def test_a_snapshot_emits_a_task_state_visible_to_every_role(store):
    task_id = store.ingest(DEVICE, USER, _create(store))["task_id"]
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    events = store.read_events(USER, 0, {CONTROLLER_ROLE}, "tv1")
    # the controller never sees the private context request, but the task state is for everyone
    assert _types(events) == [TASK_STATE_EVENT]
    assert events[0]["audience"] == "all"


def test_events_are_returned_in_sequence_order(store):
    task_id = store.ingest(DEVICE, USER, _create(store))["task_id"]
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    events = store.read_events(USER, 0, {SCREEN_ROLE, CONTROLLER_ROLE}, "tv1")
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(seqs)
    assert seqs == list(range(seqs[0], seqs[0] + len(seqs)))  # no gaps between them


def test_read_events_after_the_cursor_skips_already_seen_events(store):
    roles = {SCREEN_ROLE, CONTROLLER_ROLE}
    task_id = store.ingest(DEVICE, USER, _create(store))["task_id"]
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    all_events = store.read_events(USER, 0, roles, "tv1")
    assert len(all_events) == 2
    first_seq, second_seq = all_events[0]["seq"], all_events[1]["seq"]

    # after=0 returns everything; after the first event only the second; after the last, nothing.
    assert [e["seq"] for e in store.read_events(USER, 0, roles, "tv1")] == [first_seq, second_seq]
    assert [e["seq"] for e in store.read_events(USER, first_seq, roles, "tv1")] == [second_seq]
    assert store.read_events(USER, second_seq, roles, "tv1") == []


def test_the_cursor_advances_with_update_cursor(store):
    store.update_cursor(DEVICE, USER, 7, {SCREEN_ROLE})
    row = store.db.one("SELECT acked_seq, roles FROM companion_cursors WHERE device_key=?", [DEVICE])
    assert row["acked_seq"] == 7
    assert row["roles"] == "screen"

    store.update_cursor(DEVICE, USER, 9, {SCREEN_ROLE})
    row = store.db.one("SELECT acked_seq, roles FROM companion_cursors WHERE device_key=?", [DEVICE])
    assert row["acked_seq"] == 9  # upsert, not a second row
    assert store.db.one("SELECT COUNT(*) c FROM companion_cursors WHERE device_key=?", [DEVICE])["c"] == 1


def test_earliest_seq_reports_the_oldest_retained_event(store):
    assert store.earliest_seq(USER) == 0
    task_id = store.ingest(DEVICE, USER, _create(store))["task_id"]
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    assert store.earliest_seq(USER) == 1  # the context.request is the first event


def test_wake_is_set_once_a_task_is_created(store):
    assert store.wake_event(USER) is None
    store.ingest(DEVICE, USER, _create(store))
    event = store.wake_event(USER)
    assert event is not None
    assert event.is_set()


def test_wake_flags_the_event_the_long_poll_waits_on(store):
    assert store.wake_event(USER) is None
    store.wake(USER)
    event = store.wake_event(USER)
    assert event is not None and event.is_set()
    store.wake(USER)  # a second wake keeps it set, no error
    assert store.wake_event(USER).is_set()
