"""Watch it on a film: the server downloads the release the TV names, looks at its frames."""

from __future__ import annotations

import asyncio
import functools
import http.server
import json
import logging
import threading
import time
from pathlib import Path

import pytest

from tests.synth_video import ffmpeg_available, make_video
from tests.test_cuts_film import FID, Addon, film_params, post_film
from tests.test_cuts_watched import wait_ready
from tests.test_films import cues, public, srt
from utubot.config import LLMTask
from utubot.films import FilmSubtitles
from utubot.watch import watched_deps_installed
from utubot.watch.film import cache_dir, cached_file, clean_cache, download_film

pytestmark = pytest.mark.skipif(
    not watched_deps_installed() or not ffmpeg_available(), reason="ffmpeg and Pillow are required"
)

SECRET = "RDKEY0123456789SECRET"
FILM_DURATION_MS = 60_000
FILM_CUES = 48
PRESET = "cut-highlights-5"


class FileServer:
    """A stub Real-Debrid host: one small file, counted requests, optional failure."""

    def __init__(self, directory: Path, name: str):
        self.hits = 0
        self.status = 200
        owner = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                owner.hits += 1
                if owner.status != 200:
                    self.send_error(owner.status)
                    return
                super().do_GET()

            def log_message(self, *args):
                pass

        handler = functools.partial(Handler, directory=str(directory))
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.name = name

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_port}/{self.name}?key={SECRET}"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
async def watch_env(env, tmp_path):
    env.cfg.llm.cuts = LLMTask(model="cutmodel")
    env.cfg.llm.cuts_vision = LLMTask(model="visionmodel")
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.cfg.cuts.watched.describe_timeout_s = 20.0
    env.cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    env.addon = Addon()
    env.addon.files["/a.srt"] = srt(
        [(s, e, t + ".") for s, e, t in cues(FILM_CUES, every=1.2, length=1.0, start=1.0)]
    )
    env.svc.cuts.films = FilmSubtitles(env.cfg.films, env.addon.transport(), public)
    env.cfg.films.subtitles_url = "http://addon.test"
    env.llm.cut_answer = {
        "parts": [{"from": 1, "to": 4, "label": "The start"}],
        "summary": "s",
        "kept_s": 20,
    }
    served = tmp_path / "served"
    video = make_video(served)
    env.server = FileServer(served, video.name)
    yield env
    env.server.close()


def params():
    return film_params(duration_ms=FILM_DURATION_MS)


async def post_watch(env, url=None, **extra):
    body = {"preset": PRESET, "mode": "watched", "stream_url": url or env.server.url, **extra}
    return await post_film(env, params=params(), **body)


