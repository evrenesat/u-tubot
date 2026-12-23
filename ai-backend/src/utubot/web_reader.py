"""Research browser reader: the official MCP Python SDK over Streamable HTTP, and the safety checks around it.

`WebReader` opens a session with the Playwright MCP server and calls only `browser_navigate(url)` and
`browser_snapshot()`; the session ends on `aclose()`. One process-wide lock lets one browser task run at a time: a
caller waits `reader_wait_s` for its turn and a read is cut at `reader_timeout_s`. An answer larger than the snapshot
limit is refused while it is read. The bearer token comes from the environment variable named in `[research]`; it is
never logged or put in an exception.

`read_page` wraps the reader for one user: the owner-only gate, the URL check before the browser navigates, the same
check on the final URL, and a snapshot of another site discarded and retried once.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
from collections.abc import Iterator
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx
import httpx2
import publicsuffix2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from .config import Config, ResearchConfig, UserConfig
from .urlguard import Resolver, UrlRejected, system_resolver, validate_url

logger = logging.getLogger(__name__)

Outcome = Literal[
    "ok", "busy", "timeout", "unavailable", "unsafe", "login_required", "failed", "not_allowed"
]
NAVIGATE = "browser_navigate"
SNAPSHOT = "browser_snapshot"
PAGE_URL = re.compile(r"Page URL:\s*(\S+)")
ENVELOPE_BYTES = 64 * 1024
FOREIGN_RETRIES = 1
GATEWAY_TIMEOUT_S = 30.0

_gate: dict[str, Any] = {"loop": None, "lock": None}


def _browser_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    if _gate["loop"] is not loop:
        _gate["loop"] = loop
        _gate["lock"] = asyncio.Lock()
    return _gate["lock"]


class ReaderError(Exception):
    """A read that did not come back. `outcome` is `busy`, `timeout`, `unavailable` or `failed`."""

    def __init__(self, outcome: str, message: str) -> None:
        super().__init__(message)
        self.outcome = outcome


class _TooLarge(Exception):
    pass


class _SessionGone(Exception):
    pass


class _CappedTransport(httpx2.AsyncBaseTransport):
    """Reads each answer's body up to `limit` bytes while it arrives; a longer one raises instead of being buffered."""

    def __init__(self, inner: httpx2.AsyncBaseTransport, limit: int) -> None:
        self._inner = inner
        self.limit = limit
        self.overflowed = False
        self.status: int | None = None

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        response = await self._inner.handle_async_request(request)
        if self.status is None or response.status_code >= 400:
            self.status = response.status_code
        body = bytearray()
        try:
            async for chunk in response.stream:
                body.extend(chunk)
                if len(body) > self.limit:
                    self.overflowed = True
                    raise _TooLarge()
        finally:
            await response.stream.aclose()
        return httpx2.Response(
            response.status_code,
            headers=response.headers,
            content=bytes(body),
            request=request,
            extensions=response.extensions,
        )

    async def aclose(self) -> None:
        await self._inner.aclose()


def _leaves(exc: BaseException) -> Iterator[BaseException]:
    if isinstance(exc, BaseExceptionGroup):
        for sub in exc.exceptions:
            yield from _leaves(sub)
    else:
        yield exc


