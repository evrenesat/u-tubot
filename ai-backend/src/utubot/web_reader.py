from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

from .config import ResearchConfig, UserConfig
from .urlguard import Resolver, UrlRejected, system_resolver, validate_url

Outcome = Literal["ok", "unavailable", "blocked", "failed"]

# two-label public suffixes: the registrable domain of `shop.example.co.uk` is `example.co.uk`
TWO_LABEL_SUFFIXES = frozenset(
    {"co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "co.jp", "co.nz", "com.br", "com.tr"}
)
FOREIGN_RETRIES = 1


@dataclass(frozen=True)
class ReaderResult:
    outcome: Outcome
    text: str = ""
    page_url: str = ""
    reason: str = ""


class BrowserDriver(Protocol):
    """The browser the reader drives: navigate to a URL, then take the snapshot of the current page.

    `snapshot` returns the page's URL as the browser reports it and the snapshot text.
    """

    async def navigate(self, url: str) -> None: ...

    async def snapshot(self) -> tuple[str, str]: ...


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
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in TWO_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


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
    cfg: ResearchConfig,
    driver: BrowserDriver,
    resolver: Resolver = system_resolver,
) -> ReaderResult:
    if not browser_allowed(user):
        return ReaderResult(
            "unavailable", reason="the research browser is not enabled for this user"
        )
    refusal = await url_refusal(url, resolver)
    if refusal:
        return ReaderResult("blocked", reason=refusal)
    host = _host(url)
    try:
        for _ in range(FOREIGN_RETRIES + 1):
            await driver.navigate(url)
            page_url, text = await driver.snapshot()
            refusal = await url_refusal(page_url, resolver)
            if refusal:
                return ReaderResult("blocked", reason=refusal)
            if not same_site(host, _host(page_url)):
                continue
            if len(text.encode("utf-8")) > cfg.browser_snapshot_max_bytes:
                return ReaderResult("failed", reason="the page snapshot is too large")
            return ReaderResult("ok", text=text, page_url=page_url)
    except (TimeoutError, httpx.HTTPError, OSError):
        return ReaderResult("failed", reason="the research browser did not answer")
    return ReaderResult("failed", reason="the browser showed another site")
