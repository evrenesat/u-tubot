from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from .bg import TaskRegistry
from .config import Config, UserPolicy
from .db import Database
from .errors import public_error
from .llm import BACKGROUND
from .models import BatchVideo, Verdict, VideoMeta
from .prompts import PromptStore
from .transcripts import NoCaptions, YoutubeDelayed
from .userproviders import CACHE_SCOPE_MARK, UserBudgetError

SUMMARY = "summary"
ANSWER = "answer"
ASSESS = "assess"
BATCH_TASKS = (SUMMARY, ANSWER, ASSESS)


def _meta_for(video: BatchVideo) -> dict[str, Any]:
    return {
        "title": video.title,
        "channel": video.channel,
        "channel_id": video.channel_id,
        "duration_s": video.duration_s,
        "is_live": video.is_live,
    }


class BatchQueue:
    """The feed snapshot (`POST /v1/batch`): the visible rows' video ids with the tasks the TV
    wants preloaded (summary, answer, assess). Every task is queued at background priority so it
    never displaces a viewer's interactive work, and each task's result is stored per user so
    `GET /v1/batch` reports progress as results land."""

    def __init__(self, cfg: Config, db: Database, content, assessor, prompts: PromptStore):
        self.cfg = cfg.batch
        self.db = db
        self.content = content
        self.assessor = assessor
        self.prompts = prompts
        self._tasks: set[asyncio.Task] = set()
        self._failures = TaskRegistry(self.cfg.failure_cooldown_s)

    def _spawn(self, coro: Any) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _record(
        self,
        user: str,
        video_id: str,
        task: str,
        status: str,
        *,
        priority: int = BACKGROUND,
        result: Any = None,
        error: str | None = None,
    ) -> None:
        created = self.db.one(
            "SELECT created_at FROM batch_tasks WHERE user=? AND video_id=? AND task=?",
            [user, video_id, task],
        )
        self.db.execute(
            "INSERT OR REPLACE INTO batch_tasks(user,video_id,task,priority,status,result,"
            "error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            [
                user,
                video_id,
                task,
                priority,
                status,
                None
                if result is None
                else (
                    result.model_dump_json() if isinstance(result, Verdict) else json.dumps(result)
                ),
                error,
                created["created_at"] if created else time.time(),
                time.time(),
            ],
        )

    def _status_row(self, user: str, video_id: str, task: str) -> dict[str, Any] | None:
        row = self.db.one(
            "SELECT status,priority,result,error,updated_at FROM batch_tasks "
            "WHERE user=? AND video_id=? AND task=?",
            [user, video_id, task],
        )
        if row is None:
            return None
        return {
            "status": row["status"],
            "priority": row["priority"],
            "result": json.loads(row["result"]) if row["result"] else None,
            "error": row["error"],
            "updated_at": row["updated_at"],
        }

    def _prepare(
        self, user: str, policy: UserPolicy, videos: list[BatchVideo]
    ) -> tuple[list[tuple[str, str]], list[str]]:
        """Validate and de-duplicate the request into the (video_id, task) pairs to run and the
        ordered list of video ids to report, skipping a pair already queued or running for this
        user (a re-submission of a feed snapshot the TV already sent)."""
        cfg = self.cfg
        max_tasks = cfg.max_tasks_per_request
        pairs: list[tuple[str, str]] = []
        video_ids: list[str] = []
        seen_videos: set[str] = set()
        seen_tasks: set[tuple[str, str]] = set()
        for video in videos:
            if video_ids and len(video_ids) >= cfg.max_videos_per_request:
                break
            if video.video_id in seen_videos:
                continue
            seen_videos.add(video.video_id)
            video_ids.append(video.video_id)
            for entry in video.tasks:
                if len(pairs) >= max_tasks:
                    break
                key = (video.video_id, entry.task)
                if key in seen_tasks:
                    continue
                seen_tasks.add(key)
                existing = self._status_row(user, video.video_id, entry.task)
                if existing and existing["status"] in ("queued", "running"):
                    continue
                pairs.append(key)
        return pairs, video_ids

    def _title_question(self, video_id: str, video: BatchVideo) -> str | None:
        # A scoped row belongs to one own-upstream caller, never the title question of another user.
        row = self.db.one(
            "SELECT json FROM triage WHERE video_id=? AND instr(topics_hash, ?)=0",
            [video_id, CACHE_SCOPE_MARK],
        )
        if row:
            question = json.loads(row["json"]).get("title_question")
            if question:
                return question
        title = (video.title or "").strip()
        if title.endswith("?"):
            return title
        return None

    async def submit(
        self, user: str, policy: UserPolicy, videos: list[BatchVideo], wait_ms: int | None
    ) -> dict[str, Any]:
        pairs, video_ids = self._prepare(user, policy, videos)
        meta_by_id = {v.video_id: v for v in videos}
        questions: dict[str, str | None] = {}
        spawned: list[asyncio.Task] = []
        for video_id, task in pairs:
            if video_id not in questions:
                questions[video_id] = self._title_question(video_id, meta_by_id[video_id])
            self._record(user, video_id, task, "queued")
            spawned.append(
                self._spawn(
                    self._run_task(
                        user, policy, video_id, task, questions[video_id], meta_by_id[video_id]
                    )
                )
            )
        if wait_ms:
            await asyncio.wait(spawned, timeout=min(wait_ms, self.cfg.wait_ms_cap) / 1000.0)
        return self._snapshot(user, video_ids)

    def _snapshot(self, user: str, video_ids: list[str]) -> dict[str, Any]:
        """The status of the just-submitted feed snapshot: every submitted row, in order, with the
        status of each of its tasks (all `queued` the moment they are recorded, then `running`,
        `ready` or `failed` as they progress)."""
        rows = self.db.all(
            "SELECT video_id,task,status,priority,result,error,updated_at FROM batch_tasks "
            "WHERE user=? AND video_id IN ({})".format(",".join("?" * len(video_ids))),
            [user, *video_ids],
        )
        by_video: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            by_video.setdefault(row["video_id"], []).append(
                {
                    "task": row["task"],
                    "status": row["status"],
                    "priority": row["priority"],
                    "result": json.loads(row["result"]) if row["result"] else None,
                    "error": row["error"],
                    "updated_at": row["updated_at"],
                }
            )
        return {
            "tasks": [
                {"video_id": video_id, "tasks": by_video.get(video_id, [])}
                for video_id in video_ids
            ]
        }

    async def _run_task(
        self,
        user: str,
        policy: UserPolicy,
        video_id: str,
        task: str,
        question: str | None,
        video: BatchVideo,
    ) -> None:
        self._record(user, video_id, task, "running", priority=BACKGROUND)
        try:
            if task == ASSESS:
                await self._run_assess(user, policy, video_id, video)
            elif task == SUMMARY:
                await self._run_summary(user, policy, video_id, video)
            elif task == ANSWER:
                await self._run_answer(user, policy, video_id, question, video)
        except UserBudgetError:
            raise
        except Exception as exc:  # noqa: BLE001 - a batch task never breaks the feed snapshot
            problem = self._transcript_problem(video_id, exc)
            if problem:
                return
            self._record(user, video_id, task, "failed", error=self._public_error(exc))

    async def _run_assess(
        self, user: str, policy: UserPolicy, video_id: str, video: BatchVideo
    ) -> None:
        results = await self.assessor.assess(
            user, policy, [VideoMeta(**video.model_dump())], wait_ms=self.cfg.wait_ms_cap
        )
        verdict = results[0]
        if verdict.status == "ready":
            self._record(user, video_id, ASSESS, "ready", result=verdict)

    async def _run_summary(
        self, user: str, policy: UserPolicy, video_id: str, video: BatchVideo
    ) -> None:
        key = self.prompts.panel_key(user)
        prompt = self.prompts.resolve(user, key)
        if prompt is None:
            self._record(user, video_id, SUMMARY, "failed", error="no summary prompt configured")
            return
        prompt = self.content.with_user_model(prompt, policy)
        task = self.content._start_summary(
            policy, video_id, prompt, key, prompt.content_hash(), _meta_for(video), BACKGROUND
        )
        await self._finish(
            user, video_id, SUMMARY, task, {"text": None, "source": None, "prompt": key}
        )

    async def _run_answer(
        self,
        user: str,
        policy: UserPolicy,
        video_id: str,
        question: str | None,
        video: BatchVideo,
    ) -> None:
        if not question:
            self._record(user, video_id, ANSWER, "failed", error="the title poses no question")
            return
        task = self.content._start_ask(policy, video_id, question, _meta_for(video), BACKGROUND)
        await self._finish(user, video_id, ANSWER, task, {"answer": None})

    async def _finish(
        self,
        user: str,
        video_id: str,
        task: str,
        task_obj: asyncio.Task,
        ready_result: dict[str, Any],
    ) -> None:
        try:
            await task_obj
        except UserBudgetError:
            raise
        exc = task_obj.exception()
        if isinstance(exc, UserBudgetError):
            raise exc
        if self._transcript_problem(video_id, exc) is not None:
            return
        if exc is not None:
            self._record(user, video_id, task, "failed", error=self._public_error(exc))
            return
        if task is ANSWER:
            ready_result["answer"] = task_obj.result()
        else:
            text, source = task_obj.result()
            ready_result["text"] = text
            ready_result["source"] = source
        self._record(user, video_id, task, "ready", result=ready_result)

    def _transcript_problem(
        self, video_id: str, exc: BaseException | None
    ) -> dict[str, Any] | None:
        if exc is None:
            return None
        return self.content.transcription.problem(video_id, exc, {})

    @staticmethod
    def _public_error(exc: BaseException) -> str:
        if isinstance(exc, (NoCaptions, YoutubeDelayed)):
            return "needs a transcript"
        return public_error(exc, "batch task")

    def progress(self, user: str, video_ids: list[str] | None) -> dict[str, Any]:
        if video_ids:
            rows = self.db.all(
                "SELECT video_id,task,status,priority,result,error,updated_at FROM batch_tasks "
                "WHERE user=? AND video_id IN ({})".format(",".join("?" * len(video_ids))),
                [user, *video_ids],
            )
        else:
            rows = self.db.all(
                "SELECT video_id,task,status,priority,result,error,updated_at FROM batch_tasks "
                "WHERE user=? ORDER BY updated_at DESC",
                [user],
            )
        by_video: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            by_video.setdefault(row["video_id"], []).append(
                {
                    "task": row["task"],
                    "status": row["status"],
                    "priority": row["priority"],
                    "result": json.loads(row["result"]) if row["result"] else None,
                    "error": row["error"],
                    "updated_at": row["updated_at"],
                }
            )
        return {
            "tasks": [{"video_id": video_id, "tasks": by_video[video_id]} for video_id in by_video]
        }

    async def prune(self) -> None:
        cutoff = time.time() - self.cfg.retention_s
        self.db.execute("DELETE FROM batch_tasks WHERE updated_at < ?", [cutoff])

    async def drain(self) -> None:
        while True:
            pending = [t for t in self._tasks if not t.done()]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)
