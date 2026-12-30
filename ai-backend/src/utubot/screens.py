"""What the owner's TV shows: the latest state per device, a frame of it, and durable asks about it.

A paired TV reports its screen (`POST /v1/device/screen`); the owner reads the latest state, long-polled (`GET /v1/me/screen`),
gets a JPEG of what is on screen (`GET /v1/me/screen/frame`) and asks about it as a task the backend answers in the background
(`POST /v1/me/screen/ask`). See `ai/CONTRACT.md` ("Screen state, frame and asks").

YouTube is reached only inside `YoutubeGate.run` (the stream lookup). A film is never downloaded for a frame: ffmpeg seeks it
through `FilmSeekProxy`, a loopback server whose every range request is fetched with the film download's guarded client
(`guarded_get`: pinned address, every redirect checked). Stream addresses never reach a log line or an error message.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import secrets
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

from .browser_headers import browser_headers
from .config import SCREEN_AGO_MAX_MS, Config, UserConfig
from .db import Database
from .films import parse_source_key
from .llm import BACKGROUND, INTERACTIVE
from .llm_routes import ROUTE_SCREEN_QUESTION
from .prompts import TASK_SUMMARY
from .screen_next import next_episode
from .secretstore import SecretsUnavailable
from .urlguard import (
    RdProxyInvalid,
    RdProxyUnreachable,
    UrlRejected,
    guarded_get,
    system_resolver,
)
from .userproviders import UserProvider, bind_call, unbind_call
from .videoref import VIDEO_ID_RE
from .watch import ffmpeg
from .youtube import (
    CLASS_MEDIA,
    YoutubeError,
    YoutubeGate,
    classify_failure,
    media_clients,
    with_player_client,
)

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
FILM_EXACT_BUCKET_S = 0.5
VISIBLE_MAX = 30
BROWSE_ROWS_MAX = 12
BROWSE_CARDS_MAX = 30
BROWSE_CARDS_TOTAL_MAX = 150
CARD_KIND_MAX_CHARS = 20
CARD_YEAR_MIN = 1800
CARD_YEAR_MAX = 2200
CARD_RATING_MAX = 100.0
CARD_PROGRESS_MAX = 100.0
CARD_KINDS = ("video", "movie", "series", "channel", "playlist")
TEXT_MAX_CHARS = 300
URL_MAX_CHARS = 4000
ID_MAX_CHARS = 200
IMDB_MAX_CHARS = 20
FILM_SOURCE_KEY = "source_key"
FILM_IMDB = "imdb"
FILM_SEASON = "season"
FILM_EPISODE = "episode"
SUBTITLE_LINES_MAX = 40
SUBTITLE_CHARS_MAX = 300
EPISODE_MAX = 10**4
SECONDS_MAX = 10**10
HTTP_OK = 200
STREAM_CHUNK_BYTES = 256 * 1024
PLAYLIST_SUFFIXES = (".m3u8", ".mpd")
PLAYLIST_TYPE_MARKERS = ("mpegurl", "dash+xml")
PLAYLIST_SIGNATURES = (b"#EXTM3U", b"<MPD", b"<?xml")
REMOTE_PROTOCOLS = "http,https,tcp,tls,crypto"
FILM_PROTOCOLS = "http,tcp"
FILM_FORMATS = "mov,matroska,mpegts,avi"
LOOPBACK = "127.0.0.1"
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
FILM_SEEK_TOKEN_BYTES = 16
FILM_SEEK_HEAD_END = b"\r\n\r\n"
FILM_SEEK_HEAD_TIMEOUT_S = 10.0
HTTP_OK = 200
HTTP_PARTIAL = 206
LONG_POLL_IDLE_S = 2.0
SECONDS_PER_DAY = 86400
THUMBNAIL_URL = "https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
WATCH_URL = "https://www.youtube.com/watch?v={}"
YOUTUBE_FORMAT = "bv*[height<=720]/bv*/b"
JPEG_QUALITY = "4"
FFMPEG_THREADS = 1
ASK_FRAME_ROUTE = "/v1/me/screen/asks/{id}/frame"
ASK_FRAME_MAX_AGE_S = SECONDS_PER_DAY
# what an ask view shows: never the picture itself, so a list of asks drags no JPEG with it
ASK_VIEW_COLUMNS = "id,status,question,answer,error,frame_url,device_id,created_at,updated_at"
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
ORIGIN_403 = "origin_403"
ORIGIN_NOT_RANGE = "origin_not_range"
ORIGIN_TIMEOUT = "origin_timeout"
ORIGIN_REFUSED_HOST = "origin_refused_host"
NOT_MEDIA = "not_media"
RD_PROXY_UNREACHABLE_REASON = "rd_proxy_unreachable"
RD_PROXY_INVALID_REASON = "rd_proxy_invalid"
BUDGET = "budget"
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
    """No picture of this screen; the message is fixed and safe to show. `reason` is a short code (`ORIGIN_403`, ...)
    saying why a film's host did not give the picture; it never holds an address."""

    def __init__(self, message: str, reason: str | None = None):
        super().__init__(message)
        self.reason = reason


