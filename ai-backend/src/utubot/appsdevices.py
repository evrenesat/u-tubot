"""The admin's "Apps and devices" view: the published app channels and every device that reported its app version.

A device's installed version is the newest one it reported (its settings sync, a report with an app version, or the
extension version header); its kind is "phone", "TV" or "extension". A browser extension reports through
`device_tokens.ext_version`/`ext_seen_at`; a device that never reported is kind "device". Nothing here reads a
secret: device names, versions, times and the published notes only.
"""

from __future__ import annotations

import re
from typing import Any

from . import appchannel, changelog
from .config import Config
from .db import Database

PHONE_FLAVOR = "phone"
TV_FLAVOR = "tv"
UP_TO_DATE = "up to date"
UPDATE_AVAILABLE = "update available"
UNKNOWN = "unknown"
PHONE_NAME_RE = re.compile(r"phone", re.IGNORECASE)


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version.split("+")[0].split("-")[0]))


def compare(installed: str, latest: str) -> int:
    """-1 when installed is older than latest, 0 when equal, 1 when newer; 0 when either is unknown (no claim is made)."""
    if not installed or not latest:
        return 0
    a, b = _version_key(installed), _version_key(latest)
    if not a or not b:
        return 0
    width = max(len(a), len(b))
    a, b = a + (0,) * (width - len(a)), b + (0,) * (width - len(b))
    return (a > b) - (a < b)


def _channel_notes(value: object) -> str:
    """The channel's changelog lines joined with newlines; a malformed manifest leaves the notes out."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return ""
    return "\n".join(value)


def channel_summary(cfg: Config, db: Database) -> dict[str, Any]:
    """The latest published version of the phone, TV and extension channel, with its time and notes."""
    phone_feed = appchannel.load_phone_feed(cfg)
    if phone_feed is not None:
        changelog.record_phone_release(db, phone_feed, appchannel.phone_feed_time(cfg))
    history = changelog.phone_history(db, limit=1)
    phone = {
        "published": phone_feed is not None,
        "version_name": phone_feed["versionName"] if phone_feed else None,
        "version_code": phone_feed["versionCode"] if phone_feed else None,
        "published_at": history[0]["date"] if history else None,
        "notes_title": phone_feed.get("notes_title", "") if phone_feed else "",
        "notes": (
            (phone_feed.get("notes") or "\n".join(phone_feed.get("changelog", []) or []))
            if phone_feed
            else ""
        ),
    }
    tv_info = appchannel.channel_info(cfg)
    tv = {
        "published": tv_info.get("published", False),
        "version_name": tv_info.get("version_name"),
        "version_code": tv_info.get("version_code"),
        "published_at": tv_info.get("published_at"),
        "notes_title": "",
        "notes": _channel_notes(tv_info.get("changelog")),
    }
    ext_info = appchannel.extension_info(cfg)
    extension = {
        "published": ext_info.get("published", False),
        "version_name": ext_info.get("version_name"),
        "version_code": None,
        "published_at": ext_info.get("published_at"),
        "notes_title": "",
        "notes": "",
    }
    return {"phone": phone, "tv": tv, "extension": extension}


def _latest_reports(db: Database) -> dict[str, Any]:
    """Each device's newest report that carries an app version; a later report without one never clears it."""
    rows = db.all(
        "SELECT device_id, MAX(id) AS id FROM device_reports "
        "WHERE device_id != '' AND app_version <> '' GROUP BY device_id"
    )
    out: dict[str, Any] = {}
    for row in rows:
        report = db.one(
            "SELECT device_id, received_at, app_version, app_flavor AS flavor FROM device_reports WHERE id=?",
            [row["id"]],
        )
        out[report["device_id"]] = {
            "received_at": report["received_at"],
            "app_version": report["app_version"],
            "flavor": report["flavor"],
        }
    return out


def _report_activity(db: Database) -> dict[str, Any]:
    """Each device's newest report of any kind: when it was last seen and the flavor it named."""
    rows = db.all(
        "SELECT device_id, MAX(id) AS id FROM device_reports WHERE device_id != '' GROUP BY device_id"
    )
    out: dict[str, Any] = {}
    for row in rows:
        report = db.one(
            "SELECT device_id, received_at, app_flavor AS flavor FROM device_reports WHERE id=?",
            [row["id"]],
        )
        out[report["device_id"]] = {
            "received_at": report["received_at"],
            "flavor": report["flavor"],
        }
    return out


