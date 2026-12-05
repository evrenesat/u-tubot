"""Speech to text in pieces: order from the playhead, coverage, parts stored as each piece finishes."""

from __future__ import annotations

import pytest

from utubot.captions.asr import ASRResult
from utubot.captions.chunking import Span, plan_chunks
from utubot.captions.parts import Coverage, PartStore, order_spans
from utubot.captions.types import Segment
from utubot.db import Database

VID = "abcdefghijk"


def spans_of(total: float, part: float) -> list[Span]:
    return plan_chunks(total, part, 0.0)


def test_pieces_are_planned_without_overlap_and_cover_the_audio():
    spans = spans_of(1500.0, 600.0)
    assert [(s.start, s.end) for s in spans] == [(0.0, 600.0), (600.0, 1200.0), (1200.0, 1500.0)]


def test_without_a_focus_the_pieces_keep_their_order():
    spans = spans_of(1500.0, 600.0)
    assert order_spans(spans, None) == spans


def test_a_focus_puts_its_piece_first_then_the_pieces_after_it_then_the_ones_before():
    spans = spans_of(1800.0, 600.0)
    order = [s.index for s in order_spans(spans, 700.0)]
    assert order == [1, 2, 0]


def test_a_focus_past_the_last_piece_starts_again_from_the_first():
    spans = spans_of(1200.0, 600.0)
    assert [s.index for s in order_spans(spans, 5000.0)] == [0, 1]


def test_coverage_merges_touching_and_overlapping_intervals():
    cover = Coverage.of([(600.0, 1200.0), (0.0, 600.0), (1500.0, 1800.0)])
    assert cover.intervals == ((0.0, 1200.0), (1500.0, 1800.0))
    assert cover.covers(0.0) and cover.covers(1199.0) and not cover.covers(1200.0)
    assert not cover.covers(1300.0)


def test_covered_until_is_the_end_of_the_stretch_holding_the_position():
    cover = Coverage.of([(0.0, 600.0), (600.0, 1200.0)])
    assert cover.covered_until(100.0) == 1200.0
    assert cover.covered_until(2000.0) == 2000.0


def _result(lines: list[tuple[float, float, str]], lang: str = "tr") -> ASRResult:
    return ASRResult(
        words=[],
        language=lang,
        segments=[Segment(s, e, t) for s, e, t in lines],
        engine="mac",
        model="m",
    )


@pytest.fixture
def parts(tmp_path) -> PartStore:
    return PartStore(Database(tmp_path / "t.sqlite"))


def test_a_stored_piece_moves_its_times_onto_the_video(parts):
    parts.put(VID, Span(1, 600.0, 1200.0), _result([(1.0, 3.0, "merhaba")]), "job1")
    assert parts.lines(VID) == [(601.0, 603.0, "merhaba")]
    assert parts.starts(VID) == {600.0}
    assert parts.coverage(VID).intervals == ((600.0, 1200.0),)


def test_a_repeated_piece_replaces_the_stored_one(parts):
    parts.put(VID, Span(0, 0.0, 600.0), _result([(1.0, 2.0, "a")]), "job1")
    parts.put(VID, Span(0, 0.0, 600.0), _result([(1.0, 2.0, "b")]), "job2")
    assert [text for _, _, text in parts.lines(VID)] == ["b"]


def test_the_lines_come_back_in_time_order_across_pieces(parts):
    parts.put(VID, Span(1, 600.0, 1200.0), _result([(0.0, 1.0, "second")]), None)
    parts.put(VID, Span(0, 0.0, 600.0), _result([(5.0, 6.0, "first")]), None)
    assert [text for _, _, text in parts.lines(VID)] == ["first", "second"]


def test_pieces_of_one_video_do_not_show_for_another(parts):
    parts.put(VID, Span(0, 0.0, 600.0), _result([(1.0, 2.0, "x")]), None)
    assert parts.lines("otherotherot") == []
    assert parts.coverage("otherotherot").intervals == ()


