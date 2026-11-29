"""The films library states, kept per user on the server: the server is the source of truth.

A state is one of ``want_to_watch``, ``watched``, ``liked`` and ``disliked``. ``want_to_watch``,
``liked`` and ``disliked`` belong to a title; ``watched`` belongs to a film, or to one episode of a
series (``video_id`` is ``<imdb>:<season>:<episode>``). Liked and disliked exclude each other;
watched combines with either.

Every row keeps ``value`` (on or off, so a removal is a change a TV can still learn about), the time
of the change (``changed_ms``), the ``origin`` (``tv``, ``web`` or ``stremio``) and ``seq``, a
per-user counter that grows with each change and is the cursor of the change feed. The newest change
wins: a write older than the stored row is ignored (``Result.stale``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .db import Database

WANT_TO_WATCH = "want_to_watch"
WATCHED = "watched"
LIKED = "liked"
DISLIKED = "disliked"
STATES = (WANT_TO_WATCH, WATCHED, LIKED, DISLIKED)
TITLE_STATES = (WANT_TO_WATCH, LIKED, DISLIKED)
EXCLUDES = {LIKED: DISLIKED, DISLIKED: LIKED}
ORIGINS = ("tv", "web", "stremio")
MOVIE = "movie"
SERIES = "series"
TYPES = (MOVIE, SERIES)
IMDB_RE = re.compile(r"^tt\d{5,10}$")
EPISODE_RE = re.compile(r"^(tt\d{5,10}):(\d{1,3}):(\d{1,4})$")
MAX_NAME_CHARS = 300
MAX_POSTER_CHARS = 500
MAX_FEED_ROWS = 5000
# A client clock may run ahead of the server's; a change is never dated further ahead than this.
MAX_CLOCK_SKEW_MS = 5 * 60_000


class StateError(ValueError):
    """A request that is not a valid state change. The message is plain words."""


@dataclass
class Result:
    changed: bool
    stale: bool = False


def parse_episode(video_id: str) -> tuple[str, int, int] | None:
    match = EPISODE_RE.match(video_id or "")

    return (match.group(1), int(match.group(2)), int(match.group(3))) if match else None


class FilmStates:
    def __init__(self, db: Database) -> None:
        self.db = db

    def validate(self, title_id: str, state: str, video_id: str, type_: str) -> str:
        """The checked type of the title; raises StateError for a combination that has no meaning."""
        if not IMDB_RE.match(title_id or ""):
            raise StateError("The title id is not an IMDb id.")
        if state not in STATES:
            raise StateError("Unknown state.")
        if type_ and type_ not in TYPES:
            raise StateError("The type is movie or series.")

        if video_id:
            episode = parse_episode(video_id)

            if state != WATCHED:
                raise StateError("Only watched belongs to an episode.")
            if episode is None or episode[0] != title_id:
                raise StateError("The episode id does not belong to the title.")
            if type_ == MOVIE:
                raise StateError("A movie has no episodes.")

            return SERIES

        if state == WATCHED and type_ == SERIES:
            raise StateError("A series is watched per episode.")

        return type_

    def _next_seq(self, user: str) -> int:
        row = self.db.one(
            "SELECT COALESCE(MAX(seq), 0) AS top FROM film_states WHERE user=?", [user]
        )

        return int(row["top"]) + 1

    def _row(self, user: str, title_id: str, video_id: str, state: str):
        return self.db.one(
            "SELECT value, changed_ms, origin FROM film_states"
            " WHERE user=? AND title_id=? AND video_id=? AND state=?",
            [user, title_id, video_id, state],
        )

    def _write(
        self, user: str, title_id: str, video_id: str, state: str, on: bool, at_ms: int, origin: str
    ) -> None:
        self.db.execute(
            "INSERT INTO film_states(user,title_id,video_id,state,value,changed_ms,origin,seq)"
            " VALUES(?,?,?,?,?,?,?,?)"
            " ON CONFLICT(user,title_id,video_id,state) DO UPDATE SET value=excluded.value,"
            " changed_ms=excluded.changed_ms, origin=excluded.origin, seq=excluded.seq",
            [user, title_id, video_id, state, int(on), at_ms, origin, self._next_seq(user)],
        )

    def _remember_title(
        self, user: str, title_id: str, type_: str, name: str, poster: str, at_ms: int
    ) -> None:
        name = (name or "").strip()[:MAX_NAME_CHARS]
        poster = (poster or "").strip()[:MAX_POSTER_CHARS]
        row = self.db.one(
            "SELECT name, poster, type FROM film_titles WHERE user=? AND title_id=?",
            [user, title_id],
        )

        if row is None:
            self.db.execute(
                "INSERT INTO film_titles(user,title_id,type,name,poster,updated_ms) VALUES(?,?,?,?,?,?)",
                [user, title_id, type_ or MOVIE, name, poster, at_ms],
            )
            return

        self.db.execute(
            "UPDATE film_titles SET type=?, name=?, poster=?, updated_ms=? WHERE user=? AND title_id=?",
            [
                type_ or row["type"],
                name or row["name"],
                poster or row["poster"],
                at_ms,
                user,
                title_id,
            ],
        )

    def set(
        self,
        user: str,
        title_id: str,
        state: str,
        on: bool,
        *,
        video_id: str = "",
        type: str = "",  # noqa: A002 - the wire name
        name: str = "",
        poster: str = "",
        origin: str = "tv",
        at_ms: int,
        now_ms: int,
    ) -> Result:
        """Turn one state on or off. An older change than the stored one is ignored (``stale``)."""
        if origin not in ORIGINS:
            raise StateError("Unknown origin.")

        known = self.db.one(
            "SELECT type FROM film_titles WHERE user=? AND title_id=?", [user, title_id]
        )
        kind = self.validate(title_id, state, video_id, type or (known["type"] if known else ""))
        at_ms = min(at_ms, now_ms + MAX_CLOCK_SKEW_MS)
        mine = self._row(user, title_id, video_id, state)

        if mine is not None and mine["changed_ms"] > at_ms:
            return Result(False, stale=True)

        other = EXCLUDES.get(state) if on else None
        other_row = self._row(user, title_id, video_id, other) if other else None

        if other_row is not None and other_row["value"] and other_row["changed_ms"] > at_ms:
            return Result(False, stale=True)

        if on and kind:
            self._remember_title(user, title_id, kind, name, poster, at_ms)
        elif on:
            self._remember_title(user, title_id, "", name, poster, at_ms)

        changed = bool(mine["value"]) != on if mine is not None else on

        # An off row for something never on is kept too: it stops an older "on" from arriving late.
        if changed or mine is None:
            self._write(user, title_id, video_id, state, on, at_ms, origin)

        if other and other_row is not None and other_row["value"]:
            self._write(user, title_id, video_id, other, False, at_ms, origin)
            changed = True

        return Result(changed)

    def clear_title(self, user: str, title_id: str, *, origin: str, at_ms: int, now_ms: int) -> int:
        """Turn off every state of a title and its episodes. Returns how many changed."""
        at_ms = min(at_ms, now_ms + MAX_CLOCK_SKEW_MS)
        rows = self.db.all(
            "SELECT video_id, state, changed_ms FROM film_states WHERE user=? AND title_id=? AND value=1",
            [user, title_id],
        )
        count = 0

        for row in rows:
            if row["changed_ms"] <= at_ms:
                self._write(user, title_id, row["video_id"], row["state"], False, at_ms, origin)
                count += 1

        return count

    def top_seq(self, user: str) -> int:
        return self._next_seq(user) - 1

    def changes(self, user: str, since: int = 0) -> dict[str, Any]:
        """The feed after ``since``, removals included, and the newest ``seq`` to ask from next time."""
        rows = self.db.all(
            "SELECT s.title_id, s.video_id, s.state, s.value, s.changed_ms, s.origin, s.seq,"
            " t.type, t.name, t.poster FROM film_states s"
            " LEFT JOIN film_titles t ON t.user=s.user AND t.title_id=s.title_id"
            " WHERE s.user=? AND s.seq>? ORDER BY s.seq LIMIT ?",
            [user, since, MAX_FEED_ROWS],
        )
        items = [change_json(row) for row in rows]
        top = items[-1]["seq"] if items else since

        return {"seq": top, "more": len(rows) >= MAX_FEED_ROWS, "items": items}

    def snapshot(self, user: str) -> dict[str, Any]:
        """Every state that is on now (no removals), with the ``seq`` to continue the feed from."""
        feed = self.changes(user, 0)
        items = [item for item in feed["items"] if item["on"]]

        return {**feed, "items": items}

    def titles(self, user: str) -> list[dict[str, Any]]:
        """Titles with at least one state on, newest change first, each with its states."""
        rows = self.db.all(
            "SELECT s.title_id, s.video_id, s.state, s.changed_ms, s.origin, t.type, t.name, t.poster"
            " FROM film_states s LEFT JOIN film_titles t ON t.user=s.user AND t.title_id=s.title_id"
            " WHERE s.user=? AND s.value=1 ORDER BY s.changed_ms DESC",
            [user],
        )
        by_title: dict[str, dict[str, Any]] = {}

        for row in rows:
            entry = by_title.setdefault(
                row["title_id"],
                {
                    "title_id": row["title_id"],
                    "type": row["type"] or MOVIE,
                    "name": row["name"] or row["title_id"],
                    "poster": row["poster"] or "",
                    "changed_ms": row["changed_ms"],
                    "states": [],
                    "watched_episodes": [],
                },
            )

            if row["video_id"]:
                entry["watched_episodes"].append(row["video_id"])
            else:
                entry["states"].append(row["state"])

        return list(by_title.values())


def change_json(row: Any) -> dict[str, Any]:
    return {
        "title_id": row["title_id"],
        "video_id": row["video_id"],
        "state": row["state"],
        "on": bool(row["value"]),
        "changed_ms": row["changed_ms"],
        "origin": row["origin"],
        "seq": row["seq"],
        "type": row["type"] or MOVIE,
        "name": row["name"] or "",
        "poster": row["poster"] or "",
    }
