"""The app update channel: published APKs, update.json (Electric Eel format) and the latest-file index."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from pathlib import Path

from .config import Config

UNIVERSAL = "universal"
ABIS = ("arm64-v8a", "armeabi-v7a", "x86_64", "x86", UNIVERSAL)
ABI_FROM_NAME_RE = re.compile(r"(?:^|[_-])(arm64-v8a|armeabi-v7a|x86_64|x86|universal)$")
APK_NAME_PREFIX = "u-tubot"
UPDATE_FILE = "update.json"
LATEST_FILE = "latest.json"
SYNC_FILE = "sync.json"
HASH_CHUNK_BYTES = 1 << 20
APK_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}\.apk$")
PHONE_FEED_FILE = "phone.json"
PHONE_PACKAGE = "dev.utubot.phone"
PHONE_CHANGELOG_MAX_ITEMS = 8
PHONE_CHANGELOG_MAX_CHARS = 200
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PHONE_NOTES_MAX_CHARS = 2000
PHONE_NOTES_TITLE_MAX_CHARS = 120
PHONE_VERSION_NAME_MAX_CHARS = 64


class PublishError(Exception):
    pass


def detect_abi(path: Path) -> str | None:
    match = ABI_FROM_NAME_RE.search(path.stem)
    return match.group(1) if match else None


def apk_filename(version_name: str, abi: str) -> str:
    return f"{APK_NAME_PREFIX}_{version_name}_{abi}.apk"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def build_update_json(
    existing: dict,
    urls: dict[str, str],
    version_name: str,
    version_code: int,
    changelog: list[str],
) -> dict:
    """update.json for the app's checker: `downloadUrlList_<abi>` per architecture, plus a generic list."""
    package: dict[str, list[str]] = {f"downloadUrlList_{abi}": [url] for abi, url in urls.items()}
    generic = urls.get(UNIVERSAL) or next(
        (urls[abi] for abi in ("arm64-v8a", "armeabi-v7a", "x86_64", "x86") if abi in urls), None
    )
    if generic:
        package["downloadUrlList"] = [generic]
    out: dict = {
        "package": package,
        version_name: {"versionCode": version_code, "changelog": changelog},
    }
    for key, value in existing.items():
        if key not in ("package", version_name):
            out[key] = value
    return out