class _Pipeline:
    """`transcribe_parts` with the audio and the engine stubbed: the piece order and the storing are real."""

    def __init__(self, cfg, parts: PartStore, total_s: float, fail_at: float | None = None):
        from utubot.captions.pipeline import CaptionPipeline

        self.cfg = cfg
        self.total_s = total_s
        self.fail_at = fail_at
        self.asked: list[float] = []
        self.pipeline = CaptionPipeline.__new__(CaptionPipeline)
        self.pipeline.cfg = cfg
        self.pipeline._audio = self._audio
        self.pipeline._asr_stage = self._asr_stage
        self.parts = parts

    async def _audio(self, video_id, requested, work, progress, *, priority, klass):
        return work / "audio.wav", "sha", self.total_s

    async def _asr_stage(self, video_id, wav, requested, progress, **kw):
        span_index = int(wav.stem.removeprefix("part"))
        span = spans_of(self.total_s, self.cfg.captions.asr_part_s)[span_index]
        self.asked.append(span.start)
        if self.fail_at is not None and span.start == self.fail_at:
            raise RuntimeError("engine down")
        return _result([(1.0, 2.0, f"piece {span_index}")])

    async def run(self, focus, *, video=VID):
        from unittest import mock

        async def in_thread(fn, *args):
            return fn(*args)

        def write(span, target):
            target.write_bytes(b"x")
            return target

        async def fake_thread_to_end(fn, wav, span, piece):
            return await in_thread(write, span, piece)

        with mock.patch("utubot.captions.pipeline.thread_to_end", fake_thread_to_end):
            await self.pipeline.transcribe_parts(
                video,
                lambda f: None,
                focus=focus,
                parts=self.parts,
            )


@pytest.fixture
def piece_cfg(cfg):
    cfg.captions.asr_part_s = 600.0
    cfg.captions.keep_media = True
    return cfg


async def test_pieces_are_transcribed_from_the_focus_and_each_is_stored_at_once(
    piece_cfg, tmp_path
):
    parts = PartStore(Database(tmp_path / "t.sqlite"))
    rig = _Pipeline(piece_cfg, parts, total_s=1800.0)
    await rig.run(focus=lambda: 700.0)
    assert rig.asked == [600.0, 1200.0, 0.0]
    assert parts.coverage(VID).intervals == ((0.0, 1800.0),)


async def test_a_restart_repeats_only_the_piece_that_was_not_stored(piece_cfg, tmp_path):
    parts = PartStore(Database(tmp_path / "t.sqlite"))
    parts.put(VID, spans_of(1800.0, 600.0)[0], _result([(1.0, 2.0, "kept")]), None)
    rig = _Pipeline(piece_cfg, parts, total_s=1800.0)
    await rig.run(focus=lambda: None)
    assert rig.asked == [600.0, 1200.0]
    assert [t for _, _, t in parts.lines(VID)][0] == "kept"


async def test_a_failing_piece_keeps_the_pieces_already_stored(piece_cfg, tmp_path):
    parts = PartStore(Database(tmp_path / "t.sqlite"))
    rig = _Pipeline(piece_cfg, parts, total_s=1800.0, fail_at=600.0)
    with pytest.raises(RuntimeError):
        await rig.run(focus=lambda: None)
    assert parts.coverage(VID).intervals == ((0.0, 600.0),)


def test_only_a_long_video_is_transcribed_in_pieces(env_jobs):
    jobs = env_jobs
    jobs.transcripts.store_meta(VID, {"duration_s": 900})
    assert jobs._in_pieces(VID) is False
    jobs.transcripts.store_meta(VID, {"duration_s": 5400})
    assert jobs._in_pieces(VID) is True
    jobs.transcripts.store_meta("otherotherot", {})
    assert jobs._in_pieces("otherotherot") is False


@pytest.fixture
def env_jobs(tmp_path, cfg):
    from utubot.captions.jobs import JobQueue
    from utubot.captions.pipeline import CaptionPipeline
    from utubot.transcripts import TranscriptService

    db = Database(tmp_path / "j.sqlite")
    transcripts = TranscriptService(cfg, db, fetcher=None)
    pipeline = CaptionPipeline(cfg, db, asr=None)
    return JobQueue(cfg, db, pipeline, transcripts)