class TestWatchIt:
    async def test_a_film_cut_is_built_from_frames_of_the_downloaded_release(self, watch_env):
        r = await post_watch(watch_env)
        assert r.status_code == 200, r.text
        doc = await wait_ready(watch_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        cut = doc["cut"]
        assert cut["mode"] == "watched" and cut["video_id"] == FID
        assert cut["source"]["kind"] == "film"
        assert cut["watched"]["model"] == "visionmodel"
        calls = watch_env.llm.describe_calls
        assert calls and calls[0]["model"] == "visionmodel"
        assert calls[0]["images"][0].startswith("data:image/jpeg;base64,")
        assert watch_env.server.hits == 1
        job = (await watch_env.client.get(f"/v1/jobs/{doc['job_id']}")).json()
        stages = {event["stage"] for event in job["events"]}
        assert {"transcript", "video", "grids", "describing", "model", "checking"} <= stages
        # pictures reach only the vision alias; the editor call is text on the cut alias
        with_images = [c for c in watch_env.llm.calls if "data:image" in json.dumps(c)]
        assert with_images and {c["model"] for c in with_images} == {"visionmodel"}
        text_only = [c for c in watch_env.llm.calls if "data:image" not in json.dumps(c)]
        assert text_only and {c["model"] for c in text_only} == {"cutmodel"}

    async def test_the_stream_address_never_reaches_a_log_event_or_row(self, watch_env, caplog):
        caplog.set_level(logging.DEBUG)
        r = await post_watch(watch_env)
        doc = await wait_ready(watch_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert SECRET not in caplog.text
        assert SECRET not in json.dumps(doc)
        for table in ("cut_requests", "job_events", "jobs", "cuts", "video_meta"):
            for row in watch_env.svc.db.all(f"SELECT * FROM {table}"):
                assert SECRET not in json.dumps(dict(row), default=str), table
        assert watch_env.svc.cuts.film_stream(doc["id"]) is None

    async def test_another_preset_of_the_same_film_reuses_the_download(self, watch_env):
        first = await post_watch(watch_env)
        await wait_ready(watch_env, first.json()["request_id"])
        second = await post_film(
            watch_env,
            params=params(),
            preset=PRESET,
            rebuild=True,
            mode="watched",
            stream_url=watch_env.server.url,
        )
        doc = await wait_ready(watch_env, second.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert watch_env.server.hits == 1
        assert cached_file(watch_env.cfg, FID).is_file()

    async def test_without_the_stream_the_request_is_refused_in_plain_words(self, watch_env):
        r = await post_film(watch_env, params=params(), preset=PRESET, mode="watched")
        assert r.status_code == 409
        assert "stream" in r.json()["error"]

    async def test_quick_is_unchanged_and_sends_nothing_to_the_stream_host(self, watch_env):
        r = await post_film(
            watch_env, params=params(), preset=PRESET, stream_url=watch_env.server.url
        )
        doc = await wait_ready(watch_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert doc["cut"]["mode"] == "quick"
        assert watch_env.server.hits == 0
        assert not watch_env.llm.describe_calls

    async def test_the_mode_list_offers_watch_it_for_a_film(self, watch_env):
        state = (await watch_env.client.get(f"/v1/videos/{FID}/cuts", params=params())).json()
        watched = next(m for m in state["modes"] if m["id"] == "watched")
        assert watched["available"] is True
        assert watched["label"].startswith("Watch it")
        assert state["default_mode"] == "quick"

    async def test_a_failing_host_fails_the_cut_without_the_address(self, watch_env):
        watch_env.server.status = 404
        r = await post_watch(watch_env)
        doc = await wait_ready(watch_env, r.json()["request_id"])
        assert doc["state"] == "failed"
        assert "download" in doc["error"] and SECRET not in doc["error"]
        assert not cached_file(watch_env.cfg, FID).exists()

    async def test_a_private_address_is_refused_unless_the_host_is_allowed(self, watch_env):
        watch_env.cfg.cuts.watched.film_stream_hosts = []
        r = await post_watch(watch_env)
        doc = await wait_ready(watch_env, r.json()["request_id"])
        assert doc["state"] == "failed"
        assert SECRET not in doc["error"] and watch_env.server.hits == 0

    async def test_a_film_longer_than_the_limit_is_refused(self, watch_env):
        watch_env.cfg.cuts.watched.film_max_minutes = 1
        r = await post_film(
            watch_env,
            params=film_params(duration_ms=70_000),
            preset=PRESET,
            mode="watched",
            stream_url=watch_env.server.url,
        )
        doc = await wait_ready(watch_env, r.json()["request_id"])
        assert doc["state"] == "failed" and "longer" in doc["error"]

    async def test_the_card_says_how_far_the_download_and_the_analysis_are(self, watch_env):
        cuts = watch_env.svc.cuts
        watched = watch_env.cfg.cuts.watched
        assert cuts._stage_share("video", watched.progress_weight_video / 2) == 0.5
        done = watched.progress_weight_video + watched.progress_weight_grids
        half = done + watched.progress_weight_describing / 2
        assert cuts._stage_share("describing", half) == 0.5
        assert cuts._stage_share("grids", 0.1) is None


class TestFilmCache:
    async def test_progress_follows_the_download(self, watch_env, tmp_path):
        seen: list[float] = []
        entry = await download_film(
            watch_env.cfg, "fabcdef0123", watch_env.server.url, 0, seen.append
        )
        assert seen[-1] == 1.0 and seen == sorted(seen)
        assert Path(entry["film_file"]).is_file() and entry["size"] > 0

    async def test_the_cache_keeps_to_its_byte_cap_and_age(self, watch_env):
        cfg = watch_env.cfg
        directory = cache_dir(cfg)
        directory.mkdir(parents=True, exist_ok=True)
        now = time.time()
        for index, age in enumerate((300, 200, 100)):
            path = directory / f"f{index}.film"
            path.write_bytes(b"x" * 1000)
            import os

            os.utime(path, (now - age, now - age))
        old = directory / "old.film"
        old.write_bytes(b"x")
        stale = now - cfg.cuts.watched.film_cache_hours * 3600 - 10
        os.utime(old, (stale, stale))
        cfg.cuts.watched.film_cache_bytes = 2500
        clean_cache(cfg)
        names = sorted(p.name for p in directory.iterdir())
        assert names == ["f1.film", "f2.film"]
        await asyncio.sleep(0)
