"""Films library states: the rules, the change feed, the newest-wins rule and the API."""

from __future__ import annotations

import pytest

from utubot.db import Database
from utubot.film_states import (
    DISLIKED,
    LIKED,
    WANT_TO_WATCH,
    WATCHED,
    FilmStates,
    StateError,
)

FILM = "tt0111161"
SHOW = "tt0944947"
NOW = 1_800_000_000_000


@pytest.fixture
def states():
    database = Database(":memory:")
    yield FilmStates(database)
    database.close()


def put(states, state, on=True, *, title=FILM, at=NOW, **kw):
    return states.set("u", title, state, on, at_ms=at, now_ms=NOW + 10_000, **kw)


def active(states, user="u"):
    return {(i["title_id"], i["video_id"], i["state"]) for i in states.snapshot(user)["items"]}


class TestRules:
    def test_liked_and_disliked_exclude_each_other(self, states):
        put(states, LIKED, at=NOW)
        put(states, DISLIKED, at=NOW + 1)
        assert active(states) == {(FILM, "", DISLIKED)}
        put(states, LIKED, at=NOW + 2)
        assert active(states) == {(FILM, "", LIKED)}

    def test_watched_combines_with_like_and_dislike(self, states):
        put(states, WATCHED)
        put(states, LIKED)
        put(states, WANT_TO_WATCH)
        assert active(states) == {(FILM, "", WATCHED), (FILM, "", LIKED), (FILM, "", WANT_TO_WATCH)}
        put(states, DISLIKED, at=NOW + 1)
        assert (FILM, "", WATCHED) in active(states)
        assert (FILM, "", LIKED) not in active(states)

    def test_watched_is_per_episode_for_a_series(self, states):
        put(states, WATCHED, title=SHOW, video_id=f"{SHOW}:1:2", name="Show", type="series")
        put(states, WATCHED, title=SHOW, video_id=f"{SHOW}:1:3")
        assert active(states) == {(SHOW, f"{SHOW}:1:2", WATCHED), (SHOW, f"{SHOW}:1:3", WATCHED)}
        titles = states.titles("u")
        assert titles[0]["watched_episodes"] == [f"{SHOW}:1:3", f"{SHOW}:1:2"] or titles[0][
            "watched_episodes"
        ] == [f"{SHOW}:1:2", f"{SHOW}:1:3"]
        assert titles[0]["type"] == "series"

    @pytest.mark.parametrize(
        "kw",
        [
            {"title": "nope"},
            {"state": "loved"},
            {"state": LIKED, "video_id": f"{FILM}:1:1"},
            {"state": WATCHED, "video_id": "tt9999999:1:1"},
            {"state": WATCHED, "type": "series"},
            {"state": WATCHED, "type": "movie", "video_id": f"{FILM}:1:1"},
        ],
    )
    def test_a_meaningless_state_is_refused(self, states, kw):
        kw = {"title": FILM, "state": WATCHED, **kw}
        with pytest.raises(StateError):
            put(states, kw.pop("state"), **kw)

    def test_clearing_a_title_turns_every_state_off(self, states):
        put(states, WANT_TO_WATCH, title=SHOW, type="series")
        put(states, WATCHED, title=SHOW, video_id=f"{SHOW}:1:1")
        assert states.clear_title("u", SHOW, origin="web", at_ms=NOW + 5, now_ms=NOW + 6) == 2
        assert active(states) == set()
        assert states.titles("u") == []

    def test_users_do_not_see_each_other(self, states):
        put(states, LIKED)
        assert active(states, "other") == set()


