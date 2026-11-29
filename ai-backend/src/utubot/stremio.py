"""The owner's Stremio account for the films library: log in and read the watch state.

The server logs in once with the owner's email and password (``POST https://api.strem.io/api/login``,
``{"type":"Login","email","password","facebook":false}``), keeps only the returned ``authKey``
(encrypted in the secret store, see ``secretstore.py``), and never stores or logs the password. The
library is read with ``POST https://api.strem.io/api/datastoreGet``
(``{"authKey","collection":"libraryItem","ids":[],"all":true}``); the answer is a list of library
items. Each maps to a u·tubot film or episode by its IMDb id, carrying the resume position
(``state.timeOffset``, milliseconds) and the watched state.

The shapes follow the public stremio-core types (``src/types/api/request.rs``,
``src/types/api/response.rs``, ``src/types/library/library_item.rs`` and
``stremio-watched-bitfield``), recorded as fixtures with no real account in tests. The transport is
injected and the endpoints are fixed public hosts held to the address guard
(``docs/development.md``, the "no real service" rule).

Watched episodes (``state.watched``) are a ``WatchedField``: ``{anchor_video_id}:{anchor_length}:
{base64(zlib(bitfield))}``. Bit ``i`` is the ``i``-th video of the series, sorted by season, episode
and release date, and that video list is not in the library answer. Without it only two things are
certain: the anchor (the last watched video, at bit ``anchor_length - 1``) and, when the anchor is in
season 1 at index ``episode - 1`` (no specials or gaps before it), that bit ``i`` is episode
``i + 1`` of season 1. Those are mapped; any other bit is not guessed.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import zlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from .config import StremioConfig
from .urlguard import (
    RequestTooLarge,
    Resolver,
    UrlRejected,
    guarded_request,
    system_resolver,
)

# Stremio ids: a movie is the IMDb id, an episode is <imdb>:<season>:<episode>.
IMDB_ID_RE = re.compile(r"^tt\d{5,10}$")
EPISODE_ID_RE = re.compile(r"^(tt\d{5,10}):(\d{1,3}):(\d{1,4})$")
LIBRARY_COLLECTION = "libraryItem"
MS_PER_S = 1000
# stremio-core sets timeOffset to 1 ms when it advances to the next episode; that is no resume.
MIN_RESUME_MS = 1000
# A watched bitfield of this many bytes covers 8 times as many videos; no series comes near it.
MAX_BITFIELD_BYTES = 64 * 1024
SERIES_TYPE = "series"
MOVIE_TYPE = "movie"
WATCHED_PARTS = 3
FIRST_SEASON = 1
# stremio-core CATALOG_PREVIEW_SIZE (src/constants.rs): the Continue watching list is cut here.
CONTINUE_WATCHING_LIMIT = 100
OTHER_TYPE = "other"
ADDON_COLLECTION_TYPE = "AddonCollectionGet"
MANIFEST_SUFFIX = "/manifest.json"
SEARCH_EXTRA = "search"
SKIP_EXTRA = "skip"
CATALOG_TYPES = {MOVIE_TYPE, SERIES_TYPE}
# The home row description and name are trimmed; an add-on may send a whole article.
MAX_NAME_CHARS = 300
MAX_DESCRIPTION_CHARS = 1200
MAX_RELEASE_CHARS = 80
MAX_EXTRA_CHARS = 80


class StremioError(RuntimeError):
    """A Stremio API failure. The message is plain words the TV or the page shows."""

    def __init__(self, message: str, *, reason: str = "error") -> None:
        super().__init__(message)
        self.message = message
        self.reason = reason


@dataclass
class WatchedField:
    """A decoded ``state.watched``: the anchor video, its 1-based position, and the set bits."""

    anchor_video: str
    anchor_length: int
    bits: bytes

    def get(self, index: int) -> bool:
        byte = index // 8

        return 0 <= index and byte < len(self.bits) and bool((self.bits[byte] >> (index % 8)) & 1)


def parse_watched_field(raw: Any) -> WatchedField | None:
    """Decode a stremio-core ``WatchedField`` string, or None when it is empty or malformed."""
    if not isinstance(raw, str) or not raw:
        return None

    # The anchor id may itself contain ":" (tt123:1:5), so the last two parts are popped off.
    parts = raw.split(":")

    if len(parts) < WATCHED_PARTS:
        return None

    encoded = parts.pop()

    try:
        length = int(parts.pop())
        packed = base64.b64decode(encoded, validate=True)
        inflater = zlib.decompressobj()
        bits = inflater.decompress(packed, MAX_BITFIELD_BYTES)
    except (ValueError, binascii.Error, zlib.error):
        return None

    if length < 1 or inflater.unconsumed_tail:
        return None

    return WatchedField(anchor_video=":".join(parts), anchor_length=length, bits=bits)


@dataclass
class LibraryItem:
    """One ``libraryItem`` of the Stremio datastore, with its watch state."""

    id: str
    type: str
    name: str
    poster: str
    removed: bool = False
    temp: bool = False
    mtime_ms: int = 0
    time_offset_ms: int = 0
    duration_ms: int = 0
    times_watched: int = 0
    flagged_watched: int = 0
    video_id: str = ""
    watched: WatchedField | None = None
    last_watched: str = ""

    @classmethod
    def parse(cls, raw: Any) -> LibraryItem | None:
        if not isinstance(raw, dict):
            return None

        item_id = raw.get("_id")
        name = str(raw.get("name") or "").strip()

        if not isinstance(item_id, str) or not item_id or not name:
            return None

        state = raw.get("state")
        state = state if isinstance(state, dict) else {}

        return cls(
            id=item_id,
            type=str(raw.get("type") or ""),
            name=name,
            poster=str(raw.get("poster") or ""),
            removed=bool(raw.get("removed")),
            temp=bool(raw.get("temp")),
            mtime_ms=iso_to_ms(raw.get("_mtime")),
            time_offset_ms=_non_negative_int(state.get("timeOffset")),
            duration_ms=_non_negative_int(state.get("duration")),
            times_watched=_non_negative_int(state.get("timesWatched")),
            flagged_watched=_non_negative_int(state.get("flaggedWatched")),
            video_id=str(state.get("video_id") or ""),
            watched=parse_watched_field(state.get("watched")),
            last_watched=str(state.get("lastWatched") or ""),
        )


def iso_to_ms(value: Any) -> int:
    """Epoch milliseconds of a Stremio ISO timestamp (``2026-11-20T19:30:00.000Z``); 0 when unreadable."""
    if not isinstance(value, str) or not value:
        return 0

    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * MS_PER_S)
    except ValueError:
        return 0


def _non_negative_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0

    return max(0, int(value))


@dataclass
class FilmImport:
    """One library item mapped to a u·tubot film or episode, ready for the TV's store."""

    id: str
    type: str
    title_id: str
    name: str
    poster: str
    season: int
    episode: int
    position_ms: int
    watched: bool
    last_watched: str = ""
    last_watched_ms: int = 0

    @property
    def is_episode(self) -> bool:
        return self.season > 0 or self.episode > 0


