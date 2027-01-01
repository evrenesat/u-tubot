"""Property tests for derive_continue (design checkpoint 4): seeded random rows must keep rules R1-R8.

The table test pins one case per shape; this file draws 300 seeded cases (`random.Random(seed)`, no new dependency)
and checks the invariants that must hold for every mix of rows. Every failure names its seed so it can be replayed.
"""

from __future__ import annotations

import random
from typing import Any

from utubot.film_continue import (
    DISMISSED,
    FLOOR_MS,
    HIDDEN_REASONS,
    MARK_POSITION_MS,
    MIN_REWATCH_MS,
    NEXT,
    REWATCH_SHARE,
    SPECIALS_SEASON,
    STREMIO_FLOOR_MS,
    _row_finished,
    _row_own_finished,
    _row_started,
    derive_continue,
    episode_id,
)
from utubot.film_progress import STREMIO_DEVICE
from utubot.film_states import IMDB_RE, MOVIE, SERIES

SEED_COUNT = 300
LOCAL_TITLE = "kitsu:900001"
FIRST_TITLE = 9_000_001
MAX_TITLES = 4
MAX_ROWS_PER_TITLE = 6
MAX_SEASONS = 2
MAX_EPISODES = 8
PROBE_SEASON = 9
NOW_MS = 1_800_000_000_000
DAY_MS = 86_400_000
DURATIONS_MS = (600_000, 2_700_000, 6_000_000)
TV_DEVICE = "Test TV B"
DEVICES = ("Test TV A", TV_DEVICE, STREMIO_DEVICE)
NAMES = ("Synthetic Film", "Synthetic Show", "Another Synthetic Show")
PROGRESS_TIMES_MS = tuple(
    NOW_MS - offset for offset in (30 * DAY_MS, 10 * DAY_MS, DAY_MS, 3_600_000, 60_000)
)
RELEASED_MS = (
    NOW_MS - 30 * DAY_MS,
    NOW_MS - DAY_MS,
    NOW_MS - 3_600_000,
    NOW_MS + DAY_MS,
    NOW_MS + 30 * DAY_MS,
    NOW_MS + 90 * DAY_MS,
    None,
)


def _episodes(rng: random.Random) -> list[dict[str, Any]]:
    entries = [
        {
            "season": season,
            "episode": episode,
            "name": f"Synthetic {season}x{episode}",
            "released_ms": rng.choice(RELEASED_MS),
        }
        for season in range(1, rng.randint(1, MAX_SEASONS) + 1)
        for episode in range(1, rng.randint(2, MAX_EPISODES) + 1)
    ]
    rng.shuffle(entries)

    return entries


def _titles(rng: random.Random) -> list[dict[str, Any]]:
    titles = [
        {
            "title_id": f"tt{FIRST_TITLE + index}",
            "type": rng.choice((MOVIE, SERIES)),
            "name": rng.choice(NAMES),
            "poster": rng.choice(("", "/posters/synthetic.jpg")),
        }
        for index in range(rng.randint(2, MAX_TITLES))
    ]
    for title in titles:
        title["episodes"] = _episodes(rng) if title["type"] == SERIES else None

    titles.append(
        {
            "title_id": LOCAL_TITLE,
            "type": MOVIE,
            "name": "Synthetic Local",
            "poster": "",
            "episodes": None,
        }
    )
    rng.shuffle(titles)

    return titles


