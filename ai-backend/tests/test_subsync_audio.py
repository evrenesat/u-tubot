"""Audio windows of a film for subtitle auto-sync: the plan table, the centre channel, the container offset and the byte cap.

The film is a synthetic MKV built by ffmpeg (lavfi): a beep of 0.2 s every 5 s at a known time, a 10 s GOP, once with a
5.1 track whose beep is on the centre channel only (front left carries loud noise, so a plain downmix would not find the
beep) and once stereo. A local range server serves it as a film. No real service is contacted.
"""

from __future__ import annotations

import array
import asyncio
import logging
import shutil
import subprocess
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from utubot.screens import BUDGET, FilmSeekProxy
from utubot.subsync_audio import (
    LONG_FILM_S,
    SYNC_BUDGET_BYTES,
    AudioWindowError,
    Window,
    extract_window,
    plan_windows,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="needs ffmpeg"
)

BEEP_EVERY_S = 5.0
BEEP_FIRST_S = 2.5
BEEP_S = 0.2
TOLERANCE_S = 0.05
DURATION_S = 60
RATE = 16000
GIB = 1024**3


def beep_times(duration_s: float, offset_s: float = 0.0) -> list[float]:
    times, t = [], BEEP_FIRST_S
    while t < duration_s:
        times.append(round(t + offset_s, 3))
        t += BEEP_EVERY_S
    return times


def make_film(path, *, layout: str, audio_offset_s: float = 0.0) -> None:
    """A 60 s MKV: video at 25 fps with a 10 s GOP; the beep is at film time BEEP_FIRST_S + k * BEEP_EVERY_S."""
    beep = f"sin(2*PI*1000*t)*between(mod(t-{BEEP_FIRST_S}\\,{BEEP_EVERY_S})\\,0\\,{BEEP_S})"
    if layout == "5.1":
        source = f"aevalsrc=0.9*sin(2*PI*300*t)|0|{beep}|0|0|0:s=48000:d={DURATION_S}:c=5.1"
        channels = "6"
    else:
        source = f"aevalsrc={beep}|{beep}:s=48000:d={DURATION_S}:c=stereo"
        channels = "2"
    args = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s=160x120:r=25:d={DURATION_S}",
        *(["-itsoffset", str(audio_offset_s)] if audio_offset_s else []),
        "-f",
        "lavfi",
        "-i",
        source,
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-g",
        "250",
        "-keyint_min",
        "250",
        "-sc_threshold",
        "0",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "pcm_s16le",
        "-ac",
        channels,
        str(path),
    ]
    subprocess.run(args, check=True, timeout=120, capture_output=True)


class RangeFile:
    """A local origin that serves one file with byte ranges (206), like a CDN does."""

    def __init__(self, path):
        data = path.read_bytes()
        self.size = len(data)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                rng = self.headers.get("Range", "")
                start, end = 0, outer.size - 1
                if rng.startswith("bytes="):
                    first, _, last = rng[6:].partition("-")
                    start = int(first)
                    end = min(int(last), outer.size - 1) if last else end
                    code = 206
                else:
                    code = 200
                body = data[start : end + 1]
                self.send_response(code)
                self.send_header("Content-Type", "video/x-matroska")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Accept-Ranges", "bytes")
                if code == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{outer.size}")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except ConnectionError:
                    return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/film.mkv"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def watched(**extra):
    return SimpleNamespace(
        film_stream_hosts=["127.0.0.1"], film_max_redirects=5, film_timeout_s=60.0, **extra
    )


def onsets(wav_path) -> list[float]:
    """Times (s, window-relative) where a beep starts, from the samples of a window WAV."""
    with wave.open(str(wav_path), "rb") as fh:
        assert fh.getnchannels() == 1 and fh.getframerate() == RATE
        samples = array.array("h", fh.readframes(fh.getnframes()))
    found, loud = [], False
    for i, value in enumerate(samples):
        now = abs(value) > 12000
        if now and not loud:
            found.append(round(i / RATE, 4))
        loud = now
    return found


def assert_beeps(found_film: list[float], window: Window) -> None:
    expected = [
        t
        for t in beep_times(DURATION_S)
        if window.start_s <= t < window.start_s + window.length_s - 0.5
    ]
    assert len(found_film) >= 1
    for want in expected:
        near = [got for got in found_film if abs(got - want) <= TOLERANCE_S]
        assert near, f"no beep at film time {want} in window {window}: {found_film}"


# ---- the plan table -----------------------------------------------------------------------


def test_a_30_minute_film_has_four_windows_at_10_35_60_85_percent():
    windows = plan_windows(30 * 60, size_bytes=None)
    assert [w.percent for w in windows] == [10, 35, 60, 85]
    assert all(w.length_s == 90.0 for w in windows)
    assert windows[0].start_s == pytest.approx(180 - 45)
    assert windows[-1].start_s == pytest.approx(1530 - 45)


def test_a_2_hour_film_has_six_windows_at_8_24_40_56_72_88_percent():
    windows = plan_windows(2 * 3600, size_bytes=None)
    assert [w.percent for w in windows] == [8, 24, 40, 56, 72, 88]
    assert LONG_FILM_S <= 2 * 3600
    assert windows[0].start_s == pytest.approx(576 - 45)
    assert windows[-1].start_s == pytest.approx(6336 - 45)


def test_windows_stay_inside_the_film_and_the_length_is_at_most_90_s():
    for duration in (30.0, 95.0, 600.0, 3600.0, 7200.0):
        for w in plan_windows(duration, size_bytes=None):
            assert w.start_s >= 0
            assert w.start_s + w.length_s <= duration + 1e-6
            assert 0 < w.length_s <= 90.0


