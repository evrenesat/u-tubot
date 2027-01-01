"""Watch progress of films and episodes, kept per user on the server so every TV of the user (and Stremio) shares it.

A playable id is a film's IMDb id (``tt0120737``) or an episode ``<imdb>:<season>:<episode>``, the same id the TV
store uses. Each row keeps the resume position, the duration, the client time of the position (``updated_ms``,
clamped to the server clock plus a small skew), the device that wrote it and ``seq``, a per-user counter that grows
with each change and is the cursor of the change feed.

The newest ``updated_ms`` wins. An equal ``updated_ms`` keeps the larger position. A removal ("remove from continue
watching") is a row with ``removed`` set and position 0, dated by the server clock: an older write does not bring the
item back, a newer one does. Removing an episode writes the title-level dismissal row and keeps the episode row and its
position, so opening it later resumes.
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any
from urllib.parse import urlsplit

from .db import Database
from .film_states import IMDB_RE, MOVIE, SERIES, TYPES, parse_episode

MS_PER_S = 1000

MAX_ITEMS = 50
MAX_LIST_ROWS = 500
MAX_FEED_PAGE = 200
MAX_NAME_CHARS = 300
MAX_POSTER_CHARS = 500
MAX_DEVICE_CHARS = 100
WATCHED_SHARE = 0.9
POSITION_SLACK = 1.1
MAX_CLOCK_SKEW_MS = 5 * 60_000
CLOCK_TOLERANCE_MS = 5_000
MAX_DURATION_MS = 100 * 3600 * 1000
ASK = "ask"
FURTHEST = "furthest"
NEWEST = "newest"
CONFLICT_MODES = (ASK, FURTHEST, NEWEST)
DEFAULT_CONFLICT_MODE = ASK
FURTHEST_CHOICE = "furthest"
MINE = "mine"
THEIRS = "theirs"
RESOLVE_CHOICES = (FURTHEST_CHOICE, MINE, THEIRS)
MAX_CONFLICTS = 50
RESOLVED_DEVICE = "resolved"
STREMIO_DEVICE = "Stremio"


class ProgressError(ValueError):
    """A request that is not valid progress. The message is plain words and names the id."""


@dataclass
class Clean:
    id: str
    title_id: str
    type: str
    name: str
    poster: str
    season: int | None
    episode: int | None
    position_ms: int
    duration_ms: int
    updated_ms: int
    device: str
    base_updated_ms: int = 0


def _encodable(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False

    return True


def _ident(value: Any) -> str:
    """The id as it may appear in an error message: text that cannot be sent as UTF-8 is shown as ``?``."""
    return value if isinstance(value, str) and _encodable(value) else "?"


def _int(value: Any, field: str, ident: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProgressError(f"{ident}: {field} is a whole number of milliseconds.")

    return value


def whole_ms(value: Any, field: str) -> int | None:
    """An optional client time in milliseconds (``sent_ms``, ``at_ms``): None, or a whole number not negative."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ProgressError(f"{field} is a whole number of milliseconds, not negative.")

    return value


def clock_shift(server_ms: int, sent_ms: int | None) -> int:
    """What to add to a client time so it reads on the server clock: the difference when the client clock is off by more
    than ``CLOCK_TOLERANCE_MS``, else 0. Without a send time the client time is kept as sent."""
    if sent_ms is None:
        return 0

    difference = server_ms - sent_ms

    return difference if abs(difference) > CLOCK_TOLERANCE_MS else 0


def _poster_parses(poster: str) -> bool:
    try:
        urlsplit(poster)
    except ValueError:
        return False

    return True


