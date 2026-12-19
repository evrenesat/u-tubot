"""The credited cast of a film or episode: title parsing, TMDB, the Wikidata fallback, the cache and the hard rules.
No network: saved answers under tests/fixtures/cast/ are served by an httpx mock transport."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from utubot import castlist
from utubot.castlist import CastLookup, parse_title, resolve_cast
from utubot.db import Database

FIXTURES = Path(__file__).parent / "fixtures" / "cast"
KEY = "test-tmdb-key-value"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class Clock:
    def __init__(self, now: float = 1_000_000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


class Api:
    """Answers the saved fixtures by host and path; records every request URL."""

    def __init__(self, *, tmdb: bool = True, wikidata: bool = True):
        self.urls: list[str] = []
        self.tmdb, self.wikidata = tmdb, wikidata
        self.tv_episode = "tmdb_episode_credits.json"
        self.fail_episode = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        path = request.url.path
        url = f"{request.url.scheme}://{host}{request.url.raw_path.decode()}"
        self.urls.append(url)
        if host == "api.themoviedb.org":
            if not self.tmdb:
                return httpx.Response(500)
            if path == "/3/configuration":
                return self._ok("tmdb_configuration.json")
            if path == "/3/search/tv":
                return self._ok("tmdb_search_tv.json")
            if path.endswith("/credits") and "/season/" in path:
                if self.fail_episode:
                    return httpx.Response(404)
                return self._ok(self.tv_episode)
            if path == "/3/search/movie":
                return self._ok("tmdb_search_movie.json")
            if path.startswith("/3/movie/") and path.endswith("/credits"):
                return self._ok("tmdb_movie_credits.json")
            return httpx.Response(404)
        if host == "www.wikidata.org":
            if not self.wikidata:
                return httpx.Response(500)
            action = request.url.params.get("action")
            if action == "wbsearchentities":
                return self._ok("wikidata_search.json")
            if action == "wbgetentities" and request.url.params.get("props") == "claims":
                return self._ok("wikidata_series.json")
            return self._ok("wikidata_people.json")
        if host == "commons.wikimedia.org":
            return self._ok("commons_imageinfo.json")
        return httpx.Response(404)

    @staticmethod
    def _ok(name: str) -> httpx.Response:
        return httpx.Response(200, json=fixture(name))


@pytest.fixture
def lookup_env(env, monkeypatch):
    """A cast lookup with the saved answers; the key is set through the environment, never written anywhere."""
    api = Api()
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=_public,
        clock=Clock(),
    )
    return lookup, api


async def _public(host, port):
    return ["93.184.216.34"]


# ---- title parsing ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,kind,name,season,episode",
    [
        ("Stargate SG-1 — S01E19", "episode", "Stargate SG-1", 1, 19),
        ("Stargate SG-1 - S1E2", "episode", "Stargate SG-1", 1, 2),
        ("Stargate SG-1 – s10e100", "episode", "Stargate SG-1", 10, 100),
    ],
)
def test_an_episode_title_is_parsed_into_show_season_and_episode(text, kind, name, season, episode):
    info = parse_title(text)
    assert (info.kind, info.name, info.season, info.episode) == (kind, name, season, episode)


def test_a_movie_title_keeps_its_year_and_a_plain_title_is_a_movie():
    info = parse_title("Stargate (1994)")
    assert (info.kind, info.name, info.year) == ("movie", "Stargate", 1994)
    assert parse_title("Stargate").kind == "movie"


@pytest.mark.parametrize("text", [None, "", "   ", "x" * 300])
def test_empty_or_overlong_titles_give_no_lookup(text):
    assert parse_title(text) is None


def test_a_zero_season_or_episode_is_not_an_episode():
    assert parse_title("Stargate SG-1 — S00E00") is None


# ---- TMDB -----------------------------------------------------------------------------------------


async def test_an_episode_comes_from_tmdb_with_guest_stars_first_and_photos_credited(lookup_env):
    lookup, api = lookup_env
    found = await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup)
    assert found.source == "tmdb" and found.scope == "episode"
    assert found.title == "Stargate SG-1 — S01E19"
    names = [(p.name, p.character, p.kind) for p in found.people]
    assert names[0] == ("Jay Brazeau", "Harlan", "guest")
    assert ("Richard Dean Anderson", "Jack O'Neill", "main") in names
    assert [p.name for p in found.people].count("Jay Brazeau") == 1
    jay = found.people[0]
    assert jay.photo == "https://image.tmdb.example/t/p/w185/jb.jpg"
    assert jay.credit == "Images: TMDB"
    amanda = next(p for p in found.people if p.name == "Amanda Tapping")
    assert amanda.photo is None and amanda.credit is None


async def test_the_key_goes_to_tmdb_only_and_the_episode_path_is_built_from_the_numbers(lookup_env):
    lookup, api = lookup_env
    await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup)
    assert any("/tv/4629/season/1/episode/19/credits" in u for u in api.urls)
    assert all(
        u.startswith("https://api.themoviedb.org/3/")
        or u.startswith("https://www.wikidata.org/")
        or u.startswith("https://commons.")
        for u in api.urls
    )
    assert all(KEY not in u for u in api.urls if "api.themoviedb.org" not in u)


async def test_a_movie_comes_from_tmdb_with_the_year_in_the_search(lookup_env):
    lookup, api = lookup_env
    found = await resolve_cast(parse_title("Stargate (1994)"), lookup)
    assert found.scope == "film" and found.source == "tmdb"
    assert [p.character for p in found.people] == ["Jack O'Neil", "Daniel Jackson"]
    assert any("year=1994" in u for u in api.urls)


async def test_an_empty_key_skips_tmdb_and_uses_the_fallback(env, monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", "")
    api = Api()
    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=_public,
        clock=Clock(),
    )
    found = await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup)
    assert found.source == "wikidata"
    assert not any("api.themoviedb.org" in u for u in api.urls)


async def test_a_missing_key_variable_skips_tmdb_too(env, monkeypatch):
    monkeypatch.delenv("UTUBOT_TMDB_KEY", raising=False)
    api = Api()
    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=_public,
        clock=Clock(),
    )
    assert (await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup)).source == "wikidata"
    assert not any("themoviedb" in u for u in api.urls)


# ---- Wikidata and Commons fallback ----------------------------------------------------------------


async def test_without_a_key_the_series_cast_comes_from_wikidata_with_commons_credit(
    env, monkeypatch
):
    monkeypatch.delenv("UTUBOT_TMDB_KEY", raising=False)
    api = Api()
    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=_public,
        clock=Clock(),
    )
    found = await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup)
    assert found.source == "wikidata" and found.scope == "series"
    anderson = next(p for p in found.people if p.name == "Richard Dean Anderson")
    assert anderson.photo == "https://upload.wikimedia.example/thumb/rda.jpg"
    assert anderson.credit == "Gage Skidmore, CC BY-SA 3.0, Wikimedia Commons"
    tapping = next(p for p in found.people if p.name == "Amanda Tapping")
    assert tapping.photo is None and tapping.credit is None


async def test_a_wikidata_failure_gives_no_list_and_no_error(env, monkeypatch):
    monkeypatch.delenv("UTUBOT_TMDB_KEY", raising=False)
    api = Api(wikidata=False)
    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=_public,
        clock=Clock(),
    )
    assert await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup) is None


async def test_a_movie_has_no_wikidata_fallback(env, monkeypatch):
    monkeypatch.delenv("UTUBOT_TMDB_KEY", raising=False)
    api = Api()
    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=_public,
        clock=Clock(),
    )
    assert await resolve_cast(parse_title("Stargate (1994)"), lookup) is None
    assert not any("wikidata" in u for u in api.urls)


async def test_a_missing_episode_on_tmdb_falls_back_to_wikidata(lookup_env):
    lookup, api = lookup_env
    api.fail_episode = True
    found = await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup)
    assert found.source == "wikidata"


# ---- cache, rules and the guard -------------------------------------------------------------------


async def test_a_resolved_cast_is_cached_per_episode_for_the_configured_days(lookup_env, env):
    lookup, api = lookup_env
    info = parse_title("Stargate SG-1 — S01E19")
    first = await resolve_cast(info, lookup)
    calls = len(api.urls)
    second = await resolve_cast(info, lookup)
    assert len(api.urls) == calls
    assert second == first


async def test_a_cached_cast_expires_after_cast_cache_days(lookup_env, env):
    lookup, api = lookup_env
    info = parse_title("Stargate SG-1 — S01E19")
    await resolve_cast(info, lookup)
    calls = len(api.urls)
    lookup.clock = Clock(1_000_000.0 + (env.svc.cfg.research.cast_cache_days + 1) * 86400)
    await resolve_cast(info, lookup)
    assert len(api.urls) > calls


async def test_an_episode_with_no_credits_gives_no_list_and_is_not_cached(env, monkeypatch):
    monkeypatch.delenv("UTUBOT_TMDB_KEY", raising=False)
    api = Api(wikidata=False)
    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=_public,
        clock=Clock(),
    )
    assert await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup) is None
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM cast_cache")["n"] == 0


async def test_the_cache_table_stores_the_list_as_json(lookup_env, env):
    lookup, _api = lookup_env
    await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup)
    row = env.svc.db.one("SELECT json FROM cast_cache")
    stored = json.loads(row["json"])
    assert stored["source"] == "tmdb" and stored["people"][0]["name"] == "Jay Brazeau"


def test_the_research_config_has_the_cast_settings(env):
    cfg = env.svc.cfg.research
    assert cfg.cast_cache_days == 30 and cfg.cast_timeout_s == 10.0
    assert cfg.tmdb_key_env == "UTUBOT_TMDB_KEY"


async def test_a_request_error_in_the_lookup_is_not_raised(env, monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)

    def boom(request):
        raise httpx.ConnectError("no route", request=request)

    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(boom),
        resolver=_public,
        clock=Clock(),
    )
    assert await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup) is None


async def test_a_host_that_resolves_to_a_private_address_is_refused(env, monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    api = Api()

    async def private(host, port):
        return ["10.0.0.5"]

    lookup = CastLookup(
        env.svc.cfg,
        env.svc.db,
        transport=httpx.MockTransport(api.handle),
        resolver=private,
        clock=Clock(),
    )
    assert await resolve_cast(parse_title("Stargate SG-1 — S01E19"), lookup) is None
    assert api.urls == []


def test_the_module_exposes_the_two_sources_and_the_cache_key():
    assert castlist.SOURCE_TMDB == "tmdb" and castlist.SOURCE_WIKIDATA == "wikidata"
    assert (
        castlist.cache_key(parse_title("Stargate SG-1 — S01E19")) == "episode:stargate sg-1:1:19:0"
    )


def test_database_has_the_cast_cache_table(env):
    assert isinstance(env.svc.db, Database)
    assert env.svc.db.one("SELECT name FROM sqlite_master WHERE name='cast_cache'") is not None
