"""The eight ways the connection can fail, walked as the viewer walks them (step e12, the eight rows of the devlog
entry of preview 0.0.13): each row stages one failure on the mock backend, opens the fixture watch page from a paired
or unpaired profile, presses Summarize with a real Tab and Enter, and asserts the exact line the panel shows, the one
action it offers, and what the request log says did not happen. The mock backend and the fixture are on loopback
behind the refusing proxy; no test contacts YouTube.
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