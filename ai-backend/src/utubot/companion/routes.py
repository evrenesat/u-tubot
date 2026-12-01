"""The companion routes (ai/COMPANION_PLAN.md, section 4.3).

All under ``/v1/companion`` and behind ``current_user`` and the ``[companion] enabled`` flag. The two
core routes are the bus: :func:`post_messages` (device to server, idempotent) and :func:`get_events`
(server to device, a long poll from the device's cursor). The rest read or manage tasks, the skill
list, and per-device screen-context consent.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..config import UserConfig
from ..db import Database
from .models import Envelope
from .service import CompanionService
from .store import CompanionError

log = logging.getLogger(__name__)


class MessagesBody(BaseModel):
    messages: list[Envelope] = Field(default_factory=list)


class ContextPatch(BaseModel):
    share_screen: bool | None = None
    share_history: bool | None = None
    share_frame: bool | None = None
    consent_version: int | None = None


def install_companion_routes(app: FastAPI, deps: Any) -> None:
    svc: CompanionService = deps.svc.companion
    cfg = svc.cfg
    db: Database = svc.db
    current_user = deps.current_user
    limiter = deps.svc.limiter

    def on() -> None:
        if not cfg.companion.enabled:
            raise HTTPException(404, "companion is not enabled on this server")

    def device_key_of(request: Any) -> str:
        principal = getattr(request.state, "principal", None)
        device = svc.auth.device_id_of(principal)
        if device:
            return f"dev:{device}"
        return f"sess:{getattr(principal, 'token_id', 'unknown')}"

    @app.post("/v1/companion/messages")
    async def post_messages(body: MessagesBody, request: Request, user: UserConfig = Depends(current_user)):
        on()
        if not body.messages:
            raise HTTPException(400, "no messages")
        limiter.check(f"companion:{user.name}", cfg.companion.max_tasks_per_min)
        key = device_key_of(request)
        results = []
        for envelope in body.messages:
            answer = svc.store.ingest(key, user.name, envelope)
            results.append({"msg_id": envelope.msg_id, **answer})
        return {"results": results}

    @app.get("/v1/companion/events")
    async def get_events(
        after: int = Query(0, ge=0),
        wait_ms: int = Query(0, ge=0, le=20000),
        roles: str | None = None,
        request: Request = None,
        user: UserConfig = Depends(current_user),
    ):
        on()
        key = device_key_of(request)
        role_set = set(r for r in (roles.split(",") if roles else ["controller"]) if r)
        events = svc.store.read_events(user.name, after, role_set, key)
        next_seq = (events[-1]["seq"] + 1) if events else after
        if not events and wait_ms > 0:
            wake = svc.store.wake_event(user.name)
            if wake is not None:
                try:
                    await asyncio.wait_for(wake.wait(), timeout=wait_ms / 1000.0)
                except asyncio.TimeoutError:
                    pass
                wake.clear()
            events = svc.store.read_events(user.name, after, role_set, key)
            next_seq = (events[-1]["seq"] + 1) if events else after
        reset = after > 0 and after < svc.store.earliest_seq(user.name)
        svc.store.update_cursor(key, user.name, next_seq, role_set)
        return {"events": events, "next": next_seq, "reset": reset}

    @app.get("/v1/companion/skills")
    async def list_skills(user: UserConfig = Depends(current_user)):
        on()
        return {"skills": svc.registry.public()}

    @app.get("/v1/companion/tasks")
    async def list_tasks(
        open: bool = Query(False),
        limit: int = Query(50, ge=1, le=200),
        user: UserConfig = Depends(current_user),
    ):
        on()
        return {"tasks": svc.store.list_tasks(user.name, open, limit)}

    @app.get("/v1/companion/tasks/{task_id}")
    async def get_task(task_id: str, user: UserConfig = Depends(current_user)):
        on()
        task = svc.store.get_task(user.name, task_id)
        if not task:
            raise HTTPException(404, "unknown task")
        return {"task": task}

    @app.delete("/v1/companion/tasks/{task_id}")
    async def delete_task(task_id: str, user: UserConfig = Depends(current_user)):
        on()
        if not svc.store.delete_task(user.name, task_id):
            raise HTTPException(404, "unknown task")
        return {"ok": True}

    @app.delete("/v1/companion/tasks")
    async def delete_all_tasks(user: UserConfig = Depends(current_user)):
        on()
        return {"deleted": svc.store.delete_all(user.name)}

    @app.get("/v1/me/devices/{device_id}/context")
    async def get_context(device_id: str, user: UserConfig = Depends(current_user)):
        on()
        return svc.store.device_context(device_id)

    @app.put("/v1/me/devices/{device_id}/context")
    async def put_context(device_id: str, patch: ContextPatch, user: UserConfig = Depends(current_user)):
        on()
        try:
            return svc.store.set_device_context(
                user.name,
                device_id,
                share_screen=patch.share_screen,
                share_history=patch.share_history,
                share_frame=patch.share_frame,
                consent_version=patch.consent_version,
            )
        except CompanionError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
