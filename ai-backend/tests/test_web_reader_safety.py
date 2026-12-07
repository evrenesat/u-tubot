from __future__ import annotations

import asyncio

from utubot.config import UserConfig
from utubot.web_reader import ReaderError, browser_allowed, read_page, registrable_domain, same_site

PUBLIC = {"news.example.org": ["93.184.216.34"], "www.example.org": ["93.184.216.35"]}
PUBLIC.update({"other.example.net": ["93.184.216.40"], "shop.example.co.uk": ["93.184.216.50"]})
PUBLIC.update({"example.co.uk": ["93.184.216.51"]})


async def resolver(host: str, port: int) -> list[str]:
    if host in PUBLIC:
        return PUBLIC[host]
    raise AssertionError(f"unexpected lookup of {host}")


class FakeDriver:
    def __init__(self, *snapshots: tuple[str, str]) -> None:
        self.snapshots = list(snapshots)
        self.navigated: list[str] = []

    async def open_page(self, url: str) -> tuple[str, str]:
        self.navigated.append(url)
        return self.snapshots.pop(0) if self.snapshots else ("about:blank", "")


class BrokenDriver(FakeDriver):
    async def open_page(self, url: str) -> tuple[str, str]:
        raise ReaderError("timeout", "the research browser did not finish the read")


OWNER = UserConfig(name="owner", admin=True, research_browser=True)
GUEST = UserConfig(name="guest")
ARTICLE = "https://news.example.org/story"


def run(url: str, driver: FakeDriver, user: UserConfig | None = OWNER):
    return asyncio.run(read_page(url, user=user, driver=driver, resolver=resolver))


def test_private_address_is_refused_before_the_browser_navigates():
    driver = FakeDriver(("https://news.example.org/story", "text"))

    async def private(host: str, port: int) -> list[str]:
        return ["10.0.0.7"]

    result = asyncio.run(read_page(ARTICLE, user=OWNER, driver=driver, resolver=private))
    assert result.outcome == "unsafe"
    assert driver.navigated == []


def test_non_http_scheme_is_refused_before_the_browser_navigates():
    driver = FakeDriver()
    result = run("file:///etc/passwd", driver)
    assert result.outcome == "unsafe"
    assert driver.navigated == []


def test_redirect_to_a_private_address_is_refused():
    async def mixed(host: str, port: int) -> list[str]:
        if host == "news.example.org":
            return ["93.184.216.34"]
        return ["192.168.1.5"]

    driver = FakeDriver(("http://192.168.1.5/admin", "router login"))
    result = asyncio.run(read_page(ARTICLE, user=OWNER, driver=driver, resolver=mixed))
    assert driver.navigated == [ARTICLE]
    assert result.outcome == "unsafe"
    assert result.text == ""


def test_redirect_within_the_same_registrable_domain_is_kept():
    driver = FakeDriver(("https://www.example.org/story", "the article"))
    result = run(ARTICLE, driver)
    assert result.outcome == "ok"
    assert result.text == "the article"
    assert result.page_url == "https://www.example.org/story"


def test_redirect_to_another_domain_is_discarded_and_retried_once():
    driver = FakeDriver(
        ("https://other.example.net/landing", "elsewhere"),
        ("https://other.example.net/landing", "elsewhere again"),
    )
    result = run(ARTICLE, driver)
    assert result.outcome == "login_required"
    assert result.text == ""
    assert driver.navigated == [ARTICLE, ARTICLE]


def test_snapshot_of_another_host_is_discarded_and_the_retry_is_used():
    driver = FakeDriver(
        ("https://other.example.net/mail", "someone else's inbox"),
        ("https://news.example.org/story", "the article"),
    )
    result = run(ARTICLE, driver)
    assert result.outcome == "ok"
    assert result.text == "the article"
    assert driver.navigated == [ARTICLE, ARTICLE]


def test_user_without_the_research_browser_flag_gets_unavailable():
    driver = FakeDriver(("https://news.example.org/story", "text"))
    result = run(ARTICLE, driver, user=GUEST)
    assert result.outcome == "unavailable"
    assert driver.navigated == []


def test_no_signed_in_user_gets_unavailable():
    driver = FakeDriver()
    result = run(ARTICLE, driver, user=None)
    assert result.outcome == "unavailable"
    assert driver.navigated == []


def test_owner_with_the_flag_reads_the_page():
    driver = FakeDriver(("https://news.example.org/story", "text"))
    result = run(ARTICLE, driver, user=OWNER)
    assert result.outcome == "ok"
    assert browser_allowed(OWNER) and not browser_allowed(GUEST)


def test_browser_error_is_a_failed_read_not_an_exception():
    result = run(ARTICLE, BrokenDriver())
    assert result.outcome == "timeout"


def test_registrable_domain_uses_the_public_suffix_list():
    assert registrable_domain("shop.example.co.uk") == "example.co.uk"
    assert same_site("shop.example.co.uk", "example.co.uk")
    assert not same_site("shop.example.co.uk", "other.co.uk")
    assert registrable_domain("www.example.org") == "example.org"
    assert not same_site("example.org", "example.net")
    assert registrable_domain("a.b.kawasaki.jp") == "a.b.kawasaki.jp"
    assert registrable_domain("192.168.1.5") == "192.168.1.5"
