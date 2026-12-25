"""What comes next in a series, for the screen state's `next` when the TV has not reported one.

The kept episode list (`film_episodes`, what `film_episodes.py` stores) is read with the same lookup as
`research.py` `_episode_lines`: the title id from the film's id, rows ordered by season and episode. Only the numbers
of the episode after the one on screen are derived, never its name. See `ai/CONTRACT.md`
("Screen state, frame and asks").
"""

from __future__ import annotations

from typing import Any

from .db import Database
from .films import parse_source_key


def _title_id(film_id: Any) -> str | None:
    """The IMDb id of a film source key (`imdb:tt0204993:S5E10`), when it is one."""
    try:
        return parse_source_key(str(film_id or ""))[0]
    except ValueError:
        return None


def next_episode(db: Database, state: dict[str, Any]) -> dict[str, Any] | None:
    """`{'season', 'episode'}` of the episode after the film on screen, or None: the screen is not a film episode,
    the title is unknown, the episode is not in the list, or nothing follows it. No episode name."""
    if state.get("screen") != "film":
        return None
    film = state.get("film") or {}
    season, episode = film.get("season"), film.get("episode")
    if season is None or episode is None:
        return None
    title_id = _title_id(film.get("id"))
    if title_id is None:
        return None
    rows = db.all(
        "SELECT season, episode FROM film_episodes WHERE title_id=? ORDER BY season, episode",
        [title_id],
    )
    keys = [(int(row["season"]), int(row["episode"])) for row in rows]
    if (season, episode) not in keys:
        return None
    following = keys.index((season, episode)) + 1
    if following >= len(keys):
        return None
    return {"season": keys[following][0], "episode": keys[following][1]}
