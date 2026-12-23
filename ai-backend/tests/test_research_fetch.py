"""Research mode fetch (checkpoint 2, plan 2.4, 2.6 and 2.12): guard refusals (private address,
redirect to a private address, port), the size cut, content types, `robots.txt` honoured and cached,
refused-page detection, extraction on fixture HTML, the page and fail caches, the pacing, and the
`research-probe` report. Offline: pages and `robots.txt` are a MockTransport, DNS a fake resolver."""

from __future__ import annotations

import asyncio
import hashlib

import pytest

from tests.conftest import expect_researchmode_refusals
from tests.fakes import settle
from tests.researchmode_world import (
    PRIVATE_IP,
    World,
    article_html,
    make_cfg,
    make_store,
    services,
)
from utubot.researchmode import extract, fetch
from utubot.researchmode.fetch import PageFetcher, is_login_path, list_skip
from utubot.researchmode.probe import probe
from utubot.researchmode.store import ResearchStore

NEEDS_RESEARCH_EXTRA = pytest.mark.skipif(
    not extract.INSTALLED, reason="trafilatura (the research extra) is required"
)

STORY = "https://news.example/story"
WIKI = "https://wiki.example/bridge"


async def private_resolver(host: str, port: int) -> list[str]:
    return [PRIVATE_IP]


# --- reading, extraction and the page cache -------------------------------------------------------


@NEEDS_RESEARCH_EXTRA
async def test_a_page_is_read_extracted_and_cached():
    world = World()
    world.add_page("news.example/story", article_html())
    cfg, store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(f"{STORY}?utm_source=x#frag")
    assert outcome.read and outcome.state == "read"
    assert outcome.url == STORY  # the canonical URL: tracking parameter and fragment dropped
    assert outcome.status == 200 and outcome.via == "plain"
    assert outcome.title == "Harbour bridge story"
    assert outcome.date == "2026-03-02"
    assert outcome.bytes > 0
    assert "Menu junk" not in outcome.text and "alert(1)" not in outcome.text
    assert "harbour bridge" in outcome.text
    assert outcome.text == " ".join(outcome.text.split())  # whitespace-folded
    assert outcome.text_sha256 == hashlib.sha256(outcome.text.encode()).hexdigest()
    row = store.db.one(
        "SELECT * FROM research_pages WHERE cache_key=?", [ResearchStore.page_key(STORY)]
    )
    assert row is not None and row["state"] == "read" and "<html>" not in (row["text"] or "")
    assert world.count("news.example/robots.txt") == 1  # robots fetched once, before the page

    again = await fetcher.fetch(STORY)
    assert again.cached and again.read
    assert again.text == outcome.text and again.title == outcome.title
    assert world.count("news.example/story") == 1  # the cache answered, no second request


@NEEDS_RESEARCH_EXTRA
async def test_the_text_is_cut_at_page_store_chars():
    world = World()
    world.add_page("news.example/story", article_html(paragraphs=200))
    cfg, _store, _clock, _search, fetcher = services(world)
    cfg.researchmode.page_store_chars = 100
    outcome = await fetcher.fetch(STORY)
    assert outcome.read
    assert len(outcome.text) == 100
    assert outcome.text_sha256 == hashlib.sha256(outcome.text.encode()).hexdigest()


async def test_a_plain_text_page_is_the_folded_body():
    world = World()
    world.add_page(
        "news.example/notes.txt",
        "First line.\n\nSecond   line.\n" * 40,
        content_type="text/plain; charset=utf-8",
    )
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch("https://news.example/notes.txt")
    assert outcome.read
    assert outcome.text.startswith("First line. Second line.")
    assert "\n" not in outcome.text


# --- the size cut and the content types ----------------------------------------------------------


async def test_a_declared_size_over_the_cap_is_cut_before_reading():
    world = World()
    world.add_page("news.example/story", b"x" * 5000)
    cfg, _store, _clock, _search, fetcher = services(world)
    cfg.researchmode.page_max_bytes = 1000
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "skipped" and outcome.reason == "too large"
    assert outcome.bytes == 5000


