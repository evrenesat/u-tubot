"""Briefing picture store (plan r2, G4a): fetch once through the guarded client, sniff, re-encode as JPEG with the
metadata dropped, resize to the longest side, dedupe by the sha256 of the kept bytes, refuse what is not a picture or
is too big or too small, keep the credit fields, and prune after `asset_keep_days`. Offline: pictures come from an
`httpx.MockTransport` and a fake resolver; the pictures are generated here with Pillow, nothing is downloaded."""

from __future__ import annotations

import hashlib
import io

import httpx
import pytest
from PIL import Image

from utubot.briefing_assets import AssetStore, Picture
from utubot.config import BriefingConfig
from utubot.db import Database
from utubot.vision_strip import pillow_available

PUBLIC_IP = "93.184.216.34"
SOURCE = "https://upload.example/pictures/harbour.jpg"
PAGE = "https://commons.example/wiki/File:Harbour.jpg"
HOST = "upload.example"
DAY = 86400

pytestmark = pytest.mark.skipif(
    not pillow_available(), reason="Pillow (the watched extra) is required"
)


async def public(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


def jpeg(width: int, height: int, *, exif: bool = False) -> bytes:
    picture = Image.new("RGB", (width, height), (40, 120, 200))
    out = io.BytesIO()
    extra = {}
    if exif:
        exif_data = Image.Exif()
        exif_data[0x010F] = "Camera Maker"
        extra["exif"] = exif_data.tobytes()
    picture.save(out, "JPEG", **extra)
    return out.getvalue()


def png(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (width, height), (200, 40, 40, 255)).save(out, "PNG")
    return out.getvalue()


class Clock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def store_with(body_for, *, clock: Clock | None = None, cfg: BriefingConfig | None = None):
    cfg = cfg or BriefingConfig()
    clock = clock or Clock()
    hits: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        hits.append(request.headers.get("host", ""))
        return body_for(request)

    db = Database(":memory:")
    store = AssetStore(
        cfg,
        db,
        transport=httpx.MockTransport(handle),
        resolver=public,
        clock=clock,
    )
    return store, db, hits, clock


def picture(url: str = SOURCE, **fields) -> Picture:
    base = {"origin": "commons", "credit": "A. Photographer", "license": "CC BY-SA 4.0"}
    base.update(fields)
    return Picture(url=url, page_url=PAGE, **base)


def ok(data: bytes, mime: str = "image/jpeg") -> httpx.Response:
    return httpx.Response(200, content=data, headers={"content-type": mime})


async def test_a_jpeg_is_stored_as_a_jpeg_of_the_same_size_with_its_credit():
    store, _db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)))
    stored = await store.fetch(picture())
    assert stored is not None
    assert (stored.width, stored.height) == (800, 600)
    assert stored.origin == "commons"
    assert stored.credit == "A. Photographer"
    assert stored.license == "CC BY-SA 4.0"
    assert stored.page_url == PAGE
    kept = store.data(stored.id)
    assert kept is not None and kept[:3] == b"\xff\xd8\xff"
    assert stored.id == hashlib.sha256(kept).hexdigest()


async def test_the_longest_side_is_resized_to_the_limit_and_never_upscaled():
    cfg = BriefingConfig(asset_max_side=1920)
    store, _db, _hits, _clock = store_with(lambda request: ok(jpeg(3840, 2160)), cfg=cfg)
    big = await store.fetch(picture())
    assert big is not None
    assert (big.width, big.height) == (1920, 1080)
    small_store, _db2, _hits2, _clock2 = store_with(lambda request: ok(jpeg(900, 600)), cfg=cfg)
    small = await small_store.fetch(picture(url="https://upload.example/small.jpg"))
    assert small is not None
    assert (small.width, small.height) == (900, 600)


async def test_metadata_is_dropped_by_the_re_encode():
    store, _db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600, exif=True)))
    stored = await store.fetch(picture())
    assert stored is not None
    kept = store.data(stored.id)
    assert kept is not None
    assert b"Camera Maker" not in kept
    assert "exif" not in Image.open(io.BytesIO(kept)).info


async def test_a_png_is_kept_as_a_jpeg():
    store, _db, _hits, _clock = store_with(lambda request: ok(png(700, 500), "image/png"))
    stored = await store.fetch(picture())
    assert stored is not None
    kept = store.data(stored.id)
    assert kept is not None and kept[:3] == b"\xff\xd8\xff"


async def test_the_same_picture_from_two_sources_is_one_row():
    store, db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)))
    first = await store.fetch(picture(url=SOURCE))
    second = await store.fetch(picture(url="https://mirror.example/harbour.jpg"))
    assert first is not None and second is not None
    assert first.id == second.id
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 1
    assert db.one("SELECT COUNT(*) AS n FROM briefing_resolved")["n"] == 2


