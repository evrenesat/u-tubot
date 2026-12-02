"""What the owner's TV shows: the latest state per device, a frame of it, and durable asks about it.

A paired TV reports its screen (`POST /v1/device/screen`); the owner reads the latest state, long-polled (`GET /v1/me/screen`),
gets a JPEG of what is on screen (`GET /v1/me/screen/frame`) and asks about it as a task the backend answers in the background
(`POST /v1/me/screen/ask`). See `ai/CONTRACT.md` ("Screen state, frame and asks").

YouTube is reached only inside `YoutubeGate.run` (the stream lookup); a film address is fetched like a film download
(`guarded_get`: pinned address, every redirect checked) into a bounded local file that ffmpeg reads, never the address itself.
Stream addresses never reach a log line or an error message.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import stat
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import httpx
import yt_dlp
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from .config import SCREEN_AGO_MAX_MS, Config, UserConfig
from .db import Database
from .llm import BACKGROUND, INTERACTIVE
from .prompts import TASK_SUMMARY
from .secretstore import SecretsUnavailable
from .urlguard import UrlRejected, guarded_get, system_resolver
from .userproviders import UserProvider, bind_call, unbind_call
from .videoref import VIDEO_ID_RE
from .watch import ffmpeg
from .youtube import CLASS_MEDIA, YoutubeError, YoutubeGate, classify_failure

log = logging.getLogger("utubot.screens")

SCREENS = ("browse", "search", "channel", "player", "film", "settings", "other", "away")
AWAY = "away"
PLAYING_SCREENS = ("player", "film")
SPEED_MIN, SPEED_MAX = 0.1, 4.0
DEFAULT_SPEED = 1.0
MS_PER_S = 1000.0
KIND_EXACT, KIND_STALE, KIND_LATEST, KIND_NONE = "exact", "stale", "latest", "none"
TIMING_KEYS = ("changed_ago_ms", "sampled_ago_ms")
ONSET_SOURCES = ("wake", "tap", "typed", "page", "voice")
ABOUT_TEXT_MAX = 120
TV_TITLE_MAX = 80
# a TV counts as active while its newest report is at most this many heartbeats old
ACTIVE_HEARTBEATS = 2
TV_SCREEN_TITLES = {
    "browse": "Menu",
    "search": "Search",
    "channel": "Channel",
    "settings": "Settings",
    "other": "In the app",
    AWAY: "Not in the app",
}
ONSET_KEY = "_onset"
VISIBLE_MAX = 30
TEXT_MAX_CHARS = 300
URL_MAX_CHARS = 4000
ID_MAX_CHARS = 200
SECONDS_MAX = 10**10
HTTP_OK = 200
DOWNLOAD_CHUNK_BYTES = 256 * 1024
PLAYLIST_SUFFIXES = (".m3u8", ".mpd")
PLAYLIST_TYPE_MARKERS = ("mpegurl", "dash+xml")
PLAYLIST_SIGNATURES = (b"#EXTM3U", b"<MPD", b"<?xml")
SNIFF_BYTES = 512
LOCAL_PROTOCOLS = "file"
REMOTE_PROTOCOLS = "http,https,tcp,tls,crypto"
LOCAL_FORMATS = "mov,matroska,mpegts,avi"
FILM_SCRATCH_NAME = "screen-films"
FILM_SCRATCH_MODE = 0o700
FILM_FILE_SUFFIX = ".bin"
FILM_PART_SUFFIX = ".part"
LONG_POLL_STEP_S = 0.2
SECONDS_PER_DAY = 86400
THUMBNAIL_URL = "https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
WATCH_URL = "https://www.youtube.com/watch?v={}"
YOUTUBE_FORMAT = "bv*[height<=720]/bv*/b"
JPEG_QUALITY = "4"
FFMPEG_THREADS = 1
FRAME_ROUTE = "/v1/me/screen/frame?device={device}"
ASK_QUEUED, ASK_WORKING, ASK_DONE, ASK_FAILED = "queued", "working", "done", "failed"
ASK_PENDING = "pending"
ASK_POLL_S = 0.5
WHAT_IS_ON_SCREEN = "What am I seeing? Say what is on the screen, who or what it shows, and give one useful fact about it."
ASK_SCREEN_SYSTEM = (
    "You answer a question about what is on a TV screen. The screen state is JSON: the screen, its title, the card in focus"
    " and the cards visible. Use only that state and say so when it does not tell. Be direct, at most 4 sentences."
    " Reply in plain Markdown."
)
NO_PICTURE = "nothing on the screen has a picture"
FRAME_FAILED = "the frame could not be grabbed"
NOT_OFFLINE = "the frame is not available offline"
ASK_TOO_LONG = "the answer took too long"
ASK_FAILED_TEXT = "the answer could not be made"
YOUTUBE_DOWN = "YouTube could not be reached just now"
ASK_KEEP_DAYS_STATES = (ASK_DONE, ASK_FAILED)


class ScreenRefused(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class FrameUnavailable(RuntimeError):
    """No picture of this screen; the message is fixed and safe to show."""


def _text(value: Any, limit: int = TEXT_MAX_CHARS) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit:
        raise ScreenRefused(400, "a text field is not a short string")
    return value


def _video_id(value: Any) -> str | None:
    text = _text(value, 32)
    if text is not None and not VIDEO_ID_RE.match(text):
        raise ScreenRefused(400, "invalid video id")
    return text


def _seconds(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not (0 <= value <= SECONDS_MAX)
        or not math.isfinite(value)
    ):
        raise ScreenRefused(400, f"{name} must be a number of seconds")
    return float(value)


def _speed(value: Any) -> float | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or not (SPEED_MIN <= value <= SPEED_MAX)
    ):
        raise ScreenRefused(400, f"speed must be a number from {SPEED_MIN} to {SPEED_MAX}")
    return float(value)


def _ago_ms(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value < 0
    ):
        raise ScreenRefused(400, f"{name} must be a number of milliseconds, 0 or more")
    # a heartbeat long after the last change is real: clamp it, never refuse the report
    return float(min(value, SCREEN_AGO_MAX_MS))


def onset_ago_ms(value: Any) -> float | None:
    """The phone's `onset_ago_ms` when it is usable; a missing, negative, huge or odd value is ignored (no onset)."""
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or not (0 <= value <= SCREEN_AGO_MAX_MS)
    ):
        return None
    return float(value)


