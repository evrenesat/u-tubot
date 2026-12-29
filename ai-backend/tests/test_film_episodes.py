"""The server's episode list cache: one list per series from the catalogue, refreshed on writes and daily (`film_episodes.py`)."""

from __future__ import annotations

import asyncio

import httpx

from tests.conftest import anon_client
from tests.test_films import public
from utubot.config import FilmsConfig
from utubot.db import Database
from utubot.film_episodes import (
    MAX_CAST,
    FilmEpisodes,
    _cast_names,
    _episode_rows,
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
    row = database.one("SELECT name, synopsis, imdb_id, runtime_min, still FROM film_episodes")
    assert row["name"] == "Old row"
    assert row["synopsis"] is None and row["imdb_id"] is None
    assert row["runtime_min"] is None and row["still"] is None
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
