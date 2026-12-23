"""End-to-end checks of R1 on-demand summaries on desktop Firefox: setup and pairing, the panel above Up next, the
Summary view with the prompt list and session prompt, the transcript states, Retry, the panel-prompt fallback, the
stale-answer race and the toolbar popup. Every request stays on loopback behind the refusing proxy."""

from __future__ import annotations

import json
import time
import urllib.request
from urllib.parse import parse_qs

from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


VIDEO = "abcdefghijk"
OTHER = "bbbbbbbbbbb"
PLAIN_VIDEO = "aaaaaaaaaa0"
RETRY_VIDEO = "ccccccccccc"
GLANCE = "→ Yes, but only since version 3."
PLAIN = "A plain summary without a question lead."


def mock_get(suite, path):
    with urllib.request.urlopen(suite.backend_base + path, timeout=10) as answer:
        return json.loads(answer.read())


def mock_set(suite, query):
    return mock_get(suite, "/__mock/set?" + query)


def mock_clear(suite):
    mock_get(suite, "/__mock/requests?clear=1")


def mock_requests(suite):
    return mock_get(suite, "/__mock/requests")["requests"]


def wait_text(driver, selector, prefix, timeout=15):
    WebDriverWait(driver, timeout).until(
        lambda current: (current.find_element(By.CSS_SELECTOR, selector).text or "").startswith(prefix)
    )


def click_after(driver, anchor_selector):
    anchor = driver.find_element(By.CSS_SELECTOR, anchor_selector)
    button = anchor.find_element(By.XPATH, "following-sibling::button[1]")
    button.click()


def configure(suite):
    driver = suite.driver
    driver.get(suite.page("pages/options.html"))
    WebDriverWait(driver, 10).until(lambda current: current.find_element(By.ID, "setup-input"))

    setup_input = driver.find_element(By.ID, "setup-input")
    setup_input.clear()
    setup_input.send_keys(f"127.0.0.2:{suite.port}")
    click_after(driver, "#setup-input")
    wait_text(driver, "#setup-status", "Setup imported:")

    pair_input = driver.find_element(By.ID, "pair-input")
    pair_input.clear()
    pair_input.send_keys("123456")
    click_after(driver, "#pair-input")
    wait_text(driver, "#pair-status", "Paired as emu")

    driver.execute_script(
        "const api = globalThis.browser ?? globalThis.chrome;"
        "api.storage.local.set({'utubot.sessionPrompt': null});"
        "return true;"
    )
    time.sleep(0.1)


def panel_host(driver):
    WebDriverWait(driver, 10).until(
        lambda current: current.execute_script(
            "const secondary = document.getElementById('secondary');"
            "return Boolean(secondary && secondary.firstElementChild && secondary.firstElementChild.tagName.toLowerCase() === 'utubot-panel');"
        )
    )
    return driver.find_element(By.TAG_NAME, "utubot-panel")


def panel_shadow(driver):
    return panel_host(driver).shadow_root


def current_panel_text(driver):
    try:
        return panel_shadow(driver).find_element(By.CSS_SELECTOR, ".utubot-text").text
    except (NoSuchElementException, StaleElementReferenceException):
        return ""


def wait_panel_text(driver, text, timeout=15):
    panel_host(driver)
    WebDriverWait(driver, timeout).until(lambda current: text in current_panel_text(current))
    return panel_shadow(driver)


def open_watch(suite, video_id):
    suite.driver.get(suite.fixture(f"www/watch?v={video_id}"))
    WebDriverWait(suite.driver, 10).until(
        lambda current: current.execute_script("return document.documentElement.dataset.utubot") == "1"
    )


def click_shadow_button(shadow, label):
    buttons = shadow.find_elements(By.CSS_SELECTOR, "button")
    button = next(item for item in buttons if item.text == label)
    button.click()