def onset_source(value: Any) -> str:
    return value if isinstance(value, str) and value in ONSET_SOURCES else "page"


def validate_state(doc: Any) -> dict[str, Any]:
    """The state as stored: the known keys only, bounded fields, the screen from the closed list."""
    if not isinstance(doc, dict):
        raise ScreenRefused(400, "the screen state must be a JSON object")
    screen = doc.get("screen")
    if screen not in SCREENS:
        raise ScreenRefused(400, "screen must be one of " + ", ".join(SCREENS))
    out: dict[str, Any] = {
        "screen": screen,
        "speed": _speed(doc.get("speed")),
        "changed_ago_ms": _ago_ms(doc.get("changed_ago_ms"), "changed_ago_ms"),
        "sampled_ago_ms": _ago_ms(doc.get("sampled_ago_ms"), "sampled_ago_ms"),
        "title": _text(doc.get("title")),
        "video_id": _video_id(doc.get("video_id")),
        "position_s": _seconds(doc.get("position_s"), "position_s"),
        "duration_s": _seconds(doc.get("duration_s"), "duration_s"),
        "query": _text(doc.get("query")),
        "at": _seconds(doc.get("at"), "at"),
    }
    film = doc.get("film")
    if film is not None:
        if not isinstance(film, dict):
            raise ScreenRefused(400, "film must be an object")
        out["film"] = {
            "id": _text(film.get("id"), ID_MAX_CHARS),
            "name": _text(film.get("name")),
            "stream_url": _text(film.get("stream_url"), URL_MAX_CHARS),
        }
    paused = doc.get("paused")
    if paused is not None and not isinstance(paused, bool):
        raise ScreenRefused(400, "paused must be true or false")
    out["paused"] = paused
    focused = doc.get("focused")
    if focused is not None:
        if not isinstance(focused, dict):
            raise ScreenRefused(400, "focused must be an object")
        out["focused"] = {
            "video_id": _video_id(focused.get("video_id")),
            "title": _text(focused.get("title")),
            "thumbnail": _text(focused.get("thumbnail"), URL_MAX_CHARS),
        }
    visible = doc.get("visible")
    if visible is not None:
        if not isinstance(visible, list) or len(visible) > VISIBLE_MAX:
            raise ScreenRefused(400, f"visible is a list of at most {VISIBLE_MAX} cards")
        out["visible"] = []
        for card in visible:
            if not isinstance(card, dict):
                raise ScreenRefused(400, "a visible card is an object")
            out["visible"].append(
                {"video_id": _video_id(card.get("video_id")), "title": _text(card.get("title"))}
            )
    return {k: v for k, v in out.items() if v is not None}


class Resolved(NamedTuple):
    """The screen at one moment: `kind` is exact, stale (the TV may have left the app), latest (nothing was known at that
    moment, so the newest state stands in) or none (nothing reported at all)."""

    state: dict[str, Any]
    rev: int | None
    kind: str
    age_s: float | None
    device: str | None
    extrapolated_s: float


def digest(state: dict[str, Any]) -> str:
    """One line saying what the screen was, or an empty string when nothing is known (never a guess)."""
    if not state:
        return ""
    screen = state.get("screen")
    if screen == AWAY:
        return "The TV was not showing the app"
    film = state.get("film") or {}
    paused = " (paused)" if state.get("paused") else ""
    if screen == "film" and (film.get("name") or film.get("id")):
        name = film.get("name") or film.get("id")
        return f'Film "{name}" at {clock_text(state.get("position_s"))}{paused}'
    if screen == "player" and state.get("title"):
        return f'Video "{state["title"]}" at {clock_text(state.get("position_s"))}{paused}'
    head = str(screen or "screen").capitalize()
    focused = (state.get("focused") or {}).get("title")
    count = len(state.get("visible") or [])
    text = head
    if focused:
        text += f" - focused: {focused}"
    if count:
        text += f" ({count} cards visible)"
    return text[:ABOUT_TEXT_MAX]


def tv_title(state: dict[str, Any]) -> str:
    """A short summary of what a TV shows for the TV list: the video or film title, "Menu", "Settings"."""
    screen = state.get("screen")
    film = state.get("film") or {}
    if screen == "film":
        title = film.get("name") or state.get("title") or "Film"
    elif screen == "player":
        title = state.get("title") or "Video"
    elif screen == "search" and state.get("query"):
        title = f"Search: {state['query']}"
    elif screen == "channel" and state.get("title"):
        title = state["title"]
    else:
        title = TV_SCREEN_TITLES.get(screen, "In the app")
    title = " ".join(str(title).split())
    return title if len(title) <= TV_TITLE_MAX else title[: TV_TITLE_MAX - 1].rstrip() + "\u2026"


def about_of(state: dict[str, Any]) -> dict[str, Any] | None:
    """What the answer is about, for the page: the digest of the screen at speech start. None when nothing is known."""
    text = digest(state)
    if not text:
        return None
    onset = state.get(ONSET_KEY) or {}
    return {
        "text": text,
        "kind": onset.get("kind"),
        "onset_at": onset.get("onset_at"),
        "position_s": state.get("position_s"),
        "device": onset.get("device"),
    }


def _screen_identity(state: dict[str, Any]) -> dict[str, Any]:
    """What the TV shows, without the playback position (it moves on every heartbeat of a playing TV)."""
    return {k: v for k, v in state.items() if k != "position_s"}


