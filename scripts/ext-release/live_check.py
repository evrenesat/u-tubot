"""Live check of a signed extension package: a real Firefox installs the package, is paired with the live server and presses
Summarize on one YouTube watch page whose summary is already cached on the server.

Run by driver.py inside the e2e uv project (selenium), never by hand against a package that is not signed:

    uv run --project extension/tests/e2e python live_check.py --xpi FILE --tools DIR --user-js FILE --server HOST --video ID --shots DIR [--no-video]

The one-time pairing code comes from the environment (UTUBOT_PAIR_CODE), never from an argument. The release build has no test hooks
and its panel is a closed shadow root, so the page side asserts what a person sees: the panel host grows after Summarize. The server
side (a 200 on the summary request, no new transcript fetch) is asserted by driver.py. Exit 0 and one `ok ...` line, or exit 1 and
one `FAIL <step>: <reason>` line. At most one video, once.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SE_OFFLINE", "true")

from selenium import webdriver  # noqa: E402
from selenium.webdriver.common.action_chains import ActionChains  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.common.keys import Keys  # noqa: E402
from selenium.webdriver.firefox.firefox_profile import FirefoxProfile  # noqa: E402
from selenium.webdriver.firefox.options import Options  # noqa: E402
from selenium.webdriver.firefox.service import Service  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

EXTENSION_ID = "extension@utubot.dev"
WATCH_URL = "https://www.youtube.com/watch?v="
PAIR_CODE_ENV = "UTUBOT_PAIR_CODE"
WINDOW_WIDTH = 1440
WINDOW_HEIGHT = 900
OPTIONS_WAIT_S = 20
PAIR_WAIT_S = 40
PAGE_WAIT_S = 60
SUMMARY_WAIT_S = 60
PANEL_GROWTH_PX = 40
REJECT_LABELS = ("reject all", "alles afwijzen")
PROXY_GROUP = re.compile(r"// group: proxy\n(user_pref.*\n)+")
NO_STREAM_PREFS = (
    'user_pref("network.proxy.type", 0);\n'
    'user_pref("media.autoplay.default", 5);\n'
    'user_pref("media.autoplay.blocking_policy", 2);\n'
)


class StepFailed(Exception):
    def __init__(self, step: str, reason: str):
        super().__init__(f"{step}: {reason}")
        self.step = step
        self.reason = reason


def start_firefox(tools: Path, user_js: Path, profile_dir: Path) -> webdriver.Firefox:
    prefs = PROXY_GROUP.sub("", user_js.read_text(encoding="utf-8")) + NO_STREAM_PREFS
    (profile_dir / "user.js").write_text(prefs, encoding="utf-8")
    options = Options()
    options.binary_location = str(tools / "firefox" / "firefox")
    options.add_argument("-headless")
    options.add_argument(f"--width={WINDOW_WIDTH}")
    options.add_argument(f"--height={WINDOW_HEIGHT}")
    options.profile = FirefoxProfile(str(profile_dir))
    driver = webdriver.Firefox(options=options, service=Service(executable_path=str(tools / "geckodriver")))
    driver.set_window_size(WINDOW_WIDTH, WINDOW_HEIGHT)
    return driver


def extension_base(driver: webdriver.Firefox) -> str:
    prefs = Path(driver.capabilities["moz:profile"]) / "prefs.js"
    for _ in range(100):
        text = prefs.read_text(errors="replace") if prefs.exists() else ""
        match = re.search(r'user_pref\("extensions\.webextensions\.uuids", "(.*)"\);', text)
        if match:
            uuid = json.loads(match.group(1).replace('\\"', '"')).get(EXTENSION_ID)
            if uuid:
                return f"moz-extension://{uuid}/"
        time.sleep(0.1)
    raise StepFailed("install", "the profile has no uuid for the extension: Firefox did not install the package")


def text_of(driver: webdriver.Firefox, selector: str) -> str:
    return driver.execute_script("return document.querySelector(arguments[0])?.textContent ?? ''", selector)


def wait_text(driver: webdriver.Firefox, step: str, selector: str, wanted: str, timeout: int) -> None:
    try:
        WebDriverWait(driver, timeout).until(lambda d: wanted in text_of(d, selector))
    except Exception:
        raise StepFailed(step, f"{selector} never showed {wanted!r}; it shows {text_of(driver, selector)!r}") from None


def shot(driver: webdriver.Firefox, shots: Path, name: str) -> None:
    driver.save_screenshot(str(shots / f"{name}.png"))


def set_up_options(driver: webdriver.Firefox, base: str, server: str, shots: Path, window_file: Path | None, code: str) -> None:
    driver.get(base + "pages/options.html")
    try:
        WebDriverWait(driver, OPTIONS_WAIT_S).until(lambda d: d.find_elements(By.CSS_SELECTOR, ".server-address"))
    except Exception:
        raise StepFailed("options", "the options page did not open") from None
    if driver.execute_script("return !document.querySelector('.youtube-notice').hidden"):
        driver.find_element(By.CSS_SELECTOR, ".allow-youtube").click()
        time.sleep(1.5)
    driver.find_element(By.CSS_SELECTOR, ".server-address").send_keys(server)
    driver.find_element(By.CSS_SELECTOR, ".import-button").click()
    wait_text(driver, "options", ".applied-address", server, OPTIONS_WAIT_S)
    if not code:
        raise StepFailed("pair", f"{PAIR_CODE_ENV} is not set")
    driver.find_element(By.CSS_SELECTOR, ".pair-code").send_keys(code)
    window = {"from": time.time()}
    driver.find_element(By.CSS_SELECTOR, ".pair-button").click()
    try:
        wait_text(driver, "pair", ".pair-status", "Paired as", PAIR_WAIT_S)
    finally:
        window["to"] = time.time()
        if window_file is not None:
            window_file.write_text(json.dumps(window), encoding="utf-8")
    wait_text(driver, "pair", ".pair-status", "Connected", PAIR_WAIT_S)
    shot(driver, shots, "options-paired")


def reject_cookies(driver: webdriver.Firefox) -> bool:
    for button in driver.find_elements(By.CSS_SELECTOR, "button"):
        try:
            if button.text.strip().lower() in REJECT_LABELS:
                button.click()
                return True
        except Exception:
            continue
    return False


def consent(driver: webdriver.Firefox) -> None:
    for _ in range(10):
        driver.switch_to.default_content()
        if reject_cookies(driver):
            time.sleep(3)
            return
        for frame in driver.find_elements(By.CSS_SELECTOR, "iframe"):
            try:
                driver.switch_to.frame(frame)
                if reject_cookies(driver):
                    driver.switch_to.default_content()
                    time.sleep(3)
                    return
            except Exception:
                pass
            driver.switch_to.default_content()
        time.sleep(1)


def host_height(driver: webdriver.Firefox) -> float:
    return driver.execute_script("return document.querySelector('utubot-host')?.getBoundingClientRect().height ?? 0")


def summarize_one_video(driver: webdriver.Firefox, video: str, shots: Path) -> dict:
    driver.get(WATCH_URL + video)
    consent(driver)
    try:
        WebDriverWait(driver, PAGE_WAIT_S).until(lambda d: d.find_elements(By.CSS_SELECTOR, "utubot-host"))
    except Exception:
        shot(driver, shots, "no-panel")
        raise StepFailed("youtube", "the u-tubot panel did not appear on the watch page") from None
    time.sleep(2)
    driver.execute_script("document.activeElement.blur()")
    collapsed = host_height(driver)
    shot(driver, shots, "video-collapsed")
    driver.execute_script("const a = document.querySelector('utubot-host').parentElement; a.setAttribute('tabindex', '-1'); a.focus();")
    ActionChains(driver).send_keys(Keys.TAB).perform()
    time.sleep(0.15)
    ActionChains(driver).send_keys(Keys.ENTER).perform()
    try:
        WebDriverWait(driver, SUMMARY_WAIT_S, poll_frequency=1).until(lambda d: host_height(d) > collapsed + PANEL_GROWTH_PX)
    except Exception:
        shot(driver, shots, "summarize-failed")
        raise StepFailed("summarize", f"the panel stayed {collapsed:.0f}px high after Summarize") from None
    time.sleep(1)
    shot(driver, shots, "video-summarized")
    return {"collapsed_px": round(collapsed), "summarized_px": round(host_height(driver))}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--xpi", required=True, type=Path)
    parser.add_argument("--tools", required=True, type=Path)
    parser.add_argument("--user-js", required=True, type=Path)
    parser.add_argument("--server", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--shots", required=True, type=Path)
    parser.add_argument("--no-video", action="store_true")
    parser.add_argument("--window-file", type=Path, help="receives the time span in which the pairing code was redeemed")
    args = parser.parse_args()
    args.shots.mkdir(parents=True, exist_ok=True)
    code = os.environ.pop(PAIR_CODE_ENV, "")
    driver = None
    profile_dir = Path(tempfile.mkdtemp(prefix="utubot-live-profile-"))
    try:
        driver = start_firefox(args.tools, args.user_js, profile_dir)
        try:
            driver.install_addon(str(args.xpi), temporary=False)  # noqa: the permanent install of a signed package
        except Exception as error:
            raise StepFailed("install", f"Firefox refused the signed package: {str(error)[:160]}") from None
        base = extension_base(driver)
        set_up_options(driver, base, args.server, args.shots, args.window_file, code)
        result = {} if args.no_video else summarize_one_video(driver, args.video, args.shots)
    except StepFailed as failure:
        print(f"FAIL {failure.step}: {failure.reason}")
        return 1
    except Exception as error:
        print(f"FAIL browser: {type(error).__name__}: {str(error)[:160]}")
        return 1
    finally:
        if driver is not None:
            driver.quit()
        shutil.rmtree(profile_dir, ignore_errors=True)
    print("ok " + json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
