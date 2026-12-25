"""Every place the server reads a film sends it through the Real-Debrid proxy, and fails plainly when it cannot.

The direct route is a trap: a client built without a proxy that sends a request is recorded, so a test proves
that nothing went that way.
"""

from __future__ import annotations

import httpx
import pytest

from tests.test_rd_proxy import HomeProxy, closed_port_url, public_resolver
from utubot import urlguard
from utubot.screens import (
    RD_PROXY_INVALID_REASON,
    RD_PROXY_UNREACHABLE_REASON,
    FilmSeekProxy,
)
from utubot.urlguard import RD_PROXY_INVALID, RD_PROXY_UNREACHABLE
from utubot.watch.film import FilmDownloadError, cache_dir, cached_file, download_film

PROXY_ENV = "UTUBOT_RD_PROXY_URL"
STREAM = "http://4.download.real-debrid.com/d/file.mkv"
VIDEO = "fabcdef0123"
LOOPBACK = "127.0.0.1"  # the test's own call to the film proxy, not a call to a film host


@pytest.fixture
def direct_sends(monkeypatch):
    """The requests to a film host sent by a client that has no proxy."""
    sent: list[str] = []
    real = httpx.AsyncClient

    class Trap(real):
        def __init__(self, *args, proxy=None, **kwargs):
            self._proxied = proxy is not None
            super().__init__(*args, proxy=proxy, **kwargs)

        async def send(self, request, **kwargs):
            if not self._proxied and request.url.host != LOOPBACK:
                sent.append(str(request.url))
            return await super().send(request, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", Trap)

    async def public(url, allow_hosts=(), resolver=None):
        return "93.184.216.34"

    monkeypatch.setattr(urlguard, "validate_url", public)
    return sent


@pytest.fixture
def proxy():
    p = HomeProxy()
    yield p
    p.close()


def seek(cfg, url: str = STREAM) -> FilmSeekProxy:
    return FilmSeekProxy(url, cfg.cuts.watched, public_resolver)


async def test_download_film_with_a_proxy_that_does_not_answer_fails_plainly(
    cfg, monkeypatch, direct_sends
):
    monkeypatch.setenv(PROXY_ENV, closed_port_url())
    with pytest.raises(FilmDownloadError) as err:
        await download_film(cfg, VIDEO, STREAM, 0, lambda frac: None)
    assert str(err.value) == RD_PROXY_UNREACHABLE
    assert not list(cache_dir(cfg).glob("*.part"))
    assert not cached_file(cfg, VIDEO).exists()
    assert direct_sends == []


async def test_download_film_with_a_malformed_proxy_setting_fails_plainly(
    cfg, monkeypatch, direct_sends
):
    monkeypatch.setenv(PROXY_ENV, "socks4://owner:secretpw@home.example:1080")
    with pytest.raises(FilmDownloadError) as err:
        await download_film(cfg, VIDEO, STREAM, 0, lambda frac: None)
    assert str(err.value) == RD_PROXY_INVALID
    assert "secretpw" not in str(err.value) and "home.example" not in str(err.value)
    assert direct_sends == []


async def test_download_film_goes_through_the_proxy(cfg, monkeypatch, direct_sends, proxy):
    monkeypatch.setenv(PROXY_ENV, proxy.url)
    entry = await download_film(cfg, VIDEO, STREAM, 0, lambda frac: None)
    assert entry["film_file"].read_bytes() == b"through the proxy"
    assert proxy.seen == [STREAM]
    assert direct_sends == []


async def test_download_film_from_the_addon_host_goes_through_the_proxy_too(
    cfg, monkeypatch, direct_sends, proxy
):
    monkeypatch.setenv(PROXY_ENV, proxy.url)
    await download_film(cfg, VIDEO, "http://addon.example.com/resolve/x", 0, lambda frac: None)
    assert proxy.seen == ["http://addon.example.com/resolve/x"]
    assert direct_sends == []


async def test_forward_with_a_proxy_that_does_not_answer_records_the_reason(
    cfg, monkeypatch, direct_sends
):
    monkeypatch.setenv(PROXY_ENV, closed_port_url())
    async with seek(cfg) as film:
        async with httpx.AsyncClient() as client:  # noqa: SIM117 - a loopback client for ffmpeg's side
            answer = await client.get(film.url, headers={"Range": "bytes=0-9"})
        assert answer.status_code == 404
        assert film.reason == RD_PROXY_UNREACHABLE_REASON
    assert direct_sends == []


async def test_forward_with_a_malformed_setting_records_the_reason(cfg, monkeypatch, direct_sends):
    monkeypatch.setenv(PROXY_ENV, "home.example:3128")
    async with seek(cfg) as film:
        async with httpx.AsyncClient() as client:
            answer = await client.get(film.url, headers={"Range": "bytes=0-9"})
        assert answer.status_code == 404
        assert film.reason == RD_PROXY_INVALID_REASON
    assert direct_sends == []


async def test_read_range_with_a_proxy_that_does_not_answer_records_the_reason(
    cfg, monkeypatch, direct_sends
):
    monkeypatch.setenv(PROXY_ENV, closed_port_url())
    film = seek(cfg)
    assert await film.read_range(0, 10) == b""
    assert film.reason == RD_PROXY_UNREACHABLE_REASON
    assert direct_sends == []


async def test_read_range_with_a_malformed_setting_records_the_reason(
    cfg, monkeypatch, direct_sends
):
    monkeypatch.setenv(PROXY_ENV, "home.example:3128")
    film = seek(cfg)
    assert await film.read_range(0, 10) == b""
    assert film.reason == RD_PROXY_INVALID_REASON
    assert direct_sends == []


async def test_read_range_goes_through_the_proxy(cfg, monkeypatch, direct_sends, proxy):
    monkeypatch.setenv(PROXY_ENV, proxy.url)
    film = seek(cfg)
    await film.read_range(0, 10)  # the stub proxy answers 200, which a range read does not trust
    assert proxy.seen == [STREAM]
    assert direct_sends == []


async def test_without_the_variable_the_callers_connect_as_before(
    cfg, monkeypatch, direct_sends, tmp_path
):
    monkeypatch.delenv(PROXY_ENV, raising=False)

    class Origin(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            return httpx.Response(200, content=b"plain")

    real = urlguard.httpx.AsyncClient

    def plain(*args, **kwargs):
        kwargs["transport"] = Origin()
        return real(*args, **kwargs)

    monkeypatch.setattr(urlguard.httpx, "AsyncClient", plain)
    entry = await download_film(cfg, VIDEO, STREAM, 0, lambda frac: None)
    assert entry["film_file"].read_bytes() == b"plain"
