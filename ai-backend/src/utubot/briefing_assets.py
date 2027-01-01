"""The picture store of briefings (plan general-assistant-and-tv-briefing-plan r2, G4a).

A briefing never hot-links a picture. Each one is fetched once through the guarded client, sniffed, decoded and
re-encoded as a JPEG (which drops the metadata, EXIF and XMP included) with its longest side at most
`[briefing] asset_max_side` pixels. The row is keyed by the sha256 of those bytes, so two slots that resolve to the
same picture share one row. The credit fields (author, licence, page) are kept with the row for the TV to print.
Rows and the source-url link are pruned after `[briefing] asset_keep_days`.

Pillow is the optional `watched` extra. Without it nothing is stored and every slot falls back to a typographic page.
"""

from __future__ import annotations

import hashlib
import io
import time
from dataclasses import dataclass
from typing import Any

import httpx

from .config import BriefingConfig
from .db import Database
from .devicereports import SECONDS_PER_DAY
from .research import IMAGE_ACCEPT, browse_headers, sniff_image
from .urlguard import RequestTooLarge, Resolver, UrlRejected, guarded_get, system_resolver
from .vision_strip import pillow_available

JPEG_QUALITY = 85
JPEG_MIME = "image/jpeg"
HTTP_OK = 200
READ_CHUNK_BYTES = 64 * 1024


@dataclass(frozen=True)
class Picture:
    """A candidate picture from a resolver: where its bytes are, and who made it."""

    url: str
    origin: str
    credit: str
    license: str = ""
    page_url: str = ""


@dataclass(frozen=True)
class StoredAsset:
    id: str
    width: int
    height: int
    bytes: int
    origin: str
    credit: str
    license: str
    page_url: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "mime": JPEG_MIME,
            "width": self.width,
            "height": self.height,
            "bytes": self.bytes,
            "origin": self.origin,
            "credit": self.credit,
            "license": self.license,
            "page_url": self.page_url,
        }


def _stored(row: Any) -> StoredAsset:
    return StoredAsset(
        id=row["id"],
        width=row["width"],
        height=row["height"],
        bytes=row["bytes"],
        origin=row["origin"],
        credit=row["credit"],
        license=row["license"],
        page_url=row["page_url"],
    )


