"""The summary view on the watch fixture, drawn through the test-only hook of the test variant: every state of
`view_scenes.py`, what the hook drew, and a real Tab and Enter on one of its buttons. No test contacts YouTube.
"""

import json

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

from view_scenes import HOST, SCENES, calls, draw, open_page, open_view

BAR_BUTTONS = 4  # the video and the owner link precede the host's bar (Summarize and the chevron) before the body's buttons


def kinds(drawn):
    return [action["kind"] for action in drawn["actions"]]


def test_the_hook_draws_both_ready_blocks_with_the_prompt_list_and_the_source_line(suite):
    drawn = open_view(suite.driver, suite, SCENES["ready-both"])

    assert drawn["short"]["label"] == "Panel"
    assert drawn["short"]["lead"].startswith("→ ")
    assert drawn["short"]["text"].startswith("and a last act")
    assert drawn["long"]["heading"] == "Summary"
    assert drawn["long"]["text"].startswith("A calm, well-shot film")
    assert drawn["long"]["source"] == "Summary · Source: backend"
    assert drawn["state"] is None
    assert drawn["copy"] == "Copy"
    assert [(prompt["label"], prompt["selected"], prompt["kept"]) for prompt in drawn["long"]["prompts"]] == [
        ("Summary", True, False),
        ("Brief", False, True),
        ("Plain", False, False),
    ]
    assert kinds(drawn) == []
    assert [button["tag"] for button in drawn["buttons"]] == ["BUTTON"] * len(drawn["buttons"])
    assert all(button["type"] == "button" and button["tabIndex"] >= 0 for button in drawn["buttons"])


def test_every_scene_draws_its_own_state(suite):
    driver = suite.driver
    expectations = {
        "loading": ({"text": "Summarizing…", "working": True}, []),
        "pending-with-retry": ({"text": "The backend is still working on it", "working": True}, ["retry"]),
        "needs-transcript": (None, ["transcribe"]),
        "transcribing-40": ({"text": "Transcribing… 40% (~4 min)", "working": True}, []),
        "delayed-countdown": (None, ["retry"]),
        "failed-with-reason": (None, []),
        "failed-retry": (None, ["retry"]),
        "not-paired": (None, ["settings"]),
        "unreachable": (None, ["retry"]),
        "rate-limited": (None, []),
    }

    for scene, (state, actions) in expectations.items():
        drawn = open_view(driver, suite, SCENES[scene])

        assert kinds(drawn) == actions, scene

        if state is not None:
            assert drawn["state"] == state, scene


def test_the_words_of_a_state_are_what_the_backend_said_or_what_the_code_words(suite):
    driver = suite.driver

    assert open_view(driver, suite, SCENES["needs-transcript"])["long"]["words"] == (
        "This video has no captions. Its audio can be transcribed in the background."
    )
    assert open_view(driver, suite, SCENES["failed-with-reason"])["long"]["words"] == "This video is private, so it has no summary."
    assert "Retrying in 42 s" in open_view(driver, suite, SCENES["delayed-countdown"])["long"]["words"]
    assert open_view(driver, suite, SCENES["not-paired"])["long"]["words"] == "Pair with your server first"
    assert open_view(driver, suite, SCENES["unreachable"])["long"]["words"] == "can't connect to the server"
    assert open_view(driver, suite, SCENES["rate-limited"])["long"]["words"] == "The server is limiting requests. Retrying in 30 s"


def test_the_transcribe_button_carries_the_estimated_minutes(suite):
    drawn = open_view(suite.driver, suite, SCENES["needs-transcript"])

    assert drawn["actions"][0]["label"] == "Transcribe in background (~4 min)"


def test_a_long_summary_scrolls_inside_its_block_and_the_text_is_selectable(suite):
    drawn = open_view(suite.driver, suite, SCENES["long-text"])

    assert len(SCENES["long-text"]["long"]["text"]) > 5000
    assert drawn["long"]["scrolls"] is True
    assert drawn["long"]["maxHeight"] not in (None, "none")
    assert drawn["long"]["selectable"] == "text"


def test_a_real_tab_reaches_a_button_of_the_body_and_a_real_enter_spends_it(suite):
    driver = suite.driver

    open_page(driver, suite)
    draw(driver, {"long": {"phase": "pending"}})
    driver.execute_script("document.activeElement.blur()")

    for _ in range(BAR_BUTTONS + 1):
        ActionChains(driver).send_keys(Keys.TAB).perform()

    ActionChains(driver).send_keys(Keys.ENTER).perform()

    assert calls(driver) == ["retry"]


def test_nothing_the_view_drew_holds_the_backend_address(suite):
    driver = suite.driver
    drawn = open_view(suite.driver, suite, SCENES["ready-both"])

    assert "127.0.0" not in json.dumps(drawn)
    assert driver.execute_script(f"return document.querySelector('{HOST}').shadowRoot") is None