async def test_a_streamed_size_over_the_cap_is_cut_while_reading():
    world = World()
    world.add_stream("news.example/story", [b"a" * 600, b"b" * 600])
    cfg, _store, _clock, _search, fetcher = services(world)
    cfg.researchmode.page_max_bytes = 1000
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "skipped" and outcome.reason == "too large"


@pytest.mark.parametrize("content_type", ["application/json", "image/png", "application/pdf", ""])
async def test_a_content_type_that_is_not_text_is_skipped(content_type):
    world = World()
    world.add_page("news.example/story", b"{}", content_type=content_type)
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "skipped" and outcome.reason == "not text"


# --- the guard refusals ---------------------------------------------------------------------------


async def test_a_private_address_is_refused():
    world = World()
    world.add_page("news.example/story", article_html())
    cfg, _store, _clock, _search, fetcher = services(world)
    fetcher.resolver = private_resolver
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "failed" and outcome.reason == "url refused"
    assert world.count("news.example/story") == 0  # the page was never requested


async def test_a_redirect_to_a_private_address_is_refused():
    world = World()
    world.add_redirect("news.example/story", "http://192.168.4.1/steal")
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "failed" and outcome.reason == "url refused"
    assert world.count("192.168.4.1/steal") == 0


async def test_a_non_default_port_is_refused():
    world = World()
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch("https://news.example:8443/story")
    assert outcome.state == "failed" and outcome.reason == "url refused"
    assert all("/story" not in request for request in world.requests)


async def test_a_non_web_url_fails_and_is_not_cached():
    world = World()
    _cfg, store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch("javascript:alert(1)")
    assert outcome.state == "failed" and outcome.reason == "not a web url"
    assert store.db.one("SELECT COUNT(*) AS n FROM research_pages")["n"] == 0


# --- robots.txt ----------------------------------------------------------------------------------


@NEEDS_RESEARCH_EXTRA
async def test_robots_is_honoured_per_path():
    world = World()
    world.robots["blocked.example"] = "User-agent: *\nDisallow: /private\n"
    world.add_page("blocked.example/private/x", article_html())
    world.add_page("blocked.example/open/y", article_html())
    _cfg, _store, _clock, _search, fetcher = services(world)
    denied = await fetcher.fetch("https://blocked.example/private/x")
    assert denied.state == "refused" and denied.reason == "denied by robots"
    assert world.count("blocked.example/private/x") == 0
    allowed = await fetcher.fetch("https://blocked.example/open/y")
    assert allowed.read
    assert world.count("blocked.example/robots.txt") == 1  # fetched once for the host


@NEEDS_RESEARCH_EXTRA
async def test_robots_is_cached_for_its_ttl():
    world = World()
    world.robots["news.example"] = "User-agent: *\nDisallow:\n"
    world.add_page("news.example/a", article_html())
    world.add_page("news.example/b", article_html())
    cfg, store, clock, _search, fetcher = services(world)
    cfg.researchmode.robots_ttl_h = 1
    assert (await fetcher.fetch("https://news.example/a")).read
    assert (await fetcher.fetch("https://news.example/b")).read
    assert world.count("news.example/robots.txt") == 1
    row = store.db.one("SELECT body FROM research_robots WHERE host='news.example'")
    assert row is not None and "Disallow" in row["body"]
    await clock.advance(3601)
    world.add_page("news.example/c", article_html())
    assert (await fetcher.fetch("https://news.example/c")).read
    assert world.count("news.example/robots.txt") == 2  # the cache expired


@NEEDS_RESEARCH_EXTRA
async def test_an_unreadable_robots_leaves_the_host_allowed():
    world = World()
    world.robots["news.example"] = None  # a 404: the robots.txt cannot be read
    world.add_page("news.example/story", article_html())
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.read


# --- refused-page detection ----------------------------------------------------------------------


@pytest.mark.parametrize("status", [401, 403, 429])
async def test_a_refusal_status_is_refused(status):
    world = World()
    world.add_page("news.example/story", b"", status=status)
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "refused" and outcome.reason == "refused"
    assert outcome.status == status