def clean_item(raw: Any, now_ms: int, poster_ok: Any = None, sent_ms: int | None = None) -> Clean:
    """One item checked and normalised; raises ProgressError naming its id. ``sent_ms`` is the client clock at send:
    ``updated_ms`` is corrected by the difference to the server clock (``clock_shift``) before the skew clamp."""
    if not isinstance(raw, dict):
        raise ProgressError("An item is a JSON object.")

    item_id = raw.get("id")
    title_id = raw.get("title_id")
    ident = _ident(item_id)

    if not isinstance(item_id, str) or not isinstance(title_id, str):
        raise ProgressError(f"{ident}: id and title_id are text.")
    if not _encodable(item_id) or not _encodable(title_id):
        raise ProgressError(f"{ident}: id and title_id are text.")
    if not IMDB_RE.match(title_id):
        raise ProgressError(f"{ident}: title_id is not an IMDb id.")

    episode = parse_episode(item_id)

    if episode is None and not IMDB_RE.match(item_id):
        raise ProgressError(f"{ident}: id is an IMDb id or <imdb>:<season>:<episode>.")
    if episode is None and item_id != title_id:
        raise ProgressError(f"{ident}: the id does not belong to the title_id.")
    if episode is not None and episode[0] != title_id:
        raise ProgressError(f"{ident}: the id does not belong to the title_id.")

    kind = raw.get("type")

    if kind not in TYPES:
        raise ProgressError(f"{ident}: type is movie or series.")
    if episode is not None and kind == MOVIE:
        raise ProgressError(f"{ident}: a movie has no episodes.")

    duration = _int(raw.get("duration_ms"), "duration_ms", ident)
    position = _int(raw.get("position_ms"), "position_ms", ident)
    updated = _int(raw.get("updated_ms"), "updated_ms", ident)

    if duration <= 0 or duration > MAX_DURATION_MS:
        raise ProgressError(f"{ident}: duration_ms is more than zero and at most 100 hours.")
    if position < 0 or position > duration * POSITION_SLACK:
        raise ProgressError(f"{ident}: position_ms is between 0 and the duration.")
    if updated < 0:
        raise ProgressError(f"{ident}: updated_ms is not negative.")

    name = raw.get("name") or ""
    device = raw.get("device") or ""

    if not isinstance(name, str) or not isinstance(device, str):
        raise ProgressError(f"{ident}: name and device are text.")
    if not _encodable(name) or not _encodable(device):
        raise ProgressError(f"{ident}: name and device are text.")

    poster = raw.get("poster") or ""

    if not isinstance(poster, str):
        raise ProgressError(f"{ident}: poster is text.")
    if not _encodable(poster) or not _poster_parses(poster):
        raise ProgressError(f"{ident}: poster is not a web address.")
    if poster_ok is not None and not poster_ok(poster):
        poster = ""

    base = raw.get("base_updated_ms")

    if base is None:
        base = 0
    if isinstance(base, bool) or not isinstance(base, int) or base < 0:
        raise ProgressError(
            f"{ident}: base_updated_ms is a whole number of milliseconds, not negative."
        )

    season = episode[1] if episode else None
    number = episode[2] if episode else None

    for field, value in (("season", season), ("episode", number)):
        given = raw.get(field)

        if given is not None and (isinstance(given, bool) or given != value):
            raise ProgressError(f"{ident}: {field} does not match the id.")

    return Clean(
        id=item_id,
        title_id=title_id,
        type=kind,
        name=name.strip()[:MAX_NAME_CHARS],
        poster=poster.strip()[:MAX_POSTER_CHARS],
        season=season,
        episode=number,
        position_ms=position,
        duration_ms=duration,
        updated_ms=min(max(0, updated + clock_shift(now_ms, sent_ms)), now_ms + MAX_CLOCK_SKEW_MS),
        device=device.strip()[:MAX_DEVICE_CHARS],
        base_updated_ms=base,
    )


def check_id(item_id: str) -> Clean:
    """The title and kind of a playable id, for a removal; raises ProgressError."""
    episode = parse_episode(item_id)

    if episode is not None:
        title_id, kind, season, number = episode[0], SERIES, episode[1], episode[2]
    elif IMDB_RE.match(item_id or ""):
        title_id, kind, season, number = item_id, MOVIE, None, None
    else:
        raise ProgressError(
            f"{_ident(item_id)}: the id is an IMDb id or <imdb>:<season>:<episode>."
        )

    return Clean(item_id, title_id, kind, "", "", season, number, 0, 0, 0, "")


MIN_CONFLICT_POSITION_MS = 30_000
MIN_CONFLICT_GAP_MS = 60_000


class Decision(Enum):
    OLD_RULE = "old_rule"
    PARK = "park"
    FURTHEST = "furthest"


