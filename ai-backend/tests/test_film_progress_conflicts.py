"""Progress conflicts: the per-user rule (ask, furthest, newest) and its API."""

from __future__ import annotations

import pytest

from utubot.db import Database
from utubot.film_progress import DEFAULT_CONFLICT_MODE, ProgressError, ProgressPrefs

NOW = 1_800_000_000_000


@pytest.fixture
def prefs():
    database = Database(":memory:")
    yield ProgressPrefs(database)
    database.close()


def test_the_default_is_ask(prefs):
    assert DEFAULT_CONFLICT_MODE == "ask"
    assert prefs.conflict_mode("u") == "ask"


@pytest.mark.parametrize("mode", ["ask", "furthest", "newest"])
def test_each_mode_can_be_set_and_is_kept(prefs, mode):
    assert prefs.set_conflict_mode("u", mode) == mode
    assert prefs.conflict_mode("u") == mode
    assert prefs.conflict_mode("other") == "ask"


def test_the_setting_keeps_the_stremio_switch(prefs):
    prefs.db.execute("INSERT INTO film_prefs(user, stremio_sync) VALUES(?,?)", ["u", 1])
    prefs.set_conflict_mode("u", "furthest")
    row = prefs.db.one("SELECT stremio_sync, progress_conflict FROM film_prefs WHERE user='u'")
    assert (row["stremio_sync"], row["progress_conflict"]) == (1, "furthest")


@pytest.mark.parametrize("bad", ["", "Ask", "park", None, 1, ["furthest"]])
def test_an_invalid_mode_is_refused_and_nothing_changes(prefs, bad):
    prefs.set_conflict_mode("u", "furthest")
    with pytest.raises(ProgressError, match="progress_conflict"):
        prefs.set_conflict_mode("u", bad)
    assert prefs.conflict_mode("u") == "furthest"


async def test_the_api_gets_puts_and_refuses_the_mode(env):
    c = env.client
    assert (await c.get("/v1/films/prefs/progress")).json() == {"progress_conflict": "ask"}
    r = await c.put("/v1/films/prefs/progress", json={"progress_conflict": "furthest"})
    assert r.status_code == 200 and r.json() == {"progress_conflict": "furthest"}
    assert (await c.get("/v1/films/prefs/progress")).json() == {"progress_conflict": "furthest"}
    bad = await c.put("/v1/films/prefs/progress", json={"progress_conflict": "park"})
    assert bad.status_code == 400 and "progress_conflict" in bad.json()["error"]
    assert (await c.get("/v1/films/prefs/progress")).json() == {"progress_conflict": "furthest"}


async def test_the_api_needs_a_signed_in_user(env):
    import httpx

    anon = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    assert (await anon.get("/v1/films/prefs/progress")).status_code in (401, 403)
    assert (await anon.put("/v1/films/prefs/progress", json={})).status_code in (401, 403)


FILM = "tt0120737"
OTHER = "tt0000002"
MIN = 60_000
BASE = NOW - 10 * MIN
WRITE_AT = NOW + 1000
POSTER = "https://images.metahub.space/poster/small/tt0120737/img"

from utubot.film_progress import FilmProgress, clean_item  # noqa: E402


@pytest.fixture
def store():
    database = Database(":memory:")
    yield FilmProgress(database)
    database.close()


def raw(**kw):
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


def write(store, *items, mode=None, now=WRITE_AT, user="u"):
    if mode is not None:
        store.db.execute(
            "INSERT INTO film_prefs(user, progress_conflict) VALUES(?,?)"
            " ON CONFLICT(user) DO UPDATE SET progress_conflict=excluded.progress_conflict",
            [user, mode],
        )
    checked = [clean_item(item, now) for item in items]
    return store.put_many(user, checked, now)


def stored_row(store, item_id=FILM, user="u"):
    return store.db.one("SELECT * FROM film_progress WHERE user=? AND id=?", [user, item_id])


def seed_conflict(store, mode):
    """TV A wrote 30 min at BASE + 1 min; TV B started from BASE and writes 50 min. Stored: 30 min, newer than the base."""
    write(store, raw(position_ms=30 * MIN, updated_ms=NOW - 5 * MIN, device="tv-a"), mode=mode)
    return raw(position_ms=50 * MIN, updated_ms=NOW - 4 * MIN, device="tv-b", base_updated_ms=BASE)


class TestAskParks:
    def test_the_conflict_is_listed_and_the_row_is_untouched(self, store):
        incoming = seed_conflict(store, "ask")
        before = stored_row(store)
        result = write(store, incoming)
        assert result["stored"] == 0 and result["ignored"] == 1
        assert [c["id"] for c in result["conflicts"]] == [FILM]
        conflict = result["conflicts"][0]
        assert conflict["mine"]["position_ms"] == 50 * MIN and conflict["mine"]["device"] == "tv-b"
        assert (
            conflict["theirs"]["position_ms"] == 30 * MIN and conflict["theirs"]["device"] == "tv-a"
        )
        assert dict(stored_row(store)) == dict(before)

    def test_the_conflict_is_parked_unresolved(self, store):
        write(store, seed_conflict(store, "ask"))
        row = store.db.one("SELECT * FROM film_progress_conflicts WHERE user='u' AND id=?", [FILM])
        assert (
            row["resolved_ms"] is None and row["resolution"] == "" and row["created_ms"] == WRITE_AT
        )

    def test_the_default_mode_is_ask(self, store):
        incoming = seed_conflict(store, None)
        assert write(store, incoming)["conflicts"][0]["id"] == FILM

    def test_no_conflict_gives_an_empty_list(self, store):
        result = write(store, raw())
        assert result["conflicts"] == []


