"""The server's episode list cache: one list per series from the catalogue, refreshed on writes and daily (`film_episodes.py`)."""

from __future__ import annotations

import asyncio
import time

import httpx

from tests.conftest import anon_client
from tests.test_films import public
from utubot.config import FilmsConfig
from utubot.db import Database
from utubot.film_episodes import (
    MAX_CAST,
    SOURCE_IMDB,
    SOURCE_TVMAZE,
    FilmEpisodes,
    _cast_names,
    _episode_rows,
    _names_differ,
    _RateGate,
    _runtime_min,
)

TITLE = "tt9000001"
OTHER = "tt9000002"
META_PATH = f"/meta/series/{TITLE}.json"
DAY_S = 24 * 3600.0
HOUR_S = 3600.0
T0 = 1_800_000_000.0
VIDEOS = [
    {
        "id": f"{TITLE}:1:1",
        "season": 1,
        "episode": 1,
        "name": "Synthetic Pilot",
        "released": "2001-01-01T00:00:00.000Z",
    },
    {"id": f"{TITLE}:1:2", "season": 1, "episode": 2, "name": "Second Invented Step"},
    {"id": f"{TITLE}:0:1", "season": 0, "episode": 1, "name": "Invented Special"},
    {"id": f"{TITLE}:2:1", "season": 2, "episode": 1, "title": "Season Two Opener"},
]
DETAIL_VIDEOS = [
    {
        "id": f"{TITLE}:1:1",
        "season": 1,
        "episode": 1,
        "name": "Synthetic Pilot",
        "released": "2001-01-01T00:00:00.000Z",
        "description": "A made-up synopsis of the pilot episode.",
        "imdb_id": "tt9000101",
        "runtime": "45 min",
        "thumb": "https://images.example.com/still-1.jpg",
    },
    {
        "id": f"{TITLE}:1:2",
        "season": 1,
        "episode": 2,
        "name": "Second Invented Step",
        "overview": "Another made-up synopsis.",
        "runtime": 52,
        "thumb": "http://insecure.example.com/still-2.jpg",
    },
    {
        "id": f"{TITLE}:1:3",
        "season": 1,
        "episode": 3,
        "name": "Third Invented Step",
        "runtime": "1h 5min",
    },
]


class Meta:
    def __init__(self, status=200, videos=VIDEOS, body=None, cast=None):
        self.status = status
        self.videos = videos
        self.body = body
        self.cast = cast
        self.requests: list[str] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if not request.url.path.startswith("/meta/series/"):
                return httpx.Response(404)
            self.requests.append(request.url.path)
            if self.status != 200:
                return httpx.Response(self.status)
            if self.body is not None:
                return httpx.Response(200, content=self.body)
            meta: dict = {"id": TITLE, "videos": self.videos}
            if self.cast is not None:
                meta["cast"] = self.cast
            return httpx.Response(200, json={"meta": meta})

        return httpx.MockTransport(handler)


class Clock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now


def cache(meta: Meta | None, db: Database | None = None, clock: Clock | None = None):
    database = db or Database(":memory:")
    clock = clock or Clock()
    cfg = FilmsConfig(meta_url="http://meta.test", timeout_s=5.0)
    transport = meta.transport() if meta else None
    return FilmEpisodes(database, cfg, transport, public, clock), database, clock


def watch(db, title_id: str) -> None:
    db.execute(
        "INSERT INTO film_progress(user,id,title_id,type,name,season,episode,position_ms,duration_ms,updated_ms,device,removed,seq)"
        " VALUES('u',?,?,'series','Synthetic',1,1,10,100,1,'tv',0,1)",
        [f"{title_id}:1:1", title_id],
    )


def names(found):
    return [(e["season"], e["episode"], e["name"]) for e in found["episodes"]]


async def test_the_list_is_stored_from_the_meta_answer():
    meta = Meta()
    found, _, _ = cache(meta)

    assert await found.refresh(TITLE) is True

    got = found.list_of(TITLE)
    assert got["fetched_ms"] == int(T0 * 1000) and got["ok_ms"] == int(T0 * 1000)
    assert got["episode_count"] == 3 and got["error"] == ""
    assert names(got) == [
        (1, 1, "Synthetic Pilot"),
        (1, 2, "Second Invented Step"),
        (2, 1, "Season Two Opener"),
    ]
    assert got["episodes"][0]["released_ms"] == 978307200000
    assert got["episodes"][1]["released_ms"] is None
    assert got["episodes"][2]["released_ms"] is None
    assert got["cast"] == []
    assert meta.requests == [META_PATH]


