"""Context fetch: a card or video subject resolved to its metadata and transcript, bounded in time.

Fake services only: the transcript service, the content service and the gate are stand-ins, so nothing reaches YouTube or
a model. Plan: `ai/RESEARCH_CONTEXT_PLAN.md` section 2.5 and item 1.3.
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from utubot import contextfetch
from utubot.config import Config
from utubot.contextfetch import ContextFetcher
from utubot.contextpack import (
    INTENT_CREATOR,
    INTENT_FACT,
    INTENT_MENU,
    INTENT_SO_FAR,
    INTENT_SUMMARIZE,
    SUBJECT_CARD,
    SUBJECT_FILM,
    SUBJECT_MENU,
    SUBJECT_NONE,
    SUBJECT_VIDEO,
    Subject,
)
from utubot.db import Database
from utubot.transcripts import SOURCE_CAPTIONS, NoCaptions, Transcript
from utubot.youtube import (
    REASON_AGE_RESTRICTED,
    REASON_PRIVATE,
    YoutubeCooldown,
    YoutubeDelayed,
    YoutubeError,
    YoutubeOffline,
    YoutubeVideoError,
)

VID = "abcdefghijk"
OTHER = "bcdefghijkl"
TITLE = "Some Scientists Say AI Will Never Outsmart Us"
CHANNEL = "Sabine Hossenfelder"
TEXT = "The argument is that the machine has no goals of its own. " * 20
SECRET_URL = "https://rr1.googlevideo.com/videoplayback?sig=SECRETSIG&expire=1"


class Result:
    def __init__(self, meta: dict):
        self.meta = meta


class FakeGate:
    def __init__(self):
        self.healthy_for_meta = True
        self.runs: list[tuple[str, int]] = []

    def healthy(self, *classes: str) -> bool:
        return self.healthy_for_meta

    async def run(self, fn, priority=0, key=None, classes=(), klass=None):
        self.runs.append((key, priority))
        return await fn()


class FakeTranscripts:
    """Stands in for `TranscriptService`: a cache, a fetch that answers, raises or hangs, and a metadata request."""

    def __init__(self, db: Database):
        self.db = db
        self.gate = FakeGate()
        self.rows: dict[str, Transcript] = {}
        self.meta_rows: dict[str, dict] = {}
        self.get_calls: list[str] = []
        self.get_error: Exception | None = None
        self.get_hang = False
        self.get_text = TEXT
        self.get_segments: list[tuple[float, float, str]] | None = None
        self.meta_calls: list[str] = []
        self.meta_error: Exception | None = None
        self.meta_hang = False
        self.meta_fetcher = self._meta_fetch

    def cached(self, video_id: str) -> Transcript | None:
        return self.rows.get(video_id)

    def cached_meta(self, video_id: str) -> dict | None:
        return self.db.get_json("video_meta", "video_id=?", [video_id])

    def store_meta(self, video_id: str, meta: dict) -> None:
        existing = self.cached_meta(video_id) or {}
        self.db.execute(
            "INSERT OR REPLACE INTO video_meta(video_id,json,fetched_at) VALUES(?,?,?)",
            [video_id, json.dumps({**existing, **meta}), time.time()],
        )

    def seed_meta(self, meta: dict, fetched_at: float | None = None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO video_meta(video_id,json,fetched_at) VALUES(?,?,?)",
            [meta["video_id"], json.dumps(meta), time.time() if fetched_at is None else fetched_at],
        )

    async def get(self, video_id: str, priority: int = 0, **_) -> Transcript:
        self.get_calls.append(video_id)
        if self.get_hang:
            await asyncio.Event().wait()
        if self.get_error is not None:
            raise self.get_error
        if not self.get_text:
            raise NoCaptions(video_id)
        transcript = Transcript(
            video_id,
            self.get_text,
            "en",
            SOURCE_CAPTIONS,
            segments=self.get_segments,
        )
        self.rows[video_id] = transcript
        self.store_meta(video_id, self.meta_for(video_id))
        return transcript

    def meta_for(self, video_id: str) -> dict:
        return {
            "video_id": video_id,
            "title": TITLE,
            "channel": CHANNEL,
            "channel_id": "UCabcdefghijklmnopqrstuv",
            "duration_s": 1260,
            "subscriber_count": 1_700_000,
        }

    async def _meta_fetch(self, video_id: str) -> Result:
        self.meta_calls.append(video_id)
        if self.meta_hang:
            await asyncio.Event().wait()
        if self.meta_error is not None:
            raise self.meta_error
        return Result(self.meta_for(video_id))


class FakeContent:
    """Stands in for `ContentService.condensed`, which stores its result like the real one does."""

    def __init__(self):
        self.calls: list[str] = []
        self.error: Exception | None = None
        self.hang = False
        self.release = asyncio.Event()
        self.stored: dict[str, str] = {}
        self.text = "Condensed: the machine has no goals."

    async def condensed(self, transcript, priority=0) -> str:
        if transcript.video_id in self.stored:
            return self.stored[transcript.video_id]
        self.calls.append(transcript.video_id)
        if self.hang:
            await self.release.wait()
        if self.error is not None:
            raise self.error
        self.stored[transcript.video_id] = self.text
        return self.text


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


@pytest.fixture
def cfg() -> Config:
    c = Config()
    c.research.resolve_timeout_s = 0.05
    c.research.condense_timeout_s = 0.05
    return c


@pytest.fixture
def svc(cfg, db) -> FakeTranscripts:
    return FakeTranscripts(db)


@pytest.fixture
def content() -> FakeContent:
    return FakeContent()


@pytest.fixture
def fetcher(cfg, svc, content) -> ContextFetcher:
    return ContextFetcher(cfg, svc, content, clock=time.time)


def card(video_id: str = VID) -> Subject:
    return Subject(SUBJECT_CARD, "focused", video_id, TITLE)


def playing(video_id: str = VID, position_s: float | None = None) -> Subject:
    return Subject(SUBJECT_VIDEO, "playing", video_id, TITLE, position_s)


def gap_reasons(resolution) -> list[str]:
    return [gap["reason"] for gap in resolution.gaps]


def assert_no_urls(resolution) -> None:
    flat = json.dumps(resolution.gaps) + json.dumps(resolution.step or "")
    assert "http" not in flat and "sig=" not in flat and "googlevideo" not in flat


# ---- the cached path: nothing fetched --------------------------------------------------------


async def test_cached_transcript_makes_no_fetch(fetcher, svc):
    svc.rows[VID] = Transcript(VID, TEXT, "en", SOURCE_CAPTIONS)
    svc.seed_meta(
        {
            "video_id": VID,
            "channel": CHANNEL,
            "duration_s": 1260,
            "subscriber_count": 5,
            "title": TITLE,
        }
    )
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert svc.get_calls == [] and svc.meta_calls == []
    assert out.body["kind"] == "transcript" and out.body["text"] == TEXT
    assert out.body["lang"] == "en" and out.body["source"] == SOURCE_CAPTIONS
    assert out.body["covers_s"] is None
    assert out.meta["channel"] == CHANNEL and out.gaps == []


async def test_reading_step_names_captions_length_and_language(fetcher, svc):
    svc.rows[VID] = Transcript(VID, TEXT, "en", SOURCE_CAPTIONS, meta={"duration_s": 1260})
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "duration_s": 1260, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert out.step == "Reading the video: captions, 21 minutes, en"


async def test_fetched_transcript_is_read_once_then_cached(fetcher, svc):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    first = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    second = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert svc.get_calls == [VID]
    assert first.body["text"] == TEXT and second.body["text"] == TEXT


# ---- the bounded fetch and every failure becoming a gap --------------------------------------


async def test_slow_transcript_times_out_into_a_gap(fetcher, svc):
    svc.get_hang = True
    started = time.monotonic()
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert time.monotonic() - started < 2
    assert out.body is None
    assert gap_reasons(out) == [contextfetch.REASON_TOO_LONG]
    assert out.gaps[0]["what"] == contextfetch.WHAT_TRANSCRIPT


async def test_no_captions_is_a_gap_with_the_fixed_text(fetcher, svc):
    svc.get_text = ""
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert out.body is None
    assert gap_reasons(out) == [contextfetch.REASON_NO_CAPTIONS]


async def test_cooldown_reads_as_limited_captions(fetcher, svc):
    svc.get_error = YoutubeCooldown(120)
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert gap_reasons(out) == [contextfetch.REASON_LIMITED]


async def test_transient_delay_reads_as_limited_captions(fetcher, svc):
    svc.get_error = YoutubeDelayed("rate_limited", 60)
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert gap_reasons(out) == [contextfetch.REASON_LIMITED]


async def test_private_video_uses_the_video_error_text(fetcher, svc):
    svc.get_error = YoutubeVideoError(REASON_PRIVATE)
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert gap_reasons(out) == ["This video is private."]


async def test_age_restricted_video_uses_its_text(fetcher, svc):
    svc.get_error = YoutubeVideoError(REASON_AGE_RESTRICTED)
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert gap_reasons(out) == [
        "This video is age-restricted and cannot be read without signing in."
    ]


async def test_offline_mode_is_a_gap(fetcher, svc):
    svc.get_error = YoutubeOffline()
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert gap_reasons(out) == [YoutubeOffline().message]


async def test_other_youtube_error_is_unreadable(fetcher, svc):
    svc.get_error = YoutubeError("youtube refused")
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert gap_reasons(out) == [contextfetch.REASON_UNREADABLE]


async def test_unexpected_error_never_leaks_its_text(fetcher, svc):
    svc.get_error = RuntimeError(f"boom {SECRET_URL}")
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert gap_reasons(out) == [contextfetch.REASON_UNREADABLE]
    assert_no_urls(out)


async def test_no_gap_text_carries_a_url_or_signature(fetcher, svc):
    svc.get_error = RuntimeError(SECRET_URL)
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert_no_urls(out)


# ---- long transcripts: condensed, or a gap when that is too slow -----------------------------


async def test_long_transcript_is_condensed_before_the_answer(fetcher, svc, content, cfg):
    cfg.research.pack_body_quick_chars = 500
    svc.get_text = "word " * 400
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert content.calls == [VID]
    assert out.body["kind"] == "condensed" and out.body["text"] == content.text
    assert len(out.body["text"]) <= 500


async def test_short_transcript_is_not_condensed(fetcher, svc, content):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert content.calls == [] and out.body["kind"] == "transcript"


async def test_accurate_mode_keeps_a_longer_body(fetcher, svc, content, cfg):
    cfg.research.pack_body_quick_chars = 500
    cfg.research.pack_body_accurate_chars = 5000
    svc.get_text = "word " * 400
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE, mode="accurate")
    assert content.calls == [] and out.body["kind"] == "transcript"
    assert len(out.body["text"]) == 2000


async def test_slow_condensing_is_a_gap_within_its_bound(fetcher, svc, content, cfg):
    cfg.research.pack_body_quick_chars = 500
    content.hang = True
    svc.get_text = "word " * 400
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert out.body is None
    assert gap_reasons(out) == [contextfetch.REASON_CONDENSE]
    assert out.gaps[0]["what"] == contextfetch.WHAT_CONDENSED


async def test_timed_out_condensing_finishes_for_the_next_question(fetcher, svc, content, cfg):
    cfg.research.pack_body_quick_chars = 500
    content.hang = True
    svc.get_text = "word " * 400
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    first = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert first.body is None and gap_reasons(first) == [contextfetch.REASON_CONDENSE]
    content.release.set()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    second = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert second.body["kind"] == "condensed" and second.body["text"] == content.text
    assert content.calls == [VID]


async def test_failed_condensing_is_a_gap(fetcher, svc, content, cfg):
    cfg.research.pack_body_quick_chars = 500
    content.error = RuntimeError(f"model down {SECRET_URL}")
    svc.get_text = "word " * 400
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert out.body is None and gap_reasons(out) == [contextfetch.REASON_CONDENSE]
    assert_no_urls(out)


# ---- so_far: the transcript up to the playhead -----------------------------------------------


async def test_so_far_takes_only_the_lines_before_the_position(fetcher, svc):
    svc.get_segments = [(0.0, 10.0, "first"), (30.0, 40.0, "second"), (400.0, 410.0, "later")]
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(playing(position_s=120.0), INTENT_SO_FAR)
    assert "first" in out.body["text"] and "second" in out.body["text"]
    assert "later" not in out.body["text"]
    assert out.body["kind"] == "transcript_window" and out.body["covers_s"] == [0.0, 120.0]


async def test_so_far_without_segments_gives_a_gap_not_the_whole_transcript(fetcher, svc):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(playing(position_s=120.0), INTENT_SO_FAR)
    assert out.body is None
    assert out.gaps == [{"what": "transcript up to now", "reason": "the captions have no timings"}]


async def test_so_far_without_a_position_gives_the_timing_gap(fetcher, svc):
    svc.get_segments = [(0.0, 10.0, "first"), (30.0, 40.0, "second")]
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(playing(position_s=None), INTENT_SO_FAR)
    assert out.body is None and gap_reasons(out) == [contextfetch.REASON_NO_TIMINGS]


# ---- creator: metadata only, no transcript read ----------------------------------------------


async def test_creator_question_reads_metadata_not_the_transcript(fetcher, svc):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_CREATOR)
    assert svc.get_calls == [] and out.body is None and out.gaps == []
    assert out.meta["channel"] == CHANNEL


async def test_missing_metadata_is_fetched_once_for_a_creator_question(fetcher, svc):
    out = await fetcher.resolve(card(), INTENT_CREATOR)
    assert svc.meta_calls == [VID]
    assert out.meta["channel"] == CHANNEL and out.gaps == []
    assert svc.cached_meta(VID)["channel"] == CHANNEL


async def test_slow_metadata_for_a_creator_question_is_a_gap(fetcher, svc):
    svc.meta_hang = True
    started = time.monotonic()
    out = await fetcher.resolve(card(), INTENT_CREATOR)
    assert time.monotonic() - started < 2
    assert out.meta == {}
    assert gap_reasons(out) == [contextfetch.REASON_TOO_LONG]
    assert out.gaps[0]["what"] == contextfetch.WHAT_DETAILS


async def test_failed_metadata_for_a_creator_question_is_unreadable(fetcher, svc):
    svc.meta_error = YoutubeVideoError(REASON_PRIVATE)
    out = await fetcher.resolve(card(), INTENT_CREATOR)
    assert out.meta == {}
    assert gap_reasons(out) == [contextfetch.REASON_UNREADABLE]


async def test_missing_metadata_without_a_fetcher_is_a_gap(fetcher, svc):
    svc.meta_fetcher = None
    out = await fetcher.resolve(card(), INTENT_CREATOR)
    assert gap_reasons(out) == [contextfetch.REASON_UNREADABLE]


# ---- subjects that are not resolved here -----------------------------------------------------


@pytest.mark.parametrize(
    "subject",
    [
        Subject(SUBJECT_FILM, "playing", "film-1", "Film"),
        Subject(SUBJECT_MENU, "focused", None, "Settings"),
        Subject(SUBJECT_NONE),
    ],
)
async def test_other_subjects_make_no_calls(fetcher, svc, subject):
    out = await fetcher.resolve(subject, INTENT_SUMMARIZE)
    assert out.body is None and out.meta == {} and out.gaps == []
    assert svc.get_calls == [] and svc.meta_calls == []


@pytest.mark.parametrize(
    "bad", ["short", "way too long for an id", "bad/slash!", "", "abc def ghi"]
)
async def test_invalid_video_id_makes_no_calls(fetcher, svc, bad):
    out = await fetcher.resolve(Subject(SUBJECT_CARD, "focused", bad, TITLE), INTENT_SUMMARIZE)
    assert out.body is None and svc.get_calls == [] and svc.meta_calls == []


async def test_menu_intent_on_a_video_makes_no_transcript_call(fetcher, svc):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_MENU)
    assert svc.get_calls == [] and out.body is None


async def test_fact_intent_reads_the_transcript(fetcher, svc):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(card(), INTENT_FACT)
    assert out.body["text"] == TEXT


# ---- stale metadata: refreshed in the background, rate limited, never awaited ----------------


async def test_stale_metadata_is_refreshed_in_the_background(fetcher, svc, cfg):
    svc.seed_meta(
        {"video_id": VID, "channel": CHANNEL, "subscriber_count": None}, fetched_at=time.time()
    )
    out = await fetcher.resolve(card(), INTENT_CREATOR)
    assert out.meta["channel"] == CHANNEL
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert svc.meta_calls == [VID]
    assert svc.cached_meta(VID)["subscriber_count"] == 1_700_000


async def test_old_metadata_is_refreshed_after_the_max_age(fetcher, svc, cfg):
    cfg.research.meta_max_age_s = 60
    svc.seed_meta(
        {"video_id": VID, "channel": CHANNEL, "subscriber_count": 5}, fetched_at=time.time() - 3600
    )
    await fetcher.resolve(card(), INTENT_CREATOR)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert svc.meta_calls == [VID]


async def test_fresh_complete_metadata_is_not_refreshed(fetcher, svc):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    await fetcher.resolve(card(), INTENT_CREATOR)
    await asyncio.sleep(0)
    assert svc.meta_calls == []


async def test_refresh_is_rate_limited_per_video(fetcher, svc):
    svc.seed_meta(
        {"video_id": VID, "channel": CHANNEL, "subscriber_count": None}, fetched_at=time.time()
    )
    await fetcher.resolve(card(), INTENT_CREATOR)
    await asyncio.sleep(0)
    await fetcher.resolve(card(), INTENT_CREATOR)
    await asyncio.sleep(0)
    assert svc.meta_calls == [VID]


async def test_refresh_waits_for_a_healthy_metadata_class(fetcher, svc):
    svc.gate.healthy_for_meta = False
    svc.seed_meta(
        {"video_id": VID, "channel": CHANNEL, "subscriber_count": None}, fetched_at=time.time()
    )
    await fetcher.resolve(card(), INTENT_CREATOR)
    await asyncio.sleep(0)
    assert svc.meta_calls == []


async def test_failed_refresh_keeps_the_stored_row(fetcher, svc):
    svc.meta_error = YoutubeDelayed("rate_limited", 60)
    svc.seed_meta(
        {"video_id": VID, "channel": CHANNEL, "subscriber_count": None}, fetched_at=time.time()
    )
    out = await fetcher.resolve(card(), INTENT_CREATOR)
    await asyncio.sleep(0)
    assert out.meta["channel"] == CHANNEL and out.gaps == []
    assert svc.cached_meta(VID)["subscriber_count"] is None


async def test_refresh_is_not_started_for_a_body_read_that_timed_out(fetcher, svc):
    svc.get_hang = True
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": None})
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    await asyncio.sleep(0)
    assert out.body is None and gap_reasons(out) == [contextfetch.REASON_TOO_LONG]
    assert svc.meta_calls == []


async def test_metadata_is_fetched_with_the_interactive_priority(fetcher, svc):
    await fetcher.resolve(card(), INTENT_CREATOR)
    assert svc.gate.runs == [(VID, 0)]


async def test_concurrent_questions_share_one_metadata_request(fetcher, svc):
    svc.meta_hang = True
    first = asyncio.ensure_future(fetcher.resolve(card(), INTENT_CREATOR))
    second = asyncio.ensure_future(fetcher.resolve(card(), INTENT_CREATOR))
    await asyncio.gather(first, second)
    assert svc.meta_calls == [VID]


async def test_other_video_gets_its_own_metadata_request(fetcher, svc):
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    await fetcher.resolve(Subject(SUBJECT_CARD, "focused", OTHER, TITLE), INTENT_CREATOR)
    assert svc.meta_calls == [OTHER]


async def test_playing_video_with_cached_text_resolves_without_fetch(fetcher, svc):
    svc.rows[VID] = Transcript(VID, TEXT, "en", SOURCE_CAPTIONS)
    svc.seed_meta({"video_id": VID, "channel": CHANNEL, "subscriber_count": 5})
    out = await fetcher.resolve(playing(position_s=10.0), INTENT_SUMMARIZE)
    assert svc.get_calls == [] and out.body["text"] == TEXT


async def test_summary_takes_metadata_from_the_transcript_fetch(fetcher, svc):
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert svc.get_calls == [VID] and svc.meta_calls == []
    assert out.meta["channel"] == CHANNEL and out.body["text"] == TEXT


async def test_both_reads_hanging_stay_within_one_bound(fetcher, svc):
    svc.get_hang = True
    svc.meta_hang = True
    started = time.monotonic()
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert time.monotonic() - started < 0.5
    assert out.body is None and out.meta == {}
    assert sorted(gap_reasons(out)) == [contextfetch.REASON_TOO_LONG, contextfetch.REASON_TOO_LONG]


async def test_failed_transcript_keeps_the_channel_name(fetcher, svc):
    svc.get_error = YoutubeVideoError(REASON_PRIVATE)
    out = await fetcher.resolve(card(), INTENT_SUMMARIZE)
    assert out.body is None and out.meta["channel"] == CHANNEL
    assert gap_reasons(out) == ["This video is private."]
