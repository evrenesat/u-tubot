"""Engine roles: which model alias does each job, and how it is switched.

Resolution per call: the session's override, the persona's, the admin's per-feature override, then `[watchalong.roles]`.
Nothing here ever picks a cloud engine (`ai/CONTRACT.md`, "Watch along")."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import Config
from ..feature import FeatureStore
from .personas import ROLES

ROLE_FEATURE = {"watcher": "watch_vision", "planner": "watch_plan", "talker": "watch_talk"}
CLOUD_MARK = "cloud"
LOCAL = "local"
UNKNOWN = "unknown"
CLOUD_FALLBACK_SUFFIX = ":cloud-fallback"
SRC_SESSION, SRC_PERSONA, SRC_ADMIN, SRC_CONFIG = "session", "persona", "server", "default"


@dataclass(frozen=True)
class Resolved:
    role: str
    alias: str
    source: str
    feature: str


class RoleError(ValueError):
    pass


class Roles:
    def __init__(self, cfg: Config, features: FeatureStore):
        self.cfg, self.features = cfg, features

    def configured(self, role: str) -> str:
        return str(getattr(self.cfg.watchalong.roles, role))

    def resolve(
        self,
        role: str,
        session_roles: dict[str, str] | None = None,
        persona_roles: dict[str, str] | None = None,
    ) -> Resolved:
        if role not in ROLES:
            raise RoleError(f"unknown role {role}")
        feature = ROLE_FEATURE[role]
        for source, mapping in ((SRC_SESSION, session_roles), (SRC_PERSONA, persona_roles)):
            if mapping and mapping.get(role):
                return Resolved(role, self.qualify(mapping[role]), source, feature)
        override = self.features.override_for(feature)
        if override:
            return Resolved(role, self.qualify(override), SRC_ADMIN, feature)
        return Resolved(role, self.qualify(self.configured(role)), SRC_CONFIG, feature)

    def qualify(self, alias: str) -> str:
        """A bare alias runs on `[watchalong] provider` (its own gateway client token); a prefixed one as named."""
        provider = self.cfg.watchalong.provider
        providers = self.cfg.llm.providers
        prefix, sep, _ = alias.partition(":")
        if provider and not (sep and prefix in providers):
            return f"{provider}:{alias}"
        return alias

    @staticmethod
    def refuse_cloud(alias: str, engine_class: str) -> None:
        if engine_class == CLOUD_MARK or alias.endswith(CLOUD_FALLBACK_SUFFIX):
            raise RoleError("watch along runs on local engines only; that model is a cloud engine")

    def admin_set(self, role: str, alias: str, by: str) -> dict[str, Any]:
        return self.features.set_alias(ROLE_FEATURE[role], alias, by)

    def admin_reset(self, role: str, by: str) -> None:
        self.features.reset(ROLE_FEATURE[role], by)
