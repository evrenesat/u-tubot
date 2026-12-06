"""Research mode search (plan 2.4): one SearXNG JSON request per query — `q`, `format=json`,
`safesearch=1`, the configured `language`, a timeout and a byte cap. At most one search is in flight
and `search_min_interval_s` stays between two searches; the trimmed answer is cached in
`research_searches`, with the count the lists dropped so a cached run reports it too. The deny and
allow lists are applied before ranking and counted. A failed search is a warning event and an empty
failed outcome; it is never cached. `[researchmode] enabled` is read here too: when it is off no
request is made. The SearXNG host is a configured service reached directly (`allow_hosts` names it,
so a LAN address works); it is not a fetch target."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..config import Config, ResearchModeConfig
from ..urlguard import RequestTooLarge, UrlRejected, guarded_get, system_resolver
from ..youtube import Clock
from .body import read_capped
from .store import ResearchStore
from .urls import canonical_url, fold_query, host_matches, settings_version

log = logging.getLogger("utubot.researchmode")

TITLE_MAX_CHARS = 200
SNIPPET_MAX_CHARS = 300


class SearchUnavailable(RuntimeError):
    """The search engine did not answer a usable JSON result list."""


@dataclass
class Hit:
    url: str  # canonical
    title: str
    snippet: str
    score: float

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""

    def to_dict(self) -> dict[str, Any]:
        return {"url": self.url, "title": self.title, "snippet": self.snippet, "score": self.score}

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> Hit:
        return cls(
            url=str(row.get("url", "")),
            title=str(row.get("title", "")),
            snippet=str(row.get("snippet", "")),
            score=float(row.get("score", 0.0) or 0.0),
        )


@dataclass
class SearchOutcome:
    query: str
    hits: list[Hit]
    # results dropped before ranking by the deny list or the allow list (counted, plan 2.4)
    filtered: int = 0
    cached: bool = False
    failed: bool = False
    # `[researchmode] enabled = false`: the switch stopped it, so this says nothing about the query
    disabled: bool = False


def _text(value: Any, limit: int) -> str:
    return str(value)[:limit] if value else ""


def _score(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


class SearchService:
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
        self._lock = asyncio.Lock()
        self._last: float | None = None

    @property
    def configured(self) -> bool:
        return bool(self.rc.search.url)

    async def search(self, query: str) -> SearchOutcome:
        rc = self.rc
        text = fold_query(query)[: rc.query_max_chars]
        if not text:
            return SearchOutcome(query="", hits=[], failed=True)
        if not rc.enabled:
            # the switch is the rollback of the whole feature: no request and nothing cached
            return SearchOutcome(query=text, hits=[], disabled=True)
        language = rc.search.language
        key = ResearchStore.search_key(text, language, settings_version(rc))
        ttl_s = rc.search_ttl_h * 3600
        if ttl_s:
            cached = self.store.get_search(key, ttl_s, self.clock.now())
            if cached is not None:
                rows, filtered = cached
                return SearchOutcome(
                    query=text,
                    hits=[Hit.from_dict(row) for row in rows],
                    filtered=filtered,
                    cached=True,
                )
        async with self._lock:
            if self._last is not None:
                wait = rc.search.min_interval_s - (self.clock.now() - self._last)
                if wait > 0:
                    await self.clock.sleep(wait)
            self._last = self.clock.now()
            try:
                hits, filtered = await self._request(text)
            except (
                SearchUnavailable,
                UrlRejected,
                RequestTooLarge,
                httpx.HTTPError,
                httpx.InvalidURL,
                OSError,
                ValueError,
            ) as exc:
                # a warning event: the host and the kind of failure, never the query or the URL
                log.warning("research search failed (%s): %s", host_of(rc), type(exc).__name__)
                return SearchOutcome(query=text, hits=[], failed=True)
        if ttl_s:
            self.store.put_search(
                key, language, [hit.to_dict() for hit in hits], filtered, self.clock.now()
            )
        return SearchOutcome(query=text, hits=hits, filtered=filtered)

    async def _request(self, query: str) -> tuple[list[Hit], int]:
        rc = self.rc
        params = {"q": query, "format": "json", "safesearch": "1"}
        if rc.search.language:
            params["language"] = rc.search.language
        url = httpx.URL(rc.search.url).copy_merge_params(params)
        async with guarded_get(
            str(url),
            allow_hosts=[url.host or ""],
            max_redirects=rc.search.max_redirects,
            timeout_s=rc.search.timeout_s,
            transport=self.transport,
            resolver=self.resolver,
        ) as resp:
            if resp.status_code != 200:
                raise SearchUnavailable(f"the search answered {resp.status_code}")
            body = await read_capped(resp.aiter_bytes(), rc.search.max_bytes)
        try:
            doc = json.loads(body)
        except ValueError as exc:
            raise SearchUnavailable("the search answer was not JSON") from exc
        results = doc.get("results") if isinstance(doc, dict) else None
        if not isinstance(results, list):
            raise SearchUnavailable("the search answer had no result list")
        deny = rc.urls.deny_hosts
        allow = rc.urls.allow_hosts
        hits: list[Hit] = []
        seen: set[str] = set()
        filtered = 0
        for item in results:
            if not isinstance(item, dict) or len(hits) >= rc.results_per_query:
                continue
            raw = item.get("url")
            canonical = canonical_url(raw) if isinstance(raw, str) else None
            if canonical is None or canonical in seen:
                continue
            host = urlsplit(canonical).hostname or ""
            if host_matches(host, deny) or (allow and not host_matches(host, allow)):
                filtered += 1
                continue
            seen.add(canonical)
            hits.append(
                Hit(
                    url=canonical,
                    title=_text(item.get("title"), TITLE_MAX_CHARS),
                    snippet=_text(item.get("content"), SNIPPET_MAX_CHARS),
                    score=_score(item.get("score")),
                )
            )
        return hits, filtered


def host_of(rc: ResearchModeConfig) -> str:
    return urlsplit(rc.search.url).hostname or ""


def rank(outcomes: list[SearchOutcome], rc: ResearchModeConfig) -> list[Hit]:
    """Merge the query answers of one search round and choose the pages (plan 2.1): grouped by canonical
    URL, ordered by the number of queries that returned it and then the SearXNG score; at most
    `max_pages_per_host` per host and `max_pages` in total. Every point getting its best result before
    any point gets a second one is the pipeline's job (checkpoint 3); it knows the points."""
    merged: dict[str, dict[str, Any]] = {}
    order = 0
    for outcome in outcomes:
        for hit in outcome.hits:
            entry = merged.get(hit.url)
            if entry is None:
                merged[hit.url] = {"hit": hit, "count": 1, "score": hit.score, "order": order}
                order += 1
            else:
                entry["count"] += 1
                entry["score"] = max(entry["score"], hit.score)
    ranked = sorted(merged.values(), key=lambda e: (-e["count"], -e["score"], e["order"]))
    per_host: dict[str, int] = {}
    chosen: list[Hit] = []
    for entry in ranked:
        if len(chosen) >= rc.max_pages:
            break
        host = entry["hit"].host
        if per_host.get(host, 0) >= rc.max_pages_per_host:
            continue
        per_host[host] = per_host.get(host, 0) + 1
        chosen.append(entry["hit"])
    return chosen