def _position(rng: random.Random, duration_ms: int, device: str) -> tuple[int, int]:
    floor = STREMIO_FLOOR_MS if device == STREMIO_DEVICE else FLOOR_MS
    shape = rng.choice(("zero", "under", "over", "finished", "mark"))

    if shape == "mark":
        return MARK_POSITION_MS, MARK_POSITION_MS
    if shape == "zero":
        return 0, duration_ms
    if shape == "under":
        return rng.randrange(floor), duration_ms
    if shape == "over":
        return rng.randint(floor, duration_ms // 2), duration_ms

    return int(duration_ms * 0.94), duration_ms


def _live_row(rng: random.Random, title: dict[str, Any], seq: int) -> dict[str, Any]:
    device = rng.choice(DEVICES)
    duration_ms = rng.choice(DURATIONS_MS)
    position_ms, duration_ms = _position(rng, duration_ms, device)

    if title["type"] == SERIES:
        season = rng.choice((SPECIALS_SEASON, 1, 2))
        episode = rng.randint(1, MAX_EPISODES)
        row_id = episode_id(title["title_id"], season, episode)
    else:
        season = None
        episode = None
        row_id = title["title_id"]

    return {
        "id": row_id,
        "title_id": title["title_id"],
        "type": title["type"],
        "name": title["name"],
        "poster": title["poster"],
        "season": season,
        "episode": episode,
        "position_ms": position_ms,
        "duration_ms": duration_ms,
        "updated_ms": rng.choice(PROGRESS_TIMES_MS),
        "device": device,
        "removed": False,
        "seq": seq,
    }


def _removal(title: dict[str, Any], seq: int, updated_ms: int) -> dict[str, Any]:
    return {
        "id": title["title_id"],
        "title_id": title["title_id"],
        "type": title["type"],
        "name": title["name"],
        "poster": title["poster"],
        "season": None,
        "episode": None,
        "position_ms": 0,
        "duration_ms": 0,
        "updated_ms": updated_ms,
        "device": "",
        "removed": True,
        "seq": seq,
    }


def make_case(rng: random.Random) -> dict[str, Any]:
    """One case: live and removed rows, watched ids, episode lists, dismissals and the clock."""
    rows: list[dict[str, Any]] = []
    episodes: dict[str, list[dict[str, Any]]] = {}
    dismissals: dict[str, int] = {}
    watched: list[str] = []
    seq = 0

    for title in _titles(rng):
        title_id = title["title_id"]

        if title["episodes"]:
            episodes[title_id] = title["episodes"]
        if rng.random() < 0.4:
            dismissals[title_id] = rng.choice(PROGRESS_TIMES_MS)
        if rng.random() < 0.4:
            watched.append(
                title_id
                if title["type"] != SERIES
                else episode_id(title_id, rng.randint(1, MAX_SEASONS), rng.randint(1, MAX_EPISODES))
            )
        if rng.random() < 0.3:
            seq += 1
            rows.append(_removal(title, seq, rng.choice(PROGRESS_TIMES_MS)))
        for _ in range(rng.randint(0, MAX_ROWS_PER_TITLE)):
            seq += 1
            rows.append(_live_row(rng, title, seq))

    rng.shuffle(rows)

    return {
        "rows": rows,
        "watched": watched,
        "episodes": episodes,
        "dismissals": dismissals,
        "now_ms": NOW_MS,
    }


def _cases():
    for seed in range(SEED_COUNT):
        yield seed, make_case(random.Random(seed))


def _run(case: dict[str, Any]):
    return derive_continue(
        case["rows"], case["watched"], case["episodes"], case["dismissals"], case["now_ms"]
    )


def _live_rows(case: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {}
    for row in case["rows"]:
        if not row["removed"]:
            rows.setdefault(row["title_id"], []).append(row)

    return rows


def _anchors(rows: list[dict[str, Any]], watched: set[str]) -> list[dict[str, Any]]:
    return [row for row in rows if _row_finished(row, watched) or _row_started(row, watched)]


def _anchor(title_id: str, rows: list[dict[str, Any]], watched: set[str]):
    anchors = _anchors(rows, watched)

    if not anchors:
        return None

    series = [row for row in anchors if row["type"] == SERIES and row["season"] is not None]
    furthest = max(series, key=lambda row: (row["season"], row["episode"])) if series else None
    candidates = []

    for row in anchors:
        if (
            row["type"] == SERIES
            and row["season"] is not None
            and furthest is not None
            and (row["season"], row["episode"]) < (furthest["season"], furthest["episode"])
            and not _row_own_finished(row)
            and row["position_ms"] < MIN_REWATCH_MS
            and row["position_ms"] < REWATCH_SHARE * row["duration_ms"]
        ):
            continue
        candidates.append(row)

    anchor = max(candidates, key=lambda row: (row["updated_ms"], row["seq"]))

    if anchor["type"] == SERIES and anchor["season"] == SPECIALS_SEASON:
        outside = [row for row in candidates if row["season"] != SPECIALS_SEASON]
        if outside:
            anchor = max(outside, key=lambda row: (row["updated_ms"], row["seq"]))

    return anchor


def test_the_output_does_not_depend_on_the_order_of_the_rows():
    for seed, case in _cases():
        first = _run(case)
        shuffled = random.Random(seed + SEED_COUNT)
        second = derive_continue(
            shuffled.sample(case["rows"], len(case["rows"])),
            shuffled.sample(case["watched"], len(case["watched"])),
            case["episodes"],
            case["dismissals"],
            case["now_ms"],
        )

        assert first == second, f"seed {seed}"


def test_every_title_with_a_live_row_appears_once():
    for seed, case in _cases():
        items, hidden = _run(case)
        live = {row["title_id"] for row in case["rows"] if not row["removed"]}
        removed_only = {row["title_id"] for row in case["rows"] if row["removed"]} - live
        shown = [item["title_id"] for item in items]
        dropped = [entry["title_id"] for entry in hidden]

        assert sorted(shown + dropped) == sorted(live), f"seed {seed}"
        assert not removed_only & set(shown + dropped), f"seed {seed}"
        assert all(entry["reason"] in HIDDEN_REASONS for entry in hidden), f"seed {seed}"


def test_items_are_ordered_by_their_anchor_and_hold_each_title_once():
    for seed, case in _cases():
        items, _ = _run(case)
        rows = _live_rows(case)
        watched = set(case["watched"])
        keys = []

        for item in items:
            title_id = item["title_id"]
            anchor = _anchor(title_id, rows[title_id], watched)

            assert anchor is not None, f"seed {seed} {title_id}"
            assert item["updated_ms"] == anchor["updated_ms"], f"seed {seed} {title_id}"
            keys.append((-anchor["updated_ms"], -anchor["seq"], title_id))

        assert keys == sorted(keys), f"seed {seed}"
        assert len({item["title_id"] for item in items}) == len(items), f"seed {seed}"


def test_a_next_card_names_an_aired_unfinished_episode_after_the_anchor():
    for seed, case in _cases():
        items, _ = _run(case)
        rows = _live_rows(case)
        watched = set(case["watched"])
        finished = {
            row["id"]
            for title_rows in rows.values()
            for row in title_rows
            if _row_finished(row, watched)
        }

        for item in items:
            if item["kind"] != NEXT:
                continue

            title_id = item["title_id"]
            position = (item["season"], item["episode"])
            entry = next(
                (
                    candidate
                    for candidate in case["episodes"].get(title_id) or []
                    if (candidate["season"], candidate["episode"]) == position
                ),
                None,
            )
            anchor = _anchor(title_id, rows[title_id], watched)

            assert entry is not None, f"seed {seed} {title_id}"
            assert item["id"] == episode_id(title_id, item["season"], item["episode"]), (
                f"seed {seed} {title_id}"
            )
            assert position > (anchor["season"], anchor["episode"]), f"seed {seed} {title_id}"
            released = entry["released_ms"]
            assert released is None or released <= case["now_ms"], f"seed {seed} {title_id}"
            assert item["id"] not in watched, f"seed {seed} {title_id}"
            assert item["id"] not in finished, f"seed {seed} {title_id}"
            assert item["position_ms"] == 0, f"seed {seed} {title_id}"


def test_a_row_under_the_floor_does_not_change_a_card():
    for seed, case in _cases():
        items, hidden = _run(case)

        if not items:
            continue

        rows = _live_rows(case)
        rng = random.Random(seed)
        seq = max(row["seq"] for row in case["rows"])

        for item in items:
            title_id = item["title_id"]
            title_rows = rows[title_id]
            duration_ms = rng.choice(DURATIONS_MS)
            seq += 1
            probe = {
                "id": episode_id(title_id, PROBE_SEASON, PROBE_SEASON),
                "title_id": title_id,
                "type": title_rows[0]["type"],
                "name": title_rows[0]["name"],
                "poster": title_rows[0]["poster"],
                "season": PROBE_SEASON,
                "episode": PROBE_SEASON,
                "position_ms": rng.randrange(FLOOR_MS),
                "duration_ms": duration_ms,
                "updated_ms": max(row["updated_ms"] for row in title_rows) + 1,
                "device": TV_DEVICE,
                "removed": False,
                "seq": seq,
            }
            grown = {**case, "rows": [*case["rows"], probe]}

            assert _run(grown) == (items, hidden), f"seed {seed} {title_id}"


def test_a_removal_hides_a_title_only_when_it_is_newer_than_its_anchor():
    for seed, case in _cases():
        _, hidden = _run(case)
        reasons = {entry["title_id"]: entry["reason"] for entry in hidden}
        rows = _live_rows(case)
        watched = set(case["watched"])
        removals: dict[str, int] = {}

        for row in case["rows"]:
            if row["removed"] and row["id"] == row["title_id"]:
                removals[row["title_id"]] = max(removals.get(row["title_id"], 0), row["updated_ms"])

        for title_id, title_rows in rows.items():
            removal = removals.get(title_id)

            if removal is None or not IMDB_RE.match(title_id):
                continue

            anchor = _anchor(title_id, title_rows, watched)

            if anchor is None:
                continue

            newest = anchor["updated_ms"]
            dismissal = case["dismissals"].get(title_id)

            if removal >= newest:
                assert reasons.get(title_id) == DISMISSED, f"seed {seed} {title_id}"
            elif dismissal is None or dismissal < newest:
                assert reasons.get(title_id) != DISMISSED, f"seed {seed} {title_id}"


def test_a_watched_mark_never_hides_a_series_that_still_has_an_aired_episode():
    for seed, case in _cases():
        items, _ = _run(case)
        rows = _live_rows(case)
        watched = set(case["watched"])

        for title_id in sorted(item["title_id"] for item in items):
            title_rows = rows.get(title_id) or []
            anchor = _anchor(title_id, title_rows, watched)

            if anchor is None or anchor["type"] != SERIES:
                continue

            row_ids = {row["id"] for row in case["rows"] if row["title_id"] == title_id}
            left = [
                entry
                for entry in case["episodes"].get(title_id) or []
                if (entry["season"], entry["episode"]) > (anchor["season"], anchor["episode"])
                and episode_id(title_id, entry["season"], entry["episode"]) not in watched
                and episode_id(title_id, entry["season"], entry["episode"]) not in row_ids
                and (entry["released_ms"] is None or entry["released_ms"] <= case["now_ms"])
            ]

            if len(left) < 2:
                continue

            marked = watched | {episode_id(title_id, left[0]["season"], left[0]["episode"])}
            grown = {**case, "watched": sorted(marked)}
            _, hidden = _run(grown)
            dropped = {entry["title_id"] for entry in hidden}

            assert title_id not in dropped, f"seed {seed} {title_id}"
