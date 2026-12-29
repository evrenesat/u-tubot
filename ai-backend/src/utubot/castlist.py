"""The credited cast of a film or an episode: who a title credits, with the character and a photo of each.

One source here, TMDB (`TmdbCast`): the show or the film is found by name, its credits are read, and every credited
person keeps the name, the character and a profile photo with the "Images: TMDB" credit line. The API key is *named*
by `[cast] tmdb_key_env` and read from the environment when a cast is asked for; it rides in the query of the request
and never enters a log line, an exception message or a value handed back. Without that variable the source is off and
`resolve` answers None without making a single request.

Nothing is cached and no face is compared here: the Wikidata and Commons fallback and the cache are UTB-731-2, and a
model never names a person from a face.
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from .config import Config
from .urlguard import Resolver, UrlRejected, guarded_get, system_resolver

log = logging.getLogger("utubot.castlist")

TMDB_API = "https://api.themoviedb.org/3"
TMDB_HOST = "api.themoviedb.org"
USER_AGENT = "u-tubot/1.0 (personal research assistant)"
TMDB_CREDIT = "Images: TMDB"
TMDB_PROFILE_SIZE = "w185"
SOURCE_TMDB = "tmdb"
MAIN, GUEST = "main", "guest"
EPISODE, MOVIE = "episode", "movie"
SCOPE_EPISODE, SCOPE_FILM = "episode", "film"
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
        """One GET and its JSON body, read under `[cast] response_max_bytes`. Raises `CastRefused` for a non-200,
        an oversized or unreadable answer and for a refused hop; the address (which carries the key) is in none of
        those messages, and the URL is never logged."""
        target = f"{url}?{urlencode(params)}"
        try:
            async with guarded_get(
                target,
                allow_hosts=hosts,
                max_redirects=0,
                timeout_s=self.cfg.cast.timeout_s,
                transport=self.transport,
                resolver=self.resolver,
                headers={"User-Agent": USER_AGENT},
            ) as resp:
                if resp.status_code != HTTP_OK:
                    raise CastRefused(f"The cast service answered HTTP {resp.status_code}.")
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self.cfg.cast.response_max_bytes:
                        raise CastRefused("The cast answer was too large.")
                return json.loads(bytes(body))
        except UrlRejected:
            raise CastRefused("The cast address was refused.") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise CastRefused("The cast service could not be reached.") from None
        except ValueError:
            raise CastRefused("The cast service answered nonsense.") from None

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
