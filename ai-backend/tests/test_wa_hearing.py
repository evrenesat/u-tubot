"""Watch along only remarks on what the persona has heard, says how far it has heard, and reloads a saved persona."""

from __future__ import annotations

from tests.wa_helpers import HIGH, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.watchalong.hearing import REASON_NOT_HEARD, heard_state


def heard(**kw):
    base = dict(
        position_s=10.0,
        heard_until_s=None,
        tolerance_s=20.0,
        waiting=False,
        blocked_until=None,
        now=0.0,
        no_captions=False,
    )
    base.update(kw)
    return heard_state(**base)


def test_heard_is_ready_while_the_playhead_is_within_the_tolerance_of_the_heard_point():
    h = heard(position_s=30.0, heard_until_s=25.0)
    assert (h.state, h.reason, h.text) == ("ready", "", "Heard up to 00:25")


def test_heard_is_partial_when_the_playhead_is_past_the_tolerance():
    h = heard(position_s=60.0, heard_until_s=25.0)
    assert h.state == "partial" and h.reason == REASON_NOT_HEARD
    assert h.text == "Heard up to 00:25, not yet this far"


def test_the_status_texts_for_waiting_blocked_and_no_captions():
    assert heard(waiting=True).text == "Listening to the video: not yet (waiting for captions)"
    blocked = heard(blocked_until=1100.0, now=1000.0)
    assert blocked.state == "blocked"
    assert blocked.text == "Blocked: YouTube is limiting this server, retrying at 18:20"
    assert heard(no_captions=True).text == "No captions found"


async def test_no_remark_is_asked_for_while_the_captions_are_not_there(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    view = await stage.start(depth="listen", strategy="live")
    assert view["heard"]["state"] in ("none", "waiting")
    await stage.play(30)
    assert stage.script.of("decision") == []
    items = (await stage.events())["items"]
    assert not [i for i in items if i["kind"] == "remark" and i["state"] == "released"]


async def test_the_session_view_reports_how_far_the_persona_has_heard(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(16)
    res = await env.client.get("/v1/me/watch")
    heard_view = res.json()["session"]["heard"]
    assert heard_view["state"] == "ready"
    assert heard_view["heard_until_s"] is not None
    assert heard_view["text"].startswith("Heard up to ")


async def test_a_saved_persona_reloads_mid_watch_and_announces_the_new_version(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    pid = (await env.client.get("/v1/me/personas")).json()["items"][0]["id"]
    res = await env.client.put(f"/v1/me/personas/{pid}", json={"system_prompt": "Mira, edited."})
    assert res.status_code == 200, res.text
    new_version = res.json()["version"]
    await stage.play(10)
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["persona"]["version"] == new_version
    assert view["persona"]["notice"] == f"Updated to v{new_version}"


async def test_no_gap_mode_is_validated_and_defaults_to_speak(env):
    pid = (await env.client.get("/v1/me/personas")).json()["items"][0]["id"]
    res = await env.client.put(f"/v1/me/personas/{pid}", json={"no_gap_mode": "shout"})
    assert res.status_code == 400
    res = await env.client.put(f"/v1/me/personas/{pid}", json={"no_gap_mode": "text"})
    assert res.status_code == 200 and res.json()["no_gap_mode"] == "text"
    res = await env.client.put(f"/v1/me/personas/{pid}", json={"no_gap_mode": ""})
    assert res.status_code == 200 and res.json()["no_gap_mode"] == "speak"


async def test_a_quiet_gap_within_the_wait_is_used_before_no_gap_mode_applies(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    items = (await stage.events())["items"]
    remarks = [i for i in items if i["kind"] == "remark"]
    assert remarks and all(i["drop_reason"] != "no_gap_text" for i in remarks)
    assert [i["state"] for i in remarks] == ["released"]