class TestFeedAndConflicts:
    def test_the_feed_returns_changes_after_a_seq_with_removals(self, states):
        put(states, WANT_TO_WATCH, name="Shawshank", type="movie")
        first = states.snapshot("u")["seq"]
        put(states, WANT_TO_WATCH, False, at=NOW + 5)
        put(states, LIKED, at=NOW + 6)
        feed = states.changes("u", first)
        assert [(i["state"], i["on"]) for i in feed["items"]] == [
            (WANT_TO_WATCH, False),
            (LIKED, True),
        ]
        assert feed["items"][0]["name"] == "Shawshank"
        assert feed["seq"] > first
        assert states.changes("u", feed["seq"])["items"] == []

    def test_the_newest_change_wins_and_an_older_one_is_stale(self, states):
        put(states, LIKED, at=NOW + 100, origin="web")
        result = put(states, LIKED, False, at=NOW + 50, origin="tv")
        assert result.stale and not result.changed
        assert active(states) == {(FILM, "", LIKED)}
        assert put(states, LIKED, False, at=NOW + 200).changed
        assert active(states) == set()

    def test_a_late_older_dislike_cannot_override_a_newer_like(self, states):
        put(states, LIKED, at=NOW + 100)
        assert put(states, DISLIKED, at=NOW + 50).stale
        assert active(states) == {(FILM, "", LIKED)}

    def test_a_late_older_on_does_not_undo_a_newer_off(self, states):
        put(states, WATCHED, False, at=NOW + 100)
        assert put(states, WATCHED, True, at=NOW + 50).stale
        assert active(states) == set()

    def test_a_change_is_never_dated_far_ahead_of_the_server_clock(self, states):
        put(states, LIKED, at=NOW + 10**12)
        row = states.db.one("SELECT changed_ms FROM film_states")
        assert row["changed_ms"] <= NOW + 10_000 + 5 * 60_000

    def test_setting_the_same_value_again_is_no_change(self, states):
        assert put(states, LIKED).changed
        seq = states.top_seq("u")
        assert not put(states, LIKED, at=NOW + 1).changed
        assert states.top_seq("u") == seq


POSTER = "https://images.metahub.space/poster/small/tt0111161/img"


async def test_the_api_sets_reads_the_feed_and_clears(env):
    c = env.client
    r = await c.put(
        "/v1/films/states",
        json={
            "title_id": FILM,
            "state": "want_to_watch",
            "on": True,
            "type": "movie",
            "name": "Shawshank",
            "poster": POSTER,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["changed"] is True
    await c.put(
        "/v1/films/states", json={"title_id": FILM, "state": "liked", "on": True, "origin": "web"}
    )

    snapshot = (await c.get("/v1/films/states")).json()
    assert {(i["state"], i["origin"]) for i in snapshot["items"]} == {
        ("want_to_watch", "tv"),
        ("liked", "web"),
    }
    assert snapshot["items"][0]["name"] == "Shawshank" and snapshot["items"][0]["poster"] == POSTER

    await c.put("/v1/films/states", json={"title_id": FILM, "state": "liked", "on": False})
    feed = (await c.get("/v1/films/states", params={"since": snapshot["seq"]})).json()
    assert [(i["state"], i["on"]) for i in feed["items"]] == [("liked", False)]

    titles = (await c.get("/v1/films/states/titles")).json()["titles"]
    assert titles[0]["states"] == ["want_to_watch"] and titles[0]["name"] == "Shawshank"

    r = await c.delete(f"/v1/films/states/{FILM}", params={"origin": "web"})
    assert r.json()["cleared"] == 1
    assert (await c.get("/v1/films/states/titles")).json()["titles"] == []


async def test_the_api_refuses_bad_input_and_foreign_posters_are_not_kept(env):
    c = env.client
    for body in (
        {"title_id": "x", "state": "liked", "on": True},
        {"title_id": FILM, "state": "liked"},
        {"title_id": FILM, "state": "liked", "on": True, "origin": "stremio"},
        {"title_id": FILM, "state": "watched", "on": True, "type": "series"},
    ):
        assert (await c.put("/v1/films/states", json=body)).status_code == 400, body
    await c.put(
        "/v1/films/states",
        json={
            "title_id": FILM,
            "state": "liked",
            "on": True,
            "poster": "https://evil.example/p.jpg",
        },
    )
    assert (await c.get("/v1/films/states")).json()["items"][0]["poster"] == ""


async def test_the_api_needs_a_signed_in_user(env):
    import httpx

    anon = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    assert (await anon.get("/v1/films/states")).status_code in (401, 403)
    assert (await anon.put("/v1/films/states", json={})).status_code in (401, 403)
