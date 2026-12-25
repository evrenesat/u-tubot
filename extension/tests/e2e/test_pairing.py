"""The settings page's pairing and its connection test, and Advanced by hand, against the mock backend on loopback.
No test contacts YouTube or any other service; the permission prompts are answered by the auto-grant preference of
user.js, so a request after an await is still refused by Firefox.
"""

import json
import urllib.parse
import urllib.request

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

OPTIONAL_ORIGINS = ["http://127.0.0.2/*", "http://127.0.0.3/*", "https://www.youtube.com/*", "https://m.youtube.com/*"]
CONNECTED = "Connected: backend"
REFUSED = "Your server refused this browser. Pair again."


def mock_call(suite, path):
    with urllib.request.urlopen(suite.backend_base + path, timeout=5) as response:
        return json.loads(response.read().decode())


def stage(suite, status, **extra):
    """One failure the mock backend answers the next matching requests with"""
    return mock_call(suite, "/__mock/status?" + urllib.parse.urlencode({"status": status, **extra}))


def in_page(driver, script, *arguments):
    """One call into the extension API from the extension page that is open now"""
    return driver.execute_async_script(
        "const done = arguments[arguments.length - 1]; const api = globalThis.browser ?? globalThis.chrome;" + script, *arguments
    )


def open_options(suite):
    driver = suite.driver
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))

    return driver


def wipe(suite):
    open_options(suite)
    in_page(
        suite.driver,
        """
        Promise.all([api.storage.local.clear(), api.storage.session.clear(), api.permissions.remove({origins: arguments[0]})])
          .then(() => done(true), (error) => done(String(error)));
        """,
        OPTIONAL_ORIGINS,
    )


