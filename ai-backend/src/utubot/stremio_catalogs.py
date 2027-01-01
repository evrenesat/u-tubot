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

import asyncio
import json
import re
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
SEARCH_RANK_WINDOW = 5
MAX_SEARCH_TEXT = 100
MIN_POSTER_ROW = 10
SCORE_EXACT = 3
SCORE_SERIES_OF = 2
SCORE_PREFIX = 1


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

    def public(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "addon": self.addon,
            "type": self.type,
            "title": self.title,
            "genres": self.genres,
            "pageable": self.pageable,
            "default_genre": self.default_genre,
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


def rows_from_collection(addons: list[dict[str, Any]], limit: int) -> list[CatalogRow]:
    """The rows of an add-on collection, in Stremio's order: add-ons as listed, catalogs as the manifest lists them."""
    rows: list[CatalogRow] = []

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
            supported = {str(name) for name in catalog.get("extraSupported") or []}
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

            if len(rows) >= limit:
                return rows

    return rows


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


@dataclass
class SearchSource:
    """One catalog of an add-on that Stremio searches: the collection's order is kept."""

    addon: str
    base_url: str
    type: str
    catalog_id: str
    name: str


def search_sources(addons: list[dict[str, Any]]) -> list[SearchSource]:
    """The catalogs that declare a ``search`` extra (stremio-core: catalogs with the extra name ``search``), add-ons and catalogs in the
    collection's order. A catalog that requires another extra as well (a genre, last videos) cannot be searched by text alone."""
    found: list[SearchSource] = []

    for descriptor in addons:
        manifest = descriptor.get("manifest")
        base = _base_url(str(descriptor.get("transportUrl") or ""))

        if not isinstance(manifest, dict) or base is None or not _has_catalog_resource(manifest):
            continue

        for catalog in manifest.get("catalogs") or []:
            if (
                not isinstance(catalog, dict)
                or catalog.get("type") not in TYPES
                or not catalog.get("id")
            ):
                continue
            names = {str(e.get("name")) for e in _extra_list(catalog)}
            names |= {str(name) for name in catalog.get("extraSupported") or []}
            required = {str(name) for name in catalog.get("extraRequired") or []}
            required |= {str(e.get("name")) for e in _extra_list(catalog) if e.get("isRequired")}

            if SEARCH_EXTRA in names and required <= {SEARCH_EXTRA}:
                found.append(
                    SearchSource(
                        addon=str(manifest.get("name") or ""),
                        base_url=base,
                        type=str(catalog["type"]),
                        catalog_id=str(catalog["id"]),
                        name=str(catalog.get("name") or catalog["id"]),
                    )
                )

    return found


def search_url(source: SearchSource, text: str) -> str:
    return f"{source.base_url}/catalog/{source.type}/{quote(source.catalog_id, safe='')}/{SEARCH_EXTRA}={quote(text, safe='')}.json"


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def match_score(items: list[dict[str, Any]], text: str) -> int:
    """How well the top of a result row matches the query: an exact title weighs most, then a title that continues the query as a
    sub-title ("Dexter: New Blood"), then any title that starts with it. Only the first few results count, in the add-on's own order."""
    query = _words(text)
    score = 0

    for item in items[:SEARCH_RANK_WINDOW]:
        name = _words(str(item.get("name") or ""))
        if name == query:
            score += SCORE_EXACT
        elif query and name.startswith(query):
            continues = re.match(r"\W*[:\-]", str(item.get("name") or "")[len(text.strip()) :])
            score += SCORE_SERIES_OF if continues else SCORE_PREFIX

    return score


def tidy_posters(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Titles without a poster go to the end of the row; they are dropped when the row already has enough with one."""
    with_poster = [item for item in items if item.get("poster")]
    without = [item for item in items if not item.get("poster")]
    return with_poster if len(with_poster) >= MIN_POSTER_ROW else with_poster + without


def build_search_rows(
    results: list[tuple[SearchSource, list[dict[str, Any]]]], text: str
) -> list[dict[str, Any]]:
    """Movies and Series (the first add-on that searches each type, Cinemeta for most accounts), the better match first (series on
    a tie goes second), then the other add-ons' search rows in the collection's order."""
    primary: dict[str, dict[str, Any]] = {}
    extra: list[dict[str, Any]] = []

    for source, items in results:
        items = tidy_posters(items)
        if not items:
            continue
        row = {
            "key": f"{source.addon}:{source.type}:{source.catalog_id}",
            "addon": source.addon,
            "type": source.type,
            "items": items,
        }
        if source.type in primary:
            row["title"] = f"{source.addon} - {source.name} - {TYPE_LABELS[source.type]}"
            extra.append(row)
        else:
            row["title"] = TYPE_LABELS[source.type]
            primary[source.type] = row

    ordered = sorted(
        primary.values(),
        key=lambda row: (-match_score(row["items"], text), row["type"] != "movie"),
    )
    return ordered + extra


class FilmsCatalogs:
    def __init__(self, svc: Any, *, clock: Any = time.time) -> None:
        self.svc = svc
        self.clock = clock
        self._rows: dict[str, tuple[float, list[CatalogRow]]] = {}
        self._pages: dict[tuple[str, str, int, str], tuple[float, list[dict[str, Any]]]] = {}
        self._own: dict[str, bool] = {}
        self._public: tuple[str, float, list[dict[str, Any]]] | None = None

    def _cfg(self):
        return self.svc.cfg.films.stremio

    def _client(self) -> StremioClient:
        return StremioClient(
            self._cfg(),
            transport=self.svc.stremio_transport,
            resolver=self.svc.stremio_resolver or system_resolver,
        )

    def _auth_key(self, user: str) -> str | None:
        return self.svc.secrets.get(user, "films_stremio_auth") if self.svc.secrets else None

    def refresh(self, user: str) -> None:
        """Drop what is cached for the user: the rows are read again at the next request."""
        self._rows.pop(user, None)
        self._public = None
        for key in [k for k in self._pages if k[0] == user]:
            del self._pages[key]

    async def _addons(self, user: str) -> list[dict[str, Any]]:
        """The user's Stremio add-ons, or the public catalogue alone for an account without a Stremio login."""
        auth_key = self._auth_key(user)
        if auth_key:
            return await self._client().addon_collection(auth_key)

        url = self.svc.cfg.films.meta_url.strip().rstrip("/") + MANIFEST_SUFFIX
        cached = self._public
        now = self.clock()
        if cached and cached[0] == url and now - cached[1] < self._cfg().catalog_rows_ttl_s:
            return cached[2]
        try:
            manifest = await self._get_json(url)
            if not isinstance(manifest, dict):
                raise StremioError("The add-on answered in an unexpected format.", reason="format")
        except StremioError:
            if cached and cached[0] == url:
                return cached[2]
            raise
        addons = [{"manifest": manifest, "transportUrl": url}]
        self._public = (url, now, addons)
        return addons

    async def rows(self, user: str) -> list[CatalogRow]:
        own = bool(self._auth_key(user))
        if self._own.get(user, own) != own:  # Stremio was connected or removed since: other add-ons
            self.refresh(user)
        self._own[user] = own
        cached = self._rows.get(user)
        now = self.clock()
        if cached and now - cached[0] < self._cfg().catalog_rows_ttl_s:
            return cached[1]

        try:
            addons = await self._addons(user)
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

    async def search(self, user: str, text: str) -> list[dict[str, Any]]:
        """The search rows of the user's own add-ons (those with a ``search`` extra), in the add-ons' own order. An add-on that does not
        answer is left out; when none answers, that is the error."""
        text = " ".join(text.split())[:MAX_SEARCH_TEXT]
        if not text:
            return []

        addons = await self._addons(user)
        sources = search_sources(addons)[: self._cfg().max_catalog_rows]
        outcomes = await asyncio.gather(
            *(self._fetch_url(search_url(s, text)) for s in sources), return_exceptions=True
        )
        results = [(s, o) for s, o in zip(sources, outcomes, strict=True) if isinstance(o, list)]

        if sources and not results:
            raise next(o for o in outcomes if isinstance(o, StremioError))
        return build_search_rows(results, text)

    async def _fetch(self, row: CatalogRow, skip: int, genre: str) -> list[dict[str, Any]]:
        return await self._fetch_url(page_url(row, skip, genre))

    async def _get_json(self, url: str) -> Any:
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
            return json.loads(raw)
        except ValueError:
            raise StremioError(
                "The add-on answered in an unexpected format.", reason="format"
            ) from None

    async def _fetch_url(self, url: str) -> list[dict[str, Any]]:
        answer = await self._get_json(url)
        metas = answer.get("metas") if isinstance(answer, dict) else None
        if not isinstance(metas, list):
            raise StremioError("The add-on answered in an unexpected format.", reason="format")

        items = [item for item in (poster_item(meta) for meta in metas) if item]
        return items[: self._cfg().max_catalog_items]
