"""The research browser reader: an MCP-over-HTTP client against a fake server (no network). Covers JSON and SSE answers,
the session header, one re-initialize when the session is gone, the lock wait, the per-read timeout, the token header,
and that only the two browser tools are ever sent."""

from __future__ import annotations

import asyncio
import json

import httpx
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
    """A Streamable HTTP MCP server: `sse` answers as text/event-stream; `expire_after` drops the session once, after N tool calls."""

    def __init__(self, *, sse: bool = False, expire_after: int | None = None):
        self.sse = sse
        self.expire_after = expire_after
        self.sessions = 0
        self.session: str | None = None
        self.calls: list[dict] = []
        self.headers: list[httpx.Headers] = []
        self.tool_calls = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append(body)
        self.headers.append(request.headers)
        method = body["method"]
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "initialize":
            self.sessions += 1
            self.session = f"{SESSION}-{self.sessions}"
            return self._answer(
                body["id"],
                {"protocolVersion": "2025-06-18", "capabilities": {}},
                extra={"Mcp-Session-Id": self.session},
            )
        if request.headers.get("Mcp-Session-Id") != self.session:
            return httpx.Response(404, text="session not found")
        self.tool_calls += 1
        if self.expire_after is not None and self.tool_calls == self.expire_after + 1:
            self.session = None
            return httpx.Response(404, text="session expired")
        name = body["params"]["name"]
        text = PAGE_NAVIGATED if name == "browser_navigate" else SNAPSHOT
        return self._answer(body["id"], {"content": [{"type": "text", "text": text}]})

    def _answer(self, request_id: int, result: dict, extra: dict | None = None) -> httpx.Response:
        message = {"jsonrpc": "2.0", "id": request_id, "result": result}
        headers = dict(extra or {})
        if self.sse:
            headers["Content-Type"] = "text/event-stream"
            return httpx.Response(
                200, text=f"event: message\ndata: {json.dumps(message)}\n\n", headers=headers
            )
        headers["Content-Type"] = "application/json"
        return httpx.Response(200, json=message, headers=headers)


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
    return WebReader(ResearchConfig(**base), URL, TOKEN, transport=httpx.MockTransport(fake.handle))


async def test_json_answers_read_a_page():
    fake = FakeMCP()
    reader = make_reader(fake)
    final_url, snapshot = await reader.read(PAGE)
    assert final_url == PAGE
    assert snapshot == SNAPSHOT
    methods = [c["method"] for c in fake.calls]
    assert methods == ["initialize", "notifications/initialized", "tools/call", "tools/call"]
    await reader.aclose()


async def test_sse_answers_read_a_page():
    fake = FakeMCP(sse=True)
    reader = make_reader(fake)
    final_url, snapshot = await reader.read(PAGE)
    assert final_url == PAGE
    assert "The bridge opened in 1932." in snapshot
    await reader.aclose()


async def test_session_header_on_every_call_after_initialize():
    fake = FakeMCP()
    reader = make_reader(fake)
    await reader.read(PAGE)
    assert "Mcp-Session-Id" not in fake.headers[0]
    for headers in fake.headers[1:]:
        assert headers["Mcp-Session-Id"] == f"{SESSION}-1"
    await reader.aclose()


async def test_token_header_on_every_request():
    fake = FakeMCP()
    reader = make_reader(fake)
    await reader.read(PAGE)
    for headers in fake.headers:
        assert headers["Authorization"] == f"Bearer {TOKEN}"
    await reader.aclose()


async def test_only_browser_navigate_and_snapshot_are_sent():
    fake = FakeMCP()
    reader = make_reader(fake)
    await reader.read(PAGE)
    tools = [c["params"] for c in fake.calls if c["method"] == "tools/call"]
    assert tools == [
        {"name": "browser_navigate", "arguments": {"url": PAGE}},
        {"name": "browser_snapshot", "arguments": {}},
    ]
    await reader.aclose()


async def test_lost_session_is_reinitialized_once():
    fake = FakeMCP(expire_after=2)
    reader = make_reader(fake)
    await reader.read(PAGE)
    assert fake.sessions == 1
    final_url, snapshot = await reader.read(PAGE)
    assert fake.sessions == 2
    assert snapshot == SNAPSHOT
    assert final_url == PAGE
    await reader.aclose()


async def test_session_lost_twice_is_a_failure():
    fake = FakeMCP()
    reader = make_reader(fake)

    def always_gone(request: httpx.Request) -> httpx.Response:
        if json.loads(request.content).get("method") == "tools/call":
            return httpx.Response(404, text="session not found")
        return fake.handle(request)

    reader._http = httpx.AsyncClient(transport=httpx.MockTransport(always_gone))
    with pytest.raises(ReaderError) as exc:
        await reader.read(PAGE)
    assert exc.value.outcome == "failed"
    assert fake.sessions == 2
    await reader.aclose()


async def test_refused_token_is_unavailable():
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="unauthorized")

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL), URL, TOKEN, transport=httpx.MockTransport(refuse)
    )
    with pytest.raises(ReaderError) as exc:
        await reader.read(PAGE)
    assert exc.value.outcome == "unavailable"
    assert TOKEN not in str(exc.value)
    await reader.aclose()


async def test_lock_wait_limit_gives_busy():
    fake = FakeMCP()
    reader = make_reader(fake, reader_wait_s=0.05)
    holder = web_reader._browser_lock()
    await holder.acquire()
    try:
        with pytest.raises(ReaderError) as exc:
            await reader.read(PAGE)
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
    waiting = asyncio.create_task(first.read(PAGE))
    await asyncio.sleep(0.01)
    with pytest.raises(ReaderError) as exc:
        await second.read(PAGE)
    assert exc.value.outcome == "busy"
    holder.release()
    final_url, _ = await waiting
    assert final_url == PAGE
    await first.aclose()
    await second.aclose()


async def test_read_timeout_gives_timeout_and_releases_lock():
    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200)

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL, reader_timeout_s=0.05),
        URL,
        TOKEN,
        transport=httpx.MockTransport(hang),
    )
    with pytest.raises(ReaderError) as exc:
        await reader.read(PAGE)
    assert exc.value.outcome == "timeout"
    assert not web_reader._browser_lock().locked()
    await reader.aclose()


async def test_unreachable_server_is_unavailable():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    reader = WebReader(
        ResearchConfig(browser_mcp_url=URL), URL, TOKEN, transport=httpx.MockTransport(down)
    )
    with pytest.raises(ReaderError) as exc:
        await reader.read(PAGE)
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
    assert reader._token == TOKEN and reader._url == URL


def test_reader_check_prints_url_outcome_and_snippet(monkeypatch, capsys):
    from utubot import cli

    fake = FakeMCP()
    real_init = WebReader.__init__

    def init(self, cfg, url, token, *, transport=None):
        real_init(self, cfg, url, token, transport=httpx.MockTransport(fake.handle))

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
