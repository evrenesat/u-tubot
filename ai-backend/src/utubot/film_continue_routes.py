"""Continue watching of the signed-in user, derived on the server (`GET /v1/films/continue`, design sections C and E3).

The answer is ``derive_continue`` over the user's progress rows, watched states and the stored episode lists, at the server
clock. ``seq`` is the top progress seq the list was computed from; ``ETag`` is a hash of the answer without ``generated_ms``,
so ``If-None-Match`` gets ``304`` when nothing changed. At most 100 cards are returned (newest first) and ``more`` is true when
others are left out. ``episodes`` carries the stored episode list of every series with a live progress row whose list exists,
as ``{"season","episode","name","released_ms"}`` entries, so every TV fills its episode cache from the same answer. ``watched_ids`` is the sorted watched set (film title ids and episode ids) from ``film_states``, so the TV reads the authoritative watched information from the answer. A series
whose list is missing or a day old starts one background fetch (never awaited here); its card waits for the list as
``finished_unknown`` if its newest activity is a finished episode.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response

from .film_continue import derive_continue
from .film_continue_seen import consistency_findings, record, wait_ms
from .film_progress import FilmProgress
from .film_states import SERIES, WATCHED

MS_PER_S = 1000
MAX_CARDS = 100


def _etag(answer: dict[str, Any]) -> str:
    stable = {key: value for key, value in answer.items() if key != "generated_ms"}
    body = json.dumps(stable, sort_keys=True, separators=(",", ":"), default=str)
    return '"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:32] + '"'


def _not_modified(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    if if_none_match.strip() == "*":
        return True
    wanted = {entry.strip() for entry in if_none_match.split(",")}
    return etag in wanted or ("W/" + etag) in wanted


def continue_answer(svc: Any, user: str, now_ms: int) -> dict[str, Any]:
    db = svc.db
    rows = [dict(row) for row in db.all("SELECT * FROM film_progress WHERE user=?", [user])]
    watched = [
        row["video_id"] or row["title_id"]
        for row in db.all(
            "SELECT title_id, video_id FROM film_states WHERE user=? AND state=? AND value=1",
            [user, WATCHED],
        )
    ]
    lists: dict[str, list[dict[str, Any]]] = {}
    for title_id in sorted(
        {row["title_id"] for row in rows if row["type"] == SERIES and not row["removed"]}
    ):
        found = svc.film_episodes.list_of(title_id)
        if found is not None:
            lists[title_id] = found["episodes"]
    shown, hidden = derive_continue(rows, watched, lists, {}, now_ms)
    episodes = {
        title_id: [
            {
                "season": entry["season"],
                "episode": entry["episode"],
                "name": entry["name"],
                "released_ms": entry["released_ms"],
            }
            for entry in entries
        ]
        for title_id, entries in lists.items()
    }

    return {
        "seq": FilmProgress(db).top_seq(user),
        "generated_ms": now_ms,
        "more": len(shown) > MAX_CARDS,
        "items": shown[:MAX_CARDS],
        "hidden": hidden,
        "episodes": episodes,
        "watched_ids": sorted(set(watched)),
    }


def install_film_continue_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    admin_user = d.admin_user

    def now_ms() -> int:
        return int(time.time() * MS_PER_S)

    def start_list_fetches(user: str) -> None:
        series = sorted(
            {
                row["title_id"]
                for row in svc.db.all(
                    "SELECT DISTINCT title_id FROM film_progress WHERE user=? AND type=? AND removed=0",
                    [user, SERIES],
                )
            }
        )
        started = 0
        for title_id in series:
            if started >= svc.cfg.films.episodes_kick_max:
                break
            if svc.film_episodes.due(title_id):
                started += svc.film_episodes.kick(title_id)

    @app.get("/v1/films/continue")
    async def films_continue(request: Request, user=Depends(current_user)) -> Any:
        """Continue watching: `{"seq","generated_ms","more","items","hidden","episodes"}` (see the module text); 304 when the ETag matches."""
        start_list_fetches(user.name)
        now = now_ms()
        answer = continue_answer(svc, user.name, now)
        device_id = svc.auth.device_id_of(getattr(request.state, "principal", None))
        if device_id is not None:
            record(svc.db, user.name, device_id, answer["seq"], now)
        etag = _etag(answer)
        if _not_modified(request.headers.get("if-none-match"), etag):
            return Response(status_code=304, headers={"ETag": etag})

        return JSONResponse(answer, headers={"ETag": etag})

    @app.get("/v1/admin/continue-consistency")
    async def admin_continue_consistency(admin=Depends(admin_user)) -> dict[str, Any]:
        """The devices behind the newest progress beyond the wait, as findings with plain sentences (admin only)."""
        now = now_ms()
        return {
            "findings": consistency_findings(
                svc.db,
                now,
                wait_ms(svc.cfg.films.continue_seen_wait_hours),
                svc.auth.user_names(),
            )
        }
