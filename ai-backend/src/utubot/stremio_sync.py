"""Two-way sync of the films library states and the resume progress with the owner's Stremio library.

The u·tubot server is the source of truth (``film_states.py``, ``film_progress.py``); Stremio is a peer. A
switch per user (``film_prefs.stremio_sync``, off until the owner turns it on) decides whether anything syncs
at all. Two states have a Stremio counterpart:

- ``want_to_watch`` is the library membership of a title: ``libraryItem.removed`` is false
  (stremio-core ``AddToLibrary`` sets ``removed=false, temp=false``; ``RemoveFromLibrary`` sets
  ``removed=true``; ``src/models/ctx/update_library.rs``).
- ``watched`` of a film is ``state.timesWatched`` > 0 (``LibraryItem::watched``; ``mark_as_watched``
  adds 1, sets ``lastWatched`` and zeroes ``timeOffset``, un-marking sets ``timesWatched`` to 0; the
  read side also counts ``flaggedWatched``). ``watched`` of an episode is a bit of ``state.watched``
  (``stremio-watched-bitfield``, see ``stremio.py``).

``liked`` and ``disliked`` have no Stremio field and never leave this server.

Resume progress has one Stremio counterpart per title, the item's own "where you stopped": ``state.video_id``
(an episode of a series; a film has none), ``state.timeOffset`` and ``state.duration`` (milliseconds) and
``state.lastWatched``. Stremio keeps one position per title, so only the newest ``film_progress`` row of a
title takes part (the other episodes keep their rows here). A ``timeOffset`` above 0 and under the minimum
resume (30 s) is Stremio's queued next episode (``advance_to_video`` sets 1 ms); it maps to a pointer row.
``timeOffset`` 0, or a position past the watched share, is "nothing to resume" (level 0).

Conflict rule: the newest change wins. A Stremio state change is dated by the item's ``_mtime`` (Stremio
stamps it on every change of the item, playback included, so it is coarse); its progress by ``lastWatched``
(``_mtime`` when it has none). A u·tubot change is dated by ``changed_ms``. Equal values need nothing. A title
missing from Stremio is "not in the library, never changed" (time 0), so a u·tubot state always goes there.
Writes send back the item as Stremio returned it with only the fields above changed, so unknown fields stay;
a title Stremio lacks that was only played is created the way Stremio does it for a played title it does not
have (``removed=true, temp=true``: Continue watching shows it, the library does not).

Episodes: the bitfield is anchored (``{anchor_video_id}:{anchor_length}:{bits}``; a client shifts the
bits so the anchor lands on the anchor video's place in its own video list), and the video list is not
known here. A bit can therefore be placed only relative to the anchor inside the anchor's own season,
or in a new field. Any other episode stays in u·tubot (counted as ``skipped``); Stremio's other bits are
kept as they are. Stremio proves an episode watched, never unwatched, so only "on" comes in.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import logging
import time
import zlib
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from .film_progress import MIN_RESUME_MS, FilmProgress, Row, is_finished
from .film_states import (
    MOVIE,
    SERIES,
    WANT_TO_WATCH,
    WATCHED,
    FilmStates,
    StateError,
    parse_episode,
)
from .stremio import (
    IMDB_ID_RE,
    MS_PER_S,
    LibraryItem,
    StremioClient,
    StremioError,
    iso_to_ms,
    parse_watched_field,
    watched_episodes,
)

log = logging.getLogger(__name__)

STREMIO_SECRET = "films_stremio_auth"
SYNCED_TYPES = (MOVIE, SERIES)
EMPTY_POSTER_SHAPE = "poster"
# stremio-core ``advance_to_video``: a series that moved on to its next episode keeps ``timeOffset`` 1 ms, which
# still counts for Continue watching (any offset above 0 does) and is no position to resume from.
ADVANCE_OFFSET_MS = 1


@dataclass
class SyncResult:
    """What one round did. ``pulled``/``pushed`` count library states, ``progress_pulled``/``progress_pushed`` resume progress."""

    pulled: int = 0
    pushed: int = 0
    skipped: int = 0
    error: str = ""
    progress_pulled: int = 0
    progress_pushed: int = 0


def iso_from_ms(ms: int) -> str:
    """A Stremio timestamp (``2026-11-20T19:30:00.000Z``) of epoch milliseconds."""
    moment = datetime.fromtimestamp(ms / MS_PER_S, tz=UTC)

    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def new_library_item(
    title_id: str, kind: str, name: str, poster: str, now_ms: int
) -> dict[str, Any]:
    """A ``LibraryItem`` for a title Stremio does not have: the shape of ``LibraryItem::from(MetaItemPreview)``
    with ``removed=false, temp=false`` (stremio-core ``AddToLibrary``)."""
    now = iso_from_ms(now_ms)

    return {
        "_id": title_id,
        "name": name,
        "type": kind,
        "poster": poster,
        "posterShape": EMPTY_POSTER_SHAPE,
        "removed": False,
        "temp": False,
        "_ctime": now,
        "_mtime": now,
        "state": {
            "lastWatched": None,
            "timeWatched": 0,
            "timeOffset": 0,
            "overallTimeWatched": 0,
            "timesWatched": 0,
            "flaggedWatched": 0,
            "duration": 0,
            "video_id": None,
            "watched": None,
            "noNotif": False,
        },
        "behaviorHints": {
            "defaultVideoId": None,
            "featuredVideoId": None,
            "hasScheduledVideos": False,
        },
    }


def encode_watched_field(anchor: str, anchor_length: int, bits: bytes) -> str:
    """``WatchedField`` Display: ``{anchor}:{anchor_length}:{base64(zlib(bitfield))}`` (BitField8, bit ``i`` is
    ``values[i/8] >> (i%8)``)."""
    return f"{anchor}:{anchor_length}:{base64.b64encode(zlib.compress(bits, 6)).decode()}"


def place_episode(
    state: dict[str, Any], title_id: str, season: int, episode: int, on: bool
) -> bool:
    """Set the watched bit of one episode in ``state["watched"]``. False when it cannot be placed (see the module notes)."""
    field = parse_watched_field(state.get("watched"))
    episode_id = f"{title_id}:{season}:{episode}"

    if field is None:
        if not on:
            return True

        length = episode
        bits = bytearray((length + 7) // 8)
        bits[(length - 1) // 8] |= 1 << ((length - 1) % 8)
        state["watched"] = encode_watched_field(episode_id, length, bytes(bits))

        return True

    anchor = parse_episode(field.anchor_video)

    if anchor is None or anchor[0] != title_id or anchor[1] != season:
        return False

    anchor_index = field.anchor_length - 1
    index = anchor_index + (episode - anchor[2])

    if index < 0:
        return False

    bits = bytearray(field.bits)
    bits.extend(b"\0" * ((index // 8 + 1) - len(bits)))

    if on:
        bits[index // 8] |= 1 << (index % 8)
    else:
        bits[index // 8] &= ~(1 << (index % 8)) & 0xFF

    if on and index > anchor_index:
        state["watched"] = encode_watched_field(episode_id, index + 1, bytes(bits))
    else:
        state["watched"] = encode_watched_field(
            field.anchor_video, field.anchor_length, bytes(bits)
        )

    return True


def decide(ours: tuple[bool, int] | None, remote_on: bool | None, remote_at: int) -> str | None:
    """``pull``, ``push`` or None for one state. ``ours`` is (value, changed_ms); ``remote_on`` None means Stremio
    cannot say (an episode it does not prove watched)."""
    if remote_on is None:
        return "push" if ours is not None and ours[0] else None
    if ours is None:
        return "pull" if remote_on else None
    if ours[0] == remote_on:
        return None

    return "pull" if remote_at > ours[1] else "push"


@dataclass(frozen=True)
class RemoteProgress:
    """Stremio's "where you stopped" of one library item (``state.video_id``, ``timeOffset``, ``duration``, ``lastWatched``)."""

    video_id: str
    offset_ms: int
    duration_ms: int
    at_ms: int
    series: bool

    @property
    def level(self) -> int:
        """The comparable offset: a position to resume from, ``ADVANCE_OFFSET_MS`` for a queued next episode, else 0."""
        if is_finished(self.offset_ms, self.duration_ms):
            return 0
        if self.offset_ms >= MIN_RESUME_MS:
            return self.offset_ms

        return ADVANCE_OFFSET_MS if self.series and self.offset_ms > 0 else 0


