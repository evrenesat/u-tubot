from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from . import speed
from .config import Config, UserConfig, UserPolicy, resolve_users
from .db import Database

TOKEN_BYTES = 32
TOKEN_PREFIX = "utb_"
ENROLLMENT_PREFIX = "etrk_"
PAIR_SALT = "utubot-pair:"
CONFIG_TOKEN_ID = "config"
SESSION_TOKEN_ID = "session"
VIA_PASSWORD = "password"
# The value every token sign-in stored BEFORE the device-token split: the row does not say
# whose token was pasted, so it is treated as device-originated.
VIA_TOKEN = "token"
VIA_TAILSCALE = "tailscale"
VIA_WEB_LOGIN = "web-login"
VIA_DEVICE_TOKEN = "device-token"
VIA_USER_TOKEN = "user-token"
KIND_DEVICE = "device"
KIND_SESSION = "session"
KIND_CONFIG = "config"
DEVICE_ORIGINATED_VIAS = frozenset({VIA_WEB_LOGIN, VIA_DEVICE_TOKEN, VIA_TOKEN})
# The extension sends the version of its manifest with every call (ai/CONTRACT.md, "Extension version").
EXTENSION_VERSION_HEADER = "X-Utubot-Extension-Version"
MAX_EXTENSION_VERSION_CHARS = 64
EXTENSION_VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z.+-]*$")


def clean_extension_version(value: str | None) -> str:
    """The version a browser reported as it is kept, or `""` when what arrived is not a version.

    A manifest version is short digits and separators (`0.3.1`, `0.3.1-1`); anything else is dropped rather
    than stored, so no junk reaches the admin listing, a log line or the database."""
    text = (value or "").strip()

    if not text or len(text) > MAX_EXTENSION_VERSION_CHARS:
        return ""

    return text if EXTENSION_VERSION_RE.match(text) else ""


class Unauthorized(Exception):
    pass


class Forbidden(Exception):
    pass


class VersionConflict(Exception):
    def __init__(self, version: int):
        super().__init__("settings changed")
        self.version = version


class PairError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class EnrollmentRedeem:
    """What a one-time enrollment link spent: the fresh device token, its user and the route it asked for."""

    token: str
    user: str
    device_id: str
    route: str = ""
    created_by: str = ""


@dataclass
class Principal:
    user: UserConfig
    token_id: str
    via: str | None = None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_code(code: str) -> str:
    return hashlib.sha256((PAIR_SALT + code).encode()).hexdigest()


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(TOKEN_BYTES)


USER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
USER_BLOCK = "[[users]]"


def normalize_user_name(name: str) -> str:
    """Sign-in form of a name: surrounding whitespace dropped, case folded."""
    return name.strip().casefold()


def check_user_name(name: str) -> str:
    if not isinstance(name, str) or not USER_NAME_RE.match(name):
        raise PairError(
            "user name: 1-32 characters from A-Z a-z 0-9 . _ -, starting with a letter or digit"
        )
    return name


def append_user(
    users_path: Path,
    name: str,
    token_hash: str,
    admin: bool = False,
    prime: bool = False,
) -> None:
    """Write (or replace) a user block in users.toml; an empty hash makes a password-only user."""
    check_user_name(name)
    users_path.parent.mkdir(parents=True, exist_ok=True)
    existing = users_path.read_text() if users_path.exists() else ""
    blocks = [b for b in existing.split(USER_BLOCK)[1:] if b.strip() and not _block_is(b, name)]
    extra = "admin = true\n" if admin else ""
    extra += "prime = true\n" if prime else ""
    blocks.append(f'\nname = "{name}"\ntoken_sha256 = "{token_hash}"\n{extra}')
    users_path.write_text("".join(f"{USER_BLOCK}{b}" for b in blocks))
    users_path.chmod(0o600)


def _block_is(block: str, name: str) -> bool:
    return re.search(rf'^name\s*=\s*"{re.escape(name)}"\s*$', block, re.MULTILINE) is not None


def users_file_names(users_path: Path) -> set[str]:
    if not users_path.exists():
        return set()
    return set(re.findall(r'^name\s*=\s*"([^"]*)"\s*$', users_path.read_text(), re.MULTILINE))


def set_user_admin(users_path: Path, name: str, admin: bool) -> bool:
    """Flip `admin` on a user block of users.toml; False when the file has no such user."""
    return _set_user_flag(users_path, name, "admin", admin)


