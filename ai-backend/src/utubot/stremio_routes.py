"""The owner's Stremio account for the films library: log in and import the watch state.

The server logs in with the owner's email and password, keeps only the returned auth key (encrypted
in the secret store, ``films_stremio_auth``), and never stores or logs the password. The import reads
the library with that key and returns the mapped titles and the counts; the TV applies them to its
own films store, so the auth key never leaves the server.

Endpoints:
- ``POST /v1/films/stremio/login``     ``{"email","password"}`` -> sign in, keep the auth key.
- ``POST /v1/films/stremio/import``    read the library, map it, keep it, return the items and the counts.
- ``GET  /v1/films/library``           the kept library: items, Stremio's Continue watching, counts.
- ``GET  /v1/films/catalogs``          the catalog rows of the user's Stremio add-ons (``stremio_catalogs``).
- ``GET  /v1/films/catalog``           one page of a row (``key``, ``skip``, ``genre``): posters and ``has_more``.
- ``GET  /v1/films/search``            ``q``: the rows of the add-ons' search catalogs (Movies, Series, then other add-ons), Stremio's order.
- ``POST /v1/films/catalogs/refresh``  read the add-on collection again.
- ``GET|PUT|POST /v1/films/stremio/sync`` the two-way sync switch and status (PUT ``{"enabled"}``), and sync now (POST).
- ``GET  /v1/films/stremio/status``    ``{"set":true|false}`` whether the account is connected.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from .stremio import StremioClient
from .stremio_catalogs import FilmsCatalogs
from .stremio_library import STREMIO_SECRET, FilmsLibrary
from .stremio_sync import StremioStateSync
from .urlguard import system_resolver

MAX_EMAIL_CHARS = 254
MAX_PASSWORD_CHARS = 512
STATUS_BY_REASON = {"auth": 400, "service": 502, "format": 502}


def install_stremio_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user
    secrets = svc.secrets
    library = FilmsLibrary(svc)
    catalogs = FilmsCatalogs(svc)

    def client() -> StremioClient:
        return StremioClient(
            svc.cfg.films.stremio,
            transport=svc.stremio_transport,
            resolver=svc.stremio_resolver or system_resolver,
        )

    def refused(reason: str) -> int:
        return STATUS_BY_REASON.get(reason, 502)

    def stremio_error(exc: Any) -> JSONResponse:
        # A StremioError carries a plain, user-facing message and a reason; the password never
        # reaches the response.
        return JSONResponse({"error": exc.message}, status_code=refused(exc.reason))

    def email_ok(value: str) -> bool:
        value = (value or "").strip()
        return "@" in value and 1 <= len(value) <= MAX_EMAIL_CHARS

    def password_ok(value: Any) -> bool:
        return isinstance(value, str) and 1 <= len(value) <= MAX_PASSWORD_CHARS

    @app.post("/v1/films/stremio/login")
    async def stremio_login(
        body: dict[str, Any], request: Request, user=Depends(current_user)
    ) -> dict[str, Any]:
        """Sign in to Stremio and keep the auth key. The password is never stored or returned."""
        if not email_ok(body.get("email")) or not password_ok(body.get("password")):
            return JSONResponse(
                {"error": "Enter your Stremio email and password."}, status_code=400
            )

        try:
            auth_key = await client().login(body["email"].strip(), body["password"])
        except Exception as exc:  # noqa: BLE001 - StremioError is the only raised type
            return stremio_error(exc)

        # Stored encrypted, like the other films secrets, but kept on the server only: the import
        # runs here and the TV never receives the auth key.
        secrets.set(user.name, STREMIO_SECRET, auth_key, via="web", by=user.name)
        library.forget(user.name)
        return {"ok": True}

    @app.post("/v1/films/stremio/import")
    async def stremio_import(request: Request, user=Depends(current_user)) -> dict[str, Any]:
        """Read the library now, keep it for the TV, and return it with the counts."""
        try:
            return await library.refresh(user.name)
        except Exception as exc:  # noqa: BLE001
            return stremio_error(exc)

    @app.get("/v1/films/library")
    async def films_library(user=Depends(current_user)) -> dict[str, Any]:
        """The kept library (mapped items, Continue watching, counts) the TV syncs without a button.

        ``connected`` is false without a Stremio account. A connected account that was never read
        is read once here.
        """
        if not library.connected(user.name):
            return {"connected": False, "synced_at": None, "items": [], "continue": []}

        stored = library.get(user.name)
        sync = StremioStateSync(svc)

        if (
            stored is not None
            and sync.active(user.name)
            and sync.prefs.due(user.name, time.time(), svc.cfg.films.stremio.open_sync_min_age_s)
        ):
            # Films open: take Stremio's changes (and push ours) when the last sync is old enough
            try:
                stored = await library.refresh(user.name)
            except Exception:  # noqa: BLE001 - the kept copy still answers
                pass

        if stored is None:
            try:
                stored = await library.refresh(user.name)
            except Exception as exc:  # noqa: BLE001
                return stremio_error(exc)

        return {"connected": True, **stored}

    @app.get("/v1/films/catalogs")
    async def films_catalogs(user=Depends(current_user)) -> dict[str, Any]:
        """The catalog rows of the user's Stremio add-ons, in Stremio's order (cached; see `stremio_catalogs`)."""
        if not catalogs.connected(user.name):
            return {"connected": False, "rows": []}
        try:
            rows = await catalogs.rows(user.name)
        except Exception as exc:  # noqa: BLE001
            return stremio_error(exc)
        return {"connected": True, "rows": [row.public() for row in rows]}

    @app.get("/v1/films/catalog")
    async def films_catalog_page(
        key: str, skip: int = 0, genre: str = "", user=Depends(current_user)
    ) -> dict[str, Any]:
        """One page of a catalog row: its posters, and whether more follow (`skip` is how many the TV already has)."""
        if not catalogs.connected(user.name):
            return JSONResponse({"error": "Connect your Stremio account first."}, status_code=400)
        try:
            return await catalogs.page(user.name, key, skip, genre)
        except Exception as exc:  # noqa: BLE001
            return stremio_error(exc)

    @app.get("/v1/films/search")
    async def films_search(q: str = "", user=Depends(current_user)) -> dict[str, Any]:
        """Search the user's own add-ons that declare a search extra: Movies and Series rows first, then any other add-on's rows."""
        if not catalogs.connected(user.name):
            return {"connected": False, "rows": []}
        try:
            return {"connected": True, "rows": await catalogs.search(user.name, q)}
        except Exception as exc:  # noqa: BLE001
            return stremio_error(exc)

    @app.post("/v1/films/catalogs/refresh")
    async def films_catalogs_refresh(user=Depends(current_user)) -> dict[str, Any]:
        """Read the add-on collection again at the next request."""
        catalogs.refresh(user.name)
        return {"ok": True}

    @app.get("/v1/films/stremio/sync")
    async def stremio_sync_status(user=Depends(current_user)) -> dict[str, Any]:
        """The sync switch and the last result. Liked and disliked have no Stremio field and stay here."""
        sync = StremioStateSync(svc)

        return {
            **sync.prefs.status(user.name),
            "connected": sync.connected(user.name),
            "local_only": ["liked", "disliked"],
        }

    @app.put("/v1/films/stremio/sync")
    async def stremio_sync_set(body: dict[str, Any], user=Depends(current_user)) -> dict[str, Any]:
        """Turn the two-way sync of Want to watch and Watched with Stremio on or off (off: the server alone is the truth)."""
        enabled = body.get("enabled")

        if not isinstance(enabled, bool):
            return JSONResponse({"error": "enabled is true or false."}, status_code=400)

        sync = StremioStateSync(svc)

        if enabled and not sync.connected(user.name):
            return JSONResponse({"error": "Connect your Stremio account first."}, status_code=400)

        sync.prefs.set_enabled(user.name, enabled)

        return {**sync.prefs.status(user.name), "connected": sync.connected(user.name)}

    @app.post("/v1/films/stremio/sync")
    async def stremio_sync_now(user=Depends(current_user)) -> dict[str, Any]:
        """Sync now (the switch must be on): read Stremio, pull newer changes, push ours."""
        sync = StremioStateSync(svc)

        if not sync.active(user.name):
            return JSONResponse({"error": "Turn Stremio sync on first."}, status_code=400)

        try:
            await library.refresh(user.name)
        except Exception as exc:  # noqa: BLE001
            return stremio_error(exc)

        return sync.prefs.status(user.name)

    @app.get("/v1/films/stremio/status")
    async def stremio_status(user=Depends(current_user)) -> dict[str, bool]:
        connected = False

        if secrets is not None:
            connected = bool(secrets.get(user.name, STREMIO_SECRET))

        return {"set": connected}
