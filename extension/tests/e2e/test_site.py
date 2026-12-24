"""The site layer on the stand-in watch page: site kind, video id and metadata, navigation signals (YouTube's events,
the 500 ms poll), the panel anchor and its five-second fallback, the main video among a hover preview, the unmount on
a page that is not a watch page, and the diagnostics report without a title, address or token. No test contacts YouTube.
"""

import json
import time

from selenium.webdriver.support.ui import WebDriverWait

HOST = "utubot-host"
PAGE = "watch?v=fixturelive"
M_PAGE = "m/watch.html?v=fixturelive"
SITE_ATTR = "data-utubot-site"
SITE_QUERY_ATTR = "data-utubot-site-query"
SITE_DONE_ATTR = "data-utubot-site-done"


def fixture_url(query=""):
    return PAGE + ("&" + query if query else "")


def wait_host(driver, timeout=8):
    WebDriverWait(driver, timeout).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))


def wait_no_host(driver, timeout=8):
    WebDriverWait(driver, timeout).until(lambda d: d.execute_script(f"return !document.querySelector('{HOST}')"))


def host_count(driver):
    return driver.execute_script(f"return document.querySelectorAll('{HOST}').length")


def host_height(driver):
    return driver.execute_script(f"return document.querySelector('{HOST}').getBoundingClientRect().height")


def host_parent_id(driver):
    return driver.execute_script(f"return document.querySelector('{HOST}').parentNode.id")


def site_json(driver, timeout=8):
    WebDriverWait(driver, timeout).until(lambda d: d.execute_script(f"return !!document.documentElement.getAttribute('{SITE_ATTR}')"))
    return json.loads(driver.execute_script(f"return document.documentElement.getAttribute('{SITE_ATTR}')"))


def wait_site(driver, predicate, timeout=8):
    def check(driver):
        site = site_json(driver)
        return site if predicate(site) else False

    return WebDriverWait(driver, timeout).until(check)


def query_site(driver):
    """Ask the test hook to publish the site answers again and wait for the new JSON."""
    script = """
        const done = arguments[arguments.length - 1];
        const token = String(performance.now()) + String(Math.random());
        document.documentElement.setAttribute(arguments[1], token);
        const start = performance.now();
        const check = () => {
          if (document.documentElement.getAttribute(arguments[2]) === token) {
            done(JSON.parse(document.documentElement.getAttribute(arguments[0])));
            return;
          }
          if (performance.now() - start > 2000) {
            done(null);
            return;
          }
          setTimeout(check, 5);
        };
        check();
    """
    answer = driver.execute_async_script(script, SITE_ATTR, SITE_QUERY_ATTR, SITE_DONE_ATTR)
    assert answer is not None, "the site hook did not publish again"
    return answer


def clear_diagnostics(driver, suite):
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return document.readyState") == "complete")
    driver.execute_script(
        """
        const api = globalThis.browser ?? globalThis.chrome;
        api.storage.session.remove("utubot.diagnostics");
        """
    )


def wait_report(driver, suite, predicate=None, timeout=5):
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return document.readyState") == "complete")
    script = """
        const done = arguments[arguments.length - 1];
        const api = globalThis.browser ?? globalThis.chrome;
        api.runtime.sendMessage({type: "diagnostics.read", payload: {}}).then(
          (report) => done(report),
          (error) => done({error: String(error)}),
        );
    """
    if predicate is None:
        predicate = lambda report: True
    ended = time.monotonic() + timeout
    while time.monotonic() < ended:
        report = driver.execute_async_script(script)
        if report is not None and predicate(report):
            return report
        time.sleep(0.1)
    raise AssertionError("the diagnostics report was not stored")


def test_the_watch_page_mounts_at_the_top_of_the_right_column_and_reports_the_site_facts(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)
    site = wait_site(driver, lambda s: s["videoMeta"].get("is_live") is True)

    assert site["siteKind"] == "www"
    assert site["videoId"] == "fixturelive"
    assert site["videoMeta"] == {
        "video_id": "fixturelive",
        "title": "Fixture live stream",
        "channel": "Fixture Channel",
        "is_live": True,
    }
    assert "duration_s" not in site["videoMeta"]
    assert site["host"] is True
    assert site["hostAnchor"] == "secondary-inner"
    assert site["diagnostics"] == {
        "siteKind": "www",
        "navigationSignal": None,
        "anchor": "secondary-inner",
        "videoFound": True,
        "durationKnown": False,
    }

    assert host_count(driver) == 1
    assert driver.execute_script(
        f"return document.querySelector('#secondary-inner').firstElementChild === document.querySelector('{HOST}')"
    )


