"""The films library states (see ``film_states.py``): get, set, clear, and a change feed for the TV.

- ``GET    /v1/films/states``           every state that is on, with ``seq``; with ``since=<seq>`` the feed after it, removals included.
- ``PUT    /v1/films/states``           ``{"title_id","state","on","video_id"?,"type"?,"name"?,"poster"?,"origin"?,"at_ms"?}``.
- ``DELETE /v1/films/states/{title_id}`` turn off every state of the title (and its episodes).
- ``GET    /v1/films/states/titles``    the library for the web page: one entry per title with its states.
- ``GET    /v1/films/stream-prefs/{series}`` the stream signature the viewer uses for a series: ``{"signature": {...}|null, "updated_ms"}``.
- ``PUT    /v1/films/stream-prefs/{series}`` ``{"signature": {...}}`` stores it (replaces the one kept).
- ``DELETE /v1/films/stream-prefs/{series}`` forgets it.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Query
from fastapi.responses import JSONResponse

from .film_states import IMDB_RE, ORIGINS, FilmStates, StateError
from .film_stream_prefs import FilmStreamPrefs, StreamPrefError
from .stremio_sync import StremioStateSync

MS_PER_S = 1000


def install_film_state_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    states = FilmStates(svc.db)
    stream_prefs = FilmStreamPrefs(svc.db)

    def now_ms() -> int:
        return int(time.time() * MS_PER_S)

    def poster_ok(poster: str) -> bool:
        parts = urlsplit(poster)

        return f"{parts.scheme}://{parts.netloc}" in svc.cfg.films.poster_origins

    def bad(message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=400)

    @app.get("/v1/films/states")
    async def films_states(
        since: int | None = Query(None, ge=0), user=Depends(current_user)
    ) -> dict[str, Any]:
        """Every state that is on now, or (``since``) the changes after that ``seq``, removals included."""
        if since is None:
            return states.snapshot(user.name)

        return states.changes(user.name, since)

    @app.put("/v1/films/states")
    async def films_state_set(body: dict[str, Any], user=Depends(current_user)) -> dict[str, Any]:
        """Turn one state on or off. The newest change wins: an older one answers ``stale``."""
        title_id, state, on = body.get("title_id"), body.get("state"), body.get("on")
        origin = body.get("origin") or "tv"
        at_ms = body.get("at_ms")

        if not isinstance(title_id, str) or not isinstance(state, str) or not isinstance(on, bool):
            return bad("title_id, state and on are needed.")
        if origin not in ORIGINS or origin == "stremio":
            return bad("The origin is tv or web.")
        if at_ms is not None and (
            isinstance(at_ms, bool) or not isinstance(at_ms, int) or at_ms < 0
        ):
            return bad("at_ms is epoch milliseconds.")

        poster = str(body.get("poster") or "")
        now = now_ms()

        try:
            result = states.set(
                user.name,
                title_id,
                state,
                on,
                video_id=str(body.get("video_id") or ""),
                type=str(body.get("type") or ""),
                name=str(body.get("name") or ""),
                poster=poster if poster_ok(poster) else "",
                origin=origin,
                at_ms=now if at_ms is None else at_ms,
                now_ms=now,
            )
        except StateError as exc:
            return bad(str(exc))

        if result.changed:
            StremioStateSync(svc).kick(user.name)
            svc.taste.mark(user.name)

        return {
            "ok": True,
            "changed": result.changed,
            "stale": result.stale,
            "seq": states.top_seq(user.name),
        }

    @app.delete("/v1/films/states/{title_id}")
    async def films_state_clear(
        title_id: str, origin: str = "tv", user=Depends(current_user)
    ) -> dict[str, Any]:
        if not IMDB_RE.match(title_id):
            return bad("The title id is not an IMDb id.")
        if origin not in ORIGINS or origin == "stremio":
            return bad("The origin is tv or web.")

        now = now_ms()
        count = states.clear_title(user.name, title_id, origin=origin, at_ms=now, now_ms=now)

        if count:
            StremioStateSync(svc).kick(user.name)
            svc.taste.mark(user.name)

        return {"ok": True, "cleared": count}

    @app.get("/v1/films/states/titles")
    async def films_state_titles(user=Depends(current_user)) -> dict[str, Any]:
        return {"titles": states.titles(user.name)}

    @app.get("/v1/films/stream-prefs/{series}")
    async def films_stream_pref_get(series: str, user=Depends(current_user)) -> dict[str, Any]:
        if not IMDB_RE.match(series):
            return bad("The series id is not an IMDb id.")

        return stream_prefs.get(user.name, series) or {"signature": None, "updated_ms": 0}

    @app.put("/v1/films/stream-prefs/{series}")
    async def films_stream_pref_set(
        series: str, body: dict[str, Any], user=Depends(current_user)
    ) -> dict[str, Any]:
        try:
            FilmStreamPrefs.check_series(series)
            return {
                "ok": True,
                **stream_prefs.set(user.name, series, body.get("signature"), now_ms()),
            }
        except StreamPrefError as exc:
            return bad(str(exc))

    @app.delete("/v1/films/stream-prefs/{series}")
    async def films_stream_pref_forget(series: str, user=Depends(current_user)) -> dict[str, Any]:
        if not IMDB_RE.match(series):
            return bad("The series id is not an IMDb id.")

        return {"ok": True, "forgotten": stream_prefs.forget(user.name, series)}
