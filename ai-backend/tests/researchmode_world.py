"""The outside world of the research mode tests (checkpoint 2 of `ai/RESEARCH_MODE_PLAN.md`): a
SearXNG stand-in, pages, `robots.txt` and the DNS the conftest guard would refuse. Never the network:
every request goes through one `MockTransport`, routed by the `Host` header (the connection is pinned
to the resolved address, so the URL host of a request is never the real one), and the resolver
answers with a public address."""

from __future__ import annotations

from typing import Any

import httpx

from tests.fakes import FakeClock
from utubot.config import Config
from utubot.db import Database
from utubot.researchmode.fetch import PageFetcher
from utubot.researchmode.search import SearchService
from utubot.researchmode.store import ResearchStore

SEARX_HOST = "searx.example"
PUBLIC_IP = "93.184.216.34"
PRIVATE_IP = "10.0.0.8"

# three answers a SearXNG probe returned: two pages and a YouTube result the deny list drops
DEFAULT_RESULTS = [
    {
        "url": "https://news.example/story?a=1&utm_source=n",
        "title": "The story",
        "content": "About the bridge",
        "score": 10,
    },
    {"url": "https://wiki.example/bridge", "title": "Bridge wiki", "content": "More", "score": 5},
    {"url": "https://www.youtube.com/watch?v=abc123", "title": "A video", "score": 9},
]


def article_html(title: str = "Harbour bridge story", paragraphs: int = 12) -> str:
    """A fixture page with nav and script junk the extraction must drop."""
    body = "".join(
        f"<p>Sentence {i} of the article about the harbour bridge and its long history.</p>"
        for i in range(paragraphs)
    )
    return (
        f"<html><head><title>{title}</title>"
        '<meta property="article:published_time" content="2026-03-02T10:00:00"></head>'
        f"<body><nav>Menu junk</nav><article>{body}</article><script>alert(1)</script></body></html>"
    )


class ChunkStream(httpx.AsyncByteStream):
    """A response body that arrives in chunks and carries no content-length."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk


class World:
    def __init__(self, results: list[dict] | None = None) -> None:
        self.requests: list[str] = []  # "host+path" of every request, in order
        self.headers: dict[str, httpx.Headers] = {}
        self.queries: list[str] = []  # the q parameter of every search request
        self.search_params: list[httpx.QueryParams] = []
        # one answer per search request (a result list, or raw bytes); the last one repeats
        self.search_replies: list[Any] = [DEFAULT_RESULTS if results is None else results]
        self.search_code = 200
        self.pages: dict[str, dict] = {}  # "host+path" -> the answer
        self.robots: dict[str, str | None] = {}  # host -> body, or None when unreadable
        self.transport = httpx.MockTransport(self.handle)

    async def resolver(self, host: str, port: int) -> list[str]:
        return [PUBLIC_IP]

    def add_page(
        self,
        host_path: str,
        body: bytes | str,
        *,
        content_type: str = "text/html",
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.pages[host_path] = {
            "status": status,
            "content_type": content_type,
            "body": body,
            "headers": headers or {},
        }

    def add_stream(
        self, host_path: str, chunks: list[bytes], *, content_type: str = "text/html"
    ) -> None:
        self.pages[host_path] = {
            "status": 200,
            "content_type": content_type,
            "body": None,
            "chunks": chunks,
            "headers": {},
        }

    def add_redirect(self, host_path: str, location: str) -> None:
        self.pages[host_path] = {
            "status": 302,
            "content_type": "",
            "body": b"",
            "headers": {"location": location},
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        path = request.url.path
        key = f"{host}{path}"
        self.requests.append(key)
        self.headers[key] = request.headers
        if host == SEARX_HOST:
            self.queries.append(request.url.params.get("q", ""))
            self.search_params.append(request.url.params)
            if self.search_code != 200:
                return httpx.Response(self.search_code)
            replies = self.search_replies
            if not replies:
                return httpx.Response(503)
            reply = replies[0] if len(replies) <= 1 else replies.pop(0)
            if isinstance(reply, (bytes, bytearray)):
                return httpx.Response(200, content=bytes(reply))
            return httpx.Response(200, json={"results": reply})
        if path == "/robots.txt":
            if host not in self.robots:
                return httpx.Response(404)
            body = self.robots[host]
            if body is None:
                return httpx.Response(404)
            return httpx.Response(200, text=body, headers={"content-type": "text/plain"})
        page = self.pages.get(key)
        if page is None:
            return httpx.Response(404)
        headers = dict(page["headers"])
        if page["content_type"]:
            headers["content-type"] = page["content_type"]
        if page.get("chunks") is not None:
            # a streamed answer with no content-length: the cap must catch it while it reads
            return httpx.Response(
                page["status"],
                headers=headers,
                stream=ChunkStream(list(page["chunks"])),
            )
        return httpx.Response(page["status"], content=page["body"], headers=headers)

    def count(self, host_path: str) -> int:
        return self.requests.count(host_path)


def make_cfg() -> Config:
    """Research mode on, the pacing off (the pacing tests turn it back on), a configured SearXNG."""
    cfg = Config()
    cfg.researchmode.enabled = True
    cfg.researchmode.search.url = f"http://{SEARX_HOST}/search"
    cfg.researchmode.search.min_interval_s = 0.0
    cfg.researchmode.host_min_interval_s = 0.0
    return cfg


def make_store() -> ResearchStore:
    return ResearchStore(Database(":memory:"))


def services(world: World, cfg: Config | None = None, clock: FakeClock | None = None):
    """`(cfg, store, clock, search, fetcher)` wired to the world's fakes."""
    cfg = cfg or make_cfg()
    store = make_store()
    clock = clock or FakeClock()
    search = SearchService(cfg, store, clock, transport=world.transport, resolver=world.resolver)
    fetcher = PageFetcher(cfg, store, clock, transport=world.transport, resolver=world.resolver)
    return cfg, store, clock, search, fetcher
