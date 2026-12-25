"""Real-Debrid traffic leaves through the owner's proxy and only that: no direct connection, ever.

A loopback HTTP proxy stands in for the home proxy and a mock transport for the direct route. No real network.
"""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from utubot import secretstore
from utubot.config import WatchedCutsConfig
from utubot.urlguard import (
    RD_PROXY_INVALID,
    RD_PROXY_UNREACHABLE,
    RdProxyInvalid,
    RdProxyUnreachable,
    guarded_get,
    is_rd_host,
)

PUBLIC_IP = "93.184.216.34"


async def public_resolver(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


class HomeProxy:
    """An HTTP proxy for plain http targets: it records each absolute-URI request and answers a fixed body."""

    def __init__(self, redirects: dict[str, str] | None = None):
        self.seen: list[str] = []
        owner = self
        redirects = redirects or {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                owner.seen.append(self.path)
                if self.path in redirects:
                    self.send_response(302)
                    self.send_header("Location", redirects[self.path])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = b"through the proxy"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class DirectRoute(httpx.AsyncBaseTransport):
    """The direct route: it only counts, so a test can prove nothing went this way."""

    def __init__(self):
        self.requests: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        return httpx.Response(200, content=b"direct")


@pytest.fixture
def proxy():
    p = HomeProxy()
    yield p
    p.close()


def closed_port_url() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}"


async def fetch(url: str, *, direct: DirectRoute, proxy_url: str | None) -> bytes:
    async with guarded_get(
        url,
        allow_hosts=[],
        max_redirects=2,
        timeout_s=5,
        transport=direct,
        resolver=public_resolver,
        proxy_url=proxy_url,
    ) as resp:
        return await resp.aread()


@pytest.mark.parametrize(
    "host",
    [
        "real-debrid.com",
        "4.download.real-debrid.com",
        "REAL-DEBRID.COM.",
        "rdeb.io",
        "cdn.rdeb.io",
        "debrid.it",
        "x.debrid.it",
        "rdb.so",
        "x.rdb.so",
    ],
)
def test_real_debrid_hosts_match(host):
    assert is_rd_host(host)


@pytest.mark.parametrize(
    "host",
    [
        "",
        None,
        "youtube.com",
        "www.youtube.com",
        "utubot.example.com",
        "notreal-debrid.com",
        "real-debrid.com.evil.example",
        "rdeb.io.example",
        "mydebrid.it",
        "notrdb.so",
    ],
)
def test_other_hosts_do_not_match(host):
    assert not is_rd_host(host)


async def test_a_real_debrid_host_goes_through_the_proxy_only(proxy):
    direct = DirectRoute()
    body = await fetch(
        "http://4.download.real-debrid.com/d/file.mkv", direct=direct, proxy_url=proxy.url
    )
    assert body == b"through the proxy"
    assert proxy.seen == ["http://4.download.real-debrid.com/d/file.mkv"]
    assert direct.requests == []


async def test_every_public_host_leaves_through_the_proxy_too(proxy):
    """The add-on's own host may hand the caller's address to Real-Debrid, so with a proxy set it is proxied as well."""
    direct = DirectRoute()
    body = await fetch("http://media.example.com/a.mkv", direct=direct, proxy_url=proxy.url)
    assert body == b"through the proxy"
    assert proxy.seen == ["http://media.example.com/a.mkv"]
    assert direct.requests == []


async def test_only_an_allow_listed_host_stays_direct(proxy):
    direct = DirectRoute()
    async with guarded_get(
        "http://nas.example.com/a.mkv",
        allow_hosts=["nas.example.com"],
        max_redirects=2,
        timeout_s=5,
        transport=direct,
        resolver=public_resolver,
        proxy_url=proxy.url,
    ) as resp:
        assert await resp.aread() == b"direct"
    assert proxy.seen == []


async def test_the_environment_cannot_send_a_hop_direct(proxy, monkeypatch):
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "*")
    direct = DirectRoute()
    body = await fetch(
        "http://4.download.real-debrid.com/d/file.mkv", direct=direct, proxy_url=proxy.url
    )
    assert body == b"through the proxy"
    assert direct.requests == []


