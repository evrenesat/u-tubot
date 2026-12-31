"""The scores of a title (IMDb, Rotten Tomatoes): read from the ratings service by IMDb id, kept on the server, served to the clients
(`film_ratings.py`). The service is a fake transport; no test spends a key or reaches the network."""

from __future__ import annotations

import asyncio
import gzip
import shutil
from types import SimpleNamespace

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


EPISODE_TSV = (
    "tconst\tparentTconst\tseasonNumber\tepisodeNumber\n"
    f"tt9000101\t{TITLE}\t1\t1\n"
    f"tt9000102\t{TITLE}\t1\t2\n"
    "tt9000201\ttt9000002\t1\t1\n"
    "tt9000202\ttt9000002\t2\t1\n"
)
RATINGS_TSV = (
    "tconst\taverageRating\tnumVotes\n"
    f"{TITLE}\t8.9\t12345\n"
    "tt9000101\t7.5\t500\n"
    "tt9000102\t7.1\t400\n"
    "tt9000002\t6.0\t100\n"
    "tt9000201\t5.0\t10\n"
    "tt9999999\t9.9\t9999\n"
)


class ImdbFiles:
    """IMDb's two daily files as one fake HTTP transport."""

    def __init__(self, episode_text=EPISODE_TSV, ratings_text=RATINGS_TSV, status=200):
        self.files = {
            "/title.episode.tsv.gz": gzip.compress(episode_text.encode()),
            "/title.ratings.tsv.gz": gzip.compress(ratings_text.encode()),
        }
        self.status = status
        self.requests: list[str] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request.url.path)
            if self.status != 200:
                return httpx.Response(self.status)
            data = self.files.get(request.url.path)
            if data is None:
                return httpx.Response(404)
            return httpx.Response(200, content=data)

        return httpx.MockTransport(handler)


def imdb_cfg(tmp_path, **values):
    cfg = FilmRatingsConfig(
        url="https://ratings.test",
        api_key_env=KEY_VAR,
        imdb_episode_url="https://imdb.test/title.episode.tsv.gz",
        imdb_ratings_url="https://imdb.test/title.ratings.tsv.gz",
        imdb_work_dir=str(tmp_path),
        imdb_min_free_bytes=0,
        timeout_s=5.0,
        imdb_timeout_s=5.0,
    )
    for key, value in values.items():
        setattr(cfg, key, value)
    return cfg


def owner_series(db, title=TITLE):
    db.execute(
        "INSERT INTO film_episode_lists(title_id,fetched_ms,ok_ms,episode_count,error)"
        " VALUES(?,?,?,?,'')",
        [title, 1, 1, 2],
    )


