"""The options page's Import setup flows and YouTube permission notice, against the mock backend on loopback. No
test contacts YouTube or any other service; the permission prompts are answered by the auto-grant preference of
user.js, so a request after an await is still refused by Firefox.
"""

import json
import urllib.request
from urllib.parse import quote

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

MOCK_ORIGINS = ["http://127.0.0.2/*", "http://127.0.0.3/*"]
YOUTUBE_PATTERNS = ["https://www.youtube.com/*", "https://m.youtube.com/*"]
OPTIONAL_ORIGINS = MOCK_ORIGINS + YOUTUBE_PATTERNS


def mock_call(suite, path):
    with urllib.request.urlopen(suite.backend_base + path, timeout=5) as response:
        return json.loads(response.read().decode())


def open_options(suite):
    driver = suite.driver
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))
    return driver


def reset_state(suite):
    driver = open_options(suite)
    driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        Promise.all([
          api.storage.local.clear(),
          api.permissions.remove({origins: arguments[0]}),
        ]).then(() => done(true), (error) => done({error: String(error)}));
        """,
        OPTIONAL_ORIGINS,
    )


@pytest.fixture(autouse=True)
def clean(suite):
    reset_state(suite)
    mock_call(suite, "/__mock/setup?backend=")
    mock_call(suite, "/__mock/requests?clear=1")
    yield
    reset_state(suite)
    mock_call(suite, "/__mock/setup?backend=")
    mock_call(suite, "/__mock/requests?clear=1")


def contains(driver, origins):
    result = driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        api.permissions.contains({origins: arguments[0]}).then(
          (granted) => done(granted),
          (error) => done({error: String(error)}),
        );
        """,
        origins,
    )
    assert not isinstance(result, dict), result
    return result


def remove(driver, origins):
    result = driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        api.permissions.remove({origins: arguments[0]}).then(
          (removed) => done(removed),
          (error) => done({error: String(error)}),
        );
        """,
        origins,
    )
    assert not isinstance(result, dict), result
    return result


def stored(driver):
    result = driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        api.storage.local.get(["utubot.backend", "utubot.token", "utubot.user"]).then(
          (values) => done(values),
          (error) => done({error: String(error)}),
        );
        """,
    )
    assert not isinstance(result.get("error"), str), result
    return result