def channel_code(app_dir: Path) -> int:
    """The versionCode of the newest release in the channel's update.json; 0 when there is none or the file is unreadable.

    The TVs learn of a new release by this number riding on the settings long poll (`app_channel`)."""
    try:
        manifest = json.loads((app_dir / UPDATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(manifest, dict):
        return 0
    codes = [
        entry["versionCode"]
        for key, entry in manifest.items()
        if key != "package"
        and isinstance(entry, dict)
        and isinstance(entry.get("versionCode"), int)
        and not isinstance(entry.get("versionCode"), bool)
    ]
    return max(codes, default=0)


def publish(
    cfg: Config,
    apks: list[Path],
    version_name: str,
    version_code: int,
    changelog: list[str],
    abi_override: str | None = None,
) -> Path:
    """Copy the APKs (one per ABI) into app_dir and rewrite update.json and latest.json."""
    if not apks:
        raise PublishError("no APK given")
    if abi_override and abi_override not in ABIS:
        raise PublishError(f"unknown ABI {abi_override!r}; use one of {', '.join(ABIS)}")
    if abi_override and len(apks) != 1:
        raise PublishError("--abi works with exactly one APK")
    chosen: dict[str, Path] = {}
    for apk in apks:
        if not apk.is_file() or apk.suffix != ".apk":
            raise PublishError(f"{apk} is not an existing .apk file")
        abi = abi_override or detect_abi(apk) or (UNIVERSAL if len(apks) == 1 else None)
        if abi is None:
            raise PublishError(f"cannot tell the ABI of {apk.name}; name it ..._<abi>.apk")
        if abi in chosen:
            raise PublishError(f"two APKs for {abi}: {chosen[abi].name} and {apk.name}")
        chosen[abi] = apk
    app_dir = cfg.app_dir
    app_dir.mkdir(parents=True, exist_ok=True)
    base = cfg.server.public_base_url.rstrip("/")
    urls: dict[str, str] = {}
    files: dict[str, dict] = {}
    for abi in ABIS:
        if abi not in chosen:
            continue
        name = apk_filename(version_name, abi)
        target = app_dir / name
        shutil.copyfile(chosen[abi], target)
        urls[abi] = f"{base}/app/{name}"
        files[abi] = {"file": name, "size": target.stat().st_size, "sha256": _sha256(target)}
    manifest = app_dir / UPDATE_FILE
    existing = json.loads(manifest.read_text()) if manifest.exists() else {}
    manifest.write_text(
        json.dumps(
            build_update_json(existing, urls, version_name, version_code, changelog), indent=2
        )
        + "\n"
    )
    (app_dir / LATEST_FILE).write_text(
        json.dumps(
            {
                "version_name": version_name,
                "version_code": version_code,
                "changelog": changelog,
                "files": files,
            },
            indent=2,
        )
        + "\n"
    )
    return manifest


def load_latest(cfg: Config) -> dict | None:
    path = cfg.app_dir / LATEST_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def phone_changelog(value: object) -> list[str]:
    """The "what is new" notes of a phone feed: at most `PHONE_CHANGELOG_MAX_ITEMS` non-empty strings, trimmed and
    cut to `PHONE_CHANGELOG_MAX_CHARS`; anything else is dropped, never fatal."""
    if not isinstance(value, list):
        return []
    notes = [note.strip() for note in value if isinstance(note, str) and note.strip()]
    return [note[:PHONE_CHANGELOG_MAX_CHARS] for note in notes[:PHONE_CHANGELOG_MAX_ITEMS]]


def load_phone_feed(cfg: Config) -> dict | None:
    """The phone's update feed, or None when it is missing or not the shape the phone expects."""
    path = cfg.app_dir / PHONE_FEED_FILE
    if not path.is_file():
        return None
    try:
        feed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(feed, dict) or feed.get("package") != PHONE_PACKAGE:
        return None
    code, size, name = feed.get("versionCode"), feed.get("size"), feed.get("file")
    if type(code) is not int or code <= 0 or type(size) is not int or size <= 0:
        return None
    version_name = feed.get("versionName")
    if (
        not isinstance(version_name, str)
        or not version_name.strip()
        or len(version_name) > PHONE_VERSION_NAME_MAX_CHARS
    ):
        return None
    if not isinstance(name, str) or not APK_RE.fullmatch(name):
        return None
    if not isinstance(feed.get("sha256"), str) or not SHA256_RE.fullmatch(feed["sha256"]):
        return None
    notes = phone_changelog(feed.get("changelog"))
    if notes:
        feed["changelog"] = notes
    else:
        feed.pop("changelog", None)
    return _with_notes(feed)


def _plain(value: object, limit: int) -> str | None:
    return value if isinstance(value, str) and len(value) <= limit else None


def _with_notes(feed: dict) -> dict:
    """The optional release notes: a note that is not plain text within its limit is left out; the update still works."""
    out = {key: value for key, value in feed.items() if key not in ("notes", "notes_title")}
    notes = _plain(feed.get("notes"), PHONE_NOTES_MAX_CHARS)
    title = _plain(feed.get("notes_title"), PHONE_NOTES_TITLE_MAX_CHARS)
    if notes is not None:
        out["notes"] = notes
    if title is not None:
        out["notes_title"] = title
    return out


def phone_feed_time(cfg: Config) -> float | None:
    """When the phone feed file was written (its mtime), or None when there is none."""
    try:
        return (cfg.app_dir / PHONE_FEED_FILE).stat().st_mtime
    except OSError:
        return None


def phone_apk_name(version_name: str) -> str:
    """The name of a phone build: the one the release carries, the train installs and the feed points at."""
    return f"utubot-phone-{version_name}.apk"


def publish_phone(
    cfg: Config, apk: Path, version_name: str, version_code: int, changelog: list[str]
) -> Path:
    """Copy a signed phone APK into app_dir and write phone.json, the phone's update feed.

    The feed is what a phone reads to learn of a newer build, so it is written only from a real APK: its hash and size
    are the ones of the file that sits next to it."""
    if not apk.is_file() or apk.suffix != ".apk":
        raise PublishError(f"{apk} is not an existing .apk file")
    if type(version_code) is not int or version_code <= 0:
        raise PublishError(f"versionCode must be a positive integer, got {version_code!r}")
    app_dir = cfg.app_dir
    app_dir.mkdir(parents=True, exist_ok=True)
    name = phone_apk_name(version_name)
    target = app_dir / name
    shutil.copyfile(apk, target)
    notes = phone_changelog(changelog)
    feed: dict[str, object] = {
        "package": PHONE_PACKAGE,
        "versionCode": version_code,
        "versionName": version_name,
        "file": name,
        "sha256": _sha256(target),
        "size": target.stat().st_size,
    }
    if notes:
        feed["changelog"] = notes
    (app_dir / PHONE_FEED_FILE).write_text(json.dumps(feed, indent=2) + "\n", encoding="utf-8")
    return app_dir / PHONE_FEED_FILE


def public_info(cfg: Config) -> dict:
    """What the landing page shows: no secrets, only published artifacts and configured codes."""
    latest = load_latest(cfg)
    files = {}
    if latest:
        for abi, meta in latest.get("files", {}).items():
            files[abi] = {
                "path": f"/app/latest/{abi}.apk",
                "file": meta["file"],
                "size": meta.get("size"),
                "sha256": meta.get("sha256"),
            }
    codes = {abi: code for abi, code in cfg.app.downloader_codes.items() if code}
    return {
        "name": cfg.setup.name,
        "version_name": latest.get("version_name") if latest else None,
        "version_code": latest.get("version_code") if latest else None,
        "changelog": latest.get("changelog", []) if latest else [],
        "files": files,
        "downloader_codes": codes,
        "update_url": f"{cfg.server.public_base_url.rstrip('/')}/app/{UPDATE_FILE}",
    }


def record_sync(
    cfg: Config, status: str, version_name: str | None = None, error: str | None = None
) -> None:
    """Remember the last real `sync-release` run (when, outcome) for the web UI."""
    try:
        cfg.app_dir.mkdir(parents=True, exist_ok=True)
        (cfg.app_dir / SYNC_FILE).write_text(
            json.dumps(
                {
                    "checked_at": time.time(),
                    "status": status,
                    "version_name": version_name,
                    "error": error,
                }
            )
            + "\n"
        )
    except OSError:
        return


def load_sync(cfg: Config) -> dict | None:
    path = cfg.app_dir / SYNC_FILE
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


EXT_DIR = "ext"
EXT_MANIFEST_FILE = "updates.json"


def extension_info(cfg: Config) -> dict:
    """The published extension channel from `ext/updates.json`: the newest version and when the manifest was written."""
    path = cfg.app_dir / EXT_DIR / EXT_MANIFEST_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {"published": False}
    addons = data.get("addons") if isinstance(data, dict) else None
    versions: list[str] = []
    if isinstance(addons, dict):
        for addon in addons.values():
            updates = addon.get("updates") if isinstance(addon, dict) else None
            if isinstance(updates, list):
                for entry in updates:
                    version = entry.get("version") if isinstance(entry, dict) else None
                    if isinstance(version, str) and version.strip():
                        versions.append(version.strip())
    if not versions:
        return {"published": False}

    def key(version: str) -> tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", version.split("+")[0].split("-")[0]))

    return {
        "published": True,
        "version_name": max(versions, key=key),
        "published_at": path.stat().st_mtime,
    }


def channel_info(cfg: Config) -> dict:
    """The published channel for the web UI: version, files and when it was last written."""
    latest = load_latest(cfg)
    if not latest:
        return {"published": False}
    path = cfg.app_dir / LATEST_FILE
    return {
        "published": True,
        "version_name": latest.get("version_name"),
        "version_code": latest.get("version_code"),
        "changelog": latest.get("changelog", []),
        "files": {
            abi: {"file": meta.get("file"), "size": meta.get("size")}
            for abi, meta in latest.get("files", {}).items()
        },
        "published_at": path.stat().st_mtime,
    }