@dataclass(frozen=True)
class Position:
    """One side of a write: a stored row or an incoming item, as the conflict rule reads it."""

    position_ms: int
    duration_ms: int
    updated_ms: int
    removed: bool = False


def classify_write(
    stored: Position, incoming: Position, base_updated_ms: int | None, mode: str
) -> Decision:
    """What the write does: a conflict is two independent changes since the base both sides knew.

    A conflict needs every condition: the writer named a base (``base_updated_ms`` > 0), the stored row changed since
    that base, both positions are at least 30 s, they differ by at least 60 s, neither is a removal and they are not
    both watched. ``ask`` parks it, ``furthest`` takes the larger position; anything else is the newest-wins rule.
    """
    if mode not in CONFLICT_MODES:
        raise ProgressError("progress_conflict is ask, furthest or newest.")
    if mode == NEWEST or not _is_conflict(stored, incoming, base_updated_ms):
        return Decision.OLD_RULE

    return Decision.PARK if mode == ASK else Decision.FURTHEST


def _is_conflict(stored: Position, incoming: Position, base_updated_ms: int | None) -> bool:
    if not base_updated_ms or base_updated_ms <= 0 or stored.updated_ms <= base_updated_ms:
        return False
    if stored.removed or incoming.removed:
        return False
    if min(stored.position_ms, incoming.position_ms) < MIN_CONFLICT_POSITION_MS:
        return False
    if abs(stored.position_ms - incoming.position_ms) < MIN_CONFLICT_GAP_MS:
        return False

    both_watched = watched(stored.position_ms, stored.duration_ms, False) and watched(
        incoming.position_ms, incoming.duration_ms, False
    )

    return not both_watched


