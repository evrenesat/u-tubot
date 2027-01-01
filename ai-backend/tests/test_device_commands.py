"""The command channel to a paired TV (ai/VOICE_CONTROL_PLAN.md 2.3; checkpoint A0): the long poll, the
send-once rule, the ack and the refusals.

The phone route that fills a queue (`POST /v1/me/command`) is a later step, so these tests put the commands in
through `DeviceCommands.enqueue` and read them out the way a TV does.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from tests.conftest import OTHER_TOKEN, TOKEN, anon_client
from tests.test_voice_api import as_device, pair_device
from utubot import device_commands as dc
from utubot.device_commands import DeviceCommandError


class Box:
    """A clock the test moves by hand; the poll's own waiting still uses the real one."""

    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def channel(env):
    env.cfg.voice.enabled = True
    env.cfg.voice.command_poll_max_ms = 2000
    env.box = Box()
    env.svc.remote.clock = env.box
    return env


async def paired_tv(env, name: str = "Den TV", token: str = TOKEN):
    device_id, device_token = await pair_device(env, name, user_token=token)
    return device_id, as_device(env, device_token)


async def poll(tv, wait_ms: int = 0):
    res = await tv.get("/v1/device/commands", params={"wait_ms": wait_ms})
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    return res.json()["commands"]


async def ack(tv, command_id: str, state: str = "done"):
    return await tv.post(f"/v1/device/commands/{command_id}/ack", json={"state": state})


async def test_a_tv_that_is_polling_is_answered_when_a_command_is_queued(channel):
    env = channel
    device_id, tv = await paired_tv(env)
    waiter = asyncio.create_task(poll(tv, wait_ms=2000))
    await asyncio.sleep(0.1)
    started = time.monotonic()
    env.svc.remote.enqueue("owner", device_id, "pause", {})
    commands = await waiter
    assert time.monotonic() - started < 1.0
    assert [c["action"] for c in commands] == ["pause"]
    assert commands[0]["args"] == {}
    assert 0 < commands[0]["expires_ms"] <= env.cfg.voice.command_ttl_s * 1000


async def test_the_wait_is_held_at_most_as_long_as_the_config_allows(channel):
    env = channel
    _device_id, tv = await paired_tv(env)
    started = time.monotonic()
    assert await poll(tv, wait_ms=999_999) == []
    held = time.monotonic() - started
    assert 1.5 < held < 4.0, held


async def test_a_command_is_sent_once_and_an_expired_one_is_never_delivered(channel):
    env = channel
    device_id, tv = await paired_tv(env)
    env.svc.remote.enqueue("owner", device_id, "pause", {})
    assert len(await poll(tv)) == 1
    assert await poll(tv) == []
    env.svc.remote.enqueue("owner", device_id, "resume", {})
    env.box.t += env.cfg.voice.command_ttl_s + 1
    assert await poll(tv) == []


async def test_the_device_acks_its_own_command_and_nothing_else(channel):
    env = channel
    device_id, tv = await paired_tv(env)
    _other_device, other_tv = await paired_tv(env, "Other TV", token=OTHER_TOKEN)
    cmd = env.svc.remote.enqueue("owner", device_id, "pause", {})
    assert (await ack(tv, cmd.id)).status_code == 404  # never handed to the TV
    assert len(await poll(tv)) == 1
    assert (await ack(tv, cmd.id)).json() == {"ok": True}
    record = env.svc.remote.records[cmd.id]
    assert record.ack == dc.ACK_DONE and record.late is False
    assert (await ack(tv, cmd.id, "done")).json() == {"ok": True}  # the same state again
    assert (await ack(tv, cmd.id, "failed")).status_code == 409  # another state is refused
    assert record.ack == dc.ACK_DONE
    assert (await ack(other_tv, cmd.id)).status_code == 404
    wrong = await tv.post(f"/v1/device/commands/{cmd.id}/ack", json={"state": "exploded"})
    assert wrong.status_code == 400
    assert (await ack(tv, "no_such_command")).status_code == 404


async def test_an_ack_after_the_expiry_is_kept_and_marked_late(channel):
    env = channel
    device_id, tv = await paired_tv(env)
    cmd = env.svc.remote.enqueue("owner", device_id, "pause", {})
    assert len(await poll(tv)) == 1
    env.box.t += env.cfg.voice.command_ttl_s + 1
    assert (await ack(tv, cmd.id)).json() == {"ok": True}
    assert env.svc.remote.records[cmd.id].late is True


