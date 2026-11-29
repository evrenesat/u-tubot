"""The catalog rows of the user's Stremio add-ons: read from the add-on collection (stremio-core `AddonCollectionGet`), served in
Stremio's order, paged, cached, refreshed. The Cinemeta manifest is the public one (https://v3-cinemeta.strem.io/manifest.json, recorded once);
the collection answer follows the stremio-core types (`CollectionResponse { addons: [Descriptor { manifest, transportUrl, flags }] }`)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from tests.test_films import public
from utubot import secretstore as ss
from utubot.stremio_catalogs import CatalogRow, page_url, poster_item, rows_from_collection

KEY = ss.new_master_key()
CINEMETA = json.loads((Path(__file__).parent / "fixtures" / "cinemeta_manifest.json").read_text())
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
NO_CATALOG = {"id": "org.example.subs", "name": "Subs", "resources": ["subtitles"], "catalogs": []}
COLLECTION = [
    {
        "manifest": CINEMETA,
        "transportUrl": "https://v3-cinemeta.strem.io/manifest.json",
        "flags": {"official": True},
    },
    {"manifest": NO_CATALOG, "transportUrl": "https://subs.example.org/manifest.json", "flags": {}},
    {"manifest": OTHER, "transportUrl": "https://docs.example.org/manifest.json", "flags": {}},
]


@pytest.fixture
def cfg(cfg, monkeypatch):
    monkeypatch.setenv(cfg.security.secrets_key_env, KEY)
    return cfg


def metas(prefix: str, skip: int, count: int = 3):
    return [
        {
            "id": f"tt{9000000 + skip + n}",
            "type": "movie",
            "name": f"{prefix} {skip + n + 1}",
            "poster": f"https://img.example/{skip + n}.jpg",
            "releaseInfo": "2026",
        }
        for n in range(count)
    ] + [{"id": "kitsu:1", "type": "movie", "name": "Not IMDb"}]


def search_metas(kind: str, text: str):
    """The add-on's search answer for `text`: the real Cinemeta order for `dexter`, otherwise a stable list by type."""
    if kind == "movie" and text == "dexter":
        return [
            {
                "id": "tt0157953",
                "type": "movie",
                "name": "Dexter",
                "poster": "https://img.example/d1.jpg",
                "releaseInfo": "1989",
            },
            {"id": "kitsu:1", "type": "movie", "name": "Not IMDb"},
        ]
    if kind == "series" and text == "dexter":
        return [
            {
                "id": "tt0944947",
                "type": "series",
                "name": "Dexter: New Blood",
                "poster": "https://img.example/d2.jpg",
                "releaseInfo": "2018",
            },
            {
                "id": "tt0944948",
                "type": "series",
                "name": "Dexter: Original Sin",
                "poster": "",
                "releaseInfo": "2017",
            },
            {
                "id": "tt0944949",
                "type": "series",
                "name": "Dexter: Resurrection",
                "poster": "https://img.example/d3.jpg",
                "releaseInfo": "2019",
            },
        ]
    return [
        {
            "id": f"tt{9000000}",
            "type": kind,
            "name": f"{text} {kind}",
            "poster": f"https://img.example/{kind}.jpg",
            "releaseInfo": "2026",
        }
    ]


class Stremio:
    """Stremio's API and the add-ons' catalog hosts, as one fake HTTP transport."""

    def __init__(self):
        self.requests: list[tuple[str, str, dict | None]] = []
        self.fail_collection = False

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            host = request.headers.get("host", "").split(":")[0]
            path = request.url.path
            body = json.loads(request.content) if request.content else None
            self.requests.append((host, path, body))
            if path.endswith("/login"):
                return httpx.Response(200, json={"result": {"authKey": "the-auth-key"}})
            if path.endswith("/addonCollectionGet"):
                if self.fail_collection:
                    return httpx.Response(500, json={})
                assert body["type"] == "AddonCollectionGet" and body["authKey"] == "the-auth-key"
                return httpx.Response(
                    200, json={"result": {"addons": COLLECTION, "lastModified": "2026-11-29"}}
                )
            if "/catalog/" in path:
                extra = path.rsplit("/", 1)[1].removesuffix(".json")
                skip = int(dict(p.split("=") for p in extra.split("&") if "=" in p).get("skip", 0))
                if extra.startswith("search="):
                    text = extra.split("=", 1)[1]
                    return httpx.Response(
                        200, json={"metas": search_metas(path.split("/")[2], text)}
                    )
                return httpx.Response(200, json={"metas": metas(path.split("/")[3], skip)})
            return httpx.Response(404, json={})

        return httpx.MockTransport(handler)

    def catalog_requests(self):
        return [path for _, path, _ in self.requests if "/catalog/" in path]


async def connect(env, fake: Stremio):
    env.svc.stremio_transport = fake.transport()
    env.svc.stremio_resolver = public
    r = await env.client.post(
        "/v1/films/stremio/login", json={"email": "owner@example.com", "password": "pw"}
    )
    assert r.status_code == 200, r.text


