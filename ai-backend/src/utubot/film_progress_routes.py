"""The films resume progress (see ``film_progress.py``): a change feed for the TVs, one write, and a read per title.

- ``GET /v1/films/progress``              every row, with ``seq``; with ``since=<seq>`` the feed after it.
- ``PUT /v1/films/progress``              ``{"title_id","position_ms","duration_ms","video_id"?,"type"?,"name"?,"poster"?,"origin"?,"at_ms"?,"next_video_id"?}``.
- ``GET /v1/films/progress/{title_id}``   the resume of a title: the newest row (the last episode and its position) and what can be resumed.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Query
from fastapi.responses import JSONResponse

from .film_progress import FilmProgress
from .film_states import IMDB_RE, ORIGINS, StateError
from .stremio_sync import StremioStateSync

MS_PER_S = 1000


def install_film_progress_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    progress = FilmProgress(svc.db)

    def now_ms() -> int:
        return int(time.time() * MS_PER_S)

    def poster_ok(poster: str) -> bool:
        parts = urlsplit(poster)

        return f"{parts.scheme}://{parts.netloc}" in svc.cfg.films.poster_origins

    def bad(message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=400)

    @app.get("/v1/films/progress")
    async def films_progress(
        since: int | None = Query(None, ge=0), user=Depends(current_user)
    ) -> dict[str, Any]:
        """Every progress row, or (``since``) the rows changed after that ``seq``."""
        return progress.changes(user.name, since or 0)

    @app.put("/v1/films/progress")
    async def films_progress_set(
        body: dict[str, Any], user=Depends(current_user)
    ) -> dict[str, Any]:
        """Store where a film or episode was left. The newest change wins: an older one answers ``stale``."""
        title_id = body.get("title_id")
        origin = body.get("origin") or "tv"
        at_ms = body.get("at_ms")

        if not isinstance(title_id, str) or not IMDB_RE.match(title_id):
            return bad("The title id is not an IMDb id.")
        if origin not in ORIGINS or origin == "stremio":
            return bad("The origin is tv or web.")
        if at_ms is not None and (
            isinstance(at_ms, bool) or not isinstance(at_ms, int) or at_ms < 0
        ):
            return bad("at_ms is epoch milliseconds.")

        poster = str(body.get("poster") or "")
        now = now_ms()

        try:
            result = progress.set(
                user.name,
                title_id,
                str(body.get("video_id") or ""),
                body.get("position_ms"),
                body.get("duration_ms"),
                type=str(body.get("type") or ""),
                name=str(body.get("name") or ""),
                poster=poster if poster_ok(poster) else "",
                origin=origin,
                at_ms=now if at_ms is None else at_ms,
                now_ms=now,
                next_video_id=str(body.get("next_video_id") or ""),
            )
        except StateError as exc:
            return bad(str(exc))

        if result.changed:
            sync = StremioStateSync(svc)
            sync.kick(user.name, delay_s=svc.cfg.films.stremio.progress_push_delay_s)

        return {
            "ok": True,
            "changed": result.changed,
            "stale": result.stale,
            "seq": progress.top_seq(user.name),
        }

    @app.get("/v1/films/progress/{title_id}")
    async def films_progress_title(title_id: str, user=Depends(current_user)) -> dict[str, Any]:
        """The resume of one title: ``last`` is its newest row, ``resume`` the same row when there is a position to resume from."""
        if not IMDB_RE.match(title_id):
            return bad("The title id is not an IMDb id.")

        return progress.resume(user.name, title_id)