def _settings_state(db: Database) -> dict[str, Any]:
    rows = db.all(
        "SELECT device_id, last_sync_at, app_version FROM device_settings_state WHERE last_sync_at IS NOT NULL"
    )
    return {
        row["device_id"]: {"last_sync_at": row["last_sync_at"], "app_version": row["app_version"]}
        for row in rows
    }


def _extension_reports(db: Database) -> dict[str, Any]:
    """Each paired browser that reported its extension version: the version and when it said so."""
    rows = db.all("SELECT id, ext_version, ext_seen_at FROM device_tokens WHERE ext_version<>''")
    return {
        row["id"]: {"ext_version": row["ext_version"], "ext_seen_at": row["ext_seen_at"]}
        for row in rows
    }


def _status(installed: str, channel: dict[str, Any] | None) -> str:
    latest = (channel or {}).get("version_name") or ""
    if channel is None or not latest:
        return ""
    if not installed:
        return UNKNOWN
    return UPDATE_AVAILABLE if compare(installed, latest) < 0 else UP_TO_DATE


def device_rows(
    db: Database, devices: list[dict], channels: dict[str, Any]
) -> list[dict[str, Any]]:
    """Every paired device, with its kind, installed app version, last seen and the badge against its channel.

    A phone is compared with the phone channel, a TV with the TV channel and the extension with the extension channel;
    a channel with no published version gives no badge. Devices with an update available come first, then the ones
    that cannot say, then the current ones, then devices with no badge; by name inside each group."""
    reports = _latest_reports(db)
    activity = _report_activity(db)
    settings = _settings_state(db)
    extensions = _extension_reports(db)
    rows = []
    for dev in devices:
        report = reports.get(dev["id"])
        active = activity.get(dev["id"])
        state = settings.get(dev["id"])
        ext = extensions.get(dev["id"])
        seen_candidates = [
            t
            for t in (
                active and active["received_at"],
                report and report["received_at"],
                state and state["last_sync_at"],
                ext and ext["ext_seen_at"],
                dev.get("last_used"),
            )
            if t
        ]
        last_seen = max(seen_candidates) if seen_candidates else None
        installed = ""
        installed_at: float | None = None
        if state and state["app_version"]:
            installed = state["app_version"]
            installed_at = state["last_sync_at"] or 0
        if (
            report
            and report["app_version"]
            and (installed_at is None or report["received_at"] >= installed_at)
        ):
            installed = report["app_version"]
            installed_at = report["received_at"]
        if (
            ext
            and ext["ext_version"]
            and (installed_at is None or (ext["ext_seen_at"] or 0) >= installed_at)
        ):
            installed = ext["ext_version"]
            installed_at = ext["ext_seen_at"] or 0
        flavor = ""
        if active and active["flavor"]:
            flavor = active["flavor"]
        elif report and report["flavor"]:
            flavor = report["flavor"]
        if flavor == PHONE_FLAVOR or (
            not ext
            and not active
            and not state
            and not report
            and PHONE_NAME_RE.search(dev["device"])
        ):
            kind, channel = "phone", channels["phone"]
        elif ext:
            kind, channel = "extension", channels.get("extension")
        elif active or state or report:
            kind, channel = "TV", channels["tv"]
        else:
            kind, channel = "device", None
        latest = (channel or {}).get("version_name") or ""
        status = _status(installed, channel)
        rows.append(
            {
                "id": dev["id"],
                "name": dev["device"],
                "user": dev.get("user", ""),
                "kind": kind,
                "installed": installed,
                "last_seen": last_seen,
                "channel_version": latest,
                "status": status,
            }
        )
    order = {UPDATE_AVAILABLE: 0, UNKNOWN: 1, UP_TO_DATE: 2, "": 3}
    rows.sort(key=lambda r: (order.get(r["status"], 3), r["name"].lower()))
    return rows


def apps_and_devices(cfg: Config, db: Database, devices: list[dict]) -> dict[str, Any]:
    channels = channel_summary(cfg, db)
    return {"channels": channels, "devices": device_rows(db, devices, channels)}