def test_set_focus_moves_the_queued_transcript_job_and_nothing_else(env_jobs):
    jobs = env_jobs
    job = jobs.enqueue_transcript("owner", VID, "t")
    assert jobs.db.one("SELECT focus_s FROM jobs WHERE id=?", [job["id"]])["focus_s"] is None
    assert jobs.set_focus(VID, 1500.0) is True
    assert jobs.db.one("SELECT focus_s FROM jobs WHERE id=?", [job["id"]])["focus_s"] == 1500.0
    assert jobs.set_focus("otherotherot", 10.0) is False


class _Engine:
    """A speech engine for the pieces: `silent` pieces hear no speech, `broken` pieces raise."""

    def __init__(self, silent=(), broken=()):
        from utubot.captions.asr import ASRError

        self.silent = set(silent)
        self.broken = set(broken)
        self.error = ASRError
        self.asked: list[float] = []

    async def transcribe(self, wav, requested, progress, **kw):
        start = float(wav.stem.removeprefix("part")) * 600.0
        self.asked.append(start)
        if start in self.broken:
            raise self.error("engine down")
        if start in self.silent:
            return ASRResult(words=[], language=None, segments=[], engine="mac", model="m")
        return _result([(1.0, 2.0, f"piece {int(start)}")])

    def estimate_s(self, *args):
        return None


def _real_pipeline(cfg, engine, parts: PartStore):
    from unittest import mock

    from utubot.captions.pipeline import CaptionPipeline

    pipeline = CaptionPipeline(cfg, parts.db, asr=engine)
    pipeline._audio = _audio
    return pipeline, mock


async def _audio(video_id, requested, work, progress, *, priority, klass):
    return work / "audio.wav", "sha", 1800.0


async def _run_real(cfg, parts, engine):
    from unittest import mock

    pipeline, mock = _real_pipeline(cfg, engine, parts)

    async def fake_thread_to_end(fn, wav, span, piece):
        piece.write_bytes(b"x")
        return piece

    with mock.patch("utubot.captions.pipeline.thread_to_end", fake_thread_to_end):
        await pipeline.transcribe_parts(VID, lambda f: None, focus=lambda: None, parts=parts)


async def test_a_piece_without_speech_is_stored_as_done_and_the_job_goes_on(piece_cfg, tmp_path):
    parts = PartStore(Database(tmp_path / "t.sqlite"))
    engine = _Engine(silent={600.0})
    await _run_real(piece_cfg, parts, engine)
    assert engine.asked == [0.0, 600.0, 1200.0]
    assert parts.coverage(VID).intervals == ((0.0, 1800.0),)
    marks = {
        row["start"]: row["speechless"]
        for row in parts.db.all("SELECT start, speechless FROM transcript_parts")
    }
    assert marks == {0.0: 0, 600.0: 1, 1200.0: 0}
    assert [text for _, _, text in parts.lines(VID)] == ["piece 0", "piece 1200"]


async def test_an_engine_error_in_the_middle_still_fails_the_piece(piece_cfg, tmp_path):
    from utubot.captions.asr import ASRError

    parts = PartStore(Database(tmp_path / "t.sqlite"))
    engine = _Engine(broken={600.0})
    with pytest.raises(ASRError):
        await _run_real(piece_cfg, parts, engine)
    assert parts.coverage(VID).intervals == ((0.0, 600.0),)


def test_a_silent_piece_is_stored_with_no_lines_and_marked(tmp_path):
    parts = PartStore(Database(tmp_path / "t.sqlite"))
    parts.put(VID, Span(1, 600.0, 1200.0), _result([]), None)
    assert parts.lines(VID) == []
    assert parts.coverage(VID).intervals == ((600.0, 1200.0),)
    assert parts.rows(VID)[0]["speechless"] == 1