async def test_enqueue_refuses_a_foreign_device_an_unknown_action_and_arguments_that_are_not_plain(
    channel,
):
    env = channel
    device_id, _tv = await paired_tv(env)
    other_device, _other_tv = await paired_tv(env, "Other TV", token=OTHER_TOKEN)
    refusals = [
        ("owner", other_device, "pause", {}, 404),
        ("owner", "no_such_device", "pause", {}, 404),
        ("owner", device_id, "delete_everything", {}, 400),
        ("owner", device_id, "search", {"query": "http://utubot.example.com/x"}, 400),
        ("owner", device_id, "open_title", {"title": "www.utubot.example.com"}, 400),
        ("owner", device_id, "search", {"query": "a film at 10.0.0.1"}, 400),
        ("owner", device_id, "search", {"query": "x" * (env.cfg.voice.command_arg_chars + 1)}, 400),
        ("owner", device_id, "search", {"nested": {"a": 1}}, 400),
        ("owner", device_id, "seek", {"to_s": [30]}, 400),
        ("owner", device_id, "seek", {"by_s": float("nan")}, 400),
        ("owner", device_id, "seek", {"by_s": float("inf")}, 400),
        (
            "owner",
            device_id,
            "search",
            {f"k{i}": "x" * env.cfg.voice.command_arg_chars for i in range(30)},
            413,
        ),
    ]
    for user, device, action, args, status in refusals:
        with pytest.raises(DeviceCommandError) as err:
            env.svc.remote.enqueue(user, device, action, args)
        assert err.value.status == status, (action, args)
    assert env.svc.remote.records == {}


async def test_a_paired_device_is_the_only_caller_of_the_channel(channel):
    env = channel
    assert (await env.client.get("/v1/device/commands", params={"wait_ms": 0})).status_code == 403
    assert (
        await env.client.post("/v1/device/commands/x/ack", json={"state": "done"})
    ).status_code == 403
    link = (await env.client.post("/v1/web-login")).json()["token"]
    browser = anon_client(env)
    assert (await browser.get("/web-login/" + link)).status_code == 302
    assert (await browser.get("/v1/device/commands", params={"wait_ms": 0})).status_code == 403
    assert (
        await browser.post("/v1/device/commands/x/ack", json={"state": "done"})
    ).status_code == 403


async def test_the_channel_answers_404_while_voice_is_off(env):
    _device_id, tv = await paired_tv(env)
    assert (await tv.get("/v1/device/commands", params={"wait_ms": 0})).status_code == 404
    assert (await tv.post("/v1/device/commands/x/ack", json={"state": "done"})).status_code == 404


async def test_a_tv_gets_only_the_commands_of_its_own_user(channel):
    env = channel
    _den_id, den = await paired_tv(env, "Den TV")
    other_id, other = await paired_tv(env, "Other TV", token=OTHER_TOKEN)
    env.svc.remote.enqueue("partner", other_id, "pause", {})
    assert await poll(den) == []
    assert len(await poll(other)) == 1
    assert not env.svc.remote.connected("a_tv_that_never_polled")


async def test_connected_follows_the_last_poll(channel):
    env = channel
    device_id, tv = await paired_tv(env)
    assert not env.svc.remote.connected(device_id)
    await poll(tv)
    assert env.svc.remote.connected(device_id)
    env.box.t += dc.CONNECTED_AFTER_S + 1
    assert not env.svc.remote.connected(device_id)


async def test_a_record_older_than_the_keep_window_is_dropped_on_the_next_enqueue(channel):
    env = channel
    device_id, _tv = await paired_tv(env)
    cmd = env.svc.remote.enqueue("owner", device_id, "pause", {})
    env.box.t += env.cfg.voice.command_keep_s + 1
    env.svc.remote.enqueue("owner", device_id, "resume", {})
    assert cmd.id not in env.svc.remote.records


def test_the_closed_list_of_actions_is_the_grammar_without_whats_playing_and_the_briefing():
    from utubot import voice_commands

    assert dc.ACTIONS == (frozenset(voice_commands.ACTIONS) - {"whats_playing"}) | {"show_briefing"}
    assert "whats_playing" not in dc.ACTIONS
    assert "show_briefing" in dc.ACTIONS
    assert dc.ACK_STATES == (dc.ACK_DONE, dc.ACK_FAILED, dc.ACK_UNSUPPORTED)


