"""Server settings: the `[research]` section read and changed without editing the file.

The file `config.toml` stays the base. An admin's changes are an overlay in the database (`server_settings`), merged over
the file at startup and when a change is made. Every change writes one `server_settings_audit` row. Keys without a
schema entry, secrets and file paths are never read or written here. See `ai/settings/server_schema.json` and
`ai/CONTRACT.md` ("Server settings"). The shape of the registry follows `ai/MCP_CONFIG_PLAN.md` (layers, audit,
restart flags) without its scopes, which need the per-user registry first.
"""

from __future__ import annotations

import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .config import Config, ResearchConfig
from .db import Database

PACKAGED = Path(__file__).with_name("server_settings_schema.json")
CHECKOUT = Path(__file__).resolve().parents[3] / "ai" / "settings" / "server_schema.json"
TYPES = ("bool", "int", "float", "string", "model", "list", "list_float", "map")
APPLY = ("live", "restart")
SECTION = "research"
RESEARCH_FIELDS = set(ResearchConfig.model_fields) - {
    "tts_key_file",
    "browser_token_env",
    "tmdb_key_env",
}


class ServerSettingsError(ValueError):
    pass


def load_schema(path: Path | None = None) -> dict[str, Any]:
    source = path or (PACKAGED if PACKAGED.exists() else CHECKOUT)
    doc = json.loads(source.read_text(encoding="utf-8"))
    validate(doc)
    return doc


def validate(doc: dict[str, Any]) -> None:
    groups = {g["id"] for g in doc["groups"]}
    seen: set[str] = set()
    for s in doc["settings"]:
        key = s.get("key", "?")
        if key in seen:
            raise ServerSettingsError(f"duplicate key {key}")
        seen.add(key)
        for field in ("key", "section", "field", "group", "type", "apply", "title", "description"):
            if s.get(field) in (None, ""):
                raise ServerSettingsError(f"{key}: missing {field}")
        if "default" not in s:
            raise ServerSettingsError(f"{key}: missing default")
        if s["group"] not in groups:
            raise ServerSettingsError(f"{key}: unknown group {s['group']}")
        if s["type"] not in TYPES or s["apply"] not in APPLY:
            raise ServerSettingsError(f"{key}: bad type or apply")
        if s["section"] != SECTION or s["field"] not in RESEARCH_FIELDS:
            raise ServerSettingsError(f"{key}: not a [research] field")
        if key != f"{s['section']}.{s['field']}":
            raise ServerSettingsError(f"{key}: key must be section.field")
        if len(s["title"]) > 60 or len(s["description"]) > 200:
            raise ServerSettingsError(f"{key}: title or description too long")
        try:
            check(s, s["default"])
        except ServerSettingsError as exc:
            raise ServerSettingsError(f"{key}: default {exc}") from exc


@lru_cache(maxsize=1)
def default_schema() -> dict[str, Any]:
    return load_schema()


def covered_fields(doc: dict[str, Any]) -> set[str]:
    return {s["field"] for s in doc["settings"]}


def check(setting: dict[str, Any], value: Any) -> Any:
    """Return the value in its stored form, or raise `ServerSettingsError`."""
    kind = setting["type"]
    if kind == "bool":
        if not isinstance(value, bool):
            raise ServerSettingsError("must be true or false")
        return value
    if kind in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ServerSettingsError("must be a number")
        if kind == "int":
            if isinstance(value, float) and not value.is_integer():
                raise ServerSettingsError("must be a whole number")
            value = int(value)
        low, high = setting.get("min"), setting.get("max")
        if (low is not None and value < low) or (high is not None and value > high):
            raise ServerSettingsError(f"must be between {low} and {high}")
        return value
    if kind in ("string", "model"):
        if not isinstance(value, str):
            raise ServerSettingsError("must be text")
        if len(value) < setting.get("min_len", 0):
            raise ServerSettingsError("too short")
        if len(value) > setting.get("max_len", 200):
            raise ServerSettingsError("too long")
        return value
    if kind == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ServerSettingsError("must be a list of text")
        if len(value) > setting["max_items"] or any(len(v) > setting["max_len"] for v in value):
            raise ServerSettingsError("list too long")
        return value
    if kind == "list_float":
        if not isinstance(value, list) or any(
            isinstance(v, bool) or not isinstance(v, int | float) for v in value
        ):
            raise ServerSettingsError("must be a list of numbers")
        if len(value) > setting["max_items"]:
            raise ServerSettingsError("list too long")
        if any(not setting["min"] <= v <= setting["max"] for v in value):
            raise ServerSettingsError(f"each must be between {setting['min']} and {setting['max']}")
        return [float(v) for v in value]
    if kind == "map":
        if not isinstance(value, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in value.items()
        ):
            raise ServerSettingsError("must be an object of text to text")
        if len(value) > setting["max_items"] or any(
            len(v) > setting["max_len"] for v in value.values()
        ):
            raise ServerSettingsError("too many entries")
        return value
    raise ServerSettingsError("this setting cannot be changed here")