class StremioBase:
    """What the Stremio item and the server row of each playable id looked like at the end of the last successful
    sync (the base of the Stremio conflict rule). ``stremio_last_watched`` is epoch ms (0 when Stremio has no position),
    ``server_updated_ms`` the ``updated_ms`` of the server row (0 when there was none)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def rows(self, user: str) -> dict[str, dict[str, int]]:
        return {
            row["id"]: {
                "stremio_last_watched": row["stremio_last_watched"],
                "stremio_offset_ms": row["stremio_offset_ms"],
                "server_updated_ms": row["server_updated_ms"],
                "seen_ms": row["seen_ms"],
            }
            for row in self.db.all("SELECT * FROM film_progress_stremio_base WHERE user=?", [user])
        }

    def save(
        self, user: str, entries: dict[str, tuple[int, int, int]], now_ms: int
    ) -> dict[str, tuple[int, int, int]]:
        """Upsert ``id -> (stremio_last_watched, stremio_offset_ms, server_updated_ms)`` in one transaction.

        Every row is written, including one a conflict resolve stamped during the sync: the caller reads the rows after
        the Stremio fetch, so the entries already hold the resolve, and a successful push leaves the base equal to
        Stremio. Returns the entries written, so the caller knows which rows are its own write.
        """
        written: dict[str, tuple[int, int, int]] = {}

        if not entries:
            return written

        with self.db.transaction() as conn:
            for item_id, (last, offset, server) in entries.items():
                conn.execute(
                    "INSERT INTO film_progress_stremio_base(user,id,stremio_last_watched,stremio_offset_ms,"
                    "server_updated_ms,seen_ms) VALUES(?,?,?,?,?,?) ON CONFLICT(user,id) DO UPDATE SET"
                    " stremio_last_watched=excluded.stremio_last_watched,"
                    " stremio_offset_ms=excluded.stremio_offset_ms,"
                    " server_updated_ms=excluded.server_updated_ms, seen_ms=excluded.seen_ms",
                    [user, item_id, last, offset, server, now_ms],
                )
                written[item_id] = (last, offset, server)

        return written

    def restore(
        self,
        user: str,
        saved: dict[str, dict[str, int]],
        written_ms: int,
        wrote: dict[str, tuple[int, int, int]],
        rollback: dict[str, tuple[int, int, int]],
        titles: set[str],
    ) -> None:
        """Roll back the base rows of the ``titles`` a failed push carried; every other row stays as it now stands.

        A row of such a title is the sync's own write only when its ``seen_ms`` is the sync's ``written_ms`` and its
        content is what ``save`` wrote (``wrote``); it goes back to ``rollback`` (a title the pull changed: Stremio's copy
        as fetched and the server row as pulled) or else to ``saved`` (the base it had). Any other row of those titles (a
        conflict resolved while the push waited) stays as it now stands.
        """
        back = dict(saved)

        for item_id, (last, offset, server) in rollback.items():
            back[item_id] = {
                "stremio_last_watched": last,
                "stremio_offset_ms": offset,
                "server_updated_ms": server,
                "seen_ms": written_ms,
            }

        final: dict[str, dict[str, int]] = {}

        for item_id, row in self.rows(user).items():
            if _title(item_id) not in titles:
                final[item_id] = row
                continue

            content = (
                row["stremio_last_watched"],
                row["stremio_offset_ms"],
                row["server_updated_ms"],
            )
            ours = row["seen_ms"] == written_ms and wrote.get(item_id) == content

            if not ours:
                final[item_id] = row

        for item_id, row in back.items():
            if _title(item_id) in titles:
                final.setdefault(item_id, row)

        with self.db.transaction() as conn:
            conn.execute("DELETE FROM film_progress_stremio_base WHERE user=?", [user])
            conn.executemany(
                "INSERT INTO film_progress_stremio_base(user,id,stremio_last_watched,stremio_offset_ms,"
                "server_updated_ms,seen_ms) VALUES(?,?,?,?,?,?)",
                [
                    [
                        user,
                        item_id,
                        row["stremio_last_watched"],
                        row["stremio_offset_ms"],
                        row["server_updated_ms"],
                        row["seen_ms"],
                    ]
                    for item_id, row in final.items()
                ],
            )


def _hint_text(value: str, item_id: str, limit: int) -> str:
    if not isinstance(value, str) or not _encodable(value):
        raise ProgressError(f"{_ident(item_id)}: name and device are text.")

    return value.strip()[:limit]


def _hint_type(value: str | None, item_id: str) -> str | None:
    if value is None:
        return None
    if value not in TYPES:
        raise ProgressError(f"{_ident(item_id)}: type is movie or series.")

    return value


def _title(playable_id: str) -> str:
    episode = parse_episode(playable_id)

    return episode[0] if episode else playable_id


class ProgressPrefs:
    """The per-user conflict rule, kept on ``film_prefs.progress_conflict`` next to the Stremio switch."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def conflict_mode(self, user: str) -> str:
        row = self.db.one("SELECT progress_conflict FROM film_prefs WHERE user=?", [user])

        return row["progress_conflict"] if row else DEFAULT_CONFLICT_MODE

    def set_conflict_mode(self, user: str, mode: str) -> str:
        if mode not in CONFLICT_MODES:
            raise ProgressError("progress_conflict is ask, furthest or newest.")

        self.db.execute(
            "INSERT INTO film_prefs(user, progress_conflict) VALUES(?,?)"
            " ON CONFLICT(user) DO UPDATE SET progress_conflict=excluded.progress_conflict",
            [user, mode],
        )

        return mode