def test_00_setup_pair_and_youtube_permission(suite):
    mock_set(suite, "mode=ready&delay=0")
    mock_clear(suite)
    configure(suite)

    driver = suite.driver
    notice = driver.find_element(By.ID, "youtube-notice")
    assert "u·tubot is not allowed to run on YouTube" in notice.text
    notice.find_element(By.XPATH, ".//button[normalize-space()='Allow on YouTube']").click()
    WebDriverWait(driver, 10).until(
        lambda current: "not allowed" not in current.find_element(By.ID, "youtube-notice").text
    )

    granted = driver.execute_script(
        "const api = globalThis.browser ?? globalThis.chrome;"
        "return api.permissions.contains({origins: ['https://www.youtube.com/*', 'https://m.youtube.com/*']});"
    )
    assert granted is True

    requests = mock_requests(suite)
    paths = [entry["path"] for entry in requests]
    assert "/setup.json" in paths
    assert "/v1/pair" in paths
    assert "/v1/me" in paths
    assert all(entry["cookie"] is False for entry in requests)
    assert all(entry["method"] != "OPTIONS" for entry in requests)
    pair_entry = next(entry for entry in requests if entry["path"] == "/v1/pair")
    setup_entry = next(entry for entry in requests if entry["path"] == "/setup.json")
    me_entry = next(entry for entry in requests if entry["path"] == "/v1/me")
    assert pair_entry["authorization"] is False
    assert setup_entry["authorization"] is False
    assert me_entry["authorization"] is True


def test_page_panel_shows_the_glance_summary_and_metadata(suite):
    mock_set(suite, "mode=ready&delay=0&panel=ok")
    mock_clear(suite)
    configure(suite)
    open_watch(suite, VIDEO)

    shadow = wait_panel_text(suite.driver, GLANCE)
    title = shadow.find_element(By.CSS_SELECTOR, ".utubot-title").text
    assert title == "Fixture video"
    assert "Source: youtube_captions" in shadow.find_element(By.CSS_SELECTOR, ".utubot-panel").text

    requests = mock_requests(suite)
    summary = next(entry for entry in requests if entry["path"] == f"/v1/videos/{VIDEO}/summary")
    query = parse_qs(summary["query"])
    assert query["prompt"] == ["panel"]
    assert query["title"] == ["Fixture video"]
    assert query["channel"] == ["Fixture Channel"]
    assert query["duration_s"] == ["240"]
    assert summary["authorization"] is True

    visible = suite.driver.execute_script(
        "const host = document.querySelector('utubot-panel');"
        "const attrs = [...host.attributes].map((a) => a.value).join(' ');"
        "const shadow = host.shadowRoot;"
        "const text = shadow ? shadow.textContent : '';"
        "return attrs + ' ' + text;"
    )
    assert "127.0.0.2" not in visible
    assert "utb_emulator" not in visible
    assert "emu" not in visible