async def test_a_source_already_stored_is_not_fetched_again():
    store, _db, hits, _clock = store_with(lambda request: ok(jpeg(800, 600)))
    first = await store.fetch(picture())
    again = await store.fetch(picture())
    assert first is not None and again == first
    assert hits == [HOST]


async def test_a_text_page_is_refused_as_a_picture():
    store, db, _hits, _clock = store_with(
        lambda request: ok(b"<html>not a picture</html>", "text/html")
    )
    assert await store.fetch(picture()) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0


async def test_a_body_that_pillow_could_decode_but_is_not_a_picture_type_is_refused():
    bmp = io.BytesIO()
    Image.new("RGB", (800, 600), (1, 2, 3)).save(bmp, "BMP")
    store, db, _hits, _clock = store_with(lambda request: ok(bmp.getvalue(), "image/bmp"))
    assert await store.fetch(picture()) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0


async def test_a_picture_declared_over_the_size_cap_is_refused_before_it_is_read():
    cfg = BriefingConfig(asset_fetch_max_bytes=4096, asset_min_side=1)
    body = jpeg(480, 360)
    assert len(body) < cfg.asset_fetch_max_bytes
    declared = str(cfg.asset_fetch_max_bytes + 1)

    def declares_big(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=body,
            headers={"content-type": "image/jpeg", "content-length": declared},
        )

    store, db, _hits, _clock = store_with(declares_big, cfg=cfg)
    assert await store.fetch(picture()) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0


async def test_a_picture_streamed_over_the_size_cap_is_refused():
    cfg = BriefingConfig(asset_fetch_max_bytes=2048)
    big = jpeg(1600, 1200)
    assert len(big) > cfg.asset_fetch_max_bytes

    def stream(request: httpx.Request) -> httpx.Response:
        chunks = [big[i : i + 512] for i in range(0, len(big), 512)]
        return httpx.Response(
            200, stream=httpx.ByteStream(b"".join(chunks)), headers={"content-type": "image/jpeg"}
        )

    store, _db, _hits, _clock = store_with(stream, cfg=cfg)
    assert await store.fetch(picture()) is None


async def test_a_picture_under_the_minimum_side_is_refused():
    cfg = BriefingConfig(asset_min_side=480)
    store, _db, _hits, _clock = store_with(lambda request: ok(jpeg(300, 900)), cfg=cfg)
    assert await store.fetch(picture()) is None


async def test_a_picture_at_the_minimum_side_is_kept():
    cfg = BriefingConfig(asset_min_side=480)
    store, _db, _hits, _clock = store_with(lambda request: ok(jpeg(480, 900)), cfg=cfg)
    assert await store.fetch(picture()) is not None


async def test_too_many_pixels_are_refused_before_decoding():
    cfg = BriefingConfig(asset_max_pixels=100_000)
    store, _db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)), cfg=cfg)
    assert await store.fetch(picture()) is None


async def test_a_broken_picture_body_is_refused_without_raising():
    store, _db, _hits, _clock = store_with(
        lambda request: ok(b"\xff\xd8\xff" + b"\x00" * 40, "image/jpeg")
    )
    assert await store.fetch(picture()) is None


async def test_a_server_error_is_refused_and_not_stored():
    store, db, _hits, _clock = store_with(lambda request: httpx.Response(503))
    assert await store.fetch(picture()) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_resolved")["n"] == 0


async def test_a_private_address_is_refused_by_the_guard():
    async def private(host: str, port: int) -> list[str]:
        return ["10.0.0.8"]

    db = Database(":memory:")
    hits: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        hits.append(str(request.url))
        return ok(jpeg(800, 600))

    store = AssetStore(
        BriefingConfig(),
        db,
        transport=httpx.MockTransport(handle),
        resolver=private,
        clock=Clock(),
    )
    assert await store.fetch(picture()) is None
    assert hits == []


async def test_a_stored_picture_is_pruned_after_its_keep_days_with_its_source_link():
    cfg = BriefingConfig(asset_keep_days=30)
    clock = Clock()
    store, db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)), clock=clock, cfg=cfg)
    stored = await store.fetch(picture())
    assert stored is not None
    clock.t += 29 * DAY
    assert store.get(stored.id) is not None
    clock.t += 2 * DAY
    assert store.get(stored.id) is None
    assert store.data(stored.id) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_resolved")["n"] == 0


async def test_a_pruned_picture_is_fetched_again_on_the_next_request():
    cfg = BriefingConfig(asset_keep_days=1)
    clock = Clock()
    store, _db, hits, _clock = store_with(lambda request: ok(jpeg(800, 600)), clock=clock, cfg=cfg)
    await store.fetch(picture())
    clock.t += 2 * DAY
    assert await store.fetch(picture()) is not None
    assert hits == [HOST, HOST]