class FilmProgress:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _next_seq(conn: sqlite3.Connection, user: str) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) AS top FROM film_progress WHERE user=?", [user]
        ).fetchone()

        return int(row["top"]) + 1

    def top_seq(self, user: str) -> int:
        row = self.db.one(
            "SELECT COALESCE(MAX(seq), 0) AS top FROM film_progress WHERE user=?", [user]
        )

        return int(row["top"])

    def rows(self, user: str) -> dict[str, Any]:
        """Every row of the user (removals too) by playable id."""
        return {
            row["id"]: row
            for row in self.db.all("SELECT * FROM film_progress WHERE user=?", [user])
        }

    @staticmethod
    def _row(conn: sqlite3.Connection, user: str, item_id: str):
        return conn.execute(
            "SELECT * FROM film_progress WHERE user=? AND id=?", [user, item_id]
        ).fetchone()

    @staticmethod
    def _mode(conn: sqlite3.Connection, user: str) -> str:
        row = conn.execute(
            "SELECT progress_conflict FROM film_prefs WHERE user=?", [user]
        ).fetchone()

        return row["progress_conflict"] if row else DEFAULT_CONFLICT_MODE

    def put_many(self, user: str, items: list[Clean], now_ms: int | None = None) -> dict[str, Any]:
        """Store the checked items in one transaction: the newest ``updated_ms`` wins, an equal one keeps the larger position.

        A write that conflicts with a change since its base (``classify_write``) is parked in ``ask`` mode (the row is not
        touched; the item counts as ignored and is listed under ``conflicts``) or resolved to the larger position in
        ``furthest`` mode; ``newest`` keeps the old rule.
        """
        now = int(time.time() * MS_PER_S) if now_ms is None else now_ms
        stored = 0
        ignored = 0
        conflicts: list[dict[str, Any]] = []

        with self.db.transaction() as conn:
            mode = self._mode(conn, user)

            for item in items:
                mine = self._row(conn, user, item.id)

                if mine is not None:
                    decision = classify_write(
                        _position(mine), _incoming(item), item.base_updated_ms, mode
                    )

                    if decision is Decision.PARK:
                        theirs = progress_json(mine)
                        mine_json = clean_json(item)
                        self._park(conn, user, item.id, mine_json, theirs, now)
                        conflicts.append({"id": item.id, "mine": mine_json, "theirs": theirs})
                        ignored += 1
                        continue
                    if decision is Decision.FURTHEST:
                        self._write(conn, user, _furthest(item, mine, now), removed=False)
                        stored += 1
                        continue

                    if mine["updated_ms"] > item.updated_ms:
                        ignored += 1
                        continue
                    if mine["updated_ms"] == item.updated_ms and (
                        mine["removed"] or mine["position_ms"] >= item.position_ms
                    ):
                        ignored += 1
                        continue

                self._write(conn, user, item, removed=False)
                stored += 1

            seq = self._top(conn, user)

        return {"stored": stored, "ignored": ignored, "seq": seq, "conflicts": conflicts}

    @staticmethod
    def _park(
        conn: sqlite3.Connection,
        user: str,
        item_id: str,
        mine: dict[str, Any],
        theirs: dict[str, Any],
        now: int,
    ) -> None:
        conn.execute(
            "INSERT INTO film_progress_conflicts(user,id,mine_json,theirs_json,created_ms,resolved_ms,resolution)"
            " VALUES(?,?,?,?,?,NULL,'') ON CONFLICT(user,id) DO UPDATE SET mine_json=excluded.mine_json,"
            " theirs_json=excluded.theirs_json, created_ms=excluded.created_ms, resolved_ms=NULL, resolution=''",
            [user, item_id, json.dumps(mine), json.dumps(theirs), now],
        )

    def open_conflicts(self, user: str) -> dict[str, dict[str, Any]]:
        """The unresolved conflicts of the user by playable id, the parked incoming write as ``mine``."""
        rows = self.db.all(
            "SELECT * FROM film_progress_conflicts WHERE user=? AND resolved_ms IS NULL", [user]
        )

        return {row["id"]: json.loads(row["mine_json"]) for row in rows}

    def conflicts(self, user: str) -> list[dict[str, Any]]:
        """The unresolved conflicts, newest first (at most ``MAX_CONFLICTS``)."""
        rows = self.db.all(
            "SELECT * FROM film_progress_conflicts WHERE user=? AND resolved_ms IS NULL"
            " ORDER BY created_ms DESC, id LIMIT ?",
            [user, MAX_CONFLICTS],
        )

        return [conflict_json(row) for row in rows]

    def resolve(self, user: str, item_id: str, choice: str, now_ms: int) -> dict[str, Any] | None:
        """Apply the user's choice as a new row and mark the conflict resolved; None when there is no such conflict.

        ``furthest`` stores the largest position of the parked write, the parked row and the current row. ``mine`` and
        ``theirs`` store the chosen side, unless the current row was written after the conflict was parked: then the
        current row stays (a newer write is not overwritten) and only the conflict is closed. Resolving a closed
        conflict changes nothing and returns the stored row.
        """
        if choice not in RESOLVE_CHOICES:
            raise ProgressError("choice is furthest, mine or theirs.")

        with self.db.transaction() as conn:
            conflict = conn.execute(
                "SELECT * FROM film_progress_conflicts WHERE user=? AND id=?", [user, item_id]
            ).fetchone()

            if conflict is None:
                return None

            current = self._row(conn, user, item_id)

            if conflict["resolved_ms"] is not None:
                return {
                    "item": progress_json(current) if current is not None else None,
                    "seq": self._top(conn, user),
                }

            mine = json.loads(conflict["mine_json"])
            theirs = json.loads(conflict["theirs_json"])
            candidates = [mine, theirs] + ([_row_dict(current)] if current is not None else [])
            newer = current is not None and current["seq"] != theirs["seq"]
            dated = now_ms if current is None else max(now_ms, current["updated_ms"] + 1)

            if choice == FURTHEST:
                winner = max(candidates, key=_furthest_key)
                self._write(conn, user, _from_side(winner, dated), removed=False)
            elif not newer:
                side = mine if choice == MINE else theirs
                self._write(conn, user, _from_side(side, dated), removed=False)

            conn.execute(
                "UPDATE film_progress_conflicts SET resolved_ms=?, resolution=? WHERE user=? AND id=?",
                [now_ms, choice if not newer or choice == FURTHEST else "kept", user, item_id],
            )
            row = self._row(conn, user, item_id)
            seq = self._top(conn, user)
            self._rebase_stremio(conn, user, item_id, mine, row, now_ms)

        return {"item": progress_json(row), "seq": seq}

    @staticmethod
    def _rebase_stremio(
        conn: sqlite3.Connection,
        user: str,
        item_id: str,
        parked: dict[str, Any],
        row: Any,
        now_ms: int,
    ) -> None:
        """A resolved conflict is the new Stremio base: the server side is the row as it now stands, and for a parked
        Stremio position the Stremio side is the parked copy. The next sync then sees no change on either side since the
        base, so it pushes the choice to Stremio instead of parking the same divergence again."""
        if row is None:
            return

        if parked.get("device") == STREMIO_DEVICE:
            conn.execute(
                "UPDATE film_progress_stremio_base SET stremio_last_watched=?, stremio_offset_ms=?,"
                " server_updated_ms=?, seen_ms=? WHERE user=? AND id=?",
                [
                    parked["updated_ms"],
                    parked["position_ms"],
                    row["updated_ms"],
                    now_ms,
                    user,
                    item_id,
                ],
            )
        else:
            conn.execute(
                "UPDATE film_progress_stremio_base SET server_updated_ms=?, seen_ms=? WHERE user=? AND id=?",
                [row["updated_ms"], now_ms, user, item_id],
            )

    def remove(
        self,
        user: str,
        item_id: str,
        now_ms: int,
        *,
        at_ms: int | None = None,
        sent_ms: int | None = None,
        device: str = "",
        name: str = "",
        kind: str | None = None,
    ) -> int:
        """Drop a title from continue watching on every TV with a dismissal row and a new seq. Returns the seq.

        An episode removal dismisses its title (the title-level removal row, id equal to title_id) and keeps the episode
        row and its position, so opening the episode later resumes. The removal keeps the type, name and device of the
        stored row (the hints name them for a title not stored here) and takes ``device`` when the TV sends one. Without
        ``at_ms`` it is dated no earlier than the stored row, so a replay of an older write (a TV whose clock runs fast)
        stays ignored. With ``at_ms`` (the TV's clock when the viewer removed it, corrected by ``sent_ms``) it is dated
        then, never after the server clock; progress stored after that time is newer and is kept, so a removal sent late
        hides only what it was made over.
        """
        target = check_id(item_id)
        name = _hint_text(name, item_id, MAX_NAME_CHARS)
        device = _hint_text(device, item_id, MAX_DEVICE_CHARS)
        hint = _hint_type(kind, item_id)
        at = whole_ms(at_ms, "at_ms")
        sent = whole_ms(sent_ms, "sent_ms")

        with self.db.transaction() as conn:
            mine = self._row(conn, user, item_id)
            dismissal_id = target.title_id if target.season is not None else item_id
            stored = mine if dismissal_id == item_id else self._row(conn, user, dismissal_id)

            newest_episode = None
            if dismissal_id == item_id and target.season is None:
                newest_episode = conn.execute(
                    "SELECT * FROM film_progress WHERE user=? AND title_id=?"
                    " ORDER BY updated_ms DESC LIMIT 1",
                    [user, dismissal_id],
                ).fetchone()

            if at is None:
                when = max(
                    now_ms,
                    mine["updated_ms"] if mine is not None else 0,
                    stored["updated_ms"] if stored is not None else 0,
                    newest_episode["updated_ms"] if newest_episode is not None else 0,
                )
            else:
                when = min(now_ms, max(0, at + clock_shift(now_ms, sent)))

                if (mine is not None and mine["updated_ms"] > when) or (
                    stored is not None and stored["updated_ms"] > when
                ):
                    return self._top(conn, user)

            shape = mine if mine is not None else stored
            if shape is None and newest_episode is not None:
                shape = newest_episode
            keep_name = name or (shape["name"] if shape is not None else "") or ""
            keep_device = device or (shape["device"] if shape is not None else "") or ""
            keep_duration = shape["duration_ms"] if shape is not None else 0

            if target.season is not None:
                target = replace(
                    target,
                    id=dismissal_id,
                    title_id=dismissal_id,
                    type=SERIES,
                    season=None,
                    episode=None,
                    updated_ms=when,
                    duration_ms=keep_duration,
                    name=keep_name,
                    device=keep_device,
                )
            else:
                target.updated_ms = when
                target.duration_ms = keep_duration
                target.name = keep_name
                target.device = keep_device
                if mine is not None:
                    target.type = mine["type"]
                elif newest_episode is not None:
                    target.type = newest_episode["type"]
                else:
                    target.type = hint or MOVIE

            self._write(conn, user, target, removed=True)
            seq = self._top(conn, user)

        return seq

    def _top(self, conn: sqlite3.Connection, user: str) -> int:
        return self._next_seq(conn, user) - 1

    def _write(self, conn: sqlite3.Connection, user: str, item: Clean, *, removed: bool) -> None:
        seq = self._next_seq(conn, user)
        values = [
            user,
            item.id,
            item.title_id,
            item.type,
            item.name,
            item.poster,
            item.season,
            item.episode,
            0 if removed else item.position_ms,
            item.duration_ms,
            item.updated_ms,
            item.device,
            int(removed),
            seq,
        ]
        conn.execute(
            "INSERT INTO film_progress(user,id,title_id,type,name,poster,season,episode,position_ms,"
            "duration_ms,updated_ms,device,removed,seq) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(user,id) DO UPDATE SET title_id=excluded.title_id, type=excluded.type,"
            " name=CASE WHEN excluded.name='' THEN film_progress.name ELSE excluded.name END,"
            " poster=CASE WHEN excluded.poster='' THEN film_progress.poster ELSE excluded.poster END,"
            " season=excluded.season, episode=excluded.episode, position_ms=excluded.position_ms,"
            " duration_ms=CASE WHEN excluded.duration_ms>0 THEN excluded.duration_ms"
            " ELSE film_progress.duration_ms END, updated_ms=excluded.updated_ms,"
            " device=excluded.device, removed=excluded.removed, seq=excluded.seq",
            values,
        )

    def snapshot(self, user: str) -> dict[str, Any]:
        """Every title with a position, newest first (removals and empty rows left out)."""
        rows = self.db.all(
            "SELECT * FROM film_progress WHERE user=? AND removed=0 AND position_ms>0"
            " ORDER BY updated_ms DESC, seq DESC LIMIT ?",
            [user, MAX_LIST_ROWS],
        )

        return {"seq": self.top_seq(user), "items": [progress_json(row) for row in rows]}

    def changes(self, user: str, since: int = 0) -> dict[str, Any]:
        """The changes after ``since`` (removals included), at most one page, and the seq to ask from next."""
        rows = self.db.all(
            "SELECT * FROM film_progress WHERE user=? AND seq>? ORDER BY seq LIMIT ?",
            [user, since, MAX_FEED_PAGE + 1],
        )
        more = len(rows) > MAX_FEED_PAGE
        page = rows[:MAX_FEED_PAGE]
        items = [progress_json(row) for row in page]
        top = items[-1]["seq"] if items else since

        return {"seq": top, "more": more, "items": items}


