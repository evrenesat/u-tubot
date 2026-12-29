"""Every external dependency this server names, with a health probe for each. Nothing here
carries a key, a token or a url: an entry shows the host only (`hostname[:port]`), and a probe
sends no credentials and follows no redirect."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

from .config import ASR_KIND_OPENAI, Config
from .youtube import YoutubeGate

STATE_UP = "up"
STATE_DOWN = "down"
DETAIL_TIMEOUT = "timed out"
DETAIL_REFUSED = "refused"
DETAIL_ERROR = "error"
YOUTUBE_ID = "youtube"
YOUTUBE_LABEL = "YouTube"
YOUTUBE_DETAIL = "no probe, circuit breaker state"
MODELS_PATH = "/models"
SERVER_ERROR_FLOOR = 500


def host_of(url: str) -> str:
    """`hostname[:port]` of a url: no scheme, no userinfo, no path, no query; an IPv6 host is
    bracketed. A malformed address (an unmatched `[`, a bad port) names no host: `""`."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return ""
    if ":" in host:
        host = f"[{host}]"
    return f"{host}:{port}" if host and port else host


def origin_of(url: str) -> str:
    """`scheme://host[:port]/` of a url (an IPv6 host stays bracketed), or empty when it names no
    host."""
    host = host_of(url)
    if not host:
        return ""
    try:
        scheme = urlsplit(url).scheme
    except ValueError:
        return ""
    return f"{scheme}://{host}/"


def targets(cfg: Config) -> list[dict[str, str]]:
    """Every dependency the config names as `{id, group, label, url}`; one that names no host is
    skipped (an empty key is no dependency)."""
    found: list[dict[str, str]] = []

    def add(id_: str, group: str, label: str, url: str) -> None:
        url = url.strip()
        if host_of(url):
            found.append({"id": id_, "group": group, "label": label, "url": url})

    for name, provider in cfg.llm.providers.items():
        add(f"llm:{name}", "models", name, provider.base_url.rstrip("/") + MODELS_PATH)
    for engine in cfg.captions.engines():
        if engine.kind == ASR_KIND_OPENAI:
            add(f"asr:{engine.name}", "speech", engine.name, origin_of(engine.url))
    research = cfg.research
    add("research:search", "research", "Search", research.search_url)
    add("research:browser", "research", "Browser", research.browser_mcp_url)
    add("research:gateway", "research", "Gateway", research.browser_gateway_url)
    add("research:tts", "research", "Text to speech", research.tts_url)
    for index, url in enumerate(cfg.films.source_urls()):
        add(f"films:subtitles:{index}", "films", f"Subtitles {index + 1}", url)
    add("films:meta", "films", "Metadata", cfg.films.meta_url)
    add("films:ratings", "films", "Ratings", origin_of(cfg.films.ratings.url))
    add("films:stremio", "films", "Stremio", origin_of(cfg.films.stremio.datastore_url))
    add("app:forge", "app", "Forgejo", origin_of(cfg.app.forgejo_url))
    return found


class ServicesStatus:
    """The health of every external dependency (cached); `snapshot` probes them all at once."""

    def __init__(
        self,
        cfg: Config,
        gate: YoutubeGate,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.cfg, self.gate, self._transport, self._clock = cfg, gate, transport, clock
        self._cache: dict[str, Any] | None = None
        self._cached_at = 0.0

    async def snapshot(self, refresh: bool = False) -> dict[str, Any]:
        now = self._clock()
        if (
            self._cache is not None
            and not refresh
            and now - self._cached_at < self.cfg.services.cache_ttl_s
        ):
            return self._cache
        found = targets(self.cfg)
        async with httpx.AsyncClient(
            timeout=self.cfg.services.timeout_s,
            transport=self._transport,
            follow_redirects=False,
        ) as client:
            services = list(await asyncio.gather(*(self._probe(client, t, now) for t in found)))
        services.append(self._youtube(now))
        self._cache, self._cached_at = {"checked_at": now, "services": services}, now
        return self._cache

    async def _probe(
        self, client: httpx.AsyncClient, target: dict[str, str], checked_at: float
    ) -> dict[str, Any]:
        started = self._clock()
        try:
            async with client.stream("GET", target["url"]) as response:
                status = response.status_code
                # only the status counts; the body is read up to the cap and dropped
                async for _ in response.aiter_bytes(self.cfg.services.max_bytes):
                    break
        except httpx.TimeoutException:
            return self._row(target, STATE_DOWN, DETAIL_TIMEOUT, None, checked_at)
        except httpx.ConnectError:
            return self._row(target, STATE_DOWN, DETAIL_REFUSED, None, checked_at)
        except Exception:  # a malformed address or any other failure: still one down service
            return self._row(target, STATE_DOWN, DETAIL_ERROR, None, checked_at)
        latency_ms = int((self._clock() - started) * 1000)
        detail = f"HTTP {status}"
        if status >= SERVER_ERROR_FLOOR:
            return self._row(target, STATE_DOWN, detail, latency_ms, checked_at)
        return self._row(target, STATE_UP, detail, latency_ms, checked_at)

    def _row(
        self,
        target: dict[str, str],
        state: str,
        detail: str,
        latency_ms: int | None,
        checked_at: float,
    ) -> dict[str, Any]:
        return {
            "id": target["id"],
            "group": target["group"],
            "label": target["label"],
            "host": host_of(target["url"]),
            "state": state,
            "detail": detail,
            "latency_ms": latency_ms,
            "checked_at": checked_at,
        }

    def _youtube(self, checked_at: float) -> dict[str, Any]:
        return {
            "id": YOUTUBE_ID,
            "group": "youtube",
            "label": YOUTUBE_LABEL,
            "host": "",
            "state": STATE_UP if self.gate.healthy() else STATE_DOWN,
            "detail": YOUTUBE_DETAIL,
            "latency_ms": None,
            "checked_at": checked_at,
        }
