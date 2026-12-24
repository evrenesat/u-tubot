import time
from pathlib import Path

import pytest
from selenium.webdriver.support.ui import WebDriverWait

from view_scenes import SCENES as VIEW_SCENES
from view_scenes import draw, open_page

REPO = Path(__file__).resolve().parents[3]
SHOTS = REPO / "docs" / "screenshots" / "extension" / "r1"
PAGE = "www/watch-live.html"
OPTIONS_PAGE = "pages/options.html"
HOST = "utubot-host"
SIZES = ((1440, 900), (1100, 800))
OPTIONS_SIZE = (1440, 900)
SCENES = ("before", "collapsed")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
VIEW_SIZE = (1440, 900)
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

    return "?" + "&".join(parts) if parts else ""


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