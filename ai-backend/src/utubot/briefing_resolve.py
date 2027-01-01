"""Find a picture for a briefing slot on Wikipedia and Wikimedia Commons (plan r2, G4a/G4b).

A Wikipedia article search first (`generator=search`, namespace Article) looks for each article's lead picture
(`pageimages`, name and original); its licence, author and size come from the Commons file info of that picture. When
Wikipedia gives no usable picture, one search of the Commons API for files matching the slot query (`generator=search`,
namespace File) with the image info of each: its URL and size, its MIME type and its licence and author from
`extmetadata`. A candidate is kept only when it is a picture the store can keep (JPEG, PNG, WebP or GIF), its shorter
side reaches `[briefing] asset_min_side`, and its licence is named. Candidates come back in the order the API ranks
them, without repeats. `BriefingResolver` chains search, candidate choice and `briefing_assets.AssetStore.fetch`.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import unquote

import httpx

from .briefing_assets import AssetStore, Picture, StoredAsset
from .config import BriefingConfig
from .research import JSON_ACCEPT, WIKIMEDIA_USER_AGENT
from .urlguard import RequestTooLarge, Resolver, UrlRejected, guarded_get, system_resolver

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_API = "https://{language}.wikipedia.org/w/api.php"
FILE_NAMESPACE = 6
ARTICLE_NAMESPACE = 0
HTTP_OK = 200
READ_LIMIT_BYTES = 2 * 1024 * 1024
READ_CHUNK_BYTES = 64 * 1024
PICTURE_MIMES = ("image/jpeg", "image/png", "image/webp", "image/gif")
TAG = re.compile(r"<[^>]+>")
WIKI_LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
MAX_CREDIT_CHARS = 200
MAX_LICENSE_CHARS = 80
TEXT_UNESCAPE_PASSES = 3


def _text(meta: dict[str, Any], key: str, limit: int) -> str:
    value = meta.get(key)
    if not isinstance(value, dict):
        return ""
    raw = value.get("value")
    if not isinstance(raw, str):
        return ""
    text = raw
    for _ in range(TEXT_UNESCAPE_PASSES):
        text = TAG.sub(" ", html.unescape(text))
    plain = " ".join(text.split())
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


def _ranked_pages(doc: Any) -> list[dict[str, Any]]:
    if not isinstance(doc, dict):
        return []
    query = doc.get("query")
    pages = query.get("pages") if isinstance(query, dict) else None
    if not isinstance(pages, list):
        return []
    return sorted(
        (page for page in pages if isinstance(page, dict)),
        key=lambda page: page.get("index") if isinstance(page.get("index"), int) else 0,
    )


def pictures_of(doc: Any, cfg: BriefingConfig) -> list[Picture]:
    """The usable candidates of one Commons API answer, in the API's rank order and without repeats."""
    seen: set[str] = set()
    out: list[Picture] = []
    for page in _ranked_pages(doc):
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


def wikipedia_search_params(query: str, limit: int) -> dict[str, str]:
    return {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrnamespace": str(ARTICLE_NAMESPACE),
        "gsrsearch": query,
        "gsrlimit": str(limit),
        "prop": "pageimages",
        "piprop": "original|name",
    }


def file_info_params(titles: list[str]) -> dict[str, str]:
    return {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "titles": "|".join(titles),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
    }


def _file_title(name: str) -> str:
    cleaned = name.strip()
    if not cleaned.lower().startswith("file:"):
        cleaned = f"File:{cleaned}"
    return cleaned


def _title_key(title: str) -> str:
    return title.replace("_", " ").strip().lower()


def _article_file(page: dict[str, Any]) -> str | None:
    name = page.get("pageimage")
    if isinstance(name, str) and name.strip():
        return _file_title(name)
    original = page.get("original")
    source = original.get("source") if isinstance(original, dict) else None
    if isinstance(source, str):
        try:
            path = httpx.URL(source).path
        except httpx.InvalidURL:
            return None
        filename = unquote(path.rsplit("/", 1)[-1])
        if filename:
            return _file_title(filename)
    return None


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


