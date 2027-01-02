"""An account and its one TV made for someone else (UTB-4014).

The flow makes a new user, copies only the chosen film keys from an existing account without ever returning
their values, and gives one one-time enrollment link for the TV. History, Stremio and YouTube stay separate
because nothing else of the source account is copied. The TV's route is kept on the enrollment link: `direct`
marks that TV to skip the shared tunnel at redemption, `tunnel` lets the user-level tunnel apply.
"""

from __future__ import annotations

from typing import Any

from .auth import Auth, PairError
from .config import Config
from .db import Database
from .secretstore import FILM_SECRETS, NOT_SET_UP, SecretsUnavailable
from .webauth import WebAuth

ROUTES = ("tunnel", "direct")


def add_tv_account(
    cfg: Config,
    db: Database,
    auth: Auth,
    webauth: WebAuth,
    secrets: Any,
    *,
    source: str,
    name: str,
    keys: list[str],
    device: str = "TV",
    route: str = "tunnel",
    revoke_device_id: str | None = None,
    via: str = "admin",
    by: str | None = None,
) -> dict[str, Any]:
    """Create `name`, share `keys` from `source` and return one enrollment link for its TV.

    Nothing of the source account other than the named film keys moves. A missing key, an unknown source,
    an existing target, an unknown old device or an unusable route is refused before anything is changed.
    The old device token, when given, must belong to the source account and is revoked after the link is made.
    """
    if auth.user_config(source) is None:
        raise PairError("unknown source user", 404)
    if route not in ROUTES:
        raise PairError("route must be tunnel or direct", 400)

    ordered: list[str] = []
    seen: set[str] = set()
    for key in keys:
        if key not in FILM_SECRETS:
            raise PairError(f"unknown film key {key}", 400)
        if key not in seen:
            seen.add(key)
            ordered.append(key)
    if not ordered:
        raise PairError("choose at least one film key", 400)

    if secrets is None or not secrets.available:
        raise SecretsUnavailable(NOT_SET_UP)
    for key in ordered:
        if not secrets.describe_one(source, key)["set"]:
            raise PairError(f"{source} has no {key} to share", 400)
        secrets.get(
            source, key
        )  # verify it decrypts before creating anything; the value is discarded

    if revoke_device_id:
        old = db.one("SELECT id,user FROM device_tokens WHERE id=?", [revoke_device_id])
        if old is None:
            raise PairError("unknown device", 404)
        if old["user"] != source:
            raise PairError(
                f"device {revoke_device_id} belongs to {old['user']}, not {source}", 400
            )

    webauth.create_user(name, False, None, False)
    shared = secrets.copy(source, name, ordered, via=via, by=by)
    token, ttl = auth.create_enrollment(name, device, route=route, created_by=by or "")
    revoked = None
    if revoke_device_id:
        auth.revoke(revoke_device_id)
        secrets.forget_device(revoke_device_id)
        revoked = revoke_device_id

    base = cfg.server.public_base_url.rstrip("/")
    label = " ".join(device.split())[: cfg.security.max_device_name_chars] or "TV"
    return {
        "user": name,
        "source": source,
        "shared": shared,
        "device": label,
        "route": route,
        "link": f"{base}/enroll/{token}",
        "expires_in_s": ttl,
        "revoked": revoked,
    }
