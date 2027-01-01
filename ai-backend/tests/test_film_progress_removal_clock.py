"""Removal identity and time, and clock correction of the send time (checkpoint 5 of UTB-1007, rules R5 and R9).

Ids and titles are invented. The clock of a TV is the ``sent_ms`` it sends with its write; the server shifts the
write's ``updated_ms`` by the difference when it is more than 5 s, so a slow or fast TV clock does not decide "newest".
"""

from __future__ import annotations

import time

import pytest

from utubot.db import Database
from utubot.film_progress import FilmProgress, ProgressError, clean_item, whole_ms

SHOW = "tt0000111"
EPISODE = f"{SHOW}:2:4"
FILM = "tt0000222"
NOW = 1_800_000_000_000
MIN = 60_000


@pytest.fixture
def store():
    database = Database(":memory:")
    yield FilmProgress(database)
    database.close()


def row(**kw):
    base = {
        "id": EPISODE,
        "title_id": SHOW,
        "type": "series",
        "name": "Invented Show",
        "season": 2,
        "episode": 4,
        "position_ms": 10 * MIN,
        "duration_ms": 50 * MIN,
        "updated_ms": NOW,
        "device": "tv-a",
    }
    base.update(kw)
    return base


def put(store, raw, now, sent_ms=None):
    checked = [clean_item(raw, now, sent_ms=sent_ms)]
    return store.put_many("u", checked, now)


def stored(store, item_id):
    return store.rows("u")[item_id]


class TestRemovalIdentity:
    def test_a_removal_dismisses_the_title_and_keeps_the_episode_position(self, store):
        put(store, row(), NOW)
        store.remove("u", EPISODE, NOW + MIN)
        gone = stored(store, SHOW)
        assert gone["removed"] == 1
        assert (gone["type"], gone["name"], gone["device"]) == ("series", "Invented Show", "tv-a")
        kept = stored(store, EPISODE)
        assert kept["removed"] == 0 and kept["position_ms"] == 10 * MIN

    def test_a_removal_takes_the_device_of_the_tv_that_removed(self, store):
        put(store, row(), NOW)
        store.remove("u", EPISODE, NOW + MIN, device="tv-b")
        gone = stored(store, SHOW)
        assert (gone["removed"], gone["device"]) == (1, "tv-b")
        assert stored(store, EPISODE)["position_ms"] == 10 * MIN

    def test_a_title_removal_keeps_the_series_type_not_movie(self, store):
        put(store, row(id=SHOW, title_id=SHOW, season=None, episode=None), NOW)
        store.remove("u", SHOW, NOW + MIN)
        gone = stored(store, SHOW)
        assert (gone["removed"], gone["type"], gone["name"]) == (1, "series", "Invented Show")

    def test_a_removal_of_an_unseen_title_takes_the_hints(self, store):
        store.remove("u", SHOW, NOW, device="tv-b", name="Invented Show", kind="series")
        gone = stored(store, SHOW)
        assert (gone["type"], gone["name"], gone["device"]) == ("series", "Invented Show", "tv-b")

    def test_a_removal_of_an_unseen_title_without_hints_is_as_before(self, store):
        store.remove("u", FILM, NOW)
        gone = stored(store, FILM)
        assert (gone["type"], gone["name"], gone["device"]) == ("movie", "", "")

    def test_a_title_removal_infers_type_and_name_from_episode_rows(self, store):
        put(store, row(), NOW)
        store.remove("u", SHOW, NOW + MIN)
        gone = stored(store, SHOW)
        assert (gone["removed"], gone["type"], gone["name"]) == (1, "series", "Invented Show")