class WikipediaResolver:
    """Wikipedia article lead pictures for one slot query, with their Commons licence and author. Never raises on
    the network."""

    def __init__(
        self,
        cfg: BriefingConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ):
        self.cfg = cfg
        self.transport, self.resolver = transport, resolver

    async def search(self, query: str, language: str = "en") -> list[Picture]:
        text = " ".join(query.split())
        if not text:
            return []
        lang = language if isinstance(language, str) and WIKI_LANGUAGE_RE.match(language) else "en"
        url = httpx.URL(WIKIPEDIA_API.format(language=lang)).copy_merge_params(
            wikipedia_search_params(text, self.cfg.asset_search_limit)
        )
        body = await self._get(str(url))
        if body is None:
            return []
        try:
            doc = json.loads(body)
        except ValueError:
            return []
        entries: list[tuple[str, Any]] = []
        titles: list[str] = []
        for page in _ranked_pages(doc):
            infos = page.get("imageinfo")
            if isinstance(infos, list) and infos:
                entries.append(("picture", picture_of(page, self.cfg)))
                continue
            title = _article_file(page)
            if title is None:
                continue
            entries.append(("file", title))
            if _title_key(title) not in {_title_key(t) for t in titles}:
                titles.append(title)
        by_title: dict[str, dict[str, Any]] = {}
        if titles:
            commons_url = httpx.URL(COMMONS_API).copy_merge_params(file_info_params(titles))
            commons_body = await self._get(str(commons_url))
            if commons_body is not None:
                try:
                    commons_doc = json.loads(commons_body)
                except ValueError:
                    commons_doc = None
                for page in _ranked_pages(commons_doc):
                    title = page.get("title")
                    if isinstance(title, str):
                        by_title[_title_key(title)] = page
        seen: set[str] = set()
        out: list[Picture] = []
        for kind, value in entries:
            if kind == "picture":
                picture = value
            else:
                page = by_title.get(_title_key(value))
                picture = picture_of(page, self.cfg) if page is not None else None
            if picture is None or picture.url in seen:
                continue
            seen.add(picture.url)
            out.append(picture)
        return out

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


class BriefingResolver:
    """Resolve a briefing slot query to a stored picture: Wikipedia lead picture first, then Commons file search,
    choose the first usable candidate and fetch it through the store (which caches the bytes and the source link)."""

    def __init__(
        self,
        cfg: BriefingConfig,
        store: AssetStore,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ):
        self.cfg, self.store = cfg, store
        self.wikipedia = WikipediaResolver(cfg, transport=transport, resolver=resolver)
        self.commons = CommonsResolver(cfg, transport=transport, resolver=resolver)

    async def candidates(self, query: str, language: str = "en") -> list[Picture]:
        wiki = await self.wikipedia.search(query, language)
        commons = await self.commons.search(query)
        seen: set[str] = set()
        out: list[Picture] = []
        for picture in [*wiki, *commons]:
            if picture.url in seen:
                continue
            seen.add(picture.url)
            out.append(picture)
        return out

    async def resolve(self, query: str, language: str = "en") -> StoredAsset | None:
        text = " ".join(query.split())
        lang = language if isinstance(language, str) and WIKI_LANGUAGE_RE.match(language) else "en"
        if text:
            cached = self.store.stored_for_query(text, lang)
            if cached is not None:
                return cached
        wiki = await self.wikipedia.search(query, language)
        for picture in wiki:
            stored = await self.store.fetch(picture)
            if stored is not None:
                self.store.remember_query(text, lang, stored.id)
                return stored
        commons = await self.commons.search(query)
        for picture in commons:
            stored = await self.store.fetch(picture)
            if stored is not None:
                self.store.remember_query(text, lang, stored.id)
                return stored
        return None
