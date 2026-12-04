"""The TV's subtitle picker for a film: a list of subtitles for the stream, one of them as WebVTT, and the remembered choice.

The TV asks the server, which already has the add-on client and its cache (`films.py`), instead of
holding a second client. Only the IMDb id, season and episode, the stream's file name and size and the
viewer's language reach the add-on; the TV names a subtitle by the id of the list, never by an address.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Query
from fastapi.responses import JSONResponse, Response

from .film_subtitle_prefs import SubtitlePrefs, SubtitlePrefsError
from .films import FilmRefused, film_source

MAX_LANG_CHARS = 16
MAX_FILE_NAME_CHARS = 400
MAX_SUBTITLE_ID_CHARS = 64
STATUS_BY_REASON = {"none": 404, "service": 502}


def install_film_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    prefs = SubtitlePrefs(svc.db)

    def source_of(source_key: str, file_name: str):
        try:
            return film_source(source_key, file_name)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    def refused(exc: FilmRefused) -> JSONResponse:
        return JSONResponse(
            {"error": exc.message}, status_code=STATUS_BY_REASON.get(exc.reason, 502)
        )

    @app.get("/v1/films/subtitles")
    async def film_subtitles(
        source_key: str = Query(..., max_length=64),
        file_name: str = Query(..., min_length=1, max_length=MAX_FILE_NAME_CHARS),
        size: int | None = Query(None, ge=0),
        lang: str | None = Query(None, max_length=MAX_LANG_CHARS),
        duration_ms: int | None = Query(None, ge=1),
        show_all: bool = Query(False),
        fresh: bool = Query(False),
        user=Depends(current_user),
    ):
        """`{"subtitles":[...],"attempts":[{"source","how","count"}],"reason"?}`: the viewer's language, then English.

        Each subtitle is `{"id","lang","name","score","hash_match","best"?}`. With the release's length (`duration`,
        milliseconds) a subtitle whose timing does not fit is left out; `show_all` lists it with
        `may_be_out_of_sync` instead (never chosen by the TV on its own). `reason` says why the list is empty.
        ``fresh=true`` asks the add-on again instead of answering from its one-hour cache (the TV's "Request subtitles").
        """
        source = source_of(source_key, file_name)
        if isinstance(source, JSONResponse):
            return source
        try:
            found = await svc.cuts.films.listing(
                source,
                file_name=file_name,
                size_bytes=size,
                preferred_language=lang,
                duration_ms=duration_ms,
                show_all=show_all,
                fresh=fresh,
            )
        except FilmRefused as exc:
            return refused(exc)
        body: dict[str, Any] = {"subtitles": found.subtitles, "attempts": found.attempts}
        if found.reason:
            body["reason"] = found.reason
        return body

    @app.get("/v1/films/prefs/subtitles")
    async def film_subtitle_prefs_get(user=Depends(current_user)):
        """`{"default":{"on","lang","last"},"titles":{"<title id>":{"on","lang","last"}}}`: the remembered subtitle choice."""
        return prefs.get(user.name)

    @app.put("/v1/films/prefs/subtitles")
    async def film_subtitle_prefs_put(body: dict[str, Any], user=Depends(current_user)):
        """Keeps the whole document the TV sent (the newest one wins). 400 for a value that is not a valid choice."""
        try:
            return prefs.put(user.name, body)
        except SubtitlePrefsError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    @app.get("/v1/films/subtitles/{subtitle}.vtt")
    async def film_subtitle_file(
        subtitle: str,
        source_key: str = Query(..., max_length=64),
        file_name: str = Query(..., min_length=1, max_length=MAX_FILE_NAME_CHARS),
        size: int | None = Query(None, ge=0),
        user=Depends(current_user),
    ):
        if not subtitle or len(subtitle) > MAX_SUBTITLE_ID_CHARS:
            return JSONResponse({"error": "unknown subtitle"}, status_code=404)
        source = source_of(source_key, file_name)
        if isinstance(source, JSONResponse):
            return source
        try:
            body = await svc.cuts.films.webvtt_of(
                source, file_name=file_name, size_bytes=size, subtitle=subtitle
            )
        except FilmRefused as exc:
            return refused(exc)
        return Response(body, media_type="text/vtt; charset=utf-8")