class TestRemovalTime:
    def test_a_removal_sent_late_does_not_hide_newer_progress(self, store):
        put(store, row(id=FILM, title_id=FILM, type="movie", season=None, episode=None), NOW)
        put(
            store,
            row(
                id=FILM,
                title_id=FILM,
                type="movie",
                season=None,
                episode=None,
                position_ms=30 * MIN,
                device="tv-b",
                updated_ms=NOW + 20 * MIN,
            ),
            NOW + 20 * MIN,
        )
        store.remove(
            "u", FILM, NOW + 30 * MIN, device="tv-a", at_ms=NOW + 10 * MIN, sent_ms=NOW + 30 * MIN
        )
        shown = store.snapshot("u")["items"]
        assert [i["id"] for i in shown] == [FILM]
        assert shown[0]["position_ms"] == 30 * MIN and shown[0]["device"] == "tv-b"

    def test_a_removal_made_after_the_progress_dismisses_the_title(self, store):
        put(store, row(), NOW)
        store.remove("u", EPISODE, NOW + 30 * MIN, at_ms=NOW + 20 * MIN, sent_ms=NOW + 20 * MIN)
        assert stored(store, SHOW)["removed"] == 1
        assert stored(store, SHOW)["updated_ms"] == NOW + 30 * MIN
        assert stored(store, EPISODE)["position_ms"] == 10 * MIN

    def test_a_progress_written_after_the_removal_time_brings_the_title_back(self, store):
        put(store, row(), NOW)
        store.remove("u", EPISODE, NOW + 30 * MIN, at_ms=NOW + 10 * MIN, sent_ms=NOW + 30 * MIN)
        newer = put(
            store,
            row(position_ms=40 * MIN, updated_ms=NOW + 15 * MIN, device="tv-b"),
            NOW + 30 * MIN,
        )
        assert newer["stored"] == 1
        assert [i["id"] for i in store.snapshot("u")["items"]] == [EPISODE]

    def test_a_removal_is_dated_by_the_time_it_was_made(self, store):
        store.remove("u", EPISODE, NOW + 30 * MIN, at_ms=NOW + 10 * MIN, sent_ms=NOW + 30 * MIN)
        assert stored(store, SHOW)["updated_ms"] == NOW + 10 * MIN

    def test_a_removal_time_is_never_later_than_the_server_clock(self, store):
        store.remove("u", EPISODE, NOW, at_ms=NOW + 50 * MIN, sent_ms=NOW)
        assert stored(store, SHOW)["updated_ms"] == NOW

    def test_a_removal_without_a_time_keeps_the_old_rule(self, store):
        put(store, row(position_ms=20 * MIN, updated_ms=NOW + 2 * MIN), NOW)
        store.remove("u", EPISODE, NOW + 10_000)
        assert stored(store, SHOW)["updated_ms"] == NOW + 2 * MIN
        assert stored(store, EPISODE)["position_ms"] == 20 * MIN

    def test_a_title_removal_dates_at_the_newest_episode_row(self, store):
        put(store, row(updated_ms=NOW + 5 * MIN), NOW)
        store.remove("u", SHOW, NOW + 10_000)
        assert stored(store, SHOW)["updated_ms"] == NOW + 5 * MIN


class TestClockCorrection:
    def test_a_slow_tv_clock_write_is_not_ignored(self, store):
        put(store, row(device="tv-b", updated_ms=NOW), NOW)
        real = NOW + 5 * MIN
        slow = row(position_ms=25 * MIN, updated_ms=real - 60 * MIN, device="tv-a")
        result = put(store, slow, real, sent_ms=real - 60 * MIN)
        assert result["stored"] == 1 and result["ignored"] == 0
        assert stored(store, EPISODE)["updated_ms"] == real
        assert stored(store, EPISODE)["position_ms"] == 25 * MIN

    def test_a_slow_clock_write_without_the_send_time_is_still_ignored(self, store):
        put(store, row(device="tv-b", updated_ms=NOW), NOW)
        real = NOW + 5 * MIN
        slow = row(position_ms=25 * MIN, updated_ms=real - 60 * MIN, device="tv-a")
        assert put(store, slow, real)["ignored"] == 1

    def test_a_fast_tv_clock_is_brought_back_to_the_server_time(self, store):
        real = NOW + 2 * MIN
        fast = row(updated_ms=real + 60 * MIN)
        put(store, fast, real, sent_ms=real + 60 * MIN)
        assert stored(store, EPISODE)["updated_ms"] == real

    def test_a_small_skew_is_kept_as_sent(self, store):
        real = NOW + 2 * MIN
        put(store, row(updated_ms=real - 3_000), real, sent_ms=real)
        assert stored(store, EPISODE)["updated_ms"] == real - 3_000

    def test_a_removal_sent_by_a_slow_clock_is_corrected(self, store):
        put(store, row(updated_ms=NOW), NOW)
        real = NOW + 30 * MIN
        store.remove(
            "u", EPISODE, real, at_ms=real - 80 * MIN, sent_ms=real - 60 * MIN, device="tv-a"
        )
        gone = stored(store, SHOW)
        assert (gone["removed"], gone["updated_ms"]) == (1, real - 20 * MIN)
        assert stored(store, EPISODE)["position_ms"] == 10 * MIN