@NEEDS_RESEARCH_EXTRA
async def test_a_page_under_min_text_chars_is_refused():
    world = World()
    world.add_page("news.example/story", "<html><body><p>Too short.</p></body></html>")
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "refused" and outcome.reason == "short text"


async def test_a_redirect_to_a_login_path_is_refused():
    world = World()
    world.add_redirect("news.example/story", "https://news.example/login?next=/story")
    world.add_page("news.example/login", article_html(title="Sign in"))
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "refused" and outcome.reason == "login redirect"
    assert outcome.final_url == "https://news.example/login?next=/story"


@NEEDS_RESEARCH_EXTRA
async def test_a_requested_login_path_that_stays_on_a_login_path_is_read():
    world = World()
    world.add_page("news.example/account/signin", article_html(title="Sign in"))
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch("https://news.example/account/signin")
    assert outcome.state == "read"


@NEEDS_RESEARCH_EXTRA
async def test_a_story_redirected_to_an_account_path_is_refused():
    world = World()
    world.add_redirect("news.example/story", "https://news.example/account/signin?next=/story")
    world.add_page("news.example/account/signin", article_html(title="Sign in"))
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "refused" and outcome.reason == "login redirect"


async def test_an_error_status_fails():
    world = World()
    world.add_page("news.example/story", b"", status=404)
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "failed" and outcome.reason == "status 404"


def test_the_deny_list_comes_before_the_allow_list():
    rc = make_cfg().researchmode
    rc.urls.allow_hosts = ["news.example"]
    rc.urls.deny_hosts = ["other.example"]
    assert list_skip("news.example", rc) == ""
    assert list_skip("sub.other.example", rc) == "denied by list"  # denied, whatever the allow list
    assert list_skip("wiki.example", rc) == "not in the allow list"
    assert list_skip("", rc) == "not in the allow list"


def test_the_login_path_rule():
    assert is_login_path("https://x.example/login")
    assert is_login_path("https://x.example/account/signin")
    assert is_login_path("https://x.example/sign-in/step")
    assert is_login_path("https://x.example/loginpage")
    assert not is_login_path("https://x.example/author/jane")  # "author" is no login
    assert not is_login_path("https://x.example/story")


# --- the fail cache ------------------------------------------------------------------------------


@NEEDS_RESEARCH_EXTRA
async def test_a_refused_page_is_cached_for_the_fail_ttl():
    world = World()
    world.add_page("news.example/story", b"", status=401)
    cfg, store, clock, _search, fetcher = services(world)
    cfg.researchmode.page_fail_ttl_h = 1
    first = await fetcher.fetch(STORY)
    assert first.state == "refused"
    again = await fetcher.fetch(STORY)
    assert again.cached and again.state == "refused" and again.reason == "refused"
    assert world.count("news.example/story") == 1
    await clock.advance(3601)
    world.add_page("news.example/story", article_html())  # the wall came down
    fresh = await fetcher.fetch(STORY)
    assert not fresh.cached and fresh.read
    assert world.count("news.example/story") == 2


@NEEDS_RESEARCH_EXTRA
async def test_a_read_page_is_cached_for_its_ttl():
    world = World()
    world.add_page("news.example/story", article_html())
    cfg, _store, clock, _search, fetcher = services(world)
    cfg.researchmode.page_ttl_d = 1
    assert (await fetcher.fetch(STORY)).read
    assert (await fetcher.fetch(STORY)).cached
    await clock.advance(86401)
    fresh = await fetcher.fetch(STORY)
    assert not fresh.cached and fresh.read
    assert world.count("news.example/story") == 2


# --- the deny and allow lists at fetch time ------------------------------------------------------


async def test_a_denied_host_is_skipped_without_a_request():
    world = World()
    _cfg, _store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch("https://www.youtube.com/watch?v=x")
    assert outcome.state == "skipped" and outcome.reason == "denied by list"
    assert world.requests == []


