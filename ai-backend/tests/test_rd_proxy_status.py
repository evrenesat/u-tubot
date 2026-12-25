"""The admin status says whether the server's Real-Debrid proxy is off, invalid, reachable or unreachable, and never shows it."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from tests.conftest import OTHER_TOKEN
from tests.test_rd_proxy import closed_port_url
from utubot.config import WatchedCutsConfig
from utubot.rdproxy_status import rd_proxy_status

PROXY_ENV = "UTUBOT_RD_PROXY_URL"


@pytest.fixture
def watched(monkeypatch) -> WatchedCutsConfig:
    monkeypatch.delenv(PROXY_ENV, raising=False)
    return WatchedCutsConfig()


async def test_status_is_off_when_the_variable_is_unset(watched):
    assert await rd_proxy_status(watched) == {"state": "off"}


async def test_status_is_reachable_when_the_proxy_listens(watched, monkeypatch):
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setenv(PROXY_ENV, f"http://127.0.0.1:{port}")
    try:
        assert await rd_proxy_status(watched) == {"state": "reachable"}
    finally:
        server.close()
        await server.wait_closed()


async def test_status_is_unreachable_when_the_port_is_closed(watched, monkeypatch):
    monkeypatch.setenv(PROXY_ENV, closed_port_url())
    assert await rd_proxy_status(watched) == {"state": "unreachable"}


async def test_status_is_unreachable_when_the_probe_times_out(watched, monkeypatch):
    async def hangs(host, port):
        await asyncio.sleep(30)

    monkeypatch.setattr(asyncio, "open_connection", hangs)
    monkeypatch.setenv(PROXY_ENV, "socks5://home.example:1080")
    watched.film_rd_proxy_probe_s = 0.05
    assert await asyncio.wait_for(rd_proxy_status(watched), 2) == {"state": "unreachable"}


@pytest.mark.parametrize(
    "bad",
    [
        "home.example:3128",
        "socks4://home.example:1080",
        "http://home.example",
        "ftp://h.example:21",
    ],
)
async def test_status_is_invalid_for_a_malformed_address(watched, monkeypatch, bad):
    monkeypatch.setenv(PROXY_ENV, bad)
    assert await rd_proxy_status(watched) == {"state": "invalid"}


async def test_status_never_contains_the_address(watched, monkeypatch):
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setenv(PROXY_ENV, f"socks5://owner:secretpw@127.0.0.1:{port}")
    try:
        text = json.dumps(await rd_proxy_status(watched))
    finally:
        server.close()
        await server.wait_closed()
    for part in ("owner", "secretpw", "127.0.0.1", str(port)):
        assert part not in text


async def test_admin_status_carries_the_proxy_state(env, monkeypatch):
    monkeypatch.delenv(PROXY_ENV, raising=False)
    doc = (await env.client.get("/v1/admin/status")).json()
    assert doc["rd_proxy"]["state"] == "off" and doc["rd_proxy"]["tv_assignments"] == 0
    monkeypatch.setenv(PROXY_ENV, closed_port_url())
    doc = (await env.client.get("/v1/admin/status")).json()
    assert doc["rd_proxy"]["state"] == "unreachable" and doc["rd_proxy"]["tv_assignments"] == 0
    other = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    assert (await other.get("/v1/admin/status")).status_code == 403
    await other.aclose()
