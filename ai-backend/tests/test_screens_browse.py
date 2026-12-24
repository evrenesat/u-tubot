"""The server accepts what the TV is browsing: `section`, `row`, `filter`, `detail` and `rows` of cards are stored
with the screen state (UTB-1085-1, slice 1 of 10). The caps refuse past their limit with the limit named; a bad field
inside one card is dropped and the card kept. Nothing here reaches YouTube or the network."""

from __future__ import annotations

import pytest

from tests.test_voice_api import as_device, pair_device
from utubot.screens import ScreenRefused, validate_state

BROWSE = {
    "screen": "browse",
    "section": "Films",
    "row": "Popular movies",
    "filter": "sci-fi",
    "detail": {"title": "Dune", "year": 2021, "season": 1, "episode": 2},
    "rows": [
        {
            "title": "Popular movies",
            "focused": True,
            "cards": [
                {
                    "kind": "movie",
                    "video_id": "abcdefghijk",
                    "id": "tt1160419",
                    "title": "Dune",
                    "subtitle": "Denis Villeneuve",
                    "year": 2021,
                    "rating": 8.8,
                    "progress": 40,
                    "thumbnail": "https://i.ytimg.com/vi/x/mq.jpg",
                    "focused": True,
                },
                {"kind": "movie", "title": "Arrival", "year": 2016},
            ],
        },
        {
            "title": "From YouTube",
            "cards": [{"kind": "video", "video_id": "lmnopqrstuv", "title": "A film review"}],
        },
    ],
}


async def tv(env, name="Den TV"):
    device_id, token = await pair_device(env, name)
    return device_id, as_device(env, token)


# ---- validation ------------------------------------------------------------------------------


def test_rows_and_cards_are_kept_with_their_fields():
    state = validate_state(BROWSE)
    assert state["section"] == "Films" and state["row"] == "Popular movies"
    first = state["rows"][0]
    assert first["title"] == "Popular movies" and first["focused"] is True
    assert first["cards"][0] == {
        "kind": "movie",
        "video_id": "abcdefghijk",
        "id": "tt1160419",
        "title": "Dune",
        "subtitle": "Denis Villeneuve",
        "year": 2021,
        "rating": 8.8,
        "progress": 40.0,
        "thumbnail": "https://i.ytimg.com/vi/x/mq.jpg",
        "focused": True,
    }
    assert state["rows"][1]["cards"][0]["kind"] == "video"


def test_a_section_object_is_stored_as_its_label_text():
    state = validate_state({"screen": "browse", "section": {"id": 7, "label": "Films"}})
    assert state["section"] == "Films"


def test_a_section_of_the_wrong_type_is_dropped():
    for section in (["x"], 5, True):
        state = validate_state({"screen": "browse", "section": section})
        assert "section" not in state


def test_progress_is_a_whole_percent_from_0_to_100():
    state = validate_state(
        {
            "screen": "browse",
            "rows": [{"cards": [{"title": "a", "progress": 0}, {"title": "b", "progress": 100}]}],
        }
    )
    assert [c["progress"] for c in state["rows"][0]["cards"]] == [0.0, 100.0]


def test_row_filter_and_detail_are_kept():
    state = validate_state(BROWSE)
    assert state["row"] == "Popular movies" and state["filter"] == "sci-fi"
    assert state["detail"] == {"title": "Dune", "year": 2021, "season": 1, "episode": 2}


def test_a_film_detail_without_an_episode_keeps_the_title_and_year_only():
    state = validate_state({"screen": "film", "detail": {"title": "Dune", "year": 2021}})
    assert state["detail"] == {"title": "Dune", "year": 2021}


def test_text_fields_are_clipped_not_refused():
    state = validate_state(
        {
            "screen": "browse",
            "section": "s" * 500,
            "row": "r" * 500,
            "filter": "f" * 500,
            "rows": [{"title": "t" * 500, "cards": [{"title": "c" * 500}]}],
        }
    )
    assert len(state["section"]) == 300 and state["row"] == "r" * 300
    assert state["filter"] == "f" * 300
    assert len(state["rows"][0]["title"]) == 300
    assert len(state["rows"][0]["cards"][0]["title"]) == 300


