"""The episode list of each series, kept on the server (`film_episodes`, `film_episode_lists`).

One list per series, the same catalogue the TV reads (`[films] meta_url`, Cinemeta by default). It is refreshed when a series
progress row is written and its list is missing or a day old, and by the daily pass of `FilmsLibrary.run`. A failed or empty
answer keeps the list that was there and records the attempt and its error. Only the IMDb id of the series leaves the server.

Each row keeps what one episode's details show (UTB-1255): its name, a short synopsis, the air date, the episode's own IMDb id
and runtime, and a still image address. A field the catalogue leaves empty is kept empty; an address is kept only from an https
host (a screen may load it on its own). The list head also keeps the series' cast (UTB-1094-2): the actors of the catalogue
item and, when it names them, the characters they play.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from .config import FilmsConfig
from .db import Database
from .episode_titles import MAX_NAME_CHARS, META_LIMIT_BYTES, clean_name
from .film_states import IMDB_RE, WATCHED
from .films import FilmRefused, meta_series_url
from .urlguard import Resolver, UrlRejected, guarded_get, system_resolver

MS_PER_S = 1000
SERIES = "series"
# A series' cast can name dozens of actors; the list kept for the recogniser stops here (UTB-1094-2)
MAX_CAST = 30
# A runtime past this is junk, not a long film: read as unknown (the same bound the TV's reader uses)
MAX_RUNTIME_MIN = 100_000


def _released_ms(value: Any) -> int | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return int(parsed.timestamp() * MS_PER_S)


_RUNTIME_HOURS = re.compile(r"(\d{1,9})\s*h")
_RUNTIME_MINS = re.compile(r"(\d{1,9})\s*m(?:in)?")


def _runtime_min(value: Any) -> int | None:
    """The catalogue's `runtime` as whole minutes: "45", 45, "45 min", "90 minutes", "1h 5min", "1 hr 5 min",
    "2 hours 5 minutes" and "1h 5min 30s" work; anything else is None. The TV's reader (`UtubotFilmsCatalog.runtimeMinutes`)
    reads the same shapes; a runtime past MAX_RUNTIME_MIN minutes or not a number at all reads as nothing here and 0 there."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value) or value <= 0:
            return None
        minutes = int(value)
        return minutes if minutes <= MAX_RUNTIME_MIN else None
    text = str(value).strip().lower()
    if not text:
        return None
    hours = _RUNTIME_HOURS.search(text)
    minutes = _RUNTIME_MINS.search(text)
    if hours is None and minutes is None:
        try:
            total = int(text)
        except ValueError:
            return None
    else:
        total = (int(hours.group(1)) if hours else 0) * 60 + (
            int(minutes.group(1)) if minutes else 0
        )
    return total if 0 < total <= MAX_RUNTIME_MIN else None


def _still(value: Any) -> str:
    """An image address a screen can load on its own: only an https address is kept, empty otherwise."""
    if not isinstance(value, str):
        return ""
    address = value.strip()
    if not address.lower().startswith("https://"):
        return ""
    try:
        return address if urlsplit(address).netloc else ""
    except ValueError:
        return ""


def _cast_names(raw: str | None) -> list[str]:
    """The kept `cast_json` as a list of names; anything unreadable is no cast, never an error."""
    try:
        names = json.loads(raw or "[]")
    except ValueError:
        return []
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []


def _cast_json(meta: Any) -> str:
    """The series' cast (Cinemeta `meta.cast`, text only), capped: `name (character)` when the item names the
    character it plays, else the name; '' when there is none."""
    names: list[str] = []
    for item in (
        meta.get("cast") if isinstance(meta, dict) and isinstance(meta.get("cast"), list) else []
    ):
        name = clean_name(item.get("name") if isinstance(item, dict) else item)
        character = clean_name(item.get("character")) if isinstance(item, dict) else ""
        if name and character:
            name = f"{name} ({character})"
        if name and name not in names:
            names.append(name)
    return json.dumps(names[:MAX_CAST], ensure_ascii=False) if names else ""


