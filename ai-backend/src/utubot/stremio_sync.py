"""Two-way sync of the films library states with the owner's Stremio library.

The u·tubot server is the source of truth (``film_states.py``); Stremio is a peer. Only two states
have a Stremio counterpart, and a switch per user (``film_prefs.stremio_sync``, off until the owner
turns it on) decides whether they sync at all:

- ``want_to_watch`` is the library membership of a title: ``libraryItem.removed`` is false
  (stremio-core ``AddToLibrary`` sets ``removed=false, temp=false``; ``RemoveFromLibrary`` sets
  ``removed=true``; ``src/models/ctx/update_library.rs``).
- ``watched`` of a film is ``state.timesWatched`` > 0 (``LibraryItem::watched``; ``mark_as_watched``
  adds 1, sets ``lastWatched`` and zeroes ``timeOffset``, un-marking sets ``timesWatched`` to 0; the
  read side also counts ``flaggedWatched``). ``watched`` of an episode is a bit of ``state.watched``
  (``stremio-watched-bitfield``, see ``stremio.py``).

``liked`` and ``disliked`` have no Stremio field and never leave this server.

Conflict rule: the newest change wins. A Stremio change is dated by the item's ``_mtime`` (Stremio
stamps it on every change of the item, playback included, so it is coarse); a u·tubot change by
``film_states.changed_ms``. Equal values need nothing. A title missing from Stremio is "not in the
library, never changed" (time 0), so a u·tubot state always goes there. Writes send back the item as
Stremio returned it with only the fields above changed, so progress and unknown fields stay.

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

from .film_progress import (
    MAX_CLOCK_SKEW_MS,
    Clean,
    Decision,
    FilmProgress,
    Position,
    ProgressPrefs,
    StremioBase,
    classify_write,
    watched,
)
from .film_states import MOVIE, SERIES, WANT_TO_WATCH, WATCHED, FilmStates, parse_episode
from .secretstore import SecretsUnavailable
from .stremio import (
    IMDB_ID_RE,
    MIN_RESUME_MS,
    MS_PER_S,
    LibraryItem,
    StremioClient,
    StremioError,
    is_in_continue_watching,
    iso_to_ms,
    parse_episode_id,
    parse_watched_field,
    watched_episodes,
)

log = logging.getLogger(__name__)

STREMIO_SECRET = "films_stremio_auth"
SYNCED_TYPES = (MOVIE, SERIES)
EMPTY_POSTER_SHAPE = "poster"
STREMIO_DEVICE = "Stremio"
PROGRESS_PUSH_MIN_GAP_S = 60.0
# Stremio's lastWatched and the u·tubot updated_ms of one position agree within this much (clock and write delay).
TIME_TOLERANCE_MS = 5_000


@dataclass
class SyncResult:
    pulled: int = 0
    pushed: int = 0
    skipped: int = 0
    progress_pulled: int = 0
    progress_pushed: int = 0
    progress_parked: int = 0
    error: str = ""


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


def _playable(item: LibraryItem) -> tuple[str, int | None, int | None] | None:
    """The playable id a Stremio item carries as its resume position (a movie's id, a series' ``video_id``), with its
    season and episode; None when the item has no playable episode."""
    if item.type != SERIES:
        return item.id, None, None

    episode = parse_episode_id(item.video_id)

    if episode is None or episode[0] != item.id:
        return None

    return item.video_id, episode[1], episode[2]


def _stremio_side(item: LibraryItem | None, playable: str) -> tuple[int, int]:
    """(``lastWatched`` in epoch ms, ``timeOffset``) of Stremio's copy of one playable id; (0, 0) when Stremio has none."""
    if item is None:
        return 0, 0

    if item.type == SERIES and item.video_id != playable:
        return 0, 0
    if item.type != SERIES and item.id != playable:
        return 0, 0

    return iso_to_ms(item.last_watched), item.time_offset_ms


def _title_of(playable_id: str) -> str:
    episode = parse_episode(playable_id)

    return episode[0] if episode else playable_id


