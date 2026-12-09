"""Playback control routes (UTB-765): resolve (dry run), the 409s, limits, history, the boundary cache, old clients."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from tests.conftest import OTHER_TOKEN, TOKEN, anon_client
from tests.test_screens import PLAYER
from utubot.playback import routes as pr
from utubot.playback.resolver import REASON_OK, Resolution

FIXTURES = Path(__file__).parent / "fixtures" / "playback"
VID = "abcdefghijk"
OTHER = "zyxwvutsrqp"
DEBATE = json.loads((FIXTURES / "debate.json").read_text())["segments"]
START = 1_000_000.0


class Box:
    def __init__(self, t=START):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def pb(env):
    """Playback on: voice history on, a fake clock on the screens and the transcript job cool-down."""
    env.cfg.voice.enabled = True
    env.box = Box()
    env.svc.screens.clock = env.box
    env.svc.playback.clock = env.box
    return env


def video(position, video_id=VID, **extra):
    return {
        **PLAYER,
        "video_id": video_id,
        "position_s": position,
        "duration_s": 600,
        "paused": False,
        **extra,
    }


async def tv_client(env, state=None):
    device_id, token = await _pair(env)
    client = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {token}"},
    )
    if state is not None:
        await client.post(
            "/v1/device/screen", json={**state, "changed_ago_ms": 0, "sampled_ago_ms": 0}
        )
    return device_id, client


async def _pair(env, name: str = "Den TV"):
    headers = {"Authorization": f"Bearer {TOKEN}"}
    code = (await env.client.post("/v1/me/pair", headers=headers)).json()["code"]
    paired = await anon_client(env).post("/v1/pair", json={"code": code, "device": name})
    token = paired.json()["token"]
    devices = (await env.client.get("/v1/me/devices", headers=headers)).json()["devices"]
    return next(d["id"] for d in devices if d["device"] == name), token


def store(env, video_id=VID, segments=DEBATE, description=None):
    env.svc.transcripts.store_asr(
        video_id, " ".join(t for _s, _e, t in segments), "en", segments=segments
    )
    if description is not None:
        env.svc.transcripts.store_meta(video_id, {"video_id": video_id, "description": description})


def fake_resolve(
    monkeypatch, res: Resolution | None = None, sleep: float = 0.0, seen: list | None = None
):
    async def run(request, deps):
        if seen is not None:
            seen.append(request)
        if sleep:
            await asyncio.sleep(sleep)
        return res or Resolution(
            actions=[{"tool": "seek", "args": {"to_s": 30.0}}],
            explanation="Skipped the scene.",
            confidence=0.9,
            reason_code=REASON_OK,
        )

    monkeypatch.setattr(pr, "resolve", run)


def jobs_for(env, video_id=VID):
    return env.svc.db.all("SELECT * FROM jobs WHERE video_id=?", [video_id])


def history(env):
    return env.svc.db.all("SELECT * FROM voice_commands ORDER BY id")


# ---- auth and the voice switch ------------------------------------------------------------


async def test_routes_need_a_token(pb):
    anon = anon_client(pb)
    for method, path, body in [
        ("POST", "/v1/me/playback/resolve", {"text": "skip this scene"}),
        ("GET", "/v1/me/playback/boundaries?video_id=abcdefghijk&to_s=10", None),
    ]:
        res = await anon.request(method, path, json=body)
        assert res.status_code == 401, path


async def test_a_paired_device_token_and_a_user_token_both_work(pb, monkeypatch):
    fake_resolve(monkeypatch)
    store(pb)
    _, device_client = await tv_client(pb, video(40))
    res = await device_client.post("/v1/me/playback/resolve", json={"text": "skip this scene"})
    assert res.status_code == 200, res.text
    res = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert res.status_code == 200, res.text
    other = httpx.AsyncClient(
        transport=pb.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    res = await other.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert res.status_code == 200


async def test_the_routes_are_404_while_voice_is_off(env, monkeypatch):
    fake_resolve(monkeypatch)
    store(env)
    res = await env.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert res.status_code == 404 and res.json()["error"] == "voice is not enabled on this server"
    res = await env.client.get(f"/v1/me/playback/boundaries?video_id={VID}&to_s=10")
    assert res.status_code == 404
    assert env.svc.db.one("SELECT COUNT(*) n FROM voice_commands")["n"] == 0


# ---- no URL, shape of the body --------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"text": "skip", "url": "https://www.youtube.com/watch?v=abcdefghijk"},
        {"text": "skip", "video_url": "https://example.com/x"},
        {"text": "skip", "video_id": "https://www.youtube.com/watch?v=abcdefghijk"},
        {"text": "skip", "video_id": "short"},
        {"text": "skip", "mode": "push"},
        {"text": "skip", "kind": "teleport"},
        {"text": "skip", "position_s": -1},
        {"text": "skip", "position_s": True},
        {"text": "skip", "extra": 1},
        {"text": ""},
        {"video_id": VID},
        {"text": "skip", "idempotency_key": ""},
    ],
)
async def test_a_url_or_a_bad_field_is_refused(pb, body):
    res = await pb.client.post("/v1/me/playback/resolve", json=body)
    assert res.status_code == 400, body


async def test_a_device_that_is_not_yours_is_refused(pb):
    res = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "device": "nope"})
    assert res.status_code == 404


async def test_a_body_over_the_cap_is_refused(pb):
    big = {"text": "x" * (pb.cfg.playback.resolve_body_max_bytes + 10)}
    res = await pb.client.post("/v1/me/playback/resolve", json=big)
    assert res.status_code == 413


async def test_a_text_over_the_limit_is_refused(pb):
    res = await pb.client.post(
        "/v1/me/playback/resolve", json={"text": "x" * (pb.cfg.playback.text_max_chars + 1)}
    )
    assert res.status_code == 400


# ---- dry run --------------------------------------------------------------------------------


async def test_dry_run_on_a_fixture_transcript_returns_the_resolution(pb, monkeypatch):
    seen: list = []
    fake_resolve(monkeypatch, seen=seen)
    store(pb)
    _, client = await tv_client(pb, video(40))
    res = await client.post(
        "/v1/me/playback/resolve",
        json={"text": "skip this scene", "mode": "dry_run", "idempotency_key": "k1"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mode"] == "dry_run"
    assert body["heard"] == "skip this scene"
    assert body["video_id"] == VID
    assert body["actions"] == [{"tool": "seek", "args": {"to_s": 30.0}}]
    assert body["confidence"] == 0.9 and body["reason_code"] == REASON_OK
    assert body["idempotency_key"] == "k1"
    assert isinstance(body["latency_ms"], int) and body["latency_ms"] >= 0
    assert seen and seen[0].onset_s == pytest.approx(40.0)
    assert seen[0].units, "the stored transcript is loaded into the resolver request"
    assert res.headers["cache-control"] == "no-store"


async def test_the_position_is_the_one_sent_or_the_tv_position(pb, monkeypatch):
    seen: list = []
    fake_resolve(monkeypatch, seen=seen)
    store(pb)
    _, client = await tv_client(pb, video(40))
    await client.post("/v1/me/playback/resolve", json={"text": "skip", "position_s": 75})
    assert seen[-1].onset_s == 75.0


async def test_the_video_at_speech_start_is_used_not_the_latest(pb, monkeypatch):
    seen: list = []
    fake_resolve(monkeypatch, seen=seen)
    store(pb)
    _, client = await tv_client(pb, video(100, video_id=VID))
    pb.box.t += 5
    await client.post(
        "/v1/device/screen",
        json={**video(7, video_id=OTHER), "changed_ago_ms": 0, "sampled_ago_ms": 0},
    )
    pb.box.t += 1
    res = await pb.client.post(
        "/v1/me/playback/resolve", json={"text": "skip", "onset_ago_ms": 3000}
    )
    assert res.status_code == 200, res.text
    assert res.json()["video_id"] == VID


async def test_no_video_is_said_honestly(pb, monkeypatch):
    fake_resolve(monkeypatch)
    res = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip this scene"})
    body = res.json()
    assert res.status_code == 200
    assert body["reason_code"] == "no_video" and body["actions"] == []
    assert body["video_id"] is None


async def test_a_known_video_id_without_a_screen_still_resolves(pb, monkeypatch):
    fake_resolve(monkeypatch)
    store(pb)
    res = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert res.json()["video_id"] == VID and res.json()["reason_code"] == REASON_OK


# ---- execute, busy, timeout -----------------------------------------------------------------


async def test_execute_without_a_connected_tv_is_409_not_connected(pb, monkeypatch):
    fake_resolve(monkeypatch)
    res = await pb.client.post(
        "/v1/me/playback/resolve", json={"text": "skip", "video_id": VID, "mode": "execute"}
    )
    assert res.status_code == 409
    assert res.json()["code"] == "not_connected"


async def test_a_second_resolve_while_one_runs_is_409_busy(pb, monkeypatch):
    fake_resolve(monkeypatch, sleep=0.3)
    store(pb)
    first = asyncio.create_task(
        pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    )
    await asyncio.sleep(0.05)
    second = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert second.status_code == 409 and second.json()["code"] == "busy"
    assert (await first).status_code == 200


async def test_busy_is_per_user(pb, monkeypatch):
    fake_resolve(monkeypatch, sleep=0.3)
    store(pb)
    first = asyncio.create_task(
        pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    )
    await asyncio.sleep(0.05)
    other = httpx.AsyncClient(
        transport=pb.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    res = await other.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert res.status_code == 200
    await first


async def test_the_timeout_answers_gave_up_with_the_fixed_text(pb, monkeypatch):
    fake_resolve(monkeypatch, sleep=5)
    store(pb)
    pb.cfg.playback.resolve_timeout_s = 0.05
    res = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    body = res.json()
    assert res.status_code == 200
    assert body["gave_up"] is True and body["reason_code"] == "timeout"
    assert body["explanation"] == pr.GAVE_UP_TEXT
    assert body["actions"] == []


async def test_the_rate_limit_of_voice_commands_applies(pb, monkeypatch):
    fake_resolve(monkeypatch)
    store(pb)
    pb.cfg.voice.commands_per_min = 2
    ok = [
        await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
        for _ in range(2)
    ]
    assert all(r.status_code == 200 for r in ok)
    limited = await pb.client.post(
        "/v1/me/playback/resolve", json={"text": "skip", "video_id": VID}
    )
    assert limited.status_code == 429


# ---- history --------------------------------------------------------------------------------


async def test_every_call_files_a_history_row(pb, monkeypatch):
    fake_resolve(monkeypatch)
    store(pb)
    await pb.client.post(
        "/v1/me/playback/resolve", json={"text": "skip this scene", "video_id": VID}
    )
    rows = history(pb)
    assert len(rows) == 1
    row = rows[0]
    assert row["text"] == "skip this scene" and row["tool"] == "skip"
    assert row["outcome"] == "ok"
    assert json.loads(row["args"])["kind"] == "scene"
    assert json.loads(row["marks"])["resolve_ms"] >= 0


async def test_a_refused_execute_is_in_the_history_too(pb, monkeypatch):
    fake_resolve(monkeypatch)
    await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "mode": "execute"})
    rows = history(pb)
    assert len(rows) == 1 and rows[0]["outcome"] == "refused"


async def test_an_execute_outside_the_closed_list_is_refused_with_a_history_row(pb, monkeypatch):
    fake_resolve(
        monkeypatch,
        Resolution(
            actions=[{"tool": "launch_app", "args": {}}],
            explanation="Launched.",
            confidence=0.9,
            reason_code=REASON_OK,
        ),
    )
    store(pb)
    monkeypatch.setattr(pb.svc.remote, "target_of", lambda user, hint=None: "tv-1")
    res = await pb.client.post(
        "/v1/me/playback/resolve", json={"text": "skip", "video_id": VID, "mode": "execute"}
    )
    assert res.status_code == 400
    rows = history(pb)
    assert len(rows) == 1 and rows[0]["outcome"] == "refused"
    assert json.loads(rows[0]["args"])["action"] == "launch_app"


async def test_no_history_row_when_the_user_keeps_nothing(pb, monkeypatch):
    fake_resolve(monkeypatch)
    store(pb)
    pb.svc.voice.set_retention("owner", 0)
    await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert history(pb) == []


async def test_the_history_row_is_listed_on_the_history_page(pb, monkeypatch):
    fake_resolve(monkeypatch)
    store(pb)
    await pb.client.post(
        "/v1/me/playback/resolve", json={"text": "skip this scene", "video_id": VID}
    )
    page = (await pb.client.get("/v1/voice/commands")).json()
    assert page["commands"][0]["tool"] == "skip"


# ---- no transcript: one job per video per 10 minutes ------------------------------------


async def test_no_transcript_answers_no_text_and_starts_one_job(pb):
    res = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": OTHER})
    body = res.json()
    assert body["reason_code"] == "no_text" and body["needs_transcript"] is True
    assert len(jobs_for(pb, OTHER)) == 1
    assert jobs_for(pb, OTHER)[0]["kind"] == "transcript"
    queued = pb.svc.db.one(
        "SELECT detail FROM job_events WHERE job_id=? AND stage='queued' ORDER BY id LIMIT 1",
        [jobs_for(pb, OTHER)[0]["id"]],
    )
    assert json.loads(queued["detail"])["trigger"] == {"kind": "playback"}


async def test_no_text_resolution_without_a_model_call(pb, monkeypatch):
    seen: list = []
    fake_resolve(monkeypatch, seen=seen)
    res = await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": OTHER})
    assert seen, "the resolver is called; it answers no_text itself"
    assert seen[0].units == []
    assert res.status_code == 200


async def test_the_same_video_asks_for_one_job_in_ten_minutes(pb, monkeypatch):
    fake_resolve(monkeypatch)
    for _ in range(3):
        await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": OTHER})
    assert len(jobs_for(pb, OTHER)) == 1
    pb.box.t += 599
    await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": OTHER})
    assert len(jobs_for(pb, OTHER)) == 1
    pb.box.t += 2
    await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": OTHER})
    assert len(jobs_for(pb, OTHER)) == 1, "a job already queued is joined, not re-queued"


async def test_a_video_with_a_transcript_starts_no_job(pb, monkeypatch):
    fake_resolve(monkeypatch)
    store(pb)
    await pb.client.post("/v1/me/playback/resolve", json={"text": "skip", "video_id": VID})
    assert jobs_for(pb, VID) == []


# ---- boundaries -----------------------------------------------------------------------------


async def test_boundaries_list_the_span_and_cache_it(pb):
    store(pb)
    url = f"/v1/me/playback/boundaries?video_id={VID}&from_s=0&to_s=60"
    first = (await pb.client.get(url)).json()
    assert first["reason_code"] == REASON_OK and first["cached"] is False
    assert first["candidates"], "the debate has sentence gaps"
    assert all(0 < c["time_s"] <= 60 for c in first["candidates"])
    row = pb.svc.db.one("SELECT * FROM playback_boundaries WHERE video_id=?", [VID])
    assert row is not None and row["source_sha"]
    second = (await pb.client.get(url)).json()
    assert second["cached"] is True and second["candidates"] == first["candidates"]


async def test_boundaries_recompute_when_the_transcript_changes(pb):
    store(pb)
    url = f"/v1/me/playback/boundaries?video_id={VID}&from_s=0&to_s=600"
    before = (await pb.client.get(url)).json()
    sha1 = pb.svc.db.one("SELECT source_sha FROM playback_boundaries WHERE video_id=?", [VID])[
        "source_sha"
    ]
    changed = [*DEBATE, [600.0, 603.0, "A brand new line about the budget."]]
    store(pb, segments=changed)
    after = (await pb.client.get(url)).json()
    sha2 = pb.svc.db.one("SELECT source_sha FROM playback_boundaries WHERE video_id=?", [VID])[
        "source_sha"
    ]
    assert sha1 != sha2
    assert after["cached"] is False
    assert before["candidates"] != after["candidates"]


async def test_boundaries_recompute_when_the_chapters_change(pb):
    store(pb, description="0:00 Intro\n0:30 Budget")
    url = f"/v1/me/playback/boundaries?video_id={VID}&from_s=0&to_s=60"
    first = (await pb.client.get(url)).json()
    store(pb, description="0:00 Intro\n0:30 Budget\n0:45 Bridge")
    second = (await pb.client.get(url)).json()
    assert second["cached"] is False
    assert first["candidates"] != second["candidates"]


async def test_boundaries_without_text_say_so(pb):
    res = (await pb.client.get(f"/v1/me/playback/boundaries?video_id={OTHER}&to_s=60")).json()
    assert res["reason_code"] == "no_text"
    assert res["candidates"] == []


async def test_boundaries_are_capped_and_the_span_is_checked(pb):
    store(pb)
    pb.cfg.playback.boundaries_max = 2
    res = (await pb.client.get(f"/v1/me/playback/boundaries?video_id={VID}&to_s=600")).json()
    assert len(res["candidates"]) <= 2 and res["truncated"] is True
    bad = await pb.client.get(f"/v1/me/playback/boundaries?video_id={VID}&from_s=10&to_s=5")
    assert bad.status_code == 400
    long = await pb.client.get(
        f"/v1/me/playback/boundaries?video_id={VID}&from_s=0&to_s={pb.cfg.playback.boundaries_span_max_s + 1}"
    )
    assert long.status_code == 400
    url = await pb.client.get("/v1/me/playback/boundaries?video_id=https://x.example/y&to_s=5")
    assert url.status_code == 400


async def test_boundaries_need_a_token(pb):
    res = await anon_client(pb).get(f"/v1/me/playback/boundaries?video_id={VID}&to_s=10")
    assert res.status_code == 401


# ---- old clients are unchanged -------------------------------------------------------------


async def test_the_existing_voice_routes_still_answer_the_same(pb):
    res = await pb.client.get("/v1/voice/commands")
    assert res.status_code == 200
    assert set(res.json()) == {"retention_days", "commands"}


async def test_the_me_route_keeps_its_keys(pb):
    me = (await pb.client.get("/v1/me")).json()
    assert "playback" not in me
    assert "features" in me


async def test_research_routes_unchanged(pb):
    assert (await pb.client.get("/v1/me/research")).status_code == 200
