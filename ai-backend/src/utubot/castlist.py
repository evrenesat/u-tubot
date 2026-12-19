"""The credited cast of a film or an episode: a name, the character and a photo with its credit for each person.

Source 1 is TMDB (the key is read from `[research] tmdb_key_env`; an empty variable skips this source): the TV search,
the episode credits (guest stars and cast, with character names and profile pictures) and the image base url.
Source 2, without a key, is Wikidata: the main cast of the series with Wikimedia Commons photos (author and licence).
No face is compared here. Results are cached per title in `cast_cache` for `[research] cast_cache_days`.
"""

from __future__ import annotations

import html
import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from .config import Config
from .db import Database
from .urlguard import UrlRejected, guarded_get, system_resolver

log = logging.getLogger("utubot.castlist")

TMDB_API = "https://api.themoviedb.org/3"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "u-tubot/1.0 (personal research assistant)"
TMDB_CREDIT = "Images: TMDB"
TMDB_PROFILE_SIZE = "w185"
WIKIDATA_CAST = "P161"
WIKIDATA_IMAGE = "P18"
COMMONS_CREDIT = "Wikimedia Commons"
GUEST, MAIN = "guest", "main"
EPISODE, MOVIE = "episode", "movie"
SOURCE_TMDB, SOURCE_WIKIDATA = "tmdb", "wikidata"
SCOPE_EPISODE, SCOPE_SERIES, SCOPE_FILM = "episode", "series", "film"
PEOPLE_MAX = 30
JSON_MAX_BYTES = 1024 * 1024
TEXT_MAX_CHARS = 200
HTTP_OK = 200
SECONDS_PER_DAY = 86400
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json"}
EPISODE_MARK_RE = re.compile(r"\bS\d+\s*E\d+\b", re.IGNORECASE)
EPISODE_RE = re.compile(
    r"^(?P<show>.+?)(?:\s+[\u2014\u2013-]\s+|\s*[\u2014\u2013]\s*)S(?P<season>\d{1,2})\s*E(?P<episode>\d{1,3})$",
    re.IGNORECASE,
)
MOVIE_RE = re.compile(r"^(?P<title>.+?)\s*\((?P<year>(?:19|20)\d{2})\)$")
TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class TitleInfo:
    kind: str
    name: str
    season: int | None = None
    episode: int | None = None
    year: int | None = None


@dataclass
class CastPerson:
    name: str
    character: str
    kind: str
    photo: str | None
    credit: str | None


@dataclass
class CastList:
    title: str
    source: str
    scope: str
    people: list[CastPerson] = field(default_factory=list)


