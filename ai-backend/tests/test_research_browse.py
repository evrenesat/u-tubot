"""Phone research from the TV's browse screen: the rows and cards become text for the writer; a recommendation is
searched once in quick mode and never answered as 'no sources'; the preset question is expanded server-side; a refusal
is replaced by a best-effort answer when there is context. No network: search and models are the research test world."""

from __future__ import annotations

import json

import pytest

from tests.test_research import ask, finished, with_tv
from tests.test_research import world as world  # noqa: F401  (the fixture)
from utubot import research
from utubot.research import (
    browse_text,
    is_judgement,
    is_recommendation,
    preset_question,
    refused,
    screen_titles,
)
from utubot.screens import ScreenRefused, validate_state

FILMS = {
    "screen": "browse",
    "section": "Films",
    "focused": {"title": "Dune"},
    "rows": [
        {
            "title": "Popular movies",
            "cards": [
                {
                    "kind": "movie",
                    "title": "Dune",
                    "year": 2021,
                    "id": "tt1160419",
                    "focused": True,
                },
                {
                    "kind": "movie",
                    "title": "Arrival",
                    "year": 2016,
                    "id": "tt2543164",
                    "rating": 7.9,
                },
            ],
        },
        {
            "title": "Popular series",
            "cards": [
                {
                    "kind": "series",
                    "title": "Severance",
                    "year": 2022,
                    "subtitle": "Apple TV",
                    "progress": 0.4,
                }
            ],
        },
        {
            "title": "From YouTube",
            "cards": [
                {"kind": "youtube", "title": "A YouTube film review", "id": "abcdefghijk"},
                {"kind": "youtube", "title": "Sci-fi essay", "id": "lmnopqrstuv"},
            ],
        },
    ],
    "at": 1700000000,
}


def _card(title, **extra):
    return {"kind": "movie", "title": title, **extra}


# ---- validation ------------------------------------------------------------------------------


def test_browse_rows_and_cards_are_kept_with_their_fields():
    state = validate_state({**FILMS, "unknown": 1})
    assert "unknown" not in state and state["section"] == "Films"
    first = state["rows"][0]
    assert first["title"] == "Popular movies"
    assert first["cards"][0] == {
        "kind": "movie",
        "title": "Dune",
        "year": 2021,
        "id": "tt1160419",
        "focused": True,
    }
    assert state["rows"][1]["cards"][0]["progress"] == 0.4
    assert state["rows"][1]["cards"][0]["subtitle"] == "Apple TV"


def test_browse_fields_are_capped_not_refused():
    rows = [
        {"title": f"row {i}", "cards": [_card(f"t{i}-{j}") for j in range(30)]} for i in range(20)
    ]
    state = validate_state({"screen": "browse", "rows": rows, "section": "x" * 500})
    assert len(state["rows"]) == 12
    assert sum(len(r["cards"]) for r in state["rows"]) == 150
    assert len(state["section"]) == 300
    long_title = validate_state(
        {"screen": "browse", "rows": [{"title": "r", "cards": [_card("z" * 900)]}]}
    )
    assert len(long_title["rows"][0]["cards"][0]["title"]) == 300


def test_browse_out_of_range_numbers_are_dropped_and_bad_shapes_refused():
    state = validate_state(
        {
            "screen": "browse",
            "rows": [{"cards": [{"title": "a", "year": 1, "rating": 500, "progress": 3}]}],
        }
    )
    assert state["rows"][0]["cards"] == [{"title": "a"}]
    for bad in (
        {"rows": "nope"},
        {"rows": ["not an object"]},
        {"rows": [{"cards": "nope"}]},
        {"section": ["x"]},
    ):
        with pytest.raises(ScreenRefused):
            validate_state({"screen": "browse", **bad})


def test_a_bad_card_field_is_dropped_and_the_rest_of_the_state_kept():
    state = validate_state(
        {
            "screen": "browse",
            "rows": [
                {
                    "cards": [
                        {"title": 5, "year": True, "focused": "yes", "kind": "movie"},
                        {"title": "Dune", "year": "2021", "rating": "8.1"},
                        {"title": "Arrival", "year": 2016.0, "rating": 7.9},
                        {"title": "Odd", "year": 2016.5, "rating": "great"},
                        "not a card",
                    ]
                }
            ],
        }
    )
    cards = state["rows"][0]["cards"]
    assert cards == [
        {"kind": "movie"},
        {"title": "Dune", "year": 2021, "rating": 8.1},
        {"title": "Arrival", "year": 2016, "rating": 7.9},
        {"title": "Odd"},
    ]


