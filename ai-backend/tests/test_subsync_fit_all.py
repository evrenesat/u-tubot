"""Scoring every listed subtitle against the stored transcript (checkpoint b1 of the `subsync-autosync`
plan): `SubtitleSync.fit_all` and the route `GET /v1/films/subtitles/fit`.

The picker is a stand-in (`FakePicker`: the ids of the list, the cues and bytes of each), the words are
evidence written straight into `film_audio_evidence` as a finished job would have written them, and the
window step is a listener that fails the test when it is called: no film byte is read and no speech
engine runs here. No real service is contacted.
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from tests.test_subsync_service import FakeASR, cue_words, unique_cues
from tests.test_voice_api import anon_client
from utubot import subsync_service as ss
from utubot.config import Config
from utubot.db import Database
from utubot.films import FilmRefused, Listing, film_source
from utubot.subsync_fit import (
    CONF_HIGH,
    CONF_LOW,
    DIFFERENT_CUT,
    IN_SYNC,
    SHIFT,
    UNCERTAIN,
)
from utubot.subsync_service import SubtitleSync, WindowEvidence, file_key

KEY = "imdb:tt0111161"
FILE = "The.Movie.1994.1080p.BluRay.x264-GROUP.mkv"
SIZE = 500 * 1024 * 1024
DURATION_MS = 1_800_000
SOURCE = film_source(KEY, FILE, DURATION_MS)
PARAMS = {"source_key": KEY, "file_name": FILE, "size": SIZE, "lang": "en"}
CUES = unique_cues()
SHORT = unique_cues(6)


class FakePicker:
    """A `FilmSubtitles` stand-in: the ids the list answers with, and the cues and bytes of each."""

    def __init__(self, ids: list[str], files: dict[str, tuple[list, bytes]] | None = None):
        self.ids = ids
        self.files = files or {}
        self.listed: list[dict] = []
        self.asked: list[str] = []

    async def listing(self, film, **kwargs):
        self.listed.append(kwargs)
        return Listing([{"id": sid, "lang": "eng"} for sid in self.ids], [], None)

    async def cues_of(self, source, *, file_name, size_bytes, subtitle):
        self.asked.append(subtitle)
        found = self.files.get(subtitle)
        if found is None:
            raise FilmRefused("That subtitle is not offered for this film.", reason="none")
        cues, body = found
        return cues, "eng", body


def make_service(tmp_path, picker, listener=None) -> tuple[SubtitleSync, Database]:
    cfg = Config()
    cfg.server.data_dir = str(tmp_path / "data")
    db = Database(str(tmp_path / "sync.db"))
    return SubtitleSync(cfg, db, picker, FakeASR(), listener=listener), db


def store_evidence(db: Database, svc: SubtitleSync, cues, delta: float, windows: int = 2) -> None:
    """What a finished job heard: the same words in `windows` windows, `delta` behind the clock."""
    words = cue_words(cues, delta)
    svc._store_evidence(
        SimpleNamespace(file_key=file_key(SOURCE, SIZE)),
        [WindowEvidence(i * 600.0, 60.0, "en", list(words)) for i in range(windows)],
        "en",
    )


def never_listener(proxy, track, window):  # pragma: no cover - the test fails when it is called
    raise AssertionError("fit_all must not listen to the film")


def stored_rows(db: Database) -> list[tuple]:
    return [
        (row["file_key"], row["subtitle_sha"], row["verdict"], row["offset_ms"], row["anchors"])
        for row in db.all("SELECT * FROM film_subtitle_sync ORDER BY rowid")
    ]


def row(sid: str, verdict: str, confidence: str, anchors: int, offset_ms: int = 0) -> dict:
    return {
        "id": sid,
        "verdict": verdict,
        "offset_ms": offset_ms,
        "scale": 1.0,
        "confidence": confidence,
        "anchors": anchors,
    }


# ---- the best row ---------------------------------------------------------------------------------------


class TestBestRow:
    def test_the_confident_verdict_with_the_most_anchors_wins(self):
        rows = [row("few", SHIFT, CONF_HIGH, 12), row("many", SHIFT, CONF_HIGH, 24)]

        assert ss._best_row(rows) == "many"

    def test_a_tie_goes_to_the_smaller_absolute_offset(self):
        rows = [row("far", SHIFT, CONF_HIGH, 24, -2400), row("near", IN_SYNC, CONF_HIGH, 24, 600)]

        assert ss._best_row(rows) == "near"

    def test_nothing_confident_means_no_best(self):
        rows = [
            row("cut", UNCERTAIN, CONF_LOW, 24),
            row("sure", SHIFT, CONF_LOW, 12),
            row("different", DIFFERENT_CUT, CONF_HIGH, 24),
        ]

        assert ss._best_row(rows) is None

    def test_an_empty_list_has_no_best(self):
        assert ss._best_row([]) is None


# ---- the service ----------------------------------------------------------------------------------------


class TestFitAll:
    async def test_without_stored_evidence_the_list_is_never_asked(self, tmp_path):
        picker = FakePicker(["a", "b"])
        svc, db = make_service(tmp_path, picker, listener=never_listener)

        answer = await svc.fit_all(SOURCE, FILE, SIZE, "en", DURATION_MS)

        assert answer == {"evidence": False, "subtitles": []}
        assert picker.listed == [] and picker.asked == [] and stored_rows(db) == []

    async def test_the_evidence_of_another_release_is_not_used(self, tmp_path):
        picker = FakePicker(["one"], {"one": (CUES, b"one")})
        svc, _db = make_service(tmp_path, picker, listener=never_listener)
        store_evidence(_db, svc, CUES, 0.0)
        other = film_source(KEY, "Other.Movie.mkv|77", DURATION_MS)

        answer = await svc.fit_all(other, "Other.Movie.mkv|77", 77, "en", DURATION_MS)

        assert answer == {"evidence": False, "subtitles": []} and picker.asked == []

    async def test_every_listed_subtitle_is_scored_and_stored(self, tmp_path):
        picker = FakePicker(
            ["long", "short"], {"long": (CUES, b"bytes long"), "short": (SHORT, b"bytes short")}
        )
        svc, db = make_service(tmp_path, picker, listener=never_listener)
        store_evidence(db, svc, CUES, 0.0)

        answer = await svc.fit_all(SOURCE, FILE, SIZE, "en", DURATION_MS)

        assert answer["evidence"] is True
        assert [r["id"] for r in answer["subtitles"]] == ["long", "short"]
        assert [r["verdict"] for r in answer["subtitles"]] == [IN_SYNC, IN_SYNC]
        assert all(
            r["confidence"] == CONF_HIGH and r["offset_ms"] == 0 for r in answer["subtitles"]
        )
        assert [r["anchors"] for r in answer["subtitles"]] == [24, 12]
        assert answer["best"] == "long"
        assert picker.asked == ["long", "short"]
        assert stored_rows(db) == [
            (file_key(SOURCE, SIZE), hashlib.sha1(b"bytes long").hexdigest(), IN_SYNC, 0, 24),
            (file_key(SOURCE, SIZE), hashlib.sha1(b"bytes short").hexdigest(), IN_SYNC, 0, 12),
        ]

    async def test_a_shift_is_scored_with_its_offset(self, tmp_path):
        picker = FakePicker(["one"], {"one": (CUES, b"one")})
        svc, _db = make_service(tmp_path, picker, listener=never_listener)
        store_evidence(_db, svc, CUES, 2.4)

        answer = await svc.fit_all(SOURCE, FILE, SIZE, "en", DURATION_MS)

        assert answer["subtitles"][0]["verdict"] == SHIFT
        assert answer["subtitles"][0]["offset_ms"] == pytest.approx(-2400, abs=80)
        assert answer["best"] == "one"

    async def test_the_facts_of_the_list_route_reach_the_picker(self, tmp_path):
        picker = FakePicker([])
        svc, db = make_service(tmp_path, picker, listener=never_listener)
        store_evidence(db, svc, CUES, 0.0)

        await svc.fit_all(SOURCE, FILE, SIZE, "tr", 900_000)

        assert picker.listed == [
            {
                "file_name": FILE,
                "size_bytes": SIZE,
                "preferred_language": "tr",
                "duration_ms": 900_000,
                "show_all": True,
            }
        ]

    async def test_no_confident_verdict_means_no_best(self, tmp_path):
        picker = FakePicker(["odd"], {"odd": (unique_cues(2), b"odd")})
        svc, _db = make_service(tmp_path, picker, listener=never_listener)
        store_evidence(_db, svc, CUES, 2.4)

        answer = await svc.fit_all(SOURCE, FILE, SIZE, "en", DURATION_MS)

        assert answer["best"] is None
        assert answer["subtitles"][0]["verdict"] == UNCERTAIN
        assert answer["subtitles"][0]["confidence"] == CONF_LOW

    async def test_a_subtitle_that_cannot_be_downloaded_is_uncertain(self, tmp_path):
        picker = FakePicker(["gone", "here"], {"here": (CUES, b"here")})
        svc, db = make_service(tmp_path, picker, listener=never_listener)
        store_evidence(db, svc, CUES, 0.0)

        answer = await svc.fit_all(SOURCE, FILE, SIZE, "en", DURATION_MS)

        assert [r["id"] for r in answer["subtitles"]] == ["gone", "here"]
        gone = answer["subtitles"][0]
        assert (gone["verdict"], gone["confidence"], gone["anchors"]) == (UNCERTAIN, CONF_LOW, 0)
        assert gone["offset_ms"] == 0 and gone["scale"] == 1.0
        assert answer["best"] == "here"
        assert len(stored_rows(db)) == 1, "nothing is stored for a file that never arrived"

    async def test_the_matching_runs_off_the_event_loop(self, tmp_path, monkeypatch):
        picker = FakePicker(["one"], {"one": (CUES, b"one")})
        svc, db = make_service(tmp_path, picker, listener=never_listener)
        store_evidence(db, svc, CUES, 0.0)
        threads: list[str] = []
        real = ss.asyncio.to_thread

        async def watched(func, *args, **kwargs):
            threads.append(func.__name__)
            return await real(func, *args, **kwargs)

        monkeypatch.setattr(ss.asyncio, "to_thread", watched)

        answer = await svc.fit_all(SOURCE, FILE, SIZE, "en", DURATION_MS)

        assert threads == ["_match"] and answer["best"] == "one"


# ---- the route ------------------------------------------------------------------------------------------


class FakeFit:
    """The route's stand-in for the scoring: it records the facts and answers a canned body."""

    def __init__(self, answer: dict):
        self.answer = answer
        self.calls: list[tuple] = []

    async def fit_all(self, source, file_name, size, lang, duration_ms):
        self.calls.append((source, file_name, size, lang, duration_ms))
        return self.answer