class ScreenStore:
    """The latest state per device (one row, overwritten) and the screen history: full rows bounded by age and bytes."""

    def __init__(self, cfg: Config, db: Database, clock=time.time):
        self.cfg, self.db, self.clock = cfg, db, clock

    def save(self, user: str, device_id: str, state: dict[str, Any]) -> int:
        state = dict(state)
        changed_ago = state.pop("changed_ago_ms", None)
        sampled_ago = state.pop("sampled_ago_ms", None)
        body = json.dumps(state, separators=(",", ":"), ensure_ascii=False)
        if len(body.encode()) > self.cfg.screens.max_state_bytes:
            raise ScreenRefused(413, "the screen state is too large")
        sc = self.cfg.screens
        now = self.clock()
        changed_at = now - (
            changed_ago / MS_PER_S if changed_ago is not None else sc.send_delay_default_s
        )
        sampled_at = now - (sampled_ago / MS_PER_S if sampled_ago is not None else 0.0)
        row = self.db.one(
            "SELECT rev, body, changed_at FROM screen_state WHERE device_id=?", [device_id]
        )
        rev = (int(row["rev"]) if row else 0) + 1
        if row is None or _screen_identity(json.loads(row["body"])) != _screen_identity(state):
            last_change = changed_at
        else:
            last_change = float(row["changed_at"]) if row["changed_at"] is not None else changed_at
        self.db.execute(
            "INSERT INTO screen_state(device_id,user,rev,received_at,body,changed_at) VALUES(?,?,?,?,?,?)"
            " ON CONFLICT(device_id) DO UPDATE SET user=excluded.user, rev=excluded.rev,"
            " received_at=excluded.received_at, body=excluded.body, changed_at=excluded.changed_at",
            [device_id, user, rev, now, body, last_change],
        )
        self.db.execute(
            "INSERT INTO screen_history(device_id,user,rev,received_at,body,changed_at,sampled_at)"
            " VALUES(?,?,?,?,?,?,?)",
            [device_id, user, rev, now, body, changed_at, sampled_at],
        )
        self._prune(device_id, now)
        return rev

    def prune_old(self) -> None:
        """Rows older than the age bound go, for every device (a TV that went quiet never inserts again)."""
        self.db.execute(
            "DELETE FROM screen_history WHERE received_at < ?",
            [self.clock() - self.cfg.screens.history_keep_s],
        )

    async def prune_loop(self) -> None:
        while True:
            try:
                self.prune_old()
            except Exception:
                log.exception("the screen history could not be pruned")
            await asyncio.sleep(self.cfg.screens.prune_interval_s)

    def _prune(self, device_id: str, now: float) -> None:
        """By age, then by bytes (the body text only: the row's other columns are small and fixed)."""
        sc = self.cfg.screens
        self.db.execute(
            "DELETE FROM screen_history WHERE device_id=? AND received_at < ?",
            [device_id, now - sc.history_keep_s],
        )
        self.db.execute(
            "DELETE FROM screen_history WHERE device_id=? AND id IN ("
            " SELECT id FROM (SELECT id, SUM(LENGTH(CAST(body AS BLOB))) OVER (ORDER BY id DESC) AS run"
            "  FROM screen_history WHERE device_id=?) WHERE run > ?"
            " ) AND id < (SELECT MAX(id) FROM screen_history WHERE device_id=?)",
            [device_id, device_id, sc.history_keep_bytes, device_id],
        )

    def state_at(self, user: str, device: str | None, t: float) -> Resolved:
        """The screen of a device at server time `t`: the newest row changed at or before `t` (plus a small slack),
        its playback position moved on to `t` at the reported speed, and honestly marked when old or missing."""
        sc = self.cfg.screens
        now = self.clock()
        if device is None:
            newest = self.latest(user)
            device = newest["device"] if newest else None
        if device is None:
            return Resolved({}, None, KIND_NONE, None, None, 0.0)
        limit = min(t + sc.resolve_slack_s, now)
        newest = self.db.one(
            "SELECT MAX(changed_at) AS at FROM screen_history WHERE user=? AND device_id=?"
            " AND changed_at<=? AND received_at<=?",
            [user, device, limit, now],
        )
        if newest is None or newest["at"] is None:
            fallback = self.latest(user, device)
            if fallback is None:
                return Resolved({}, None, KIND_NONE, None, device, 0.0)
            return Resolved(
                fallback["state"], fallback["rev"], KIND_LATEST, fallback["age_s"], device, 0.0
            )
        # Heartbeats of one unchanged stretch share (nearly) one change time: of those, the report sampled
        # closest to `t` wins (the last one at or before it, else the first after it).
        stretch = self.db.all(
            "SELECT rev,received_at,sampled_at,body FROM screen_history WHERE user=? AND device_id=?"
            " AND changed_at>=? AND changed_at<=? AND received_at<=? ORDER BY sampled_at, id",
            [user, device, float(newest["at"]) - sc.same_change_s, limit, now],
        )

        def sampled(r) -> float:
            return float(r["sampled_at"] if r["sampled_at"] is not None else r["received_at"])

        before = [r for r in stretch if sampled(r) <= t]
        row = before[-1] if before else stretch[0]
        state = json.loads(row["body"])
        seen = self.db.one(
            "SELECT MAX(received_at) AS at FROM screen_history WHERE user=? AND device_id=?"
            " AND received_at<=?",
            [user, device, min(t, now)],
        )
        last_seen = max(
            float(row["received_at"]), float(seen["at"]) if seen and seen["at"] else 0.0
        )
        age = max(0.0, t - last_seen)
        kind = KIND_STALE if age > sc.stale_s or state.get("screen") == AWAY else KIND_EXACT
        moved = 0.0
        if (
            state.get("screen") in PLAYING_SCREENS
            and not state.get("paused")
            and state.get("position_s") is not None
        ):
            # never moved on past the last report plus one heartbeat: a silent TV may have paused or left
            reach = min(t, last_seen + sc.heartbeat_s)
            dt = max(-sc.stale_s, reach - sampled(row))
            speed = float(state.get("speed") or DEFAULT_SPEED)
            position = float(state["position_s"])
            target = max(0.0, position + dt * speed)
            if state.get("duration_s"):
                target = min(target, float(state["duration_s"]))
            moved = round(target - position, 3)
            state = {**state, "position_s": round(target, 3)}
        return Resolved(state, int(row["rev"]), kind, round(age, 1), device, moved)

    def onset_state(
        self, user: str, device: str | None, ago_ms: float | None, source: str
    ) -> tuple[Resolved, float] | None:
        """The screen when the owner started to speak, from an elapsed offset on the server clock; None when the offset
        is missing or unusable (the caller then uses the latest state, as it always did). The state carries `_onset`."""
        if ago_ms is None:
            return None
        sc = self.cfg.screens
        onset_at = self.clock() - ago_ms / MS_PER_S - sc.one_way_delay_s
        res = self.state_at(user, device, onset_at)
        if res.kind == KIND_NONE:
            return None
        marker = {
            "source": source,
            "onset_at": round(onset_at, 3),
            "kind": res.kind,
            "age_s": res.age_s,
            "extrapolated_s": res.extrapolated_s,
            "device": res.device,
        }
        return res._replace(state={**res.state, ONSET_KEY: marker}), onset_at

    def present(self, age_s: float, state: dict[str, Any]) -> bool:
        """A TV counts as active while it reported within `ACTIVE_HEARTBEATS` heartbeats and is in the app (not `away`)."""
        return (
            age_s <= ACTIVE_HEARTBEATS * self.cfg.screens.heartbeat_s
            and state.get("screen") != AWAY
        )

    def _auto_pick(self, user: str, prefer: str | None = None):
        """The TV Auto follows: one that is active and in the app first, then one playing (active, not paused), then the
        TV whose screen changed most recently (`changed_at`, not the heartbeat time, so heartbeats never make two TVs take
        turns). On a full tie the TV the client already follows (`prefer`) wins. A device that was revoked is never picked."""
        rows = self.db.all(
            "SELECT s.* FROM screen_state s JOIN device_tokens d ON d.id = s.device_id AND d.user = s.user"
            " WHERE s.user=?",
            [user],
        )
        now = self.clock()

        def rank(row) -> tuple:
            state = json.loads(row["body"])
            active = self.present(max(0.0, now - float(row["received_at"])), state)
            playing = active and state.get("screen") in PLAYING_SCREENS and not state.get("paused")
            changed = (
                float(row["changed_at"])
                if row["changed_at"] is not None
                else float(row["received_at"])
            )
            return (not active, not playing, -changed, row["device_id"] != prefer, row["device_id"])

        return min(rows, key=rank, default=None)

    def latest(
        self, user: str, device: str | None = None, prefer: str | None = None
    ) -> dict[str, Any] | None:
        """The named TV of the user's, or (no device) the one Auto follows (`prefer`: the TV the client follows now)."""
        if device:
            row = self.db.one(
                "SELECT * FROM screen_state WHERE user=? AND device_id=?", [user, device]
            )
        else:
            row = self._auto_pick(user, prefer)
        if row is None:
            return None
        return {
            "rev": int(row["rev"]),
            "device": row["device_id"],
            "age_s": max(0.0, round(self.clock() - float(row["received_at"]), 1)),
            "state": json.loads(row["body"]),
        }

    def tvs(self, user: str) -> list[dict[str, Any]]:
        """The user's devices that reported a screen, newest report first (a revoked device is not listed)."""
        now = self.clock()
        rows = self.db.all(
            "SELECT s.device_id, s.received_at, s.body, d.device AS name"
            " FROM screen_state s JOIN device_tokens d ON d.id = s.device_id"
            " WHERE s.user=? AND d.user=? ORDER BY s.received_at DESC, s.device_id",
            [user, user],
        )
        out = []
        for row in rows:
            age = max(0.0, now - float(row["received_at"]))
            state = json.loads(row["body"])
            out.append(
                {
                    "device": row["device_id"],
                    "name": row["name"],
                    "age_s": round(age, 1),
                    "active": self.present(age, state),
                    "screen": state.get("screen"),
                    "paused": bool(state.get("paused")),
                    "title": tv_title(state),
                }
            )
        return out

    def history(self, device_id: str, limit: int) -> list[dict[str, Any]]:
        """The device's last states, newest first."""
        rows = self.db.all(
            "SELECT rev,received_at,body FROM screen_history WHERE device_id=? ORDER BY id DESC LIMIT ?",
            [device_id, limit],
        )
        return [
            {"rev": int(r["rev"]), "at": float(r["received_at"]), "state": json.loads(r["body"])}
            for r in rows
        ]

    async def wait(
        self,
        user: str,
        device: str | None,
        have: int | None,
        wait_s: float,
        disconnected,
        have_device: str | None = None,
    ) -> dict[str, Any] | None:
        """The latest state, held until its `rev` differs from `have` or `wait_s` has passed. A `rev` counts per device, so
        when `have_device` is given an answer for another device ends the wait at once (Auto moved to another TV)."""

        def unchanged(found: dict[str, Any] | None) -> bool:
            if found is None:
                return True
            return found["rev"] == have and (have_device is None or found["device"] == have_device)

        answer = self.latest(user, device, have_device)
        deadline = time.monotonic() + wait_s
        while unchanged(answer):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or await disconnected():
                break
            await asyncio.sleep(min(LONG_POLL_STEP_S, remaining))
            answer = self.latest(user, device, have_device)
        return answer


