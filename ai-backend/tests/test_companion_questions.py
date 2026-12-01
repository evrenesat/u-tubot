"""Asking the owner (ai/COMPANION_PLAN.md, section 6.3): the question lifecycle on the server side.

A skill reaches ``ask_owner`` and the runner records a question in ``companion_questions`` and moves the
task to ``waiting_owner`` with a ``task.question`` event. The phone answers with a ``question.answer``
message; the first answer wins and the task runs on, a second answer is a duplicate, and an unanswered
question that passes its deadline is defaulted (continue on a set default, cancel otherwise). Cancelling
the task drops its open questions. These tests drive :meth:`CompanionStore` and the runner's
:meth:`CompanionRunner.due_questions` directly.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from utubot.companion.models import (
    CONTEXT_SNAPSHOT,
    QUESTION_ANSWER,
    TASK_CANCEL,
    TASK_CREATE,
    TASK_QUESTION_EVENT,
    TASK_STATE_EVENT,
    ContextSnapshot,
    Envelope,
    QuestionAnswer,
    TaskCancel,
    TaskCreate,
)
from utubot.companion.runner import CompanionRunner
from utubot.companion.skills import ContextNeeds, Skill, SkillRegistry
from utubot.companion.store import CompanionStore
from utubot.companion.transition import Event as TriggerEvent
from utubot.companion.util import _now_ms
from utubot.config import CompanionConfig
from utubot.db import Database

USER = "owner"
DEVICE = "dev:tv1"
ROLES = {"screen", "controller"}
# a skill that can ask: it has ask_owner between gather and answer
STEPS = ("need_context", "gather", "ask_owner", "answer", "report")


def _registry() -> SkillRegistry:
    return SkillRegistry(
        [Skill(id="ask_me", title="Ask me", input_kind="optional",
               context=ContextNeeds(screen=True, screen_optional=True), steps=STEPS)]
    )


@pytest.fixture
def store(tmp_path):
    cfg = CompanionConfig()
    s = CompanionStore(cfg, Database(":memory:"), _registry())
    yield s
    s.db.close()


def _create(store, msg_id: str = "c1") -> str:
    task_id = store.ingest(DEVICE, USER, Envelope(
        msg_id=msg_id, type=TASK_CREATE, task_create=TaskCreate(skill="ask_me", input="which of these?")))["task_id"]
    return task_id


def _to_ask_owner(store, task_id) -> None:
    # need_context --context--> gather --step_done--> ask_owner
    store.apply_trigger(USER, task_id, TriggerEvent("context_received"), store.spec_for(task_id))
    store.apply_trigger(USER, task_id, TriggerEvent("step_done", {"step": "gather"}), store.spec_for(task_id))


def _ask(store, task_id, *, default_option="", deadline=None, question_id="q1", text="Which one?", options=None) -> str:
    _to_ask_owner(store, task_id)
    if options is None:
        options = ["", ""]
    if deadline is None:
        deadline = _now_ms() + store.cfg.question_ttl_s * 1000.0
    store.save_question(question_id, task_id, text, options, default_option, deadline)
    store.apply_trigger(
        USER, task_id,
        TriggerEvent("question_created", {"question_id": question_id, "text": text, "options": options, "deadline_at": deadline}),
        store.spec_for(task_id), deadline,
    )
    return question_id


def _task_questions(store, task_id):
    return [e for e in store.read_events(USER, 0, ROLES, "tv1") if e["task_id"] == task_id and e["type"] == TASK_QUESTION_EVENT]


def _task_states(store, task_id):
    return [e for e in store.read_events(USER, 0, ROLES, "tv1") if e["task_id"] == task_id and e["type"] == TASK_STATE_EVENT]


def _answer(store, task_id, option="yes", msg_id="a1", device=DEVICE):
    return store.ingest(device, USER, Envelope(msg_id=msg_id, type=QUESTION_ANSWER, task_id=task_id,
                                               question_answer=QuestionAnswer(option=option)))


def test_a_question_is_created_and_the_task_waits_for_the_owner(store):
    task_id = _create(store)
    _ask(store, task_id)

    task = store.get_task(USER, task_id)
    assert task["status"] == "open"
    assert task["next_kind"] == "waiting_owner"
    assert task["next_ref"] == "q1"

    questions = _task_questions(store, task_id)
    assert len(questions) == 1
    body = questions[0]["body"]
    assert body["question_id"] == "q1"
    assert body["options"] == ["", ""]
    assert questions[0]["audience"] == "all"
    assert questions[0]["needs_receipt"] is True


def test_answering_a_question_advances_the_task(store):
    task_id = _create(store)
    _ask(store, task_id)

    answer = _answer(store, task_id, option="the second one")
    assert answer == {"status": "accepted", "task_id": task_id}

    # the question is answered exactly once, with the option and the answering device
    q = store.db.one("SELECT * FROM companion_questions WHERE task_id=?", [task_id])
    assert q["state"] == "answered"
    assert q["answer"] == "the second one"
    assert q["answered_by"] == "dev:tv1"

    task = store.get_task(USER, task_id)
    assert task["next_kind"] == "run"
    assert task["step"] == "answer"

    # the owner is told the task is going again
    assert any(e["body"].get("message") == "Thanks" for e in _task_states(store, task_id))


def test_the_first_answer_wins_and_a_repeated_message_is_idempotent(store):
    task_id = _create(store)
    _ask(store, task_id)

    first = _answer(store, task_id, option="yes")
    # sending the very same message again returns the first answer and changes nothing (one effect)
    same = _answer(store, task_id, option="yes", msg_id="a1")
    assert first == same == {"status": "accepted", "task_id": task_id}

    q = store.db.one("SELECT * FROM companion_questions WHERE task_id=?", [task_id])
    assert q["state"] == "answered"
    assert q["answer"] == "yes"  # the first answer still wins
    assert q["answered_by"] == "dev:tv1"


def test_a_second_distinct_answer_when_the_question_is_answered_is_rejected(store):
    task_id = _create(store)
    _ask(store, task_id)

    _answer(store, task_id, option="yes")
    # the question is no longer open, so a different answer is refused rather than replacing the first
    answer = _answer(store, task_id, option="no", msg_id="a2")
    assert answer["status"] == "rejected"
    assert answer["error"] == "no open question for this task"

    q = store.db.one("SELECT * FROM companion_questions WHERE task_id=?", [task_id])
    assert q["answer"] == "yes"  # the first answer is untouched


def test_answering_when_no_question_is_open_is_rejected(store):
    task_id = _create(store)
    assert _answer(store, task_id, option="yes")["status"] == "rejected"

    # a closed task has no open question either
    _ask(store, task_id)
    store.apply_trigger(USER, task_id, TriggerEvent("cancel"), store.spec_for(task_id))
    assert _answer(store, task_id, option="yes")["error"] == "no open question for this task"


def test_answering_an_unknown_task_is_rejected(store):
    assert _answer(store, "ghost", option="yes")["error"] == "unknown task"


async def test_a_defaulted_question_with_a_default_continues(store):
    task_id = _create(store)
    deadline = _now_ms() - 1000.0
    _ask(store, task_id, default_option="the second one", deadline=deadline)

    runner = _runner(store)
    await runner.due_questions(deadline + 60_000.0)

    q = store.db.one("SELECT * FROM companion_questions WHERE task_id=?", [task_id])
    assert q["state"] == "defaulted"
    assert q["answer"] == "the second one"
    task = store.get_task(USER, task_id)
    assert task["next_kind"] == "run"  # it kept going on the default
    assert task["step"] == "answer"


async def test_a_defaulted_question_without_a_default_cancels(store):
    task_id = _create(store)
    deadline = _now_ms() - 1000.0
    _ask(store, task_id, default_option=None, deadline=deadline)

    runner = _runner(store)
    await runner.due_questions(deadline + 60_000.0)

    q = store.db.one("SELECT * FROM companion_questions WHERE task_id=?", [task_id])
    assert q["state"] == "defaulted"
    assert q["answer"] is None
    task = store.get_task(USER, task_id)
    assert task["status"] == "cancelled"
    assert task["next_kind"] is None


def test_cancelling_a_task_deletes_its_open_questions(store):
    task_id = _create(store)
    _ask(store, task_id)
    assert store.db.one("SELECT COUNT(*) c FROM companion_questions WHERE task_id=?", [task_id])["c"] == 1

    answer = store.ingest(DEVICE, USER, Envelope(msg_id="k1", type=TASK_CANCEL, task_id=task_id, task_cancel=TaskCancel()))
    assert answer["status"] == "accepted"

    task = store.get_task(USER, task_id)
    assert task["status"] == "cancelled"
    assert store.db.one("SELECT COUNT(*) c FROM companion_questions WHERE task_id=?", [task_id])["c"] == 0


def _runner(store) -> CompanionRunner:
    svc = SimpleNamespace(store=store, registry=store.registry, cfg=SimpleNamespace(companion=store.cfg), llm=None)
    return CompanionRunner(svc)