def test_the_mobile_site_mounts_nothing(suite):
    driver = suite.driver
    clear_diagnostics(driver, suite)
    driver.get(suite.fixture(M_PAGE))
    WebDriverWait(driver, 5).until(lambda d: d.execute_script("return document.readyState") == "complete")
    time.sleep(0.3)

    assert host_count(driver) == 0
    assert driver.execute_script("return !document.getElementById('utubot-fallback-anchor')")

    site = site_json(driver)
    assert site["siteKind"] == "m"
    assert site["host"] is False
    assert site["diagnostics"]["siteKind"] == "m"

    report = wait_report(driver, suite, lambda r: r.get("siteKind") == "m")
    assert report["siteKind"] == "m"
    assert report["anchor"] is None


def test_the_anchor_is_looked_up_again_when_the_host_is_removed(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)
    assert host_parent_id(driver) == "secondary-inner"

    driver.execute_script(
        f"""
        document.querySelector('{HOST}').remove();
        document.getElementById('secondary').remove();
        """
    )
    time.sleep(0.1)
    assert host_count(driver) == 0, "the restore must wait out the 250 ms window"

    wait_host(driver)
    assert host_parent_id(driver) == "below"
    assert driver.execute_script(
        f"return document.querySelector('#below').firstElementChild === document.querySelector('{HOST}')"
    )

    site = query_site(driver)
    assert site["diagnostics"]["anchor"] == "below"


def test_the_anchor_is_looked_up_again_after_navigation(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)
    assert host_parent_id(driver) == "secondary-inner"

    driver.execute_script("document.getElementById('secondary').remove()")
    assert host_count(driver) == 0

    driver.execute_script("window.fixtureNavigate()")
    wait_host(driver)

    assert host_parent_id(driver) == "below"
    site = wait_site(driver, lambda s: s["videoId"] == "secondvideo")
    assert site["diagnostics"]["anchor"] == "below"
    assert site["diagnostics"]["navigationSignal"] == "yt-navigate-finish"


def test_the_fallback_box_appears_after_five_seconds_at_the_bottom_right(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url("bare=1")))
    time.sleep(2)
    assert host_count(driver) == 0, "the fallback must wait for the five seconds"

    wait_host(driver)
    assert host_parent_id(driver) == "utubot-fallback-anchor"
    assert driver.execute_script("return !document.querySelector('#secondary') && !document.querySelector('#below')")

    geometry = driver.execute_script(
        f"""
        const box = document.querySelector('{HOST}').parentNode;
        const rect = box.getBoundingClientRect();
        const style = getComputedStyle(box);
        return {{
          position: style.position,
          right: style.right,
          bottom: style.bottom,
          gapRight: document.documentElement.clientWidth - rect.right,
          gapBottom: document.documentElement.clientHeight - rect.bottom,
          nearRight: rect.right > document.documentElement.clientWidth / 2,
          nearBottom: rect.bottom > document.documentElement.clientHeight / 2,
        }};
        """
    )
    assert geometry["position"] == "fixed"
    assert geometry["right"] == "16px"
    assert geometry["bottom"] == "16px"
    assert geometry["nearRight"] and geometry["nearBottom"]
    assert abs(geometry["gapRight"] - 16) < 2
    assert abs(geometry["gapBottom"] - 16) < 2

    site = query_site(driver)
    assert site["hostAnchor"] == "utubot-fallback-anchor"
    assert site["diagnostics"]["anchor"] == "fallback"


def test_an_in_page_navigation_through_the_events_is_noticed_within_100_ms_and_shows_the_collapsed_bar(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)

    driver.execute_script(
        """
        const keys = Object.keys(sessionStorage);
        sessionStorage.setItem(keys[0], "false");
        """
    )
    driver.refresh()
    wait_host(driver)
    expanded_height = host_height(driver)

    script = """
        const done = arguments[arguments.length - 1];
        const start = performance.now();
        window.fixtureNavigate();
        const check = () => {
          const raw = document.documentElement.getAttribute(arguments[0]);
          if (raw) {
            const site = JSON.parse(raw);
            if (site.videoId === "secondvideo" && site.diagnostics.navigationSignal === "yt-navigate-finish") {
              const key = Object.keys(sessionStorage)[0];
              done({
                elapsed: performance.now() - start,
                collapsed: sessionStorage.getItem(key),
                site,
              });
              return;
            }
          }
          if (performance.now() - start > 100) {
            done(null);
            return;
          }
          setTimeout(check, 1);
        };
        check();
    """
    answer = driver.execute_async_script(script, SITE_ATTR)
    assert answer is not None, "the event navigation was not noticed within 100 ms"
    assert answer["elapsed"] <= 100
    assert answer["collapsed"] == "true"

    assert host_count(driver) == 1
    assert host_parent_id(driver) == "secondary-inner"
    assert host_height(driver) < expanded_height - 5, "the new video starts with its bar collapsed"

    site = answer["site"]
    assert site["videoMeta"] == {
        "video_id": "secondvideo",
        "title": "Second fixture video",
        "channel": "Second Fixture Channel",
        "is_live": True,
    }
    assert site["diagnostics"]["navigationSignal"] == "yt-navigate-finish"
    assert site["diagnostics"]["anchor"] == "secondary-inner"


