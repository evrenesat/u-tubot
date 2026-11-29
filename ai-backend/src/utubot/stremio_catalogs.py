"""The owner's Stremio add-on catalogs kept on the server, so the films home has real rows.

One row per user (``films_catalogs``) holds the first page of every home catalog the installed
add-ons declare, in the owner's Stremio order. The add-on list comes from
``POST https://api.strem.io/api/addonCollectionGet`` with the stored auth key; each catalog is read
from its add-on's own host, held to the address guard. The auth key stays in the secret store;
nothing here carries it. The TV reads the rows and asks for a later page by row key, never by URL.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from .stremio import (
    CatalogDescriptor,
    StremioClient,
    StremioError,
    parse_addon_collection,
)
from .stremio_library import STREMIO_SECRET

log = logging.getLogger(__name__)

# A page of this many or more means the add-on may have more; Stremio pages by `skip`.
MAX_SKIP = 5000
CONCURRENT_CATALOGS = 4
KEPT_ROW_KEYS = {"key", "addon", "name", "type", "id", "items", "has_more", "next_skip"}


def empty_payload() -> dict[str, Any]:
    return {"rows": []}


def public_payload(stored: dict[str, Any], synced_at: float | None) -> dict[str, Any]:
    """The stored catalogs without the add-on transport or paging details the TV does not need."""
    rows = []

    for row in stored.get("rows") or []:
        if isinstance(row, dict):
            rows.append({key: row.get(key) for key in KEPT_ROW_KEYS if key in row})

    return {"connected": True, "synced_at": synced_at, "rows": rows}


class FilmsCatalogs:
    """Stores, refreshes and pages the per-user add-on catalogs."""

    def __init__(self, svc: Any) -> None:
        self.svc = svc

    @property
    def db(self):
        return self.svc.db

    @property
    def cfg(self):
        return self.svc.cfg.films.stremio

    def connected(self, user: str) -> bool:
        secrets = self.svc.secrets

        return secrets is not None and bool(secrets.get(user, STREMIO_SECRET))

    def get(self, user: str) -> tuple[dict[str, Any], float] | None:
        row = self.db.one("SELECT json, synced_at FROM films_catalogs WHERE user=?", [user])

        if row is None:
            return None

        try:
            stored = json.loads(row["json"])
        except ValueError:
            return None

        return (stored if isinstance(stored, dict) else empty_payload()), row["synced_at"]

    def put(self, user: str, stored: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO films_catalogs(user, json, synced_at) VALUES(?,?,?) "
            "ON CONFLICT(user) DO UPDATE SET json=excluded.json, synced_at=excluded.synced_at",
            [user, json.dumps(stored), time.time()],
        )

    def forget(self, user: str) -> None:
        self.db.execute("DELETE FROM films_catalogs WHERE user=?", [user])

    def is_due(self, user: str, now: float) -> bool:
        row = self.db.one("SELECT synced_at FROM films_catalogs WHERE user=?", [user])

        return row is None or now - row["synced_at"] >= self.cfg.catalog_refresh_s

    def _client(self) -> StremioClient:
        return StremioClient(self.cfg, transport=self.svc.stremio_transport)

    async def _row(
        self, client: StremioClient, key: int, descriptor: CatalogDescriptor
    ) -> dict[str, Any] | None:
        try:
            page = await client.catalog(descriptor, skip=0, page_size=self.cfg.catalog_page_size)
        except StremioError as exc:
            # One add-on that is down must not empty the home; the others still show.
            log.warning("stremio catalog %s failed: %s", descriptor.addon, exc.message)
            return None

        if not page.items:
            return None

        return {
            "key": str(key),
            "addon": descriptor.addon,
            "name": descriptor.name,
            "type": descriptor.type,
            "id": descriptor.id,
            "transport": descriptor.transport_url,
            "skip": descriptor.skip,
            "items": page.items,
            "has_more": page.has_more,
            "next_skip": page.next_skip,
        }

    async def refresh(self, user: str) -> dict[str, Any]:
        """Read the add-on list and the first page of each catalog, keep them. Raises StremioError."""
        secrets = self.svc.secrets
        auth_key = secrets.get(user, STREMIO_SECRET) if secrets is not None else None

        if not auth_key:
            raise StremioError("Connect your Stremio account first.", reason="auth")

        client = self._client()
        descriptors = parse_addon_collection(
            await client.addon_collection(auth_key), self.cfg.max_catalogs
        )

        semaphore = asyncio.Semaphore(CONCURRENT_CATALOGS)

        async def fetch(key: int, descriptor: CatalogDescriptor):
            async with semaphore:
                return await self._row(client, key, descriptor)

        rows = await asyncio.gather(
            *(fetch(key, descriptor) for key, descriptor in enumerate(descriptors))
        )
        stored = {"rows": [row for row in rows if row is not None]}
        self.put(user, stored)

        return public_payload(stored, self._synced_at(user))

    def _synced_at(self, user: str) -> float | None:
        found = self.get(user)

        return found[1] if found is not None else None

    async def load(self, user: str, *, refresh: bool = False) -> dict[str, Any]:
        """The kept catalogs, refreshing when missing, due or asked. A failed refresh keeps old rows."""
        stored = self.get(user)

        if stored is not None and not refresh and not self.is_due(user, time.time()):
            return public_payload(stored[0], stored[1])

        try:
            return await self.refresh(user)
        except StremioError:
            if stored is not None:
                return public_payload(stored[0], stored[1])

            raise

    async def page(self, user: str, key: str, skip: int) -> dict[str, Any]:
        """One later page of a stored row, read from its add-on; the caller names a row, not a URL."""
        stored = self.get(user)

        if stored is None:
            raise StremioError("The catalogs are not loaded yet.", reason="format")

        row = next((row for row in stored[0].get("rows") or [] if str(row.get("key")) == key), None)

        if not isinstance(row, dict):
            raise StremioError("Unknown catalog.", reason="format")

        items = row.get("items") or []

        if skip <= 0:
            return {
                "items": items,
                "has_more": bool(row.get("has_more")),
                "next_skip": int(row.get("next_skip") or 0),
            }

        transport = row.get("transport")
        catalog_type = row.get("type")
        catalog_id = row.get("id")

        if (
            not row.get("skip")
            or not isinstance(transport, str)
            or not isinstance(catalog_type, str)
            or not isinstance(catalog_id, str)
            or skip > MAX_SKIP
        ):
            return {"items": [], "has_more": False, "next_skip": 0}

        descriptor = CatalogDescriptor(
            addon=str(row.get("addon") or ""),
            transport_url=transport,
            type=catalog_type,
            id=catalog_id,
            name=str(row.get("name") or ""),
            skip=True,
        )
        page = await self._client().catalog(
            descriptor, skip=skip, page_size=self.cfg.catalog_page_size
        )

        return {"items": page.items, "has_more": page.has_more, "next_skip": page.next_skip}
