"""The taste title facts: the meta fetch per touched title, its cache, retry and backoff, the per-run cap, and the facts' cleaning.

Synthetic meta only; the transport is a mock, so nothing leaves the test."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from tests.test_films import public
from utubot.config import Config, FilmsConfig, TasteConfig
from utubot.db import Database
from utubot.taste_meta import TasteMeta, facts_of, meta_url
from utubot.taste_profile import TasteService

T0 = 1_800_000_000.0
MOVIE = "tt1000001"
SHOW = "tt2000001"
USER = "alice"


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


class Clock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now


class Meta:
    """A catalogue: per path a meta dict, or a status to answer with."""

    def __init__(self, metas=None, status=None):
        self.metas = metas or {}
        self.status = status or {}
        self.requests: list[str] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request.url.path)
            if request.url.path in self.status:
                return httpx.Response(self.status[request.url.path])
            if request.url.path in self.metas:
                return httpx.Response(200, json={"meta": self.metas[request.url.path]})
            return httpx.Response(404)

        return httpx.MockTransport(handler)


def film_meta(**extra):
    return {
        "genres": ["Action", "Thriller"],
        "year": "1999",
        "runtime": "120 min",
        "language": "English",
        "cast": ["Lead One", "Lead Two"],
        **extra,
    }


def stored(db, user=USER, title_type="movie", ids=(MOVIE,)):
    for index, title in enumerate(ids):
        db.execute(
            "INSERT INTO film_titles(user,title_id,type,name,updated_ms) VALUES(?,?,?,?,?)",
            [user, title, title_type, f"Title {index}", 1000 - index],
        )
        db.execute(
            "INSERT INTO film_progress(user,id,title_id,type,name,position_ms,duration_ms,updated_ms,device)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            [
                user,
                title,
                title,
                title_type,
                f"Title {index}",
                1000,
                100000,
                int(T0 * 1000) - 1000,
                "tv-living",
            ],
        )


def service(db, meta, clock=None, taste=None):
    cfg = FilmsConfig(meta_url="http://meta.test", timeout_s=5.0)
    return TasteMeta(
        db,
        cfg,
        taste or TasteConfig(),
        meta.transport(),
        public,
        clock or Clock(),
    )


def run(coro):
    return asyncio.run(coro)


class TestFacts:
    def test_facts_are_cleaned_and_bounded(self):
        facts = facts_of(
            {
                "genres": ["Action", "", "Action", 7, None],
                "year": "1999–2003",
                "runtime": "1h 58min",
                "language": "English",
                "cast": ["  Lead   One  ", "x" * 500],
            }
        )
        assert facts["genres"] == ["Action"]
        assert facts["year"] == 1999
        assert facts["runtime_min"] == 1
        assert facts["languages"] == ["English"]
        assert facts["cast"][0] == "Lead One"
        assert len(facts["cast"][1]) == 200

    def test_a_non_dict_meta_is_empty(self):
        assert facts_of("nonsense") == {
            "genres": [],
            "year": None,
            "runtime_min": None,
            "languages": [],
            "cast": [],
        }

    def test_meta_url_is_per_type_and_escaped(self):
        assert (
            meta_url("https://m.example/", "movie", "tt1/x")
            == "https://m.example/meta/movie/tt1%2Fx.json"
        )


class TestFill:
    def test_a_touched_title_gets_its_facts(self, db):
        meta = Meta({f"/meta/movie/{MOVIE}.json": film_meta()})
        stored(db)
        svc = service(db, meta)
        assert run(svc.fill(USER)) == 1
        row = db.one("SELECT * FROM taste_title_meta WHERE title_id=?", [MOVIE])
        assert json.loads(row["genres"]) == ["Action", "Thriller"]
        assert json.loads(row["languages"]) == ["English"]
        assert json.loads(row["cast_names"]) == ["Lead One", "Lead Two"]
        assert row["year"] == 1999 and row["runtime_min"] == 120
        assert row["type"] == "movie"

    def test_a_series_is_asked_by_its_type(self, db):
        meta = Meta({f"/meta/series/{SHOW}.json": film_meta(genres=["Sci-Fi"])})
        stored(db, title_type="series", ids=(SHOW,))
        svc = service(db, meta)
        run(svc.fill(USER))
        assert meta.requests == [f"/meta/series/{SHOW}.json"]

    def test_a_known_title_is_not_asked_again(self, db):
        meta = Meta({f"/meta/movie/{MOVIE}.json": film_meta()})
        stored(db)
        svc = service(db, meta)
        run(svc.fill(USER))
        run(svc.fill(USER))
        assert meta.requests == [f"/meta/movie/{MOVIE}.json"]

    def test_the_run_is_capped(self, db):
        ids = [f"tt30000{index:02d}" for index in range(5)]
        metas = {f"/meta/movie/{title}.json": film_meta() for title in ids}
        meta = Meta(metas)
        stored(db, ids=ids)
        svc = service(db, meta, taste=TasteConfig(meta_per_run=2))
        assert run(svc.fill(USER)) == 2
        assert len(meta.requests) == 2

    def test_a_failure_is_retried_with_a_doubling_wait_and_then_stops(self, db):
        clock = Clock()
        meta = Meta(status={f"/meta/movie/{MOVIE}.json": 503})
        stored(db)
        taste = TasteConfig(meta_retry_s=100.0, meta_retry_max_s=150.0)
        svc = service(db, meta, clock=clock, taste=taste)
        run(svc.fill(USER))
        assert meta.requests == [f"/meta/movie/{MOVIE}.json"]
        state = db.one(
            "SELECT attempts, next_ms, error FROM taste_meta_state WHERE title_id=?", [MOVIE]
        )
        assert state["attempts"] == 1
        assert state["next_ms"] == int((T0 + 100.0) * 1000)
        run(svc.fill(USER))
        assert len(meta.requests) == 1
        clock.now = T0 + 101.0
        run(svc.fill(USER))
        assert len(meta.requests) == 2
        state = db.one("SELECT attempts, next_ms FROM taste_meta_state WHERE title_id=?", [MOVIE])
        assert state["attempts"] == 2
        assert state["next_ms"] == int((clock.now + 150.0) * 1000)

    def test_a_redirect_to_a_private_address_is_refused_and_recorded(self, db):
        def handler(request):
            return httpx.Response(302, headers={"location": "http://192.168.1.9/meta.json"})

        stored(db)
        cfg = FilmsConfig(meta_url="http://meta.test", timeout_s=5.0)
        svc = TasteMeta(db, cfg, TasteConfig(), httpx.MockTransport(handler), public, Clock())
        assert run(svc.fill(USER)) == 0
        assert db.one("SELECT error FROM taste_meta_state WHERE title_id=?", [MOVIE])["error"]

    def test_a_bad_json_is_a_failure(self, db):
        def handler(request):
            return httpx.Response(200, content=b"not json")

        stored(db)
        svc = TasteMeta(
            db,
            FilmsConfig(meta_url="http://meta.test"),
            TasteConfig(),
            httpx.MockTransport(handler),
            public,
            Clock(),
        )
        assert run(svc.fill(USER)) == 0
        state = db.one("SELECT error FROM taste_meta_state WHERE title_id=?", [MOVIE])
        assert state["error"]

    def test_a_title_the_catalogue_does_not_know_is_a_recorded_failure(self, db):
        meta = Meta(metas={})
        stored(db)
        svc = service(db, meta)
        assert run(svc.fill(USER)) == 0
        assert db.one("SELECT title_id FROM taste_title_meta WHERE title_id=?", [MOVIE]) is None
        state = db.one(
            "SELECT attempts, ok_ms, error FROM taste_meta_state WHERE title_id=?", [MOVIE]
        )
        assert state["attempts"] == 1
        assert state["ok_ms"] is None
        assert state["error"]


class TestDaily:
    def test_the_daily_pass_fills_facts_then_recomputes(self, db):
        meta = Meta({f"/meta/movie/{MOVIE}.json": film_meta()})
        stored(db)
        cfg = Config()
        cfg.films.meta_url = "http://meta.test"
        facts = TasteMeta(db, cfg.films, cfg.taste, meta.transport(), public, Clock())
        svc = TasteService(cfg, db, FakeLLM(), clock=Clock(), meta=facts)
        run(svc.daily(T0))
        assert db.one("SELECT title_id FROM taste_title_meta WHERE title_id=?", [MOVIE]) is not None
        assert [row["name"] for row in svc.stored(USER)["profile"]["genres"]] == [
            "Action",
            "Thriller",
        ]

    def test_the_genres_reach_the_profile_after_the_facts_are_filled(self, db):
        meta = Meta({f"/meta/movie/{MOVIE}.json": film_meta()})
        stored(db)
        cfg = Config()
        cfg.films.meta_url = "http://meta.test"
        facts = TasteMeta(db, cfg.films, cfg.taste, meta.transport(), public, Clock())
        svc = TasteService(cfg, db, FakeLLM(), clock=Clock(), meta=facts)
        assert run(svc.fill_meta(USER)) == 1
        stored_profile = svc.recompute(USER)
        assert [row["name"] for row in stored_profile["profile"]["genres"]] == [
            "Action",
            "Thriller",
        ]
        assert svc.stored(USER) is not None

    def test_a_failing_facts_pass_does_not_stop_the_recompute(self, db):
        class Broken:
            async def fill(self, user):
                raise RuntimeError("catalogue down")

        cfg = Config()
        stored(db)
        svc = TasteService(cfg, db, FakeLLM(), clock=Clock(), meta=Broken())
        assert run(svc.daily(T0)) == 1
        assert svc.stored(USER) is not None


class FakeLLM:
    async def list_model_classes(self, provider, timeout_s):
        return {}
