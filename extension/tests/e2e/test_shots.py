import time
from pathlib import Path

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from test_popup import (
    allow_youtube,
    blocks,
    mock_call,
    open_popup,
    set_up_and_pair,
    summarize_on_the_page,
    wait_popup,
    watch_tab,
)
from view_scenes import SCENES as VIEW_SCENES
from view_scenes import draw, open_page

REPO = Path(__file__).resolve().parents[3]
SHOTS = REPO / "docs" / "screenshots" / "extension" / "r1"
PAGE = "watch?v=fixturelive"
OPTIONS_PAGE = "pages/options.html"
HOST = "utubot-host"
SIZES = ((1440, 900), (1100, 800))
OPTIONS_SIZE = (1440, 900)
SCENES = ("before", "collapsed")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
VIEW_SIZE = (1440, 900)
# The toolbar popup is shot as its own element (420 px wide, up to 560 px high) inside a window that holds it whole
POPUP_WINDOW = (900, 800)
POPUP_ELEMENT = "#utubot-popup"
# Every state in the light palette at 1440x900, and both ready blocks in the dark one as well: the palette itself is
# the host's, and test_host.py proves it follows html[dark].
VIEW_CASES = [(scene, False) for scene in VIEW_SCENES] + [("ready-both", True)]


@pytest.fixture
def shots(request):
    if not request.config.getoption("--shots"):
        pytest.skip("the --shots option was not given")

    return True


def scene_query(scene, dark):
    parts = []

    if dark:
        parts.append("dark=1")

    if scene == "before":
        parts.append("utubot-host=off")

    return "&" + "&".join(parts) if parts else ""


def open_scene(suite, scene, dark):
    driver = suite.driver
    driver.get(suite.fixture(PAGE + scene_query(scene, dark)))

    if scene == "before":
        WebDriverWait(driver, 5).until(lambda d: d.execute_script("return document.readyState") == "complete")
        time.sleep(0.2)
        assert driver.execute_script(f"return !document.querySelector('{HOST}')"), "the host must be hidden"
        return

    WebDriverWait(driver, 5).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    driver.execute_script(
        """
        const keys = Object.keys(sessionStorage);
        if (keys.length !== 1) {
          throw new Error("expected one sessionStorage key, found " + keys.length);
        }
        sessionStorage.setItem(keys[0], "true");
        """,
    )
    driver.refresh()
    WebDriverWait(driver, 5).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))


def open_viewport(driver, width, height):
    # Headless Firefox keeps a strip of browser chrome out of the viewport, so ask for the difference back.
    driver.set_window_size(width, height)
    delta = height - driver.execute_script("return window.innerHeight")

    if delta > 0:
        driver.set_window_size(width, height + delta)

    assert driver.execute_script("return [window.innerWidth, window.innerHeight]") == [width, height]


@pytest.mark.parametrize("scene", SCENES)
@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("width,height", SIZES, ids=["1440x900", "1100x800"])
def test_the_screenshot_scenes(shots, suite, scene, width, height, dark):
    driver = suite.driver
    open_scene(suite, scene, dark)
    open_viewport(driver, width, height)
    driver.execute_script("window.scrollTo(0, 0)")
    time.sleep(0.3)

    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / f"{scene}-{width}-{'dark' if dark else 'light'}.png"
    path.write_bytes(driver.get_screenshot_as_png())

    assert path.is_file()
    assert path.read_bytes()[:8] == PNG_MAGIC
    assert path.stat().st_size > 0


@pytest.mark.parametrize("scene,dark", VIEW_CASES, ids=[f"{scene}-{'dark' if dark else 'light'}" for scene, dark in VIEW_CASES])
def test_the_view_scenes(shots, suite, scene, dark):
    driver = suite.driver
    width, height = VIEW_SIZE

    open_page(driver, suite, dark)
    open_viewport(driver, width, height)
    drawn = draw(driver, VIEW_SCENES[scene])

    assert drawn.get("short") or drawn.get("long"), "the hook drew nothing"
    driver.execute_script("window.scrollTo(0, 0)")
    time.sleep(0.3)

    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / f"{scene}-{width}-{'dark' if dark else 'light'}.png"
    path.write_bytes(driver.get_screenshot_as_png())

    assert path.is_file()
    assert path.read_bytes()[:8] == PNG_MAGIC
    assert path.stat().st_size > 0


def test_the_options_import_scene(shots, suite):
    driver = suite.driver

    driver.get(suite.page(OPTIONS_PAGE))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))
    driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        api.permissions.remove({origins: ["https://www.youtube.com/*", "https://m.youtube.com/*"]}).then(
          () => done(true),
          (error) => done({error: String(error)}),
        );
        """
    )
    driver.refresh()
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return !!document.querySelector('.utubot-options')"))
    WebDriverWait(driver, 5).until(
        lambda d: d.execute_script("return !document.querySelector('.youtube-notice').hidden")
    )

    open_viewport(driver, *OPTIONS_SIZE)
    driver.execute_script("window.scrollTo(0, 0)")
    time.sleep(0.3)

    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / "options-import-light.png"
    path.write_bytes(driver.get_screenshot_as_png())

    assert path.is_file()
    assert path.read_bytes()[:8] == PNG_MAGIC
    assert path.stat().st_size > 0


def test_the_options_paired_scene(shots, suite):
    """The settings page after the viewer paired: the connection test's line, Advanced closed, in the light palette"""
    driver = suite.driver
    set_up_and_pair(suite)
    WebDriverWait(driver, 10).until(lambda d: "Connected" in (d.execute_script("return document.querySelector('.pair-status').textContent") or ""))

    open_viewport(driver, *OPTIONS_SIZE)
    driver.execute_script("window.scrollTo(0, 0)")
    time.sleep(0.3)

    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / "options-paired-light.png"
    path.write_bytes(driver.get_screenshot_as_png())

    assert path.is_file()
    assert path.read_bytes()[:8] == PNG_MAGIC
    assert path.stat().st_size > 0


def test_the_popup_ready_scene(shots, suite):
    """The toolbar popup of a watch tab with both summaries ready, in the light palette at its own size. The palette is
    pinned through the test build's `?dark=` hook, as the scenes pin it through the fixture, so the shot does not
    depend on the machine's theme"""
    driver = suite.driver
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/hold?path=&seconds=0")
    set_up_and_pair(suite)
    allow_youtube(suite)
    summarize_on_the_page(suite)
    open_popup(driver, suite, watch_tab(suite), dark=False)

    # The two cache reads of the popup race: wait for the paint that holds both summaries, so the shot is never a
    # half-drawn popup
    def both_summaries(state):
        held = blocks(state) if state.get("blocks") else {}

        return bool((held.get("long") or {}).get("text")) and bool((held.get("short") or {}).get("lead"))

    drawn = wait_popup(driver, lambda state: state.get("kind") == "video" and both_summaries(state))

    assert drawn["blocks"], "the popup drew nothing"
    assert not drawn["dark"], "the shot is the light palette"
    open_viewport(driver, *POPUP_WINDOW)
    driver.execute_script("window.scrollTo(0, 0)")
    time.sleep(0.3)

    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / "popup-ready-light.png"
    path.write_bytes(driver.find_element(By.CSS_SELECTOR, POPUP_ELEMENT).screenshot_as_png)

    assert path.is_file()
    assert path.read_bytes()[:8] == PNG_MAGIC
    assert path.stat().st_size > 0