def _row_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title_id": row["title_id"],
        "type": row["type"] or MOVIE,
        "name": row["name"] or "",
        "poster": row["poster"] or "",
        "season": row["season"],
        "episode": row["episode"],
        "position_ms": row["position_ms"],
        "duration_ms": row["duration_ms"],
        "updated_ms": row["updated_ms"],
        "device": row["device"] or "",
    }


def _from_side(side: dict[str, Any], now_ms: int) -> Clean:
    """A parked or stored side written again as a new row: dated now, device ``resolved``."""
    return Clean(
        id=side["id"],
        title_id=side["title_id"],
        type=side["type"],
        name=side["name"],
        poster=side["poster"],
        season=side["season"],
        episode=side["episode"],
        position_ms=side["position_ms"],
        duration_ms=side["duration_ms"],
        updated_ms=now_ms,
        device=RESOLVED_DEVICE,
    )


def conflict_json(row: Any) -> dict[str, Any]:
    mine = json.loads(row["mine_json"])
    theirs = json.loads(row["theirs_json"])

    return {
        "id": row["id"],
        "title_id": mine["title_id"],
        "name": mine["name"] or theirs["name"],
        "type": mine["type"],
        "season": mine["season"],
        "episode": mine["episode"],
        "mine": mine,
        "theirs": theirs,
        "created_ms": row["created_ms"],
    }


