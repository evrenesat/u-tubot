"""Find a picture for a briefing slot on Wikimedia Commons (plan r2, G4b).

One search of the Commons API for files matching the slot query (`generator=search`, namespace File), with the
image info of each: its URL and size, its MIME type and its licence and author from `extmetadata`. A candidate
is kept only when it is a picture the store can keep (JPEG, PNG, WebP or GIF), its shorter side reaches
`[briefing] asset_min_side`, and its licence is named. Candidates come back in the order the API ranks them,
without repeats. Nothing here fetches a picture; `briefing_assets.AssetStore.fetch` does that.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

import httpx

from .briefing_assets import Picture
from .config import BriefingConfig
from .research import JSON_ACCEPT, WIKIMEDIA_USER_AGENT
from .urlguard import RequestTooLarge, Resolver, UrlRejected, guarded_get, system_resolver

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
FILE_NAMESPACE = 6
HTTP_OK = 200
READ_LIMIT_BYTES = 2 * 1024 * 1024
READ_CHUNK_BYTES = 64 * 1024
PICTURE_MIMES = ("image/jpeg", "image/png", "image/webp", "image/gif")
TAG = re.compile(r"<[^>]+>")
MAX_CREDIT_CHARS = 200
MAX_LICENSE_CHARS = 80


def _text(meta: dict[str, Any], key: str, limit: int) -> str:
    value = meta.get(key)
    if not isinstance(value, dict):
        return ""
    raw = value.get("value")
    if not isinstance(raw, str):
        return ""
    plain = " ".join(html.unescape(TAG.sub(" ", raw)).split())
    return plain[:limit]


def picture_of(page: dict[str, Any], cfg: BriefingConfig) -> Picture | None:
    """One Commons file page (`imageinfo` entry) as a candidate, or None when it is not a usable picture."""
    infos = page.get("imageinfo")
    if not isinstance(infos, list) or not infos or not isinstance(infos[0], dict):
        return None
    info = infos[0]
    if info.get("mime") not in PICTURE_MIMES:
        return None
    url, width, height = info.get("url"), info.get("width"), info.get("height")
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    if not isinstance(width, int) or not isinstance(height, int):
        return None
    if min(width, height) < cfg.asset_min_side:
        return None
    meta = info.get("extmetadata")
    if not isinstance(meta, dict):
        return None
    license_name = _text(meta, "LicenseShortName", MAX_LICENSE_CHARS)
    if not license_name:
        return None
    credit = _text(meta, "Artist", MAX_CREDIT_CHARS) or _text(meta, "Credit", MAX_CREDIT_CHARS)
    page_url = info.get("descriptionurl")
    return Picture(
        url=url,
        origin="commons",
        credit=credit or "Wikimedia Commons",
        license=license_name,
        page_url=page_url if isinstance(page_url, str) else "",
    )


def pictures_of(doc: Any, cfg: BriefingConfig) -> list[Picture]:
    """The usable candidates of one Commons API answer, in the API's rank order and without repeats."""
    if not isinstance(doc, dict):
        return []
    query = doc.get("query")
    pages = query.get("pages") if isinstance(query, dict) else None
    if not isinstance(pages, list):
        return []
    ranked = sorted(
        (page for page in pages if isinstance(page, dict)),
        key=lambda page: page.get("index") if isinstance(page.get("index"), int) else 0,
    )
    seen: set[str] = set()
    out: list[Picture] = []
    for page in ranked:
        picture = picture_of(page, cfg)
        if picture is None or picture.url in seen:
            continue
        seen.add(picture.url)
        out.append(picture)
    return out


def search_params(query: str, limit: int) -> dict[str, str]:
    return {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrnamespace": str(FILE_NAMESPACE),
        "gsrsearch": query,
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
    }


class CommonsResolver:
    """Commons picture search for one slot query. `search` returns candidates; it never raises on the network."""

    def __init__(
        self,
        cfg: BriefingConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ):
        self.cfg = cfg
        self.transport, self.resolver = transport, resolver

    async def search(self, query: str) -> list[Picture]:
        text = " ".join(query.split())
        if not text:
            return []
        url = httpx.URL(COMMONS_API).copy_merge_params(
            search_params(text, self.cfg.asset_search_limit)
        )
        body = await self._get(str(url))
        if body is None:
            return []
        try:
            doc = json.loads(body)
        except ValueError:
            return []
        return pictures_of(doc, self.cfg)

    async def _get(self, url: str) -> bytes | None:
        try:
            async with guarded_get(
                url,
                allow_hosts=[],
                max_redirects=self.cfg.asset_max_redirects,
                timeout_s=self.cfg.asset_fetch_timeout_s,
                transport=self.transport,
                resolver=self.resolver,
                headers={
                    "User-Agent": WIKIMEDIA_USER_AGENT,
                    "Accept": JSON_ACCEPT,
                },
            ) as resp:
                if resp.status_code != HTTP_OK:
                    return None
                body = bytearray()
                async for chunk in resp.aiter_bytes(READ_CHUNK_BYTES):
                    body.extend(chunk)
                    if len(body) > READ_LIMIT_BYTES:
                        raise RequestTooLarge("too large")
                return bytes(body)
        except (UrlRejected, RequestTooLarge, httpx.HTTPError, httpx.InvalidURL, OSError):
            return None
