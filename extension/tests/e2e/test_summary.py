"""Summarize on demand on the watch fixture, from an empty profile: Import setup, Pair with code, open the page, nothing
is asked until Summarize, both summaries show, a summary the session already holds shows by itself when the page opens
(and a summary made in another tab shows when the tab becomes visible), a fast answer never flashes the working
indicator, an answer for the video the viewer left is never drawn, and the honest failures (no server set up, no
captions, no answer from the server). The mock backend and the fixture are on loopback behind the refusing proxy; no
test contacts YouTube.
"""

import json
import time
import urllib.parse
import urllib.request

import pytest
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

HOST = "utubot-host"
PAGE = "watch?v=fixturelive"
LIVE_ATTR = "data-utubot-live"
FOCUS_ATTR = "data-utubot-focus"
OPTIONAL_ORIGINS = ["http://127.0.0.2/*", "http://127.0.0.3/*"]
MAX_TABS = 20


def mock_call(suite, path):
    with urllib.request.urlopen(suite.backend_base + path, timeout=5) as response:
        return json.loads(response.read().decode())


def requests_of(suite):
    return mock_call(suite, "/__mock/requests")["requests"]


def summary_requests(suite):
    return [entry for entry in requests_of(suite) if entry["path"].endswith("/summary")]


def background(driver, suite, script, *arguments):
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))
    return driver.execute_async_script(
        "const done = arguments[arguments.length - 1]; const api = globalThis.browser ?? globalThis.chrome;" + script, *arguments
    )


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


def wait_text(driver, selector, wanted, timeout=10):
    WebDriverWait(driver, timeout).until(lambda d: wanted in text(d, selector))


def set_up_and_pair(suite):
    """The viewer's own path: Import setup with the server address, then Pair with the 6-digit code"""
    driver = suite.driver
    driver.get(suite.page("pages/options.html"))
    field = WebDriverWait(driver, 10).until(lambda d: d.find_element(By.CSS_SELECTOR, ".server-address"))
    field.send_keys(f"127.0.0.2:{suite.port}")
    driver.find_element(By.CSS_SELECTOR, ".import-button").click()
    wait_text(driver, ".applied-address", suite.backend_base)
    driver.find_element(By.CSS_SELECTOR, ".pair-code").send_keys("123456")
    driver.find_element(By.CSS_SELECTOR, ".pair-button").click()
    wait_text(driver, ".pair-status", "Paired as emu")
    wait_text(driver, ".pair-status", "Connected")


def live(driver):
    said = driver.execute_script(f"return document.documentElement.getAttribute('{LIVE_ATTR}')")

    return json.loads(said) if said else None


def wait_live(driver, predicate, timeout=10):
    def check(d):
        state = live(d)

        return state if state and predicate(state) else False

    return WebDriverWait(driver, timeout).until(check)


def open_watch(suite, query=""):
    driver = suite.driver
    driver.get(suite.fixture(PAGE + query))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    driver.execute_script("document.activeElement.blur()")

    # The idle hint, or — when the session already holds a summary — the text that shows by itself
    return wait_live(driver, lambda state: state.get("hint") is not None or (state.get("long") or {}).get("text"))


def press(suite, label):
    """A real Tab to the button of this label and a real Enter on it (the panel spends only trusted clicks)"""
    driver = suite.driver
    driver.execute_script(f"document.documentElement.removeAttribute('{FOCUS_ATTR}')")

    for _ in range(MAX_TABS):
        ActionChains(driver).send_keys(Keys.TAB).perform()
        focused = driver.execute_script(f"return document.documentElement.getAttribute('{FOCUS_ATTR}')")

        if focused is not None and focused.startswith(label if isinstance(label, str) else tuple(label)):
            ActionChains(driver).send_keys(Keys.ENTER).perform()
            return

    raise AssertionError(f"no button '{label}' was reached with the Tab key, last focus {focused!r}")


def start_recording(driver):
    """What the panel drew, in order, as the page sees it: the attribute the hook publishes on every draw"""
    driver.execute_script(
        f"""
        window.__drawn = [];
        new MutationObserver(() => window.__drawn.push(document.documentElement.getAttribute('{LIVE_ATTR}')))
          .observe(document.documentElement, {{attributes: true, attributeFilter: ['{LIVE_ATTR}']}});
        """
    )


def drawn(driver):
    return driver.execute_script("return window.__drawn || []")


