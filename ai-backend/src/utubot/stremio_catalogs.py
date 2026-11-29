"""The catalog rows of the user's Stremio add-ons, served to the TV (Films, #328).

Stremio's board shows one row per catalog of every installed add-on (Cinemeta's Popular, New and Featured, by type, and any other add-on's
catalogs), in the order of the account's add-on collection. The server reads that collection with the stored auth key
(``StremioClient.addon_collection``, stremio-core ``AddonCollectionGet``), takes the catalogs from each descriptor's manifest, and serves a
row list and the pages of a row. A page is read from the add-on: ``{base}/catalog/{type}/{id}[/{extra}].json`` (the Stremio add-on
protocol, ``stremio-addon-sdk`` docs: ``/catalog/:type/:id/:extra?.json`` with ``genre`` and ``skip`` extras).

Only rows the server itself found in the collection can be read: the TV names a row by key, never by address, so it cannot make the server
fetch an address of its choosing. Every request goes through the address guard. Rows and pages are cached; a refresh drops them.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlsplit

from .stremio import IMDB_ID_RE, StremioClient, StremioError
from .urlguard import RequestTooLarge, UrlRejected, guarded_request, system_resolver

MANIFEST_SUFFIX = "/manifest.json"
TYPES = ("movie", "series")
TYPE_LABELS = {"movie": "Movies", "series": "Series"}
MAX_CACHED_PAGES = 512
SKIP_EXTRA = "skip"
GENRE_EXTRA = "genre"
SEARCH_EXTRA = "search"


@dataclass
class CatalogRow:
    key: str
    addon: str
    base_url: str
    type: str
    catalog_id: str
    title: str
    genres: list[str] = field(default_factory=list)
    pageable: bool = False
    default_genre: str = ""
    genre_required: bool = False
    searchable: bool = False

    def public(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "addon": self.addon,
            "type": self.type,
            "title": self.title,
            "genres": self.genres,
            "pageable": self.pageable,
            "default_genre": self.default_genre,
            "searchable": self.searchable,
        }


def _has_catalog_resource(manifest: dict[str, Any]) -> bool:
    for resource in manifest.get("resources") or []:
        name = resource.get("name") if isinstance(resource, dict) else resource
        if name == "catalog":
            return True
    return bool(manifest.get("catalogs")) and not manifest.get("resources")


def _extra_list(catalog: dict[str, Any]) -> list[dict[str, Any]]:
    return [extra for extra in (catalog.get("extra") or []) if isinstance(extra, dict)]


def _default_genre(catalog: dict[str, Any]) -> str | None:
    """The genre a catalog needs when its genre extra is required (Cinemeta's New is by year): the first option, as Stremio's board
    shows it. None when it needs no genre; raises LookupError when it requires an extra that cannot be defaulted (search, last videos)."""
    required = {str(name) for name in catalog.get("extraRequired") or []}
    required |= {
        str(extra.get("name")) for extra in _extra_list(catalog) if extra.get("isRequired")
    }

    if not required:
        return None
    if required != {GENRE_EXTRA}:
        raise LookupError("a required extra with no default")

    options = next(
        (e.get("options") for e in _extra_list(catalog) if e.get("name") == GENRE_EXTRA), None
    )
    if not options:
        raise LookupError("a required genre with no options")

    return str(options[0])


def _base_url(transport_url: str) -> str | None:
    url = (transport_url or "").strip()
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        return None
    if url.endswith(MANIFEST_SUFFIX):
        url = url[: -len(MANIFEST_SUFFIX)]
    return url.rstrip("/")


def _is_search_catalog(catalog: dict[str, Any]) -> bool:
    """Whether a catalog is the add-on's search: it needs the ``search`` extra (Cinemeta supports it on ``top``)."""
    extras = {extra.get("name"): extra for extra in _extra_list(catalog)}
    supported = {str(name) for name in catalog.get("extraSupported") or []}
    return "search" in extras or "search" in supported


def rows_from_collection(addons: list[dict[str, Any]], limit: int) -> list[CatalogRow]:
    """The rows of an add-on collection, in Stremio's order: add-ons as listed, catalogs as the manifest lists them.

    The search catalogs are added at the end, one per type (movie, series), in add-on order, so a search goes to the
    add-ons' own search in the order the account has them (Cinemeta first)."""
    rows: list[CatalogRow] = []
    search_rows: list[CatalogRow] = []

    for index, descriptor in enumerate(addons):
        manifest = descriptor.get("manifest")
        base = _base_url(str(descriptor.get("transportUrl") or ""))

        if not isinstance(manifest, dict) or base is None or not _has_catalog_resource(manifest):
            continue

        for catalog in manifest.get("catalogs") or []:
            if not isinstance(catalog, dict) or catalog.get("type") not in TYPES:
                continue
            catalog_id = str(catalog.get("id") or "")
            name = str(catalog.get("name") or catalog_id)
            try:
                default_genre = _default_genre(catalog)
            except LookupError:
                continue
            if not catalog_id:
                continue

            extras = {extra.get("name"): extra for extra in _extra_list(catalog)}
            genres = [str(g) for g in (extras.get(GENRE_EXTRA) or {}).get("options") or []]
            supported = {str(n) for n in catalog.get("extraSupported") or []}
            pageable = SKIP_EXTRA in extras or SKIP_EXTRA in supported
            kind = catalog["type"]
            rows.append(
                CatalogRow(
                    key=f"{index}:{kind}:{catalog_id}",
                    addon=str(manifest.get("name") or ""),
                    base_url=base,
                    type=kind,
                    catalog_id=catalog_id,
                    title=f"{name} - {TYPE_LABELS[kind]}",
                    genres=genres,
                    pageable=pageable,
                    default_genre=default_genre or "",
                    genre_required=default_genre is not None,
                )
            )

    for index, descriptor in enumerate(addons):
        manifest = descriptor.get("manifest")
        base = _base_url(str(descriptor.get("transportUrl") or ""))

        if not isinstance(manifest, dict) or base is None or not _has_catalog_resource(manifest):
            continue

        for kind in TYPES:
            for catalog in manifest.get("catalogs") or []:
                if (
                    not isinstance(catalog, dict)
                    or catalog.get("type") != kind
                    or not _is_search_catalog(catalog)
                ):
                    continue
                search_rows.append(
                    CatalogRow(
                        key=f"{index}:{kind}:search",
                        addon=str(manifest.get("name") or ""),
                        base_url=base,
                        type=kind,
                        catalog_id=str(catalog.get("id") or "top"),
                        title=f"Search - {TYPE_LABELS[kind]}",
                        genres=[],
                        pageable=False,
                        default_genre="",
                        genre_required=False,
                        searchable=True,
                    )
                )
                break

    rows.extend(search_rows)
    return rows[:limit]


def poster_item(meta: Any) -> dict[str, Any] | None:
    """A catalog entry as a poster for the TV; entries the films screens cannot open (no IMDb id) are left out."""
    if not isinstance(meta, dict):
        return None
    item_id = str(meta.get("id") or "")
    kind = meta.get("type")
    name = str(meta.get("name") or "").strip()
    if not IMDB_ID_RE.match(item_id) or kind not in TYPES or not name:
        return None
    return {
        "id": item_id,
        "type": kind,
        "name": name,
        "poster": str(meta.get("poster") or ""),
        "year": str(meta.get("releaseInfo") or meta.get("year") or ""),
    }


def page_url(row: CatalogRow, skip: int, genre: str) -> str:
    extras: list[str] = []
    if genre:
        extras.append(f"{GENRE_EXTRA}={quote(genre, safe='')}")
    if skip > 0:
        extras.append(f"{SKIP_EXTRA}={skip}")
    tail = f"/{'&'.join(extras)}" if extras else ""
    return f"{row.base_url}/catalog/{row.type}/{quote(row.catalog_id, safe='')}{tail}.json"


def search_url(row: CatalogRow, text: str) -> str:
    return f"{row.base_url}/catalog/{row.type}/{quote(row.catalog_id, safe='')}/search={quote(text, safe='')}.json"


class FilmsCatalogs:
    def __init__(self, svc: Any, *, clock: Any = time.time) -> None:
        self.svc = svc
        self.clock = clock
        self._rows: dict[str, tuple[float, list[CatalogRow]]] = {}
        self._pages: dict[tuple[str, str, int, str], tuple[float, list[dict[str, Any]]]] = {}

    def _cfg(self):
        return self.svc.cfg.films.stremio

    def _client(self) -> StremioClient:
        return StremioClient(
            self._cfg(),
            transport=self.svc.stremio_transport,
            resolver=self.svc.stremio_resolver or system_resolver,
        )

    def connected(self, user: str) -> bool:
        secrets = self.svc.secrets
        return secrets is not None and bool(secrets.get(user, "films_stremio_auth"))

    def refresh(self, user: str) -> None:
        """Drop what is cached for the user: the rows are read again at the next request."""
        self._rows.pop(user, None)
        for key in [k for k in self._pages if k[0] == user]:
            del self._pages[key]

    async def rows(self, user: str) -> list[CatalogRow]:
        cached = self._rows.get(user)
        now = self.clock()
        if cached and now - cached[0] < self._cfg().catalog_rows_ttl_s:
            return cached[1]

        auth_key = self.svc.secrets.get(user, "films_stremio_auth") if self.svc.secrets else None
        if not auth_key:
            raise StremioError("Connect your Stremio account first.", reason="auth")

        try:
            addons = await self._client().addon_collection(auth_key)
        except StremioError:
            if cached:  # a failed refresh keeps the rows it had
                return cached[1]
            raise
        rows = rows_from_collection(addons, self._cfg().max_catalog_rows)
        self._rows[user] = (now, rows)
        return rows

    async def page(self, user: str, key: str, skip: int, genre: str) -> dict[str, Any]:
        rows = await self.rows(user)
        row = next((r for r in rows if r.key == key), None)
        if row is None:
            raise StremioError("This catalog is not in your Stremio add-ons.", reason="format")
        if genre not in row.genres:
            genre = ""
        genre = genre or row.default_genre
        skip = max(0, skip) if row.pageable else 0

        cache_key = (user, key, skip, genre)
        now = self.clock()
        cached = self._pages.get(cache_key)
        if cached and now - cached[0] < self._cfg().catalog_page_ttl_s:
            items = cached[1]
        else:
            items = await self._fetch(row, skip, genre)
            if len(self._pages) >= MAX_CACHED_PAGES:
                self._pages.pop(next(iter(self._pages)))
            self._pages[cache_key] = (now, items)

        return {
            "key": key,
            "skip": skip,
            "items": items,
            "has_more": row.pageable and bool(items),
        }

    async def search(self, user: str, text: str) -> dict[str, Any]:
        """The add-ons' own search, in the order of the account's add-ons: one row per type (movie, series) that can search."""
        text = text.strip()
        if not text:
            raise StremioError("Enter a word to search.", reason="format")
        rows = await self.rows(user)
        search_rows = [row for row in rows if row.key.endswith(":search")]
        if not search_rows:
            raise StremioError("Your Stremio add-ons do not support search.", reason="format")

        items: list[dict[str, Any]] = []
        for row in search_rows:
            items.extend(await self._fetch(row, search=text))
            if len(items) >= self._cfg().max_catalog_items:
                break
        items = items[: self._cfg().max_catalog_items]
        return {"items": items, "has_more": False}

    async def _fetch(
        self, row: CatalogRow, skip: int = 0, genre: str = "", *, search: str = ""
    ) -> list[dict[str, Any]]:
        url = search_url(row, search) if search else page_url(row, skip, genre)
        host = urlsplit(url).hostname or ""
        cfg = self._cfg()
        try:
            status, raw = await guarded_request(
                "GET",
                url,
                allow_hosts=[host],
                max_redirects=3,
                timeout_s=cfg.timeout_s,
                limit=cfg.max_catalog_bytes,
                transport=self.svc.stremio_transport,
                resolver=self.svc.stremio_resolver or system_resolver,
            )
        except UrlRejected as exc:
            raise StremioError("The add-on address was refused.", reason="service") from exc
        except RequestTooLarge:
            raise StremioError("The add-on catalog was too large.", reason="service") from None
        except Exception as exc:  # noqa: BLE001 - transport errors carry the add-on address: say only the kind
            raise StremioError("The add-on could not be reached.", reason="service") from exc

        if status >= 400:
            raise StremioError(f"The add-on answered HTTP {status}.", reason="service")
        try:
            metas = json.loads(raw).get("metas")
        except (ValueError, AttributeError):
            metas = None
        if not isinstance(metas, list):
            raise StremioError("The add-on answered in an unexpected format.", reason="format")

        items = [item for item in (poster_item(meta) for meta in metas) if item]
        return items[: cfg.max_catalog_items]
