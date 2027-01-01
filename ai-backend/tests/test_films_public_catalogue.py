"""Films rows and search from the public catalogue (`[films] meta_url`, Cinemeta) when the account has no Stremio link.

The public catalogue is Cinemeta's add-on protocol: its `/manifest.json` lists the catalog rows, and
`/catalog/<type>/<id>[/search=<q>|skip=<n>].json` answers the posters. Accounts with a Stremio auth key keep
their add-on collection behaviour, and a Real-Debrid key is still delivered to the TV without any Stremio link.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from tests.test_device_settings import setup_tv
from tests.test_films import public
from utubot import secretstore as ss

META_HOST = "meta.example"
STREMIO_HOST = "api.strem.io"
CATALOG_HOST = "catalog.example"
AUTH_KEY = "the-auth-key"
RD_TOKEN = "rd-token-CANARY-1234"
ADDON_URL = "https://addon.example.org/KEY/manifest.json"
KEY = ss.new_master_key()
FIXTURES = Path(__file__).parent / "fixtures"
CINEMETA = json.loads((FIXTURES / "cinemeta_manifest.json").read_text())
DEXTER_SERIES = json.loads((FIXTURES / "cinemeta_search_dexter_series.json").read_text())
DEXTER_MOVIE = json.loads((FIXTURES / "cinemeta_search_dexter_movie.json").read_text())
OTHER = {
    "id": "org.example.docs",
    "version": "1.2.0",
    "name": "Documentary Shelf",
    "resources": ["catalog", "meta"],
    "types": ["movie"],
    "catalogs": [
        {"id": "docs", "type": "movie", "name": "Documentaries", "extra": [{"name": "skip"}]},
        {
            "id": "find",
            "type": "movie",
            "name": "Find",
            "extra": [{"name": "search", "isRequired": True}],
        },
    ],
}
COLLECTION = [
    {"manifest": CINEMETA, "transportUrl": f"https://{CATALOG_HOST}/manifest.json", "flags": {}},
    {"manifest": OTHER, "transportUrl": "https://docs.example.org/manifest.json", "flags": {}},
]
DOCS_FIND = {
    "metas": [
        {"id": "tt7000001", "type": "movie", "name": "Dexter Documentary", "poster": ""},
        {"id": "tt7000002", "type": "movie", "name": "Dexter Docs 2", "poster": "https://i/x.jpg"},
    ]
}


@pytest.fixture
def cfg(cfg, monkeypatch):
    cfg.settings_sync.enabled = True
    monkeypatch.setenv(cfg.security.secrets_key_env, KEY)
    return cfg


def metas(prefix: str, skip: int = 0) -> dict:
    return {
        "metas": [
            {
                "id": f"tt{9000000 + skip + n}",
                "type": "movie",
                "name": f"{prefix} {skip + n + 1}",
                "poster": f"https://img.example/{skip + n}.jpg",
                "releaseInfo": "2026",
            }
            for n in range(3)
        ]
        + [{"id": "kitsu:1", "type": "movie", "name": "Not IMDb"}]
    }


class Catalogue:
    """The public Cinemeta host, Stremio's account API and the add-on catalog host, as one fake transport."""

    def __init__(self):
        self.requests: list[tuple[str, str, dict | None]] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            host = request.headers.get("host", "").split(":")[0]
            path = request.url.path
            body = json.loads(request.content) if request.content else None
            self.requests.append((host, path, body))

            if host == META_HOST:
                if path == "/manifest.json":
                    return httpx.Response(200, json=CINEMETA)
                if "/catalog/" in path:
                    if "/search=" in path:
                        return httpx.Response(
                            200, json=DEXTER_SERIES if "/series/" in path else DEXTER_MOVIE
                        )
                    catalog_id = path.split("/")[3].removesuffix(".json")
                    return httpx.Response(200, json=metas(catalog_id))
                return httpx.Response(404, json={})

            if host == STREMIO_HOST:
                if path.endswith("/login"):
                    return httpx.Response(200, json={"result": {"authKey": AUTH_KEY}})
                if path.endswith("/addonCollectionGet"):
                    assert body["authKey"] == AUTH_KEY
                    return httpx.Response(
                        200, json={"result": {"addons": COLLECTION, "lastModified": "2027-01-01"}}
                    )
                return httpx.Response(404, json={})

            if host == CATALOG_HOST:
                if "/catalog/" in path:
                    if "/search=" in path:
                        return httpx.Response(
                            200, json=DEXTER_SERIES if "/series/" in path else DEXTER_MOVIE
                        )
                    catalog_id = path.split("/")[3].removesuffix(".json")
                    return httpx.Response(200, json=metas(catalog_id))
                return httpx.Response(404, json={})

            if host == "docs.example.org" and "/search=" in path:
                return httpx.Response(200, json=DOCS_FIND)
            return httpx.Response(404, json={})

        return httpx.MockTransport(handler)

    def hosts(self) -> set[str]:
        return {host for host, _, _ in self.requests}

    def searches(self) -> list[tuple[str, str]]:
        return [(host, path) for host, path, _ in self.requests if "/search=" in path]