def parse_episode_id(resource_id: str) -> tuple[str, int, int] | None:
    """`(imdb, season, episode)` of a series video id, or None for a movie id or anything else."""
    match = EPISODE_ID_RE.match(resource_id or "")

    return (match.group(1), int(match.group(2)), int(match.group(3))) if match else None


def watched_episodes(item: LibraryItem) -> set[tuple[int, int]]:
    """The `(season, episode)` pairs the watched bitfield proves watched (see the module notes)."""
    field = item.watched
    anchor = parse_episode_id(field.anchor_video) if field else None

    if field is None or anchor is None or anchor[0] != item.id:
        return set()

    _, season, episode = anchor
    anchor_index = field.anchor_length - 1
    watched: set[tuple[int, int]] = set()

    if field.get(anchor_index):
        watched.add((season, episode))

    if season == FIRST_SEASON and anchor_index == episode - 1:
        watched.update(
            (FIRST_SEASON, index + 1) for index in range(anchor_index + 1) if field.get(index)
        )

    return watched


def map_item(item: LibraryItem) -> list[FilmImport]:
    """The u·tubot entries of one Stremio library item.

    A movie is one film entry with its resume position, watched once it was played to the end
    (``timesWatched`` or ``flaggedWatched``). A series gets one watched entry per episode the
    bitfield proves watched, and a resume entry for the episode in ``state.video_id`` with its
    ``timeOffset``. All entries keep the IMDb id so the TV can show them and look up the runtime.
    """

    def entry(
        item_id: str, season: int, episode: int, position_ms: int, watched: bool
    ) -> FilmImport:
        return FilmImport(
            id=item_id,
            type=item.type,
            title_id=item.id,
            name=item.name,
            poster=item.poster,
            season=season,
            episode=episode,
            position_ms=position_ms,
            watched=watched,
            last_watched=item.last_watched,
            last_watched_ms=iso_to_ms(item.last_watched),
        )

    if item.type != SERIES_TYPE:
        return [
            entry(
                item.id,
                0,
                0,
                item.time_offset_ms,
                item.times_watched > 0 or item.flagged_watched > 0,
            )
        ]

    by_id = {
        f"{item.id}:{season}:{number}": entry(
            f"{item.id}:{season}:{number}", season, number, 0, True
        )
        for season, number in sorted(watched_episodes(item))
    }
    current = parse_episode_id(item.video_id)

    if item.time_offset_ms >= MIN_RESUME_MS:
        if current is not None and current[0] == item.id:
            resume = by_id.get(item.video_id) or entry(
                item.video_id, current[1], current[2], 0, False
            )
            resume.position_ms = item.time_offset_ms
            by_id[item.video_id] = resume
        else:
            by_id[item.id] = entry(item.id, 0, 0, item.time_offset_ms, False)

    return list(by_id.values())