def parse_title(text: Any) -> TitleInfo | None:
    """`Stargate SG-1 — S01E19` is an episode; `Title (2001)` or a plain title is a movie; a bare or zero episode mark
    is not parsed at all."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > TEXT_MAX_CHARS:
        return None
    found = EPISODE_RE.match(value)
    if found:
        season, episode = int(found["season"]), int(found["episode"])
        show = found["show"].strip()
        if not show or season < 1 or episode < 1:
            return None
        return TitleInfo(EPISODE, show, season=season, episode=episode)
    if EPISODE_MARK_RE.search(value):
        return None
    found = MOVIE_RE.match(value)
    if found:
        return TitleInfo(MOVIE, found["title"].strip(), year=int(found["year"]))
    return TitleInfo(MOVIE, value)


def cache_key(info: TitleInfo) -> str:
    name = " ".join(info.name.casefold().split())
    return f"{info.kind}:{name}:{info.season or 0}:{info.episode or 0}:{info.year or 0}"


def _plain(value: Any) -> str:
    return " ".join(html.unescape(TAG_RE.sub("", str(value or ""))).split())[:TEXT_MAX_CHARS]


def _tmdb_people(raw: Any, base: str | None) -> list[CastPerson]:
    """Guest stars first, then the cast; one entry per name, with a photo only when the image base is known."""
    people: list[CastPerson] = []
    seen: set[str] = set()
    if not isinstance(raw, dict):
        return people
    for key, kind in (("guest_stars", GUEST), ("cast", MAIN)):
        for item in raw.get(key) or []:
            if not isinstance(item, dict):
                continue
            name = _plain(item.get("name"))
            if not name or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            profile = item.get("profile_path")
            photo = None
            if base and isinstance(profile, str) and profile.startswith("/"):
                photo = f"{base}{TMDB_PROFILE_SIZE}{profile}"
            people.append(
                CastPerson(
                    name=name,
                    character=_plain(item.get("character")),
                    kind=kind,
                    photo=photo,
                    credit=TMDB_CREDIT if photo else None,
                )
            )
    return people[:PEOPLE_MAX]


def cast_list_from_dict(raw: dict[str, Any]) -> CastList:
    return CastList(
        title=str(raw["title"]),
        source=str(raw["source"]),
        scope=str(raw["scope"]),
        people=[CastPerson(**person) for person in raw["people"]],
    )


class CastLookup:
    """Resolves titles to a cast list. `transport` and `resolver` are set by the research service per call, so the
    tests and the server use the same network guard as the other outside reads."""

    def __init__(
        self,
        cfg: Config,
        db: Database,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver=system_resolver,
        clock=time.time,
    ):
        self.cfg, self.db = cfg, db
        self.transport, self.resolver, self.clock = transport, resolver, clock
        self._image_base: str | None = None

    async def resolve(self, info: TitleInfo) -> CastList | None:
        cached = self._cached(info)
        if cached is not None:
            return cached
        found = None
        key = self.cfg.research_tmdb_key()
        if key:
            found = await self._tmdb(info, key)
        if (found is None or not found.people) and info.kind == EPISODE:
            found = await self._wikidata(info)
        if found is None or not found.people:
            return None
        self._store(info, found)
        return found

    def prune(self) -> None:
        cutoff = self.clock() - self.cfg.research.cast_cache_days * SECONDS_PER_DAY
        self.db.execute("DELETE FROM cast_cache WHERE created_at<?", [cutoff])

    def _cached(self, info: TitleInfo) -> CastList | None:
        row = self.db.one("SELECT json, created_at FROM cast_cache WHERE key=?", [cache_key(info)])
        if row is None:
            return None
        if (
            self.clock() - float(row["created_at"])
            > self.cfg.research.cast_cache_days * SECONDS_PER_DAY
        ):
            return None
        try:
            return cast_list_from_dict(json.loads(row["json"]))
        except (ValueError, KeyError, TypeError):
            return None

    def _store(self, info: TitleInfo, found: CastList) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO cast_cache(key,json,created_at) VALUES(?,?,?)",
            [cache_key(info), json.dumps(asdict(found), ensure_ascii=False), self.clock()],
        )

    async def _json(self, url: str, params: dict[str, str]) -> Any:
        """A JSON answer of a 200 read under a size limit; None for anything else. Never raises on the network;
        the URL (which may carry a key) is never logged."""
        target = f"{url}?{urlencode(params)}"
        try:
            async with guarded_get(
                target,
                allow_hosts=[],
                max_redirects=0,
                timeout_s=self.cfg.research.cast_timeout_s,
                transport=self.transport,
                resolver=self.resolver,
                headers=HEADERS,
            ) as resp:
                if resp.status_code != HTTP_OK:
                    return None
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > JSON_MAX_BYTES:
                        return None
                return json.loads(bytes(body))
        except (UrlRejected, httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
            log.info("cast lookup: a request failed")
            return None

    async def _image_base_url(self, key: str) -> str | None:
        if self._image_base is None:
            raw = await self._json(f"{TMDB_API}/configuration", {"api_key": key})
            base = (
                ((raw or {}).get("images") or {}).get("secure_base_url")
                if isinstance(raw, dict)
                else None
            )
            if isinstance(base, str) and base.startswith("https://"):
                self._image_base = base
        return self._image_base

    async def _tmdb(self, info: TitleInfo, key: str) -> CastList | None:
        base = await self._image_base_url(key)
        if info.kind == EPISODE:
            search = await self._json(f"{TMDB_API}/search/tv", {"api_key": key, "query": info.name})
            show = next(
                (r for r in _results(search, "results") if isinstance(r, dict) and r.get("id")),
                None,
            )
            if show is None:
                return None
            credits = await self._json(
                f"{TMDB_API}/tv/{int(show['id'])}/season/{info.season}/episode/{info.episode}/credits",
                {"api_key": key},
            )
            name = _plain(show.get("name") or info.name)
            title = f"{name} — S{info.season:02d}E{info.episode:02d}"
            return CastList(title, SOURCE_TMDB, SCOPE_EPISODE, _tmdb_people(credits, base))
        params = {"api_key": key, "query": info.name}
        if info.year:
            params["year"] = str(info.year)
        search = await self._json(f"{TMDB_API}/search/movie", params)
        movie = next(
            (r for r in _results(search, "results") if isinstance(r, dict) and r.get("id")), None
        )
        if movie is None:
            return None
        credits = await self._json(f"{TMDB_API}/movie/{int(movie['id'])}/credits", {"api_key": key})
        title = _plain(movie.get("title") or info.name)
        return CastList(
            title,
            SOURCE_TMDB,
            SCOPE_FILM,
            _tmdb_people({"cast": (credits or {}).get("cast")}, base),
        )

    async def _wikidata(self, info: TitleInfo) -> CastList | None:
        """The main cast of the series (Wikidata has no guest list per episode, so the scope says so)."""
        search = await self._json(
            WIKIDATA_API,
            {
                "action": "wbsearchentities",
                "search": info.name,
                "language": "en",
                "type": "item",
                "format": "json",
                "limit": "1",
            },
        )
        hits = _results(search, "search")
        if not hits or not isinstance(hits[0], dict) or not hits[0].get("id"):
            return None
        series = str(hits[0]["id"])
        entity = await self._json(
            WIKIDATA_API,
            {"action": "wbgetentities", "ids": series, "props": "claims", "format": "json"},
        )
        claims = (((entity or {}).get("entities") or {}).get(series) or {}).get("claims") or {}
        ids = [qid for qid in (_claim_ids(claims.get(WIKIDATA_CAST)))][:PEOPLE_MAX]
        if not ids:
            return None
        people_raw = await self._json(
            WIKIDATA_API,
            {
                "action": "wbgetentities",
                "ids": "|".join(ids),
                "props": "labels|claims",
                "languages": "en",
                "format": "json",
            },
        )
        entities = (people_raw or {}).get("entities") or {} if isinstance(people_raw, dict) else {}
        rows: list[tuple[str, str | None]] = []
        for qid in ids:
            ent = entities.get(qid) or {}
            label = _plain(((ent.get("labels") or {}).get("en") or {}).get("value"))
            if label:
                rows.append((label, _claim_string(ent.get("claims"), WIKIDATA_IMAGE)))
        photos = await self._commons({file for _name, file in rows if file})
        people = []
        for label, file in rows:
            photo, credit = photos.get(file, (None, None)) if file else (None, None)
            people.append(
                CastPerson(name=label, character="", kind=MAIN, photo=photo, credit=credit)
            )
        series_name = _plain(info.name)
        return CastList(series_name, SOURCE_WIKIDATA, SCOPE_SERIES, people)

    async def _commons(self, files: set[str]) -> dict[str, tuple[str, str]]:
        """Thumbnail and credit line (author, licence) of each Commons file that has both."""
        if not files:
            return {}
        titles = "|".join("File:" + name for name in sorted(files)[:PEOPLE_MAX])
        raw = await self._json(
            COMMONS_API,
            {
                "action": "query",
                "titles": titles,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": "185",
                "format": "json",
            },
        )
        pages = (
            (((raw or {}).get("query") or {}).get("pages") or {}) if isinstance(raw, dict) else {}
        )
        out: dict[str, tuple[str, str]] = {}
        for page in pages.values():
            if not isinstance(page, dict):
                continue
            name = str(page.get("title") or "").removeprefix("File:")
            info = (
                (page.get("imageinfo") or [{}])[0]
                if isinstance(page.get("imageinfo"), list)
                else {}
            )
            meta = info.get("extmetadata") or {}
            thumb = info.get("thumburl")
            author = _plain((meta.get("Artist") or {}).get("value"))
            licence = _plain((meta.get("LicenseShortName") or {}).get("value"))
            if isinstance(thumb, str) and thumb.startswith("https://") and author and licence:
                out[name] = (thumb, f"{author}, {licence}, {COMMONS_CREDIT}")
        return out


def _results(raw: Any, key: str) -> list[Any]:
    listed = raw.get(key) if isinstance(raw, dict) else None
    return listed if isinstance(listed, list) else []


def _claim_ids(claims: Any) -> list[str]:
    out = []
    for claim in claims or []:
        value = (((claim or {}).get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, dict) and isinstance(value.get("id"), str):
            out.append(value["id"])
    return out


def _claim_string(claims: Any, prop: str) -> str | None:
    for claim in (claims or {}).get(prop) or []:
        value = (((claim or {}).get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


async def resolve_cast(title: TitleInfo, lookup: CastLookup) -> CastList | None:
    """The credited cast of `title`, or None when no source knows it (the answer then stays text only)."""
    return await lookup.resolve(title)
