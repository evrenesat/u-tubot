"""Watch progress shared across TVs: the rules, the change feed, removals and the API."""

from __future__ import annotations

import json

import pytest

from utubot.db import Database
from utubot.film_progress import FilmProgress, ProgressError, clean_item

FILM = "tt0120737"
SHOW = "tt0903747"
EPISODE = f"{SHOW}:3:7"
NOW = 1_800_000_000_000
MIN = 60_000
POSTER = "https://images.metahub.space/poster/small/tt0120737/img"


@pytest.fixture
def store():
    database = Database(":memory:")
    yield FilmProgress(database)
    database.close()


def item(**kw):
    base = {
        "id": FILM,
        "title_id": FILM,
        "type": "movie",
        "name": "Fellowship",
        "position_ms": 10 * MIN,
        "duration_ms": 100 * MIN,
        "updated_ms": NOW,
        "device": "tv-a",
    }
    base.update(kw)
    return base


def put(store, *items, now=NOW + 1000):
    checked = [clean_item(raw, now) for raw in items]
    return store.put_many("u", checked)


def ids(page):
    return [i["id"] for i in page["items"]]


class TestValidation:
    def test_a_good_movie_and_episode_pass(self):
        assert clean_item(item(), NOW).season is None
        episode = item(id=EPISODE, title_id=SHOW, type="series", season=3, episode=7, name="Show")
        checked = clean_item(episode, NOW)
        assert (checked.season, checked.episode) == (3, 7)

    @pytest.mark.parametrize(
        "change",
        [
            {"id": "x"},
            {"title_id": "../etc"},
            {"id": "tt0903747:3:7", "title_id": FILM},
            {"type": "tv"},
            {"type": "movie", "id": EPISODE, "title_id": SHOW},
            {"type": "series", "id": FILM, "title_id": FILM, "season": 2},
            {"position_ms": 112 * MIN},
            {"position_ms": -1},
            {"duration_ms": 0},
            {"duration_ms": -5},
            {"position_ms": True},
            {"updated_ms": "now"},
            {"season": 9},
        ],
    )
    def test_a_bad_item_is_refused_and_names_the_id(self, change):
        with pytest.raises(ProgressError) as err:
            clean_item(item(**change), NOW)
        assert str(err.value)

    def test_the_error_names_the_id(self):
        with pytest.raises(ProgressError, match=FILM):
            clean_item(item(duration_ms=0), NOW)

    def test_a_position_a_little_past_the_duration_is_allowed(self):
        assert clean_item(item(position_ms=int(100 * MIN * 1.1)), NOW).position_ms

    def test_the_far_future_clock_is_clamped(self, store):
        put(store, item(updated_ms=NOW + 10**12))
        row = store.db.one("SELECT updated_ms FROM film_progress")
        assert row["updated_ms"] == NOW + 1000 + 5 * MIN


class TestNewestWins:
    def test_newest_updated_wins_and_older_is_ignored(self, store):
        assert put(store, item(position_ms=20 * MIN, updated_ms=NOW))["stored"] == 1
        result = put(store, item(position_ms=50 * MIN, updated_ms=NOW - MIN, device="tv-b"))
        assert (result["stored"], result["ignored"]) == (0, 1)
        assert store.snapshot("u")["items"][0]["position_ms"] == 20 * MIN

    def test_equal_time_keeps_the_larger_position(self, store):
        put(store, item(position_ms=50 * MIN))
        assert put(store, item(position_ms=30 * MIN))["ignored"] == 1
        assert store.snapshot("u")["items"][0]["position_ms"] == 50 * MIN
        assert put(store, item(position_ms=60 * MIN))["stored"] == 1
        assert store.snapshot("u")["items"][0]["position_ms"] == 60 * MIN

    def test_the_reply_carries_the_seq(self, store):
        result = put(store, item())
        assert result["seq"] == store.top_seq("u") == 1


class TestFeed:
    def seed(self, store):
        put(store, item(id="tt0000001", title_id="tt0000001", name="A", updated_ms=NOW))
        put(store, item(id="tt0000002", title_id="tt0000002", name="B", updated_ms=NOW + 1))
        put(store, item(id="tt0000003", title_id="tt0000003", name="C", updated_ms=NOW + 2))

    def test_the_snapshot_is_newest_first_and_skips_positionless_titles(self, store):
        self.seed(store)
        put(store, item(id="tt0000004", title_id="tt0000004", position_ms=0, updated_ms=NOW + 5))
        snap = store.snapshot("u")
        assert ids(snap) == ["tt0000003", "tt0000002", "tt0000001"]
        assert snap["seq"] == 4

    def test_since_returns_only_later_changes(self, store):
        self.seed(store)
        page = store.changes("u", since=2)
        assert ids(page) == ["tt0000003"]
        assert page["seq"] == 3 and page["more"] is False

    def test_since_an_up_to_date_seq_is_empty(self, store):
        self.seed(store)
        page = store.changes("u", since=3)
        assert page == {"seq": 3, "more": False, "items": []}

    def test_more_pages_through_the_feed(self, store, monkeypatch):
        import utubot.film_progress as fp

        monkeypatch.setattr(fp, "MAX_FEED_PAGE", 2)
        self.seed(store)
        first = store.changes("u", since=0)
        assert first["more"] is True and first["seq"] == 2 and len(first["items"]) == 2
        second = store.changes("u", since=first["seq"])
        assert second["more"] is False and ids(second) == ["tt0000003"]

    def test_a_removal_is_in_the_feed_with_removed_true(self, store):
        self.seed(store)
        seq = store.top_seq("u")
        store.remove("u", "tt0000002", NOW + 10)
        page = store.changes("u", since=seq)
        assert len(page["items"]) == 1
        gone = page["items"][0]
        assert gone["removed"] is True and gone["position_ms"] == 0
        assert gone["id"] == "tt0000002" and gone["seq"] == page["seq"]
        assert "tt0000002" not in ids(store.snapshot("u"))


