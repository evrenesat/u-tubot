"""Research retrieval quality (UTB-1238, UTB-1241): short plain queries with a deterministic canonical plot query,
plot and reference pages read before social feeds, an evidence round when no read page names the episode, and an
answer that is consistent with the pages it was given. Offline fakes only, no network."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests.test_research import World, ask, finished, with_tv  # noqa: F401
from utubot import research
from utubot.config import ResearchConfig
from utubot.research import (
    Found,
    Source,
    consistency_problems,
    episode_name,
    mentions_subject,
    plot_queries,
    rank_sources,
    series_name,
    subject_first,
    subject_terms,
    wider_queries,
)

SG1 = {
    "screen": "film",
    "title": "Stargate SG-1 · S05E10 · 2001",
    "film": {
        "id": "imdb:tt0204993:S5E10",
        "name": "Stargate SG-1",
        "stream_url": "https://films.example/sg1.mp4",
        "season": 5,
        "episode": 10,
    },
    "position_s": 848.0,
    "paused": True,
}
QUESTION = "is the message from the future enough to stop the replicators"
SUBJECT = "Stargate SG-1 S05E10 2001"
RESOLVED = {
    "about_screen": True,
    "confidence": 0.9,
    "question": QUESTION,
    "subject": SUBJECT,
    "related": [],
    "asks_future": False,
}
CANONICAL = "Stargate SG-1 2001 episode plot"
STUFFED = 'Stargate SG-1 Season 5 Episode 10 "2001" warning message outcome'
PLOT_URL = "https://stargate.fandom.com/wiki/2001_(episode)"
PLOT_HTML = (
    "<html><head><title>2001 (episode) - Stargate SG-1 Wiki</title></head><body><article>"
    "<p>2001 is the tenth episode of the fifth season of Stargate SG-1. A message from the future "
    "warns of the Replicators.</p></article></body></html>"
)
JUNK_URL = "https://facebook.com/groups/sg1"
JUNK_HTML = "<html><body><p>A facebook group post about stargate.</p></body></html>"
PLAIN_URL = "https://example.com/stargate"
PLAIN_HTML = (
    "<html><body><article><p>Stargate SG-1 is a science fiction television series.</p>"
    "</article></body></html>"
)


def plot_answer(url: str = PLOT_URL, spoken: str = "Yes, the message is enough.") -> dict:
    return {
        "spoken": spoken,
        "blocks": [
            {"type": "text", "markdown": "The message from the future is enough [1]."},
            {"type": "links", "items": [{"title": "2001 (episode)", "url": url}]},
        ],
        "document": {
            "title": "2001",
            "subtitle": "",
            "hero_image": "frame",
            "markdown": "The message from the future is enough [1].",
        },
    }


def searched(world) -> list[str]:
    out = []
    for url in world.requests:
        if "/search" in url and "categories=general" in url:
            out.append(parse_qs(urlsplit(url).query).get("q", [""])[0])
    return out


def is_canonical(query: str) -> bool:
    return (
        len(query.split()) <= 7
        and '"' not in query
        and "episode plot" in query.casefold()
        and "wiki" not in query.casefold()
    )


class CanonicalWorld(World):
    """The plot page only for the short canonical query; junk for the long quoted one."""

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        if request.url.path == "/search":
            self.requests.append(f"{request.url.scheme}://{host}{request.url.raw_path.decode()}")
            category = request.url.params.get("categories")
            query = request.url.params.get("q") or ""
            results = (
                []
                if category == "images"
                else (
                    [{"url": PLOT_URL, "title": "2001 (episode)", "content": "message"}]
                    if is_canonical(query)
                    else [{"url": JUNK_URL, "title": "Facebook", "content": "group"}]
                )
            )
            return httpx.Response(200, json={"results": results})
        if host == "stargate.fandom.com":
            return httpx.Response(
                200, text=PLOT_HTML, headers={"content-type": "text/html; charset=utf-8"}
            )
        if host == "facebook.com":
            return httpx.Response(
                200, text=JUNK_HTML, headers={"content-type": "text/html; charset=utf-8"}
            )
        return super().handle(request)


class WikiWorld(World):
    """The plot page only for the wiki query; a page that names the series but not the episode otherwise."""

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        if request.url.path == "/search":
            self.requests.append(f"{request.url.scheme}://{host}{request.url.raw_path.decode()}")
            category = request.url.params.get("categories")
            query = (request.url.params.get("q") or "").casefold()
            results = (
                []
                if category == "images"
                else (
                    [{"url": PLOT_URL, "title": "2001 (episode)", "content": "message"}]
                    if "wiki" in query
                    else [{"url": PLAIN_URL, "title": "Stargate", "content": "series"}]
                )
            )
            return httpx.Response(200, json={"results": results})
        if host == "stargate.fandom.com":
            return httpx.Response(
                200, text=PLOT_HTML, headers={"content-type": "text/html; charset=utf-8"}
            )
        if host == "example.com":
            return httpx.Response(
                200, text=PLAIN_HTML, headers={"content-type": "text/html; charset=utf-8"}
            )
        return super().handle(request)


@pytest.fixture
def canonical_world(env, monkeypatch):
    return CanonicalWorld(env, monkeypatch)


@pytest.fixture
def wiki_world(env, monkeypatch):
    return WikiWorld(env, monkeypatch)


# ---- the deterministic canonical plot query ----------------------------------------------------------------


def test_plot_queries_build_the_canonical_episode_and_related_queries():
    queries = plot_queries(SG1, SUBJECT, ["Stargate SG-1: Continuity (2010)"])
    assert queries == [
        "Stargate SG-1 2001 episode plot",
        "Stargate SG-1 Continuity (2010) plot",
    ]


def test_plot_queries_for_a_film_use_the_year():
    film = {"film": {"name": "Arrival", "id": "imdb:tt0000000"}}
    assert plot_queries(film, "Arrival 2016", []) == ["Arrival 2016 film plot"]


def test_plot_queries_need_a_series():
    assert plot_queries({}, "", []) == []
    assert plot_queries({"screen": "player"}, "", []) == []


def test_series_and_episode_name_come_from_the_subject_then_the_title():
    assert series_name(SG1) == "Stargate SG-1"
    assert episode_name(SG1, SUBJECT) == "2001"
    assert episode_name(SG1, "") == "2001"
    assert series_name({"title": "Stargate SG-1 · S05E10 · 2001"}) == "Stargate SG-1"
    assert episode_name({"title": "Stargate SG-1 · S05E10 · 2001"}, "") == "2001"


def test_wider_queries_keep_the_subject_and_add_the_canonical_plot_query():
    queries = wider_queries(SG1, SUBJECT, [])
    assert queries[0] == SUBJECT
    assert CANONICAL in queries
    assert research.WIDE_QUERY_FORMS[0] in " ".join(queries)


def test_the_planner_is_told_to_write_short_plain_queries():
    assert "3 to 7 words" in research.PLAN_SYSTEM
    assert "no quotes" in research.PLAN_SYSTEM
    assert "no question words" in research.PLAN_SYSTEM
    assert "<series> <episode name> episode plot" in research.PLAN_SYSTEM


# ---- source quality ----------------------------------------------------------------------------------------


def test_host_matches_is_a_label_suffix_match():
    assert research._host_matches("stargate.fandom.com", ["fandom.com"])
    assert research._host_matches("fandom.com", ["fandom.com"])
    assert not research._host_matches("notfandom.com", ["fandom.com"])


def test_rank_sources_reads_plot_pages_first_and_social_last():
    rc = ResearchConfig()
    sources = [
        Source("fb", JUNK_URL),
        Source("neutral", PLAIN_URL),
        Source("wiki", PLOT_URL),
        Source("imdb", "https://www.imdb.com/title/tt0204993/plotsummary"),
    ]
    ranked = [s.url for s in rank_sources(sources, rc)]
    assert ranked == [
        PLOT_URL,
        "https://www.imdb.com/title/tt0204993/plotsummary",
        PLAIN_URL,
        JUNK_URL,
    ]


# ---- the evidence judge -----------------------------------------------------------------------------------


def test_subject_terms_and_mentions():
    terms = subject_terms(SG1, SUBJECT)
    assert terms == ["stargate sg-1", "2001"]
    plot = Source("2001", PLOT_URL, text="2001 is the tenth episode of Stargate SG-1.")
    plain = Source("series", PLAIN_URL, text="Stargate SG-1 is a science fiction series.")
    assert mentions_subject(plot, terms)
    assert not mentions_subject(plain, terms)
    found = Found(sources=[plain, plot])
    subject_first(found, terms)
    assert found.sources[0].url == PLOT_URL


# ---- the canonical query is searched, the plot page read and cited ------------------------------------------


async def test_the_canonical_plot_query_is_searched_the_plot_page_read_and_cited(
    env, canonical_world
):
    canonical_world.resolve_reply = json.dumps(RESOLVED)
    canonical_world.queries = [STUFFED]
    canonical_world.replies = [json.dumps(plot_answer())]
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    queries = searched(canonical_world)
    assert CANONICAL in queries
    assert any(s["text"] == "Read stargate.fandom.com" for s in view["steps"])
    answer = view["answer"]
    assert not research.is_giveup(answer)
    text = next(b["markdown"] for b in answer["blocks"] if b["type"] == "text")
    assert "[1]" in text
    links = next(b["items"] for b in answer["blocks"] if b["type"] == "links")
    assert links[0]["url"] == PLOT_URL
    assert all(item["url"] != JUNK_URL for item in links)


async def test_the_evidence_judge_searches_again_when_no_read_page_names_the_episode(
    env, wiki_world
):
    wiki_world.resolve_reply = json.dumps(RESOLVED)
    wiki_world.queries = ["the message from the future"]
    wiki_world.replies = [json.dumps(plot_answer())]
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert any(s["text"] == research.EVIDENCE_STEP for s in view["steps"])
    wider = [q for q in searched(wiki_world) if q.endswith("wiki")]
    assert wider
    answer = view["answer"]
    links = next(b["items"] for b in answer["blocks"] if b["type"] == "links")
    assert links[0]["url"] == PLOT_URL


# ---- the answer consistency validator -----------------------------------------------------------------------


def test_an_answer_that_points_at_a_spoiler_it_does_not_have_is_a_problem():
    found = Found(sources=[Source("2001", PLOT_URL, text="2001 of Stargate SG-1.")])
    below = {
        "spoken": "The answer is below, behind a spoiler.",
        "blocks": [{"type": "text", "markdown": "The answer is below, behind a spoiler."}],
    }
    assert research.CONSISTENCY_SPOILER_PROBLEM in consistency_problems(below, found, [])
    with_spoiler = {
        **below,
        "blocks": [
            {"type": "text", "markdown": "The answer is below."},
            {"type": "spoiler", "warning": "Later", "markdown": "The message is enough."},
        ],
    }
    assert consistency_problems(with_spoiler, found, []) == []
    # a plain "see below" defers to the text blocks, not a spoiler, so it is not a problem
    plain_below = {
        "spoken": "See below for the full plot.",
        "blocks": [{"type": "text", "markdown": "See below for the full plot."}],
    }
    assert consistency_problems(plain_below, found, []) == []


def test_a_hedge_is_a_problem_only_when_a_read_page_names_the_episode():
    terms = subject_terms(SG1, SUBJECT)
    mention = Found(sources=[Source("2001", PLOT_URL, text="2001 is an episode of Stargate SG-1.")])
    plain = Found(sources=[Source("series", PLAIN_URL, text="Stargate SG-1 is a series.")])
    hedge = {"spoken": "The sources do not tell; please name the episode.", "blocks": []}
    assert research.CONSISTENCY_HEDGE_PROBLEM in consistency_problems(hedge, mention, terms)
    assert consistency_problems(hedge, plain, terms) == []


async def test_an_answer_that_points_at_a_spoiler_it_does_not_have_is_rewritten_once(
    env, canonical_world
):
    canonical_world.queries = ["2001 episode plot"]
    below = {
        "spoken": "The answer is below, behind a spoiler.",
        "blocks": [
            {"type": "text", "markdown": "The answer is below, behind a spoiler. [1]"},
            {"type": "links", "items": [{"title": "2001", "url": PLOT_URL}]},
        ],
        "document": {
            "title": "2001",
            "subtitle": "",
            "hero_image": "frame",
            "markdown": "The answer is below, behind a spoiler. [1]",
        },
    }
    canonical_world.replies = [json.dumps(below), json.dumps(plot_answer())]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert canonical_world.kinds().count("write") == 2
    assert any(s["text"] == "Rewriting the answer" for s in view["steps"])
    assert "spoiler" not in view["answer"]["spoken"].casefold()


async def test_a_hedge_is_rewritten_when_a_read_page_names_the_episode(env, canonical_world):
    canonical_world.resolve_reply = json.dumps(RESOLVED)
    canonical_world.queries = ["2001 episode plot"]
    hedge = {
        "spoken": "The sources do not tell me; please name the episode.",
        "blocks": [
            {"type": "text", "markdown": "The sources do not tell. [1]"},
            {"type": "links", "items": [{"title": "2001", "url": PLOT_URL}]},
        ],
        "document": {
            "title": "Unknown",
            "subtitle": "",
            "hero_image": "frame",
            "markdown": "The sources do not tell. [1]",
        },
    }
    canonical_world.replies = [json.dumps(hedge), json.dumps(plot_answer())]
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert canonical_world.kinds().count("write") == 2
    assert not research.is_giveup(view["answer"])
    links = next(b["items"] for b in view["answer"]["blocks"] if b["type"] == "links")
    assert links[0]["url"] == PLOT_URL
