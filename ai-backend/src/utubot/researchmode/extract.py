"""Research mode extraction (plan 2.4): `trafilatura` (Apache-2.0, the optional extra `research`) gives
the main text, title and date of a page; the text is whitespace-folded and stored. Without the extra
installed, research reports "not installed" and no page is read."""

from __future__ import annotations

import re
from dataclasses import dataclass

try:
    import trafilatura

    INSTALLED = True
except ImportError:  # pragma: no cover - the extra is optional by design
    trafilatura = None  # type: ignore[assignment]
    INSTALLED = False

NOT_INSTALLED_TEXT = "not installed"
TITLE_MAX_CHARS = 200
DATE_MAX_CHARS = 40

_WHITESPACE = re.compile(r"\s+")


class NotInstalled(RuntimeError):
    """The `research` extra is missing: `uv sync --extra research` on the server."""


IMAGE_MAX_CHARS = 2048


@dataclass(frozen=True)
class PageText:
    title: str | None
    date: str | None
    text: str
    image: str | None = None


def fold(text: str) -> str:
    """Whitespace-folded text: every run of whitespace becomes one space, ends trimmed."""
    return _WHITESPACE.sub(" ", text or "").strip()


def _clean(value, limit: int) -> str | None:
    text = fold(str(value)) if value is not None else ""
    return text[:limit] or None


def extract(html: str, url: str) -> PageText:
    """The main text, title and date of one page; raises `NotInstalled` without the extra."""
    if not INSTALLED or trafilatura is None:
        raise NotInstalled(NOT_INSTALLED_TEXT)
    document = trafilatura.bare_extraction(html, url=url, with_metadata=True)
    if document is None:
        return PageText(None, None, "")
    return PageText(
        _clean(document.title, TITLE_MAX_CHARS),
        _clean(document.date, DATE_MAX_CHARS),
        fold(document.text or ""),
        _clean(getattr(document, "image", None), IMAGE_MAX_CHARS),
    )
