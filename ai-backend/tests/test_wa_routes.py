"""The watch-along routes: switched off, the flag in /v1/me, the session lifecycle, events, auth."""

from __future__ import annotations

import asyncio

from tests.conftest import anon_client
from tests.wa_helpers import HIGH, VIDEO, captions, cfg, stage, talk  # noqa: F401


async def test_everything_is_off_by_default_and_says_so(env):
    env.svc.cfg.watchalong.enabled = False
    me = (await env.client.get("/v1/me")).json()
    assert me["features"]["watchalong"] is False
    assert (await env.client.get("/v1/me/watch")).json() == {"enabled": False}
    for method, path in (
        ("get", "/v1/me/personas"),
        ("post", "/v1/me/watch"),
        ("get", "/v1/me/watch/events"),
        ("get", "/v1/me/watch/roles"),
    ):
        res = await getattr(env.client, method)(path)
        assert res.status_code == 404 and "off" in res.json()["error"], path


async def test_the_flag_follows_the_config(env):
    assert (await env.client.get("/v1/me")).json()["features"]["watchalong"] is True


async def test_every_route_needs_a_login(env):
    anon = anon_client(env)
    for method, path in (
        ("get", "/v1/me/personas"),
        ("post", "/v1/me/personas"),
        ("get", "/v1/me/personas/x"),
        ("get", "/v1/me/voices"),
        ("post", "/v1/me/voices/Luna/preview"),
        ("post", "/v1/me/watch"),
        ("put", "/v1/me/watch"),
        ("delete", "/v1/me/watch"),
        ("get", "/v1/me/watch"),
        ("get", "/v1/me/watch/events"),
        ("post", "/v1/me/watch/ask"),
        ("get", "/v1/me/watch/utterances/1/speech"),
        ("put", "/v1/me/watch/utterances/1"),
        ("get", "/v1/me/watch/roles"),
        ("put", "/v1/me/watch/roles/talker"),
        ("post", "/v1/me/watch/probe"),
        ("get", "/v1/me/watch/settings"),
        ("put", "/v1/me/watch/settings"),
    ):
        res = await getattr(anon, method)(path)
        assert res.status_code in (401, 403), (method, path, res.status_code)


async def test_start_checks_persona_device_and_overrides(env, stage):
    assert (await env.client.post("/v1/me/watch", json={"persona": "nobody"})).status_code == 404
    assert (
        await env.client.post("/v1/me/watch", json={"persona": "mira", "device": "nope"})
    ).status_code == 404
    assert (
        await env.client.post("/v1/me/watch", json={"persona": "mira", "depth": "next_to_me"})
    ).status_code == 400
    assert (
        await env.client.post("/v1/me/watch", json={"persona": "mira", "frame_s": 1})
    ).status_code == 400
    await stage.tv(position=0)
    ok = await env.client.post(
        "/v1/me/watch",
        json={
            "persona": "gus",
            "device": stage.device_id,
            "depth": "listen",
            "strategy": "live",
            "frame_s": 45,
        },
    )
    assert (
        ok.status_code == 201
        and ok.json()["persona"]["name"] == "Gus"
        and ok.json()["depth"]["setting"] == "listen"
    )
    assert ok.json()["depth"]["frame_s"] == 45


async def test_a_second_start_ends_the_first_session(env, stage):
    await stage.tv(position=0)
    first = await stage.start("mira")
    second = await stage.start("pip")
    assert first["id"] != second["id"]
    rows = env.svc.db.all("SELECT persona_id, ended_at FROM room_sessions ORDER BY started_at")
    assert sum(1 for r in rows if r["ended_at"] is None) == 1