def parse_all(payload: Any) -> list[LibraryItem]:
    """Every library item of a ``datastoreGet`` result (a list), removed and temporary ones too."""
    if not isinstance(payload, list):
        return []

    items = (LibraryItem.parse(raw) for raw in payload)

    return [item for item in items if item is not None]


def parse_library(payload: Any) -> list[LibraryItem]:
    """The library items of a ``datastoreGet`` result (a list), in order; removed ones are left out."""
    return [item for item in parse_all(payload) if not item.removed]


@dataclass
class ContinueEntry:
    """One card of Stremio's Continue watching: the library item and the video it stands on."""

    id: str
    type: str
    title_id: str
    name: str
    poster: str
    season: int
    episode: int
    position_ms: int
    duration_ms: int
    mtime_ms: int


def is_in_continue_watching(item: LibraryItem) -> bool:
    """Stremio's own rule, ``LibraryItem::is_in_continue_watching`` in stremio-core
    (``src/types/library/library_item.rs``): not of type ``other``, not removed (a removed item
    that is ``temp`` counts), and ``state.timeOffset`` above zero. Watching a series to its end
    advances ``state.video_id`` to the next episode and sets ``timeOffset`` to 1 ms
    (``advance_to_video``), so a series with a queued next episode passes the same test; a movie
    that was finished or marked watched has ``timeOffset`` 0 and leaves. Live items (``tv``) are
    excluded by the model (``!item.is_live()``).
    """
    return (
        item.type in (MOVIE_TYPE, SERIES_TYPE)
        and (not item.removed or item.temp)
        and item.time_offset_ms > 0
    )


