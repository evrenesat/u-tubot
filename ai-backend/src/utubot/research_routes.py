"""Routes of phone research (`ai/CONTRACT.md`, "Phone research"). The logic is in `research.py`."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from .config import UserConfig
from .intentgate import held_by_gate
from .research import DEFAULT_SPOKEN_DETAIL, SPOKEN_DETAILS, ResearchRefused, is_web_url
from .research_markdown import entry_markdown, session_markdown, task_entry
from .screens import onset_ago_ms, onset_source

NO_IMAGE = "that picture is not available"
MARKDOWN = "text/markdown; charset=utf-8"
SEARCH_MAX_CHARS = 200


def _md_id(raw: str) -> int:
    if not raw.isdigit():
        raise HTTPException(404, "no such research")
    return int(raw)


def _markdown(text: str) -> Response:
    return Response(text, media_type=MARKDOWN, headers={"Cache-Control": "no-store"})


def _id_field(body: dict[str, Any], name: str) -> int | None:
    value = body.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).isdigit():
        raise HTTPException(400, f"{name} must be a task or session id")
    return int(value)


def install_research_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    cfg = svc.cfg

    def chosen_device(user: UserConfig, device: Any) -> str | None:
        if device is None:
            return None
        if not isinstance(device, str):
            raise HTTPException(400, "device must be a string")
        if device not in {dev["id"] for dev in svc.auth.list_devices(user.name)}:
            raise HTTPException(404, "no such device")
        return device

    @app.post("/v1/me/research", status_code=202)
    async def research_post(request: Request, user: UserConfig = Depends(current_user)):
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body must be JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be JSON")
        question = body.get("question") or ""
        mode = body.get("mode") or "auto"
        if not isinstance(question, str) or not isinstance(mode, str):
            raise HTTPException(400, "question and mode must be strings")
        if not question.strip() and body.get("default_question") is not True:
            return JSONResponse(
                {"error": "no question"}, status_code=400, headers={"Cache-Control": "no-store"}
            )
        device = chosen_device(user, body.get("device"))
        held = await held_by_gate(d.svc, user.name, body, question, device)
        if held is not None:
            return JSONResponse(held, headers={"Cache-Control": "no-store"})
        parent = _id_field(body, "parent_id")
        session = _id_field(body, "session_id")
        snapshot_of = _id_field(body, "snapshot_of")
        spoken = body.get("spoken_detail")
        if spoken is not None and spoken not in SPOKEN_DETAILS:
            raise HTTPException(400, "spoken_detail must be off, short, medium or full")
        asked = body.get("question_language")
        if asked is not None and not isinstance(asked, str):
            raise HTTPException(400, "question_language must be a language code")
        offset = body.get("utc_offset_min", 0)
        if isinstance(offset, bool) or not isinstance(offset, int):
            raise HTTPException(400, "utc_offset_min must be a whole number of minutes")
        try:
            return svc.research.submit(
                user.name,
                question,
                mode,
                device,
                parent,
                session,
                offset,
                onset_ago_ms=onset_ago_ms(body.get("onset_ago_ms")),
                onset_source=onset_source(body.get("onset_source")),
                snapshot_of=snapshot_of,
                asked_language=asked,
                spoken_detail=spoken or DEFAULT_SPOKEN_DETAIL,
            )
        except ResearchRefused as exc:
            raise HTTPException(exc.status, exc.message) from None

    @app.get("/v1/me/research")
    async def research_list(
        limit: int = Query(20, ge=1, le=cfg.research.history_max),
        before: int | None = Query(None, ge=0),
        user: UserConfig = Depends(current_user),
    ):
        return {"items": svc.research.history(user.name, limit, before)}

    @app.get("/v1/me/research/sessions/{session_ref}.md")
    async def research_session_md(session_ref: str, user: UserConfig = Depends(current_user)):
        found = svc.research.sessions.task_rows(user.name, _md_id(session_ref))
        if found is None:
            raise HTTPException(404, "no such session")
        row, tasks = found
        session = {
            "title": row["title"],
            "subject_kind": row["subject_kind"],
            "subject_id": row["subject_id"],
            "updated_at": float(row["updated_at"]),
        }
        return _markdown(session_markdown(session, [task_entry(t) for t in tasks]))

    @app.get("/v1/me/research/{task_ref}.md")
    async def research_one_md(task_ref: str, user: UserConfig = Depends(current_user)):
        row = svc.research.one(user.name, _md_id(task_ref))
        if row is None:
            raise HTTPException(404, "no such research")
        return _markdown(entry_markdown(task_entry(row)))

    @app.get("/v1/me/research/sessions")
    async def research_sessions(
        limit: int = Query(20, ge=1, le=cfg.research.history_max),
        before: str | None = Query(None, max_length=64),
        q: str | None = Query(None, max_length=SEARCH_MAX_CHARS),
        user: UserConfig = Depends(current_user),
    ):
        try:
            return svc.research.sessions.page(user.name, limit, before, q)
        except ValueError:
            raise HTTPException(400, "before must be the next value of an earlier page") from None

    @app.get("/v1/me/research/sessions/{session_id}")
    async def research_session(session_id: int, user: UserConfig = Depends(current_user)):
        found = svc.research.sessions.detail(user.name, session_id)
        if found is None:
            raise HTTPException(404, "no such session")
        return JSONResponse(found, headers={"Cache-Control": "no-store"})

    @app.get("/v1/me/research/image")
    async def research_image(
        u: str = Query(..., max_length=2000), user: UserConfig = Depends(current_user)
    ):
        if not is_web_url(u):
            raise HTTPException(400, "the address is not a web address")
        got = await svc.research.image(user.name, u)
        if got is None:
            raise HTTPException(404, NO_IMAGE)
        data, kind = got
        return Response(
            data,
            media_type=kind,
            headers={"Cache-Control": f"private, max-age={cfg.research.image_max_age_s}"},
        )

    @app.get("/v1/me/research/{task_id}/frame")
    async def research_frame(task_id: int, user: UserConfig = Depends(current_user)):
        jpeg = svc.research.frame_of(user.name, task_id)
        if jpeg is None:
            raise HTTPException(404, "no frame")
        return Response(
            jpeg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"}
        )

    @app.get("/v1/me/research/{task_id}/speech")
    async def research_speech(task_id: int, user: UserConfig = Depends(current_user)):
        audio = svc.research.speech_of(user.name, task_id)
        if audio is None:
            raise HTTPException(404, "no speech yet")
        return Response(
            audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"}
        )

    @app.get("/v1/me/research/{task_id}/speech/segments")
    async def research_speech_segments(task_id: int, user: UserConfig = Depends(current_user)):
        view = svc.research.segments_of(user.name, task_id)
        if view is None:
            raise HTTPException(404, "no such research")
        resp = JSONResponse(view)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/v1/me/research/{task_id}/speech/segments/{index}")
    async def research_speech_segment(
        task_id: int, index: int, user: UserConfig = Depends(current_user)
    ):
        audio = svc.research.segment_of(user.name, task_id, index)
        if audio is None:
            raise HTTPException(404, "no segment yet")
        return Response(
            audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"}
        )

    @app.post("/v1/me/research/{task_id}/cancel")
    async def research_cancel(task_id: int, user: UserConfig = Depends(current_user)):
        view = svc.research.cancel(user.name, task_id)
        if view is None:
            raise HTTPException(404, "no such research")
        return JSONResponse(view, headers={"Cache-Control": "no-store"})

    @app.get("/v1/me/research/{task_id}")
    async def research_one(
        request: Request,
        task_id: int,
        after: int = Query(0, ge=0),
        wait_ms: int | None = Query(None, ge=0),
        user: UserConfig = Depends(current_user),
    ):
        wait_s = min(wait_ms or 0, cfg.research.long_poll_max_ms) / 1000.0
        view = await svc.research.wait(user.name, task_id, after, wait_s, request.is_disconnected)
        if view is None:
            raise HTTPException(404, "no such research")
        resp = JSONResponse(view)
        resp.headers["Cache-Control"] = "no-store"
        return resp
