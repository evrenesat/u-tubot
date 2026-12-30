"""The credited cast of a film or an episode: who a title credits, with the character and a photo of each.

Three sources here: TMDB (`TmdbCast`), then Wikidata main cast with Commons photos (`WikidataCast`) for an episode
when TMDB has no key or no answer, and `CastLookup`, which caches one answer per title. The TMDB API key is *named* by
`[cast] tmdb_key_env` and read from the environment when a cast is asked for; it rides in the query of the request and
never enters a log line, an exception message or a value handed back. Without that variable TMDB is off and
`resolve` answers None without making a single request. A model never names a person from a face.
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from .config import Config
from .db import Database
from .urlguard import Resolver, UrlRejected, guarded_get, system_resolver

log = logging.getLogger("utubot.castlist")

TMDB_API = "https://api.themoviedb.org/3"
TMDB_HOST = "api.themoviedb.org"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WIKIDATA_HOST = "www.wikidata.org"
COMMONS_HOST = "commons.wikimedia.org"
WIKIDATA_HOSTS = [WIKIDATA_HOST, COMMONS_HOST]
USER_AGENT = "u-tubot/1.0 (personal research assistant)"
TMDB_CREDIT = "Images: TMDB"
COMMONS_CREDIT = "Wikimedia Commons"
TMDB_PROFILE_SIZE = "w185"
COMMONS_THUMB_WIDTH = 185
SOURCE_TMDB = "tmdb"
SOURCE_WIKIDATA = "wikidata"
MAIN, GUEST = "main", "guest"
EPISODE, MOVIE = "episode", "movie"
SCOPE_EPISODE, SCOPE_FILM, SCOPE_SERIES = "episode", "film", "series"
SECONDS_PER_DAY = 86400
TEXT_MAX_CHARS = 200
HTTP_OK = 200
TAG_RE = re.compile(r"<[^>]+>")
EPISODE_MARK_RE = re.compile(r"\bS\d+\s*E\d+\b", re.IGNORECASE)
EPISODE_RE = re.compile(
    r"^(?P<show>.+?)\s*(?:[-\u2013\u2014]\s*)?S(?P<season>\d{1,3})\s*E(?P<episode>\d{1,3})$",
    re.IGNORECASE,
)
MOVIE_RE = re.compile(r"^(?P<title>.+?)\s*\((?P<year>(?:19|20)\d{2})\)$")
SHOW_DASHES = " \t\r\n-–—"


class CastRefused(RuntimeError):
    """A cast read failed. The message is one of the fixed lines below: it never holds the address, which
    carries the API key, and never the key itself."""


@dataclass(frozen=True)
class TitleInfo:
    """A title as the screen named it: an episode with its season and episode, or a film with its year."""

    kind: str
    name: str
    season: int | None = None
    episode: int | None = None
    year: int | None = None


@dataclass
class CastPerson:
    """One credited person: the name, the character, whether they are main cast or a guest, and the photo."""

    name: str
    character: str
    kind: str
    photo: str | None
    credit: str | None


@dataclass
class CastList:
    """The credited people of one title, from one source, over one scope (`episode` or `film`)."""

    title: str
    source: str
    scope: str
    people: list[CastPerson]


def cast_list_from_dict(raw: Any) -> CastList | None:
    """A `CastList` back from the JSON form `dataclasses.asdict` writes, or None when it is not one."""
    if not isinstance(raw, dict):
        return None
    title, source, scope = raw.get("title"), raw.get("source"), raw.get("scope")
    listed = raw.get("people")
    if not all(isinstance(value, str) for value in (title, source, scope)):
        return None
    if not isinstance(listed, list):
        return None
    people: list[CastPerson] = []
    for item in listed:
        if not isinstance(item, dict):
            return None
        name, character, kind = item.get("name"), item.get("character"), item.get("kind")
        photo, credit = item.get("photo"), item.get("credit")
        if not all(isinstance(value, str) for value in (name, character, kind)):
            return None
        if photo is not None and not isinstance(photo, str):
            return None
        if credit is not None and not isinstance(credit, str):
            return None
        people.append(CastPerson(name, character, kind, photo, credit))
    return CastList(title, source, scope, people)


def cache_key(info: TitleInfo) -> str:
    """The cache key of a title: kind, casefolded name, season, episode and year, joined by `:`."""

    def part(value: Any) -> str:
        return "" if value is None else str(value)

    return ":".join(
        (info.kind, info.name.casefold(), part(info.season), part(info.episode), part(info.year))
    )


def parse_title(text: str | None) -> TitleInfo | None:
    """`Stargate SG-1 S01E19` (with or without a dash) is an episode; `Dune (2021)` and a plain title are films.

    An episode mark with a zero number, a mark with no show name in front of it, an empty text and one over
    `TEXT_MAX_CHARS` characters are not parsed at all: None, so the caller asks nothing of anyone.
    """
    value = " ".join(str(text or "").split())
    if not value or len(value) > TEXT_MAX_CHARS:
        return None
    found = EPISODE_RE.match(value)
    if found:
        show = found["show"].strip(SHOW_DASHES)
        season, episode = int(found["season"]), int(found["episode"])
        if not show or season < 1 or episode < 1:
            return None
        return TitleInfo(EPISODE, show, season=season, episode=episode)
    if EPISODE_MARK_RE.search(value):
        return None
    found = MOVIE_RE.match(value)
    if found:
        return TitleInfo(MOVIE, found["title"].strip(), year=int(found["year"]))
    return TitleInfo(MOVIE, value)


def _plain(value: Any) -> str:
    """A name or a character as plain text: entities and markup removed, no `<` left, white space collapsed."""
    text = TAG_RE.sub("", html.unescape(str(value or "")))
    return " ".join(text.replace("<", "").split())[:TEXT_MAX_CHARS]


def _photo(base: str | None, profile: Any) -> str | None:
    if base and isinstance(profile, str) and profile.startswith("/"):
        return f"{base}{TMDB_PROFILE_SIZE}{profile}"
    return None


def _people(
    credits: Any, base: str | None, groups: tuple[tuple[str, str], ...], limit: int
) -> list[CastPerson]:
    """The credited people of a credits answer: one group per list, in the order given, cut to `limit`."""
    people: list[CastPerson] = []
    if not isinstance(credits, dict):
        return people
    for key, kind in groups:
        for item in credits.get(key) or []:
            if not isinstance(item, dict):
                continue
            name = _plain(item.get("name"))
            if not name:
                continue
            photo = _photo(base, item.get("profile_path"))
            people.append(
                CastPerson(
                    name=name,
                    character=_plain(item.get("character")),
                    kind=kind,
                    photo=photo,
                    credit=TMDB_CREDIT if photo else None,
                )
            )
    return people[:limit]


def _hit(raw: Any) -> dict[str, Any] | None:
    """The first search result that carries an id; None when the answer names no title."""
    listed = raw.get("results") if isinstance(raw, dict) else None
    for item in listed if isinstance(listed, list) else []:
        if isinstance(item, dict) and isinstance(item.get("id"), int):
            return item
    return None


async def _get_json(
    cfg: Config,
    url: str,
    params: dict[str, str],
    hosts: list[str],
    *,
    transport: httpx.AsyncBaseTransport | None,
    resolver: Resolver,
) -> Any:
    """One GET and its JSON body, read under `[cast] response_max_bytes`. Raises `CastRefused` for a non-200,
    an oversized or unreadable answer and for a refused hop; the address (which carries the key) is in none of
    those messages, and the URL is never logged."""
    target = f"{url}?{urlencode(params)}"
    try:
        async with guarded_get(
            target,
            allow_hosts=hosts,
            max_redirects=0,
            timeout_s=cfg.cast.timeout_s,
            transport=transport,
            resolver=resolver,
            headers={"User-Agent": USER_AGENT},
        ) as resp:
            if resp.status_code != HTTP_OK:
                raise CastRefused(f"The cast service answered HTTP {resp.status_code}.")
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body.extend(chunk)
                if len(body) > cfg.cast.response_max_bytes:
                    raise CastRefused("The cast answer was too large.")
            return json.loads(bytes(body))
    except UrlRejected:
        raise CastRefused("The cast address was refused.") from None
    except (httpx.HTTPError, httpx.InvalidURL):
        raise CastRefused("The cast service could not be reached.") from None
    except ValueError:
        raise CastRefused("The cast service answered nonsense.") from None


class TmdbCast:
    """Reads the credited cast of one title from TMDB.

    `transport` and `resolver` are the seams the tests use: every request goes through `urlguard.guarded_get`, so a
    test answers it with a mock transport and a resolver that never leaves the machine, and the server pins the hop.
    """

    def __init__(
        self,
        cfg: Config,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self.cfg = cfg
        self.transport = transport
        self.resolver = resolver
        self.image_base: str | None = None

    async def resolve(self, info: TitleInfo) -> CastList | None:
        """The credited people of `info`, or None: no key, a title the service does not know, a failure, or an
        empty cast. The key is read here and only here, and an empty one costs no request at all."""
        key = (os.environ.get(self.cfg.cast.tmdb_key_env) or "").strip()
        if not key:
            return None
        try:
            base = await self._image_base(key)
            if info.kind == EPISODE:
                return await self._episode(info, key, base)
            return await self._film(info, key, base)
        except CastRefused as exc:
            log.info("cast list: %s", exc)
            return None

    async def _get_json(self, url: str, params: dict[str, str], hosts: list[str]) -> Any:
        return await _get_json(
            self.cfg, url, params, hosts, transport=self.transport, resolver=self.resolver
        )

    async def _image_base(self, key: str) -> str | None:
        """The base url of the profile photos, read once per object."""
        if self.image_base is None:
            raw = await self._get_json(f"{TMDB_API}/configuration", {"api_key": key}, [TMDB_HOST])
            images = raw.get("images") if isinstance(raw, dict) else None
            base = images.get("secure_base_url") if isinstance(images, dict) else None
            if isinstance(base, str) and base.startswith("https://"):
                self.image_base = base
        return self.image_base

    async def _episode(self, info: TitleInfo, key: str, base: str | None) -> CastList | None:
        search = await self._get_json(
            f"{TMDB_API}/search/tv", {"api_key": key, "query": info.name}, [TMDB_HOST]
        )
        show = _hit(search)
        if show is None:
            return None
        credits = await self._get_json(
            f"{TMDB_API}/tv/{show['id']}/season/{info.season}/episode/{info.episode}/credits",
            {"api_key": key},
            [TMDB_HOST],
        )
        people = _people(
            credits, base, (("cast", MAIN), ("guest_stars", GUEST)), self.cfg.cast.people_max
        )
        if not people:
            return None
        name = _plain(show.get("name")) or info.name
        return CastList(
            f"{name} — S{info.season:02d}E{info.episode:02d}",
            SOURCE_TMDB,
            SCOPE_EPISODE,
            people,
        )

    async def _film(self, info: TitleInfo, key: str, base: str | None) -> CastList | None:
        params = {"api_key": key, "query": info.name}
        if info.year:
            params["year"] = str(info.year)
        search = await self._get_json(f"{TMDB_API}/search/movie", params, [TMDB_HOST])
        movie = _hit(search)
        if movie is None:
            return None
        credits = await self._get_json(
            f"{TMDB_API}/movie/{movie['id']}/credits", {"api_key": key}, [TMDB_HOST]
        )
        people = _people(credits, base, (("cast", MAIN),), self.cfg.cast.people_max)
        if not people:
            return None
        return CastList(_plain(movie.get("title")) or info.name, SOURCE_TMDB, SCOPE_FILM, people)


def _wikidata_id(raw: Any) -> str | None:
    """The id of the first search hit; None when the search names no item."""
    listed = raw.get("search") if isinstance(raw, dict) else None
    for item in listed if isinstance(listed, list) else []:
        if isinstance(item, dict):
            ident = item.get("id")
            if isinstance(ident, str) and ident:
                return ident
    return None


def _entities(raw: Any) -> dict[str, Any]:
    entities = raw.get("entities") if isinstance(raw, dict) else None
    return entities if isinstance(entities, dict) else {}


def _claim_values(claims: Any, prop: str) -> list[Any]:
    statements = claims.get(prop) if isinstance(claims, dict) else None
    values: list[Any] = []
    for statement in statements if isinstance(statements, list) else []:
        if not isinstance(statement, dict):
            continue
        snak = statement.get("mainsnak")
        if not isinstance(snak, dict):
            continue
        datavalue = snak.get("datavalue")
        if not isinstance(datavalue, dict):
            continue
        values.append(datavalue.get("value"))
    return values


def _claim_ids(claims: Any, prop: str) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    for value in _claim_values(claims, prop):
        if isinstance(value, dict):
            ident = value.get("id")
            if isinstance(ident, str) and ident and ident not in seen:
                seen.add(ident)
                ids.append(ident)
    return ids


def _claim_string(claims: Any, prop: str) -> str | None:
    for value in _claim_values(claims, prop):
        if isinstance(value, str) and value.strip():
            return value
    return None


def _file_title(name: str) -> str:
    value = " ".join(str(name).split())
    if value[:5].casefold() == "file:":
        return value
    return f"File:{value}"


def _file_key(title: Any) -> str:
    text = str(title)
    if text[:5].casefold() == "file:":
        text = text[5:]
    return text.replace("_", " ").casefold()


def _commons_pages(raw: Any) -> dict[str, dict[str, Any]]:
    query = raw.get("query") if isinstance(raw, dict) else None
    if not isinstance(query, dict):
        return {}
    pages = query.get("pages")
    mapping: dict[str, dict[str, Any]] = {}
    if isinstance(pages, dict):
        for page in pages.values():
            if isinstance(page, dict) and isinstance(page.get("title"), str):
                mapping[_file_key(page["title"])] = page
    normalized = query.get("normalized")
    for entry in normalized if isinstance(normalized, list) else []:
        if isinstance(entry, dict):
            old, new = entry.get("from"), entry.get("to")
            if isinstance(old, str) and isinstance(new, str):
                page = mapping.get(_file_key(new))
                if page is not None:
                    mapping[_file_key(old)] = page
    return mapping


def _meta_value(metadata: Any, key: str) -> Any:
    entry = metadata.get(key) if isinstance(metadata, dict) else None
    return entry.get("value") if isinstance(entry, dict) else None


def _commons_photo(
    image: str | None, pages: dict[str, dict[str, Any]]
) -> tuple[str | None, str | None]:
    if not image:
        return None, None
    page = pages.get(_file_key(image))
    if not isinstance(page, dict):
        return None, None
    listed = page.get("imageinfo")
    info = (
        listed[0] if isinstance(listed, list) and listed and isinstance(listed[0], dict) else None
    )
    thumb = info.get("thumburl") if info else None
    if not isinstance(thumb, str) or not thumb:
        return None, None
    metadata = info.get("extmetadata")
    artist = _plain(_meta_value(metadata, "Artist"))
    licence = _plain(_meta_value(metadata, "LicenseShortName"))
    credit = ", ".join(part for part in (artist, licence, COMMONS_CREDIT) if part)
    return thumb, credit


class WikidataCast:
    """Reads the main cast of a series from Wikidata with Commons photos, for an episode title.

    Wikidata has no guest list per episode, so the answer covers the series (`scope="series"`) and only main cast
    people (`kind="main"`, no character). A person without a free Commons image keeps `photo=None`.
    """

    def __init__(
        self,
        cfg: Config,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self.cfg = cfg
        self.transport = transport
        self.resolver = resolver

    async def resolve(self, info: TitleInfo | None) -> CastList | None:
        """The main cast of an episode's series, or None: a film, a title Wikidata does not know, a failure or an
        empty cast."""
        if info is None or info.kind != EPISODE:
            return None
        try:
            found = await self._get_json(
                WIKIDATA_API,
                {
                    "action": "wbsearchentities",
                    "search": info.name,
                    "language": "en",
                    "type": "item",
                    "format": "json",
                    "limit": "1",
                },
                WIKIDATA_HOSTS,
            )
            qid = _wikidata_id(found)
            if qid is None:
                return None
            raw = await self._get_json(
                WIKIDATA_API,
                {
                    "action": "wbgetentities",
                    "ids": qid,
                    "props": "claims",
                    "format": "json",
                },
                WIKIDATA_HOSTS,
            )
            entities = _entities(raw)
            entity = entities.get(qid)
            if not isinstance(entity, dict):
                entity = next((e for e in entities.values() if isinstance(e, dict)), None)
            if not isinstance(entity, dict):
                return None
            ids = _claim_ids(entity.get("claims"), "P161")[: self.cfg.cast.people_max]
            if not ids:
                return None
            raw = await self._get_json(
                WIKIDATA_API,
                {
                    "action": "wbgetentities",
                    "ids": "|".join(ids),
                    "props": "labels|claims",
                    "languages": "en",
                    "format": "json",
                },
                WIKIDATA_HOSTS,
            )
            entities = _entities(raw)
            rows: list[tuple[str, str | None]] = []
            for ident in ids:
                item = entities.get(ident)
                if not isinstance(item, dict):
                    continue
                labels = item.get("labels")
                label = labels.get("en") if isinstance(labels, dict) else None
                name = _plain(label.get("value")) if isinstance(label, dict) else ""
                if not name:
                    continue
                rows.append((name, _claim_string(item.get("claims"), "P18")))
            if not rows:
                return None
            images = [image for _, image in rows if image]
            pages: dict[str, dict[str, Any]] = {}
            if images:
                titles = "|".join(dict.fromkeys(_file_title(image) for image in images))
                raw = await self._get_json(
                    COMMONS_API,
                    {
                        "action": "query",
                        "titles": titles,
                        "prop": "imageinfo",
                        "iiprop": "url|extmetadata",
                        "iiurlwidth": str(COMMONS_THUMB_WIDTH),
                        "format": "json",
                    },
                    WIKIDATA_HOSTS,
                )
                pages = _commons_pages(raw)
            people: list[CastPerson] = []
            for name, image in rows:
                photo, credit = _commons_photo(image, pages)
                people.append(CastPerson(name, "", MAIN, photo, credit))
            return CastList(_plain(info.name), SOURCE_WIKIDATA, SCOPE_SERIES, people)
        except CastRefused as exc:
            log.info("cast list: %s", exc)
            return None

    async def _get_json(self, url: str, params: dict[str, str], hosts: list[str]) -> Any:
        return await _get_json(
            self.cfg, url, params, hosts, transport=self.transport, resolver=self.resolver
        )


class CastLookup:
    """One cast answer per title: a cache in `cast_cache`, TMDB first, then Wikidata for an episode.

    `clock` is the seam the tests use to age a cache row. A non-empty answer is stored under `cache_key(info)` and
    stays fresh for `[cast] cache_days`; `prune` drops the rows older than that.
    """

    def __init__(
        self,
        cfg: Config,
        db: Database,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.clock = clock
        self.tmdb = TmdbCast(cfg, transport=transport, resolver=resolver)
        self.wikidata = WikidataCast(cfg, transport=transport, resolver=resolver)

    async def resolve(self, info: TitleInfo | None) -> CastList | None:
        """The cached cast of `info` when it is younger than `cache_days`, else a fresh TMDB answer or, for an
        episode with nothing from TMDB, Wikidata. Nothing is stored when both give nothing."""
        if info is None:
            return None
        key = cache_key(info)
        now = self.clock()
        max_age_s = self.cfg.cast.cache_days * SECONDS_PER_DAY
        row = self.db.one("SELECT json, created_at FROM cast_cache WHERE key=?", [key])
        if row is not None and now - row["created_at"] < max_age_s:
            try:
                cached = cast_list_from_dict(json.loads(row["json"]))
            except ValueError:
                cached = None
            if cached is not None:
                return cached
        found = await self.tmdb.resolve(info)
        if found is None and info.kind == EPISODE:
            found = await self.wikidata.resolve(info)
        if found is None or not found.people:
            return None
        self.db.execute(
            "INSERT OR REPLACE INTO cast_cache(key,json,created_at) VALUES(?,?,?)",
            [key, json.dumps(asdict(found)), now],
        )
        return found

    def prune(self) -> None:
        cutoff = self.clock() - self.cfg.cast.cache_days * SECONDS_PER_DAY
        self.db.execute("DELETE FROM cast_cache WHERE created_at < ?", [cutoff])
