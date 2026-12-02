"""A film frame at the playback position: ffmpeg seeks the film over HTTP range requests (`FilmSeekProxy`), never a download.

The stream is a tiny local HTTP server that answers byte ranges. ffmpeg is a fake executable on PATH: it asks the proxy for
the range of the position it was given, and writes what came back as the frame. No YouTube, no real ffmpeg.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.test_voice_api import as_device, pair_device
from utubot import screens
from utubot.screens import FilmSeekProxy, FrameUnavailable, grab_frame
from utubot.watch import ffmpeg

FILM_BYTES = bytes(range(256)) * 4096
FRAME_SIZE = 64
FILM = {
    "screen": "film",
    "film": {"id": "imdb:tt1", "name": "A film", "stream_url": "http://127.0.0.1/a.mp4"},
    "position_s": 12,
}


class RangeServer:
    """A loopback origin that answers ranges like a real CDN: 206 for a range, 200 without one."""

    def __init__(self, body: bytes, *, ignore_range=False, kind="video/mp4", status=None):
        self.body, self.ignore_range, self.kind, self.status = body, ignore_range, kind, status
        self.ranges: list[str] = []
        self.paths: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                outer.paths.append(self.path)
                rng = self.headers.get("Range", "")
                outer.ranges.append(rng)
                if outer.status is not None:
                    self.send_response(outer.status)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start, end = 0, len(outer.body) - 1
                if rng.startswith("bytes=") and not outer.ignore_range:
                    first, _, last = rng[6:].partition("-")
                    start = int(first)
                    end = int(last) if last else end
                    end = min(end, len(outer.body) - 1)
                    code = 206
                else:
                    code = 200
                data = outer.body[start : end + 1]
                self.send_response(code)
                self.send_header("Content-Type", outer.kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Accept-Ranges", "bytes")
                if code == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(outer.body)}")
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/a.mp4"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


FAKE_FFMPEG = textwrap.dedent(
    """\
    import json, os, sys, urllib.request

    args = sys.argv[1:]
    log = os.environ["FAKE_FFMPEG_LOG"]
    with open(log, "a") as fh:
        fh.write(json.dumps(args) + "\\n")
    if os.environ.get("FAKE_FFMPEG_FAIL"):
        sys.stderr.write("Connection refused\\n")
        sys.exit(1)
    src = args[args.index("-i") + 1]
    position = float(args[args.index("-ss") + 1])
    offset = int(position * float(os.environ["FAKE_FFMPEG_BPS"]))
    request = urllib.request.Request(src, headers={"Range": f"bytes={offset}-{offset + int(os.environ['FAKE_FFMPEG_FRAME']) - 1}"})
    try:
        with urllib.request.urlopen(request) as resp:
            data = resp.read()
            status = resp.status
    except Exception as exc:
        sys.stderr.write(f"{exc}\\n")
        sys.exit(1)
    if status != 206:
        sys.stderr.write("no seek\\n")
        sys.exit(1)
    out = args[-1]
    with open(out, "wb") as fh:
        fh.write(b"\\xff\\xd8" + data + b"\\xff\\xd9")
    """
)


@pytest.fixture
def fake_ffmpeg(tmp_path, monkeypatch):
    script = tmp_path / "bin" / "ffmpeg"
    script.parent.mkdir()
    script.write_text(f"#!{sys.executable}\n" + FAKE_FFMPEG)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "ffmpeg.log"
    monkeypatch.setenv("PATH", f"{script.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_FFMPEG_LOG", str(log))
    monkeypatch.setenv("FAKE_FFMPEG_BPS", "1024")
    monkeypatch.setenv("FAKE_FFMPEG_FRAME", str(FRAME_SIZE))
    monkeypatch.delenv("FAKE_FFMPEG_FAIL", raising=False)
    return log


def ffmpeg_calls(log) -> list[list[str]]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines()]


async def tv(env):
    device_id, token = await pair_device(env, "Den TV")
    return device_id, as_device(env, token)


def allow(env, host="127.0.0.1"):
    env.cfg.cuts.watched.film_stream_hosts = [host]


async def film_frame(env):
    return await env.client.get("/v1/me/screen/frame")


def film_state(url, position=12, film_id="imdb:tt1"):
    return {
        "screen": "film",
        "film": {"id": film_id, "name": "A film", "stream_url": url},
        "position_s": position,
    }


# ---- the frame path, end to end with the fake ffmpeg and the local range server ------------


async def test_a_film_frame_is_seeked_over_range_requests_at_the_position(env, fake_ffmpeg):
    _, client = await tv(env)
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        await client.post(
            "/v1/device/screen", json={**FILM, "film": {**FILM["film"], "stream_url": origin.url}}
        )
        resp = await film_frame(env)
        assert resp.status_code == 200
        assert resp.content.startswith(b"\xff\xd8") and resp.content.endswith(b"\xff\xd9")
        assert origin.ranges == [f"bytes=10240-{10240 + FRAME_SIZE - 1}"]
    calls = ffmpeg_calls(fake_ffmpeg)
    assert len(calls) == 1
    args = calls[0]
    assert args[args.index("-ss") + 1] == "10.000"
    assert args[args.index("-protocol_whitelist") + 1] == screens.FILM_PROTOCOLS
    assert args[args.index("-format_whitelist") + 1] == screens.FILM_FORMATS
    assert args[args.index("-i") + 1].startswith("http://127.0.0.1:")
    assert origin.url not in args


async def test_the_proxy_never_downloads_the_whole_film(env, fake_ffmpeg):
    _, client = await tv(env)
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url, position=500))
        assert (await film_frame(env)).status_code == 200
    assert origin.ranges and all(r.startswith("bytes=") for r in origin.ranges)
    assert all(int(r.split("-")[1]) - int(r[6:].split("-")[0]) < FRAME_SIZE for r in origin.ranges)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
async def test_a_real_ffmpeg_frame_is_grabbed_at_its_position_through_the_film_path(env, tmp_path):
    from PIL import Image

    clip = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=160x90:r=10:d=5",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x90:r=10:d=5",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(clip),
        ],
        check=True,
        timeout=120,
    )
    _, client = await tv(env)
    allow(env)
    with RangeServer(clip.read_bytes()) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url, position=7))
        resp = await film_frame(env)
    assert resp.status_code == 200
    image = Image.open(io.BytesIO(resp.content)).convert("RGB")
    red, _, blue = image.resize((1, 1)).getpixel((0, 0))
    assert blue > 150 and red < 100


def test_the_old_film_head_cache_is_removed_once_at_start(env, cfg):
    legacy = cfg.data_dir / screens.LEGACY_FILM_CACHE_DIR
    legacy.mkdir(parents=True)
    (legacy / "head.mp4").write_bytes(b"x" * 1024)
    screens.ScreenFrames(cfg, gate=None, store=None)
    assert not legacy.exists()
    keep = cfg.data_dir / "other"
    keep.mkdir()
    screens.ScreenFrames(cfg, gate=None, store=None)
    assert keep.is_dir()


async def test_the_frame_cache_is_keyed_by_film_id_and_five_second_bucket(env, fake_ffmpeg):
    _, client = await tv(env)
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        for position in (10, 12, 14.9):
            await client.post("/v1/device/screen", json=film_state(origin.url, position))
            assert (await film_frame(env)).status_code == 200
        assert len(ffmpeg_calls(fake_ffmpeg)) == 1
        await client.post("/v1/device/screen", json=film_state(origin.url, 15))
        assert (await film_frame(env)).status_code == 200
        assert len(ffmpeg_calls(fake_ffmpeg)) == 2


async def test_a_re_signed_address_of_the_same_film_hits_the_same_cache(env, fake_ffmpeg):
    _, client = await tv(env)
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url + "?token=a", 12))
        assert (await film_frame(env)).status_code == 200
        await client.post("/v1/device/screen", json=film_state(origin.url + "?token=b", 12))
        assert (await film_frame(env)).status_code == 200
    assert len(ffmpeg_calls(fake_ffmpeg)) == 1


async def test_no_ffmpeg_on_path_is_the_no_picture_answer(env, monkeypatch, tmp_path):
    _, client = await tv(env)
    allow(env)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    with RangeServer(FILM_BYTES) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url))
        resp = await film_frame(env)
    assert resp.status_code == 404
    assert screens.FRAME_FAILED in resp.text


async def test_a_seek_that_fails_is_the_no_picture_answer(env, fake_ffmpeg, monkeypatch):
    _, client = await tv(env)
    allow(env)
    monkeypatch.setenv("FAKE_FFMPEG_FAIL", "1")
    with RangeServer(FILM_BYTES) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url))
        resp = await film_frame(env)
    assert resp.status_code == 404
    assert screens.FRAME_FAILED in resp.text


async def test_an_origin_that_ignores_range_requests_is_refused_not_read_from_zero(
    env, fake_ffmpeg
):
    _, client = await tv(env)
    allow(env)
    with RangeServer(FILM_BYTES, ignore_range=True) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url, position=10))
        resp = await film_frame(env)
    assert resp.status_code == 404
    assert screens.FRAME_FAILED in resp.text


async def test_a_playlist_content_type_is_refused_without_a_range_request(env, fake_ffmpeg):
    _, client = await tv(env)
    allow(env)
    with RangeServer(FILM_BYTES, kind="application/vnd.apple.mpegurl") as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url))
        resp = await film_frame(env)
    assert resp.status_code == 404
    assert screens.FRAME_FAILED in resp.text


async def test_a_playlist_address_is_refused_before_any_request(env, fake_ffmpeg):
    _, client = await tv(env)
    film = film_state("http://127.0.0.1/a.M3U8?x=1")
    await client.post("/v1/device/screen", json=film)
    assert (await film_frame(env)).status_code == 404
    assert ffmpeg_calls(fake_ffmpeg) == []


async def test_a_film_on_a_private_host_is_refused_without_the_allow_list(env, fake_ffmpeg):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=film_state("http://10.0.0.5/c.mp4"))
    assert (await film_frame(env)).status_code == 404
    assert all("10.0.0.5" not in " ".join(call) for call in ffmpeg_calls(fake_ffmpeg))


async def test_a_redirect_to_a_private_address_is_refused(env, fake_ffmpeg, monkeypatch):
    _, client = await tv(env)
    allow(env)
    await client.post("/v1/device/screen", json=film_state("http://127.0.0.1/a.mp4"))

    class Redirect:
        def __init__(self, url, **kwargs):
            pass

        async def __aenter__(self):
            raise screens.UrlRejected("redirect to a private address")

        async def __aexit__(self, *exc):
            return None

    monkeypatch.setattr(screens, "guarded_get", Redirect)
    assert (await film_frame(env)).status_code == 404
    assert ffmpeg_calls(fake_ffmpeg)


# ---- the proxy on its own ---------------------------------------------------------------------


async def test_the_proxy_answers_only_its_own_token_path(env):
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        async with FilmSeekProxy(origin.url, env.cfg.cuts.watched) as proxy:
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            writer.write(b"GET /wrong/film.mp4 HTTP/1.1\r\nHost: x\r\n\r\n")
            await writer.drain()
            line = await reader.readline()
            writer.close()
    assert line.startswith(b"HTTP/1.1 404")


async def test_the_proxy_forwards_the_range_it_is_given(env):
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        async with FilmSeekProxy(origin.url, env.cfg.cuts.watched) as proxy:
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            path = proxy.url.split("127.0.0.1:" + str(proxy.port), 1)[1]
            writer.write(f"GET {path} HTTP/1.1\r\nHost: x\r\nRange: bytes=100-107\r\n\r\n".encode())
            await writer.drain()
            data = await reader.read()
            writer.close()
    assert data.startswith(b"HTTP/1.1 206")
    assert data.endswith(FILM_BYTES[100:108])
    assert origin.ranges == ["bytes=100-107"]


async def test_the_proxy_token_is_random_per_grab(env):
    urls = {FilmSeekProxy("http://127.0.0.1/a.mp4", env.cfg.cuts.watched).url for _ in range(3)}
    assert len(urls) == 3


# ---- the grab itself ----------------------------------------------------------------------------


def test_a_film_grab_is_refused_when_its_output_is_over_the_cap(monkeypatch, tmp_path):
    def big(args, **kw):
        out = args[-1]
        with open(out, "wb") as fh:
            fh.write(b"x" * 100)

    monkeypatch.setattr(screens.ffmpeg, "run", big)
    with pytest.raises(FrameUnavailable):
        grab_frame("http://127.0.0.1:1/t/x.mp4", 1.0, 320, 5.0, film=True, out_max_bytes=10)


def test_a_film_grab_gets_only_http_and_tcp(monkeypatch):
    seen = []
    monkeypatch.setattr(screens.ffmpeg, "run", lambda args, **kw: seen.append(args))
    with pytest.raises(FrameUnavailable):
        grab_frame("http://127.0.0.1:1/t/x.mp4", 1.0, 320, 5.0, film=True)
    args = seen[-1]
    assert args[args.index("-protocol_whitelist") + 1] == "http,tcp"
    assert "file" not in args[args.index("-protocol_whitelist") + 1].split(",")
    assert args.index("-protocol_whitelist") < args.index("-i")


def test_a_timed_out_or_missing_ffmpeg_is_the_frame_failed_answer(monkeypatch):
    def boom(args, **kw):
        raise ffmpeg.FfmpegError("ffmpeg job timed out")

    monkeypatch.setattr(screens.ffmpeg, "run", boom)
    with pytest.raises(FrameUnavailable) as caught:
        grab_frame("http://127.0.0.1:1/t/x.mp4", 1.0, 320, 5.0, film=True)
    assert str(caught.value) == screens.FRAME_FAILED


class StallingOrigin:
    """A loopback origin that sends its headers for a range and then never sends a byte of the body."""

    def __init__(self):
        self.release = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                self.send_response(206)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(FRAME_SIZE))
                self.send_header("Content-Range", f"bytes 0-{FRAME_SIZE - 1}/{len(FILM_BYTES)}")
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                self.wfile.flush()
                outer.release.wait(20)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/a.mp4"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


STALLING_FFMPEG = textwrap.dedent(
    """\
    import os, sys, urllib.request

    with open(os.environ["FAKE_FFMPEG_PID"], "w") as fh:
        fh.write(str(os.getpid()))
    src = sys.argv[sys.argv.index("-i") + 1]
    with urllib.request.urlopen(src) as resp:
        resp.read()
    """
)


async def test_an_origin_that_stalls_after_its_headers_is_given_up_at_the_deadline(
    env, monkeypatch, tmp_path
):
    _, client = await tv(env)
    allow(env)
    script = tmp_path / "bin" / "ffmpeg"
    script.parent.mkdir()
    script.write_text(f"#!{sys.executable}\n" + STALLING_FFMPEG)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    pid_file = tmp_path / "ffmpeg.pid"
    monkeypatch.setenv("PATH", f"{script.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_FFMPEG_PID", str(pid_file))
    env.cfg.screens.frame_total_timeout_s = 1.0
    env.cfg.screens.frame_timeout_s = 30.0
    env.cfg.cuts.watched.film_timeout_s = 30.0
    with StallingOrigin() as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url))
        started = time.monotonic()
        resp = await asyncio.wait_for(film_frame(env), 15)
        elapsed = time.monotonic() - started
    assert resp.status_code == 404
    assert screens.FRAME_FAILED in resp.text
    assert elapsed < 10
    pid = int(pid_file.read_text())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        await asyncio.sleep(0.1)
    else:
        pytest.fail("the ffmpeg process is still running")
