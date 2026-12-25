from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

IPAddr = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[list[str]]]

DEFAULT_PORTS = {"http": 80, "https": 443}
SIX_TO_FOUR = ipaddress.ip_network("2002::/16")
NAT64 = ipaddress.ip_network("64:ff9b::/96")
CGNAT = ipaddress.ip_network("100.64.0.0/10")
ULA = ipaddress.ip_network("fc00::/7")


# Real-Debrid hosts: with a proxy set, a hop to one of them goes through the proxy and never direct,
# because Real-Debrid bans an account that is used from more than one IP address.
RD_HOST_SUFFIXES = ("real-debrid.com", "rdeb.io", "debrid.it", "rdb.so")
RD_PROXY_UNREACHABLE = "Real-Debrid proxy unreachable"
RD_PROXY_INVALID = "Real-Debrid proxy setting is invalid"
# The proxy schemes httpx answers with; anything else (no scheme, socks4, ...) is a broken setting.
RD_PROXY_SCHEMES = ("http", "https", "socks5", "socks5h")


class UrlRejected(ValueError):
    """Raised with a short, body-free reason that is safe to show to the caller."""


class RdProxyUnreachable(ConnectionError):
    """The Real-Debrid proxy did not answer; the request was not sent direct. The message holds no address."""

    def __init__(self) -> None:
        super().__init__(RD_PROXY_UNREACHABLE)


class RdProxyInvalid(ValueError):
    """The Real-Debrid proxy setting cannot be read; the request was not sent. The message holds no address
    (httpx's own error would quote it, host and user included)."""

    def __init__(self) -> None:
        super().__init__(RD_PROXY_INVALID)


def check_rd_proxy_url(proxy_url: str) -> None:
    """A proxy address without a scheme, with an unsupported one (socks4) or without a host is refused with
    the fixed message; the address itself is a secret and never enters an error text."""
    try:
        split = urlsplit(proxy_url)
        ok = split.scheme.lower() in RD_PROXY_SCHEMES and bool(split.hostname)
    except ValueError:
        ok = False
    if not ok:
        raise RdProxyInvalid()


def is_rd_host(host: str | None) -> bool:
    """A Real-Debrid host: real-debrid.com, rdeb.io, debrid.it or a subdomain of them."""
    name = (host or "").lower().rstrip(".")
    return any(name == s or name.endswith("." + s) for s in RD_HOST_SUFFIXES)


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UrlRejected("host could not be resolved") from exc
    return sorted({info[4][0] for info in infos})


def _embedded_v4(ip: ipaddress.IPv6Address) -> list[ipaddress.IPv4Address]:
    found = []
    if ip.ipv4_mapped:
        found.append(ip.ipv4_mapped)
    if ip in SIX_TO_FOUR:
        found.append(ipaddress.IPv4Address((int(ip) >> 80) & 0xFFFFFFFF))
    if ip in NAT64:
        found.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    if ip.teredo:
        found.append(ip.teredo[1])
    return found