class ServerSettings:
    """The overlay over `config.toml`. `cfg.research` is replaced, never mutated, so a request already running keeps
    the value it started with."""

    def __init__(
        self, cfg: Config, db: Database, schema: dict[str, Any] | None = None, clock=time.time
    ):
        self.cfg, self.db, self.clock = cfg, db, clock
        self.schema = schema or default_schema()
        self.by_key = {s["key"]: s for s in self.schema["settings"]}
        self.file = cfg.research.model_copy(deep=True)
        self.active: dict[str, Any] = {}
        self.skipped: dict[str, str] = {}
        self.boot = self._current()

    def _current(self) -> dict[str, Any]:
        return {k: getattr(self.cfg.research, s["field"]) for k, s in self.by_key.items()}

    def overlay(self) -> dict[str, Any]:
        rows = self.db.all("SELECT key, json FROM server_settings")
        return {r["key"]: json.loads(r["json"]) for r in rows if r["key"] in self.by_key}

    def apply(self) -> None:
        """Merge the stored overlay over the file's values. Called once at start, before any service reads them.
        A stored row that no longer fits is skipped and named in `document()`; the others still apply."""
        rows = self.db.all("SELECT key, json FROM server_settings")
        active: dict[str, Any] = {}
        skipped: dict[str, str] = {}
        for row in sorted(rows, key=lambda r: r["key"]):
            key = row["key"]
            if key not in self.by_key:
                continue
            try:
                value = check(self.by_key[key], json.loads(row["json"]))
                self._candidate({**active, key: value})
            except ValueError as exc:
                skipped[key] = str(exc)
                continue
            active[key] = value
        self.cfg.research = self._candidate(active)
        self.active, self.skipped = active, skipped
        self.boot = self._current()

    def _candidate(self, values: dict[str, Any]) -> ResearchConfig:
        """The research config the file plus `values` (key to value) makes, validated whole. Changes nothing."""
        merged = self.file.model_dump()
        for key, value in values.items():
            merged[self.by_key[key]["field"]] = value
        try:
            return ResearchConfig.model_validate(merged)
        except ValidationError as exc:
            raise ServerSettingsError("the research settings are not valid together") from exc

    def document(self) -> dict[str, Any]:
        items = []
        for key, s in self.by_key.items():
            value = getattr(self.cfg.research, s["field"])
            items.append(
                {
                    "key": key,
                    "group": s["group"],
                    "title": s["title"],
                    "description": s["description"],
                    "type": s["type"],
                    "min": s.get("min"),
                    "max": s.get("max"),
                    "default": s["default"],
                    "value": value,
                    "from": "overlay" if key in self.active else "config",
                    "note": self.skipped.get(key),
                    "apply": s["apply"],
                    "restart_needed": s["apply"] == "restart" and value != self.boot[key],
                }
            )
        groups = [dict(g) for g in sorted(self.schema["groups"], key=lambda g: g["order"])]
        return {
            "groups": groups,
            "settings": items,
            "restart_needed": any(i["restart_needed"] for i in items),
        }

    def change(self, changes: dict[str, Any], *, by: str, token_id: str) -> dict[str, Any]:
        """Validate every change as one configuration, then write them in one transaction with one audit row each.
        A `null` value removes the key's overlay: the file's value applies again."""
        if not isinstance(changes, dict) or not changes:
            raise ServerSettingsError("send a non-empty object of key to value")
        checked: dict[str, Any] = {}
        for key, value in changes.items():
            setting = self.by_key.get(key)
            if setting is None:
                raise ServerSettingsError(f"unknown setting {key}")
            if value is None:
                checked[key] = None
                continue
            try:
                checked[key] = check(setting, value)
            except ServerSettingsError as exc:
                raise ServerSettingsError(f"{key}: {exc}") from exc
        target = dict(self.active)
        for key, value in checked.items():
            if value is None:
                target.pop(key, None)
            else:
                target[key] = value
        candidate = self._candidate(target)
        before = {k: getattr(self.cfg.research, self.by_key[k]["field"]) for k in checked}
        now = self.clock()
        with self.db.transaction() as conn:
            for key, value in checked.items():
                if value is None:
                    conn.execute("DELETE FROM server_settings WHERE key=?", (key,))
                else:
                    conn.execute(
                        "INSERT INTO server_settings(key,json,changed_at,changed_by) VALUES(?,?,?,?)"
                        " ON CONFLICT(key) DO UPDATE SET json=excluded.json,"
                        " changed_at=excluded.changed_at, changed_by=excluded.changed_by",
                        (key, json.dumps(value), now, by),
                    )
                conn.execute(
                    "INSERT INTO server_settings_audit(key,old_json,new_json,by_user,token_id,at)"
                    " VALUES(?,?,?,?,?,?)",
                    (key, json.dumps(before[key]), json.dumps(value), by, token_id, now),
                )
        self.cfg.research = candidate
        self.active = target
        self.skipped = {k: v for k, v in self.skipped.items() if k not in checked}
        return self.document()

    def history(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT id, key, old_json, new_json, by_user, token_id, at FROM server_settings_audit"
            " ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 500)),),
        )
        return [
            {
                "id": r["id"],
                "key": r["key"],
                "old": json.loads(r["old_json"]),
                "new": json.loads(r["new_json"]),
                "by": r["by_user"],
                "token": r["token_id"],
                "at": r["at"],
            }
            for r in rows
        ]
