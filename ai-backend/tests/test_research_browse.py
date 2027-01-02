"""Browse context for the answer writer: section, rows and cards become text; the cache key follows the rows.
A pick question on a browse screen gets one search on the titles on screen (UTB-1085-8). A pick question is never
answered with a refusal while titles are on screen (UTB-1085-9). The browser fallback for a refused page (UTB-1027-2)
reads it through the research browser only when a local writer model is available."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests.test_research import (
    CAPTCHA_SNAPSHOT,
    LOGIN_SNAPSHOT,
    PAGE_URL,
    FakeBrowser,
    ReaderError,
    ask,
    finished,
    with_tv,
)
from tests.test_research import world as world  # noqa: F401  (the fixture)
from utubot import research
from utubot.config import ResearchConfig
from utubot.research import (
    BEST_PICKS,
    BROWSE_TITLES_MAX,
    NO_WEB_SOURCES,
    PICKS_HEAD,
    RECOMMEND_RULE,
    TITLE_MAX_CHARS,
    best_effort_answer,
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


REFUSAL_REPLY = {
    "document": {"title": "No answer", "markdown": "I cannot answer this, no sources were found."},
    "spoken": "I cannot answer this, no sources were found.",
    "blocks": [{"type": "text", "markdown": "I cannot answer this, no sources were found."}],
}


async def test_the_quick_no_source_line_asks_for_a_pick_when_titles_are_listed(env, world):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    world.search_results = []
    view = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert view["status"] == "done"
    prompt = world.last_messages[1]["content"]
    assert NO_WEB_SOURCES in prompt
    assert "Titles on screen: Dune; Arrival; Severance; Interstellar" in prompt


async def test_the_old_no_source_lines_stay_when_no_titles_are_listed(env, world):
    world.queries = []
    world.search_results = []
    quick = await finished(env, (await ask(env, "Who built this bridge?", mode="quick"))["id"])
    assert quick["status"] == "done"
    assert (
        "Sources: none were found; answer from the context only and say so."
        in (world.last_messages[1]["content"])
    )
    world.last_messages = []
    accurate = await finished(env, (await ask(env, "Who built this bridge?"))["id"])
    assert accurate["status"] == "done"
    assert "give the most likely answer from the context" in world.last_messages[1]["content"]


async def test_the_writer_prompt_carries_the_recommend_rule_only_with_titles(env, world):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    world.search_results = []
    with_titles = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert with_titles["status"] == "done"
    assert RECOMMEND_RULE in world.last_messages[0]["content"]
    world.queries = []
    world.search_results = []
    without = await finished(env, (await ask(env, "Who built this bridge?", mode="quick"))["id"])
    assert without["status"] == "done"
    assert RECOMMEND_RULE not in world.last_messages[0]["content"]


async def test_a_refusal_with_titles_on_screen_becomes_a_pick_list(env, world):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    world.search_results = []
    world.replies = [json.dumps(REFUSAL_REPLY)]
    view = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert view["status"] == "done"
    text = view["answer"]["blocks"][0]["markdown"]
    assert text.startswith("Here are picks from what is on screen:")
    assert "- Dune" in text and "- Arrival" in text
    assert "cannot answer" not in text
    assert "no sources" not in text


def test_the_pick_list_puts_the_focused_title_first_and_has_at_most_four_lines():
    state = {
        "focused": {"title": "Severance"},
        "rows": [
            {"cards": [{"kind": "movie", "title": "Dune", "year": 2021, "rating": 88}]},
            {
                "cards": [
                    {"kind": "movie", "title": "Severance"},
                    {"kind": "series", "title": "Arrival"},
                ]
            },
            {
                "cards": [
                    {"kind": "movie", "title": "Interstellar"},
                    {"kind": "movie", "title": "Five"},
                ]
            },
        ],
    }
    titles = screen_titles(state)
    answer = best_effort_answer(PICK_QUESTION, titles, research.Found(), ResearchConfig(), state)
    lines = [line for line in answer["blocks"][0]["markdown"].splitlines() if line.startswith("- ")]
    assert lines[0] == "- Severance (movie)"
    assert len(lines) == BEST_PICKS
    assert "- Dune (movie, 2021, 88/100)" in lines


def test_the_pick_list_head_follows_the_answer_language_and_falls_back_to_english():
    assert set(PICKS_HEAD) == set(research.CHATTER_ANSWERS)
    assert research.picks_head("en") == "Here are picks from what is on screen:"
    assert research.picks_head("tr") == PICKS_HEAD["tr"]
    assert research.picks_head("xx") == PICKS_HEAD["en"]


async def test_a_refusal_without_titles_on_screen_is_kept(env, world):
    world.queries = []
    world.search_results = []
    world.replies = [json.dumps(REFUSAL_REPLY)]
    view = await finished(env, (await ask(env, "Who built this bridge?"))["id"])
    assert view["status"] == "done"
    assert "cannot answer" in view["answer"]["blocks"][0]["markdown"]


async def test_a_good_answer_that_only_mentions_no_sources_in_passing_is_kept(env, world):
    good = {
        "document": {"title": "Bridge", "markdown": "The bridge opened in 1932."},
        "spoken": "It is the harbour bridge, opened in 1932.",
        "blocks": [
            {
                "type": "text",
                "markdown": (
                    "The bridge opened in 1932 and spans 503 m. No sources were found beyond what "
                    "is already listed, so the facts come from the pages that were read."
                ),
            }
        ],
    }
    world.replies = [json.dumps(good)]
    view = await finished(env, (await ask(env, "Who built this bridge?"))["id"])
    assert view["status"] == "done"
    assert "spans 503 m" in view["answer"]["blocks"][0]["markdown"]


async def test_the_replaced_pick_list_is_not_cached(env, world):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    world.search_results = []
    world.replies = [json.dumps(REFUSAL_REPLY)]
    first = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    second = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert first["status"] == "done" and second["status"] == "done"
    assert not any(
        s["text"] == "Answered from a recent identical question" for s in second["steps"]
    )
    assert searched(world) == ["best Dune; Arrival; Severance"] * 2


async def test_the_replacement_adds_no_extra_writer_call(env, world):
    await with_tv(env, BROWSE)
    world.resolve_reply = json.dumps({"about_screen": True, "question": ""})
    world.queries = []
    world.search_results = []
    world.replies = [json.dumps(REFUSAL_REPLY)]
    view = await finished(env, (await ask(env, PICK_QUESTION, mode="quick"))["id"])
    assert view["status"] == "done"
    assert world.kinds().count("write") == 1


# ---- browser fallback for refused pages (UTB-1027-2) ------------------------------------------------


def refused_handle(base, host: str, path: str, status: int):
    def handle(request: httpx.Request) -> httpx.Response:
        got_host = request.headers.get("host", request.url.host)
        if got_host == host and request.url.path == path:
            return httpx.Response(status)
        return base(request)

    return handle


@pytest.mark.parametrize("status", [401, 403, 429])
async def test_a_refused_page_is_read_through_the_browser_fallback(env, world, status):
    driver = FakeBrowser()
    env.svc.cfg.users[0].research_browser = True
    env.svc.research.browser = driver
    env.svc.taste._classes = {"default": {"worker": "local"}}
    env.svc.research.transport = httpx.MockTransport(
        refused_handle(world.handle, "members.example", "/a", status)
    )
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert driver.urls == ["https://members.example/a"]
    assert "Read members.example via your browser" in [s["text"] for s in view["steps"]]
    assert (
        "Sentence 0 of the page the browser read for the viewer."
        in world.last_messages[1]["content"]
    )
    site = env.svc.db.one(
        "SELECT visit_count, sign_in_status FROM reading_sites WHERE url=?",
        ["https://members.example/a"],
    )
    assert site["visit_count"] == 1 and site["sign_in_status"] == research.READING_SITE_OK


@pytest.mark.parametrize(
    "classes", [{"default": {"worker": "cloud"}}, {}], ids=["cloud_only", "unknown"]
)
async def test_without_a_local_model_the_browser_fallback_is_skipped(env, world, classes):
    driver = FakeBrowser()
    env.svc.cfg.users[0].research_browser = True
    env.svc.research.browser = driver
    env.svc.taste._classes = classes
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert driver.urls == []
    steps = [s["text"] for s in view["steps"]]
    assert "members.example did not let me read it (it may need you signed in)" in steps
    assert not any("via your browser" in text for text in steps)
    assert view["answer"]["notice"]["sites"] == ["members.example"]
    site = env.svc.db.one(
        "SELECT visit_count, sign_in_status FROM reading_sites WHERE url=?",
        ["https://members.example/a"],
    )
    assert site["visit_count"] == 0 and site["sign_in_status"] == research.READING_SITE_SIGN_IN


async def test_without_research_browser_the_refused_page_keeps_the_old_path(env, world):
    driver = FakeBrowser()
    env.svc.research.browser = driver
    env.svc.taste._classes = {"default": {"worker": "local"}}
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert driver.urls == []
    steps = [s["text"] for s in view["steps"]]
    assert "members.example did not let me read it (it may need you signed in)" in steps
    assert view["answer"]["notice"]["sites"] == ["members.example"]
    site = env.svc.db.one(
        "SELECT visit_count, sign_in_status FROM reading_sites WHERE url=?",
        ["https://members.example/a"],
    )
    assert site["visit_count"] == 0 and site["sign_in_status"] == research.READING_SITE_SIGN_IN


async def test_a_page_that_answered_500_never_goes_to_the_browser_fallback(env, world):
    driver = FakeBrowser()
    env.svc.cfg.users[0].research_browser = True
    env.svc.research.browser = driver
    env.svc.taste._classes = {"default": {"worker": "local"}}
    world.search_results = [
        {"url": "https://broken.example/a", "title": "Broken", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert driver.urls == []
    assert "Could not read broken.example" in [s["text"] for s in view["steps"]]
    assert view["answer"]["notice"] is None


@pytest.mark.parametrize(
    "driver",
    [
        FakeBrowser(error=ReaderError("busy", "the research browser is busy")),
        FakeBrowser(error=ReaderError("timeout", "no answer")),
        FakeBrowser(text=CAPTCHA_SNAPSHOT),
    ],
    ids=["busy", "timeout", "captcha"],
)
async def test_a_failed_browser_fallback_leaves_could_not_read_and_records_nothing(
    env, world, driver
):
    env.svc.cfg.users[0].research_browser = True
    env.svc.research.browser = driver
    env.svc.taste._classes = {"default": {"worker": "local"}}
    env.svc.research.transport = httpx.MockTransport(
        refused_handle(world.handle, "members.example", "/a", 401)
    )
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert driver.urls == ["https://members.example/a"]
    steps = [s["text"] for s in view["steps"]]
    assert "Could not read members.example" in steps
    assert not any("did not let me read it" in text for text in steps)
    assert view["answer"]["notice"] is None
    assert (
        env.svc.db.one(
            "SELECT visit_count, sign_in_status FROM reading_sites WHERE url=?",
            ["https://members.example/a"],
        )
        is None
    )


async def test_a_browser_fallback_sign_in_wall_says_a_sign_in_is_needed(env, world):
    driver = FakeBrowser(text=LOGIN_SNAPSHOT)
    env.svc.cfg.users[0].research_browser = True
    env.svc.research.browser = driver
    env.svc.taste._classes = {"default": {"worker": "local"}}
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    assert driver.urls == ["https://members.example/a"]
    texts = [block["markdown"] for block in view["answer"]["blocks"] if block["type"] == "text"]
    assert any("sign in" in text and "members.example" in text for text in texts)
    assert "Could not read members.example" in [s["text"] for s in view["steps"]]
    assert view["answer"]["notice"]["sites"] == ["members.example"]
