"""Watch progress of films and episodes, shared by every TV of the user (see ``film_progress.py``).

- ``PUT    /v1/films/progress``            ``{"items":[{"id","title_id","type","name","poster"?,"season"?,"episode"?,"position_ms","duration_ms","updated_ms","device"}]}`` (1 to 50 items); ``{"stored","ignored","seq"}``.
- ``GET    /v1/films/progress``            every title with a position (at most 500, newest first) as ``{"seq","items"}``; with ``since=<seq>`` the changes after it as ``{"seq","more","items"}`` (removals included, ``removed:true``).
- ``DELETE /v1/films/progress/{id}``       remove from continue watching: a removal with a new seq, so every TV drops it.
- ``GET|PUT /v1/films/prefs/progress``     ``{"progress_conflict":"ask|furthest|newest"}``, the rule for conflicting positions (default ``ask``).
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Query
from fastapi.responses import JSONResponse

from .film_progress import (
    MAX_ITEMS,
    FilmProgress,
    ProgressError,
    ProgressPrefs,
    check_id,
    clean_item,
)
from .stremio_sync import StremioStateSync

MS_PER_S = 1000


def install_film_progress_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    progress = FilmProgress(svc.db)
    prefs = ProgressPrefs(svc.db)

    def now_ms() -> int:
        return int(time.time() * MS_PER_S)

    def poster_ok(poster: str) -> bool:
        if not poster:
            return True
        parts = urlsplit(poster)

        return f"{parts.scheme}://{parts.netloc}" in svc.cfg.films.poster_origins

    def bad(message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=400)

    @app.get("/v1/films/prefs/progress")
    async def films_progress_prefs_get(user=Depends(current_user)) -> dict[str, Any]:
        """`{"progress_conflict":"ask|furthest|newest"}`: what a conflicting position does (default ask)."""
        return {"progress_conflict": prefs.conflict_mode(user.name)}

    @app.put("/v1/films/prefs/progress")
    async def films_progress_prefs_put(body: dict[str, Any], user=Depends(current_user)) -> Any:
        """Sets `progress_conflict`; any other value is 400."""
        try:
            mode = prefs.set_conflict_mode(user.name, body.get("progress_conflict"))
        except ProgressError as exc:
            return bad(str(exc))

        return {"progress_conflict": mode}

    @app.put("/v1/films/progress")
    async def films_progress_put(body: dict[str, Any], user=Depends(current_user)) -> Any:
        items = body.get("items") if isinstance(body, dict) else None

        if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
            return bad(f"items is a list of 1 to {MAX_ITEMS} progress items.")

        now = now_ms()
        checked = []

        for raw in items:
            try:
                checked.append(clean_item(raw, now, poster_ok))
            except ProgressError as exc:
                return bad(str(exc))

        result = progress.put_many(user.name, checked, now)

        if result["stored"]:
            StremioStateSync(svc).kick_progress(user.name)

        return {"ok": True, **result}

    @app.get("/v1/films/progress")
    async def films_progress_get(
        since: int | None = Query(None, ge=0), user=Depends(current_user)
    ) -> dict[str, Any]:
        if since is None:
            return progress.snapshot(user.name)

        return progress.changes(user.name, since)

    @app.delete("/v1/films/progress/{item_id}")
    async def films_progress_remove(item_id: str, user=Depends(current_user)) -> Any:
        try:
            check_id(item_id)
        except ProgressError as exc:
            return bad(str(exc))

        return {"ok": True, "seq": progress.remove(user.name, item_id, now_ms())}
