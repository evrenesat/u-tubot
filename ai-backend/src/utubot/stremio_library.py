"""The owner's Stremio library kept on the server, so the TV needs no button to see it.

One row per user (``films_library``) holds the mapped library and Stremio's Continue watching list
(``stremio.continue_watching``). It is rewritten after each web import and by a daily refresh, and
read by ``GET /v1/films/library``. The auth key stays in the secret store; nothing here carries it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from .film_continue_seen import ConsistencyCheck
from .stremio import (
    StremioClient,
    StremioError,
    continue_watching,
    map_library,
)
from .stremio_sync import StremioStateSync
from .urlguard import system_resolver

log = logging.getLogger(__name__)

STREMIO_SECRET = "films_stremio_auth"


def item_json(item: Any) -> dict[str, Any]:
    return {
        "id": item.id,
        "type": item.type,
        "title_id": item.title_id,
        "name": item.name,
        "poster": item.poster,
        "season": item.season,
        "episode": item.episode,
        "position_ms": item.position_ms,
        "watched": item.watched,
        "last_watched": item.last_watched,
        "last_watched_ms": item.last_watched_ms,
    }


def continue_json(entry: Any) -> dict[str, Any]:
    return {
        "id": entry.id,
        "type": entry.type,
        "title_id": entry.title_id,
        "name": entry.name,
        "poster": entry.poster,
        "season": entry.season,
        "episode": entry.episode,
        "position_ms": entry.position_ms,
        "duration_ms": entry.duration_ms,
        "mtime_ms": entry.mtime_ms,
    }


def build_payload(raw_library: Any) -> dict[str, Any]:
    """The stored shape of a library read: mapped items, Stremio's Continue watching, the counts."""
    items, unmapped = map_library(raw_library)
    cont = continue_watching(raw_library)

    return {
        "watchlist": len(items),
        "resume": sum(1 for item in items if item.position_ms > 0),
        "watched": sum(1 for item in items if item.watched),
        "unmapped": unmapped,
        "items": [item_json(item) for item in items],
        "continue": [continue_json(entry) for entry in cont],
    }


class FilmsLibrary:
    """Stores and refreshes the per-user library."""

    def __init__(self, svc: Any) -> None:
        self.svc = svc

    @property
    def db(self):
        return self.svc.db

    def get(self, user: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT json, synced_at FROM films_library WHERE user=?", [user])

        if row is None:
            return None

        payload = json.loads(row["json"])
        payload["synced_at"] = row["synced_at"]

        return payload

    def put(self, user: str, payload: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO films_library(user, json, synced_at) VALUES(?,?,?) "
            "ON CONFLICT(user) DO UPDATE SET json=excluded.json, synced_at=excluded.synced_at",
            [user, json.dumps(payload), time.time()],
        )

    def forget(self, user: str) -> None:
        self.db.execute("DELETE FROM films_library WHERE user=?", [user])

    def connected(self, user: str) -> bool:
        secrets = self.svc.secrets

        return secrets is not None and bool(secrets.get(user, STREMIO_SECRET))

    async def refresh(self, user: str) -> dict[str, Any]:
        """Read the library with the stored key, store it and return it. Raises StremioError."""
        secrets = self.svc.secrets
        auth_key = secrets.get(user, STREMIO_SECRET) if secrets is not None else None

        if not auth_key:
            raise StremioError("Connect your Stremio account first.", reason="auth")

        client = StremioClient(
            self.svc.cfg.films.stremio,
            transport=self.svc.stremio_transport,
            resolver=self.svc.stremio_resolver or system_resolver,
        )
        raw = await client.library(auth_key)
        sync = StremioStateSync(self.svc)

        if sync.active(user):
            # Two-way: pull what Stremio changed later, push what changed here (stremio_sync.py)
            outcome = await sync.sync(user, raw)

            if outcome.pushed or outcome.progress_pushed:
                raw = await client.library(auth_key)

        payload = build_payload(raw)
        self.put(user, payload)
        taste = getattr(self.svc, "taste", None)
        if taste is not None:
            taste.mark(user)

        return self.get(user) or payload

    def connected_users(self) -> list[str]:
        rows = self.db.all("SELECT DISTINCT user FROM user_secrets WHERE key=?", [STREMIO_SECRET])

        return [row["user"] for row in rows]

    def is_due(self, user: str, now: float) -> bool:
        row = self.db.one("SELECT synced_at FROM films_library WHERE user=?", [user])
        interval = self.svc.cfg.films.stremio.refresh_interval_s

        return row is None or now - row["synced_at"] >= interval

    async def refresh_due(self, now: float | None = None) -> int:
        """Refresh every connected user whose library is older than the interval. Returns how many."""
        now = time.time() if now is None else now
        done = 0

        for user in self.connected_users():
            if not self.is_due(user, now):
                continue

            try:
                await self.refresh(user)
                done += 1
            except Exception as exc:  # noqa: BLE001 - one user's failure must not stop the others
                # Only the class and the plain message: never the key or the request.
                message = exc.message if isinstance(exc, StremioError) else type(exc).__name__
                log.warning("stremio library refresh failed for %s: %s", user, message)

        return done

    async def run(self) -> None:
        """The daily loop: look for due libraries, due episode lists and devices behind the Continue list every ``refresh_check_s``."""
        check_s = self.svc.cfg.films.stremio.refresh_check_s
        consistency = ConsistencyCheck(self.svc)

        while True:
            now_s = time.time()
            if consistency.due(now_s):
                try:
                    consistency.run(now_ms=int(now_s * 1000))
                except Exception:  # noqa: BLE001 - a failed consistency check must not stop the daily loop
                    log.exception("continue watching consistency check failed")
            await self.refresh_due()
            try:
                await self.svc.film_episodes.refresh_due()
            except Exception:  # noqa: BLE001 - a failed episode pass must not stop the Stremio refresh
                log.exception("episode list refresh pass failed")
            try:
                await self.svc.film_ratings.refresh_daily()
            except Exception:  # noqa: BLE001 - a failed IMDb pass must not stop the Stremio refresh
                log.exception("IMDb dataset pass failed")
            taste = getattr(self.svc, "taste", None)
            try:
                if taste is not None:
                    await taste.daily()
            except Exception:  # noqa: BLE001 - a failed taste pass must not stop the Stremio refresh
                log.exception("taste profile pass failed")
            await asyncio.sleep(check_s)