def continue_watching(payload: Any) -> list[ContinueEntry]:
    """The Continue watching list of a library: the items passing the rule, newest ``_mtime`` first.

    This is ``library_items_update`` in ``src/models/continue_watching_preview.rs``: filter, order
    by modification time (descending; the notification release date it also uses needs a
    notifications feed this server does not read), keep ``CATALOG_PREVIEW_SIZE`` (100). Items
    whose id is not an IMDb id cannot be played here and are left out.
    """
    entries: list[ContinueEntry] = []

    for item in parse_all(payload):
        if not is_in_continue_watching(item) or not IMDB_ID_RE.match(item.id):
            continue

        episode = parse_episode_id(item.video_id) if item.type == SERIES_TYPE else None
        on_episode = episode is not None and episode[0] == item.id
        entries.append(
            ContinueEntry(
                id=item.video_id if on_episode else item.id,
                type=item.type,
                title_id=item.id,
                name=item.name,
                poster=item.poster,
                season=episode[1] if on_episode and episode else 0,
                episode=episode[2] if on_episode and episode else 0,
                position_ms=item.time_offset_ms,
                duration_ms=item.duration_ms,
                mtime_ms=item.mtime_ms,
            )
        )

    entries.sort(key=lambda entry: entry.mtime_ms, reverse=True)

    return entries[:CONTINUE_WATCHING_LIMIT]


def map_library(payload: Any) -> tuple[list[FilmImport], int]:
    """Every library item mapped, and the count that could not be mapped to an IMDb id."""
    mapped: list[FilmImport] = []
    unmapped = 0

    for item in parse_library(payload):
        if not IMDB_ID_RE.match(item.id) or item.type not in (MOVIE_TYPE, SERIES_TYPE):
            unmapped += 1
            continue

        mapped.extend(map_item(item))

    return mapped, unmapped


def _text(value: Any, limit: int) -> str | None:
    """A trimmed string from an add-on's answer, or None when it is absent or not a string."""
    if not isinstance(value, str):
        return None

    value = value.strip()

    return value[:limit] if value else None


def addon_base_url(transport_url: Any) -> str | None:
    """The add-on's base URL: its ``transportUrl`` without ``/manifest.json`` or a trailing slash."""
    if not isinstance(transport_url, str):
        return None

    url = transport_url.strip()

    if not url:
        return None

    if url.endswith(MANIFEST_SUFFIX):
        url = url[: -len(MANIFEST_SUFFIX)]

    return url.rstrip("/") or None


def catalog_extra_names(catalog: dict[str, Any]) -> set[str]:
    names = set()

    for extra in catalog.get("extra") or []:
        if isinstance(extra, dict) and isinstance(extra.get("name"), str):
            names.add(extra["name"])

    for name in catalog.get("extraSupported") or []:
        if isinstance(name, str):
            names.add(name)

    return names


def catalog_fetch_url(
    transport_url: str, catalog_type: str, catalog_id: str, *, skip: int | None = None
) -> str:
    """The add-on catalog URL (the Stremio addon protocol), with ``skip`` only when asked."""
    base = addon_base_url(transport_url) or ""
    url = f"{base}/catalog/{quote(catalog_type, safe='')}/{quote(catalog_id, safe='')}.json"

    return f"{url}?skip={skip}" if skip else url


@dataclass
class CatalogDescriptor:
    """One catalog an installed add-on declares, in the owner's Stremio order."""

    addon: str
    transport_url: str
    type: str
    id: str
    name: str
    skip: bool


