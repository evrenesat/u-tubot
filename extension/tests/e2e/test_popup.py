"""The toolbar popup: the summary of the tab the viewer is on. It opens for the fixture watch tab (its id handed to
the test build's `?tab=` hook), shows the summaries the session already holds with no request at all, asks the blocks
that are not ready when Summarize is pressed, says so for a tab that is not a video and for a missing YouTube
permission, and reaches the settings page from its footer. The mock backend and the fixture are on loopback behind the
refusing proxy; no test contacts YouTube.
"""

import json
import time
import urllib.request

import pytest
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

HOST = "utubot-host"
POPUP_ATTR = "data-utubot-popup"
POPUP_FOCUS = "data-utubot-popup-focus"
PAGE_FOCUS = "data-utubot-focus"
LIVE_ATTR = "data-utubot-live"
PAGE = "watch?v=fixturelive"
NO_VIDEO = "Open a YouTube video to summarize it"
NO_PERMISSION = "u·tubot is not allowed to run on YouTube"
IDLE = "Press Summarize to summarize this video."
YOUTUBE_PATTERNS = ["https://www.youtube.com/*", "https://m.youtube.com/*"]
OPTIONAL_ORIGINS = ["http://127.0.0.2/*", "http://127.0.0.3/*"] + YOUTUBE_PATTERNS
MAX_TABS = 20


def mock_call(suite, path):
    with urllib.request.urlopen(suite.backend_base + path, timeout=5) as response:
        return json.loads(response.read().decode())


def requests_of(suite):
    return mock_call(suite, "/__mock/requests")["requests"]


def backend_calls(suite):
    return [entry for entry in requests_of(suite) if entry["path"].startswith("/v1/")]


def summary_requests(suite):
    return [entry for entry in requests_of(suite) if entry["path"].endswith("/summary")]


def in_page(driver, script, *arguments):
    """One call into the extension API from the extension page that is open now"""
    return driver.execute_async_script(
        "const done = arguments[arguments.length - 1]; const api = globalThis.browser ?? globalThis.chrome;" + script, *arguments
    )


def open_options(driver, suite):
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))

    return driver


def background(driver, suite, script, *arguments):
    return in_page(open_options(driver, suite), script, *arguments)


def wipe(driver, suite):
    background(
        driver,
        suite,
        """
        Promise.all([api.storage.local.clear(), api.storage.session.clear(), api.permissions.remove({origins: arguments[0]})])
          .then(() => done(true), (error) => done(String(error)));
        """,
        OPTIONAL_ORIGINS,
    )


@pytest.fixture(autouse=True)
def tidy(suite):
    """Leave the browser as the next file's tests find it: one tab, and the focus inside its page (a Tab of the
    action chains belongs to the focused window, and a popup test opens a second tab)"""
    yield
    driver = suite.driver
    keep = driver.current_window_handle

    for handle in list(driver.window_handles):
        if handle != keep:
            driver.switch_to.window(handle)
            driver.close()

    driver.switch_to.window(keep)
    driver.find_element(By.TAG_NAME, "body").click()


@pytest.fixture(autouse=True)
def clean(suite):
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/hold?path=&seconds=0")
    wipe(suite.driver, suite)
    mock_call(suite, "/__mock/requests?clear=1")
    yield
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/hold?path=&seconds=0")
    wipe(suite.driver, suite)


def text(driver, selector):
    return driver.execute_script("return document.querySelector(arguments[0])?.textContent ?? ''", selector)


def attribute(driver, name):
    said = driver.execute_script(f"return document.documentElement.getAttribute('{name}')")

    return json.loads(said) if said else None


def set_up_and_pair(suite):
    """The viewer's own path: Import setup with the server address, then Pair with the 6-digit code"""
    driver = suite.driver
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))
    driver.find_element(By.CSS_SELECTOR, ".server-address").send_keys(f"127.0.0.2:{suite.port}")
    driver.find_element(By.CSS_SELECTOR, ".import-button").click()
    WebDriverWait(driver, 10).until(lambda d: suite.backend_base in text(d, ".applied-address"))
    driver.find_element(By.CSS_SELECTOR, ".pair-code").send_keys("123456")
    driver.find_element(By.CSS_SELECTOR, ".pair-button").click()
    WebDriverWait(driver, 10).until(lambda d: "Paired as emu" in text(d, ".pair-status"))


def allow_youtube(suite):
    """The notice of the options page: the click that grants both YouTube origins, which the popup checks on open"""
    driver = suite.driver
    WebDriverWait(driver, 10).until(lambda d: not d.execute_script("return document.querySelector('.youtube-notice').hidden"))
    assert text(driver, ".allow-youtube") == "Allow on YouTube"
    driver.find_element(By.CSS_SELECTOR, ".allow-youtube").click()
    WebDriverWait(driver, 10).until(lambda d: d.execute_script("return document.querySelector('.youtube-notice').hidden"))


