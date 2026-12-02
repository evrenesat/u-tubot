"""The film frame of a research question is taken at the exact onset position; the watch-along path keeps the rounded step.

The fixture is a 5 s clip made by ffmpeg inside the test: five colour bars, one per second, with the frame number burnt in.
A local HTTP server answers byte ranges, so the seek really reads the bytes at the position (no download, no YouTube).
"""

from __future__ import annotations

import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from utubot.config import Config
from utubot.screens import FrameCache, ScreenFrames, exact_bucket_of, grab_frame

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")

CLIP_SECONDS = 5
COLOURS = ("red", "lime", "blue", "yellow", "magenta")


def make_clip(path) -> bytes:
    """Five seconds of colour bars (one colour per second) with the time burnt in as text, as H.264 in MP4."""
    inputs: list[str] = []
    for colour in COLOURS:
        inputs += ["-f", "lavfi", "-i", f"color=c={colour}:s=320x240:r=25:d=1"]
    graph = (
        "".join(f"[{n}:v]" for n in range(len(COLOURS)))
        + f"concat=n={len(COLOURS)}:v=1:a=0,"
        + "drawtext=text='%{eif\\:t\\:d}':fontcolor=white:fontsize=48:x=10:y=10"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            *inputs,
            "-filter_complex",
            graph,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(path),
        ],
        check=True,
        timeout=120,
    )
    return path.read_bytes()


@pytest.fixture(scope="module")
def clip(tmp_path_factory) -> bytes:
    return make_clip(tmp_path_factory.mktemp("clip") / "bars.mp4")


class RangeOrigin:
    """A loopback origin that answers byte ranges with 206 and records them."""

    def __init__(self, body: bytes):
        self.body = body
        self.ranges: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_GET(self):
                rng = self.headers.get("Range", "")
                outer.ranges.append(rng)
                start, end = 0, len(outer.body) - 1
                code = 200
                if rng.startswith("bytes="):
                    first, _, last = rng[6:].partition("-")
                    start = int(first)
                    end = min(int(last) if last else end, len(outer.body) - 1)
                    code = 206
                data = outer.body[start : end + 1]
                self.send_response(code)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Accept-Ranges", "bytes")
                if code == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(outer.body)}")
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/bars.mp4"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def film_state(url: str, position: float) -> dict:
    return {
        "screen": "film",
        "film": {"id": "imdb:bars", "name": "Bars", "stream_url": url},
        "position_s": position,
    }


def test_the_exact_bucket_is_half_a_second_and_never_rounds_to_a_step():
    assert exact_bucket_of(3.2) == 3.0
    assert exact_bucket_of(3.7) == 3.5
    assert exact_bucket_of(-1.0) == 0.0


async def test_the_exact_frame_shows_the_second_at_3_2_seconds_and_the_rounded_one_does_not(clip):
    cfg_step = 5
    with RangeOrigin(clip) as origin:
        frames = ScreenFrames(_cfg(cfg_step), gate=None, store=None, resolver=_public)
        exact = await frames.frame(film_state(origin.url, 3.2), exact=True)
        rounded = await frames.frame(film_state(origin.url, 3.2))
    exact_second = _bar_second(exact)
    rounded_second = _bar_second(rounded)
    assert exact_second == 3
    assert rounded_second == 0
    assert exact != rounded


def test_the_seek_reads_the_bytes_at_the_exact_position(clip):
    with RangeOrigin(clip) as origin:
        exact = grab_frame(origin.url, 3.2, 320, 30, film=True, out_max_bytes=8 * 1024**2)
    assert _bar_second(exact) == 3
    assert origin.ranges


async def test_the_cache_key_holds_the_exact_position_in_half_second_buckets(clip):
    with RangeOrigin(clip) as origin:
        cfg = _cfg(5)
        frames = ScreenFrames(cfg, gate=None, store=None, resolver=_public)
        await frames.frame(film_state(origin.url, 3.2), exact=True)
        await frames.frame(film_state(origin.url, 3.4), exact=True)
        await frames.frame(film_state(origin.url, 3.7), exact=True)
        keys = set(frames.cache._items)
    assert len(keys) == 2
    assert all("@exact" in key for key in keys)
    assert any(key.endswith("@exact3.0") for key in keys)
    assert any(key.endswith("@exact3.5") for key in keys)


async def test_the_rounded_watch_along_path_keeps_its_step_and_its_own_cache_key(clip):
    with RangeOrigin(clip) as origin:
        frames = ScreenFrames(_cfg(5), gate=None, store=None, resolver=_public)
        await frames.frame(film_state(origin.url, 3.2))
        await frames.frame(film_state(origin.url, 4.9))
        keys = set(frames.cache._items)
    assert keys and all("@exact" not in key for key in keys)
    assert all(key.endswith("@0.0") for key in keys)


async def test_an_exact_frame_and_a_rounded_one_do_not_share_a_cache_entry(clip):
    cache = FrameCache(1024**2)
    with RangeOrigin(clip) as origin:
        frames = ScreenFrames(_cfg(5), gate=None, store=None, resolver=_public)
        frames.cache = cache
        await frames.frame(film_state(origin.url, 3.2), exact=True)
        await frames.frame(film_state(origin.url, 3.2))
    assert len(cache._items) == 2


def _cfg(step: int):
    cfg = Config()
    cfg.screens.frame_position_step_s = step
    cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    return cfg


async def _public(host, port):
    return ["127.0.0.1"]


def _bar_second(jpeg: bytes) -> int:
    """The second the burnt-in text reads, from the frame's colour: the bars are red, lime, blue, yellow, magenta."""
    import io

    from PIL import Image

    image = Image.open(io.BytesIO(jpeg)).convert("RGB")
    r, g, b = image.getpixel((image.width - 20, image.height - 20))
    best = min(
        range(len(COLOURS)),
        key=lambda i: sum((a - c) ** 2 for a, c in zip(_RGB[COLOURS[i]], (r, g, b), strict=True)),
    )
    return best


_RGB = {
    "red": (255, 0, 0),
    "lime": (0, 255, 0),
    "blue": (0, 0, 255),
    "yellow": (255, 255, 0),
    "magenta": (255, 0, 255),
}
