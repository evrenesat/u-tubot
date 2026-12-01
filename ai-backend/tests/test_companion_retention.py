"""Retention and deletion (ai/COMPANION_PLAN.md, section 7.3).

A snapshot lives only as part of a task, its lifetime is the user's ``retention_days`` (the one number the
app already keeps in ``user_voice``), and a deleted task takes its events, steps, questions and context with
it in one transaction. Snapshots, frames, searches and titles must never reach a log line. These tests drive
:meth:`CompanionStore` directly.
"""

from __future__ import annotations

import logging

import pytest

from utubot.companion.models import (
    CONTEXT_SNAPSHOT,
    TASK_CREATE,
    ContextSnapshot,
    Envelope,
    Item,
    Playback,
    Search,
    TaskCreate,
)
from utubot.companion.skills import ContextNeeds, Skill, SkillRegistry
from utubot.companion.store import CompanionStore
from utubot.companion.transition import Event as TriggerEvent
from utubot.companion.util import _now_ms
from utubot.config import CompanionConfig
from utubot.db import Database

USER = "owner"
DEVICE = "dev:tv1"
SECONDS_PER_DAY = 86400
TOLERANCE_MS = 5000  # the store uses the real clock, so allow a few seconds of drift
STEPS = ("need_context", "gather", "answer", "report")


def _registry() -> SkillRegistry:
    return SkillRegistry(
        [Skill(id="what_am_i_seeing", title="What am I seeing?", input_kind="optional",
               context=ContextNeeds(screen=True, playback=True, recent=True, screen_optional=True), steps=STEPS)]
    )


@pytest.fixture
def store(tmp_path):
    cfg = CompanionConfig()
    s = CompanionStore(cfg, Database(":memory:"), _registry())
    yield s
    s.db.close()


def _set_retention(store, days):
    store.db.execute(
        "INSERT INTO user_voice(user,retention_days,updated_at) VALUES(?,?,?) "
        "ON CONFLICT(user) DO UPDATE SET retention_days=excluded.retention_days, updated_at=excluded.updated_at",
        [USER, days, 1.0])


def _create(store, msg_id: str = "c1"):
    return store.ingest(DEVICE, USER, Envelope(
        msg_id=msg_id, type=TASK_CREATE,
        task_create=TaskCreate(skill="what_am_i_seeing", input="this video")))["task_id"]


def _snapshot(store, task_id, msg_id: str = "s1", *, title="SECRET_TITLE_42", search="SECRET_SEARCH_7"):
    return Envelope(msg_id=msg_id, type=CONTEXT_SNAPSHOT, task_id=task_id,
                    context_snapshot=ContextSnapshot(device_id="tv1", taken_at_ms=1.0,
                        playback=Playback(source="yt", id="vid_1", title=title, channel="Ch"),
                        search=Search(text=search, mode="library"),
                        focused=Item(id="f1", title=title, channel="Ch")))


def _context_row(store, task_id):
    return store.db.one("SELECT * FROM companion_contexts WHERE task_id=?", [task_id])


def test_zero_retention_stores_a_context_that_never_expires_by_time(store):
    _set_retention(store, 0)
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    assert _context_row(store, task_id)["expires_at"] == 0.0


def test_a_context_expires_after_the_user_retention_days(store):
    _set_retention(store, 7)
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    row = _context_row(store, task_id)
    assert row["expires_at"] > 0
    assert abs(row["expires_at"] - (_now_ms() + 7 * SECONDS_PER_DAY * 1000)) < TOLERANCE_MS


def test_the_user_setting_overrides_the_config_default(store):
    store.cfg.retention_days = 30
    _set_retention(store, 1)  # the user's value wins over the 30-day config default
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    row = _context_row(store, task_id)
    assert abs(row["expires_at"] - (_now_ms() + 1 * SECONDS_PER_DAY * 1000)) < TOLERANCE_MS


def test_the_config_default_is_used_when_the_user_has_no_setting(store):
    store.cfg.retention_days = 10  # no user_voice row for USER -> the config default drives it
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    row = _context_row(store, task_id)
    assert abs(row["expires_at"] - (_now_ms() + 10 * SECONDS_PER_DAY * 1000)) < TOLERANCE_MS


def test_a_snapshot_is_only_stored_with_a_waiting_task(store):
    # a snapshot for a task that does not exist is refused and stores nothing
    assert store.ingest(DEVICE, USER, _snapshot(store, "ghost"))["status"] == "rejected"
    # a task already past need_context is not waiting for a snapshot
    task_id = _create(store)
    store.apply_trigger(USER, task_id, TriggerEvent("context_received"), store.spec_for(task_id))
    assert store.ingest(DEVICE, USER, _snapshot(store, task_id))["status"] == "rejected"
    assert store.db.one("SELECT COUNT(*) c FROM companion_contexts")["c"] == 0


def test_a_valid_snapshot_links_its_context_to_the_task(store):
    task_id = _create(store)
    assert store.ingest(DEVICE, USER, _snapshot(store, task_id))["status"] == "accepted"
    row = _context_row(store, task_id)
    assert row is not None
    assert row["user"] == USER
    assert row["task_id"] == task_id


def test_deleting_a_task_takes_its_events_steps_questions_and_context(store):
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(store, task_id))
    store.apply_trigger(USER, task_id, TriggerEvent("context_received"), store.spec_for(task_id))
    store.apply_trigger(USER, task_id, TriggerEvent("step_done", {"step": "gather"}), store.spec_for(task_id))
    store.save_step(task_id, "gather", "finished", {"context": "snapshot"})
    store.save_question("q1", task_id, "which?", ["a", "b"], "", _now_ms() + 60000)

    assert store.db.one("SELECT COUNT(*) c FROM companion_events WHERE task_id=?", [task_id])["c"] >= 2
    assert store.db.one("SELECT COUNT(*) c FROM companion_steps WHERE task_id=?", [task_id])["c"] == 1
    assert store.db.one("SELECT COUNT(*) c FROM companion_questions WHERE task_id=?", [task_id])["c"] == 1
    assert store.db.one("SELECT COUNT(*) c FROM companion_contexts WHERE task_id=?", [task_id])["c"] == 1

    assert store.delete_task(USER, task_id) is True
    for table in ("companion_events", "companion_steps", "companion_questions", "companion_contexts"):
        assert store.db.one(f"SELECT COUNT(*) c FROM {table} WHERE task_id=?", [task_id])["c"] == 0
    assert store.db.one("SELECT COUNT(*) c FROM companion_tasks WHERE id=?", [task_id])["c"] == 0
    assert store.get_task(USER, task_id) is None


def test_no_private_data_reaches_the_log_during_a_task(store, caplog):
    task_id = _create(store)
    with caplog.at_level(logging.INFO):
        store.ingest(DEVICE, USER, _snapshot(store, task_id))  # stores a private title + search
        store.apply_trigger(USER, task_id, TriggerEvent("context_received"), store.spec_for(task_id))
    text = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "SECRET_TITLE_42" not in text
    assert "SECRET_SEARCH_7" not in text
    assert "vid_1" not in text
