import time

from selenium.webdriver.support.ui import WebDriverWait

HOST = "utubot-host"
PAGE = "watch?v=fixturelive"


def fixture_url(query=""):
    return PAGE + ("&" + query if query else "")


def wait_host(driver, timeout=8):
    WebDriverWait(driver, timeout).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))


def host_count(driver):
    return driver.execute_script(f"return document.querySelectorAll('{HOST}').length")


def host_height(driver):
    return driver.execute_script(f"return document.querySelector('{HOST}').getBoundingClientRect().height")


def host_background(driver):
    return driver.execute_script(f"return getComputedStyle(document.querySelector('{HOST}')).backgroundColor")


def set_collapsed(driver, collapsed):
    driver.execute_script(
        """
        const keys = Object.keys(sessionStorage);
        if (keys.length !== 1) {
          throw new Error("expected one sessionStorage key, found " + keys.length);
        }
        sessionStorage.setItem(keys[0], arguments[0]);
        """,
        "true" if collapsed else "false",
    )


def test_the_host_mounts_once_as_the_first_child_of_the_anchor(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)

    assert host_count(driver) == 1
    assert driver.execute_script(
        f"return document.querySelector('#secondary-inner').firstElementChild === document.querySelector('{HOST}')"
    )
    assert driver.execute_script(f"return document.querySelector('{HOST}').shadowRoot === null")
    assert host_background(driver) == "rgb(255, 255, 255)", "the host's stylesheet is applied"


def test_the_host_comes_back_when_the_page_removes_it(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)

    driver.execute_script(f"document.querySelector('{HOST}').remove()")
    time.sleep(0.1)
    assert host_count(driver) == 0, "the restore must wait out the 250 ms window"

    WebDriverWait(driver, 5).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))

    driver.execute_script(f"document.querySelector('{HOST}').remove()")
    time.sleep(0.1)
    assert host_count(driver) == 0, "the second restore must wait out the 250 ms window too"

    WebDriverWait(driver, 5).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))


def test_the_host_follows_the_dark_switch(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url("dark=1")))
    wait_host(driver)

    assert driver.execute_script("return document.documentElement.hasAttribute('dark')")
    assert driver.execute_script(f"return document.querySelector('{HOST}').hasAttribute('dark')")
    assert host_background(driver) == "rgb(40, 40, 40)", "the dark palette follows html[dark]"

    driver.execute_script("document.documentElement.removeAttribute('dark')")
    WebDriverWait(driver, 5).until(
        lambda d: d.execute_script(f"return !document.querySelector('{HOST}').hasAttribute('dark')")
    )
    assert host_background(driver) == "rgb(255, 255, 255)", "the light palette comes back"


def test_the_narrow_switch_puts_secondary_below_primary(suite):
    driver = suite.driver
    rects = """
        const primary = document.querySelector('#primary').getBoundingClientRect();
        const secondary = document.querySelector('#secondary').getBoundingClientRect();
        return {
          sideBySide: secondary.left > primary.left && secondary.top < primary.bottom,
          below: secondary.top >= primary.bottom - 1,
        };
    """

    driver.get(suite.fixture(fixture_url()))
    wide = driver.execute_script(rects)
    assert wide["sideBySide"] and not wide["below"]

    driver.get(suite.fixture(fixture_url("narrow=1")))
    narrow = driver.execute_script(rects)
    assert narrow["below"] and not narrow["sideBySide"]


def test_the_bare_switch_serves_the_page_without_secondary_and_below(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url("bare=1")))
    wait_host(driver)

    assert driver.execute_script("return !document.querySelector('#secondary') && !document.querySelector('#below')")
    assert driver.execute_script("return !!document.querySelector('#primary')")
    assert driver.execute_script(
        f"return document.querySelector('{HOST}').parentNode.id === 'utubot-fallback-anchor'"
    )
    assert driver.execute_script(
        f"return getComputedStyle(document.querySelector('{HOST}').parentNode).position === 'fixed'"
    )


def test_the_test_hook_hides_the_host(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url("utubot-host=off")))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return document.readyState") == "complete")
    time.sleep(0.2)

    assert host_count(driver) == 0
    assert driver.execute_script("return !!document.querySelector('#primary')")


def test_the_collapsed_choice_is_one_boolean_key(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    driver.execute_script("sessionStorage.clear()")
    driver.refresh()
    wait_host(driver)

    keys = driver.execute_script("return Object.keys(sessionStorage)")
    assert len(keys) == 1
    assert driver.execute_script("return sessionStorage.getItem(arguments[0])", keys[0]) in ("true", "false")

    collapsed_height = host_height(driver)

    set_collapsed(driver, True)
    driver.refresh()
    wait_host(driver)
    assert abs(host_height(driver) - collapsed_height) < 1, "the default state is the collapsed one"

    set_collapsed(driver, False)
    driver.refresh()
    wait_host(driver)
    assert host_height(driver) > collapsed_height + 5, "expanding shows the body"
    assert driver.execute_script("return sessionStorage.getItem(arguments[0])", keys[0]) == "false"