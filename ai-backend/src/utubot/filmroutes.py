"""The TV's subtitle picker for a film: a list of subtitles for the stream, one of them as WebVTT, the remembered choice,
and the sync of one of them against the stream (`subsync_service.py`).

The TV asks the server, which already has the add-on client and its cache (`films.py`), instead of
holding a second client. Only the IMDb id, season and episode, the stream's file name and size and the
viewer's language reach the add-on; the TV names a subtitle by the id of the list, never by an address.

The sync routes carry the stream's address in the body (as a film cut does: kept in memory, never stored,
logged or echoed) and the release facts as the query parameters of the list and the file routes.

It also answers the name of an episode (`GET /v1/films/episode-title`, `episode_titles.py`) and keeps a name the TV found
(`POST`), so the title of an episode is whole on every screen.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from .episode_titles import MAX_NAME_CHARS
from .film_states import IMDB_RE
from .film_subtitle_prefs import SubtitlePrefs, SubtitlePrefsError
from .films import FilmRefused, film_source
from .subsync_service import REASON_BUSY, REASON_SUBTITLE, STATE_RUNNING

MAX_LANG_CHARS = 16
MAX_FILE_NAME_CHARS = 400
MAX_SUBTITLE_ID_CHARS = 64
MAX_STREAM_URL_CHARS = 4096  # as long as a cut's `stream_url`
STATUS_BY_REASON = {"none": 404, "service": 502}
SYNC_RUNNING = 202  # the job runs; the client polls the same route
SYNC_BUSY = 409  # another film is being synced right now


class SubtitleSyncBody(BaseModel):
    """What the TV sends to start one sync: the stream's address and the two release facts the job needs
    beyond the subtitle itself. The address is never stored, logged or echoed (`repr=False`)."""

    stream_url: str = Field(min_length=1, max_length=MAX_STREAM_URL_CHARS, repr=False)
    duration_ms: int | None = Field(None, ge=1)
    audio_lang: str | None = Field(None, max_length=MAX_LANG_CHARS)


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

    def sync_answer(answer: dict) -> JSONResponse:
        """The job's body (`subsync_service.py`) with its status: 202 while it runs, 409 while another
        film is synced, 404 for a subtitle the server does not offer, 200 for a stored or a finished one."""
        reason = answer.get("reason")
        if reason == REASON_BUSY:
            return JSONResponse(answer, status_code=SYNC_BUSY)
        if reason == REASON_SUBTITLE:
            return JSONResponse(answer, status_code=404)
        if answer.get("state") == STATE_RUNNING:
            return JSONResponse(answer, status_code=SYNC_RUNNING)
        return JSONResponse(answer, status_code=200)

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

    @app.get("/v1/films/subtitles/fit")
    async def film_subtitle_fit(
        source_key: str = Query(..., max_length=64),
        file_name: str = Query(..., min_length=1, max_length=MAX_FILE_NAME_CHARS),
        size: int | None = Query(None, ge=0),
        lang: str | None = Query(None, max_length=MAX_LANG_CHARS),
        duration_ms: int | None = Query(None, ge=1),
        user=Depends(current_user),
    ):
        """`{"evidence": false, "subtitles": []}`, or `{"evidence": true, "best": <id|null>,
        "subtitles": [{"id","verdict","offset_ms","scale","confidence","anchors"}]}`.

        Every listed subtitle of this stream scored against the words already heard of the release:
        no film byte is read and no speech engine runs. `best` is the subtitle the TV may apply at once
        (a confident `in_sync` or `shift`, the most anchors). The facts are the list route's own.
        """
        source = source_of(source_key, file_name)
        if isinstance(source, JSONResponse):
            return source
        try:
            return await svc.subsync.fit_all(source, file_name, size, lang, duration_ms)
        except FilmRefused as exc:
            return refused(exc)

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

    @app.post("/v1/films/subtitles/{subtitle}/sync")
    async def film_subtitle_sync_start(
        subtitle: str,
        body: SubtitleSyncBody,
        source_key: str = Query(..., max_length=64),
        file_name: str = Query(..., min_length=1, max_length=MAX_FILE_NAME_CHARS),
        size: int | None = Query(None, ge=0),
        user=Depends(current_user),
    ):
        """Starts the sync of one listed subtitle against the stream and answers the job's state.

        The body is `{"stream_url","duration_ms"?,"audio_lang"?}`; the release facts are the query
        parameters of the list and the file routes. 202 while the job runs, 200 when a stored result
        answers, 400 for a bad fact, 404 for a subtitle the server does not offer, 409 while another
        film is being synced. The address is never stored, logged or echoed.
        """
        if not subtitle or len(subtitle) > MAX_SUBTITLE_ID_CHARS:
            return JSONResponse({"error": "unknown subtitle"}, status_code=404)
        source = source_of(source_key, file_name)
        if isinstance(source, JSONResponse):
            return source
        answer = await svc.subsync.start(
            source,
            file_name,
            size,
            subtitle,
            body.stream_url,
            body.duration_ms,
            body.audio_lang,
        )
        return sync_answer(answer)

    @app.get("/v1/films/subtitles/{subtitle}/sync")
    async def film_subtitle_sync_status(
        subtitle: str,
        source_key: str = Query(..., max_length=64),
        file_name: str = Query(..., min_length=1, max_length=MAX_FILE_NAME_CHARS),
        size: int | None = Query(None, ge=0),
        user=Depends(current_user),
    ):
        """The same body for one listed subtitle: the running job, the stored verdict, the last failure
        of this process, or `none`. The same statuses as the start, without a body."""
        if not subtitle or len(subtitle) > MAX_SUBTITLE_ID_CHARS:
            return JSONResponse({"error": "unknown subtitle"}, status_code=404)
        source = source_of(source_key, file_name)
        if isinstance(source, JSONResponse):
            return source
        return sync_answer(await svc.subsync.status(source, file_name, size, subtitle))

    @app.get("/v1/films/episode-title")
    async def film_episode_title(
        imdb: str = Query(..., max_length=16),
        season: int = Query(..., ge=0, le=999),
        episode: int = Query(..., ge=1, le=9999),
        user=Depends(current_user),
    ):
        """`{"name":"..."}`: the episode's name from the meta add-on or the server's cache; "" when neither has one."""
        if not IMDB_RE.match(imdb):
            return JSONResponse({"error": "unknown title"}, status_code=400)
        try:
            name = await svc.episode_titles.lookup(imdb, season, episode)
        except FilmRefused as exc:
            return refused(exc)
        return {"name": name}

    @app.get("/v1/films/episodes/{title_id}")
    async def film_episode_list(
        title_id: str,
        season: int | None = Query(None, ge=1, le=999),
        episode: int | None = Query(None, ge=1, le=9999),
        user=Depends(current_user),
    ):
        """The series' episode list the server keeps (`film_episodes.py`): `{"title_id","fetched_ms","ok_ms","episode_count","error","episodes","cast"}`.
        A series without a list yet is fetched once here; a failed fetch answers its error and no episodes. When
        `season` and `episode` name an episode page, its guest stars are asked slowly (cached for 30 days) and
        delay the answer by at most `tvmaze_timeout_s`."""
        if not IMDB_RE.match(title_id):
            return JSONResponse({"error": "unknown title"}, status_code=400)
        if (season is None) != (episode is None):
            return JSONResponse({"error": "unknown episode"}, status_code=400)
        episodes = svc.film_episodes
        if episodes.list_of(title_id) is None:
            await episodes.refresh(title_id)
        if season is not None and episode is not None:
            await episodes.guests(title_id, season, episode)
        return episodes.list_of(title_id)

    @app.get("/v1/films/episodes/{title_id}/{season}/{episode}")
    async def film_episode_page(
        title_id: str,
        season: int,
        episode: int,
        user=Depends(current_user),
    ):
        """The same series list when an episode page names the episode: its guest stars are asked only here."""
        if not IMDB_RE.match(title_id) or not 1 <= season <= 999 or not 1 <= episode <= 9999:
            return JSONResponse({"error": "unknown episode"}, status_code=400)
        episodes = svc.film_episodes
        if episodes.list_of(title_id) is None:
            await episodes.refresh(title_id)
        await episodes.guests(title_id, season, episode)
        return episodes.list_of(title_id)

    @app.post("/v1/films/episode-title")
    async def film_episode_title_keep(body: dict[str, Any], user=Depends(current_user)):
        """Keeps a name the TV found for an episode (`imdb`, `season`, `episode`, `name`); answers the name kept."""
        imdb = str(body.get("imdb", ""))
        name = str(body.get("name", ""))[:MAX_NAME_CHARS]
        try:
            season = int(body.get("season", -1))
            episode = int(body.get("episode", 0))
        except (TypeError, ValueError):
            return JSONResponse({"error": "unknown episode"}, status_code=400)
        if not IMDB_RE.match(imdb) or not 0 <= season <= 999 or not 1 <= episode <= 9999:
            return JSONResponse({"error": "unknown episode"}, status_code=400)
        return {"name": svc.episode_titles.remember(imdb, season, episode, name)}
