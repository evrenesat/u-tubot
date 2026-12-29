"""Watch along follows a film or series episode the TV plays, the same way it follows a YouTube video."""

from __future__ import annotations

from tests.wa_helpers import HIGH, JPEG, MARKER, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.watchalong.context import KIND_CAPTION
from utubot.watchalong.hearing import HEARD_READY, REASON_NO_TRANSCRIPT
from utubot.watchalong.prompts import SPOILER_GUARD

FILM = {
    "id": "f1a2b3c4d5",
    "name": "Farscape S04E13",
    "stream_url": "https://films.example.com/a.mkv",
}
EPISODE = {**FILM, "imdb": "tt0212671", "season": 4, "episode": 13}


async def test_a_film_is_the_playhead_and_the_session_shows_its_title(env, stage):
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30, film=FILM)
    session = stage.session()
    assert session.subject_key == "film:f1a2b3c4d5"
    assert session.title == "Farscape S04E13" and session.video_id == "f1a2b3c4d5"
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["tv"] is True
    assert view["subject"] == {"kind": "film", "title": "Farscape S04E13"}
    assert view["video"]["title"] == "Farscape S04E13"


async def test_a_series_episode_keys_its_notes_by_imdb_season_and_episode(env, stage):
    await stage.tv(position=0, film=EPISODE, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10, film=EPISODE)
    assert stage.session().subject_key == "film:imdb:tt0212671:4:13"


async def test_a_film_playhead_extrapolates_by_the_age_of_the_report(env, stage):
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.tv(position=100, film=FILM, duration=2700)
    stage.clock.advance(4)
    ph = stage.session().playhead()
    assert ph is not None and ph.subject.kind == "film"
    assert abs(ph.position_s - 104) < 0.5


async def test_a_paused_film_does_not_move(env, stage):
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.tv(position=250, film=FILM, duration=2700, paused=True)
    stage.clock.advance(30)
    assert stage.session().playhead().position_s == 250


async def test_a_menu_after_a_film_is_nothing_playing(env, stage):
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    res = await stage.tv_client.post("/v1/device/screen", json={"screen": "browse", "visible": []})
    assert res.status_code in (200, 202, 204)
    assert stage.session().playhead() is None


async def test_the_onset_position_of_a_film_is_its_position_when_the_viewer_spoke(env, stage):
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(50, film=FILM)
    session = stage.session()
    stage.clock.advance(1)
    await stage.tv(position=52, film=FILM, duration=2700)
    stage.current = 52
    at_onset = session._position_at_onset(1000.0)
    assert at_onset is not None and 50.0 <= at_onset <= 52.0
    assert session._position_at_onset(None) is None


async def test_a_film_with_captions_and_a_picture_reaches_a_remark(env, stage, monkeypatch):
    captions(env, FILM["id"], talk(0, 100, step=6, length=2))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="glance", strategy="live", frame_s=30)
    await stage.play(90, film=FILM)
    assert stage.script.of("frame") and stage.frames
    assert stage.script.of("decision")
    items = (await stage.events())["items"]
    assert any(i["kind"] == "remark" for i in items)


async def test_a_film_without_captions_or_a_picture_stays_quiet_unless_asked(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(120, film=FILM)
    assert stage.script.of("decision") == []
    session = stage.session()
    assert session.gate_reason in ("no_transcript", "no_captions")
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["note"] == view["heard"]["text"]
    assert not [i for i in (await stage.events())["items"] if i["kind"] == "remark"]
    await env.client.post("/v1/me/watch/ask", json={"text": "What is this?", "source": "text"})
    await stage.wa.settle()
    assert stage.script.of("answer")


async def test_a_film_frame_is_asked_from_the_film_and_a_picture_alone_makes_no_remark(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="glance", strategy="live", frame_s=30)
    await stage.play(60, film=FILM)
    assert stage.frames
    assert stage.script.of("decision") == []
    assert not [i for i in (await stage.events())["items"] if i["kind"] == "remark"]
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["note"] == view["heard"]["text"]


async def test_the_frame_request_for_a_film_carries_its_stream_from_the_latest_tv_state(
    env, stage, monkeypatch
):
    seen = []

    async def frame(state):
        seen.append(state)
        return JPEG

    monkeypatch.setattr(env.svc.screen_frames, "frame", frame)
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="glance", strategy="live", frame_s=30)
    await stage.play(40, film=FILM)
    assert seen and seen[0]["screen"] == "film"
    assert (
        seen[0]["film"]["id"] == FILM["id"] and seen[0]["film"]["stream_url"] == FILM["stream_url"]
    )