class TestRemovalHints:
    def test_a_hint_that_is_not_a_kind_is_refused(self, store):
        with pytest.raises(ProgressError, match=FILM):
            store.remove("u", FILM, NOW, kind="episode")

    def test_a_hint_name_that_is_not_text_is_refused(self, store):
        with pytest.raises(ProgressError, match=FILM):
            store.remove("u", FILM, NOW, name="x\ud800")

    def test_a_hint_name_and_device_are_cut_to_the_limits(self, store):
        store.remove("u", FILM, NOW, name="n" * 400, device="d" * 300)
        gone = stored(store, FILM)
        assert (len(gone["name"]), len(gone["device"])) == (300, 100)


class TestSendTimeValidation:
    @pytest.mark.parametrize("bad", [True, -1, 1.5, "1800000000000"])
    def test_a_bad_send_time_is_refused(self, bad):
        with pytest.raises(ProgressError, match="sent_ms"):
            whole_ms(bad, "sent_ms")

    def test_a_whole_send_time_is_kept(self):
        assert whole_ms(NOW, "sent_ms") == NOW
        assert whole_ms(None, "sent_ms") is None


async def test_the_api_keeps_an_old_put_without_a_send_time(env):
    c = env.client
    body = {
        "items": [
            row(id=FILM, title_id=FILM, type="movie", season=None, episode=None, updated_ms=1)
        ]
    }
    r = await c.put("/v1/films/progress", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["stored"] == 1


async def test_the_api_corrects_a_slow_clock_with_sent_ms(env):
    c = env.client
    now = int(time.time() * 1000)
    slow = now - 60 * MIN
    body = {
        "items": [
            row(id=FILM, title_id=FILM, type="movie", season=None, episode=None, updated_ms=slow)
        ],
        "sent_ms": slow,
    }
    r = await c.put("/v1/films/progress", json=body)
    assert r.status_code == 200 and r.json()["stored"] == 1
    stored_row = (await c.get("/v1/films/progress")).json()["items"][0]
    assert abs(stored_row["updated_ms"] - now) < 60_000


async def test_the_api_refuses_a_bad_send_time_and_stores_nothing(env):
    c = env.client
    r = await c.put(
        "/v1/films/progress",
        json={
            "items": [row(id=FILM, title_id=FILM, type="movie", season=None, episode=None)],
            "sent_ms": -5,
        },
    )
    assert r.status_code == 400 and "sent_ms" in r.json()["error"]
    assert (await c.get("/v1/films/progress")).json()["seq"] == 0


async def test_the_api_removal_keeps_name_type_and_device(env):
    c = env.client
    real = int(time.time() * 1000)
    body = {"items": [row(updated_ms=real - MIN)]}
    assert (await c.put("/v1/films/progress", json=body)).status_code == 200
    params = {"device": "tv-b", "sent_ms": real, "at_ms": real}
    r = await c.delete(f"/v1/films/progress/{EPISODE}", params=params)
    assert r.status_code == 200, r.text
    feed = (await c.get("/v1/films/progress", params={"since": 0})).json()
    gone = feed["items"][-1]
    assert (gone["removed"], gone["type"], gone["name"], gone["device"]) == (
        True,
        "series",
        "Invented Show",
        "tv-b",
    )


async def test_the_api_refuses_a_bad_removal_hint(env):
    r = await env.client.delete(f"/v1/films/progress/{FILM}", params={"kind": "episode"})
    assert r.status_code == 400 and FILM in r.json()["error"]
