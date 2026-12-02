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
