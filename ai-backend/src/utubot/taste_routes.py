"""The taste profile of the signed-in user (see ``taste_profile.py``).

- ``GET /v1/me/taste``  the stored profile document, the brief, the source counts, the exclusions and the switch.
- ``PUT /v1/me/taste``  ``{"enabled"?: bool, "exclude"?: {"title": [ids], "channel": [keys]}, "clear"?: bool}``.
  ``clear`` deletes the stored profile (it is rebuilt by the next pass). Exclusions replace the lists they name.

The profile is personal data: it is returned to its owner only, never with a shared link, and never logged in full.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from .config import TasteConfig
from .taste_profile import EXCLUDE_KINDS


def install_taste_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user

    def bad(message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=400)

    def view(user: str) -> dict[str, Any]:
        stored = svc.taste.stored(user) or {}
        return {
            "enabled": svc.taste.enabled(user),
            "profile": stored.get("profile"),
            "brief": stored.get("brief", ""),
            "computed_at": stored.get("computed_at"),
            "version": stored.get("version"),
            "source_counts": stored.get("source_counts", {}),
            "exclude": svc.taste.exclusions(user),
        }

    @app.get("/v1/me/taste")
    async def taste_get(user=Depends(current_user)) -> dict[str, Any]:
        return view(user.name)

    @app.put("/v1/me/taste")
    async def taste_put(body: dict[str, Any], user=Depends(current_user)) -> Any:
        if not isinstance(body, dict):
            return bad("The body is a JSON object.")
        checked = check_body(body, svc.taste.tcfg)
        if isinstance(checked, str):
            return bad(checked)
        enabled, exclude, clear, refresh = checked
        if enabled is not None:
            svc.taste.set_enabled(user.name, enabled)
        for kind, keys in exclude.items():
            svc.taste.set_exclusions(user.name, kind, keys)
        if clear:
            svc.taste.clear(user.name)
        mark = getattr(svc.taste, "mark", None)
        if mark is not None and (refresh or exclude or enabled is not None):
            mark(user.name)
        return view(user.name)


def check_body(
    body: dict[str, Any], cfg: TasteConfig
) -> tuple[bool | None, dict[str, list[str]], bool, bool] | str:
    """The whole body checked before anything is written: a bad field refuses the whole change (no partial write)."""
    enabled = body.get("enabled")
    if "enabled" in body and not isinstance(enabled, bool):
        return "enabled is true or false."
    clear, refresh = body.get("clear", False), body.get("refresh", False)
    if not isinstance(clear, bool) or not isinstance(refresh, bool):
        return "clear and refresh are true or false."
    exclude: dict[str, list[str]] = {}
    raw = body.get("exclude")
    if raw is not None:
        if not isinstance(raw, dict):
            return "exclude is an object with title and channel lists."
        if any(kind not in EXCLUDE_KINDS for kind in raw):
            return "exclude names title or channel."
        for kind in EXCLUDE_KINDS:
            if kind not in raw:
                continue
            keys = raw[kind]
            if not isinstance(keys, list) or len(keys) > cfg.max_exclude:
                return f"exclude.{kind} is a list of up to {cfg.max_exclude} entries."
            if any(
                not isinstance(k, str) or not k.strip() or len(k) > cfg.max_key_chars for k in keys
            ):
                return f"exclude.{kind} holds ids or names of 1 to {cfg.max_key_chars} characters."
            exclude[kind] = [k.strip() for k in keys]
    return enabled, exclude, clear, refresh
