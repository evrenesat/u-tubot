"""The scores of a film or series for the clients: `GET /v1/films/ratings?ids=`.

One call carries the ids of the titles a screen shows (a film or a series, by IMDb id); the server answers
what it has and fetches what is due (`film_ratings.py`). The clients only read: they name no address and
hold no key of the ratings service. The IMDb score comes from IMDb's daily files without a key; the ratings
service's key only adds the Rotten Tomatoes scores and the rest of a title's facts. A server with neither a
score nor a key answers `enabled: false` and no scores.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Query
from fastapi.responses import JSONResponse

from .film_states import IMDB_RE

MAX_IDS_TEXT = 4000


def install_film_ratings_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user

    @app.get("/v1/films/ratings")
    async def film_ratings(
        ids: str = Query("", max_length=MAX_IDS_TEXT),
        user=Depends(current_user),
    ) -> dict[str, Any]:
        """`{"enabled","items":[{"id","type","imdb","imdb_votes","rt_critics","rt_audience","year","runtime","fetched_ms","ok_ms","error"}]}`.

        `ids` is a comma-separated list of IMDb ids (at most `[films.ratings] max_ids`, a title asked twice
        once). `imdb` is the IMDb score out of ten, `rt_critics` and `rt_audience` whole percents; each is
        null when the source names none. The IMDb score comes from IMDb's daily files (no key needed) and wins
        when known; the ratings key adds the Rotten Tomatoes ones. `enabled` is false when neither source can
        answer: then `items` is empty and no client asks again. A bad id is `400 {"error":"unknown title"}`.
        """
        ratings = svc.film_ratings
        wanted = list(dict.fromkeys(part.strip() for part in ids.split(",") if part.strip()))

        if any(not IMDB_RE.match(part) for part in wanted):
            return JSONResponse({"error": "unknown title"}, status_code=400)
        if len(wanted) > ratings.cfg.max_ids:
            return JSONResponse({"error": "too many titles"}, status_code=400)

        return {"enabled": ratings.enabled(), "items": await ratings.items(wanted)}