def _text(value: Any, limit: int = TEXT_MAX_CHARS) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit:
        raise ScreenRefused(400, "a text field is not a short string")
    return value


def _clip(value: Any, limit: int = TEXT_MAX_CHARS) -> str | None:
    """Text trimmed and cut to `limit`; None when nothing is left."""
    if not isinstance(value, str):
        return None
    text = value.strip()[:limit]
    return text or None


def _card_text(value: Any, limit: int = TEXT_MAX_CHARS) -> str | None:
    """Text kept as it came (no trim), cut to `limit`; None for anything else."""
    if not isinstance(value, str):
        return None
    return value[:limit] or None


def _card_number(value: Any, low: float, high: float) -> float | None:
    """A number inside `[low, high]`; a bool, a string or an out-of-range value is None."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    if not (low <= value <= high):
        return None
    return float(value)


def _card_year(value: Any) -> int | None:
    """A whole year inside `[CARD_YEAR_MIN, CARD_YEAR_MAX]`; anything else is None."""
    number = _card_number(value, CARD_YEAR_MIN, CARD_YEAR_MAX)
    if number is None or number != int(number):
        return None
    return int(number)


def _card(value: Any) -> dict[str, Any] | None:
    """One browse card as stored; a card with no title (or not an object) is None. A bad field is dropped, the
    card kept; `video_id` is optional (a film or series card has none)."""
    if not isinstance(value, dict):
        return None
    kind = _card_text(value.get("kind"), CARD_KIND_MAX_CHARS)
    video_id = value.get("video_id")
    if video_id is not None:
        if not isinstance(video_id, str) or not VIDEO_ID_RE.match(video_id):
            video_id = None
    rating = _card_number(value.get("rating"), 0.0, CARD_RATING_MAX)
    card = {
        "kind": kind if kind in CARD_KINDS else None,
        "video_id": video_id,
        "id": _card_text(value.get("id"), ID_MAX_CHARS),
        "title": _card_text(value.get("title")),
        "subtitle": _card_text(value.get("subtitle")),
        "year": _card_year(value.get("year")),
        "rating": rating,
        "progress": _card_number(value.get("progress"), 0.0, CARD_PROGRESS_MAX),
        "thumbnail": _card_text(value.get("thumbnail"), URL_MAX_CHARS),
    }
    focused = value.get("focused")
    card["focused"] = focused if isinstance(focused, bool) else None
    return {k: v for k, v in card.items() if v is not None} or None


def _browse_rows(value: Any) -> list[dict[str, Any]]:
    """The browse rows as stored: at most `BROWSE_ROWS_MAX` rows of at most `BROWSE_CARDS_MAX` cards each and
    `BROWSE_CARDS_TOTAL_MAX` cards in all (past a cap the report is refused with the limit named); a bad card field
    is dropped, a card with no title goes before the cards are counted, a row left with no card is left out."""
    if not isinstance(value, list):
        raise ScreenRefused(400, "rows must be a list")
    if len(value) > BROWSE_ROWS_MAX:
        raise ScreenRefused(400, f"rows is a list of at most {BROWSE_ROWS_MAX} rows")
    for row in value:
        if not isinstance(row, dict):
            raise ScreenRefused(400, "a browse row is an object")
        cards = row.get("cards")
        if cards is None:
            continue
        if not isinstance(cards, list):
            raise ScreenRefused(400, "the cards of a browse row are a list")
    rows: list[dict[str, Any]] = []
    total = 0
    for row in value:
        cards = row.get("cards") or []
        kept = [c for c in (_card(c) for c in cards) if c]
        if len(kept) > BROWSE_CARDS_MAX:
            raise ScreenRefused(400, f"the cards of a browse row are at most {BROWSE_CARDS_MAX}")
        total += len(kept)
        if total > BROWSE_CARDS_TOTAL_MAX:
            raise ScreenRefused(
                400, f"the browse cards are at most {BROWSE_CARDS_TOTAL_MAX} in all"
            )
        kept = kept[: min(BROWSE_CARDS_MAX, BROWSE_CARDS_TOTAL_MAX - (total - len(kept)))]
        stored: dict[str, Any] = {"title": _clip(row.get("title")), "cards": kept}
        focused = row.get("focused")
        if isinstance(focused, bool):
            stored["focused"] = focused
        rows.append({k: v for k, v in stored.items() if v is not None})
    return [row for row in rows if row.get("cards")]


def _browse_section(value: Any) -> str | None:
    """The section as text: a string kept (clipped), or the label of an object `{id, label}`; any other type is None."""
    if isinstance(value, str):
        return _clip(value)
    if isinstance(value, dict):
        return _clip(value.get("label"))
    return None


def _browse_detail(value: Any) -> dict[str, Any] | None:
    """A film page's detail as stored: the valid fields only; an empty detail is None."""
    if not isinstance(value, dict):
        raise ScreenRefused(400, "detail must be an object")
    season = value.get("season")
    episode = value.get("episode")
    detail = {
        "title": _clip(value.get("title")),
        "year": _card_year(value.get("year")),
        "season": season if isinstance(season, int) and not isinstance(season, bool) else None,
        "episode": episode if isinstance(episode, int) and not isinstance(episode, bool) else None,
    }
    return {k: v for k, v in detail.items() if v is not None} or None


