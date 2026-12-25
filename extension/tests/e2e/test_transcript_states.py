"""The video's own transcript states, walked as the viewer walks them (step e10, checkpoint s04): one test per mock
backend mode — `needs_transcript` (the server's message as written, Transcribe starts the job, the progress moves, the
summary arrives), the caption-limited message of the real server, `auto_transcribe` (the progress with nothing to
press), `delayed` (no summary request inside the wait, one after it), `failed` with and without a `reason` (the Retry
of a failure without one sends POST `.../retry` and then GETs), `pending` (a request that outlasts six long polls ends
in the pending line with Retry and makes no seventh), and a transcription of the video the viewer left makes no
request afterwards. The mock backend and the fixture are on loopback behind the refusing proxy; no test contacts
YouTube.
"""

import json
import re
import time
import urllib.parse

import pytest
from selenium.webdriver.support.ui import WebDriverWait

from test_failure_walk import (
    mock_call,
    open_watch,
    press,
    set_up_and_pair,
    summary_requests,
    wait_live,
    wipe,
)
from test_summary import drawn, start_recording

MESSAGE = "This video has no captions yet."
CAPTIONS_LIMITED = "Captions are temporarily unavailable from YouTube; transcribe the audio instead (~240 s)?"
DELAYED_ERROR = "YouTube is slowing us down, trying again shortly"
TRANSCRIBING = re.compile(r"^Transcribing… ")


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


def asked(suite):
    """What the server was asked: a blocked call leaves only the browser's own preflight behind, and that is no call"""
    entries = [entry for entry in mock_call(suite, "/__mock/requests")["requests"] if entry["path"].startswith("/v1/")]
    return [f"{entry['method']} {entry['path']}" for entry in entries if entry["method"] != "OPTIONS"]


def transcribing_percents(driver):
    records = [json.loads(entry) for entry in drawn(driver) if entry]
    found = set()

    for record in records:
        state = record.get("state") or {}
        text = state.get("text") or ""

        if TRANSCRIBING.match(text):
            found.add(text)

    return found


def test_needs_transcript_shows_the_server_message_and_the_transcription_finishes(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=needs_transcript&delay=0&message=" + urllib.parse.quote(MESSAGE))
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    start_recording(driver)

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"], timeout=10)

    assert state["long"]["words"] == MESSAGE, "the server's message is shown as written"
    assert [a["kind"] for a in state["actions"]] == ["transcribe"]
    assert state["short"] is None, "the same line is not said twice"

    press(suite, "Transcribe in background")
    WebDriverWait(driver, 5).until(lambda d: "POST /v1/videos/fixturelive/transcribe" in asked(suite))
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and s["short"] and s["short"]["lead"], timeout=60)
    assert state["long"]["text"], "the summary arrives when the transcription is ok"
    assert state["short"]["lead"].startswith("→")

    lines = transcribing_percents(driver)
    assert any(line != "Transcribing… 0%" for line in lines), f"the progress moved: {sorted(lines)}"


def test_needs_transcript_with_the_caption_limited_message_of_the_real_server(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=needs_transcript&delay=0&message=" + urllib.parse.quote(CAPTIONS_LIMITED))
    open_watch(suite)
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"], timeout=10)

    assert state["long"]["words"] == CAPTIONS_LIMITED
    assert [a["kind"] for a in state["actions"]] == ["transcribe"]


def test_auto_transcribe_follows_the_progress_with_nothing_to_press(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=auto_transcribe&delay=0")
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")
    start_recording(driver)

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["state"] and TRANSCRIBING.match(s["state"]["text"] or ""), timeout=10)

    assert state["actions"] == [], "the server started the job itself: nothing to press"
    assert state["short"] is None

    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"], timeout=60)
    assert state["long"]["text"], "the summary arrives when the transcription is ok"

    lines = transcribing_percents(driver)
    assert any(line != "Transcribing… 0%" for line in lines), f"the progress moved: {sorted(lines)}"


def test_delayed_asks_once_after_the_wait_and_not_inside_it(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=delayed&delayed=2&retry_after=5&delay=0&message=" + urllib.parse.quote(DELAYED_ERROR))
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and "Retrying in" in (s["long"]["words"] or ""), timeout=10)

    assert state["long"]["words"].startswith(DELAYED_ERROR), state["long"]["words"]
    assert len(summary_requests(suite)) == 2, "each block asked once"

    time.sleep(3)
    assert len(summary_requests(suite)) == 2, "a request followed inside the 5 s wait"

    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"], timeout=10)
    assert state["long"]["text"]
    assert len(summary_requests(suite)) == 4, "each block asked once after the wait"

    time.sleep(1.5)
    assert len(summary_requests(suite)) == 4, "the ready answer is not asked again"


def test_a_failed_video_with_a_reason_offers_no_retry(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=failed&reason=private")
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"], timeout=10)

    assert state["long"]["words"] == "This video is private, so u·tubot cannot read it."
    assert state["actions"] == [], "a video the server cannot read offers nothing"
    assert state["short"] is None
    assert len(summary_requests(suite)) == 2

    time.sleep(1.5)
    assert len(summary_requests(suite)) == 2, "a request followed the failure on its own"


def test_retry_of_a_failure_without_a_reason_sends_the_retry_route_and_then_asks(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=failed")
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"], timeout=10)

    assert state["long"]["words"] == "Failed: the language model request failed, try again later"
    assert [a["kind"] for a in state["actions"]] == ["retry"]

    mock_call(suite, "/__mock/set?mode=ready")
    mock_call(suite, "/__mock/requests?clear=1")
    press(suite, "Retry")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"], timeout=10)

    assert state["long"]["text"]
    calls = asked(suite)
    posts = [entry for entry in calls if entry.startswith("POST")]
    gets = [entry for entry in calls if entry.startswith("GET")]

    assert posts == ["POST /v1/videos/fixturelive/retry"] * 2, calls
    assert gets == ["GET /v1/videos/fixturelive/summary"] * 2, calls
    assert calls[0].startswith("POST"), calls


def test_a_summary_the_backend_keeps_computing_ends_in_pending_with_retry(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=pending&delay=0")
    open_watch(suite)
    mock_call(suite, "/__mock/requests?clear=1")

    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["state"] and s["state"]["text"] == "The backend is still working on it", timeout=20)

    assert [a["label"] for a in state["actions"]] == ["Retry"]
    assert state["short"] is None
    assert len(summary_requests(suite)) == 12, "six long polls per block, then the viewer decides"

    time.sleep(2)
    assert len(summary_requests(suite)) == 12, "a seventh poll followed the pending line"


def test_a_transcription_of_the_video_left_makes_no_request_afterwards(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=needs_transcript&delay=0")
    open_watch(suite)
    press(suite, "Summarize")
    wait_live(driver, lambda s: s["long"] and s["long"]["words"], timeout=10)

    press(suite, "Transcribe in background")
    wait_live(driver, lambda s: s["state"] and TRANSCRIBING.match(s["state"]["text"] or ""), timeout=10)

    # The viewer navigates to another video while the transcription runs
    driver.execute_script("window.fixtureNavigate()")
    WebDriverWait(driver, 5).until(lambda d: "secondvideo" in d.current_url)
    wait_live(driver, lambda s: s["hint"] is not None)
    mock_call(suite, "/__mock/requests?clear=1")

    # Longer than the four-second transcript poll: nothing of the first video is asked again
    time.sleep(6)
    assert asked(suite) == [], f"a request for the video left followed the navigation: {asked(suite)}"
