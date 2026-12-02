"""Pre-watch, the simple form: while the viewer watches, the server works through the video in the background.

Stages: the whole transcript into the context store; the scene descriptions an earlier Watched cut already made (none
are built here); a digest per `digest_chunk_s` of captions and scenes with the earlier digests as input. The planner
works chunk by chunk in time order from the playhead forward and sees only earlier chunks, so a digest never holds
what comes after its own chunk. Every digest row says it knows until its chunk's end; `context.visible` hides it
until the viewer has passed that point (`ai/CONTRACT.md`, "Watch along").
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any

from ..llm import LLMError, extract_json
from .budget import ROLE_PLANNER
from .context import (
    KIND_CAPTION,
    KIND_DIGEST,
    KIND_FACT,
    KIND_KEY_MOMENT,
    KIND_SCENE,
    SOURCE_CAPTIONS,
    SOURCE_CUT,
    SOURCE_PREWATCH,
    line_of,
)
from .deps import Deps
from .engine import BudgetExceeded, EngineBusy
from .prompts import COMPACT_SYSTEM, DIGEST_SYSTEM

log = logging.getLogger("utubot.watchalong")

STAGE_CAPTIONS, STAGE_SCENES, STAGE_DIGEST, STAGE_DONE = "captions", "scenes", "digest", "done"
STATE_RUNNING, STATE_WAITING, STATE_DONE, STATE_FAILED, STATE_STOPPED = (
    "running",
    "waiting",
    "done",
    "failed",
    "stopped",
)
MAX_FAILURES = 3
FACT_MAX = 6
MOMENT_MAX = 6
TEXT_MAX = 400
WHY_MAX = 120
NO_CAPTIONS_ERROR = "no captions yet: pre-watch stops and starts again when they arrive"
PURPOSE_DIGEST = "digest"
PURPOSE_COMPACT = "compact"


@dataclass(frozen=True)
class Chunk:
    start_s: float
    end_s: float


def chunks_of(total_s: float, size_s: float) -> list[Chunk]:
    out: list[Chunk] = []
    start = 0.0
    while start < total_s:
        out.append(Chunk(start, min(start + size_s, total_s)))
        start += size_s
    return out


def order_from(chunks: list[Chunk], position_s: float) -> list[Chunk]:
    """The chunk holding the playhead first, then forward to the end, then the part already passed in time order."""
    ahead = [c for c in chunks if c.end_s > position_s]
    behind = [c for c in chunks if c.end_s <= position_s]
    return ahead + behind


def parse_digest(text: str, chunk: Chunk) -> dict[str, Any] | None:
    try:
        doc = extract_json(text)
    except ValueError:
        return None
    if (
        not isinstance(doc, dict)
        or not isinstance(doc.get("summary"), str)
        or not doc["summary"].strip()
    ):
        return None
    facts = [
        f.strip()[:TEXT_MAX] for f in doc.get("facts") or [] if isinstance(f, str) and f.strip()
    ][:FACT_MAX]
    moments = []
    for item in (doc.get("key_moments") or [])[:MOMENT_MAX]:
        if not isinstance(item, dict) or isinstance(item.get("at_s"), bool):
            continue
        at = item.get("at_s")
        if not isinstance(at, int | float) or not chunk.start_s <= at <= chunk.end_s:
            continue
        kind = str(item.get("kind") or "moment")[:30]
        why = str(item.get("why") or "")[:WHY_MAX]
        moments.append((float(at), f"{kind}: {why}".strip(": ")))
    return {"summary": doc["summary"].strip()[: TEXT_MAX * 3], "facts": facts, "moments": moments}


class PreWatch:
    """One background job for each video a session watches in the pre-watch way."""

    def __init__(self, deps: Deps):
        self.d = deps

    # -- state of a job

    def row(self, subject_key: str, depth: str):
        return self.d.db.one(
            "SELECT * FROM prewatch_jobs WHERE subject_key=? AND depth=?", [subject_key, depth]
        )

    def view(self, subject_key: str, depth: str) -> dict[str, Any] | None:
        row = self.row(subject_key, depth)
        if row is None:
            return None
        return {
            "stage": row["stage"],
            "state": row["state"],
            "done_until_s": float(row["done_until_s"]),
            "total_s": float(row["total_s"]),
            "chunks_done": int(row["chunks_done"]),
            "chunks_total": int(row["chunks_total"]),
            "error": row["error"],
            "engine_s": round(float(row["engine_s"]), 1),
        }

    def _save(self, subject_key: str, depth: str, **fields: Any) -> None:
        self.d.db.execute(
            "INSERT OR IGNORE INTO prewatch_jobs(subject_key,depth,updated_at) VALUES(?,?,?)",
            [subject_key, depth, self.d.now()],
        )
        fields["updated_at"] = self.d.now()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.d.db.execute(
            f"UPDATE prewatch_jobs SET {cols} WHERE subject_key=? AND depth=?",
            [*fields.values(), subject_key, depth],
        )

    # -- stages

    def load_captions(self, session, segments) -> int:
        """Stage 1, no model: every transcript line, each knowing until its own end."""
        added = 0
        for start, end, text in segments:
            added += self.d.ctx.add(
                session.subject_key,
                KIND_CAPTION,
                start,
                max(end, start),
                text,
                source=SOURCE_CAPTIONS,
            )
        return added

    def load_scenes(self, session) -> int:
        """Stage 2: the newest scene analysis a Watched cut stored for this video (nothing is analysed here)."""
        row = self.d.db.one(
            "SELECT json, settings_key FROM scene_descriptions WHERE video_id=? ORDER BY created_at DESC LIMIT 1",
            [session.video_id],
        )
        if row is None:
            return 0
        try:
            doc = json.loads(row["json"])
        except ValueError:
            return 0
        added = 0
        for seg in doc.get("segments") or []:
            if not isinstance(seg, dict) or not (seg.get("analysis_provenance") or {}).get("seen"):
                continue
            summary = str(seg.get("visual_summary") or "").strip()
            start, end = seg.get("start"), seg.get("end")
            if (
                not summary
                or not isinstance(start, int | float)
                or not isinstance(end, int | float)
            ):
                continue
            on_screen = str((seg.get("labels") or {}).get("on_screen_text") or "").strip()
            text = summary + (f' Text on screen: "{on_screen}"' if on_screen else "")
            added += self.d.ctx.add(
                session.subject_key,
                KIND_SCENE,
                float(start),
                float(end),
                text[: self.d.cfg.watchalong.scene_line_max_chars],
                source=SOURCE_CUT,
                settings_key=str(row["settings_key"]),
            )
        return added

    def _chunk_input(self, session, chunk: Chunk, segments) -> str:
        wa = self.d.cfg.watchalong
        lines: list[str] = []
        earlier = self.d.ctx.visible(
            session.subject_key, chunk.start_s, kinds=[KIND_DIGEST], skipped=()
        )
        if earlier:
            lines.append("Notes on the earlier parts:")
            lines.extend(line_of(i) for i in earlier[-4:])
            lines.append("")
        lines.append(f"This stretch ({chunk.start_s:.0f} s to {chunk.end_s:.0f} s):")
        scenes = self.d.ctx.visible(
            session.subject_key, chunk.end_s, kinds=[KIND_SCENE], since_s=chunk.start_s
        )
        stretch = [(s, line) for s, e, line in segments if chunk.start_s <= s < chunk.end_s]
        timeline = sorted(
            [(s, f"[{s:.0f}] {t}") for s, t in stretch]
            + [(i.start_s, line_of(i)) for i in scenes if i.start_s < chunk.end_s]
        )
        lines.extend(text for _, text in timeline)
        return "\n".join(lines)[: wa.digest_input_chars]

    async def _digest(self, session, chunk: Chunk, segments) -> bool:
        """One chunk. True when it is stored; False when the engine said wait."""
        wa = self.d.cfg.watchalong
        resolved = self.d.roles.resolve("planner", session.roles, session.persona["roles"])
        text = self._chunk_input(session, chunk, segments)
        messages = [{"role": "system", "content": DIGEST_SYSTEM}, {"role": "user", "content": text}]
        got = None
        for _ in range(2):
            got = await self.d.engine.call(
                resolved,
                messages,
                user=session.user,
                room_session_id=session.id,
                purpose=PURPOSE_DIGEST,
                max_tokens=wa.digest_max_tokens,
                session_id=f"wa-digest-{session.subject_key}",
                json_mode=True,
            )
            parsed = parse_digest(got.text, chunk)
            if parsed:
                break
        else:
            return False
        sub = session.subject_key
        self.d.ctx.add(
            sub, KIND_DIGEST, chunk.start_s, chunk.end_s, parsed["summary"], source=SOURCE_PREWATCH
        )
        for i, fact in enumerate(parsed["facts"]):
            self.d.ctx.add(
                sub, KIND_FACT, chunk.start_s, chunk.end_s, fact, source=SOURCE_PREWATCH, slot=i
            )
        for i, (at, why) in enumerate(parsed["moments"]):
            self.d.ctx.add(
                sub,
                KIND_KEY_MOMENT,
                at,
                at,
                why,
                knows_until_s=chunk.end_s,
                source=SOURCE_PREWATCH,
                slot=i,
            )
        return True

    async def compact(self, session, lines: list[str]) -> str | None:
        """A short summary of lines the live prefix drops at an epoch (the planner role, background)."""
        wa = self.d.cfg.watchalong
        resolved = self.d.roles.resolve("planner", session.roles, session.persona["roles"])
        messages = [
            {"role": "system", "content": COMPACT_SYSTEM},
            {"role": "user", "content": "\n".join(lines)[: wa.digest_input_chars]},
        ]
        try:
            got = await self.d.engine.call(
                resolved,
                messages,
                user=session.user,
                room_session_id=session.id,
                purpose=PURPOSE_COMPACT,
                max_tokens=wa.digest_max_tokens,
                json_mode=True,
            )
            doc = extract_json(got.text)
        except (EngineBusy, BudgetExceeded, LLMError, ValueError):
            return None
        summary = doc.get("summary") if isinstance(doc, dict) else None
        return (
            summary.strip()[: TEXT_MAX * 3]
            if isinstance(summary, str) and summary.strip()
            else None
        )

    # -- the job

    def _allowed_until(self, session, total_s: float) -> float:
        wa = self.d.cfg.watchalong
        if session.seen_until_s < wa.prewatch_commit_s:
            return min(total_s, session.seen_until_s + wa.prewatch_lead_s)
        return total_s

    async def run(self, session) -> None:
        """Runs until the video is done, the session leaves it or the strategy changes. Resumable: a chunk whose
        digest is stored is skipped, so a restart only repeats the chunk that was in flight."""
        wa = self.d.cfg.watchalong
        sub = session.subject_key
        depth = session.depth_setting or "glance"
        failures = 0
        waiting_since: float | None = None
        self._save(sub, depth, state=STATE_RUNNING, stage=STAGE_CAPTIONS, error=None)
        while session.alive and session.subject_key == sub and session.strategy_used == "prewatch":
            segments = session.segments()
            if not segments:
                if waiting_since is None:
                    waiting_since = self.d.now()
                if self.d.now() - waiting_since >= wa.prewatch_caption_wait_s:
                    self._save(
                        sub,
                        depth,
                        state=STATE_FAILED,
                        stage=STAGE_CAPTIONS,
                        error=NO_CAPTIONS_ERROR,
                    )
                    return
                self._save(
                    sub,
                    depth,
                    state=STATE_WAITING,
                    stage=STAGE_CAPTIONS,
                    error="waiting for captions",
                )
                await asyncio.sleep(wa.caption_retry_s)
                continue
            waiting_since = None
            total = max(segments[-1][1], session.duration_s or 0.0)
            self.load_captions(session, segments)
            self._save(sub, depth, stage=STAGE_SCENES)
            self.load_scenes(session)
            todo_all = chunks_of(total, wa.digest_chunk_s)
            done = [
                c for c in todo_all if self.d.ctx.has(sub, KIND_DIGEST, c.start_s, SOURCE_PREWATCH)
            ]
            self._save(
                sub,
                depth,
                stage=STAGE_DIGEST,
                total_s=total,
                chunks_total=len(todo_all),
                chunks_done=len(done),
            )
            if len(done) == len(todo_all):
                self._save(sub, depth, state=STATE_DONE, stage=STAGE_DONE, done_until_s=total)
                return
            limit = self._allowed_until(session, total)
            pending = [
                c
                for c in order_from(todo_all, session.seen_until_s)
                if c not in done and c.start_s < limit
            ]
            if (
                not pending
                or self.d.engine.busy(session.user)
                or not self.d.budget.allows(session.user, ROLE_PLANNER)
            ):
                self._save(sub, depth, state=STATE_WAITING)
                await asyncio.sleep(wa.tick_s)
                continue
            began = self.d.now()
            self._save(sub, depth, state=STATE_RUNNING)
            try:
                stored = await self._digest(session, pending[0], segments)
            except (EngineBusy, BudgetExceeded):
                self._save(sub, depth, state=STATE_WAITING)
                await asyncio.sleep(wa.tick_s)
                continue
            except LLMError:
                stored = False
            spent = self.d.now() - began
            row = self.row(sub, depth)
            self._save(sub, depth, engine_s=float(row["engine_s"]) + spent if row else spent)
            if not stored:
                failures += 1
                if failures >= MAX_FAILURES:
                    self._save(
                        sub,
                        depth,
                        state=STATE_FAILED,
                        error="the planner model gave no usable notes",
                    )
                    return
                continue
            failures = 0
            finished = sum(
                1 for c in todo_all if self.d.ctx.has(sub, KIND_DIGEST, c.start_s, SOURCE_PREWATCH)
            )
            self._save(
                sub,
                depth,
                chunks_done=finished,
                done_until_s=max(
                    (
                        c.end_s
                        for c in todo_all
                        if self.d.ctx.has(sub, KIND_DIGEST, c.start_s, SOURCE_PREWATCH)
                    ),
                    default=0.0,
                ),
            )
            self.d.changed()
        self._save(sub, depth, state=STATE_STOPPED)
