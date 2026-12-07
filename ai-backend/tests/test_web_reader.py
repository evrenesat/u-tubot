"""The research browser reader over the official MCP SDK, against a fake Streamable HTTP server (no network).

Covers the session handshake, JSON and SSE answers, the token header, only the two browser tools being sent, the fail
closed page address, the snapshot cap while reading, the lock wait and per-read timeout, and that the session ends."""

from __future__ import annotations

import asyncio
import json

import httpx2
import pytest

from utubot import web_reader
from utubot.config import Config, ResearchConfig
from utubot.web_reader import ReaderError, WebReader

URL = "https://mcp.example/mcp"
TOKEN = "test-token-123"
SESSION = "sess-1"
PAGE = "https://news.example/story"
PAGE_NAVIGATED = f"Page URL: {PAGE}\nPage Title: The story"
SNAPSHOT = f'Page URL: {PAGE}\nPage Title: The story\n- heading "The story"\n- paragraph: The bridge opened in 1932.'


class FakeMCP:
    """A Streamable HTTP MCP server. `sse` answers as text/event-stream; `expire_after` drops the session once after N
    tool calls; `snapshot` replaces the snapshot text."""

    def __init__(
        self, *, sse: bool = False, expire_after: int | None = None, snapshot: str = SNAPSHOT
    ) -> None:
        self.sse = sse
        self.expire_after = expire_after
        self.snapshot = snapshot
        self.sessions = 0
        self.session: str | None = None
        self.calls: list[dict] = []
        self.headers: list[httpx2.Headers] = []
        self.tool_calls = 0
        self.deleted = 0

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "DELETE":
            self.deleted += 1
            return httpx2.Response(200)
        if request.method == "GET":
            return httpx2.Response(405)
        body = json.loads(request.content)
        self.calls.append(body)
        self.headers.append(request.headers)
        method = body["method"]
        if method == "notifications/initialized":
            return httpx2.Response(202)
        if method == "tools/list":
            return self._answer(body["id"], {"tools": []})
        if method == "initialize":
            self.sessions += 1
            self.session = f"{SESSION}-{self.sessions}"
            return self._answer(
                body["id"],
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fake", "version": "1"},
                },
                extra={"Mcp-Session-Id": self.session},
            )
        if request.headers.get("Mcp-Session-Id") != self.session:
            return httpx2.Response(404, text="session not found")
        if method != "tools/call":
            return self._answer(body["id"], {})
        self.tool_calls += 1
        if self.expire_after is not None and self.tool_calls == self.expire_after + 1:
            self.session = None
            return httpx2.Response(404, text="session expired")
        name = body["params"]["name"]
        text = PAGE_NAVIGATED if name == "browser_navigate" else self.snapshot
        return self._answer(body["id"], {"content": [{"type": "text", "text": text}]})

    def _answer(self, request_id: int, result: dict, extra: dict | None = None) -> httpx2.Response:
        message = {"jsonrpc": "2.0", "id": request_id, "result": result}
        headers = dict(extra or {})
        if self.sse:
            headers["Content-Type"] = "text/event-stream"
            return httpx2.Response(
                200, text=f"event: message\ndata: {json.dumps(message)}\n\n", headers=headers
            )
        headers["Content-Type"] = "application/json"
        return httpx2.Response(200, json=message, headers=headers)


@pytest.fixture(autouse=True)
def fresh_gate():
    web_reader._gate["loop"] = None
    web_reader._gate["lock"] = None
    yield
    web_reader._gate["loop"] = None
    web_reader._gate["lock"] = None


def make_reader(fake: FakeMCP, **cfg) -> WebReader:
    base = {"browser_mcp_url": URL, "reader_wait_s": 1.0, "reader_timeout_s": 5.0}
    base.update(cfg)
    return WebReader(
        ResearchConfig(**base), URL, TOKEN, transport=httpx2.MockTransport(fake.handle)
    )


async def test_json_answers_read_a_page():
    fake = FakeMCP()
    reader = make_reader(fake)
    page_url, snapshot = await reader.open_page(PAGE)
    assert page_url == PAGE
    assert snapshot == SNAPSHOT
    methods = [c["method"] for c in fake.calls]
    assert methods[:2] == ["initialize", "notifications/initialized"]
    assert [m for m in methods if m == "tools/call"] == ["tools/call", "tools/call"]
    await reader.aclose()


async def test_sse_answers_read_a_page():
    fake = FakeMCP(sse=True)
    reader = make_reader(fake)
    page_url, snapshot = await reader.open_page(PAGE)
    assert page_url == PAGE
    assert "The bridge opened in 1932." in snapshot
    await reader.aclose()


async def test_session_header_on_every_call_after_initialize():
    fake = FakeMCP()
    reader = make_reader(fake)
    await reader.open_page(PAGE)
    assert "mcp-session-id" not in fake.headers[0]
    for headers in fake.headers[1:]:
        assert headers["Mcp-Session-Id"] == f"{SESSION}-1"
    await reader.aclose()


async def test_token_header_on_every_request():
    fake = FakeMCP()
    reader = make_reader(fake)
    await reader.open_page(PAGE)
    for headers in fake.headers:
        assert headers["Authorization"] == f"Bearer {TOKEN}"
    await reader.aclose()


async def test_only_browser_navigate_and_snapshot_are_sent():
    fake = FakeMCP()
    reader = make_reader(fake)
    await reader.open_page(PAGE)
    tools = [c["params"] for c in fake.calls if c["method"] == "tools/call"]
    assert tools == [
        {"name": "browser_navigate", "arguments": {"url": PAGE}},
        {"name": "browser_snapshot", "arguments": {}},
    ]
    await reader.aclose()