def _video_id(value: Any) -> str | None:
    text = _text(value, 32)
    if text is not None and not VIDEO_ID_RE.match(text):
        raise ScreenRefused(400, "invalid video id")
    return text


def _episode_number(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not (0 <= value <= EPISODE_MAX):
        raise ScreenRefused(400, f"{name} must be a whole number")
    return value


def _film_source(value: Any) -> tuple[str, str | None, int | None, int | None] | None:
    """A film's source key and its `(imdb id, season, episode)`, or None when the TV sent nothing usable.

    A key the server cannot parse is dropped like the other optional film facts: never an error, never stored.
    """
    if not isinstance(value, str):
        return None
    try:
        imdb, season, episode = parse_source_key(value)
    except ValueError:
        return None
    return value, imdb, season, episode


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


def _subtitle_lines(value: Any) -> list[dict[str, Any]]:
    """The subtitle lines the TV reports near a film's position: `{t_s, text}`; a malformed line is left out."""
    if not isinstance(value, list):
        return []
    out = []
    for line in value[:SUBTITLE_LINES_MAX]:
        if not isinstance(line, dict):
            continue
        t_s, text = line.get("t_s"), line.get("text")
        if (
            isinstance(t_s, bool)
            or not isinstance(t_s, int | float)
            or not math.isfinite(t_s)
            or not 0 <= t_s <= SECONDS_MAX
            or not isinstance(text, str)
            or not text
            or len(text) > SUBTITLE_CHARS_MAX
        ):
            continue
        out.append({"t_s": float(t_s), "text": text})
    return out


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
            FILM_IMDB: _text(film.get(FILM_IMDB), IMDB_MAX_CHARS),
            FILM_SEASON: _episode_number(film.get(FILM_SEASON), FILM_SEASON),
            FILM_EPISODE: _episode_number(film.get(FILM_EPISODE), FILM_EPISODE),
        }
        out["film"] = {k: v for k, v in out["film"].items() if v is not None}
        source = _film_source(film.get(FILM_SOURCE_KEY))
        if source is not None:
            key, imdb, season, episode = source
            out["film"][FILM_SOURCE_KEY] = key
            for name, value in ((FILM_IMDB, imdb), (FILM_SEASON, season), (FILM_EPISODE, episode)):
                if value is not None and out["film"].get(name) is None:
                    out["film"][name] = value
        near = _subtitle_lines(film.get("subtitles_near"))
        if near:
            out["film"]["subtitles_near"] = near
    nxt = doc.get("next")
    if nxt is not None:
        if not isinstance(nxt, dict):
            raise ScreenRefused(400, "next must be an object")
        kept = {
            "video_id": _video_id(nxt.get("video_id")),
            "title": _text(nxt.get("title")),
        }
        kept = {k: v for k, v in kept.items() if v is not None}
        if kept:
            out["next"] = kept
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
    section = _browse_section(doc.get("section"))
    if section is not None:
        out["section"] = section
    row = _clip(doc.get("row"))
    if row is not None:
        out["row"] = row
    filter_text = _clip(doc.get("filter"))
    if filter_text is not None:
        out["filter"] = filter_text
    detail = _browse_detail(doc.get("detail")) if doc.get("detail") is not None else None
    if detail is not None:
        out["detail"] = detail
    rows = _browse_rows(doc.get("rows")) if doc.get("rows") is not None else []
    if rows:
        out["rows"] = rows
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
    """What the TV shows, without the fields that move on every report of one unchanged screen: the playback
    position, the report time (`at`, a log value the contract never orders by) and the subtitle lines near the
    playhead. Two reports of an unchanged screen share an identity even as the TV stamps a fresh `at`."""
    identity = {k: v for k, v in state.items() if k not in ("position_s", "at")}
    film = identity.get("film")
    if isinstance(film, dict):
        identity["film"] = {k: v for k, v in film.items() if k != "subtitles_near"}
    return identity