def test_without_the_events_the_500_ms_poll_notices_the_navigation_within_one_second(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url("events=0")))
    wait_host(driver)

    script = """
        const done = arguments[arguments.length - 1];
        const start = performance.now();
        window.fixtureNavigate();
        const check = () => {
          const raw = document.documentElement.getAttribute(arguments[0]);
          if (raw) {
            const site = JSON.parse(raw);
            if (site.videoId === "secondvideo" && site.diagnostics.navigationSignal === "poll") {
              done({ elapsed: performance.now() - start, site });
              return;
            }
          }
          if (performance.now() - start > 1000) {
            done(null);
            return;
          }
          setTimeout(check, 1);
        };
        check();
    """
    answer = driver.execute_async_script(script, SITE_ATTR)
    assert answer is not None, "the poll did not notice the navigation within 1 s"
    assert answer["elapsed"] <= 1000
    assert host_count(driver) == 1
    assert host_parent_id(driver) == "secondary-inner"
    assert answer["site"]["videoMeta"]["title"] == "Second fixture video"
    assert answer["site"]["diagnostics"]["navigationSignal"] == "poll"


def test_a_hover_preview_video_is_never_taken_for_the_main_video(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)

    preview = driver.execute_script(
        """
        const video = document.getElementById('hover-preview-video');
        const rect = video.getBoundingClientRect();
        return {
          exists: Boolean(video),
          duration: String(video ? video.duration : null),
          insidePlayer: Boolean(video && video.closest('#movie_player')),
          width: rect.width,
          height: rect.height,
        };
        """
    )
    assert preview["exists"] and preview["insidePlayer"] is False
    assert preview["duration"] == "90"
    assert preview["width"] > 0 and preview["height"] > 0

    site = wait_site(driver, lambda s: s["videoMeta"].get("is_live") is True)
    assert site["videoMeta"]["is_live"] is True
    assert "duration_s" not in site["videoMeta"], "the preview's 90 seconds must not be taken for the main video"

    driver.execute_async_script(
        """
        const done = arguments[arguments.length - 1];
        const video = document.querySelector('#movie_player video');
        const source = new MediaSource();
        video.src = URL.createObjectURL(source);
        source.addEventListener('sourceopen', () => {
          source.duration = 240;
          setTimeout(() => done(true), 50);
        });
        setTimeout(() => done(false), 2000);
        """
    )
    site = wait_site(driver, lambda s: s["videoMeta"].get("duration_s") == 240)
    assert site["videoMeta"]["duration_s"] == 240
    assert "is_live" not in site["videoMeta"]
    assert site["diagnostics"]["videoFound"] is True
    assert site["diagnostics"]["durationKnown"] is True


def test_a_page_that_is_not_a_watch_page_unmounts_and_a_watch_page_mounts_again(suite):
    driver = suite.driver
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)

    driver.execute_script(
        """
        history.pushState({}, "", "/results");
        document.title = "Results - YouTube";
        document.dispatchEvent(new Event("yt-navigate-start"));
        document.dispatchEvent(new Event("yt-navigate-finish"));
        """
    )
    wait_no_host(driver)
    assert host_count(driver) == 0

    site = wait_site(driver, lambda s: s["videoId"] is None and s["host"] is False)
    assert site["diagnostics"]["anchor"] is None

    driver.execute_script(
        """
        history.pushState({}, "", "/watch?v=fixturelive");
        document.title = "Fixture live stream - YouTube";
        document.dispatchEvent(new Event("yt-navigate-start"));
        document.dispatchEvent(new Event("yt-navigate-finish"));
        """
    )
    wait_host(driver)
    assert host_parent_id(driver) == "secondary-inner"
    site = wait_site(driver, lambda s: s["videoId"] == "fixturelive" and s["host"] is True)
    assert site["diagnostics"]["anchor"] == "secondary-inner"


def test_the_diagnostics_report_has_no_title_address_or_token(suite):
    driver = suite.driver
    clear_diagnostics(driver, suite)
    driver.get(suite.fixture(fixture_url()))
    wait_host(driver)
    site = wait_site(driver, lambda s: s["diagnostics"]["videoFound"] is True)

    report = wait_report(driver, suite, lambda r: r.get("videoFound") is True)
    assert report == site["diagnostics"]
    assert set(report) == {"siteKind", "navigationSignal", "anchor", "videoFound", "durationKnown"}
    assert report["siteKind"] == "www"
    assert report["anchor"] == "secondary-inner"
    assert report["videoFound"] is True

    text = json.dumps(report)
    assert "Fixture live stream" not in text
    assert "Fixture Channel" not in text
    assert "127.0.0" not in text
    assert "utb_" not in text
    assert "token" not in text
    assert "backend" not in text