async def test_a_redirect_to_a_denied_host_is_skipped_before_its_body_is_read():
    world = World()
    world.add_redirect("news.example/story", "https://www.youtube.com/watch?v=x")
    world.add_page("www.youtube.com/watch", article_html(title="A video"))
    _cfg, store, _clock, _search, fetcher = services(world)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "skipped" and outcome.reason == "denied by list"
    assert outcome.final_url == "https://www.youtube.com/watch?v=x"
    assert outcome.text == ""  # no page of the denied host is read, extracted or stored
    row = store.db.one(
        "SELECT * FROM research_pages WHERE cache_key=?", [ResearchStore.page_key(STORY)]
    )
    assert row is not None and row["state"] == "skipped" and not row["text"]


@NEEDS_RESEARCH_EXTRA
async def test_a_redirect_outside_the_allow_list_is_skipped():
    world = World()
    world.add_redirect("news.example/story", "https://other.example/x")
    world.add_page("other.example/x", article_html())
    cfg, _store, _clock, _search, fetcher = services(world)
    cfg.researchmode.urls.allow_hosts = ["wiki.example"]
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "skipped" and outcome.reason == "not in the allow list"
    assert outcome.text == ""


@NEEDS_RESEARCH_EXTRA
async def test_the_allow_list_excludes_other_hosts():
    world = World()
    world.add_page("wiki.example/bridge", article_html())
    world.add_page("news.example/story", article_html())
    cfg, _store, _clock, _search, fetcher = services(world)
    cfg.researchmode.urls.allow_hosts = ["wiki.example"]
    excluded = await fetcher.fetch(STORY)
    assert excluded.state == "skipped" and excluded.reason == "not in the allow list"
    assert world.count("news.example/story") == 0
    assert (await fetcher.fetch(WIKI)).read


# --- the switch ------------------------------------------------------------------------------------


@NEEDS_RESEARCH_EXTRA
async def test_a_disabled_research_mode_reads_no_page_and_caches_nothing():
    world = World()
    world.add_page("news.example/story", article_html())
    cfg, store, _clock, _search, fetcher = services(world)
    cfg.researchmode.enabled = False
    outcome = await fetcher.fetch(STORY)
    assert outcome.disabled and outcome.state == "skipped" and outcome.reason == "not enabled"
    assert world.requests == []
    assert store.db.one("SELECT COUNT(*) AS n FROM research_pages")["n"] == 0
    cfg.researchmode.enabled = True
    assert (await fetcher.fetch(STORY)).read  # the switch is the only thing that held it


# --- pacing with the fake clock ------------------------------------------------------------------


@NEEDS_RESEARCH_EXTRA
async def test_one_request_per_host_and_the_min_interval():
    world = World()
    world.add_page("news.example/a", article_html())
    world.add_page("news.example/b", article_html())
    cfg, store, clock, _search, fetcher = services(world)
    cfg.researchmode.host_min_interval_s = 1.5
    store.put_robots("news.example", "", clock.now())  # the robots step is out of the way
    first = await fetcher.fetch("https://news.example/a")
    assert first.read
    second = asyncio.create_task(fetcher.fetch("https://news.example/b"))
    await settle()
    assert not second.done()  # the host interval has not passed
    assert world.count("news.example/b") == 0
    await clock.advance(1.5)
    outcome = await second
    assert outcome.read
    assert world.count("news.example/a") == 1 and world.count("news.example/b") == 1


@NEEDS_RESEARCH_EXTRA
async def test_the_pacing_table_forgets_the_hosts_it_is_no_longer_pacing(monkeypatch):
    world = World()
    for index in range(4):
        world.add_page(f"host{index}.example/p", article_html())
    _cfg, _store, _clock, _search, fetcher = services(world)
    monkeypatch.setattr(fetch, "PACING_HOSTS_MAX", 2)
    for index in range(4):
        assert (await fetcher.fetch(f"https://host{index}.example/p")).read
    assert len(fetcher._locks) <= 2  # the table does not grow for the life of the process


# --- the optional extra --------------------------------------------------------------------------


