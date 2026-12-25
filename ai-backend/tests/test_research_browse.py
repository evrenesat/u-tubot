"""Browse context for the answer writer: section, rows and cards become text; the cache key follows the rows."""

from __future__ import annotations

import json

from tests.test_research import ask, finished, with_tv
from tests.test_research import world as world  # noqa: F401  (the fixture)
from utubot.research import browse_text


def test_browse_text_lists_section_rows_cards_and_focus():
    state = {
        "screen": "browse",
        "section": "Films",
        "rows": [
            {
                "title": "Popular movies",
                "cards": [
                    {"kind": "movie", "title": "Dune", "year": 2021, "focused": True},
                    {"kind": "movie", "title": "Arrival", "year": 2016},
                ],
            },
            {
                "title": "Popular series",
                "cards": [{"kind": "series", "title": "Severance", "year": 2022, "progress": 40}],
            },
        ],
    }
    text = browse_text(state)
    assert "Section: Films" in text
    assert 'Row "Popular movies": Dune (movie, 2021) (focused); Arrival (movie, 2016)' in text
    assert 'Row "Popular series": Severance (series, 2022, 40% watched)' in text


def test_browse_text_marks_the_focused_card_and_puts_it_first():
    state = {
        "screen": "browse",
        "rows": [
            {
                "title": "Row",
                "cards": [
                    {"kind": "movie", "title": "First"},
                    {"kind": "movie", "title": "Focused", "focused": True},
                    {"kind": "movie", "title": "Third"},
                ],
            }
        ],
    }
    text = browse_text(state)
    assert 'Row "Row": Focused (movie) (focused); First (movie); Third (movie)' in text


def test_browse_text_is_cut_at_the_limit_and_empty_without_rows():
    long_rows = [
        {
            "title": f"Row {i}",
            "cards": [{"kind": "movie", "title": f"Film {i}-{j}"} for j in range(10)],
        }
        for i in range(20)
    ]
    state = {"screen": "browse", "rows": long_rows}
    text = browse_text(state)
    assert len(text) <= 1500

    empty_state = {"screen": "browse"}
    assert browse_text(empty_state) == ""


def test_browse_text_survives_a_row_list_with_no_usable_card():
    state = {
        "screen": "browse",
        "rows": [
            {"title": "Empty row", "cards": []},
            {"title": "No title", "cards": [{"kind": "movie"}]},
        ],
    }
    text = browse_text(state)
    assert text == ""


async def test_the_writer_gets_the_rows_when_the_question_is_about_the_screen(env, world):
    state = {
        "screen": "browse",
        "section": "Home",
        "rows": [
            {
                "title": "Trending",
                "cards": [{"kind": "video", "title": "Video 1", "year": 2024}],
            }
        ],
    }
    await with_tv(env, state)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    view = await finished(env, (await ask(env, "what is this?", mode="quick"))["id"])
    assert view["status"] == "done"
    prompt = world.last_messages[1]["content"]
    assert 'Row "Trending"' in prompt


async def test_the_context_step_shows_the_row_count(env, world):
    state = {
        "screen": "browse",
        "title": "Home",
        "rows": [
            {"title": "Row 1", "cards": [{"kind": "movie", "title": "A"}]},
            {"title": "Row 2", "cards": [{"kind": "movie", "title": "B"}]},
        ],
    }
    await with_tv(env, state)
    view = await finished(env, (await ask(env, "what is this?"))["id"])
    assert view["status"] == "done"
    context_step = next(s for s in view["steps"] if s["kind"] == "context")
    assert "2 rows" in context_step["text"]


async def test_the_screen_key_changes_with_the_rows(env, world):
    from utubot import research

    state_a = {
        "screen": "browse",
        "rows": [{"title": "Row", "cards": [{"kind": "movie", "title": "Film"}]}],
    }
    state_b = {
        "screen": "browse",
        "rows": [{"title": "Row", "cards": [{"kind": "movie", "title": "Different Film"}]}],
    }
    key_a = research.screen_key(state_a, 30)
    key_b = research.screen_key(state_b, 30)
    assert key_a != key_b


async def test_an_old_client_without_rows_gets_the_same_context(env, world):
    state = {
        "screen": "browse",
        "visible": [{"video_id": "abcdefghijk", "title": "Card"}],
    }
    await with_tv(env, state)
    view = await finished(env, (await ask(env, "what is this?"))["id"])
    assert view["status"] == "done"
    prompt = world.last_messages[1]["content"]
    assert "Visible cards: Card" in prompt


async def test_browse_text_includes_filter_and_detail():
    state = {
        "screen": "browse",
        "section": "Search",
        "filter": "Sci-fi",
        "detail": {"title": "Dune", "year": 2021, "season": 1, "episode": 2},
    }
    text = browse_text(state)
    assert "Section: Search" in text
    assert "Search filter: Sci-fi" in text
    assert "Film page: Dune (2021) season 1 episode 2" in text


async def test_browse_text_includes_focused_row():
    state = {
        "screen": "browse",
        "row": "Popular movies",
        "rows": [{"title": "Popular movies", "cards": [{"kind": "movie", "title": "Dune"}]}],
    }
    text = browse_text(state)
    assert "Focused row: Popular movies" in text
