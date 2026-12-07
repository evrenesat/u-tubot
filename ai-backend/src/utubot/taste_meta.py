"""The title facts the taste profile reads: genres, year, runtime, languages and cast of each title the user touched.

The same catalogue as `film_episodes.py` (`[films] meta_url`, Cinemeta by default), read as `/meta/<type>/<imdb>.json`.
Only the IMDb id and the type leave the server. A pass runs in the background (the daily pass and a debounced recompute
step), never on a request path. It fills `taste_title_meta` for the titles the user touched and skips those already
known; a failed fetch is retried with a doubling wait (`[taste] meta_retry_s`, capped at `meta_retry_max_s`), and one
pass fetches at most `meta_per_run` titles.
"""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from .config import FilmsConfig, TasteConfig
from .db import Database
from .episode_titles import MAX_NAME_CHARS, META_LIMIT_BYTES, clean_name
from .films import FilmRefused
from .urlguard import Resolver, UrlRejected, guarded_get, system_resolver

MS_PER_S = 1000
MOVIE, SERIES = "movie", "series"
MAX_FACTS = 50
YEAR_RE = r"(\d{4})"


def meta_url(meta_url: str, kind: str, imdb_id: str) -> str:
    return f"{meta_url.rstrip('/')}/meta/{quote(kind, safe='')}/{quote(imdb_id, safe='')}.json"


def _year(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value if 1800 <= value <= 3000 else None
    if isinstance(value, str):
        head = value.strip()[:4]
        if head.isdigit() and 1800 <= int(head) <= 3000:
            return int(head)
    return None


def _runtime(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and 0 < value < 100000:
        return int(value)
    if isinstance(value, str):
        digits = "".join(ch for ch in value.split()[0] if ch.isdigit()) if value.split() else ""
        if digits and 0 < int(digits) < 100000:
            return int(digits)
    return None


def _names(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        name = clean_name(item)[:MAX_NAME_CHARS]
        if name and name not in out:
            out.append(name)
        if len(out) >= MAX_FACTS:
            break
    return out


def facts_of(meta: Any) -> dict[str, Any]:
    """The facts of one title's meta, cleaned: a missing or malformed field is empty, never an error."""
    if not isinstance(meta, dict):
        return {"genres": [], "year": None, "runtime_min": None, "languages": [], "cast": []}
    language = meta.get("language")
    languages = _names(meta.get("languages")) or _names(language)
    return {
        "genres": _names(meta.get("genres")),
        "year": _year(meta.get("year") or meta.get("releaseInfo")),
        "runtime_min": _runtime(meta.get("runtime")),
        "languages": languages,
        "cast": _names(meta.get("cast")),
    }


class TasteMeta:
    """Fills `taste_title_meta` for the titles a user touched, in the background and off the request path."""

    def __init__(
        self,
        db: Database,
        cfg: FilmsConfig,
        taste: TasteConfig,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock: Any = time.time,
    ) -> None:
        self.db = db
        self.cfg = cfg
        self.taste = taste
        self.transport = transport
        self.resolver = resolver
        self.clock = clock

    def _now_ms(self) -> int:
        return int(self.clock() * MS_PER_S)

    def missing(self, user: str) -> list[tuple[str, str]]:
        """The (title_id, type) pairs the user touched that have no facts stored and are not waiting for a retry."""
        now = self._now_ms()
        rows = self.db.all(
            "SELECT t.title_id, t.type FROM film_titles t"
            " LEFT JOIN taste_title_meta m ON m.title_id=t.title_id"
            " LEFT JOIN taste_meta_state s ON s.title_id=t.title_id"
            " WHERE t.user=? AND m.title_id IS NULL AND (s.next_ms IS NULL OR s.next_ms<=?)"
            " ORDER BY t.updated_ms DESC, t.title_id",
            [user, now],
        )
        return [(row["title_id"], SERIES if row["type"] == SERIES else MOVIE) for row in rows]

    async def fill(self, user: str) -> int:
        """Fetch the facts of up to `meta_per_run` missing titles. Returns how many were stored."""
        stored = 0
        for title_id, kind in self.missing(user)[: self.taste.meta_per_run]:
            if await self.fetch_one(title_id, kind):
                stored += 1
        return stored

    async def fetch_one(self, title_id: str, kind: str) -> bool:
        now = self._now_ms()
        try:
            raw = await self._get(meta_url(self.cfg.meta_url, kind, title_id))
            data = json.loads(raw)
            meta = data.get("meta") if isinstance(data, dict) else None
            if not isinstance(meta, dict):
                raise FilmRefused("The meta service named no title.", reason="service")
        except (FilmRefused, ValueError) as exc:
            self._note_failure(
                title_id, now, getattr(exc, "message", "The meta service answered nonsense.")
            )
            return False
        facts = facts_of(meta)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO taste_title_meta(title_id,genres,year,runtime_min,updated_ms,languages,cast_names,type)"
                " VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(title_id) DO UPDATE SET genres=excluded.genres,"
                " year=excluded.year, runtime_min=excluded.runtime_min, updated_ms=excluded.updated_ms,"
                " languages=excluded.languages, cast_names=excluded.cast_names, type=excluded.type",
                [
                    title_id,
                    json.dumps(facts["genres"]),
                    facts["year"],
                    facts["runtime_min"],
                    now,
                    json.dumps(facts["languages"]),
                    json.dumps(facts["cast"]),
                    kind,
                ],
            )
            conn.execute(
                "INSERT INTO taste_meta_state(title_id,fetched_ms,ok_ms,attempts,next_ms,error) VALUES(?,?,?,0,0,'')"
                " ON CONFLICT(title_id) DO UPDATE SET fetched_ms=excluded.fetched_ms, ok_ms=excluded.ok_ms,"
                " attempts=0, next_ms=0, error=''",
                [title_id, now, now],
            )
        return True

    def _note_failure(self, title_id: str, now: int, message: str) -> None:
        row = self.db.one("SELECT attempts FROM taste_meta_state WHERE title_id=?", [title_id])
        attempts = (row["attempts"] if row is not None else 0) + 1
        wait_s = min(
            self.taste.meta_retry_s * (2 ** (attempts - 1)),
            self.taste.meta_retry_max_s,
        )
        self.db.execute(
            "INSERT INTO taste_meta_state(title_id,fetched_ms,ok_ms,attempts,next_ms,error) VALUES(?,?,NULL,?,?,?)"
            " ON CONFLICT(title_id) DO UPDATE SET fetched_ms=excluded.fetched_ms, attempts=excluded.attempts,"
            " next_ms=excluded.next_ms, error=excluded.error",
            [title_id, now, attempts, now + int(wait_s * MS_PER_S), message[:MAX_NAME_CHARS]],
        )

    async def _get(self, url: str) -> bytes:
        body = bytearray()
        host = urlsplit(self.cfg.meta_url).hostname or ""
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
