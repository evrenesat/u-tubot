"""The table of derive_continue (design section D1): one synthetic case per shape of section B, rules R1-R8."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from utubot.film_continue import derive_continue

FIXTURES = Path(__file__).parent / "fixtures" / "film_continue"
ROWS_DOC = json.loads((FIXTURES / "rows.json").read_text(encoding="utf-8"))
EPISODES = json.loads((FIXTURES / "episodes.json").read_text(encoding="utf-8"))
CASES = ROWS_DOC["cases"]
NOW = ROWS_DOC["now_ms"]

EXPECTED = {
    "next_after_finished": {"kind": "next", "season": 2, "episode": 13},
    "finished_no_list": {
        "kind": "finished_unknown",
        "season": 2,
        "episode": 12,
        "reason": "episodes_unknown",
    },
    "finished_empty_list": {
        "kind": "finished_unknown",
        "season": 2,
        "episode": 12,
        "reason": "episodes_unknown",
    },
    "finished_anchor_not_in_list": {
        "kind": "finished_unknown",
        "season": 2,
        "episode": 12,
        "reason": "episodes_unknown",
    },
    "e7_three_min_e8_e9_finished": {"kind": "next", "season": 2, "episode": 10},
    "e7_three_min_old_does_not_take_over": {"kind": "next", "season": 2, "episode": 10},
    "e7_finished_skips_finished_e8_e9": {"kind": "next", "season": 2, "episode": 10},
    "next_skips_finished_row": {"kind": "next", "season": 2, "episode": 7},
    "start_under_floor_is_not_next": {"kind": "next", "season": 2, "episode": 13},
    "start_above_floor_resumes": {"kind": "resume", "season": 2, "episode": 13},
    "last_aired_finished_waits_for_air_date": {"hidden": "waiting_for_air_date"},
    "last_aired_finished_next_after_air_date": {"kind": "next", "season": 2, "episode": 13},
    "series_complete": {"hidden": "series_complete"},
    "watched_mark_skips_to_none": {"hidden": "series_complete"},
    "watched_mark_skips_to_next": {"kind": "next", "season": 2, "episode": 14},
    "removal_newer_than_progress": {"hidden": "dismissed"},
    "removal_older_than_progress": {"kind": "resume", "season": 2, "episode": 7},
    "dismissed_older_than_progress": {"kind": "resume", "season": 2, "episode": 7},
    "dismissed_newer_than_progress": {"hidden": "dismissed"},
    "film_finished_at_94_percent": {"hidden": "film_finished"},
    "film_mark_finished": {"hidden": "film_finished"},
    "film_watched_state_finished": {"hidden": "film_finished"},
    "film_resumes": {"kind": "resume", "season": None, "episode": None},
    "placeholder_clip_28s_not_finished": {"hidden": "below_floor"},
    "stremio_start_26s_resumes": {"kind": "resume", "season": 2, "episode": 6},
    "stremio_start_under_1s_hidden": {"hidden": "below_floor"},
    "stremio_94_5_percent_finished_next": {"kind": "next", "season": 1, "episode": 2},
    "unsupported_id": {"hidden": "unsupported_id"},
    "season_zero_newest_uses_season_one": {"kind": "resume", "season": 1, "episode": 1},
    "season_zero_only_is_unknown": {
        "kind": "finished_unknown",
        "season": 0,
        "episode": 1,
        "reason": "episodes_unknown",
    },
    "removal_only_has_no_row": {"empty": True},
    "list_missing_started_resumes": {"kind": "resume", "season": 2, "episode": 7},
    "under_floor_newer_does_not_hide": {"kind": "resume", "season": 2, "episode": 7},
    "under_floor_only_hidden": {"hidden": "below_floor"},
    "order_newest_first": {"names": ["Synthetic Show Newer", "Synthetic Show Older"]},
    "old_episode_44s_keeps_next": {"kind": "next", "season": 6, "episode": 18},
    "old_episode_44s_watched_state_keeps_next": {"kind": "next", "season": 6, "episode": 18},
    "old_episode_6min_resumes": {"kind": "resume", "season": 1, "episode": 1},
    "old_episode_fifth_resumes": {"kind": "resume", "season": 1, "episode": 1},
    "removal_hides_title_with_old_episode_newer": {"hidden": "dismissed"},
}


def run(name):
    case = CASES[name]
    return derive_continue(
        copy.deepcopy(case["rows"]),
        list(case.get("watched", [])),
        copy.deepcopy(EPISODES),
        dict(case.get("dismissed", {})),
        case.get("now_ms", NOW),
    )


def test_every_fixture_case_has_an_expectation():
    assert sorted(CASES) == sorted(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_card_of_each_shape(name):
    items, hidden = run(name)
    expected = EXPECTED[name]

    if expected.get("empty"):
        assert items == []
        assert hidden == []
        return

    if "names" in expected:
        assert [item["name"] for item in items] == expected["names"]
        return

    if "hidden" in expected:
        assert items == []
        assert [entry["reason"] for entry in hidden] == [expected["hidden"]]
        return

    assert hidden == []
    assert len(items) == 1
    item = items[0]
    assert item["kind"] == expected["kind"]
    assert item["season"] == expected["season"]
    assert item["episode"] == expected["episode"]
    assert item["reason"] == expected.get("reason")


def test_a_watched_state_old_episode_played_44s_does_not_set_the_card_time():
    items, _ = run("old_episode_44s_watched_state_keeps_next")

    assert (
        items[0]["updated_ms"]
        == CASES["old_episode_44s_watched_state_keeps_next"]["rows"][0]["updated_ms"]
    )


def test_next_card_names_the_first_aired_unfinished_episode_and_its_id():
    items, _ = run("next_after_finished")
    title = CASES["next_after_finished"]["rows"][0]["title_id"]

    assert items[0]["id"] == f"{title}:2:13"
    assert items[0]["title_id"] == title
    assert items[0]["position_ms"] == 0


def test_a_card_never_names_a_finished_or_unaired_episode():
    items, _ = run("e7_finished_skips_finished_e8_e9")
    title = CASES["e7_finished_skips_finished_e8_e9"]["rows"][0]["title_id"]

    assert items[0]["id"] == f"{title}:2:10"


def test_output_does_not_depend_on_input_order_or_mutation():
    name = "e7_three_min_e8_e9_finished"
    case = CASES[name]
    rows = copy.deepcopy(case["rows"])
    before = copy.deepcopy(rows)
    first = derive_continue(rows, [], EPISODES, {}, NOW)
    second = derive_continue(list(reversed(rows)), [], EPISODES, {}, NOW)

    assert first == second
    assert rows == before


def test_a_title_is_in_items_or_hidden_never_both():
    for name in CASES:
        items, hidden = run(name)
        shown = {item["title_id"] for item in items}
        dropped = {entry["title_id"] for entry in hidden}

        assert not (shown & dropped), name