async def test_the_cast_of_the_series_is_kept_with_the_list():
    cast = [
        {"name": "Invented Actor", "character": "The Detective"},
        {"name": "Second Actor"},
    ]
    found, _, _ = cache(Meta(cast=cast))

    assert await found.refresh(TITLE) is True

    assert found.list_of(TITLE)["cast"] == ["Invented Actor (The Detective)", "Second Actor"]


async def test_the_cast_drops_duplicates_and_empty_names_and_is_capped():
    cast = ["Invented Actor", {"name": "Invented Actor", "character": "The Detective"}]
    cast += [{"name": "", "character": "Nobody"}]
    cast += [{"name": f"Actor {index}"} for index in range(MAX_CAST)]
    cast += [{"name": "One Too Many"}]
    found, _, _ = cache(Meta(cast=cast))

    assert await found.refresh(TITLE) is True

    got = found.list_of(TITLE)["cast"]
    assert len(got) == MAX_CAST
    assert got[0] == "Invented Actor"
    assert "One Too Many" not in got


async def test_a_malformed_cast_is_ignored():
    for bad in ("Invented Actor", {"name": "Invented Actor"}, [123, None, {"no": "name"}]):
        found, _, _ = cache(Meta(cast=bad))

        assert await found.refresh(TITLE) is True

        assert found.list_of(TITLE)["cast"] == []


async def test_a_series_without_a_row_has_no_list_until_fetched():
    found, _, _ = cache(None)

    assert found.list_of(TITLE) is None


async def test_a_failed_fetch_keeps_the_old_list_and_records_the_attempt_and_error():
    found, _, clock = cache(Meta(cast=[{"name": "Invented Actor"}]))
    await found.refresh(TITLE)
    before = found.list_of(TITLE)

    found.transport = Meta(status=503).transport()
    clock.now = T0 + 2 * HOUR_S
    assert await found.refresh(TITLE) is False

    got = found.list_of(TITLE)
    assert names(got) == names(before)
    assert got["cast"] == ["Invented Actor"]
    assert got["ok_ms"] == before["ok_ms"]
    assert got["fetched_ms"] == int((T0 + 2 * HOUR_S) * 1000)
    assert got["error"] == "The meta service answered HTTP 503."


async def test_an_answer_without_episodes_or_not_json_never_replaces_a_good_list():
    found, _, clock = cache(Meta())
    await found.refresh(TITLE)
    before = names(found.list_of(TITLE))

    found.transport = Meta(videos=[{"season": 0, "episode": 1, "name": "Only special"}]).transport()
    clock.now = T0 + 2 * HOUR_S
    assert await found.refresh(TITLE) is False
    assert names(found.list_of(TITLE)) == before

    found.transport = Meta(body=b"not json").transport()
    clock.now = T0 + 4 * HOUR_S
    assert await found.refresh(TITLE) is False
    assert names(found.list_of(TITLE)) == before
    assert found.list_of(TITLE)["error"]


async def test_a_failed_first_fetch_stores_the_error_and_no_episodes():
    found, _, _ = cache(Meta(status=404))

    assert await found.refresh(TITLE) is False
    got = found.list_of(TITLE)
    assert got["episode_count"] == 0 and got["ok_ms"] is None and got["error"]
    assert got["episodes"] == []


async def test_a_good_list_is_refreshed_after_a_day_and_not_before():
    meta = Meta()
    found, db, clock = cache(meta)
    watch(db, TITLE)
    await found.refresh(TITLE)

    clock.now = T0 + DAY_S - 60
    assert found.due(TITLE) is False
    assert await found.refresh_due() == 0
    assert meta.requests == [META_PATH]

    clock.now = T0 + DAY_S + 60
    assert found.due(TITLE) is True
    assert await found.refresh_due() == 1
    assert meta.requests == [META_PATH, META_PATH]


async def test_a_failed_list_is_asked_again_after_the_retry_wait():
    meta = Meta(status=500)
    found, _, clock = cache(meta)
    await found.refresh(TITLE)

    clock.now = T0 + HOUR_S - 60
    assert found.due(TITLE) is False
    clock.now = T0 + HOUR_S + 60
    assert found.due(TITLE) is True
    assert await found.refresh(TITLE) is False
    assert len(meta.requests) == 2


