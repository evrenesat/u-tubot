"""The emulator films mock: the still it generates for one episode, its answer for an address that is not one of its pictures,
and the subtitle-sync fixture of the happy-path suite that reads its own subtitle file.

The last part runs against the real fit (`subsync_fit.fit`) with the suite's listener seam, so the modes of the emulator walk are
pinned here without an emulator; no film is read and no speech-to-text engine runs.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import io
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from utubot.config import Config
from utubot.subsync_audio import Window
from utubot.subsync_fit import CONF_HIGH, IN_SYNC, SHIFT, UNCERTAIN

REPO = Path(__file__).resolve().parents[2]
MOCK = REPO / "scripts" / "emulator_mock_films.py"
Image = pytest.importorskip("PIL.Image")
OTHER_LANGUAGE = "other_language"


def load_mock():
    spec = importlib.util.spec_from_file_location("emulator_mock_films", MOCK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def free_port() -> int:
    with contextlib.closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Mock:
    def __init__(self):
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.process = subprocess.Popen(
            [sys.executable, str(MOCK), "--port", str(self.port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.client = httpx.Client(trust_env=False, timeout=30)
        self.wait_ready()

    def wait_ready(self) -> None:
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                if self.client.get(self.base + "/catalog/movie/top.json").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        raise RuntimeError("the films mock did not start")

    def get(self, path: str):
        return self.client.get(self.base + path)

    def close(self) -> None:
        self.client.close()
        self.process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(timeout=10)


@pytest.fixture
def mock():
    server = Mock()
    try:
        yield server
    finally:
        server.close()


def test_an_episode_still_is_drawn_for_the_series_it_names():
    mock = load_mock()
    # the name is "e-<series id>-<season>-<number>"; reading the id with the "e-" on it finds no series and
    # draws the still in the fallback colour (UTB-1255 review)
    index = [row[0] for row in mock.SERIES].index("tt1000002")
    picture = Image.open(io.BytesIO(mock.episode_image("e-tt1000002-1-2")))

    assert picture.size == (640, 360)
    assert picture.getpixel((0, 0)) == mock.COLOURS[index % len(mock.COLOURS)]


def test_a_name_that_is_not_an_episode_still_draws_nothing():
    mock = load_mock()

    assert mock.episode_image("nonsense") is None
    assert mock.episode_image("e-tt1000002") is None
    assert mock.episode_image("e-") is None


def test_the_mock_serves_its_pictures_and_refuses_an_address_that_is_not_one(mock):
    assert mock.get("/img/e-tt1000002-1-2.png").status_code == 200
    assert mock.get("/img/p-tt0000001.png").status_code == 200
    assert mock.get("/img/b-tt0000001.png").status_code == 200
    assert mock.get("/img/yt-videos-1.png").status_code == 200
    # an address that is not one of the mock's pictures is a 404, never a 500 from a name it cannot read
    assert mock.get("/img/nonsense.png").status_code == 404
    assert mock.get("/img/e-tt1000002.png").status_code == 404
    assert mock.get("/img/unknown-1-2.png").status_code == 404


# --------------------------------------------------------------------------------------------- the suite's sync fixture
#
# `scripts/happy_path/fixtures.py` replaces the window step of the sync job for the happy-path suite: the words of the
# add-on's own subtitle, moved by a fixed 2.4 s, and one mode of the suite's state directory per run. The answers are
# checked here against the real fit (`subsync_fit.fit`), so the modes of the emulator walk are pinned without an
# emulator: no film is read and no speech-to-text engine runs.

HAPPY = REPO / "scripts" / "happy_path" / "fixtures.py"
DURATION_S = 300.0  # the length the suite gives the mock's film
WINDOW = Window(percent=10, start_s=0.0, length_s=90.0)
WINDOWS = (
    WINDOW,
    Window(percent=35, start_s=60.0, length_s=90.0),
    Window(percent=60, start_s=135.0, length_s=90.0),
)


def load_happy():
    spec = importlib.util.spec_from_file_location("happy_fixtures", HAPPY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RunningJob:
    """A job of `SubtitleSync` as the fixture reads it: the cues of the subtitle it is checking."""

    def __init__(self, cues):
        self.running = True
        self.cues = cues


class FakeSync:
    def __init__(self, cues):
        self._jobs = {"rel:tt0000003:1": RunningJob(cues)}


def verdict_of(tmp_path, mode, happy, cfg=None, windows=WINDOWS):
    """The verdict the real chain answers for one mode: the fixture's windows, then `SubtitleSync._verdict` (fit and language)."""
    from types import SimpleNamespace

    from utubot.subsync_service import SubtitleSync

    cfg = cfg or Config()
    path = tmp_path / "sync-mode"
    path.write_text(mode + "\n")
    sync = FakeSync(happy.cues_of_srt(load_mock().subtitle_file("fit", DURATION_S)))

    async def listen():
        listener = happy.sync_listener(sync, cfg, path)
        return [await listener(None, None, window) for window in windows]

    job = sync._jobs["rel:tt0000003:1"]
    heard = asyncio.run(listen())
    return SubtitleSync._verdict(
        SimpleNamespace(_cfg=cfg),
        SimpleNamespace(cues=job.cues, subtitle_lang="eng", duration_ms=DURATION_S * 1000),
        heard,
        None,
    )


