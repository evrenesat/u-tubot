"""The two subtitle sync routes of the film's picker (checkpoint a3 of the `subsync-autosync` plan):
the facts they take, the body they validate, the status of every answer, and the job behind them.

They are tested twice: over a stand-in that records the facts and answers a canned body (the status
mapping, the authentication, the bad facts), and over a real `SubtitleSync` whose window step is
injected (the whole round trip: 202 while the job runs, then the stored verdict, then no second job).
The track probe is a fake, so no film is read, no speech-to-text engine runs and no real service is
contacted.
"""

from __future__ import annotations

import asyncio
import logging
import time

import pytest

from tests.test_subsync_service import FakeASR, FakeFilms, aligning_listener, unique_cues
from utubot import subsync_service as ss
from utubot.films import FilmRefused, film_source
from utubot.research_transcribe import AudioTrack
from utubot.subsync_fit import SHIFT
from utubot.subsync_service import SubtitleSync

KEY = "imdb:tt0111161"
FILE = "The.Movie.1994.1080p.BluRay.x264-GROUP.mkv"
PARAMS = {"source_key": KEY, "file_name": FILE, "size": 123456}
SUBTITLE = "en-best"
STREAM = "http://127.0.0.1:9/film.mkv"
DURATION_MS = 1_800_000  # a 30 min film: four windows
BODY = {"stream_url": STREAM, "duration_ms": DURATION_MS, "audio_lang": "en"}


def start_url(subtitle: str = SUBTITLE) -> str:
    return f"/v1/films/subtitles/{subtitle}/sync"


def answer(state: str, **over) -> dict:
    """One body of the contract (`subsync_service.py`), with the fields the route reads."""
    body = {
        "state": state,
        "reason": None,
        "message": "a line for the viewer",
        "verdict": None,
        "offset_ms": None,
        "scale": None,
        "confidence": None,
    }
    body.update(over)
    return body


class FakeSync:
    """The route's stand-in for the job: it records the facts it was given and answers `answer`."""

    def __init__(self, body: dict):
        self.answer = body
        self.started: list[tuple] = []
        self.polled: list[tuple] = []

    async def start(self, source, file_name, size, subtitle, stream_url, duration_ms, audio_lang):
        self.started.append(
            (source, file_name, size, subtitle, stream_url, duration_ms, audio_lang)
        )
        return self.answer

    async def status(self, source, file_name, size, subtitle):
        self.polled.append((source, file_name, size, subtitle))
        return self.answer


@pytest.fixture
def routes(env):
    """The two routes over a stand-in job: `env.sync` is what they were given."""
    env.sync = FakeSync(answer("running"))
    env.svc.subsync = env.sync
    return env


@pytest.fixture
def job(env, monkeypatch):
    """The two routes over a real `SubtitleSync`: the window step is injected, the track probe is a fake."""

    async def fake_probe(url, timeout_s):
        return [AudioTrack(0, 2, "eng")]

    monkeypatch.setattr(ss, "probe_film_tracks", fake_probe)
    env.cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    cues = unique_cues()
    env.svc.subsync = SubtitleSync(
        env.cfg,
        env.svc.db,
        FakeFilms(cues),
        FakeASR(),
        listener=aligning_listener(cues, 2.4),
    )
    return env


