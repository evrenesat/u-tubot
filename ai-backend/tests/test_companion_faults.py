"""Fault tolerance (ai/COMPANION_PLAN.md, section 5.3): the proof that the lane is rock solid.

The backend is one FastAPI process that restarts on every deploy and runs a single in-process runner
(section 6.3). These tests prove the guarantees that matter:
  1. a restart never loses or duplicates a run — build a new store on the same database and the task ends
     ``done`` with exactly one result and one Inbox row;
  2. idempotency — posting every message of a run twice leaves the database state equal to one run;
  3. a screen that never answers does not leave a task open forever — the deadline rule advances it;
  6. the engine retry rule — a busy model retries and, past ``max_attempts``, the task ends ``failed``.

The runner is driven one tick at a time with :meth:`CompanionRunner.drain`, so a test controls exactly when
a step runs and can simulate a restart by building a fresh store on the same database file.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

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
from utubot.companion.runner import CompanionRunner
from utubot.companion.skills import ContextNeeds, Skill, SkillRegistry
from utubot.companion.store import CompanionStore
from utubot.companion.util import _now_ms
from utubot.config import CompanionConfig
from utubot.db import Database
from utubot.inbox import InboxService, KIND_ANSWER
from utubot.llm import LLMBusyError

USER = "owner"
DEVICE = "dev:tv1"
STEPS = ("need_context", "gather", "answer", "report")


def _registry() -> SkillRegistry:
    return SkillRegistry(
        [Skill(id="what_am_i_seeing", title="What am I seeing?", input_kind="optional",
               context=ContextNeeds(screen=True, playback=True, recent=True, screen_optional=True), steps=STEPS)]
    )


class ScriptedLLM:
    """A minimal LLM the runner's :meth:`CompanionRunner._do_answer` can call."""

    def __init__(self, *, responses=None, busy_first: int = 0, always_busy: bool = False):
        self.responses = list(responses or ["You are watching a documentary about the night sky."])
        self.calls: list = []
        self.busy_first = busy_first
        self.always_busy = always_busy

    async def chat(self, task_llm, messages, priority: int = 0, deadline_s: float | None = None):
        self.calls.append(messages)
        if self.always_busy:
            raise LLMBusyError("busy")
        if self.busy_first > 0:
            self.busy_first -= 1
            raise LLMBusyError("busy")
        return self.responses.pop(0)

    @property
    def answer_count(self) -> int:
        return len(self.calls)


def _build(path, *, llm):
    cfg = CompanionConfig()
    db = Database(str(path))
    store = CompanionStore(cfg, db, _registry())
    inbox = InboxService(db)
    svc = SimpleNamespace(store=store, registry=store.registry,
                          cfg=SimpleNamespace(companion=cfg), llm=llm, inbox=inbox)
    runner = CompanionRunner(svc)
    return store, runner, inbox, db


def _snapshot(task_id, *, title="SECRET_TITLE_42", search="SECRET_SEARCH_7"):
    return Envelope(msg_id="s1", type=CONTEXT_SNAPSHOT, task_id=task_id,
                    context_snapshot=ContextSnapshot(device_id="tv1", taken_at_ms=1.0,
                        playback=Playback(source="yt", id="vid_1", title=title, channel="Ch"),
                        search=Search(text=search, mode="library"),
                        focused=Item(id="f1", title=title, channel="Ch")))


def _create(store, msg_id: str = "c1"):
    return store.ingest(DEVICE, USER, Envelope(msg_id=msg_id, type=TASK_CREATE,
                                               task_create=TaskCreate(skill="what_am_i_seeing", input="this video")))["task_id"]


async def _drive(runner, store, task_id, times: int = 8):
    # Push every deadline into the past so a scheduled/waiting task is due on the next tick; harmless for a
    # task already at `run`.
    for _ in range(times):
        store.db.execute("UPDATE companion_tasks SET next_at=? WHERE id=?", [_now_ms() - 1, task_id])
        await runner.drain()
    return store.get_task(USER, task_id)


