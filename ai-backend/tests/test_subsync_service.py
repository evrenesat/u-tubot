"""The subtitle sync job (checkpoint a2 of the `subsync-autosync` plan): the window order, the fit and
the early stop, the language verdict, the two shared tables, the one-job limits and every failure's one
line.

The window step is the injected `listener` (the seam the task names), and the track probe is a fake, so
no film is read and no speech-to-text engine runs; the two pure helpers (`_window_order`, `_proxy_reason`)
are tested directly. The default listener's own error mapping is tested with `extract_window` replaced.
No real service is contacted.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time

import pytest

from utubot import subsync_service as ss
from utubot.captions.asr import ASRError, ASRResult
from utubot.captions.types import Word
from utubot.config import Config
from utubot.db import Database
from utubot.films import FilmRefused, film_source
from utubot.llm import INTERACTIVE
from utubot.research_transcribe import NO_AUDIO, AudioTrack, SliceUnavailable
from utubot.screens import BUDGET, ORIGIN_REFUSED_HOST
from utubot.subsync_audio import AudioWindowTruncated, Window
from utubot.subsync_fit import IN_SYNC, SHIFT, UNCERTAIN
from utubot.subsync_service import (
    OTHER_LANGUAGE,
    REASON_ASR,
    REASON_BUDGET,
    REASON_BUSY,
    REASON_FAILED,
    REASON_NO_AUDIO,
    REASON_STREAM,
    REASON_SUBTITLE,
    REASON_TIMEOUT,
    REASON_WINDOW,
    STATE_DONE,
    STATE_FAILED,
    STATE_NONE,
    STATE_RUNNING,
    SubtitleSync,
    WindowEvidence,
    _proxy_reason,
    _window_order,
    file_key,
)

STREAM = "http://127.0.0.1:9/film.mkv"
DURATION_MS = 1_800_000  # a 30 min film: four windows
SIZE = 500 * 1024 * 1024
SOURCE = film_source("imdb:tt0111161", "Movie.mkv|99", DURATION_MS)


def unique_cues(n: int = 12, *, first: float = 5.0, step: float = 3.0):
    """Cues whose text carries a unique gram per line, the pattern `text_anchors` can place."""
    return [
        (first + i * step, first + i * step + 2.0, f"unique phrase number {i} about nothing else")
        for i in range(n)
    ]


def cue_words(cues, delta: float, *, step: float = 0.4, wlen: float = 0.35):
    """Words of every cue's text placed `delta` behind the subtitle clock (so the fit's delta is `delta`)."""
    words: list[Word] = []
    for start, _end, text in cues:
        base = start - delta
        for j, token in enumerate(text.split()):
            words.append(Word(base + j * step, base + j * step + wlen, token))
    return words


class FakeFilms:
    """A `FilmSubtitles` stand-in: the cues, language and bytes `cues_of` answers with."""

    def __init__(self, cues, lang: str = "eng", body: bytes = b"subtitle bytes"):
        self.cues = cues
        self.lang = lang
        self.body = body

    async def cues_of(self, source, *, file_name, size_bytes, subtitle):
        return self.cues, self.lang, self.body


class FakeASR:
    """A speech-to-text backend that records each call and answers fixed words."""

    def __init__(self, words=None, language: str = "en", fail: bool = False):
        self.words = words or []
        self.language = language
        self.fail = fail
        self.calls: list[dict] = []

    async def transcribe(
        self, wav, language, progress, *, priority=0, want_words=True, expected_language=None
    ):
        self.calls.append(
            {
                "language": language,
                "want_words": want_words,
                "priority": priority,
                "expected_language": expected_language,
            }
        )
        if self.fail:
            raise ASRError("engine down")
        return ASRResult(words=self.words, language=self.language)


def make_cfg(tmp_path, **sync) -> Config:
    cfg = Config()
    cfg.server.data_dir = str(tmp_path / "data")
    cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    cfg.cuts.watched.film_timeout_s = 5.0
    for key, value in sync.items():
        setattr(cfg.films.sync, key, value)
    return cfg


def make_service(tmp_path, films, listener=None, asr=None, db=None, **sync):
    cfg = make_cfg(tmp_path, **sync)
    database = db or Database(str(tmp_path / "sync.db"))
    return SubtitleSync(cfg, database, films, asr or FakeASR(), listener=listener), database


def aligning_listener(cues, delta: float, *, language: str = "en", calls: list | None = None):
    """The window step: every window says the whole subtitle, `delta` behind the subtitle clock."""
    words = cue_words(cues, delta)

    async def listener(proxy, track, window):
        if calls is not None:
            calls.append(window.percent)
        return WindowEvidence(window.start_s, window.length_s, language, list(words))

    return listener


def silent_listener(language: str = "tr", calls: list | None = None):
    """The window step: words that place no anchor (an uncertain fit) in `language`."""

    async def listener(proxy, track, window):
        if calls is not None:
            calls.append(window.percent)
        return WindowEvidence(window.start_s, window.length_s, language, [])

    return listener


async def settle(svc, source, file_name, size, subtitle, *, timeout: float = 5.0) -> dict:
    """Poll `status` until the job leaves `running` (the TV's own loop)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = await svc.status(source, file_name, size, subtitle)
        if body["state"] != STATE_RUNNING:
            return body
        await asyncio.sleep(0.01)
    raise AssertionError("the job did not settle")


@pytest.fixture
def probe(monkeypatch):
    """The track probe: one stereo English track, never a real ffprobe."""

    async def fake(url, timeout_s):
        return [AudioTrack(0, 2, "eng")]

    monkeypatch.setattr(ss, "probe_film_tracks", fake)


# ---- the pure helpers --------------------------------------------------------------------------------


class TestHelpers:
    def test_the_window_order_is_first_last_middle_then_the_rest(self):
        windows = [Window(p, float(p), 1.0) for p in (10, 35, 60, 85)]
        assert [w.percent for w in _window_order(windows)] == [10, 85, 60, 35]
        six = [Window(p, float(p), 1.0) for p in (8, 24, 40, 56, 72, 88)]
        assert [w.percent for w in _window_order(six)] == [8, 88, 56, 24, 40, 72]

    def test_a_short_plan_is_left_alone(self):
        windows = [Window(10, 1.0, 1.0), Window(35, 2.0, 1.0)]
        assert [w.percent for w in _window_order(windows)] == [10, 35]

    def test_the_proxy_reason_names_budget_stream_or_window(self):
        class P:
            def __init__(self, reason):
                self.reason = reason

        assert _proxy_reason(P(BUDGET)) == REASON_BUDGET
        assert _proxy_reason(P(ORIGIN_REFUSED_HOST)) == REASON_STREAM
        assert _proxy_reason(P(None)) == REASON_WINDOW

    def test_the_file_key_is_the_release_and_the_size(self):
        assert file_key(SOURCE, 99) == f"rel:{SOURCE.video_id}:99"
        assert file_key(SOURCE, None) == f"rel:{SOURCE.video_id}:0"


# ---- the body and the stored result ------------------------------------------------------------------


class TestStoredResult:
    async def test_a_stored_result_is_answered_without_a_job(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        sha = hashlib.sha1(films.body).hexdigest()
        calls: list = []
        svc, db = make_service(
            tmp_path, films, listener=aligning_listener(films.cues, 2.4, calls=calls)
        )
        db.execute(
            "INSERT INTO film_subtitle_sync(file_key, subtitle_sha, verdict, offset_ms, scale,"
            " confidence, anchors, windows, median_error_ms, updated_ms)"
            " VALUES(?,?,?,?,?,?,?,?,?,0)",
            [file_key(SOURCE, 99), sha, SHIFT, -2400, 1.0, "high", 12, 2, 0],
        )
        body = await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        assert body["state"] == STATE_DONE and body["verdict"] == SHIFT
        assert body["offset_ms"] == -2400 and body["confidence"] == "high"
        assert calls == [], "a stored result answers with no job"

    async def test_status_reads_the_stored_result(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        sha = hashlib.sha1(films.body).hexdigest()
        svc, db = make_service(tmp_path, films)
        db.execute(
            "INSERT INTO film_subtitle_sync(file_key, subtitle_sha, verdict, offset_ms, scale,"
            " confidence, anchors, windows, median_error_ms, updated_ms)"
            " VALUES(?,?,?,?,?,?,?,?,?,0)",
            [file_key(SOURCE, 99), sha, IN_SYNC, 0, 1.0, "high", 12, 2, 0],
        )
        body = await svc.status(SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_DONE and body["verdict"] == IN_SYNC

    async def test_status_is_none_before_anything(self, tmp_path, probe):
        svc, _db = make_service(tmp_path, FakeFilms(unique_cues()))
        body = await svc.status(SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_NONE and body["reason"] is None
        assert body["verdict"] is None and body["message"]


# ---- the job flow ------------------------------------------------------------------------------------


class TestJobFlow:
    async def test_a_shift_is_fitted_stored_and_answered(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        svc, db = make_service(tmp_path, films, listener=aligning_listener(films.cues, 2.4))
        running = await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        assert running["state"] == STATE_RUNNING
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_DONE
        assert body["verdict"] == SHIFT
        assert body["offset_ms"] == pytest.approx(-2400, abs=80)
        row = db.one(
            "SELECT verdict, offset_ms FROM film_subtitle_sync WHERE file_key=? AND subtitle_sha=?",
            [file_key(SOURCE, 99), hashlib.sha1(films.body).hexdigest()],
        )
        assert row["verdict"] == SHIFT
        assert row["offset_ms"] == pytest.approx(-2400, abs=80)
        evidence = db.one(
            "SELECT evidence_json FROM film_audio_evidence WHERE file_key=?", [file_key(SOURCE, 99)]
        )
        assert evidence is not None and len(json.loads(evidence["evidence_json"])) >= 1

    async def test_the_windows_run_first_last_middle_then_the_rest_and_stop_early(
        self, tmp_path, probe
    ):
        films = FakeFilms(unique_cues())
        calls: list = []
        svc, _db = make_service(
            tmp_path, films, listener=aligning_listener(films.cues, 2.4, calls=calls)
        )
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["verdict"] == SHIFT
        assert calls == [10, 85, 60, 35], "first, last, middle, then the verdict stops it"

    async def test_an_in_sync_fit_stops_the_job_after_the_fourth_window(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        calls: list = []
        svc, _db = make_service(
            tmp_path, films, listener=aligning_listener(films.cues, 0.0, calls=calls)
        )
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["verdict"] == IN_SYNC
        assert calls == [10, 85, 60, 35]

    async def test_a_stored_evidence_row_is_matched_without_reading_the_film(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        key = file_key(SOURCE, 99)
        words = cue_words(films.cues, 2.4)
        evidence = [
            {
                "start": start,
                "length": 2.0,
                "language": "en",
                "words": [[w.start, w.end, w.text] for w in words],
            }
            for start in (1.0, 200.0)
        ]
        calls: list = []
        svc, db = make_service(
            tmp_path, films, listener=aligning_listener(films.cues, 2.4, calls=calls)
        )
        db.execute(
            "INSERT INTO film_audio_evidence(file_key, audio_lang, evidence_json, updated_ms)"
            " VALUES(?,?,?,0)",
            [key, "en", json.dumps(evidence)],
        )
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["verdict"] == SHIFT
        assert body["offset_ms"] == pytest.approx(-2400, abs=80)
        assert calls == [], "the stored evidence is matched with no film read"

    async def test_the_language_check_turns_an_uncertain_fit_into_other_language(
        self, tmp_path, probe
    ):
        films = FakeFilms(unique_cues(), lang="eng")
        svc, _db = make_service(tmp_path, films, listener=silent_listener("tur"))
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["verdict"] == OTHER_LANGUAGE

    async def test_a_matching_language_stays_uncertain(self, tmp_path, probe):
        films = FakeFilms(unique_cues(), lang="eng")
        svc, _db = make_service(tmp_path, films, listener=silent_listener("eng"))
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["verdict"] == UNCERTAIN


# ---- the limits --------------------------------------------------------------------------------------


class TestLimits:
    async def test_a_second_film_is_busy_while_one_job_runs(self, tmp_path, probe):
        gate = asyncio.Event()
        films = FakeFilms(unique_cues())

        async def gated(proxy, track, window):
            await gate.wait()
            return WindowEvidence(window.start_s, window.length_s, "en", [])

        svc, _db = make_service(tmp_path, films, listener=gated)
        other = film_source("imdb:tt0000002", "Other.mkv|1", DURATION_MS)
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        busy = await svc.start(other, "Other.mkv", 1, "1", STREAM, DURATION_MS, None)
        assert busy["state"] == STATE_FAILED and busy["reason"] == REASON_BUSY
        gate.set()
        assert (await settle(svc, SOURCE, "Movie.mkv", 99, "1"))["state"] == STATE_DONE

    async def test_the_same_release_joins_the_running_job(self, tmp_path, probe):
        gate = asyncio.Event()
        films = FakeFilms(unique_cues())
        calls: list = []

        async def gated(proxy, track, window):
            calls.append(window.percent)
            await gate.wait()
            return WindowEvidence(window.start_s, window.length_s, "en", [])

        svc, _db = make_service(tmp_path, films, listener=gated)
        first = await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        second = await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        assert first["state"] == STATE_RUNNING and second["state"] == STATE_RUNNING
        assert len(svc._jobs) == 1, "the same release joins, it does not start a second job"
        gate.set()
        assert (await settle(svc, SOURCE, "Movie.mkv", 99, "1"))["state"] == STATE_DONE

    async def test_the_whole_job_is_under_the_job_timeout(self, tmp_path, probe):
        films = FakeFilms(unique_cues())

        async def slow(proxy, track, window):
            await asyncio.sleep(5)
            return WindowEvidence(window.start_s, window.length_s, "en", [])

        svc, _db = make_service(tmp_path, films, listener=slow, job_timeout_s=0.2)
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_FAILED and body["reason"] == REASON_TIMEOUT

    async def test_a_restart_answers_none_for_a_failed_job(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        db = Database(str(tmp_path / "sync.db"))

        async def boom(proxy, track, window):
            raise ASRError("down")

        svc, _ = make_service(tmp_path, films, listener=boom, db=db)
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        assert (await settle(svc, SOURCE, "Movie.mkv", 99, "1"))["reason"] == REASON_ASR
        restarted = SubtitleSync(make_cfg(tmp_path), db, films, FakeASR())
        body = await restarted.status(SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_NONE, "a failed job lives in memory only"


# ---- the failures ------------------------------------------------------------------------------------


class TestFailures:
    async def test_a_subtitle_that_is_not_offered_is_one_line(self, tmp_path, probe):
        class Refused(FakeFilms):
            async def cues_of(self, source, *, file_name, size_bytes, subtitle):
                raise FilmRefused("That subtitle is not offered for this film.", reason="none")

        svc, _db = make_service(tmp_path, Refused(unique_cues()))
        body = await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        assert body["state"] == STATE_FAILED
        assert body["reason"] == REASON_SUBTITLE
        assert body["message"] == "That subtitle is not offered for this film."

    async def test_a_film_with_no_audio_track_says_so(self, tmp_path, monkeypatch):
        async def no_audio(url, timeout_s):
            raise SliceUnavailable(NO_AUDIO)

        monkeypatch.setattr(ss, "probe_film_tracks", no_audio)
        films = FakeFilms(unique_cues())
        svc, _db = make_service(tmp_path, films, listener=silent_listener())
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_FAILED and body["reason"] == REASON_NO_AUDIO

    async def test_a_speech_engine_failure_is_one_line(self, tmp_path, probe):
        async def boom(proxy, track, window):
            raise ASRError("down")

        films = FakeFilms(unique_cues())
        svc, db = make_service(tmp_path, films, listener=boom)
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_FAILED and body["reason"] == REASON_ASR
        assert db.one("SELECT 1 FROM film_subtitle_sync") is None, "a failed job stores no result"

    async def test_a_failed_job_keeps_the_evidence_it_heard(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        heard: list = []

        async def flaky(proxy, track, window):
            if heard:
                raise ASRError("down")
            heard.append(window.percent)
            return WindowEvidence(window.start_s, window.length_s, "en", [])

        svc, db = make_service(tmp_path, films, listener=flaky)
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["reason"] == REASON_ASR
        row = db.one(
            "SELECT evidence_json FROM film_audio_evidence WHERE file_key=?", [file_key(SOURCE, 99)]
        )
        assert row is not None and len(json.loads(row["evidence_json"])) == 1
        assert db.one("SELECT 1 FROM film_subtitle_sync") is None

    async def test_an_empty_window_plan_is_a_failure(self, tmp_path, probe):
        films = FakeFilms(unique_cues())
        svc, _db = make_service(tmp_path, films, listener=silent_listener())
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, None, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_FAILED and body["reason"] == REASON_FAILED


# ---- the default listener ------------------------------------------------------------------------------


class TestDefaultListener:
    async def test_the_window_start_is_added_to_the_words_and_the_engine_is_asked_for_words(
        self, tmp_path, probe, monkeypatch
    ):
        def fake_extract(url, window, *, channels, target, audio_index, timeout_s, proxy):
            target.write_bytes(b"RIFF----WAVE")
            return target

        monkeypatch.setattr(ss, "extract_window", fake_extract)
        films = FakeFilms(unique_cues())
        asr = FakeASR(words=[Word(0.0, 0.3, "unique")], language="en")
        svc, db = make_service(tmp_path, films, asr=asr)
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        call = asr.calls[0]
        assert call["want_words"] is True and call["priority"] == INTERACTIVE
        assert call["language"] == "eng" and call["expected_language"] == "en"
        row = db.one(
            "SELECT evidence_json FROM film_audio_evidence WHERE file_key=?", [file_key(SOURCE, 99)]
        )
        first = json.loads(row["evidence_json"])[0]
        assert first["words"][0][0] == pytest.approx(first["start"]), "the window start is added"

    async def test_a_window_cut_to_nothing_is_a_window_failure(self, tmp_path, probe, monkeypatch):
        def empty(url, window, *, channels, target, audio_index, timeout_s, proxy):
            raise AudioWindowTruncated("short", 0.0)

        monkeypatch.setattr(ss, "extract_window", empty)
        films = FakeFilms(unique_cues())
        svc, _db = make_service(tmp_path, films, asr=FakeASR())
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_FAILED and body["reason"] == REASON_WINDOW

    async def test_a_speech_engine_failure_in_the_default_listener_is_one_line(
        self, tmp_path, probe, monkeypatch
    ):
        def fake_extract(url, window, *, channels, target, audio_index, timeout_s, proxy):
            target.write_bytes(b"RIFF----WAVE")
            return target

        monkeypatch.setattr(ss, "extract_window", fake_extract)
        films = FakeFilms(unique_cues())
        svc, _db = make_service(tmp_path, films, asr=FakeASR(fail=True))
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        body = await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        assert body["state"] == STATE_FAILED and body["reason"] == REASON_ASR


# ---- the log line --------------------------------------------------------------------------------------


class TestLogLine:
    async def test_one_line_per_job_with_the_numbers_and_no_address(self, tmp_path, probe, caplog):
        caplog.set_level(logging.INFO, logger="utubot.subsync_service")
        films = FakeFilms(unique_cues())
        svc, _db = make_service(tmp_path, films, listener=aligning_listener(films.cues, 2.4))
        await svc.start(SOURCE, "Movie.mkv", 99, "1", STREAM, DURATION_MS, None)
        await settle(svc, SOURCE, "Movie.mkv", 99, "1")
        lines = [r.getMessage() for r in caplog.records if r.name == "utubot.subsync_service"]
        assert len(lines) == 1
        line = lines[0]
        assert "subtitle sync done" in line and "windows" in line and "anchors" in line
        assert "shift" in line
        assert "http" not in line and "127.0.0.1" not in line and STREAM not in line
