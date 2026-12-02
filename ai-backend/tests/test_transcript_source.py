"""The transcript resolver: cache, then one caption request through the gate, then speech to text in the background."""

from __future__ import annotations

import asyncio

import pytest

from utubot.config import Config
from utubot.db import Database
from utubot.transcribe import TranscribeRefused
from utubot.transcript_source import (
    SOURCE_ARCHIVE,
    SOURCE_CACHE,
    SOURCE_CAPTIONS,
    SOURCE_DOWNLOAD,
    STATE_FAILED,
    STATE_READY,
    STATE_TRANSCRIBING,
    STATE_UNAVAILABLE,
    TRIGGER,
    TranscriptSources,
)
from utubot.transcripts import FetchResult, TranscriptService
from utubot.youtube import (
    CLASS_CAPTIONS,
    REASON_PRIVATE,
    REASON_RATE_LIMITED,
    YoutubeDelayed,
    YoutubeGate,
)

VID = "abcdefghijk"
LINES = [(0.0, 3.0, "merhaba dünya"), (4.0, 6.0, "bugün hava güzel")]


class Clock:
    """Moves with the test (`t`); the gate reads it through `now()`."""

    def __init__(self) -> None:
        self.t = 1_800_000_000.0

    def __call__(self) -> float:
        return self.t

    def now(self) -> float:
        return self.t