def _episode_rows(
    videos: Any, synopsis_chars: int = 0
) -> list[tuple[int, int, str, int | None, str, str, int | None, str]]:
    rows: dict[tuple[int, int], tuple[int, int, str, int | None, str, str, int | None, str]] = {}
    for video in videos if isinstance(videos, list) else []:
        if not isinstance(video, dict):
            continue
        try:
            season, number = (
                int(video.get("season")),
                int(video.get("episode", video.get("number"))),
            )
        except (TypeError, ValueError):
            continue
        if season < 1 or number < 1:
            continue
        name = clean_name(video.get("name")) or clean_name(video.get("title"))
        # A synopsis is not a name: its whitespace is flattened, but the name's 200-character cut does not apply,
        # else episode_synopsis_chars (500) could never be reached
        description = video.get("description") or video.get("overview") or ""
        synopsis = " ".join(description.split()) if isinstance(description, str) else ""
        if synopsis_chars > 0:
            synopsis = synopsis[:synopsis_chars]
        own = str(video.get("imdb_id") or video.get("id") or "")
        if not IMDB_RE.match(own):
            own = ""
        rows[(season, number)] = (
            season,
            number,
            name[:MAX_NAME_CHARS],
            _released_ms(video.get("released")),
            synopsis,
            own,
            _runtime_min(video.get("runtime")),
            _still(video.get("thumb") or video.get("thumbnail")),
        )
    return [rows[key] for key in sorted(rows)]