class TestImdbFiles:
    async def test_the_daily_pass_keeps_only_owner_series_and_deletes_downloads(self, tmp_path):
        db = Database(":memory:")
        owner_series(db)
        db.execute(
            "INSERT INTO film_episodes(title_id,season,episode,name) VALUES(?,?,?,?)",
            [TITLE, 1, 1, "Synthetic Pilot"],
        )
        fake = ImdbFiles()
        found = service(fake, db, cfg=imdb_cfg(tmp_path))

        assert await found.refresh_daily() is True
        assert fake.requests == ["/title.episode.tsv.gz", "/title.ratings.tsv.gz"]
        assert list(tmp_path.iterdir()) == [], "the downloads are deleted"

        series = db.all("SELECT title_id, imdb, votes FROM film_imdb_ratings")
        assert [(r["title_id"], r["imdb"], r["votes"]) for r in series] == [(TITLE, 8.9, 12345)]
        episodes = db.all(
            "SELECT title_id, season, episode, episode_id, imdb, votes FROM film_imdb_episodes"
            " ORDER BY season, episode"
        )
        assert [
            (r["title_id"], r["season"], r["episode"], r["episode_id"], r["imdb"], r["votes"])
            for r in episodes
        ] == [
            (TITLE, 1, 1, "tt9000101", 7.5, 500),
            (TITLE, 1, 2, "tt9000102", 7.1, 400),
        ]
        row = db.one(
            "SELECT score, score_source, votes FROM film_episodes"
            " WHERE title_id=? AND season=1 AND episode=1",
            [TITLE],
        )
        assert row["score"] == 7.5 and row["score_source"] == "IMDb" and row["votes"] == 500

        assert await found.refresh_daily() is False, (
            "a good daily pass is not repeated the same day"
        )
        assert fake.requests == ["/title.episode.tsv.gz", "/title.ratings.tsv.gz"]

    async def test_the_daily_pass_does_not_overwrite_a_disagreeing_episode_id(self, tmp_path):
        db = Database(":memory:")
        owner_series(db)
        db.execute(
            "INSERT INTO film_episodes(title_id,season,episode,name,imdb_id,score,score_source,votes)"
            " VALUES(?,?,?,?,?,?,?,?)",
            [TITLE, 1, 1, "Synthetic Pilot", "tt9000199", 9.9, "IMDb", 1],
        )
        found = service(ImdbFiles(), db, cfg=imdb_cfg(tmp_path))

        assert await found.refresh_daily() is True

        row = db.one(
            "SELECT score, score_source, votes FROM film_episodes"
            " WHERE title_id=? AND season=1 AND episode=1",
            [TITLE],
        )
        assert row["score"] is None and row["score_source"] == "" and row["votes"] is None, (
            "the file maps (1,1) to tt9000101, not the catalogue's tt9000199: no score is written"
        )

    async def test_a_successful_pass_clears_an_imdb_score_no_longer_in_the_file(self, tmp_path):
        db = Database(":memory:")
        owner_series(db)
        for episode in (1, 2):
            db.execute(
                "INSERT INTO film_episodes(title_id,season,episode,name) VALUES(?,?,?,?)",
                [TITLE, 1, episode, f"Synthetic {episode}"],
            )
        clock = Clock()
        cfg = imdb_cfg(tmp_path, imdb_max_age_s=3600.0)
        fake = ImdbFiles()
        found = service(fake, db, clock=clock, cfg=cfg)

        assert await found.refresh_daily() is True
        first = db.one(
            "SELECT score, score_source, votes FROM film_episodes"
            " WHERE title_id=? AND season=1 AND episode=1",
            [TITLE],
        )
        assert first["score"] == 7.5 and first["score_source"] == "IMDb"

        fake.files["/title.ratings.tsv.gz"] = gzip.compress(
            f"tconst\taverageRating\tnumVotes\n{TITLE}\t8.9\t12345\ntt9000102\t7.1\t400\n".encode()
        )
        clock.now = T0 + 3600.0
        assert await found.refresh_daily() is True

        first = db.one(
            "SELECT score, score_source, votes FROM film_episodes"
            " WHERE title_id=? AND season=1 AND episode=1",
            [TITLE],
        )
        assert first["score"] is None and first["score_source"] == "" and first["votes"] is None
        second = db.one(
            "SELECT score, score_source, votes FROM film_episodes"
            " WHERE title_id=? AND season=1 AND episode=2",
            [TITLE],
        )
        assert second["score"] == 7.1 and second["score_source"] == "IMDb"

    async def test_without_a_key_the_imdb_score_is_answered(self, tmp_path):
        db = Database(":memory:")
        owner_series(db)
        fake = ImdbFiles()
        found = service(fake, db, cfg=imdb_cfg(tmp_path))
        assert await found.refresh_daily() is True

        assert found.enabled() is True
        items = await found.items([TITLE, "tt9000002"])
        assert len(items) == 1
        item = items[0]
        assert item["id"] == TITLE
        assert item["type"] == "series"
        assert item["imdb"] == 8.9 and item["imdb_votes"] == 12345
        assert item["rt_critics"] is None and item["rt_audience"] is None
        assert item["error"] == ""
        assert fake.requests == ["/title.episode.tsv.gz", "/title.ratings.tsv.gz"]

    async def test_the_imdb_file_score_wins_over_the_ratings_service(self, tmp_path, keyed):
        db = Database(":memory:")
        db.execute(
            "INSERT INTO film_ratings(title_id,type,imdb,imdb_votes,rt_critics,rt_audience,year,runtime,"
            " fetched_ms,ok_ms,error) VALUES(?,?,?,?,?,?,?,?,?,?,'')",
            [TITLE, "series", 7.0, 900, 91, None, "2019", "46 min", 1, 1],
        )
        db.execute(
            "INSERT INTO film_imdb_ratings(title_id,imdb,votes,fetched_ms) VALUES(?,?,?,?)",
            [TITLE, 8.9, 12345, 1],
        )
        found = service(Ratings(answers={TITLE: dict(ANSWER, imdbRating="7.0")}), db)
        item = found.stored(TITLE)
        assert item["imdb"] == 8.9 and item["imdb_votes"] == 12345
        assert item["rt_critics"] == 91 and item["year"] == "2019"

    async def test_the_route_answers_the_imdb_score_without_a_key(self, env, monkeypatch, tmp_path):
        monkeypatch.delenv(KEY_VAR, raising=False)
        env.svc.db.execute(
            "INSERT INTO film_imdb_ratings(title_id,imdb,votes,fetched_ms) VALUES(?,?,?,?)",
            [TITLE, 8.9, 12345, 1],
        )
        fake = Ratings()
        env.svc.film_ratings = service(fake, env.svc.db, cfg=imdb_cfg(tmp_path))
        body = (await env.client.get("/v1/films/ratings", params={"ids": TITLE})).json()
        assert body["enabled"] is True
        assert body["items"][0]["imdb"] == 8.9 and body["items"][0]["imdb_votes"] == 12345
        assert fake.requests == []

    async def test_the_daily_pass_checks_free_disk_first(self, tmp_path, monkeypatch):
        db = Database(":memory:")
        owner_series(db)
        fake = ImdbFiles()
        cfg = imdb_cfg(tmp_path, imdb_min_free_bytes=10**12)
        found = service(fake, db, cfg=cfg)
        monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=1))

        assert await found.refresh_daily() is False
        assert fake.requests == []
        state = db.one("SELECT error FROM film_imdb_state WHERE key='datasets'")
        assert "free disk" in state["error"]

    async def test_a_failed_download_keeps_the_stored_rows_and_deletes_the_part(self, tmp_path):
        db = Database(":memory:")
        owner_series(db)
        db.execute(
            "INSERT INTO film_imdb_ratings(title_id,imdb,votes,fetched_ms) VALUES(?,?,?,?)",
            [TITLE, 8.0, 100, 1],
        )
        fake = ImdbFiles(status=503)
        found = service(fake, db, cfg=imdb_cfg(tmp_path))

        assert await found.refresh_daily() is False
        assert fake.requests == ["/title.episode.tsv.gz"]
        assert (
            db.one("SELECT imdb, votes FROM film_imdb_ratings WHERE title_id=?", [TITLE])["imdb"]
            == 8.0
        )
        state = db.one("SELECT error FROM film_imdb_state WHERE key='datasets'")
        assert "HTTP 503" in state["error"]
        assert list(tmp_path.iterdir()) == []
