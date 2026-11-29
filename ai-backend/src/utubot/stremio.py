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
from urllib.parse import urlsplit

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


class StremioClient:
    """Logs in to Stremio and reads the library. Every host is held to the address guard."""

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

    async def put_library_items(self, auth_key: str, items: list[dict[str, Any]]) -> list[Any]:
        """Write libraryItem updates to the owner's Stremio library (``datastorePut``).

        stremio-core ``DatastoreRequest::Write`` (``src/types/api/request.rs``, serialized as
        ``{"type":"DatastorePut","authKey","collection":"libraryItem","items"}``) answered with an
        ``APIResult`` whose ``result`` carries the stored items back (their ``_id`` and ``_mtime``,
        so the caller can tell a write it made apart from a later Stremio edit). The items are the
        u·tubot mirror of the films states: ``want_to_watch`` is the libraryItem's ``removed`` flag
        (``false`` to add, ``true`` to remove), ``watched`` is ``state.timesWatched`` /
        ``state.flaggedWatched`` (a movie) or the series ``state.watched`` bitfield "where supported".
        """
        if not items:
            return []

        result = await self._post(
            self.cfg.datastore_put_url,
            {
                "type": "DatastorePut",
                "authKey": auth_key,
                "collection": LIBRARY_COLLECTION,
                "items": items,
            },
            limit=self.cfg.max_library_bytes,
            too_large="The Stremio library write was too large.",
        )

        stored = result.get("libraryItem") if isinstance(result, dict) else result
        return stored if isinstance(stored, list) else [stored] if stored else []

    async def addon_collection(self, auth_key: str) -> list[dict[str, Any]]:
        """The raw add-on descriptors of the account, in the order Stremio shows them.

        Source: stremio-core ``APIRequest::AddonCollectionGet { auth_key, update }``
        (``src/types/api/request.rs``, serialized as ``{"type":"AddonCollectionGet","authKey",
        "update"}``) answered with ``CollectionResponse { addons: Vec<Descriptor>, last_modified }``
        (``src/types/api/response.rs``); a ``Descriptor`` is ``{manifest, transportUrl, flags}``.
        """
        result = await self._post(
            self.cfg.addon_collection_url,
            {"type": "AddonCollectionGet", "authKey": auth_key, "update": True},
            limit=self.cfg.max_library_bytes,
            too_large="The Stremio add-on list was too large.",
        )
        addons = result.get("addons") if isinstance(result, dict) else None

        if not isinstance(addons, list):
            raise StremioError("Stremio answered in an unexpected format.", reason="format")

        return [addon for addon in addons if isinstance(addon, dict)]


def _api_error(error: dict[str, Any]) -> str:
    """The message of a Stremio ``{"error": {"message", "code"}}`` answer, when it has one."""
    message = error.get("message")

    return message.strip() if isinstance(message, str) else ""
