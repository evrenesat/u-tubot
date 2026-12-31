"""The scores of a film or series (IMDb, Rotten Tomatoes), kept on the server.

The IMDb score and votes of a series and its episodes come from IMDb's daily files (`title.ratings.tsv.gz` and
`title.episode.tsv.gz`, ``[films.ratings] imdb_ratings_url`` / ``imdb_episode_url``): a daily pass streams them,
keeps only the rows of the series in the owner's lists, checks free disk first and deletes the downloads, with no
key (`refresh_daily`). The public ratings service (``[films.ratings] url``, OMDb by default) answers the Rotten
Tomatoes scores and the rest of a title's facts by IMDb id: its ``imdbRating`` is the IMDb score out of ten and its
``Ratings`` list carries the Rotten Tomatoes ones. The key the service needs is *named* by ``api_key_env`` and read
from the environment when a title is fetched; it is never stored, never logged and never sent to a client.

Scores are kept in ``film_ratings`` for ``ttl_s`` and the IMDb file's scores in ``film_imdb_ratings`` /
``film_imdb_episodes``. The IMDb file's score wins when known; without the key the IMDb score is still answered.
A title the service does not know, or one whose fetch failed, is asked again after ``retry_s``. Only the IMDb id
leaves the server: no user, no title name, nothing about the viewer.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import math
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from .config import FilmRatingsConfig
from .db import Database
from .film_states import IMDB_RE, SERIES
from .films import FilmRefused
from .urlguard import (
    RequestTooLarge,
    Resolver,
    UrlRejected,
    guarded_get,
    guarded_request,
    system_resolver,
)

MS_PER_S = 1000
NOT_A_NUMBER = "n/a"
PERCENT_RE = re.compile(r"(\d{1,3})\s*%")
NUMBER_RE = re.compile(r"^\d{1,3}(?:\.\d{1,2})?$")
IMDB_DATASETS_KEY = "datasets"
IMDB_SCORE_MAX = 10.0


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


def _imdb_score(value: Any) -> float | None:
    """A stored IMDb score as a float out of ten; None for zero, a boolean or nonsense."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and 0 < number <= IMDB_SCORE_MAX else None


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
        work_dir: Path | str | None = None,
    ) -> None:
        self.db = db
        self.cfg = cfg
        self.transport = transport
        self.resolver = resolver
        self.clock = clock
        self.work_dir = Path(
            work_dir or cfg.imdb_work_dir or cfg.imdb_download_dir or tempfile.gettempdir()
        )

    def _key_present(self) -> bool:
        return bool(self.cfg.api_key_env) and bool(os.environ.get(self.cfg.api_key_env))

    def _has_imdb(self) -> bool:
        return self.db.one("SELECT 1 AS n FROM film_imdb_ratings LIMIT 1") is not None

    def enabled(self) -> bool:
        """Whether scores can be answered at all: the ratings key is set, or the IMDb file kept a series score."""
        return self._key_present() or self._has_imdb()

    def _now_ms(self) -> int:
        return int(self.clock() * MS_PER_S)

    def _imdb_row(self, title_id: str) -> Any:
        return self.db.one("SELECT * FROM film_imdb_ratings WHERE title_id=?", [title_id])

    def stored(self, title_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM film_ratings WHERE title_id=?", [title_id])
        imdb = self._imdb_row(title_id)
        if row is None and imdb is None:
            return None
        return merged(title_id, row, imdb)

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
        Without the ratings key the IMDb file's scores are still answered; when neither source has a
        score the answer is `enabled: false` and no items (the wire contract and the clients read it as
        "no scores anywhere").
        """
        wanted = list(dict.fromkeys(ids))[: self.cfg.max_ids]
        if not self.enabled():
            return []

        if self._key_present():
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
        imdb = self._imdb_row(title_id)
        if imdb is not None:
            score = _imdb_score(imdb["imdb"])
            if score is not None:
                found["imdb"] = score
                found["imdb_votes"] = (
                    imdb["votes"] if imdb["votes"] is not None and imdb["votes"] > 0 else None
                )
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

    # --- IMDb daily files -------------------------------------------------------------------------------

    def _series_ids(self) -> list[str]:
        """The series in the owner's lists: kept episode lists, watch progress, states and title marks."""
        rows = self.db.all(
            "SELECT title_id FROM film_episode_lists"
            " UNION SELECT title_id FROM film_progress WHERE type=?"
            " UNION SELECT title_id FROM film_titles WHERE type=?"
            " UNION SELECT title_id FROM film_states WHERE video_id<>''",
            [SERIES, SERIES],
        )
        return sorted(
            {
                row["title_id"]
                for row in rows
                if isinstance(row["title_id"], str) and IMDB_RE.match(row["title_id"])
            }
        )

    def _imdb_due(self, now: int) -> bool:
        row = self.db.one(
            "SELECT fetched_ms, ok_ms, error FROM film_imdb_state WHERE key=?", [IMDB_DATASETS_KEY]
        )
        if row is None:
            return True
        if row["error"]:
            return now - row["fetched_ms"] >= self.cfg.imdb_retry_s * MS_PER_S
        return now - (row["ok_ms"] or 0) >= self.cfg.imdb_max_age_s * MS_PER_S

    def _note_imdb_failure(self, now: int, message: str) -> None:
        self.db.execute(
            "INSERT INTO film_imdb_state(key,fetched_ms,ok_ms,error) VALUES(?,?,NULL,?)"
            " ON CONFLICT(key) DO UPDATE SET fetched_ms=excluded.fetched_ms, error=excluded.error",
            [IMDB_DATASETS_KEY, now, message],
        )

    async def refresh_daily(self) -> bool:
        """Stream IMDb's two daily files and keep only the rows of the series in the owner's lists.

        Checks free disk first, downloads each file to a temporary path and deletes it afterwards. A failure
        keeps what was stored before and records the attempt and its error. True when the pass stored its rows.
        """
        now = self._now_ms()
        series_ids = self._series_ids()
        if not series_ids:
            return False
        if not self._imdb_due(now):
            return False
        try:
            self.work_dir.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(self.work_dir).free
        except OSError:
            self._note_imdb_failure(now, "The IMDb download directory could not be read.")
            return False
        if free < self.cfg.imdb_min_free_bytes:
            self._note_imdb_failure(now, "Not enough free disk space for the IMDb files.")
            return False
        episode_path: Path | None = None
        ratings_path: Path | None = None
        try:
            episode_path = await self._download_imdb(
                self.cfg.imdb_episode_url, "title.episode.tsv.gz"
            )
            episode_map = self._read_episode_file(episode_path, set(series_ids))
            ratings_path = await self._download_imdb(
                self.cfg.imdb_ratings_url, "title.ratings.tsv.gz"
            )
            series_ratings, episode_ratings = self._read_ratings_file(
                ratings_path, set(series_ids), episode_map
            )
        except FilmRefused as exc:
            self._note_imdb_failure(now, exc.message)
            return False
        except (OSError, EOFError, gzip.BadGzipFile, ValueError):
            self._note_imdb_failure(now, "The IMDb file could not be read.")
            return False
        finally:
            for path in (episode_path, ratings_path):
                if path is not None:
                    try:
                        path.unlink()
                    except FileNotFoundError:
                        pass
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM film_imdb_ratings")
            conn.executemany(
                "INSERT INTO film_imdb_ratings(title_id,imdb,votes,fetched_ms) VALUES(?,?,?,?)",
                [
                    (title_id, score, votes, now)
                    for title_id, (score, votes) in series_ratings.items()
                ],
            )
            conn.execute("DELETE FROM film_imdb_episodes")
            conn.executemany(
                "INSERT INTO film_imdb_episodes(title_id,season,episode,episode_id,imdb,votes,fetched_ms)"
                " VALUES(?,?,?,?,?,?,?)",
                [
                    (title_id, season, episode, episode_id, score, votes, now)
                    for (title_id, season, episode), (
                        episode_id,
                        score,
                        votes,
                    ) in episode_ratings.items()
                ],
            )
            # A successful pass replaces the IMDb scores kept on episode rows: clear the previous ones
            # first, so an episode absent from this pass (or whose catalogue IMDb id disagrees with the
            # file's mapping) keeps no stale or wrong IMDb score, then write only the guarded matches.
            conn.execute(
                "UPDATE film_episodes SET score=NULL, score_source='', votes=NULL WHERE score_source='IMDb'"
            )
            for (title_id, season, episode), (episode_id, score, votes) in episode_ratings.items():
                conn.execute(
                    "UPDATE film_episodes SET score=?, score_source='IMDb', votes=?"
                    " WHERE title_id=? AND season=? AND episode=?"
                    " AND (imdb_id IS NULL OR imdb_id='' OR imdb_id=?)",
                    [score, votes, title_id, season, episode, episode_id],
                )
            conn.execute(
                "INSERT INTO film_imdb_state(key,fetched_ms,ok_ms,error) VALUES(?,?,?,'')"
                " ON CONFLICT(key) DO UPDATE SET fetched_ms=excluded.fetched_ms, ok_ms=excluded.ok_ms,"
                " error=''",
                [IMDB_DATASETS_KEY, now, now],
            )
        return True

    async def daily(self) -> bool:
        return await self.refresh_daily()

    async def _download_imdb(self, url: str, name: str) -> Path:
        host = urlsplit(url).hostname or ""
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.work_dir, prefix=f"{name}.", suffix=".tmp", delete=False
            ) as handle:
                path = Path(handle.name)
        except OSError as exc:
            raise FilmRefused("The IMDb file could not be saved.", reason="service") from exc
        try:
            async with guarded_get(
                url,
                allow_hosts=[host],
                max_redirects=2,
                timeout_s=self.cfg.imdb_timeout_s,
                transport=self.transport,
                resolver=self.resolver,
            ) as resp:
                if resp.status_code >= 400:
                    raise FilmRefused(
                        f"The IMDb file answered HTTP {resp.status_code}.", reason="service"
                    )
                total = 0
                with open(path, "wb") as out:
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > self.cfg.imdb_max_download_bytes:
                            raise FilmRefused("The IMDb file was too large.", reason="service")
                        out.write(chunk)
        except UrlRejected as exc:
            path.unlink(missing_ok=True)
            raise FilmRefused("The IMDb file address was refused.", reason="service") from exc
        except httpx.HTTPError as exc:
            path.unlink(missing_ok=True)
            raise FilmRefused("The IMDb file could not be reached.", reason="service") from exc
        except OSError as exc:
            path.unlink(missing_ok=True)
            raise FilmRefused("The IMDb file could not be saved.", reason="service") from exc
        except FilmRefused:
            path.unlink(missing_ok=True)
            raise
        return path

    def _read_episode_file(
        self, path: Path, series_ids: set[str]
    ) -> dict[tuple[str, int, int], str]:
        """Stream `title.episode.tsv.gz` and keep the episode ids of the owner's series by season and episode."""
        mapping: dict[tuple[str, int, int], str] = {}
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for line in handle:
                parts = line.rstrip("\r\n").split("\t")
                if len(parts) < 4:
                    continue
                episode_id, parent, season, episode = parts[0], parts[1], parts[2], parts[3]
                if episode_id == "tconst":
                    continue
                if parent not in series_ids:
                    continue
                if season == "\\N" or episode == "\\N":
                    continue
                try:
                    season_number, episode_number = int(season), int(episode)
                except ValueError:
                    continue
                if season_number < 1 or episode_number < 1:
                    continue
                mapping[(parent, season_number, episode_number)] = episode_id
        return mapping

    def _read_ratings_file(
        self,
        path: Path,
        series_ids: set[str],
        episode_map: dict[tuple[str, int, int], str],
    ) -> tuple[
        dict[str, tuple[float, int | None]],
        dict[tuple[str, int, int], tuple[str, float, int | None]],
    ]:
        """Stream `title.ratings.tsv.gz` and keep the scores of the owner's series and their mapped episodes."""
        series_ratings: dict[str, tuple[float, int | None]] = {}
        episode_ratings: dict[tuple[str, int, int], tuple[str, float, int | None]] = {}
        episode_lookup = {episode_id: key for key, episode_id in episode_map.items()}
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for line in handle:
                parts = line.rstrip("\r\n").split("\t")
                if len(parts) < 3:
                    continue
                title_id, rating, votes_text = parts[0], parts[1], parts[2]
                if title_id == "tconst":
                    continue
                if title_id not in series_ids and title_id not in episode_lookup:
                    continue
                score = _score(rating)
                if score is None or not (0 < score <= IMDB_SCORE_MAX):
                    continue
                votes = _count(votes_text)
                if votes is not None and votes <= 0:
                    votes = None
                if title_id in series_ids:
                    series_ratings[title_id] = (score, votes)
                episode_key = episode_lookup.get(title_id)
                if episode_key is not None:
                    episode_ratings[episode_key] = (title_id, score, votes)
        return series_ratings, episode_ratings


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


