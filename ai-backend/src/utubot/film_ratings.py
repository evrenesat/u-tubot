"""The scores of a film or series (IMDb, Rotten Tomatoes), asked by IMDb id and kept on the server.

One public ratings service answers by IMDb id (``[films.ratings] url``, OMDb by default): its ``imdbRating``
is the IMDb score out of ten and its ``Ratings`` list carries the Rotten Tomatoes ones (the critics' score,
and an audience score when the service names one). The key the service needs is *named* by ``api_key_env``
and read from the environment when a title is fetched; it is never stored, never logged and never sent to a
client. Scores are kept in ``film_ratings`` for ``ttl_s``; a title the service does not know, or one whose
fetch failed, is asked again after ``retry_s``. Without the key the feature is off and every answer says
``enabled: false`` (the clients then show no score and ask no more).

Only the IMDb id leaves the server: no user, no title name, nothing about the viewer.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from .config import FilmRatingsConfig
from .db import Database
from .films import FilmRefused
from .urlguard import RequestTooLarge, Resolver, UrlRejected, guarded_request, system_resolver

MS_PER_S = 1000
NOT_A_NUMBER = "n/a"
PERCENT_RE = re.compile(r"(\d{1,3})\s*%")
NUMBER_RE = re.compile(r"^\d{1,3}(?:\.\d{1,2})?$")


def _score(text: Any) -> float | None:
    """An IMDb score ("8.9") as a float; None for "N/A", a missing value or nonsense."""
    if not isinstance(text, str):
        return None
    value = text.strip()
    if not value or value.casefold() == NOT_A_NUMBER or not NUMBER_RE.match(value):
        return None
    try:
        return float(value)
    except ValueError:  # pragma: no cover - NUMBER_RE accepted it
        return None


def _percent(text: Any) -> int | None:
    """A Rotten Tomatoes score ("91%") as a whole percent; None when the value says none."""
    if not isinstance(text, str):
        return None
    match = PERCENT_RE.search(text)
    return int(match.group(1)) if match else None


def _count(text: Any) -> int | None:
    """A vote count ("1,903,221") as an int; None when it is not one."""
    if not isinstance(text, str):
        return None
    digits = text.replace(",", "").strip()
    return int(digits) if digits.isdigit() else None


def _tomatoes(body: dict[str, Any]) -> tuple[int | None, int | None]:
    """The (critics, audience) percent of a Rotten Tomatoes entry of the service's ``Ratings`` list."""
    critics: int | None = None
    audience: int | None = None
    for entry in body.get("Ratings") or []:
        if not isinstance(entry, dict):
            continue
        source = str(entry.get("Source") or "").casefold()
        if "tomato" not in source and "tomatometer" not in source:
            continue
        value = _percent(entry.get("Value"))
        if value is None:
            continue
        if "audience" in source:
            audience = value
        elif critics is None:
            critics = value
    return critics, audience


def scores(body: Any) -> dict[str, Any] | None:
    """The scores of one answer of the ratings service; None when it names no title (a bad key, an
    unknown title, an outage). The IMDb score comes from ``imdbRating``, the Rotten Tomatoes ones from
    the ``Ratings`` list, whichever of the two sources names an audience score."""
    if not isinstance(body, dict):
        return None
    answer = body.get("Response")
    if answer is False or (isinstance(answer, str) and answer.casefold() == "false"):
        return None
    critics, audience = _tomatoes(body)
    imdb = _score(body.get("imdbRating"))
    if imdb is None and critics is None and audience is None:
        return None
    kind = str(body.get("Type") or "")
    return {
        "type": kind if kind in ("movie", "series") else "",
        "imdb": imdb,
        "imdb_votes": _count(body.get("imdbVotes")),
        "rt_critics": critics,
        "rt_audience": audience,
        "year": str(body.get("Year") or "")[:16],
        "runtime": str(body.get("Runtime") or "")[:16],
    }