class TestRemoval:
    def test_an_older_put_after_a_removal_does_not_resurrect_it(self, store):
        put(store, item(updated_ms=NOW))
        store.remove("u", FILM, NOW + 10 * MIN)
        assert put(store, item(position_ms=70 * MIN, updated_ms=NOW + 5 * MIN))["ignored"] == 1
        assert store.snapshot("u")["items"] == []

    def test_a_newer_put_after_a_removal_brings_it_back(self, store):
        put(store, item(updated_ms=NOW))
        store.remove("u", FILM, NOW + 10 * MIN)
        newer = put(
            store, item(position_ms=70 * MIN, updated_ms=NOW + 20 * MIN), now=NOW + 30 * MIN
        )
        assert newer["stored"] == 1
        assert ids(store.snapshot("u")) == [FILM]

    def test_removing_an_episode_never_seen_dismisses_its_title(self, store):
        assert store.remove("u", EPISODE, NOW) == 1
        page = store.changes("u", since=0)
        assert (
            page["items"][0]["removed"] is True and page["items"][0]["id"] == EPISODE.split(":")[0]
        )
        assert page["items"][0]["season"] is None

    def test_a_bad_id_is_refused(self):
        from utubot.film_progress import check_id

        with pytest.raises(ProgressError):
            check_id("../x")


class TestDevices:
    def test_two_tvs_alternate_and_the_later_position_shows(self, store):
        put(store, item(position_ms=10 * MIN, updated_ms=NOW, device="tv-a"))
        put(store, item(position_ms=35 * MIN, updated_ms=NOW + 25 * MIN, device="tv-b"))
        shown = store.snapshot("u")["items"][0]
        assert shown["device"] == "tv-b" and shown["position_ms"] == 35 * MIN

    def test_watched_is_at_ninety_percent(self, store):
        put(store, item(position_ms=90 * MIN, updated_ms=NOW))
        assert store.snapshot("u")["items"][0]["watched"] is True
        put(store, item(position_ms=89 * MIN, updated_ms=NOW + 1, device="tv-b"))
        assert store.snapshot("u")["items"][0]["watched"] is False

    def test_per_user_isolation(self, store):
        put(store, item())
        assert store.snapshot("other") == {"seq": 0, "items": []}
        assert store.changes("other", 0) == {"seq": 0, "more": False, "items": []}


