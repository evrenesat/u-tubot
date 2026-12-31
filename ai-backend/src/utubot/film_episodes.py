"""The episode list of each series, kept on the server (`film_episodes`, `film_episode_lists`).

One list per series, the same catalogue the TV reads (`[films] meta_url`, Cinemeta by default). It is refreshed when a series
progress row is written and its list is missing or a day old, and by the daily pass of `FilmsLibrary.run`. A failed or empty
answer keeps the list that was there and records the attempt and its error. Only the IMDb id of the series leaves the server.

Each row keeps what one episode's details show (UTB-1255): its name, a short synopsis, the air date, the episode's own IMDb id
and runtime, and a still image address. A field the catalogue leaves empty is kept empty; an address is kept only from an https
host (a screen may load it on its own). The list head also keeps the series' cast (UTB-1094-2): the actors of the catalogue
item and, when it names them, the characters they play.

TVmaze fills an episode's missing synopsis (its HTML removed) and carries its score and votes (UTB-3565); the IMDb score wins
when the daily IMDb file knows it, and the source is always named. The TVmaze answers are asked slowly, cached for 30 days, and
guest stars (name and role, the first 10) are asked only when an episode page opens. A failure never loses
the list, and a slow ask delays the page by at most `tvmaze_timeout_s`.
"""

from __future__ import annotations

import asyncio
import html
import json
import math
import re
import time
from collections import deque
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from .config import FilmsConfig
from .db import Database
from .episode_titles import MAX_NAME_CHARS, META_LIMIT_BYTES, clean_name
from .film_states import IMDB_RE, WATCHED
from .films import FilmRefused, meta_series_url
from .urlguard import Resolver, UrlRejected, guarded_get, system_resolver

MS_PER_S = 1000
SECONDS_PER_DAY = 86400
SERIES = "series"
SOURCE_IMDB = "IMDb"
SOURCE_TVMAZE = "TVmaze"
# A series' cast can name dozens of actors; the list kept for the recogniser stops here (UTB-1094-2)
MAX_CAST = 30
# A runtime past this is junk, not a long film: read as unknown (the same bound the TV's reader uses)
MAX_RUNTIME_MIN = 100_000
_TAG_RE = re.compile(r"<[^>]+>")
_NON_WORD_RE = re.compile(r"[^\w]+", re.UNICODE)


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


def _plain_text(value: Any) -> str:
    """Plain text of a TVmaze answer: entities and markup removed, no `<` left, white space collapsed."""
    text = _TAG_RE.sub(" ", html.unescape(str(value or "")))
    return " ".join(text.replace("<", "").split())


def _summary_text(value: Any, chars: int) -> str:
    """A TVmaze summary as plain text, cut to the kept synopsis length (0 keeps it whole)."""
    text = _plain_text(value)
    return text[:chars] if chars > 0 else text


def _score_value(value: Any) -> float | None:
    """A score out of ten as a float; None for a missing value, a boolean, zero, nonsense or out of bounds."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and 0 < number <= 10 else None


def _normal_name(text: str) -> str:
    """A name for comparison: markup removed, casefolded, punctuation turned into spaces."""
    value = _NON_WORD_RE.sub(" ", _plain_text(text).casefold())
    return " ".join(value.split())


_ARTICLES = {"a", "an", "the"}


def _name_words(text: str) -> set[str]:
    return {word for word in _normal_name(text).split() if word not in _ARTICLES}


def _names_differ(one: str, other: str) -> bool:
    """Whether two episode names differ clearly: punctuation, case and a missing article do not count,
    while names whose whole-word sets are not equal do ("Pilot" differs from "Pilot Part 2" and
    "Pilots", and "Home" from "Homeland": a shared substring is not a shared word)."""
    first, second = _name_words(one), _name_words(other)
    if not first or not second:
        return False
    return first != second


def _match_tvmaze(
    episodes: Any, season: int, episode: int, catalogue_name: str
) -> dict[str, Any] | None:
    """The TVmaze episode at `(season, episode)` whose name agrees with the catalogue's; None when none matches
    or the names differ clearly (a different numbering)."""
    for item in episodes if isinstance(episodes, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            number = (int(item.get("season")), int(item.get("number")))
        except (TypeError, ValueError):
            continue
        if number != (season, episode):
            continue
        name = _plain_text(item.get("name"))
        if catalogue_name and name and _names_differ(catalogue_name, name):
            continue
        return item
    return None


def _guest_list(raw: Any) -> list[dict[str, str]]:
    """The kept guest stars as `[{"name","role"}]`; anything unreadable is no guests, never an error."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw else []
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    guests: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        role = item.get("role")
        if isinstance(name, str) and name:
            guests.append({"name": name, "role": role if isinstance(role, str) else ""})
    return guests


