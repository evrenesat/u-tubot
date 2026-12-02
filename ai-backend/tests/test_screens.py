"""What the TV shows: the screen state, the frame of it and the durable asks about it (issue #425, part A).

Nothing here reaches YouTube or ffmpeg for real: the stream lookup and the frame grab are replaced by fakes.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tests.test_voice_api import anon_client, as_device, pair_device
from utubot import screens
from utubot.screens import ScreenRefused, validate_state

JPEG = b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9"
PLAYER = {
    "screen": "player",
    "title": "A video",
    "video_id": "abcdefghijk",
    "position_s": 73.4,
    "duration_s": 600,
    "paused": False,
    "focused": {
        "video_id": "abcdefghijk",
        "title": "A video",
        "thumbnail": "https://i.ytimg.com/vi/x/mq.jpg",
    },
    "visible": [{"video_id": "abcdefghijk", "title": "A video"}],
    "at": 1700000000,
}


REAL_SCRATCH_DIR = screens.film_scratch_dir


async def tv(env, name="Den TV"):
    device_id, token = await pair_device(env, name)
    return device_id, as_device(env, token)


class Grabs:
    """Stands in for ffmpeg's frame grab and yt-dlp's stream lookup; counts the calls."""

    def __init__(self, monkeypatch):
        self.frames: list[tuple[str, float]] = []
        self.streams: list[str] = []
        self.local: list[bool] = []
        monkeypatch.setattr(screens, "grab_frame", self.grab)
        monkeypatch.setattr(screens, "youtube_stream", self.stream)

    def grab(self, source, position_s, width, timeout_s, *, local=False, headers=None):
        self.frames.append((source, position_s))
        self.local.append(local)
        return JPEG

    def stream(self, cfg, video_id):
        self.streams.append(video_id)
        return screens.StreamSource("https://stream.example/video.mp4", {})


@pytest.fixture(autouse=True)
def film_scratch(monkeypatch, tmp_path):
    scratch = tmp_path / "films"
    monkeypatch.setattr(screens, "film_scratch_dir", lambda cfg: scratch)
    return scratch


@pytest.fixture
def grabs(monkeypatch):
    return Grabs(monkeypatch)


# ---- validation -----------------------------------------------------------------------------


def test_state_keeps_known_fields_and_refuses_bad_ones():
    state = validate_state({**PLAYER, "unknown": 1})
    assert "unknown" not in state and state["screen"] == "player"
    with pytest.raises(ScreenRefused):
        validate_state({"screen": "nowhere"})
    with pytest.raises(ScreenRefused):
        validate_state({"screen": "player", "video_id": "short"})
    with pytest.raises(ScreenRefused):
        validate_state({"screen": "browse", "visible": [{}] * 31})
    with pytest.raises(ScreenRefused):
        validate_state({"screen": "player", "position_s": -1})


# ---- device state and auth ------------------------------------------------------------------


async def test_a_tv_posts_its_screen_and_the_user_reads_it_with_a_long_poll(env):
    device_id, client = await tv(env)
    assert (await client.post("/v1/device/screen", json=PLAYER)).status_code == 204
    read = (await env.client.get("/v1/me/screen")).json()
    assert read["device"] == device_id and read["rev"] == 1 and read["state"]["title"] == "A video"
    assert read["age_s"] >= 0
    # the same rev is held until the wait ends, and the wait ends with nothing new
    started = time.monotonic()
    held = (await env.client.get("/v1/me/screen", params={"have": 1, "wait_ms": 300})).json()
    assert held["rev"] == 1 and time.monotonic() - started >= 0.25


async def test_the_long_poll_wakes_when_the_tv_reports(env):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)

    async def report_later():
        await asyncio.sleep(0.3)
        await client.post("/v1/device/screen", json={**PLAYER, "title": "Next"})

    started = time.monotonic()
    waiting = asyncio.create_task(
        env.client.get("/v1/me/screen", params={"have": 1, "wait_ms": 10000})
    )
    await report_later()
    answer = (await waiting).json()
    assert answer["rev"] == 2 and answer["state"]["title"] == "Next"
    assert time.monotonic() - started < 5


async def test_nothing_reported_answers_a_null_state(env):
    assert (await env.client.get("/v1/me/screen")).json() == {"state": None}


async def test_the_device_param_picks_a_tv_and_only_the_owners_own(env):
    first, first_client = await tv(env, "Den TV")
    second, second_client = await tv(env, "Bed TV")
    await first_client.post("/v1/device/screen", json={**PLAYER, "title": "Den"})
    await second_client.post("/v1/device/screen", json={**PLAYER, "title": "Bed"})
    assert (await env.client.get("/v1/me/screen", params={"device": first})).json()["state"][
        "title"
    ] == "Den"
    assert (await env.client.get("/v1/me/screen")).json()["state"]["title"] == "Bed"
    assert (await env.client.get("/v1/me/screen", params={"device": "nope"})).status_code == 404


async def test_device_token_is_required_to_post_and_the_user_token_is_not_a_device(env):
    assert (await env.client.post("/v1/device/screen", json=PLAYER)).status_code == 400
    assert (await anon_client(env).post("/v1/device/screen", json=PLAYER)).status_code == 401
    assert (await anon_client(env).get("/v1/me/screen")).status_code == 401


async def test_a_tv_state_is_limited_in_size(env):
    _, client = await tv(env)
    env.cfg.screens.max_state_bytes = 1024
    big = {"screen": "browse", "query": "x" * 900, "visible": [{"video_id": None, "title": "t"}]}
    big["title"] = "y" * 600
    assert (await client.post("/v1/device/screen", json=big)).status_code == 413
    assert (await client.post("/v1/device/screen", json={"screen": "browse"})).status_code == 204


async def test_history_keeps_full_rows_per_device(env):
    device_id, client = await tv(env)
    for n in range(5):
        await client.post("/v1/device/screen", json={"screen": "browse", "query": str(n)})
    history = env.svc.screens.history(device_id, 10)
    assert [h["state"]["query"] for h in history] == ["4", "3", "2", "1", "0"]
    assert env.svc.db.one("SELECT COUNT(*) n FROM screen_state")["n"] == 1


# ---- frame ----------------------------------------------------------------------------------


async def test_a_frame_of_the_player_is_grabbed_at_the_position(env, grabs):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    resp = await env.client.get("/v1/me/screen/frame")
    assert resp.status_code == 200 and resp.content == JPEG
    assert resp.headers["content-type"] == "image/jpeg"
    assert resp.headers["cache-control"] == "max-age=5"
    assert grabs.streams == ["abcdefghijk"]
    assert grabs.frames == [("https://stream.example/video.mp4", 70.0)]


async def test_frames_of_the_same_position_come_from_the_cache(env, grabs):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    await env.client.get("/v1/me/screen/frame")
    await client.post("/v1/device/screen", json={**PLAYER, "position_s": 71.0})
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert len(grabs.frames) == 1 and len(grabs.streams) == 1


async def test_the_frame_cache_is_least_recently_used_within_its_size(env, grabs):
    store = env.svc.screen_frames.cache
    store.max_bytes = 2 * len(JPEG) + 1
    store.put("a", JPEG)
    store.put("b", JPEG)
    assert store.get("a") == JPEG
    store.put("c", JPEG)
    assert store.get("b") is None and store.get("a") == JPEG and store.get("c") == JPEG


class FakeStream:
    def __init__(self, body=b"film-bytes", status=200, kind="video/mp4"):
        self.status_code = status
        self.headers = {"content-type": kind}
        self.body = body

    async def aiter_bytes(self, size=None):
        for i in range(0, len(self.body), 4):
            yield self.body[i : i + 4]


def fake_guarded(monkeypatch, stream, calls):
    class Ctx:
        def __init__(self, url, **kwargs):
            calls.append((url, kwargs))

        async def __aenter__(self):
            return stream

        async def __aexit__(self, *exc):
            return None

    monkeypatch.setattr(screens, "guarded_get", Ctx)


FILM = {
    "screen": "film",
    "film": {"id": "f1", "name": "A film", "stream_url": "http://127.0.0.1/a.mp4"},
    "position_s": 12,
}


async def test_a_film_frame_is_grabbed_from_a_local_copy_fetched_by_the_guarded_client(
    env, grabs, monkeypatch
):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=FILM)
    env.cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    calls = []
    fake_guarded(monkeypatch, FakeStream(), calls)
    resp = await env.client.get("/v1/me/screen/frame")
    assert resp.status_code == 200 and resp.content == JPEG
    assert calls[0][0] == "http://127.0.0.1/a.mp4"
    assert calls[0][1]["allow_hosts"] == ["127.0.0.1"]
    source, position = grabs.frames[0]
    assert source != "http://127.0.0.1/a.mp4" and "films" in source
    assert position == 10.0 and grabs.local == [True] and grabs.streams == []


async def test_a_film_download_is_bounded(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=FILM)
    env.cfg.screens.frame_film_max_bytes = 6
    fake_guarded(monkeypatch, FakeStream(b"0123456789"), [])
    sizes = []

    def grab(source, position_s, width, timeout_s, *, local=False):
        sizes.append(len(open(source, "rb").read()))
        return JPEG

    monkeypatch.setattr(screens, "grab_frame", grab)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert sizes == [6]


@pytest.mark.parametrize(
    "stream",
    [
        FakeStream(b"#EXTM3U\n#EXT-X-VERSION:3\n", kind="video/mp4"),
        FakeStream(b"<MPD></MPD>", kind="video/mp4"),
        FakeStream(b"x", kind="application/vnd.apple.mpegurl"),
        FakeStream(b"x", kind="application/dash+xml"),
        FakeStream(b"x", status=404),
    ],
)
async def test_a_playlist_or_failed_film_is_refused(env, grabs, monkeypatch, stream):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=FILM)
    fake_guarded(monkeypatch, stream, [])
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 404
    assert grabs.frames == []


async def test_a_playlist_address_is_refused_before_any_fetch(env, grabs, monkeypatch):
    _, client = await tv(env)
    film = {"screen": "film", "film": {"id": "f", "stream_url": "http://127.0.0.1/a.M3U8?x=1"}}
    await client.post("/v1/device/screen", json=film)
    calls = []
    fake_guarded(monkeypatch, FakeStream(), calls)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 404
    assert calls == [] and grabs.frames == []


async def test_a_film_whose_guarded_fetch_is_rejected_is_refused(env, grabs, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=FILM)

    class Reject:
        def __init__(self, url, **kwargs):
            pass

        async def __aenter__(self):
            raise screens.UrlRejected("redirect to a private address")

        async def __aexit__(self, *exc):
            return None

    monkeypatch.setattr(screens, "guarded_get", Reject)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 404
    assert grabs.frames == []


def test_ffmpeg_gets_a_protocol_whitelist(monkeypatch):
    seen = []
    monkeypatch.setattr(screens.ffmpeg, "run", lambda args, **kw: seen.append(args))
    for local, expected in ((True, "file"), (False, screens.REMOTE_PROTOCOLS)):
        with pytest.raises(screens.FrameUnavailable):
            screens.grab_frame("src", 1.0, 320, 5.0, local=local)
        args = seen[-1]
        assert args[args.index("-protocol_whitelist") + 1] == expected
        assert args.index("-protocol_whitelist") < args.index("-i")
        assert ("-format_whitelist" in args) is local
        if local:
            assert args[args.index("-format_whitelist") + 1] == "mov,matroska,mpegts,avi"
            assert args.index("-format_whitelist") < args.index("-i")
    assert "file" not in screens.REMOTE_PROTOCOLS.split(",")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_a_dash_manifest_naming_a_local_file_is_refused_by_ffmpeg(tmp_path):
    media = tmp_path / "a.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=d=2:s=160x90:r=10",
            "-pix_fmt",
            "yuv420p",
            str(media),
        ],
        check=True,
    )
    manifest = tmp_path / "m.mpd"
    manifest.write_text(
        f"<!-- x --><MPD><Period><AdaptationSet><Representation><BaseURL>file://{media}"
        "</BaseURL></Representation></AdaptationSet></Period></MPD>"
    )
    assert screens.grab_frame(str(media), 0.0, 160, 30.0, local=True)
    with pytest.raises(screens.FrameUnavailable):
        screens.grab_frame(str(manifest), 0.0, 160, 30.0, local=True)


async def test_positions_of_one_film_share_one_downloaded_file(env, grabs, monkeypatch):
    _, client = await tv(env)
    env.cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    calls = []
    fake_guarded(monkeypatch, FakeStream(), calls)
    for position in (12, 40, 90):
        await client.post("/v1/device/screen", json={**FILM, "position_s": position})
        assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert len(calls) == 1 and len(grabs.frames) == 3
    assert len({source for source, _ in grabs.frames}) == 1


async def test_film_files_are_evicted_by_count_and_bytes_and_deleted(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", max_files=2, max_bytes=10)

    def writer(size):
        async def download(target):
            target.write_bytes(b"x" * size)

        return download

    for key in ("a", "b"):
        await files.fetch(key, writer(4))
        files.release(key)
    await files.fetch("c", writer(4))
    files.release("c")
    assert sorted(p.name for p in files.directory.iterdir()) == ["b.bin", "c.bin"]
    await files.fetch("d", writer(8))
    files.release("d")
    assert sorted(p.name for p in files.directory.iterdir()) == ["d.bin"]


async def test_a_film_file_in_use_is_not_evicted(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", max_files=1, max_bytes=100)

    async def download(target):
        target.write_bytes(b"x")

    held = await files.fetch("a", download)
    await files.fetch("b", download)
    assert held.exists()
    files.release("a")
    files.release("b")
    assert len(list(files.directory.iterdir())) == 1


async def test_a_failed_download_leaves_no_file(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", max_files=2, max_bytes=100)

    async def download(target):
        target.write_bytes(b"half")
        raise screens.FrameUnavailable("no")

    with pytest.raises(screens.FrameUnavailable):
        await files.fetch("a", download)
    assert list(files.directory.iterdir()) == []


def test_the_scratch_dir_is_swept_at_start(tmp_path):
    directory = tmp_path / "d"
    directory.mkdir()
    (directory / "old.bin").write_bytes(b"x")
    (directory / "old.bin.part").write_bytes(b"x")
    screens.FilmFiles(directory, 2, 100)
    assert list(directory.iterdir()) == []


async def test_the_download_holds_a_grab_slot(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=FILM)
    env.cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    frames = env.svc.screen_frames
    seen = {}

    async def download(source, target):
        seen["held"] = (
            frames._grabs.locked() or frames._grabs._value < env.cfg.screens.frame_max_concurrent
        )
        target.write_bytes(b"x")

    monkeypatch.setattr(frames, "_download_film", download)
    monkeypatch.setattr(screens, "grab_frame", lambda *a, **k: JPEG)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert seen == {"held": True}


async def test_a_slow_film_download_is_given_up_at_the_total_deadline(env, grabs, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=FILM)
    env.cfg.screens.frame_total_timeout_s = 0.2
    frames = env.svc.screen_frames

    async def drip(source, target):
        await asyncio.sleep(30)

    monkeypatch.setattr(frames, "_download_film", drip)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 404
    assert grabs.frames == [] and frames._inflight == {}
    assert list(frames.film_files.directory.iterdir()) == []


async def test_concurrent_misses_share_one_grab_and_grabs_are_capped(env, monkeypatch):
    import threading

    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    monkeypatch.setattr(
        screens,
        "youtube_stream",
        lambda cfg, vid: screens.StreamSource("https://s.example/v.mp4", {}),
    )
    lock = threading.Lock()
    state = {"runs": 0, "now": 0, "peak": 0}

    def grab(source, position_s, width, timeout_s, *, local=False):
        with lock:
            state["runs"] += 1
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
        time.sleep(0.2)
        with lock:
            state["now"] -= 1
        return JPEG

    monkeypatch.setattr(screens, "grab_frame", grab)
    replies = await asyncio.gather(*(env.client.get("/v1/me/screen/frame") for _ in range(4)))
    assert all(r.status_code == 200 for r in replies)
    assert state["runs"] == 1
    frames = env.svc.screen_frames
    state.update(runs=0, peak=0)
    keys = [f"k{i}" for i in range(5)]

    async def make():
        return await frames._grab("src", 0.0)

    await asyncio.gather(*(frames._shared(k, make) for k in keys))
    assert state["runs"] == 5 and state["peak"] <= env.cfg.screens.frame_max_concurrent


async def test_the_youtube_gate_is_held_only_for_the_stream_lookup(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    gate = env.svc.screen_frames.gate
    inside = {"gate": False}
    seen = {}
    real_run = gate.run

    async def run(fn, *args, **kwargs):
        inside["gate"] = True
        try:
            return await real_run(fn, *args, **kwargs)
        finally:
            inside["gate"] = False

    def stream(cfg, video_id):
        seen["lookup_in_gate"] = inside["gate"]
        return screens.StreamSource("https://s.example/v.mp4", {})

    def grab(source, position_s, width, timeout_s, *, local=False, headers=None):
        seen["grab_in_gate"] = inside["gate"]
        return JPEG

    monkeypatch.setattr(gate, "run", run)
    monkeypatch.setattr(screens, "youtube_stream", stream)
    monkeypatch.setattr(screens, "grab_frame", grab)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert seen == {"lookup_in_gate": True, "grab_in_gate": False}


async def test_a_film_on_a_private_host_is_refused_without_the_allow_list(env, grabs):
    _, client = await tv(env)
    film = {"screen": "film", "film": {"id": "f3", "stream_url": "http://10.0.0.5/c.mp4"}}
    await client.post("/v1/device/screen", json=film)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 404
    assert grabs.frames == []


async def test_a_card_without_a_video_has_no_frame_and_a_card_with_one_has_its_thumbnail(
    env, monkeypatch
):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 404

    async def fake_thumb(self, video_id):
        return JPEG

    monkeypatch.setattr(screens.ScreenFrames, "_thumbnail", fake_thumb)
    await client.post(
        "/v1/device/screen",
        json={"screen": "browse", "focused": {"video_id": "abcdefghijk", "title": "t"}},
    )
    assert (await env.client.get("/v1/me/screen/frame")).content == JPEG


async def test_a_frame_needs_a_user_token(env):
    assert (await anon_client(env).get("/v1/me/screen/frame")).status_code == 401


# ---- asks -----------------------------------------------------------------------------------


async def wait_for_status(env, ask_id, *states, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        row = (await env.client.get(f"/v1/me/screen/asks/{ask_id}")).json()
        if row["status"] in states:
            return row
        await asyncio.sleep(0.05)
    raise AssertionError(f"ask never reached {states}: {row}")


async def test_an_ask_about_a_video_goes_queued_then_done(env, grabs, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    seen = []

    async def answer(policy, video_id, question, meta, wait_ms, *, user=None):
        seen.append(question)
        return {"status": "ready", "answer": "A bridge at 1:13.", "transcript_status": "ok"}

    monkeypatch.setattr(env.svc.content, "ask", answer)
    accepted = await env.client.post("/v1/me/screen/ask", json={"question": "Where is this?"})
    assert accepted.status_code == 202
    assert accepted.json()["status"] == "queued"
    done = await wait_for_status(env, accepted.json()["id"], "done", "failed")
    assert done["status"] == "done" and done["answer"].startswith("A bridge at 1:13.")
    assert done["frame_url"].startswith("/v1/me/screen/frame?device=")
    assert f"[Frame]({done['frame_url']})" in done["answer"]
    assert "1:13" in seen[0] and "A video" in seen[0]


async def test_an_empty_question_asks_what_am_i_seeing(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "settings", "title": "Settings"})
    prompts = []

    async def chat(task, messages, **kwargs):
        prompts.append(messages[-1]["content"])
        return "A settings page."

    monkeypatch.setattr(env.llm, "chat", chat, raising=False)
    monkeypatch.setattr(env.svc.screen_asks.llm, "chat", chat)
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": ""})).json()["id"]
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["status"] == "done" and done["answer"] == "A settings page."
    assert screens.WHAT_IS_ON_SCREEN in prompts[0]


async def test_a_screen_without_a_video_is_answered_with_the_summary_model(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "search", "query": "jazz"})
    calls = []

    async def chat(task, messages, **kwargs):
        calls.append((task, messages[-1]["content"], kwargs.get("model")))
        return "Results for jazz."

    monkeypatch.setattr(env.svc.screen_asks.llm, "chat", chat)
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": "what?"})).json()["id"]
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["answer"] == "Results for jazz."
    assert '"query": "jazz"' in calls[0][1]
    assert calls[0][0] is env.cfg.llm.summary


async def test_a_failed_answer_is_recorded_with_a_safe_error(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})

    async def boom(task, messages, **kwargs):
        raise RuntimeError("https://secret.example/token=abc")

    monkeypatch.setattr(env.svc.screen_asks.llm, "chat", boom)
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": "q"})).json()["id"]
    failed = await wait_for_status(env, ask_id, "done", "failed")
    assert failed["status"] == "failed" and failed["error"] == screens.ASK_FAILED_TEXT
    assert "secret.example" not in json.dumps(failed)


async def test_an_ask_that_takes_too_long_fails(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})
    env.cfg.screens.ask_timeout_s = 0.2

    async def slow(task, messages, **kwargs):
        await asyncio.sleep(5)
        return "late"

    monkeypatch.setattr(env.svc.screen_asks.llm, "chat", slow)
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": "q"})).json()["id"]
    failed = await wait_for_status(env, ask_id, "done", "failed", seconds=5)
    assert failed["status"] == "failed" and failed["error"] == screens.ASK_TOO_LONG


async def test_the_state_is_stored_with_the_ask_before_any_work(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse", "query": "before"})

    async def hold(self, ask_id):
        return None

    monkeypatch.setattr(env.svc.screen_asks, "run_one", hold.__get__(env.svc.screen_asks))
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": "q"})).json()["id"]
    await client.post("/v1/device/screen", json={"screen": "browse", "query": "after"})
    row = env.svc.db.one("SELECT screen, status FROM screen_asks WHERE id=?", [int(ask_id)])
    assert row["status"] == "queued" and json.loads(row["screen"])["query"] == "before"


async def test_asks_are_listed_newest_first_with_a_cursor(env):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})
    ids = [
        (await env.client.post("/v1/me/screen/ask", json={"question": f"q{n}"})).json()["id"]
        for n in range(3)
    ]
    listed = (await env.client.get("/v1/me/screen/asks", params={"limit": 2})).json()["asks"]
    assert [a["id"] for a in listed] == [ids[2], ids[1]]
    more = (await env.client.get("/v1/me/screen/asks", params={"after": ids[1]})).json()["asks"]
    assert [a["id"] for a in more] == [ids[0]]
    assert (await env.client.get(f"/v1/me/screen/asks/{ids[0]}")).json()["question"] == "q0"
    assert (await env.client.get("/v1/me/screen/asks/999")).status_code == 404


async def test_another_user_cannot_read_an_ask(env):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})
    ask_id = (await env.client.post("/v1/me/screen/ask", json={"question": "q"})).json()["id"]
    from tests.conftest import OTHER_TOKEN

    other = anon_client(env)
    other.headers["Authorization"] = f"Bearer {OTHER_TOKEN}"
    assert (await other.get(f"/v1/me/screen/asks/{ask_id}")).status_code == 404


async def test_an_ask_is_refused_when_too_long_or_when_no_tv_reported(env):
    assert (await env.client.post("/v1/me/screen/ask", json={"question": "q"})).status_code == 404
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})
    env.cfg.screens.ask_max_question_chars = 5
    assert (
        await env.client.post("/v1/me/screen/ask", json={"question": "far too long"})
    ).status_code == 400


async def test_asks_still_working_at_a_restart_are_queued_again(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})
    svc = env.svc

    async def hold(ask_id):
        return None

    monkeypatch.setattr(svc.screen_asks, "run_one", hold)
    ask_id = int((await env.client.post("/v1/me/screen/ask", json={"question": "q"})).json()["id"])
    svc.db.execute("UPDATE screen_asks SET status='working', updated_at=0 WHERE id=?", [ask_id])
    svc.db.execute(
        "INSERT INTO screen_asks(user,device_id,question,status,screen,created_at,updated_at)"
        " VALUES('owner','d','fresh','working','{}',?,?)",
        [time.time(), time.time()],
    )
    assert svc.screen_asks.requeue_stale() == 2
    assert svc.db.one("SELECT status FROM screen_asks WHERE id=?", [ask_id])["status"] == "queued"
    assert svc.db.one("SELECT status FROM screen_asks WHERE question='fresh'")["status"] == "queued"

    monkeypatch.undo()
    monkeypatch.setattr(svc.screen_asks.llm, "chat", _chat("Answered after restart."))
    await svc.screen_asks.stop()
    svc.screen_asks.start()
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["status"] == "done" and done["answer"].startswith("Answered after restart.")


def _chat(text):
    async def chat(task, messages, **kwargs):
        return text

    return chat


async def test_the_one_done_when_path(env, grabs, monkeypatch):
    """Post a state as a device, read it as the owner with a long poll, get a frame, and an ask goes queued -> done."""
    _, client = await tv(env)
    assert (await client.post("/v1/device/screen", json=PLAYER)).status_code == 204
    assert (await env.client.get("/v1/me/screen")).json()["state"]["video_id"] == "abcdefghijk"
    assert (await env.client.get("/v1/me/screen/frame")).content == JPEG

    async def answer(policy, video_id, question, meta, wait_ms, *, user=None):
        return {"status": "ready", "answer": "Done.", "transcript_status": "ok"}

    monkeypatch.setattr(env.svc.content, "ask", answer)
    queued = (await env.client.post("/v1/me/screen/ask", json={"question": "?"})).json()
    assert queued["status"] == "queued"
    done = await wait_for_status(env, queued["id"], "done")
    assert done["answer"].startswith("Done.")


# ---- review fixes ---------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["position_s", "duration_s", "at"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), 1e30, 10**400, -1])
def test_state_refuses_non_finite_or_absurd_seconds(field, bad):
    with pytest.raises(ScreenRefused) as err:
        validate_state({"screen": "player", field: bad})
    assert err.value.status == 400


async def test_a_tv_posting_nan_or_infinity_gets_400(env):
    _, client = await tv(env)
    for raw in (
        b'{"screen":"player","position_s":NaN}',
        b'{"screen":"player","duration_s":Infinity}',
    ):
        resp = await client.post(
            "/v1/device/screen", content=raw, headers={"content-type": "application/json"}
        )
        assert resp.status_code == 400 and "seconds" in resp.json()["error"]


async def test_a_refusal_keeps_its_own_status_and_message(env):
    _, client = await tv(env)
    resp = await client.post("/v1/device/screen", json={"screen": "nowhere"})
    assert resp.status_code == 400 and resp.json()["error"].startswith("screen must be one of")
    env.cfg.screens.max_state_bytes = 1024
    big = {
        "screen": "other",
        "title": "x" * 300,
        "query": "y" * 300,
        "visible": [{"video_id": "abcdefghijk", "title": "z" * 290} for _ in range(5)],
    }
    resp = await client.post("/v1/device/screen", json=big)
    assert resp.status_code == 413 and resp.json()["error"] == "the screen state is too large"
    resp = await client.post(
        "/v1/device/screen", content=b"not json", headers={"content-type": "application/json"}
    )
    assert resp.status_code == 400 and resp.json()["error"] == "body must be JSON"


async def test_a_non_string_device_is_a_400(env):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "browse"})
    for device in (5, ["a"], {"id": "a"}, True):
        resp = await env.client.post("/v1/me/screen/ask", json={"question": "q", "device": device})
        assert resp.status_code == 400
    resp = await env.client.get("/v1/me/screen", params={"device": ""})
    assert resp.status_code in (200, 404)


# ---- download lifetime and scratch directory ------------------------------------------------


async def test_timed_out_waiters_leave_no_running_download_and_no_part_file(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", max_files=2, max_bytes=100)
    started = asyncio.Event()

    async def drip(target):
        target.write_bytes(b"half")
        started.set()
        await asyncio.sleep(30)

    waiter = asyncio.ensure_future(files.fetch("a", drip))
    await started.wait()
    task = files._downloads["a"][0]
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)
    await asyncio.gather(task, return_exceptions=True)
    assert task.cancelled() and files._downloads == {}
    assert list(files.directory.iterdir()) == []


async def test_a_second_waiter_keeps_the_download_alive_until_it_also_leaves(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", max_files=2, max_bytes=100)
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow(target):
        target.write_bytes(b"x")
        started.set()
        await release.wait()

    first = asyncio.ensure_future(files.fetch("a", slow))
    await started.wait()
    second = asyncio.ensure_future(files.fetch("a", slow))
    await asyncio.sleep(0)
    task = files._downloads["a"][0]
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)
    assert not task.done()
    release.set()
    path = await second
    assert path.read_bytes() == b"x"
    files.release("a")


async def test_a_slow_drip_download_ends_at_its_own_deadline(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", 2, 100, download_timeout_s=0.1)

    async def drip(target):
        target.write_bytes(b"x")
        await asyncio.sleep(30)

    with pytest.raises(TimeoutError):
        await files.fetch("a", drip)
    assert list(files.directory.iterdir()) == [] and files._downloads == {}


async def test_partial_downloads_count_in_the_byte_budget(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", max_files=5, max_bytes=10)

    async def small(target):
        target.write_bytes(b"x" * 4)

    await files.fetch("old", small)
    files.release("old")
    started = asyncio.Event()

    async def big(target):
        target.write_bytes(b"y" * 8)
        started.set()
        await asyncio.sleep(30)

    waiter = asyncio.ensure_future(files.fetch("new", big))
    await started.wait()
    files._evict()
    assert not (files.directory / "old.bin").exists()
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)


def test_the_scratch_dir_is_private_and_a_subdirectory_does_not_abort_the_sweep(tmp_path):
    directory = tmp_path / "d"
    directory.mkdir()
    (directory / "sub").mkdir()
    (directory / "sub" / "keep").write_bytes(b"x")
    (directory / "old.bin").write_bytes(b"x")
    screens.FilmFiles(directory, 2, 100)
    assert [p.name for p in directory.iterdir()] == ["sub"]
    assert (directory / "sub" / "keep").exists()
    assert directory.stat().st_mode & 0o777 == 0o700


def test_a_symlinked_scratch_dir_is_refused_and_never_followed(tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "precious.bin").write_bytes(b"x")
    link = tmp_path / "link"
    link.symlink_to(victim)
    with pytest.raises(RuntimeError):
        screens.FilmFiles(link, 2, 100)
    assert (victim / "precious.bin").exists()


def test_a_symlink_inside_the_scratch_dir_is_left_alone(tmp_path):
    target = tmp_path / "outside.bin"
    target.write_bytes(b"x")
    directory = tmp_path / "d"
    directory.mkdir()
    (directory / "x.bin").symlink_to(target)
    screens.FilmFiles(directory, 2, 100)
    assert target.exists()


def test_the_scratch_dir_lives_under_the_data_dir(env):
    assert REAL_SCRATCH_DIR(env.cfg) == env.cfg.data_dir / screens.FILM_SCRATCH_NAME


async def test_a_caller_arriving_as_the_last_waiter_leaves_gets_a_fresh_download(tmp_path):
    files = screens.FilmFiles(tmp_path / "d", max_files=2, max_bytes=100)
    started = asyncio.Event()
    calls = []

    async def download(target):
        calls.append(1)
        if len(calls) == 1:
            target.write_bytes(b"half")
            started.set()
            await asyncio.sleep(30)
        target.write_bytes(b"whole")

    first = asyncio.ensure_future(files.fetch("a", download))
    await started.wait()
    first.cancel()
    await asyncio.sleep(0)
    second = asyncio.ensure_future(files.fetch("a", download))
    path = await asyncio.wait_for(second, 5)
    assert path.read_bytes() == b"whole" and len(calls) == 2
    files.release("a")
    await asyncio.gather(first, return_exceptions=True)


async def test_a_frame_waiting_on_the_slot_gets_a_fresh_download_when_the_first_times_out(
    env, grabs, monkeypatch
):
    _, client = await tv(env)
    env.cfg.screens.frame_max_concurrent = 1
    env.cfg.screens.frame_total_timeout_s = 0.6
    frames = env.svc.screen_frames
    frames._grabs = asyncio.Semaphore(1)
    calls = []

    async def download(source, target):
        calls.append(1)
        if len(calls) == 1:
            await asyncio.sleep(30)
        target.write_bytes(b"film")

    monkeypatch.setattr(frames, "_download_film", download)
    state = {**FILM}
    first = asyncio.ensure_future(frames.frame({**state, "position_s": 0}))
    await asyncio.sleep(0.3)
    second = asyncio.ensure_future(frames.frame({**state, "position_s": 40}))
    results = await asyncio.gather(first, second, return_exceptions=True)
    assert isinstance(results[0], screens.FrameUnavailable)
    assert results[1] == JPEG and len(calls) == 2


def test_ffmpeg_gets_the_stream_headers_before_the_input(monkeypatch):
    seen = []
    monkeypatch.setattr(screens.ffmpeg, "run", lambda args, **kw: seen.append(args))
    with pytest.raises(screens.FrameUnavailable):
        screens.grab_frame("src", 1.0, 320, 5.0, headers={"User-Agent": "ua", "Accept": "*/*"})
    args = seen[-1]
    assert args[args.index("-headers") + 1] == "User-Agent: ua\r\nAccept: */*\r\n"
    assert args.index("-headers") < args.index("-i")
    with pytest.raises(screens.FrameUnavailable):
        screens.grab_frame("src", 1.0, 320, 5.0)
    assert "-headers" not in seen[-1]


def test_the_youtube_lookup_asks_for_a_single_video_format_and_keeps_its_headers(cfg, monkeypatch):
    seen = {}

    class FakeYdl:
        def __init__(self, opts):
            seen["format"] = opts["format"]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def extract_info(self, url, download):
            return {
                "url": "https://s.example/v.mp4",
                "http_headers": {"User-Agent": "ua", "Bad": "x\r\ny"},
            }

    monkeypatch.setattr(screens.yt_dlp, "YoutubeDL", FakeYdl)
    source = screens.youtube_stream(cfg, "abcdefghijk")
    assert seen["format"] == screens.YOUTUBE_FORMAT == "bv*[height<=720]/bv*/b"
    assert source == screens.StreamSource("https://s.example/v.mp4", {"User-Agent": "ua"})


async def test_the_stream_headers_reach_the_grab(env, monkeypatch):
    got = []
    monkeypatch.setattr(
        screens,
        "youtube_stream",
        lambda cfg, vid: screens.StreamSource("https://s.example/v.mp4", {"User-Agent": "ua"}),
    )
    monkeypatch.setattr(
        screens,
        "grab_frame",
        lambda source, pos, width, timeout, *, local=False, headers=None: (
            got.append(headers) or JPEG
        ),
    )
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert got == [{"User-Agent": "ua"}]


def test_the_old_film_head_cache_is_removed_once_at_start(env):
    legacy = env.cfg.data_dir / "screen-films"
    legacy.mkdir(parents=True)
    (legacy / "old.bin").write_bytes(b"x" * 1024)
    screens.ScreenFrames(env.cfg, env.svc.gate, env.svc.screens)
    assert not legacy.exists()


class StallingHandler(BaseHTTPRequestHandler):
    release: threading.Event

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", "100000")
        self.end_headers()
        self.wfile.write(b"x" * 64)
        self.wfile.flush()
        self.release.wait(30)


@pytest.fixture
def stalling_origin():
    release = threading.Event()
    handler = type("Handler", (StallingHandler,), {"release": release})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/a.mp4"
    finally:
        release.set()
        server.shutdown()
        server.server_close()


async def test_an_origin_that_stalls_after_its_headers_is_given_up_at_the_deadline(
    env, grabs, monkeypatch, stalling_origin
):
    _, client = await tv(env)
    await client.post(
        "/v1/device/screen", json={**FILM, "film": {**FILM["film"], "stream_url": stalling_origin}}
    )
    env.cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    env.cfg.screens.frame_total_timeout_s = 0.5
    started = []
    real_run = screens.ffmpeg.run
    monkeypatch.setattr(
        screens.ffmpeg, "run", lambda *a, **k: started.append(a) or real_run(*a, **k)
    )
    frames = env.svc.screen_frames
    began = time.monotonic()
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 404
    assert time.monotonic() - began < 5
    assert started == [] and grabs.frames == []
    assert frames._inflight == {} and frames.film_files._downloads == {}
    assert list(frames.film_files.directory.iterdir()) == []


def _serve_with_ranges(directory: Path):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(directory), **kwargs)

        def log_message(self, *args):
            pass

        def send_head(self):
            range_header = self.headers.get("Range")
            if not range_header or not range_header.startswith("bytes="):
                return super().send_head()
            path = self.translate_path(self.path)
            size = os.path.getsize(path)
            start_s, _, end_s = range_header.removeprefix("bytes=").partition("-")
            start = int(start_s or 0)
            end = min(int(end_s), size - 1) if end_s else size - 1
            self.send_response(206)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            handle = open(path, "rb")
            handle.seek(start)
            return handle

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
async def test_a_real_ffmpeg_frame_is_grabbed_at_its_position_through_the_film_path(env, tmp_path):
    from PIL import Image

    clip_dir = tmp_path / "origin"
    clip_dir.mkdir()
    clip = clip_dir / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=160x90:r=10:d=5",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x90:r=10:d=5",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(clip),
        ],
        check=True,
    )
    server = _serve_with_ranges(clip_dir)
    try:
        _, client = await tv(env)
        url = f"http://127.0.0.1:{server.server_address[1]}/clip.mp4"
        await client.post(
            "/v1/device/screen",
            json={**FILM, "film": {**FILM["film"], "stream_url": url}, "position_s": 7},
        )
        env.cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
        resp = await env.client.get("/v1/me/screen/frame")
    finally:
        server.shutdown()
        server.server_close()
    assert resp.status_code == 200
    image = Image.open(io.BytesIO(resp.content)).convert("RGB")
    red, green, blue = image.resize((1, 1)).getpixel((0, 0))
    assert blue > 150 and red < 100