def test_a_restart_ends_the_task_done_with_one_result_and_one_inbox_row(tmp_path):
    path = tmp_path / "companion.db"
    store, runner, inbox, db = _build(path, llm=ScriptedLLM())
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(task_id))
    asyncio.run(_drive(runner, store, task_id, times=1))  # gather finished with its output -> waits at answer
    assert store.get_task(USER, task_id)["step"] == "answer"
    db.close()  # the process dies here

    # A fresh process rebuilds on the same database and resumes from the durable records.
    db2 = Database(str(path))
    store2 = CompanionStore(CompanionConfig(), db2, _registry())
    runner2 = CompanionRunner(SimpleNamespace(
        store=store2, registry=store2.registry, cfg=SimpleNamespace(companion=CompanionConfig()),
        llm=ScriptedLLM(), inbox=InboxService(db2)))
    task = asyncio.run(_drive(runner2, store2, task_id))
    assert task["status"] == "done"
    assert task["result"]
    assert store2.db.one("SELECT COUNT(*) c FROM inbox WHERE user=? AND kind=?", [USER, KIND_ANSWER])["c"] == 1
    # gather's output was already saved, so the model was called exactly once across both halves of the run
    assert runner.llm.answer_count == 0
    assert runner2.llm.answer_count == 1


def test_posting_every_message_twice_changes_nothing(tmp_path):
    store, runner, inbox, db = _build(tmp_path / "c.db", llm=ScriptedLLM())
    task_id = _create(store, msg_id="c1")
    store.ingest(DEVICE, USER, _snapshot(task_id))  # msg_id "s1"
    asyncio.run(_drive(runner, store, task_id))
    before = _fingerprint(store)

    # The phone's outbox retries; every message arrives again with the same id.
    store.ingest(DEVICE, USER, Envelope(msg_id="c1", type=TASK_CREATE,
                                        task_create=TaskCreate(skill="what_am_i_seeing", input="this video")))
    store.ingest(DEVICE, USER, _snapshot(task_id))  # msg_id "s1" again
    asyncio.run(_drive(runner, store, task_id))
    after = _fingerprint(store)
    assert before == after


def test_a_screen_that_never_polls_advances_past_the_deadline(tmp_path):
    store, runner, inbox, db = _build(tmp_path / "c.db", llm=ScriptedLLM())
    task_id = _create(store)
    # The screen never answers; force the context deadline past.
    store.db.execute("UPDATE companion_tasks SET next_at=? WHERE id=?", [_now_ms() - 1, task_id])
    asyncio.run(_drive(runner, store, task_id))
    task = store.get_task(USER, task_id)
    assert task is not None and task["status"] != "open"  # never left waiting forever
    assert task["status"] == "done"  # it continued with whatever context it had and finished


def test_a_busy_model_retries_then_completes(tmp_path):
    store, runner, inbox, db = _build(tmp_path / "c.db", llm=ScriptedLLM(busy_first=2))
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(task_id))
    task = asyncio.run(_drive(runner, store, task_id))
    assert task["status"] == "done"
    assert runner.llm.answer_count == 3  # two busy answers, then the third succeeds
    assert store.db.one("SELECT COUNT(*) c FROM inbox WHERE user=? AND kind=?", [USER, KIND_ANSWER])["c"] == 1


def test_a_model_down_past_max_attempts_fails_with_the_class(tmp_path):
    store, runner, inbox, db = _build(tmp_path / "c.db", llm=ScriptedLLM(always_busy=True))
    task_id = _create(store)
    store.ingest(DEVICE, USER, _snapshot(task_id))
    task = asyncio.run(_drive(runner, store, task_id))
    assert task["status"] == "failed"
    assert task["error_class"] == "engine_busy"
    assert task["error_text"]  # a sentence the screen can show
    # no result was reported and no inbox item was made for a task that failed
    assert store.db.one("SELECT COUNT(*) c FROM inbox WHERE user=? AND kind=?", [USER, KIND_ANSWER])["c"] == 0


def _fingerprint(store) -> dict:
    def count(table: str) -> int:
        return store.db.one(f"SELECT COUNT(*) c FROM {table}")["c"]
    task_id = store.db.one("SELECT id FROM companion_tasks LIMIT 1")["id"] if count("companion_tasks") else None
    t = store.get_task(USER, task_id) if task_id else None
    return {
        "task_status": t["status"] if t else None,
        "task_result": (t["result"] or {}).get("title") if t and t["result"] else None,
        "events": count("companion_events"),
        "steps": count("companion_steps"),
        "questions": count("companion_questions"),
        "inbox": count("inbox"),
        "seen": count("companion_seen"),
    }
