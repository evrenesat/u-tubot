"""The credited cast of a title (UTB-731 slice 1): the title parsing and the TMDB read.

Every answer below is invented — a fake show, fake actors and a fake image host — and served by an
`httpx.MockTransport`, so no test spends a key or reaches the network.
"""

from __future__ import annotations

import logging

import httpx
import pytest

from tests.test_films import public
from utubot.castlist import EPISODE, MOVIE, CastRefused, TmdbCast, parse_title
from utubot.config import Config

KEY = "invented-test-key"
HOST = "api.themoviedb.org"
API = "https://api.themoviedb.org/3"
IMAGES = "https://image.tmdb.example/"
SHOW = "Halo Nine"
MOVIE_TITLE = "Salt Road"

CONFIGURATION = {"images": {"secure_base_url": IMAGES}}
SEARCH_TV = {"results": [{"id": 4242, "name": SHOW}]}
EPISODE_CREDITS = {
    "cast": [
        {"name": "Ada Vernel", "character": "Commander Ilse", "profile_path": "/av.jpg"},
        {"name": "Bo Tam", "character": "Pilot Renn", "profile_path": None},
    ],
    "guest_stars": [
        {"name": "Cy Anwar", "character": "Harlan", "profile_path": "/ca.jpg"},
    ],
}
SEARCH_MOVIE = {"results": [{"id": 777, "title": MOVIE_TITLE}]}
MOVIE_CREDITS = {
    "cast": [
        {"name": "Dee Marsh", "character": "The Cartographer", "profile_path": "/dm.jpg"},
    ]
}


class Service:
    """The cast service as one fake transport: one invented answer per path, and every request it saw."""

    def __init__(self, *, status=200, credits=None, search_tv=None, search_movie=None, body=None):
        self.status = status
        self.credits = EPISODE_CREDITS if credits is None else credits
        self.search_tv = SEARCH_TV if search_tv is None else search_tv
        self.search_movie = SEARCH_MOVIE if search_movie is None else search_movie
        self.body = body
        self.requests: list[tuple[str, dict]] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            self.requests.append((path, dict(request.url.params.multi_items())))
            if self.status != 200:
                return httpx.Response(self.status)
            if self.body is not None:
                return httpx.Response(200, text=self.body)
            if path == "/3/configuration":
                return httpx.Response(200, json=CONFIGURATION)
            if path == "/3/search/tv":
                return httpx.Response(200, json=self.search_tv)
            if path == "/3/search/movie":
                return httpx.Response(200, json=self.search_movie)
            if path.endswith("/credits"):
                return httpx.Response(200, json=self.credits)
            return httpx.Response(404)

        return httpx.MockTransport(handler)

    def paths(self):
        return [path for path, _ in self.requests]

    def queries(self):
        return [query for _, query in self.requests]


def cast(service: Service, cfg: Config | None = None) -> TmdbCast:
    return TmdbCast(cfg or Config(), transport=service.transport(), resolver=public)


# ---- the title -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,name,season,episode",
    [
        ("Stargate SG-1 S01E19", "Stargate SG-1", 1, 19),
        ("Stargate SG-1 - S01E19", "Stargate SG-1", 1, 19),
        ("Stargate SG-1 — S10E100", "Stargate SG-1", 10, 100),
        ("  Halo   Nine  s2e3 ", "Halo Nine", 2, 3),
    ],
)
def test_an_episode_title_gives_the_show_the_season_and_the_episode(text, name, season, episode):
    info = parse_title(text)
    assert (info.kind, info.name, info.season, info.episode) == (EPISODE, name, season, episode)
    assert info.year is None


def test_a_film_keeps_its_year_and_a_plain_title_is_a_film():
    assert parse_title("Dune (2021)").kind == MOVIE
    assert (parse_title("Dune (2021)").name, parse_title("Dune (2021)").year) == ("Dune", 2021)
    assert (parse_title("Dune").name, parse_title("Dune").year) == ("Dune", None)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "   ",
        "S01E19",
        "- S01E19",
        "Stargate SG-1 - S00E00",
        "Stargate SG-1 - S01E00",
        "Stargate SG-1 S01E19 (part 1)",
        "x" * 201,
    ],
)
def test_a_title_that_is_not_a_show_and_episode_is_not_parsed(text):
    assert parse_title(text) is None


# ---- TMDB ------------------------------------------------------------------------------------------