class CountingFetcher:
    """Stands in for `YoutubeFetcher`: counts the caption requests, answers what the test sets."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.segments: list[tuple[float, float, str]] | None = None
        self.error: Exception | None = None
        self.text_only = False

    async def __call__(self, video_id: str) -> FetchResult:
        self.calls.append(video_id)
        if self.error is not None:
            raise self.error
        if self.text_only:
            return FetchResult(
                {"video_id": video_id, "title": "T", "duration_s": 600},
                "merhaba dünya",
                "tr",
                caption_kind="auto",
            )
        if not self.segments:
            return FetchResult({"video_id": video_id, "title": "T", "duration_s": 600}, None, None)
        text = " ".join(t for _, _, t in self.segments)
        return FetchResult(
            {"video_id": video_id, "title": "T", "duration_s": 600},
            text,
            "tr",
            segments=self.segments,
            caption_kind="auto",
        )


class FakeJobs:
    def __init__(self, pipeline_archive) -> None:
        self.pipeline = type("P", (), {"archive": pipeline_archive})()
        self.job: dict | None = None

    def transcript_job(self, video_id: str):
        return self.job


class FakeTranscription:
    """Stands in for `Transcription`: records the requests; the speech engine is the fake."""

    def __init__(self, archive) -> None:
        self.jobs = FakeJobs(archive)
        self.requests: list[dict] = []
        self.refuse: str | None = None

    def request(self, user, video_id, hint=None, priority=0, trigger=None, force=False, klass=None):
        if self.refuse:
            raise TranscribeRefused(400, self.refuse)
        self.requests.append(
            {
                "user": user,
                "video_id": video_id,
                "priority": priority,
                "trigger": trigger,
                "force": force,
            }
        )
        self.jobs.job = {"status": "queued", "progress": 0.0, "id": "job1"}
        return {"status": "queued"}


class Archive:
    def __init__(self) -> None:
        self.kept: set[str] = set()

    def lookup(self, video_id: str, kind: str = "audio"):
        return {"video_id": video_id} if video_id in self.kept else None


@pytest.fixture
def world(tmp_path, monkeypatch):
    cfg = Config()
    cfg.server.data_dir = str(tmp_path / "data")
    cfg.youtube.min_interval_s = 0.0
    cfg.youtube.jitter_s = 0.0
    clock = Clock()
    monkeypatch.setattr("utubot.transcripts.time.time", clock)
    db = Database(":memory:")
    fetcher = CountingFetcher()
    gate = YoutubeGate(cfg.youtube, db, clock)
    transcripts = TranscriptService(cfg, db, fetcher, gate)
    archive = Archive()
    transcription = FakeTranscription(archive)
    sources = TranscriptSources(cfg, db, transcripts, transcription, clock)
    return type(
        "World",
        (),
        {
            "cfg": cfg,
            "db": db,
            "clock": clock,
            "fetcher": fetcher,
            "gate": gate,
            "transcripts": transcripts,
            "transcription": transcription,
            "archive": archive,
            "sources": sources,
        },
    )


async def test_cached_timed_lines_are_used_and_nothing_is_requested(world):
    world.transcripts.store_client_captions(VID, "merhaba", "tr", "auto", segments=LINES)
    out = await world.sources.ensure(VID, "owner")
    assert (out.state, out.source) == (STATE_READY, SOURCE_CACHE)
    assert world.fetcher.calls == [] and world.transcription.requests == []


async def test_captions_are_fetched_once_and_the_speech_job_is_not_started(world):
    world.fetcher.segments = LINES
    out = await world.sources.ensure(VID, "owner")
    assert (out.state, out.source) == (STATE_READY, SOURCE_CAPTIONS)
    assert world.fetcher.calls == [VID]
    assert world.transcription.requests == []
    again = await world.sources.ensure(VID, "owner")
    assert again.state == STATE_READY and again.source == SOURCE_CACHE
    assert world.fetcher.calls == [VID]


async def test_no_captions_go_to_speech_to_text_in_the_background_with_the_watchalong_trigger(
    world,
):
    out = await world.sources.ensure(VID, "owner")
    assert (out.state, out.source) == (STATE_TRANSCRIBING, SOURCE_DOWNLOAD)
    assert world.fetcher.calls == [VID]
    [req] = world.transcription.requests
    assert req["trigger"] == TRIGGER == {"kind": "watchalong"}
    assert req["user"] == "owner" and req["force"] is False
    row = world.db.one("SELECT * FROM transcript_requests WHERE video_id=?", [VID])
    assert row["state"] == STATE_TRANSCRIBING and row["source"] == SOURCE_DOWNLOAD


async def test_a_video_whose_audio_is_archived_is_transcribed_from_the_archive(world):
    world.archive.kept.add(VID)
    out = await world.sources.ensure(VID, "owner")
    assert out.source == SOURCE_ARCHIVE
    assert (
        world.db.one("SELECT source FROM transcript_requests WHERE video_id=?", [VID])["source"]
        == SOURCE_ARCHIVE
    )


async def test_while_the_job_runs_no_second_request_is_made(world):
    await world.sources.ensure(VID, "owner")
    world.transcription.jobs.job = {"status": "running", "progress": 0.2, "id": "job1"}
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_TRANSCRIBING
    assert world.fetcher.calls == [VID]
    assert len(world.transcription.requests) == 1


async def test_a_delayed_caption_request_is_not_repeated_before_its_retry_time(world):
    world.fetcher.error = YoutubeDelayed(REASON_RATE_LIMITED, 1800)
    out = await world.sources.ensure(VID, "owner")
    assert out.source == SOURCE_DOWNLOAD
    assert world.fetcher.calls == [VID]
    assert world.sources.row(VID)["captions_next_at"] == pytest.approx(
        world.clock.t + world.cfg.watchalong.transcript_retry_s
    )
    world.clock.t += world.cfg.watchalong.transcript_retry_s - 1
    world.transcription.jobs.job = None
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID]
    world.clock.t += 2
    world.transcription.jobs.job = None
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID, VID]


async def test_a_no_captions_video_is_not_asked_again_before_the_no_captions_ttl(world):
    world.fetcher.segments = None
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID]
    assert world.sources.row(VID)["captions_next_at"] == pytest.approx(
        world.clock.t + world.cfg.transcripts.no_captions_ttl_s
    )
    world.clock.t += world.cfg.transcripts.no_captions_ttl_s - 1
    world.transcription.jobs.job = None
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID]
    world.clock.t += 2
    world.transcription.jobs.job = None
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID, VID]


async def test_a_captions_without_timings_are_not_asked_again_before_the_no_captions_ttl(world):
    world.fetcher.text_only = True
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID]
    first = world.sources.row(VID)["captions_next_at"]
    assert first == pytest.approx(world.clock.t + world.cfg.transcripts.no_captions_ttl_s)
    world.transcription.jobs.job = None
    world.clock.t += world.cfg.transcripts.no_captions_ttl_s - 1
    await world.sources.ensure(VID, "owner")
    assert world.sources.row(VID)["captions_next_at"] == first
    assert world.fetcher.calls == [VID]


async def test_a_private_video_asks_once_and_then_waits_out_the_hold(world):
    world.fetcher.error = _video_error(REASON_PRIVATE)
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID]
    assert world.sources.row(VID)["captions_next_at"] == pytest.approx(
        world.clock.t + world.cfg.transcripts.video_failure_ttl_s
    )
    world.transcription.jobs.job = None
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID]
    world.clock.t += world.cfg.transcripts.video_failure_ttl_s + 1
    world.transcription.jobs.job = None
    await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == [VID, VID]


async def test_a_refused_job_is_unavailable_and_retried_later(world):
    world.transcription.refuse = "too many transcriptions queued, wait for one to finish"
    out = await world.sources.ensure(VID, "owner")
    assert (out.state, out.reason) == (STATE_UNAVAILABLE, world.transcription.refuse)
    world.transcription.refuse = None
    world.clock.t += world.cfg.watchalong.transcript_retry_s + 1
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_TRANSCRIBING
    assert len(world.transcription.requests) == 1


async def test_a_failed_job_is_reported_and_retried_only_after_the_retry_time(world):
    await world.sources.ensure(VID, "owner")
    world.transcription.jobs.job = {"status": "failed", "progress": 0.0, "id": "job1"}
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_FAILED
    again = await world.sources.ensure(VID, "owner")
    assert again.state == STATE_FAILED and len(world.transcription.requests) == 1
    world.clock.t += world.cfg.watchalong.transcript_retry_s + 1
    world.transcription.jobs.job = None
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_TRANSCRIBING and len(world.transcription.requests) == 2


async def test_captions_without_timings_are_replaced_by_the_speech_transcript(world):
    world.transcripts.store_client_captions(VID, "merhaba", "tr", "auto")
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_TRANSCRIBING
    assert world.transcription.requests[0]["force"] is True


async def test_timed_captions_stored_during_the_job_are_not_replaced_by_speech(world):
    await world.sources.ensure(VID, "owner")
    world.transcripts.store_client_captions(VID, "merhaba", "tr", "auto", segments=LINES)
    world.transcription.jobs.job = None
    out = await world.sources.ensure(VID, "owner")
    assert (out.state, out.source) == (STATE_READY, SOURCE_CACHE)
    assert len(world.transcription.requests) == 1


async def test_a_job_started_without_cached_captions_is_not_forced(world):
    await world.sources.ensure(VID, "owner")
    assert world.transcription.requests[0]["force"] is False


async def test_a_video_that_fails_again_and_again_is_unavailable_for_longer(world):
    cfg = world.cfg.watchalong
    retry = cfg.transcript_retry_s
    await world.sources.ensure(VID, "owner")
    for attempt in range(1, cfg.transcript_attempts_max):
        world.transcription.jobs.job = {"status": "failed", "progress": 0.0, "id": "job1"}
        out = await world.sources.ensure(VID, "owner")
        assert (out.state, out.source) == (STATE_FAILED, SOURCE_DOWNLOAD)
        assert world.sources.row(VID)["attempts"] == attempt
        world.clock.t += retry + 1
        world.transcription.jobs.job = None
        out = await world.sources.ensure(VID, "owner")
        assert out.state == STATE_TRANSCRIBING
    world.transcription.jobs.job = {"status": "failed", "progress": 0.0, "id": "job1"}
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_UNAVAILABLE
    row = world.sources.row(VID)
    assert row["next_at"] == pytest.approx(world.clock.t + 6 * retry)
    world.clock.t += retry + 1
    world.transcription.jobs.job = None
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_UNAVAILABLE
    assert len(world.transcription.requests) == cfg.transcript_attempts_max
    world.clock.t += 5 * retry
    out = await world.sources.ensure(VID, "owner")
    assert out.state == STATE_TRANSCRIBING
    assert len(world.transcription.requests) == cfg.transcript_attempts_max + 1


def _video_error(reason: str):
    from utubot.youtube import YoutubeVideoError

    return YoutubeVideoError(reason)


async def test_while_a_tv_plays_its_upload_is_used_and_youtube_is_not_asked(world):
    world.cfg.watchalong.client_captions_wait_s = 2.0
    world.gate.report_block(REASON_RATE_LIMITED, 1800, CLASS_CAPTIONS)

    async def upload_later():
        await asyncio.sleep(0.05)
        world.transcripts.store_client_captions(VID, "merhaba", "tr", "auto", segments=LINES)

    asyncio.create_task(upload_later())
    out = await world.sources.ensure(VID, "owner", tv_playing=True)
    assert (out.state, out.source) == (STATE_READY, SOURCE_CAPTIONS)
    assert world.fetcher.calls == [] and world.transcription.requests == []


async def test_while_a_tv_plays_and_the_breaker_is_open_no_caption_request_is_sent(world):
    world.cfg.watchalong.client_captions_wait_s = 0.05
    world.gate.report_block(REASON_RATE_LIMITED, 1800, CLASS_CAPTIONS)
    world.fetcher.segments = LINES
    out = await world.sources.ensure(VID, "owner", tv_playing=True)
    assert out.state == STATE_TRANSCRIBING
    assert world.fetcher.calls == []
    assert len(world.transcription.requests) == 1


async def test_while_a_tv_plays_the_wait_comes_before_youtube_when_the_breaker_is_closed(world):
    world.cfg.watchalong.client_captions_wait_s = 0.05
    world.fetcher.segments = LINES
    out = await world.sources.ensure(VID, "owner", tv_playing=True)
    assert (out.state, out.source) == (STATE_READY, SOURCE_CAPTIONS)
    assert world.fetcher.calls == [VID]


async def test_a_probing_captions_class_is_not_asked_by_the_resolver(world):
    world.gate.report_block(REASON_RATE_LIMITED, 1800, CLASS_CAPTIONS)
    world.clock.t += 1801
    assert world.gate.probe_pending()
    out = await world.sources.ensure(VID, "owner")
    assert world.fetcher.calls == []
    assert out.state == STATE_TRANSCRIBING
