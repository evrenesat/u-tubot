"""A scratch probe: which Tab press reaches the host's Summarize button. Deleted before the commit."""

import json
import time
import urllib.request

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

HOST = "utubot-host"
PANEL_ATTR = "data-utubot-panel"
PAGE = "watch?v=probepatone"
SETUP = """
const base = arguments[0];
const pattern = arguments[1];
window.__utubotAnswer = null;
const button = document.createElement("button");
button.textContent = "grant";
button.addEventListener("click", () => {
  const api = globalThis.browser ?? globalThis.chrome;
  api.permissions.request({origins: [pattern]}).then(
    () => api.storage.local.set({
      "utubot.backend": base,
      "utubot.token": "utb_emulator",
      "utubot.user": "emu",
    }),
  ).then(
    () => { window.__utubotAnswer = true; },
    (error) => { window.__utubotAnswer = {error: String(error)}; },
  );
});
document.body.append(button);
return button;
"""


def mock(suite, path):
    with urllib.request.urlopen(suite.backend_base + path, timeout=5) as response:
        return json.loads(response.read().decode())


def configure(suite):
    driver = suite.driver
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return !!document.body"))
    driver.execute_script(SETUP, suite.backend_base, "http://127.0.0.2/*").click()
    end = time.monotonic() + 10
    while time.monotonic() < end:
        answer = driver.execute_script("return window.__utubotAnswer ?? null")
        if answer is not None:
            assert answer is True, answer
            return
        time.sleep(0.05)
    raise AssertionError("the grant did not answer")


def active(driver):
    return driver.execute_script(
        """
        const node = document.activeElement;
        return node ? node.tagName.toLowerCase() + (node.id ? "#" + node.id : "") : "none";
        """
    )


def height(driver):
    return driver.execute_script(f"return document.querySelector('{HOST}')?.getBoundingClientRect().height ?? null")


def test_probe(suite):
    driver = suite.driver
    configure(suite)
    mock(suite, "/__mock/set?mode=ready&delay=0")
    mock(suite, "/__mock/requests?clear=1")
    driver.get(suite.fixture(PAGE))
    WebDriverWait(driver, 8).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    driver.execute_script("sessionStorage.clear()")
    driver.refresh()
    WebDriverWait(driver, 8).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    time.sleep(0.5)
    rows = [{"start": {"active": active(driver), "height": height(driver), "asked": mock(suite, "/__mock/requests")["requests"]}}]
    driver.execute_script("document.activeElement.blur()")

    for step in range(1, 11):
        ActionChains(driver).send_keys(Keys.TAB).perform()
        row = {"tab": step, "active": active(driver), "height": height(driver)}
        if row["active"].startswith("utubot-host"):
            before = len(mock(suite, "/__mock/requests")["requests"])
            ActionChains(driver).send_keys(Keys.ENTER).perform()
            time.sleep(0.8)
            row["after_enter"] = {
                "asked": [entry["path"] for entry in mock(suite, "/__mock/requests")["requests"][before:]],
                "height": height(driver),
                "panel": driver.execute_script(f"return document.documentElement.getAttribute('{PANEL_ATTR}')") is not None,
            }
            mock(suite, "/__mock/requests?clear=1")
            time.sleep(0.3)
        rows.append(row)

    print(json.dumps(rows, indent=1))
    assert False, "probe"