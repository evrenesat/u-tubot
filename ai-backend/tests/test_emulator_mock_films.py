"""The emulator films mock: the still it generates for one episode, and its answer for an address that is not one of its pictures."""

from __future__ import annotations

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

REPO = Path(__file__).resolve().parents[2]
MOCK = REPO / "scripts" / "emulator_mock_films.py"
Image = pytest.importorskip("PIL.Image")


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
