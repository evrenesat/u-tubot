"""The stream a viewer uses for a series, kept per user on the server (``film_stream_prefs``), so it survives a reinstall and every TV of the
user follows it.

The TV derives the signature from the stream it played (addon, provider, resolution class, codec, release group, file name pattern with the
episode number masked, season pack); the server only stores it. A signature is a small JSON object of the known keys below, nothing else.
"""

from __future__ import annotations

import json
from typing import Any

from .db import Database
from .film_states import IMDB_RE

SIGNATURE_KEYS = (
    "addon",
    "provider",
    "resolution",
    "codec",
    "group",
    "pattern",
    "pack",
    "manual",
)
MAX_VALUE_CHARS = 200
MAX_SIGNATURE_CHARS = 2000


class StreamPrefError(ValueError):
    """A request that is not a valid stream preference. The message is plain words."""


def clean_signature(value: Any) -> dict[str, Any]:
    """The known keys with short values; anything else is refused."""
    if not isinstance(value, dict) or not value:
        raise StreamPrefError("The signature is a JSON object.")

    clean: dict[str, Any] = {}

    for key, item in value.items():
        if key not in SIGNATURE_KEYS:
            raise StreamPrefError("Unknown signature key.")
        if key in ("pack", "manual"):
            if not isinstance(item, bool):
                raise StreamPrefError(f"{key} is true or false.")
            clean[key] = item
        elif key == "resolution":
            if isinstance(item, bool) or not isinstance(item, int) or item < 0 or item > 4320:
                raise StreamPrefError("resolution is a height in pixels.")
            clean[key] = item
        else:
            if not isinstance(item, str) or len(item) > MAX_VALUE_CHARS:
                raise StreamPrefError("A signature value is short text.")
            clean[key] = item

    if len(json.dumps(clean)) > MAX_SIGNATURE_CHARS:
        raise StreamPrefError("The signature is too long.")

    return clean


class FilmStreamPrefs:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def check_series(series: str) -> str:
        if not IMDB_RE.match(series or ""):
            raise StreamPrefError("The series id is not an IMDb id.")

        return series

    def get(self, user: str, series: str) -> dict[str, Any] | None:
        row = self.db.one(
            "SELECT signature, updated_ms FROM film_stream_prefs WHERE user=? AND series=?",
            [user, series],
        )

        if row is None:
            return None

        return {"signature": json.loads(row["signature"]), "updated_ms": int(row["updated_ms"])}

    def set(self, user: str, series: str, signature: Any, now_ms: int) -> dict[str, Any]:
        clean = clean_signature(signature)
        self.db.execute(
            "INSERT INTO film_stream_prefs(user,series,signature,updated_ms) VALUES(?,?,?,?)"
            " ON CONFLICT(user,series) DO UPDATE SET signature=excluded.signature, updated_ms=excluded.updated_ms",
            [user, series, json.dumps(clean, sort_keys=True), now_ms],
        )

        return {"signature": clean, "updated_ms": now_ms}

    def forget(self, user: str, series: str) -> bool:
        return (
            self.db.execute_rc(
                "DELETE FROM film_stream_prefs WHERE user=? AND series=?", [user, series]
            )
            > 0
        )
