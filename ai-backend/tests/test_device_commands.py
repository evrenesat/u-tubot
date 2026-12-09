"""The command channel TV <-> server (ai/VOICE_CONTROL_PLAN.md 2.3; plan r2 section 4; checkpoint A0).

A fake TV polls `GET /v1/device/commands`, acks with `POST /v1/device/commands/{id}/ack`, and the phone posts its
transcript to `POST /v1/me/command`. The parser is replaced by a fake until the grammar (A1) is merged.
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from tests.conftest import OTHER_TOKEN, TOKEN
from tests.test_playback_routes import VID, fake_resolve, store
from tests.test_voice_api import CONSENT_VERSION, as_device, pair_device
from utubot import device_commands as dc
from utubot.device_commands import KIND_COMMAND, KIND_QUESTION, Parsed


class Box:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def remote_env(env, monkeypatch):
    env.cfg.voice.enabled = True
    env.box = Box()
    env.svc.remote.clock = env.box
    env.cfg.voice.command_ack_wait_s = 0.3
    env.cfg.voice.command_poll_max_ms = 2000
    env.svc.limiter.window_s = 60
    env.phone = env.client
    env.svc.remote.parser = fake_parser
    return env


def fake_parser(text: str) -> Parsed:
    words = text.lower().split()
    if not words:
        return Parsed(KIND_QUESTION)
    if words[0] in {"pause", "resume", "next", "back", "home"}:
        return Parsed(KIND_COMMAND, action={"next": "next_episode"}.get(words[0], words[0]))
    if words[:2] == ["search", "for"]:
        return Parsed(KIND_COMMAND, action="search", args={"query": " ".join(words[2:])})
    return Parsed(KIND_QUESTION)


async def enable_tv(env, device_id: str, user_token: str = TOKEN) -> None:
    owner = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    res = await owner.put(
        f"/v1/me/devices/{device_id}/voice",
        json={"enabled": True, "consent_version": CONSENT_VERSION},
    )
    assert res.status_code == 200


async def paired_tv(env, name="Den TV", token=TOKEN):
    device_id, device_token = await pair_device(env, name, user_token=token)
    await enable_tv(env, device_id, user_token=token)
    return device_id, as_device(env, device_token)


async def report(env, tv, screen="player"):
    await tv.post(
        "/v1/device/screen", json={"screen": screen, "changed_ago_ms": 0, "sampled_ago_ms": 0}
    )


def ack_task(tv, command_id, state="done", delay=0.0):
    async def run():
        await asyncio.sleep(delay)
        return await tv.post(
            f"/v1/device/commands/{command_id}/ack", json={"state": state, "reason": ""}
        )

    return asyncio.create_task(run())


async def poll_once(tv, wait_ms=500):
    return (await tv.get("/v1/device/commands", params={"wait_ms": wait_ms})).json()["commands"]


async def test_the_tv_poll_returns_a_queued_command_and_the_ack_is_recorded(remote_env):
    env = remote_env
    device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
    await asyncio.sleep(0.05)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    commands = await waiter
    ack = await tv.post(f"/v1/device/commands/{commands[0]['id']}/ack", json={"state": "done"})
    assert ack.status_code == 200 and ack.json() == {"id": commands[0]["id"], "ack": "done"}
    res = await phone
    assert res.status_code == 200
    body = res.json()
    assert body["kind"] == KIND_COMMAND and body["action"] == "pause"
    assert body["target"] == device
    assert len(commands) == 1
    assert commands[0]["action"] == "pause" and commands[0]["args"] == {}
    assert 0 < commands[0]["expires_ms"] <= 10_000
    assert body["ack"] == "done" and body["message"] is None
    assert env.svc.remote.records[commands[0]["id"]].ack == "done"


async def test_a_command_arrives_at_once_when_the_tv_is_already_polling(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=5000))
    await asyncio.sleep(0.02)
    start = time.monotonic()
    await env.phone.post("/v1/me/command", json={"text": "pause"})
    await waiter
    assert time.monotonic() - start < 1.0


async def test_an_empty_poll_is_held_then_answers_nothing(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    start = time.monotonic()
    assert await poll_once(tv, wait_ms=150) == []
    assert time.monotonic() - start >= 0.1


async def test_a_question_is_not_queued_and_the_phone_is_told_so(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    res = await env.phone.post("/v1/me/command", json={"text": "why is the sky blue"})
    assert res.json() == {
        "kind": KIND_QUESTION,
        "action": None,
        "args": {},
        "target": None,
        "ack": None,
        "message": None,
    }
    assert await poll_once(tv, wait_ms=0) == []


async def test_no_ack_in_time_answers_the_timeout_text_and_the_command_is_not_replayed(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
    await asyncio.sleep(0.02)
    res = await env.phone.post("/v1/me/command", json={"text": "pause"})
    commands = await waiter
    assert res.json()["ack"] is None and res.json()["message"] == dc.NO_ANSWER
    assert len(commands) == 1
    assert await poll_once(tv, wait_ms=0) == []


async def test_an_ack_of_failed_or_unsupported_is_reported_as_not_accepted(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    for state in ("failed", "unsupported"):
        waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
        await asyncio.sleep(0.02)
        phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
        commands = await waiter
        ack = await tv.post(f"/v1/device/commands/{commands[0]['id']}/ack", json={"state": state})
        assert ack.status_code == 200
        body = (await phone).json()
        assert body["ack"] == state and body["message"] == dc.NOT_ACCEPTED


async def test_an_expired_command_is_never_delivered(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    await asyncio.sleep(0.05)
    env.box.t += 11
    assert await poll_once(tv, wait_ms=0) == []
    body = (await phone).json()
    assert body["message"] == dc.NO_ANSWER


async def test_a_late_ack_after_the_phone_gave_up_does_not_change_the_answer(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
    await asyncio.sleep(0.02)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    commands = await waiter
    body = (await phone).json()
    assert body["message"] == dc.NO_ANSWER and body["ack"] is None
    late = await tv.post(f"/v1/device/commands/{commands[0]['id']}/ack", json={"state": "done"})
    assert late.status_code == 200
    assert (await poll_once(tv, wait_ms=0)) == []


async def test_a_second_ack_with_another_state_is_a_conflict(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
    await asyncio.sleep(0.02)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    commands = await waiter
    cid = commands[0]["id"]
    assert (
        await tv.post(f"/v1/device/commands/{cid}/ack", json={"state": "done"})
    ).status_code == 200
    assert (
        await tv.post(f"/v1/device/commands/{cid}/ack", json={"state": "done"})
    ).status_code == 200
    assert (
        await tv.post(f"/v1/device/commands/{cid}/ack", json={"state": "failed"})
    ).status_code == 409
    assert (await phone).json()["ack"] == "done"


async def test_a_reconnect_does_not_replay_a_command_already_sent(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
    await asyncio.sleep(0.02)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    assert len(await waiter) == 1
    assert await poll_once(tv, wait_ms=0) == []
    await phone


async def test_an_ack_for_another_devices_command_is_unknown(remote_env):
    env = remote_env
    _d1, tv1 = await paired_tv(env, "Den TV")
    _d2, tv2 = await paired_tv(env, "Bed TV")
    await report(env, tv1)
    waiter = asyncio.create_task(poll_once(tv1, wait_ms=2000))
    await asyncio.sleep(0.02)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    commands = await waiter
    res = await tv2.post(f"/v1/device/commands/{commands[0]['id']}/ack", json={"state": "done"})
    assert res.status_code == 404
    phone.cancel()


async def test_two_devices_the_latest_screen_report_is_the_target(remote_env):
    env = remote_env
    den, tv_den = await paired_tv(env, "Den TV")
    bed, tv_bed = await paired_tv(env, "Bed TV")
    await report(env, tv_den)
    await asyncio.sleep(0.02)
    await report(env, tv_bed)
    waiter = asyncio.create_task(poll_once(tv_bed, wait_ms=2000))
    await asyncio.sleep(0.02)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    commands = await waiter
    assert len(commands) == 1
    assert (await poll_once(tv_den, wait_ms=0)) == []
    await tv_bed.post(f"/v1/device/commands/{commands[0]['id']}/ack", json={"state": "done"})
    assert (await phone).json()["target"] == bed


async def test_another_users_device_is_never_targeted(remote_env):
    env = remote_env
    other_device, other_tv = await paired_tv(env, "Other TV", token=OTHER_TOKEN)
    await report(env, other_tv)
    res = await env.phone.post("/v1/me/command", json={"text": "pause"})
    assert res.json()["message"] == dc.NOT_CONNECTED
    assert res.json()["target"] is None
    assert await poll_once(other_tv, wait_ms=0) == []


async def test_a_tv_with_voice_off_is_never_targeted(remote_env):
    env = remote_env
    device, tv = await paired_tv(env)
    await report(env, tv)
    await env.client.put(f"/v1/me/devices/{device}/voice", json={"enabled": False})
    res = await env.phone.post("/v1/me/command", json={"text": "pause"})
    assert res.json()["message"] == dc.NOT_CONNECTED


async def test_no_connected_tv_answers_at_once_and_files_one_history_row(remote_env):
    env = remote_env
    start = time.monotonic()
    res = await env.phone.post("/v1/me/command", json={"text": "pause"})
    assert time.monotonic() - start < 1.0
    assert res.json()["message"] == dc.NOT_CONNECTED
    rows = env.svc.db.all("SELECT * FROM voice_commands")
    assert len(rows) == 1 and rows[0]["outcome"] == "refused"


async def test_a_tv_cannot_poll_or_ack_without_a_device_token(remote_env):
    env = remote_env
    res = await env.client.get("/v1/device/commands", params={"wait_ms": 0})
    assert res.status_code == 403
    ack = await env.client.post("/v1/device/commands/c_x/ack", json={"state": "done"})
    assert ack.status_code == 403


async def test_a_tv_with_voice_off_cannot_poll(remote_env):
    env = remote_env
    device, tv = await paired_tv(env)
    await env.client.put(f"/v1/me/devices/{device}/voice", json={"enabled": False})
    res = await tv.get("/v1/device/commands", params={"wait_ms": 0})
    assert res.status_code == 403


async def test_consent_off_leaves_no_target_for_the_phone_command(remote_env):
    env = remote_env
    device, tv = await paired_tv(env)
    await report(env, tv)
    await env.client.put(f"/v1/me/devices/{device}/voice", json={"enabled": False})
    res = await env.phone.post("/v1/me/command", json={"text": "pause"})
    assert res.json()["message"] == dc.NOT_CONNECTED
    assert env.svc.db.one("SELECT COUNT(*) n FROM device_voice WHERE enabled=1")["n"] == 0


async def test_the_phone_command_is_refused_while_voice_is_off_on_the_phone_device(remote_env):
    env = remote_env
    device, tv = await paired_tv(env)
    await report(env, tv)
    phone_device, phone_token = await pair_device(env, "Phone", user_token=TOKEN)
    phone = as_device(env, phone_token)
    res = await phone.post("/v1/me/command", json={"text": "pause"})
    assert res.status_code == 403


async def test_the_rate_limit_is_twenty_per_minute_per_user(remote_env):
    env = remote_env
    assert env.cfg.voice.remote_commands_per_min == 20
    _device, tv = await paired_tv(env)
    await report(env, tv)
    statuses = [
        (await env.phone.post("/v1/me/command", json={"text": "why"})).status_code
        for _ in range(20)
    ]
    assert set(statuses) == {200}
    limited = await env.phone.post("/v1/me/command", json={"text": "why"})
    assert limited.status_code == 429 and "retry-after" in {k.lower() for k in limited.headers}


async def test_the_command_is_filed_in_the_voice_history(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
    await asyncio.sleep(0.02)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "search for Dune"}))
    commands = await waiter
    assert commands[0]["action"] == "search" and commands[0]["args"] == {"query": "dune"}
    await tv.post(f"/v1/device/commands/{commands[0]['id']}/ack", json={"state": "done"})
    await phone
    hist = (await env.client.get("/v1/voice/commands")).json()["commands"]
    assert hist[0]["tool"] == "search" and hist[0]["outcome"] == "ok"
    assert hist[0]["text"] == "search for Dune"
    assert hist[0]["args"] == {"query": "dune"}


async def test_a_history_row_is_not_kept_when_retention_is_zero(remote_env):
    env = remote_env
    env.svc.voice.set_retention("owner", 0)
    _device, tv = await paired_tv(env)
    await report(env, tv)
    res = await env.phone.post("/v1/me/command", json={"text": "pause"})
    assert res.status_code == 200
    assert env.svc.db.one("SELECT COUNT(*) n FROM voice_commands")["n"] == 0


async def test_the_command_channel_is_off_while_voice_is_off_on_the_server(env):
    _device, tv = await paired_tv_off(env)
    assert (await env.client.post("/v1/me/command", json={"text": "pause"})).status_code == 404
    assert (await tv.get("/v1/device/commands", params={"wait_ms": 0})).status_code == 404


async def paired_tv_off(env):
    device_id, device_token = await pair_device(env, "Den TV")
    return device_id, as_device(env, device_token)


async def test_an_argument_with_an_address_or_too_long_text_is_refused(remote_env):
    env = remote_env
    with pytest.raises(dc.DeviceCommandError):
        env.svc.remote.check_args("search", {"query": "https://example.com/x"})
    with pytest.raises(dc.DeviceCommandError):
        env.svc.remote.check_args("search", {"query": "x" * 201})
    with pytest.raises(dc.DeviceCommandError):
        env.svc.remote.check_args("delete_all", {})
    with pytest.raises(dc.DeviceCommandError):
        env.svc.remote.check_args("pause", {"nested": {"a": 1}})
    with pytest.raises(dc.DeviceCommandError):
        env.svc.remote.check_args("seek", {"to_s": float("inf")})
    with pytest.raises(dc.DeviceCommandError):
        env.svc.remote.check_args("seek", {"to_s": float("nan")})


async def test_the_phone_session_cannot_ack_a_command(remote_env):
    env = remote_env
    res = await env.phone.post("/v1/device/commands/c_missing/ack", json={"state": "done"})
    assert res.status_code == 403


async def test_a_playback_execute_sends_the_action_to_the_tv_and_reports_the_ack(
    remote_env, monkeypatch
):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv, screen="player")
    store(env)
    fake_resolve(monkeypatch)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=2000))
    await asyncio.sleep(0.02)
    phone = asyncio.create_task(
        env.phone.post(
            "/v1/me/playback/resolve",
            json={"text": "skip this scene", "video_id": VID, "mode": "execute"},
        )
    )
    commands = await waiter
    assert commands[0]["action"] == "seek" and commands[0]["args"] == {"to_s": 30.0}
    await tv.post(f"/v1/device/commands/{commands[0]['id']}/ack", json={"state": "done"})
    body = (await phone).json()
    assert body["executed"]["ack"] == "done"
    assert body["executed"]["action"] == "seek"


async def test_a_playback_execute_without_a_tv_answers_not_connected(remote_env, monkeypatch):
    env = remote_env
    store(env)
    fake_resolve(monkeypatch)
    res = await env.phone.post(
        "/v1/me/playback/resolve", json={"text": "skip", "video_id": VID, "mode": "execute"}
    )
    assert res.status_code == 409 and res.json()["code"] == "not_connected"


async def test_a_browser_session_with_no_device_cannot_poll(remote_env):
    env = remote_env
    await paired_tv(env, "Den TV", token=TOKEN)
    res = await env.client.get("/v1/device/commands", params={"wait_ms": 0})
    assert res.status_code == 403


async def test_an_ack_of_a_command_never_delivered_to_the_tv_is_refused(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    await asyncio.sleep(0.05)
    queued = next(iter(env.svc.remote.records))
    res = await tv.post(f"/v1/device/commands/{queued}/ack", json={"state": "done"})
    assert res.status_code == 404
    phone.cancel()


async def test_a_command_queued_during_a_poll_wakes_it_and_a_second_poll_gets_nothing(remote_env):
    env = remote_env
    _device, tv = await paired_tv(env)
    await report(env, tv)
    waiter = asyncio.create_task(poll_once(tv, wait_ms=5000))
    await asyncio.sleep(0.02)
    start = time.monotonic()
    phone = asyncio.create_task(env.phone.post("/v1/me/command", json={"text": "pause"}))
    commands = await waiter
    assert time.monotonic() - start < 1.0
    assert len(commands) == 1
    assert await poll_once(tv, wait_ms=0) == []
    phone.cancel()
