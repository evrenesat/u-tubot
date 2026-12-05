"""Progress conflicts: the list and the resolve endpoint (ai/CONTRACT.md, Films progress conflicts)."""

from __future__ import annotations

import time

import pytest

from utubot.db import Database
from utubot.film_progress import FilmProgress, clean_item

FILM = "tt0120737"
SHOW = "tt0903747"
EPISODE = f"{SHOW}:3:7"
MIN = 60_000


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
        "updated_ms": 1,
        "device": "tv-a",
    }
    base.update(kw)
    return base


def write(store, *items, mode="ask", user="u", now):
    store.db.execute(
        "INSERT INTO film_prefs(user, progress_conflict) VALUES(?,?)"
        " ON CONFLICT(user) DO UPDATE SET progress_conflict=excluded.progress_conflict",
        [user, mode],
    )
    return store.put_many(user, [clean_item(item, now) for item in items], now)


class Setup:
    """TV A stores 30 min at ``A``; TV B started from ``BASE`` and parks 50 min at ``B``."""

    BASE = 1_800_000_000_000 - 10 * MIN
    A = BASE + 2 * MIN
    B = BASE + 4 * MIN
    NOW = BASE + 6 * MIN

    @classmethod
    def park(cls, store, item_id=FILM, title_id=FILM, user="u", mode="ask", kind=None):
        extra = {"id": item_id, "title_id": title_id}
        if kind:
            extra["type"] = kind
        write(
            store,
            raw(position_ms=30 * MIN, updated_ms=cls.A, device="tv-a", **extra),
            mode=mode,
            user=user,
            now=cls.A,
        )
        return write(
            store,
            raw(
                position_ms=50 * MIN,
                updated_ms=cls.B,
                device="tv-b",
                base_updated_ms=cls.BASE,
                **extra,
            ),
            mode=mode,
            user=user,
            now=cls.NOW,
        )


def row(store, item_id=FILM, user="u"):
    return store.db.one("SELECT * FROM film_progress WHERE user=? AND id=?", [user, item_id])


def conflict(store, item_id=FILM, user="u"):
    return store.db.one(
        "SELECT * FROM film_progress_conflicts WHERE user=? AND id=?", [user, item_id]
    )


class TestList:
    def test_the_unresolved_conflicts_are_listed_with_names(self, store):
        Setup.park(store)
        items = store.conflicts("u")
        assert [i["id"] for i in items] == [FILM]
        first = items[0]
        assert (first["title_id"], first["name"], first["type"]) == (FILM, "Fellowship", "movie")
        assert (
            first["mine"]["position_ms"] == 50 * MIN and first["theirs"]["position_ms"] == 30 * MIN
        )
        assert first["created_ms"] == Setup.NOW
        assert (first["season"], first["episode"]) == (None, None)

    def test_an_episode_conflict_carries_season_and_episode(self, store):
        Setup.park(store, item_id=EPISODE, title_id=SHOW, kind="series")
        item = store.conflicts("u")[0]
        assert (item["id"], item["type"], item["season"], item["episode"]) == (
            EPISODE,
            "series",
            3,
            7,
        )
        assert item["name"] == "Fellowship"

    def test_resolved_conflicts_are_not_listed(self, store):
        Setup.park(store)
        store.resolve("u", FILM, "mine", Setup.NOW + 1)
        assert store.conflicts("u") == []

    def test_the_list_is_capped_at_fifty(self, store, monkeypatch):
        import utubot.film_progress as fp

        monkeypatch.setattr(fp, "MAX_CONFLICTS", 2)
        for n in range(3):
            item = f"tt00000{n + 1}0"
            Setup.park(store, item_id=item, title_id=item)
        assert len(store.conflicts("u")) == 2

    def test_the_list_is_per_user(self, store):
        Setup.park(store)
        assert store.conflicts("other") == []


class TestResolveChoices:
    def test_mine_stores_the_parked_write_as_a_new_row(self, store):
        Setup.park(store)
        result = store.resolve("u", FILM, "mine", Setup.NOW + 1)
        stored = row(store)
        assert (stored["position_ms"], stored["device"], stored["updated_ms"]) == (
            50 * MIN,
            "resolved",
            Setup.NOW + 1,
        )
        assert result["item"]["position_ms"] == 50 * MIN
        assert result["seq"] == stored["seq"] == store.top_seq("u")

    def test_theirs_stores_the_stored_side(self, store):
        Setup.park(store)
        store.resolve("u", FILM, "theirs", Setup.NOW + 1)
        stored = row(store)
        assert (stored["position_ms"], stored["device"]) == (30 * MIN, "resolved")
        assert stored["updated_ms"] == Setup.NOW + 1

    def test_furthest_takes_the_larger_of_the_two_sides(self, store):
        Setup.park(store)
        store.resolve("u", FILM, "furthest", Setup.NOW + 1)
        assert row(store)["position_ms"] == 50 * MIN and row(store)["device"] == "resolved"

    def test_furthest_is_the_larger_of_all_three(self, store):
        Setup.park(store)
        write(
            store,
            raw(position_ms=70 * MIN, updated_ms=Setup.NOW + 10, device="tv-c"),
            now=Setup.NOW + 10,
        )
        store.resolve("u", FILM, "furthest", Setup.NOW + 20)
        assert row(store)["position_ms"] == 70 * MIN

    def test_resolving_marks_the_conflict_resolved(self, store):
        Setup.park(store)
        store.resolve("u", FILM, "theirs", Setup.NOW + 1)
        stored = conflict(store)
        assert stored["resolved_ms"] == Setup.NOW + 1 and stored["resolution"] == "theirs"

    def test_an_unknown_choice_is_refused(self, store):
        Setup.park(store)
        from utubot.film_progress import ProgressError

        with pytest.raises(ProgressError):
            store.resolve("u", FILM, "park", Setup.NOW + 1)
        assert conflict(store)["resolved_ms"] is None