def is_blocked_ip(ip: IPAddr) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if any(is_blocked_ip(v4) for v4 in _embedded_v4(ip)):
            return True
        if ip in ULA:
            return True
    elif ip in CGNAT:
        return True
    return (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


async def validate_url(
    url: httpx.URL,
    allow_hosts: Iterable[str] = (),
    resolver: Resolver = system_resolver,
) -> str:
    """Check one hop and return the IP the connection must be pinned to."""
    if url.scheme not in DEFAULT_PORTS:
        raise UrlRejected("url must be http(s)")
    host = url.host
    if not host:
        raise UrlRejected("url has no host")
    allowed = host.lower() in {h.lower() for h in allow_hosts}
    port = url.port or DEFAULT_PORTS[url.scheme]
    if not allowed and port != DEFAULT_PORTS[url.scheme]:
        raise UrlRejected("non-default ports are not allowed")
    try:
        literal = [str(ipaddress.ip_address(host))]
    except ValueError:
        literal = []
    addrs = literal or await resolver(host, port)
    if not addrs:
        raise UrlRejected("host could not be resolved")
    if not allowed:
        for addr in addrs:
            try:
                blocked = is_blocked_ip(ipaddress.ip_address(addr))
            except ValueError:
                blocked = True
            if blocked:
                raise UrlRejected("url points to a disallowed address")
    return addrs[0]


async def assert_not_private(url: str, *, resolver: Resolver = system_resolver) -> None:
    """A user-supplied provider base url must not point at a private, loopback, link-local, or
    otherwise internal address (SSRF). A literal host is checked directly; a hostname is resolved
    through `resolver`. Admins call `set` with the check skipped, so they may reach a LAN upstream.
    """
    parsed = httpx.URL(url)
    if parsed.scheme not in DEFAULT_PORTS:
        raise UrlRejected("the base url must be http(s)")
    host = parsed.host
    if not host:
        raise UrlRejected("the base url has no host")
    port = parsed.port or DEFAULT_PORTS[parsed.scheme]
    try:
        literal = [str(ipaddress.ip_address(host))]
    except ValueError:
        literal = []
    addrs = literal or await resolver(host, port)
    for addr in addrs:
        try:
            blocked = is_blocked_ip(ipaddress.ip_address(addr))
        except ValueError:
            blocked = True
        if blocked:
            raise UrlRejected("the base url points at a private or internal address")


def guarded_get(
    url: str,
    *,
    allow_hosts: Iterable[str],
    max_redirects: int,
    timeout_s: float,
    transport: httpx.AsyncBaseTransport | None = None,
    resolver: Resolver = system_resolver,
    headers: Mapping[str, str] | None = None,
    proxy_url: str | None = None,
) -> _GuardedGet:
    """Async context manager yielding a streaming response; every hop is validated and pinned.

    `headers` are sent on every hop; the pinned `Host` header always wins over them. With `proxy_url`,
    every hop except one to an allow-listed host goes through that proxy (the proxy resolves the host,
    so the hop is validated but not pinned) and a proxy that does not answer raises `RdProxyUnreachable`;
    it never falls back to a direct connection.
    """
    return _GuardedGet(
        url, allow_hosts, max_redirects, timeout_s, transport, resolver, headers, proxy_url
    )


class _GuardedGet:
    def __init__(
        self,
        url,
        allow_hosts,
        max_redirects,
        timeout_s,
        transport,
        resolver,
        headers=None,
        proxy_url=None,
    ):
        self.url = httpx.URL(url)
        self.headers = {k: v for k, v in (headers or {}).items() if k.lower() != "host"}
        self.allow_hosts = list(allow_hosts)
        self.max_redirects = max_redirects
        self.resolver = resolver
        if proxy_url:
            check_rd_proxy_url(proxy_url)
        self.client = httpx.AsyncClient(
            follow_redirects=False, timeout=timeout_s, transport=transport
        )
        self.rd_client = None
        if proxy_url:
            try:
                self.rd_client = httpx.AsyncClient(
                    follow_redirects=False, timeout=timeout_s, proxy=proxy_url
                )
            except ValueError:
                # httpx quotes the address in its own error, and the address is a secret
                raise RdProxyInvalid() from None
        self.resp: httpx.Response | None = None

    async def __aenter__(self) -> httpx.Response:
        try:
            return await self._open()
        except BaseException:
            await self._close_clients()
            raise

    async def _close_clients(self) -> None:
        await self.client.aclose()
        if self.rd_client is not None:
            await self.rd_client.aclose()

    def _through_proxy(self, host: str | None) -> bool:
        """With a proxy set every hop leaves through it: a Real-Debrid host, and the add-on's own host whose
        links redirect to Real-Debrid (it may pass the caller's address on to Real-Debrid). Only a host the
        caller allow-listed (a LAN media host, a test server) stays direct: it cannot be Real-Debrid."""
        name = (host or "").lower()
        return is_rd_host(name) or name not in {h.lower() for h in self.allow_hosts}

    async def _open(self) -> httpx.Response:
        url = self.url
        for _ in range(self.max_redirects + 1):
            ip = await validate_url(url, self.allow_hosts, self.resolver)
            if self.rd_client is not None and self._through_proxy(url.host):
                request = self.rd_client.build_request("GET", url, headers=self.headers)
                try:
                    resp = await self.rd_client.send(request, stream=True)
                except (httpx.ProxyError, httpx.ConnectError, httpx.ConnectTimeout):
                    raise RdProxyUnreachable() from None
            else:
                pinned = url.copy_with(host=ip)
                request = self.client.build_request(
                    "GET",
                    pinned,
                    headers={**self.headers, "Host": url.netloc.decode()},
                    extensions={"sni_hostname": url.host},
                )
                resp = await self.client.send(request, stream=True)
            if resp.is_redirect and resp.headers.get("location"):
                target = url.join(resp.headers["location"])
                await resp.aclose()
                url = target
                continue
            # the response carries the pinned IP url; callers that need the real final url (redirect
            # checks, the research page cache) read it from here
            resp.extensions["final_url"] = str(url)
            self.resp = resp
            return resp
        raise UrlRejected("too many redirects")

    async def __aexit__(self, *exc) -> None:
        if self.resp is not None:
            await self.resp.aclose()
        await self._close_clients()


class RequestTooLarge(ValueError):
    """The response body exceeded the allowed size."""


async def guarded_request(
    method: str,
    url: str,
    *,
    allow_hosts: Iterable[str],
    max_redirects: int,
    timeout_s: float,
    limit: int,
    transport: httpx.AsyncBaseTransport | None = None,
    resolver: Resolver = system_resolver,
    json_body: Any = None,
    query: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    """One validated request (GET or POST) and its body, capped at `limit` bytes.

    Every hop is validated and pinned like `guarded_get`; the body is read under `limit` so a large
    answer cannot exhaust memory. Returns `(status_code, body)`; a refused hop raises `UrlRejected`.
    """
    client = httpx.AsyncClient(follow_redirects=False, timeout=timeout_s, transport=transport)
    try:
        target = httpx.URL(url)
        if query:
            base = {key: value for key, value in httpx.QueryParams(target.query).multi_items()}
            target = target.copy_with(query=urlencode({**base, **query}).encode())
        for _ in range(max_redirects + 1):
            ip = await validate_url(target, allow_hosts, resolver)
            pinned = target.copy_with(host=ip)
            request = client.build_request(
                method,
                pinned,
                json=json_body,
                headers={"Host": target.netloc.decode()},
                extensions={"sni_hostname": target.host},
            )
            resp = await client.send(request)
            if resp.is_redirect and resp.headers.get("location"):
                target = target.join(resp.headers["location"])
                continue
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body.extend(chunk)
                if len(body) > limit:
                    raise RequestTooLarge("response was too large")
            return resp.status_code, bytes(body)
        raise UrlRejected("too many redirects")
    finally:
        await client.aclose()
