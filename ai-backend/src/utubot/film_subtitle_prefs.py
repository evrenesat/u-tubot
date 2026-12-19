"""The remembered subtitle choice of the films, per user: the account default and one choice per series or film.

Stored in ``film_prefs.subtitle_json`` (an additive column, ``''`` until the first save) as::

    {"default": {"on": true, "lang": "tr", "last": {"kind": "embedded", "lang": "tr", "release": ""}},
     "titles": {"<title id>": {"on": false, "lang": "", "last": null}}}

An empty ``lang`` is "no language of its own": the TV turns subtitles on in the viewer's subtitle language of
its settings (English when that is empty), so a document nobody chose keeps following the TV it is read on.

The TV keeps its own copy and sends this document on every change; the server only keeps the newest
one, validated and bounded. Nothing here names an address: a release is a label, never a URL.
"""

from __future__ import annotations

import json
import re
from typing import Any

MAX_TITLES = 500
MAX_TITLE_CHARS = 64
MAX_RELEASE_CHARS = 200
LANG_PATTERN = re.compile(r"^[a-z]{2,3}$")
KINDS = ("embedded", "addon")
# A user who never chose: on, in no language of its own (the TV turns them on in its subtitle language then)
DEFAULT_CHOICE: dict[str, Any] = {"on": True, "lang": "", "last": None}


class SubtitlePrefsError(ValueError):
    """A subtitle preference the server refuses; the message is for the TV."""


def _choice(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SubtitlePrefsError("A subtitle choice is an object.")
    on = value.get("on", True)
    lang = value.get("lang", "en")
    last = value.get("last")
    if not isinstance(on, bool):
        raise SubtitlePrefsError("on is true or false.")
    if not isinstance(lang, str) or (lang and not LANG_PATTERN.match(lang)):
        raise SubtitlePrefsError("lang is a two or three letter code.")
    if last is not None:
        if not isinstance(last, dict):
            raise SubtitlePrefsError("last is an object or null.")
        kind = last.get("kind")
        last_lang = last.get("lang", "")
        release = last.get("release", "")
        if kind not in KINDS:
            raise SubtitlePrefsError("last.kind is embedded or addon.")
        if not isinstance(last_lang, str) or (last_lang and not LANG_PATTERN.match(last_lang)):
            raise SubtitlePrefsError("last.lang is a two or three letter code.")
        if not isinstance(release, str) or len(release) > MAX_RELEASE_CHARS:
            raise SubtitlePrefsError("last.release is a short text.")
        last = {"kind": kind, "lang": last_lang, "release": release}
    return {"on": on, "lang": lang, "last": last}


def validate(document: Any) -> dict[str, Any]:
    """The document as stored, or {@link SubtitlePrefsError} for anything the TV should not have sent."""
    if not isinstance(document, dict):
        raise SubtitlePrefsError("The subtitle preferences are an object.")
    default = _choice(document.get("default", DEFAULT_CHOICE))
    titles_in = document.get("titles", {})
    if not isinstance(titles_in, dict):
        raise SubtitlePrefsError("titles is an object.")
    if len(titles_in) > MAX_TITLES:
        raise SubtitlePrefsError("Too many titles remembered.")
    titles: dict[str, dict[str, Any]] = {}
    for key, value in titles_in.items():
        if not isinstance(key, str) or not key or len(key) > MAX_TITLE_CHARS:
            raise SubtitlePrefsError("A title key is a short text.")
        titles[key] = _choice(value)
    return {"default": default, "titles": titles}


class SubtitlePrefs:
    """Reads and writes the subtitle document of a user (``film_prefs.subtitle_json``)."""

    def __init__(self, db: Any) -> None:
        self.db = db

    def get(self, user: str) -> dict[str, Any]:
        row = self.db.one("SELECT subtitle_json FROM film_prefs WHERE user=?", [user])
        text = row["subtitle_json"] if row else ""
        if not text:
            return {"default": dict(DEFAULT_CHOICE), "titles": {}}
        try:
            return validate(json.loads(text))
        except (ValueError, SubtitlePrefsError):
            return {"default": dict(DEFAULT_CHOICE), "titles": {}}

    def put(self, user: str, document: Any) -> dict[str, Any]:
        clean = validate(document)
        self.db.execute(
            "INSERT INTO film_prefs(user, subtitle_json) VALUES(?,?)"
            " ON CONFLICT(user) DO UPDATE SET subtitle_json=excluded.subtitle_json",
            [user, json.dumps(clean, separators=(",", ":"))],
        )
        return clean
