"""What comes next in the screen state: the episode after the one on screen, derived from the kept episode list."""

from __future__ import annotations

import json

import pytest

from tests.test_voice_api import as_device, pair_device
from utubot.screen_next import next_episode

IMDB = "tt0204993"
TITLE = f"imdb:{IMDB}"


def film_state(season, episode, film_id=TITLE):
    film = {"id": film_id, "name": "A series"}
    if season is not None:
        film["season"] = season
    if episode is not None:
        film["episode"] = episode
    return {"screen": "film", "film": film}


@pytest.fixture
def series(env):
    """The env with a two-season episode list kept for `IMDB`."""
    for season, episode in ((1, 1), (1, 2), (1, 3), (2, 1), (2, 2)):
        env.svc.db.execute(
            "INSERT INTO film_episodes(title_id,season,episode,name) VALUES(?,?,?,?)",
            [IMDB, season, episode, f"S{season}E{episode}"],
        )
    return env


def test_a_mid_season_episode_gives_the_next_number(series):
    assert next_episode(series.svc.db, film_state(1, 2)) == {"season": 1, "episode": 3}


def test_the_last_episode_of_a_season_gives_the_first_of_the_next_when_the_list_has_it(series):
    assert next_episode(series.svc.db, film_state(1, 3)) == {"season": 2, "episode": 1}


def test_the_last_episode_of_all_gives_none(series):
    assert next_episode(series.svc.db, film_state(2, 2)) is None


def test_a_film_without_a_season_gives_none(series):
    assert next_episode(series.svc.db, film_state(None, 2)) is None


def test_an_unknown_title_an_unknown_episode_and_another_screen_give_none(series):
    assert next_episode(series.svc.db, film_state(1, 2, "imdb:tt9999999")) is None
    assert next_episode(series.svc.db, film_state(3, 1)) is None
    assert next_episode(series.svc.db, {"screen": "player", "video_id": "abcdefghijk"}) is None


async def test_a_stored_next_from_the_tv_is_returned_as_it_is_and_not_replaced(series):
    _, token = await pair_device(series, "Den TV")
    client = as_device(series, token)
    stored = {"video_id": "zzzzzzzzzzz", "title": "The one after"}
    resp = await client.post("/v1/device/screen", json={**film_state(1, 2), "next": stored})
    assert resp.status_code == 204
    read = (await series.client.get("/v1/me/screen")).json()
    assert read["state"]["next"] == stored


async def test_the_reply_carries_the_derived_next_and_the_stored_row_does_not(series):
    device_id, token = await pair_device(series, "Den TV")
    client = as_device(series, token)
    assert (await client.post("/v1/device/screen", json=film_state(1, 2))).status_code == 204
    read = (await series.client.get("/v1/me/screen")).json()
    assert read["state"]["next"] == {"season": 1, "episode": 3}
    row = series.svc.db.one("SELECT body FROM screen_state WHERE device_id=?", [device_id])
    assert "next" not in json.loads(row["body"])