class TestRows:
    def test_rows_follow_the_collection_and_manifest_order(self):
        rows = rows_from_collection(COLLECTION, 40)
        titles = [r.title for r in rows]
        assert titles[:6] == [
            "Popular - Movies",
            "Popular - Series",
            "New - Movies",
            "New - Series",
            "Featured - Movies",
            "Featured - Series",
        ]
        assert titles[6:] == [
            "Documentaries - Movies",
            "Search - Movies",
            "Search - Series",
            "Search - Movies",
        ]
        assert rows[0].addon == "Cinemeta"
        assert rows[0].genres and "Action" in rows[0].genres
        assert rows[0].pageable, "a skip-able catalog stays paged"
        assert not any(r.pageable for r in rows if r.searchable), "search rows are not paged"

    def test_catalogs_that_need_an_extra_and_add_ons_without_catalogs_are_left_out(self):
        rows = rows_from_collection(COLLECTION, 40)
        ids = {r.catalog_id for r in rows}
        assert "last-videos" not in ids and "calendar-videos" not in ids
        new = next(r for r in rows_from_collection(COLLECTION, 40) if r.catalog_id == "year")
        assert new.default_genre == "2026", "a required genre starts on its first option"
        top = next(r for r in rows_from_collection(COLLECTION, 40) if r.catalog_id == "top")
        assert top.default_genre == ""
        assert not any(not r.searchable for r in rows if r.catalog_id == "find"), (
            "a required-search catalog is not a regular row"
        )
        assert all(r.addon != "Subs" for r in rows)
        search = [r for r in rows if r.searchable]
        # Cinemeta searches movie and series; the other add-on's find (movie) is searchable too
        assert [r.type for r in search] == ["movie", "series", "movie"]
        assert [r.catalog_id for r in search] == ["top", "top", "find"]
        assert [r.addon for r in search] == ["Cinemeta", "Cinemeta", "Documentary Shelf"]

    def test_the_row_limit_and_unusable_addresses(self):
        assert len(rows_from_collection(COLLECTION, 2)) == 2
        bad = [{"manifest": OTHER, "transportUrl": "ftp://x.example/manifest.json"}]
        assert rows_from_collection(bad, 10) == []

    def test_a_page_address_follows_the_add_on_protocol(self):
        row = CatalogRow("0:movie:top", "Cinemeta", "https://h.example", "movie", "top", "t")
        assert page_url(row, 0, "") == "https://h.example/catalog/movie/top.json"
        assert page_url(row, 100, "") == "https://h.example/catalog/movie/top/skip=100.json"
        assert (
            page_url(row, 100, "Sci-Fi")
            == "https://h.example/catalog/movie/top/genre=Sci-Fi&skip=100.json"
        )

    def test_posters_need_an_imdb_id_and_a_name(self):
        assert poster_item({"id": "tt1234567", "type": "movie", "name": " X ", "poster": "p"}) == {
            "id": "tt1234567",
            "type": "movie",
            "name": "X",
            "poster": "p",
            "year": "",
        }
        assert poster_item({"id": "kitsu:1", "type": "movie", "name": "X"}) is None
        assert poster_item({"id": "tt1234567", "type": "movie", "name": ""}) is None
        assert poster_item({"id": "tt1234567", "type": "channel", "name": "X"}) is None


async def test_rows_come_from_the_addon_collection_with_the_stored_key(env):
    fake = Stremio()
    await connect(env, fake)
    r = await env.client.get("/v1/films/catalogs")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True
    assert body["rows"][0]["title"] == "Popular - Movies" and body["rows"][0]["addon"] == "Cinemeta"
    assert body["rows"][-1]["title"] == "Search - Movies", "search rows come after the catalog rows"
    assert body["rows"][-1]["searchable"] is True
    assert "authKey" not in json.dumps(body) and "the-auth-key" not in json.dumps(body)


async def test_not_connected_has_no_rows(env):
    r = await env.client.get("/v1/films/catalogs")
    assert r.json() == {"connected": False, "rows": []}
    assert (
        await env.client.get("/v1/films/catalog", params={"key": "0:movie:top"})
    ).status_code == 400


async def test_a_page_comes_from_the_addon_and_is_cached(env):
    fake = Stremio()
    await connect(env, fake)
    rows = (await env.client.get("/v1/films/catalogs")).json()["rows"]
    key = rows[0]["key"]

    first = (await env.client.get("/v1/films/catalog", params={"key": key})).json()
    assert [i["id"] for i in first["items"]] == ["tt9000000", "tt9000001", "tt9000002"]
    assert first["items"][0]["poster"].startswith("https://")
    assert first["has_more"] is True

    again = (await env.client.get("/v1/films/catalog", params={"key": key})).json()
    assert again == first
    assert len(fake.catalog_requests()) == 1, "the second read is the cache"


async def test_paging_asks_the_addon_for_the_next_skip(env):
    fake = Stremio()
    await connect(env, fake)
    key = (await env.client.get("/v1/films/catalogs")).json()["rows"][0]["key"]

    page = (await env.client.get("/v1/films/catalog", params={"key": key, "skip": 100})).json()

    assert page["skip"] == 100 and page["items"][0]["id"] == "tt9000100"
    assert fake.catalog_requests()[-1].endswith("/catalog/movie/top/skip=100.json")


