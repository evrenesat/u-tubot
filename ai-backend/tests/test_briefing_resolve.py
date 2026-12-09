"""Briefing picture resolver on Wikimedia Commons (plan r2, G4b): one search per slot query, the licence and the author
from `extmetadata`, a size floor, a refusal of anything that is not a kept picture type or has no licence, dedupe by
URL, and no network reach beyond the Commons API. Offline: the answers are the recorded fixture
`fixtures/briefing/commons/search-harbour.json`, served by an `httpx.MockTransport`."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from utubot.briefing_resolve import CommonsResolver, pictures_of, search_params
from utubot.config import BriefingConfig

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "briefing"
    / "commons"
    / "search-harbour.json"
)
PUBLIC_IP = "93.184.216.34"


async def public(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


def recorded() -> dict:
    return json.loads(FIXTURE.read_text())


def resolver_for(body: bytes | None, *, status: int = 200, hits: list | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        if hits is not None:
            hits.append(request)
        if body is None:
            return httpx.Response(status)
        return httpx.Response(status, content=body, headers={"content-type": "application/json"})

    return CommonsResolver(
        BriefingConfig(),
        transport=httpx.MockTransport(handle),
        resolver=public,
    )


async def test_a_recorded_answer_gives_each_usable_picture_with_its_licence_and_author():
    found = pictures_of(recorded(), BriefingConfig())
    assert [p.url for p in found] == [
        "https://upload.wikimedia.org/wikipedia/commons/a/a1/Sydney_Harbour_Bridge_from_Circular_Quay.jpg",
        "https://upload.wikimedia.org/wikipedia/commons/e/e5/Harbour_night.jpg",
    ]
    first, second = found
    assert first.origin == "commons"
    assert first.license == "CC BY-SA 4.0"
    assert first.credit == "Jane Photographer"
    assert (
        first.page_url
        == "https://commons.wikimedia.org/wiki/File:Sydney_Harbour_Bridge_from_Circular_Quay.jpg"
    )
    assert second.license == "CC BY 2.0"
    assert second.credit == "Flickr user night_owl"


async def test_html_is_stripped_from_the_author_and_licence_text():
    found = pictures_of(recorded(), BriefingConfig())
    assert "<" not in found[0].credit and ">" not in found[0].credit
    assert "href" not in found[0].credit


async def test_a_picture_without_a_licence_is_dropped():
    titles = [p.url for p in pictures_of(recorded(), BriefingConfig())]
    assert all("Harbour_at_dusk" not in url for url in titles)


async def test_a_vector_drawing_is_dropped_because_the_store_keeps_only_raster_pictures():
    titles = [p.url for p in pictures_of(recorded(), BriefingConfig())]
    assert all(not url.endswith(".svg") for url in titles)


async def test_a_picture_under_the_minimum_side_is_dropped():
    titles = [p.url for p in pictures_of(recorded(), BriefingConfig(asset_min_side=480))]
    assert all("Harbour_thumbnail" not in url for url in titles)


async def test_a_repeated_url_is_listed_once_in_rank_order():
    urls = [p.url for p in pictures_of(recorded(), BriefingConfig())]
    assert len(urls) == len(set(urls))
    assert urls[0].endswith("/a/a1/Sydney_Harbour_Bridge_from_Circular_Quay.jpg")


async def test_the_minimum_side_follows_the_config():
    loose = pictures_of(recorded(), BriefingConfig(asset_min_side=100))
    strict = pictures_of(recorded(), BriefingConfig(asset_min_side=2000))
    assert len(loose) > len(strict)
    assert all("Harbour_thumbnail" not in p.url for p in strict)


async def test_the_search_sends_one_request_to_the_commons_api_with_the_query():
    hits: list[httpx.Request] = []
    resolver = resolver_for(json.dumps(recorded()).encode(), hits=hits)
    found = await resolver.search("Sydney Harbour Bridge")
    assert len(hits) == 1
    url = hits[0].url
    assert hits[0].headers["host"] == "commons.wikimedia.org" and url.path == "/w/api.php"
    assert url.params["gsrsearch"] == "Sydney Harbour Bridge"
    assert url.params["gsrnamespace"] == "6"
    assert url.params["iiprop"] == "url|size|mime|extmetadata"
    assert hits[0].headers["user-agent"].startswith("u-tubot/")
    assert found


async def test_an_empty_query_makes_no_request():
    hits: list[httpx.Request] = []
    resolver = resolver_for(b"{}", hits=hits)
    assert await resolver.search("   ") == []
    assert hits == []


async def test_a_server_error_gives_no_pictures():
    assert await resolver_for(None, status=503).search("Sydney") == []


async def test_a_non_json_answer_gives_no_pictures():
    assert await resolver_for(b"<html>busy</html>").search("Sydney") == []


async def test_an_answer_with_no_pages_gives_no_pictures():
    assert await resolver_for(b'{"batchcomplete": true}').search("Sydney") == []
    assert await resolver_for(b'{"query": {}}').search("Sydney") == []


async def test_a_page_without_image_info_is_skipped():
    doc = {"query": {"pages": {"1": {"index": 1, "title": "File:X"}}}}
    assert pictures_of(doc, BriefingConfig()) == []


async def test_the_size_cap_on_the_answer_gives_no_pictures(monkeypatch):
    import utubot.briefing_resolve as module

    monkeypatch.setattr(module, "READ_LIMIT_BYTES", 64)
    resolver = resolver_for(json.dumps(recorded()).encode())
    assert await resolver.search("Sydney") == []


async def test_a_private_address_for_the_api_gives_no_pictures():
    async def private(host: str, port: int) -> list[str]:
        return ["10.0.0.8"]

    resolver = CommonsResolver(
        BriefingConfig(),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"{}")),
        resolver=private,
    )
    assert await resolver.search("Sydney") == []


async def test_a_person_query_is_passed_as_the_slot_text_only():
    hits: list[httpx.Request] = []
    resolver = resolver_for(b"{}", hits=hits)
    await resolver.search("  Ada   Lovelace  ")
    assert hits[0].url.params["gsrsearch"] == "Ada Lovelace"


def test_search_params_ask_for_files_with_their_licence_and_size():
    params = search_params("bridge", 8)
    assert params["generator"] == "search"
    assert params["gsrnamespace"] == "6"
    assert params["gsrlimit"] == "8"
    assert "extmetadata" in params["iiprop"]