def test_the_mode_file_of_the_suite_picks_one_answer_and_defaults_to_shift(tmp_path):
    happy = load_happy()
    plain = tmp_path / "sync-mode"
    plain.write_text("uncertain\n")
    with_overrides = tmp_path / "with-overrides"
    with_overrides.write_text('{"mode": "busy", "sync": {"max_jobs": 0, "job_timeout_s": 5}}')

    assert happy.mode_of(plain) == {"mode": "uncertain", "sync": {}}
    assert happy.mode_of(with_overrides) == {
        "mode": "busy",
        "sync": {"max_jobs": 0, "job_timeout_s": 5},
    }
    assert happy.mode_of(tmp_path / "missing") == {"mode": "shift", "sync": {}}
    # a mode that is not one of the eight, and a file that is not JSON, both read as the default
    plain.write_text("nonsense")
    assert happy.mode_of(plain)["mode"] == "shift"
    with_overrides.write_text("{not json")
    assert happy.mode_of(with_overrides)["mode"] == "shift"


def test_the_fixture_reads_the_cues_of_the_addons_own_subtitle_file():
    happy = load_happy()
    cues = happy.cues_of_srt(load_mock().subtitle_file("fit", DURATION_S))
    inside = [
        cue
        for cue in cues
        if cue[0] >= WINDOW.start_s and cue[1] <= WINDOW.start_s + WINDOW.length_s
    ]

    assert cues[0][2].endswith("(scene 1)")
    assert 3.0 < cues[0][0] < 5.0  # the add-on's first cue starts at 4 s
    assert cues[-1][1] < DURATION_S  # and its last one ends inside the film
    assert len(inside) >= 12  # the fit's minimum of anchors comes from one window alone


def test_the_fixture_numbers_the_cues_so_the_addons_repeated_lines_are_one_cue_each():
    happy = load_happy()
    sync = FakeSync(happy.cues_of_srt(load_mock().subtitle_file("fit", DURATION_S)))
    first = happy.cues_of_job(sync)
    texts = [text for _start, _end, text in first]

    assert len(set(texts)) == len(
        texts
    )  # the add-on's ten lines come round again; numbered, every cue is its own
    assert happy.cues_of_job(sync) == first  # and it is numbered once, not twice


def test_the_shift_mode_makes_the_listed_subtitle_measure_2_4_s_early(tmp_path):
    result = verdict_of(tmp_path, "shift", load_happy())

    assert (result.verdict, result.confidence) == (SHIFT, CONF_HIGH)
    assert result.offset_ms == 2_400  # the TV moves every cue 2.4 s later
    assert result.scale == 1.0


def test_the_suites_film_is_heard_in_enough_windows_for_a_sure_answer(tmp_path):
    """The windows the job plans itself for the film of the walk, under the suite's byte cap: 11 GB in five minutes."""
    from utubot.subsync_audio import plan_windows

    happy = load_happy()
    film_bytes = 11_000_000_000
    long = plan_windows(DURATION_S, film_bytes, budget_bytes=happy.SYNC_MAX_BYTES)
    result = verdict_of(tmp_path, "shift", happy, windows=long)
    assert (result.verdict, result.confidence, result.offset_ms) == (SHIFT, CONF_HIGH, 2_400)

    short = plan_windows(DURATION_S, film_bytes, budget_bytes=Config().films.sync.max_bytes)
    assert verdict_of(tmp_path, "shift", happy, windows=short).confidence == "medium"


def test_the_other_verdict_modes_answer_their_own_line_and_never_shift(tmp_path):
    happy = load_happy()

    assert verdict_of(tmp_path, "in_sync", happy).verdict == IN_SYNC
    assert verdict_of(tmp_path, "uncertain", happy).verdict == UNCERTAIN
    assert verdict_of(tmp_path, "other_language", happy).verdict == OTHER_LANGUAGE


def test_the_failure_modes_raise_what_the_real_listener_raises(tmp_path):
    from utubot.captions.asr import ASRError
    from utubot.subsync_service import REASON_STREAM, _SyncFailed

    happy = load_happy()
    path = tmp_path / "sync-mode"
    sync = FakeSync([])
    cfg = Config()

    async def ask(mode):
        path.write_text(mode + "\n")
        listener = happy.sync_listener(sync, cfg, path)
        with pytest.raises(Exception) as caught:  # noqa: PT012 - the mode decides which one it is
            await listener(None, None, WINDOW)
        return caught.value

    failure = asyncio.run(ask("film_unreadable"))
    assert isinstance(failure, _SyncFailed) and failure.reason == REASON_STREAM
    assert isinstance(asyncio.run(ask("asr_unavailable")), ASRError)
    # the timeout mode outlasts the job's own timeout, so the job ends with its `timeout` reason
    cfg.films.sync.job_timeout_s = 0.05

    async def outlives_the_job():
        path.write_text("timeout\n")
        listener = happy.sync_listener(sync, cfg, path)
        async with asyncio.timeout(cfg.films.sync.job_timeout_s):
            await listener(None, None, WINDOW)

    with pytest.raises(TimeoutError):
        asyncio.run(outlives_the_job())
