"""The command channel from the phone to a TV (ai/VOICE_CONTROL_PLAN.md 2.3; plan r2 section 4; checkpoint A0).

A paired TV holds one long poll open (`GET /v1/device/commands?wait_ms=`) and gets the commands made for it. It
answers each one with `POST /v1/device/commands/{id}/ack` (`done|failed|unsupported`). The phone sends its transcript to
`POST /v1/me/command`: the parser decides whether it is a command or a question, the server picks the user's TV that
reported its screen most recently (among the TVs with voice switched on), queues the command and waits a few seconds
for the ack.

Rules: a command is sent once and never replayed after a reconnect; it expires `command_ttl_s` after it was made; a TV
gets only the commands still queued for its own device id (taken from its token, never from a parameter).

The queues and the waiting phones live in this process's memory. The backend runs as one process, and a restart
dropping a command that lives 10 seconds is the correct behaviour. The frames are the same ones the live server
would carry, so the channel can move there later.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import secrets
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from .config import UserConfig, VoiceConfig
from .db import Database
from .voice import VOICE_OFF, CommandRecord, VoiceError, VoiceService

if TYPE_CHECKING:
    from .webroutes import Deps

KIND_COMMAND = "command"
KIND_QUESTION = "question"
ACTIONS = frozenset(
    {
        "play",
        "pause",
        "resume",
        "seek",
        "restart",
        "stop",
        "next_episode",
        "previous_episode",
        "next_part",
        "previous_part",
        "search",
        "open_title",
        "back",
        "home",
        "subtitles",
    }
)
ACK_DONE = "done"
ACK_FAILED = "failed"
ACK_UNSUPPORTED = "unsupported"
ACK_STATES = (ACK_DONE, ACK_FAILED, ACK_UNSUPPORTED)
OUTCOME_BY_ACK = {ACK_DONE: "ok", ACK_FAILED: "failed", ACK_UNSUPPORTED: "refused", None: "none"}
NOT_CONNECTED = "The TV is not connected"
NO_ANSWER = "The TV did not answer"
NOT_ACCEPTED = "The TV did not accept the command"
TV_ONLY = "the command channel is for a paired TV; a browser session or config token has no device"
ADDRESS_RE = re.compile(r"[a-z][a-z0-9+.-]*://|www\.", re.IGNORECASE)
ALLOWED_SCALARS = (str, int, float, bool, type(None))
MS_PER_S = 1000.0
ACK_MARK = "ack_ms"


class DeviceCommandError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Parsed:
    kind: str
    action: str = ""
    args: dict[str, Any] = field(default_factory=dict)


def question_only(text: str) -> Parsed:
    """The parser until the grammar (A1) is wired: every utterance is a question."""
    return Parsed(KIND_QUESTION)


@dataclass
class Pending:
    id: str
    user: str
    device: str
    action: str
    args: dict[str, Any]
    made_at: float
    expires_at: float
    delivered: bool = False
    ack: str | None = None
    reason: str = ""
    acked: asyncio.Event = field(default_factory=asyncio.Event)

    def frame(self, now: float) -> dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "args": self.args,
            "expires_ms": max(0, round((self.expires_at - now) * MS_PER_S)),
        }


class DeviceCommands:
    def __init__(
        self, cfg: VoiceConfig, db: Database, auth: Any, voice: VoiceService, clock=time.time
    ):
        self.cfg = cfg
        self.db = db
        self.auth = auth
        self.voice = voice
        self.clock = clock
        self.parser: Callable[[str], Parsed] = question_only
        self.queues: dict[str, deque[Pending]] = {}
        self.wakeups: dict[str, asyncio.Event] = {}
        self.records: dict[str, Pending] = {}

    def parse(self, text: str) -> Parsed:
        return self.parser(text)

    def target_of(self, user: str, device: str | None = None) -> str | None:
        """The TV a command goes to: the named one of the user's (with voice on), else the one whose screen the
        user's devices reported most recently. A TV with voice off is never a target."""
        if device is not None:
            row = self.db.one(
                "SELECT t.id FROM device_tokens t JOIN device_voice v ON v.device_id=t.id"
                " WHERE t.id=? AND t.user=? AND v.enabled=1",
                [device, user],
            )
            return row["id"] if row else None
        row = self.db.one(
            "SELECT s.device_id FROM screen_state s"
            " JOIN device_tokens t ON t.id=s.device_id AND t.user=s.user"
            " JOIN device_voice v ON v.device_id=s.device_id AND v.enabled=1"
            " WHERE s.user=? ORDER BY s.received_at DESC LIMIT 1",
            [user],
        )
        return row["device_id"] if row else None

    def check_args(self, action: str, args: Any) -> dict[str, Any]:
        if action not in ACTIONS:
            raise DeviceCommandError(f"unknown action: {action}")
        if not isinstance(args, dict):
            raise DeviceCommandError("args must be an object")
        raw = json.dumps(args, ensure_ascii=False, separators=(",", ":"))
        if len(raw.encode()) > self.cfg.max_args_bytes:
            raise DeviceCommandError("args are too large", 413)
        for value in args.values():
            if not isinstance(value, ALLOWED_SCALARS):
                raise DeviceCommandError("an argument is not a plain value")
            if isinstance(value, str):
                if len(value) > self.cfg.command_arg_chars:
                    raise DeviceCommandError(
                        f"a text argument is longer than {self.cfg.command_arg_chars} characters"
                    )
                if ADDRESS_RE.search(value):
                    raise DeviceCommandError("an address is not a command argument")
            if isinstance(value, float) and not math.isfinite(value):
                raise DeviceCommandError("a number is not finite")
        return args

    def _wakeup(self, device: str) -> asyncio.Event:
        event = self.wakeups.get(device)
        if event is None:
            event = self.wakeups[device] = asyncio.Event()
        return event

    def _prune(self, now: float) -> None:
        keep_from = now - self.cfg.command_keep_s
        for key in [k for k, rec in self.records.items() if rec.made_at < keep_from]:
            del self.records[key]

    def enqueue(self, user: str, device: str, action: str, args: Any) -> Pending:
        args = self.check_args(action, args)
        now = self.clock()
        self._prune(now)
        rec = Pending(
            id="c_" + secrets.token_hex(8),
            user=user,
            device=device,
            action=action,
            args=args,
            made_at=now,
            expires_at=now + self.cfg.command_ttl_s,
        )
        self.records[rec.id] = rec
        self.queues.setdefault(device, deque()).append(rec)
        self._wakeup(device).set()
        return rec

    def _take(self, device: str) -> list[Pending]:
        queue = self.queues.get(device)
        if not queue:
            return []
        now = self.clock()
        ready: list[Pending] = []
        while queue:
            rec = queue.popleft()
            if rec.expires_at <= now:
                continue
            rec.delivered = True
            ready.append(rec)
        return ready

    async def poll(self, device: str, wait_s: float) -> list[dict[str, Any]]:
        """The commands queued for the device, held up to `wait_s` seconds when there are none.

        One process holds the queues. A poll that ends with nothing returns an empty list at once.
        """
        deadline = time.monotonic() + wait_s
        event = self._wakeup(device)
        while True:
            ready = self._take(device)
            if ready:
                return self._frames(ready)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return []
            event.clear()
            try:
                await asyncio.wait_for(event.wait(), remaining)
            except TimeoutError:
                return self._frames(self._take(device))

    def _frames(self, ready: list[Pending]) -> list[dict[str, Any]]:
        now = self.clock()
        return [rec.frame(now) for rec in ready]

    def ack(self, device: str, command_id: str, state: str, reason: str) -> Pending:
        rec = self.records.get(command_id)
        if rec is None or rec.device != device or not rec.delivered:
            raise DeviceCommandError("unknown or expired command", 404)
        if state not in ACK_STATES:
            raise DeviceCommandError(f"state must be one of {', '.join(ACK_STATES)}")
        if rec.ack is not None:
            if rec.ack != state:
                raise DeviceCommandError("the command was already acknowledged", 409)
            return rec
        rec.ack = state
        rec.reason = reason[: self.cfg.command_reason_chars]
        rec.acked.set()
        return rec

    async def wait_ack(self, rec: Pending) -> None:
        try:
            await asyncio.wait_for(rec.acked.wait(), self.cfg.command_ack_wait_s)
        except TimeoutError:
            return

    def file_unsent(self, user: str, device: str | None, text: str, parsed: Parsed) -> None:
        try:
            self.voice.add_command(
                user,
                device,
                CommandRecord(
                    text=text[: self.cfg.max_text_chars],
                    tool=parsed.action,
                    args=parsed.args,
                    outcome="refused",
                    marks={},
                ),
            )
        except VoiceError:
            return

    def file_history(
        self, user: str, device: str | None, text: str, rec: Pending, ms: float
    ) -> None:
        """One voice history row for the command, whatever its outcome (text, tool and arguments only)."""
        try:
            self.voice.add_command(
                user,
                device,
                CommandRecord(
                    text=text[: self.cfg.max_text_chars],
                    tool=rec.action,
                    args=rec.args,
                    outcome=OUTCOME_BY_ACK[rec.ack],
                    marks={ACK_MARK: round(ms, 1)},
                ),
            )
        except VoiceError:
            return


class CommandBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


class AckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["done", "failed", "unsupported"]
    reason: str = ""


def command_view(
    kind: str,
    rec: Pending | None = None,
    message: str | None = None,
    action: str | None = None,
    args: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "action": action if action is not None else (rec.action if rec else None),
        "args": args if args is not None else (rec.args if rec else {}),
        "target": rec.device if rec else None,
        "ack": rec.ack if rec else None,
        "message": message,
    }


def install_device_command_routes(app: FastAPI, d: Deps) -> None:
    svc = d.svc
    cfg = svc.cfg
    current_user = d.current_user
    remote: DeviceCommands = svc.remote
    voice = svc.voice

    def on() -> None:
        if not cfg.voice.enabled:
            raise HTTPException(404, VOICE_OFF)

    def device_of(request: Request) -> str | None:
        return svc.auth.device_id_of(getattr(request.state, "principal", None))

    def tv_device(request: Request) -> str:
        device = device_of(request)
        if device is None:
            raise HTTPException(403, TV_ONLY)
        if not voice.device_state(device)["enabled"]:
            raise HTTPException(403, "voice is not switched on for this device")
        return device

    @app.get("/v1/device/commands")
    async def device_commands_poll(
        request: Request,
        wait_ms: int | None = Query(None, ge=0),
        user: UserConfig = Depends(current_user),
    ):
        on()
        device = tv_device(request)
        wait_s = min(wait_ms or 0, cfg.voice.command_poll_max_ms) / MS_PER_S
        commands = await remote.poll(device, wait_s)
        return JSONResponse({"commands": commands}, headers={"Cache-Control": "no-store"})

    @app.post("/v1/device/commands/{command_id}/ack")
    async def device_command_ack(
        command_id: str,
        body: AckBody,
        request: Request,
        user: UserConfig = Depends(current_user),
    ):
        on()
        device = tv_device(request)
        try:
            rec = remote.ack(device, command_id, body.state, body.reason)
        except DeviceCommandError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        return {"id": rec.id, "ack": rec.ack}

    @app.post("/v1/me/command")
    async def me_command(
        request: Request,
        body: CommandBody,
        user: UserConfig = Depends(current_user),
    ):
        on()
        svc.limiter.check(f"remote:{user.name}", cfg.voice.remote_commands_per_min)
        device = device_of(request)
        if device is not None and not voice.device_state(device)["enabled"]:
            raise HTTPException(403, "voice is not switched on for this device")
        text = " ".join(body.text.split())
        if not text:
            raise HTTPException(400, "text is required")
        if len(text) > cfg.voice.max_text_chars:
            raise HTTPException(413, f"text is longer than {cfg.voice.max_text_chars} characters")
        parsed = remote.parse(text)
        if parsed.kind != KIND_COMMAND:
            return command_view(KIND_QUESTION)
        target = remote.target_of(user.name)
        if target is None:
            remote.file_unsent(user.name, device, text, parsed)
            return command_view(
                KIND_COMMAND, message=NOT_CONNECTED, action=parsed.action, args=parsed.args
            )
        started = time.monotonic()
        try:
            rec = remote.enqueue(user.name, target, parsed.action, parsed.args)
        except DeviceCommandError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        await remote.wait_ack(rec)
        ms = (time.monotonic() - started) * MS_PER_S
        remote.file_history(user.name, device, text, rec, ms)
        message = {
            None: NO_ANSWER,
            ACK_DONE: None,
            ACK_FAILED: NOT_ACCEPTED,
            ACK_UNSUPPORTED: NOT_ACCEPTED,
        }[rec.ack]
        return command_view(KIND_COMMAND, rec=rec, message=message)