def remote_progress(item: LibraryItem) -> RemoteProgress | None:
    """The progress Stremio holds for an item, or None when it says nothing: never played, or a series with no episode
    of its own in ``state.video_id`` (the position cannot be placed)."""
    series = item.type == SERIES
    video_id = ""

    if series:
        episode = parse_episode(item.video_id)

        if episode is None or episode[0] != item.id:
            return None

        video_id = item.video_id

    played_ms = iso_to_ms(item.last_watched)

    if item.time_offset_ms == 0 and played_ms == 0:
        return None

    return RemoteProgress(
        video_id, item.time_offset_ms, item.duration_ms, played_ms or item.mtime_ms, series
    )


def own_level(row: Row) -> int:
    """The same comparable offset for a ``film_progress`` row."""
    return row.resume_ms or (ADVANCE_OFFSET_MS if row.pointer else 0)


def decide_progress(ours: Row | None, theirs: RemoteProgress | None) -> str | None:
    """``pull``, ``push`` or None for one title. Nothing to resume on both sides needs nothing; equal places need nothing;
    otherwise the newest change wins (a tie goes to u·tubot, the source of truth)."""
    if theirs is None:
        return "push" if ours is not None and own_level(ours) > 0 else None
    if ours is None:
        return "pull" if theirs.level > 0 else None

    mine = own_level(ours)

    if mine == 0 and theirs.level == 0:
        return None
    if ours.video_id == theirs.video_id and mine == theirs.level:
        return None

    return "pull" if theirs.at_ms > ours.changed_ms else "push"


