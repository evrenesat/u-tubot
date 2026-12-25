"""The ways the connection and the video itself can fail, walked as the viewer walks them: rows 1 to 8 are the eight
ways the connection can fail (step e12, the devlog entry of preview 0.0.13), rows 9 to 15 are the video's own states
and the panel's own places (checkpoint s04, step e10). Each row stages one state on the mock backend, opens the
fixture watch page from a paired or unpaired profile, presses Summarize with a real Tab and Enter, and asserts the
exact line the panel shows, the one action it offers, and what the request log says did not happen. The mock backend
and the fixture are on loopback behind the refusing proxy; no test contacts YouTube.
"""

import json
import re
import time
import urllib.parse
import urllib.request

import pytest
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

from conftest import reload_extension
from test_summary import drawn, start_recording

HOST = "utubot-host"
PAGE = "watch?v=fixturelive"
LIVE_ATTR = "data-utubot-live"
FOCUS_ATTR = "data-utubot-focus"
OPTIONAL_ORIGINS = ["http://127.0.0.2/*", "http://127.0.0.3/*"]
MAX_TABS = 20
DEAD_BACKEND = "http://127.0.0.2:1"
SETTLE_S = 1.5
COUNTDOWN = re.compile(r"^The server is limiting requests\. Retrying in [1-5] s$")
# The timeout row's own ceiling, stored for the summary request only (router.js TEST_TIMEOUT_KEY): the hold is longer
# than it, so the request ends in a timeout in the run, and no other request of any other test is cut short.
TEST_TIMEOUT_KEY = "utubot.testTimeoutMs"
TEST_TIMEOUT_MS = 2500


def mock_call(suite, path):
    with urllib.request.urlopen(suite.backend_base + path, timeout=5) as response:
        return json.loads(response.read().decode())


def requests_of(suite):
    return mock_call(suite, "/__mock/requests")["requests"]


def summary_requests(suite):
    return [entry for entry in requests_of(suite) if entry["path"].endswith("/summary")]


def reached_the_server(suite):
    return [entry for entry in requests_of(suite) if entry["path"].startswith("/v1/")]


def background(driver, suite, script, *arguments):
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))
    return driver.execute_async_script(
        "const done = arguments[arguments.length - 1]; const api = globalThis.browser ?? globalThis.chrome;" + script, *arguments
    )