async def test_a_film_with_no_stream_on_the_tv_has_no_picture_and_does_not_count_a_failure(
    env, stage, monkeypatch
):
    calls = []

    async def frame(state):
        calls.append(state)
        return JPEG

    monkeypatch.setattr(env.svc.screen_frames, "frame", frame)
    await stage.tv(position=0, film={"id": FILM["id"], "name": "Farscape S04E13"}, duration=2700)
    await stage.start(depth="glance", strategy="live", frame_s=30)
    await stage.play(60, film={"id": FILM["id"], "name": "Farscape S04E13"})
    session = stage.session()
    assert calls == [] and session.vision_failures == 0


async def test_an_other_player_is_followed_by_its_title_and_keeps_its_own_key(env, stage):
    await stage.tv(position=0)
    other = {"screen": "other", "title": "Live stream", "position_s": 0, "duration_s": 3600}
    res = await stage.tv_client.post("/v1/device/screen", json=other)
    assert res.status_code in (200, 202, 204)
    await stage.start(depth="listen", strategy="live")
    await stage.wa.tick_all()
    session = stage.session()
    assert session.subject_key.startswith("other:")
    assert session.title == "Live stream"
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["subject"]["kind"] == "other"


async def test_a_film_without_captions_makes_no_transcript_request(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30, film=FILM)
    await stage.wa.settle()
    assert env.fetcher.calls == []
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM transcript_requests")["n"] == 0
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM jobs WHERE video_id=?", [FILM["id"]])["n"] == 0


async def test_an_other_player_without_an_id_says_it_has_no_transcript(env, stage):
    await stage.tv(position=0)
    other = {"screen": "other", "title": "Live stream", "position_s": 0, "duration_s": 3600}
    await stage.tv_client.post("/v1/device/screen", json=other)
    await stage.start(depth="listen", strategy="live")
    await stage.wa.tick_all()
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["heard"]["text"] == "No transcript for this player"


async def test_a_film_prompt_never_names_later_material(env, stage):
    captions(env, FILM["id"], talk(0, 100, step=6, length=2))
    lines = talk(0, 100, step=6, length=2)
    lines = [(s, e, f"{t} {MARKER}" if s > 300 else t) for s, e, t in lines]
    captions(env, FILM["id"], lines)
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(120, film=FILM)
    assert MARKER not in "\n".join(c.text for c in stage.script.calls)


async def test_the_spoiler_guard_is_in_the_prompt_for_films_and_other_players(env, stage):
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(5, film=FILM)
    assert SPOILER_GUARD in stage.session().system_text()
    other = {"screen": "other", "title": "Live stream", "position_s": 0, "duration_s": 3600}
    await stage.tv_client.post("/v1/device/screen", json=other)
    await stage.tv_client.post("/v1/device/screen", json=dict(other, position_s=5))
    await stage.wa.tick_all()
    assert SPOILER_GUARD in stage.session().system_text()


async def test_the_spoiler_guard_is_not_added_to_a_youtube_prompt(env, stage):
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(5)
    assert SPOILER_GUARD not in stage.session().system_text()