class ScreenStore:
    """The latest state per device (one row, overwritten) and the screen history: full rows bounded by age and bytes."""

    def __init__(self, cfg: Config, db: Database, clock=time.time):
        self.cfg, self.db, self.clock = cfg, db, clock
        self._changed: dict[str, asyncio.Event] = {}

    def _event(self, user: str) -> asyncio.Event:
        """The user's wake-up event, created on first use. One per user, set by `save` to wake long pollers."""
        return self._changed.setdefault(user, asyncio.Event())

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
        self._event(user).set()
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
        TV whose screen changed most recently (`changed_at`, not the report time, so heartbeats never make two TVs take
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

    def latest(self, user: str, device: str | None = None) -> dict[str, Any] | None:
        """The named TV of the user's, or (no device) the most recent report."""
        if device:
            row = self.db.one(
                "SELECT * FROM screen_state WHERE user=? AND device_id=?", [user, device]
            )
        else:
            row = self.db.one(
                "SELECT * FROM screen_state WHERE user=? ORDER BY received_at DESC LIMIT 1", [user]
            )
        if row is None:
            return None
        return self._shaped(row)

    def followed(self, user: str, prefer: str | None = None) -> dict[str, Any] | None:
        """The TV the screen poll answers for when no device is named: the one Auto follows (`prefer`: the TV the client
        follows now, which wins a full tie)."""
        row = self._auto_pick(user, prefer)
        if row is None:
            return None
        return self._shaped(row)

    def _shaped(self, row) -> dict[str, Any]:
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
            "SELECT s.device_id, s.received_at, s.changed_at, s.body, d.device AS name"
            " FROM screen_state s JOIN device_tokens d ON d.id = s.device_id"
            " WHERE s.user=? AND d.user=? ORDER BY s.received_at DESC, s.device_id",
            [user, user],
        )
        out = []
        for row in rows:
            age = max(0.0, now - float(row["received_at"]))
            changed = (
                float(row["changed_at"])
                if row["changed_at"] is not None
                else float(row["received_at"])
            )
            state = json.loads(row["body"])
            out.append(
                {
                    "device": row["device_id"],
                    "name": row["name"],
                    "age_s": round(age, 1),
                    "changed_age_s": round(max(0.0, now - changed), 1),
                    "active": self.present(age, state),
                    "screen": state.get("screen"),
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

        def current() -> dict[str, Any] | None:
            return self.followed(user, have_device) if device is None else self.latest(user, device)

        event = self._event(user)
        deadline = time.monotonic() + wait_s
        while True:
            event.clear()
            answer = current()
            if not unchanged(answer):
                return answer
            remaining = deadline - time.monotonic()
            if remaining <= 0 or await disconnected():
                return answer
            try:
                await asyncio.wait_for(event.wait(), timeout=min(LONG_POLL_IDLE_S, remaining))
            except TimeoutError:
                pass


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


def exact_bucket_of(position_s: float) -> float:
    """The start of the 0.5 s bucket holding `position_s`: the exact moment, never rounded to a step."""
    return max(0.0, math.floor(position_s / FILM_EXACT_BUCKET_S) * FILM_EXACT_BUCKET_S)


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
    headers: dict[str, str] | None = None,
    film: bool = False,
    out_max_bytes: int | None = None,
) -> bytes:
    """One JPEG of `source` at `position_s`, scaled to `width`. Blocking; ffmpeg's stderr never leaves here.

    A `film` source is a loopback `FilmSeekProxy` address: ffmpeg may speak only http and tcp to it, read only the
    plain containers of a film (never a manifest that names other inputs), and write at most `out_max_bytes`.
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
            FILM_PROTOCOLS if film else REMOTE_PROTOCOLS,
            *(["-format_whitelist", FILM_FORMATS] if film else []),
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
        except OSError:
            raise FrameUnavailable(FRAME_FAILED) from None
        if not target.is_file() or target.stat().st_size == 0:
            raise FrameUnavailable(FRAME_FAILED)
        if out_max_bytes is not None and target.stat().st_size > out_max_bytes:
            raise FrameUnavailable(FRAME_FAILED)
        return target.read_bytes()


def _header_block(headers: dict[str, str]) -> str:
    return "".join(f"{name}: {value}\r\n" for name, value in headers.items())


def youtube_stream(cfg: Config, video_id: str, fmt: str = YOUTUBE_FORMAT) -> StreamSource:
    """The direct address of a YouTube video's stream, with the headers yt-dlp says it needs, through yt-dlp.
    Blocking; failures are classified. One player client per call: the caller runs this through the gate
    with `players`, so the client this lookup asks comes from `with_player_client` and a refusal is the
    gate's to retry."""
    opts = with_player_client(
        {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            "format": fmt,
            "socket_timeout": cfg.screens.frame_timeout_s,
        }
    )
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


class FilmSeekProxy:
    """A loopback HTTP server that ffmpeg seeks through: each request for a byte range of the film is one guarded GET of
    that range from the stream address (`guarded_get`: pinned, every redirect hop checked, the host rule applied).

    Only `GET` on the random path of one film is answered; ffmpeg's own redirect following never reaches a private host
    because the proxy never hands ffmpeg a `Location`. A playlist (by path, content type or first bytes) is refused with
    a 404 and ffmpeg fails. Requests are served only while the frame grab runs.
    """

    def __init__(
        self, source: str, watched, resolver=system_resolver, *, max_bytes: int | None = None
    ):
        self.source = source
        self.watched = watched
        self.resolver = resolver
        self.max_bytes = max_bytes
        self.sent = 0
        self.token = secrets.token_urlsafe(FILM_SEEK_TOKEN_BYTES)
        self.port = 0
        self.reason: str | None = None
        self._server: asyncio.AbstractServer | None = None

    @property
    def url(self) -> str:
        return f"http://{LOOPBACK}:{self.port}/{self.token}/film.mp4"

    async def __aenter__(self) -> FilmSeekProxy:
        self._server = await asyncio.start_server(self._serve, LOOPBACK, 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(
                reader.readuntil(FILM_SEEK_HEAD_END), FILM_SEEK_HEAD_TIMEOUT_S
            )
            lines = head.decode("latin-1").split("\r\n")
            method, target, _ = (lines[0].split(" ") + ["", ""])[:3]
            headers = {}
            for line in lines[1:]:
                name, _, value = line.partition(":")
                headers[name.strip().lower()] = value.strip()
            if method not in ("GET", "HEAD") or not target.startswith(f"/{self.token}/"):
                await self._respond(writer, 404, b"")
                return
            if urlsplit(self.source).path.lower().endswith(PLAYLIST_SUFFIXES):
                self._refuse(NOT_MEDIA)
                await self._respond(writer, 404, b"")
                return
            await self._forward(writer, method, headers.get("range", ""))
        except (
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
            TimeoutError,
            OSError,
            FrameUnavailable,
        ):
            await self._respond(writer, 404, b"")
        finally:
            writer.close()

    async def read_range(self, start: int, length: int) -> bytes:
        """`length` bytes of the film from `start`, one guarded range GET (the same guards as the frame proxy).

        Only a 206 answer is trusted; anything else (or a playlist, or a refused address) reads as nothing, and
        the caller then gives up the hash. The bytes are never stored or logged.
        """
        room = self._room()
        if room is not None:
            length = min(length, room)
        if length <= 0 or urlsplit(self.source).path.lower().endswith(PLAYLIST_SUFFIXES):
            return b""
        watched = self.watched
        headers = {"Range": f"bytes={start}-{start + length - 1}", "User-Agent": BROWSER_USER_AGENT}
        try:
            async with guarded_get(
                self.source,
                allow_hosts=watched.film_stream_hosts,
                max_redirects=watched.film_max_redirects,
                timeout_s=watched.film_timeout_s,
                resolver=self.resolver,
                headers=headers,
                proxy_url=watched.rd_proxy_url(),
            ) as resp:
                kind = resp.headers.get("content-type", "").lower()
                if resp.status_code != HTTP_PARTIAL or any(
                    m in kind for m in PLAYLIST_TYPE_MARKERS
                ):
                    return b""
                body = bytearray()
                async for chunk in resp.aiter_bytes(STREAM_CHUNK_BYTES):
                    body.extend(chunk)
                    if len(body) > length:
                        break
                data = bytes(body[:length])
                self.sent += len(data)
                if self.max_bytes is not None and self.sent >= self.max_bytes:
                    self._spent()
                return data
        except RdProxyUnreachable:
            self._refuse(RD_PROXY_UNREACHABLE_REASON)
            return b""
        except RdProxyInvalid:
            self._refuse(RD_PROXY_INVALID_REASON)
            return b""
        except (UrlRejected, httpx.HTTPError, httpx.InvalidURL, OSError):
            return b""

    def _room(self) -> int | None:
        """Bytes the byte cap still allows (None without a cap)."""
        if self.max_bytes is None:
            return None
        return max(self.max_bytes - self.sent, 0)

    def _spent(self) -> None:
        self._refuse(BUDGET)

    async def _forward(self, writer: asyncio.StreamWriter, method: str, range_header: str) -> None:
        watched = self.watched
        if self._room() == 0:
            self._spent()
            await self._respond(writer, 404, b"")
            return
        request_headers = (
            {**browser_headers(), "Range": range_header} if range_header else browser_headers()
        )
        try:
            async with guarded_get(
                self.source,
                allow_hosts=watched.film_stream_hosts,
                max_redirects=watched.film_max_redirects,
                timeout_s=watched.film_timeout_s,
                resolver=self.resolver,
                headers=request_headers,
                proxy_url=watched.rd_proxy_url(),
            ) as resp:
                kind = resp.headers.get("content-type", "").lower()
                expected = HTTP_PARTIAL if range_header else HTTP_OK
                if any(m in kind for m in PLAYLIST_TYPE_MARKERS):
                    self._refuse(NOT_MEDIA)
                    await self._respond(writer, 404, b"")
                    return
                if resp.status_code != expected:
                    self._refuse(_origin_code(resp.status_code, range_header))
                    await self._respond(writer, 404, b"")
                    return
                try:
                    await self._respond_head(writer, resp)
                    if method == "HEAD":
                        return
                    async for chunk in resp.aiter_bytes(STREAM_CHUNK_BYTES):
                        room = self._room()
                        if room is not None:
                            chunk = chunk[:room]
                        self.sent += len(chunk)
                        last = room is not None and len(chunk) >= room
                        if last:
                            self._spent()
                        writer.write(chunk)
                        await writer.drain()
                        if last:
                            break
                except ConnectionError:
                    return
        except httpx.TimeoutException:
            self._refuse(ORIGIN_TIMEOUT)
            await self._respond(writer, 404, b"")
        except UrlRejected:
            self._refuse(ORIGIN_REFUSED_HOST)
            await self._respond(writer, 404, b"")
        except RdProxyUnreachable:
            self._refuse(RD_PROXY_UNREACHABLE_REASON)
            await self._respond(writer, 404, b"")
        except RdProxyInvalid:
            self._refuse(RD_PROXY_INVALID_REASON)
            await self._respond(writer, 404, b"")
        except (httpx.HTTPError, httpx.InvalidURL, OSError):
            self._refuse(ORIGIN_REFUSED_HOST)
            await self._respond(writer, 404, b"")

    def _refuse(self, reason: str) -> None:
        """The first reason the origin's answer was not the expected one; later requests of the same grab keep it."""
        if self.reason is None:
            self.reason = reason

    async def _respond_head(self, writer: asyncio.StreamWriter, resp: httpx.Response) -> None:
        lines = [f"HTTP/1.1 {resp.status_code} {resp.reason_phrase}", "Connection: close"]
        for name in ("content-type", "content-length", "content-range", "accept-ranges"):
            if name in resp.headers:
                lines.append(f"{name.title()}: {resp.headers[name]}")
        writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
        await writer.drain()

    async def _respond(self, writer: asyncio.StreamWriter, status: int, body: bytes) -> None:
        reason = "OK" if status == HTTP_OK else "Not Found" if status == 404 else "Partial Content"
        lines = [f"HTTP/1.1 {status} {reason}", "Connection: close", f"Content-Length: {len(body)}"]
        try:
            writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body)
            await writer.drain()
        except ConnectionError:
            return


def _origin_code(status: int, range_header: str) -> str:
    if status == HTTP_OK and range_header:
        return ORIGIN_NOT_RANGE
    if status == 403:
        return ORIGIN_403
    return ORIGIN_REFUSED_HOST


class ScreenFrames:
    """The JPEG of what a TV shows: a player or film frame at its position, or the focused card's thumbnail."""

    def __init__(
        self, cfg: Config, gate: YoutubeGate, store: ScreenStore, resolver=system_resolver
    ):
        self.cfg, self.gate, self.store, self.resolver = cfg, gate, store, resolver
        self.cache = FrameCache(cfg.screens.frame_cache_mb * 1024 * 1024)
        self._inflight: dict[str, asyncio.Future[bytes]] = {}
        self._grabs = asyncio.Semaphore(cfg.screens.frame_max_concurrent)

    async def frame(self, state: dict[str, Any], *, exact: bool = False) -> bytes:
        """The picture of `state`. `exact` (a research question) takes a film or a YouTube video at its exact position
        (films and videos in `FILM_EXACT_BUCKET_S` buckets); otherwise the position is rounded to `frame_position_step_s`
        (watch-along, the TV)."""
        screens = self.cfg.screens
        step = screens.frame_position_step_s
        position = state.get("position_s") or 0.0
        if state.get("screen") == "player" and state.get("video_id"):
            return await self._video(state["video_id"], position, exact=exact)
        film = state.get("film") or {}
        if state.get("screen") == "film" and film.get("stream_url"):
            source = film["stream_url"]
            identity = film.get("id") or source
            key = "film:" + hashlib.sha256(identity.encode()).hexdigest()
            return await self._film(key, source, position, step, exact=exact)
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
        self, source: str, position: float, *, headers: dict[str, str] | None = None
    ) -> bytes:
        async with self._grabs:
            return await self._run_grab(source, position, headers=headers)

    async def _run_grab(
        self,
        source: str,
        position: float,
        *,
        headers: dict[str, str] | None = None,
        film: bool = False,
    ) -> bytes:
        screens = self.cfg.screens
        return await asyncio.to_thread(
            grab_frame,
            source,
            position,
            screens.frame_width,
            screens.frame_timeout_s,
            **({"headers": headers} if headers else {}),
            **({"film": True, "out_max_bytes": screens.frame_max_bytes} if film else {}),
        )

    async def _video(self, video_id: str, position: float, *, exact: bool = False) -> bytes:
        if exact:
            bucket = round(max(0.0, position), 3)
            key = f"yt:{video_id}@exact{exact_bucket_of(position):.1f}"
        else:
            bucket = bucket_of(position, self.cfg.screens.frame_position_step_s)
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
                    resolve,
                    BACKGROUND,
                    key=video_id,
                    classes=(CLASS_MEDIA,),
                    players=media_clients(self.cfg.youtube.player_clients),
                    forbidden_backoff_s=self.cfg.youtube.forbidden_backoff_s,
                )
            except YoutubeError:
                raise FrameUnavailable(YOUTUBE_DOWN) from None
            return await self._grab(stream.url, bucket, headers=stream.headers)

        return await self._shared(key, make)

    async def _film(
        self, source_key: str, source: str, position: float, step: int, *, exact: bool = False
    ) -> bytes:
        if exact:
            at = round(max(0.0, position), 3)
            key = f"{source_key}@exact{exact_bucket_of(position):.1f}"
        else:
            at = bucket_of(position, step)
            key = f"{source_key}@{at}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        if urlsplit(source).path.lower().endswith(PLAYLIST_SUFFIXES):
            raise FrameUnavailable(NO_PICTURE)

        async def make() -> bytes:
            async with self._grabs:
                async with FilmSeekProxy(source, self.cfg.cuts.watched, self.resolver) as proxy:
                    try:
                        return await self._run_grab(proxy.url, at, film=True)
                    except FrameUnavailable as exc:
                        if proxy.reason is None:
                            raise
                        host = urlsplit(source).hostname or "unknown"
                        log.info("film frame refused: %s (host %s)", proxy.reason, host)
                        raise FrameUnavailable(str(exc), reason=proxy.reason) from None

        return await self._shared(key, make)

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
        self,
        cfg: Config,
        db: Database,
        auth,
        user_providers,
        content,
        llm,
        frames: ScreenFrames | None = None,
        clock=time.time,
    ):
        self.cfg, self.db, self.auth = cfg, db, auth
        self.user_providers, self.content, self.llm = user_providers, content, llm
        self.frames = frames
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
            self._set(
                int(row["id"]),
                ASK_QUEUED,
                error=None,
                answer=None,
                frame_url=None,
                frame=None,
            )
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
            stored = await self._store_frame(ask_id, json.loads(row["screen"]))
            answer, frame_url = await asyncio.wait_for(
                self._answer(user, row, stored), timeout=self.cfg.screens.ask_timeout_s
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

    async def _answer(self, user: UserConfig, row, stored: bool) -> tuple[str, str | None]:
        state = json.loads(row["screen"])
        frame_url = ASK_FRAME_ROUTE.format(id=row["id"]) if stored else None
        if state.get("screen") == "player" and state.get("video_id"):
            text = await self._video_answer(user, row["question"], state)
        else:
            text = await self.llm.chat(
                self.cfg.llm.route_task(ROUTE_SCREEN_QUESTION, self.cfg.llm.summary),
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

    async def _store_frame(self, ask_id: int, state: dict[str, Any]) -> bool:
        """The picture of the ask's own screen, kept with the ask so its link shows it later, not today's screen."""
        if self.frames is None or not _has_picture(state):
            return False
        try:
            jpeg = await self.frames.frame(state, exact=True)
        except (FrameUnavailable, YoutubeError):
            return False
        self.db.execute("UPDATE screen_asks SET frame=? WHERE id=?", [jpeg, ask_id])
        return True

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
        if answer is not None and "next" not in answer["state"]:
            derived = next_episode(svc.db, answer["state"])
            if derived is not None:
                answer = {**answer, "state": {**answer["state"], "next": derived}}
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
            f"SELECT {ASK_VIEW_COLUMNS} FROM screen_asks"
            " WHERE user=? AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?",
            [user.name, after, after or 0, limit],
        )
        return {"asks": [ask_view(r) for r in rows]}

    @app.get("/v1/me/screen/asks/{ask_id}")
    async def me_screen_ask_one(ask_id: int, user: UserConfig = Depends(current_user)):
        row = svc.db.one(
            f"SELECT {ASK_VIEW_COLUMNS} FROM screen_asks WHERE id=? AND user=?",
            [ask_id, user.name],
        )
        if row is None:
            raise HTTPException(404, "no such ask")
        return ask_view(row)

    @app.get("/v1/me/screen/asks/{ask_id}/frame")
    async def me_screen_ask_frame(ask_id: int, user: UserConfig = Depends(current_user)):
        """The picture stored with the ask: what the TV showed when it was answered, whenever it is asked for."""
        row = svc.db.one("SELECT frame FROM screen_asks WHERE id=? AND user=?", [ask_id, user.name])
        if row is None or row["frame"] is None:
            raise HTTPException(404, "no frame")
        return Response(
            bytes(row["frame"]),
            media_type="image/jpeg",
            headers={"Cache-Control": f"private, max-age={ASK_FRAME_MAX_AGE_S}"},
        )
