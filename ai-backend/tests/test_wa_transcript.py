"""Watch along meets a video: the resolver runs, one caption request, speech to text starts by itself."""

from __future__ import annotations

import asyncio

from tests.wa_helpers import VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.transcript_source import STATE_TRANSCRIBING


async def test_a_session_on_a_video_without_captions_starts_speech_to_text_once(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    await stage.play(40)
    assert env.fetcher.calls == [VIDEO]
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
    assert env.fetcher.calls == [VIDEO]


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


async def test_a_seek_moves_the_running_transcript_job_to_the_new_position(env, stage):
    env.fetcher.text = None
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(10)
    focused: list[tuple[str, float]] = []
    env.svc.watchalong.deps.jobs_focus = lambda video, at: focused.append((video, at)) or True
    sess = env.svc.watchalong.session_of("owner")
    sess._focus_transcript(type("P", (), {"video_id": VIDEO, "reported_s": 1500.0})())
    assert focused == [(VIDEO, 1500.0)]