async def test_the_api_puts_lists_feeds_and_removes(env):
    c = env.client
    body = {"items": [item(poster=POSTER, updated_ms=1)]}
    r = await c.put("/v1/films/progress", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["stored"] == 1 and r.json()["seq"] == 1
    snap = (await c.get("/v1/films/progress")).json()
    assert snap["seq"] == 1 and snap["items"][0]["poster"] == POSTER
    assert snap["items"][0]["watched"] is False

    r = await c.get("/v1/films/progress", params={"since": 1})
    assert r.json() == {"seq": 1, "more": False, "items": []}

    r = await c.delete(f"/v1/films/progress/{FILM}")
    assert r.status_code == 200 and r.json()["seq"] == 2
    feed = (await c.get("/v1/films/progress", params={"since": 1})).json()
    assert feed["items"][0]["removed"] is True
    assert (await c.get("/v1/films/progress")).json()["items"] == []


async def test_the_api_refuses_bad_input_and_stores_nothing(env):
    c = env.client
    for body in (
        {},
        {"items": []},
        {"items": [item(id="x")]},
        {"items": [item(), item(position_ms=999 * MIN)]},
        {"items": [item(poster=None)] * 51},
    ):
        r = await c.put("/v1/films/progress", json=body)
        assert r.status_code == 400, body
    bad = await c.put("/v1/films/progress", json={"items": [item(), item(duration_ms=0)]})
    assert bad.status_code == 400 and FILM in bad.json()["error"]
    assert (await c.get("/v1/films/progress")).json()["items"] == []
    assert (await c.delete("/v1/films/progress/x")).status_code == 400


class CommitSpy:
    def __init__(self, conn):
        self.conn = conn
        self.commits = 0

    def __getattr__(self, name):
        return getattr(self.conn, name)

    def commit(self):
        self.commits += 1
        self.conn.commit()


def snapshot_table(store):
    rows = store.db.all("SELECT * FROM film_progress ORDER BY user, id")
    return [dict(row) for row in rows]


class TestAtomicBatch:
    def test_a_failure_partway_stores_nothing_and_the_seq_does_not_move(self, store, monkeypatch):
        put(store, item(id="tt0000009", title_id="tt0000009", updated_ms=NOW - MIN))
        before_rows = snapshot_table(store)
        before_seq = store.top_seq("u")
        original = FilmProgress._write
        calls = []

        def flaky(self, conn, user, item, *, removed):
            calls.append(item.id)
            if len(calls) == 2:
                raise RuntimeError("disk full")
            return original(self, conn, user, item, removed=removed)

        monkeypatch.setattr(FilmProgress, "_write", flaky)
        batch = [
            clean_item(item(id=f"tt000000{n}", title_id=f"tt000000{n}"), NOW + 1000)
            for n in (1, 2, 3)
        ]
        with pytest.raises(RuntimeError):
            store.put_many("u", batch)

        assert snapshot_table(store) == before_rows
        assert store.top_seq("u") == before_seq

    def test_the_batch_makes_exactly_one_commit(self, store):
        spy = CommitSpy(store.db._conn)
        store.db._conn = spy
        batch = [
            clean_item(item(id=f"tt000000{n}", title_id=f"tt000000{n}"), NOW + 1000)
            for n in (1, 2, 3)
        ]
        result = store.put_many("u", batch)
        assert result["stored"] == 3 and result["seq"] == 3
        assert spy.commits == 1

    def test_a_removal_is_one_commit(self, store):
        put(store, item())
        spy = CommitSpy(store.db._conn)
        store.db._conn = spy
        store.remove("u", FILM, NOW)
        assert spy.commits == 1


class TestBadItemsAreRefused:
    @pytest.mark.parametrize(
        "change",
        [
            {"duration_ms": 10**30},
            {"duration_ms": 10**400},
            {"duration_ms": 100 * 3600 * 1000 + 1},
            {"position_ms": 10**30, "duration_ms": 10**30},
            {"name": "x\ud800"},
            {"device": "tv\udfff"},
            {"poster": "http://["},
            {"poster": "https://images.metahub.space/\ud800.jpg"},
        ],
    )
    def test_each_is_a_value_error_naming_the_id(self, change):
        with pytest.raises(ProgressError, match=FILM):
            clean_item(item(**change), NOW)

    def test_a_100_hour_duration_is_allowed(self):
        assert clean_item(item(duration_ms=100 * 3600 * 1000), NOW).duration_ms == 100 * 3600 * 1000

    def test_an_unencodable_id_is_refused_without_crashing(self):
        with pytest.raises(ProgressError):
            clean_item(item(id="tt0000001\ud800", title_id="tt0000001\ud800"), NOW)


class TestRemovalDate:
    def test_a_replayed_fast_clock_write_after_a_removal_is_ignored(self, store):
        fast = NOW + 2 * MIN
        put(store, item(position_ms=20 * MIN, updated_ms=fast), now=NOW)
        store.remove("u", FILM, NOW + 10_000)
        replay = put(store, item(position_ms=20 * MIN, updated_ms=fast), now=NOW + 10_000)
        assert (replay["stored"], replay["ignored"]) == (0, 1)
        assert store.snapshot("u")["items"] == []

    def test_a_genuinely_newer_write_after_a_fast_removal_resurrects(self, store):
        fast = NOW + 2 * MIN
        put(store, item(position_ms=20 * MIN, updated_ms=fast), now=NOW)
        store.remove("u", FILM, NOW + 10_000)
        newer = put(store, item(position_ms=40 * MIN, updated_ms=fast + MIN), now=NOW + 10_000)
        assert newer["stored"] == 1
        assert ids(store.snapshot("u")) == [FILM]


async def test_the_api_answers_400_for_each_bad_item_and_stores_nothing(env):
    c = env.client
    bad_items = [
        item(duration_ms=10**30),
        item(duration_ms=10**400),
        item(name="x\ud800"),
        item(poster="http://["),
    ]
    for bad in bad_items:
        body = json.dumps({"items": [item(), bad]})
        r = await c.put(
            "/v1/films/progress", content=body, headers={"content-type": "application/json"}
        )
        assert r.status_code == 400, bad
        assert FILM in r.json()["error"]
    assert (await c.get("/v1/films/progress")).json()["items"] == []
    assert (await c.get("/v1/films/progress")).json()["seq"] == 0


async def test_the_api_needs_a_signed_in_user(env):
    import httpx

    anon = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    assert (await anon.get("/v1/films/progress")).status_code in (401, 403)
    assert (await anon.put("/v1/films/progress", json={})).status_code in (401, 403)
    assert (await anon.delete(f"/v1/films/progress/{FILM}")).status_code in (401, 403)
