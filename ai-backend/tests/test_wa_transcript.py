"""Watch along meets a video: the resolver runs, one caption request, speech to text starts by itself."""

from __future__ import annotations

import asyncio

from tests.wa_helpers import VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.transcript_source import STATE_TRANSCRIBING, STATE_UNAVAILABLE


async def test_a_session_on_a_video_without_captions_starts_speech_to_text_once(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    await stage.play(40)
    assert env.fetcher.calls == [VIDEO, VIDEO]
    rows = env.svc.db.all("SELECT * FROM transcript_requests WHERE video_id=?", [VIDEO])
    assert [r["state"] for r in rows] == [STATE_TRANSCRIBING]
    queued = env.svc.db.all("SELECT kind FROM jobs WHERE video_id=?", [VIDEO])
    assert [j["kind"] for j in queued] == ["transcript"]


async def test_a_session_with_cached_captions_asks_nothing_and_speaks_from_the_lines(env, stage):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    assert env.fetcher.calls == []
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM transcript_requests")["n"] == 0


async def test_a_session_with_captions_from_youtube_stores_them_once(env, stage):
    env.fetcher.segments = talk(0, 80, step=6, length=2)
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    await stage.play(30)
    assert env.fetcher.calls == [VIDEO]
    assert (
        env.svc.db.one("SELECT source FROM transcript_requests WHERE video_id=?", [VIDEO])["source"]
        == "captions"
    )


async def test_speech_to_text_gives_timed_lines_without_any_user_step(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    for _ in range(40):
        await stage.play(stage.current + 5)
        found = env.svc.transcripts.cached(VIDEO)
        if found is not None and found.segments:
            break
        await asyncio.sleep(0.05)
    found = env.svc.transcripts.cached(VIDEO)
    assert found is not None and found.source == "asr" and found.segments
    assert env.fetcher.calls == [VIDEO, VIDEO]


async def test_a_stored_piece_gives_the_session_its_timed_lines_before_the_whole_transcript(
    env, stage
):
    from utubot.captions.asr import ASRResult
    from utubot.captions.chunking import Span
    from utubot.captions.types import Segment

    env.fetcher.text = None
    from utubot.captions.parts import PartStore

    PartStore(env.svc.db).put(
        VIDEO,
        Span(0, 0.0, 600.0),
        ASRResult(words=[], language="tr", segments=[Segment(10.0, 12.0, "merhaba")], engine="mac"),
        None,
    )
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(20)
    sess = env.svc.watchalong.session_of("owner")
    assert sess is not None
    assert sess.timings()[0] == (10.0, 12.0)


def _piece(lines, start: float, end: float):
    from utubot.captions.asr import ASRResult
    from utubot.captions.chunking import Span
    from utubot.captions.types import Segment

    return Span(0, start, end), ASRResult(
        words=[],
        language="tr",
        segments=[Segment(s, e, t) for s, e, t in lines],
        engine="mac",
    )


async def test_a_later_piece_is_heard_when_it_is_stored_after_the_session_started(env, stage):
    from utubot.captions.parts import PartStore

    env.fetcher.text = None
    parts = PartStore(env.svc.db)
    span, result = _piece([(10.0, 12.0, "birinci")], 0.0, 600.0)
    parts.put(VIDEO, span, result, None)
    await stage.tv(position=0, duration=3000.0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(20)
    span, result = _piece([(610.0, 612.0, "ikinci")], 600.0, 1200.0)
    parts.put(VIDEO, span, result, None)
    await stage.play(700)
    sess = env.svc.watchalong.session_of("owner")
    assert sess.timings()[-1][0] >= 600.0


async def test_the_transcript_job_starts_from_the_playhead_when_the_session_resolves(env, stage):
    env.fetcher.text = None
    await stage.tv(position=2400, duration=3000.0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(2410, start=2400)
    row = env.svc.db.one("SELECT focus_s FROM jobs WHERE kind='transcript' AND video_id=?", [VIDEO])
    assert row is not None and 2400.0 <= row["focus_s"] <= 2410.0


async def test_a_seek_moves_the_running_transcript_job_to_the_new_position(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    await stage.tv(position=1500)
    await stage.wa.tick_all()
    row = env.svc.db.one("SELECT focus_s FROM jobs WHERE kind='transcript' AND video_id=?", [VIDEO])
    assert row["focus_s"] == 1500.0


async def test_one_stored_piece_is_heard_with_its_language_and_speech_to_text(env, stage):
    from utubot.captions.parts import PartStore

    env.fetcher.text = None
    span, result = _piece([(10.0, 750.0, "birinci")], 0.0, 750.0)
    PartStore(env.svc.db).put(VIDEO, span, result, None)
    await stage.tv(position=0, duration=3000.0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(20)
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["heard"]["line"] == (
        "Listening to the video: transcribed until 12:30 (Turkish, speech to text)"
    )


async def test_the_status_line_reads_no_transcript_while_the_view_is_built(env, stage, monkeypatch):
    from utubot.captions.parts import PartStore

    env.fetcher.text = None
    span, result = _piece([(10.0, 750.0, "birinci")], 0.0, 750.0)
    PartStore(env.svc.db).put(VIDEO, span, result, None)
    await stage.tv(position=0, duration=3000.0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(20)
    sess = env.svc.watchalong.session_of("owner")
    reads: list[str] = []
    real_cached = env.svc.transcripts.cached
    monkeypatch.setattr(
        env.svc.transcripts, "cached", lambda vid: (reads.append(vid), real_cached(vid))[1]
    )
    sess.heard_status()
    sess.view()
    assert reads == []


async def test_the_resolver_row_is_read_once_per_run_not_per_view(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    sess = env.svc.watchalong.session_of("owner")
    sources = env.svc.watchalong.deps.sources
    reads: list[str] = []
    real_row = sources.row
    sources.row = lambda vid: (reads.append(vid), real_row(vid))[1]
    try:
        for _ in range(5):
            sess.view()
    finally:
        sources.row = real_row
    assert reads == []
    assert sess.transcript_row.get("state") == STATE_TRANSCRIBING


async def test_a_video_that_cannot_be_heard_says_so_from_the_resolver_row(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    await _settle(env)
    env.svc.db.execute(
        "UPDATE transcript_requests SET state=?, reason=? WHERE video_id=?",
        [STATE_UNAVAILABLE, "queue full", VIDEO],
    )
    sess = env.svc.watchalong.session_of("owner")
    sess.transcript_row = {**env.svc.watchalong.deps.sources.row(VIDEO), "state": STATE_UNAVAILABLE}
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["heard"]["line"] == "Cannot hear this video yet: queue full. No remarks."


async def test_a_failed_piece_says_so_from_the_resolver_row(env, stage):
    from utubot.transcript_source import STATE_FAILED

    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    sources = env.svc.watchalong.deps.sources
    env.svc.db.execute(
        "UPDATE transcript_requests SET state=?, reason=? WHERE video_id=?",
        [STATE_FAILED, "the speech to text job failed", VIDEO],
    )
    sess = env.svc.watchalong.session_of("owner")
    sess.transcript_row = {**sources.row(VIDEO), "state": STATE_FAILED}
    view = sess.view()
    assert view["heard"]["line"] == (
        "Could not hear this video: the speech to text job failed. Remarks pause there."
    )


async def test_while_the_tv_is_asked_for_its_captions_the_line_says_so(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    sess = env.svc.watchalong.session_of("owner")
    sess._resolve_task = asyncio.get_running_loop().create_future()
    sess.have_tv = True
    sess._segments = None
    sess.heard = sess.hear(sess.position_s)
    assert sess.heard_status() == "Getting the captions from the TV"
    sess._resolve_task.cancel()


async def _settle(env) -> None:
    sess = env.svc.watchalong.session_of("owner")
    for _ in range(50):
        task = sess._resolve_task if sess is not None else None
        if task is None or task.done():
            return
        await asyncio.sleep(0.01)


OTHER = "bcdefghijkl"
FILM = {"id": "f1a2b3c4d5", "title": "A film", "stream_url": "https://films.example.com/a.mkv"}


async def _tick_until_fresh(stage, **tv) -> None:
    stage.clock.advance(5)
    await stage.tv(**tv)
    await stage.wa.tick_all()
    await asyncio.sleep(0)


async def test_a_switch_to_another_video_cancels_the_old_transcript_request(
    env, stage, monkeypatch
):
    gate = asyncio.Event()
    calls: list[str] = []
    real = env.svc.watchalong.deps.sources.ensure

    async def slow_for_the_first(video_id, user, tv_playing=False):
        calls.append(video_id)
        if video_id == VIDEO:
            await gate.wait()
        return await real(video_id, user, tv_playing=tv_playing)

    monkeypatch.setattr(env.svc.watchalong.deps.sources, "ensure", slow_for_the_first)
    env.fetcher.text = None
    await stage.tv(video=VIDEO, position=0)
    await stage.start(depth="listen", strategy="live")
    await _tick_until_fresh(stage, video=VIDEO, position=10)
    old = stage.session()._resolve_task
    assert calls == [VIDEO] and old is not None and not old.done()
    await _tick_until_fresh(stage, video=OTHER, position=0, title="Other")
    await _tick_until_fresh(stage, video=OTHER, position=10, title="Other")
    assert old.done() and old.cancelled()
    assert stage.session().video_id == OTHER
    assert calls == [VIDEO, OTHER]
    gate.set()


async def test_an_old_video_result_does_not_reach_a_film_after_a_switch(env, stage, monkeypatch):
    gate = asyncio.Event()
    real = env.svc.watchalong.deps.sources.ensure

    async def slow_for_the_video(video_id, user, tv_playing=False):
        if video_id == VIDEO:
            await gate.wait()
            raise RuntimeError("late failure")
        return await real(video_id, user, tv_playing=tv_playing)

    monkeypatch.setattr(env.svc.watchalong.deps.sources, "ensure", slow_for_the_video)
    env.fetcher.text = None
    await stage.tv(video=VIDEO, position=0)
    await stage.start(depth="listen", strategy="live")
    await _tick_until_fresh(stage, video=VIDEO, position=10)
    await _tick_until_fresh(stage, position=0, film=FILM, duration=2700)
    await _tick_until_fresh(stage, position=30, film=FILM, duration=2700)
    gate.set()
    await asyncio.sleep(0.05)
    session = stage.session()
    assert session.subject_kind == "film"
    assert session.transcript_row == {}
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert "Cannot hear this video yet" not in view["heard"]["text"]
    assert "Could not hear this video" not in view["heard"]["text"]
