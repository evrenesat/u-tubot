"""Playback control routes (`ai/CONTRACT.md`, "Playback control"): the resolver's dry run, `say` and the boundary candidates.

The logic is in `resolver.py`, `candidates.py` and `phrases.py`. This module checks the request, finds the video (the focus of the
device at the moment of speech, or a known `video_id`), reads the transcript through the transcript store, keeps the
boundary cache, files the voice history row and enforces the limits. The API never takes a URL.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, replace
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from ..config import Config, PlaybackConfig, UserConfig
from ..cuts import build_units, parse_chapters, transcript_hash
from ..llm import BACKGROUND
from ..screens import onset_ago_ms, onset_source
from ..transcribe import TranscribeRefused
from ..transcripts import CAPTION_MANUAL, SOURCE_ASR, Transcript, fmt_ts
from ..videoref import VIDEO_ID_RE
from ..voice import VOICE_OFF, CommandRecord, VoiceError
from . import phrases
from .candidates import Candidate, build_candidates
from .resolver import KIND_SCENE, KINDS, REASON_NO_TEXT, REASON_OK, Deps, Resolution, resolve
from .resolver import Request as ResolveRequest

MODE_DRY_RUN = "dry_run"
MODE_EXECUTE = "execute"
MODES = (MODE_DRY_RUN, MODE_EXECUTE)
TOOL_SKIP = "skip"
URL_KEYS = frozenset({"url", "href", "link", "src", "video_url", "address"})
FIELDS = frozenset(
    {
        "text",
        "video_id",
        "device",
        "position_s",
        "kind",
        "hint",
        "mode",
        "idempotency_key",
        "onset_ago_ms",
        "onset_source",
    }
)
# `say` takes the heard words only: the kind, the mode and the hint are worked out here, not asked for
SAY_FIELDS = frozenset({"text", "device", "video_id", "position_s", "onset_ago_ms", "onset_source"})
MAX_IDEMPOTENCY_CHARS = 64
MAX_POSITION_S = 1e7
REASON_NO_VIDEO = "no_video"
REASON_TIMEOUT = "timeout"
REASON_NOT_A_SKIP = "not_a_skip"
CODE_BUSY = "busy"
CODE_NO_PUSH = "no_push_channel"
NO_VIDEO_TEXT = "No video is playing on your TV, so I did not skip."
NOT_A_SKIP_TEXT = "I only know skip phrases here."
GAVE_UP_TEXT = "I ran out of time, so nothing was skipped."
NO_PUSH_TEXT = (
    "No push channel to the TV exists yet, so only the dry run works. Nothing was skipped."
)
BUSY_TEXT = "A skip is already being worked out for you. Try again in a moment."
BOUNDARY_VERSION = "1"
ALL_CANDIDATES = 100_000
OUTCOME_OK = "ok"
OUTCOME_CLARIFY = "clarify"
OUTCOME_FAILED = "failed"
OUTCOME_NONE = "none"
OUTCOME_REFUSED = "refused"
TRIGGER_PLAYBACK = {"kind": "playback"}


@dataclass
class Ask:
    text: str
    kind: str
    mode: str
    video_id: str | None
    device: str | None
    position_s: float | None
    hint: str
    idempotency_key: str | None
    onset_ago_ms: float | None
    onset_source: str


class PlaybackState:
    """Per-process limits: one resolve at a time per user, and the last transcript job per video."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.busy: set[str] = set()
        self.last_job: dict[str, float] = {}


def _bounded_text(value: Any, name: str, limit: int, *, required: bool) -> str:
    if value is None:
        if required:
            raise HTTPException(400, f"{name} is required")
        return ""
    if not isinstance(value, str):
        raise HTTPException(400, f"{name} must be a string")
    text = " ".join(value.split())
    if required and not text:
        raise HTTPException(400, f"{name} is required")
    if len(text) > limit:
        raise HTTPException(400, f"{name} is longer than {limit} characters")
    return text


