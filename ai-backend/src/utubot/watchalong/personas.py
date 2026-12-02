"""Personas: one saved set of prompt, traits, voice, allowance, talkativeness, depth and models. Every change is a
new version, and undo appends the earlier body (`ai/CONTRACT.md`, "Watch along")."""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from ..config import Config
from ..db import Database
from .prompts import SEEDS

ROLES = ("watcher", "planner", "talker")
DEPTHS = ("listen", "glance")
FUTURE_DEPTHS = ("follow", "next_to_me")
STRATEGIES = ("auto", "prewatch", "live")
NO_GAP_MODES = ("speak", "text")
TRAIT_NUMBERS = ("humor", "skepticism", "warmth", "formality")
TRAIT_LISTS = ("expertise", "catchphrases")
TRAIT_LIST_MAX = 5
TRAIT_ITEM_MAX = 60
NAME_MAX = 40
CATEGORY_MAX = 30
DESCRIPTION_MAX = 200
SLUG_RE = re.compile(r"[^a-z0-9]+")
ALIAS_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}")
LANGUAGE_RE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?")
AUTO_LANGUAGE = "auto"
COOLDOWN_MAX_S = 3600
PER_HOUR_MAX = 60
SOURCE_FORM = "form"
SOURCE_SEED = "seed"
SOURCE_RESTORE = "restore"
EDITABLE = (
    "name",
    "category",
    "description",
    "system_prompt",
    "traits",
    "voice_id",
    "research",
    "talkativeness",
    "cooldown_s",
    "language",
    "depth",
    "strategy",
    "frame_s",
    "roles",
    "no_gap_mode",
)


class PersonaInvalid(ValueError):
    pass


