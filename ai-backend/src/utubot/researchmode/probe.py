"""The owner command behind `utubot research-probe "<query>"` (checkpoint 2 of the research mode
plan): one search and its top pages, printing hosts, sizes, times and cache state. It never prints
page text and never a full URL with a query string (plan 2.9); the second run of the same query is
answered entirely from the caches, which the cache state column shows."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from urllib.parse import urlsplit

from ..config import Config
from . import extract
from .fetch import PageFetcher
from .search import SearchService, rank
from .store import ResearchStore


def guard_probe() -> None:
    """The probe reaches the owner's search engine and the open web: the owner runs it by hand,
    never from tests, CI or an agent's verification runs (the owner rule for real services)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("research-probe reaches the web; never run it from tests")
    if os.environ.get("CI"):
        raise RuntimeError("research-probe reaches the web; never run it from CI")


async def probe(
    cfg: Config,
    store: ResearchStore,
    query: str,
    out: Callable[[str], None] = print,
    transport=None,
    resolver=None,
) -> bool:
    """Run one probe and print its report; `True` when the search ran. `transport`/`resolver` exist
    for the tests' fakes; the command leaves them `None` and the real network answers."""
    rc = cfg.researchmode
    injected: dict = {}
    if transport is not None:
        injected["transport"] = transport
    if resolver is not None:
        injected["resolver"] = resolver
    search = SearchService(cfg, store, **injected)
    if not rc.enabled:
        out("research mode is not enabled ([researchmode] enabled = false)")
        return False
    if not search.configured:
        out("search is not configured ([researchmode.search] url is empty)")
        return False
    fetcher = PageFetcher(cfg, store, **injected)
    started = time.monotonic()
    outcome = await search.search(query)
    search_s = time.monotonic() - started
    if outcome.failed:
        out(f"search {query!r}: failed (search is not available), {search_s:.1f}s")
        return False
    out(
        f"search {query!r}: {len(outcome.hits)} hits, {outcome.filtered} filtered by the lists,"
        f" cached={'yes' if outcome.cached else 'no'}, {search_s:.1f}s"
    )
    if not extract.INSTALLED:
        out("extraction is not installed: pages are not read (uv sync --extra research)")
    hits = rank([outcome], rc)[: rc.max_pages]
    pages_read = 0
    for hit in hits:
        page = await fetcher.fetch(hit.url)
        if page.read:
            pages_read += 1
        path = urlsplit(page.url).path
        bits = [f"page {page.host}{path}: {page.state}"]
        if page.reason:
            bits.append(page.reason)
        if page.status is not None:
            bits.append(f"status {page.status}")
        bits.append(f"{page.bytes} bytes")
        if page.read:
            bits.append(f"{len(page.text)} chars")
        bits.append(f"{page.elapsed_s:.1f}s")
        bits.append(f"cached={'yes' if page.cached else 'no'}")
        out(", ".join(bits))
    out(f"{pages_read} page(s) read of {len(hits)}")
    return True
