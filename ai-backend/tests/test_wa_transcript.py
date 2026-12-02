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
