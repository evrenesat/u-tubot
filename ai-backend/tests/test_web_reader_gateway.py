"""The read-only research gateway driver (`GatewayReader`) against a fake gateway (no network).

Covers the `/page?url=` request, the `Page URL:` line, the 403 `host not allowed` outcome, server errors, the size cap,
the timeout, the driver choice in `WebReader.from_config`, and `read_page` over the gateway."""

from __future__ import annotations

import asyncio
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

from utubot.config import Config, ResearchConfig, UserConfig
from utubot.web_reader import GatewayReader, ReaderError, WebReader, read_page

GATEWAY = "http://gateway.example:8933"
PAGE = "https://news.example.org/story"
SNAPSHOT = f"Page URL: {PAGE}\nPage Title: The story\n- paragraph: The bridge opened in 1932."
PUBLIC = {"news.example.org": ["93.184.216.34"], "other.example.net": ["93.184.216.40"]}


async def resolver(host: str, port: int) -> list[str]:
    if host in PUBLIC:
        return PUBLIC[host]
    raise AssertionError(f"unexpected lookup of {host}")


class FakeGateway:
    def __init__(
        self, *, reply=None, status: int = 200, body: str | None = None, timeout: bool = False
    ):
        self.reply = reply
        self.status = status
        self.body = body
        self.timeout = timeout
        self.requests: list[httpx2.Request] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.timeout:
            raise httpx2.ReadTimeout("slow", request=request)
        if self.reply is not None:
            return self.reply(request)
        text = self.body if self.body is not None else SNAPSHOT
        return httpx2.Response(self.status, text=text)

    def reader(self, **cfg) -> GatewayReader:
        return GatewayReader(
            ResearchConfig(browser_gateway_url=GATEWAY, **cfg),
            GATEWAY,
            transport=httpx2.MockTransport(self.handle),
        )


async def test_page_is_read_through_the_gateway():
    gateway = FakeGateway()
    reader = gateway.reader()
    page_url, text = await reader.open_page(PAGE)
    assert page_url == PAGE
    assert text == SNAPSHOT
    request = gateway.requests[0]
    assert request.method == "GET"
    assert request.url.path == "/page"
    assert parse_qs(urlsplit(str(request.url)).query) == {"url": [PAGE]}
    assert "authorization" not in request.headers
    await reader.aclose()


async def test_trailing_slash_in_config_is_not_doubled():
    gateway = FakeGateway()
    reader = GatewayReader(
        ResearchConfig(), GATEWAY + "/", transport=httpx2.MockTransport(gateway.handle)
    )
    await reader.open_page(PAGE)
    assert gateway.requests[0].url.path == "/page"
    await reader.aclose()


async def test_host_not_allowed_is_its_own_outcome():
    gateway = FakeGateway(status=403, body="host not allowed: news.example.org")
    reader = gateway.reader()
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "not_allowed"
    await reader.aclose()


async def test_other_403_is_a_failed_read():
    gateway = FakeGateway(status=403, body="forbidden")
    reader = gateway.reader()
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "failed"
    await reader.aclose()


async def test_server_error_is_unavailable():
    gateway = FakeGateway(status=502, body="bad gateway")
    reader = gateway.reader()
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "unavailable"
    await reader.aclose()


async def test_answer_without_page_address_fails_closed():
    gateway = FakeGateway(body="- paragraph: no address here")
    reader = gateway.reader()
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "failed"
    await reader.aclose()


async def test_oversized_answer_is_refused():
    gateway = FakeGateway(body=f"Page URL: {PAGE}\n" + "x" * (400 * 1024))
    reader = gateway.reader()
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "failed"
    await reader.aclose()


async def test_timeout_is_its_own_outcome():
    gateway = FakeGateway(timeout=True)
    reader = gateway.reader()
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "timeout"
    await reader.aclose()


async def test_unreachable_gateway_is_unavailable():
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    reader = GatewayReader(ResearchConfig(), GATEWAY, transport=httpx2.MockTransport(down))
    with pytest.raises(ReaderError) as exc:
        await reader.open_page(PAGE)
    assert exc.value.outcome == "unavailable"
    await reader.aclose()


def test_from_config_picks_mcp_when_token_set(monkeypatch):
    cfg = Config()
    cfg.research.browser_mcp_url = "https://mcp.example/mcp"
    cfg.research.browser_gateway_url = GATEWAY
    monkeypatch.setenv("RESEARCH_MCP_TOKEN", "t")
    assert isinstance(WebReader.from_config(cfg), WebReader)


def test_from_config_picks_gateway_without_token(monkeypatch):
    cfg = Config()
    cfg.research.browser_gateway_url = GATEWAY
    monkeypatch.delenv("RESEARCH_MCP_TOKEN", raising=False)
    reader = WebReader.from_config(cfg)
    assert isinstance(reader, GatewayReader)
    assert reader._page_url == GATEWAY + "/page"


def test_from_config_is_unavailable_with_neither(monkeypatch):
    cfg = Config()
    monkeypatch.delenv("RESEARCH_MCP_TOKEN", raising=False)
    with pytest.raises(ReaderError) as exc:
        WebReader.from_config(cfg)
    assert exc.value.outcome == "unavailable"


def test_no_gateway_host_is_built_in():
    assert ResearchConfig().browser_gateway_url == ""


def run(
    url: str,
    driver,
    user: UserConfig | None = UserConfig(name="owner", admin=True, research_browser=True),
):
    return asyncio.run(read_page(url, user=user, driver=driver, resolver=resolver))


async def test_read_page_over_the_gateway_is_ok():
    gateway = FakeGateway()
    reader = gateway.reader()
    result = await read_page(
        PAGE, user=UserConfig(name="o", research_browser=True), driver=reader, resolver=resolver
    )
    assert result.outcome == "ok"
    assert result.page_url == PAGE
    await reader.aclose()


async def test_read_page_passes_not_allowed_through():
    gateway = FakeGateway(status=403, body="host not allowed")
    reader = gateway.reader()
    result = await read_page(
        PAGE, user=UserConfig(name="o", research_browser=True), driver=reader, resolver=resolver
    )
    assert result.outcome == "not_allowed"
    await reader.aclose()


async def test_gateway_redirect_to_another_site_is_checked_by_read_page():
    other = "Page URL: https://other.example.net/elsewhere\n- text"
    gateway = FakeGateway(body=other)
    reader = gateway.reader()
    result = await read_page(
        PAGE, user=UserConfig(name="o", research_browser=True), driver=reader, resolver=resolver
    )
    assert result.outcome == "login_required"
    await reader.aclose()