async def test_the_daily_pass_covers_series_with_live_progress_or_a_watched_episode_only():
    meta = Meta()
    found, db, _ = cache(meta)
    watch(db, TITLE)
    db.execute(
        "INSERT INTO film_states(user,title_id,video_id,state,value,changed_ms,origin,seq)"
        " VALUES('u',?,?,'watched',1,1,'tv',1)",
        [OTHER, f"{OTHER}:1:1"],
    )
    db.execute(
        "INSERT INTO film_progress(user,id,title_id,type,name,position_ms,duration_ms,updated_ms,device,removed,seq)"
        " VALUES('u','tt9000003','tt9000003','movie','Film',10,100,1,'tv',0,2)"
    )
    db.execute(
        "INSERT INTO film_progress(user,id,title_id,type,name,season,episode,position_ms,duration_ms,updated_ms,device,removed,seq)"
        " VALUES('u','tt9000004:1:1','tt9000004','series','Gone',1,1,10,100,1,'tv',1,3)"
    )

    assert await found.refresh_due() == 2
    assert sorted(meta.requests) == sorted([META_PATH, f"/meta/series/{OTHER}.json"])


async def test_a_series_row_write_starts_a_fetch_in_the_background(env):
    meta = Meta()
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db, FilmsConfig(meta_url="http://meta.test"), meta.transport(), public, Clock()
    )
    episode = {
        "id": f"{TITLE}:1:1",
        "title_id": TITLE,
        "type": "series",
        "name": "Synthetic",
        "season": 1,
        "episode": 1,
        "position_ms": 60_000,
        "duration_ms": 1_800_000,
        "updated_ms": 1_800_000_000_000,
        "device": "tv-a",
    }

    put = await env.client.put("/v1/films/progress", json={"items": [episode]})
    assert put.status_code == 200, put.text
    await env.svc.film_episodes.drain()

    assert meta.requests == [META_PATH]
    assert env.svc.film_episodes.list_of(TITLE)["episode_count"] == 3


async def test_a_movie_write_starts_no_fetch(env):
    meta = Meta()
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db, FilmsConfig(meta_url="http://meta.test"), meta.transport(), public, Clock()
    )
    film = {
        "id": "tt9000005",
        "title_id": "tt9000005",
        "type": "movie",
        "name": "Synthetic Film",
        "position_ms": 60_000,
        "duration_ms": 6_000_000,
        "updated_ms": 1_800_000_000_000,
        "device": "tv-a",
    }

    await env.client.put("/v1/films/progress", json={"items": [film]})
    await env.svc.film_episodes.drain()

    assert meta.requests == []


async def test_the_route_fetches_a_missing_list_once_and_then_answers_from_the_cache(env):
    meta = Meta()
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db, FilmsConfig(meta_url="http://meta.test"), meta.transport(), public, Clock()
    )

    got = await env.client.get(f"/v1/films/episodes/{TITLE}")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["title_id"] == TITLE and body["episode_count"] == 3
    assert body["fetched_ms"] and body["ok_ms"] and body["error"] == ""
    assert (1, 1, "Synthetic Pilot") in names(body)

    again = await env.client.get(f"/v1/films/episodes/{TITLE}")
    assert again.status_code == 200
    assert meta.requests == [META_PATH]


async def test_the_route_answers_a_failed_first_fetch_with_the_error(env):
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db,
        FilmsConfig(meta_url="http://meta.test"),
        Meta(status=503).transport(),
        public,
        Clock(),
    )

    got = await env.client.get(f"/v1/films/episodes/{TITLE}")
    assert got.status_code == 200
    assert got.json()["episodes"] == [] and got.json()["error"]


async def test_the_route_refuses_a_bad_id(env):
    bad = await env.client.get("/v1/films/episodes/not-an-id")
    assert bad.status_code == 400


async def test_the_route_needs_a_signed_in_user(env):
    denied = await anon_client(env).get(f"/v1/films/episodes/{TITLE}")
    assert denied.status_code == 401