@pytest.fixture
def routes(env):
    env.fit = FakeFit({"evidence": False, "subtitles": []})
    env.svc.subsync = env.fit
    return env


async def test_the_route_answers_the_scoring_and_takes_the_facts_of_the_list(routes):
    routes.fit.answer = {
        "evidence": True,
        "best": "in",
        "subtitles": [row("in", IN_SYNC, CONF_HIGH, 24)],
    }

    resp = await routes.client.get("/v1/films/subtitles/fit", params=PARAMS)

    assert resp.status_code == 200, resp.text
    assert resp.json() == routes.fit.answer
    source, file_name, size, lang, duration_ms = routes.fit.calls[0]
    assert source.key == KEY and source.release_key == film_source(KEY, FILE).release_key
    assert (file_name, size, lang, duration_ms) == (FILE, SIZE, "en", None)


async def test_the_route_takes_the_optional_facts(routes):
    await routes.client.get(
        "/v1/films/subtitles/fit",
        params={"source_key": KEY, "file_name": FILE, "lang": "tr", "duration_ms": 900_000},
    )

    _source, _file, size, lang, duration_ms = routes.fit.calls[0]
    assert (size, lang, duration_ms) == (None, "tr", 900_000)


async def test_a_bad_release_fact_is_400_and_never_reaches_the_scoring(routes):
    resp = await routes.client.get(
        "/v1/films/subtitles/fit", params={"source_key": "tt0111161", "file_name": FILE}
    )

    assert resp.status_code == 400 and routes.fit.calls == []


async def test_the_route_needs_a_signed_in_user(routes):
    anon = anon_client(routes)

    assert (await anon.get("/v1/films/subtitles/fit", params=PARAMS)).status_code == 401


async def test_a_refused_list_is_the_refusal(routes):
    async def refused(*_args, **_kwargs):
        raise FilmRefused("The subtitles service could not be reached.", reason="service")

    routes.fit.fit_all = refused

    resp = await routes.client.get("/v1/films/subtitles/fit", params=PARAMS)

    assert resp.status_code == 502
    assert resp.json() == {"error": "The subtitles service could not be reached."}


async def test_the_route_scores_the_stored_evidence_without_listening(env, tmp_path):
    """A real service over the fake picker and the real database: the listener fails the test when it
    is called, and no job is started."""
    picker = FakePicker(["one"], {"one": (CUES, b"one")})
    svc = SubtitleSync(env.cfg, env.svc.db, picker, FakeASR(), listener=never_listener)
    env.svc.subsync = svc
    store_evidence(env.svc.db, svc, CUES, 0.0)

    resp = await env.client.get("/v1/films/subtitles/fit", params=PARAMS)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["evidence"] is True and body["best"] == "one"
    assert svc._jobs == {} and picker.asked == ["one"]