class FrameCache:
    """Frames by key, least recently used first, held to a size in bytes."""

    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self._items: OrderedDict[str, bytes] = OrderedDict()
        self._size = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            data = self._items.get(key)
            if data is not None:
                self._items.move_to_end(key)
            return data

    def put(self, key: str, data: bytes) -> None:
        if len(data) > self.max_bytes:
            return
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._size -= len(old)
            self._items[key] = data
            self._size += len(data)
            while self._size > self.max_bytes and self._items:
                _, dropped = self._items.popitem(last=False)
                self._size -= len(dropped)


def bucket_of(position_s: float, step_s: int) -> float:
    return float(int(position_s // step_s) * step_s)


class StreamSource(NamedTuple):
    """A direct media address and the request headers its server expects."""

    url: str
    headers: dict[str, str]


def grab_frame(
    source: str,
    position_s: float,
    width: int,
    timeout_s: float,
    *,
    local: bool = False,
    headers: dict[str, str] | None = None,
) -> bytes:
    """One JPEG of `source` at `position_s`, scaled to `width`. Blocking; ffmpeg's stderr never leaves here.

    A `local` source is a file this module wrote: ffmpeg may open nothing but files then, and only plain media
    containers (never a manifest that names other inputs).
    """
    with tempfile.TemporaryDirectory(prefix="screen-frame-") as scratch:
        target = Path(scratch) / "frame.jpg"
        args = [
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-ss",
            f"{position_s:.3f}",
            "-protocol_whitelist",
            LOCAL_PROTOCOLS if local else REMOTE_PROTOCOLS,
            *(["-format_whitelist", LOCAL_FORMATS] if local else []),
            *(["-headers", _header_block(headers)] if headers else []),
            "-i",
            source,
            "-frames:v",
            "1",
            "-vf",
            f"scale={width}:-2",
            "-q:v",
            JPEG_QUALITY,
            "-y",
            str(target),
        ]
        try:
            ffmpeg.run(args, threads=FFMPEG_THREADS, timeout_s=timeout_s)
        except ffmpeg.FfmpegError:
            raise FrameUnavailable(FRAME_FAILED) from None
        if not target.is_file() or target.stat().st_size == 0:
            raise FrameUnavailable(FRAME_FAILED)
        return target.read_bytes()


def _header_block(headers: dict[str, str]) -> str:
    return "".join(f"{name}: {value}\r\n" for name, value in headers.items())


def youtube_stream(cfg: Config, video_id: str) -> StreamSource:
    """The direct address of a YouTube video's stream, with the headers yt-dlp says it needs, through yt-dlp.
    Blocking; failures are classified."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "format": YOUTUBE_FORMAT,
        "socket_timeout": cfg.screens.frame_timeout_s,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(WATCH_URL.format(video_id), download=False)
    except yt_dlp.utils.YoutubeDLError as exc:
        raise classify_failure(
            exc, cfg.youtube.network_retry_s, media=True, klass=CLASS_MEDIA
        ) from None
    url = (info or {}).get("url")
    if not url:
        raise FrameUnavailable(NO_PICTURE)
    headers = {
        str(k): str(v)
        for k, v in ((info or {}).get("http_headers") or {}).items()
        if "\r" not in f"{k}{v}" and "\n" not in f"{k}{v}"
    }
    return StreamSource(url, headers)


def film_scratch_dir(cfg: Config) -> Path:
    return cfg.data_dir / FILM_SCRATCH_NAME


class FilmFiles:
    """Downloaded heads of films on disk, one file per stream address, least recently used first.

    Held to `max_files` and `max_bytes`; an evicted file is deleted, a file in use is never evicted, and the
    directory is emptied at start so a killed run leaves nothing behind.
    """

    def __init__(
        self, directory: Path, max_files: int, max_bytes: int, download_timeout_s: float = 180.0
    ):
        self.directory, self.max_files, self.max_bytes = directory, max_files, max_bytes
        self.download_timeout_s = download_timeout_s
        self._items: OrderedDict[str, list] = OrderedDict()
        self._downloads: dict[str, list] = {}
        self.sweep()

    def sweep(self) -> None:
        """Create the directory private to this user (refusing a symlink or another owner's) and empty it of regular files."""
        self.directory.mkdir(mode=FILM_SCRATCH_MODE, parents=True, exist_ok=True)
        info = self.directory.lstat()
        if (
            stat.S_ISLNK(info.st_mode)
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
        ):
            raise RuntimeError("the film scratch directory is not a private directory of this user")
        self.directory.chmod(FILM_SCRATCH_MODE)
        with os.scandir(self.directory) as entries:
            for entry in entries:
                if entry.is_file(follow_symlinks=False):
                    os.unlink(entry.path)

    def _path(self, key: str) -> Path:
        return self.directory / (key + FILM_FILE_SUFFIX)

    def acquire(self, key: str) -> Path | None:
        item = self._items.get(key)
        if item is None:
            return None
        self._items.move_to_end(key)
        item[1] += 1
        return item[0]

    def release(self, key: str) -> None:
        item = self._items.get(key)
        if item is not None:
            item[1] -= 1
        self._evict()

    async def fetch(self, key: str, download) -> Path:
        """The file of `key` (marked in use: `release` it), downloaded by `download(path)` once for concurrent callers.

        The download runs while at least one caller waits for it: when the last one leaves, it is cancelled.
        """
        while True:
            have = self.acquire(key)
            if have is not None:
                return have
            entry = self._downloads.get(key)
            if entry is None:
                task = asyncio.ensure_future(self._download(key, download))
                entry = self._downloads[key] = [task, 0]
                task.add_done_callback(lambda done, k=key: self._downloaded(k, done))
            task = entry[0]
            entry[1] += 1
            try:
                await asyncio.wait({task})
            finally:
                entry[1] -= 1
                if entry[1] == 0 and not task.done():
                    task.cancel()
                    if self._downloads.get(key) is entry:
                        del self._downloads[key]
            if task.cancelled():
                continue
            task.result()

    async def _download(self, key: str, download) -> Path:
        path = self._path(key)
        part = path.with_suffix(FILM_FILE_SUFFIX + FILM_PART_SUFFIX)
        try:
            async with asyncio.timeout(self.download_timeout_s):
                await download(part)
            part.replace(path)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        self._items[key] = [path, 0, path.stat().st_size]
        self._evict(keep=key)
        return path

    def _downloaded(self, key: str, done: asyncio.Future[Path]) -> None:
        entry = self._downloads.get(key)
        if entry is not None and entry[0] is done:
            del self._downloads[key]
        if not done.cancelled():
            done.exception()

    def _partial_bytes(self) -> int:
        total = 0
        for key in self._downloads:
            part = self._path(key).with_suffix(FILM_FILE_SUFFIX + FILM_PART_SUFFIX)
            try:
                total += part.stat().st_size
            except OSError:
                continue
        return total

    def _evict(self, keep: str | None = None) -> None:
        def total() -> int:
            return sum(item[2] for item in self._items.values()) + self._partial_bytes()

        for key in list(self._items):
            if len(self._items) <= self.max_files and total() <= self.max_bytes:
                return
            path, users, _ = self._items[key]
            if users == 0 and key != keep:
                del self._items[key]
                path.unlink(missing_ok=True)


def _refuse_playlist(head: bytes, *, final: bool) -> None:
    """A playlist's entries would be opened by ffmpeg; judged on the first bytes once enough have arrived."""
    if (final or len(head) >= SNIFF_BYTES) and head.lstrip().startswith(PLAYLIST_SIGNATURES):
        raise FrameUnavailable(NO_PICTURE)


class ScreenFrames:
    """The JPEG of what a TV shows: a player or film frame at its position, or the focused card's thumbnail."""

    def __init__(
        self, cfg: Config, gate: YoutubeGate, store: ScreenStore, resolver=system_resolver
    ):
        self.cfg, self.gate, self.store, self.resolver = cfg, gate, store, resolver
        self.cache = FrameCache(cfg.screens.frame_cache_mb * 1024 * 1024)
        self._inflight: dict[str, asyncio.Future[bytes]] = {}
        self._grabs = asyncio.Semaphore(cfg.screens.frame_max_concurrent)
        self.film_files = FilmFiles(
            film_scratch_dir(cfg),
            cfg.screens.frame_film_cache_files,
            cfg.screens.frame_film_cache_bytes,
            cfg.screens.frame_total_timeout_s,
        )

    async def frame(self, state: dict[str, Any]) -> bytes:
        screens = self.cfg.screens
        step = screens.frame_position_step_s
        position = state.get("position_s") or 0.0
        if state.get("screen") == "player" and state.get("video_id"):
            return await self._video(state["video_id"], position)
        film = state.get("film") or {}
        if state.get("screen") == "film" and film.get("stream_url"):
            source = film["stream_url"]
            key = "film:" + hashlib.sha256(source.encode()).hexdigest()
            return await self._film(key, source, position, step)
        focused = (state.get("focused") or {}).get("video_id")
        if focused:
            return await self._thumbnail(focused)
        raise FrameUnavailable(NO_PICTURE)

    async def _shared(self, key: str, make) -> bytes:
        """The cached frame, else the result of one `make()` run that every concurrent caller of `key` shares."""
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        future = self._inflight.get(key)
        if future is None:
            future = asyncio.ensure_future(self._produce(key, make))
            self._inflight[key] = future
            future.add_done_callback(lambda done, k=key: self._finished(k, done))
        return await asyncio.shield(future)

    async def _produce(self, key: str, make) -> bytes:
        try:
            async with asyncio.timeout(self.cfg.screens.frame_total_timeout_s):
                data = await make()
        except TimeoutError:
            raise FrameUnavailable(FRAME_FAILED) from None
        self.cache.put(key, data)
        return data

    def _finished(self, key: str, done: asyncio.Future[bytes]) -> None:
        self._inflight.pop(key, None)
        if not done.cancelled():
            done.exception()

    async def _grab(
        self,
        source: str,
        position: float,
        *,
        local: bool = False,
        headers: dict[str, str] | None = None,
    ) -> bytes:
        async with self._grabs:
            return await self._run_grab(source, position, local=local, headers=headers)

    async def _run_grab(
        self,
        source: str,
        position: float,
        *,
        local: bool = False,
        headers: dict[str, str] | None = None,
    ) -> bytes:
        screens = self.cfg.screens
        return await asyncio.to_thread(
            grab_frame,
            source,
            position,
            screens.frame_width,
            screens.frame_timeout_s,
            **({"local": True} if local else {}),
            **({"headers": headers} if headers else {}),
        )

    async def _video(self, video_id: str, position: float) -> bytes:
        step = self.cfg.screens.frame_position_step_s
        bucket = bucket_of(position, step)
        key = f"yt:{video_id}@{bucket}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        if self.cfg.youtube.offline:
            raise FrameUnavailable(NOT_OFFLINE)

        async def resolve() -> StreamSource:
            return await asyncio.to_thread(youtube_stream, self.cfg, video_id)

        async def make() -> bytes:
            try:
                stream = await self.gate.run(
                    resolve, BACKGROUND, key=video_id, classes=(CLASS_MEDIA,)
                )
            except YoutubeError:
                raise FrameUnavailable(YOUTUBE_DOWN) from None
            return await self._grab(stream.url, bucket, headers=stream.headers)

        return await self._shared(key, make)

    async def _film(self, source_key: str, source: str, position: float, step: int) -> bytes:
        bucket = bucket_of(position, step)
        key = f"{source_key}@{bucket}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        if urlsplit(source).path.lower().endswith(PLAYLIST_SUFFIXES):
            raise FrameUnavailable(NO_PICTURE)

        async def make() -> bytes:
            async with self._grabs:
                path = await self.film_files.fetch(
                    source_key.removeprefix("film:"),
                    lambda target: self._download_film(source, target),
                )
                try:
                    return await self._run_grab(str(path), bucket, local=True)
                finally:
                    self.film_files.release(source_key.removeprefix("film:"))

        return await self._shared(key, make)

    async def _download_film(self, source: str, target: Path) -> None:
        """The first `frame_film_max_bytes` of the film into `target`, fetched like a film download: the address is
        pinned and every redirect is checked. A playlist is refused: its entries would be opened by ffmpeg."""
        watched = self.cfg.cuts.watched
        limit = self.cfg.screens.frame_film_max_bytes
        try:
            async with guarded_get(
                source,
                allow_hosts=watched.film_stream_hosts,
                max_redirects=watched.film_max_redirects,
                timeout_s=watched.film_timeout_s,
                resolver=self.resolver,
            ) as resp:
                kind = resp.headers.get("content-type", "").lower()
                if resp.status_code != HTTP_OK or any(m in kind for m in PLAYLIST_TYPE_MARKERS):
                    raise FrameUnavailable(NO_PICTURE)
                done = 0
                head = b""
                with target.open("wb") as out:
                    async for chunk in resp.aiter_bytes(DOWNLOAD_CHUNK_BYTES):
                        if len(head) < SNIFF_BYTES:
                            head = (head + chunk)[:SNIFF_BYTES]
                            _refuse_playlist(head, final=False)
                        out.write(chunk[: limit - done])
                        done += len(chunk)
                        if done >= limit:
                            break
                if done == 0:
                    raise FrameUnavailable(NO_PICTURE)
                _refuse_playlist(head, final=True)
        except (UrlRejected, httpx.HTTPError, httpx.InvalidURL, OSError):
            raise FrameUnavailable(NO_PICTURE) from None

    async def _thumbnail(self, video_id: str) -> bytes:
        key = f"thumb:{video_id}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        async def fetch() -> bytes:
            async with guarded_get(
                THUMBNAIL_URL.format(video_id=video_id),
                allow_hosts=(),
                max_redirects=0,
                timeout_s=self.cfg.screens.frame_timeout_s,
            ) as resp:
                if resp.status_code != 200:
                    raise FrameUnavailable(NO_PICTURE)
                return await resp.aread()

        try:
            data = await self.gate.run(fetch, BACKGROUND, key=video_id, classes=(CLASS_MEDIA,))
        except YoutubeError:
            raise FrameUnavailable(YOUTUBE_DOWN) from None
        except (httpx.HTTPError, UrlRejected):
            raise FrameUnavailable(NO_PICTURE) from None
        self.cache.put(key, data)
        return data


class ScreenAsks:
    """Questions about the screen as durable tasks: the screen state is stored with the question before any work."""

    def __init__(
        self, cfg: Config, db: Database, auth, user_providers, content, llm, clock=time.time
    ):
        self.cfg, self.db, self.auth = cfg, db, auth
        self.user_providers, self.content, self.llm = user_providers, content, llm
        self.clock = clock
        self._tasks: list[asyncio.Task] = []
        self._queue: asyncio.Queue[int] | None = None

    def submit(
        self, user: str, device_id: str, question: str, state: dict[str, Any]
    ) -> dict[str, str]:
        if len(question) > self.cfg.screens.ask_max_question_chars:
            raise ScreenRefused(400, "the question is too long")
        text = question.strip() or WHAT_IS_ON_SCREEN
        now = self.clock()
        screen = json.dumps(state, separators=(",", ":"), ensure_ascii=False)
        ask_id = self.db.execute_id(
            "INSERT INTO screen_asks(user,device_id,question,status,screen,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?)",
            [user, device_id, text, ASK_QUEUED, screen, now, now],
        )
        if self._queue is not None:
            self._queue.put_nowait(ask_id)
        return {"id": str(ask_id), "status": ASK_QUEUED}

    def _set(self, ask_id: int, status: str, **fields: Any) -> None:
        cols = {"status": status, "updated_at": self.clock(), **fields}
        assign = ", ".join(f"{k}=?" for k in cols)
        self.db.execute(f"UPDATE screen_asks SET {assign} WHERE id=?", [*cols.values(), ask_id])

    def requeue_stale(self) -> int:
        """Queue again every ask a restart left `working`: this process is the only worker, so none is alive at start."""
        rows = self.db.all("SELECT id FROM screen_asks WHERE status=?", [ASK_WORKING])
        for row in rows:
            self._set(int(row["id"]), ASK_QUEUED, error=None, answer=None, frame_url=None)
        return len(rows)

    def prune(self) -> None:
        cutoff = self.clock() - self.cfg.screens.ask_keep_days * SECONDS_PER_DAY
        self.db.execute(
            "DELETE FROM screen_asks WHERE updated_at<? AND status IN (?,?)",
            [cutoff, *ASK_KEEP_DAYS_STATES],
        )

    def start(self) -> None:
        if self._queue is not None:
            return
        self.prune()
        self.requeue_stale()
        self._queue = asyncio.Queue()
        for row in self.db.all(
            "SELECT id FROM screen_asks WHERE status=? ORDER BY id", [ASK_QUEUED]
        ):
            self._queue.put_nowait(int(row["id"]))
        self._tasks = [
            asyncio.create_task(self._worker()) for _ in range(self.cfg.screens.ask_workers)
        ]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self._queue = None

    async def _worker(self) -> None:
        assert self._queue is not None
        while True:
            ask_id = await self._queue.get()
            try:
                await self.run_one(ask_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("a screen ask could not be recorded")

    async def run_one(self, ask_id: int) -> None:
        row = self.db.one("SELECT * FROM screen_asks WHERE id=?", [ask_id])
        if row is None or row["status"] != ASK_QUEUED:
            return
        self._set(ask_id, ASK_WORKING)
        user = self.auth.user_config(row["user"])
        if user is None:
            self._set(ask_id, ASK_FAILED, error=ASK_FAILED_TEXT)
            return
        tokens = self._bind(user)
        try:
            answer, frame_url = await asyncio.wait_for(
                self._answer(user, row), timeout=self.cfg.screens.ask_timeout_s
            )
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            self._set(ask_id, ASK_FAILED, error=ASK_TOO_LONG)
            return
        except Exception as exc:
            log.warning("a screen ask failed: %s", type(exc).__name__)
            self._set(ask_id, ASK_FAILED, error=_public(exc))
            return
        finally:
            unbind_call(tokens)
        self._set(
            ask_id,
            ASK_DONE,
            answer=answer[: self.cfg.screens.ask_max_chars],
            frame_url=frame_url,
        )

    def _bind(self, user: UserConfig):
        try:
            live = self.user_providers.get_live(user.name)
        except SecretsUnavailable:
            live = None
        return bind_call(user.name, UserProvider(*live) if live else None)

    async def _answer(self, user: UserConfig, row) -> tuple[str, str | None]:
        state = json.loads(row["screen"])
        frame_url = FRAME_ROUTE.format(device=row["device_id"]) if _has_picture(state) else None
        if state.get("screen") == "player" and state.get("video_id"):
            text = await self._video_answer(user, row["question"], state)
        else:
            text = await self.llm.chat(
                self.cfg.llm.summary,
                [
                    {"role": "system", "content": ASK_SCREEN_SYSTEM},
                    {
                        "role": "user",
                        "content": f"Screen state: {json.dumps(state, ensure_ascii=False)}\n\nQuestion: {row['question']}",
                    },
                ],
                model=user.policy.models.get(TASK_SUMMARY),
                priority=INTERACTIVE,
                feature=self.cfg.llm.summary.feature,
            )
        if frame_url:
            text = f"{text.rstrip()}\n\n[Frame]({frame_url})"
        return text, frame_url

    async def _video_answer(self, user: UserConfig, question: str, state: dict[str, Any]) -> str:
        """The path of `POST /v1/videos/{id}/ask`, with the position and the title of the screen in the question."""
        prompt = f"{question}\n\n{screen_context(state)}"
        while True:
            result = await self.content.ask(
                user.policy,
                state["video_id"],
                prompt,
                {"title": state.get("title")},
                None,
                user=user.name,
            )
            if result.get("status") != ASK_PENDING:
                break
            await asyncio.sleep(ASK_POLL_S)
        if result.get("status") != "ready":
            raise RuntimeError(result.get("error") or result.get("status") or "not ready")
        return str(result["answer"])


def screen_context(state: dict[str, Any]) -> str:
    position = clock_text(state.get("position_s"))
    duration = (
        clock_text(state.get("duration_s")) if state.get("duration_s") is not None else "unknown"
    )
    title = (state.get("title") or "").replace("'", "")
    return f"(The viewer is at {position} of {duration}; the video is titled '{title}'.)"


def clock_text(seconds: float | None) -> str:
    total = int(seconds or 0)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _has_picture(state: dict[str, Any]) -> bool:
    return bool(
        state.get("video_id")
        or (state.get("film") or {}).get("stream_url")
        or (state.get("focused") or {}).get("video_id")
    )


def _public(exc: BaseException) -> str:
    if isinstance(exc, FrameUnavailable):
        return str(exc)
    if isinstance(exc, YoutubeError):
        return YOUTUBE_DOWN
    return ASK_FAILED_TEXT


def ask_view(row) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "status": row["status"],
        "question": row["question"],
        "answer": row["answer"],
        "error": row["error"],
        "frame_url": row["frame_url"],
        "device": row["device_id"],
        "created_at": float(row["created_at"]),
        "updated_at": float(row["updated_at"]),
    }


NO_DEVICE = "this route is for a paired TV; a browser session or config token has no device"


def install_screen_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    cfg = svc.cfg

    def device_of(request: Request) -> str:
        device_id = svc.auth.device_id_of(getattr(request.state, "principal", None))
        if device_id is None:
            raise HTTPException(400, NO_DEVICE)
        return device_id

    def chosen_device(user: UserConfig, device: str | None) -> str | None:
        if device is None:
            return None
        if not isinstance(device, str):
            raise HTTPException(400, "device must be a string")
        if device not in {dev["id"] for dev in svc.auth.list_devices(user.name)}:
            raise HTTPException(404, "no such device")
        return device

    @app.post("/v1/device/screen", status_code=204)
    async def device_screen_post(request: Request, user: UserConfig = Depends(current_user)):
        device_id = device_of(request)
        limit = cfg.screens.max_state_bytes
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > limit:
                return JSONResponse({"error": "the screen state is too large"}, status_code=413)
        try:
            state = validate_state(json.loads(bytes(raw) or b"{}"))
            svc.screens.save(user.name, device_id, state)
        except ScreenRefused as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status)
        except ValueError:
            return JSONResponse({"error": "body must be JSON"}, status_code=400)
        return Response(status_code=204)

    @app.get("/v1/me/screen")
    async def me_screen(
        request: Request,
        device: str | None = Query(None),
        have: int | None = Query(None, ge=0),
        have_device: str | None = Query(None),
        wait_ms: int | None = Query(None, ge=0),
        user: UserConfig = Depends(current_user),
    ):
        chosen = chosen_device(user, device)
        wait_s = min(wait_ms or 0, cfg.screens.long_poll_max_ms) / 1000.0
        answer = await svc.screens.wait(
            user.name, chosen, have, wait_s, request.is_disconnected, have_device
        )
        resp = JSONResponse(answer if answer is not None else {"state": None})
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/v1/me/screen/tvs")
    async def me_screen_tvs(user: UserConfig = Depends(current_user)):
        resp = JSONResponse({"tvs": svc.screens.tvs(user.name)})
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/v1/me/screen/frame")
    async def me_screen_frame(
        device: str | None = Query(None), user: UserConfig = Depends(current_user)
    ):
        answer = svc.screens.latest(user.name, chosen_device(user, device))
        if answer is None:
            raise HTTPException(404, "nothing reported yet")
        try:
            jpeg = await svc.screen_frames.frame(answer["state"])
        except FrameUnavailable as exc:
            raise HTTPException(404, str(exc)) from None
        return Response(
            jpeg,
            media_type="image/jpeg",
            headers={"Cache-Control": f"max-age={cfg.screens.frame_max_age_s}"},
        )

    @app.post("/v1/me/screen/ask", status_code=202)
    async def me_screen_ask(request: Request, user: UserConfig = Depends(current_user)):
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body must be JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be JSON")
        question = body.get("question") or ""
        if not isinstance(question, str):
            raise HTTPException(400, "question must be a string")
        chosen = chosen_device(user, body.get("device"))
        answer = svc.screens.latest(user.name, chosen)
        if answer is None:
            raise HTTPException(404, "nothing reported yet")
        device, state = answer["device"], answer["state"]
        found = svc.screens.onset_state(
            user.name,
            chosen,
            onset_ago_ms(body.get("onset_ago_ms")),
            onset_source(body.get("onset_source")),
        )
        if found is not None:
            device, state = found[0].device, found[0].state
        try:
            return svc.screen_asks.submit(user.name, device, question, state)
        except ScreenRefused as exc:
            raise HTTPException(exc.status, exc.message) from None

    @app.get("/v1/me/screen/asks")
    async def me_screen_asks(
        limit: int = Query(20, ge=1, le=100),
        after: int | None = Query(None, ge=0),
        user: UserConfig = Depends(current_user),
    ):
        """Newest first; `after` is the id of the last ask seen, the list continues below it."""
        rows = svc.db.all(
            "SELECT * FROM screen_asks WHERE user=? AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?",
            [user.name, after, after or 0, limit],
        )
        return {"asks": [ask_view(r) for r in rows]}

    @app.get("/v1/me/screen/asks/{ask_id}")
    async def me_screen_ask_one(ask_id: int, user: UserConfig = Depends(current_user)):
        row = svc.db.one("SELECT * FROM screen_asks WHERE id=? AND user=?", [ask_id, user.name])
        if row is None:
            raise HTTPException(404, "no such ask")
        return ask_view(row)