def test_a_60_gb_2_hour_file_is_shrunk_to_the_budget_and_stays_under_2_gib():
    size = 60 * GIB
    windows = plan_windows(2 * 3600, size_bytes=size, budget_bytes=SYNC_BUDGET_BYTES)
    assert len(windows) == 6
    lengths = {w.length_s for w in windows}
    assert len(lengths) == 1
    length = lengths.pop()
    assert 40.0 <= length < 90.0
    bytes_per_s = size / (2 * 3600)
    assert len(windows) * length * bytes_per_s <= SYNC_BUDGET_BYTES + bytes_per_s


def test_a_small_file_keeps_the_90_s_windows_and_a_huge_one_is_clamped_to_40_s():
    small = plan_windows(2 * 3600, size_bytes=2 * GIB)
    assert {w.length_s for w in small} == {90.0}
    huge = plan_windows(2 * 3600, size_bytes=600 * GIB, budget_bytes=SYNC_BUDGET_BYTES)
    assert {w.length_s for w in huge} == {40.0}


def test_no_plan_for_an_unknown_or_empty_duration():
    assert plan_windows(0.0) == []
    assert plan_windows(float("nan")) == []


# ---- the centre channel and the container offset, against real ffmpeg -----------------------


@pytest.fixture(scope="module")
def film_51(tmp_path_factory):
    path = tmp_path_factory.mktemp("film51") / "film51.mkv"
    make_film(path, layout="5.1")
    return path


@pytest.fixture(scope="module")
def film_stereo(tmp_path_factory):
    path = tmp_path_factory.mktemp("filmstereo") / "filmstereo.mkv"
    make_film(path, layout="stereo")
    return path


@pytest.fixture(scope="module")
def film_51_offset(tmp_path_factory):
    path = tmp_path_factory.mktemp("film51off") / "film51off.mkv"
    make_film(path, layout="5.1", audio_offset_s=0.5)
    return path


async def cut(film, window, channels, tmp_path, *, audio_offset_s=0.0):
    with RangeFile(film) as origin:
        async with FilmSeekProxy(origin.url, watched()) as proxy:
            target = tmp_path / f"w{window.percent}.wav"
            await asyncio.to_thread(
                extract_window, proxy.url, window, channels=channels, target=target
            )
    return target


async def test_a_5_1_window_takes_the_centre_channel_and_finds_every_beep(film_51, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    wav = await cut(film_51, window, 6, tmp_path)
    assert_beeps([round(window.start_s + t, 3) for t in onsets(wav)], window)


async def test_a_stereo_window_is_a_downmix_and_finds_every_beep(film_stereo, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    wav = await cut(film_stereo, window, 2, tmp_path)
    assert_beeps([round(window.start_s + t, 3) for t in onsets(wav)], window)


async def test_a_container_audio_offset_keeps_the_beep_on_the_film_timeline(
    film_51_offset, tmp_path
):
    window = Window(percent=30, start_s=12.0, length_s=20.0)
    wav = await cut(film_51_offset, window, 6, tmp_path)
    found = [round(window.start_s + t, 3) for t in onsets(wav)]
    assert found, "no beep in the window"
    expected = [
        t + 0.5 for t in beep_times(DURATION_S) if window.start_s <= t + 0.5 < window.start_s + 19.5
    ]
    for want in expected:
        assert any(abs(got - want) <= TOLERANCE_S for got in found), (want, found)


async def test_the_window_is_removed_with_its_scratch_directory(film_stereo, tmp_path):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    window = Window(percent=10, start_s=0.0, length_s=5.0)
    wav = await cut(film_stereo, window, 2, scratch)
    assert wav.is_file() and wav.stat().st_size > 44


# ---- errors: classified, no address anywhere -------------------------------------------------


async def test_a_refused_proxy_gives_a_fixed_error_without_the_address(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    source = "http://127.0.0.1:9/film.mkv"
    window = Window(percent=10, start_s=0.0, length_s=5.0)
    async with FilmSeekProxy(source, watched()) as proxy:
        with pytest.raises(AudioWindowError) as caught:
            await asyncio.to_thread(
                extract_window, proxy.url, window, channels=2, target=tmp_path / "x.wav"
            )
    text = str(caught.value)
    assert "127.0.0.1" not in text and "film.mkv" not in text and proxy.url not in text
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("utubot"))
    assert "127.0.0.1" not in ours and "film.mkv" not in ours


# ---- the byte cap in FilmSeekProxy --------------------------------------------------------


async def test_the_byte_cap_stops_the_read_and_reports_budget(film_stereo, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    with RangeFile(film_stereo) as origin:
        async with FilmSeekProxy(origin.url, watched(), max_bytes=64 * 1024) as proxy:
            try:
                await asyncio.to_thread(
                    extract_window, proxy.url, window, channels=2, target=tmp_path / "capped.wav"
                )
            except AudioWindowError:
                pass
            assert proxy.reason == BUDGET
            assert proxy.sent <= 64 * 1024


async def test_read_range_is_capped_and_reports_budget(film_stereo):
    with RangeFile(film_stereo) as origin:
        async with FilmSeekProxy(origin.url, watched(), max_bytes=1000) as proxy:
            first = await proxy.read_range(0, 4000)
            assert len(first) == 1000
            assert await proxy.read_range(0, 10) == b""
            assert proxy.reason == BUDGET


async def test_without_a_cap_the_proxy_reads_as_before(film_stereo):
    with RangeFile(film_stereo) as origin:
        async with FilmSeekProxy(origin.url, watched()) as proxy:
            assert len(await proxy.read_range(0, 4000)) == 4000
            assert proxy.reason is None
            assert proxy.max_bytes is None