def set_user_prime(users_path: Path, name: str, prime: bool) -> bool:
    """Flip `prime` on a user block of users.toml; False when the file has no such user."""
    return _set_user_flag(users_path, name, "prime", prime)


def _set_user_flag(users_path: Path, name: str, flag: str, value: bool) -> bool:
    if not users_path.exists():
        return False
    parts = users_path.read_text().split(USER_BLOCK)
    for idx in range(1, len(parts)):
        if not _block_is(parts[idx], name):
            continue
        block = re.sub(rf"^{flag}\s*=.*\n?", "", parts[idx], flags=re.MULTILINE)
        if value:
            block = re.sub(
                r'^(name\s*=\s*".*"\s*\n)',
                rf"\1{flag} = true\n",
                block,
                count=1,
                flags=re.MULTILINE,
            )
        parts[idx] = block
        users_path.write_text(USER_BLOCK.join(parts))
        users_path.chmod(0o600)
        return True
    return False


def describe_validation(exc: ValidationError) -> str:
    return "invalid policy: " + "; ".join(
        f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" if e["loc"] else e["msg"]
        for e in exc.errors()
    )


def build_policy(base: UserPolicy, override: dict) -> UserPolicy:
    """`base` with the user's override on top; the per-task `models` merge instead of replacing."""
    merged = {**base.model_dump(), **override}
    if "models" in override:
        merged["models"] = {**base.models, **(override["models"] or {})}
    return UserPolicy(**merged)


def merge_policy(base: UserPolicy, override: dict) -> UserPolicy:
    """Base policy with the user's runtime override; a stored value that no longer validates is skipped."""
    try:
        return build_policy(base, override)
    except ValidationError:
        policy = base
        for key, value in override.items():
            try:
                policy = build_policy(policy, {key: value})
            except ValidationError:
                continue
        return policy