class AssetStore:
    """Fetch, re-encode, keep and prune briefing pictures; `fetch` is the one entry point that reaches the network."""

    def __init__(
        self,
        cfg: BriefingConfig,
        db: Database,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock=time.time,
    ):
        self.cfg, self.db = cfg, db
        self.transport, self.resolver, self.clock = transport, resolver, clock

    def get(self, asset_id: str) -> StoredAsset | None:
        self.prune()
        row = self.db.one(
            "SELECT id,width,height,bytes,origin,credit,license,page_url FROM briefing_assets WHERE id=?",
            [asset_id],
        )
        return None if row is None else _stored(row)

    def data(self, asset_id: str) -> bytes | None:
        self.prune()
        row = self.db.one("SELECT data FROM briefing_assets WHERE id=?", [asset_id])
        return None if row is None else bytes(row["data"])

    def stored_for(self, source_url: str) -> StoredAsset | None:
        self.prune()
        row = self.db.one(
            "SELECT a.id,a.width,a.height,a.bytes,a.origin,a.credit,a.license,a.page_url "
            "FROM briefing_resolved r JOIN briefing_assets a ON a.id=r.asset_id WHERE r.source_url=?",
            [source_url],
        )
        return None if row is None else _stored(row)

    def stored_for_query(self, query: str, language: str) -> StoredAsset | None:
        self.prune()
        row = self.db.one(
            "SELECT a.id,a.width,a.height,a.bytes,a.origin,a.credit,a.license,a.page_url "
            "FROM briefing_queries q JOIN briefing_assets a ON a.id=q.asset_id "
            "WHERE q.query=? AND q.language=?",
            [query, language],
        )
        return None if row is None else _stored(row)

    def remember_query(self, query: str, language: str, asset_id: str) -> None:
        self.prune()
        self.db.execute(
            "INSERT OR REPLACE INTO briefing_queries(query,language,asset_id,created_at) "
            "VALUES(?,?,?,?)",
            [query, language, asset_id, self.clock()],
        )

    async def fetch(self, picture: Picture) -> StoredAsset | None:
        """The stored copy of `picture`, downloaded once; None when it cannot be fetched, decoded or kept."""
        self.prune()
        if not pillow_available():
            return None
        known = self.stored_for(picture.url)
        if known is not None:
            return known
        raw = await self._download(picture.url)
        if raw is None:
            return None
        encoded = self._reencode(raw)
        if encoded is None:
            return None
        return self._keep(encoded, picture)

    async def _download(self, url: str) -> bytes | None:
        cfg = self.cfg
        try:
            async with guarded_get(
                url,
                allow_hosts=[],
                max_redirects=cfg.asset_max_redirects,
                timeout_s=cfg.asset_fetch_timeout_s,
                transport=self.transport,
                resolver=self.resolver,
                headers=browse_headers(url, IMAGE_ACCEPT),
            ) as resp:
                if resp.status_code != HTTP_OK:
                    return None
                declared = resp.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > cfg.asset_fetch_max_bytes:
                    return None
                body = bytearray()
                async for chunk in resp.aiter_bytes(READ_CHUNK_BYTES):
                    body.extend(chunk)
                    if len(body) > cfg.asset_fetch_max_bytes:
                        raise RequestTooLarge("too large")
                return bytes(body)
        except (UrlRejected, RequestTooLarge, httpx.HTTPError, httpx.InvalidURL, OSError):
            return None

    def _reencode(self, raw: bytes) -> tuple[bytes, int, int] | None:
        if sniff_image(raw) is None:
            return None
        from PIL import Image

        try:
            with Image.open(io.BytesIO(raw)) as picture:
                if picture.width * picture.height > self.cfg.asset_max_pixels:
                    return None
                picture.load()
                rgb = picture.convert("RGB")
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return None
        if min(rgb.width, rgb.height) < self.cfg.asset_min_side:
            return None
        longest = max(rgb.width, rgb.height)
        if longest > self.cfg.asset_max_side:
            scale = self.cfg.asset_max_side / longest
            rgb = rgb.resize(
                (max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale))),
                Image.Resampling.LANCZOS,
            )
        out = io.BytesIO()
        rgb.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True)
        return out.getvalue(), rgb.width, rgb.height

    def _keep(self, encoded: tuple[bytes, int, int], picture: Picture) -> StoredAsset | None:
        jpeg, width, height = encoded
        asset_id = hashlib.sha256(jpeg).hexdigest()
        now = self.clock()
        self.db.execute(
            "INSERT OR IGNORE INTO briefing_assets(id,mime,width,height,bytes,origin,credit,license,"
            "page_url,data,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            [
                asset_id,
                JPEG_MIME,
                width,
                height,
                len(jpeg),
                picture.origin,
                picture.credit,
                picture.license,
                picture.page_url,
                jpeg,
                now,
            ],
        )
        self.db.execute(
            "INSERT OR REPLACE INTO briefing_resolved(source_url,asset_id,created_at) VALUES(?,?,?)",
            [picture.url, asset_id, now],
        )
        return self.get(asset_id)

    def prune(self) -> None:
        cutoff = self.clock() - self.cfg.asset_keep_days * SECONDS_PER_DAY
        self.db.execute("DELETE FROM briefing_resolved WHERE created_at<?", [cutoff])
        self.db.execute("DELETE FROM briefing_queries WHERE created_at<?", [cutoff])
        self.db.execute("DELETE FROM briefing_assets WHERE created_at<?", [cutoff])