class FilmRatings:
    """Reads the scores of a title from the ratings service and keeps them; a client only reads."""

    def __init__(
        self,
        db: Database,
        cfg: FilmRatingsConfig,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock: Any = time.time,
    ) -> None:
        self.db = db
        self.cfg = cfg
        self.transport = transport
        self.resolver = resolver
        self.clock = clock

    def enabled(self) -> bool:
        """Whether the service can be asked at all: its key is named by the config and set in the environment."""
        return bool(self.cfg.api_key_env) and bool(os.environ.get(self.cfg.api_key_env))

    def _now_ms(self) -> int:
        return int(self.clock() * MS_PER_S)

    def stored(self, title_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM film_ratings WHERE title_id=?", [title_id])
        return public(title_id, row) if row else None

    def due(self, title_id: str) -> bool:
        row = self.db.one(
            "SELECT fetched_ms, ok_ms, error FROM film_ratings WHERE title_id=?", [title_id]
        )
        if row is None:
            return True
        now = self._now_ms()
        age = row["fetched_ms"]
        if not row["error"]:
            age = row["ok_ms"] or age
        return now - age >= (self.cfg.retry_s if row["error"] else self.cfg.ttl_s) * MS_PER_S

    async def items(self, ids: list[str]) -> list[dict[str, Any]]:
        """The scores of `ids` in the order asked: what is stored, one fetch each for what is due.

        At most ``max_ids`` are fetched by one call; the rest are answered from what is stored. A title
        that cannot be read answers its error and no score, and is not asked again before ``retry_s``.
        Without the key the feature is off: no items at all, what is stored is not answered (the wire
        contract and the clients read `enabled: false` as "no scores anywhere").
        """
        wanted = list(dict.fromkeys(ids))[: self.cfg.max_ids]
        if not self.enabled():
            return []

        pending = [title_id for title_id in wanted if self.due(title_id)]
        if pending:
            gate = asyncio.Semaphore(self.cfg.max_parallel)

            async def one(title_id: str) -> None:
                async with gate:
                    await self.refresh(title_id)

            try:
                # one call never waits longer than the service's own timeout: the titles left are answered
                # from what is stored and asked again at the next open
                await asyncio.wait_for(
                    asyncio.gather(*(one(title_id) for title_id in pending)), self.cfg.timeout_s
                )
            except TimeoutError:
                pass

        return [item for item in (self.stored(title_id) for title_id in wanted) if item]

    async def refresh(self, title_id: str) -> bool:
        """Ask the service for one title and keep the answer. True when a score was stored."""
        try:
            found = scores(await self._fetch(title_id))
        except FilmRefused as exc:
            self._note_failure(title_id, exc.message)
            return False
        if found is None:
            self._note_failure(title_id, "The ratings service names no score for this title.")
            return False
        now = self._now_ms()
        self.db.execute(
            "INSERT INTO film_ratings(title_id,type,imdb,imdb_votes,rt_critics,rt_audience,year,runtime,"
            " fetched_ms,ok_ms,error) VALUES(?,?,?,?,?,?,?,?,?,?,'') ON CONFLICT(title_id) DO UPDATE SET"
            " type=excluded.type, imdb=excluded.imdb, imdb_votes=excluded.imdb_votes,"
            " rt_critics=excluded.rt_critics, rt_audience=excluded.rt_audience, year=excluded.year,"
            " runtime=excluded.runtime, fetched_ms=excluded.fetched_ms, ok_ms=excluded.ok_ms, error=''",
            [
                title_id,
                found["type"],
                found["imdb"],
                found["imdb_votes"],
                found["rt_critics"],
                found["rt_audience"],
                found["year"],
                found["runtime"],
                now,
                now,
            ],
        )
        return True

    def _note_failure(self, title_id: str, message: str) -> None:
        self.db.execute(
            "INSERT INTO film_ratings(title_id,fetched_ms,error) VALUES(?,?,?) ON CONFLICT(title_id)"
            " DO UPDATE SET fetched_ms=excluded.fetched_ms, error=excluded.error",
            [title_id, self._now_ms(), message],
        )

    async def _fetch(self, title_id: str) -> Any:
        host = urlsplit(self.cfg.url).hostname or ""
        key = os.environ.get(self.cfg.api_key_env or "")
        try:
            status, raw = await guarded_request(
                "GET",
                self.cfg.url,
                allow_hosts=[host],
                max_redirects=2,
                timeout_s=self.cfg.timeout_s,
                limit=self.cfg.max_bytes,
                transport=self.transport,
                resolver=self.resolver,
                query={"apikey": key or "", "i": title_id, "plot": "no"},
            )
        except UrlRejected as exc:
            raise FilmRefused("The ratings address was refused.", reason="service") from exc
        except RequestTooLarge:
            raise FilmRefused("The ratings answer was too large.", reason="service") from None
        except httpx.HTTPError as exc:
            raise FilmRefused(
                "The ratings service could not be reached.", reason="service"
            ) from exc
        if status >= 400:
            raise FilmRefused(f"The ratings service answered HTTP {status}.", reason="service")
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise FilmRefused("The ratings service answered nonsense.", reason="service") from exc


def public(title_id: str, row: Any) -> dict[str, Any]:
    """One stored row as the wire item: the scores, when they were read, and why not when they were not."""
    return {
        "id": title_id,
        "type": row["type"] or "",
        "imdb": row["imdb"],
        "imdb_votes": row["imdb_votes"],
        "rt_critics": row["rt_critics"],
        "rt_audience": row["rt_audience"],
        "year": row["year"] or "",
        "runtime": row["runtime"] or "",
        "fetched_ms": row["fetched_ms"],
        "ok_ms": row["ok_ms"],
        "error": row["error"] or "",
    }