async def test_a_genre_is_sent_only_when_the_manifest_lists_it(env):
    fake = Stremio()
    await connect(env, fake)
    key = (await env.client.get("/v1/films/catalogs")).json()["rows"][0]["key"]

    await env.client.get("/v1/films/catalog", params={"key": key, "genre": "Action"})
    await env.client.get("/v1/films/catalog", params={"key": key, "genre": "../../x"})
    new = (await env.client.get("/v1/films/catalogs")).json()["rows"][2]
    await env.client.get("/v1/films/catalog", params={"key": new["key"]})

    assert fake.catalog_requests()[0].endswith("/catalog/movie/top/genre=Action.json")
    assert fake.catalog_requests()[1].endswith("/catalog/movie/top.json")
    assert new["title"] == "New - Movies"
    assert fake.catalog_requests()[2].endswith("/catalog/movie/year/genre=2026.json")


async def test_a_key_that_is_not_a_row_never_makes_the_server_fetch(env):
    fake = Stremio()
    await connect(env, fake)

    r = await env.client.get("/v1/films/catalog", params={"key": "https://evil.example/x"})

    assert r.status_code == 502 or r.status_code == 400
    assert fake.catalog_requests() == []


async def test_a_refresh_reads_the_collection_again(env):
    fake = Stremio()
    await connect(env, fake)
    await env.client.get("/v1/films/catalogs")
    await env.client.get("/v1/films/catalogs")
    reads = [p for _, p, _ in fake.requests if p.endswith("/addonCollectionGet")]
    assert len(reads) == 1, "the rows are cached"

    assert (await env.client.post("/v1/films/catalogs/refresh")).json() == {"ok": True}
    await env.client.get("/v1/films/catalogs")

    reads = [p for _, p, _ in fake.requests if p.endswith("/addonCollectionGet")]
    assert len(reads) == 2


async def test_a_failed_collection_read_is_a_plain_error_and_a_refresh_keeps_the_old_rows(env):
    fake = Stremio()
    await connect(env, fake)
    fake.fail_collection = True
    r = await env.client.get("/v1/films/catalogs")
    assert r.status_code == 502 and "error" in r.json()

    fake.fail_collection = False
    assert (await env.client.get("/v1/films/catalogs")).status_code == 200
    env.svc.cfg.films.stremio.catalog_rows_ttl_s = 0.001
    fake.fail_collection = True
    import asyncio

    await asyncio.sleep(0.01)
    assert (await env.client.get("/v1/films/catalogs")).json()["rows"], "the old rows stay"


async def test_the_auth_key_is_sent_only_to_stremios_own_host(env):
    fake = Stremio()
    await connect(env, fake)
    await env.client.get("/v1/films/catalogs")
    key = (await env.client.get("/v1/films/catalogs")).json()["rows"][0]["key"]
    await env.client.get("/v1/films/catalog", params={"key": key})

    for host, _path, body in fake.requests:
        if body and "authKey" in body:
            assert host == "api.strem.io"


def _names(items):
    return [i["name"] for i in items]


async def test_search_asks_the_addons_in_their_order(env):
    fake = Stremio()
    await connect(env, fake)
    r = await env.client.get("/v1/films/search", params={"search": "dexter"})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    # The Cinemeta search answers come first, in add-on order (movie, then series), and in the add-on's own result order
    assert _names(items)[:4] == [
        "Dexter",
        "Dexter: New Blood",
        "Dexter: Original Sin",
        "Dexter: Resurrection",
    ]
    assert [i["type"] for i in items[:4]] == ["movie", "series", "series", "series"]
    # The "Not IMDb" entry is dropped
    assert all(i["id"].startswith("tt") for i in items)
    # The add-on was asked for both movie and series search, in add-on order
    assert fake.catalog_requests() == [
        "/catalog/movie/top/search=dexter.json",
        "/catalog/series/top/search=dexter.json",
        "/catalog/movie/find/search=dexter.json",
    ]


async def test_search_without_an_account_is_refused(env):
    r = await env.client.get("/v1/films/search", params={"search": "dexter"})
    assert r.status_code == 400 and "Connect your Stremio account first." in r.json()["error"]


async def test_search_with_blank_text_is_refused(env):
    fake = Stremio()
    await connect(env, fake)
    r = await env.client.get("/v1/films/search", params={"search": "  "})
    assert r.status_code == 502 and "Enter a word to search." in r.json()["error"]
    assert fake.catalog_requests() == [], "a blank search never reaches the add-on"


async def test_search_drops_the_no_imdb_entries(env):
    fake = Stremio()
    await connect(env, fake)
    items = (await env.client.get("/v1/films/search", params={"search": "dexter"})).json()["items"]
    assert items[1]["name"] == "Dexter: New Blood"  # the Not IMDb entry is out
    assert items[1]["poster"].startswith("https://")
    # A poster-less series still comes through: the TV renders it as a title tile
    assert items[2]["poster"] == ""