class FilmPrefs:
    """Per-user sync switch and the last result."""

    def __init__(self, db: Any) -> None:
        self.db = db

    def enabled(self, user: str) -> bool:
        row = self.db.one("SELECT stremio_sync FROM film_prefs WHERE user=?", [user])

        return bool(row and row["stremio_sync"])

    def set_enabled(self, user: str, on: bool) -> None:
        self.db.execute(
            "INSERT INTO film_prefs(user, stremio_sync) VALUES(?,?)"
            " ON CONFLICT(user) DO UPDATE SET stremio_sync=excluded.stremio_sync",
            [user, int(on)],
        )

    def record(self, user: str, result: SyncResult, at: float) -> None:
        self.db.execute(
            "INSERT INTO film_prefs(user, synced_at, last_json) VALUES(?,?,?)"
            " ON CONFLICT(user) DO UPDATE SET synced_at=excluded.synced_at, last_json=excluded.last_json",
            [user, at, json.dumps(asdict(result))],
        )

    def status(self, user: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT stremio_sync, synced_at, last_json FROM film_prefs WHERE user=?", [user]
        )

        if row is None:
            return {"enabled": False, "synced_at": None, "last": None}

        return {
            "enabled": bool(row["stremio_sync"]),
            "synced_at": row["synced_at"],
            "last": json.loads(row["last_json"]) if row["last_json"] else None,
        }

    def due(self, user: str, now: float, min_age_s: float) -> bool:
        row = self.db.one("SELECT synced_at FROM film_prefs WHERE user=?", [user])

        return row is None or row["synced_at"] is None or now - row["synced_at"] >= min_age_s


