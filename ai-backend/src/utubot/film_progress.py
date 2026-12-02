"""The films resume progress, kept per user on the server: where each film or episode was left.

One row per video: ``video_id`` is empty for a film and ``<imdb>:<season>:<episode>`` for an episode, so a
series keeps a position (and a finished mark) for every episode it was played in. The newest row of a
title is where the viewer is; the TVs and the Stremio sync read it as the title's resume point.

Every row keeps ``position_ms``, ``duration_ms``, the time of the change (``changed_ms``), the ``origin``
(``tv``, ``web`` or ``stremio``) and ``seq``, a per-user counter that grows with each change and is the
cursor of the change feed (like ``film_states.py``). The newest change wins: a write older than the stored
row is ignored (``Result.stale``), and a client clock far ahead of the server's is clamped.

Rules (the TV applies the same ones to its own copy, ``UtubotFilmsProgress``):

- A position under ``MIN_RESUME_MS`` is stored as 0: there is nothing to resume, and the row says so to
  every TV (the resume is cleared).
- A position at or above ``WATCHED_SHARE`` of the duration is a finished video. The row keeps its position
  (a TV shows the episode as watched from it) but ``resume_ms`` is 0.
- A finished episode moves the title on to the next episode only when the client names it
  (``next_video_id``): the next episode gets a pointer row (position 0, duration 0) dated just after the
  finish. A next episode that has a resume position of its own keeps it and becomes the current one; a next
  episode that is finished already is left as it is. Without ``next_video_id`` nothing moves.
- Writes are throttled by the client; the server only validates and applies them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .db import Database
from .film_states import (
    IMDB_RE,
    MAX_CLOCK_SKEW_MS,
    MAX_FEED_ROWS,
    MOVIE,
    ORIGINS,
    SERIES,
    TYPES,
    FilmStates,
    StateError,
    parse_episode,
)

# Mirrors UtubotFilmsProgress.MIN_RESUME_MS and WATCHED_SHARE on the TV: the same rule on both sides.
MIN_RESUME_MS = 30_000
WATCHED_SHARE = 0.9
# No film or episode is longer; a larger number is a client bug, not a position.
MAX_DURATION_MS = 24 * 3600 * 1000
# The pointer row of the next episode is dated one millisecond after the finish, so it is the newest row.
POINTER_AFTER_MS = 1


@dataclass
class Result:
    changed: bool
    stale: bool = False


def is_finished(position_ms: int, duration_ms: int) -> bool:
    return duration_ms > 0 and position_ms >= duration_ms * WATCHED_SHARE


@dataclass(frozen=True)
class Row:
    """One stored progress row with the rules applied to it."""

    title_id: str
    video_id: str
    position_ms: int
    duration_ms: int
    changed_ms: int
    origin: str
    seq: int

    @property
    def finished(self) -> bool:
        return is_finished(self.position_ms, self.duration_ms)

    @property
    def resume_ms(self) -> int:
        """Where to start: 0 for a finished video or a position under the minimum."""
        if self.finished or self.position_ms < MIN_RESUME_MS:
            return 0

        return self.position_ms

    @property
    def pointer(self) -> bool:
        """A queued next episode: never played, so no position and no duration."""
        return bool(self.video_id) and self.position_ms == 0 and self.duration_ms == 0


def row_of(raw: Any) -> Row:
    return Row(
        title_id=raw["title_id"],
        video_id=raw["video_id"],
        position_ms=raw["position_ms"],
        duration_ms=raw["duration_ms"],
        changed_ms=raw["changed_ms"],
        origin=raw["origin"],
        seq=raw["seq"],
    )


def row_json(row: Row, meta: Any = None) -> dict[str, Any]:
    """The wire form of a row; ``meta`` is the title's ``film_titles`` row (type, name, poster), when there is one."""
    return {
        "title_id": row.title_id,
        "video_id": row.video_id,
        "position_ms": row.position_ms,
        "duration_ms": row.duration_ms,
        "resume_ms": row.resume_ms,
        "finished": row.finished,
        "changed_ms": row.changed_ms,
        "origin": row.origin,
        "seq": row.seq,
        "type": (meta["type"] if meta is not None else "") or (SERIES if row.video_id else MOVIE),
        "name": (meta["name"] if meta is not None else "") or "",
        "poster": (meta["poster"] if meta is not None else "") or "",
    }


