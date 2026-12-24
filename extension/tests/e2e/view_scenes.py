"""The view states the e2e tests and the screenshot scenes are fed through the test-only hook, and the way they are
fed: the test puts a view state in `data-utubot-view` on the root element, the content script draws it into the host's
body and answers in `data-utubot-drawn` (and `data-utubot-calls` for what the handlers spent). Every state is a plain
`{ short, long }` view state of `src/content/ui/view.js` — the shapes `src/shared/panelmodel.js` publishes — so a
scene is data and nothing else. No test contacts YouTube or any other service.
"""

import json

from selenium.webdriver.support.ui import WebDriverWait

HOST = "utubot-host"
PAGE = "www/watch-live.html"
VIEW_ATTR = "data-utubot-view"
DRAWN_ATTR = "data-utubot-drawn"
CALLS_ATTR = "data-utubot-calls"
EXPAND = """
const keys = Object.keys(sessionStorage);
if (keys.length !== 1) {
  throw new Error("expected one sessionStorage key, found " + keys.length);
}
sessionStorage.setItem(keys[0], "false");
"""

PROMPTS = [
    {"key": "summary", "label": "Summary"},
    {"key": "brief", "label": "Brief"},
    {"key": "plain", "label": "Plain"},
]

SHORT_READY = {
    "phase": "ready",
    "promptLabel": "Panel",
    "text": "→ A calm, well-shot film with a slow first act\nand a last act worth the wait",
}

LONG_READY = {
    "phase": "ready",
    "promptLabel": "Summary",
    "source": "backend",
    "text": "A calm, well-shot film with a slow first act and a last act worth the wait.\n\n"
    "The first hour sets the town and its people; the last act pays it back.\n"
    "Worth watching for the direction alone.",
    "prompts": PROMPTS,
    "selectedKey": "summary",
    "keptKey": "brief",
}

SCENES = {
    "ready-both": {"short": SHORT_READY, "long": LONG_READY},
    "loading": {
        "short": SHORT_READY,
        "long": {"phase": "loading", "promptLabel": "Summary", "prompts": PROMPTS, "selectedKey": "brief", "keptKey": "brief"},
    },
    "pending-with-retry": {
        "short": SHORT_READY,
        "long": {"phase": "pending", "promptLabel": "Summary", "prompts": PROMPTS, "selectedKey": "summary", "keptKey": "brief"},
    },
    "needs-transcript": {
        "short": {"phase": "needs_transcript", "promptLabel": "Panel", "message": "This video has no captions yet.", "canTranscribe": True},
        "long": {
            "phase": "needs_transcript",
            "promptLabel": "Summary",
            "message": "This video has no captions. Its audio can be transcribed in the background.",
            "canTranscribe": True,
            "estimateMinutes": 4,
            "prompts": PROMPTS,
            "selectedKey": "summary",
            "keptKey": "brief",
        },
    },
    "transcribing-40": {
        "short": {"phase": "transcribing", "promptLabel": "Panel", "progressPercent": 40, "estimateMinutes": 4},
        "long": {
            "phase": "transcribing",
            "promptLabel": "Summary",
            "progressPercent": 40,
            "estimateMinutes": 4,
            "prompts": PROMPTS,
            "selectedKey": "summary",
            "keptKey": "brief",
        },
    },
    "delayed-countdown": {
        "short": SHORT_READY,
        "long": {
            "phase": "delayed",
            "promptLabel": "Summary",
            "error": "YouTube is slowing us down",
            "retryInSec": 42,
            "prompts": PROMPTS,
            "selectedKey": "summary",
            "keptKey": "brief",
        },
    },
    "failed-with-reason": {
        "short": SHORT_READY,
        "long": {
            "phase": "failed",
            "promptLabel": "Summary",
            "reason": "This video is private, so it has no summary.",
            "canRetry": False,
            "prompts": PROMPTS,
            "selectedKey": "summary",
            "keptKey": "brief",
        },
    },
    "failed-retry": {
        "short": SHORT_READY,
        "long": {
            "phase": "failed",
            "promptLabel": "Summary",
            "error": "HTTP 503",
            "canRetry": True,
            "prompts": PROMPTS,
            "selectedKey": "summary",
            "keptKey": "brief",
        },
    },
    # The three typed errors of the background: the model publishes the code and the status, and the view words them
    "not-paired": {
        "long": {"phase": "problem", "code": "not_paired", "status": 401, "retryInSec": 0},
    },
    "unreachable": {
        "long": {"phase": "problem", "code": "unreachable", "retryInSec": 0},
    },
    "rate-limited": {
        "long": {"phase": "problem", "code": "rate_limited", "status": 429, "retryInSec": 30},
    },
    "long-text": {
        "short": SHORT_READY,
        "long": {
            **LONG_READY,
            # A 6000 character summary: the block scrolls inside itself instead of pushing the panel down the page
            "text": "\n\n".join(
                f"Paragraph {n}: the summary runs long on purpose, so the block scrolls inside itself instead of "
                f"pushing the rest of the panel down the page."
                for n in range(1, 44)
            ),
        },
    },
}


def wait_host(driver, timeout=5):
    WebDriverWait(driver, timeout).until(lambda d: d.execute_script(f"return !!document.querySelector('{HOST}')"))


def attribute(driver, name):
    return driver.execute_script(f"return document.documentElement.getAttribute('{name}')")


def draw(driver, state):
    """Feeds one view state through the hook and answers with what was drawn"""
    driver.execute_script(f"document.documentElement.setAttribute('{VIEW_ATTR}', arguments[0])", json.dumps(state))
    WebDriverWait(driver, 5).until(lambda d: attribute(d, DRAWN_ATTR) is not None)

    return json.loads(attribute(driver, DRAWN_ATTR))


def calls(driver):
    said = attribute(driver, CALLS_ATTR)

    return json.loads(said) if said else []


def open_page(driver, suite, dark=False):
    """The watch fixture with the host mounted and its body open"""
    driver.get(suite.fixture(PAGE + ("?dark=1" if dark else "")))
    wait_host(driver)
    driver.execute_script(EXPAND)
    driver.refresh()
    wait_host(driver)


def open_view(driver, suite, state, dark=False):
    open_page(driver, suite, dark)

    return draw(driver, state)