class StremioStateSync:
    def __init__(self, svc: Any) -> None:
        self.svc = svc
        self.states = FilmStates(svc.db)
        self.progress = FilmProgress(svc.db)
        self.prefs = FilmPrefs(svc.db)

    def connected(self, user: str) -> bool:
        secrets = self.svc.secrets

        return secrets is not None and bool(secrets.get(user, STREMIO_SECRET))

    def active(self, user: str) -> bool:
        return self.prefs.enabled(user) and self.connected(user)

    def _poster_ok(self, poster: str) -> bool:
        parts = urlsplit(poster or "")

        return f"{parts.scheme}://{parts.netloc}" in self.svc.cfg.films.poster_origins

    def _rows(self, user: str) -> dict[tuple[str, str, str], tuple[bool, int]]:
        rows = self.svc.db.all(
            "SELECT title_id, video_id, state, value, changed_ms FROM film_states WHERE user=?",
            [user],
        )

        return {
            (r["title_id"], r["video_id"], r["state"]): (bool(r["value"]), r["changed_ms"])
            for r in rows
        }

    def _titles(self, user: str) -> dict[str, Any]:
        rows = self.svc.db.all(
            "SELECT title_id, type, name, poster FROM film_titles WHERE user=?", [user]
        )

        return {r["title_id"]: r for r in rows}

    async def reconcile(
        self, user: str, raw_items: list[Any], now_ms: int | None = None
    ) -> tuple[SyncResult, list[dict]]:
        """Pull what Stremio changed later, and return the library items to push (not yet sent)."""
        now_ms = int(time.time() * MS_PER_S) if now_ms is None else now_ms
        result = SyncResult()
        ours = self._rows(user)
        titles = self._titles(user)
        remote: dict[str, tuple[LibraryItem, dict]] = {}

        for raw in raw_items:
            parsed = LibraryItem.parse(raw)

            if parsed is None or not IMDB_ID_RE.match(parsed.id) or parsed.type not in SYNCED_TYPES:
                continue

            known = remote.get(parsed.id)

            if known is None or parsed.mtime_ms >= known[0].mtime_ms:
                remote[parsed.id] = (parsed, raw)

        pushes: dict[str, list[tuple[str, str, bool]]] = {}

        def pull(
            title_id: str, video_id: str, state: str, on: bool, at: int, item: LibraryItem
        ) -> None:
            self.states.set(
                user,
                title_id,
                state,
                on,
                video_id=video_id,
                type=item.type,
                name=item.name,
                poster=item.poster if self._poster_ok(item.poster) else "",
                origin="stremio",
                at_ms=at,
                now_ms=now_ms,
            )
            result.pulled += 1

        title_ids = set(remote) | {t for (t, _v, s) in ours if s in (WANT_TO_WATCH, WATCHED)}

        for title_id in sorted(title_ids):
            item = remote.get(title_id, (None, None))[0]
            kind = item.type if item else (titles[title_id]["type"] if title_id in titles else "")
            at = item.mtime_ms if item else 0

            if kind not in SYNCED_TYPES:
                continue

            want_on = bool(item and not item.removed)
            action = decide(ours.get((title_id, "", WANT_TO_WATCH)), want_on, at)

            if action == "pull" and item is not None:
                pull(title_id, "", WANT_TO_WATCH, want_on, at, item)
            elif action == "push":
                pushes.setdefault(title_id, []).append(
                    (WANT_TO_WATCH, "", ours[(title_id, "", WANT_TO_WATCH)][0])
                )

            if kind == MOVIE:
                seen = bool(item and (item.times_watched > 0 or item.flagged_watched > 0))
                action = decide(ours.get((title_id, "", WATCHED)), seen, at)

                if action == "pull" and item is not None:
                    pull(title_id, "", WATCHED, seen, at, item)
                elif action == "push":
                    pushes.setdefault(title_id, []).append(
                        (WATCHED, "", ours[(title_id, "", WATCHED)][0])
                    )

                continue

            proven = {f"{title_id}:{s}:{e}" for s, e in watched_episodes(item)} if item else set()
            episodes = proven | {v for (t, v, s) in ours if t == title_id and v and s == WATCHED}

            for video_id in sorted(episodes):
                row = ours.get((title_id, video_id, WATCHED))
                action = decide(row, True if video_id in proven else None, at)

                if action == "pull" and item is not None:
                    pull(title_id, video_id, WATCHED, True, at, item)
                elif action == "push" and row is not None:
                    pushes.setdefault(title_id, []).append((WATCHED, video_id, row[0]))

        played = self._reconcile_progress(user, remote, titles, now_ms, result)
        changes: list[dict] = []

        for title_id in sorted(set(pushes) | set(played)):
            ops = pushes.get(title_id, [])
            row = played.get(title_id)
            existing = remote.get(title_id)
            meta = titles.get(title_id)

            if existing is not None:
                item = copy.deepcopy(existing[1])
            elif meta is not None and meta["name"]:
                item = new_library_item(
                    title_id, meta["type"], meta["name"], meta["poster"], now_ms
                )
                item["removed"] = True
                item["temp"] = row is not None
            else:
                result.skipped += len(ops) + (row is not None)
                continue

            # Progress first: a state change in the same item (watched zeroes the offset, stamps lastWatched) comes last and wins.
            changed = row is not None and self._apply_progress(item, row, now_ms, result)
            changed = self._apply_ops(item, title_id, ops, now_ms, result) or changed

            if changed:
                item["_mtime"] = iso_from_ms(now_ms)
                changes.append(item)

        return result, changes

    def _reconcile_progress(
        self,
        user: str,
        remote: dict[str, tuple[LibraryItem, dict]],
        titles: dict[str, Any],
        now_ms: int,
        result: SyncResult,
    ) -> dict[str, Row]:
        """Pull the progress Stremio holds later than ours; return the rows to push (the newest row of a title)."""
        mine = self.progress.newest_by_title(user)
        pushes: dict[str, Row] = {}

        for title_id in sorted(set(remote) | set(mine)):
            item = remote.get(title_id, (None, None))[0]
            kind = item.type if item else (titles[title_id]["type"] if title_id in titles else "")
            ours = mine.get(title_id)

            if kind not in SYNCED_TYPES or (
                ours is not None and bool(ours.video_id) != (kind == SERIES)
            ):
                continue

            theirs = remote_progress(item) if item else None
            action = decide_progress(ours, theirs)

            if action == "pull" and item is not None and theirs is not None:
                pointer = theirs.series and theirs.level == ADVANCE_OFFSET_MS

                try:
                    written = self.progress.set(
                        user,
                        title_id,
                        theirs.video_id,
                        0 if pointer else theirs.offset_ms,
                        0 if pointer else theirs.duration_ms,
                        type=item.type,
                        name=item.name,
                        poster=item.poster if self._poster_ok(item.poster) else "",
                        origin="stremio",
                        at_ms=theirs.at_ms,
                        now_ms=now_ms,
                    )
                except StateError:
                    # A position Stremio holds that no film has (a broken item): left alone, counted.
                    result.skipped += 1
                    continue

                result.progress_pulled += int(written.changed)
            elif action == "push" and ours is not None:
                pushes[title_id] = ours

        return pushes

    @staticmethod
    def _apply_progress(item: dict, row: Row, now_ms: int, result: SyncResult) -> bool:
        """Write a ``film_progress`` row into the item's ``state`` (video, offset, duration, last watched); the rest stays."""
        state = item.setdefault("state", {})
        series = item.get("type") == SERIES
        state["timeOffset"] = own_level(row)
        state["lastWatched"] = iso_from_ms(min(row.changed_ms, now_ms))

        if series:
            state["video_id"] = row.video_id

        if series or row.duration_ms > 0:
            state["duration"] = row.duration_ms

        result.progress_pushed += 1

        return True

    @staticmethod
    def _apply_ops(
        item: dict, title_id: str, ops: list[tuple[str, str, bool]], now_ms: int, result: SyncResult
    ) -> bool:
        state = item.setdefault("state", {})
        changed = False

        for state_name, video_id, on in ops:
            if state_name == WANT_TO_WATCH:
                item["removed"] = not on
                item["temp"] = False
                changed = True
            elif not video_id:
                if on:
                    state["timesWatched"] = int(state.get("timesWatched") or 0) + 1
                    state["lastWatched"] = iso_from_ms(now_ms)
                    state["timeOffset"] = 0
                else:
                    state["timesWatched"] = 0
                    state["flaggedWatched"] = 0
                changed = True
            else:
                episode = parse_episode(video_id)

                if episode is not None and place_episode(
                    state, title_id, episode[1], episode[2], on
                ):
                    if on:
                        state["lastWatched"] = iso_from_ms(now_ms)
                    changed = True
                else:
                    result.skipped += 1

        if changed:
            result.pushed += sum(1 for _ in ops)

        return changed

    async def sync(
        self, user: str, raw_items: list[Any] | None = None, now_ms: int | None = None
    ) -> SyncResult:
        """One round: read (or take) the library, pull, push. Failures are recorded, not raised."""
        secrets = self.svc.secrets
        auth_key = secrets.get(user, STREMIO_SECRET) if secrets is not None else None

        if not auth_key:
            return SyncResult(error="Connect your Stremio account first.")

        client = StremioClient(self.svc.cfg.films.stremio, transport=self.svc.stremio_transport)

        try:
            raw = raw_items if raw_items is not None else await client.library(auth_key)
            result, changes = await self.reconcile(user, raw, now_ms)

            if changes:
                await client.put_library(auth_key, changes)
        except StremioError as exc:
            result = SyncResult(error=exc.message)

        self.prefs.record(user, result, time.time())

        return result

    _timers: dict[str, asyncio.TimerHandle] = {}

    def kick(self, user: str, delay_s: float | None = None) -> None:
        """A state changed on a TV or the web: push it to Stremio after a short delay (one write for a burst).

        A resume position changes every 30 s on a playing TV, so it passes a longer ``delay_s``; a state change that
        comes while that wait is on brings the push forward.
        """
        if not self.active(user):
            return

        loop = asyncio.get_running_loop()
        delay = self.svc.cfg.films.stremio.push_delay_s if delay_s is None else delay_s
        pending = self._timers.get(user)

        if pending is not None:
            if pending.when() <= loop.time() + delay:
                return

            pending.cancel()

        def run() -> None:
            self._timers.pop(user, None)
            task = loop.create_task(self._kicked(user))
            task.add_done_callback(lambda t: t.exception())

        self._timers[user] = loop.call_later(delay, run)

    async def _kicked(self, user: str) -> None:
        try:
            await self.sync(user)
        except Exception as exc:  # noqa: BLE001 - a background push must never raise
            log.warning("stremio state sync failed for %s: %s", user, type(exc).__name__)
