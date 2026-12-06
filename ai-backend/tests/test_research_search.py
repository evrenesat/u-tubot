"""Research mode search (checkpoint 2, plan 2.4 and 2.12): the JSON parsing, canonical URLs, ranking,
the per-host cap, the deny and allow lists, the cache (hit, expiry and the settings version in its
key), pacing with the fake clock, a failed search, and the conftest guard that refuses a service
built without its own fakes. Offline: SearXNG is a MockTransport, DNS a fake resolver."""

from __future__ import annotations

import asyncio

import pytest

from tests.conftest import expect_researchmode_refusals
from tests.fakes import settle
from tests.researchmode_world import World, make_cfg, make_store, services
from utubot.researchmode.search import Hit, SearchOutcome, SearchService, rank
from utubot.researchmode.urls import canonical_url, fold_query, host_matches, settings_version


def hit(url: str, score: float = 0.0) -> Hit:
    return Hit(url=url, title="", snippet="", score=score)


def outcome(*hits: Hit, query: str = "q") -> SearchOutcome:
    return SearchOutcome(query=query, hits=list(hits))


# --- the request itself: parameters, parsing, folding ------------------------------------------


async def test_the_search_request_carries_q_format_safesearch_and_language():
    world = World()
    cfg, _store, _clock, search, _fetcher = services(world)
    cfg.researchmode.search.language = "en"
    result = await search.search("bridge history")
    assert not result.failed and not result.cached
    assert result.hits and result.hits[0].url.startswith("https://news.example/story")
    assert world.queries == ["bridge history"]
    params = world.search_params[0]
    assert params["format"] == "json"
    assert params["safesearch"] == "1"
    assert params["language"] == "en"
    assert params["q"] == "bridge history"


async def test_a_configured_language_is_only_sent_when_set():
    world = World()
    _cfg, _store, _clock, search, _fetcher = services(world)
    await search.search("bridge")
    assert "language" not in world.search_params[0]


async def test_the_query_is_folded_and_capped():
    world = World()
    cfg, _store, _clock, search, _fetcher = services(world)
    cfg.researchmode.query_max_chars = 20
    await search.search("   bridge \n  history   of the harbour   bridge   ")
    assert world.queries == ["bridge history of th"]  # folded, then cut at query_max_chars


async def test_an_empty_query_fails_without_a_request():
    world = World()
    _cfg, _store, _clock, search, _fetcher = services(world)
    result = await search.search("   ")
    assert result.failed and result.hits == []
    assert world.queries == []


async def test_a_search_answer_without_a_result_list_fails():
    world = World()
    world.search_replies = [{"unexpected": True}]
    _cfg, _store, _clock, search, _fetcher = services(world)
    result = await search.search("bridge")
    assert result.failed and result.hits == []


# --- canonical URLs -----------------------------------------------------------------------------


def test_the_canonical_url_drops_tracking_fragment_and_case():
    assert (
        canonical_url("HTTPS://News.Example.COM/story/?utm_source=n&b=2#frag")
        == "https://news.example.com/story/?b=2"
    )
    assert canonical_url("https://news.example/story") == "https://news.example/story"
    assert canonical_url("https://news.example:8443/story") == "https://news.example:8443/story"
    assert canonical_url("ftp://news.example/story") is None
    assert canonical_url("not a url") is None
    assert canonical_url("") is None


async def test_results_are_grouped_under_one_canonical_url():
    world = World(
        results=[
            {"url": "https://news.example/story?a=1&utm_source=n", "title": "A", "score": 1},
            {"url": "https://news.example/story?a=1#top", "title": "B", "score": 2},
            {"url": "https://NEWS.example/story?a=1", "title": "C", "score": 3},
        ]
    )
    _cfg, _store, _clock, search, _fetcher = services(world)
    result = await search.search("bridge")
    assert [h.url for h in result.hits] == ["https://news.example/story?a=1"]


def test_fold_query_and_host_matches():
    assert fold_query("  a \n b  ") == "a b"
    assert host_matches("www.example.com", ["example.com"])
    assert host_matches("example.com", ["example.com"])
    assert not host_matches("noteexample.com", ["example.com"])
    assert not host_matches("example.com.evil.net", ["example.com"])


# --- ranking and the caps ------------------------------------------------------------------------


def test_ranking_orders_by_the_query_count_then_the_score():
    cfg = make_cfg()
    ranked = rank(
        [
            outcome(hit("https://wiki.example/bridge", 9.0), hit("https://news.example/a", 1.0)),
            outcome(hit("https://news.example/a", 2.0)),
        ],
        cfg.researchmode,
    )
    assert [h.url for h in ranked] == [
        "https://news.example/a",  # returned by two queries
        "https://wiki.example/bridge",
    ]


def test_the_per_host_cap_and_the_page_budget_hold():
    cfg = make_cfg()
    cfg.researchmode.max_pages_per_host = 2
    cfg.researchmode.max_pages = 3
    ranked = rank(
        [
            outcome(
                hit("https://news.example/a"),
                hit("https://news.example/b"),
                hit("https://news.example/c"),
                hit("https://wiki.example/d"),
                hit("https://other.example/e"),
            )
        ],
        cfg.researchmode,
    )
    assert [h.host for h in ranked] == ["news.example", "news.example", "wiki.example"]