def send_message(driver, message):
    result = driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        api.runtime.sendMessage(arguments[0]).then(
          (answer) => done(answer),
          (error) => done({error: String(error)}),
        );
        """,
        message,
    )
    assert not isinstance(result, dict) or "error" not in result, result
    return result


def fill_address(driver, value):
    field = WebDriverWait(driver, 10).until(lambda d: d.find_element(By.CSS_SELECTOR, ".server-address"))
    field.clear()
    field.send_keys(value)


def click(driver, selector):
    element = WebDriverWait(driver, 10).until(lambda d: d.find_element(By.CSS_SELECTOR, selector))
    element.click()


def text(driver, selector):
    return driver.execute_script("return document.querySelector(arguments[0])?.textContent ?? ''", selector)


def wait_visible(driver, selector):
    WebDriverWait(driver, 10).until(
        lambda d: d.execute_script("const el = document.querySelector(arguments[0]); return !!el && !el.hidden", selector)
    )


def wait_hidden(driver, selector):
    WebDriverWait(driver, 10).until(
        lambda d: d.execute_script("const el = document.querySelector(arguments[0]); return !!el && el.hidden", selector)
    )


def wait_text(driver, selector, wanted):
    WebDriverWait(driver, 10).until(lambda d: wanted in text(d, selector))


def paths_of(suite):
    return [entry["path"] for entry in mock_call(suite, "/__mock/requests")["requests"]]


def test_the_import_asks_for_the_origin_then_fetches_and_applies_the_setup(suite):
    driver = suite.driver
    address = f"127.0.0.2:{suite.port}"

    driver.get(suite.backend_base + "/__mock/setup")
    driver.execute_script('document.cookie = "utubot=planted; path=/";')
    mock_call(suite, "/__mock/requests?clear=1")
    open_options(suite)

    assert driver.execute_script(
        "return document.querySelector('label.server-label').htmlFor === document.querySelector('.server-address').id"
    )
    assert contains(driver, ["http://127.0.0.2/*"]) is False

    fill_address(driver, address)
    click(driver, ".import-button")

    wait_visible(driver, ".applied")
    wait_text(driver, ".applied-address", suite.backend_base)
    wait_text(driver, ".next-step", "Pair with code")

    assert contains(driver, ["http://127.0.0.2/*"]) is True
    assert stored(driver).get("utubot.backend") == suite.backend_base
    assert text(driver, ".import-status") == ""
    assert driver.execute_script("return document.querySelector('.allow-access').hidden") is True

    requests = mock_call(suite, "/__mock/requests")["requests"]
    assert paths_of(suite) == ["/setup.json"]
    assert all(entry["method"] != "OPTIONS" for entry in requests)
    assert all(entry["cookie"] is False for entry in requests)
    assert all(entry["authorization"] is False for entry in requests)


def test_a_setup_on_another_origin_is_applied_only_after_allow_access(suite):
    driver = suite.driver
    typed = f"127.0.0.2:{suite.port}"

    mock_call(suite, "/__mock/setup?backend=" + quote(suite.second_base, safe=""))
    mock_call(suite, "/__mock/requests?clear=1")
    open_options(suite)
    fill_address(driver, typed)
    click(driver, ".import-button")

    wait_visible(driver, ".allow-access")
    wait_text(driver, ".allow-access-text", f"This setup uses {suite.second_base}")
    wait_text(driver, ".allow-access-button", f"Allow access to {suite.second_base}")

    assert driver.execute_script("return document.querySelector('.applied').hidden") is True
    assert stored(driver).get("utubot.backend") is None
    assert contains(driver, ["http://127.0.0.2/*"]) is True
    assert contains(driver, ["http://127.0.0.3/*"]) is False
    assert paths_of(suite) == ["/setup.json"]

    click(driver, ".allow-access-button")

    wait_visible(driver, ".applied")
    wait_text(driver, ".applied-address", suite.second_base)
    wait_text(driver, ".next-step", "Pair with code")
    wait_hidden(driver, ".allow-access")

    assert contains(driver, ["http://127.0.0.3/*"]) is True
    assert contains(driver, ["http://127.0.0.2/*"]) is False
    assert stored(driver).get("utubot.backend") == suite.second_base

    assert send_message(driver, {"type": "health", "payload": {}}) == {"ok": True}
    assert "/v1/health" in paths_of(suite)


def test_the_youtube_notice_follows_the_permission_on_every_open(suite):
    driver = open_options(suite)

    wait_visible(driver, ".youtube-notice")
    assert text(driver, ".notice-text") == "u·tubot is not allowed to run on YouTube"
    assert text(driver, ".allow-youtube") == "Allow on YouTube"
    assert contains(driver, YOUTUBE_PATTERNS) is False

    click(driver, ".allow-youtube")
    wait_hidden(driver, ".youtube-notice")
    assert contains(driver, YOUTUBE_PATTERNS) is True

    assert remove(driver, YOUTUBE_PATTERNS) is True
    open_options(suite)
    wait_visible(driver, ".youtube-notice")
    assert contains(driver, YOUTUBE_PATTERNS) is False


def test_a_public_http_address_is_refused_with_the_existing_error_text(suite):
    driver = open_options(suite)
    typed = "http://example.com/setup.json"
    fill_address(driver, typed)
    click(driver, ".import-button")

    wait_text(driver, ".import-status", f"http is allowed for private addresses only: {typed}")

    assert contains(driver, ["http://127.0.0.2/*"]) is False
    assert stored(driver).get("utubot.backend") is None
    assert paths_of(suite) == []
    assert driver.execute_script("return document.querySelector('.applied').hidden") is True


def test_the_options_page_does_not_overflow_at_half_width(suite):
    driver = open_options(suite)

    driver.set_window_size(1440, 900)
    delta = 900 - driver.execute_script("return window.innerHeight")
    if delta > 0:
        driver.set_window_size(1440, 900 + delta)
    assert driver.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")

    driver.set_window_size(720, 450)
    delta = 450 - driver.execute_script("return window.innerHeight")
    if delta > 0:
        driver.set_window_size(720, 450 + delta)
    assert driver.execute_script("return window.innerWidth") == 720
    assert driver.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")
    assert driver.execute_script("return parseFloat(getComputedStyle(document.body).fontSize)") >= 16
    assert driver.execute_script(
        "return document.querySelector('.server-address').getBoundingClientRect().right <= window.innerWidth"
    )
    assert driver.execute_script(
        "return document.querySelector('.import-button').getBoundingClientRect().right <= window.innerWidth"
    )


def test_a_permission_request_after_an_await_is_refused(suite):
    driver = open_options(suite)
    result = driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        (async () => {
          await Promise.resolve();
          try {
            const granted = await api.permissions.request({origins: ["http://127.0.0.3/*"]});
            done({granted});
          } catch (error) {
            done({error: String(error)});
          }
        })();
        """
    )

    assert result.get("error") or result.get("granted") is False, result
    assert contains(driver, ["http://127.0.0.3/*"]) is False
    assert stored(driver).get("utubot.backend") is None
