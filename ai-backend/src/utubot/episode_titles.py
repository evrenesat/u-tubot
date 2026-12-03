"""The name of an episode, asked from the Stremio meta add-on by IMDb id and cached on the server.

The TV tries its own copies first (the series meta it has in memory, the one it fetches itself, the file name). When those give no
name it asks `GET /v1/films/episode-title`, which reads the series meta (`meta.videos[]` with `season`, `episode` and `name` or `title`)
from `[films] meta_url`, and keeps the answer in `film_episode_titles`, so the next viewer of the episode gets it without a call. The
TV also pushes a name it found (`POST`), so the cache fills from both sides. Only the IMDb id, season and episode leave the server.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from .db import Database
from .films import FilmRefused
from .urlguard import Resolver, UrlRejected, guarded_get, system_resolver

MAX_NAME_CHARS = 200
IMDB_RE = re.compile(r"^tt\d{5,10}$")
META_LIMIT_BYTES = 4 * 1024 * 1024


def _clean(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    return " ".join(text.split())[:MAX_NAME_CHARS]


def episode_name(meta: dict[str, Any], season: int, episode: int) -> str:
    """The name of one episode in a series meta, "" when the meta has none."""
    videos = meta.get("videos") if isinstance(meta, dict) else None
    for video in videos or []:
        if not isinstance(video, dict):
            continue
        if video.get("season") == season and video.get("episode", video.get("number")) == episode:
            name = _clean(video.get("name")) or _clean(video.get("title"))
            if name:
                return name
    return ""


class EpisodeTitles:
    """Reads the episode names of a series from the meta add-on and keeps them per episode."""

    def __init__(
        self,
        db: Database,
        meta_url: str,
        timeout_s: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock=time.time,
    ) -> None:
        self.db = db
        self.meta_url = meta_url
        self.timeout_s = timeout_s
        self.transport = transport
        self.resolver = resolver
        self.clock = clock

    def stored(self, title_id: str, season: int, episode: int) -> str:
        row = self.db.one(
            "SELECT name FROM film_episode_titles WHERE title_id=? AND season=? AND episode=?",
            [title_id, season, episode],
        )
        return row["name"] if row else ""

    def remember(self, title_id: str, season: int, episode: int, name: str) -> str:
        name = _clean(name)
        if not name:
            return ""
        self.db.execute(
            "INSERT INTO film_episode_titles(title_id,season,episode,name,updated_ms) VALUES(?,?,?,?,?)"
            " ON CONFLICT(title_id,season,episode) DO UPDATE SET name=excluded.name, updated_ms=excluded.updated_ms",
            [title_id, season, episode, name, int(self.clock() * 1000)],
        )
        return name

    async def lookup(self, title_id: str, season: int, episode: int) -> str:
        """The stored name, else the meta add-on's; "" when the add-on has none. Raises FilmRefused when the add-on cannot be read."""
        known = self.stored(title_id, season, episode)
        if known:
            return known
        url = f"{self.meta_url.rstrip('/')}/meta/series/{quote(title_id, safe='')}.json"
        host = urlsplit(self.meta_url).hostname or ""
        raw = await self._get(url, host)
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise FilmRefused("The meta service answered nonsense.", reason="service") from exc
        meta = data.get("meta") if isinstance(data, dict) else None
        name = episode_name(meta if isinstance(meta, dict) else {}, season, episode)
        return self.remember(title_id, season, episode, name) if name else ""

    async def _get(self, url: str, host: str) -> bytes:
        body = bytearray()
        try:
            async with guarded_get(
                url,
                allow_hosts=[host],
                max_redirects=3,
                timeout_s=self.timeout_s,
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
