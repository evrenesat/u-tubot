"""The scores of a title (IMDb, Rotten Tomatoes): read from the ratings service by IMDb id, kept on the server, served to the clients
(`film_ratings.py`). The service is a fake transport; no test spends a key or reaches the network."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from tests.conftest import anon_client
from tests.test_films import public
from utubot.config import FilmRatingsConfig
from utubot.db import Database
from utubot.film_ratings import FilmRatings, scores

TITLE = "tt9000001"
OTHER = "tt9000002"
KEY_VAR = "UTUBOT_TEST_OMDB_KEY"
T0 = 1_800_000_000.0
ANSWER = {
    "Title": "Synthetic Pilots",
    "Type": "series",
    "Year": "2019–2025",
    "Runtime": "46 min",
    "imdbRating": "8.9",
    "imdbVotes": "1,903,221",
    "Ratings": [
        {"Source": "Internet Movie Database", "Value": "8.9/10"},
        {"Source": "Rotten Tomatoes", "Value": "91%"},
        {"Source": "Metacritic", "Value": "75/100"},
    ],
    "Response": "True",
}


class Ratings:
    """The ratings service as one fake HTTP transport: one answer per id, and every call it saw."""

    def __init__(self, answers=None, status=200):
        self.answers = {TITLE: ANSWER} if answers is None else answers
        self.status = status
        self.requests: list[tuple[str, dict]] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            host = request.headers.get("host", "").split(":")[0]
            query = dict(request.url.params.multi_items())
            self.requests.append((host, query))
            if self.status != 200:
                return httpx.Response(self.status)
            found = self.answers.get(query.get("i", ""))
            if found is None:
                return httpx.Response(200, json={"Response": "False", "Error": "Movie not found!"})
            return httpx.Response(200, json=found)

        return httpx.MockTransport(handler)

    def asked(self):
        return [query.get("i") for _, query in self.requests]


class Clock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now


def service(fake: Ratings, db=None, clock=None, cfg=None, key=KEY_VAR):
    cfg = cfg or FilmRatingsConfig(url="https://ratings.test", api_key_env=key, timeout_s=5.0)
    return FilmRatings(db or Database(":memory:"), cfg, fake.transport(), public, clock or Clock())


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv(KEY_VAR, "the-key-of-the-owner")


class TestScores:
    def test_the_imdb_and_rotten_tomatoes_scores_are_read(self):
        found = scores(ANSWER)
        assert found["imdb"] == 8.9
        assert found["imdb_votes"] == 1_903_221
        assert found["rt_critics"] == 91
        assert found["rt_audience"] is None
        assert found["type"] == "series" and found["year"] == "2019–2025"

    def test_an_audience_score_is_kept_apart_from_the_critics_one(self):
        body = dict(
            ANSWER,
            Ratings=ANSWER["Ratings"] + [{"Source": "Rotten Tomatoes audience", "Value": "87%"}],
        )
        assert scores(body)["rt_critics"] == 91
        assert scores(body)["rt_audience"] == 87

    def test_a_title_without_a_score_is_no_answer(self):
        assert scores({"Response": "True", "Title": "x"}) is None
        assert scores({"Response": "False", "Error": "Movie not found!"}) is None
        assert scores({"Response": False, "imdbRating": "N/A"}) is None
        assert scores("nonsense") is None

    def test_a_score_that_is_not_a_number_is_left_out(self):
        assert scores(dict(ANSWER, imdbRating="N/A"))["imdb"] is None
        assert scores(dict(ANSWER, imdbVotes=""))["imdb_votes"] is None


class TestCache:
    async def test_the_scores_are_asked_once_and_then_kept(self, keyed):
        fake = Ratings()
        found = service(fake)
        assert await found.items([TITLE]) == [
            {
                "id": TITLE,
                "type": "series",
                "imdb": 8.9,
                "imdb_votes": 1_903_221,
                "rt_critics": 91,
                "rt_audience": None,
                "year": "2019–2025",
                "runtime": "46 min",
                "fetched_ms": int(T0 * 1000),
                "ok_ms": int(T0 * 1000),
                "error": "",
            }
        ]
        assert await found.items([TITLE]) == await found.items([TITLE])
        assert fake.asked() == [TITLE], "the second read is the cache"

    async def test_a_month_old_score_is_asked_again(self, keyed):
        fake = Ratings()
        clock = Clock()
        found = service(fake, clock=clock)
        await found.items([TITLE])
        clock.now = T0 + 31 * 24 * 3600.0
        assert found.due(TITLE) is True
        await found.items([TITLE])
        assert fake.asked() == [TITLE, TITLE]

    async def test_a_title_the_service_does_not_know_is_not_asked_twice(self, keyed):
        fake = Ratings(answers={})
        found = service(fake)
        first = (await found.items([TITLE]))[0]
        assert first["imdb"] is None and first["rt_critics"] is None
        assert first["error"] == "The ratings service names no score for this title."
        assert await found.items([TITLE]) == [first]
        assert fake.asked() == [TITLE]

    async def test_a_failed_fetch_is_kept_and_asked_again_after_the_wait(self, keyed):
        fake = Ratings(status=503)
        clock = Clock()
        found = service(fake, clock=clock)
        first = (await found.items([TITLE]))[0]
        assert first["imdb"] is None and first["rt_critics"] is None
        assert first["error"] == "The ratings service answered HTTP 503."
        assert found.due(TITLE) is False, "a failure is not asked again at once"
        clock.now = T0 + 25 * 3600.0
        assert found.due(TITLE) is True
        fake.status = 200
        assert (await found.items([TITLE]))[0]["imdb"] == 8.9
        assert fake.asked() == [TITLE, TITLE]

    async def test_a_slow_service_does_not_hold_the_call(self, keyed):
        async def slow(request):
            await asyncio.sleep(0.5)
            return httpx.Response(200, json=ANSWER)

        cfg = FilmRatingsConfig(url="https://ratings.test", api_key_env=KEY_VAR, timeout_s=0.05)
        found = FilmRatings(Database(":memory:"), cfg, httpx.MockTransport(slow), public, Clock())

        assert await found.items([TITLE]) == []
        assert found.stored(TITLE) is None, (
            "a fetch that did not finish is asked again at the next open"
        )

    async def test_the_key_goes_only_to_the_ratings_host(self, keyed):
        fake = Ratings(answers={TITLE: ANSWER, OTHER: ANSWER})
        found = service(fake)
        await found.items([TITLE, OTHER])
        assert fake.requests == [
            ("ratings.test", {"apikey": "the-key-of-the-owner", "i": TITLE, "plot": "no"}),
            ("ratings.test", {"apikey": "the-key-of-the-owner", "i": OTHER, "plot": "no"}),
        ]

    async def test_without_a_key_nothing_is_asked(self, monkeypatch):
        monkeypatch.delenv(KEY_VAR, raising=False)
        fake = Ratings()
        found = service(fake)
        assert found.enabled() is False
        assert await found.items([TITLE]) == []
        assert fake.requests == []

    async def test_a_stored_score_is_not_answered_once_the_key_is_gone(self, keyed, monkeypatch):
        fake = Ratings()
        found = service(fake)
        assert await found.items([TITLE])
        monkeypatch.delenv(KEY_VAR, raising=False)
        assert await found.items([TITLE]) == [], "enabled: false answers no items, stored or not"
        assert fake.asked() == [TITLE]


class TestRoute:
    async def test_the_ids_of_a_screen_come_back_in_the_order_asked(self, env, keyed):
        fake = Ratings(answers={TITLE: ANSWER, OTHER: dict(ANSWER, imdbRating="7.1")})
        env.svc.film_ratings = service(fake, env.svc.db)
        body = (
            await env.client.get("/v1/films/ratings", params={"ids": f"{OTHER},{TITLE},{OTHER}"})
        ).json()
        assert body["enabled"] is True
        assert [item["id"] for item in body["items"]] == [OTHER, TITLE]
        assert [item["imdb"] for item in body["items"]] == [7.1, 8.9]
        assert fake.asked() == [OTHER, TITLE]

    async def test_a_server_without_a_key_says_so_and_answers_nothing(self, env, monkeypatch):
        monkeypatch.delenv(KEY_VAR, raising=False)
        fake = Ratings()
        env.svc.film_ratings = service(fake, env.svc.db)
        body = (await env.client.get("/v1/films/ratings", params={"ids": TITLE})).json()
        assert body == {"enabled": False, "items": []}
        assert fake.requests == []

    async def test_the_key_removed_after_a_score_was_kept_answers_no_items(
        self, env, keyed, monkeypatch
    ):
        fake = Ratings()
        env.svc.film_ratings = service(fake, env.svc.db)
        assert (await env.client.get("/v1/films/ratings", params={"ids": TITLE})).json()[
            "enabled"
        ] is True
        monkeypatch.delenv(KEY_VAR, raising=False)
        body = (await env.client.get("/v1/films/ratings", params={"ids": TITLE})).json()
        assert body == {"enabled": False, "items": []}, (
            "what is stored is not answered when the feature is off"
        )

    async def test_an_id_that_is_not_a_title_is_a_bad_request(self, env, keyed):
        env.svc.film_ratings = service(Ratings(), env.svc.db)
        bad = await env.client.get("/v1/films/ratings", params={"ids": "kitsu:1"})
        assert bad.status_code == 400 and bad.json() == {"error": "unknown title"}
        many = await env.client.get(
            "/v1/films/ratings",
            params={"ids": ",".join(f"tt{9000000 + n}" for n in range(121))},
        )
        assert many.status_code == 400 and many.json() == {"error": "too many titles"}

    async def test_anonymous_is_turned_away(self, env, keyed):
        env.svc.film_ratings = service(Ratings(), env.svc.db)
        client = anon_client(env)
        assert (await client.get("/v1/films/ratings", params={"ids": TITLE})).status_code == 401