def _guest_stars(raw: Any, limit: int) -> list[dict[str, str]]:
    """The first `limit` guest stars of a TVmaze guestcast answer: the person's name and the character's role."""
    guests: list[dict[str, str]] = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        person = entry.get("person") if isinstance(entry.get("person"), dict) else {}
        character = entry.get("character") if isinstance(entry.get("character"), dict) else {}
        name = _plain_text(person.get("name"))
        role = _plain_text(character.get("name"))
        if not name:
            continue
        guests.append({"name": name, "role": role})
        if len(guests) >= limit:
            break
    return guests


def _guest_json(guests: list[dict[str, str]]) -> str:
    return json.dumps(guests, ensure_ascii=False) if guests else ""


def _episode_rows(
    videos: Any, synopsis_chars: int = 0
) -> list[
    tuple[int, int, str, int | None, str, str, int | None, str, float | None, str, int | None, str]
]:
    rows: dict[
        tuple[int, int],
        tuple[
            int, int, str, int | None, str, str, int | None, str, float | None, str, int | None, str
        ],
    ] = {}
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
            None,
            "",
            None,
            "",
        )
    return [rows[key] for key in sorted(rows)]


class _RateGate:
    """At most `max_calls` calls started in any `window_s` seconds, shared by every TVmaze request."""

    def __init__(self, max_calls: int, window_s: float, clock: Any, sleep: Any) -> None:
        self._max_calls = max_calls
        self._window_s = window_s
        self._clock = clock
        self._sleep = sleep
        self._times: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = self._clock()
            while len(self._times) >= self._max_calls:
                wait = self._window_s - (now - self._times[0])
                if wait <= 0:
                    break
                await self._sleep(wait)
                now = self._clock()
            while self._times and now - self._times[0] >= self._window_s:
                self._times.popleft()
            self._times.append(now)


