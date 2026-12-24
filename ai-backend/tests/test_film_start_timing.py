"""The server side of a film's start, measured (UTB-1654).

The first seconds of a film on the TV are three asks of the backend — the account's subtitle prefs, the list of the stream's
subtitles, and one of them as WebVTT — and the owner's "a loading pause a few seconds into every episode" was read against them:
what each ask costs, what it asks the subtitles add-on for, and whether one ask holds the others. The add-on is a fake with a known
latency here, so the cache, the number of asks and the ordering are pinned and not the speed of a machine; the numbers of the DEVLOG
entry were taken against a loopback add-on (the list 17 ms cold and 2 ms warm, a file 26 ms cold, the add-on itself 0.6 ms, the
heaviest ask of the start — an episode's name — 125 ms).
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from tests.test_films import cues, public, srt
from utubot.films import FilmSubtitles

KEY = "imdb:tt0111161"
FILE = "The.Movie.1994.1080p.BluRay.x264-GROUP.mkv"
ITEMS = [
    {"id": "en-1", "url": "http://subs.test/1.srt", "lang": "eng", "subtitleFileName": FILE},
    {
        "id": "en-2",
        "url": "http://subs.test/2.srt",
        "lang": "eng",
        "subtitleFileName": "Movie.720p.WEB.srt",
    },
]
PARAMS = {"source_key": KEY, "file_name": FILE, "size": 123456}


class Addon:
    """The subtitles add-on: every call is counted and each one takes `latency` seconds, so a cache hit is a call that was not made."""

    def __init__(self, latency: float = 0.0):
        self.calls: list[str] = []
        self.latency = latency

    def transport(self):
        async def handler(request: httpx.Request):
            self.calls.append(str(request.url))
            if self.latency:
                await asyncio.sleep(self.latency)
            if request.url.path.startswith("/subtitles/"):
                return httpx.Response(200, json={"subtitles": ITEMS})
            return httpx.Response(200, content=srt(cues(3)))

        return httpx.MockTransport(handler)

    def lists(self):
        return [u for u in self.calls if "/subtitles/" in u]

    def files(self):
        return [u for u in self.calls if u.endswith(".srt")]


@pytest.fixture
def start_env(env):
    env.addon = Addon()
    env.svc.cuts.films = FilmSubtitles(env.cfg.films, env.addon.transport(), public)
    env.cfg.films.subtitles_url = "http://addon.test"
    env.cfg.films.download_hosts = ["subs.test"]

    async def get(path, **params):
        return await env.client.get(path, params=params)

    env.get = get
    env.params = PARAMS
    return env


async def test_a_release_asks_the_addon_once_and_the_next_play_of_it_asks_nothing(start_env):
    addon = start_env.addon

    await start_env.get("/v1/films/prefs/subtitles")
    assert addon.calls == [], (
        "the account's subtitle prefs are a row of the database, not an ask of the add-on"
    )

    first = await start_env.get("/v1/films/subtitles", **start_env.params)
    assert first.status_code == 200 and len(addon.lists()) == 1

    second = await start_env.get("/v1/films/subtitles", **start_env.params)
    assert second.json() == first.json() and len(addon.lists()) == 1, (
        "the list of a release is asked once"
    )

    await start_env.get("/v1/films/subtitles/en-1.vtt", **start_env.params)
    assert len(addon.lists()) == 1 and len(addon.files()) == 1, (
        "the file is downloaded once, the list is already kept"
    )

    again = await start_env.get("/v1/films/subtitles/en-1.vtt", **start_env.params)
    assert again.status_code == 200 and len(addon.files()) == 1, (
        "a play of a release whose subtitle is on the TV asks nothing"
    )


async def test_another_release_pays_again(start_env):
    await start_env.get("/v1/films/subtitles", **start_env.params)
    other = {**start_env.params, "file_name": "Another.Movie.1080p.mkv"}

    await start_env.get("/v1/films/subtitles", **other)

    assert len(start_env.addon.lists()) == 2, "the cache is per release: a new stream is a new ask"


async def test_the_warm_list_skips_the_addon_and_is_the_faster_one(start_env):
    start_env.addon.latency = 0.05
    start = time.perf_counter()
    await start_env.get("/v1/films/subtitles", **start_env.params)
    cold = time.perf_counter() - start

    start = time.perf_counter()
    await start_env.get("/v1/films/subtitles", **start_env.params)
    warm = time.perf_counter() - start

    assert cold >= 0.05, "the cold list waits for the add-on"
    assert warm < cold / 2, (
        f"the warm list made no ask: {cold:.3f} s cold against {warm:.3f} s warm"
    )


async def test_the_addons_wait_does_not_hold_the_other_asks_of_the_start(start_env):
    start_env.addon.latency = 0.25
    order: list[str] = []

    async def watch(name, coro):
        await coro
        order.append(name)

    slow = asyncio.create_task(
        watch("list", start_env.get("/v1/films/subtitles", **start_env.params))
    )
    await asyncio.sleep(0.05)  # the ask is with the add-on by then
    await watch("prefs", start_env.get("/v1/films/prefs/subtitles"))
    await watch("cuts", start_env.get("/v1/videos/f0123456789/cuts"))
    await slow

    assert order == ["prefs", "cuts", "list"], (
        "the wait for the add-on is an await: the other asks of the start are answered in it"
    )


async def test_a_length_ask_downloads_every_listed_subtitle_and_only_it_does(start_env):
    start_env.addon.latency = 0.01

    await start_env.get("/v1/films/subtitles", **start_env.params)
    assert start_env.addon.files() == [], "the list alone downloads no file"

    timed = {**start_env.params, "duration_ms": 600_000}
    await start_env.get("/v1/films/subtitles", **timed)

    assert len(start_env.addon.files()) == len(ITEMS), (
        "a length is the only thing that makes every listed subtitle downloaded"
    )