def live(driver):
    return attribute(driver, LIVE_ATTR)


def wait_live(driver, predicate, timeout=10):
    def check(d):
        state = live(d)

        return state if state and predicate(state) else False

    return WebDriverWait(driver, timeout).until(check)


def open_watch(suite):
    driver = suite.driver
    driver.get(suite.fixture(PAGE))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    driver.execute_script("document.activeElement.blur()")

    # The idle hint, or — when the session already holds a summary — the text that shows by itself
    return wait_live(driver, lambda state: state.get("hint") is not None or (state.get("long") or {}).get("text"))


def summarize_on_the_page(suite):
    """Summarize on the watch page itself, the way the viewer does, so the session holds the summaries"""
    driver = suite.driver
    open_watch(suite)
    press(driver, "Summarize", PAGE_FOCUS)

    return wait_live(driver, lambda state: (state.get("long") or {}).get("text") and (state.get("short") or {}).get("lead"))


def press(driver, label, focus_attribute):
    """A real Tab to the button of this label and a real Enter on it (the popup spends only trusted clicks)"""
    driver.execute_script(f"document.documentElement.removeAttribute('{focus_attribute}')")

    for _ in range(MAX_TABS):
        ActionChains(driver).send_keys(Keys.TAB).perform()
        focused = driver.execute_script(f"return document.documentElement.getAttribute('{focus_attribute}')")

        if focused is not None and focused.startswith(label if isinstance(label, str) else tuple(label)):
            ActionChains(driver).send_keys(Keys.ENTER).perform()
            return

    raise AssertionError(f"no button '{label}' was reached with the Tab key, last focus {focused!r}")


def popup_state(driver):
    return attribute(driver, POPUP_ATTR)


def open_popup(driver, suite, tab_id=None, dark=None):
    query = f"?tab={tab_id}" if tab_id is not None else ""

    if dark is not None:
        query += ("&" if query else "?") + f"dark={'1' if dark else '0'}"

    driver.get(suite.page("pages/popup.html") + query)
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.documentElement.getAttribute('{POPUP_ATTR}')"))

    return popup_state(driver)