async def test_session_is_ended_when_the_read_finishes():
    fake = FakeMCP()
    reader = make_reader(fake)
    await reader.open_page(PAGE)
    assert fake.deleted == 1
    await reader.aclose()


async def test_lost_session_is_reopened_once_within_the_read():
    fake = FakeMCP(expire_after=2)
    reader = make_reader(fake)
    await reader.open_page(PAGE)
    assert fake.sessions == 1
    page_url, snapshot = await reader.open_page(PAGE)
    assert fake.sessions == 3
    assert snapshot == SNAPSHOT
    assert page_url == PAGE
    await reader.aclose()


async def test_session_lost_twice_is_a_failure():
    fake = FakeMCP()
    original = fake.handle

    def always_gone(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content) if request.content else {}
        if body.get("method") == "tools/call":
            return httpx2.Response(404, text="session not found")
        return original(request)

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL), URL, TOKEN, transport=httpx2.MockTransport(always_gone)
    )
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "failed"
    assert fake.sessions == 2
    await reader.aclose()


async def test_missing_page_address_is_a_failure_not_the_requested_url():
    fake = FakeMCP(snapshot="- heading 'no address here'")
    reader = make_reader(fake)
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "failed"
    await reader.aclose()


async def test_refused_token_is_unavailable():
    def refuse(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401, text="unauthorized")

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL), URL, TOKEN, transport=httpx2.MockTransport(refuse)
    )
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "unavailable"
    assert TOKEN not in str(exc.value)
    await reader.aclose()


async def test_tool_error_is_a_failure():
    fake = FakeMCP()
    original = fake.handle

    def tool_error(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content) if request.content else {}
        if body.get("method") == "tools/call":
            return httpx2.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {"content": [{"type": "text", "text": "no"}], "isError": True},
                },
                headers={"Content-Type": "application/json"},
            )
        return original(request)

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL), URL, TOKEN, transport=httpx2.MockTransport(tool_error)
    )
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "failed"
    await reader.aclose()


async def test_snapshot_larger_than_the_cap_is_refused_while_read():
    fake = FakeMCP(snapshot="x" * 200_000)
    reader = make_reader(fake, browser_snapshot_max_bytes=1024)
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "failed"
    assert "too large" in str(exc.value)
    await reader.aclose()


async def test_lock_wait_limit_gives_busy():
    fake = FakeMCP()
    reader = make_reader(fake, reader_wait_s=0.05)
    holder = web_reader._browser_lock()
    await holder.acquire()
    try:
        with pytest.raises(ReaderError) as exc:
            await reader.open_page(PAGE)
        assert exc.value.outcome == "busy"
        assert fake.calls == []
    finally:
        holder.release()
    await reader.aclose()


async def test_one_read_at_a_time():
    fake = FakeMCP()
    first = make_reader(fake, reader_wait_s=5.0)
    second = make_reader(fake, reader_wait_s=0.05)
    holder = web_reader._browser_lock()
    await holder.acquire()
    waiting = asyncio.create_task(first.open_page(PAGE))
    await asyncio.sleep(0.01)
    with pytest.raises(ReaderError) as exc:
        await second.open_page(PAGE)
    assert exc.value.outcome == "busy"
    holder.release()
    page_url, _ = await waiting
    assert page_url == PAGE
    await first.aclose()
    await second.aclose()


async def test_read_timeout_gives_timeout_and_releases_lock():
    async def hang(request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(10)
        return httpx2.Response(200)

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL, reader_timeout_s=0.05),
        URL,
        TOKEN,
        transport=httpx2.MockTransport(hang),
    )
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "timeout"
    assert not web_reader._browser_lock().locked()
    await reader.aclose()


async def test_unreachable_server_is_unavailable():
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL), URL, TOKEN, transport=httpx2.MockTransport(down)
    )
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "unavailable"
    await reader.aclose()


def test_from_config_needs_url_and_token(monkeypatch):
    cfg = Config()
    monkeypatch.delenv("RESEARCH_MCP_TOKEN", raising=False)
    with pytest.raises(ReaderError) as exc:
        WebReader.from_config(cfg)
    assert exc.value.outcome == "unavailable"
    cfg.research.browser_mcp_url = URL
    with pytest.raises(ReaderError):
        WebReader.from_config(cfg)
    monkeypatch.setenv("RESEARCH_MCP_TOKEN", TOKEN)
    reader = WebReader.from_config(cfg)
    assert reader._url == URL


def test_reader_check_prints_url_outcome_and_snippet(monkeypatch, capsys):
    from utubot import cli

    fake = FakeMCP()
    real_init = WebReader.__init__

    def init(self, cfg, url, token, *, transport=None):
        real_init(self, cfg, url, token, transport=httpx2.MockTransport(fake.handle))

    monkeypatch.setattr(WebReader, "__init__", init)
    monkeypatch.setenv("RESEARCH_MCP_TOKEN", TOKEN)
    monkeypatch.setattr(cli, "load_config", lambda path=None: _config_with_url())
    assert cli.main(["reader-check", PAGE]) == 0
    out = capsys.readouterr().out
    assert f"final url: {PAGE}" in out
    assert "outcome: ok" in out
    assert SNAPSHOT[:50] in out


def _config_with_url() -> Config:
    cfg = Config()
    cfg.research.browser_mcp_url = URL
    return cfg