def parse_addon_collection(raw: Any, limit: int) -> list[CatalogDescriptor]:
    """The home catalogs of an ``AddonCollectionGet`` answer, in the order Stremio lists them."""
    addons = raw.get("addons") if isinstance(raw, dict) else raw

    if not isinstance(addons, list):
        raise StremioError("Stremio answered in an unexpected format.", reason="format")

    found: list[CatalogDescriptor] = []

    for entry in addons:
        if not isinstance(entry, dict):
            continue

        base = addon_base_url(entry.get("transportUrl"))
        manifest = entry.get("manifest")

        if not base or not isinstance(manifest, dict):
            continue

        addon_name = _text(manifest.get("name"), MAX_NAME_CHARS) or "Add-on"

        for catalog in manifest.get("catalogs") or []:
            if len(found) >= limit:
                return found

            if not isinstance(catalog, dict):
                continue

            catalog_type = _text(catalog.get("type"), MAX_EXTRA_CHARS)
            catalog_id = _text(catalog.get("id"), MAX_EXTRA_CHARS)

            if catalog_type not in CATALOG_TYPES or not catalog_id:
                continue

            extras = catalog_extra_names(catalog)

            # A search-only catalog is not a home row (stremio-core asks it only for a query).
            if SEARCH_EXTRA in extras:
                continue

            found.append(
                CatalogDescriptor(
                    addon=addon_name,
                    transport_url=base,
                    type=catalog_type,
                    id=catalog_id,
                    name=_text(catalog.get("name"), MAX_NAME_CHARS) or addon_name,
                    skip=SKIP_EXTRA in extras,
                )
            )

    return found


def map_catalog_meta(meta: Any) -> dict[str, Any] | None:
    """One catalog item in the fields the films home shows, or None for an unusable id/type."""
    if not isinstance(meta, dict):
        return None

    item_id = _text(meta.get("id"), MAX_EXTRA_CHARS)
    item_type = _text(meta.get("type"), MAX_EXTRA_CHARS)

    # Details and streams are looked up by IMDb id, so a title with another id cannot open.
    if not item_id or item_type not in CATALOG_TYPES or not IMDB_ID_RE.match(item_id):
        return None

    name = _text(meta.get("name"), MAX_NAME_CHARS)

    if not name:
        return None

    rating = meta.get("imdbRating")
    rating_text = str(rating).strip()[:MAX_EXTRA_CHARS] if rating is not None else None

    return {
        "id": item_id,
        "type": item_type,
        "name": name,
        "poster": _text(meta.get("poster"), 2048),
        "background": _text(meta.get("background"), 2048),
        "description": _text(meta.get("description"), MAX_DESCRIPTION_CHARS),
        "release_info": _text(meta.get("releaseInfo"), MAX_RELEASE_CHARS),
        "rating": rating_text or None,
        "runtime": _text(meta.get("runtime"), MAX_EXTRA_CHARS),
    }


def catalog_meta_list(raw: Any) -> list[Any]:
    """The ``metas`` list of a catalog answer, or a format error."""
    meta_list = raw.get("metas") if isinstance(raw, dict) else None

    if not isinstance(meta_list, list):
        raise StremioError("The add-on answered in an unexpected format.", reason="format")

    return meta_list


def parse_catalog_metas(raw: Any) -> list[dict[str, Any]]:
    """The usable items of a catalog answer (``{"metas":[...]}``)."""
    items = [map_catalog_meta(meta) for meta in catalog_meta_list(raw)]

    return [item for item in items if item is not None]


@dataclass
class CatalogPage:
    """One catalog page: its usable items, whether the add-on may have more, and the next skip."""

    items: list[dict[str, Any]]
    has_more: bool
    next_skip: int