def test_the_migration_adds_the_tables_to_an_old_database_and_keeps_its_rows(tmp_path):
    path = tmp_path / "old.db"
    first = Database(path)
    first.execute(
        "INSERT INTO film_progress(user,id,title_id,type,name,position_ms,duration_ms,updated_ms,device,removed,seq)"
        " VALUES('u','tt9000006','tt9000006','movie','Synthetic',1,2,3,'tv',0,1)"
    )
    first.execute("DROP TABLE film_episodes")
    first.execute("DROP TABLE film_episode_lists")
    first.close()

    database = Database(path)
    tables = {
        row["name"] for row in database.all("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"film_episodes", "film_episode_lists"} <= tables
    assert database.one("SELECT COUNT(*) AS n FROM film_episodes")["n"] == 0
    assert database.one("SELECT id FROM film_progress")["id"] == "tt9000006"
    database.close()

    reopened = Database(path)
    assert reopened.one("SELECT COUNT(*) AS n FROM film_episode_lists")["n"] == 0
    reopened.close()


async def test_specials_are_left_out_of_the_list():
    found, _, _ = cache(Meta(videos=[{"season": 0, "episode": 1, "name": "Invented Special"}]))

    assert await found.refresh(TITLE) is False
    assert found.list_of(TITLE)["episode_count"] == 0


def test_the_tables_hold_the_list_per_title_and_per_season_and_episode():
    database = Database(":memory:")
    columns = {row["name"] for row in database.all("PRAGMA table_info(film_episodes)")}
    assert {"title_id", "season", "episode", "name", "released_ms"} <= columns
    lists = {row["name"] for row in database.all("PRAGMA table_info(film_episode_lists)")}
    assert {"title_id", "fetched_ms", "ok_ms", "episode_count", "error", "cast_json"} <= lists
    database.close()


def test_the_details_columns_are_added_to_an_old_film_episodes_table(tmp_path):
    path = tmp_path / "old.db"
    first = Database(path)
    first.execute("DROP TABLE film_episodes")
    first.execute(
        "CREATE TABLE film_episodes(title_id TEXT NOT NULL, season INTEGER NOT NULL, episode INTEGER NOT NULL,"
        " name TEXT NOT NULL DEFAULT '', released_ms INTEGER, PRIMARY KEY(title_id, season, episode))"
    )
    first.execute(
        "INSERT INTO film_episodes(title_id,season,episode,name,released_ms) VALUES('tt9000001',1,1,'Old row',NULL)"
    )
    first.close()

    database = Database(path)
    row = database.one(
        "SELECT name, synopsis, imdb_id, runtime_min, still, score, score_source, votes, guest_json"
        " FROM film_episodes"
    )
    assert row["name"] == "Old row"
    assert row["synopsis"] is None and row["imdb_id"] is None
    assert row["runtime_min"] is None and row["still"] is None
    assert row["score"] is None and row["score_source"] is None
    assert row["votes"] is None and row["guest_json"] is None
    database.close()


def test_an_old_row_without_the_column_reads_as_no_cast(tmp_path):
    path = tmp_path / "old.db"
    first = Database(path)
    first.execute("DROP TABLE film_episode_lists")
    first.execute(
        "CREATE TABLE film_episode_lists(title_id TEXT PRIMARY KEY, fetched_ms INTEGER NOT NULL DEFAULT 0,"
        " ok_ms INTEGER, episode_count INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '')"
    )
    first.execute(
        "INSERT INTO film_episode_lists(title_id,fetched_ms,ok_ms,episode_count,error)"
        " VALUES('tt9000001',1,1,2,'')"
    )
    first.close()

    database = Database(path)
    found = FilmEpisodes(database, FilmsConfig(meta_url="http://meta.test"), None, public, Clock())
    got = found.list_of(TITLE)
    assert got["cast"] == []
    database.close()


def test_a_corrupt_cast_json_reads_as_no_cast():
    assert _cast_names("not json") == []
    assert _cast_names('{"name": "Invented Actor"}') == []
    assert _cast_names('[123, "Invented Actor", null]') == ["Invented Actor"]


def test_the_details_rows_carry_the_synopsis_air_date_runtime_and_still():
    found, _, _ = cache(Meta(videos=DETAIL_VIDEOS))

    assert asyncio.run(found.refresh(TITLE)) is True

    episodes = {e["episode"]: e for e in found.list_of(TITLE)["episodes"]}
    first = episodes[1]
    assert first["synopsis"] == "A made-up synopsis of the pilot episode."
    assert first["imdb_id"] == "tt9000101"
    assert first["runtime_min"] == 45
    assert first["still"] == "https://images.example.com/still-1.jpg"
    assert first["released_ms"] == 978307200000
    second = episodes[2]
    assert second["synopsis"] == "Another made-up synopsis."
    assert second["runtime_min"] == 52
    assert second["imdb_id"] == ""
    assert second["still"] == ""
    third = episodes[3]
    assert third["synopsis"] == "" and third["imdb_id"] == ""
    assert third["runtime_min"] == 65
    assert third["still"] == ""


def test_the_details_are_kept_empty_when_the_list_is_refreshed_without_them():
    found, _, clock = cache(Meta(videos=DETAIL_VIDEOS))
    asyncio.run(found.refresh(TITLE))

    found.transport = Meta(videos=VIDEOS).transport()
    clock.now = T0 + 2 * HOUR_S
    assert asyncio.run(found.refresh(TITLE)) is True

    episodes = {(e["season"], e["episode"]): e for e in found.list_of(TITLE)["episodes"]}
    assert episodes[(1, 1)]["synopsis"] == "" and episodes[(1, 1)]["still"] == ""
    assert episodes[(1, 1)]["runtime_min"] is None and episodes[(1, 1)]["imdb_id"] == ""
    assert episodes[(1, 1)]["name"] == "Synthetic Pilot"
    assert len(episodes) == 3


def test_the_synopsis_is_cut_to_the_configured_characters():
    cfg = FilmsConfig(meta_url="http://meta.test", episode_synopsis_chars=10)
    found = FilmEpisodes(
        Database(":memory:"), cfg, Meta(videos=DETAIL_VIDEOS).transport(), public, Clock()
    )

    assert asyncio.run(found.refresh(TITLE)) is True

    episodes = {e["episode"]: e for e in found.list_of(TITLE)["episodes"]}
    assert episodes[1]["synopsis"] == "A made-up "


def test_a_runtime_that_runs_into_seconds_is_whole_minutes():
    # the seconds of "1h 5min 30s" do not round the minute up (UTB-1255 review)
    assert _runtime_min("1h 5min 30s") == 65
    assert _runtime_min("1h 5min") == 65
    assert _runtime_min("45 min") == 45
    assert _runtime_min("52") == 52
    assert _runtime_min("soon") is None


def test_the_runtime_reader_and_the_tv_read_the_same_shapes():
    # the server and the TV's reader (UtubotFilmsCatalog.runtimeMinutes) agree on these (UTB-1299)
    assert _runtime_min("90 minutes") == 90
    assert _runtime_min("2 hours 5 minutes") == 125
    assert _runtime_min("1 hr 5 min") == 65
    assert _runtime_min("45 min") == 45
    assert _runtime_min("1h 5min") == 65
    assert _runtime_min("1h 5min 30s") == 65
    assert _runtime_min(52) == 52
    assert _runtime_min("52") == 52
    assert _runtime_min("soon") is None


def test_a_runtime_that_is_not_a_number_of_minutes_is_nothing_and_raises_nothing():
    # json.loads("1e999") is float infinity: int(inf) raises OverflowError, and one bad runtime
    # cost the whole episode list (UTB-1299)
    videos = [
        {"season": 1, "episode": 1, "name": "Pilot", "runtime": float("inf")},
        {"season": 1, "episode": 2, "name": "Second", "runtime": float("nan")},
        {"season": 1, "episode": 3, "name": "Third", "runtime": 1e308},
        {"season": 1, "episode": 4, "name": "Fourth", "runtime": "99999999999999999999h"},
        {"season": 1, "episode": 5, "name": "Fifth", "runtime": "45 min"},
    ]

    rows = _episode_rows(videos)

    assert [row[6] for row in rows] == [None, None, None, None, 45]


def test_the_synopsis_is_cut_to_its_own_length_and_not_to_the_name_cut():
    # clean_name cuts a name to 200 characters; a synopsis of up to episode_synopsis_chars must survive that,
    # and 0 keeps it whole (UTB-1255 review)
    long = " ".join(f"word{index}" for index in range(120))
    video = {"season": 1, "episode": 1, "name": "Pilot", "description": long}

    assert len(long) > 500
    assert _episode_rows([video], 500)[0][4] == long[:500]
    assert _episode_rows([video], 0)[0][4] == long
    assert (
        _episode_rows(
            [{"season": 1, "episode": 1, "name": "Pilot", "description": "  a\n b  "}], 500
        )[0][4]
        == "a b"
    )


async def test_the_route_answers_the_details_with_the_list(env):
    meta = Meta(videos=DETAIL_VIDEOS)
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db, FilmsConfig(meta_url="http://meta.test"), meta.transport(), public, Clock()
    )

    got = await env.client.get(f"/v1/films/episodes/{TITLE}")
    assert got.status_code == 200, got.text
    first = got.json()["episodes"][0]
    assert first["synopsis"] == "A made-up synopsis of the pilot episode."
    assert first["imdb_id"] == "tt9000101"
    assert first["runtime_min"] == 45
    assert first["still"] == "https://images.example.com/still-1.jpg"
    assert first["score"] is None and first["votes"] is None
    assert first["score_source"] == "" and first["guest_stars"] == []


async def test_one_progress_write_starts_at_most_the_configured_number_of_series_fetches(env):
    meta = Meta()
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db, FilmsConfig(meta_url="http://meta.test"), meta.transport(), public, Clock()
    )
    items = [
        {
            "id": f"tt91{n:05d}:1:1",
            "title_id": f"tt91{n:05d}",
            "type": "series",
            "name": "Synthetic",
            "season": 1,
            "episode": 1,
            "position_ms": 60_000,
            "duration_ms": 1_800_000,
            "updated_ms": 1_800_000_000_000,
            "device": "tv-a",
        }
        for n in range(50)
    ]

    put = await env.client.put("/v1/films/progress", json={"items": items})
    assert put.status_code == 200, put.text
    await env.svc.film_episodes.drain()

    assert len(meta.requests) == env.svc.cfg.films.episodes_kick_max == 5


