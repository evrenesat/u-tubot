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
            if path == "/manifest.json" and host == "v3-cinemeta.strem.io":
                return httpx.Response(200, json=CINEMETA)
            if "/catalog/" in path:
                extra = path.rsplit("/", 1)[1].removesuffix(".json")
                skip = int(dict(p.split("=") for p in extra.split("&") if "=" in p).get("skip", 0))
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
        assert titles[6:] == ["Documentaries - Movies"]
        assert rows[0].addon == "Cinemeta"
        assert rows[0].genres and "Action" in rows[0].genres
        assert rows[0].pageable and rows[-1].pageable

    def test_catalogs_that_need_an_extra_and_add_ons_without_catalogs_are_left_out(self):
        rows = rows_from_collection(COLLECTION, 40)
        ids = {r.catalog_id for r in rows}
        assert "last-videos" not in ids and "calendar-videos" not in ids
        new = next(r for r in rows_from_collection(COLLECTION, 40) if r.catalog_id == "year")
        assert new.default_genre == "2026", "a required genre starts on its first option"
        top = next(r for r in rows_from_collection(COLLECTION, 40) if r.catalog_id == "top")
        assert top.default_genre == ""
        assert "find" not in ids
        assert all(r.addon != "Subs" for r in rows)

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
    assert body["rows"][-1]["title"] == "Documentaries - Movies"
    assert "authKey" not in json.dumps(body) and "the-auth-key" not in json.dumps(body)


async def test_an_account_without_stremio_gets_the_public_catalogue(env):
    fake = Stremio()
    env.svc.stremio_transport = fake.transport()
    env.svc.stremio_resolver = public
    body = (await env.client.get("/v1/films/catalogs")).json()
    assert body["connected"] is True
    assert body["rows"][0]["title"] == "Popular - Movies"
    assert {row["addon"] for row in body["rows"]} == {"Cinemeta"}
    page = await env.client.get("/v1/films/catalog", params={"key": body["rows"][0]["key"]})
    assert page.status_code == 200 and page.json()["items"][0]["name"] == "top.json 1"
    # only the public catalogue is asked, never Stremio's account service
    assert {host for host, _, _ in fake.requests} == {"v3-cinemeta.strem.io"}
    library = (await env.client.get("/v1/films/library")).json()
    assert library["connected"] is False and library["continue"] == []


async def test_refresh_reads_the_public_catalogue_again(env):
    fake = Stremio()
    env.svc.stremio_transport = fake.transport()
    env.svc.stremio_resolver = public
    await env.client.get("/v1/films/catalogs")
    before = len(fake.requests)
    await env.client.get("/v1/films/catalogs")
    assert len(fake.requests) == before, "the second read is the cache"
    await env.client.post("/v1/films/catalogs/refresh")
    await env.client.get("/v1/films/catalogs")
    assert len(fake.requests) == before + 1


async def test_connecting_stremio_replaces_the_public_rows_at_once(env):
    fake = Stremio()
    env.svc.stremio_transport = fake.transport()
    env.svc.stremio_resolver = public
    await env.client.get("/v1/films/catalogs")
    await connect(env, fake)
    rows = (await env.client.get("/v1/films/catalogs")).json()["rows"]
    assert rows[-1]["title"] == "Documentaries - Movies"


async def test_the_public_catalogue_that_does_not_answer_is_a_plain_error(env):
    env.svc.stremio_transport = httpx.MockTransport(lambda _r: httpx.Response(500, json={}))
    env.svc.stremio_resolver = public
    r = await env.client.get("/v1/films/catalogs")
    assert r.status_code >= 400 and "add-on" in r.text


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


FIXTURES = Path(__file__).parent / "fixtures"
DEXTER_SERIES = json.loads((FIXTURES / "cinemeta_search_dexter_series.json").read_text())
DEXTER_MOVIE = json.loads((FIXTURES / "cinemeta_search_dexter_movie.json").read_text())
DOCS_FIND = {
    "metas": [
        {"id": "tt7000001", "type": "movie", "name": "Dexter Documentary", "poster": ""},
        {"id": "tt7000002", "type": "movie", "name": "Dexter Docs 2", "poster": "https://i/x.jpg"},
    ]
}


class SearchStremio(Stremio):
    """The add-ons' search answers: Cinemeta's recorded ones (name and order as it sent them) and one other add-on's."""

    def __init__(self, series=None, movie=None):
        super().__init__()
        self.series = series or DEXTER_SERIES
        self.movie = movie or DEXTER_MOVIE

    def transport(self):
        inner = super().transport()

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            host = request.headers.get("host", "").split(":")[0]
            if "/search=" in path:
                self.requests.append((host, path, None))
                if host == "docs.example.org":
                    return httpx.Response(200, json=DOCS_FIND)
                return httpx.Response(200, json=self.series if "/series/" in path else self.movie)
            return inner.handle_request(request)

        return httpx.MockTransport(handler)

    def searches(self):
        return [(h, p) for h, p, _ in self.requests if "/search=" in p]


