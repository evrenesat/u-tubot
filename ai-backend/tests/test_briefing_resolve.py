"""Briefing picture resolver on Wikipedia and Wikimedia Commons (plan r2, G4a/G4b): a Wikipedia article lead picture
lookup and one Commons search per slot query, the licence and the author from `extmetadata`, a size floor, a refusal
of anything that is not a kept picture type or has no licence, dedupe by URL, and no network reach beyond Wikimedia.
Offline: the Commons answers are a hand-written Commons-shaped fixture
`fixtures/briefing/commons/search-harbour.json` (not a recorded API answer; to be replaced by a recording), served by
an `httpx.MockTransport`."""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from utubot.briefing_assets import AssetStore
from utubot.briefing_resolve import (
    BriefingResolver,
    CommonsResolver,
    WikipediaResolver,
    file_info_params,
    pictures_of,
    search_params,
    wikipedia_search_params,
)
from utubot.config import BriefingConfig
from utubot.db import Database
from utubot.vision_strip import pillow_available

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


def sample() -> dict:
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


async def test_a_hand_written_answer_gives_each_usable_picture_with_its_licence_and_author():
    found = pictures_of(sample(), BriefingConfig())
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
    found = pictures_of(sample(), BriefingConfig())
    assert "<" not in found[0].credit and ">" not in found[0].credit
    assert "href" not in found[0].credit


async def test_a_picture_without_a_licence_is_dropped():
    titles = [p.url for p in pictures_of(sample(), BriefingConfig())]
    assert all("Harbour_at_dusk" not in url for url in titles)


async def test_a_vector_drawing_is_dropped_because_the_store_keeps_only_raster_pictures():
    titles = [p.url for p in pictures_of(sample(), BriefingConfig())]
    assert all(not url.endswith(".svg") for url in titles)


async def test_a_picture_under_the_minimum_side_is_dropped():
    titles = [p.url for p in pictures_of(sample(), BriefingConfig(asset_min_side=480))]
    assert all("Harbour_thumbnail" not in url for url in titles)


async def test_a_repeated_url_is_listed_once_in_rank_order():
    urls = [p.url for p in pictures_of(sample(), BriefingConfig())]
    assert len(urls) == len(set(urls))
    assert urls[0].endswith("/a/a1/Sydney_Harbour_Bridge_from_Circular_Quay.jpg")


async def test_the_minimum_side_follows_the_config():
    loose = pictures_of(sample(), BriefingConfig(asset_min_side=100))
    strict = pictures_of(sample(), BriefingConfig(asset_min_side=2000))
    assert len(loose) > len(strict)
    assert all("Harbour_thumbnail" not in p.url for p in strict)


async def test_the_search_sends_one_request_to_the_commons_api_with_the_query():
    hits: list[httpx.Request] = []
    resolver = resolver_for(json.dumps(sample()).encode(), hits=hits)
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
    doc = {"query": {"pages": [{"index": 1, "title": "File:X"}]}}
    assert pictures_of(doc, BriefingConfig()) == []


async def test_the_size_cap_on_the_answer_gives_no_pictures(monkeypatch):
    import utubot.briefing_resolve as module

    monkeypatch.setattr(module, "READ_LIMIT_BYTES", 64)
    resolver = resolver_for(json.dumps(sample()).encode())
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


async def test_escaped_markup_is_stripped_from_credit_and_licence():
    doc = {
        "query": {
            "pages": [
                {
                    "index": 1,
                    "title": "File:Escaped.jpg",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/escaped.jpg",
                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Escaped.jpg",
                            "width": 800,
                            "height": 600,
                            "mime": "image/jpeg",
                            "extmetadata": {
                                "LicenseShortName": {"value": "&lt;b&gt;CC BY 4.0&lt;/b&gt;"},
                                "Artist": {
                                    "value": '&lt;a href="https://example.org"&gt;Jane&lt;/a&gt;'
                                },
                            },
                        }
                    ],
                },
                {
                    "index": 2,
                    "title": "File:Double.jpg",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/double.jpg",
                            "width": 800,
                            "height": 600,
                            "mime": "image/jpeg",
                            "extmetadata": {
                                "LicenseShortName": {"value": "CC0"},
                                "Credit": {
                                    "value": "&amp;lt;span&amp;gt;Own work&amp;lt;/span&amp;gt;"
                                },
                            },
                        }
                    ],
                },
            ]
        }
    }
    found = pictures_of(doc, BriefingConfig())
    assert found[0].credit == "Jane"
    assert found[0].license == "CC BY 4.0"
    assert found[1].credit == "Own work"
    assert all("<" not in p.credit and ">" not in p.credit for p in found)


def test_gif_and_webp_candidates_are_kept():
    doc = {
        "query": {
            "pages": [
                {
                    "index": 1,
                    "title": "File:Anim.gif",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/anim.gif",
                            "width": 800,
                            "height": 600,
                            "mime": "image/gif",
                            "extmetadata": {
                                "LicenseShortName": {"value": "CC BY 4.0"},
                                "Artist": {"value": "Animator"},
                            },
                        }
                    ],
                },
                {
                    "index": 2,
                    "title": "File:Photo.webp",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/photo.webp",
                            "width": 800,
                            "height": 600,
                            "mime": "image/webp",
                            "extmetadata": {
                                "LicenseShortName": {"value": "CC0"},
                                "Credit": {"value": "Photographer"},
                            },
                        }
                    ],
                },
            ]
        }
    }
    found = pictures_of(doc, BriefingConfig())
    assert [p.url for p in found] == [
        "https://upload.wikimedia.org/anim.gif",
        "https://upload.wikimedia.org/photo.webp",
    ]


