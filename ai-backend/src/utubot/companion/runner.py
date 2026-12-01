"""The task runner (ai/COMPANION_PLAN.md, section 6.3).

One in-process loop, the same pattern the cut builds use. On start it selects the open tasks that are
ready to move and keeps moving them; a restart resumes everything because the selection on start picks
up every task that was mid-flight. There is no lease and no heartbeat: there is one runner process and
the selection on start is the recovery.

A step that was running when the process died is run again. Steps are written so a second run is
harmless: :meth:`CompanionStore.step_output` records each finished step's output and the runner skips a
step whose output already exists, so a model call that was cut off is simply made again. No model call
decides whether work is stalled: the loop moves a ``scheduled`` task to ``run`` and a ``waiting_device``
task past its deadline by deterministic code.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from ..inbox import KIND_ANSWER
from ..llm import INTERACTIVE, LLMBusyError, LLMError, LLMTask
from . import models as m
from .context import ContextSnapshot
from .models import TaskResult
from .prompts import DEFAULT_SYSTEM, answer_messages
from .skills import SkillRegistry
from .store import CompanionStore
from .transition import Event as TriggerEvent
from .util import _now_ms, ulid

log = logging.getLogger(__name__)


def _first_line(text: str, limit: int = 200) -> str:
    line = (text or "").strip().splitlines()
    line = line[0] if line else ""
    return line[:limit]


class CompanionRunner:
    def __init__(self, svc):
        self.svc = svc
        self.store: CompanionStore = svc.store
        self.registry: SkillRegistry = svc.registry
        self.cfg = svc.cfg.companion
        self.llm = svc.llm
        self._running = False
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while self._running:
            try:
                await self.drain()
            except Exception:  # a failing tick must not stop the loop
                log.exception("companion runner tick failed")
            await asyncio.sleep(self.cfg.poll_interval_s)

    async def drain(self) -> None:
        now = _now_ms()
        for task in self.store.list_runnable(now):
            try:
                await self.run_task(task)
            except Exception:
                log.exception("companion task %s failed to advance", task["task_id"])
        await self.due_questions(now)

    # ---- per task -------------------------------------------------------------------------

    async def run_task(self, task: dict[str, Any]) -> None:
        user = task["user"]
        task_id = task["task_id"]
        next_kind = task["next_kind"]
        if next_kind == m.NEXT_RUN:
            await self._run_step(user, task)
        elif next_kind == m.NEXT_SCHEDULED:
            self.store.apply_trigger(user, task_id, TriggerEvent(m.EventName.DEADLINE), self.store.spec_for(task_id), _now_ms())
        elif next_kind == m.NEXT_WAITING_DEVICE:
            self.store.apply_trigger(user, task_id, TriggerEvent(m.EventName.DEVICE_TIMEOUT), self.store.spec_for(task_id), _now_ms())

    async def _run_step(self, user: str, task: dict[str, Any]) -> None:
        task_id = task["task_id"]
        step = task["step"]
        if step == "gather" or step == "answer":
            if self.store.step_output(task_id, step) is not None:
                self._finish_step(user, task, step)
            elif step == "gather":
                self.store.save_step(task_id, "gather", "finished", {"context": self.store.latest_context(task_id)})
                self._finish_step(user, task, step)
            else:
                await self._do_answer(user, task)
        elif step == "report":
            self._do_report(user, task)
        elif step == "ask_owner":
            self._do_ask_owner(user, task)

    def _finish_step(self, user: str, task: dict[str, Any], step: str) -> None:
        self.store.apply_trigger(
            user, task["task_id"], TriggerEvent(m.EventName.STEP_DONE, {"step": step}),
            self.store.spec_for(task["task_id"]), _now_ms(),
        )

    async def _do_answer(self, user: str, task: dict[str, Any]) -> None:
        task_id = task["task_id"]
        skill = self.registry.get(task["skill"])
        if not skill:
            self._fail_step(user, task, "answer", m.CLASS_BAD_INPUT)
            return
        snap_dict = self.store.latest_context(task_id)
        snap = ContextSnapshot(**(snap_dict or {}))
        hint = (task["input"].get("input") or "") if isinstance(task["input"], dict) else ""
        messages = answer_messages(skill.id, snap, hint, system=DEFAULT_SYSTEM)
        task_llm = LLMTask(model=self.cfg.text_model, feature="companion")
        try:
            text = await self.llm.chat(task_llm, messages, priority=INTERACTIVE, deadline_s=skill.deadline_s)
        except LLMBusyError:
            self._fail_step(user, task, "answer", m.CLASS_ENGINE_BUSY)
            return
        except LLMError:
            self._fail_step(user, task, "answer", m.CLASS_ENGINE_ERROR)
            return
        self.store.save_step(task_id, "answer", "finished", {"text": text})
        self._finish_step(user, task, "answer")

    def _do_report(self, user: str, task: dict[str, Any]) -> None:
        task_id = task["task_id"]
        answer = self.store.step_output(task_id, "answer") or {}
        text = answer.get("text", "")
        skill = self.registry.get(task["skill"])
        title = self._result_title(skill, task, text)
        result = TaskResult(
            title=title,
            summary=_first_line(text),
            markdown=text,
            style=skill.report_screen if skill else "card",
            phone="off",
        )
        # The answer is one inbox item of kind `answer`, keyed by the task id so a second report of
        # the same task does not make a second item (the inbox dedupes on (user, kind, video_id,
        # result_id)); it carries no video, so its tile has no thumbnail.
        self.svc.inbox.add(
            user, task_id, KIND_ANSWER, task_id, title=title, thumbnail=None
        )
        extra = [self._result_event(task_id, result), self._show_event(task_id, result)]
        self.store.apply_trigger(
            user, task_id, TriggerEvent(m.EventName.STEP_DONE, {"step": "report"}),
            self.store.spec_for(task_id), _now_ms(), extra_events=extra, result_json=result.model_dump_json(),
        )

    def _do_ask_owner(self, user: str, task: dict[str, Any]) -> None:
        task_id = task["task_id"]
        user_input = task["input"].get("input", "") if isinstance(task["input"], dict) else ""
        question_id = ulid(_now_ms() / 1000.0 + 3e-6)
        deadline = _now_ms() + self.cfg.question_ttl_s * 1000.0
        self.store.save_question(question_id, task_id, user_input or "Can you clarify which one?", ["", ""], "", deadline)
        self.store.apply_trigger(
            user, task_id, TriggerEvent(m.EventName.QUESTION_CREATED, {"question_id": question_id, "text": user_input, "deadline_at": deadline}),
            self.store.spec_for(task_id), _now_ms(),
        )

    def _fail_step(self, user: str, task: dict[str, Any], step: str, klass: str) -> None:
        self.store.save_step(task["task_id"], step, "failed", {}, error_class=klass)
        self.store.apply_trigger(
            user, task["task_id"], TriggerEvent(m.EventName.STEP_FAILED, {"step": step, "klass": klass}),
            self.store.spec_for(task["task_id"]), _now_ms(),
        )

    # ---- helpers --------------------------------------------------------------------------

    def _result_title(self, skill: Any, task: dict[str, Any], answer: str) -> str:
        if isinstance(task["input"], dict):
            snap_dict = self.store.latest_context(task["task_id"]) or {}
            title = (snap_dict.get("playback") or {}).get("title") or (snap_dict.get("focused") or {}).get("title")
            if title:
                return title
        return skill.title if skill else "Answer"

    def _result_event(self, task_id: str, result: TaskResult) -> Any:
        from .transition import Emission

        return Emission(
            m.TASK_RESULT_EVENT,
            result.model_dump(),
            audience=m.AUDIENCE_ALL,
            needs_receipt=False,
            expires_at_ms=0.0,
        )

    def _show_event(self, task_id: str, result: TaskResult) -> Any:
        from .transition import Emission

        return Emission(
                        m.SHOW_EVENT,
            {"presentation": result.style, "banner_seconds": 20, "pause_playback": False},
            audience=m.AUDIENCE_SCREEN,
            needs_receipt=True,
            expires_at_ms=_now_ms() + self.cfg.show_ttl_s * 1000.0,
        )

    async def due_questions(self, now: float) -> None:
        tasks = self.db_waiting_owner_due(now)
        for task in tasks:
            user = task["user"]
            task_id = task["task_id"]
            question = self.store.db.one(
                "SELECT * FROM companion_questions WHERE task_id=? AND state='open' ORDER BY asked_at LIMIT 1", [task_id]
            )
            if not question:
                continue
            continue_after = question["default_option"] is not None
            step_after = self._step_after(task["skill"])
            if not step_after:
                self.store.set_question_defaulted(question["id"], question["answer"])
                self.store.apply_trigger(
                    user, task_id, TriggerEvent(m.EventName.QUESTION_DEFAULTED, {"continue": False}),
                    self.store.spec_for(task_id), now,
                )
                continue
            self.store.set_question_defaulted(question["id"], question["answer"])
            self.store.apply_trigger(
                user, task_id,
                TriggerEvent(m.EventName.QUESTION_DEFAULTED, {"continue": continue_after, "step": step_after}),
                self.store.spec_for(task_id), now,
            )

    def db_waiting_owner_due(self, now: float) -> list[dict[str, Any]]:
        return self.store.db.all(
            "SELECT * FROM companion_tasks WHERE status='open' AND next_kind='waiting_owner' AND next_at<=? ORDER BY next_at",
            [now],
        )

    def _step_after(self, skill_id: str) -> str | None:
        skill = self.registry.get(skill_id)
        if not skill:
            return None
        steps = skill.steps
        if "ask_owner" in steps:
            i = steps.index("ask_owner")
            if i + 1 < len(steps):
                return steps[i + 1]
        return None