def send(suite, kind, payload):
    background(
        suite.driver,
        suite,
        "api.runtime.sendMessage({type: arguments[0], payload: arguments[1]}).then(() => done(true), (e) => done(String(e)));",
        kind,
        payload,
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
    mock_call(suite, "/__mock/status?status=0")
    wipe(suite.driver, suite)
    mock_call(suite, "/__mock/requests?clear=1")
    yield
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/hold?path=&seconds=0")
    mock_call(suite, "/__mock/status?status=0")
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


def stage(suite, status, **extra):
    """One failure the mock backend answers the next matching requests with"""
    query = urllib.parse.urlencode({"status": status, **extra})

    return mock_call(suite, "/__mock/status?" + query)


def asked(suite):
    """What the server was asked: a blocked call leaves only the browser's own preflight behind, and that is no call"""
    return [f"{entry['method']} {entry['path']}" for entry in reached_the_server(suite) if entry["method"] != "OPTIONS"]


def asks_nothing(suite):
    assert asked(suite) == [], f"the server was asked at all: {asked(suite)}"


def asks_once_and_stays(suite, count):
    """The failure is answered once: no further request follows it on its own"""
    assert len(summary_requests(suite)) == count, "the two blocks did not each ask once"
    time.sleep(SETTLE_S)
    assert len(summary_requests(suite)) == count, "a request followed the failure on its own"


def paired(suite):
    set_up_and_pair(suite)


def refused(suite):
    paired(suite)
    stage(suite, 403, count=2)


def unreachable(suite):
    paired(suite)
    send(suite, "backend.set", {"url": DEAD_BACKEND})
    send(suite, "token.set", {"token": "utb_x"})


def timeout(suite):
    paired(suite)
    background(
        suite.driver,
        suite,
        "api.storage.session.set({[arguments[0]]: arguments[1]}).then(() => done(true), (e) => done(String(e)));",
        TEST_TIMEOUT_KEY,
        TEST_TIMEOUT_MS,
    )
    mock_call(suite, "/__mock/hold?path=/v1/videos/fixturelive/summary&seconds=6")


def server(suite):
    paired(suite)
    stage(suite, 500, count=2)


def rate_limited(suite):
    paired(suite)
    # 5 s is clearly longer than the settle window of asks_once_and_stays, so the row reads its count and its line
    # before the countdown's re-ask can land
    stage(suite, 429, retry_after=5, count=4)


def no_permission(suite):
    paired(suite)
    background(suite.driver, suite, "api.permissions.remove({origins: arguments[0]}).then(() => done(true), (e) => done(String(e)));", OPTIONAL_ORIGINS[:1])


def not_configured(suite):
    pass


def not_paired(suite):
    send(suite, "backend.set", {"url": suite.backend_base})


ROWS = [
    {
        "id": "1-no-setup",
        "prepare": not_configured,
        "line": "Import your server's setup first",
        "actions": ["Open settings"],
        "quiet": asks_nothing,
    },
    {
        "id": "2-no-pairing",
        "prepare": not_paired,
        "line": "Pair with your server first",
        "actions": ["Open settings"],
        "quiet": asks_nothing,
    },
    {
        "id": "3-refused",
        "prepare": refused,
        "line": "Your server refused this browser. Pair again.",
        "actions": ["Open settings"],
        "quiet": lambda suite: asks_once_and_stays(suite, 2),
    },
    {
        "id": "4-unreachable",
        "prepare": unreachable,
        "line": "can't connect to the server",
        "actions": ["Retry"],
        "quiet": asks_nothing,
    },
    {
        "id": "5-timeout",
        "prepare": timeout,
        "line": "the server did not answer in time",
        "actions": ["Retry"],
        "quiet": lambda suite: asks_once_and_stays(suite, 2),
    },
    {
        "id": "6-server-error",
        "prepare": server,
        "line": "the server answered with an error",
        "actions": ["Retry"],
        "quiet": lambda suite: asks_once_and_stays(suite, 2),
    },
    {
        "id": "7-rate-limited",
        "prepare": rate_limited,
        "line": COUNTDOWN,
        "actions": [],
        "quiet": lambda suite: asks_once_and_stays(suite, 2),
        "after": lambda suite: ends_in_retry(suite),
    },
    {
        "id": "8-no-permission",
        "prepare": no_permission,
        "line": "Allow access to your server in the settings",
        "actions": ["Open settings"],
        "quiet": asks_nothing,
    },
]


def ends_in_retry(suite):
    """The rate limit is asked once more after the wait, and a second 429 leaves the viewer the Retry button only"""
    driver = suite.driver
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"] == "The server is limiting requests.", timeout=15)

    assert [a["label"] for a in state["actions"]] == ["Retry"], json.dumps(state)
    assert len(summary_requests(suite)) == 4, "each block asked exactly once after the wait"
    time.sleep(SETTLE_S)
    assert len(summary_requests(suite)) == 4, "a request followed the second 429 on its own"


def wait_settled(driver, timeout=10):
    """The panel at rest: the long block says its line and neither block is still working, so the action row is drawn"""
    return wait_live(driver, lambda s: s["long"] and s["long"]["words"] and not (s["state"] or {}).get("working"), timeout)


@pytest.mark.parametrize("row", ROWS, ids=[row["id"] for row in ROWS])
def test_every_way_the_connection_can_fail_says_its_line(suite, row):
    driver = suite.driver
    row["prepare"](suite)
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    press(suite, "Summarize")
    state = wait_settled(driver)
    words = state["long"]["words"]

    if isinstance(row["line"], re.Pattern):
        assert row["line"].match(words), words
    else:
        assert words == row["line"], words

    assert [a["label"] for a in state["actions"]] == row["actions"], json.dumps(state)
    assert state["short"] is None, "the same line is not said twice"
    row["quiet"](suite)

    if row.get("after"):
        row["after"](suite)


# ---- rows 9 to 15: the video's own states and the panel's own places (checkpoint s04) ----

NO_CAPTIONS_MESSAGE = "No captions are available for this video."
UPDATED_LINE = "u·tubot was updated: reload this page"
# The page console's own record: an error the orphaned content script lets escape lands here
ERROR_HOOK = """
    window.__utubotErrors = [];
    window.addEventListener("error", (event) => window.__utubotErrors.push(String(event.message ?? "error")));
    window.addEventListener("unhandledrejection", (event) => window.__utubotErrors.push(String(event.reason)));
"""


def no_captions_unavailable(suite):
    paired(suite)
    mock_call(suite, "/__mock/set?mode=needs_transcript&can_transcribe=0&message=" + urllib.parse.quote(NO_CAPTIONS_MESSAGE))


def failed_job(suite):
    paired(suite)
    mock_call(suite, "/__mock/set?mode=failed")


def slow_server(suite):
    paired(suite)
    mock_call(suite, "/__mock/set?mode=ready&delay=4")


def navigation_mid_request(suite):
    paired(suite)
    mock_call(suite, "/__mock/hold?path=/v1/videos/fixturelive/summary&seconds=5")


def walk_slow(suite):
    """A slow server: the working line shows while the request is up, then the summary arrives"""
    driver = suite.driver
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    press(suite, "Summarize")
    working = wait_live(driver, lambda s: (s["state"] or {}).get("working"), timeout=8)

    assert working["state"]["text"] == "Summarizing…", working["state"]

    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and s["short"] and s["short"]["lead"], timeout=15)
    assert state["short"]["lead"].startswith("→")
    assert len(summary_requests(suite)) == 2, "each block asked once"