def test_the_old_visible_field_still_works():
    state = validate_state(
        {"screen": "browse", "visible": [{"video_id": "abcdefghijk", "title": "A"}]}
    )
    assert state["visible"] == [{"video_id": "abcdefghijk", "title": "A"}]
    assert "rows" not in state and "section" not in state


# ---- the text for the writer ---------------------------------------------------------------------


def test_browse_text_lists_section_rows_cards_and_focus():
    text = browse_text(validate_state(FILMS))
    assert text.splitlines()[0] == "Section: Films"
    assert "Row Popular movies: Dune (2021, movie) [focused]; Arrival (2016, movie)" in text
    assert "Row Popular series: Severance (2022, series)" in text
    assert text.endswith("Focused: Dune")


def test_screen_titles_put_the_focus_first_and_skip_repeats():
    titles = screen_titles(validate_state(FILMS))
    assert titles[:3] == ["Dune", "Arrival", "Severance"]
    assert len(titles) == 5


def test_the_preset_is_expanded_with_the_browse_text():
    question = preset_question(validate_state(FILMS))
    assert question.startswith("Recommend what to watch from what is on screen: Section: Films")
    assert "Dune" in question and "Arrival" in question


def test_the_question_classes_are_recognised():
    assert is_recommendation("What should I watch?")
    assert is_recommendation("recommend something")
    assert is_judgement("Is The Odyssey boring?")
    assert is_judgement("is Dune good")
    assert is_judgement("any reviews of this?")
    assert not is_judgement("how long is it?")
    assert not is_judgement("who built this bridge?")


def test_refusals_are_recognised_only_as_refusals():
    assert refused({"spoken": "I can't answer this one from the material I have."})
    assert refused(
        {"spoken": "x", "blocks": [{"type": "text", "markdown": "No sources were found."}]}
    )
    assert not refused({"spoken": "Dune is a strong pick.", "blocks": []})


# ---- the pipeline ----------------------------------------------------------------------------


async def browse_tv(env, state=FILMS):
    await with_tv(env, state)


async def test_the_writer_prompt_has_the_titles_for_a_quick_preset(env, world):
    await browse_tv(env)
    world.queries = ["best Dune Arrival Severance"]
    view = await finished(env, (await ask(env, "What should I watch?", mode="quick"))["id"])
    assert view["status"] == "done"
    prompt = world.last_messages[1]["content"]
    assert "Row Popular movies: Dune (2021, movie)" in prompt
    assert "Arrival" in prompt and "Severance" in prompt
    assert view["question"].startswith("Recommend what to watch from what is on screen:")
    assert view["steps"][0]["kind"] == "context"


async def test_the_preset_is_expanded_for_accurate_too(env, world):
    await browse_tv(env)
    view = await finished(env, (await ask(env, "What should I watch?", mode="accurate"))["id"])
    assert view["question"].startswith(
        "Recommend what to watch from what is on screen: Section: Films"
    )


async def test_a_quick_recommendation_makes_one_search_and_never_skips_it(env, world):
    await browse_tv(env)
    world.queries = []
    view = await finished(env, (await ask(env, "what should i watch", mode="quick"))["id"])
    searches = [r for r in world.requests if "/search" in r and "categories=general" in r]
    assert len(searches) == 1
    assert "best" in searches[0] and "Dune" in searches[0]
    assert research.NO_SEARCH_NEEDED_TEXT not in [s["text"] for s in view["steps"]]
    assert world.kinds().count("plan") == 1