async def test_put_checks_its_fields(env, stage):
    await stage.tv(position=0)
    await stage.start("mira")
    for body in (
        {"state": "dancing"},
        {"quiet_s": 0},
        {"quiet_s": "ten"},
        {"talk": "lots"},
        {"depth": "deep"},
        {"strategy": "x"},
    ):
        assert (await env.client.put("/v1/me/watch", json=body)).status_code == 400, body
    ok = await env.client.put(
        "/v1/me/watch", json={"talk": "less", "depth": "listen", "strategy": "prewatch"}
    )
    view = ok.json()
    assert (
        view["talk_delta"] == -15
        and view["depth"]["setting"] == "listen"
        and view["strategy"]["setting"] == "prewatch"
    )


async def test_events_wait_for_news_and_then_return_it(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    quiet = await env.client.get("/v1/me/watch/events", params={"after": 0, "wait_ms": 50})
    assert quiet.json()["items"] == [] and quiet.json()["session"]["state"] == "watching"
    rev = quiet.json()["rev"]
    waiter = asyncio.create_task(
        env.client.get("/v1/me/watch/events", params={"after": 0, "have": rev, "wait_ms": 5000})
    )
    await asyncio.sleep(0.05)
    await stage.play(30)
    got = (await asyncio.wait_for(waiter, 3)).json()
    assert got["rev"] != rev or got["items"]
    after = await env.client.get("/v1/me/watch/events", params={"after": 0})
    last = after.json()["last"]
    assert (
        last >= 1
        and (await env.client.get("/v1/me/watch/events", params={"after": last})).json()["items"]
        == []
    )


async def test_speech_and_feedback_are_private_to_their_user(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    item = next(i for i in (await stage.events())["items"] if i["state"] == "released")
    other = anon_client(env)
    other.headers["Authorization"] = "Bearer utb_othertoken"
    assert (await other.get(f"/v1/me/watch/utterances/{item['id']}/speech")).status_code == 404
    assert (
        await other.put(f"/v1/me/watch/utterances/{item['id']}", json={"feedback": "good"})
    ).status_code == 404
    assert (await env.client.get("/v1/me/watch/utterances/99999/speech")).status_code == 404
    assert (await env.client.get("/v1/me/voices")).json()["available"] is True


async def test_an_idle_session_ends_when_the_tv_has_been_away_too_long(env, stage):
    await stage.tv(position=0)
    await stage.start("mira")
    await stage.wa.tick_all()
    await stage.tv_client.post("/v1/device/screen", json={"screen": "browse", "title": "Home"})
    stage.clock.advance(env.svc.cfg.watchalong.session_idle_end_s + 1)
    await stage.wa.tick_all()
    assert (await env.client.get("/v1/me/watch")).json()["session"] is None


async def test_a_voice_preview_speaks_the_fixed_sentence(env, stage):
    res = await env.client.post("/v1/me/voices/Luna/preview")
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/mpeg"
    assert res.content.startswith(b"MP3[")
    text, voice = stage.voice.spoken[-1]
    assert voice == "Luna"
    assert text == env.svc.cfg.watchalong.voice_preview_text


async def test_voice_preview_unknown_voice_404(env, stage):
    res = await env.client.post("/v1/me/voices/Nobody/preview")
    assert res.status_code == 404


async def test_voice_preview_unavailable_gives_503(env, stage):
    stage.voice.on = False
    res = await env.client.post("/v1/me/voices/Luna/preview")
    assert res.status_code == 503


async def test_voice_preview_speech_failure_gives_502(env, stage):
    stage.voice.fail = True
    res = await env.client.post("/v1/me/voices/Luna/preview")
    assert res.status_code == 502


async def test_voice_preview_rate_limit(env, stage):
    limit = env.svc.cfg.watchalong.voice_preview_per_min
    for _ in range(limit):
        res = await env.client.post("/v1/me/voices/Luna/preview")
        assert res.status_code == 200
    stage.clock.advance(61)
    res = await env.client.post("/v1/me/voices/Luna/preview")
    assert res.status_code == 200
    for _ in range(limit - 1):
        res = await env.client.post("/v1/me/voices/Luna/preview")
        assert res.status_code == 200
    res = await env.client.post("/v1/me/voices/Luna/preview")
    assert res.status_code == 429