async def settled(client, *, timeout: float = 5.0):
    """Poll the status route until the job leaves `running` (the TV's own loop)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        polled = await client.get(start_url(), params=PARAMS)
        if polled.status_code != 202:
            return polled
        await asyncio.sleep(0.01)
    raise AssertionError("the job did not settle")


# ---- the facts and the body ------------------------------------------------------------------------------


async def test_the_start_route_passes_the_facts_and_the_body_to_the_job(routes):
    resp = await routes.client.post(start_url(), params=PARAMS, json=BODY)

    assert resp.status_code == 202, resp.text
    assert resp.json()["state"] == "running"
    source, file_name, size, subtitle, stream_url, duration_ms, audio_lang = routes.sync.started[0]
    assert source.key == KEY and source.release_key == film_source(KEY, FILE).release_key
    assert (file_name, size, subtitle) == (FILE, 123456, SUBTITLE)
    assert (stream_url, duration_ms, audio_lang) == (STREAM, DURATION_MS, "en")


async def test_the_optional_facts_may_be_left_out(routes):
    await routes.client.post(start_url(), params=PARAMS, json={"stream_url": STREAM})

    _source, _file, _size, _subtitle, stream_url, duration_ms, audio_lang = routes.sync.started[0]
    assert stream_url == STREAM and duration_ms is None and audio_lang is None


async def test_the_status_route_answers_the_job_and_takes_no_body(routes):
    routes.sync.answer = answer(
        "done", verdict=SHIFT, offset_ms=-2400, scale=1.0, confidence="high"
    )

    resp = await routes.client.get(start_url(), params=PARAMS)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["state"], body["verdict"], body["offset_ms"]) == ("done", SHIFT, -2400)
    source, file_name, size, subtitle = routes.sync.polled[0]
    assert source.key == KEY and (file_name, size, subtitle) == (FILE, 123456, SUBTITLE)


@pytest.mark.parametrize(
    ("state", "reason", "status"),
    [
        ("running", None, 202),
        ("done", None, 200),
        ("failed", None, 200),
        ("none", None, 200),
        ("failed", "busy", 409),
        ("failed", "subtitle_unavailable", 404),
        ("failed", "no_audio", 200),
        ("failed", "timeout", 200),
    ],
)
async def test_every_answer_has_its_status_on_both_routes(routes, state, reason, status):
    routes.sync.answer = answer(state, reason=reason)

    started = await routes.client.post(start_url(), params=PARAMS, json=BODY)
    polled = await routes.client.get(start_url(), params=PARAMS)

    assert started.status_code == status, started.text
    assert polled.status_code == status, polled.text
    assert started.json()["state"] == state and started.json()["reason"] == reason


async def test_a_bad_release_fact_is_400_and_never_reaches_the_job(routes):
    resp = await routes.client.post(
        start_url(), params={"source_key": "tt0111161", "file_name": FILE}, json=BODY
    )
    polled = await routes.client.get(
        start_url(), params={"source_key": "tt0111161", "file_name": FILE}
    )

    assert resp.status_code == polled.status_code == 400
    assert routes.sync.started == [] and routes.sync.polled == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"stream_url": ""},
        {"stream_url": "x" * 4097},
        {"stream_url": STREAM, "duration_ms": 0},
        {"stream_url": STREAM, "audio_lang": "x" * 17},
        {"stream_url": STREAM, "duration_ms": "long"},
    ],
)
async def test_a_bad_body_is_400_and_never_reaches_the_job(routes, body):
    resp = await routes.client.post(start_url(), params=PARAMS, json=body)

    assert resp.status_code == 400, resp.text
    assert routes.sync.started == []


@pytest.mark.parametrize("method", ["get", "post"])
async def test_an_unknown_subtitle_id_is_404_on_both_routes(routes, method):
    call = getattr(routes.client, method)
    kwargs = {"params": PARAMS} | ({"json": BODY} if method == "post" else {})
    resp = await call(start_url("s" * 65), **kwargs)

    assert resp.status_code == 404, resp.text
    assert resp.json() == {"error": "unknown subtitle"}
    assert routes.sync.started == [] and routes.sync.polled == []


async def test_both_routes_need_a_signed_in_user(routes):
    from tests.test_voice_api import anon_client

    anon = anon_client(routes)

    assert (await anon.post(start_url(), params=PARAMS, json=BODY)).status_code == 401
    assert (await anon.get(start_url(), params=PARAMS)).status_code == 401


# ---- the job behind them ---------------------------------------------------------------------------------


async def test_the_round_trip_answers_the_stored_verdict(job):
    started = await job.client.post(start_url(), params=PARAMS, json=BODY)
    assert started.status_code == 202, started.text

    done = await settled(job.client)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["state"] == "done" and body["verdict"] == SHIFT and body["confidence"] == "high"
    assert body["offset_ms"] == pytest.approx(-2400, abs=80)

    again = await job.client.post(start_url(), params=PARAMS, json=BODY)
    assert again.status_code == 200 and again.json()["state"] == "done"
    assert len(job.svc.subsync._jobs) == 1, "the stored result answers, no second job"


async def test_a_subtitle_the_server_does_not_offer_is_404(job):
    class Refused(FakeFilms):
        async def cues_of(self, source, *, file_name, size_bytes, subtitle):
            raise FilmRefused("That subtitle is not offered for this film.", reason="none")

    job.svc.subsync = SubtitleSync(job.cfg, job.svc.db, Refused([]), FakeASR())

    resp = await job.client.post(start_url("nope"), params=PARAMS, json=BODY)

    assert resp.status_code == 404, resp.text
    assert resp.json()["reason"] == "subtitle_unavailable"


async def test_no_answer_and_no_log_line_carries_the_address(job, caplog):
    caplog.set_level(logging.INFO, logger="utubot.subsync_service")

    await job.client.post(start_url(), params=PARAMS, json=BODY)
    done = await settled(job.client)

    assert STREAM not in done.text and "stream_url" not in done.text
    lines = [r.getMessage() for r in caplog.records if r.name == "utubot.subsync_service"]
    assert lines, "the finished job logs its one line"
    assert all("127.0.0.1" not in line and "http" not in line for line in lines)