class FilmEpisodes:
    """Reads and keeps the episode list of each series; refreshes lists on writes and daily."""

    def __init__(
        self,
        db: Database,
        cfg: FilmsConfig,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock: Any = time.time,
        rate_clock: Any = None,
        sleep: Any = None,
    ) -> None:
        self.db = db
        self.cfg = cfg
        self.transport = transport
        self.resolver = resolver
        self.clock = clock
        self._tasks: dict[str, asyncio.Task] = {}
        self._gate = _RateGate(
            cfg.tvmaze_max_calls,
            cfg.tvmaze_window_s,
            rate_clock or (lambda: time.monotonic()),
            sleep or (lambda seconds: asyncio.sleep(seconds)),
        )

    def _now_ms(self) -> int:
        return int(self.clock() * MS_PER_S)

    def _tvmaze_cache_ms(self) -> float:
        return self.cfg.tvmaze_cache_days * SECONDS_PER_DAY * MS_PER_S

    def _tvmaze_timeout_s(self) -> float:
        return min(self.cfg.timeout_s, self.cfg.tvmaze_timeout_s)

    def list_of(self, title_id: str) -> dict[str, Any] | None:
        head = self.db.one("SELECT * FROM film_episode_lists WHERE title_id=?", [title_id])
        if head is None:
            return None
        episodes = self.db.all(
            "SELECT season, episode, name, released_ms, synopsis, imdb_id, runtime_min, still,"
            " score, score_source, votes, guest_json"
            " FROM film_episodes WHERE title_id=? ORDER BY season, episode",
            [title_id],
        )
        imdb_rows = {
            (row["season"], row["episode"]): row
            for row in self.db.all(
                "SELECT season, episode, episode_id, imdb, votes FROM film_imdb_episodes WHERE title_id=?",
                [title_id],
            )
        }
        items = []
        for row in episodes:
            score = _score_value(row["score"])
            source = row["score_source"] or "" if score is not None else ""
            votes = row["votes"] if row["votes"] is not None and row["votes"] > 0 else None
            found = imdb_rows.get((row["season"], row["episode"]))
            if found is not None and found["imdb"] is not None:
                own = row["imdb_id"] or ""
                episode_id = found["episode_id"] or ""
                if not (own and episode_id and own != episode_id):
                    score = _score_value(found["imdb"])
                    source = SOURCE_IMDB if score is not None else ""
                    votes = (
                        found["votes"]
                        if found["votes"] is not None and found["votes"] > 0
                        else None
                    )
            items.append(
                {
                    "season": row["season"],
                    "episode": row["episode"],
                    "name": row["name"],
                    "released_ms": row["released_ms"],
                    "synopsis": row["synopsis"] or "",
                    "imdb_id": row["imdb_id"] or "",
                    "runtime_min": row["runtime_min"],
                    "still": row["still"] or "",
                    "score": score,
                    "score_source": source,
                    "votes": votes,
                    "guest_stars": _guest_list(row["guest_json"]),
                }
            )
        return {
            "title_id": title_id,
            "fetched_ms": head["fetched_ms"],
            "ok_ms": head["ok_ms"],
            "episode_count": head["episode_count"],
            "error": head["error"],
            "episodes": items,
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
        raw_rows = _episode_rows(meta.get("videos"), self.cfg.episode_synopsis_chars)
        if not raw_rows:
            self._note_failure(title_id, now, "The meta service names no episode.")
            return False
        rows = [
            {
                "season": row[0],
                "episode": row[1],
                "name": row[2],
                "released_ms": row[3],
                "synopsis": row[4],
                "imdb_id": row[5],
                "runtime_min": row[6],
                "still": row[7],
                "score": row[8],
                "score_source": row[9],
                "votes": row[10],
                "guest_json": row[11],
            }
            for row in raw_rows
        ]
        await self._fill_tvmaze(title_id, rows)
        self._fill_imdb(title_id, rows)
        for row in rows:
            row["guest_json"] = self._stored_guest_json(title_id, row["season"], row["episode"])
        cast = _cast_json(meta)
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM film_episodes WHERE title_id=?", [title_id])
            conn.executemany(
                "INSERT INTO film_episodes(title_id,season,episode,name,released_ms,synopsis,imdb_id,runtime_min,"
                "still,score,score_source,votes,guest_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        title_id,
                        row["season"],
                        row["episode"],
                        row["name"],
                        row["released_ms"],
                        row["synopsis"],
                        row["imdb_id"],
                        row["runtime_min"],
                        row["still"],
                        row["score"],
                        row["score_source"],
                        row["votes"],
                        row["guest_json"],
                    )
                    for row in rows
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

    def _episodes_json(self, row: Any) -> list[dict[str, Any]]:
        if row is None:
            return []
        try:
            episodes = json.loads(row["episodes_json"] or "[]")
        except ValueError:
            return []
        return (
            [item for item in episodes if isinstance(item, dict)]
            if isinstance(episodes, list)
            else []
        )

    async def _tvmaze_episodes(self, title_id: str) -> list[dict[str, Any]]:
        """The TVmaze episodes of the series when cached (30 days) or freshly asked slowly; a failure keeps what
        was cached and records the error."""
        now = self._now_ms()
        row = self.db.one("SELECT * FROM film_tvmaze WHERE title_id=?", [title_id])
        stored = self._episodes_json(row)
        if row is not None:
            if (
                not row["error"]
                and row["ok_ms"] is not None
                and now - row["ok_ms"] < self._tvmaze_cache_ms()
            ):
                return stored
            if row["error"] and now - row["fetched_ms"] < self.cfg.tvmaze_retry_s * MS_PER_S:
                return stored
        try:
            show_id, episodes = await asyncio.wait_for(
                self._fetch_tvmaze(title_id), self._tvmaze_timeout_s()
            )
        except FilmRefused as exc:
            self._note_tvmaze_failure(title_id, now, exc.message)
            return stored
        except TimeoutError:
            self._note_tvmaze_failure(title_id, now, "The TVmaze service did not answer in time.")
            return stored
        self.db.execute(
            "INSERT INTO film_tvmaze(title_id,show_id,episodes_json,fetched_ms,ok_ms,error)"
            " VALUES(?,?,?,?,?,'') ON CONFLICT(title_id) DO UPDATE SET show_id=excluded.show_id,"
            " episodes_json=excluded.episodes_json, fetched_ms=excluded.fetched_ms,"
            " ok_ms=excluded.ok_ms, error=''",
            [title_id, show_id, json.dumps(episodes, ensure_ascii=False), now, now],
        )
        return [item for item in episodes if isinstance(item, dict)]

    async def _fetch_tvmaze(self, title_id: str) -> tuple[int, list[Any]]:
        base = self.cfg.tvmaze_url.rstrip("/")
        host = urlsplit(self.cfg.tvmaze_url).hostname or ""
        lookup = await self._tvmaze_get(
            f"{base}/lookup/shows?imdb={quote(title_id, safe='')}", host
        )
        if isinstance(lookup, list) and lookup and isinstance(lookup[0], dict):
            lookup = lookup[0]
        show_id = lookup.get("id") if isinstance(lookup, dict) else None
        if isinstance(show_id, bool) or not isinstance(show_id, int):
            raise FilmRefused("The TVmaze service names no show for this series.", reason="service")
        episodes = await self._tvmaze_get(f"{base}/shows/{show_id}/episodes", host)
        if not isinstance(episodes, list):
            raise FilmRefused(
                "The TVmaze service names no episodes for this series.", reason="service"
            )
        return show_id, episodes

    async def _tvmaze_get(self, url: str, host: str) -> Any:
        await self._gate.acquire()
        body = bytearray()
        try:
            async with guarded_get(
                url,
                allow_hosts=[host],
                max_redirects=0,
                timeout_s=self._tvmaze_timeout_s(),
                transport=self.transport,
                resolver=self.resolver,
            ) as resp:
                if resp.status_code >= 400:
                    raise FilmRefused(
                        f"The TVmaze service answered HTTP {resp.status_code}.", reason="service"
                    )
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self.cfg.tvmaze_max_bytes:
                        raise FilmRefused("The TVmaze answer was too large.", reason="service")
        except UrlRejected as exc:
            raise FilmRefused(f"The TVmaze address was refused: {exc}.", reason="service") from exc
        except httpx.HTTPError as exc:
            raise FilmRefused("The TVmaze service could not be reached.", reason="service") from exc
        try:
            return json.loads(bytes(body))
        except ValueError as exc:
            raise FilmRefused("The TVmaze service answered nonsense.", reason="service") from exc

    def _note_tvmaze_failure(self, title_id: str, now: int, message: str) -> None:
        self.db.execute(
            "INSERT INTO film_tvmaze(title_id,fetched_ms,ok_ms,episodes_json,error) VALUES(?,?,NULL,'[]',?)"
            " ON CONFLICT(title_id) DO UPDATE SET fetched_ms=excluded.fetched_ms, error=excluded.error",
            [title_id, now, message],
        )

    async def _fill_tvmaze(self, title_id: str, rows: list[dict[str, Any]]) -> None:
        episodes = await self._tvmaze_episodes(title_id)
        if not episodes:
            return
        for row in rows:
            found = _match_tvmaze(episodes, row["season"], row["episode"], row["name"])
            if found is None:
                continue
            summary = _summary_text(found.get("summary"), self.cfg.episode_synopsis_chars)
            if summary and not row["synopsis"]:
                row["synopsis"] = summary
            rating = found.get("rating")
            score = _score_value(rating.get("average") if isinstance(rating, dict) else None)
            if score is not None:
                row["score"] = score
                row["score_source"] = SOURCE_TVMAZE
                row["votes"] = None

    def _imdb_episodes(self, title_id: str) -> dict[tuple[int, int], Any]:
        rows = self.db.all(
            "SELECT season, episode, episode_id, imdb, votes FROM film_imdb_episodes WHERE title_id=?",
            [title_id],
        )
        return {(row["season"], row["episode"]): row for row in rows}

    def _fill_imdb(self, title_id: str, rows: list[dict[str, Any]]) -> None:
        found = self._imdb_episodes(title_id)
        for row in rows:
            imdb = found.get((row["season"], row["episode"]))
            if imdb is None or imdb["imdb"] is None:
                continue
            own = row["imdb_id"] or ""
            episode_id = imdb["episode_id"] or ""
            if own and episode_id and own != episode_id:
                continue
            score = _score_value(imdb["imdb"])
            if score is None:
                continue
            row["score"] = score
            row["score_source"] = SOURCE_IMDB
            row["votes"] = (
                imdb["votes"] if imdb["votes"] is not None and imdb["votes"] > 0 else None
            )

    def _stored_guest_json(self, title_id: str, season: int, episode: int) -> str:
        row = self.db.one(
            "SELECT guests_json FROM film_episode_guests WHERE title_id=? AND season=? AND episode=?",
            [title_id, season, episode],
        )
        return row["guests_json"] if row is not None and row["guests_json"] else ""

    async def guests(self, title_id: str, season: int, episode: int) -> list[dict[str, str]]:
        """The guest stars of one episode (name and role, first 10), asked only when its page opens.

        A cached answer is fresh for 30 days; a failed or slow ask keeps what was cached, records the error and
        never raises, so the page still answers what it had (a slow ask delays it by at most `tvmaze_timeout_s`).
        """
        now = self._now_ms()
        row = self.db.one(
            "SELECT * FROM film_episode_guests WHERE title_id=? AND season=? AND episode=?",
            [title_id, season, episode],
        )
        stored = _guest_list(row["guests_json"]) if row is not None else []
        if row is not None:
            if (
                not row["error"]
                and row["ok_ms"] is not None
                and now - row["ok_ms"] < self._tvmaze_cache_ms()
            ):
                return stored
            if row["error"] and now - row["fetched_ms"] < self.cfg.tvmaze_retry_s * MS_PER_S:
                return stored
        episode_row = self.db.one(
            "SELECT name FROM film_episodes WHERE title_id=? AND season=? AND episode=?",
            [title_id, season, episode],
        )
        catalogue_name = episode_row["name"] if episode_row is not None else ""
        try:
            guests = await asyncio.wait_for(
                self._fetch_guests(title_id, season, episode, catalogue_name),
                self._tvmaze_timeout_s(),
            )
        except FilmRefused as exc:
            self._note_guest_failure(title_id, season, episode, now, exc.message)
            return stored
        except TimeoutError:
            self._note_guest_failure(
                title_id, season, episode, now, "The TVmaze service did not answer in time."
            )
            return stored
        if guests is None:
            self._note_guest_failure(
                title_id,
                season,
                episode,
                now,
                "The TVmaze episode does not match this episode.",
            )
            return stored
        text = _guest_json(guests)
        self.db.execute(
            "INSERT INTO film_episode_guests(title_id,season,episode,guests_json,fetched_ms,ok_ms,error)"
            " VALUES(?,?,?,?,?,?,'') ON CONFLICT(title_id,season,episode) DO UPDATE SET"
            " guests_json=excluded.guests_json, fetched_ms=excluded.fetched_ms, ok_ms=excluded.ok_ms,"
            " error=''",
            [title_id, season, episode, text, now, now],
        )
        self.db.execute(
            "UPDATE film_episodes SET guest_json=? WHERE title_id=? AND season=? AND episode=?",
            [text, title_id, season, episode],
        )
        return guests

    async def guest_stars(self, title_id: str, season: int, episode: int) -> list[dict[str, str]]:
        return await self.guests(title_id, season, episode)

    async def _fetch_guests(
        self, title_id: str, season: int, episode: int, catalogue_name: str
    ) -> list[dict[str, str]] | None:
        episodes = await self._tvmaze_episodes(title_id)
        found = _match_tvmaze(episodes, season, episode, catalogue_name)
        if found is None:
            return None
        episode_id = found.get("id")
        if isinstance(episode_id, bool) or not isinstance(episode_id, int):
            return None
        base = self.cfg.tvmaze_url.rstrip("/")
        host = urlsplit(self.cfg.tvmaze_url).hostname or ""
        raw = await self._tvmaze_get(f"{base}/episodes/{episode_id}/guestcast", host)
        return _guest_stars(raw, self.cfg.episode_guest_max)

    def _note_guest_failure(
        self, title_id: str, season: int, episode: int, now: int, message: str
    ) -> None:
        self.db.execute(
            "INSERT INTO film_episode_guests(title_id,season,episode,guests_json,fetched_ms,ok_ms,error)"
            " VALUES(?,?,?,'[]',?,NULL,?) ON CONFLICT(title_id,season,episode) DO UPDATE SET"
            " fetched_ms=excluded.fetched_ms, error=excluded.error",
            [title_id, season, episode, now, message],
        )
