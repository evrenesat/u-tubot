"""What a user recently processed: captions jobs and cut requests combined per video.

This is a read-only view over rows that already exist (`jobs` with kind `captions`,
`cut_requests`, and `summaries` for the summary flag). Nothing is stored here. One item is
returned per video id, newest activity first, with title and thumbnail when the cached metadata
has them and the caption/cut entries for that video.
"""

from __future__ import annotations

import re
from typing import Any

from .captions.jobs import JOB_STATES, KIND_CAPTIONS
from .cuts import PRESET_LABELS
from .db import Database
from .films import SOURCE_KIND_FILM, parse_source_key
from .prompts import PromptStore
from .transcripts import TranscriptService

THUMBNAIL_URL = "https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
EPISODE_SUFFIX_RE = re.compile(r"\s+S\d+\s*E\d+\s*$")


def film_facts(meta: dict[str, Any]) -> dict[str, Any] | None:
    """What a TV needs to open a film release again, from the facts it stated with the cut request.

    Nothing new is stored: these are the `video_meta` facts the cut request already carried.
    None for a YouTube video or facts that do not name a release.
    """
    if meta.get("source_kind") != SOURCE_KIND_FILM:
        return None
    source_key = str(meta.get("source_key") or "")
    try:
        imdb_id, season, episode = parse_source_key(source_key)
    except ValueError:
        return None
    release_key = str(meta.get("release_key") or "")
    file_name = str(meta.get("file_name") or "")
    size = meta.get("stream_size")
    if not file_name:
        head, _, tail = release_key.rpartition("|")
        file_name = head or release_key
        if head and not size and tail.isdigit():
            size = int(tail)
    if not file_name:
        return None
    is_series = season is not None
    return {
        "source_key": source_key,
        "release_key": release_key,
        "title_id": imdb_id,
        "type": "series" if is_series else "movie",
        "progress_id": f"{imdb_id}:{season}:{episode}" if is_series else imdb_id,
        "name": EPISODE_SUFFIX_RE.sub("", str(meta.get("title") or "")).strip(),
        "season": season or 0,
        "episode": episode or 0,
        "file_name": file_name,
        "stream_size": int(size or 0),
        "poster": meta.get("thumbnail"),
        "release_duration_ms": meta.get("release_duration_ms"),
    }


class ProcessedService:
    """The recently processed videos of one user, from captions jobs, cuts and summaries."""

    def __init__(self, db: Database, transcripts: TranscriptService, prompts: PromptStore):
        self.db, self.transcripts, self.prompts = db, transcripts, prompts

    def recent(self, user: str, limit: int) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT video_id, MAX(updated_at) AS changed_at FROM ("
            "SELECT video_id, updated_at FROM jobs WHERE user=? AND kind=?"
            " UNION ALL "
            "SELECT video_id, updated_at FROM cut_requests WHERE user=? AND state!='dismissed'"
            ") GROUP BY video_id ORDER BY changed_at DESC, video_id ASC LIMIT ?",
            [user, KIND_CAPTIONS, user, limit],
        )
        video_ids = [row["video_id"] for row in rows]
        if not video_ids:
            return []
        marks = ",".join("?" * len(video_ids))
        caption_rows = self.db.all(
            "SELECT id,video_id,lang,translate_to,status,progress,error,created_at,updated_at,"
            f"title FROM jobs WHERE user=? AND kind=? AND video_id IN ({marks})"
            " ORDER BY updated_at DESC, created_at DESC",
            [user, KIND_CAPTIONS, *video_ids],
        )
        cut_rows = self.db.all(
            "SELECT id,video_id,preset_id,prompt,state,error,created_at,updated_at,mode FROM"
            f" cut_requests WHERE user=? AND state!='dismissed' AND video_id IN ({marks})"
            " ORDER BY updated_at DESC, created_at DESC",
            [user, *video_ids],
        )
        summaries = {
            row["video_id"]
            for row in self.db.all(
                f"SELECT DISTINCT video_id FROM summaries WHERE video_id IN ({marks})",
                video_ids,
            )
        }
        labels = {p.id: p.label for p in self.prompts.cut_prompts(user)}
        captions_by_video: dict[str, list[dict[str, Any]]] = {}
        for row in caption_rows:
            captions_by_video.setdefault(row["video_id"], []).append(
                {
                    "job_id": row["id"],
                    "lang": row["lang"],
                    "translate_to": row["translate_to"],
                    "state": JOB_STATES.get(row["status"], row["status"]),
                    "progress": row["progress"],
                    "error": row["error"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
            )
        cuts_by_video: dict[str, list[dict[str, Any]]] = {}
        for row in cut_rows:
            preset_id = row["preset_id"]
            cuts_by_video.setdefault(row["video_id"], []).append(
                {
                    "request_id": row["id"],
                    "state": row["state"],
                    "mode": row["mode"] or "quick",
                    "preset_id": preset_id,
                    "preset_label": (
                        labels.get(preset_id) or PRESET_LABELS.get(preset_id) or preset_id
                        if preset_id
                        else None
                    ),
                    "prompt": row["prompt"],
                    "error": row["error"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
            )
        out = []
        for row in rows:
            video_id = row["video_id"]
            meta = self.transcripts.cached_meta(video_id) or {}
            captions = captions_by_video.get(video_id, [])
            title = meta.get("title") or next(
                (r["title"] for r in caption_rows if r["video_id"] == video_id and r["title"]),
                None,
            )
            thumb = meta.get("thumbnail") or meta.get("thumbnail_url")
            facts = film_facts(meta)
            out.append(
                {
                    "video_id": video_id,
                    "title": title,
                    "thumbnail": thumb or THUMBNAIL_URL.format(video_id=video_id),
                    "duration_s": meta.get("duration_s"),
                    "updated_at": row["changed_at"],
                    "summary": video_id in summaries,
                    "captions": captions,
                    "cuts": cuts_by_video.get(video_id, []),
                    **({"film": facts} if facts else {}),
                }
            )
        return out