class WebReader:
    def __init__(
        self,
        cfg: ResearchConfig,
        url: str,
        token: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._cfg = cfg
        self._url = url
        self._limit = cfg.browser_snapshot_max_bytes + ENVELOPE_BYTES
        self._capped = _CappedTransport(transport or httpx2.AsyncHTTPTransport(), self._limit)
        self._http = httpx2.AsyncClient(
            transport=self._capped,
            headers={"Authorization": f"Bearer {token}"},
            timeout=cfg.reader_timeout_s,
        )

    @classmethod
    def from_config(
        cls, config: Config, *, transport: httpx2.AsyncBaseTransport | None = None
    ) -> WebReader | GatewayReader:
        cfg = config.research
        token = os.environ.get(cfg.browser_token_env) if cfg.browser_token_env else None
        if token and cfg.browser_mcp_url:
            return cls(cfg, cfg.browser_mcp_url, token, transport=transport)
        if cfg.browser_gateway_url:
            return GatewayReader(cfg, cfg.browser_gateway_url, transport=transport)
        if not cfg.browser_mcp_url:
            raise ReaderError("unavailable", "no research browser is configured")
        raise ReaderError("unavailable", "the research browser token is not set")

    async def aclose(self) -> None:
        await self._http.aclose()

    async def open_page(self, url: str) -> tuple[str, str]:
        """Open `url` in the shared browser and return (page URL, snapshot text). One MCP session per read."""
        try:
            await asyncio.wait_for(_browser_lock().acquire(), self._cfg.reader_wait_s)
        except TimeoutError:
            raise ReaderError("busy", "the research browser is busy with another read") from None
        try:
            async with asyncio.timeout(self._cfg.reader_timeout_s):
                return await self._open(url)
        except TimeoutError:
            raise ReaderError("timeout", "the research browser did not finish the read") from None
        finally:
            _browser_lock().release()

    async def _open(self, url: str) -> tuple[str, str]:
        for attempt in range(2):
            try:
                return await self._navigate_and_snapshot(url)
            except _SessionGone:
                if attempt:
                    raise ReaderError(
                        "failed", "the research browser session was lost twice"
                    ) from None
        raise ReaderError("failed", "the research browser session was lost twice")

    async def _navigate_and_snapshot(self, url: str) -> tuple[str, str]:
        self._capped.status = None
        self._capped.overflowed = False
        failure: Exception | None = None
        snapshot = ""
        try:
            async with AsyncExitStack() as stack:
                read, write = await stack.enter_async_context(
                    streamable_http_client(
                        self._url, http_client=self._http, max_sse_event_size=self._limit
                    )
                )
                session = await stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                await self._call(session, NAVIGATE, {"url": url})
                snapshot = await self._call(session, SNAPSHOT, {})
        except ReaderError as exc:
            failure = exc
        except Exception as exc:
            failure = self._failure(exc)
        if failure is not None:
            raise failure
        if self._capped.overflowed:
            raise ReaderError("failed", "the page snapshot is too large")
        found = PAGE_URL.search(snapshot)
        if found is None:
            raise ReaderError("failed", "the research browser gave no page address")
        return found.group(1), snapshot

    async def _call(self, session: ClientSession, name: str, arguments: dict[str, Any]) -> str:
        result = await session.call_tool(name, arguments)
        if result.is_error:
            raise ReaderError("failed", "the research browser could not run the step")
        return "\n".join(block.text for block in result.content if isinstance(block, TextContent))

    def _failure(self, exc: BaseException) -> Exception:
        status = self._capped.status
        if self._capped.overflowed:
            return ReaderError("failed", "the page snapshot is too large")
        if status in (401, 403):
            return ReaderError("unavailable", "the research browser refused the token")
        if status == 404:
            return _SessionGone()
        if any(isinstance(leaf, (httpx2.HTTPError, OSError)) for leaf in _leaves(exc)):
            return ReaderError("unavailable", "the research browser did not answer")
        return ReaderError("failed", "the research browser returned an error")


class GatewayReader:
    """The read-only research gateway: `GET {browser_gateway_url}/page?url=...` returns the page text with a
    `Page URL:` line. It checks only the requested host, so the caller checks the final address and the site."""

    def __init__(
        self,
        cfg: ResearchConfig,
        base_url: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._limit = cfg.browser_snapshot_max_bytes + ENVELOPE_BYTES
        self._page_url = base_url.rstrip("/") + "/page"
        self._http = httpx2.AsyncClient(transport=transport, timeout=GATEWAY_TIMEOUT_S)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def open_page(self, url: str) -> tuple[str, str]:
        try:
            async with self._http.stream("GET", self._page_url, params={"url": url}) as response:
                status = response.status_code
                body = await _capped_body(response, self._limit)
        except _TooLarge:
            raise ReaderError("failed", "the page snapshot is too large") from None
        except httpx2.TimeoutException:
            raise ReaderError(
                "timeout", "the research browser gateway did not answer in time"
            ) from None
        except (httpx2.HTTPError, OSError):
            raise ReaderError(
                "unavailable", "the research browser gateway did not answer"
            ) from None
        text = body.decode("utf-8", errors="replace")
        if status == 403 and "host not allowed" in text.lower():
            raise ReaderError(
                "not_allowed", "the research browser gateway does not allow this host"
            )
        if status >= 500:
            raise ReaderError("unavailable", "the research browser gateway failed")
        if status >= 400:
            raise ReaderError("failed", "the research browser gateway refused the read")
        found = PAGE_URL.search(text)
        if found is None:
            raise ReaderError("failed", "the research browser gateway gave no page address")
        return found.group(1), text


async def _capped_body(response: httpx2.Response, limit: int) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk)
        if len(body) > limit:
            raise _TooLarge()
    return bytes(body)


class BrowserDriver(Protocol):
    """The browser `read_page` drives: open a URL, return the page URL the browser reports and the snapshot text."""

    async def open_page(self, url: str) -> tuple[str, str]: ...


@dataclass(frozen=True)
class ReaderResult:
    outcome: Outcome
    text: str = ""
    page_url: str = ""
    reason: str = ""


def browser_allowed(user: UserConfig | None) -> bool:
    """Only users with `research_browser = true` may read through the browser (their signed-in sessions)."""
    return user is not None and user.research_browser


def registrable_domain(host: str) -> str:
    host = host.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    return publicsuffix2.get_sld(host) or host


def same_site(host: str, other: str) -> bool:
    if not host or not other:
        return False
    return registrable_domain(host) == registrable_domain(other)


async def url_refusal(url: str, resolver: Resolver = system_resolver) -> str | None:
    """Why a URL may not be read (http(s) only, public addresses only), or None when it may."""
    try:
        await validate_url(httpx.URL(url), (), resolver)
    except UrlRejected as exc:
        return str(exc)
    except httpx.InvalidURL:
        return "url is not valid"
    return None


def _host(url: str) -> str:
    try:
        return httpx.URL(url).host or ""
    except httpx.InvalidURL:
        return ""


async def read_page(
    url: str,
    *,
    user: UserConfig | None,
    driver: BrowserDriver,
    resolver: Resolver = system_resolver,
) -> ReaderResult:
    if not browser_allowed(user):
        return ReaderResult(
            "unavailable", reason="the research browser is not enabled for this user"
        )
    refusal = await url_refusal(url, resolver)
    if refusal:
        return ReaderResult("unsafe", reason=refusal)
    host = _host(url)
    try:
        for _ in range(FOREIGN_RETRIES + 1):
            page_url, text = await driver.open_page(url)
            refusal = await url_refusal(page_url, resolver)
            if refusal:
                return ReaderResult("unsafe", reason=refusal)
            if not same_site(host, _host(page_url)):
                continue
            return ReaderResult("ok", text=text, page_url=page_url)
    except ReaderError as exc:
        return ReaderResult(exc.outcome, reason=str(exc))
    return ReaderResult("login_required", reason="the browser stayed on another site (sign-in)")