TVMAZE_BASE = "http://tvmaze.test"
TVMAZE_SHOW = 4242
GUESTS = [
    {"person": {"name": f"Guest {index}"}, "character": {"name": f"Role {index}"}}
    for index in range(12)
]


class Sources:
    """One fake transport for Cinemeta and TVmaze: recorded answers and every path it saw."""

    def __init__(
        self,
        videos=None,
        episodes=None,
        guests=None,
        lookup_status=200,
        episodes_status=200,
        guest_status=200,
        slow=0.0,
    ):
        self.videos = VIDEOS if videos is None else videos
        self.episodes = episodes
        self.guests = GUESTS if guests is None else guests
        self.lookup_status = lookup_status
        self.episodes_status = episodes_status
        self.guest_status = guest_status
        self.slow = slow
        self.requests: list[str] = []

    def transport(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            self.requests.append(path)
            if path.startswith("/meta/series/"):
                return httpx.Response(200, json={"meta": {"id": TITLE, "videos": self.videos}})
            if self.slow:
                await asyncio.sleep(self.slow)
            if path == "/lookup/shows":
                if self.lookup_status != 200:
                    return httpx.Response(self.lookup_status)
                return httpx.Response(200, json={"id": TVMAZE_SHOW, "name": "Synthetic Series"})
            if path == f"/shows/{TVMAZE_SHOW}/episodes":
                if self.episodes_status != 200:
                    return httpx.Response(self.episodes_status)
                return httpx.Response(200, json=self.episodes if self.episodes is not None else [])
            if path.startswith("/episodes/") and path.endswith("/guestcast"):
                if self.guest_status != 200:
                    return httpx.Response(self.guest_status)
                return httpx.Response(200, json=self.guests)
            return httpx.Response(404)

        return httpx.MockTransport(handler)


def sources_cache(sources: Sources, cfg: FilmsConfig | None = None, db=None, clock=None):
    cfg = cfg or FilmsConfig(meta_url="http://meta.test", tvmaze_url=TVMAZE_BASE, timeout_s=5.0)
    return FilmEpisodes(
        db or Database(":memory:"), cfg, sources.transport(), public, clock or Clock()
    )


async def test_tvmaze_fills_a_missing_synopsis_and_carries_the_score():
    episodes = [
        {
            "id": 101,
            "season": 1,
            "number": 1,
            "name": "Synthetic Pilot",
            "summary": "<p>A <b>made-up</b> plot &amp; more.</p>",
            "rating": {"average": 7.8},
        },
        {
            "id": 102,
            "season": 1,
            "number": 2,
            "name": "Second Invented Step",
            "summary": "Second plot",
            "rating": {"average": None},
        },
    ]
    sources = Sources(episodes=episodes)
    found = sources_cache(sources)

    assert await found.refresh(TITLE) is True

    episodes = {(e["season"], e["episode"]): e for e in found.list_of(TITLE)["episodes"]}
    first = episodes[(1, 1)]
    assert first["synopsis"] == "A made-up plot & more."
    assert first["score"] == 7.8 and first["score_source"] == SOURCE_TVMAZE
    assert first["votes"] is None
    second = episodes[(1, 2)]
    assert second["synopsis"] == "Second plot"
    assert second["score"] is None and second["score_source"] == ""
    assert second["votes"] is None
    assert "/lookup/shows" in sources.requests
    assert f"/shows/{TVMAZE_SHOW}/episodes" in sources.requests


async def test_a_catalogue_description_is_not_replaced_by_tvmaze():
    videos = [dict(DETAIL_VIDEOS[0])]
    episodes = [
        {
            "id": 101,
            "season": 1,
            "number": 1,
            "name": "Synthetic Pilot",
            "summary": "Another plot from TVmaze",
            "rating": {"average": 8.1},
        }
    ]
    found = sources_cache(Sources(videos=videos, episodes=episodes))

    assert await found.refresh(TITLE) is True

    first = found.list_of(TITLE)["episodes"][0]
    assert first["synopsis"] == "A made-up synopsis of the pilot episode."
    assert first["score"] == 8.1 and first["score_source"] == SOURCE_TVMAZE


async def test_the_imdb_score_wins_over_tvmaze_and_names_its_source():
    videos = [
        {
            "id": f"{TITLE}:1:1",
            "season": 1,
            "episode": 1,
            "name": "Synthetic Pilot",
            "imdb_id": "tt9000101",
        }
    ]
    episodes = [
        {
            "id": 101,
            "season": 1,
            "number": 1,
            "name": "Synthetic Pilot",
            "summary": "A made-up plot.",
            "rating": {"average": 7.8},
        }
    ]
    db = Database(":memory:")
    db.execute(
        "INSERT INTO film_imdb_episodes(title_id,season,episode,episode_id,imdb,votes,fetched_ms)"
        " VALUES(?,?,?,?,?,?,?)",
        [TITLE, 1, 1, "tt9000101", 8.9, 12_345, 0],
    )
    found = FilmEpisodes(
        db,
        FilmsConfig(meta_url="http://meta.test", tvmaze_url=TVMAZE_BASE, timeout_s=5.0),
        Sources(videos=videos, episodes=episodes).transport(),
        public,
        Clock(),
    )

    assert await found.refresh(TITLE) is True

    first = found.list_of(TITLE)["episodes"][0]
    assert first["score"] == 8.9 and first["score_source"] == SOURCE_IMDB
    assert first["votes"] == 12_345
    assert first["synopsis"] == "A made-up plot."


async def test_tvmaze_names_that_differ_clearly_are_not_matched():
    episodes = [
        {
            "id": 101,
            "season": 1,
            "number": 1,
            "name": "A Completely Different Episode",
            "summary": "Wrong episode plot",
            "rating": {"average": 9.0},
        },
        {
            "id": 102,
            "season": 1,
            "number": 2,
            "name": "Another Name",
            "summary": "Wrong second plot",
            "rating": {"average": 8.0},
        },
    ]
    found = sources_cache(Sources(episodes=episodes))

    assert await found.refresh(TITLE) is True

    episodes = {(e["season"], e["episode"]): e for e in found.list_of(TITLE)["episodes"]}
    first = episodes[(1, 1)]
    assert first["name"] == "Synthetic Pilot"
    assert first["synopsis"] == "" and first["score"] is None
    assert first["score_source"] == "" and first["votes"] is None
    second = episodes[(1, 2)]
    assert second["synopsis"] == "" and second["score"] is None


def test_names_differ_only_on_whole_words():
    for one, other in [
        ("Pilot", "Pilot Part 2"),
        ("Pilot", "Pilots"),
        ("Home", "Homeland"),
        ("A Completely Different Episode", "Synthetic Pilot"),
        ("Synthetic Pilot", "Second Invented Step"),
    ]:
        assert _names_differ(one, other) is True, (one, other)
    for one, other in [
        ("Synthetic Pilot", "Synthetic Pilot"),
        ("The Synthetic Pilot", "Synthetic Pilot"),
        ("Synthetic Pilot", "synthetic: pilot!"),
        ("", "Pilot"),
        ("Pilot", ""),
    ]:
        assert _names_differ(one, other) is False, (one, other)


async def test_tvmaze_names_sharing_a_word_or_substring_are_not_matched():
    videos = [{"season": 1, "episode": 1, "name": "Pilot"}]
    episodes = [
        {
            "id": 101,
            "season": 1,
            "number": 1,
            "name": "Pilot Part 2",
            "summary": "The wrong episode's plot",
            "rating": {"average": 9.0},
        }
    ]
    found = sources_cache(Sources(videos=videos, episodes=episodes))

    assert await found.refresh(TITLE) is True

    first = found.list_of(TITLE)["episodes"][0]
    assert first["synopsis"] == "" and first["score"] is None and first["score_source"] == ""


async def test_tvmaze_answers_are_cached_for_30_days():
    episodes = [
        {
            "id": 101,
            "season": 1,
            "number": 1,
            "name": "Synthetic Pilot",
            "summary": "Cached plot",
            "rating": {"average": 7.5},
        }
    ]
    clock = Clock()
    sources = Sources(episodes=episodes)
    found = sources_cache(sources, clock=clock)

    await found.refresh(TITLE)
    tv_calls = [p for p in sources.requests if p.startswith("/lookup") or p.startswith("/shows")]
    assert len(tv_calls) == 2

    await found.refresh(TITLE)
    tv_calls = [p for p in sources.requests if p.startswith("/lookup") or p.startswith("/shows")]
    assert len(tv_calls) == 2, "the second list reads the cached TVmaze answer"

    clock.now = T0 + 31 * DAY_S
    await found.refresh(TITLE)
    tv_calls = [p for p in sources.requests if p.startswith("/lookup") or p.startswith("/shows")]
    assert len(tv_calls) == 4, "after 30 days it is asked again"


async def test_tvmaze_calls_are_at_most_20_in_10_seconds():
    now = [0.0]
    sleeps = []

    def fake_clock():
        return now[0]

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    gate = _RateGate(20, 10.0, fake_clock, fake_sleep)
    for _ in range(25):
        await gate.acquire()

    assert sleeps == [10.0]
    assert len(gate._times) == 5


async def test_a_down_tvmaze_leaves_the_page_as_today():
    found = sources_cache(Sources(lookup_status=503))

    assert await found.refresh(TITLE) is True

    first = found.list_of(TITLE)["episodes"][0]
    assert first["synopsis"] == ""
    assert first["score"] is None and first["score_source"] == "" and first["votes"] is None


async def test_a_slow_tvmaze_never_holds_the_page():
    cfg = FilmsConfig(
        meta_url="http://meta.test",
        tvmaze_url=TVMAZE_BASE,
        timeout_s=0.05,
        tvmaze_timeout_s=0.05,
    )
    found = sources_cache(Sources(slow=0.5), cfg=cfg)

    started = time.monotonic()
    assert await found.refresh(TITLE) is True
    assert time.monotonic() - started < 0.3

    first = found.list_of(TITLE)["episodes"][0]
    assert first["name"] == "Synthetic Pilot"
    assert first["synopsis"] == "" and first["score"] is None


async def test_guest_stars_are_asked_only_when_an_episode_page_opens(env):
    episodes = [
        {
            "id": 101,
            "season": 1,
            "number": 1,
            "name": "Synthetic Pilot",
            "summary": "A plot",
            "rating": {"average": 7.8},
        }
    ]
    sources = Sources(episodes=episodes)
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db,
        FilmsConfig(meta_url="http://meta.test", tvmaze_url=TVMAZE_BASE, timeout_s=5.0),
        sources.transport(),
        public,
        Clock(),
    )

    first = await env.client.get(f"/v1/films/episodes/{TITLE}", params={"season": 1, "episode": 1})
    assert first.status_code == 200, first.text
    got = first.json()["episodes"][0]
    assert got["synopsis"] == "A plot" and got["score"] == 7.8
    assert got["guest_stars"] == [
        {"name": f"Guest {index}", "role": f"Role {index}"} for index in range(10)
    ]
    guest_calls = [p for p in sources.requests if p.endswith("/guestcast")]
    assert guest_calls == ["/episodes/101/guestcast"]

    again = await env.client.get(f"/v1/films/episodes/{TITLE}")
    assert again.status_code == 200
    assert again.json()["episodes"][0]["guest_stars"] == got["guest_stars"]
    assert [p for p in sources.requests if p.endswith("/guestcast")] == ["/episodes/101/guestcast"]

    second = await env.client.get(f"/v1/films/episodes/{TITLE}/{1}/{2}")
    assert second.status_code == 200
    assert second.json()["episodes"][1]["guest_stars"] == []


async def test_a_down_tvmaze_never_fails_the_guest_page(env):
    sources = Sources(episodes=[], guest_status=503)
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db,
        FilmsConfig(meta_url="http://meta.test", tvmaze_url=TVMAZE_BASE, timeout_s=5.0),
        sources.transport(),
        public,
        Clock(),
    )

    got = await env.client.get(f"/v1/films/episodes/{TITLE}", params={"season": 1, "episode": 1})
    assert got.status_code == 200, got.text
    assert got.json()["episodes"][0]["guest_stars"] == []