async def test_a_film_uses_the_scene_analysis_a_watched_cut_stored_for_its_release(env, stage):
    import json

    seg = {
        "segment_id": "S1",
        "start": 100.0,
        "end": 112.0,
        "visual_summary": "A crane lifts a girder.",
        "labels": {"kind": "other", "on_screen_text": "OPENING DAY", "same_as_previous": False},
        "analysis_provenance": {"seen": True},
    }
    env.svc.db.execute(
        "INSERT INTO scene_descriptions(cache_key,video_id,video_sha256,settings_key,model,prompt_hash,transcript_hash,json,created_at)"
        " VALUES('kf',?,?,?,?,?,?,?,?)",
        [FILM["id"], "sha", "sk", "m", "p", "t", json.dumps({"segments": [seg]}), 1.0],
    )
    env.svc.cfg.watchalong.prewatch_commit_s = 0
    env.svc.cfg.watchalong.tick_s = 0.01
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="prewatch")
    await stage.play(60, film=FILM)
    assert stage.session().visible(kinds=["scene"]) == []
    await stage.play(130, film=FILM)
    for _ in range(40):
        await stage.wa.tick_all()
        await stage.wa.settle()
        if stage.session().visible(kinds=["scene"]):
            break
    scenes = stage.session().visible(kinds=["scene"])
    assert scenes and "A crane lifts a girder." in scenes[0].text
    assert stage.script.of("frame") == []


TV_LINES = {
    10.0: "line at ten",
    14.0: "line at fourteen",
    20.0: "line at twenty",
    40.0: "line at forty",
    46.0: "line at forty six",
    52.0: "line at fifty two",
    58.0: "line at fifty eight",
    63.0: "line not played yet",
}


async def test_a_film_is_heard_from_the_subtitle_lines_the_tv_sends(env, stage):
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    position = 0.0
    while position < 60.0:
        position = min(60.0, position + 5.0)
        stage.clock.advance(5.0)
        near = [
            {"t_s": t_s, "text": text}
            for t_s, text in sorted(TV_LINES.items())
            if position - 20.0 <= t_s <= position + 5.0
        ]
        await stage.tv(position=position, film={**FILM, "subtitles_near": near}, duration=2700)
        stage.current = position
        await stage.wa.tick_all()
        await stage.wa.settle()
    session = stage.session()
    assert session.hear(session.position_s).state == HEARD_READY
    texts = [item.text for item in session.visible(kinds=[KIND_CAPTION])]
    assert "line at ten" in texts and "line at twenty" in texts and "line at fifty two" in texts
    assert "line not played yet" not in texts
    assert not session.watched.contains(63.0, 67.0)
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["heard"]["state"] == "ready"


async def test_a_film_without_subtitle_lines_stays_quiet(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(120, film=FILM)
    session = stage.session()
    assert session.hear(session.position_s).reason == REASON_NO_TRANSCRIPT
    assert stage.script.of("decision") == []
    assert not [i for i in (await stage.events())["items"] if i["kind"] == "remark"]


async def test_a_stored_film_transcript_wins_over_the_tv_lines(env, stage):
    stored = talk(0, 10, step=6, length=2)
    captions(env, FILM["id"], stored)
    near = [{"t_s": 3.0, "text": "a line the tv sent"}]
    await stage.tv(position=0, film={**FILM, "subtitles_near": near}, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30, film={**FILM, "subtitles_near": near})
    session = stage.session()
    assert [text for _, _, text in session.segments()] == [text for _, _, text in stored]


async def test_a_film_never_shows_the_youtube_block_message(env, stage):
    from tests.test_audio_fallback import CAPTION_COOLDOWN_S
    from utubot.youtube import CLASS_CAPTIONS, REASON_RATE_LIMITED

    env.svc.gate.report_block(REASON_RATE_LIMITED, CAPTION_COOLDOWN_S, CLASS_CAPTIONS)
    await stage.tv(position=0, film=FILM, duration=2700)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30, film=FILM)
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert "YouTube" not in view["heard"]["text"]
    assert view["heard"]["reason"] != "blocked"