class TestFurthest:
    def test_the_larger_incoming_position_is_stored_dated_now(self, store):
        incoming = seed_conflict(store, "furthest")
        result = write(store, incoming)
        assert result["conflicts"] == []
        row = stored_row(store)
        assert (row["position_ms"], row["updated_ms"], row["device"]) == (
            50 * MIN,
            WRITE_AT,
            "tv-b",
        )
        assert (result["stored"], result["ignored"]) == (1, 0)

    def test_the_larger_stored_position_is_kept_and_dated_now(self, store):
        write(
            store,
            raw(position_ms=70 * MIN, updated_ms=NOW - 5 * MIN, device="tv-a"),
            mode="furthest",
        )
        incoming = raw(
            position_ms=40 * MIN, updated_ms=NOW - 4 * MIN, device="tv-b", base_updated_ms=BASE
        )
        result = write(store, incoming)
        row = stored_row(store)
        assert (row["position_ms"], row["updated_ms"], row["device"]) == (
            70 * MIN,
            WRITE_AT,
            "tv-a",
        )
        assert result["conflicts"] == [] and result["stored"] == 1

    def test_nothing_is_parked_in_furthest_mode(self, store):
        write(store, seed_conflict(store, "furthest"))
        count = store.db.one("SELECT COUNT(*) AS n FROM film_progress_conflicts")["n"]
        assert count == 0


class TestNewest:
    def test_the_old_rule_applies_and_nothing_is_parked(self, store):
        incoming = seed_conflict(store, "newest")
        result = write(store, incoming)
        assert result["conflicts"] == []
        row = stored_row(store)
        assert (row["position_ms"], row["updated_ms"], row["device"]) == (
            50 * MIN,
            NOW - 4 * MIN,
            "tv-b",
        )
        assert store.db.one("SELECT COUNT(*) AS n FROM film_progress_conflicts")["n"] == 0


class TestNoBaseKnown:
    def test_a_missing_or_zero_base_is_the_old_rule_even_in_ask_mode(self, store):
        write(store, raw(position_ms=30 * MIN, updated_ms=NOW - 5 * MIN), mode="ask")
        for base in (None, 0):
            incoming = raw(position_ms=50 * MIN, updated_ms=NOW - 4 * MIN, base_updated_ms=base)
            result = write(store, incoming)
            assert result["conflicts"] == []
        assert stored_row(store)["position_ms"] == 50 * MIN

    @pytest.mark.parametrize("bad", [-1, True, "5", 1.5])
    def test_a_bad_base_is_refused(self, bad):
        from utubot.film_progress import ProgressError

        with pytest.raises(ProgressError, match=FILM):
            clean_item(raw(base_updated_ms=bad), WRITE_AT)


class TestBatch:
    def test_one_conflict_and_two_normal_items_land_in_one_commit(self, store):
        incoming_conflict = seed_conflict(store, "ask")

        class Spy:
            def __init__(self, conn):
                self.conn, self.commits = conn, 0

            def __getattr__(self, name):
                return getattr(self.conn, name)

            def commit(self):
                self.commits += 1
                self.conn.commit()

        spy = Spy(store.db._conn)
        store.db._conn = spy
        batch = [
            incoming_conflict,
            raw(id="tt0000001", title_id="tt0000001", updated_ms=NOW),
            raw(id="tt0000003", title_id="tt0000003", updated_ms=NOW),
        ]
        result = write(store, *batch)
        assert spy.commits == 1
        assert (result["stored"], result["ignored"]) == (2, 1)
        assert [c["id"] for c in result["conflicts"]] == [FILM]
        assert (
            stored_row(store, "tt0000001") is not None
            and stored_row(store, "tt0000003") is not None
        )
        assert stored_row(store)["position_ms"] == 30 * MIN

    def test_a_bad_item_in_the_batch_parks_nothing(self, store):
        from utubot.film_progress import ProgressError

        seed_conflict(store, "ask")
        with pytest.raises(ProgressError):
            clean_item(raw(id="x"), WRITE_AT)
        assert store.db.one("SELECT COUNT(*) AS n FROM film_progress_conflicts")["n"] == 0


async def test_the_api_reply_lists_the_conflict(env):
    import time

    c = env.client
    now = int(time.time() * 1000)
    base = now - 10 * MIN
    await c.put("/v1/films/prefs/progress", json={"progress_conflict": "ask"})
    first = raw(position_ms=30 * MIN, updated_ms=now - 5 * MIN, device="tv-a")
    assert (await c.put("/v1/films/progress", json={"items": [first]})).json()["conflicts"] == []
    second = raw(
        position_ms=50 * MIN, updated_ms=now - 4 * MIN, device="tv-b", base_updated_ms=base
    )
    body = (await c.put("/v1/films/progress", json={"items": [second]})).json()
    assert body["conflicts"][0]["id"] == FILM
    assert body["conflicts"][0]["mine"]["device"] == "tv-b"
    assert body["conflicts"][0]["theirs"]["device"] == "tv-a"
    r = await c.put("/v1/films/progress", json={"items": [raw(base_updated_ms=-3)]})
    assert r.status_code == 400 and FILM in r.json()["error"]