@NEEDS_RESEARCH_EXTRA
async def test_without_trafilatura_the_page_reports_not_installed_and_is_not_cached(monkeypatch):
    world = World()
    world.add_page("news.example/story", article_html())
    _cfg, store, _clock, _search, fetcher = services(world)
    monkeypatch.setattr(extract, "INSTALLED", False)
    outcome = await fetcher.fetch(STORY)
    assert outcome.state == "failed" and outcome.reason == "not installed"
    assert store.db.one("SELECT COUNT(*) AS n FROM research_pages")["n"] == 0
    monkeypatch.setattr(extract, "INSTALLED", True)
    assert (await fetcher.fetch(STORY)).read  # nothing was cached against the page


# --- the conftest guard --------------------------------------------------------------------------


async def test_the_guard_refuses_a_fetcher_built_without_its_own_fakes():
    cfg = make_cfg()
    fetcher = PageFetcher(cfg, make_store())  # the autouse guard injects refusing fakes
    with pytest.raises(AssertionError, match="never reach the web"):
        await fetcher.fetch(STORY)
    expect_researchmode_refusals()  # the refusal is the point of this test


# --- the owner command ----------------------------------------------------------------------------


@NEEDS_RESEARCH_EXTRA
async def test_the_probe_prints_hosts_sizes_times_and_cache_state_and_never_page_text():
    world = World()
    world.add_page("news.example/story", article_html())
    world.add_page("wiki.example/bridge", article_html(title="Bridge wiki"))
    cfg, store, _clock, _search, _fetcher = services(world)
    lines: list[str] = []
    ok = await probe(
        cfg,
        store,
        "bridge history",
        out=lines.append,
        transport=world.transport,
        resolver=world.resolver,
    )
    report = "\n".join(lines)
    assert ok
    assert "news.example/story" in report and "wiki.example/bridge" in report
    assert "cached=no" in report and "bytes" in report and "s" in report
    assert "Sentence 0 of the article" not in report  # never page text
    assert "Menu junk" not in report
    assert "youtube" not in report  # the deny list dropped it before ranking

    lines2: list[str] = []
    ok = await probe(
        cfg,
        store,
        "bridge history",
        out=lines2.append,
        transport=world.transport,
        resolver=world.resolver,
    )
    report2 = "\n".join(lines2)
    assert ok
    assert "cached=yes" in report2
    assert report2.count("cached=yes") >= 3  # the search and both pages came from the caches


async def test_the_probe_reports_when_research_mode_is_off_or_unconfigured():
    world = World()
    cfg, store, _clock, _search, _fetcher = services(world)
    lines: list[str] = []
    cfg.researchmode.enabled = False
    assert not await probe(
        cfg, store, "bridge", out=lines.append, transport=world.transport, resolver=world.resolver
    )
    assert "not enabled" in lines[0]
    cfg.researchmode.enabled = True
    cfg.researchmode.search.url = ""
    lines.clear()
    assert not await probe(
        cfg, store, "bridge", out=lines.append, transport=world.transport, resolver=world.resolver
    )
    assert "not configured" in lines[0]


async def test_the_probe_reports_a_failed_search():
    world = World()
    world.search_code = 503
    cfg, store, _clock, _search, _fetcher = services(world)
    lines: list[str] = []
    ok = await probe(
        cfg, store, "bridge", out=lines.append, transport=world.transport, resolver=world.resolver
    )
    assert not ok
    assert "failed (search is not available)" in lines[0]


async def test_the_probe_reports_a_missing_extra(monkeypatch):
    world = World()
    world.add_page("news.example/story", article_html())
    cfg, store, _clock, _search, _fetcher = services(world)
    monkeypatch.setattr(extract, "INSTALLED", False)
    lines: list[str] = []
    ok = await probe(
        cfg,
        store,
        "bridge history",
        out=lines.append,
        transport=world.transport,
        resolver=world.resolver,
    )
    report = "\n".join(lines)
    assert ok
    assert "extraction is not installed" in report
    assert "not installed" in report  # the page line says it too