def _position(row: Any) -> Position:
    return Position(
        position_ms=row["position_ms"],
        duration_ms=row["duration_ms"],
        updated_ms=row["updated_ms"],
        removed=bool(row["removed"]),
    )


def _incoming(item: Clean) -> Position:
    return Position(item.position_ms, item.duration_ms, item.updated_ms)


def _furthest_key(side: dict[str, Any]) -> tuple[bool, int]:
    """A finished title is further than any position (its mark is stored as position 1 of 1)."""
    return (watched(side["position_ms"], side["duration_ms"], False), side["position_ms"])


def _incoming_side(item: Clean) -> dict[str, Any]:
    return {"position_ms": item.position_ms, "duration_ms": item.duration_ms}


def _furthest(item: Clean, mine: Any, now: int) -> Clean:
    """The larger of the incoming item and the stored row, dated now, with the device of the winner."""
    if _furthest_key(_incoming_side(item)) > _furthest_key(mine):
        return replace(item, updated_ms=now)

    return Clean(
        id=mine["id"],
        title_id=mine["title_id"],
        type=mine["type"] or MOVIE,
        name=mine["name"] or "",
        poster=mine["poster"] or "",
        season=mine["season"],
        episode=mine["episode"],
        position_ms=mine["position_ms"],
        duration_ms=mine["duration_ms"],
        updated_ms=now,
        device=mine["device"] or "",
    )


