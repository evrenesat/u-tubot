"""Watch progress of films and episodes, shared by every TV of the user (see ``film_progress.py``).

- ``PUT    /v1/films/progress``            ``{"items":[{"id","title_id","type","name","poster"?,"season"?,"episode"?,"position_ms","duration_ms","updated_ms","device"}],"sent_ms"?}`` (1 to 50 items); ``{"stored","ignored","seq"}``.
- ``GET    /v1/films/progress``            every title with a position (at most 500, newest first) as ``{"seq","items"}``; with ``since=<seq>`` the changes after it as ``{"seq","more","items"}`` (removals included, ``removed:true``).
- ``DELETE /v1/films/progress/{id}?sent_ms=&at_ms=&device=&name=&kind=``  remove from continue watching: dismisses the title with a new seq and keeps episode positions, so every TV drops the title and reopening the episode resumes. ``at_ms`` is when the viewer removed it on the TV's clock (``sent_ms`` the same clock at send); all optional.
- ``GET    /v1/films/progress/conflicts``  the unresolved progress conflicts (at most 50) as ``{"items"}``.
- ``POST   /v1/films/progress/conflicts/{id}/resolve``  ``{"choice":"furthest"|"mine"|"theirs"}`` -> ``{"ok","seq","item"}``; a resolved conflict is a no-op.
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
    RESOLVE_CHOICES,
    FilmProgress,
    ProgressError,
    ProgressPrefs,
    check_id,
    clean_item,
    whole_ms,
)
from .film_states import SERIES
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

        try:
            sent = whole_ms(body.get("sent_ms"), "sent_ms")
        except ProgressError as exc:
            return bad(str(exc))

        for raw in items:
            try:
                checked.append(clean_item(raw, now, poster_ok, sent))
            except ProgressError as exc:
                return bad(str(exc))

        result = progress.put_many(user.name, checked, now)

        if result["stored"]:
            StremioStateSync(svc).kick_progress(user.name)
            svc.taste.mark(user.name)
            started = 0
            for item in checked:
                if item.type == SERIES and started < svc.cfg.films.episodes_kick_max:
                    started += svc.film_episodes.kick(item.title_id)

        return {"ok": True, **result}

    @app.get("/v1/films/progress")
    async def films_progress_get(
        since: int | None = Query(None, ge=0), user=Depends(current_user)
    ) -> dict[str, Any]:
        if since is None:
            return progress.snapshot(user.name)

        return progress.changes(user.name, since)

    @app.get("/v1/films/progress/conflicts")
    async def films_progress_conflicts(user=Depends(current_user)) -> dict[str, Any]:
        """The unresolved progress conflicts of the user, newest first (at most 50)."""
        return {"items": progress.conflicts(user.name)}

    @app.post("/v1/films/progress/conflicts/{item_id}/resolve")
    async def films_progress_resolve(
        item_id: str, body: dict[str, Any], user=Depends(current_user)
    ) -> Any:
        """Apply `choice` (furthest, mine or theirs) as a new row and close the conflict; resolving again is a no-op."""
        choice = body.get("choice") if isinstance(body, dict) else None

        if choice not in RESOLVE_CHOICES:
            return bad("choice is furthest, mine or theirs.")

        result = progress.resolve(user.name, item_id, choice, now_ms())

        if result is None:
            return JSONResponse({"error": "No such progress conflict."}, status_code=404)

        return {"ok": True, "seq": result["seq"], "item": result["item"]}

    @app.delete("/v1/films/progress/{item_id}")
    async def films_progress_remove(
        item_id: str,
        sent_ms: int | None = Query(None, ge=0),
        at_ms: int | None = Query(None, ge=0),
        device: str | None = None,
        name: str | None = None,
        kind: str | None = None,
        user=Depends(current_user),
    ) -> Any:
        try:
            check_id(item_id)
            seq = progress.remove(
                user.name,
                item_id,
                now_ms(),
                at_ms=at_ms,
                sent_ms=sent_ms,
                device=device or "",
                name=name or "",
                kind=kind,
            )
        except ProgressError as exc:
            return bad(str(exc))

        return {"ok": True, "seq": seq}
