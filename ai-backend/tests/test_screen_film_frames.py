"""A film frame at the playback position: ffmpeg seeks the film over HTTP range requests (`FilmSeekProxy`), never a download.

The stream is a tiny local HTTP server that answers byte ranges. ffmpeg is a fake executable on PATH: it asks the proxy for
the range of the position it was given, and writes what came back as the frame. No YouTube, no real ffmpeg.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import sys
import textwrap
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from tests.test_voice_api import as_device, pair_device
from utubot import screens
from utubot.browser_headers import ACCEPT_LANGUAGE, BROWSER_USER_AGENT
from utubot.screens import FilmSeekProxy, FrameUnavailable, ScreenFrames, grab_frame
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

    def __init__(
        self, body: bytes, *, ignore_range=False, kind="video/mp4", status=None, need_browser=False
    ):
        self.body, self.ignore_range, self.kind, self.status = body, ignore_range, kind, status
        self.need_browser = need_browser
        self.ranges: list[str] = []
        self.paths: list[str] = []
        self.seen: list[dict[str, str]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                outer.paths.append(self.path)
                outer.seen.append({k.lower(): v for k, v in self.headers.items()})
                rng = self.headers.get("Range", "")
                outer.ranges.append(rng)
                if outer.need_browser and "Mozilla/" not in self.headers.get("User-Agent", ""):
                    self.send_response(403)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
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


# ---- the browser headers and the reason a film host refused ---------------------------------------


async def test_a_grab_from_an_origin_that_wants_a_browser_agent_gets_the_picture(env, fake_ffmpeg):
    _, client = await tv(env)
    allow(env)
    with RangeServer(FILM_BYTES, need_browser=True) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url, position=10))
        resp = await film_frame(env)
    assert resp.status_code == 200
    assert origin.seen and all("Mozilla/" in s["user-agent"] for s in origin.seen)


async def test_the_proxy_sends_browser_headers_and_the_range_on_every_request(env):
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        async with FilmSeekProxy(origin.url, env.cfg.cuts.watched) as proxy:
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            path = proxy.url.split("127.0.0.1:" + str(proxy.port), 1)[1]
            writer.write(f"GET {path} HTTP/1.1\r\nHost: x\r\nRange: bytes=0-7\r\n\r\n".encode())
            await writer.drain()
            await reader.read()
            writer.close()
    (seen,) = origin.seen
    assert seen["user-agent"] == BROWSER_USER_AGENT
    assert seen["accept"] == "*/*"
    assert seen["accept-language"] == ACCEPT_LANGUAGE
    assert seen["range"] == "bytes=0-7"


async def test_the_proxy_never_forwards_the_tv_headers_or_a_cookie(env):
    allow(env)
    with RangeServer(FILM_BYTES) as origin:
        async with FilmSeekProxy(origin.url, env.cfg.cuts.watched) as proxy:
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            path = proxy.url.split("127.0.0.1:" + str(proxy.port), 1)[1]
            writer.write(
                (
                    f"GET {path} HTTP/1.1\r\nHost: x\r\nRange: bytes=0-7\r\n"
                    "Cookie: session=secret\r\nAuthorization: Bearer t0ken\r\n"
                    "X-Device-Token: abc\r\nReferer: https://tv.example/\r\nUser-Agent: TV/1\r\n\r\n"
                ).encode()
            )
            await writer.drain()
            await reader.read()
            writer.close()
    (seen,) = origin.seen
    assert "cookie" not in seen and "authorization" not in seen
    assert "x-device-token" not in seen and "referer" not in seen
    assert seen["user-agent"] == BROWSER_USER_AGENT


async def test_a_403_origin_is_the_origin_403_reason_and_is_logged_once_without_the_path(
    env, fake_ffmpeg, caplog
):
    _, client = await tv(env)
    allow(env)
    caplog.set_level("INFO", logger="utubot.screens")
    with RangeServer(FILM_BYTES, status=403) as origin:
        await client.post("/v1/device/screen", json=film_state(origin.url))
        resp = await film_frame(env)
    assert resp.status_code == 404
    records = [r for r in caplog.records if "origin_403" in r.getMessage()]
    assert len(records) == 1
    assert "127.0.0.1" in records[0].getMessage()
    assert "/a.mp4" not in caplog.text


async def test_the_frame_error_carries_the_reason_code(env, fake_ffmpeg):
    allow(env)
    cfg_frames = ScreenFrames(env.cfg, gate=None, store=None, resolver=_loopback)
    with RangeServer(FILM_BYTES, status=403) as origin:
        with pytest.raises(FrameUnavailable) as caught:
            await cfg_frames.frame(film_state(origin.url))
    assert caught.value.reason == "origin_403"
    assert str(caught.value) == screens.FRAME_FAILED


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        ({"ignore_range": True}, "origin_not_range"),
        ({"kind": "application/vnd.apple.mpegurl"}, "not_media"),
    ],
)
async def test_each_origin_answer_that_is_not_the_film_has_its_reason(
    env, fake_ffmpeg, setup, reason
):
    allow(env)
    frames = ScreenFrames(env.cfg, gate=None, store=None, resolver=_loopback)
    with RangeServer(FILM_BYTES, **setup) as origin:
        with pytest.raises(FrameUnavailable) as caught:
            await frames.frame(film_state(origin.url, position=10))
    assert caught.value.reason == reason


async def test_a_refused_or_timed_out_origin_has_its_reason(env, fake_ffmpeg, monkeypatch):
    allow(env)
    frames = ScreenFrames(env.cfg, gate=None, store=None, resolver=_loopback)
    url = "http://127.0.0.1:9/a.mp4"

    class Timeout:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            raise httpx.ReadTimeout("slow")

        async def __aexit__(self, *exc):
            return None

    monkeypatch.setattr(screens, "guarded_get", Timeout)
    with pytest.raises(FrameUnavailable) as caught:
        await frames.frame(film_state(url))
    assert caught.value.reason == "origin_timeout"

    class Refused(Timeout):
        async def __aenter__(self):
            raise screens.UrlRejected("private address")

    monkeypatch.setattr(screens, "guarded_get", Refused)
    with pytest.raises(FrameUnavailable) as caught:
        await frames.frame(film_state(url))
    assert caught.value.reason == "origin_refused_host"


# ---- a real ffmpeg reads the film through the proxy from a host that wants a browser ----------


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
async def test_a_real_ffmpeg_grab_succeeds_only_with_the_browser_headers(env, tmp_path):
    from tests.test_screens_exact_frame import make_clip

    allow(env)
    clip = make_clip(tmp_path / "bars.mp4")
    frames = ScreenFrames(env.cfg, gate=None, store=None, resolver=_loopback)
    with RangeServer(clip, need_browser=True) as origin:
        jpeg = await frames.frame(film_state(origin.url, position=3.2), exact=True)
    assert jpeg.startswith(b"\xff\xd8")
    assert origin.seen and all(s["user-agent"] == BROWSER_USER_AGENT for s in origin.seen)


async def _loopback(host, port):
    return ["127.0.0.1"]
