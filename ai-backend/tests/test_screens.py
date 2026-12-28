"""What the TV shows: the screen state, the frame of it and the durable asks about it (issue #425, part A).

Nothing here reaches YouTube or ffmpeg for real: the stream lookup and the frame grab are replaced by fakes.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time

import pytest

from tests.conftest import OTHER_TOKEN
from tests.fakes import settle
from tests.test_voice_api import anon_client, as_device, pair_device
from utubot import screens
from utubot.screens import ScreenRefused, validate_state
from utubot.youtube import CLASS_MEDIA, REASON_FORBIDDEN_MEDIA, YoutubeVideoError, current_player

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


async def tv(env, name="Den TV"):
    device_id, token = await pair_device(env, name)
    return device_id, as_device(env, token)


class Grabs:
    """Stands in for ffmpeg's frame grab and yt-dlp's stream lookup; counts the calls."""

    def __init__(self, monkeypatch):
        self.frames: list[tuple[str, float]] = []
        self.streams: list[str] = []
        self.film: list[bool] = []
        monkeypatch.setattr(screens, "grab_frame", self.grab)
        monkeypatch.setattr(screens, "youtube_stream", self.stream)

    def grab(
        self, source, position_s, width, timeout_s, *, headers=None, film=False, out_max_bytes=None
    ):
        self.frames.append((source, position_s))
        self.film.append(film)
        return JPEG

    def stream(self, cfg, video_id):
        self.streams.append(video_id)
        return screens.StreamSource("https://stream.example/video.mp4", {})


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


def test_next_keeps_its_two_fields_and_drops_an_object_with_neither():
    state = validate_state({"screen": "film", "next": {"video_id": "abcdefghijk", "title": "Next"}})
    assert state["next"] == {"video_id": "abcdefghijk", "title": "Next"}
    assert validate_state({"screen": "film", "next": {"title": "Next"}})["next"] == {
        "title": "Next"
    }
    assert "next" not in validate_state({"screen": "film", "next": {}})
    assert "next" not in validate_state({"screen": "film", "next": {"title": None}})


def test_a_bad_next_is_refused_like_the_other_fields():
    with pytest.raises(ScreenRefused):
        validate_state({"screen": "film", "next": "next"})
    with pytest.raises(ScreenRefused):
        validate_state({"screen": "film", "next": {"video_id": "short"}})
    with pytest.raises(ScreenRefused):
        validate_state({"screen": "film", "next": {"title": 5}})


def test_a_series_source_key_fills_the_imdb_season_and_episode():
    state = validate_state(
        {"screen": "film", "film": {"id": "fa1b2c3d4e5", "source_key": "imdb:tt0944947:S1E2"}}
    )
    assert state["film"] == {
        "id": "fa1b2c3d4e5",
        "source_key": "imdb:tt0944947:S1E2",
        "imdb": "tt0944947",
        "season": 1,
        "episode": 2,
    }


def test_a_film_source_key_fills_the_imdb_only():
    state = validate_state({"screen": "film", "film": {"source_key": "imdb:tt0111161"}})
    assert state["film"] == {"source_key": "imdb:tt0111161", "imdb": "tt0111161"}


def test_a_field_the_tv_sent_wins_over_the_source_key():
    state = validate_state(
        {
            "screen": "film",
            "film": {
                "imdb": "tt0000001",
                "season": 7,
                "episode": 3,
                "source_key": "imdb:tt0944947:S1E2",
            },
        }
    )
    assert state["film"]["imdb"] == "tt0000001"
    assert state["film"]["season"] == 7 and state["film"]["episode"] == 3
    assert state["film"]["source_key"] == "imdb:tt0944947:S1E2"


def test_an_invalid_or_oversized_source_key_is_dropped_and_nothing_is_refused():
    for key in ("nonsense", "imdb:tt0944947:S1E2 " + "x" * 500, 5, None, ["imdb:tt0944947"]):
        state = validate_state({"screen": "film", "film": {"id": "fa1b2c3d4e5", "source_key": key}})
        assert state["film"] == {"id": "fa1b2c3d4e5"}


def test_a_film_without_a_source_key_is_stored_as_before():
    assert validate_state(FILM)["film"] == {
        "id": "f1",
        "name": "A film",
        "stream_url": "http://127.0.0.1/a.mp4",
    }


async def test_a_next_is_stored_and_read_back_as_it_was(env):
    _, client = await tv(env)
    resp = await client.post(
        "/v1/device/screen",
        json={"screen": "film", "next": {"video_id": "abcdefghijk", "title": "Next"}},
    )
    assert resp.status_code == 204
    assert (await env.client.get("/v1/me/screen")).json()["state"]["next"] == {
        "video_id": "abcdefghijk",
        "title": "Next",
    }
    assert (
        await client.post("/v1/device/screen", json={"screen": "film", "next": 5})
    ).status_code == 400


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


async def test_the_long_poll_wakes_from_save_not_from_polling(env, monkeypatch):
    monkeypatch.setattr(screens, "LONG_POLL_IDLE_S", 30.0)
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
    assert time.monotonic() - started < 2


async def test_an_idle_waiter_reads_the_store_rarely(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)

    store = env.svc.screens
    calls = {"n": 0}
    real_latest, real_followed = store.latest, store.followed

    def counting_latest(user, device=None):
        calls["n"] += 1
        return real_latest(user, device)

    def counting_followed(user, prefer=None):
        calls["n"] += 1
        return real_followed(user, prefer)

    monkeypatch.setattr(store, "latest", counting_latest)
    monkeypatch.setattr(store, "followed", counting_followed)

    held = (await client.get("/v1/me/screen", params={"have": 1, "wait_ms": 1000})).json()
    assert held["rev"] == 1
    assert calls["n"] <= 3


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


FILM = {
    "screen": "film",
    "film": {"id": "f1", "name": "A film", "stream_url": "http://127.0.0.1/a.mp4"},
    "position_s": 12,
}


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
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

    def grab(source, position_s, width, timeout_s, *, headers=None, film=False, out_max_bytes=None):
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

    def grab(source, position_s, width, timeout_s, *, headers=None, film=False, out_max_bytes=None):
        seen["grab_in_gate"] = inside["gate"]
        return JPEG

    monkeypatch.setattr(gate, "run", run)
    monkeypatch.setattr(screens, "youtube_stream", stream)
    monkeypatch.setattr(screens, "grab_frame", grab)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert seen == {"lookup_in_gate": True, "grab_in_gate": False}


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
    assert done["frame_url"] == f"/v1/me/screen/asks/{done['id']}/frame"
    assert f"[Frame]({done['frame_url']})" in done["answer"]
    assert (await client.get(done["frame_url"])).content == JPEG
    assert "1:13" in seen[0] and "A video" in seen[0]


async def test_a_finished_ask_keeps_its_own_frame(env, monkeypatch):
    """The link of an answer shows the picture it was answered about, not whatever is on the TV now."""
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    grabbed = []

    async def answer(policy, video_id, question, meta, wait_ms, *, user=None):
        return {"status": "ready", "answer": "A bridge at 1:13.", "transcript_status": "ok"}

    async def frame(state, *, exact=False):
        grabbed.append((state["video_id"], exact))
        return JPEG + state["video_id"].encode()

    monkeypatch.setattr(env.svc.content, "ask", answer)
    monkeypatch.setattr(env.svc.screen_frames, "frame", frame)
    ask_id = (
        await env.client.post("/v1/me/screen/ask", json={"question": "Where is this?"})
    ).json()["id"]
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["status"] == "done" and grabbed == [("abcdefghijk", True)]
    await client.post(
        "/v1/device/screen", json={**PLAYER, "video_id": "zxcvbnmlkjh", "title": "Another video"}
    )
    stored = await client.get(done["frame_url"])
    assert stored.status_code == 200 and stored.content == JPEG + b"abcdefghijk"
    assert stored.headers["content-type"] == "image/jpeg"
    assert stored.headers["cache-control"] == "private, max-age=86400"
    assert done["frame_url"] == f"/v1/me/screen/asks/{ask_id}/frame"
    listing = (await env.client.get("/v1/me/screen/asks")).json()["asks"]
    assert "frame" not in done and all("frame" not in ask for ask in listing)


async def test_an_ask_without_a_grabbable_frame_has_no_frame_link(env, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)

    async def answer(policy, video_id, question, meta, wait_ms, *, user=None):
        return {"status": "ready", "answer": "A bridge at 1:13.", "transcript_status": "ok"}

    async def frame(state, *, exact=False):
        raise screens.FrameUnavailable(screens.FRAME_FAILED)

    monkeypatch.setattr(env.svc.content, "ask", answer)
    monkeypatch.setattr(env.svc.screen_frames, "frame", frame)
    ask_id = (
        await env.client.post("/v1/me/screen/ask", json={"question": "Where is this?"})
    ).json()["id"]
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["status"] == "done" and done["answer"] == "A bridge at 1:13."
    assert done["frame_url"] is None and "[Frame](" not in done["answer"]


async def test_another_users_ask_frame_is_404(env, grabs, monkeypatch):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)

    async def answer(policy, video_id, question, meta, wait_ms, *, user=None):
        return {"status": "ready", "answer": "A bridge at 1:13.", "transcript_status": "ok"}

    monkeypatch.setattr(env.svc.content, "ask", answer)
    ask_id = (
        await env.client.post("/v1/me/screen/ask", json={"question": "Where is this?"})
    ).json()["id"]
    done = await wait_for_status(env, ask_id, "done", "failed")
    assert done["status"] == "done" and done["frame_url"] is not None
    other = as_device(env, OTHER_TOKEN)
    assert (await other.get(done["frame_url"])).status_code == 404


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


async def test_a_refused_stream_lookup_is_retried_with_the_next_player_client(env, monkeypatch):
    seen = []

    def stream(cfg_, video_id):
        seen.append(current_player())
        if len(seen) == 1:
            raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)
        return screens.StreamSource("https://s.example/v.mp4", {})

    monkeypatch.setattr(screens, "youtube_stream", stream)
    monkeypatch.setattr(screens, "grab_frame", lambda *a, **kw: JPEG)
    env.cfg.youtube.forbidden_backoff_s = 0.0
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    task = asyncio.create_task(env.client.get("/v1/me/screen/frame"))
    for _ in range(200):
        if task.done():
            break
        await settle()
        await env.clock.advance(0.0)
    assert (await task).status_code == 200
    assert seen == [None, "android_vr"]


async def test_a_stream_lookup_refused_by_every_player_is_frame_unavailable(env, monkeypatch):
    seen = []

    def stream(cfg_, video_id):
        seen.append(current_player())
        raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)

    monkeypatch.setattr(screens, "youtube_stream", stream)
    env.cfg.youtube.forbidden_backoff_s = 0.0
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    task = asyncio.create_task(env.client.get("/v1/me/screen/frame"))
    for _ in range(
        200
    ):  # each player's turn waits on the test clock; how many rounds that takes varies
        if task.done():
            break
        await settle()
        await env.clock.advance(0.0)
    resp = await asyncio.wait_for(task, timeout=10)
    assert resp.status_code == 404
    assert seen == [None, "android_vr", "web", "android"]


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
        lambda source, pos, width, timeout, *, headers=None, film=False, out_max_bytes=None: (
            got.append(headers) or JPEG
        ),
    )
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    assert (await env.client.get("/v1/me/screen/frame")).status_code == 200
    assert got == [{"User-Agent": "ua"}]


async def test_four_research_offsets_at_63_seconds_of_a_video_are_four_distinct_grabs(env, grabs):
    frames = env.svc.screen_frames
    state = {**PLAYER, "position_s": 63.0}
    for at in (60.0, 61.5, 63.0, 64.0):
        await frames.frame({**state, "position_s": at}, exact=True)
    assert sorted(position for _, position in grabs.frames) == [60.0, 61.5, 63.0, 64.0]


async def test_a_watch_along_video_frame_keeps_the_rounded_step(env, grabs):
    frames = env.svc.screen_frames
    for at in (60.0, 61.5, 63.0, 64.0):
        await frames.frame({**PLAYER, "position_s": at})
    assert [position for _, position in grabs.frames] == [60.0]