@pytest.fixture(autouse=True)
def clean(suite):
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/status?status=0")
    wipe(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    yield
    mock_call(suite, "/__mock/status?status=0")
    wipe(suite)


def text(driver, selector):
    return driver.execute_script("return document.querySelector(arguments[0])?.textContent ?? ''", selector)


def value_of(driver, selector):
    return driver.execute_script("return document.querySelector(arguments[0]).value", selector)


def wait_text(driver, selector, wanted, timeout=10):
    WebDriverWait(driver, timeout).until(lambda d: wanted in text(d, selector))


def click(driver, selector):
    WebDriverWait(driver, 10).until(lambda d: d.find_element(By.CSS_SELECTOR, selector)).click()


def fill(driver, selector, value):
    field = WebDriverWait(driver, 10).until(lambda d: d.find_element(By.CSS_SELECTOR, selector))
    field.clear()
    field.send_keys(value)


def contains(driver, origins):
    return in_page(driver, "api.permissions.contains({origins: arguments[0]}).then((granted) => done(granted))", origins)


def stored(driver, *keys):
    values = in_page(driver, """
        api.storage.local.get(arguments[0]).then(
          (values) => done(values),
          (error) => done({error: String(error)}),
        );
        """, list(keys) or ["utubot.backend", "utubot.token", "utubot.user"])
    assert not isinstance(values, dict) or "error" not in values, values

    return values


def set_up(suite):
    """The viewer's own path to a configured page: Import setup with the server address"""
    driver = suite.driver
    open_options(suite)
    fill(driver, ".server-address", f"127.0.0.2:{suite.port}")
    click(driver, ".import-button")
    wait_text(driver, ".applied-address", suite.backend_base)


def pair(suite, code="123456"):
    driver = suite.driver
    fill(driver, ".pair-code", code)
    click(driver, ".pair-button")


def open_advanced(suite):
    """Advanced is closed by default: the viewer opens it with its own summary"""
    click(suite.driver, ".advanced-summary")
    WebDriverWait(suite.driver, 10).until(lambda d: d.execute_script("return document.querySelector('.advanced').open"))


def test_pairing_ends_in_the_connection_test_with_the_backend_and_the_user(suite):
    set_up(suite)
    pair(suite)

    wait_text(suite.driver, ".pair-status", "Paired as emu")
    wait_text(suite.driver, ".pair-status", CONNECTED)
    assert text(suite.driver, ".pair-status") == f"Paired as emu. {CONNECTED} {suite.backend_base}, user emu"
    assert stored(suite.driver, "utubot.user")["utubot.user"] == "emu"


def test_a_wrong_code_is_worded_as_the_tv_words_it(suite):
    set_up(suite)
    stage(suite, 403, count=1, path="/v1/pair")
    pair(suite)

    wait_text(suite.driver, ".pair-status", "Pairing failed: the code is wrong, used or expired")
    assert stored(suite.driver, "utubot.token").get("utubot.token") in ("", None), "no token was stored"


def test_a_lockout_shows_the_wait_the_server_named(suite):
    set_up(suite)
    stage(suite, 429, retry_after=30, count=1, path="/v1/pair")
    pair(suite)

    wait_text(suite.driver, ".pair-status", "Pairing failed: the server is limiting requests, try again in 30 s")


def test_a_pairing_whose_connection_test_failed_says_so_around_the_user(suite):
    set_up(suite)
    stage(suite, 401, count=1, path="/v1/me")
    pair(suite)

    wait_text(suite.driver, ".pair-status", "Paired as emu, but the connection test failed")
    assert text(suite.driver, ".pair-status") == f"Paired as emu, but the connection test failed: {REFUSED}"


def test_advanced_saving_another_address_grants_it_and_releases_the_old_one(suite):
    set_up(suite)
    open_advanced(suite)
    fill(suite.driver, ".advanced-address", suite.second_base)
    click(suite.driver, ".advanced-save")

    WebDriverWait(suite.driver, 10).until(lambda d: stored(d, "utubot.backend").get("utubot.backend") == suite.second_base)
    assert contains(suite.driver, ["http://127.0.0.3/*"]) is True
    assert contains(suite.driver, ["http://127.0.0.2/*"]) is False
    assert value_of(suite.driver, ".advanced-address") == suite.second_base


def test_a_public_http_address_is_refused_in_advanced_without_a_request(suite):
    set_up(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    open_advanced(suite)
    fill(suite.driver, ".advanced-address", "http://example.com")
    click(suite.driver, ".advanced-save")

    wait_text(suite.driver, ".advanced-status", "http is allowed for private addresses only: http://example.com/")
    assert contains(suite.driver, ["http://example.com/*"]) is False
    assert stored(suite.driver, "utubot.backend")["utubot.backend"] == suite.backend_base
    assert mock_call(suite, "/__mock/requests")["requests"] == []


def test_clearing_the_address_removes_its_permission_the_token_and_the_address(suite):
    set_up(suite)
    pair(suite)
    wait_text(suite.driver, ".pair-status", CONNECTED)
    open_advanced(suite)
    assert value_of(suite.driver, ".token-input") == ""

    click(suite.driver, ".advanced-clear")

    WebDriverWait(suite.driver, 10).until(lambda d: stored(d, "utubot.backend").get("utubot.backend") == "")
    assert stored(suite.driver, "utubot.token")["utubot.token"] == ""
    assert contains(suite.driver, ["http://127.0.0.2/*"]) is False
    assert value_of(suite.driver, ".advanced-address") == ""
    wait_text(suite.driver, ".token-status", "Not set")


def test_the_token_field_never_shows_the_stored_token(suite):
    set_up(suite)
    pair(suite)
    wait_text(suite.driver, ".pair-status", CONNECTED)
    open_advanced(suite)
    driver = suite.driver

    assert value_of(driver, ".token-input") == ""
    wait_text(driver, ".token-status", "a token is stored")
    assert "utb_emulator" not in driver.execute_script("return document.documentElement.outerHTML")

    fill(driver, ".token-input", "a-token-of-my-own")
    click(driver, ".token-save")
    WebDriverWait(driver, 10).until(lambda d: stored(d, "utubot.token").get("utubot.token") == "a-token-of-my-own")
    assert value_of(driver, ".token-input") == ""

    click(driver, ".token-clear")
    WebDriverWait(driver, 10).until(lambda d: stored(d, "utubot.token").get("utubot.token") == "")
    wait_text(driver, ".token-status", "Not set")
