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

from .taste_profile import EXCLUDE_KINDS

MAX_EXCLUDE = 500
MAX_KEY_CHARS = 200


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
        if "enabled" in body:
            if not isinstance(body["enabled"], bool):
                return bad("enabled is true or false.")
            svc.taste.set_enabled(user.name, body["enabled"])
        exclude = body.get("exclude")
        if exclude is not None:
            if not isinstance(exclude, dict):
                return bad("exclude is an object with title and channel lists.")
            for kind in exclude:
                if kind not in EXCLUDE_KINDS:
                    return bad("exclude names title or channel.")
            for kind in EXCLUDE_KINDS:
                if kind not in exclude:
                    continue
                keys = exclude[kind]
                if not isinstance(keys, list) or len(keys) > MAX_EXCLUDE:
                    return bad(f"exclude.{kind} is a list of up to {MAX_EXCLUDE} entries.")
                if any(
                    not isinstance(k, str) or not k.strip() or len(k) > MAX_KEY_CHARS for k in keys
                ):
                    return bad(
                        f"exclude.{kind} holds ids or names of 1 to {MAX_KEY_CHARS} characters."
                    )
                svc.taste.set_exclusions(user.name, kind, [k.strip() for k in keys])
        if body.get("clear") is True:
            svc.taste.clear(user.name)
        if body.get("refresh") is True:
            svc.taste.mark(user.name)
        return view(user.name)
