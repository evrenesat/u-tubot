"""The command channel to a paired TV (ai/VOICE_CONTROL_PLAN.md 2.3; checkpoint A0, wire in ai/CONTRACT.md).

A TV holds one long poll open (``GET /v1/device/commands?wait_ms=``) and gets the commands made for it; it answers
each one with ``POST /v1/device/commands/{id}/ack`` (``done``, ``failed`` or ``unsupported``). The queues and the
waiting polls live in this process's memory: the backend runs as one process, and a restart dropping a command that
lives ten seconds is the correct behaviour. The rules are the ones of 2.3 (sent once, an expiry, a command for one
device only); the frame and state names are the ones specified here, and the Go live server's frames call the action
``tool`` and the refusal ``refused``, so a move there renames fields on both sides.

Rules: a command is sent once and never replayed after a reconnect; it expires ``command_ttl_s`` after it was made;
a TV gets only the commands queued for its own device id, which always comes from its token and never from a
parameter of the request. The phone route that puts a command in a queue (``POST /v1/me/command``), the TV's
executor and the choice between two TVs are later checkpoints: nothing here speaks to a phone yet.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import secrets
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .config import UserConfig, VoiceConfig
from .voice import VOICE_OFF

if TYPE_CHECKING:
    from .webroutes import Deps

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
        "show_briefing",
    }
)
SHOW_BRIEFING = "show_briefing"
BRIEFING_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
ACK_DONE = "done"
ACK_FAILED = "failed"
ACK_UNSUPPORTED = "unsupported"
ACK_STATES = (ACK_DONE, ACK_FAILED, ACK_UNSUPPORTED)
TV_ONLY = "the command channel is for a paired TV"
# a command argument is a plain value, never a document: an address would send the TV somewhere else. The same
# shapes the grammar refuses in a transcript (`voice_commands.ADDRESS_RE`), found anywhere in the text.
ADDRESS_RE = re.compile(r"://|www\.|\d+\.\d+", re.IGNORECASE)
SCALARS = (str, int, float, bool)
MS_PER_S = 1000.0
# a long poll is checked for a hung-up client between these steps, as the settings long poll is
POLL_STEP_S = 0.2
# a TV counts as connected while a poll of it is open or ended under this long ago
CONNECTED_AFTER_S = 30.0


class DeviceCommandError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status
        self.text = text


@dataclass
class Command:
    """One command held for one device; ``late`` is set when its ack came after it expired."""

    id: str
    device_id: str
    action: str
    args: dict[str, Any]
    created: float
    expires: float
    ack: str | None = None
    sent: bool = False
    late: bool = False

    def frame(self, now: float) -> dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "args": self.args,
            "expires_ms": max(0, round((self.expires - now) * MS_PER_S)),
        }


class DeviceCommands:
    """The queues of one backend process: what a TV may be told to do, and what it answered."""

    def __init__(
        self, cfg: VoiceConfig, auth: Any, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.cfg = cfg
        self.auth = auth
        self.clock = clock
        self.queues: dict[str, deque[Command]] = {}
        self.wakeups: dict[str, asyncio.Event] = {}
        self.records: dict[str, Command] = {}
        self.last_poll: dict[str, float] = {}

    def owned(self, user: str, device_id: str) -> bool:
        """Whether the device belongs to the user: a command never crosses to another user's TV."""
        return any(d["id"] == device_id for d in self.auth.list_devices(user))

    def check_args(self, args: Any) -> dict[str, Any]:
        """Only plain, finite values: no address, no text over ``command_arg_chars`` and no more than
        ``max_args_bytes`` in total, the same bounds the filed command history uses."""
        if not isinstance(args, dict):
            raise DeviceCommandError(400, "args must be an object")
        for value in args.values():
            if not isinstance(value, SCALARS):
                raise DeviceCommandError(400, "an argument is not a plain value")
            if isinstance(value, float) and not math.isfinite(value):
                raise DeviceCommandError(400, "a number is not finite")
            if isinstance(value, str):
                if len(value) > self.cfg.command_arg_chars:
                    raise DeviceCommandError(
                        400,
                        f"a text argument is longer than {self.cfg.command_arg_chars} characters",
                    )
                if ADDRESS_RE.search(value):
                    raise DeviceCommandError(400, "an address is not a command argument")
        raw = json.dumps(args, ensure_ascii=False, separators=(",", ":"))
        if len(raw.encode()) > self.cfg.max_args_bytes:
            raise DeviceCommandError(413, "args are too large")
        return dict(args)

    def _wakeup(self, device_id: str) -> asyncio.Event:
        event = self.wakeups.get(device_id)
        if event is None:
            event = self.wakeups[device_id] = asyncio.Event()
        return event

    def _prune(self, now: float) -> None:
        """Drop the records of commands that are too old to be acked any more."""
        keep_from = now - self.cfg.command_keep_s
        for key in [k for k, cmd in self.records.items() if cmd.created < keep_from]:
            del self.records[key]

    def enqueue(self, user: str, device_id: str, action: str, args: Any) -> Command:
        """Hold one command for the device; it wakes the TV's poll when one is open."""
        if action not in ACTIONS:
            raise DeviceCommandError(400, f"unknown action: {action}")
        if not self.owned(user, device_id):
            raise DeviceCommandError(404, "unknown device")
        clean = self.check_args(args)
        now = self.clock()
        self._prune(now)
        cmd = Command(
            id=secrets.token_hex(6),
            device_id=device_id,
            action=action,
            args=clean,
            created=now,
            expires=now + self.cfg.command_ttl_s,
        )
        self.records[cmd.id] = cmd
        self.queues.setdefault(device_id, deque()).append(cmd)
        self._wakeup(device_id).set()
        return cmd

    def _take(self, device_id: str) -> list[Command]:
        """The queued, unexpired commands of the device, marked sent: they are never handed out again."""
        queue = self.queues.get(device_id)
        if not queue:
            return []
        now = self.clock()
        ready: list[Command] = []
        while queue:
            cmd = queue.popleft()
            if cmd.expires <= now:
                continue
            cmd.sent = True
            ready.append(cmd)
        return ready

    async def poll(
        self,
        device_id: str,
        wait_s: float,
        disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> list[Command]:
        """The commands queued for the device, held up to ``wait_s`` seconds while there are none.

        A command that arrives while the poll is open answers it at once. ``disconnected`` stops the wait when the
        TV hung up; the last poll time is kept either way, so ``connected`` sees an open poll as one.
        """
        deadline = time.monotonic() + max(0.0, wait_s)
        self.last_poll[device_id] = self.clock()
        try:
            while True:
                event = self._wakeup(device_id)
                event.clear()
                ready = self._take(device_id)
                if ready:
                    return ready
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return []
                if disconnected is not None and await disconnected():
                    return []
                try:
                    await asyncio.wait_for(event.wait(), min(remaining, POLL_STEP_S))
                except TimeoutError:
                    pass
        finally:
            self.last_poll[device_id] = self.clock()

    def connected(self, device_id: str) -> bool:
        """Whether a poll of the device is open or ended under ``CONNECTED_AFTER_S`` ago."""
        last = self.last_poll.get(device_id)
        return last is not None and self.clock() - last < CONNECTED_AFTER_S

    def ack(self, device_id: str, command_id: str, state: str) -> Command:
        """Record what the device did with a command it was handed; a command past its expiry is kept and marked
        late. A command no poll of this device ever took is unknown, and a second ack may only repeat the first."""
        cmd = self.records.get(command_id)
        if cmd is None or cmd.device_id != device_id or not cmd.sent:
            raise DeviceCommandError(404, "unknown or expired command")
        if state not in ACK_STATES:
            raise DeviceCommandError(400, f"state must be one of {', '.join(ACK_STATES)}")
        if cmd.ack is not None:
            if cmd.ack != state:
                raise DeviceCommandError(409, "the command was already acknowledged")
            return cmd
        cmd.ack = state
        cmd.late = self.clock() > cmd.expires
        return cmd


class AckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # the state is checked by `DeviceCommands.ack`, so a wrong one is a 400 of the channel and not of the body
    state: str


class CommandBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str
    action: str
    args: dict[str, Any] = Field(default_factory=dict)


def install_device_command_routes(app: FastAPI, d: Deps) -> None:
    svc = d.svc
    cfg = svc.cfg
    current_user = d.current_user
    remote: DeviceCommands = svc.remote

    def on() -> None:
        if not cfg.voice.enabled:
            raise HTTPException(404, VOICE_OFF)

    def paired_device(request: Request) -> str:
        device_id = svc.auth.device_id_of(getattr(request.state, "principal", None))
        if device_id is None:
            raise HTTPException(403, TV_ONLY)
        return device_id

    def fail(exc: DeviceCommandError):
        raise HTTPException(exc.status, exc.text) from exc

    @app.get("/v1/device/commands")
    async def device_commands_poll(
        request: Request,
        wait_ms: int | None = Query(None, ge=0),
        user: UserConfig = Depends(current_user),
    ):
        on()
        device_id = paired_device(request)
        wait_s = min(wait_ms or 0, cfg.voice.command_poll_max_ms) / MS_PER_S
        commands = await remote.poll(device_id, wait_s, disconnected=request.is_disconnected)
        now = remote.clock()
        resp = JSONResponse(
            {"commands": [cmd.frame(now) for cmd in commands]},
            headers={"Cache-Control": "no-store"},
        )
        return resp

    @app.post("/v1/device/commands/{command_id}/ack")
    async def device_command_ack(
        command_id: str,
        body: AckBody,
        request: Request,
        user: UserConfig = Depends(current_user),
    ):
        on()
        device_id = paired_device(request)
        try:
            remote.ack(device_id, command_id, body.state)
        except DeviceCommandError as exc:
            fail(exc)
        return {"ok": True}

    @app.post("/v1/me/command")
    async def device_command_enqueue(
        body: CommandBody,
        user: UserConfig = Depends(current_user),
    ):
        """Queue one command for a device of the caller; a briefing to an idle TV wakes it through the host's waker
        before the command is queued (`POST /v1/device/commands/{id}/ack` is the TV's answer)."""
        on()
        if not remote.owned(user.name, body.device_id):
            raise HTTPException(404, "unknown device")
        if body.action == SHOW_BRIEFING:
            try:
                args = remote.check_args(body.args)
            except DeviceCommandError as exc:
                fail(exc)
            if set(args) != {"briefing_id"}:
                raise HTTPException(400, "show_briefing takes only briefing_id")
            briefing_id = args["briefing_id"]
            if not isinstance(briefing_id, str) or not BRIEFING_ID_RE.match(briefing_id):
                raise HTTPException(400, "show_briefing needs a briefing_id")
            if svc.briefings.get(user.name, briefing_id) is None:
                raise HTTPException(404, "no such briefing")
        woken = False
        if body.action == SHOW_BRIEFING and not remote.connected(body.device_id):
            device_name = next(
                (
                    d["device"]
                    for d in svc.auth.list_devices(user.name)
                    if d["id"] == body.device_id
                ),
                "",
            )
            woken = await svc.tv_waker.wake(device_name)
        try:
            cmd = remote.enqueue(user.name, body.device_id, body.action, body.args)
        except DeviceCommandError as exc:
            fail(exc)
        return {**cmd.frame(remote.clock()), "woken": woken}