def watch_tab(suite):
    """The id of the tab that holds the fixture watch page, found from an extension page; the popup opens in a new tab"""
    driver = suite.driver
    driver.switch_to.new_window("tab")
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))
    tabs = driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        api.tabs.query({}).then((tabs) => done(tabs.map((tab) => [tab.id, tab.url])), (error) => done(String(error)));
        """
    )

    for tab_id, url in tabs:
        if isinstance(url, str) and url.startswith(suite.fixture_base) and "watch" in url:
            return tab_id

    raise AssertionError(f"no watch tab among {tabs}")


def blocks(state):
    return {block["name"].removeprefix("block-"): block for block in state["blocks"]}


def wait_popup(driver, predicate, timeout=10):
    def check(d):
        state = popup_state(d) or {}

        return state if predicate(state) else False

    try:
        return WebDriverWait(driver, timeout).until(check)
    except TimeoutException:
        raise AssertionError(f"the popup never drew the wanted state: {popup_state(driver)}") from None


def test_the_popup_of_a_tab_that_is_not_a_video_says_so(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    state = open_popup(driver, suite)

    assert state["kind"] == "no-video"
    assert state["note"] == NO_VIDEO
    assert state["summarize"] is None, "nothing to summarize, so no Summarize button"
    assert state["settings"] == "Settings"
    assert state["report"] is None, "a page that was not asked has no diagnostics"
    assert backend_calls(suite) == []


def test_the_popup_shows_the_summary_the_page_already_made(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    allow_youtube(suite)
    summarize_on_the_page(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    open_popup(driver, suite, watch_tab(suite))

    # The popup paints once when it opens and again per block as the cache read lands (the two reads race): wait for
    # the paint that holds both summaries, the state this test asserts
    def both_summaries(drawn):
        held = blocks(drawn) if drawn.get("blocks") else {}

        return bool((held.get("long") or {}).get("text")) and bool((held.get("short") or {}).get("lead"))

    state = wait_popup(driver, lambda drawn: drawn.get("kind") == "video" and both_summaries(drawn))
    drawn = blocks(state)

    assert state["kind"] == "video"
    assert state["summarize"] == "Summarize"
    assert drawn["long"]["text"], "the summary the session holds shows by itself"
    assert drawn["long"]["heading"] == "Summary"
    assert "Source:" in (drawn["long"]["source"] or "")
    assert drawn["short"]["lead"].startswith("→"), "the glance shows too"
    assert state["report"], "the diagnostics of the page are in the footer"
    assert backend_calls(suite) == [], "a summary the session holds is read from the cache, not asked of the server"


def test_the_popup_asks_the_blocks_the_session_does_not_hold(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    allow_youtube(suite)
    summarize_on_the_page(suite)
    tab_id = watch_tab(suite)
    in_page(driver, "api.storage.session.clear().then(() => done(true), (error) => done(String(error)));")
    mock_call(suite, "/__mock/requests?clear=1")

    open_popup(driver, suite, tab_id)
    state = wait_popup(driver, lambda drawn: drawn.get("kind") == "video" and drawn.get("report"))
    time.sleep(0.5)

    assert state["kind"] == "video"
    assert state["hint"] == IDLE, "nothing is held, so the idle hint stays"
    assert backend_calls(suite) == [], "an empty popup asks nothing until Summarize is pressed"

    press(driver, "Summarize", POPUP_FOCUS)
    state = wait_popup(driver, lambda drawn: drawn.get("blocks") and all((block["text"] or block["lead"]) for block in drawn["blocks"]))

    assert len(summary_requests(suite)) == 2, "both blocks are asked once"
    assert blocks(state)["long"]["text"]
    assert state["report"], "the diagnostics of the page are still in the footer"


def test_the_popup_says_when_youtube_is_not_allowed(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    tab_id = watch_tab(suite)
    in_page(driver, "api.permissions.remove({origins: arguments[0]}).then(() => done(true), (error) => done(String(error)));", YOUTUBE_PATTERNS)
    mock_call(suite, "/__mock/requests?clear=1")

    state = open_popup(driver, suite, tab_id)

    assert state["kind"] == "no-permission"
    assert state["note"] == NO_PERMISSION
    assert state["actions"] == ["Allow on YouTube"], "the plan's button: a click that grants both"
    assert state["summarize"] is None
    assert backend_calls(suite) == []

    press(driver, "Allow on YouTube", POPUP_FOCUS)
    wait_popup(driver, lambda drawn: drawn.get("kind") == "video")

    assert backend_calls(suite) == [], "granting the permission asks nothing of the server"


def test_the_footer_of_the_popup_reaches_the_settings_page(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    before = set(driver.window_handles)

    open_popup(driver, suite)
    press(driver, "Settings", POPUP_FOCUS)
    WebDriverWait(driver, 10).until(lambda d: set(d.window_handles) - before)
    opened = set(driver.window_handles) - before
    driver.switch_to.window(opened.pop())
    WebDriverWait(driver, 10).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))

    assert text(driver, "h1") == "u·tubot"


def test_the_popup_uploads_the_watched_page_captions_before_summarizing(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    allow_youtube(suite)
    mock_call(suite, "/__mock/set?mode=auto_transcribe&delay=0")
    mock_call(suite, "/__mock/client-captions?clear=1")
    mock_call(suite, "/__mock/requests?clear=1")

    driver.get(suite.fixture("watch?v=fixturecapt&captions=tr"))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    driver.execute_script("document.activeElement.blur()")
    tab_id = watch_tab(suite)

    state = open_popup(driver, suite, tab_id)
    state = wait_popup(driver, lambda drawn: drawn.get("kind") == "video" and drawn.get("report"))
    time.sleep(0.5)
    assert state["hint"] == IDLE, "nothing is held, so the idle hint stays"

    press(driver, "Summarize", POPUP_FOCUS)
    state = wait_popup(driver, lambda drawn: drawn.get("blocks") and all((block["text"] or block["lead"]) for block in drawn["blocks"]))

    entries = requests_of(suite)
    uploads = [entry for entry in entries if entry["path"].endswith("/captions/client")]
    assert len(uploads) == 1, entries
    assert uploads[0]["method"] == "POST"
    assert uploads[0]["path"] == "/v1/videos/fixturecapt/captions/client"
    upload_at = next(i for i, entry in enumerate(entries) if entry["path"].endswith("/captions/client"))
    first_summary_at = next(i for i, entry in enumerate(entries) if entry["path"].endswith("/summary"))
    assert upload_at < first_summary_at, "the popup uploads the page's captions before the summary request"
    assert [entry for entry in entries if entry["path"].endswith("/transcribe")] == []

    stored = mock_call(suite, "/__mock/client-captions?video=fixturecapt")["upload"]
    assert stored is not None
    track = stored["tracks"][0]
    assert track["lang"] == "tr"
    assert track["kind"] == "manual"
    assert track["original"] is True
    assert "Merhaba dünya" in track["body"]
    assert blocks(state)["long"]["text"]
    mock_call(suite, "/__mock/client-captions?clear=1")