def public_env(env, fake: Catalogue):
    env.cfg.films.meta_url = f"https://{META_HOST}"
    env.svc.stremio_transport = fake.transport()
    env.svc.stremio_resolver = public
    return fake


async def test_rows_and_pages_come_from_the_public_catalogue_without_stremio(env):
    fake = public_env(env, Catalogue())
    r = await env.client.get("/v1/films/catalogs")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True
    assert body["rows"][0]["title"] == "Popular - Movies"
    assert {row["addon"] for row in body["rows"]} == {"Cinemeta"}
    assert "New - Movies" in [row["title"] for row in body["rows"]]

    page = await env.client.get("/v1/films/catalog", params={"key": body["rows"][0]["key"]})
    assert page.status_code == 200, page.text
    assert page.json()["items"][0]["id"] == "tt9000000"
    assert page.json()["items"][0]["name"] == "top 1"
    assert page.json()["has_more"] is True
    assert fake.hosts() == {META_HOST}, (
        "only the public catalogue is asked, never Stremio's account"
    )
    library = (await env.client.get("/v1/films/library")).json()
    assert library["connected"] is False and library["continue"] == []


async def test_search_comes_from_the_public_catalogue_without_stremio(env):
    fake = public_env(env, Catalogue())
    r = await env.client.get("/v1/films/search", params={"q": "dexter"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True
    assert [row["title"] for row in body["rows"]] == ["Series", "Movies"]
    assert body["rows"][0]["items"][0]["name"] == "Dexter"
    assert body["rows"][1]["items"][0]["name"] == "Dexter"
    assert {host for host, _ in fake.searches()} == {META_HOST}
    assert all("search=dexter.json" in path for _, path in fake.searches())
    assert "addonCollectionGet" not in [path for _, path, _ in fake.requests]


async def test_a_stremio_account_keeps_its_collection_rows_and_search(env):
    fake = Catalogue()
    env.cfg.films.meta_url = f"https://{META_HOST}"
    env.svc.stremio_transport = fake.transport()
    env.svc.stremio_resolver = public
    login = await env.client.post(
        "/v1/films/stremio/login", json={"email": "owner@example.com", "password": "pw"}
    )
    assert login.status_code == 200, login.text

    body = (await env.client.get("/v1/films/catalogs")).json()
    assert body["connected"] is True
    assert body["rows"][-1]["title"] == "Documentaries - Movies"
    assert "Popular - Movies" in [row["title"] for row in body["rows"]]

    rows = (await env.client.get("/v1/films/search", params={"q": "dexter"})).json()["rows"]
    assert [row["title"] for row in rows] == [
        "Series",
        "Movies",
        "Documentary Shelf - Find - Movies",
    ]
    assert {host for host, _ in fake.searches()} == {CATALOG_HOST, "docs.example.org"}
    assert META_HOST not in fake.hosts(), "a Stremio account does not read the public manifest"


async def test_the_real_debrid_key_is_delivered_without_stremio(env):
    fake = public_env(env, Catalogue())
    _, tv = await setup_tv(env, "Second TV")
    assert (
        await env.client.put("/v1/me/secrets/films_rd_token", json={"value": RD_TOKEN})
    ).status_code == 200
    assert (
        await env.client.put("/v1/me/secrets/films_addon_url", json={"value": ADDON_URL})
    ).status_code == 200
    secrets = (await tv.get("/v1/device/secrets")).json()["secrets"]
    assert secrets["films_rd_token"] == RD_TOKEN
    assert secrets["films_addon_url"] == ADDON_URL
    assert (await env.client.get("/v1/films/stremio/status")).json() == {"set": False}

    rows = (await env.client.get("/v1/films/catalogs")).json()["rows"]
    assert rows[0]["addon"] == "Cinemeta"
    assert fake.hosts() == {META_HOST}