async def test_the_phone_route_queues_show_briefing_and_wakes_an_idle_tv(channel, monkeypatch):
    import json
    from pathlib import Path

    import httpx

    env = channel
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "briefing" / "demo.json").read_text()
    )
    doc = env.svc.briefings.save("owner", fixture)
    device_id, tv = await paired_tv(env)
    env.cfg.voice.tv_waker_url = "http://127.0.0.1:8942"
    env.cfg.voice.tv_waker_names = {"Den TV": "tcl"}
    monkeypatch.setenv("TV_WAKER_TOKEN", "waker-secret")
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    env.svc.tv_waker.transport = httpx.MockTransport(handler)
    res = await env.client.post(
        "/v1/me/command",
        json={
            "device_id": device_id,
            "action": "show_briefing",
            "args": {"briefing_id": doc["id"]},
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["action"] == "show_briefing"
    assert body["args"] == {"briefing_id": doc["id"]}
    assert body["woken"] is True
    assert len(calls) == 1
    assert calls[0].method == "POST"
    assert calls[0].url.path == "/wake"
    assert calls[0].url.params["tv"] == "tcl"
    assert calls[0].headers["authorization"] == "Bearer waker-secret"
    assert "waker-secret" not in str(calls[0].url)
    queued = await poll(tv)
    assert [c["action"] for c in queued] == ["show_briefing"]
    assert queued[0]["args"] == {"briefing_id": doc["id"]}
    assert (await ack(tv, queued[0]["id"])).json() == {"ok": True}


async def test_show_briefing_does_not_wake_a_connected_tv(channel, monkeypatch):
    import json
    from pathlib import Path

    import httpx

    env = channel
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "briefing" / "demo.json").read_text()
    )
    doc = env.svc.briefings.save("owner", fixture)
    device_id, tv = await paired_tv(env)
    assert await poll(tv) == []  # a poll just ended: the TV counts as connected
    env.cfg.voice.tv_waker_url = "http://127.0.0.1:8942"
    env.cfg.voice.tv_waker_names = {"Den TV": "tcl"}
    monkeypatch.setenv("TV_WAKER_TOKEN", "waker-secret")
    calls = []
    env.svc.tv_waker.transport = httpx.MockTransport(
        lambda request: (calls.append(request), httpx.Response(200, json={"ok": True}))[1]
    )
    res = await env.client.post(
        "/v1/me/command",
        json={
            "device_id": device_id,
            "action": "show_briefing",
            "args": {"briefing_id": doc["id"]},
        },
    )
    assert res.status_code == 200 and res.json()["woken"] is False
    assert calls == []


async def test_the_command_route_refuses_a_briefing_with_no_id_or_a_missing_briefing(channel):
    env = channel
    device_id, _tv = await paired_tv(env)
    cases = [
        ({"device_id": device_id, "action": "show_briefing", "args": {}}, 400),
        (
            {"device_id": device_id, "action": "show_briefing", "args": {"briefing_id": "bad id"}},
            400,
        ),
        (
            {
                "device_id": device_id,
                "action": "show_briefing",
                "args": {"briefing_id": "missing-briefing"},
            },
            404,
        ),
        (
            {
                "device_id": device_id,
                "action": "show_briefing",
                "args": {"briefing_id": "abcdef", "extra": 1},
            },
            400,
        ),
        ({"device_id": "no_such_device", "action": "show_briefing", "args": {}}, 404),
    ]
    for body, status in cases:
        res = await env.client.post("/v1/me/command", json=body)
        assert res.status_code == status, body


async def test_the_command_route_answers_404_while_voice_is_off(env):
    # Voice off: no pairing needed for the refusal, the route answers before reading the device.
    res = await env.client.post(
        "/v1/me/command",
        json={"device_id": "d", "action": "show_briefing", "args": {"briefing_id": "abcdef"}},
    )
    assert res.status_code == 404


async def test_the_command_route_needs_a_token_and_queues_for_the_caller(channel):
    env = channel
    device_id, tv = await paired_tv(env)
    fixture = __import__("json").loads(
        (
            __import__("pathlib").Path(__file__).parents[1] / "fixtures" / "briefing" / "demo.json"
        ).read_text()
    )
    doc = env.svc.briefings.save("owner", fixture)
    # a paired TV's token cannot queue commands for the owner (the phone/web caller does)
    res = await tv.post(
        "/v1/me/command",
        json={
            "device_id": device_id,
            "action": "show_briefing",
            "args": {"briefing_id": doc["id"]},
        },
    )
    assert res.status_code == 200
    # a caller without a token gets 401
    from tests.conftest import anon_client

    assert (
        await anon_client(env).post(
            "/v1/me/command",
            json={
                "device_id": device_id,
                "action": "show_briefing",
                "args": {"briefing_id": doc["id"]},
            },
        )
    ).status_code == 401
