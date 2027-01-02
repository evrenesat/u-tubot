"""Continue watching of films and series, derived from progress rows alone (design section C, rules R1-R8).

``derive_continue`` is a pure function: no database, no clock and no network. Its inputs are the user's progress rows
(live and removed, as the server keeps them), the ids of the films and episodes marked watched, the episode lists of
the series it needs (``{title_id: [{season, episode, name, released_ms}]}``), the dismissal times of titles and the
server clock in milliseconds. Its output is ``(items, hidden)``: one card per title that has a card, and one entry
with a reason for every other title that has a live row. The route also carries the watched ids it was given as
``watched_ids``, so every TV reads the same authoritative watched set.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .film_progress import STREMIO_DEVICE, WATCHED_SHARE
from .film_states import IMDB_RE, MOVIE, SERIES

MARK_POSITION_MS = 1
MIN_FINISH_DURATION_MS = 120_000
FLOOR_MS = 30_000
STREMIO_FLOOR_MS = 1_000
MIN_REWATCH_MS = 5 * 60_000
REWATCH_SHARE = 0.2
SPECIALS_SEASON = 0

RESUME = "resume"
NEXT = "next"
FINISHED_UNKNOWN = "finished_unknown"

EPISODES_UNKNOWN = "episodes_unknown"
DISMISSED = "dismissed"
FILM_FINISHED = "film_finished"
SERIES_COMPLETE = "series_complete"
WAITING_FOR_AIR_DATE = "waiting_for_air_date"
BELOW_FLOOR = "below_floor"
UNSUPPORTED_ID = "unsupported_id"
HIDDEN_REASONS = (
    DISMISSED,
    FILM_FINISHED,
    SERIES_COMPLETE,
    WAITING_FOR_AIR_DATE,
    BELOW_FLOOR,
    UNSUPPORTED_ID,
)


def episode_id(title_id: str, season: int, episode: int) -> str:
    return f"{title_id}:{season}:{episode}"


def _is_mark(row: Mapping[str, Any]) -> bool:
    return row["position_ms"] == MARK_POSITION_MS and row["duration_ms"] == MARK_POSITION_MS


def _row_own_finished(row: Mapping[str, Any]) -> bool:
    if _is_mark(row):
        return True

    duration = row["duration_ms"]

    return duration >= MIN_FINISH_DURATION_MS and row["position_ms"] >= WATCHED_SHARE * duration


def _row_finished(row: Mapping[str, Any], watched: set[str]) -> bool:
    if _is_mark(row):
        return True

    if row["duration_ms"] < MIN_FINISH_DURATION_MS:
        return False

    return row["id"] in watched or _row_own_finished(row)


def _row_started(row: Mapping[str, Any], watched: set[str]) -> bool:
    if _row_finished(row, watched):
        return False
    if row["duration_ms"] < MIN_FINISH_DURATION_MS:
        return False

    floor = STREMIO_FLOOR_MS if row["device"] == STREMIO_DEVICE else FLOOR_MS

    return row["position_ms"] >= floor


def _order(row: Mapping[str, Any]) -> tuple[int, int]:
    return row["updated_ms"], row["seq"]


def _episode_key(entry: Mapping[str, Any]) -> tuple[int, int]:
    return entry["season"], entry["episode"]


def _row_rewatch(row: Mapping[str, Any]) -> bool:
    return (
        row["position_ms"] >= MIN_REWATCH_MS
        or row["position_ms"] >= REWATCH_SHARE * row["duration_ms"]
    )


def _anchor_candidates(
    anchors: list[Mapping[str, Any]], watched: set[str]
) -> list[Mapping[str, Any]]:
    series = [row for row in anchors if row["type"] == SERIES and row["season"] is not None]
    furthest = max(series, key=_episode_key) if series else None
    candidates: list[Mapping[str, Any]] = []

    for row in anchors:
        if (
            row["type"] == SERIES
            and row["season"] is not None
            and furthest is not None
            and _episode_key(row) < _episode_key(furthest)
            and not _row_own_finished(row)
            and not _row_rewatch(row)
        ):
            continue
        candidates.append(row)

    return candidates


def _card(anchor: Mapping[str, Any], kind: str, **fields: Any) -> dict[str, Any]:
    card = {
        "title_id": anchor["title_id"],
        "type": anchor["type"] or MOVIE,
        "name": anchor["name"] or "",
        "poster": anchor["poster"] or "",
        "kind": kind,
        "id": anchor["id"],
        "season": anchor["season"],
        "episode": anchor["episode"],
        "episode_title": "",
        "position_ms": anchor["position_ms"],
        "duration_ms": anchor["duration_ms"],
        "updated_ms": anchor["updated_ms"],
        "device": anchor["device"] or "",
        "reason": None,
    }
    card.update(fields)

    return card


def _hidden(title_id: str, name: str, reason: str) -> dict[str, Any]:
    return {"title_id": title_id, "name": name or "", "reason": reason}


def _series_outcome(
    anchor: Mapping[str, Any],
    episodes: list[Mapping[str, Any]],
    watched: set[str],
    finished_ids: set[str],
    now_ms: int,
) -> tuple[str, Any]:
    """The card of a finished series anchor (R4), as ``("card", dict)`` or ``("hidden", reason)``."""
    if anchor["season"] == SPECIALS_SEASON or not episodes:
        return "card", _card(anchor, FINISHED_UNKNOWN, reason=EPISODES_UNKNOWN)

    position = (anchor["season"], anchor["episode"])
    ordered = sorted(episodes, key=_episode_key)

    if position not in {_episode_key(entry) for entry in ordered}:
        return "card", _card(anchor, FINISHED_UNKNOWN, reason=EPISODES_UNKNOWN)

    after = [entry for entry in ordered if _episode_key(entry) > position]

    if not after:
        return "hidden", SERIES_COMPLETE

    unfinished = [
        entry
        for entry in after
        if episode_id(anchor["title_id"], entry["season"], entry["episode"]) not in watched
        and episode_id(anchor["title_id"], entry["season"], entry["episode"]) not in finished_ids
    ]

    if not unfinished:
        return "hidden", SERIES_COMPLETE

    aired = [
        entry
        for entry in unfinished
        if entry.get("released_ms") is None or entry["released_ms"] <= now_ms
    ]

    if not aired:
        return "hidden", WAITING_FOR_AIR_DATE

    following = aired[0]

    return "card", _card(
        anchor,
        NEXT,
        id=episode_id(anchor["title_id"], following["season"], following["episode"]),
        season=following["season"],
        episode=following["episode"],
        episode_title=following.get("name") or "",
        position_ms=0,
        duration_ms=0,
    )


def derive_continue(
    progress_rows: Iterable[Mapping[str, Any]],
    watched_states: Iterable[str],
    episode_lists: Mapping[str, list[Mapping[str, Any]]],
    dismissals: Mapping[str, int],
    now_ms: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    watched = set(watched_states)
    rows_by_title: dict[str, list[Mapping[str, Any]]] = {}
    removals: dict[str, int] = {}

    for row in progress_rows:
        if row["removed"]:
            if row["id"] == row["title_id"]:
                removals[row["title_id"]] = max(removals.get(row["title_id"], 0), row["updated_ms"])
            continue
        rows_by_title.setdefault(row["title_id"], []).append(row)

    finished_ids = {
        row["id"] for rows in rows_by_title.values() for row in rows if _row_finished(row, watched)
    }
    items: list[tuple[tuple[int, int, str], dict[str, Any]]] = []
    hidden: list[dict[str, Any]] = []

    for title_id in sorted(rows_by_title):
        rows = rows_by_title[title_id]
        newest_name = max(rows, key=_order)["name"]

        if not IMDB_RE.match(title_id):
            hidden.append(_hidden(title_id, newest_name, UNSUPPORTED_ID))
            continue

        anchors = [row for row in rows if _row_finished(row, watched) or _row_started(row, watched)]

        if not anchors:
            hidden.append(_hidden(title_id, newest_name, BELOW_FLOOR))
            continue

        candidates = _anchor_candidates(anchors, watched)
        anchor = max(candidates, key=_order)

        if anchor["type"] == SERIES and anchor["season"] == SPECIALS_SEASON:
            outside = [row for row in candidates if row["season"] != SPECIALS_SEASON]
            if outside:
                anchor = max(outside, key=_order)

        hide_times = [
            t for t in (removals.get(title_id), dismissals.get(title_id)) if t is not None
        ]

        if hide_times and anchor["updated_ms"] <= max(hide_times):
            hidden.append(_hidden(title_id, newest_name, DISMISSED))
            continue

        if anchor["type"] != SERIES:
            if _row_finished(anchor, watched):
                hidden.append(_hidden(title_id, anchor["name"], FILM_FINISHED))
            else:
                items.append(
                    ((-anchor["updated_ms"], -anchor["seq"], title_id), _card(anchor, RESUME))
                )
            continue

        if _row_started(anchor, watched):
            card = _card(anchor, RESUME)
            card["episode_title"] = next(
                (
                    entry.get("name") or ""
                    for entry in episode_lists.get(title_id) or []
                    if (entry["season"], entry["episode"]) == (anchor["season"], anchor["episode"])
                ),
                "",
            )
            items.append(((-anchor["updated_ms"], -anchor["seq"], title_id), card))
            continue

        outcome, value = _series_outcome(
            anchor, list(episode_lists.get(title_id) or []), watched, finished_ids, now_ms
        )
        if outcome == "hidden":
            hidden.append(_hidden(title_id, anchor["name"], value))
        else:
            items.append(((-anchor["updated_ms"], -anchor["seq"], title_id), value))

    shown = [card for _, card in sorted(items, key=lambda pair: pair[0])]
    hidden.sort(key=lambda entry: entry["title_id"])

    return shown, hidden