def _text(value: Any, name: str, limit: int, *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise PersonaInvalid(f"{name} must be text")
    value = " ".join(value.split()) if name != "system_prompt" else value.strip()
    if required and not value:
        raise PersonaInvalid(f"{name} is required")
    if len(value) > limit:
        raise PersonaInvalid(f"{name} is longer than {limit} characters")
    return value


def _int(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise PersonaInvalid(f"{name} must be a whole number from {low} to {high}")
    return value


def clean_traits(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PersonaInvalid("traits must be an object")
    out: dict[str, Any] = {}
    for key, item in value.items():
        if key in TRAIT_NUMBERS:
            out[key] = _int(item, f"trait {key}", 0, 100)
        elif key in TRAIT_LISTS:
            if not isinstance(item, list) or len(item) > TRAIT_LIST_MAX:
                raise PersonaInvalid(f"{key} is a list of at most {TRAIT_LIST_MAX} items")
            out[key] = [_text(i, key, TRAIT_ITEM_MAX, required=True) for i in item]
        else:
            raise PersonaInvalid(f"unknown trait {key}")
    return out


def clean_research(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PersonaInvalid("research must be an object")
    unknown = set(value) - {"per_hour", "fact_check"}
    if unknown:
        raise PersonaInvalid("research holds per_hour and fact_check")
    per_hour = _int(value.get("per_hour", 0), "research per_hour", 0, PER_HOUR_MAX)
    fact = value.get("fact_check", False)
    if not isinstance(fact, bool):
        raise PersonaInvalid("fact_check must be true or false")
    return {"per_hour": per_hour, "fact_check": fact}


def clean_roles(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise PersonaInvalid("roles must be an object")
    out: dict[str, str] = {}
    for role, alias in value.items():
        if role not in ROLES:
            raise PersonaInvalid("roles are " + ", ".join(ROLES))
        if alias in ("", None):
            continue
        if not isinstance(alias, str) or not ALIAS_RE.fullmatch(alias):
            raise PersonaInvalid(f"{role} needs a model name")
        out[role] = alias
    return out


def clean_depth(value: Any) -> str:
    if value in ("", None):
        return ""
    if value in FUTURE_DEPTHS:
        raise PersonaInvalid(f"depth {value} comes with a later version; use listen or glance")
    if value not in DEPTHS:
        raise PersonaInvalid("depth is listen or glance")
    return value


def clean_strategy(value: Any) -> str:
    if value in ("", None):
        return ""
    if value not in STRATEGIES:
        raise PersonaInvalid("strategy is auto, prewatch or live")
    return value


def clean_no_gap_mode(value: Any) -> str:
    if value in ("", None):
        return "speak"
    if value not in NO_GAP_MODES:
        raise PersonaInvalid("no_gap_mode is speak or text")
    return value


def clean_frame_s(cfg: Config, value: Any) -> int:
    wa = cfg.watchalong
    if value in (0, None):
        return 0
    return _int(value, "frame_s", wa.glance_frame_min_s, wa.glance_frame_max_s)


def clean_body(
    cfg: Config, body: Any, voices: list[str], base: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The persona fields as stored: `base` with the given fields replaced, each one checked."""
    if not isinstance(body, dict):
        raise PersonaInvalid("the persona must be a JSON object")
    unknown = set(body) - set(EDITABLE) - {"slug"}
    if unknown:
        raise PersonaInvalid("unknown field " + ", ".join(sorted(unknown)))
    out = dict(base or {})
    wa = cfg.watchalong
    if "name" in body or not base:
        out["name"] = _text(body.get("name"), "name", NAME_MAX, required=True)
    if "category" in body:
        out["category"] = _text(body["category"], "category", CATEGORY_MAX)
    if "description" in body:
        out["description"] = _text(body["description"], "description", DESCRIPTION_MAX)
    if "system_prompt" in body or not base:
        out["system_prompt"] = _text(
            body.get("system_prompt"), "system_prompt", wa.prompt_max_chars, required=True
        )
    if "traits" in body:
        out["traits"] = clean_traits(body["traits"])
    if "voice_id" in body:
        voice = body["voice_id"] or ""
        if not isinstance(voice, str) or (voice and voice not in voices):
            raise PersonaInvalid("voice_id is one of the built-in voices")
        out["voice_id"] = voice
    if "research" in body:
        out["research"] = clean_research(body["research"])
    if "talkativeness" in body:
        out["talkativeness"] = _int(body["talkativeness"], "talkativeness", 0, 100)
    if "cooldown_s" in body:
        out["cooldown_s"] = _int(body["cooldown_s"], "cooldown_s", 0, COOLDOWN_MAX_S)
    if "language" in body:
        language = body["language"]
        if not isinstance(language, str) or not (
            language == AUTO_LANGUAGE or LANGUAGE_RE.fullmatch(language)
        ):
            raise PersonaInvalid("language is auto or a language code")
        out["language"] = body["language"]
    if "depth" in body:
        out["depth"] = clean_depth(body["depth"])
    if "strategy" in body:
        out["strategy"] = clean_strategy(body["strategy"])
    if "frame_s" in body:
        out["frame_s"] = clean_frame_s(cfg, body["frame_s"])
    if "roles" in body:
        out["roles"] = clean_roles(body["roles"])
    if "no_gap_mode" in body:
        out["no_gap_mode"] = clean_no_gap_mode(body["no_gap_mode"])
    defaults: dict[str, Any] = {
        "category": "",
        "description": "",
        "traits": {},
        "voice_id": "",
        "research": {"per_hour": 0, "fact_check": False},
        "talkativeness": 50,
        "cooldown_s": wa.cooldown_s,
        "language": AUTO_LANGUAGE,
        "depth": "",
        "strategy": "",
        "frame_s": 0,
        "roles": {},
        "no_gap_mode": "speak",
    }
    for key, value in defaults.items():
        out.setdefault(key, value)
    return out


def slug_of(name: str) -> str:
    return SLUG_RE.sub("-", name.lower()).strip("-")[:NAME_MAX] or "persona"


def view(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "slug": row["slug"],
        "name": row["name"],
        "category": row["category"],
        "description": row["description"],
        "system_prompt": row["system_prompt"],
        "traits": json.loads(row["traits_json"]),
        "voice_id": row["voice_id"],
        "research": json.loads(row["research_json"]),
        "talkativeness": int(row["talkativeness"]),
        "cooldown_s": int(row["cooldown_s"]),
        "language": row["language"],
        "depth": row["depth"],
        "strategy": row["strategy"],
        "frame_s": int(row["frame_s"]),
        "roles": json.loads(row["roles_json"]),
        "no_gap_mode": row["no_gap_mode"] or "speak",
        "builtin": bool(row["builtin"]),
        "version": int(row["version"]),
        "updated_at": float(row["updated_at"]),
        "archived": row["archived_at"] is not None,
    }


def snapshot(persona: dict[str, Any]) -> dict[str, Any]:
    return {k: persona[k] for k in EDITABLE}


class PersonaStore:
    def __init__(self, cfg: Config, db: Database, clock=time.time):
        self.cfg, self.db, self.clock = cfg, db, clock

    @property
    def voices(self) -> list[str]:
        return list(self.cfg.watchalong.voices)

    def ensure_seeded(self, user: str) -> None:
        """The three ready personas, made once for each user (a deleted one is archived, never made again)."""
        for seed in SEEDS:
            if self.db.one(
                "SELECT 1 AS n FROM personas WHERE user=? AND slug=?", [user, seed["slug"]]
            ):
                continue
            body = clean_body(
                self.cfg, {k: v for k, v in seed.items() if k in EDITABLE}, self.voices
            )
            self._insert(
                user, seed["slug"], body, builtin=True, source=SOURCE_SEED, summary="Ready persona"
            )

    def _insert(
        self,
        user: str,
        slug: str,
        body: dict[str, Any],
        *,
        builtin: bool,
        source: str,
        summary: str,
    ) -> str:
        now = self.clock()
        persona_id = uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO personas(id,user,slug,name,category,description,system_prompt,traits_json,voice_id,"
            "research_json,talkativeness,cooldown_s,language,depth,strategy,frame_s,roles_json,builtin,version,"
            "created_at,updated_at,no_gap_mode) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                persona_id,
                user,
                slug,
                body["name"],
                body["category"],
                body["description"],
                body["system_prompt"],
                json.dumps(body["traits"]),
                body["voice_id"],
                json.dumps(body["research"]),
                body["talkativeness"],
                body["cooldown_s"],
                body["language"],
                body["depth"],
                body["strategy"],
                body["frame_s"],
                json.dumps(body["roles"]),
                int(builtin),
                1,
                now,
                now,
                body["no_gap_mode"],
            ],
        )
        self._version(persona_id, 1, body, user, source, summary)
        return persona_id

    def _version(
        self,
        persona_id: str,
        version: int,
        body: dict[str, Any],
        user: str,
        source: str,
        summary: str,
    ) -> None:
        self.db.execute(
            "INSERT INTO persona_versions(persona_id,version,body_json,changed_by_kind,changed_by_id,source,summary,"
            "created_at) VALUES(?,?,?,?,?,?,?,?)",
            [persona_id, version, json.dumps(body), "user", user, source, summary, self.clock()],
        )
        self.db.execute(
            "DELETE FROM persona_versions WHERE persona_id=? AND version <= ?",
            [persona_id, version - self.cfg.watchalong.persona_versions_max],
        )

    def list(
        self, user: str, *, q: str = "", category: str = "", archived: bool = False
    ) -> list[dict[str, Any]]:
        self.ensure_seeded(user)
        rows = self.db.all(
            "SELECT * FROM personas WHERE user=? AND (archived_at IS NOT NULL) = ? ORDER BY builtin DESC, created_at, rowid",
            [user, int(archived)],
        )
        out = [view(r) for r in rows]
        if category:
            out = [p for p in out if p["category"] == category]
        if q:
            needle = q.lower()
            out = [
                p
                for p in out
                if needle in (p["name"] + " " + p["description"] + " " + p["category"]).lower()
            ]
        return out

    def get(self, user: str, persona_id: str) -> dict[str, Any] | None:
        self.ensure_seeded(user)
        row = self.db.one(
            "SELECT * FROM personas WHERE user=? AND (id=? OR slug=?) ORDER BY id=? DESC",
            [user, persona_id, persona_id, persona_id],
        )
        return view(row) if row else None

    def create(self, user: str, body: Any, source: str = SOURCE_FORM) -> dict[str, Any]:
        self.ensure_seeded(user)
        clean = clean_body(self.cfg, body, self.voices)
        count = self.db.one(
            "SELECT COUNT(*) AS n FROM personas WHERE user=? AND archived_at IS NULL", [user]
        )
        if count and int(count["n"]) >= self.cfg.watchalong.personas_max:
            raise PersonaInvalid("too many personas; archive one first")
        base = (
            slug_of(str(body.get("slug") or clean["name"])) if isinstance(body, dict) else "persona"
        )
        slug, n = base, 1
        while self.db.one("SELECT 1 AS n FROM personas WHERE user=? AND slug=?", [user, slug]):
            n += 1
            slug = f"{base}-{n}"[:NAME_MAX]
        persona_id = self._insert(
            user, slug, clean, builtin=False, source=source, summary="Created"
        )
        found = self.get(user, persona_id)
        assert found is not None
        return found

    def update(
        self, user: str, persona_id: str, body: Any, source: str = SOURCE_FORM
    ) -> dict[str, Any] | None:
        current = self.get(user, persona_id)
        if current is None:
            return None
        clean = clean_body(self.cfg, body, self.voices, snapshot(current))
        changed = [k for k in EDITABLE if clean[k] != current[k]]
        if not changed:
            return current
        return self._write(user, current, clean, source, "Changed " + ", ".join(changed))

    def _write(
        self, user: str, current: dict[str, Any], body: dict[str, Any], source: str, summary: str
    ) -> dict[str, Any]:
        version = current["version"] + 1
        self.db.execute(
            "UPDATE personas SET name=?,category=?,description=?,system_prompt=?,traits_json=?,voice_id=?,"
            "research_json=?,talkativeness=?,cooldown_s=?,language=?,depth=?,strategy=?,frame_s=?,roles_json=?,"
            "no_gap_mode=?,version=?,updated_at=?,archived_at=NULL WHERE id=?",
            [
                body["name"],
                body["category"],
                body["description"],
                body["system_prompt"],
                json.dumps(body["traits"]),
                body["voice_id"],
                json.dumps(body["research"]),
                body["talkativeness"],
                body["cooldown_s"],
                body["language"],
                body["depth"],
                body["strategy"],
                body["frame_s"],
                json.dumps(body["roles"]),
                body["no_gap_mode"],
                version,
                self.clock(),
                current["id"],
            ],
        )
        self._version(current["id"], version, body, user, source, summary)
        found = self.get(user, current["id"])
        assert found is not None
        return found

    def archive(self, user: str, persona_id: str) -> bool:
        current = self.get(user, persona_id)
        if current is None:
            return False
        self.db.execute(
            "UPDATE personas SET archived_at=? WHERE id=?", [self.clock(), current["id"]]
        )
        return True

    def versions(self, user: str, persona_id: str) -> list[dict[str, Any]] | None:
        current = self.get(user, persona_id)
        if current is None:
            return None
        rows = self.db.all(
            "SELECT version,summary,source,created_at,body_json FROM persona_versions WHERE persona_id=? ORDER BY version DESC",
            [current["id"]],
        )
        return [
            {
                "version": int(r["version"]),
                "summary": r["summary"],
                "source": r["source"],
                "at": float(r["created_at"]),
                "body": json.loads(r["body_json"]),
            }
            for r in rows
        ]

    def restore(self, user: str, persona_id: str, version: int) -> dict[str, Any] | None:
        current = self.get(user, persona_id)
        if current is None:
            return None
        row = self.db.one(
            "SELECT body_json FROM persona_versions WHERE persona_id=? AND version=?",
            [current["id"], version],
        )
        if row is None:
            return None
        body = clean_body(self.cfg, json.loads(row["body_json"]), self.voices, snapshot(current))
        return self._write(user, current, body, SOURCE_RESTORE, f"Restored version {version}")