def test_opening_a_watch_page_asks_nothing_and_summarize_shows_both_summaries(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    idle = open_watch(suite)

    assert "Summarize" in idle["hint"]
    time.sleep(1)
    assert [entry for entry in requests_of(suite) if entry["path"].startswith("/v1/")] == [], "no backend call before the click"

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"] and s["short"]["lead"])

    assert state["short"]["lead"].startswith("→ Yes")
    assert state["long"]["heading"] == "Summary"
    assert [p["label"] for p in state["long"]["prompts"]][:1], "the prompt list is drawn"
    assert any(p["selected"] for p in state["long"]["prompts"])
    assert "Source:" in state["long"]["source"]

    asked = summary_requests(suite)
    by_prompt = {urllib.parse.parse_qs(entry["query"])["prompt"][0]: urllib.parse.parse_qs(entry["query"]) for entry in asked}

    assert len(asked) == 2, asked
    assert "panel" in by_prompt and len(by_prompt) == 2
    assert all(query["title"] == ["Live fixture: a stand-in watch page"] or query["title"] for query in by_prompt.values())
    assert all(query["channel"] for query in by_prompt.values())
    assert all(entry["authorization"] is True for entry in asked)


def test_opening_the_panel_with_the_arrow_asks_nothing_until_summarize_is_pressed(suite):
    """Tab reaches Summarize first, then the arrow: the arrow only opens and closes the panel."""
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    for turn in range(3):
        if turn:
            open_watch(suite)

        press(suite, ("\u25b8", "\u25be"))
        time.sleep(0.5)

    assert [entry for entry in requests_of(suite) if entry["path"].startswith("/v1/")] == []

    open_watch(suite)
    press(suite, "Summarize")
    wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])

    assert len(summary_requests(suite)) == 2


def test_a_second_visit_shows_the_cached_summaries_with_no_new_summary_request(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    press(suite, "Summarize")
    wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])
    mock_call(suite, "/__mock/requests?clear=1")

    # The page opens: the cache shows the summaries by itself, with no request at all
    open_watch(suite)
    state = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])

    assert state["long"]["text"]
    assert len(summary_requests(suite)) == 0, [(e["path"], e["query"]) for e in requests_of(suite)]

    # A later Summarize asks only the blocks that are not ready: both are, so nothing new is asked
    press(suite, "Summarize")
    time.sleep(1)
    assert len(summary_requests(suite)) == 0


def test_a_cached_summary_shows_by_itself_when_the_page_opens(suite):
    """The bar starts collapsed; a summary the session already holds opens it and shows, with no backend call at all"""
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    press(suite, "Summarize")
    wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])
    mock_call(suite, "/__mock/requests?clear=1")

    driver.execute_script("sessionStorage.removeItem('utubot.host.collapsed')")
    driver.get(suite.fixture(PAGE))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    state = wait_live(driver, lambda s: (s.get("hint") is not None) or (s.get("long") or {}).get("text"))
    state = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])

    assert state["long"]["text"]
    assert state["long"]["prompts"] == [], "the prompt list is not asked; the row appears on the first Summarize"
    assert driver.execute_script("return sessionStorage.getItem('utubot.host.collapsed')") == "false", "the panel opened by itself"
    assert [entry for entry in requests_of(suite) if entry["path"].startswith("/v1/")] == []


def test_a_cached_summary_shows_by_itself_when_the_anchor_arrives_late(suite):
    """The panel anchor is not in the DOM while the cache is read (YouTube rebuilds the watch layout): the summary
    that showed while the host was not mounted still opens the panel, with no backend call at all"""
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    press(suite, "Summarize")
    wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])
    mock_call(suite, "/__mock/requests?clear=1")

    driver.execute_script("sessionStorage.removeItem('utubot.host.collapsed')")
    driver.get(suite.fixture(PAGE + "&late-anchor=1"))
    WebDriverWait(driver, 15).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    state = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])

    assert state["long"]["text"]
    assert driver.execute_script("return sessionStorage.getItem('utubot.host.collapsed')") == "false", "the panel opened by itself"
    assert [entry for entry in requests_of(suite) if entry["path"].startswith("/v1/")] == []


def test_a_summary_made_in_another_tab_shows_when_the_tab_becomes_visible(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    # The second tab: the watch page, idle — opened before any summary exists
    driver.switch_to.new_window("tab")
    second = driver.current_window_handle
    driver.get(suite.fixture(PAGE))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    wait_live(driver, lambda state: state.get("hint") is not None)

    # The first tab: the same video, Summarize
    driver.switch_to.window(driver.window_handles[0])
    open_watch(suite)
    press(suite, "Summarize")
    wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])
    before = len(summary_requests(suite))
    assert before == 2

    # Back to the second tab: it becomes visible and re-reads the cache — no click, no new request
    driver.switch_to.window(second)
    driver.execute_script("document.dispatchEvent(new Event('visibilitychange'))")
    state = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])

    assert state["long"]["text"]
    assert len(summary_requests(suite)) == before, "the summary made in the other tab shows with no new request"

    driver.close()
    driver.switch_to.window(driver.window_handles[0])


def test_a_fast_answer_never_flashes_the_working_indicator(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    start_recording(driver)

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])

    assert state["long"]["text"]
    records = [json.loads(entry) for entry in drawn(driver) if entry]
    assert all(not (record["state"] or {}).get("working") for record in records), "the indicator never showed"