WIKI_ANSWER = {
    "batchcomplete": True,
    "query": {
        "pages": [
            {
                "pageid": 10,
                "ns": 0,
                "title": "Sydney Harbour Bridge",
                "index": 1,
                "pageimage": "Sydney_Harbour_Bridge.jpg",
                "original": {
                    "source": "https://upload.wikimedia.org/wikipedia/commons/a/a1/Sydney_Harbour_Bridge.jpg",
                    "width": 4000,
                    "height": 2667,
                },
            }
        ]
    },
}

COMMONS_FILES = {
    "batchcomplete": True,
    "query": {
        "pages": [
            {
                "pageid": 2001,
                "ns": 6,
                "title": "File:Sydney Harbour Bridge.jpg",
                "imageinfo": [
                    {
                        "url": "https://upload.wikimedia.org/wikipedia/commons/a/a1/Sydney_Harbour_Bridge.jpg",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Sydney_Harbour_Bridge.jpg",
                        "width": 4000,
                        "height": 2667,
                        "mime": "image/jpeg",
                        "extmetadata": {
                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                            "Artist": {"value": "Jane Photographer"},
                        },
                    }
                ],
            }
        ]
    },
}


async def test_a_wikipedia_article_lead_picture_is_resolved_with_its_commons_credit():
    hits: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        hits.append(request)
        host = request.headers.get("host", "")
        if host == "en.wikipedia.org":
            body = json.dumps(WIKI_ANSWER).encode()
        elif host == "commons.wikimedia.org":
            body = json.dumps(COMMONS_FILES).encode()
        else:
            return httpx.Response(404)
        return httpx.Response(200, content=body, headers={"content-type": "application/json"})

    resolver = WikipediaResolver(
        BriefingConfig(), transport=httpx.MockTransport(handle), resolver=public
    )
    found = await resolver.search("Sydney Harbour Bridge", "en")
    assert len(found) == 1
    picture = found[0]
    assert picture.url.endswith("/Sydney_Harbour_Bridge.jpg")
    assert picture.license == "CC BY-SA 4.0"
    assert picture.credit == "Jane Photographer"
    assert picture.origin == "commons"
    assert len(hits) == 2
    assert hits[0].headers["host"] == "en.wikipedia.org"
    assert hits[0].url.params["gsrnamespace"] == "0"
    assert hits[0].url.params["prop"] == "pageimages"
    assert hits[1].headers["host"] == "commons.wikimedia.org"
    assert hits[1].url.params["titles"] == "File:Sydney_Harbour_Bridge.jpg"


async def test_a_wikipedia_answer_with_no_article_image_gives_no_pictures():
    async def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=json.dumps({"query": {"pages": []}}).encode())

    resolver = WikipediaResolver(
        BriefingConfig(), transport=httpx.MockTransport(answer), resolver=public
    )
    assert await resolver.search("Sydney Harbour Bridge", "en") == []


async def test_a_wikipedia_article_without_a_commons_licence_is_dropped():
    def handle(request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", "")
        if host == "en.wikipedia.org":
            return httpx.Response(200, content=json.dumps(WIKI_ANSWER).encode())
        return httpx.Response(200, content=json.dumps({"query": {"pages": []}}).encode())

    resolver = WikipediaResolver(
        BriefingConfig(), transport=httpx.MockTransport(handle), resolver=public
    )
    assert await resolver.search("Sydney Harbour Bridge", "en") == []


def test_wikipedia_search_params_ask_for_article_lead_pictures():
    params = wikipedia_search_params("bridge", 8)
    assert params["generator"] == "search"
    assert params["gsrnamespace"] == "0"
    assert params["gsrlimit"] == "8"
    assert params["prop"] == "pageimages"
    assert "original" in params["piprop"] and "name" in params["piprop"]


def test_file_info_params_ask_for_commons_licence_and_size_by_title():
    params = file_info_params(["File:A.jpg", "File:B.png"])
    assert params["titles"] == "File:A.jpg|File:B.png"
    assert params["prop"] == "imageinfo"
    assert "extmetadata" in params["iiprop"]


@pytest.mark.skipif(not pillow_available(), reason="Pillow (the watched extra) is required")
async def test_a_slot_query_is_resolved_to_a_stored_picture_and_the_download_is_cached():
    picture = Image.new("RGB", (800, 600), (40, 120, 200))
    out = io.BytesIO()
    picture.save(out, "JPEG")
    jpeg = out.getvalue()
    hits: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", "")
        hits.append(host)
        if host == "commons.wikimedia.org":
            return httpx.Response(200, content=json.dumps(sample()).encode())
        if host == "upload.wikimedia.org":
            return httpx.Response(200, content=jpeg, headers={"content-type": "image/jpeg"})
        return httpx.Response(404)

    cfg = BriefingConfig()
    db = Database(":memory:")
    transport = httpx.MockTransport(handle)
    store = AssetStore(cfg, db, transport=transport, resolver=public, clock=lambda: 1_000_000.0)
    resolver = BriefingResolver(cfg, store, transport=transport, resolver=public)
    first = await resolver.resolve("Sydney Harbour Bridge", "en")
    assert first is not None
    assert first.origin == "commons"
    assert first.credit == "Jane Photographer"
    assert first.license == "CC BY-SA 4.0"
    assert store.data(first.id) is not None
    assert hits.count("upload.wikimedia.org") == 1
    before = list(hits)
    again = await resolver.resolve("Sydney Harbour Bridge", "en")
    assert again == first
    assert hits == before
    assert hits.count("upload.wikimedia.org") == 1
