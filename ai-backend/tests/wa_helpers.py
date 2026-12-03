"""Helpers of the watch-along tests: a clock, a scripted model, a scripted TV and a fake voice. No real service is touched."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from tests.test_voice_api import as_device, pair_device
from utubot.llm import BACKGROUND, Measured

VIDEO = "abcdefghijk"
JPEG = b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9"
MARKER = "ZEBRAFUTURE"
LOW = json.dumps(
    {
        "interest": 0.2,
        "say": "Hmm, interesting.",
        "note": "meh",
        "research": None,
        "fact_check": None,
    }
)
HIGH = json.dumps(
    {
        "interest": 0.99,
        "say": "That is a bold claim about bridges.",
        "note": "claim",
        "research": None,
        "fact_check": None,
    }
)
PURPOSES = (
    ("Decide whether to say something now", "decision"),
    ("The viewer asks you", "answer"),
    ("A web check came back", "rewrite"),
    ("You write notes about one stretch", "digest"),
    ("You compress the earlier part", "compact"),
    ("You describe one picture", "frame"),
    ("Reply with one word: ok", "prime"),
    ("Reply with the single word: ok", "probe"),
)


class WaClock:
    def __init__(self, start: float = 1_800_000_000.0):
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def text_of(messages: list[dict[str, Any]]) -> str:
    out = []
    for m in messages:
        c = m["content"]
        out.append(c if isinstance(c, str) else " ".join(p.get("text", "") for p in c))
    return "\n".join(out)


@dataclass
class Call:
    messages: list[dict[str, Any]]
    model: str | None
    priority: int
    feature: str | None
    session_id: str | None
    max_tokens: int | None
    purpose: str
    text: str = ""


@dataclass
class Script:
    """Stands in for `LLMClient.stream_complete`: records every call and answers by purpose."""

    calls: list[Call] = field(default_factory=list)
    replies: dict[str, Any] = field(default_factory=dict)
    ttft: dict[str, int | None] = field(default_factory=dict)
    ttft_seq: dict[str, list[int | None]] = field(default_factory=dict)
    cached: dict[str, int] = field(default_factory=dict)
    queue_ms: int = 5
    total_ms: int = 400
    error: Callable[[Call], Exception | None] | None = None

    def install(self, monkeypatch, env) -> Script:
        monkeypatch.setattr(env.svc.llm, "stream_complete", self.complete)
        return self

    def of(self, purpose: str) -> list[Call]:
        return [c for c in self.calls if c.purpose == purpose]

    def reply_for(self, call: Call) -> str:
        reply = self.replies.get(call.purpose)
        if callable(reply):
            reply = reply(call)
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if reply is None:
            reply = {
                "decision": LOW,
                "answer": json.dumps({"say": "Here is what I know so far.", "research": None}),
                "rewrite": json.dumps({"say": "A check says it holds up."}),
                "digest": json.dumps(
                    {
                        "summary": "A stretch about bridges.",
                        "facts": ["A bridge was opened."],
                        "key_moments": [],
                    }
                ),
                "compact": json.dumps({"summary": "Earlier they talked about bridges."}),
                "frame": "A presenter stands next to a model bridge.",
                "prime": "ok",
                "probe": "ok",
            }.get(call.purpose, "ok")
        return reply

    async def complete(
        self,
        task,
        messages,
        *,
        model=None,
        max_tokens=None,
        priority=BACKGROUND,
        deadline_s=None,
        klass=None,
        feature=None,
        session_id=None,
        json_mode=False,
    ) -> Measured:
        body = text_of(messages)
        purpose = next((p for mark, p in PURPOSES if mark in body), "other")
        call = Call(messages, model, priority, feature, session_id, max_tokens, purpose, body)
        self.calls.append(call)
        if self.error is not None and (exc := self.error(call)) is not None:
            raise exc
        alias = model or task.model
        seq = self.ttft_seq.get(alias)
        ttft = seq.pop(0) if seq else self.ttft.get(alias, 100)
        return Measured(
            self.reply_for(call),
            alias,
            ttft,
            self.total_ms,
            self.queue_ms,
            max(1, len(body) // 4),
            self.cached.get(alias, 0),
            20,
        )


class FakeVoice:
    """A `VoiceEngine` that makes a tiny MP3-looking blob and remembers what it was asked."""

    def __init__(self, on: bool = True):
        self.on = on
        self.spoken: list[tuple[str, str]] = []
        self.fail = False

    def voices(self) -> list[str]:
        return ["Bella", "Jasper", "Luna", "Bruno", "Rosie", "Hugo", "Kiki", "Leo"]

    def available(self) -> bool:
        return self.on

    async def speak(self, text: str, voice: str, language: str) -> bytes:
        if self.fail:
            raise RuntimeError("down")
        self.spoken.append((text, voice))
        return b"MP3[" + text.encode() + b"]"


def segments_of(
    lines: list[tuple[float, float, str]],
) -> tuple[str, list[tuple[float, float, str]]]:
    return " ".join(t for _, _, t in lines), lines


def captions(env, video_id: str, lines: list[tuple[float, float, str]]) -> None:
    text, segs = segments_of(lines)
    env.svc.transcripts.store_client_captions(video_id, text, "en", "auto", segments=segs)


def talk(
    start: float, n: int = 40, step: float = 6.0, length: float = 3.0, prefix: str = "line"
) -> list[tuple[float, float, str]]:
    """`n` spoken lines `step` seconds apart, each `length` long (so there are gaps between them)."""
    return [
        (start + i * step, start + i * step + length, f"{prefix} {i} " + "words " * 6)
        for i in range(n)
    ]


class Stage:
    """The wired watch-along service of a test: a clock, a scripted model and a scripted TV."""

    def __init__(self, env, monkeypatch, clock: WaClock):
        self.env = env
        self.wa = env.svc.watchalong
        self.clock = clock
        self.script = Script().install(monkeypatch, env)
        self.voice = FakeVoice()
        self.wa.deps.voice = self.voice

        async def local(alias):
            return "cloud" if "cloud" in alias else "local"

        self.wa.deps.engine.class_of = local
        self.wa.set_clock(clock)
        env.svc.screens.clock = clock
        self.tv_client = None
        self.frames: list[float] = []

        async def frame(state, *, exact=False):
            self.frames.append(state["position_s"])
            return JPEG

        monkeypatch.setattr(env.svc.screen_frames, "frame", frame)
        self.wa.deps.frames = env.svc.screen_frames

    async def tv(
        self,
        video: str = VIDEO,
        position: float = 0.0,
        paused: bool = False,
        title: str = "A video",
        duration: float = 600.0,
        film: dict[str, Any] | None = None,
    ) -> int:
        if self.tv_client is None:
            self.device_id, token = await pair_device(self.env)
            self.tv_client = as_device(self.env, token)
        state = {
            "screen": "player",
            "video_id": video,
            "title": title,
            "position_s": position,
            "duration_s": duration,
            "paused": paused,
        }
        if film is not None:
            state = {
                "screen": "film",
                "film": film,
                "position_s": position,
                "duration_s": duration,
                "paused": paused,
            }
        res = await self.tv_client.post("/v1/device/screen", json=state)
        assert res.status_code in (200, 202, 204), res.text
        self.duration = duration
        return position

    async def start(self, persona: str = "mira", **body) -> dict[str, Any]:
        res = await self.env.client.post("/v1/me/watch", json={"persona": persona, **body})
        assert res.status_code == 201, res.text
        return res.json()

    async def play(self, to: float, *, step: float = 5.0, start: float | None = None, **kw) -> None:
        """Play from where the TV is to `to`, posting a position every `step` seconds and ticking after each."""
        position = self.current if start is None else start
        kw.setdefault("duration", self.duration)
        while position < to:
            position = min(to, position + step)
            self.clock.advance(step)
            await self.tv(position=position, **kw)
            self.current = position
            await self.wa.tick_all()
            await self.wa.settle()

    current = 0.0
    duration = 600.0

    async def events(self, after: int = 0):
        res = await self.env.client.get("/v1/me/watch/events", params={"after": after})
        assert res.status_code == 200, res.text
        return res.json()

    def session(self):
        return self.wa.session_of("owner")


def parse_json_calls(script: Script, purpose: str) -> list[Any]:
    return [c for c in script.calls if c.purpose == purpose]


def has_marker(call: Call) -> bool:
    return MARKER in call.text


def now() -> float:
    return time.time()


@pytest.fixture
def cfg(cfg):
    """The shared test config with watch along on, the loop asleep (tests tick by hand) and quick polls."""
    cfg.watchalong.enabled = True
    cfg.watchalong.tick_s = 3600
    cfg.watchalong.research_poll_s = 0.01
    cfg.watchalong.decision_min_new_chars = 20
    cfg.watchalong.decision_interval_s = 10
    cfg.watchalong.speech_wait_s = 0
    cfg.watchalong.poll_idle_end_s = 10**7
    cfg.watchalong.client_captions_wait_s = 0.01
    return cfg


@pytest.fixture
def stage(env, monkeypatch):
    return Stage(env, monkeypatch, WaClock())
