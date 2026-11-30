"""Routes of the cut studio (`/v1/studio/*`): every cut of one video side by side, the frames the
picture model saw, and every model call of a build. All read-only and per user: a viewer sees only
the videos they asked cuts for."""

from __future__ import annotations

import re
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from .cuts import BUILDING_STATES, CutRefused, cuts_model
from .studio import LISTED_STATES
from .webroutes import Deps

VIDEOS_LIMIT = 60
FRAME_CACHE = "private, max-age=86400"
SHA_CHARS = 64
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def check_video_id(video_id: str) -> None:
    """Video and film backend ids are short ASCII words; anything else never reaches a query."""
    if not ID_RE.match(video_id):
        raise HTTPException(400, "invalid video id")


def install_studio_routes(app: FastAPI, d: Deps) -> None:
    svc = d.svc
    cfg = svc.cfg
    cuts = svc.cuts
    studio = cuts.studio
    current_user = d.current_user

    def own_request(user: Any, request_id: str) -> dict[str, Any]:
        row = cuts._row(request_id)
        if row is None or row["user"] != user.name or row["state"] not in LISTED_STATES:
            raise HTTPException(404, "unknown cut request")
        return row

    def entry(row: dict[str, Any]) -> dict[str, Any]:
        """One cut of the list: what it is, how it ended, the kept parts for the shared timeline."""
        card = cuts.card(row)
        cut = card.get("cut") or {}
        run = studio.run_for(row["id"], row["cut_key"])
        calls = studio.calls(run["request_id"]) if run is not None else []
        out: dict[str, Any] = {
            "request_id": row["id"],
            "state": row["state"],
            "mode": card["mode"],
            "preset_id": row["preset_id"],
            "prompt": row["prompt"],
            "label": cut.get("label") or row["prompt"] or row["preset_id"] or "Cut",
            "model": cut.get("model"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "error": row["error"],
            "calls": len(calls),
            "tokens": sum((c["prompt_tokens"] or 0) + (c["completion_tokens"] or 0) for c in calls),
            "elapsed_ms": sum(c["elapsed_ms"] or 0 for c in calls),
        }
        for key in ("stage", "progress", "stage_progress", "eta_s", "ahead"):
            if card.get(key) is not None:
                out[key] = card[key]
        if cut:
            out["cut_key"] = row["cut_key"]
            out["parts"] = [[p["start_ms"], p["end_ms"]] for p in cut.get("parts") or []]
            out["duration_ms"] = cut.get("duration_ms")
            out["kept_s"] = cut.get("kept_s")
            out["summary"] = cut.get("summary")
        return out

    @app.get("/v1/studio/videos")
    async def studio_videos(user=Depends(current_user)):
        return {"videos": studio.videos(user.name, VIDEOS_LIMIT), "enabled": studio.enabled}

    @app.get("/v1/studio/search")
    async def studio_search(q: str = Query("", max_length=200), user=Depends(current_user)):
        return {"hits": studio.search(user.name, q), "available": studio.fts}

    @app.get("/v1/studio/videos/{video_id}")
    async def studio_video(video_id: str, user=Depends(current_user)):
        check_video_id(video_id)
        if not studio.user_has_video(user.name, video_id):
            raise HTTPException(404, "no cuts of this video")
        rows = [
            dict(r)
            for r in cuts.db.all(
                "SELECT * FROM cut_requests WHERE user=? AND video_id=? AND state IN (?,?,?,?)"
                " ORDER BY created_at DESC",
                [user.name, video_id, *LISTED_STATES],
            )
        ]
        seen: set[str] = set()
        entries = []
        for row in rows:
            if row["state"] == "ready" and row["cut_key"]:
                if row["cut_key"] in seen:
                    continue
                seen.add(row["cut_key"])
            entries.append(entry(row))
        head = studio.video_header(video_id)
        duration_s = head.get("duration_s") or max(
            ((e.get("duration_ms") or 0) / 1000 for e in entries), default=0
        )
        head["duration_s"] = duration_s or None
        return {"video": head, "cuts": entries}

    @app.get("/v1/studio/requests/{request_id}")
    async def studio_request(request_id: str, user=Depends(current_user)):
        row = own_request(user, request_id)
        item = entry(row)
        run = studio.run_for(request_id, row["cut_key"])
        try:
            instruction, _preset, source = cuts._instruction(row)
        except CutRefused:
            instruction, source = row["prompt"] or "", "preset"
        card = cuts.card(row)
        cut = card.get("cut") or {}
        item["instruction"] = instruction
        item["source"] = source
        item["editable"] = "#/prompts" if source == "preset" else None
        item["cut_model"] = cut.get("model") or cuts_model(cfg)
        watched = cut.get("watched") or {}
        item["vision_model"] = watched.get("model") or (
            cfg.llm.cuts_vision.model if cfg.llm.cuts_vision and item["mode"] == "watched" else None
        )
        item["target_s"] = cut.get("target_s")
        item["building"] = row["state"] in BUILDING_STATES
        sha = None
        frames: list[dict[str, Any]] = []
        if run is not None:
            sha = run["sha"]
            frames = studio.frames(row["video_id"], run["desc_key"], sha)
            if sha is None and run["desc_key"]:
                drow = cuts.db.one(
                    "SELECT video_sha256 FROM scene_descriptions WHERE cache_key=?",
                    [run["desc_key"]],
                )
                sha = drow["video_sha256"] if drow else None
        return {
            "video": studio.video_header(row["video_id"]),
            "cut": item,
            "sha": sha,
            "frames": frames,
            "calls": studio.calls(run["request_id"]) if run is not None else [],
            "kept": cut.get("parts") or [],
        }

    @app.get("/v1/studio/calls/{call_id}")
    async def studio_call(call_id: int, user=Depends(current_user)):
        call = studio.call(user.name, call_id)
        if call is None:
            raise HTTPException(404, "unknown model call")
        return call

    @app.get("/v1/studio/frames/{video_id}/{sha}/{t_ms}.jpg")
    async def studio_frame(video_id: str, sha: str, t_ms: int, user=Depends(current_user)):
        check_video_id(video_id)
        if len(sha) > SHA_CHARS or not sha.isalnum():
            raise HTTPException(404, "unknown frame")
        path = studio.frame_path(user.name, video_id, sha, t_ms)
        if path is None:
            raise HTTPException(404, "unknown frame")
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": FRAME_CACHE})