# --- the deny and allow lists --------------------------------------------------------------------


async def test_the_deny_list_drops_and_counts_before_ranking():
    world = World(
        results=[
            {"url": "https://www.youtube.com/watch?v=x", "title": "vid", "score": 9},
            {"url": "https://news.example/story", "title": "story", "score": 1},
        ]
    )
    _cfg, _store, _clock, search, _fetcher = services(world)
    result = await search.search("bridge")
    assert result.filtered == 1
    assert [h.host for h in result.hits] == ["news.example"]


async def test_the_allow_list_keeps_only_its_hosts():
    world = World()
    cfg, _store, _clock, search, _fetcher = services(world)
    cfg.researchmode.urls.allow_hosts = ["wiki.example"]
    result = await search.search("bridge history")
    assert result.filtered == 2  # the YouTube host and news.example
    assert [h.host for h in result.hits] == ["wiki.example"]


# --- the cache ------------------------------------------------------------------------------------


async def test_a_cached_search_is_not_repeated():
    world = World()
    _cfg, _store, _clock, search, _fetcher = services(world)
    first = await search.search("bridge history")
    second = await search.search("bridge history")
    assert not first.cached and second.cached
    assert [h.url for h in first.hits] == [h.url for h in second.hits]
    assert world.queries == ["bridge history"]


async def test_an_expired_search_is_asked_again():
    world = World()
    cfg, _store, clock, search, _fetcher = services(world)
    cfg.researchmode.search_ttl_h = 1
    await search.search("bridge history")
    await clock.advance(3601)
    second = await search.search("bridge history")
    assert not second.cached
    assert world.queries == ["bridge history", "bridge history"]


async def test_a_cached_search_reports_the_count_the_lists_dropped():
    world = World(
        results=[
            {"url": "https://www.youtube.com/watch?v=x", "title": "vid", "score": 9},
            {"url": "https://news.example/story", "title": "story", "score": 1},
        ]
    )
    _cfg, _store, _clock, search, _fetcher = services(world)
    first = await search.search("bridge")
    second = await search.search("bridge")
    assert not first.cached and second.cached
    assert first.filtered == second.filtered == 1


async def test_a_changed_engine_url_invalidates_the_cache_key():
    world = World()
    cfg, _store, _clock, search, _fetcher = services(world)
    await search.search("bridge history")
    before = settings_version(cfg.researchmode)
    cfg.researchmode.search.url = "http://searx.example/other"
    assert settings_version(cfg.researchmode) != before
    second = await search.search("bridge history")
    assert not second.cached


async def test_a_changed_setting_invalidates_the_cache_key():
    world = World()
    cfg, _store, _clock, search, _fetcher = services(world)
    await search.search("bridge history")
    before = settings_version(cfg.researchmode)
    cfg.researchmode.urls.deny_hosts.append("evil.example")
    assert settings_version(cfg.researchmode) != before
    second = await search.search("bridge history")
    assert not second.cached


async def test_a_failed_search_is_not_cached():
    world = World()
    world.search_code = 503
    _cfg, _store, _clock, search, _fetcher = services(world)
    failed = await search.search("bridge history")
    assert failed.failed and failed.hits == []
    world.search_code = 200
    retry = await search.search("bridge history")
    assert not retry.failed and not retry.cached
    assert world.queries == ["bridge history", "bridge history"]


async def test_a_search_answer_that_is_not_json_fails():
    world = World()
    world.search_replies = [b"<html>not json</html>"]
    _cfg, _store, _clock, search, _fetcher = services(world)
    result = await search.search("bridge")
    assert result.failed


async def test_a_search_over_the_byte_cap_fails():
    world = World()
    cfg, _store, _clock, search, _fetcher = services(world)
    cfg.researchmode.search.max_bytes = 10
    result = await search.search("bridge history")
    assert result.failed


# --- the switch ------------------------------------------------------------------------------------


async def test_a_disabled_research_mode_searches_nothing():
    world = World()
    cfg, _store, _clock, search, _fetcher = services(world)
    cfg.researchmode.enabled = False
    result = await search.search("bridge history")
    assert result.disabled and result.hits == [] and not result.failed
    assert world.queries == []
    cfg.researchmode.enabled = True
    assert not (await search.search("bridge history")).disabled


# --- pacing with the fake clock ------------------------------------------------------------------


async def test_pacing_waits_the_min_interval_between_searches():
    world = World()
    cfg, _store, clock, search, _fetcher = services(world)
    cfg.researchmode.search.min_interval_s = 1.0
    first = await search.search("one")
    assert not first.failed
    second = asyncio.create_task(search.search("two"))
    await settle()
    assert not second.done()  # the interval has not passed
    assert world.queries == ["one"]
    await clock.advance(1.0)
    result = await second
    assert not result.failed
    assert world.queries == ["one", "two"]


# --- the conftest guard --------------------------------------------------------------------------


async def test_the_guard_refuses_a_service_built_without_its_own_fakes():
    cfg = make_cfg()
    store = make_store()
    service = SearchService(cfg, store)  # the autouse guard injects refusing fakes
    with pytest.raises(AssertionError, match="never reach the web"):
        await service.search("bridge history")
    expect_researchmode_refusals()  # the refusal is the point of this test