class FilmEpisodes:
    """Reads and keeps the episode list of each series; refreshes lists on writes and daily."""

    def __init__(
        self,
        db: Database,
        cfg: FilmsConfig,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock: Any = time.time,
    ) -> None:
        self.db = db
        self.cfg = cfg
        self.transport = transport
        self.resolver = resolver
        self.clock = clock
        self._tasks: dict[str, asyncio.Task] = {}

    def _now_ms(self) -> int:
        return int(self.clock() * MS_PER_S)

    def list_of(self, title_id: str) -> dict[str, Any] | None:
        head = self.db.one("SELECT * FROM film_episode_lists WHERE title_id=?", [title_id])
        if head is None:
            return None
        episodes = self.db.all(
            "SELECT season, episode, name, released_ms, synopsis, imdb_id, runtime_min, still"
            " FROM film_episodes WHERE title_id=? ORDER BY season, episode",
            [title_id],
        )
        return {
            "title_id": title_id,
            "fetched_ms": head["fetched_ms"],
            "ok_ms": head["ok_ms"],
            "episode_count": head["episode_count"],
            "error": head["error"],
            "episodes": [
                {
                    "season": row["season"],
                    "episode": row["episode"],
                    "name": row["name"],
                    "released_ms": row["released_ms"],
                    "synopsis": row["synopsis"] or "",
                    "imdb_id": row["imdb_id"] or "",
                    "runtime_min": row["runtime_min"],
                    "still": row["still"] or "",
                }
                for row in episodes
            ],
            "cast": _cast_names(head["cast_json"]),
        }

    def due(self, title_id: str) -> bool:
        head = self.db.one(
            "SELECT fetched_ms, ok_ms, error FROM film_episode_lists WHERE title_id=?", [title_id]
        )
        if head is None:
            return True
        now = self._now_ms()
        if head["error"]:
            return now - head["fetched_ms"] >= self.cfg.episodes_retry_s * MS_PER_S
        return now - (head["ok_ms"] or 0) >= self.cfg.episodes_max_age_s * MS_PER_S

    def kick(self, title_id: str) -> bool:
        """Start a background refresh of one series when its list is due; True when one was started."""
        running = self._tasks.get(title_id)
        if running is not None and not running.done():
            return False
        if not self.due(title_id):
            return False
        self._tasks[title_id] = asyncio.create_task(self.refresh(title_id))
        return True

    async def drain(self) -> None:
        pending = [task for task in self._tasks.values() if not task.done()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    def due_titles(self) -> list[str]:
        """Series with a live progress row or a watched episode: the titles the daily pass refreshes."""
        rows = self.db.all(
            "SELECT DISTINCT title_id FROM film_progress WHERE type=? AND removed=0 AND duration_ms>0"
            " UNION SELECT DISTINCT title_id FROM film_states WHERE state=? AND value=1 AND video_id<>''",
            [SERIES, WATCHED],
        )
        return sorted(row["title_id"] for row in rows)

    async def refresh_due(self) -> int:
        """Refresh every due series of the pass. Returns how many lists were fetched."""
        done = 0
        for title_id in self.due_titles():
            if self.due(title_id):
                await self.refresh(title_id)
                done += 1
        return done

    async def refresh(self, title_id: str) -> bool:
        """Fetch the series from the catalogue and store its list. A failure keeps the old list. True when stored."""
        now = self._now_ms()
        try:
            meta = await self._fetch(title_id)
        except FilmRefused as exc:
            self._note_failure(title_id, now, exc.message)
            return False
        rows = _episode_rows(meta.get("videos"), self.cfg.episode_synopsis_chars)
        if not rows:
            self._note_failure(title_id, now, "The meta service names no episode.")
            return False
        cast = _cast_json(meta)
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM film_episodes WHERE title_id=?", [title_id])
            conn.executemany(
                "INSERT INTO film_episodes(title_id,season,episode,name,released_ms,synopsis,imdb_id,runtime_min,still)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                [
                    (title_id, season, number, name, released, synopsis, own, runtime, still)
                    for season, number, name, released, synopsis, own, runtime, still in rows
                ],
            )
            conn.execute(
                "INSERT INTO film_episode_lists(title_id,fetched_ms,ok_ms,episode_count,error,cast_json) VALUES(?,?,?,?,'',?)"
                " ON CONFLICT(title_id) DO UPDATE SET fetched_ms=excluded.fetched_ms, ok_ms=excluded.ok_ms,"
                " episode_count=excluded.episode_count, error='', cast_json=excluded.cast_json",
                [title_id, now, now, len(rows), cast],
            )
        return True

    def _note_failure(self, title_id: str, now: int, message: str) -> None:
        self.db.execute(
            "INSERT INTO film_episode_lists(title_id,fetched_ms,ok_ms,episode_count,error) VALUES(?,?,NULL,0,?)"
            " ON CONFLICT(title_id) DO UPDATE SET fetched_ms=excluded.fetched_ms, error=excluded.error",
            [title_id, now, message],
        )

    async def _fetch(self, title_id: str) -> dict[str, Any]:
        url = meta_series_url(self.cfg.meta_url, title_id)
        host = urlsplit(self.cfg.meta_url).hostname or ""
        raw = await self._get(url, host)
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise FilmRefused("The meta service answered nonsense.", reason="service") from exc
        meta = data.get("meta") if isinstance(data, dict) else None
        return meta if isinstance(meta, dict) else {}

    async def _get(self, url: str, host: str) -> bytes:
        body = bytearray()
        try:
            async with guarded_get(
                url,
                allow_hosts=[host],
                max_redirects=3,
                timeout_s=self.cfg.timeout_s,
                transport=self.transport,
                resolver=self.resolver,
            ) as resp:
                if resp.status_code >= 400:
                    raise FilmRefused(
                        f"The meta service answered HTTP {resp.status_code}.", reason="service"
                    )
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > META_LIMIT_BYTES:
                        raise FilmRefused("The meta answer was too large.", reason="service")
        except UrlRejected as exc:
            raise FilmRefused(f"The meta address was refused: {exc}.", reason="service") from exc
        except httpx.HTTPError as exc:
            raise FilmRefused("The meta service could not be reached.", reason="service") from exc
        return bytes(body)
