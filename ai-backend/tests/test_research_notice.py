"""Phone research: the structured sign-in notice in the answer (UTB-1027-4). A refused page read (401/403/429, or a
browser sign-in wall) puts `answer.notice` with the sites that refused and a banner message, without adding a step or
changing the answer text; with no refusal the notice is null. Mock search/pages/models only."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from tests.test_research import (
    GOOD,
    LOGIN_SNAPSHOT,
    PAGE_URL,
    FakeBrowser,
    World,
    ask,
    browser,
    finished,
)
from utubot import research


@pytest.fixture
def world(env, monkeypatch):
    return World(env, monkeypatch)


async def test_a_refused_page_puts_a_sign_in_notice_in_the_answer(env, world):
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert "notice" in view["answer"]
    assert view["answer"]["notice"] == {
        "sites": ["members.example"],
        "message": research.NOTICE_MESSAGE,
    }
    assert view["answer"]["spoken"].startswith(GOOD["spoken"])
    assert view["answer"]["blocks"][0]["markdown"] == GOOD["blocks"][0]["markdown"]
    assert [block["type"] for block in view["answer"]["blocks"]] == [
        "text",
        "image",
        "card",
        "links",
    ]
    assert not any(research.NOTICE_MESSAGE in step["text"] for step in view["steps"])
    assert any("may need you signed in" in step["text"] for step in view["steps"])


async def test_two_refused_sites_are_both_listed_in_the_notice(env, world):
    base = world.handle

    def handle(request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        if host == "second.example" and request.url.path == "/b":
            return httpx.Response(403)
        return base(request)

    env.svc.research.transport = httpx.MockTransport(handle)
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": "https://second.example/b", "title": "Second", "content": "y"},
        {"url": PAGE_URL, "title": "Story", "content": "z"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    notice = view["answer"]["notice"]
    assert isinstance(notice["message"], str) and notice["message"]
    assert set(notice["sites"]) == {"members.example", "second.example"}
    assert len(notice["sites"]) == 2


async def test_the_notice_is_null_when_every_page_read_succeeds(env, world):
    world.search_results = [{"url": PAGE_URL, "title": "Story", "content": "About the bridge"}]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert "notice" in view["answer"]
    assert view["answer"]["notice"] is None


async def test_a_browser_sign_in_wall_also_lists_the_site_in_the_notice(env, world):
    browser(env, FakeBrowser(text=LOGIN_SNAPSHOT))
    view = await finished(env, (await ask(env, "Who built this bridge?", "accurate"))["id"])
    assert view["status"] == "done"
    assert view["answer"]["notice"] == {
        "sites": ["news.example"],
        "message": research.NOTICE_MESSAGE,
    }


async def test_refused_sites_keep_the_listed_page_order(env, world):
    base = world.handle
    delays = {"members.example": 0.15, "second.example": 0.0}

    def handle(request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        if host == "second.example" and request.url.path == "/b":
            return httpx.Response(403)
        return base(request)

    class DelayedTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            host = request.headers.get("host", request.url.host)
            await asyncio.sleep(delays.get(host, 0.0))
            return handle(request)

    env.svc.research.transport = DelayedTransport()
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": "https://second.example/b", "title": "Second", "content": "y"},
        {"url": PAGE_URL, "title": "Story", "content": "z"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert view["answer"]["notice"]["sites"] == ["members.example", "second.example"]
