"""Research mode fetch (plan 2.4): plain guarded page reads — public addresses only, default ports, a
pinned connection, `max_redirects`, a streamed read cut at `page_max_bytes`, and the content types
`text/html`, `application/xhtml+xml` and `text/plain` only (PDF and others are skipped and listed as
"not read"). The deny and allow lists are checked on the URL asked for *and* on the final URL, so a
redirect to a host outside them is skipped before its body is read. `[researchmode] enabled` is read
here too: when it is off nothing is fetched and nothing is cached. The user agent names the backend;
there are no cookies and no referrer (each fetch is a fresh client). One request per host at a time
and `host_min_interval_s` between their starts.
`robots.txt` is fetched once per host through the same guard, cached for `robots_ttl_h` and honoured
for plain fetches (`urllib.robotparser`); a host whose `robots.txt` cannot be read is treated as
allowed. A `robots.txt` denial, a page under `min_text_chars` extracted characters, a 401/403/429 or a
redirect to a login path counts as "refused" — the only kind of page the browser fallback (2.5, checkpoint 5)
may offer, so a denied page is never dropped silently.
Read pages are cached `page_ttl_d` days, refused, skipped and failed ones `page_fail_ttl_h` hours
(the fail cache, 2.6); no raw HTML is kept, only the folded extracted text cut at `page_store_chars`."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .. import __version__
from ..config import Config, ResearchModeConfig
from ..urlguard import RequestTooLarge, UrlRejected, guarded_get, system_resolver
from ..youtube import Clock
from .body import read_capped
from .extract import NotInstalled, PageText, extract, fold
from .store import ResearchStore
from .urls import canonical_url, host_matches

log = logging.getLogger("utubot.researchmode")

READ, REFUSED, SKIPPED, FAILED = "read", "refused", "skipped", "failed"
VIA_PLAIN = "plain"
TEXT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
USER_AGENT_TOKEN = "u-tubot-research"
USER_AGENT = f"{USER_AGENT_TOKEN}/{__version__}"
ACCEPT = "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8"
ROBOTS_ACCEPT = "text/plain,*/*;q=0.9"
REFUSAL_STATUSES = (401, 403, 429)
# a path segment of a final URL that marks a sign-in wall: the page was not read, it asked for a login.
# Exact segments, plus the sign-in words as prefixes ("loginpage", "signin2"); "author" is no login.
LOGIN_SEGMENTS = frozenset(
    {
        "login",
        "signin",
        "sign-in",
        "sign_in",
        "auth",
        "sso",
        "oauth",
        "account",
        "accounts",
        "connect",
    }
)
LOGIN_PREFIXES = ("login", "signin", "sign-in", "sign_in")
SECONDS_PER_DAY = 86400
# hosts the pacing table keeps; past it the idle ones are dropped (an internal bound, not a tunable)
PACING_HOSTS_MAX = 256


@dataclass
class PageOutcome:
    url: str  # the canonical URL asked for
    final_url: str = ""
    status: int | None = None
    state: str = FAILED
    reason: str = ""
    via: str = VIA_PLAIN
    title: str | None = None
    date: str | None = None
    image: str | None = None
    text: str = ""
    text_sha256: str | None = None
    bytes: int = 0
    cached: bool = False
    elapsed_s: float = 0.0
    # `[researchmode] enabled = false`: the switch stopped it, so this says nothing about the page
    disabled: bool = False

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""

    @property
    def read(self) -> bool:
        return self.state == READ

    def to_row(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "final_url": self.final_url,
            "status": self.status,
            "state": self.state,
            "reason": self.reason,
            "via": self.via,
            "title": self.title,
            "date": self.date,
            "image": self.image,
            "text": self.text,
            "text_sha256": self.text_sha256,
            "bytes": self.bytes,
        }

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> PageOutcome:
        return cls(
            url=str(row.get("url", "")),
            final_url=str(row.get("final_url") or ""),
            status=row.get("status"),
            state=str(row.get("state") or FAILED),
            reason=str(row.get("reason") or ""),
            via=str(row.get("via") or VIA_PLAIN),
            title=row.get("title"),
            date=row.get("date"),
            image=row.get("image"),
            text=str(row.get("text") or ""),
            text_sha256=row.get("text_sha256"),
            bytes=int(row.get("bytes") or 0),
        )


def list_skip(host: str, rc: ResearchModeConfig) -> str:
    """The reason a host must not be fetched (`""` when it may): the deny list first, then the allow
    list when it is filled (plan 2.4). Checked on the URL asked for *and* on the final URL of a
    redirect, so a host that answers `302` to a denied one cannot get its page read."""
    host = (host or "").lower().rstrip(".")
    if host_matches(host, rc.urls.deny_hosts):
        return "denied by list"
    if rc.urls.allow_hosts and not host_matches(host, rc.urls.allow_hosts):
        return "not in the allow list"
    return ""


def is_login_path(url: str) -> bool:
    """True when a path segment of the URL is a sign-in marker (the plan's "redirects to a login path")."""
    segments = [s for s in urlsplit(url).path.lower().split("/") if s]
    return any(
        segment in LOGIN_SEGMENTS or segment.startswith(LOGIN_PREFIXES) for segment in segments
    )


class PageFetcher:
    def __init__(
        self,
        cfg: Config,
        store: ResearchStore,
        clock: Clock | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver=system_resolver,
    ) -> None:
        self.cfg = cfg
        self.rc = cfg.researchmode
        self.store = store
        self.clock = clock or Clock()
        self.transport = transport
        self.resolver = resolver
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}

    async def fetch(self, url: str) -> PageOutcome:
        started = self.clock.now()
        if not self.rc.enabled:
            # the switch is the rollback of the whole feature: nothing is read and nothing is cached
            return PageOutcome(url=url, state=SKIPPED, reason="not enabled", disabled=True)
        canonical = canonical_url(url)
        if canonical is None:
            return PageOutcome(url=url, state=FAILED, reason="not a web url")
        key = ResearchStore.page_key(canonical)
        row = self.store.get_page(
            key,
            self.clock.now(),
            read_ttl_s=self.rc.page_ttl_d * SECONDS_PER_DAY,
            fail_ttl_s=self.rc.page_fail_ttl_h * 3600,
        )
        if row is not None:
            outcome = PageOutcome.from_row(row)
            outcome.cached = True
            outcome.elapsed_s = self.clock.now() - started
            return outcome
        outcome = await self._fetch(canonical)
        outcome.elapsed_s = self.clock.now() - started
        if not outcome.disabled and outcome.reason != "not installed":
            # a missing extra and a disabled feature are server states, not page states: never cached
            self.store.put_page(key, outcome.to_row(), self.clock.now())
        return outcome

    async def _fetch(self, canonical: str) -> PageOutcome:
        rc = self.rc
        host = urlsplit(canonical).hostname or ""
        reason = list_skip(host, rc)
        if reason:
            return PageOutcome(url=canonical, state=SKIPPED, reason=reason)
        if not await self._robots_allowed(canonical, host):
            return PageOutcome(url=canonical, state=REFUSED, reason="denied by robots")
        try:
            async with self._paced(host):
                return await self._read(canonical)
        except UrlRejected:
            return PageOutcome(url=canonical, state=FAILED, reason="url refused")
        except RequestTooLarge:
            return PageOutcome(url=canonical, state=SKIPPED, reason="too large")
        except NotInstalled:
            return PageOutcome(url=canonical, state=FAILED, reason="not installed")
        except (httpx.HTTPError, OSError):
            return PageOutcome(url=canonical, state=FAILED, reason="network")

    async def _read(self, canonical: str) -> PageOutcome:
        rc = self.rc
        async with guarded_get(
            canonical,
            allow_hosts=[],
            max_redirects=rc.page_max_redirects,
            timeout_s=rc.fetch_timeout_s,
            transport=self.transport,
            resolver=self.resolver,
            headers={"User-Agent": USER_AGENT, "Accept": ACCEPT},
        ) as resp:
            status = resp.status_code
            final_url = str(resp.extensions.get("final_url") or canonical)
            # the lists are checked again on where the response really came from: a host outside them
            # must not have its page read, extracted or stored, whatever it answered
            redirected = list_skip(urlsplit(final_url).hostname or "", rc)
            if redirected:
                return _outcome(canonical, final_url, status, SKIPPED, redirected)
            if status in REFUSAL_STATUSES:
                return _outcome(canonical, final_url, status, REFUSED, "refused")
            if status != 200:
                return _outcome(canonical, final_url, status, FAILED, f"status {status}")
            if is_login_path(final_url) and not is_login_path(canonical):
                return _outcome(canonical, final_url, status, REFUSED, "login redirect")
            declared = resp.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > rc.page_max_bytes:
                return _outcome(
                    canonical, final_url, status, SKIPPED, "too large", bytes=int(declared)
                )
            content_type = resp.headers.get("content-type", "").lower()
            if content_type.split(";")[0].strip() not in TEXT_TYPES:
                return _outcome(canonical, final_url, status, SKIPPED, "not text")
            plain = content_type.split(";")[0].strip() == "text/plain"
            body = await read_capped(resp.aiter_bytes(), rc.page_max_bytes)
        if plain:
            # a plain-text answer has no markup to extract from: the folded body is the text
            page = PageText(None, None, fold(body.decode("utf-8", errors="replace")))
        else:
            page = extract(body.decode("utf-8", errors="replace"), canonical)
        if len(page.text) < rc.min_text_chars:
            return _outcome(
                canonical,
                final_url,
                status,
                REFUSED,
                "short text",
                title=page.title,
                date=page.date,
                bytes=len(body),
            )
        text = page.text[: rc.page_store_chars]
        return PageOutcome(
            url=canonical,
            final_url=final_url,
            status=status,
            state=READ,
            title=page.title,
            date=page.date,
            image=page.image,
            text=text,
            text_sha256=hashlib.sha256(text.encode()).hexdigest(),
            bytes=len(body),
        )

    async def _robots_allowed(self, canonical: str, host: str) -> bool:
        """`robots.txt` once per host, cached for `robots_ttl_h`; a host whose `robots.txt` cannot be
        read is treated as allowed (plan 2.4)."""
        ttl_s = self.rc.robots_ttl_h * 3600
        body = self.store.get_robots(host, ttl_s, self.clock.now()) if ttl_s else None
        if body is None:
            body = await self._fetch_robots(canonical, host)
            if ttl_s:
                self.store.put_robots(host, body, self.clock.now())
        if not body:
            return True
        parser = RobotFileParser()
        parser.parse(body.splitlines())
        return parser.can_fetch(USER_AGENT_TOKEN, canonical)

    async def _fetch_robots(self, canonical: str, host: str) -> str:
        rc = self.rc
        target = f"{urlsplit(canonical).scheme}://{host}/robots.txt"
        try:
            async with self._paced(host):
                async with guarded_get(
                    target,
                    allow_hosts=[],
                    max_redirects=rc.page_max_redirects,
                    timeout_s=rc.fetch_timeout_s,
                    transport=self.transport,
                    resolver=self.resolver,
                    headers={"User-Agent": USER_AGENT, "Accept": ROBOTS_ACCEPT},
                ) as resp:
                    if resp.status_code != 200:
                        return ""
                    body = await read_capped(resp.aiter_bytes(), rc.page_max_bytes)
        except (UrlRejected, RequestTooLarge, httpx.HTTPError, OSError):
            return ""
        return body.decode("utf-8", errors="replace")

    @asynccontextmanager
    async def _paced(self, host: str):
        """One request per host at a time and `host_min_interval_s` between their starts (plan 2.4)."""
        self._forget_idle_hosts()
        async with self._locks.setdefault(host, asyncio.Lock()):
            last = self._last.get(host)
            if last is not None:
                wait = self.rc.host_min_interval_s - (self.clock.now() - last)
                if wait > 0:
                    await self.clock.sleep(wait)
            self._last[host] = self.clock.now()
            yield

    def _forget_idle_hosts(self) -> None:
        """The pacing table holds one lock and one timestamp per host seen: past `PACING_HOSTS_MAX`
        hosts the idle ones (no request in flight, so their lock is free to be replaced) are dropped,
        and the table cannot grow for the life of the process."""
        if len(self._locks) < PACING_HOSTS_MAX:
            return
        for host, _lock in [item for item in self._locks.items() if not item[1].locked()]:
            del self._locks[host]
            self._last.pop(host, None)


def _outcome(
    canonical: str,
    final_url: str,
    status: int,
    state: str,
    reason: str,
    *,
    title: str | None = None,
    date: str | None = None,
    bytes: int = 0,
) -> PageOutcome:
    return PageOutcome(
        url=canonical,
        final_url=final_url,
        status=status,
        state=state,
        reason=reason,
        title=title,
        date=date,
        bytes=bytes,
    )
