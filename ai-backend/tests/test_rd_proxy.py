"""Real-Debrid proxy routing on the backend: RD hosts use the proxy, YouTube/backend hosts stay direct, and an
unreachable proxy is the clear error with no direct fallback."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from utubot.config import Config, ServerConfig, WatchedCutsConfig
from utubot.rdproxy import RD_HOST_SUFFIXES, UNREACHABLE, RdProxy, RdProxyUnreachable, is_rd_host
from utubot.urlguard import guarded_get
from utubot.watch import film as film_module
from utubot.watch.film import FilmDownloadError, cached_file, download_film


async def public_resolver(host: str, port: int) -> list[str]:
    if host == "www.youtube.com":
        return ["142.250.72.14"]
    if host == "real-debrid.com":
        return ["93.184.216.34"]
    return ["93.184.216.35"]


class ProxyStub:
    def __init__(self) -> None:
        self.hits: list[str] = []
        self.server: asyncio.AbstractServer | None = None
        self.port = 0

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()

    async def __aenter__(self) -> ProxyStub:
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.stop()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2.0)
            self.hits.append(head.decode("latin-1"))
            body = b"proxied"
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Length: 7\r\nConnection: close\r\n\r\n" + body
            )
            await writer.drain()
        finally:
            writer.close()


def test_the_proxy_address_is_parsed_and_only_http_or_socks5_is_accepted():
    http = RdProxy("http://home.example.org:3128", "u", "p")
    assert http.valid and http.scheme == "http" and http.host == "home.example.org"
    assert http.port == 3128 and http.httpx_proxy().auth == ("u", "p")

    socks = RdProxy("socks5://192.168.1.5:1080")
    assert socks.valid and socks.scheme == "socks5" and socks.port == 1080
    assert socks.httpx_proxy().auth is None

    for bad in (
        "",
        "home.example.org:3128",
        "ftp://home.example.org:3128",
        "http://home.example.org",
        "http://u:p@home.example.org:3128",
        "http://home.example.org:3128/path",
    ):
        assert not RdProxy(bad).valid, bad


def test_real_debrid_hosts_are_matched_and_youtube_or_backend_hosts_are_not():
    assert all(s in RD_HOST_SUFFIXES for s in ("real-debrid.com", "rdeb.io", "debrid.it"))
    for host in ("real-debrid.com", "www.real-debrid.com", "rdeb.io", "cdn.rdeb.io", "debrid.it"):
        assert is_rd_host(host), host
    for host in ("evilreal-debrid.com", "www.youtube.com", "utubot.example.com", None):
        assert not is_rd_host(host), host


def test_the_credentials_come_from_the_named_environment_variables(monkeypatch):
    watched = WatchedCutsConfig(
        rd_proxy_enabled=True,
        rd_proxy_url="http://home.example.org:3128",
        rd_proxy_username_env="UTUBOT_TEST_RD_USER",
        rd_proxy_password_env="UTUBOT_TEST_RD_PASSWORD",
    )
    monkeypatch.setenv("UTUBOT_TEST_RD_USER", "proxyuser")
    monkeypatch.setenv("UTUBOT_TEST_RD_PASSWORD", "pa55word")

    proxy = RdProxy.from_watched(watched)
    assert proxy is not None and proxy.username == "proxyuser" and proxy.password == "pa55word"

    watched.rd_proxy_enabled = False
    assert RdProxy.from_watched(watched) is None


async def test_a_real_debrid_host_goes_through_the_proxy():
    async with ProxyStub() as stub:
        proxy = RdProxy(f"http://127.0.0.1:{stub.port}")
        async with guarded_get(
            "http://real-debrid.com/film",
            allow_hosts=[],
            max_redirects=0,
            timeout_s=2.0,
            resolver=public_resolver,
            rd_proxy=proxy,
        ) as resp:
            assert resp.status_code == 200
            assert await resp.aread() == b"proxied"

        assert len(stub.hits) == 1
        assert "Host: real-debrid.com" in stub.hits[0]


async def test_youtube_and_backend_hosts_do_not_use_the_proxy():
    direct_hits = []

    def handler(request: httpx.Request) -> httpx.Response:
        direct_hits.append(request)
        return httpx.Response(200, content=b"direct")

    transport = httpx.MockTransport(handler)
    async with ProxyStub() as stub:
        proxy = RdProxy(f"http://127.0.0.1:{stub.port}")
        for url in ("http://www.youtube.com/x", "http://utubot.example.com/v1/films/states"):
            async with guarded_get(
                url,
                allow_hosts=[],
                max_redirects=0,
                timeout_s=2.0,
                transport=transport,
                resolver=public_resolver,
                rd_proxy=proxy,
            ) as resp:
                assert await resp.aread() == b"direct"

        assert stub.hits == []
        assert len(direct_hits) == 2


async def test_an_unreachable_proxy_is_the_clear_error_and_never_calls_direct():
    stub = ProxyStub()
    await stub.start()
    port = stub.port
    await stub.stop()

    direct_hits = []

    def handler(request: httpx.Request) -> httpx.Response:
        direct_hits.append(request)
        return httpx.Response(200, content=b"direct")

    transport = httpx.MockTransport(handler)
    proxy = RdProxy(f"http://127.0.0.1:{port}", "proxyuser", "pa55word")

    with pytest.raises(RdProxyUnreachable, match=UNREACHABLE):
        async with guarded_get(
            "http://real-debrid.com/film",
            allow_hosts=[],
            max_redirects=0,
            timeout_s=2.0,
            transport=transport,
            resolver=public_resolver,
            rd_proxy=proxy,
        ):
            pass

    assert direct_hits == []


async def test_an_enabled_invalid_proxy_is_unreachable_and_never_calls_direct():
    direct_hits = []

    def handler(request: httpx.Request) -> httpx.Response:
        direct_hits.append(request)
        return httpx.Response(200, content=b"direct")

    transport = httpx.MockTransport(handler)
    proxy = RdProxy("http://home.example.org")

    with pytest.raises(RdProxyUnreachable, match=UNREACHABLE):
        async with guarded_get(
            "http://real-debrid.com/film",
            allow_hosts=[],
            max_redirects=0,
            timeout_s=2.0,
            transport=transport,
            resolver=public_resolver,
            rd_proxy=proxy,
        ):
            pass

    assert direct_hits == []


def _resolver_patch(monkeypatch):
    real = film_module.guarded_get

    def with_resolver(url, **kwargs):
        kwargs["resolver"] = public_resolver
        return real(url, **kwargs)

    monkeypatch.setattr(film_module, "guarded_get", with_resolver)


async def test_a_film_download_from_a_real_debrid_host_uses_the_proxy(tmp_path, monkeypatch):
    _resolver_patch(monkeypatch)
    cfg = Config(server=ServerConfig(data_dir=str(tmp_path)))
    watched = cfg.cuts.watched
    async with ProxyStub() as stub:
        watched.rd_proxy_enabled = True
        watched.rd_proxy_url = f"http://127.0.0.1:{stub.port}"

        entry = await download_film(
            cfg, "fabcdef0123", "http://real-debrid.com/film.mkv", 0, lambda _share: None
        )

        assert entry["size"] == len(b"proxied")
        assert cached_file(cfg, "fabcdef0123").read_bytes() == b"proxied"
        assert len(stub.hits) == 1


async def test_a_film_download_with_an_unreachable_proxy_is_the_clear_error(tmp_path, monkeypatch):
    _resolver_patch(monkeypatch)
    stub = ProxyStub()
    await stub.start()
    port = stub.port
    await stub.stop()

    cfg = Config(server=ServerConfig(data_dir=str(tmp_path)))
    watched = cfg.cuts.watched
    watched.rd_proxy_enabled = True
    watched.rd_proxy_url = f"http://127.0.0.1:{port}"

    with pytest.raises(FilmDownloadError, match=UNREACHABLE):
        await download_film(
            cfg, "fabcdef0124", "http://real-debrid.com/film.mkv", 0, lambda _share: None
        )

    assert not cached_file(cfg, "fabcdef0124").exists()
