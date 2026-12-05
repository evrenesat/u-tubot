"""The phone's voice log: the last lines of its voice log, kept per user and device (the last few only), read by the owner.

The phone sends its in-memory log on request or on a voice error. The server stores the text as it came and never logs it.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from .auth import Forbidden
from .db import Database

MAX_BODY_BYTES = 64 * 1024
KEEP_PER_DEVICE = 5
MAX_VERSION_CHARS = 120
VERSION_HEADER = "x-utubot-app-version"
NO_DEVICE = "this route is for a paired phone; a browser session or config token has no device"


class VoiceLogs:
    def __init__(self, db: Database, clock=time.time):
        self.db, self.clock = db, clock

    def save(self, user: str, device_id: str, app_version: str, body: bytes) -> int:
        new_id = self.db.execute_id(
            "INSERT INTO device_voice_logs(user,device_id,received_ms,app_version,body) VALUES(?,?,?,?,?)",
            [user, device_id, int(self.clock() * 1000), app_version[:MAX_VERSION_CHARS], body],
        )
        self.db.execute(
            "DELETE FROM device_voice_logs WHERE user=? AND device_id=? AND id NOT IN ("
            "SELECT id FROM device_voice_logs WHERE user=? AND device_id=? ORDER BY id DESC LIMIT ?)",
            [user, device_id, user, device_id, KEEP_PER_DEVICE],
        )
        return new_id

    def latest(self, user: str, device_id: str) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT id, received_ms, app_version, body FROM device_voice_logs WHERE user=? AND device_id=? "
            "ORDER BY id DESC LIMIT ?",
            [user, device_id, KEEP_PER_DEVICE],
        )
        return [dict(r) for r in rows]


def render(logs: list[dict[str, Any]]) -> str:
    parts = []
    for log in logs:
        head = f"== received {log['received_ms']} ms, app {log['app_version'] or 'unknown'} =="
        parts.append(head + "\n" + bytes(log["body"]).decode("utf-8", "replace"))
    return "\n\n".join(parts)


def install_voice_log_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user

    @app.post("/v1/me/voice-log")
    async def voice_log_post(request: Request, user=Depends(current_user)):
        """A paired phone's voice log as plain text (at most 64 KiB, 413 past it); the answer is the id once stored."""
        device_id = svc.auth.device_id_of(getattr(request.state, "principal", None))
        if device_id is None:
            raise HTTPException(400, NO_DEVICE)
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY_BYTES:
                return JSONResponse({"error": "the voice log is too large"}, status_code=413)
        version = request.headers.get(VERSION_HEADER, "")
        log_id = svc.voice_logs.save(user.name, device_id, version, bytes(body))
        return {"id": str(log_id)}

    @app.get("/v1/me/voice-log")
    async def voice_log_get(request: Request, device: str = "", user=Depends(current_user)):
        """The last voice logs of one of the caller's phones, latest first, as plain text; a phone cannot read logs (the owner's browser does)."""
        if svc.auth.device_id_of(getattr(request.state, "principal", None)) is not None:
            raise Forbidden
        if not device:
            raise HTTPException(400, "device is required")
        logs = svc.voice_logs.latest(user.name, device)
        if not logs:
            raise HTTPException(404, "no voice log for this device")
        return PlainTextResponse(render(logs))
