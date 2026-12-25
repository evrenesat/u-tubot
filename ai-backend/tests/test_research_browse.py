"""Browse context for the answer writer: section, rows and cards become text; the cache key follows the rows.
A pick question on a browse screen gets one search on the titles on screen (UTB-1085-8)."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

from tests.test_research import ask, finished, with_tv
from tests.test_research import world as world  # noqa: F401  (the fixture)
from utubot import research
from utubot.research import (
    BROWSE_TITLES_MAX,
    TITLE_MAX_CHARS,
    browse_text,
    fallback_query,
    is_judgement,
    is_recommendation,
    screen_titles,
)

BROWSE = {
    "screen": "browse",
    "section": "Home",
    "rows": [
        {
            "title": "Trending",
            "cards": [
                {"kind": "movie", "title": "Dune"},
                {"kind": "movie", "title": "Arrival"},
                {"kind": "movie", "title": "Severance"},
                {"kind": "movie", "title": "Interstellar"},
            ],
        }
    ],
}
PICK_QUESTION = "What should I watch?"
PICK_STEP_TEXT = "Searching: best Dune; Arrival; Severance"


def searched(world) -> list[str]:
    out = []
    for url in world.requests:
        if "/search" in url and "categories=general" in url:
            out.append(parse_qs(urlsplit(url).query).get("q", [""])[0])
    return out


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


def test_the_question_classes_are_recognised():
    assert is_recommendation("What should I watch?")
    assert is_judgement("What should I watch?")
    assert is_judgement("Is Dune good?") and not is_recommendation("Is Dune good?")
    assert is_judgement("is it worth it") and is_judgement("what is this about")
    assert is_recommendation("ne izlesem") and is_recommendation("bir şey öner misin")
    assert is_judgement("bu film sıkıcı mı")
    assert not is_recommendation("Who built this bridge?") and not is_judgement(
        "Who built this bridge?"
    )


def test_screen_titles_put_the_focus_first_and_skip_repeats():
    state = {
        "focused": {"title": "Focused"},
        "rows": [
            {"cards": [{"title": "Focused"}, {"title": "Second"}, {"title": "Third"}]},
            {"cards": [{"title": "Third"}, {"title": "Fourth"}]},
        ],
        "visible": [{"title": "Fourth"}, {"title": "Fifth"}],
    }
    assert screen_titles(state) == ["Focused", "Second", "Third", "Fourth", "Fifth"]
    many = {"rows": [{"cards": [{"title": f"Film {i}"} for i in range(20)]}]}
    assert len(screen_titles(many)) == BROWSE_TITLES_MAX


def test_fallback_query_for_a_recommendation_and_for_a_judgement():
    titles = ["Dune", "Arrival", "Severance", "Interstellar"]
    assert fallback_query("What should I watch?", titles) == "best Dune; Arrival; Severance"
    assert fallback_query("Is Dune good?", titles) == "Is Dune good? Dune; Arrival; Severance"
    long = ["x" * TITLE_MAX_CHARS] * 4
    assert len(fallback_query("What should I watch?", long)) <= TITLE_MAX_CHARS


async def test_a_quick_recommendation_with_no_planner_query_makes_one_search_on_the_titles(
    env, world
):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    view = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert view["status"] == "done"
    assert searched(world) == ["best Dune; Arrival; Severance"]
    assert any(s["text"] == PICK_STEP_TEXT for s in view["steps"])


async def test_an_accurate_recommendation_with_no_planner_query_makes_one_search_on_the_titles(
    env, world
):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    view = await finished(env, (await ask(env, PICK_QUESTION))["id"])
    assert view["status"] == "done"
    assert searched(world) == ["best Dune; Arrival; Severance"]


async def test_a_plain_question_with_no_planner_query_is_not_searched_with_the_titles(env, world):
    await with_tv(env, BROWSE)
    world.queries = []
    view = await finished(env, (await ask(env, "Who built this bridge?"))["id"])
    assert view["status"] == "done"
    assert searched(world) == []
    assert any(s["text"] == research.NO_SEARCH_NEEDED_TEXT for s in view["steps"])


async def test_a_recommendation_with_a_down_resolver_uses_the_screen_list(env, world, monkeypatch):
    from utubot.llm import LLMError

    real = world.chat

    async def resolve_down(task, messages, **kwargs):
        if messages[0]["content"].startswith("The viewer is watching"):
            raise LLMError("down")
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", resolve_down)
    await with_tv(env, BROWSE)
    world.queries = []
    view = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert view["status"] == "done"
    assert any(s["text"] == research.PICK_STEP for s in view["steps"])
    assert searched(world) == ["best Dune; Arrival; Severance"]


async def test_a_resolver_that_says_not_about_the_screen_is_not_overridden(env, world):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": False, "question": ""})
    world.queries = []
    view = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert view["status"] == "done"
    assert research.PICK_STEP not in [s["text"] for s in view["steps"]]
    assert searched(world) == []
    assert any(s["text"] == research.NO_SEARCH_NEEDED_TEXT for s in view["steps"])


async def test_a_recommendation_on_a_screen_with_no_titles_changes_nothing(env, world):
    world.queries = []
    view = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert view["status"] == "done"
    assert research.PICK_STEP not in [s["text"] for s in view["steps"]]
    assert searched(world) == []
    assert any(s["text"] == research.NO_SEARCH_NEEDED_TEXT for s in view["steps"])


async def test_a_watch_along_remark_does_not_use_the_judgement_rule(env, world):
    await with_tv(env, BROWSE)
    world.queries = []
    accepted = env.svc.research.submit(
        "owner", PICK_QUESTION, "quick", None, no_future=True, background=True
    )
    view = await finished(env, int(accepted["id"]))
    assert view["status"] == "done"
    assert research.PICK_STEP not in [s["text"] for s in view["steps"]]
    assert searched(world) == []
    assert any(s["text"] == research.NO_SEARCH_NEEDED_TEXT for s in view["steps"])


async def test_the_forced_search_is_not_repeated_for_the_same_question_and_screen(env, world):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    first = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    second = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert first["status"] == "done" and second["status"] == "done"
    assert searched(world) == ["best Dune; Arrival; Severance"]
    assert any(s["text"] == "Answered from a recent identical question" for s in second["steps"])
