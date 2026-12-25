"""Audio windows of a film for subtitle auto-sync: the plan table, the centre channel, the container offset, short
windows and the byte cap.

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
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from utubot import screens
from utubot.screens import BUDGET, ORIGIN_REFUSED_HOST, FilmSeekProxy
from utubot.subsync_audio import (
    LONG_FILM_S,
    SYNC_BUDGET_BYTES,
    AudioWindowError,
    AudioWindowTruncated,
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
BEEP_GAP_S = 0.5
DURATION_S = 60
LONG_DURATION_S = 240
RATE = 16000
GIB = 1024**3


def beep_times(duration_s: float, offset_s: float = 0.0) -> list[float]:
    times, t = [], BEEP_FIRST_S
    while t < duration_s:
        times.append(round(t + offset_s, 3))
        t += BEEP_EVERY_S
    return times


def make_film(
    path, *, layout: str, audio_offset_s: float = 0.0, duration_s: int = DURATION_S
) -> None:
    """A MKV of `duration_s`: video at 25 fps with a 10 s GOP; the beep is at film time BEEP_FIRST_S + k * BEEP_EVERY_S."""
    beep = f"sin(2*PI*1000*t)*between(mod(t-{BEEP_FIRST_S}\\,{BEEP_EVERY_S})\\,0\\,{BEEP_S})"
    if layout == "5.1":
        source = f"aevalsrc=0.9*sin(2*PI*300*t)|0|{beep}|0|0|0:s=48000:d={duration_s}:c=5.1"
        channels = "6"
    else:
        source = f"aevalsrc={beep}|{beep}:s=48000:d={duration_s}:c=stereo"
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
        f"color=c=black:s=160x120:r=25:d={duration_s}",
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
        film_stream_hosts=["127.0.0.1"],
        film_max_redirects=5,
        film_timeout_s=60.0,
        rd_proxy_url=lambda: None,
        **extra,
    )


def onsets(wav_path) -> list[float]:
    """Times (s, window-relative) where each beep starts: the first rising edge of every beep, not the half-cycles
    of its tone (a beep is one onset, the next one starts more than BEEP_GAP_S later)."""
    with wave.open(str(wav_path), "rb") as fh:
        assert fh.getnchannels() == 1 and fh.getframerate() == RATE
        samples = array.array("h", fh.readframes(fh.getnframes()))
    found, loud = [], False
    for i, value in enumerate(samples):
        now = abs(value) > 12000
        if now and not loud:
            t = round(i / RATE, 4)
            if not found or t - found[-1] > BEEP_GAP_S:
                found.append(t)
        loud = now
    return found


def beeps_match(
    found_film: list[float], window: Window, duration_s: float = DURATION_S, offset_s: float = 0.0
) -> bool:
    """True when the beeps of the film in the window are exactly the found ones, each within TOLERANCE_S."""
    expected = [
        t
        for t in beep_times(duration_s, offset_s)
        if window.start_s <= t < window.start_s + window.length_s - 0.5
    ]
    if len(found_film) != len(expected):
        return False
    return all(any(abs(got - want) <= TOLERANCE_S for got in found_film) for want in expected)


def assert_beeps(
    found_film: list[float], window: Window, duration_s: float = DURATION_S, offset_s: float = 0.0
) -> None:
    assert beeps_match(found_film, window, duration_s, offset_s), (
        f"beeps in window {window}: {found_film}"
    )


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
def film_51_long(tmp_path_factory):
    path = tmp_path_factory.mktemp("film51long") / "film51long.mkv"
    make_film(path, layout="5.1", duration_s=LONG_DURATION_S)
    return path


@pytest.fixture(scope="module")
def film_stereo_long(tmp_path_factory):
    path = tmp_path_factory.mktemp("filmstereolong") / "filmstereolong.mkv"
    make_film(path, layout="stereo", duration_s=LONG_DURATION_S)
    return path


@pytest.fixture(scope="module")
def film_51_late(tmp_path_factory):
    path = tmp_path_factory.mktemp("film51late") / "film51late.mkv"
    make_film(path, layout="5.1", audio_offset_s=0.5)
    return path


@pytest.fixture(scope="module")
def film_stereo_late(tmp_path_factory):
    path = tmp_path_factory.mktemp("filmstereolate") / "filmstereolate.mkv"
    make_film(path, layout="stereo", audio_offset_s=0.5)
    return path


@asynccontextmanager
async def film_proxy(film, max_bytes=None):
    with RangeFile(film) as origin:
        async with FilmSeekProxy(origin.url, watched(), max_bytes=max_bytes) as proxy:
            yield proxy


async def extract(proxy, window, channels, target):
    """No wall-clock limit: the cuts prove timing, and a loaded machine must not turn them into timeouts."""
    return await asyncio.to_thread(
        extract_window,
        proxy.url,
        window,
        channels=channels,
        target=target,
        proxy=proxy,
        timeout_s=None,
    )


async def cut(film, window, channels, target, max_bytes=None):
    async with film_proxy(film, max_bytes) as proxy:
        await extract(proxy, window, channels, target)
    return proxy


def found_absolute(wav, window) -> list[float]:
    return [round(window.start_s + t, 3) for t in onsets(wav)]


async def test_a_5_1_window_takes_the_centre_channel_and_finds_every_beep(film_51, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    wav = tmp_path / "w.wav"
    await cut(film_51, window, 6, wav)
    assert_beeps(found_absolute(wav, window), window)


async def test_a_stereo_window_is_a_downmix_and_finds_every_beep(film_stereo, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    wav = tmp_path / "w.wav"
    await cut(film_stereo, window, 2, wav)
    assert_beeps(found_absolute(wav, window), window)


@pytest.mark.parametrize("film_name, channels", [("film_51_long", 6), ("film_stereo_long", 2)])
async def test_every_planned_window_of_a_4_minute_film_finds_every_beep(
    request, film_name, channels, tmp_path
):
    film = request.getfixturevalue(film_name)
    windows = plan_windows(LONG_DURATION_S, size_bytes=None)
    assert len(windows) == 4
    for window in windows:
        wav = tmp_path / f"w{window.percent}.wav"
        await cut(film, window, channels, wav)
        assert_beeps(found_absolute(wav, window), window, LONG_DURATION_S)


async def test_a_window_cut_200_ms_late_fails_the_50_ms_tolerance(film_51, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    shifted = Window(percent=50, start_s=window.start_s + 0.2, length_s=window.length_s)
    wav = tmp_path / "w.wav"
    await cut(film_51, shifted, 6, wav)
    assert not beeps_match(found_absolute(wav, window), window)
    assert beeps_match(found_absolute(wav, shifted), shifted)


async def test_a_window_is_one_onset_per_beep_not_per_tone_half_cycle(film_stereo, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    wav = tmp_path / "w.wav"
    await cut(film_stereo, window, 2, wav)
    found = onsets(wav)
    assert len(found) == len([t for t in beep_times(DURATION_S) if 20.0 <= t < 39.5])
    assert all(b - a > BEEP_GAP_S for a, b in zip(found, found[1:], strict=False))


async def test_a_container_audio_offset_keeps_the_beep_on_the_film_timeline(film_51_late, tmp_path):
    window = Window(percent=30, start_s=12.0, length_s=20.0)
    wav = tmp_path / "w.wav"
    await cut(film_51_late, window, 6, wav)
    assert_beeps(found_absolute(wav, window), window, offset_s=0.5)


async def test_late_starting_audio_is_aligned_to_the_window_start_at_zero(film_51_late, tmp_path):
    window = Window(percent=10, start_s=0.0, length_s=20.0)
    wav = tmp_path / "w.wav"
    await cut(film_51_late, window, 6, wav)
    assert_beeps(found_absolute(wav, window), window, offset_s=0.5)


async def test_late_starting_stereo_audio_is_aligned_to_the_window_start_at_zero(
    film_stereo_late, tmp_path
):
    window = Window(percent=10, start_s=0.0, length_s=20.0)
    wav = tmp_path / "w.wav"
    await cut(film_stereo_late, window, 2, wav)
    assert_beeps(found_absolute(wav, window), window, offset_s=0.5)


# ---- short windows and empty windows ------------------------------------------------------------


async def test_a_window_past_the_end_of_the_film_is_empty_and_fails(film_stereo, tmp_path):
    window = Window(percent=99, start_s=float(DURATION_S) + 10.0, length_s=5.0)
    with pytest.raises(AudioWindowTruncated) as caught:
        await cut(film_stereo, window, 2, tmp_path / "past.wav")
    assert caught.value.seconds == 0


async def test_a_window_that_runs_past_the_end_is_truncated_as_short(film_stereo, tmp_path):
    window = Window(percent=90, start_s=DURATION_S - 5.0, length_s=20.0)
    with pytest.raises(AudioWindowTruncated) as caught:
        await cut(film_stereo, window, 2, tmp_path / "short.wav")
    assert caught.value.reason == "short"
    assert 0 < caught.value.seconds < 0.9 * window.length_s


# ---- the byte cap, with realistic caps --------------------------------------------------------


async def uncapped_bytes(film, window, channels, tmp_path) -> int:
    proxy = await cut(film, window, channels, tmp_path / "uncapped.wav")
    assert proxy.reason is None
    return proxy.sent


@pytest.mark.parametrize("percent_cap", [30, 50, 70, 90])
async def test_a_cap_at_a_realistic_share_of_the_read_reports_budget(
    film_51, tmp_path, percent_cap
):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    total = await uncapped_bytes(film_51, window, 6, tmp_path)
    assert total > 0
    cap = total * percent_cap // 100
    wav = tmp_path / "capped.wav"
    truncated = None
    async with film_proxy(film_51, max_bytes=cap) as proxy:
        try:
            await extract(proxy, window, 6, wav)
        except AudioWindowTruncated as caught:
            truncated = caught
    assert proxy.sent <= cap
    if proxy.sent >= cap:
        assert proxy.reason == BUDGET
        if truncated is not None:
            assert truncated.reason == BUDGET
            assert truncated.seconds < 0.9 * window.length_s
        else:
            assert _frames_of(wav) >= 0.9 * window.length_s * RATE
    else:
        assert proxy.reason is None
        assert truncated is None
        assert _frames_of(wav) >= 0.9 * window.length_s * RATE
    if percent_cap <= 50:
        assert truncated is not None and truncated.reason == BUDGET


async def test_a_successful_uncapped_cut_leaves_no_reason(film_stereo, tmp_path):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    proxy = await cut(film_stereo, window, 2, tmp_path / "ok.wav")
    assert proxy.reason is None
    assert _frames_of(tmp_path / "ok.wav") >= 0.9 * window.length_s * RATE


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


# ---- errors: classified, no address anywhere -------------------------------------------------


async def test_a_refused_proxy_gives_a_fixed_error_without_the_address(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    source = "http://127.0.0.1:9/film.mkv"
    window = Window(percent=10, start_s=0.0, length_s=5.0)
    async with FilmSeekProxy(source, watched()) as proxy:
        with pytest.raises(AudioWindowError) as caught:
            await extract(proxy, window, 2, tmp_path / "x.wav")
    text = str(caught.value)
    assert "127.0.0.1" not in text and "film.mkv" not in text and proxy.url not in text
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert proxy.reason == ORIGIN_REFUSED_HOST
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("utubot"))
    assert "127.0.0.1" not in ours and "film.mkv" not in ours


async def test_the_window_is_written_into_the_target_directory(film_stereo, tmp_path):
    window = Window(percent=10, start_s=0.0, length_s=5.0)
    wav = tmp_path / "w.wav"
    await cut(film_stereo, window, 2, wav)
    assert wav.is_file() and _frames_of(wav) >= 0.9 * 5.0 * RATE


async def test_an_old_window_at_the_target_is_not_returned_when_the_cap_is_spent(
    film_stereo, tmp_path
):
    window = Window(percent=50, start_s=20.0, length_s=20.0)
    wav = tmp_path / "old.wav"
    await cut(film_stereo, window, 2, wav)
    assert _frames_of(wav) >= 0.9 * window.length_s * RATE
    async with film_proxy(film_stereo, max_bytes=1000) as proxy:
        assert len(await proxy.read_range(0, 4000)) == 1000
        assert proxy.reason == BUDGET
        with pytest.raises(AudioWindowTruncated) as caught:
            await extract(proxy, window, 2, wav)
    assert caught.value.reason == BUDGET
    assert caught.value.seconds == 0


async def test_the_cap_is_recorded_even_when_the_client_drops_on_the_chunk_that_spends_it(
    film_stereo, monkeypatch
):
    body = b"x" * 100
    headers = {"content-type": "video/x-matroska", "content-length": str(len(body))}

    async def chunks():
        yield body

    @asynccontextmanager
    async def fake_get(*args, **kwargs):
        yield SimpleNamespace(
            status_code=206,
            reason_phrase="Partial Content",
            headers=headers,
            aiter_bytes=lambda size: chunks(),
        )

    class DropWriter:
        def __init__(self):
            self.drains = 0

        def write(self, data):
            return None

        async def drain(self):
            self.drains += 1
            if self.drains > 1:
                raise ConnectionResetError("client gone")

    monkeypatch.setattr(screens, "guarded_get", fake_get)
    async with FilmSeekProxy("http://127.0.0.1:9/film.mkv", watched(), max_bytes=100) as proxy:
        await proxy._forward(DropWriter(), "GET", "bytes=0-99")
    assert proxy.sent == 100
    assert proxy.reason == BUDGET


def _frames_of(path) -> int:
    with wave.open(str(path), "rb") as fh:
        return fh.getnframes()
