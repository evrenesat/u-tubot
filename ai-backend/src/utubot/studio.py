"""The cut studio's store: what a cut build leaves behind so it can be read afterwards.

Three things are kept per build, all under the retention of `[cuts.studio]`: the frames the picture
model saw (small JPEG thumbnails cropped from the grid it was sent, with their timestamps), every model
call (alias, model, effort, the prompt as sent with the long transcript lines elided, the reasoning when
the provider returns it, the raw answer and the parsed JSON, tokens, time), and a full text index
(SQLite FTS5) over video titles, cut prompts, frame descriptions and model answers.

Nothing here reaches a provider: `Recorder.call` is fed by `LLMClient.complete` through a context
variable, so a build records without its code knowing. Never store a key or a URL: the messages are the
text the model was sent, and image data is replaced by a note.
"""

from __future__ import annotations

import io
import json
import logging
import re
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from .config import Config, StudioConfig
from .db import Database

log = logging.getLogger("utubot.studio")

STUDIO_DIRNAME = "studio"
GRID_COLS = 2
SNIPPET_OPEN, SNIPPET_CLOSE = "", ""
SNIPPET_TOKENS = 14
MAX_QUERY_TERMS = 8
OVERFETCH = 3
ELIDED = "\n[... {n} characters of transcript lines left out ...]\n"
IMAGE_NOTE = "[picture, {kb} KB, not stored]"
FRAME_FILE = "{t_ms}.jpg"
LISTED_STATES = ("building", "needs_transcript", "ready", "failed")
BUILDING = ("building", "needs_transcript")

RECORDER: ContextVar[Recorder | None] = ContextVar("studio_recorder", default=None)
STEP: ContextVar[str | None] = ContextVar("studio_step", default=None)


@contextmanager
def step(label: str) -> Iterator[None]:
    """Name the model calls made inside the block (the studio shows it above each call)."""
    token = STEP.set(label)
    try:
        yield
    finally:
        STEP.reset(token)