async def test_without_a_proxy_nothing_changes():
    direct = DirectRoute()
    body = await fetch("http://4.download.real-debrid.com/f", direct=direct, proxy_url=None)
    assert body == b"direct"


async def test_an_unreachable_proxy_fails_and_nothing_goes_direct():
    direct = DirectRoute()
    with pytest.raises(RdProxyUnreachable) as err:
        await fetch(
            "http://4.download.real-debrid.com/d/file.mkv",
            direct=direct,
            proxy_url=closed_port_url(),
        )
    assert str(err.value) == RD_PROXY_UNREACHABLE
    assert direct.requests == []


async def test_a_redirect_from_the_addon_to_real_debrid_takes_the_proxy_on_both_hops():
    home = HomeProxy(
        {
            "http://addon.example.com/resolve/x": "http://4.download.real-debrid.com/d/file.mkv",
        }
    )
    try:
        direct = DirectRoute()
        body = await fetch("http://addon.example.com/resolve/x", direct=direct, proxy_url=home.url)
    finally:
        home.close()
    assert body == b"through the proxy"
    assert direct.requests == []
    assert home.seen == [
        "http://addon.example.com/resolve/x",
        "http://4.download.real-debrid.com/d/file.mkv",
    ]


def test_the_proxy_address_comes_from_the_environment(monkeypatch):
    watched = WatchedCutsConfig()
    monkeypatch.delenv("UTUBOT_RD_PROXY_URL", raising=False)
    assert watched.rd_proxy_url() is None
    monkeypatch.setenv("UTUBOT_RD_PROXY_URL", " socks5://u:p@home.example:1080 ")
    assert watched.rd_proxy_url() == "socks5://u:p@home.example:1080"
    monkeypatch.setenv("UTUBOT_RD_PROXY_URL", " ")
    assert watched.rd_proxy_url() is None


def test_the_proxy_secrets_are_checked_and_never_hinted():
    check = secretstore.check_secret
    assert check("films_rd_proxy_url", "socks5://home.example:1080") == "socks5://home.example:1080"
    assert check("films_rd_proxy_url", "http://192.168.1.2:3128/") == "http://192.168.1.2:3128/"
    for bad in (
        "ftp://h:1",
        "http://nohost",
        "http://h:1/path",
        "home.example:1080",
        "socks5://:1",
    ):
        with pytest.raises(secretstore.InvalidSecret):
            check("films_rd_proxy_url", bad)
    assert check("films_rd_proxy_user", "rd") == "rd"
    assert check("films_rd_proxy_password", "x") == "x"
    assert secretstore.hint_of("films_rd_proxy_url", "socks5://home.example:1080") == "home.example"
    assert secretstore.hint_of("films_rd_proxy_user", "owner") == ""
    assert secretstore.hint_of("films_rd_proxy_password", "hunter22") == ""


@pytest.mark.parametrize(
    "bad",
    [
        "home.example:3128",  # no scheme
        "socks4://home.example:1080",  # a scheme httpx does not answer with
        "socks4://u:p@home.example:1080",  # ... and it carries a login
        "ftp://home.example:21",
    ],
)
async def test_a_malformed_proxy_setting_is_refused_without_leaking_the_address(bad):
    direct = DirectRoute()
    with pytest.raises(RdProxyInvalid) as err:
        await fetch("http://4.download.real-debrid.com/d/file.mkv", direct=direct, proxy_url=bad)
    # the fixed message, and nothing of the address (host, user, password) in it
    assert str(err.value) == RD_PROXY_INVALID
    assert direct.requests == []  # nothing was sent, direct or through a proxy


async def test_a_valid_proxy_setting_with_a_login_is_still_used(proxy):
    direct = DirectRoute()
    body = await fetch(
        "http://4.download.real-debrid.com/d/file.mkv",
        direct=direct,
        proxy_url=f"http://u:p@127.0.0.1:{proxy.httpd.server_address[1]}",
    )
    assert body == b"through the proxy"
    assert proxy.seen == ["http://4.download.real-debrid.com/d/file.mkv"]
    assert direct.requests == []