class TestSearch:
    def test_only_catalogs_with_a_search_extra_are_searched_in_collection_order(self):
        from utubot.stremio_catalogs import search_sources

        found = [(s.addon, s.type, s.catalog_id) for s in search_sources(COLLECTION)]
        assert found == [
            ("Cinemeta", "movie", "top"),
            ("Cinemeta", "series", "top"),
            ("Documentary Shelf", "movie", "find"),
        ]

    def test_a_catalog_that_also_requires_a_genre_is_not_searched(self):
        from utubot.stremio_catalogs import search_sources

        manifest = {
            "name": "G",
            "resources": ["catalog"],
            "catalogs": [
                {
                    "type": "movie",
                    "id": "g",
                    "extra": [{"name": "search"}, {"name": "genre", "isRequired": True}],
                }
            ],
        }
        assert (
            search_sources([{"manifest": manifest, "transportUrl": "https://g.example/m.json"}])
            == []
        )

    def test_posters_come_first_and_poster_less_titles_drop_when_the_row_is_full(self):
        from utubot.stremio_catalogs import tidy_posters

        short = [{"name": "a"}, {"name": "b", "poster": "p"}]
        assert [i["name"] for i in tidy_posters(short)] == ["b", "a"]
        full = [{"name": "none"}] + [{"name": f"p{n}", "poster": "p"} for n in range(10)]
        assert "none" not in [i["name"] for i in tidy_posters(full)]


async def test_dexter_search_gives_series_then_movies_in_cinemeta_order(env):
    fake = SearchStremio()
    await connect(env, fake)
    r = await env.client.get("/v1/films/search", params={"q": "dexter"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [row["title"] for row in body["rows"]] == [
        "Series",
        "Movies",
        "Documentary Shelf - Find - Movies",
    ]
    series = body["rows"][0]["items"]
    assert [i["name"] for i in series[:4]] == [
        "Dexter",
        "Dexter: Resurrection",
        "Dexter: Original Sin",
        "Dexter: New Blood",
    ]
    assert {i["type"] for i in series} == {"series"}
    assert body["rows"][1]["items"][0]["name"] == "Dexter"
    assert {i["type"] for i in body["rows"][1]["items"]} == {"movie"}
    # a title with no poster is last in its row
    assert [i["name"] for i in body["rows"][2]["items"]] == ["Dexter Docs 2", "Dexter Documentary"]
    hosts = {h for h, _ in fake.searches()}
    assert hosts == {"v3-cinemeta.strem.io", "docs.example.org"}
    assert all("search=dexter.json" in p for _, p in fake.searches())


async def test_movies_come_first_when_they_match_better(env):
    movies = {"metas": [{"id": "tt0000001", "type": "movie", "name": "Heat", "poster": "p"}]}
    series = {
        "metas": [{"id": "tt0000002", "type": "series", "name": "Cold Heat Wave", "poster": "p"}]
    }
    fake = SearchStremio(series=series, movie=movies)
    await connect(env, fake)
    rows = (await env.client.get("/v1/films/search", params={"q": "heat"})).json()["rows"]
    assert [r["title"] for r in rows[:2]] == ["Movies", "Series"]


async def test_search_is_empty_for_blank_text(env):
    fake = SearchStremio()
    await connect(env, fake)
    assert (await env.client.get("/v1/films/search", params={"q": "  "})).json()["rows"] == []
    assert fake.searches() == []


async def test_an_account_without_stremio_searches_the_public_catalogue(env):
    fake = SearchStremio()
    env.svc.stremio_transport = fake.transport()
    env.svc.stremio_resolver = public
    body = (await env.client.get("/v1/films/search", params={"q": "dexter"})).json()
    assert body["connected"] is True
    assert [row["title"] for row in body["rows"]] == ["Series", "Movies"]
    assert {host for host, _ in fake.searches()} == {"v3-cinemeta.strem.io"}


async def test_a_search_that_no_addon_answers_is_a_plain_error(env):
    fake = SearchStremio()
    await connect(env, fake)
    inner = env.svc.stremio_transport

    def down(request: httpx.Request) -> httpx.Response:
        if "/search=" in request.url.path:
            return httpx.Response(500, json={})
        return inner.handle_request(request)

    env.svc.stremio_transport = httpx.MockTransport(down)
    r = await env.client.get("/v1/films/search", params={"q": "dexter"})
    assert r.status_code >= 400 and "add-on" in r.text