def walk_navigation(suite):
    """The viewer navigates while the request is up: the second video's page keeps its idle line, and nothing of the
    first video is drawn when the held requests finally land"""
    driver = suite.driver
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    start_recording(driver)
    press(suite, "Summarize")
    wait_live(driver, lambda s: (s["state"] or {}).get("working"), timeout=8)

    driver.execute_script("window.fixtureNavigate()")
    WebDriverWait(driver, 5).until(lambda d: "secondvideo" in d.current_url)
    state = wait_live(driver, lambda s: s["hint"] is not None)
    marker = len(drawn(driver))

    time.sleep(6)

    assert live(driver)["hint"] is not None, "the page of the second video still shows its idle line"
    later = [json.loads(entry) for entry in drawn(driver)[marker:] if entry]
    assert all(entry["short"] is None and entry["long"] is None for entry in later), "nothing of the first video was drawn"
    assert len(summary_requests(suite)) == 2, "no request followed the navigation"


def walk_reloaded(suite):
    """The extension is reloaded while the page is open: the panel stays and says the updated line with its Reload
    button, and no error reaches the page console; the Reload button reloads the page and the panel comes back.
    Firefox keeps a page's content script connected across the reload of its temporary add-on, so the gone-context
    state is spent through the test build's orphan switch (see `main.js`), after the real reload."""
    driver = suite.driver
    open_watch(suite)
    driver.execute_script(ERROR_HOOK)
    reload_extension(suite)
    driver.execute_script("document.documentElement.setAttribute('data-utubot-orphan', '1')")

    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"] == UPDATED_LINE, timeout=15)
    assert [a["label"] for a in state["actions"]] == ["Reload this page"], json.dumps(state)
    assert driver.execute_script(f"return !!document.querySelector('{HOST}')"), "the panel stays on the page"
    assert driver.execute_script("return window.__utubotErrors") == [], "an error reached the page console"

    press(suite, "Reload this page")
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))


def walk_panel_place(suite):
    """The panel's place is missing (?bare=1): the fixed box shows after the wait and the summary works in it. Then
    the page removes the panel while its request is up: the panel comes back and shows the request's result"""
    driver = suite.driver

    driver.get(suite.fixture("watch?v=secondvideo&bare=1"))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script("return !!document.getElementById('utubot-fallback-anchor')"))
    assert driver.execute_script(f"return document.querySelector('{HOST}').parentNode.id") == "utubot-fallback-anchor"
    assert driver.execute_script(f"return getComputedStyle(document.querySelector('{HOST}').parentNode).position") == "fixed"
    wait_live(driver, lambda s: s["hint"] is not None)

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"], timeout=15)
    assert state["long"]["text"], "the fixed box works: the summary shows in it"

    mock_call(suite, "/__mock/requests?clear=1")
    mock_call(suite, "/__mock/hold?path=/v1/videos/fixturelive/summary&seconds=4")
    driver.get(suite.fixture(PAGE))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    wait_live(driver, lambda s: s["hint"] is not None)
    press(suite, "Summarize")
    wait_live(driver, lambda s: (s["state"] or {}).get("working"), timeout=8)

    driver.execute_script(f"document.querySelector('{HOST}').remove()")
    WebDriverWait(driver, 5).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))

    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"], timeout=10)
    assert state["long"]["text"], "the panel came back with the request's result"


VIDEO_ROWS = [
    {
        "id": "9-no-captions-no-transcription",
        "prepare": no_captions_unavailable,
        "line": NO_CAPTIONS_MESSAGE,
        "actions": [],
        "quiet": lambda suite: asks_once_and_stays(suite, 2),
    },
    {
        "id": "11-summary-job-failed",
        "prepare": failed_job,
        "line": "Failed: the language model request failed, try again later",
        "actions": ["Retry"],
        "quiet": lambda suite: asks_once_and_stays(suite, 2),
    },
    {"id": "12-slow", "prepare": slow_server, "walk": walk_slow},
    {"id": "13-navigation-mid-request", "prepare": navigation_mid_request, "walk": walk_navigation},
    {"id": "14-extension-reloaded", "prepare": paired, "walk": walk_reloaded},
    {"id": "15-panel-place-missing-and-removed", "prepare": paired, "walk": walk_panel_place},
]


@pytest.mark.parametrize("row", VIDEO_ROWS, ids=[row["id"] for row in VIDEO_ROWS])
def test_the_video_s_own_states_are_walked_too(suite, row):
    row["prepare"](suite)

    if row.get("walk"):
        row["walk"](suite)
        return

    driver = suite.driver
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    press(suite, "Summarize")
    state = wait_settled(driver)

    assert state["long"]["words"] == row["line"], state["long"]["words"]
    assert [a["label"] for a in state["actions"]] == row["actions"], json.dumps(state)
    assert state["short"] is None, "the same line is not said twice"
    row["quiet"](suite)