async def test_without_pillow_nothing_is_stored(monkeypatch):
    import utubot.briefing_assets as module

    monkeypatch.setattr(module, "pillow_available", lambda: False)
    store, db, hits, _clock = store_with(lambda request: ok(jpeg(800, 600)))
    assert await store.fetch(picture()) is None
    assert hits == []
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0


async def test_fetch_prunes_expired_rows_even_without_pillow(monkeypatch):
    cfg = BriefingConfig(asset_keep_days=30)
    clock = Clock()
    store, db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)), clock=clock, cfg=cfg)
    stored = await store.fetch(picture())
    assert stored is not None
    store.remember_query("harbour", "en", stored.id)
    clock.t += 31 * DAY
    import utubot.briefing_assets as module

    monkeypatch.setattr(module, "pillow_available", lambda: False)
    assert await store.fetch(picture()) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0
    assert db.one("SELECT COUNT(*) AS n FROM briefing_resolved")["n"] == 0
    assert db.one("SELECT COUNT(*) AS n FROM briefing_queries")["n"] == 0


async def test_the_credit_of_a_stored_picture_is_the_one_its_source_gave():
    store, _db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)))
    stored = await store.fetch(picture(credit="Someone Else", license="CC0"))
    assert stored is not None
    assert stored.as_dict()["credit"] == "Someone Else"
    assert stored.as_dict()["license"] == "CC0"
    assert stored.as_dict()["mime"] == "image/jpeg"


def test_the_picture_tables_are_created_additively_on_a_new_database():
    database = Database(":memory:")
    tables = {
        row["name"] for row in database.all("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"briefing_assets", "briefing_resolved", "briefing_queries"} <= tables
    columns = {row["name"] for row in database.all("PRAGMA table_info(briefing_assets)")}
    assert {"id", "data", "credit", "license", "page_url", "created_at"} <= columns


def gif(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (40, 120, 200)).save(out, "GIF")
    return out.getvalue()


def webp(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (40, 120, 200)).save(out, "WEBP")
    return out.getvalue()


async def test_a_gif_is_kept_as_a_jpeg():
    store, _db, _hits, _clock = store_with(lambda request: ok(gif(700, 500), "image/gif"))
    stored = await store.fetch(picture())
    assert stored is not None
    kept = store.data(stored.id)
    assert kept is not None and kept[:3] == b"\xff\xd8\xff"


async def test_a_webp_is_kept_as_a_jpeg():
    store, _db, _hits, _clock = store_with(lambda request: ok(webp(700, 500), "image/webp"))
    stored = await store.fetch(picture())
    assert stored is not None
    kept = store.data(stored.id)
    assert kept is not None and kept[:3] == b"\xff\xd8\xff"


async def test_reading_bytes_prunes_an_expired_picture_without_get():
    cfg = BriefingConfig(asset_keep_days=30)
    clock = Clock()
    store, db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)), clock=clock, cfg=cfg)
    stored = await store.fetch(picture())
    assert stored is not None
    clock.t += 29 * DAY
    assert store.data(stored.id) is not None
    clock.t += 2 * DAY
    assert store.data(stored.id) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0


async def test_looking_up_a_source_prunes_an_expired_picture_without_fetch():
    cfg = BriefingConfig(asset_keep_days=30)
    clock = Clock()
    store, db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)), clock=clock, cfg=cfg)
    stored = await store.fetch(picture())
    assert stored is not None
    clock.t += 31 * DAY
    assert store.stored_for(SOURCE) is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0
    assert db.one("SELECT COUNT(*) AS n FROM briefing_resolved")["n"] == 0


async def test_a_cached_query_is_pruned_after_its_keep_days_with_the_picture():
    cfg = BriefingConfig(asset_keep_days=30)
    clock = Clock()
    store, db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)), clock=clock, cfg=cfg)
    stored = await store.fetch(picture())
    assert stored is not None
    store.remember_query("harbour", "en", stored.id)
    clock.t += 29 * DAY
    assert store.stored_for_query("harbour", "en") == stored
    clock.t += 2 * DAY
    assert store.stored_for_query("harbour", "en") is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_assets")["n"] == 0
    assert db.one("SELECT COUNT(*) AS n FROM briefing_queries")["n"] == 0


async def test_a_cached_query_is_keyed_by_query_and_language():
    store, db, _hits, _clock = store_with(lambda request: ok(jpeg(800, 600)))
    stored = await store.fetch(picture())
    assert stored is not None
    store.remember_query("harbour", "en", stored.id)
    assert store.stored_for_query("harbour", "en") == stored
    assert store.stored_for_query("harbour", "fr") is None
    assert store.stored_for_query("bridge", "en") is None
    assert db.one("SELECT COUNT(*) AS n FROM briefing_queries")["n"] == 1