def test_summary_view_prompt_list_session_prompt_and_retry(suite):
    mock_set(suite, "mode=ready&delay=0")
    mock_clear(suite)
    configure(suite)
    open_watch(suite, VIDEO)

    shadow = wait_panel_text(suite.driver, GLANCE)
    click_shadow_button(shadow, "Summary")
    WebDriverWait(suite.driver, 10).until(
        lambda _: "[builtin/tldr]" in shadow.find_element(By.CSS_SELECTOR, ".utubot-text").text
    )
    labels = [item.text for item in shadow.find_elements(By.CSS_SELECTOR, ".utubot-prompts button")]
    assert "TL;DR" in labels and "Key takeaways" in labels and "Glance" in labels
    assert shadow.find_element(By.CSS_SELECTOR, ".utubot-button.utubot-active").text == "TL;DR"

    click_shadow_button(shadow, "Key takeaways")
    WebDriverWait(suite.driver, 10).until(
        lambda _: "[builtin/takeaways]" in shadow.find_element(By.CSS_SELECTOR, ".utubot-text").text
    )
    assert shadow.find_element(By.CSS_SELECTOR, ".utubot-button.utubot-active").text == "Key takeaways"

    requests = mock_requests(suite)
    prompts = [parse_qs(entry["query"])["prompt"][0] for entry in requests
               if entry["path"] == f"/v1/videos/{VIDEO}/summary"]
    assert prompts[-1] == "builtin/takeaways"

    # A fresh in-page video starts the Summary view with the session prompt kept above.
    suite.driver.execute_script("window.__fixtureNavigateTo(arguments[0]);", OTHER)
    WebDriverWait(suite.driver, 10).until(
        lambda current: current.execute_script("return location.search") == f"?v={OTHER}"
    )
    wait_panel_text(suite.driver, GLANCE)
    click_shadow_button(shadow, "Summary")
    WebDriverWait(suite.driver, 10).until(
        lambda _: "[builtin/takeaways]" in shadow.find_element(By.CSS_SELECTOR, ".utubot-text").text
    )
    requests = mock_requests(suite)
    other_prompts = [parse_qs(entry["query"])["prompt"][0] for entry in requests
                     if entry["path"] == f"/v1/videos/{OTHER}/summary"]
    assert other_prompts[-1] == "builtin/takeaways"

    # Retry forgets failures first, whatever the answer, then asks the summary again.
    mock_clear(suite)
    mock_set(suite, "mode=failed")
    suite.driver.execute_script("window.__fixtureNavigateTo(arguments[0]);", RETRY_VIDEO)
    WebDriverWait(suite.driver, 10).until(
        lambda current: current.execute_script("return location.search") == f"?v={RETRY_VIDEO}"
    )
    shadow = wait_panel_text(suite.driver, "Failed: ")
    click_shadow_button(shadow, "Retry")
    WebDriverWait(suite.driver, 10).until(
        lambda _: any(entry["path"] == f"/v1/videos/{RETRY_VIDEO}/retry" for entry in mock_requests(suite))
    )
    mock_set(suite, "mode=ready&delay=0")
    wait_panel_text(suite.driver, "Failed: ")
    click_shadow_button(shadow, "Retry")
    WebDriverWait(suite.driver, 10).until(
        lambda _: GLANCE in shadow.find_element(By.CSS_SELECTOR, ".utubot-text").text
    )
    requests = mock_requests(suite)
    retry_indexes = [i for i, entry in enumerate(requests) if entry["path"] == f"/v1/videos/{RETRY_VIDEO}/retry"]
    summary_index = next(i for i, entry in enumerate(requests)
                         if entry["path"] == f"/v1/videos/{RETRY_VIDEO}/summary" and i > retry_indexes[-1])
    assert retry_indexes[-1] < summary_index


def test_transcript_states_delay_failure_and_panel_fallback(suite):
    driver = suite.driver

    mock_set(suite, "mode=needs_transcript&delay=0&message=Custom%20no%20captions&estimate=240")
    configure(suite)
    open_watch(suite, VIDEO)
    shadow = wait_panel_text(driver, "Custom no captions")
    assert "Transcribe in background (~4 min)" in shadow.find_element(By.CSS_SELECTOR, ".utubot-panel").text

    mock_set(suite, "mode=delayed&delay=0&delayed=1&retry_after=2&message=YouTube%20is%20slow")
    open_watch(suite, PLAIN_VIDEO)
    wait_panel_text(driver, "YouTube is slow")
    wait_panel_text(driver, "Retrying in")
    assert "Retrying in 2 s" in current_panel_text(driver) or "Retrying in 1 s" in current_panel_text(driver)
    wait_panel_text(driver, PLAIN, timeout=10)

    mock_set(suite, "mode=failed&delay=0&reason=private")
    open_watch(suite, OTHER)
    shadow = wait_panel_text(driver, "Failed: ")
    panel_text = shadow.find_element(By.CSS_SELECTOR, ".utubot-panel").text
    assert "(private)" in panel_text
    assert "Retry" not in panel_text

    mock_clear(suite)
    mock_set(suite, "mode=ready&delay=0&panel=404")
    open_watch(suite, VIDEO)
    shadow = wait_panel_text(driver, GLANCE)
    requests = mock_requests(suite)
    prompts = [parse_qs(entry["query"])["prompt"][0] for entry in requests
               if entry["path"] == f"/v1/videos/{VIDEO}/summary"]
    assert prompts[:2] == ["panel", "builtin/glance"]