def merged(title_id: str, omdb_row: Any, imdb_row: Any) -> dict[str, Any]:
    """The wire item of a title: the ratings service's row when there is one, with the IMDb file's score and votes
    winning when it knows them; the IMDb file alone makes a series item."""
    if omdb_row is not None:
        item = public(title_id, omdb_row)
    else:
        item = {
            "id": title_id,
            "type": SERIES,
            "imdb": None,
            "imdb_votes": None,
            "rt_critics": None,
            "rt_audience": None,
            "year": "",
            "runtime": "",
            "fetched_ms": imdb_row["fetched_ms"] if imdb_row is not None else 0,
            "ok_ms": imdb_row["fetched_ms"] if imdb_row is not None else None,
            "error": "",
        }
    if imdb_row is not None:
        score = _imdb_score(imdb_row["imdb"])
        if score is not None:
            item["imdb"] = score
            item["imdb_votes"] = (
                imdb_row["votes"]
                if imdb_row["votes"] is not None and imdb_row["votes"] > 0
                else None
            )
            if not item["type"]:
                item["type"] = SERIES
            item["error"] = ""
            if item["ok_ms"] is None:
                item["ok_ms"] = imdb_row["fetched_ms"]
            if not item["fetched_ms"]:
                item["fetched_ms"] = imdb_row["fetched_ms"]
    return item
