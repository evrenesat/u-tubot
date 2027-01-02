"""Per-user secrets (Real-Debrid token, stream add-on address, the user's own AI provider key), encrypted at rest.

See `ai/WEB_SETTINGS_PLAN.md` section 6. AES-256-GCM with a fresh 96-bit nonce per write; the user and the
key name are the associated data, so a row cannot be moved to another user or field. The master key is 32
random bytes (base64) from an environment variable (`[security] secrets_key_env`), never from the config
file or the database. Without it nothing is stored and every secret route answers 503. A value never goes
to a log line, an error text, the audit or a response: the web gets only "set" and a short hint.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import time
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .db import Database
from .security import is_local_host

KEY_BYTES = 32
NONCE_BYTES = 12
HINT_CHARS = 4
MAX_VALUE_CHARS = 1000
MAX_PROVIDER_KEY_CHARS = 4096
MIN_TOKEN_CHARS = 8
NOT_SET_UP = "secret storage is not set up on this server"
PROVIDER_KEY = "provider.api_key"
RD_PROXY_URL = "films_rd_proxy_url"
RD_PROXY_LOGIN = ("films_rd_proxy_user", "films_rd_proxy_password")
# The film keys a TV is given: the Real-Debrid key, the add-on address, the tunnel address and its login.
FILM_SECRETS = ("films_rd_token", "films_addon_url", RD_PROXY_URL, *RD_PROXY_LOGIN)
RD_PROXY_SCHEMES = ("http", "socks5", "socks5h")
# A secret kept for one TV only is stored as `<name>@<device id>`; it wins over the user's own value on that TV.
DEVICE_SEP = "@"
# Delivered with the values, never stored: "1" when this TV must use the proxy (an address is set for it), else "0".
RD_PROXY_REQUIRED = "films_rd_proxy_required"
# The reserved value of `films_rd_proxy_url` kept for ONE TV: that TV goes direct although the user has a proxy.
RD_PROXY_DIRECT = "direct"
RD_PROXY_DIRECT_HINT = "(direct)"
VIA_WEB, VIA_TV, VIA_CLI, VIA_MIGRATION, VIA_ADMIN = "web", "tv", "cli", "migration", "admin"
# Revisions travel to the TV as a 32-bit signed integer; a clock in milliseconds is far above it and turns negative.
MAX_REV = 2**31 - 1


class SecretsUnavailable(RuntimeError):
    pass


class InvalidSecret(ValueError):
    pass


def new_master_key() -> str:
    return base64.b64encode(secrets.token_bytes(KEY_BYTES)).decode()


def parse_master_key(text: str | None) -> bytes | None:
    """The 32 key bytes of a base64 master key, or None when it is missing or malformed."""
    if not text:
        return None
    try:
        raw = base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if len(raw) == KEY_BYTES else None


def key_id_of(key: bytes) -> str:
    return hashlib.sha256(b"utubot-secret-key-id" + key).hexdigest()[:8]


def check_addon_url(value: str) -> str:
    """The stream add-on address: https, or http for a private host. Returns its host for display."""
    split = urlsplit(value.strip())
    host = split.hostname or ""
    if split.scheme not in ("http", "https") or not host:
        raise InvalidSecret("must be an https:// address")
    if split.scheme == "http" and not is_local_host(host):
        raise InvalidSecret("http is only allowed for a private host")
    return host


def check_rd_proxy_url(value: str) -> str:
    """The Real-Debrid proxy address: http, socks5 or socks5h with a host and a port. Returns the host for display."""
    try:
        split = urlsplit(value.strip())
        host, port = split.hostname or "", split.port
    except ValueError:
        raise InvalidSecret("must be http://host:port or socks5://host:port") from None
    if split.scheme not in RD_PROXY_SCHEMES or not host or not port or split.path not in ("", "/"):
        raise InvalidSecret("must be http://host:port or socks5://host:port")
    return host


def hint_of(name: str, value: str) -> str:
    """What the page may show: the last 4 characters of a token, only the host of an address, nothing of a login."""
    if name == RD_PROXY_URL and value == RD_PROXY_DIRECT:
        return RD_PROXY_DIRECT_HINT
    if name == RD_PROXY_URL:
        return check_rd_proxy_url(value)
    if name in RD_PROXY_LOGIN:
        return ""
    if name.endswith("addon_url"):
        return check_addon_url(value)
    return value[-HINT_CHARS:]


def check_secret(name: str, value: Any, *, device_level: bool = False) -> str:
    if not isinstance(value, str):
        raise InvalidSecret("must be text")
    if name == PROVIDER_KEY:  # kept exactly as given: its hash is shown to the user
        if not value or len(value) > MAX_PROVIDER_KEY_CHARS:
            raise InvalidSecret("not a usable key")
        return value
    value = value.strip()
    if not value or len(value) > MAX_VALUE_CHARS or any(c.isspace() for c in value):
        raise InvalidSecret(f"must be one word of at most {MAX_VALUE_CHARS} characters")
    if name == RD_PROXY_URL and value == RD_PROXY_DIRECT:
        if not device_level:
            raise InvalidSecret("direct can only be set for one TV, never for a user")
    elif name == RD_PROXY_URL:
        check_rd_proxy_url(value)
    elif name in RD_PROXY_LOGIN:
        return value  # a short proxy user or password is normal
    elif name.endswith("addon_url"):
        check_addon_url(value)
    elif len(value) < MIN_TOKEN_CHARS:
        raise InvalidSecret("too short")
    return value


class SecretStore:
    def __init__(
        self,
        db: Database,
        key: bytes | None,
        touch: Callable[[str], int] | None = None,
    ):
        self.db = db
        self._key = key
        self._aes = AESGCM(key) if key else None
        self.key_id = key_id_of(key) if key else None
        self._touch = touch  # raises the user's settings version and returns it

    @classmethod
    def from_env(cls, db: Database, env_name: str, touch=None) -> SecretStore:
        return cls(db, parse_master_key(os.environ.get(env_name)), touch)

    @property
    def available(self) -> bool:
        return self._aes is not None

    def _need(self) -> AESGCM:
        if self._aes is None:
            raise SecretsUnavailable(NOT_SET_UP)
        return self._aes

    @staticmethod
    def _aad(user: str, name: str) -> bytes:
        return f"{user}\0{name}".encode()

    # ---- writes -----------------------------------------------------------------------------

    def set(
        self,
        user: str,
        name: str,
        value: str,
        *,
        via: str,
        by: str | None = None,
        device_id: str | None = None,
        audit: bool = True,
        quiet: bool = False,
    ) -> dict[str, Any]:
        """Store a secret. `quiet` is for a secret no TV is given (the AI provider key): no revision change."""
        aes = self._need()
        base, sep, _ = name.partition(DEVICE_SEP)
        value = check_secret(base, value, device_level=bool(sep))
        hint = hint_of(base, value)
        existed = self._row(user, name) is not None
        nonce = os.urandom(NONCE_BYTES)
        cipher = aes.encrypt(nonce, value.encode(), self._aad(user, name))
        rev = 0 if quiet else self._bump(user)
        self.db.execute(
            "INSERT INTO user_secrets(user,key,nonce,ciphertext,key_id,last4,updated_at,rev)"
            " VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(user,key) DO UPDATE SET nonce=excluded.nonce,"
            " ciphertext=excluded.ciphertext, key_id=excluded.key_id, last4=excluded.last4,"
            " updated_at=excluded.updated_at, rev=excluded.rev",
            [user, name, nonce, cipher, self.key_id, hint, time.time(), rev],
        )
        if not quiet:
            self._set_user_rev(user, rev)
        if audit:
            self._audit(user, name, "set" if existed else None, "set", via, by, device_id)
        return self.describe_one(user, name)

    def delete(
        self,
        user: str,
        name: str,
        *,
        via: str,
        by: str | None = None,
        audit: bool = True,
        quiet: bool = False,
    ) -> bool:
        if self._row(user, name) is None:
            return False
        rev = 0 if quiet else self._bump(user)
        self.db.execute("DELETE FROM user_secrets WHERE user=? AND key=?", [user, name])
        if not quiet:
            self._set_user_rev(user, rev)
        if audit:
            self._audit(user, name, "set", "cleared", via, by, None)
        return True

    def copy(
        self,
        source: str,
        target: str,
        names: Iterable[str],
        *,
        via: str,
        by: str | None = None,
    ) -> list[str]:
        """Copy the named secrets from one user to another, encrypted again under the target user.

        Values never leave the store. Each copied key raises the target's settings version through the settings
        counter (never a clock-based revision) and records the usual audit row without a value. Returns the
        names that were set; a name the source does not hold is skipped.
        """
        copied: list[str] = []
        for name in names:
            value = self.get(source, name)
            if value is None:
                continue
            self.set(target, name, value, via=via, by=by)
            copied.append(name)
        return copied

    def set_for_device(
        self, user: str, device_id: str, name: str, value: str, *, via: str, by: str | None = None
    ) -> dict[str, Any]:
        """Keep a secret for one TV only (a TV of the same user keeps the user's own value or none)."""
        return self.set(user, self.device_key(name, device_id), value, via=via, by=by)

    def delete_for_device(
        self, user: str, device_id: str, name: str, *, via: str, by: str | None = None
    ) -> bool:
        return self.delete(user, self.device_key(name, device_id), via=via, by=by)

    @staticmethod
    def device_key(name: str, device_id: str) -> str:
        return f"{name}{DEVICE_SEP}{device_id}"

    def _bump(self, user: str) -> int:
        """Raise the user's settings version by one and return it; never fall back to a clock in milliseconds.

        The TV reads the secrets revision as a 32-bit signed number: a millisecond timestamp becomes negative
        and the TV believes the server holds no keys. Without the settings counter the store refuses.
        """
        if self._touch is None:
            raise SecretsUnavailable("secret revisions need the settings counter")
        rev = self._touch(user)
        if isinstance(rev, bool) or not isinstance(rev, int) or rev < 0 or rev > MAX_REV:
            raise SecretsUnavailable("the settings counter gave an unusable secret revision")
        return rev

    def _set_user_rev(self, user: str, rev: int) -> None:
        self.db.execute(
            "INSERT INTO user_secret_rev(user,rev) VALUES(?,?)"
            " ON CONFLICT(user) DO UPDATE SET rev=excluded.rev",
            [user, rev],
        )

    def _audit(self, user, name, old, new, via, by, device_id) -> None:
        # only the words "set" / "cleared" are ever written, never a value or a hint
        title_key = name if "." in name else f"secrets.{name}"
        self.db.execute(
            "INSERT INTO settings_audit(user,device_id,key,old_json,new_json,by_user,via,"
            "actor_device_id,at,outcome) VALUES(?,?,?,?,?,?,?,?,?,?)",
            [
                user,
                "",
                title_key,
                json.dumps(old),
                json.dumps(new),
                by,
                via,
                device_id,
                time.time(),
                "applied",
            ],
        )

    # ---- reads ------------------------------------------------------------------------------

    def _row(self, user: str, name: str):
        return self.db.one("SELECT * FROM user_secrets WHERE user=? AND key=?", [user, name])

    def get(self, user: str, name: str) -> str | None:
        """The clear value, for the server's own use and for a delivery to the user's TV only."""
        row = self._row(user, name)
        if row is None:
            return None
        return self._decrypt(user, name, row)

    def _decrypt(self, user: str, name: str, row) -> str:
        aes = self._need()
        if row["key_id"] != self.key_id:
            raise SecretsUnavailable("a secret was written with another master key")
        try:
            return aes.decrypt(row["nonce"], row["ciphertext"], self._aad(user, name)).decode()
        except InvalidTag as exc:
            raise SecretsUnavailable("a stored secret did not decrypt") from exc

    def rev(self, user: str) -> int:
        row = self.db.one("SELECT rev FROM user_secret_rev WHERE user=?", [user])
        return int(row["rev"]) if row else 0

    def describe_one(self, user: str, name: str) -> dict[str, Any]:
        row = self._row(user, name)
        if row is None:
            return {"key": name, "set": False}
        return {
            "key": name,
            "set": True,
            "last4": row["last4"],
            "updated_at": row["updated_at"],
        }

    def names(self, user: str) -> list[str]:
        return [
            r["key"]
            for r in self.db.all(
                "SELECT key FROM user_secrets WHERE user=? AND key!=? AND instr(key, ?)=0",
                [user, PROVIDER_KEY, DEVICE_SEP],
            )
        ]

    def device_names(self, user: str, device_id: str) -> list[str]:
        """The names kept for this TV only."""
        tail = f"{DEVICE_SEP}{device_id}"
        return [
            r["key"][: -len(tail)]
            for r in self.db.all(
                "SELECT key FROM user_secrets WHERE user=? AND substr(key, -?)=?",
                [user, len(tail), tail],
            )
        ]

    def is_direct(self, user: str, device_id: str) -> bool:
        """This TV was marked to go direct; read from the hint, so it needs no decryption."""
        row = self._row(user, self.device_key(RD_PROXY_URL, device_id))
        return row is not None and row["last4"] == RD_PROXY_DIRECT_HINT

    def effective(self, user: str, device_id: str, name: str) -> str | None:
        """What this TV is given for `name`: its own value, else the user's. A TV marked direct is given no
        proxy address, user or password, whatever the user holds."""
        if name in (RD_PROXY_URL, *RD_PROXY_LOGIN) and self.is_direct(user, device_id):
            return None
        own = self.get(user, self.device_key(name, device_id))
        return own if own is not None else self.get(user, name)

    def held(self, user: str, device_id: str) -> set[str]:
        """The names this TV is given a value for (no decryption)."""
        names = set(self.names(user)) | set(self.device_names(user, device_id))
        if self.is_direct(user, device_id):
            names -= {RD_PROXY_URL, *RD_PROXY_LOGIN}
        return names

    def rd_proxy_assignments(self) -> int:
        """How many addresses are kept (for a user or for one TV, a direct marker is none): a count only."""
        row = self.db.one(
            "SELECT COUNT(*) AS n FROM user_secrets WHERE (key=? OR key LIKE ?) AND last4!=?",
            [RD_PROXY_URL, f"{RD_PROXY_URL}{DEVICE_SEP}%", RD_PROXY_DIRECT_HINT],
        )
        return int(row["n"]) if row else 0

    def has_rd_proxy(self, user: str) -> bool:
        """The user keeps an address for the account or for any one TV (a direct marker is none)."""
        return (
            self.db.one(
                "SELECT 1 AS n FROM user_secrets WHERE user=? AND (key=? OR key LIKE ?) AND last4!=? LIMIT 1",
                [user, RD_PROXY_URL, f"{RD_PROXY_URL}{DEVICE_SEP}%", RD_PROXY_DIRECT_HINT],
            )
            is not None
        )

    def rd_proxy_required(self, user: str, device_id: str) -> bool:
        return RD_PROXY_URL in self.held(user, device_id)

    def rd_proxy_route(self, user: str, device_id: str) -> tuple[str, str]:
        """How this TV is told to reach Real-Debrid: ("proxy"|"direct", why), no value."""
        if self.is_direct(user, device_id):
            return "direct", "device marker"
        if self._row(user, self.device_key(RD_PROXY_URL, device_id)) is not None:
            return "proxy", "device value"
        if self._row(user, RD_PROXY_URL) is not None:
            return "proxy", "user value"
        return "direct", "nothing set"

    def delivered_to(self, user: str, devices: dict[str, str]) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT device_id, at FROM user_secret_deliveries WHERE user=? ORDER BY at DESC", [user]
        )
        return [
            {"id": r["device_id"], "device": devices[r["device_id"]], "at": r["at"]}
            for r in rows
            if r["device_id"] in devices
        ]

    def deliver(self, user: str, device_id: str, names: list[str]) -> dict[str, Any]:
        """The values of `names` for one of the user's own paired TVs, and a note of the delivery."""
        values = {}
        for name in names:
            value = self.effective(user, device_id, name)
            if value is not None:
                values[name] = value
        values[RD_PROXY_REQUIRED] = "1" if RD_PROXY_URL in values else "0"
        self.db.execute(
            "INSERT INTO user_secret_deliveries(user,device_id,at) VALUES(?,?,?)"
            " ON CONFLICT(user,device_id) DO UPDATE SET at=excluded.at",
            [user, device_id, time.time()],
        )
        return values

    def forget_device(self, device_id: str) -> None:
        self.db.execute("DELETE FROM user_secret_deliveries WHERE device_id=?", [device_id])
        self.db.execute(
            "DELETE FROM user_secrets WHERE substr(key, -?)=?",
            [len(device_id) + 1, f"{DEVICE_SEP}{device_id}"],
        )

    # ---- operations -------------------------------------------------------------------------

    def check(self) -> dict[str, int]:
        """Decrypt every row; counts only."""
        ok = bad = 0
        for row in self.db.all("SELECT * FROM user_secrets"):
            try:
                self._decrypt(row["user"], row["key"], row)
                ok += 1
            except SecretsUnavailable:
                bad += 1
        return {"ok": ok, "failed": bad}

    def rotate(self, new_key: bytes) -> int:
        """Re-encrypt every row with `new_key`; the caller then switches the environment variable."""
        new = AESGCM(new_key)
        new_id = key_id_of(new_key)
        rows = self.db.all("SELECT * FROM user_secrets")
        plain = [(r, self._decrypt(r["user"], r["key"], r).encode()) for r in rows]
        for row, value in plain:
            nonce = os.urandom(NONCE_BYTES)
            cipher = new.encrypt(nonce, value, self._aad(row["user"], row["key"]))
            self.db.execute(
                "UPDATE user_secrets SET nonce=?, ciphertext=?, key_id=? WHERE user=? AND key=?",
                [nonce, cipher, new_id, row["user"], row["key"]],
            )
        return len(plain)


SECRET_NAME = re.compile(r"^[a-z][a-z0-9_.]{0,63}$")