def test_choosing_another_prompt_asks_once_and_the_short_summary_stays(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    press(suite, "Summarize")
    first = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])
    before = len(summary_requests(suite))
    other = [p["label"] for p in first["long"]["prompts"] if not p["selected"]][0]

    press(suite, other)
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and any(p["selected"] and p["label"] == other for p in s["long"]["prompts"]))

    assert len(summary_requests(suite)) == before + 1
    assert any(p["kept"] for p in state["long"]["prompts"])
    assert state["short"]["lead"] == first["short"]["lead"]


def test_the_answer_for_the_video_the_viewer_left_is_never_drawn(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    mock_call(suite, "/__mock/hold?path=/v1/videos/fixturelive/summary&seconds=4")
    start_recording(driver)

    press(suite, "Summarize")
    wait_live(driver, lambda s: s["state"] and s["state"]["working"])
    driver.execute_script("window.fixtureNavigate()")
    WebDriverWait(driver, 5).until(lambda d: "secondvideo" in d.current_url)
    state = wait_live(driver, lambda s: s["hint"] is not None)
    marker = len(drawn(driver))

    time.sleep(6)

    assert live(driver)["hint"] is not None, "the page of the second video still shows its idle line"
    later = [json.loads(entry) for entry in drawn(driver)[marker:]]
    assert all(entry["short"] is None and entry["long"] is None for entry in later), "nothing of the first video was drawn"
    assert state["hint"] is not None


def test_no_server_set_up_says_so_in_one_line_with_a_button_to_the_settings(suite):
    driver = suite.driver
    open_watch(suite)
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and "Import your server's setup first" in (s["long"]["words"] or ""))

    assert state["short"] is None, "the same line is not said twice"
    assert [a["label"] for a in state["actions"]] == ["Open settings"]

    handles = len(driver.window_handles)
    original = driver.current_window_handle
    press(suite, "Open settings")
    WebDriverWait(driver, 10).until(lambda d: len(d.window_handles) > handles)

    for handle in driver.window_handles:
        if handle != original:
            driver.switch_to.window(handle)
            driver.close()

    driver.switch_to.window(original)


def test_a_video_without_captions_shows_the_server_message_and_offers_the_transcription(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=needs_transcript&message=" + urllib.parse.quote("This video has no captions yet."))
    open_watch(suite)
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"])

    assert state["long"]["words"] == "This video has no captions yet."
    assert [a["kind"] for a in state["actions"]] == ["transcribe"]


def test_a_server_that_does_not_answer_says_so_and_offers_retry(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    background(
        driver,
        suite,
        "api.runtime.sendMessage({type: 'backend.set', payload: {url: arguments[0]}}).then(() => done(true), (e) => done(String(e)));",
        "http://127.0.0.2:1",
    )
    background(driver, suite, "api.runtime.sendMessage({type: 'token.set', payload: {token: 'utb_x'}}).then(() => done(true), (e) => done(String(e)));")
    open_watch(suite)
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"])

    assert "can't connect to the server" in state["long"]["words"]
    assert [a["kind"] for a in state["actions"]] == ["retry"]


def test_a_failed_summary_offers_retry_and_retry_shows_the_summary_once_the_server_is_well(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=failed")
    open_watch(suite)
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"])

    assert state["long"]["words"] == "Failed: the language model request failed, try again later"
    assert [a["kind"] for a in state["actions"]] == ["retry"], json.dumps(state)

    mock_call(suite, "/__mock/set?mode=ready")
    press(suite, "Retry")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"])

    assert state["short"]["lead"].startswith("→")


def test_a_video_that_is_unavailable_is_told_in_plain_words_with_retry(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=failed&reason=unavailable")
    open_watch(suite)
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"])

    assert state["long"]["words"] != "unavailable"
    assert "Press Retry" in state["long"]["words"]
    assert [a["kind"] for a in state["actions"]] == ["retry"], json.dumps(state)


def test_the_chosen_prompt_is_kept_after_a_reload(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    open_watch(suite)
    press(suite, "Summarize")
    first = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])
    other = [p["label"] for p in first["long"]["prompts"] if not p["selected"]][0]
    press(suite, other)
    wait_live(driver, lambda s: s["long"] and s["long"]["text"] and any(p["selected"] and p["label"] == other for p in s["long"]["prompts"]))
    mock_call(suite, "/__mock/requests?clear=1")

    # The reload: the kept key is read without a backend call and the kept summary shows from the cache
    open_watch(suite)
    state = wait_live(driver, lambda s: s["short"] and s["long"] and s["long"]["text"])
    assert len(summary_requests(suite)) == 0

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and any(p["selected"] for p in s["long"]["prompts"]))

    assert [p["label"] for p in state["long"]["prompts"] if p["selected"]] == [other]
    assert any(p["kept"] for p in state["long"]["prompts"])
    assert len(summary_requests(suite)) == 0
