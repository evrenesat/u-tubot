"""Watch along only remarks on what the persona has heard, says how far it has heard, and reloads a saved persona."""

from __future__ import annotations

from tests.wa_helpers import HIGH, VIDEO, WaClock, captions, cfg, stage, talk  # noqa: F401
from utubot.watchalong.context import KIND_TRANSCRIPT
from utubot.watchalong.hearing import (
    REASON_BLOCKED,
    REASON_NO_TRANSCRIPT,
    REASON_NOT_HEARD,
    heard_state,
)
from utubot.youtube import CLASS_CAPTIONS, REASON_RATE_LIMITED


def heard(**kw):
    base = dict(
        position_s=10.0,
        heard_until_s=None,
        tolerance_s=20.0,
        have_video=True,
        have_segments=False,
        waiting=False,
        blocked_for_s=None,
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
    blocked = heard(blocked_for_s=100.0)
    assert blocked.state == "blocked" and blocked.reason == REASON_BLOCKED
    assert blocked.text == "Blocked: YouTube is limiting this server, retrying in 01:40"
    assert heard(no_captions=True).text == "No captions found"


async def test_a_block_at_real_clock_size_shows_a_countdown_not_a_clock_time(env, stage):
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    env.svc.gate.report_block(REASON_RATE_LIMITED, 100.0, CLASS_CAPTIONS)
    await stage.wa.tick_all()
    view = stage.session().view()["heard"]
    assert view["state"] == "blocked"
    assert view["text"] == "Blocked: YouTube is limiting this server, retrying in 01:40"


def test_captions_found_but_no_spoken_line_heard_yet_is_waiting_not_no_transcript():
    h = heard(have_segments=True, position_s=4.0)
    assert (h.state, h.reason) == ("waiting", REASON_NOT_HEARD)
    assert h.text == "Captions found: waiting for the first spoken line"


def test_no_segments_and_not_waiting_is_no_transcript():
    h = heard(have_segments=False, waiting=False)
    assert (h.state, h.reason) == ("none", REASON_NO_TRANSCRIPT)
    assert h.text == "Listening to the video: no transcript"


def test_no_video_playing_shows_no_text():
    h = heard(have_video=False, have_segments=True)
    assert h.text == "" and h.state == "none"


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
    row = stage.env.svc.db.one(
        "SELECT speak_at_position, position_s FROM utterances WHERE id=?", [remarks[0]["id"]]
    )
    speak_at = row["speak_at_position"]
    assert speak_at > row["position_s"]
    assert not any(s < speak_at < e for s, e, _ in talk(0, 80, step=6, length=2))


async def test_the_reload_notice_expires_after_the_configured_time_and_the_page_is_told(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    pid = (await env.client.get("/v1/me/personas")).json()["items"][0]["id"]
    await env.client.put(f"/v1/me/personas/{pid}", json={"system_prompt": "Mira, edited again."})
    await stage.play(10)
    session = stage.session()
    assert session.view()["persona"]["notice"]
    reload_notice_s = env.svc.watchalong.cfg.watchalong.reload_notice_s
    calls: list[float] = []
    before = session.d.changed

    def recording() -> None:
        calls.append(stage.clock())
        before()

    session.d.changed = recording
    await stage.play(10 + reload_notice_s - 10)
    assert session.view()["persona"]["notice"]
    assert calls == []
    await stage.play(10 + reload_notice_s + 10)
    assert session.view()["persona"]["notice"] is None
    assert len(calls) == 1


async def test_a_transcript_line_the_viewer_has_lived_through_reaches_the_prompt(env, stage):
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    session = stage.session()
    session.seen_until_s = 30.0
    session.d.ctx.add(
        session.subject_key,
        KIND_TRANSCRIPT,
        5.0,
        8.0,
        "a spoken line from the transcript",
        source="transcript",
    )
    assert "a spoken line from the transcript" in session.assembled_context()


async def test_a_piece_whose_last_line_ends_early_still_counts_as_heard_while_the_playhead_is_inside_it(
    env, stage
):
    from utubot.captions.asr import ASRResult
    from utubot.captions.chunking import Span
    from utubot.captions.types import Segment

    env.fetcher.text = None
    await stage.tv(position=0, duration=3000.0)
    await stage.start(depth="listen", strategy="live")
    result = ASRResult(
        words=[],
        language="tr",
        segments=[Segment(10.0, 12.0, "birinci")],
        engine="mac",
    )
    env.svc.watchalong.deps.parts.put(VIDEO, Span(0, 0.0, 600.0), result, None)
    await stage.play(20)
    h = stage.session().hear(590.0)
    assert h.state == "ready" and h.heard_until_s == 600.0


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