def test_out_of_range_year_rating_and_progress_are_dropped_and_the_card_kept():
    state = validate_state(
        {
            "screen": "browse",
            "rows": [
                {"cards": [{"title": "a", "year": 99, "rating": 500, "progress": 101}]},
                {"cards": [{"title": "b", "year": 2021.5, "rating": True, "progress": "40"}]},
            ],
        }
    )
    assert state["rows"][0]["cards"] == [{"title": "a"}]
    assert state["rows"][1]["cards"] == [{"title": "b"}]


def test_an_unknown_kind_is_dropped_and_the_card_kept():
    state = validate_state(
        {"screen": "browse", "rows": [{"cards": [{"kind": "podcast", "title": "a"}]}]}
    )
    assert state["rows"][0]["cards"] == [{"title": "a"}]


def test_a_card_with_no_title_is_dropped_before_the_cards_are_counted():
    cards = [{"title": None}] * 27 + [{"title": f"c{i}"} for i in range(3)]
    state = validate_state({"screen": "browse", "rows": [{"cards": cards}]})
    assert [c["title"] for c in state["rows"][0]["cards"]] == ["c0", "c1", "c2"]


def test_a_row_with_no_card_is_left_out():
    state = validate_state(
        {
            "screen": "browse",
            "rows": [
                {"title": "empty", "cards": [{"title": None}]},
                {"title": "full", "cards": [{"title": "a"}]},
            ],
        }
    )
    assert [r["title"] for r in state["rows"]] == ["full"]


def test_too_many_rows_or_cards_is_refused_and_names_the_limit():
    with pytest.raises(ScreenRefused) as rows:
        validate_state({"screen": "browse", "rows": [{"cards": [{"title": "a"}]}] * 13})
    assert "12" in rows.value.message and rows.value.status == 400
    with pytest.raises(ScreenRefused) as cards:
        validate_state({"screen": "browse", "rows": [{"cards": [{"title": "a"}] * 31}]})
    assert "30" in cards.value.message and cards.value.status == 400
    with pytest.raises(ScreenRefused) as total:
        validate_state(
            {"screen": "browse", "rows": [{"cards": [{"title": f"c{i}"} for i in range(30)]}] * 6}
        )
    assert "150" in total.value.message and total.value.status == 400


def test_a_wrong_container_type_is_refused():
    for bad in (
        {"rows": "x"},
        {"rows": ["not an object"]},
        {"rows": [{"cards": "x"}]},
        {"detail": "x"},
    ):
        with pytest.raises(ScreenRefused) as exc:
            validate_state({"screen": "browse", **bad})
        assert exc.value.status == 400


def test_the_old_visible_field_still_works():
    state = validate_state(
        {"screen": "browse", "visible": [{"video_id": "abcdefghijk", "title": "A"}]}
    )
    assert state["visible"] == [{"video_id": "abcdefghijk", "title": "A"}]
    assert "rows" not in state and "section" not in state


def test_a_focused_film_card_without_a_video_id_is_accepted():
    state = validate_state(
        {
            "screen": "browse",
            "rows": [
                {"cards": [{"kind": "movie", "title": "Dune", "id": "tt1160419", "focused": True}]}
            ],
        }
    )
    assert state["rows"][0]["cards"][0] == {
        "kind": "movie",
        "title": "Dune",
        "id": "tt1160419",
        "focused": True,
    }


# ---- over the route -------------------------------------------------------------------------


async def test_the_route_stores_the_browse_context(env):
    _, client = await tv(env)
    assert (await client.post("/v1/device/screen", json=BROWSE)).status_code == 204
    read = (await env.client.get("/v1/me/screen")).json()
    state = read["state"]
    assert state["section"] == "Films" and state["row"] == "Popular movies"
    assert state["filter"] == "sci-fi"
    assert state["detail"] == {"title": "Dune", "year": 2021, "season": 1, "episode": 2}
    assert [r["title"] for r in state["rows"]] == ["Popular movies", "From YouTube"]
    assert state["rows"][0]["cards"][0]["title"] == "Dune"


async def test_a_state_over_the_byte_limit_is_413_with_rows(env):
    _, client = await tv(env)
    env.cfg.screens.max_state_bytes = 1024
    big = {
        "screen": "browse",
        "rows": [{"cards": [{"title": f"c{i}", "subtitle": "s" * 200} for i in range(30)]}],
    }
    assert (await client.post("/v1/device/screen", json=big)).status_code == 413