class Auth:
    def __init__(self, cfg: Config, db: Database):
        self.cfg, self.db = cfg, db
        self._snapshot = list(cfg.users)
        self._mtime = self._stat()

    def _stat(self) -> float:
        path = self.cfg.users_path
        return path.stat().st_mtime if path.exists() else 0.0

    def _refresh(self) -> None:
        mtime = self._stat()
        if mtime != self._mtime:
            self._mtime = mtime
            declared = self.cfg.declared_users
            self.cfg.users = resolve_users(
                self.cfg, self._snapshot if declared is None else declared
            )

    def user_config(self, name: str) -> UserConfig | None:
        self._refresh()
        base = next((u for u in self.cfg.users if u.name == name), None)
        if base is None:
            return None
        override = self.policy_override(name)
        if not override:
            return base
        return base.model_copy(update={"policy": merge_policy(base.policy, override)})

    def find_user(self, name: str) -> UserConfig | None:
        """Look a typed name up: exact match first, else case-insensitive when unambiguous."""
        exact = self.user_config(name)
        if exact is not None or not isinstance(name, str):
            return exact
        folded = normalize_user_name(name)
        matches = [u.name for u in self.cfg.users if normalize_user_name(u.name) == folded]
        return self.user_config(matches[0]) if len(matches) == 1 else None

    def analysis_speed(self, name: str) -> str:
        """The owner's `analysis_speed`; `balanced` when the user is gone or has no policy."""
        user = self.user_config(name)
        return user.policy.analysis_speed if user is not None else speed.DEFAULT

    def policy_override(self, name: str) -> dict:
        row = self.db.one("SELECT json FROM policy_overrides WHERE user=?", [name])
        return json.loads(row["json"]) if row else {}

    def settings_version(self, name: str) -> tuple[int, float]:
        row = self.db.one("SELECT version, updated_at FROM policy_overrides WHERE user=?", [name])
        return (int(row["version"]), float(row["updated_at"])) if row else (0, 0.0)

    def write_override(self, name: str, override: dict, expected: int | None = None) -> int:
        """Store the user's sparse override and bump the version (one statement); returns the new version.

        With `expected`, the write happens only if the stored version still equals it
        (0 = no row yet); otherwise `VersionConflict` carries the current one.
        """
        payload, now = json.dumps(override), time.time()
        where, extra = (" AND version=?", [expected]) if expected is not None else ("", [])
        changed = self.db.execute_rc(
            "UPDATE policy_overrides SET json=?, version=version+1, updated_at=? WHERE user=?"
            + where,
            [payload, now, name, *extra],
        )
        if changed == 0 and expected in (None, 0):
            changed = self.db.execute_rc(
                "INSERT OR IGNORE INTO policy_overrides(user,json,version,updated_at)"
                " VALUES(?,?,1,?)",
                [name, payload, now],
            )
            if changed == 0 and expected is None:
                return self.write_override(name, override)
        if changed == 0:
            raise VersionConflict(self.settings_version(name)[0])
        return self.settings_version(name)[0]

    def touch_settings(self, name: str) -> None:
        """A setting kept outside the override row (prompt defaults) changed: bump the version."""
        if self.user_config(name) is not None:
            self.write_override(name, self.policy_override(name))

    def user_names(self) -> list[str]:
        self._refresh()
        return [u.name for u in self.cfg.users]

    def resolve(self, token: str | None) -> Principal:
        self._refresh()
        if not token:
            raise Unauthorized
        digest = hash_token(token)
        matched: str | None = None
        for user in self.cfg.users:
            if user.token_sha256 and hmac.compare_digest(user.token_sha256, digest):
                matched = user.name
        token_id = CONFIG_TOKEN_ID
        if matched is None:
            row = self.db.one(
                "SELECT id, user, token_sha256 FROM device_tokens WHERE token_sha256=?", [digest]
            )
            if row and hmac.compare_digest(row["token_sha256"], digest):
                matched, token_id = row["user"], row["id"]
                self.db.execute(
                    "UPDATE device_tokens SET last_used=? WHERE id=?", [time.time(), row["id"]]
                )
        if matched is None:
            raise Unauthorized
        user = self.user_config(matched)
        if user is None:
            raise Unauthorized
        return Principal(user, token_id)

    def set_policy(self, name: str, patch: dict) -> UserPolicy:
        user = self.user_config(name)
        if user is None:
            raise PairError("unknown user", 404)
        unknown = set(patch) - set(UserPolicy.model_fields)
        if unknown:
            raise PairError(f"unknown policy fields: {sorted(unknown)}")
        override = {**self.policy_override(name), **patch}
        base = self.base_policy(name)
        try:
            policy = build_policy(base, override)
        except ValidationError as exc:
            raise PairError(describe_validation(exc)) from exc
        self.write_override(name, override)
        return policy

    def base_policy(self, name: str) -> UserPolicy:
        """The user's policy before runtime overrides: defaults, `[default_policy]`, `[users.policy]`."""
        self._refresh()
        base = next((u for u in self.cfg.users if u.name == name), None)
        return base.policy if base else UserPolicy()

    def create_pair_code(self, name: str) -> tuple[str, int]:
        sec = self.cfg.security
        if self.user_config(name) is None:
            raise PairError("unknown user", 404)
        now = time.time()
        self.db.execute("DELETE FROM pair_codes WHERE expires_at < ? OR used=1", [now])
        for _ in range(20):
            code = str(secrets.randbelow(10**sec.pair_code_digits)).zfill(sec.pair_code_digits)
            if not self.db.one("SELECT 1 FROM pair_codes WHERE code_sha256=?", [hash_code(code)]):
                break
        self.db.execute(
            "INSERT INTO pair_codes(id,user,code_sha256,expires_at,created_at) VALUES(?,?,?,?,?)",
            [uuid.uuid4().hex[:12], name, hash_code(code), now + sec.pair_code_ttl_s, now],
        )
        return code, sec.pair_code_ttl_s

    def _locked(self, ip: str, now: float) -> bool:
        sec = self.cfg.security
        per_ip = self.db.one(
            "SELECT COUNT(*) c FROM pair_failures WHERE ip=? AND ts>?",
            [ip, now - sec.pair_lockout_s],
        )["c"]
        if per_ip >= sec.pair_lockout_failures:
            return True
        total = self.db.one(
            "SELECT COUNT(*) c FROM pair_failures WHERE ts>?", [now - sec.pair_global_window_s]
        )["c"]
        return total >= sec.pair_global_failures

    def redeem(self, code: str, device: str, ip: str) -> tuple[str, str]:
        sec = self.cfg.security
        now = time.time()
        self.db.execute("DELETE FROM pair_failures WHERE ts < ?", [now - sec.pair_global_window_s])
        if self._locked(ip, now):
            raise PairError("too many failed attempts", 429)
        digest = hash_code(code.strip())
        row = self.db.one(
            "SELECT id, user, code_sha256 FROM pair_codes WHERE code_sha256=? AND used=0"
            " AND expires_at>?",
            [digest, now],
        )
        claimed = bool(row and hmac.compare_digest(row["code_sha256"], digest))
        if claimed:
            claimed = (
                self.db.execute_rc(
                    "UPDATE pair_codes SET used=1 WHERE id=? AND used=0", [row["id"]]
                )
                == 1
            )
        if not claimed:
            self.db.execute("INSERT INTO pair_failures(ip,ts) VALUES(?,?)", [ip, now])
            raise PairError("invalid or expired code", 403)
        count = self.db.one("SELECT COUNT(*) c FROM device_tokens WHERE user=?", [row["user"]])["c"]
        if count >= sec.max_devices_per_user:
            raise PairError("device limit reached; revoke one first", 409)
        token = new_token()
        label = " ".join(device.split())[: sec.max_device_name_chars] or "device"
        self.db.execute(
            "INSERT INTO device_tokens(id,user,token_sha256,device,created_at) VALUES(?,?,?,?,?)",
            [uuid.uuid4().hex[:12], row["user"], hash_token(token), label, now],
        )
        return token, row["user"]

    def create_enrollment(
        self, name: str, device: str = "TV", route: str = "", created_by: str = ""
    ) -> tuple[str, int]:
        """A one-time link that pairs a TV and applies this server's setup in a single step.

        The link carries a secret (`etrk_...`) that becomes a device token when opened, so it lives
        only `enrollment_ttl_s` and is spent once. A signed-in admin makes it from the web UI for a
        named device; the TV fetches the link as its setup file (`GET /enroll/{token}`). `route` is
        `tunnel` or `direct` for a TV made for another account (direct marks that TV at redemption),
        empty for an ordinary link.
        """
        sec = self.cfg.security
        if self.user_config(name) is None:
            raise PairError("unknown user", 404)
        if route not in ("", "tunnel", "direct"):
            raise PairError("route must be tunnel or direct", 400)
        now = time.time()
        token = ENROLLMENT_PREFIX + secrets.token_urlsafe(TOKEN_BYTES)
        label = " ".join(device.split())[: sec.max_device_name_chars] or "TV"
        self.db.execute("DELETE FROM enrollments WHERE expires_at<? OR used=1", [now])
        self.db.execute(
            "INSERT INTO enrollments(id,user,token_sha256,device,created_at,expires_at,used,route,"
            "created_by) VALUES(?,?,?,?,?,?,0,?,?)",
            [
                uuid.uuid4().hex[:12],
                name,
                hash_token(token),
                label,
                now,
                now + sec.enrollment_ttl_s,
                route,
                created_by[: sec.max_device_name_chars],
            ],
        )
        return token, sec.enrollment_ttl_s

    def redeem_enrollment(self, token: str) -> EnrollmentRedeem:
        """Spend a one-time enrollment link and return a fresh device token, its user and its route.

        The claim is atomic (`UPDATE ... WHERE used=0`), so a double open spends it once. The device
        limit is checked before the claim, so a full account does not burn the link.
        """
        sec = self.cfg.security
        if not token or not token.startswith(ENROLLMENT_PREFIX):
            raise PairError("invalid or expired link", 403)
        now = time.time()
        row = self.db.one(
            "SELECT id,user,device,route,created_by FROM enrollments WHERE token_sha256=? AND used=0"
            " AND expires_at>?",
            [hash_token(token), now],
        )
        if row is None:
            raise PairError("invalid or expired link", 403)
        count = self.db.one("SELECT COUNT(*) c FROM device_tokens WHERE user=?", [row["user"]])["c"]
        if count >= sec.max_devices_per_user:
            raise PairError("device limit reached; revoke one first", 409)
        claimed = (
            self.db.execute_rc(
                "UPDATE enrollments SET used=1, used_at=? WHERE id=? AND used=0", [now, row["id"]]
            )
            == 1
        )
        if not claimed:
            raise PairError("invalid or expired link", 403)
        device_token = new_token()
        device_id = uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO device_tokens(id,user,token_sha256,device,created_at) VALUES(?,?,?,?,?)",
            [device_id, row["user"], hash_token(device_token), row["device"], now],
        )
        return EnrollmentRedeem(
            device_token, row["user"], device_id, row["route"], row["created_by"]
        )

    def device_id_of(self, principal: Principal | None) -> str | None:
        """The paired device behind a request, or None for a config token or a browser session."""
        if principal is None or principal.token_id == CONFIG_TOKEN_ID:
            return None
        row = self.db.one("SELECT id FROM device_tokens WHERE id=?", [principal.token_id])
        return row["id"] if row else None

    def principal_kind(self, principal: Principal | None) -> str | None:
        """The kind a route can branch on: `KIND_DEVICE`, a paired TV's token, which keeps its own
        device channel and the user's own routes; `KIND_SESSION`, a browser cookie, which may use the
        browser-only settings and secrets routes when a password or a Tailscale sign-in made it;
        `KIND_CONFIG`, a config or user token, which is treated as a browser. None with no principal."""
        if principal is None:
            return None
        if principal.token_id == CONFIG_TOKEN_ID:
            return KIND_CONFIG
        if principal.token_id == SESSION_TOKEN_ID:
            return KIND_SESSION
        return KIND_DEVICE

    def is_web_login_session(self, principal: Principal | None) -> bool:
        """A browser session whose stored `via` is device-originated (a one-time web-login link, a
        pasted paired device's token, or a token pasted before the split): it is not a password
        sign-in, so it does not get the browser powers (`is_device_originated`)."""
        return (
            principal is not None
            and principal.token_id == SESSION_TOKEN_ID
            and principal.via in DEVICE_ORIGINATED_VIAS
        )

    def is_device_originated(self, principal: Principal | None) -> bool:
        """A caller the browser-only settings and secrets routes refuse: a paired TV's token, or a
        browser session device-originated by its stored `via` (web-login, a pasted device token, or
        the old token value). A config or user token and a password or Tailscale sign-in are not
        device-originated."""
        if principal is None:
            return False
        if principal.token_id == SESSION_TOKEN_ID:
            return self.is_web_login_session(principal)
        if principal.token_id == CONFIG_TOKEN_ID:
            return False
        return self.device_id_of(principal) is not None

    def list_devices(self, user: str | None = None) -> list[dict]:
        sql = "SELECT id,user,device,created_at,last_used FROM device_tokens"
        rows = self.db.all(
            sql + (" WHERE user=?" if user else "") + " ORDER BY created_at", [user] if user else []
        )
        return [dict(r) for r in rows]

    def record_extension_version(self, token_id: str, version: str) -> bool:
        """Note the extension version a paired browser runs and when it last said so.

        Only a paired device's token has a row to write, and only a plain version is kept; the last report
        is the one that stands. True when a row was written."""
        clean = clean_extension_version(version)

        if not clean:
            return False

        return (
            self.db.execute_rc(
                "UPDATE device_tokens SET ext_version=?, ext_seen_at=? WHERE id=?",
                [clean, time.time(), token_id],
            )
            > 0
        )

    def browsers(self, user: str | None = None) -> list[dict]:
        """The paired browsers: the device tokens that have reported an extension version, newest report first.

        A TV, the phone and a browser that has not called since the columns were added are not in it: they
        have no reported version to compare with a release. The device rows of `list_devices` stay as they
        were, so no client that reads them sees a new key."""
        sql = (
            "SELECT id,user,device,ext_version,ext_seen_at,created_at,last_used FROM device_tokens"
            " WHERE ext_version<>''"
        )
        rows = self.db.all(
            sql + (" AND user=?" if user else "") + " ORDER BY ext_seen_at DESC",
            [user] if user else [],
        )
        return [dict(r) for r in rows]

    def revoke(self, device_id: str, user: str | None = None) -> bool:
        """Delete a device token (and its voice consent); with `user`, only one that user owns."""
        if user is None:
            gone = self.db.execute_rc("DELETE FROM device_tokens WHERE id=?", [device_id]) > 0
        else:
            gone = (
                self.db.execute_rc(
                    "DELETE FROM device_tokens WHERE id=? AND user=?", [device_id, user]
                )
                > 0
            )
        if gone:
            self.db.execute("DELETE FROM device_voice WHERE device_id=?", [device_id])
            self.db.execute("DELETE FROM screen_state WHERE device_id=?", [device_id])
            for table in ("settings_values", "settings_rev", "device_settings_state"):
                self.db.execute(f"DELETE FROM {table} WHERE device_id=?", [device_id])
        return gone
