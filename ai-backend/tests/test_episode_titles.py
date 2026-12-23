"""Episode names: the meta add-on's `videos[]`, the server's cache, the routes."""

from __future__ import annotations

import httpx
import pytest

from tests.test_films import public
from utubot.db import Database
from utubot.episode_titles import EpisodeTitles, episode_name
from utubot.films import FilmRefused

TITLE = "tt0118480"
META_PATH = f"/meta/series/{TITLE}.json"
VIDEOS = [
    {"id": "tt0118480:1:21", "season": 1, "episode": 21, "name": "Shadow Play"},
    {"id": "tt0118480:1:22", "season": 1, "episode": 22, "title": "Within the Serpents Grasp"},
    {"id": "tt0118480:0:3", "season": 0, "episode": 3, "name": "Behind the Scenes"},
    {"id": "tt0118480:1:23", "season": 1, "episode": 23},
]


class Meta:
    def __init__(self, status=200, videos=VIDEOS):
        self.status = status
        self.videos = videos
        self.requests: list[str] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request.url.path)
            if self.status != 200:
                return httpx.Response(self.status)
            return httpx.Response(200, json={"meta": {"id": TITLE, "videos": self.videos}})

        return httpx.MockTransport(handler)


def titles(meta: Meta | None, db: Database | None = None, now=lambda: 1_800_000_000.0):
    database = db or Database(":memory:")
    transport = meta.transport() if meta else None
    return EpisodeTitles(database, "http://meta.test", 5.0, transport, public, now), database


def test_the_name_comes_from_the_series_videos():
    assert episode_name({"videos": VIDEOS}, 1, 22) == "Within the Serpents Grasp"
    assert episode_name({"videos": VIDEOS}, 0, 3) == "Behind the Scenes"


def test_a_missing_or_blank_name_is_empty():
    assert episode_name({"videos": VIDEOS}, 1, 23) == ""
    assert episode_name({"videos": VIDEOS}, 1, 99) == ""
    assert episode_name({}, 1, 1) == ""
    assert episode_name({"videos": ["junk", None]}, 1, 1) == ""


async def test_the_meta_is_read_once_then_the_name_is_stored():
    meta = Meta()
    found, db = titles(meta)

    assert await found.lookup(TITLE, 1, 22) == "Within the Serpents Grasp"
    assert await found.lookup(TITLE, 1, 22) == "Within the Serpents Grasp"
    assert meta.requests == [META_PATH]
    assert found.stored(TITLE, 1, 22) == "Within the Serpents Grasp"


async def test_an_episode_the_meta_does_not_name_is_empty_and_not_stored():
    found, _ = titles(Meta())

    assert await found.lookup(TITLE, 1, 23) == ""
    assert found.stored(TITLE, 1, 23) == ""


async def test_a_meta_service_failure_is_refused_for_the_tv_to_fall_back():
    found, _ = titles(Meta(status=503))

    with pytest.raises(FilmRefused) as caught:
        await found.lookup(TITLE, 1, 22)
    assert caught.value.reason == "service"


async def test_a_stored_name_needs_no_call():
    meta = Meta(status=503)
    found, _ = titles(meta)
    found.remember(TITLE, 1, 22, "  Within   the Serpents Grasp ")

    assert await found.lookup(TITLE, 1, 22) == "Within the Serpents Grasp"
    assert meta.requests == []


def test_remember_trims_caps_and_ignores_empty():
    found, _ = titles(None)

    assert found.remember(TITLE, 1, 22, "   ") == ""
    assert found.remember(TITLE, 1, 22, "A" * 500) == "A" * 200
    assert found.stored(TITLE, 1, 22) == "A" * 200


def test_remember_replaces_the_name_of_the_same_episode():
    found, _ = titles(None)
    found.remember(TITLE, 1, 22, "First")
    found.remember(TITLE, 1, 22, "Second")

    assert found.stored(TITLE, 1, 22) == "Second"
    assert found.stored(TITLE, 1, 21) == ""


async def test_the_route_answers_from_the_meta_and_the_tv_can_push_a_name(env):
    meta = Meta()
    env.svc.episode_titles = EpisodeTitles(
        env.svc.db, "http://meta.test", 5.0, meta.transport(), public
    )

    got = await env.client.get(
        "/v1/films/episode-title", params={"imdb": TITLE, "season": 1, "episode": 22}
    )
    assert got.status_code == 200 and got.json() == {"name": "Within the Serpents Grasp"}

    pushed = await env.client.post(
        "/v1/films/episode-title",
        json={"imdb": TITLE, "season": 1, "episode": 24, "name": "  Heroes  "},
    )
    assert pushed.status_code == 200 and pushed.json() == {"name": "Heroes"}
    again = await env.client.get(
        "/v1/films/episode-title", params={"imdb": TITLE, "season": 1, "episode": 24}
    )
    assert again.json() == {"name": "Heroes"}
    assert meta.requests == [META_PATH]


async def test_the_route_refuses_a_bad_id_and_answers_a_service_failure_as_502(env):
    env.svc.episode_titles = EpisodeTitles(
        env.svc.db, "http://meta.test", 5.0, Meta(status=500).transport(), public
    )

    bad = await env.client.get(
        "/v1/films/episode-title", params={"imdb": "x; rm", "season": 1, "episode": 2}
    )
    assert bad.status_code == 400
    down = await env.client.get(
        "/v1/films/episode-title", params={"imdb": TITLE, "season": 1, "episode": 2}
    )
    assert down.status_code == 502
    push = await env.client.post(
        "/v1/films/episode-title", json={"imdb": TITLE, "season": 1, "episode": 0, "name": "x"}
    )
    assert push.status_code == 400


async def test_the_routes_need_a_signed_in_user(env):
    from tests.test_voice_api import anon_client

    anon = anon_client(env)
    assert (
        await anon.get("/v1/films/episode-title", params={"imdb": TITLE, "season": 1, "episode": 2})
    ).status_code == 401
    assert (
        await anon.post(
            "/v1/films/episode-title", json={"imdb": TITLE, "season": 1, "episode": 2, "name": "x"}
        )
    ).status_code == 401


async def test_a_name_missing_from_the_meta_is_found_once_the_tv_pushes_it(env):
    env.svc.episode_titles = EpisodeTitles(
        env.svc.db, "http://meta.test", 5.0, Meta().transport(), public
    )

    before = await env.client.get(
        "/v1/films/episode-title", params={"imdb": TITLE, "season": 1, "episode": 23}
    )
    assert before.json() == {"name": ""}
    pushed = await env.client.post(
        "/v1/films/episode-title", json={"imdb": TITLE, "season": 1, "episode": 23, "name": "Pain"}
    )
    assert pushed.json() == {"name": "Pain"}
    after = await env.client.get(
        "/v1/films/episode-title", params={"imdb": TITLE, "season": 1, "episode": 23}
    )
    assert after.json() == {"name": "Pain"}
