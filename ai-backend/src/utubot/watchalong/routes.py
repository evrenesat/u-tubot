"""Routes of watch along (`ai/CONTRACT.md`, "Watch along"). The logic is in `service.py`."""

from __future__ import annotations

from collections import deque
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from ..config import UserConfig
from ..intentgate import held_by_gate
from ..screens import onset_ago_ms
from .commands import session_command
from .personas import PersonaInvalid, clean_roles
from .service import WatchRefused

OFF_TEXT = "watch along is off on this server"


async def json_object(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "body must be JSON") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "body must be a JSON object")
    return body


def install_watchalong_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    wa = svc.watchalong

    def on() -> None:
        if not wa.enabled:
            raise HTTPException(404, OFF_TEXT)

    def refused(exc: WatchRefused) -> HTTPException:
        return HTTPException(exc.status, exc.message)

    def no_store(body: Any, status: int = 200) -> JSONResponse:
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

    async def vetted(body: dict[str, Any]) -> None:
        try:
            if "roles" in body:
                clean_roles(body["roles"])
            await wa.vet_roles(body.get("roles"))
        except PersonaInvalid as exc:
            raise HTTPException(400, str(exc)) from None
        except WatchRefused as exc:
            raise refused(exc) from None

    # -- personas

    @app.get("/v1/me/personas")
    async def personas_list(
        q: str = Query("", max_length=100),
        category: str = Query("", max_length=40),
        user: UserConfig = Depends(current_user),
    ):
        on()
        return {
            "items": wa.deps.personas.list(user.name, q=q, category=category),
            "voices": wa.deps.personas.voices,
        }

    @app.post("/v1/me/personas", status_code=201)
    async def personas_create(request: Request, user: UserConfig = Depends(current_user)):
        on()
        body = await json_object(request)
        await vetted(body)
        try:
            return wa.deps.personas.create(user.name, body)
        except PersonaInvalid as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/v1/me/personas/{persona_id}")
    async def personas_get(persona_id: str, user: UserConfig = Depends(current_user)):
        on()
        found = wa.deps.personas.get(user.name, persona_id)
        if found is None:
            raise HTTPException(404, "no such persona")
        return found

    @app.put("/v1/me/personas/{persona_id}")
    async def personas_put(
        persona_id: str, request: Request, user: UserConfig = Depends(current_user)
    ):
        on()
        body = await json_object(request)
        await vetted(body)
        try:
            found = wa.deps.personas.update(user.name, persona_id, body)
        except PersonaInvalid as exc:
            raise HTTPException(400, str(exc)) from None
        if found is None:
            raise HTTPException(404, "no such persona")
        return found

    @app.delete("/v1/me/personas/{persona_id}", status_code=204)
    async def personas_delete(persona_id: str, user: UserConfig = Depends(current_user)):
        on()
        if not wa.deps.personas.archive(user.name, persona_id):
            raise HTTPException(404, "no such persona")
        return Response(status_code=204)

    @app.get("/v1/me/personas/{persona_id}/versions")
    async def personas_versions(persona_id: str, user: UserConfig = Depends(current_user)):
        on()
        found = wa.deps.personas.versions(user.name, persona_id)
        if found is None:
            raise HTTPException(404, "no such persona")
        return {"items": found}

    @app.post("/v1/me/personas/{persona_id}/versions/{version}/restore")
    async def personas_restore(
        persona_id: str, version: int, user: UserConfig = Depends(current_user)
    ):
        on()
        earlier = next(
            (
                v
                for v in wa.deps.personas.versions(user.name, persona_id) or []
                if v["version"] == version
            ),
            None,
        )
        if earlier is not None:
            await vetted(earlier["body"])
        try:
            found = wa.deps.personas.restore(user.name, persona_id, version)
        except PersonaInvalid as exc:
            raise HTTPException(400, str(exc)) from None
        if found is None:
            raise HTTPException(404, "no such persona or version")
        return found

    @app.get("/v1/me/voices")
    async def voices_list(user: UserConfig = Depends(current_user)):
        on()
        engine = wa.deps.voice
        return {
            "items": [
                {"id": name, "name": name, "category": "built-in", "languages": ["en"]}
                for name in engine.voices()
            ],
            "available": engine.available(),
        }

    _preview_calls: dict[str, deque[float]] = {}

    @app.post("/v1/me/voices/{voice_id}/preview")
    async def voice_preview(voice_id: str, user: UserConfig = Depends(current_user)):
        on()
        engine = wa.deps.voice
        known = engine.voices()
        if voice_id not in known:
            raise HTTPException(404, "no such voice")
        if not engine.available():
            raise HTTPException(503, "the server has no voice on")
        limit = svc.cfg.watchalong.voice_preview_per_min
        now_ts = wa.deps.now()
        bucket = _preview_calls.setdefault(user.name, deque())
        while bucket and now_ts - bucket[0] >= 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(429, "too many previews")
        bucket.append(now_ts)
        try:
            audio = await engine.speak(svc.cfg.watchalong.voice_preview_text, voice_id, "en")
        except Exception:
            raise HTTPException(502, "the speech service failed") from None
        return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    # -- the session

    @app.post("/v1/me/watch", status_code=201)
    async def watch_start(request: Request, user: UserConfig = Depends(current_user)):
        on()
        body = await json_object(request)
        device = body.get("device")
        if device is not None:
            if not isinstance(device, str) or device not in {
                x["id"] for x in svc.auth.list_devices(user.name)
            }:
                raise HTTPException(404, "no such device")
        try:
            return no_store(wa.start_session(user.name, body, device), 201)
        except WatchRefused as exc:
            raise refused(exc) from None

    @app.put("/v1/me/watch")
    async def watch_put(request: Request, user: UserConfig = Depends(current_user)):
        on()
        body = await json_object(request)
        try:
            return no_store(wa.update_session(user.name, body))
        except WatchRefused as exc:
            raise refused(exc) from None

    @app.delete("/v1/me/watch", status_code=204)
    async def watch_stop(user: UserConfig = Depends(current_user)):
        on()
        wa.stop_session(user.name)
        return Response(status_code=204)

    @app.get("/v1/me/watch")
    async def watch_get(user: UserConfig = Depends(current_user)):
        if not wa.enabled:
            return no_store({"enabled": False})
        return no_store(wa.status(user.name))

    @app.get("/v1/me/watch/events")
    async def watch_events(
        request: Request,
        after: int = Query(0, ge=0),
        have: int | None = Query(None, ge=0),
        wait_ms: int | None = Query(None, ge=0),
        user: UserConfig = Depends(current_user),
    ):
        on()
        wait_s = min(wait_ms or 0, svc.cfg.watchalong.long_poll_max_ms) / 1000.0
        return no_store(await wa.events(user.name, after, have, wait_s, request.is_disconnected))

    @app.post("/v1/me/watch/ask", status_code=202)
    async def watch_ask(request: Request, user: UserConfig = Depends(current_user)):
        on()
        body = await json_object(request)
        text = body.get("text")
        if not isinstance(text, str):
            raise HTTPException(400, "text must be a string")
        if text.strip() and svc.watchalong.session_of(user.name) and not session_command(text):
            held = await held_by_gate(svc, user.name, body, text, None)
            if held is not None:
                return JSONResponse(held, headers={"Cache-Control": "no-store"})
        try:
            return wa.ask(
                user.name,
                text,
                body.get("source") or "text",
                onset_ago_ms=onset_ago_ms(body.get("onset_ago_ms")),
            )
        except WatchRefused as exc:
            raise refused(exc) from None

    @app.get("/v1/me/watch/utterances/{utterance_id}/speech")
    async def watch_speech(utterance_id: int, user: UserConfig = Depends(current_user)):
        on()
        audio = wa.speech_of(user.name, utterance_id)
        if audio is None:
            raise HTTPException(404, "no speech yet")
        return Response(
            audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"}
        )

    @app.put("/v1/me/watch/utterances/{utterance_id}")
    async def watch_feedback(
        utterance_id: int, request: Request, user: UserConfig = Depends(current_user)
    ):
        on()
        body = await json_object(request)
        try:
            ok = wa.feedback(user.name, utterance_id, str(body.get("feedback") or ""))
        except WatchRefused as exc:
            raise refused(exc) from None
        if not ok:
            raise HTTPException(404, "no such remark")
        return {"ok": True}

    # -- engines and settings

    @app.get("/v1/me/watch/roles")
    async def watch_roles(user: UserConfig = Depends(current_user)):
        on()
        return no_store(await wa.roles_view(user.name))

    @app.put("/v1/me/watch/roles/{role}")
    async def watch_role_put(role: str, request: Request, user: UserConfig = Depends(current_user)):
        on()
        body = await json_object(request)
        alias = body.get("alias", "")
        if not isinstance(alias, str):
            raise HTTPException(400, "alias must be text")
        try:
            return no_store(
                await wa.set_role(
                    user.name,
                    role,
                    alias,
                    str(body.get("scope") or "session"),
                    user.admin,
                    body.get("confirm"),
                )
            )
        except WatchRefused as exc:
            raise refused(exc) from None

    @app.post("/v1/me/watch/probe", status_code=202)
    async def watch_probe(user: UserConfig = Depends(current_user)):
        on()
        return wa.start_probe(user.name)

    @app.get("/v1/me/watch/settings")
    async def watch_settings_get(user: UserConfig = Depends(current_user)):
        on()
        return wa.deps.settings.get(user.name)

    @app.put("/v1/me/watch/settings")
    async def watch_settings_put(request: Request, user: UserConfig = Depends(current_user)):
        on()
        body = await json_object(request)
        try:
            return wa.deps.settings.put(user.name, body)
        except PersonaInvalid as exc:
            raise HTTPException(400, str(exc)) from None
