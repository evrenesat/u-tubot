"""Summarize on the recorded watch-page fixture with the page's own caption track: a Turkish original-language track
is read through the page's session and uploaded BEFORE the summary is asked, so the mock server is never asked to
transcribe; a page with no track keeps today's path (no upload, summaries asked); a held caption read gives up at the
few-second limit and falls back to today's path. The mock backend and the fixture are on loopback behind the refusing
proxy; no test contacts YouTube.
"""

import json
import time
import urllib.parse
import urllib.request

import pytest
from selenium.webdriver.support.ui import WebDriverWait

from test_failure_walk import mock_call, press, requests_of, set_up_and_pair, summary_requests, wait_live, wipe

HOST = "utubot-host"
VIDEO = "fixturecapt"
READ_LIMIT_S = 4


@pytest.fixture(autouse=True)
def clean(suite):
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/hold?path=&seconds=0")
    mock_call(suite, "/__mock/client-captions?clear=1")
    wipe(suite.driver, suite)
    mock_call(suite, "/__mock/requests?clear=1")
    yield
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/hold?path=&seconds=0")
    mock_call(suite, "/__mock/client-captions?clear=1")
    wipe(suite.driver, suite)


def open_captions(suite, mode):
    driver = suite.driver
    driver.get(suite.fixture(f"watch?v={VIDEO}&captions={mode}"))
    WebDriverWait(driver, 10).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))
    driver.execute_script("document.activeElement.blur()")
    return wait_live(driver, lambda state: state.get("hint") is not None or (state.get("long") or {}).get("text"))


def uploads_of(suite):
    return [entry for entry in requests_of(suite) if entry["path"].endswith("/captions/client")]


def transcribes_of(suite):
    return [entry for entry in requests_of(suite) if entry["path"].endswith("/transcribe")]


def test_a_page_with_a_turkish_track_uploads_it_before_the_summary_and_never_transcribes(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=auto_transcribe&delay=0")
    mock_call(suite, "/__mock/requests?clear=1")

    open_captions(suite, "tr")
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and s["short"] and s["short"]["lead"], timeout=15)

    assert state["long"]["text"]
    entries = requests_of(suite)
    upload = uploads_of(suite)
    assert len(upload) == 1, entries
    assert upload[0]["method"] == "POST"
    assert upload[0]["path"] == f"/v1/videos/{VIDEO}/captions/client"
    assert upload[0]["authorization"] is True
    assert upload[0]["cookie"] is False, "no cookie leaves the browser to the backend"
    query = urllib.parse.parse_qs(upload[0]["query"])
    assert query["title"] == ["Fixture Turkish captions: a stand-in watch page"]
    assert query["channel"] == ["Fixture Channel"]
    assert query["duration_s"] == ["240"]

    upload_at = next(i for i, entry in enumerate(entries) if entry["path"].endswith("/captions/client"))
    first_summary_at = next(i for i, entry in enumerate(entries) if entry["path"].endswith("/summary"))
    assert upload_at < first_summary_at, "the upload goes before the summary request"
    assert transcribes_of(suite) == [], "the uploaded track is reused, so the server never transcribes"

    stored = mock_call(suite, f"/__mock/client-captions?video={VIDEO}")["upload"]
    assert stored is not None
    assert len(stored["tracks"]) == 1
    track = stored["tracks"][0]
    assert track["lang"] == "tr"
    assert track["kind"] == "manual", "manual Turkish wins over its automatic sibling"
    assert track["format"] == "json3"
    assert track["original"] is True
    assert "Merhaba dünya" in track["body"]
    assert "Otomatik Türkçe altyazı" not in track["body"]


def test_a_stale_initial_response_still_reads_the_current_video_tracks_from_the_player(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=auto_transcribe&delay=0")
    mock_call(suite, "/__mock/requests?clear=1")

    open_captions(suite, "player")
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and s["short"] and s["short"]["lead"], timeout=15)

    assert state["long"]["text"]
    uploads = uploads_of(suite)
    assert len(uploads) == 1, requests_of(suite)
    assert uploads[0]["path"] == f"/v1/videos/{VIDEO}/captions/client"
    assert transcribes_of(suite) == [], "the player's own track is reused, so the server never transcribes"

    stored = mock_call(suite, f"/__mock/client-captions?video={VIDEO}")["upload"]
    assert stored is not None
    track = stored["tracks"][0]
    assert track["lang"] == "tr"
    assert track["kind"] == "manual"
    assert track["original"] is True
    assert "Merhaba dünya" in track["body"]


def test_a_page_with_captions_never_shows_the_caption_limited_message(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    limited = "Captions are temporarily unavailable from YouTube; transcribe the audio instead (~240 s)?"
    mock_call(suite, "/__mock/set?mode=needs_transcript&delay=0&message=" + urllib.parse.quote(limited))
    mock_call(suite, "/__mock/requests?clear=1")

    open_captions(suite, "tr")
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and s["short"] and s["short"]["lead"], timeout=15)

    assert state["long"]["text"]
    assert (state["long"].get("words") or "") != limited
    assert len(uploads_of(suite)) == 1
    assert transcribes_of(suite) == []

def test_a_page_without_tracks_keeps_today_s_path_with_no_upload(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=ready&delay=0")
    mock_call(suite, "/__mock/requests?clear=1")

    open_captions(suite, "none")
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["text"] and s["short"] and s["short"]["lead"], timeout=15)

    assert state["long"]["text"]
    assert uploads_of(suite) == [], "a page with no track sends no caption upload"
    assert len(summary_requests(suite)) == 2, "the summaries are asked as before"
    assert mock_call(suite, f"/__mock/client-captions?video={VIDEO}")["upload"] is None


def test_a_failed_read_falls_back_within_the_time_limit(suite):
    driver = suite.driver
    set_up_and_pair(suite)
    mock_call(suite, "/__mock/set?mode=needs_transcript&delay=0")
    mock_call(suite, "/__mock/requests?clear=1")

    open_captions(suite, "slow")
    started = time.monotonic()
    press(suite, "Summarize")
    state = wait_live(driver, lambda s: s["long"] and s["long"]["words"], timeout=15)
    elapsed = time.monotonic() - started

    assert state["long"]["words"]
    assert elapsed < READ_LIMIT_S + 5, f"the fallback took {elapsed:.1f} s"
    assert uploads_of(suite) == [], "a caption read that runs out sends no upload"
    assert len(summary_requests(suite)) == 2, "today's summary request follows the failed read"
    assert mock_call(suite, f"/__mock/client-captions?video={VIDEO}")["upload"] is None