def clean_json(item: Clean) -> dict[str, Any]:
    """An incoming item as the conflict reply shows it (the same fields as a stored row, without ``seq``)."""
    return {
        "id": item.id,
        "title_id": item.title_id,
        "type": item.type,
        "name": item.name,
        "poster": item.poster,
        "season": item.season,
        "episode": item.episode,
        "position_ms": item.position_ms,
        "duration_ms": item.duration_ms,
        "updated_ms": item.updated_ms,
        "device": item.device,
        "watched": watched(item.position_ms, item.duration_ms, False),
        "removed": False,
    }


def watched(position_ms: int, duration_ms: int, removed: bool) -> bool:
    return not removed and duration_ms > 0 and position_ms >= duration_ms * WATCHED_SHARE


def progress_json(row: Any) -> dict[str, Any]:
    removed = bool(row["removed"])

    return {
        "id": row["id"],
        "title_id": row["title_id"],
        "type": row["type"] or MOVIE,
        "name": row["name"] or "",
        "poster": row["poster"] or "",
        "season": row["season"],
        "episode": row["episode"],
        "position_ms": row["position_ms"],
        "duration_ms": row["duration_ms"],
        "updated_ms": row["updated_ms"],
        "device": row["device"] or "",
        "watched": watched(row["position_ms"], row["duration_ms"], removed),
        "removed": removed,
        "seq": row["seq"],
    }
