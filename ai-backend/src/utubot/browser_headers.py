"""The request identity of a browser, sent to the open web and to film hosts that refuse a bare client (a CDN answers 403)."""

from __future__ import annotations

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
ACCEPT_LANGUAGE = "en-US,en;q=0.9"


def browser_headers(accept: str = "*/*") -> dict[str, str]:
    return {"User-Agent": BROWSER_USER_AGENT, "Accept": accept, "Accept-Language": ACCEPT_LANGUAGE}
