"""Live watch along from end to end with a scripted TV, a scripted model and a fake voice."""

from __future__ import annotations

from tests.wa_helpers import HIGH, LOW, VIDEO, captions, cfg, stage, talk  # noqa: F401


async def test_a_high_interest_remark_is_spoken_and_a_low_one_is_held_back(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [LOW, HIGH]
    await stage.tv(position=0)
    view = await stage.start(depth="listen", strategy="live")
    assert view["state"] == "watching" and view["strategy"]["used"] == "live"

    await stage.play(16)
    held = (await stage.events())["items"]
    assert [(i["kind"], i["state"], i["drop_reason"]) for i in held if i["state"] == "dropped"] == [
        ("remark", "dropped", "below_threshold")
    ]

    await stage.play(30)
    items = (await stage.events())["items"]
    released = [i for i in items if i["state"] == "released"]
    assert [i["text"] for i in released] == ["That is a bold claim about bridges."]
    assert released[0]["speech"] == "ready"
    assert stage.voice.spoken[0][1] == "Luna"  # Mira's voice

    audio = await env.client.get(f"/v1/me/watch/utterances/{released[0]['id']}/speech")
    assert audio.status_code == 200 and audio.content.startswith(b"MP3[That is a bold")
    # the remark was planned inside a gap, not over a spoken line
    row = env.svc.db.one("SELECT speak_at_position FROM utterances WHERE id=?", [released[0]["id"]])
    at = row["speak_at_position"]
    assert not any(s < at < e for s, e, _ in talk(0, 80, step=6, length=2))


async def test_a_high_interest_remark_is_shown_not_spoken_over_a_line_in_text_mode(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await set_no_gap_mode(env, "text")
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    items = (await stage.events())["items"]
    remarks = [i for i in items if i["kind"] == "remark"]
    assert [i["state"] for i in remarks] == ["text"]
    assert not [i for i in items if i["state"] == "released"]


async def test_a_remark_with_no_gap_is_shown_as_text_when_the_persona_says_so(env, stage):
    captions(env, VIDEO, talk(0, 60, step=6, length=6))  # continuous speech
    stage.script.replies["decision"] = [HIGH]
    await set_no_gap_mode(env, "text")
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    items = (await stage.events())["items"]
    assert [i["state"] for i in items if i["kind"] == "remark"] == ["text"]
    assert items[0]["speech"] == "none"
    assert items[0]["drop_reason"] == "no_gap_text"
    assert stage.voice.spoken == []


async def test_speak_mode_says_a_remark_at_the_playhead_once_the_gap_wait_has_passed(env, stage):
    captions(env, VIDEO, talk(0, 60, step=6, length=6))  # continuous speech
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    remarks = [i for i in (await stage.events())["items"] if i["kind"] == "remark"]
    assert [i["state"] for i in remarks] == ["released"]
    assert remarks[0]["drop_reason"] is None
    row = env.svc.db.one(
        "SELECT speak_at_position, position_s FROM utterances WHERE id=?", [remarks[0]["id"]]
    )
    assert row["speak_at_position"] == row["position_s"]
    assert stage.voice.spoken and stage.voice.spoken[0][0] == "That is a bold claim about bridges."


async def test_no_decision_is_asked_once_the_playhead_is_past_what_was_heard(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(20)
    before = len(stage.script.of("decision"))
    await stage.tv(position=400)
    stage.current = 400.0
    await stage.wa.tick_all()
    await stage.wa.settle()
    assert len(stage.script.of("decision")) == before
    assert stage.session().view()["heard"]["state"] == "partial"
    await stage.play(412)
    assert len(stage.script.of("decision")) > before


async def set_no_gap_mode(env, mode: str) -> None:
    res = await env.client.put("/v1/me/personas/mira", json={"no_gap_mode": mode})
    assert res.status_code == 200, res.text


async def test_a_scheduled_remark_that_waits_too_long_is_dropped_as_late(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(6)
    row = env.svc.db.one("SELECT id FROM utterances WHERE state='scheduled'")
    assert row is not None
    env.svc.db.execute(
        "UPDATE utterances SET speak_at_position=500, expires_position=16 WHERE id=?", [row["id"]]
    )
    await stage.play(25)
    got = env.svc.db.one("SELECT state, drop_reason FROM utterances WHERE id=?", [row["id"]])
    assert (got["state"], got["drop_reason"]) == ("dropped", "late")


async def test_a_paused_video_gets_no_decisions_and_remarks_wait_for_the_cooldown(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(40)
    first = len(stage.script.of("decision"))
    assert first and len([i for i in (await stage.events())["items"] if i["kind"] == "remark"]) == 1
    await stage.play(70, paused=True)
    assert len(stage.script.of("decision")) == first  # paused: the gate stays shut
    await stage.play(80, paused=False)
    assert (
        len([i for i in (await stage.events())["items"] if i["kind"] == "remark"]) == 1
    )  # 90 s cooldown


async def test_quiet_and_more_are_applied_by_button_and_by_phrase(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    quiet = await env.client.put("/v1/me/watch", json={"state": "quiet", "quiet_s": 600})
    assert quiet.json()["state"] == "quiet"
    await stage.play(40)
    assert stage.script.of("decision") == []
    said = await env.client.post("/v1/me/watch/ask", json={"text": "More!", "source": "voice"})
    assert said.status_code == 202 and said.json()["command"] == "more"
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["state"] == "watching" and view["talk_delta"] == 15
    await stage.play(60)
    assert stage.script.of("decision")
    assert stage.script.of("answer") == []  # a control phrase makes no model call


async def test_feedback_late_raises_the_bar_and_a_failed_voice_leaves_text(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    stage.voice.fail = True
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    item = next(i for i in (await stage.events())["items"] if i["kind"] == "remark")
    assert item["state"] == "text" and item["speech"] == "failed"
    ok = await env.client.put(f"/v1/me/watch/utterances/{item['id']}", json={"feedback": "late"})
    assert ok.status_code == 200
    assert stage.session().bias > 0
    bad = await env.client.put(f"/v1/me/watch/utterances/{item['id']}", json={"feedback": "loud"})
    assert bad.status_code == 400


async def test_feedback_good_lowers_the_bar_down_to_the_limit(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    item = next(i for i in (await stage.events())["items"] if i["kind"] == "remark")
    before = stage.session().bias
    ok = await env.client.put(f"/v1/me/watch/utterances/{item['id']}", json={"feedback": "good"})
    assert ok.status_code == 200
    assert stage.session().bias < before
    for _ in range(20):
        again = await env.client.put(
            f"/v1/me/watch/utterances/{item['id']}", json={"feedback": "good"}
        )
        assert again.status_code == 200
    assert stage.session().bias >= -0.3


async def test_the_session_survives_a_restart_and_keeps_its_place(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    await stage.tv(position=0)
    started = await stage.start(depth="listen", strategy="live")
    await stage.play(50)
    seen = stage.session().seen_until_s
    assert seen >= 50
    wa = env.svc.watchalong
    wa.sessions.clear()
    wa.restore()
    again = wa.session_of("owner")
    assert again is not None and again.id == started["id"] and again.seen_until_s == seen
    assert again.prefix is None
    await wa.tick_all()
    assert (
        again.prefix is not None and again.prefix.entries
    )  # the log was rebuilt from the stored notes
    await stage.play(70)
    assert again.seen_until_s >= 70


async def test_stopping_ends_the_session_and_leaves_the_history(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    assert (await env.client.delete("/v1/me/watch")).status_code == 204
    assert (await env.client.get("/v1/me/watch")).json()["session"] is None
    after = await env.client.get("/v1/me/watch/events", params={"after": 0})
    assert [i["kind"] for i in after.json()["items"]]  # the remarks stay readable
    assert (await env.client.put("/v1/me/watch", json={"state": "quiet"})).status_code == 409