def _seconds(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise HTTPException(400, f"{name} must be a number of seconds")
    if not 0 <= value <= MAX_POSITION_S:
        raise HTTPException(400, f"{name} must be from 0 to {int(MAX_POSITION_S)}")
    return float(value)


def _spoken(seconds: float, pb: PlaybackConfig) -> str:
    """The length of a fixed skip in words, from numbers only: whole minutes as minutes, the rest as seconds."""
    minutes = seconds / pb.seconds_per_minute
    if minutes >= 1 and abs(minutes - round(minutes)) < 0.01:
        whole = int(round(minutes))
        return f"{whole} minute" if whole == 1 else f"{whole} minutes"
    return f"{seconds:g} seconds"


def seconds_seek(
    seconds: float, position: float, duration: float, pb: PlaybackConfig
) -> tuple[float, bool]:
    """Where a spoken "skip N seconds" lands, and whether the video cut it short.

    Never past the end: the landing keeps `[playback] end_margin_s` before the end, as the resolver's
    does, unless that would be behind the position (then the end itself). With no length known there
    is nothing to cap against."""
    wanted = position + seconds
    if duration <= 0:
        return wanted, False
    end = duration - pb.end_margin_s
    to_s = min(wanted, end if end > position else duration)
    return to_s, to_s < wanted


def _known_fields(doc: dict[str, Any], allowed: frozenset[str]) -> None:
    """The fields a body may name: no URL by name, no field outside the list."""
    for key in doc:
        if key in URL_KEYS:
            raise HTTPException(400, "the API takes no URL: name the video by video_id")
        if key not in allowed:
            raise HTTPException(400, f"unknown field: {key}")


def _video_id_of(doc: dict[str, Any]) -> str | None:
    video_id = doc.get("video_id")
    if video_id is not None and (not isinstance(video_id, str) or not VIDEO_ID_RE.match(video_id)):
        raise HTTPException(400, "video_id must be a YouTube video id, not an address")
    return video_id


def _device_of(doc: dict[str, Any], owned: set[str]) -> str | None:
    device = doc.get("device")
    if device is not None:
        if not isinstance(device, str):
            raise HTTPException(400, "device must be a string")
        if device not in owned:
            raise HTTPException(404, "no such device")
    return device


def parse_ask(doc: dict[str, Any], pb: PlaybackConfig, owned: set[str]) -> Ask:
    """A resolve body, checked: the fields it names, their types and limits. A URL is refused by name."""
    _known_fields(doc, FIELDS)
    text = _bounded_text(doc.get("text"), "text", pb.text_max_chars, required=True)
    hint = _bounded_text(doc.get("hint"), "hint", pb.text_max_chars, required=False)
    video_id = _video_id_of(doc)
    device = _device_of(doc, owned)
    kind = doc.get("kind") or KIND_SCENE
    if not isinstance(kind, str) or kind not in KINDS:
        raise HTTPException(400, "kind must be one of " + ", ".join(KINDS))
    mode = doc.get("mode") or MODE_DRY_RUN
    if mode not in MODES:
        raise HTTPException(400, "mode must be dry_run or execute")
    key = doc.get("idempotency_key")
    if key is not None and (
        not isinstance(key, str) or not key or len(key) > MAX_IDEMPOTENCY_CHARS
    ):
        raise HTTPException(400, "idempotency_key must be a short string")
    return Ask(
        text=text,
        kind=kind,
        mode=mode,
        video_id=video_id,
        device=device,
        position_s=_seconds(doc.get("position_s"), "position_s"),
        hint=hint,
        idempotency_key=key,
        onset_ago_ms=onset_ago_ms(doc.get("onset_ago_ms")),
        onset_source=onset_source(doc.get("onset_source")),
    )


def parse_say(doc: dict[str, Any], pb: PlaybackConfig, owned: set[str]) -> Ask:
    """A `say` body: the heard words and where they were heard. The kind, the mode and the hint are not asked for."""
    _known_fields(doc, SAY_FIELDS)
    return Ask(
        text=_bounded_text(doc.get("text"), "text", pb.text_max_chars, required=True),
        kind="",
        mode=MODE_DRY_RUN,
        video_id=_video_id_of(doc),
        device=_device_of(doc, owned),
        position_s=_seconds(doc.get("position_s"), "position_s"),
        hint="",
        idempotency_key=None,
        onset_ago_ms=onset_ago_ms(doc.get("onset_ago_ms")),
        onset_source=onset_source(doc.get("onset_source")),
    )


def units_of(cfg: Config, found: Transcript) -> list:
    if not found.segments:
        return []
    rolling = found.source != SOURCE_ASR and found.caption_kind != CAPTION_MANUAL
    return build_units(found.segments, cfg.cuts, rolling=rolling)


def source_sha(cfg: Config, found: Transcript, chapters: list[tuple[float, str]]) -> str:
    """The identity of what the candidates were built from: the transcript, the chapters and the thresholds."""
    blob = json.dumps(
        {
            "v": BOUNDARY_VERSION,
            "source": found.source,
            "caption_kind": found.caption_kind,
            "text": hashlib.sha256(found.text.encode()).hexdigest(),
            "segments": transcript_hash(found.segments or []),
            "words": hashlib.sha256(json.dumps(found.words or []).encode()).hexdigest(),
            "chapters": chapters,
            "cfg": cfg.playback.model_dump(),
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def candidate_doc(cand: Candidate) -> dict[str, Any]:
    return {
        "time_s": cand.time_s,
        "kind": cand.kind,
        "strength": cand.strength,
        "detail": cand.detail,
    }


def outcome_of(res: Resolution) -> str:
    if res.gave_up:
        return OUTCOME_FAILED
    if not res.actions:
        return OUTCOME_NONE
    return OUTCOME_OK if res.reason_code == REASON_OK else OUTCOME_CLARIFY


def install_playback_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    cfg: Config = svc.cfg
    limits = PlaybackState()
    svc.playback = limits

    def on() -> None:
        if not cfg.voice.enabled:
            raise HTTPException(404, VOICE_OFF)

    def device_of(request: Request) -> str | None:
        principal = getattr(request.state, "principal", None)
        return svc.auth.device_id_of(principal)

    def owned_devices(user: UserConfig) -> set[str]:
        return {dev["id"] for dev in svc.auth.list_devices(user.name)}

    def file_history(
        user: str, device: str | None, heard: str, args: dict[str, Any], outcome: str, ms: int
    ) -> None:
        """One voice history row per call; the heard text is cut to the history's own limit."""
        try:
            svc.voice.add_command(
                user,
                device,
                CommandRecord(
                    text=heard[: cfg.voice.max_text_chars],
                    tool=TOOL_SKIP,
                    args=args,
                    outcome=outcome,
                    marks={"resolve_ms": float(ms)},
                ),
            )
        except VoiceError:
            return

    async def body_of(request: Request) -> dict[str, Any]:
        cap = cfg.playback.resolve_body_max_bytes
        raw = await request.body()
        if len(raw) > cap:
            raise HTTPException(413, f"body is larger than {cap} bytes")
        try:
            doc = json.loads(raw or b"{}")
        except ValueError:
            raise HTTPException(400, "body must be JSON") from None
        if not isinstance(doc, dict):
            raise HTTPException(400, "body must be a JSON object")
        return doc

    def focus_at_speech(ask: Ask, user: UserConfig) -> tuple[str | None, float, float]:
        """(video, position, duration) at speech start: the TV's video at that moment, or the named video."""
        found = None
        if ask.onset_ago_ms is not None:
            found = svc.screens.onset_state(
                user.name, ask.device, ask.onset_ago_ms, ask.onset_source
            )
        if found is not None:
            screen = found[0].state or {}
        else:
            screen = svc.screens.state_at(user.name, ask.device, svc.screens.clock()).state or {}
        tv_video = screen.get("video_id") if screen.get("screen") == "player" else None
        if tv_video is None:
            tv_video = (screen.get("focused") or {}).get("video_id")
        video = ask.video_id or tv_video
        if video is None:
            return None, 0.0, 0.0
        on_tv = video == tv_video
        if ask.position_s is not None:
            position = ask.position_s
        else:
            position = float(screen.get("position_s") or 0.0) if on_tv else 0.0
        duration = float(screen.get("duration_s") or 0.0) if on_tv else 0.0
        return video, position, duration

    def start_transcript_job(user: UserConfig, video: str) -> None:
        now = limits.clock()
        last = limits.last_job.get(video)
        if last is not None and now - last < cfg.playback.no_text_job_cooldown_s:
            return
        limits.last_job[video] = now
        try:
            svc.transcription.request(
                user.name, video, None, priority=BACKGROUND, trigger=TRIGGER_PLAYBACK
            )
        except TranscribeRefused:
            return

    def duration_of(video: str, duration: float) -> float:
        """The length of the video: what the screen said, or the stored transcript meta when the video
        is not the one on the TV (then the screen knows nothing about it)."""
        if duration > 0:
            return duration
        meta = svc.transcripts.cached_meta(video) or {}
        return float(meta.get("duration_s") or 0.0)

    async def resolve_for(
        ask: Ask, user: UserConfig, video: str, position: float, duration: float
    ) -> Resolution:
        found = svc.transcripts.cached(video)
        meta = svc.transcripts.cached_meta(video) or {}
        duration = duration_of(video, duration)
        if found is None:
            start_transcript_job(user, video)
        request = ResolveRequest(
            text=ask.text,
            kind=ask.kind,
            onset_s=position,
            duration_s=duration,
            hint=ask.hint,
            units=units_of(cfg, found) if found is not None else [],
            words=(found.words or []) if found is not None else [],
            chapters=parse_chapters(meta.get("description")),
        )
        deps = Deps(cfg=cfg, llm=svc.llm)
        try:
            return await asyncio.wait_for(
                resolve(request, deps), timeout=cfg.playback.resolve_timeout_s
            )
        except TimeoutError:
            return Resolution(explanation=GAVE_UP_TEXT, gave_up=True, reason_code=REASON_TIMEOUT)

    def finish(
        ask: Ask,
        user: UserConfig,
        device: str | None,
        started: float,
        res: Resolution,
        video: str | None,
        position: float,
        phrase: str | None,
    ) -> JSONResponse:
        """One answer and its history row: the Resolution, what was heard and where, and the phrase."""
        ms = round((time.monotonic() - started) * 1000)
        args: dict[str, Any] = {
            "kind": ask.kind,
            "mode": ask.mode,
            "reason": res.reason_code,
            "video_id": video or "",
        }
        if phrase is not None:
            args["phrase"] = phrase
        file_history(user.name, device, ask.text, args, outcome_of(res), ms)
        payload: dict[str, Any] = {
            "mode": ask.mode,
            "heard": ask.text,
            "video_id": video,
            "position_s": round(position, 3),
            **res.to_dict(),
            "latency_ms": ms,
        }
        if phrase is not None:
            payload["phrase"] = phrase
        if ask.idempotency_key is not None:
            payload["idempotency_key"] = ask.idempotency_key
        return JSONResponse(payload, headers={"Cache-Control": "no-store"})

    async def answer(
        ask: Ask, user: UserConfig, device: str | None, started: float, phrase: str | None = None
    ) -> JSONResponse:
        """The resolver's dry run: the two 409s, then the Resolution of what was heard."""
        args: dict[str, Any] = {"kind": ask.kind, "mode": ask.mode}
        if phrase is not None:
            args["phrase"] = phrase

        def elapsed() -> int:
            return round((time.monotonic() - started) * 1000)

        if ask.mode == MODE_EXECUTE:
            file_history(
                user.name,
                device,
                ask.text,
                {**args, "reason": CODE_NO_PUSH},
                OUTCOME_REFUSED,
                elapsed(),
            )
            return JSONResponse({"error": NO_PUSH_TEXT, "code": CODE_NO_PUSH}, status_code=409)
        if user.name in limits.busy:
            file_history(
                user.name,
                device,
                ask.text,
                {**args, "reason": CODE_BUSY},
                OUTCOME_REFUSED,
                elapsed(),
            )
            return JSONResponse({"error": BUSY_TEXT, "code": CODE_BUSY}, status_code=409)
        limits.busy.add(user.name)
        try:
            video, position, duration = focus_at_speech(ask, user)
            if video is None:
                res = Resolution(explanation=NO_VIDEO_TEXT, reason_code=REASON_NO_VIDEO)
            else:
                res = await resolve_for(ask, user, video, position, duration)
        finally:
            limits.busy.discard(user.name)
        return finish(ask, user, device, started, res, video, position, phrase)

    @app.post("/v1/me/playback/resolve")
    async def playback_resolve(request: Request, user: UserConfig = Depends(current_user)):
        on()
        started = time.monotonic()
        svc.limiter.check(f"voice:{user.name}", cfg.voice.commands_per_min)
        doc = await body_of(request)
        ask = parse_ask(doc, cfg.playback, owned_devices(user))
        return await answer(ask, user, device_of(request), started)

    @app.post("/v1/me/playback/say")
    async def playback_say(request: Request, user: UserConfig = Depends(current_user)):
        """The heard words in, one action out: a fixed phrase needs no model, a kind goes to the resolver."""
        on()
        started = time.monotonic()
        svc.limiter.check(f"voice:{user.name}", cfg.voice.commands_per_min)
        doc = await body_of(request)
        ask = parse_say(doc, cfg.playback, owned_devices(user))
        device = device_of(request)
        phrase = phrases.parse(ask.text, cfg.playback)
        if phrase is None:
            res = Resolution(explanation=NOT_A_SKIP_TEXT, reason_code=REASON_NOT_A_SKIP)
            return finish(ask, user, device, started, res, None, 0.0, None)
        if phrase.seconds is not None:
            video, position, duration = focus_at_speech(ask, user)
            if video is None:
                res = Resolution(explanation=NO_VIDEO_TEXT, reason_code=REASON_NO_VIDEO)
                return finish(ask, user, device, started, res, None, 0.0, phrases.KIND_SECONDS)
            to_s, cut = seconds_seek(
                phrase.seconds, position, duration_of(video, duration), cfg.playback
            )
            explanation = f"Skipped {_spoken(phrase.seconds, cfg.playback)}, to {fmt_ts(to_s)}."
            if cut:
                explanation += f" The video ends at {fmt_ts(to_s)}."
            res = Resolution(
                actions=[{"tool": "seek", "args": {"to_s": round(to_s, 2)}}],
                explanation=explanation,
                confidence=1.0,
                reason_code=REASON_OK,
            )
            return finish(ask, user, device, started, res, video, position, phrases.KIND_SECONDS)
        return await answer(
            replace(ask, kind=phrase.kind), user, device, started, phrase=phrase.kind
        )

    def boundary_list(user: UserConfig, video: str) -> tuple[list[dict[str, Any]], str, bool]:
        """Every candidate of the video's transcript; cached by the transcript's identity. (list, reason, cached)."""
        found = svc.transcripts.cached(video)
        if found is None:
            return [], REASON_NO_TEXT, False
        units = units_of(cfg, found)
        if not units and not found.words:
            return [], REASON_NO_TEXT, False
        meta = svc.transcripts.cached_meta(video) or {}
        chapters = parse_chapters(meta.get("description"))
        sha = source_sha(cfg, found, chapters)
        row = svc.db.one(
            "SELECT source_sha, candidates_json FROM playback_boundaries WHERE video_id=?", [video]
        )
        if row is not None and row["source_sha"] == sha:
            return json.loads(row["candidates_json"]), REASON_OK, True
        end = max([u.end for u in units] + [t for t, _w in (found.words or [])] + [0.0]) + 1.0
        cands = build_candidates(
            units,
            words=found.words,
            chapters=chapters,
            onset_s=0.0,
            cfg=cfg.playback.model_copy(update={"max_candidates": ALL_CANDIDATES}),
            horizon_s=end,
        )
        listed = [candidate_doc(c) for c in cands]
        svc.db.execute(
            "INSERT INTO playback_boundaries(video_id,source_sha,computed_at,candidates_json) VALUES(?,?,?,?)"
            " ON CONFLICT(video_id) DO UPDATE SET source_sha=excluded.source_sha,"
            " computed_at=excluded.computed_at, candidates_json=excluded.candidates_json",
            [video, sha, time.time(), json.dumps(listed)],
        )
        return listed, REASON_OK, False

    @app.get("/v1/me/playback/boundaries")
    async def playback_boundaries(
        video_id: str = Query(..., max_length=11),
        from_s: float = Query(0.0, ge=0, le=MAX_POSITION_S),
        to_s: float = Query(..., ge=0, le=MAX_POSITION_S),
        user: UserConfig = Depends(current_user),
    ):
        on()
        if not VIDEO_ID_RE.match(video_id):
            raise HTTPException(400, "video_id must be a YouTube video id, not an address")
        if to_s <= from_s:
            raise HTTPException(400, "to_s must be after from_s")
        span_max = cfg.playback.boundaries_span_max_s
        if to_s - from_s > span_max:
            raise HTTPException(400, f"the span is longer than {int(span_max)} seconds")
        listed, reason, cached = boundary_list(user, video_id)
        inside = [c for c in listed if from_s < c["time_s"] <= to_s]
        cap = cfg.playback.boundaries_max
        return {
            "video_id": video_id,
            "from_s": from_s,
            "to_s": to_s,
            "reason_code": reason,
            "cached": cached,
            "truncated": len(inside) > cap,
            "candidates": inside[:cap],
        }
