"""The two-way sync of the films library states with the owner's Stremio library.

The u·tubot server is the source of truth (``film_states.py``). This module is the mirror to Stremio:

- **Outbound** (the server's ``tv``/``web`` changes -> Stremio). ``want_to_watch`` is the libraryItem's
  ``removed`` flag (``false`` to add, ``true`` to remove); ``watched`` is ``state.timesWatched`` /
  ``state.flaggedWatched`` for a movie, or the series ``state.watched`` bitfield where the video order
  is known. ``liked`` and ``disliked`` stay u·tubot-only and are never written.
- **Inbound** (Stremio's library -> the server). Read on the daily/import sync and on Films open, applied
  with origin ``stremio`` and the item's ``_mtime``. The newest change wins (``FilmStates.set``): a change
  the server made itself, whose ``_mtime`` is no newer than the time it pushed it, is not applied again.

The guard (``film_stremio_sync_state.last_at_ms``) is advanced to the ``_mtime`` Stremio assigned to a write
or to the newest inbound change, so a read of what the server just pushed is not mistaken for a Stremio edit.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from .db import Database
from .film_states import WANT_TO_WATCH, WATCHED, FilmStates
from .stremio import IMDB_ID_RE, LibraryItem, StremioClient, watched_episodes
from .urlguard import system_resolver

MS_PER_S = 1000
ORIGIN_STREMIO = "stremio"
# The states the server mirrors to Stremio. Liked and disliked have no Stremio field (see the contract).
SYNCED_STATES = (WANT_TO_WATCH, WATCHED)


def _now_ms() -> int:
    return int(time.time() * MS_PER_S)


def _iso_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _iso_to_ms(value: str) -> int:
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * MS_PER_S)
    except ValueError:
        return 0


def _max_mtime(stored: list[Any]) -> int:
    """The newest ``_mtime`` Stremio assigned to what we pushed, or now (a stand-in answer has none)."""
    latest = 0
    for item in stored:
        raw = item.get("libraryItem", item) if isinstance(item, dict) else item
        ms = _iso_to_ms(_iso_or_none(raw.get("_mtime"))) if isinstance(raw, dict) else 0
        latest = max(latest, ms)
    return latest or _now_ms()


def derive_from_library(raw_library: list[Any]) -> list[dict[str, Any]]:
    """Stremio's library as films-state changes (origin ``stremio``).

    ``want_to_watch`` is a present (``removed`` false) or gone (``removed`` true) IMDb title. ``watched``
    is ``timesWatched``/``flaggedWatched`` for a movie (on or off) and, for a series, one watched entry per
    episode the ``watched`` bitfield proves (``stremio.watched_episodes``). The time is the item's ``_mtime``.
    """
    out: list[dict[str, Any]] = []

    for raw in raw_library:
        item = LibraryItem.parse(raw)
        if item is None or not IMDB_ID_RE.match(item.id or ""):
            continue

        at_ms = item.mtime_ms or _now_ms()
        kind = item.type or ("series" if item.video_id else "movie")

        out.append(
            {
                "title_id": item.id,
                "state": WANT_TO_WATCH,
                "on": not item.removed,
                "video_id": "",
                "type": kind,
                "at_ms": at_ms,
            }
        )

        if kind == "series":
            for season, episode in sorted(watched_episodes(item)):
                out.append(
                    {
                        "title_id": item.id,
                        "state": WATCHED,
                        "on": True,
                        "video_id": f"{item.id}:{season}:{episode}",
                        "type": "series",
                        "at_ms": at_ms,
                    }
                )
        else:
            watched = item.times_watched > 0 or item.flagged_watched > 0
            out.append(
                {
                    "title_id": item.id,
                    "state": WATCHED,
                    "on": watched,
                    "video_id": "",
                    "type": kind,
                    "at_ms": at_ms,
                }
            )

    return out


def build_put_item(change: dict[str, Any], base_by_id: dict[str, Any]) -> dict[str, Any] | None:
    """One Stremio libraryItem update for a ``tv``/``web`` state change, or None for liked/disliked.

    ``want_to_watch`` sets ``removed`` (``false`` adds the title with its name and poster, ``true`` removes
    it). ``watched`` merges ``state.timesWatched``/``flaggedWatched`` into the current libraryItem (kept so a
    resume position or poster the server did not set survives), creating the item when it does not exist yet.
    """
    title_id = change["title_id"]
    state = change["state"]
    on = change["on"]

    if state == WANT_TO_WATCH:
        item: dict[str, Any] = {"_id": title_id, "removed": not on}
        if on:
            item["type"] = change.get("type") or "movie"
            if change.get("name"):
                item["name"] = change["name"]
            if change.get("poster"):
                item["poster"] = change["poster"]
        return item

    if state == WATCHED:
        base = dict(base_by_id.get(title_id, {}))
        base["_id"] = title_id
        base["type"] = change.get("type") or base.get("type") or "movie"
        base["removed"] = False
        st = base.setdefault("state", {})
        if on:
            st["flaggedWatched"] = 1
            st["timesWatched"] = (int(st.get("timesWatched") or 0)) + 1
        else:
            st["flaggedWatched"] = 0
            st["timesWatched"] = 0
        return base

    return None  # liked and disliked stay in u·tubot; Stremio has no like or dislike


class FilmsStateStremioSync:
    """The per-user mirror of the films states to the owner's Stremio library."""

    def __init__(self, svc: Any) -> None:
        self.svc = svc
        self.db: Database = svc.db
        self.states = FilmStates(svc.db)

    def _client(self) -> StremioClient:
        return StremioClient(
            self.svc.cfg.films.stremio,
            transport=self.svc.stremio_transport,
            resolver=self.svc.stremio_resolver or system_resolver,
        )

    def _auth_key(self, user: str) -> str | None:
        secrets = self.svc.secrets
        if secrets is None:
            return None
        return secrets.get(user, "films_stremio_auth")

    def enabled(self, user: str) -> bool:
        """Stremio sync is on for the user: the server mirrors the states, otherwise it is the only truth."""
        sync = None
        user_config = self.svc.auth.user_config(user)
        if user_config is not None:
            sync = user_config.policy.stremio_sync
        return bool(sync if sync is not None else True) and self._auth_key(user) is not None

    def _read_state(self, user: str) -> tuple[int, int]:
        row = self.db.one(
            "SELECT last_seq, last_at_ms FROM film_stremio_sync_state WHERE user=?", [user]
        )
        return (int(row["last_seq"]), int(row["last_at_ms"])) if row else (0, 0)

    def _write_state(self, user: str, last_seq: int, last_at_ms: int) -> None:
        self.db.execute(
            "INSERT INTO film_stremio_sync_state(user,last_seq,last_at_ms) VALUES(?,?,?) "
            "ON CONFLICT(user) DO UPDATE SET last_seq=excluded.last_seq, last_at_ms=excluded.last_at_ms",
            [user, last_seq, last_at_ms],
        )

    def pull(self, user: str, raw_library: list[Any]) -> int:
        """Apply Stremio's library to the films states (origin ``stremio``, newest wins). Returns how many changed."""
        _last_seq, guard = self._read_state(user)
        applied = 0
        highest = guard

        for change in derive_from_library(raw_library):
            at_ms = change["at_ms"]
            if at_ms <= guard:
                continue
            self.states.set(
                user,
                change["title_id"],
                change["state"],
                change["on"],
                video_id=change["video_id"],
                type=change["type"],
                origin=ORIGIN_STREMIO,
                at_ms=at_ms,
                now_ms=at_ms,
            )
            applied += 1
            highest = max(highest, at_ms)

        if applied:
            # Advance the guard so a re-read of these Stremio rows is not applied again; the push cursor
            # (last_seq) is left for the outbound step.
            self._write_state(user, _last_seq, highest)

        return applied

    async def push(self, user: str, raw_library: list[Any] | None = None) -> int:
        """Send the server's ``tv``/``web`` changes to Stremio. Returns how many libraryItem updates were written."""
        last_seq, guard = self._read_state(user)
        base_by_id = {
            (it.get("_id") or ""): it
            for it in (raw_library or [])
            if isinstance(it, dict) and it.get("_id")
        }

        feed = self.states.changes(user, last_seq)
        items = [
            build_put_item(change, base_by_id)
            for change in feed["items"]
            if change["origin"] in ("tv", "web") and change["state"] in SYNCED_STATES
        ]
        items = [item for item in items if item is not None]

        if not items:
            return 0

        stored = await self._client().put_library_items(self._auth_key(user), items)
        new_seq = feed["seq"] if feed["items"] else last_seq
        # Advance past what we pushed and to the _mtime Stremio assigned it, so a later re-read of these
        # rows is not applied as a Stremio edit. A failure here leaves the state untouched: retry next round.
        self._write_state(user, new_seq, max(guard, _max_mtime(stored)))
        return len(items)

    async def _library(self, user: str) -> list[Any]:
        """The raw ``libraryItem`` list: the one already kept for the user, fetched from Stremio otherwise."""
        import json

        row = self.db.one("SELECT json FROM films_library WHERE user=?", [user])
        if row is not None:
            try:
                raw = json.loads(row["json"]).get("library")
            except ValueError:
                raw = None
            if isinstance(raw, list) and raw:
                return raw
        auth = self._auth_key(user)
        return await self._client().library(auth) if auth else []

    async def sync(self, user: str) -> tuple[int, int]:
        """Pull Stremio's library in, then push the server's changes out. Returns ``(applied, pushed)``."""
        if not self.enabled(user):
            return 0, 0
        raw = await self._library(user)
        applied = self.pull(user, raw)
        pushed = await self.push(user, raw)
        return applied, pushed