class TestIdempotent:
    def test_a_second_resolve_is_a_no_op_returning_the_stored_row(self, store):
        Setup.park(store)
        first = store.resolve("u", FILM, "theirs", Setup.NOW + 1)
        seq = store.top_seq("u")
        again = store.resolve("u", FILM, "mine", Setup.NOW + 999)
        assert store.top_seq("u") == seq
        assert again["item"]["position_ms"] == first["item"]["position_ms"] == 30 * MIN
        assert row(store)["updated_ms"] == Setup.NOW + 1
        assert conflict(store)["resolution"] == "theirs"

    def test_an_unknown_conflict_is_none(self, store):
        assert store.resolve("u", FILM, "mine", Setup.NOW) is None


class TestNewerRow:
    def test_a_newer_normal_write_does_not_delete_the_conflict(self, store):
        Setup.park(store)
        write(
            store,
            raw(position_ms=40 * MIN, updated_ms=Setup.NOW + 1, device="tv-c"),
            now=Setup.NOW + 1,
        )
        assert [i["id"] for i in store.conflicts("u")] == [FILM]

    def test_mine_or_theirs_never_overwrite_a_row_newer_than_the_conflict(self, store):
        Setup.park(store)
        write(
            store,
            raw(position_ms=40 * MIN, updated_ms=Setup.NOW + 1, device="tv-c"),
            now=Setup.NOW + 1,
        )
        store.resolve("u", FILM, "mine", Setup.NOW + 2)
        stored = row(store)
        assert (stored["position_ms"], stored["device"]) == (40 * MIN, "tv-c")
        assert conflict(store)["resolved_ms"] == Setup.NOW + 2

    def test_furthest_still_takes_the_larger_when_the_row_is_newer(self, store):
        Setup.park(store)
        write(
            store,
            raw(position_ms=20 * MIN, updated_ms=Setup.NOW + 1, device="tv-c"),
            now=Setup.NOW + 1,
        )
        store.resolve("u", FILM, "furthest", Setup.NOW + 2)
        assert row(store)["position_ms"] == 50 * MIN


class TestIsolation:
    def test_another_user_cannot_resolve_or_see_the_conflict(self, store):
        Setup.park(store)
        assert store.resolve("other", FILM, "furthest", Setup.NOW + 1) is None
        assert store.conflicts("other") == []
        assert conflict(store)["resolved_ms"] is None
        assert store.db.one("SELECT COUNT(*) AS n FROM film_progress WHERE user='other'")["n"] == 0


class TestApi:
    async def test_list_and_resolve_over_the_api(self, env):
        c = env.client
        now = int(time.time() * 1000)
        await c.put("/v1/films/prefs/progress", json={"progress_conflict": "ask"})
        first = raw(position_ms=30 * MIN, updated_ms=now - 5 * MIN, device="tv-a")
        second = raw(
            position_ms=50 * MIN,
            updated_ms=now - 4 * MIN,
            device="tv-b",
            base_updated_ms=now - 10 * MIN,
        )
        await c.put("/v1/films/progress", json={"items": [first]})
        await c.put("/v1/films/progress", json={"items": [second]})

        listed = (await c.get("/v1/films/progress/conflicts")).json()["items"]
        assert [i["id"] for i in listed] == [FILM]

        bad = await c.post(f"/v1/films/progress/conflicts/{FILM}/resolve", json={"choice": "park"})
        assert bad.status_code == 400 and "choice" in bad.json()["error"]

        ok = await c.post(
            f"/v1/films/progress/conflicts/{FILM}/resolve", json={"choice": "furthest"}
        )
        assert ok.status_code == 200
        assert (
            ok.json()["item"]["position_ms"] == 50 * MIN
            and ok.json()["item"]["device"] == "resolved"
        )
        assert (await c.get("/v1/films/progress/conflicts")).json()["items"] == []

        again = await c.post(
            f"/v1/films/progress/conflicts/{FILM}/resolve", json={"choice": "theirs"}
        )
        assert again.status_code == 200 and again.json()["item"]["position_ms"] == 50 * MIN

    async def test_an_unknown_or_foreign_conflict_is_404(self, env):
        c = env.client
        r = await c.post(f"/v1/films/progress/conflicts/{FILM}/resolve", json={"choice": "mine"})
        assert r.status_code == 404
        r = await c.post("/v1/films/progress/conflicts/tt0000009/resolve", json={"choice": "mine"})
        assert r.status_code == 404

    async def test_the_api_needs_a_signed_in_user(self, env):
        import httpx

        anon = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
        assert (await anon.get("/v1/films/progress/conflicts")).status_code in (401, 403)
        r = await anon.post(f"/v1/films/progress/conflicts/{FILM}/resolve", json={"choice": "mine"})
        assert r.status_code in (401, 403)