async def test_quick_skips_the_whole_transcript_but_keeps_the_near_dialogue(env, world):
    state = {
        "screen": "film",
        "film": {
            "id": "imdb:tt1",
            "name": "A film",
            "stream_url": "https://films.example/a.mp4",
            "subtitles_near": [
                {"t_s": 71.0, "text": "We leave at dawn."},
                {"t_s": 500.0, "text": "A far away line about the harbour."},
            ],
        },
        "position_s": 73.4,
        "duration_s": 6000,
        "paused": True,
    }
    await with_tv(env, state)
    world.queries = ["a film review"]
    await finished(env, (await ask(env, "what is this scene about?", mode="quick"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert "Subtitles near the position:\n[1:11] We leave at dawn." in prompt
    assert "A far away line about the harbour." not in prompt


async def test_quick_keeps_the_browse_text_for_the_writer_in_accurate_mode(env, world):
    await browse_tv(env)
    world.queries = ["best films"]
    await finished(env, (await ask(env, "Which of these is best?", mode="accurate"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert "Row Popular movies: Dune (2021, movie)" in prompt
    assert "Section: Films" in prompt


async def test_a_refusal_with_titles_on_screen_becomes_a_best_effort_answer(env, world):
    await browse_tv(env)
    refusal = {
        "spoken": "I can't answer this one from the material I have.",
        "blocks": [{"type": "text", "markdown": "No sources were found."}],
    }
    world.replies = [json.dumps(refusal), json.dumps(refusal)]
    view = await finished(env, (await ask(env, "What should I watch?", mode="quick"))["id"])
    assert view["status"] == "done"
    text = view["answer"]["spoken"] + " " + view["answer"]["blocks"][0]["markdown"]
    picks = [line for line in text.splitlines() if line.startswith("- ")]
    assert 2 <= len(picks) <= 4
    assert picks[0].startswith("- Dune (movie, 2021)") and "cursor" in picks[0]
    assert "could not" not in text.lower()
    assert world.kinds().count("write") == 2
    assert not refused(view["answer"])


async def test_a_refusal_is_repaired_once_before_the_fallback(env, world):
    await browse_tv(env)
    refusal = {
        "spoken": "I can't answer this one.",
        "blocks": [{"type": "text", "markdown": "Nope."}],
    }
    world.replies = [json.dumps(refusal), json.dumps(_good_pick())]
    view = await finished(env, (await ask(env, "What should I watch?", mode="quick"))["id"])
    assert world.kinds().count("write") == 2
    assert "do not refuse" in world.last_messages[-1]["content"]
    assert view["answer"]["spoken"].startswith("Dune")


def _good_pick():
    return {
        "spoken": "Dune is a strong pick, then Arrival.",
        "blocks": [{"type": "text", "markdown": "Dune (2021) [1] and Arrival (2016)."}],
    }


async def test_a_refusal_without_any_context_is_kept(env, world):
    refusal = {
        "spoken": "I can't answer this one.",
        "blocks": [{"type": "text", "markdown": "No."}],
    }
    world.replies = [json.dumps(refusal)]
    world.search_results = []
    view = await finished(env, (await ask(env, "what should i watch", mode="quick"))["id"])
    assert view["status"] == "done"
    assert view["answer"]["spoken"] == "I can't answer this one."


async def test_an_old_client_without_rows_gets_the_same_answer_shape(env, world):
    await with_tv(
        env, {"screen": "browse", "visible": [{"video_id": "abcdefghijk", "title": "A card"}]}
    )
    view = await finished(env, (await ask(env, "be quick, what is this?"))["id"])
    assert view["status"] == "done"
    assert "Visible cards: A card" in world.last_messages[1]["content"]
    assert view["steps"][0]["text"].endswith("On screen: browse")


def test_the_screen_key_hashes_the_whole_rows_not_the_clipped_text():
    base = validate_state(FILMS)
    tail = {"title": "Late", "cards": [_card(f"Film {i}") for i in range(12)]}
    longer = {**base, "rows": [*base["rows"], tail]}
    assert research.browse_text(longer)[-1] != "x"
    assert research.screen_key(base, 30) != research.screen_key(longer, 30)
    assert research.screen_key(longer, 30) == research.screen_key(validate_state(longer), 30)


def test_a_preset_on_a_film_uses_the_film_title_not_the_nothing_text():
    text = preset_question({"screen": "film", "film": {"name": "Heat"}})
    assert text.endswith("Heat")
    assert "nothing reported" not in text
    assert "nothing reported" in preset_question({})


async def test_the_screen_key_changes_with_the_rows(env, world):
    a = research.screen_key(validate_state(FILMS), 30)
    b = research.screen_key({**validate_state(FILMS), "rows": []}, 30)
    assert a != b