def compact_messages(messages: list[dict[str, Any]], cfg: StudioConfig) -> list[dict[str, Any]]:
    """The prompt as sent, small: pictures become a note, the system message stays whole and a long user
    message keeps its start (video facts, the task) and its end (the answer rules)."""
    out: list[dict[str, Any]] = []
    for message in messages:
        role = str(message.get("role") or "")
        content = message.get("content")
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text":
                    parts.append(str(item.get("text") or ""))
                elif item.get("type") == "image_url":
                    url = str((item.get("image_url") or {}).get("url") or "")
                    parts.append(IMAGE_NOTE.format(kb=max(1, len(url) * 3 // 4 // 1024)))
            text = "\n".join(parts)
        else:
            text = str(content or "")
        keep = cfg.message_head_chars + cfg.message_tail_chars
        if role != "system" and len(text) > keep:
            cut = len(text) - keep
            tail = text[len(text) - cfg.message_tail_chars :] if cfg.message_tail_chars else ""
            text = text[: cfg.message_head_chars] + ELIDED.format(n=cut) + tail
        out.append({"role": role, "content": text})
    return out


def task_line(messages: list[dict[str, Any]]) -> str:
    """The `Task:` line of the editor prompt: the cut's instruction, searchable."""
    for message in messages:
        text = str(message.get("content") or "")
        for line in text.splitlines():
            if line.startswith("Task:"):
                return line[5:].strip()
    return ""


def _clip(text: str | None, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + "…"


class Recorder:
    """Writes the calls of one request, in order. Bound to the build's context for its length."""

    def __init__(self, studio: Studio, request_id: str):
        self.studio, self.request_id = studio, request_id
        self.seq = 0

    def call(
        self,
        *,
        alias: str,
        model: str,
        effort: str | None,
        messages: list[dict[str, Any]],
        reasoning: str,
        answer: str,
        prompt_tokens: int,
        completion_tokens: int,
        elapsed_ms: int,
        error: str | None = None,
    ) -> None:
        try:
            self.seq += 1
            self.studio.add_call(
                self.request_id,
                self.seq,
                STEP.get(),
                alias,
                model,
                effort,
                messages,
                reasoning,
                answer,
                prompt_tokens,
                completion_tokens,
                elapsed_ms,
                error,
            )
        except Exception:  # a record that cannot be written never fails a build
            log.warning("studio: a model call could not be recorded", exc_info=True)


class Studio:
    def __init__(self, cfg: Config, db: Database, meta: Callable[[str], dict[str, Any] | None]):
        self.cfg, self.db, self._meta = cfg, db, meta
        self.conf: StudioConfig = cfg.cuts.studio
        self.dir = cfg.data_dir / STUDIO_DIRNAME
        self.fts = self._ensure_fts()
        self._last_prune = 0.0

    def _ensure_fts(self) -> bool:
        try:
            self.db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS studio_fts USING fts5("
                "kind UNINDEXED, video_id UNINDEXED, ref UNINDEXED, title, body,"
                " tokenize='unicode61 remove_diacritics 2')"
            )
            return True
        except Exception:
            log.warning("studio: SQLite has no FTS5, search is off", exc_info=True)
            return False

    # ---- recording ------------------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self.conf.enabled

    def begin(self, request_id: str, user: str, video_id: str) -> Recorder | None:
        if not self.conf.enabled:
            return None
        self.db.execute(
            "INSERT OR IGNORE INTO studio_runs(request_id,user,video_id,created_at) VALUES(?,?,?,?)",
            [request_id, user, video_id, time.time()],
        )
        return Recorder(self, request_id)

    def note_descriptions(self, request_id: str, desc_key: str, sha: str) -> None:
        if self.conf.enabled:
            self.db.execute(
                "UPDATE studio_runs SET desc_key=?, sha=? WHERE request_id=?",
                [desc_key, sha, request_id],
            )

    def finish(self, request_id: str, cut_key: str | None, video_id: str) -> None:
        if not self.conf.enabled:
            return
        if cut_key:
            self.db.execute(
                "UPDATE studio_runs SET cut_key=? WHERE request_id=?", [cut_key, request_id]
            )
        try:
            self.index_video(video_id)
            self.prune_due()
        except Exception:
            log.warning("studio: indexing after a build failed", exc_info=True)

    def add_call(
        self,
        request_id: str,
        seq: int,
        label: str | None,
        alias: str,
        model: str,
        effort: str | None,
        messages: list[dict[str, Any]],
        reasoning: str,
        answer: str,
        prompt_tokens: int,
        completion_tokens: int,
        elapsed_ms: int,
        error: str | None,
    ) -> None:
        conf = self.conf
        compact = compact_messages(messages, conf)
        blob = zlib.compress(json.dumps(compact, ensure_ascii=False).encode())
        parsed = None
        if answer:
            from .llm import extract_json

            try:
                parsed = json.dumps(extract_json(answer), ensure_ascii=False)
            except ValueError:
                parsed = None
        answer = _clip(answer, conf.max_answer_chars)
        reasoning = _clip(reasoning, conf.max_reasoning_chars)
        call_id = self.db.execute_id(
            "INSERT INTO studio_calls(request_id,seq,step,alias,model,effort,messages,reasoning,"
            "answer,parsed,prompt_tokens,completion_tokens,elapsed_ms,error,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                request_id,
                seq,
                label,
                alias,
                model,
                effort,
                blob,
                reasoning,
                answer,
                _clip(parsed, conf.max_answer_chars) if parsed else None,
                prompt_tokens,
                completion_tokens,
                elapsed_ms,
                error,
                time.time(),
            ],
        )
        run = self.db.one("SELECT video_id FROM studio_runs WHERE request_id=?", [request_id])
        if run is not None and self.fts and (answer or reasoning):
            body = "\n".join(x for x in (task_line(compact), answer, reasoning) if x)
            self._fts_add("call", run["video_id"], str(call_id), label or "model call", body)

    def save_grid(self, video_id: str, sha: str, row: Any, grid_bytes: bytes) -> None:
        """Crop the frames of a 2x2 grid into thumbnails. `row` is the manifest row (timestamps)."""
        if not self.conf.enabled:
            return
        try:
            from PIL import Image

            grid = Image.open(io.BytesIO(grid_bytes))
            grid.load()
            width, height = grid.size
            tile_w, tile_h = width // GRID_COLS, height // GRID_COLS
            folder = self.dir / "frames" / video_id / sha[:16]
            folder.mkdir(parents=True, exist_ok=True)
            for idx, seconds in enumerate(row.selected_timestamps[: GRID_COLS * GRID_COLS]):
                col, line = idx % GRID_COLS, idx // GRID_COLS
                tile = grid.crop(
                    (col * tile_w, line * tile_h, (col + 1) * tile_w, (line + 1) * tile_h)
                )
                tile.thumbnail((self.conf.thumb_px, self.conf.thumb_px))
                t_ms = int(round(seconds * 1000))
                path = folder / FRAME_FILE.format(t_ms=t_ms)
                tile.convert("RGB").save(
                    path, "JPEG", quality=self.conf.thumb_quality, optimize=True
                )
                self.db.execute(
                    "INSERT OR REPLACE INTO studio_frames(video_id,sha,grid_filename,idx,t_ms,path,"
                    "size,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    [
                        video_id,
                        sha,
                        row.grid_filename,
                        idx,
                        t_ms,
                        str(path.relative_to(self.dir)),
                        path.stat().st_size,
                        time.time(),
                    ],
                )
        except Exception:
            log.warning("studio: frames of a grid could not be stored", exc_info=True)

    def frame_path(self, user: str, video_id: str, sha: str, t_ms: int) -> Path | None:
        if not self.user_has_video(user, video_id):
            return None
        row = self.db.one(
            "SELECT path FROM studio_frames WHERE video_id=? AND sha=? AND t_ms=? LIMIT 1",
            [video_id, sha, t_ms],
        )
        if row is None:
            return None
        path = (self.dir / row["path"]).resolve()
        return path if path.is_file() and self.dir.resolve() in path.parents else None

    # ---- retention ------------------------------------------------------------------------

    def prune_due(self) -> None:
        now = time.time()
        if now - self._last_prune >= self.conf.prune_interval_s:
            self._last_prune = now
            self.prune()

    def prune(self, now: float | None = None) -> dict[str, int]:
        """Delete calls, frames (files too) and run rows older than the retention."""
        now = now if now is not None else time.time()
        cutoff = now - self.conf.retention_days * 86400
        removed = {"calls": 0, "frames": 0, "runs": 0}
        old = self.db.all("SELECT id FROM studio_calls WHERE created_at<?", [cutoff])
        if old and self.fts:
            for row in old:
                self.db.execute(
                    "DELETE FROM studio_fts WHERE kind='call' AND ref=?", [str(row["id"])]
                )
        removed["calls"] = self.db.execute_rc(
            "DELETE FROM studio_calls WHERE created_at<?", [cutoff]
        )
        for row in self.db.all("SELECT path FROM studio_frames WHERE created_at<?", [cutoff]):
            (self.dir / row["path"]).unlink(missing_ok=True)
        removed["frames"] = self.db.execute_rc(
            "DELETE FROM studio_frames WHERE created_at<?", [cutoff]
        )
        removed["runs"] = self.db.execute_rc(
            "DELETE FROM studio_runs WHERE created_at<? AND request_id NOT IN"
            " (SELECT request_id FROM studio_calls)",
            [cutoff],
        )
        frames = self.dir / "frames"
        if frames.is_dir():
            for folder in sorted(frames.glob("*/*"), reverse=True):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            for folder in frames.glob("*"):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
        return removed

    def disk_bytes(self, request_id: str | None = None) -> dict[str, int]:
        calls = self.db.one(
            "SELECT COALESCE(SUM(LENGTH(messages)+LENGTH(COALESCE(reasoning,''))"
            "+LENGTH(COALESCE(answer,''))+LENGTH(COALESCE(parsed,''))),0) AS n, COUNT(*) AS c"
            " FROM studio_calls" + (" WHERE request_id=?" if request_id else ""),
            [request_id] if request_id else [],
        )
        frames = self.db.one("SELECT COALESCE(SUM(size),0) AS n, COUNT(*) AS c FROM studio_frames")
        return {
            "calls_bytes": int(calls["n"]),
            "calls": int(calls["c"]),
            "frames_bytes": int(frames["n"]),
            "frames": int(frames["c"]),
        }

    # ---- search index ---------------------------------------------------------------------

    def _fts_add(self, kind: str, video_id: str, ref: str, title: str, body: str) -> None:
        if self.fts and body.strip():
            self.db.execute(
                "INSERT INTO studio_fts(kind,video_id,ref,title,body) VALUES(?,?,?,?,?)",
                [kind, video_id, ref, title, body],
            )

    def index_video(self, video_id: str) -> None:
        """(Re)index the title, the cuts and the frame descriptions of one video."""
        if not self.fts:
            return
        self.db.execute(
            "DELETE FROM studio_fts WHERE video_id=? AND kind IN ('video','cut','frame')",
            [video_id],
        )
        meta = self._meta(video_id) or {}
        title = str(meta.get("title") or "")
        self._fts_add(
            "video", video_id, video_id, title, " ".join([title, str(meta.get("channel") or "")])
        )
        for row in self.db.all(
            "SELECT cache_key,prompt,preset_id,json FROM cuts WHERE video_id=?", [video_id]
        ):
            try:
                doc = json.loads(row["json"])
            except ValueError:
                doc = {}
            label = str(doc.get("label") or row["preset_id"] or "cut")
            body = " ".join(
                str(x) for x in (label, row["prompt"], row["preset_id"], doc.get("summary")) if x
            )
            self._fts_add("cut", video_id, row["cache_key"], label, body)
        for row in self.db.all(
            "SELECT cache_key,json FROM scene_descriptions WHERE video_id=?", [video_id]
        ):
            for seg in tdt_segments(row["json"]):
                self._fts_add(
                    "frame",
                    video_id,
                    f"{row['cache_key']}:{seg['grid_filename']}",
                    clock(seg["start_ms"]),
                    " ".join(
                        x for x in (seg["description"], seg["on_screen_text"], seg["kind"]) if x
                    ),
                )
        self.db.execute(
            "INSERT OR REPLACE INTO studio_indexed(video_id,at) VALUES(?,?)",
            [video_id, time.time()],
        )

    def index_missing(self, user: str) -> None:
        for row in self.db.all(
            "SELECT DISTINCT video_id FROM cut_requests WHERE user=? AND state IN (?,?,?,?)"
            " AND video_id NOT IN (SELECT video_id FROM studio_indexed)",
            [user, *LISTED_STATES],
        ):
            self.index_video(row["video_id"])

    def search(self, user: str, query: str) -> list[dict[str, Any]]:
        if not self.fts:
            return []
        terms = re.findall(r"\w+", query)[:MAX_QUERY_TERMS]
        if not terms:
            return []
        self.index_missing(user)
        match = " ".join('"' + t.replace('"', "") + '"*' for t in terms)
        limit = self.conf.search_limit
        rows = self.db.all(
            "SELECT kind,video_id,ref,title,snippet(studio_fts,4,?,?,'…',?) AS snip FROM studio_fts"
            " WHERE studio_fts MATCH ? AND video_id IN"
            " (SELECT video_id FROM cut_requests WHERE user=?) ORDER BY rank LIMIT ?",
            [SNIPPET_OPEN, SNIPPET_CLOSE, SNIPPET_TOKENS, match, user, limit * OVERFETCH],
        )
        hits: list[dict[str, Any]] = []
        for row in rows:
            hit = self._hit(user, row)
            if hit is not None:
                hits.append(hit)
            if len(hits) >= limit:
                break
        return hits

    def _hit(self, user: str, row: Any) -> dict[str, Any] | None:
        meta = self._meta(row["video_id"]) or {}
        hit: dict[str, Any] = {
            "kind": row["kind"],
            "video_id": row["video_id"],
            "video_title": meta.get("title") or "",
            "title": row["title"],
            "snippet": row["snip"],
        }
        if row["kind"] == "call":
            call = self.db.one(
                "SELECT c.id,c.request_id,c.seq,r.user FROM studio_calls c JOIN studio_runs r"
                " ON r.request_id=c.request_id WHERE c.id=?",
                [int(row["ref"])],
            )
            if call is None or call["user"] != user:
                return None
            hit.update(request_id=call["request_id"], call_id=call["id"], seq=call["seq"])
        elif row["kind"] == "cut":
            req = self.db.one(
                "SELECT id FROM cut_requests WHERE user=? AND cut_key=? ORDER BY updated_at DESC LIMIT 1",
                [user, row["ref"]],
            )
            hit["request_id"] = req["id"] if req else None
        elif row["kind"] == "frame":
            desc_key = row["ref"].split(":", 1)[0]
            run = self.db.one(
                "SELECT request_id FROM studio_runs WHERE user=? AND desc_key=?"
                " ORDER BY created_at DESC LIMIT 1",
                [user, desc_key],
            )
            hit["request_id"] = run["request_id"] if run else None
            hit["at"] = row["title"]
        return hit

    # ---- reading --------------------------------------------------------------------------

    def user_has_video(self, user: str, video_id: str) -> bool:
        return (
            self.db.one(
                "SELECT 1 FROM cut_requests WHERE user=? AND video_id=? LIMIT 1", [user, video_id]
            )
            is not None
        )

    def video_header(self, video_id: str) -> dict[str, Any]:
        meta = self._meta(video_id) or {}
        return {
            "video_id": video_id,
            "title": meta.get("title") or "",
            "channel": meta.get("channel") or "",
            "duration_s": meta.get("duration_s"),
            "thumbnail": meta.get("thumbnail") or meta.get("thumbnail_url"),
            "source_kind": meta.get("source_kind") or "youtube",
        }

    def videos(self, user: str, limit: int = 60) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT video_id, COUNT(*) AS n, MAX(updated_at) AS last,"
            " SUM(state IN ('building','needs_transcript')) AS building,"
            " SUM(state='ready') AS ready, SUM(state='failed') AS failed"
            " FROM cut_requests WHERE user=? AND state IN (?,?,?,?)"
            " GROUP BY video_id ORDER BY last DESC LIMIT ?",
            [user, *LISTED_STATES, limit],
        )
        return [
            {
                **self.video_header(r["video_id"]),
                "cuts": r["n"],
                "ready": r["ready"] or 0,
                "building": r["building"] or 0,
                "failed": r["failed"] or 0,
                "updated_at": r["last"],
            }
            for r in rows
        ]

    def run_for(self, request_id: str, cut_key: str | None) -> Any:
        """The run whose calls and frames belong to a request: its own, else the one that built the
        cut it was handed (a shared build)."""
        own = self.db.one("SELECT * FROM studio_runs WHERE request_id=?", [request_id])
        has = own is not None and (
            self.db.one("SELECT 1 FROM studio_calls WHERE request_id=? LIMIT 1", [request_id])
            is not None
            or own["desc_key"]
        )
        if has or not cut_key:
            return own
        shared = self.db.one(
            "SELECT * FROM studio_runs WHERE cut_key=? AND request_id!=? ORDER BY created_at DESC LIMIT 1",
            [cut_key, request_id],
        )
        return shared or own

    def calls(self, request_id: str) -> list[dict[str, Any]]:
        out = []
        for r in self.db.all(
            "SELECT id,seq,step,alias,model,effort,reasoning,answer,prompt_tokens,completion_tokens,"
            "elapsed_ms,error,created_at,LENGTH(messages) AS msg_bytes FROM studio_calls"
            " WHERE request_id=? ORDER BY seq",
            [request_id],
        ):
            out.append(
                {
                    "id": r["id"],
                    "seq": r["seq"],
                    "step": r["step"],
                    "alias": r["alias"],
                    "model": r["model"],
                    "effort": r["effort"],
                    "has_reasoning": bool(r["reasoning"]),
                    "answer_chars": len(r["answer"] or ""),
                    "prompt_tokens": r["prompt_tokens"],
                    "completion_tokens": r["completion_tokens"],
                    "elapsed_ms": r["elapsed_ms"],
                    "error": r["error"],
                    "created_at": r["created_at"],
                }
            )
        return out

    def call(self, user: str, call_id: int) -> dict[str, Any] | None:
        r = self.db.one(
            "SELECT c.*, u.user AS owner FROM studio_calls c JOIN studio_runs u"
            " ON u.request_id=c.request_id WHERE c.id=?",
            [call_id],
        )
        if r is None or r["owner"] != user:
            return None
        try:
            messages = json.loads(zlib.decompress(r["messages"]).decode())
        except (zlib.error, ValueError, TypeError):
            messages = []
        return {
            "id": r["id"],
            "request_id": r["request_id"],
            "seq": r["seq"],
            "step": r["step"],
            "alias": r["alias"],
            "model": r["model"],
            "effort": r["effort"],
            "messages": messages,
            "reasoning": r["reasoning"] or "",
            "answer": r["answer"] or "",
            "parsed": json.loads(r["parsed"]) if r["parsed"] else None,
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
            "elapsed_ms": r["elapsed_ms"],
            "error": r["error"],
            "created_at": r["created_at"],
        }

    def frames(self, video_id: str, desc_key: str | None, sha: str | None) -> list[dict[str, Any]]:
        """The scenes the picture model described: their frames (thumbnails when kept) and text."""
        if not desc_key:
            return []
        row = self.db.one(
            "SELECT json, video_sha256 FROM scene_descriptions WHERE cache_key=?", [desc_key]
        )
        if row is None:
            return []
        sha = sha or row["video_sha256"]
        thumbs: dict[tuple[str, int], int] = {}
        for f in self.db.all(
            "SELECT grid_filename,idx,t_ms FROM studio_frames WHERE video_id=? AND sha=?",
            [video_id, sha],
        ):
            thumbs[(f["grid_filename"], f["idx"])] = f["t_ms"]
        scenes = []
        for seg in tdt_segments(row["json"]):
            frames = []
            for idx, t_ms in enumerate(seg["timestamps_ms"]):
                kept = (seg["grid_filename"], idx) in thumbs
                frames.append({"t_ms": t_ms, "thumb": kept})
            scenes.append(
                {
                    "start_ms": seg["start_ms"],
                    "end_ms": seg["end_ms"],
                    "kind": seg["kind"],
                    "description": seg["description"],
                    "on_screen_text": seg["on_screen_text"],
                    "same_as_previous": seg["same_as_previous"],
                    "frames": frames,
                }
            )
        return scenes


def clock(ms: int) -> str:
    total = int(ms // 1000)
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def tdt_segments(raw: str | None) -> list[dict[str, Any]]:
    """The scene descriptions of a stored TDT as flat dicts (times in ms)."""
    try:
        data = json.loads(raw or "")
    except ValueError:
        return []
    out = []
    for seg in (data.get("segments") if isinstance(data, dict) else None) or []:
        if not isinstance(seg, dict) or not (seg.get("analysis_provenance") or {}).get("seen"):
            continue
        labels = seg.get("labels") or {}
        out.append(
            {
                "grid_filename": str(seg.get("grid_filename") or ""),
                "start_ms": int(float(seg.get("start") or 0) * 1000),
                "end_ms": int(float(seg.get("end") or 0) * 1000),
                "timestamps_ms": [int(round(float(t) * 1000)) for t in seg.get("timestamps") or []],
                "description": str(seg.get("visual_summary") or ""),
                "kind": str(labels.get("kind") or ""),
                "on_screen_text": str(labels.get("on_screen_text") or ""),
                "same_as_previous": bool(labels.get("same_as_previous")),
            }
        )
    return out
