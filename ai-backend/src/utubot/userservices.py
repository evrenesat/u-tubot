"""Per-user service secrets: the Real-Debrid token and the stream add-on address (Torrentio, Comet or MediaFusion).

They are edited on the web app's Account page ("Accounts and services") and delivered to the user's TV, which is the
only thing that uses them. Real-Debrid allows one IP at a time per account, so the server never makes a call with the
token (r22): it only stores the values, encrypted at rest, and forwards the plaintext to the TV that owns them over the
authenticated API. A caller sees only that a value is set and its last few characters, never the value itself, and
another user's secrets never leave their own row.

The storage mirrors ``userproviders`` (one row per user and key) but differs in two ways that follow from the TV being
the sole caller: the value is encrypted at rest rather than stored plain (it travels to the TV, so it is not safe to lie
next to the hashed keys the server keeps for its own calls), and reading it back returns the plaintext for the TV while
the masked view is what the web UI and the admin page show.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime
from typing import Any

from cryptography.fernet import Fernet

from .db import Database

# The service detail keys, in the order the web UI shows them. New details (IMDb, Trakt, ...) are added here.
REALDEBRID_TOKEN_KEY = "realdebrid_token"
ADDON_URL_KEY = "addon_url"
KNOWN_KEYS = (REALDEBRID_TOKEN_KEY, ADDON_URL_KEY)

# How many trailing characters the masked view shows of a stored value.
TRAILER_CHARS = 4
# A stored value must fit; the token and the add-on address are short.
MAX_VALUE_CHARS = 4096
# A Fernet token is a little larger than its plaintext; this bounds the encrypted row, hence the input.
MAX_CIPHER_CHARS = 8 * 1024 * 1024


class ServiceSecretsError(ValueError):
    """A stored value is unknown, empty, or too long to carry."""


def derive_key(secret: str) -> bytes:
    """A Fernet key (32 url-safe bytes) from the env-var secret, so any string works as the rest-encryption key."""
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())


class ServiceCipher:
    """Encrypts and decrypts a user's service secrets at rest. The key comes from the server environment, never from a
    stored value, a request or a log line."""

    def __init__(self, secret: str):
        self._fernet = Fernet(derive_key(secret))

    def encrypt(self, plaintext: str) -> str:
        token = self._fernet.encrypt(plaintext.encode()).decode()
        if len(token) > MAX_CIPHER_CHARS:
            raise ServiceSecretsError("the value is too large to store")
        return token

    def decrypt(self, token: str) -> str:
        return self._fernet.decrypt(token.encode()).decode()


class UserServices:
    """The service secrets each user has stored: encrypted at rest, masked on the describe view, plaintext only to their own TV."""

    def __init__(self, db: Database, cipher: ServiceCipher):
        self._db = db
        self._cipher = cipher

    def set(self, user: str, key: str, value: str | None) -> None:
        """Store or clear one of a user's service secrets. A null or empty value clears it."""
        if key not in KNOWN_KEYS:
            raise ServiceSecretsError(f"unknown service {key!r}")
        if value is None or not value.strip():
            self._db.execute_rc("DELETE FROM user_services WHERE user=? AND key=?", [user, key])
            return
        text = value.strip()
        if len(text) > MAX_VALUE_CHARS:
            raise ServiceSecretsError("the value is too long")
        now = datetime.now(UTC).timestamp()
        self._db.execute(
            "INSERT INTO user_services(user,key,value,updated_at) VALUES(?,?,?,?) ON CONFLICT(user,key) "
            "DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            [user, key, self._cipher.encrypt(text), now],
        )

    def remove(self, user: str, key: str) -> bool:
        return (
            self._db.execute_rc("DELETE FROM user_services WHERE user=? AND key=?", [user, key]) > 0
        )

    def clear(self, user: str) -> None:
        self._db.execute("DELETE FROM user_services WHERE user=?", [user])

    def get(self, user: str, key: str) -> str | None:
        row = self._db.one("SELECT value FROM user_services WHERE user=? AND key=?", [user, key])
        return self._cipher.decrypt(row["value"]) if row else None

    def get_all(self, user: str) -> dict[str, str]:
        """The plaintext values of a user's stored secrets, for their own TV."""
        out: dict[str, str] = {}
        for row in self._db.all("SELECT key, value FROM user_services WHERE user=?", [user]):
            out[row["key"]] = self._cipher.decrypt(row["value"])
        return out

    def describe(self, user: str) -> dict[str, dict[str, Any]]:
        """What the web UI and the admin page can show: for each stored key, that it is set and its last characters.
        Never the value itself."""
        out: dict[str, dict[str, Any]] = {}
        for row in self._db.all(
            "SELECT key, value, updated_at FROM user_services WHERE user=?", [user]
        ):
            plaintext = self._cipher.decrypt(row["value"])
            out[row["key"]] = {
                "set": True,
                "trailer": plaintext[-TRAILER_CHARS:] if plaintext else "",
                "updated_at": row["updated_at"],
            }
        return out

    def updated_at(self, user: str) -> float | None:
        row = self._db.one("SELECT MAX(updated_at) AS u FROM user_services WHERE user=?", [user])
        return row["u"] if row and row["u"] else None

    def list(self) -> list[str]:
        rows = self._db.all("SELECT DISTINCT user FROM user_services ORDER BY user")
        return [r["user"] for r in rows]