class StremioClient:
    """Logs in to Stremio, reads the library and reads the installed add-ons' catalogs."""

    def __init__(
        self,
        cfg: StremioConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self.cfg = cfg
        self._transport = transport
        self._resolver = resolver

    async def _post(self, url: str, body: dict[str, Any], *, limit: int, too_large: str) -> Any:
        """The ``result`` of one Stremio API call. An ``error`` answer raises an auth error."""
        host = urlsplit(url).hostname or ""

        try:
            status, raw = await guarded_request(
                "POST",
                url,
                allow_hosts=[host],
                max_redirects=3,
                timeout_s=self.cfg.timeout_s,
                limit=limit,
                transport=self._transport,
                resolver=self._resolver,
                json_body=body,
            )
        except UrlRejected as exc:
            raise StremioError("The Stremio address was refused.", reason="service") from exc
        except RequestTooLarge:
            raise StremioError(too_large, reason="service") from None
        except httpx.HTTPError as exc:
            raise StremioError(
                "The Stremio server could not be reached.", reason="service"
            ) from exc

        try:
            data = json.loads(raw)
        except ValueError:
            data = None

        if isinstance(data, dict) and isinstance(data.get("error"), dict):
            detail = _api_error(data["error"])
            raise StremioError(
                detail or "Stremio refused the request. Check the email and password.",
                reason="auth",
            )
        if status >= 400:
            raise StremioError(f"Stremio answered HTTP {status}.", reason="service")
        if not isinstance(data, dict) or "result" not in data:
            raise StremioError("Stremio answered in an unexpected format.", reason="format")

        return data["result"]

    async def login(self, email: str, password: str) -> str:
        """The auth key for an email and password. The password is never returned or logged."""
        result = await self._post(
            self.cfg.auth_url,
            {"type": "Login", "email": email, "password": password, "facebook": False},
            limit=65_536,
            too_large="The Stremio answer was too large.",
        )
        auth = result.get("authKey") if isinstance(result, dict) else None

        if not isinstance(auth, str) or not auth.strip():
            raise StremioError("Stremio did not return an account key.", reason="auth")

        return auth.strip()

    async def library(self, auth_key: str) -> list[Any]:
        """The raw ``libraryItem`` list for an auth key."""
        result = await self._post(
            self.cfg.datastore_url,
            {"authKey": auth_key, "collection": LIBRARY_COLLECTION, "ids": [], "all": True},
            limit=self.cfg.max_library_bytes,
            too_large="The Stremio library was too large.",
        )

        if not isinstance(result, list):
            raise StremioError("Stremio answered in an unexpected format.", reason="format")

        return result

    async def addon_collection(self, auth_key: str) -> Any:
        """The raw ``addonCollectionGet`` result: the add-ons the owner has installed."""
        return await self._post(
            self.cfg.addon_collection_url,
            {"type": ADDON_COLLECTION_TYPE, "authKey": auth_key, "update": True},
            limit=self.cfg.max_library_bytes,
            too_large="The Stremio add-on list was too large.",
        )

    async def catalog(
        self,
        descriptor: CatalogDescriptor,
        *,
        skip: int = 0,
        page_size: int | None = None,
    ) -> CatalogPage:
        """One page of a catalog, mapped; ``skip`` must be a multiple of the page size."""
        url = catalog_fetch_url(
            descriptor.transport_url,
            descriptor.type,
            descriptor.id,
            skip=skip if skip > 0 and descriptor.skip else None,
        )
        host = urlsplit(url).hostname or ""

        try:
            status, raw = await guarded_request(
                "GET",
                url,
                allow_hosts=[host],
                max_redirects=3,
                timeout_s=self.cfg.timeout_s,
                limit=self.cfg.max_catalog_bytes,
                transport=self._transport,
                resolver=self._resolver,
            )
        except UrlRejected as exc:
            raise StremioError("The add-on address was refused.", reason="service") from exc
        except RequestTooLarge:
            raise StremioError("The add-on answer was too large.", reason="service") from None
        except httpx.HTTPError as exc:
            raise StremioError("The add-on could not be reached.", reason="service") from exc

        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise StremioError(
                "The add-on answered in an unexpected format.", reason="format"
            ) from exc

        if status >= 400:
            raise StremioError(f"The add-on answered HTTP {status}.", reason="service")

        meta_list = catalog_meta_list(data)
        items = [item for item in (map_catalog_meta(meta) for meta in meta_list) if item]

        if page_size is None:
            return CatalogPage(items=items, has_more=False, next_skip=0)

        has_more = len(meta_list) >= page_size

        return CatalogPage(
            items=items[:page_size],
            has_more=has_more,
            next_skip=skip + page_size if has_more else 0,
        )


def _api_error(error: dict[str, Any]) -> str:
    """The message of a Stremio ``{"error": {"message", "code"}}`` answer, when it has one."""
    message = error.get("message")

    return message.strip() if isinstance(message, str) else ""
