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


def test_the_status_line_names_the_source_language_and_how_far_the_transcript_reaches():
    from utubot.watchalong.hearing import heard_kind, heard_line

    assert heard_line(*heard_kind("youtube_captions", "auto", None), "tr", None) == (
        "Hearing the video: captions (Turkish, automatic)"
    )
    assert heard_line(*heard_kind("youtube_captions", "manual", None), "en", None) == (
        "Hearing the video: captions (English, manual)"
    )
    assert heard_line(*heard_kind("youtube_captions", "auto", "client"), "tr", None) == (
        "Hearing the video: captions from the TV (Turkish, automatic)"
    )
    assert heard_line(*heard_kind("asr", None, None), "tr", 750.0) == (
        "Listening to the video: transcribed until 12:30 (Turkish, speech to text)"
    )


def test_catching_up_says_how_far_the_transcript_reaches_and_that_it_is_quiet():
    from utubot.watchalong.hearing import catching_up_line

    assert catching_up_line(2460.0, 2590.0) == (
        "Catching up: transcribed until 41:00, you are at 43:10. Quiet until then."
    )


def test_the_threshold_and_the_gap_are_in_words_from_the_gate_values():
    from utubot.watchalong.hearing import gap_words, threshold_words

    assert threshold_words(0.4) == "remarks need interest 0.40 or more"
    assert gap_words(89.6) == "at most one remark every 90 s of video"
    assert gap_words(0) == "no pause needed between remarks"


async def test_the_view_carries_the_transcript_line_the_persona_version_and_the_rules(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(16)
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["heard"]["line"] == "Hearing the video: captions from the TV (English, automatic)"
    assert view["persona"]["version"] >= 1
    assert view["persona"]["language"] == "English"
    assert view["persona"]["rules"]["threshold"].startswith("remarks need interest ")
    assert view["persona"]["rules"]["gap"].startswith("at most one remark every ")


async def test_every_text_remark_stores_one_reason_and_the_view_carries_it(env, stage):
    captions(env, VIDEO, talk(0, 60, step=6, length=6))  # continuous speech: no gap
    stage.script.replies["decision"] = [HIGH]
    await env.client.put("/v1/me/personas/mira", json={"no_gap_mode": "text"})
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    items = (await stage.events())["items"]
    shown = [i for i in items if i["state"] == "text"]
    assert shown and all(i["text_reason"] == "no_gap" for i in shown)
    row = env.svc.db.one("SELECT state, text_reason FROM utterances WHERE id=?", [shown[0]["id"]])
    assert (row["state"], row["text_reason"]) == ("text", "no_gap")


async def test_a_released_remark_has_no_text_reason(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    items = (await stage.events())["items"]
    released = [i for i in items if i["state"] == "released"]
    assert released and all(i["text_reason"] is None for i in released)


def test_each_text_reason_has_its_plain_words():
    from utubot.watchalong.hearing import text_reason_text

    assert text_reason_text("no_transcript") == "Shown, not spoken: no transcript of this part"
    assert text_reason_text("voice_failed") == "Shown, not spoken: the voice failed"
    assert text_reason_text(None) == "Shown, not spoken"


async def test_a_remark_whose_voice_fails_is_shown_with_the_voice_failed_reason(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    stage.voice.fail = True
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    items = (await stage.events())["items"]
    failed = [i for i in items if i["speech"] == "failed"]
    assert failed and all(
        (i["state"], i["text_reason"]) == ("text", "voice_failed") for i in failed
    )
    stage.voice.fail = False