def test_auto_transcribe_shows_progress(suite):
    mock_set(suite, "mode=auto_transcribe&delay=0&progress=0.25&estimate=240")
    configure(suite)
    open_watch(suite, VIDEO)
    shadow = wait_panel_text(suite.driver, "Transcribing… 25% (~4 min)")
    assert "•••" in shadow.find_element(By.CSS_SELECTOR, ".utubot-panel").text


def test_a_held_answer_for_the_previous_video_is_never_shown(suite):
    mock_set(suite, "mode=ready&delay=0")
    mock_get(suite, f"/__mock/hold?path=/v1/videos/{PLAIN_VIDEO}/summary&seconds=2")
    configure(suite)
    open_watch(suite, PLAIN_VIDEO)

    # Navigate in the page to the other video before the first summary comes back.
    suite.driver.execute_script("window.__fixtureNavigateTo(arguments[0]);", OTHER)
    shadow = wait_panel_text(suite.driver, GLANCE, timeout=10)

    time.sleep(2.5)
    text = shadow.find_element(By.CSS_SELECTOR, ".utubot-text").text
    assert GLANCE in text
    assert PLAIN not in text
    mock_get(suite, "/__mock/hold?seconds=0")


def test_the_popup_shows_the_summary_and_prompt_list(suite):
    mock_set(suite, "mode=ready&delay=0")
    mock_clear(suite)
    configure(suite)

    driver = suite.driver
    # From the options page, open the fixture watch tab active and the popup page inactive, so the popup's active tab
    # is the fixture watch page (as in the browser's own toolbar popup).
    driver.execute_script(
        "const api = globalThis.browser ?? globalThis.chrome;"
        "api.tabs.create({url: arguments[0], active: true})"
        ".then(() => setTimeout(() => api.tabs.create({url: arguments[1], active: false}), 3000));",
        suite.fixture(f"www/watch?v={VIDEO}"),
        suite.page("pages/popup.html"),
    )
    WebDriverWait(driver, 15).until(lambda current: len(current.window_handles) >= 3)
    time.sleep(1.5)

    popup_handle = None
    original = driver.current_window_handle
    for handle in driver.window_handles:
        driver.switch_to.window(handle)
        if "pages/popup.html" in driver.current_url:
            popup_handle = handle
            break
    assert popup_handle is not None
    driver.switch_to.window(popup_handle)

    WebDriverWait(driver, 10).until(
        lambda current: GLANCE in current.find_element(By.CSS_SELECTOR, ".utubot-text").text
    )
    assert "Fixture video" in driver.find_element(By.CSS_SELECTOR, ".utubot-title").text

    buttons = driver.find_elements(By.CSS_SELECTOR, "button")
    summary_button = next(item for item in buttons if item.text == "Summary")
    summary_button.click()
    WebDriverWait(driver, 10).until(
        lambda current: "[builtin/tldr]" in current.find_element(By.CSS_SELECTOR, ".utubot-text").text
    )
    labels = [item.text for item in driver.find_elements(By.CSS_SELECTOR, ".utubot-prompts button")]
    assert "TL;DR" in labels and "Key takeaways" in labels

    assert "Fixture Channel" not in driver.find_element(By.TAG_NAME, "body").text
    requests = mock_requests(suite)
    assert any(entry["path"] == f"/v1/videos/{VIDEO}/summary" for entry in requests)