def _stored_position(row: Any) -> Position:
    return Position(
        position_ms=row["position_ms"],
        duration_ms=row["duration_ms"],
        updated_ms=row["updated_ms"],
        removed=bool(row["removed"]),
    )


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
        self.base = StremioBase(svc.db)
        self.conflict_prefs = ProgressPrefs(svc.db)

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
        self,
        user: str,
        raw_items: list[Any],
        now_ms: int | None = None,
        undo: dict[str, Any] | None = None,
    ) -> tuple[SyncResult, list[dict]]:
        """Pull what Stremio changed later, and return the library items to push (not yet sent).

        ``undo`` (when given) is filled for a restore after a failed push: ``wrote`` the base rows this sync wrote,
        ``titles`` the titles it pushes, ``rollback`` the base of a pushed playable id the pull also stored (Stremio's copy
        as fetched and the server row as pulled), since the push did not land.
        """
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

        pushes: dict[str, list[tuple[str, str, bool, int]]] = {}
        bases = self.base.rows(user)
        mode = self.conflict_prefs.conflict_mode(user)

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
                want = ours[(title_id, "", WANT_TO_WATCH)]
                pushes.setdefault(title_id, []).append((WANT_TO_WATCH, "", want[0], want[1]))

            if kind == MOVIE:
                seen = bool(item and (item.times_watched > 0 or item.flagged_watched > 0))
                action = decide(ours.get((title_id, "", WATCHED)), seen, at)

                if action == "pull" and item is not None:
                    pull(title_id, "", WATCHED, seen, at, item)
                elif action == "push":
                    row = ours[(title_id, "", WATCHED)]
                    pushes.setdefault(title_id, []).append((WATCHED, "", row[0], row[1]))

                continue

            proven = {f"{title_id}:{s}:{e}" for s, e in watched_episodes(item)} if item else set()
            episodes = proven | {v for (t, v, s) in ours if t == title_id and v and s == WATCHED}

            for video_id in sorted(episodes):
                row = ours.get((title_id, video_id, WATCHED))
                action = decide(row, True if video_id in proven else None, at)

                if action == "pull" and item is not None:
                    pull(title_id, video_id, WATCHED, True, at, item)
                elif action == "push" and row is not None:
                    pushes.setdefault(title_id, []).append((WATCHED, video_id, row[0], row[1]))

        ours = self._rows(user)
        parked = self.progress.open_conflicts(user)
        forced, newly_parked, pulled = self._pull_progress(
            user, remote, bases, mode, parked, now_ms, result
        )
        parked.update(newly_parked)
        targets = self._progress_targets(user, remote, ours, now_ms, parked, forced)
        changes: list[dict] = []
        final: dict[str, dict[str, Any]] = {}

        for title_id in sorted(set(pushes) | set(targets)):
            ops = pushes.get(title_id, [])
            row = targets.get(title_id)
            existing = remote.get(title_id)
            meta = titles.get(title_id)
            want = ours.get((title_id, "", WANT_TO_WATCH))
            want_on = bool(want and want[0])

            if existing is not None:
                item = copy.deepcopy(existing[1])
            elif meta is not None and meta["name"]:
                item = new_library_item(
                    title_id, meta["type"], meta["name"], meta["poster"], now_ms
                )
                item["removed"] = item["temp"] = not want_on
            elif row is not None and row["name"]:
                item = new_library_item(title_id, row["type"], row["name"], row["poster"], now_ms)
                item["removed"] = item["temp"] = not want_on
            else:
                result.skipped += len(ops)
                continue

            changed = self._apply_ops(item, title_id, ops, now_ms, result)

            if row is not None and not self._state_wins(ours, row):
                self._apply_progress(item, row, now_ms, result)
                result.progress_pushed += 1
                changed = True

            if changed:
                item["_mtime"] = iso_from_ms(now_ms)
                changes.append(item)
                final[title_id] = item

        written = self._save_base(user, remote, final, parked, now_ms)

        if undo is not None:
            plain = self._base_entries(user, remote, {}, parked)
            undo["wrote"] = written
            undo["titles"] = set(final)
            undo["rollback"] = {
                playable_id: entry
                for playable_id, entry in plain.items()
                if playable_id in pulled and _title_of(playable_id) in final
            }

        return result, changes

    def _pull_progress(
        self,
        user: str,
        remote: dict[str, tuple[LibraryItem, dict]],
        bases: dict[str, dict[str, int]],
        mode: str,
        parked: dict[str, Any],
        now_ms: int,
        result: SyncResult,
    ) -> tuple[set[str], dict[str, dict], set[str]]:
        """Store the resume positions of Stremio's Continue watching that are newer than ours (dated by lastWatched).

        A position is a conflict when Stremio changed since the base and the row changed since the base (see
        ``film_progress.classify_write``): it goes to the conflict rule of the user's mode instead of the newest-wins rule.
        Returns the titles whose stored row won a furthest decision (those reach Stremio whatever their dates), the
        playable ids parked by this pull (they are never pushed in this sync) and the playable ids this pull stored: a
        row whose ``seq`` changed and that now holds Stremio's position (a furthest conflict Stremio wins is stamped
        with the current time, so its ``updated_ms`` is not the pulled one).
        """
        mine = self.progress.rows(user)
        seq_before = {playable_id: row["seq"] for playable_id, row in mine.items()}
        batch: list[Clean] = []
        forced: set[str] = set()

        for item, _raw in remote.values():
            if not is_in_continue_watching(item) or item.time_offset_ms < MIN_RESUME_MS:
                continue
            if item.duration_ms <= 0:
                continue

            at = iso_to_ms(item.last_watched)
            playable = _playable(item)

            if playable is None or at <= 0:
                continue

            playable_id, season, number = playable
            clean = Clean(
                id=playable_id,
                title_id=item.id,
                type=item.type,
                name=item.name,
                poster=item.poster if self._poster_ok(item.poster) else "",
                season=season,
                episode=number,
                position_ms=item.time_offset_ms,
                duration_ms=item.duration_ms,
                updated_ms=min(at, now_ms + MAX_CLOCK_SKEW_MS),
                device=STREMIO_DEVICE,
            )
            if playable_id in parked:
                continue

            stored = mine.get(playable_id)
            base = bases.get(playable_id)

            if stored is not None and base is not None and self._changed_since(base, at, item):
                base_ms = max(base["server_updated_ms"], 1)
                incoming = Position(clean.position_ms, clean.duration_ms, clean.updated_ms)
                decision = classify_write(_stored_position(stored), incoming, base_ms, mode)

                if decision is not Decision.OLD_RULE:
                    clean.base_updated_ms = base_ms
                    batch.append(clean)

                    if decision is Decision.FURTHEST and clean.position_ms < stored["position_ms"]:
                        forced.add(item.id)
                    continue

            if playable_id in mine and at - mine[playable_id]["updated_ms"] <= TIME_TOLERANCE_MS:
                continue

            batch.append(clean)

        parked_now: dict[str, dict] = {}
        pulled: set[str] = set()

        if batch:
            stored = self.progress.put_many(user, batch, now_ms)
            result.progress_pulled += stored["stored"]
            result.progress_parked += len(stored["conflicts"])
            parked_now = {conflict["id"]: conflict["mine"] for conflict in stored["conflicts"]}
            stored_rows = self.progress.rows(user)
            pulled = {
                clean.id
                for clean in batch
                if clean.id in stored_rows
                and stored_rows[clean.id]["seq"] != seq_before.get(clean.id)
                and stored_rows[clean.id]["device"] == STREMIO_DEVICE
                and stored_rows[clean.id]["position_ms"] == clean.position_ms
            }

        return forced, parked_now, pulled

    @staticmethod
    def _changed_since(base: dict[str, int], at: int, item: LibraryItem) -> bool:
        """Stremio's position changed since the base: its ``lastWatched`` or its offset differ from the base's."""
        return (at, item.time_offset_ms) != (
            base["stremio_last_watched"],
            base["stremio_offset_ms"],
        )

    def _save_base(
        self,
        user: str,
        remote: dict[str, tuple[LibraryItem, dict]],
        final: dict[str, dict[str, Any]],
        parked: dict[str, Any],
        now_ms: int,
    ) -> dict[str, tuple[int, int, int]]:
        """Save the base of this sync (see ``_base_entries``). Returns the rows written."""
        return self.base.save(user, self._base_entries(user, remote, final, parked), now_ms)

    def _base_entries(
        self,
        user: str,
        remote: dict[str, tuple[LibraryItem, dict]],
        final: dict[str, dict[str, Any]],
        parked: dict[str, Any],
    ) -> dict[str, tuple[int, int, int]]:
        """The base of each playable id at the end of this sync: Stremio's copy as it will be after the push (``final``
        holds the items pushed), and the server row's ``updated_ms``. A parked id keeps its old base, so the next sync
        sees the same divergence again. The rows are read after the Stremio fetch, so a resolve made during the fetch is
        part of the base."""
        rows = self.progress.rows(user)
        playables = set(rows) | set(self.base.rows(user))

        for item, _raw in remote.values():
            playable = _playable(item) if is_in_continue_watching(item) else None

            if playable is not None:
                playables.add(playable[0])

        entries: dict[str, tuple[int, int, int]] = {}

        for playable_id in playables:
            if playable_id in parked:
                continue

            title_id = _title_of(playable_id)

            if title_id in final:
                stremio = LibraryItem.parse(final[title_id])
            else:
                stremio = remote[title_id][0] if title_id in remote else None

            last, offset = _stremio_side(stremio, playable_id)
            row = rows.get(playable_id)
            entries[playable_id] = (last, offset, row["updated_ms"] if row else 0)

        return entries

    def _progress_targets(
        self,
        user: str,
        remote: dict[str, tuple[LibraryItem, dict]],
        ours: dict[tuple[str, str, str], tuple[bool, int]],
        now_ms: int,
        parked: dict[str, Any],
        forced: set[str],
    ) -> dict[str, Any]:
        """The newest position of each title that is newer than Stremio's copy (or a title Stremio lacks and the
        owner wants or has played on: a position of at least ``MIN_RESUME_MS``). A parked conflict pushes nothing; a
        title in ``forced`` (its stored position won a furthest decision) is pushed whatever its date."""
        newest: dict[str, Any] = {}
        parked_titles = {_title_of(playable_id) for playable_id in parked}

        for row in self.progress.rows(user).values():
            if row["updated_ms"] <= 0 or row["id"] in parked or row["title_id"] in parked_titles:
                continue
            known = newest.get(row["title_id"])
            if known is None or row["updated_ms"] > known["updated_ms"]:
                newest[row["title_id"]] = row

        targets: dict[str, Any] = {}

        for title_id, row in newest.items():
            stremio = remote.get(title_id)

            if stremio is not None and title_id not in forced:
                if row["updated_ms"] - iso_to_ms(stremio[0].last_watched) <= TIME_TOLERANCE_MS:
                    continue
                if (
                    row["device"] == STREMIO_DEVICE
                    and row["position_ms"] == stremio[0].time_offset_ms
                ):
                    continue
            else:
                want = ours.get((title_id, "", WANT_TO_WATCH))
                if not ((want and want[0]) or row["position_ms"] >= MIN_RESUME_MS):
                    continue

            targets[title_id] = row

        return targets

    @staticmethod
    def _state_wins(ours: dict[tuple[str, str, str], tuple[bool, int]], row: Any) -> bool:
        """True when the watched state of the row's film or episode changed after the row: the state is newer, so
        the position does not re-mark it nor overwrite its offset and lastWatched."""
        video_id = "" if row["season"] is None else row["id"]
        mine = ours.get((row["title_id"], video_id, WATCHED))

        return mine is not None and mine[1] > row["updated_ms"]

    @staticmethod
    def _apply_progress(item: dict, row: Any, now_ms: int, result: SyncResult) -> None:
        """Write one position into the library item: offset, duration, the playable id and its time.

        A watched row counts as watched the way the watched push does (``timesWatched`` at least 1, or the episode's
        bit), and its offset is 0. A removal is an offset of 0 too, so Stremio's Continue watching drops it.

        A title-level dismissal of a series (season=None, removed) clears the offset without replacing the episode
        video_id: the series' Stremio resume position stays on the last watched episode, not the series id.
        """
        state = item.setdefault("state", {})
        done = watched(row["position_ms"], row["duration_ms"], bool(row["removed"]))

        if done:
            if row["season"] is None:
                state["timesWatched"] = max(int(state.get("timesWatched") or 0), 1)
            elif not place_episode(state, row["title_id"], row["season"], row["episode"], True):
                result.skipped += 1

        state["timeOffset"] = 0 if done or row["removed"] else row["position_ms"]

        if row["duration_ms"] > 0:
            state["duration"] = row["duration_ms"]

        is_series_title_dismissal = (
            row["season"] is None and bool(row["removed"]) and item.get("type") == SERIES
        )
        if not is_series_title_dismissal:
            state["video_id"] = row["id"]
        state["lastWatched"] = iso_from_ms(row["updated_ms"] or now_ms)

    @staticmethod
    def _mark_time(state: dict[str, Any], changed_ms: int) -> str:
        """The mark's own time, kept later than the item's own newer ``lastWatched`` but never moved to now."""
        existing = iso_to_ms(state.get("lastWatched"))

        return iso_from_ms(max(existing, changed_ms))

    @staticmethod
    def _watched_bits(raw: Any) -> bytes | None:
        field = parse_watched_field(raw)

        return field.bits if field is not None else None

    @staticmethod
    def _apply_ops(
        item: dict,
        title_id: str,
        ops: list[tuple[str, str, bool, int]],
        now_ms: int,
        result: SyncResult,
    ) -> bool:
        state = item.setdefault("state", {})
        changed = False
        applied = 0

        for state_name, video_id, on, changed_ms in ops:
            if state_name == WANT_TO_WATCH:
                item["removed"] = not on
                item["temp"] = False
                changed = True
                applied += 1
            elif not video_id:
                if on:
                    state["timesWatched"] = int(state.get("timesWatched") or 0) + 1
                    state["lastWatched"] = StremioStateSync._mark_time(state, changed_ms)
                    state["timeOffset"] = 0
                else:
                    state["timesWatched"] = 0
                    state["flaggedWatched"] = 0
                changed = True
                applied += 1
            else:
                episode = parse_episode(video_id)

                if episode is None:
                    result.skipped += 1
                    continue

                before_raw = state.get("watched")
                before_bits = StremioStateSync._watched_bits(before_raw)
                placed = place_episode(state, title_id, episode[1], episode[2], on)

                if not placed:
                    result.skipped += 1
                    continue

                after_bits = StremioStateSync._watched_bits(state.get("watched"))

                if after_bits == before_bits:
                    state["watched"] = before_raw
                    continue

                if on:
                    state["lastWatched"] = StremioStateSync._mark_time(state, changed_ms)
                changed = True
                applied += 1

        if changed:
            result.pushed += applied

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
        written_ms = int(time.time() * MS_PER_S) if now_ms is None else now_ms
        undo: dict[str, Any] = {}

        try:
            raw = raw_items if raw_items is not None else await client.library(auth_key)
        except StremioError as exc:
            result = SyncResult(error=exc.message)
        else:
            saved_base = self.base.rows(user)

            try:
                result, changes = await self.reconcile(user, raw, written_ms, undo)

                if changes:
                    await client.put_library(auth_key, changes)
            except StremioError as exc:
                self.base.restore(
                    user,
                    saved_base,
                    written_ms,
                    undo.get("wrote", {}),
                    undo.get("rollback", {}),
                    undo.get("titles", set()),
                )
                result = SyncResult(error=exc.message)

        self.prefs.record(user, result, time.time())

        return result

    _timers: dict[str, asyncio.TimerHandle] = {}

    def _switched_on(self, user: str) -> bool:
        try:
            return self.active(user)
        except SecretsUnavailable as exc:
            log.warning("stremio progress push skipped for %s: %s", user, exc)
            return False

    def kick_progress(self, user: str) -> None:
        """A position arrived from a TV: push the progress to Stremio off the request path, at most once per
        ``PROGRESS_PUSH_MIN_GAP_S`` per user. A push already waiting absorbs the later positions of the burst.
        Never raises: a stored key that cannot be decrypted is logged and the position is still stored."""
        if not self._switched_on(user):
            return

        pending = self.svc.stremio_progress_push
        slot = pending.setdefault(user, {"timer": None, "last": None})

        if slot["timer"] is not None:
            return

        loop = asyncio.get_running_loop()
        delay = self.svc.cfg.films.stremio.push_delay_s

        if slot["last"] is not None:
            delay = max(delay, slot["last"] + PROGRESS_PUSH_MIN_GAP_S - loop.time())

        def run() -> None:
            slot["timer"] = None
            if not self._switched_on(user):
                return
            slot["last"] = loop.time()
            task = loop.create_task(self._kicked(user))
            task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)

        slot["timer"] = loop.call_later(delay, run)

    def kick(self, user: str) -> None:
        """A state changed on a TV or the web: push it to Stremio after a short delay (one write for a burst)."""
        if not self.active(user) or user in self._timers:
            return

        loop = asyncio.get_running_loop()

        def run() -> None:
            self._timers.pop(user, None)
            if not self._switched_on(user):
                return
            task = loop.create_task(self._kicked(user))
            task.add_done_callback(lambda t: t.exception())

        self._timers[user] = loop.call_later(self.svc.cfg.films.stremio.push_delay_s, run)

    async def _kicked(self, user: str) -> None:
        try:
            await self.sync(user)
        except Exception as exc:  # noqa: BLE001 - a background push must never raise
            log.warning("stremio state sync failed for %s: %s", user, type(exc).__name__)