class FilmProgress:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.states = FilmStates(db)

    def validate(
        self,
        title_id: str,
        video_id: str,
        position_ms: Any,
        duration_ms: Any,
        type_: str,
        next_video_id: str,
    ) -> str:
        """The checked type of the title; raises StateError for a request that has no meaning."""
        if not IMDB_RE.match(title_id or ""):
            raise StateError("The title id is not an IMDb id.")
        if type_ and type_ not in TYPES:
            raise StateError("The type is movie or series.")

        for value in (position_ms, duration_ms):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise StateError("position_ms and duration_ms are whole milliseconds, 0 or more.")
            if value > MAX_DURATION_MS:
                raise StateError("The position or the length is longer than any film.")

        if video_id:
            episode = parse_episode(video_id)

            if episode is None or episode[0] != title_id:
                raise StateError("The episode id does not belong to the title.")
            if type_ == MOVIE:
                raise StateError("A movie has no episodes.")

            kind = SERIES
        else:
            if type_ == SERIES:
                raise StateError("A series keeps its progress per episode.")

            kind = type_

        if next_video_id:
            following = parse_episode(next_video_id)

            if not video_id or following is None or following[0] != title_id:
                raise StateError("next_video_id is an episode of the same series.")
            if next_video_id == video_id:
                raise StateError("next_video_id is another episode.")

        return kind

    def _next_seq(self, user: str) -> int:
        row = self.db.one(
            "SELECT COALESCE(MAX(seq), 0) AS top FROM film_progress WHERE user=?", [user]
        )

        return int(row["top"]) + 1

    def row(self, user: str, title_id: str, video_id: str) -> Row | None:
        found = self.db.one(
            "SELECT * FROM film_progress WHERE user=? AND title_id=? AND video_id=?",
            [user, title_id, video_id],
        )

        return row_of(found) if found is not None else None

    def _write(
        self,
        user: str,
        title_id: str,
        video_id: str,
        position_ms: int,
        duration_ms: int,
        at_ms: int,
        origin: str,
    ) -> None:
        self.db.execute(
            "INSERT INTO film_progress(user,title_id,video_id,position_ms,duration_ms,changed_ms,origin,seq)"
            " VALUES(?,?,?,?,?,?,?,?)"
            " ON CONFLICT(user,title_id,video_id) DO UPDATE SET position_ms=excluded.position_ms,"
            " duration_ms=excluded.duration_ms, changed_ms=excluded.changed_ms,"
            " origin=excluded.origin, seq=excluded.seq",
            [
                user,
                title_id,
                video_id,
                position_ms,
                duration_ms,
                at_ms,
                origin,
                self._next_seq(user),
            ],
        )

    @staticmethod
    def normalized(position_ms: int, duration_ms: int) -> tuple[int, int]:
        """The stored position and duration: the position is cut to the duration, and a position under the minimum is 0
        unless the video is so short that it is finished."""
        if duration_ms > 0:
            position_ms = min(position_ms, duration_ms)

        if not is_finished(position_ms, duration_ms) and position_ms < MIN_RESUME_MS:
            position_ms = 0

        return position_ms, duration_ms

    def set(
        self,
        user: str,
        title_id: str,
        video_id: str,
        position_ms: int,
        duration_ms: int,
        *,
        type: str = "",  # noqa: A002 - the wire name
        name: str = "",
        poster: str = "",
        origin: str = "tv",
        at_ms: int,
        now_ms: int,
        next_video_id: str = "",
    ) -> Result:
        """Store where a video was left. An older change than the stored one is ignored (``stale``)."""
        if origin not in ORIGINS:
            raise StateError("Unknown origin.")

        known = self.db.one(
            "SELECT type FROM film_titles WHERE user=? AND title_id=?", [user, title_id]
        )
        # An episode id says the title is a series; only a film-level row is judged by what the title is known as.
        declared = type or ("" if video_id or not known else known["type"])
        kind = self.validate(title_id, video_id, position_ms, duration_ms, declared, next_video_id)
        at_ms = min(at_ms, now_ms + MAX_CLOCK_SKEW_MS)
        mine = self.row(user, title_id, video_id)

        if mine is not None and mine.changed_ms > at_ms:
            return Result(False, stale=True)

        position_ms, duration_ms = self.normalized(position_ms, duration_ms)
        self.states.remember_title(user, title_id, kind, name, poster, at_ms)
        changed = mine is None or (mine.position_ms, mine.duration_ms) != (position_ms, duration_ms)

        if changed:
            self._write(user, title_id, video_id, position_ms, duration_ms, at_ms, origin)

        if next_video_id and is_finished(position_ms, duration_ms):
            changed = self._point_at(user, title_id, next_video_id, at_ms, origin) or changed

        return Result(changed)

    def _point_at(
        self, user: str, title_id: str, video_id: str, finished_at_ms: int, origin: str
    ) -> bool:
        """Make ``video_id`` the current episode of the title after a finished one. True when a row changed."""
        at_ms = finished_at_ms + POINTER_AFTER_MS
        row = self.row(user, title_id, video_id)

        if row is not None and (row.changed_ms >= at_ms or row.finished):
            return False

        position_ms, duration_ms = (row.position_ms, row.duration_ms) if row else (0, 0)

        if row is not None and not row.resume_ms:
            position_ms, duration_ms = 0, 0

        self._write(user, title_id, video_id, position_ms, duration_ms, at_ms, origin)

        return True

    def top_seq(self, user: str) -> int:
        return self._next_seq(user) - 1

    def changes(self, user: str, since: int = 0) -> dict[str, Any]:
        """The feed after ``since`` and the newest ``seq`` to ask from next time."""
        rows = self.db.all(
            "SELECT p.title_id, p.video_id, p.position_ms, p.duration_ms, p.changed_ms, p.origin, p.seq,"
            " t.type AS type, t.name AS name, t.poster AS poster FROM film_progress p"
            " LEFT JOIN film_titles t ON t.user=p.user AND t.title_id=p.title_id"
            " WHERE p.user=? AND p.seq>? ORDER BY p.seq LIMIT ?",
            [user, since, MAX_FEED_ROWS],
        )
        items = [row_json(row_of(r), r) for r in rows]
        top = items[-1]["seq"] if items else since

        return {"seq": top, "more": len(rows) >= MAX_FEED_ROWS, "items": items}

    def latest(self, user: str, title_id: str) -> Row | None:
        """The newest row of a title: the episode the viewer is on (or a film's own row)."""
        found = self.db.one(
            "SELECT * FROM film_progress WHERE user=? AND title_id=?"
            " ORDER BY changed_ms DESC, seq DESC LIMIT 1",
            [user, title_id],
        )

        return row_of(found) if found is not None else None

    def resume(self, user: str, title_id: str) -> dict[str, Any]:
        """What a TV needs to open a title: the newest row, and the part of it that can be resumed."""
        last = self.latest(user, title_id)
        meta = self.db.one(
            "SELECT type, name, poster FROM film_titles WHERE user=? AND title_id=?",
            [user, title_id],
        )
        shown = row_json(last, meta) if last is not None else None

        return {
            "title_id": title_id,
            "last": shown,
            "resume": shown if last is not None and last.resume_ms else None,
        }

    def newest_by_title(self, user: str) -> dict[str, Row]:
        """The newest row of every title the user has progress for."""
        rows = self.db.all(
            "SELECT * FROM film_progress WHERE user=? ORDER BY changed_ms, seq", [user]
        )
        newest: dict[str, Row] = {}

        for raw in rows:
            newest[raw["title_id"]] = row_of(raw)

        return newest