async def test_an_episode_gives_the_main_cast_then_the_guests_with_their_photos(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    service = Service()

    found = await cast(service).resolve(parse_title(f"{SHOW} S01E19"))

    assert (found.title, found.source, found.scope) == (f"{SHOW} — S01E19", "tmdb", "episode")
    assert [(p.name, p.character, p.kind) for p in found.people] == [
        ("Ada Vernel", "Commander Ilse", "main"),
        ("Bo Tam", "Pilot Renn", "main"),
        ("Cy Anwar", "Harlan", "guest"),
    ]
    assert found.people[0].photo == f"{IMAGES}w185/av.jpg"
    assert found.people[0].credit == "Images: TMDB"
    assert found.people[1].photo is None and found.people[1].credit is None
    assert found.people[2].photo == f"{IMAGES}w185/ca.jpg"


async def test_the_episode_is_asked_by_the_numbers_and_the_key_rides_in_the_query(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    service = Service()

    await cast(service).resolve(parse_title(f"{SHOW} - S01E19"))

    assert service.paths() == [
        "/3/configuration",
        "/3/search/tv",
        "/3/tv/4242/season/1/episode/19/credits",
    ]
    assert all(query["api_key"] == KEY for query in service.queries())
    assert service.queries()[1]["query"] == SHOW


async def test_a_film_comes_from_the_movie_search_with_its_year(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    service = Service(credits=MOVIE_CREDITS, search_movie=SEARCH_MOVIE)

    found = await cast(service).resolve(parse_title(f"{MOVIE_TITLE} (1994)"))

    assert (found.title, found.source, found.scope) == (MOVIE_TITLE, "tmdb", "film")
    assert [(p.name, p.kind) for p in found.people] == [("Dee Marsh", "main")]
    assert found.people[0].photo == f"{IMAGES}w185/dm.jpg"
    assert service.paths() == ["/3/configuration", "/3/search/movie", "/3/movie/777/credits"]
    assert service.queries()[1] == {"api_key": KEY, "query": MOVIE_TITLE, "year": "1994"}


async def test_the_image_base_is_read_once_per_object(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    service = Service(credits=MOVIE_CREDITS, search_movie=SEARCH_MOVIE)
    tmdb = cast(service)

    await tmdb.resolve(parse_title(f"{SHOW} S01E19"))
    await tmdb.resolve(parse_title(f"{MOVIE_TITLE} (1994)"))

    assert service.paths().count("/3/configuration") == 1


async def test_without_a_key_nothing_is_asked(monkeypatch):
    monkeypatch.delenv("UTUBOT_TMDB_KEY", raising=False)
    service = Service()

    assert await cast(service).resolve(parse_title(f"{SHOW} S01E19")) is None
    assert service.requests == []


async def test_an_empty_key_variable_asks_nothing_either(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", "   ")
    service = Service()

    assert await cast(service).resolve(parse_title(f"{SHOW} S01E19")) is None
    assert service.requests == []


async def test_a_service_failure_gives_no_cast(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)

    assert await cast(Service(status=404)).resolve(parse_title(f"{SHOW} S01E19")) is None


async def test_an_empty_cast_gives_nothing(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)

    found = await cast(Service(credits={"cast": [], "guest_stars": []})).resolve(
        parse_title(f"{SHOW} S01E19")
    )
    assert found is None


async def test_an_answer_that_is_not_json_gives_nothing(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)

    found = await cast(Service(body="<html>no</html>")).resolve(parse_title(f"{SHOW} S01E19"))
    assert found is None


async def test_a_title_the_service_does_not_know_gives_nothing(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    service = Service(search_tv={"results": []})

    assert await cast(service).resolve(parse_title(f"{SHOW} S01E19")) is None
    assert "/3/tv/4242/season/1/episode/19/credits" not in service.paths()


async def test_the_key_is_never_in_an_error_text_or_a_log_line(monkeypatch, caplog):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    caplog.set_level(logging.INFO, logger="utubot.castlist")
    service = Service(status=500)
    tmdb = cast(service)

    with pytest.raises(CastRefused) as caught:
        await tmdb._get_json(f"{API}/search/tv", {"api_key": KEY, "query": SHOW}, [HOST])
    assert KEY not in repr(caught.value)
    assert await tmdb.resolve(parse_title(f"{SHOW} S01E19")) is None
    assert KEY not in caplog.text


async def test_the_crew_is_cut_at_people_max(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    cfg = Config()
    cfg.cast.people_max = 5
    credits = {
        "cast": [
            {"name": f"Person {n}", "character": "Self", "profile_path": None} for n in range(9)
        ],
        "guest_stars": [{"name": "Cy Anwar", "character": "Harlan", "profile_path": None}],
    }

    found = await cast(Service(credits=credits), cfg).resolve(parse_title(f"{SHOW} S01E19"))

    assert len(found.people) == 5
    assert [p.name for p in found.people] == [f"Person {n}" for n in range(5)]


async def test_a_name_with_markup_is_plain_text(monkeypatch):
    monkeypatch.setenv("UTUBOT_TMDB_KEY", KEY)
    credits = {
        "cast": [
            {"name": "<b>Ada</b> Vernel", "character": "Cmdr <i>Ilse</i>", "profile_path": None}
        ]
    }

    found = await cast(Service(credits=credits)).resolve(parse_title(f"{SHOW} S01E19"))

    assert (found.people[0].name, found.people[0].character) == ("Ada Vernel", "Cmdr Ilse")
