"""The Stremio account: log in, read the library, and map it to u·tubot films and episodes.

The fixtures follow the public stremio-core types (``AuthRequest::Login``, ``AuthResponse``,
``APIResult``, ``DatastoreRequest``, ``LibraryItem``, ``WatchedField``); no real account is used.
"""

from __future__ import annotations

import base64
import json
import zlib

import httpx
import pytest

from tests.test_films import public
from utubot.config import StremioConfig
from utubot.stremio import (
    StremioClient,
    StremioError,
    continue_watching,
    is_in_continue_watching,
    map_item,
    map_library,
    parse_episode_id,
    parse_library,
    parse_watched_field,
    watched_episodes,
)

AUTH_URL = "https://api.strem.io/api/login"
DATASTORE_URL = "https://api.strem.io/api/datastoreGet"
SERIES = "tt0944947"
MOVIE = "tt0111161"


def cfg() -> StremioConfig:
    return StremioConfig(auth_url=AUTH_URL, datastore_url=DATASTORE_URL)


def watched_field(anchor: str, anchor_length: int, set_bits: list[int]) -> str:
    """A stremio-core ``WatchedField``: ``anchor:length:base64(zlib(bitfield))``."""
    bits = bytearray((max(set_bits, default=0) // 8) + 1)
    for index in set_bits:
        bits[index // 8] |= 1 << (index % 8)
    packed = base64.b64encode(zlib.compress(bytes(bits))).decode()
    return f"{anchor}:{anchor_length}:{packed}"


def library_item(item_id: str, kind: str, name: str, **state) -> dict:
    """A recorded-shape ``libraryItem`` entry as ``datastoreGet`` returns it."""
    base_state = {
        "lastWatched": "2026-11-20T19:30:00.000Z",
        "timeWatched": 0,
        "timeOffset": 0,
        "overallTimeWatched": 0,
        "timesWatched": 0,
        "flaggedWatched": 0,
        "duration": 0,
        "video_id": None,
        "watched": None,
        "noNotif": False,
    }
    return {
        "_id": item_id,
        "name": name,
        "type": kind,
        "poster": "https://images.example.com/poster.jpg",
        "posterShape": "poster",
        "removed": False,
        "temp": False,
        "_ctime": "2026-01-02T10:00:00.000Z",
        "_mtime": "2026-11-20T19:30:00.000Z",
        "state": {**base_state, **state},
        "behaviorHints": {"defaultVideoId": None, "hasScheduledVideos": False},
    }


class Login:
    """A fake Stremio login endpoint: a ``result`` answer, or an ``error`` answer."""

    def __init__(self, auth: str = "the-auth-key", error: dict | None = None):
        self.seen: dict | None = None
        self.url: str | None = None
        self.method: str | None = None
        user = {"_id": "u1", "email": "owner@example.com", "fbId": None}
        self.response = {"error": error} if error else {"result": {"authKey": auth, "user": user}}

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.seen = json.loads(request.content)
            self.method = request.method
            self.url = str(request.url)
            return httpx.Response(200, json=self.response)

        return httpx.MockTransport(handler)


class Library:
    """A fake Stremio ``datastoreGet`` endpoint."""

    def __init__(self, items: list[dict]):
        self.seen: dict | None = None
        self.method: str | None = None
        self.items = items

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.seen = json.loads(request.content)
            self.method = request.method
            return httpx.Response(200, json={"result": self.items})

        return httpx.MockTransport(handler)


class TestConfig:
    def test_the_defaults_point_at_the_real_api_host(self):
        defaults = StremioConfig()
        assert defaults.auth_url == "https://api.strem.io/api/login"
        assert defaults.datastore_url == "https://api.strem.io/api/datastoreGet"


class TestLogin:
    async def test_login_posts_the_login_request_and_returns_the_auth_key(self):
        fake = Login()
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        auth = await client.login("owner@example.com", "p@ss word 2")
        assert auth == "the-auth-key"
        assert fake.method == "POST"
        assert fake.seen == {
            "type": "Login",
            "email": "owner@example.com",
            "password": "p@ss word 2",
            "facebook": False,
        }

    async def test_a_login_error_reports_its_message(self):
        fake = Login(error={"message": "Wrong passphrase", "code": 2})
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.login("a@b.com", "nope")
        assert exc.value.message == "Wrong passphrase"
        assert exc.value.reason == "auth"

    async def test_an_error_answer_with_a_http_error_status_is_still_an_auth_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "User not found", "code": 1}})

        client = StremioClient(cfg(), transport=httpx.MockTransport(handler), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.login("a@b.com", "x")
        assert exc.value.reason == "auth"
        assert exc.value.message == "User not found"

    async def test_no_auth_key_is_a_login_failure(self):
        fake = Login(auth="")
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.login("a@b.com", "x")
        assert exc.value.reason == "auth"

    async def test_unexpected_text_is_a_format_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="not json at all")

        client = StremioClient(cfg(), transport=httpx.MockTransport(handler), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.login("a@b.com", "x")
        assert exc.value.reason == "format"

    async def test_a_http_failure_is_a_service_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, text="boom")

        client = StremioClient(cfg(), transport=httpx.MockTransport(handler), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.login("a@b.com", "x")
        assert exc.value.reason == "service"
        assert "500" in exc.value.message

    async def test_a_connection_error_is_a_service_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("no route", request=request)

        client = StremioClient(cfg(), transport=httpx.MockTransport(handler), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.login("a@b.com", "x")
        assert exc.value.reason == "service"

    async def test_the_default_host_passes_the_address_guard(self):
        fake = Login()
        client = StremioClient(StremioConfig(), transport=fake.transport(), resolver=public)
        assert await client.login("a@b.com", "x") == "the-auth-key"
        assert fake.url is not None and "/api/login" in fake.url


class TestLibrary:
    async def test_it_posts_the_datastore_get_request_with_the_auth_key(self):
        items = [library_item(MOVIE, "movie", "Shawshank")]
        fake = Library(items)
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        result = await client.library("the-auth-key")
        assert result == items
        assert fake.method == "POST"
        assert fake.seen == {
            "authKey": "the-auth-key",
            "collection": "libraryItem",
            "ids": [],
            "all": True,
        }

    async def test_a_bad_key_error_is_an_auth_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json={"error": {"message": "Session does not exist", "code": 1}}
            )

        client = StremioClient(cfg(), transport=httpx.MockTransport(handler), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.library("bad-key")
        assert exc.value.reason == "auth"

    async def test_a_result_that_is_not_a_list_is_a_format_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"result": {"nope": 1}})

        client = StremioClient(cfg(), transport=httpx.MockTransport(handler), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.library("k")
        assert exc.value.reason == "format"

    async def test_a_datastore_http_error_is_a_service_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="down")

        client = StremioClient(cfg(), transport=httpx.MockTransport(handler), resolver=public)
        with pytest.raises(StremioError) as exc:
            await client.library("k")
        assert exc.value.reason == "service"


class TestWatchedField:
    def test_it_decodes_the_anchor_and_the_bits(self):
        field = parse_watched_field(watched_field("tt0944947:1:5", 5, [0, 1, 4]))
        assert field is not None
        assert field.anchor_video == "tt0944947:1:5"
        assert field.anchor_length == 5
        assert [field.get(i) for i in range(6)] == [True, True, False, False, True, False]

    def test_garbage_is_not_a_field(self):
        assert parse_watched_field(None) is None
        assert parse_watched_field("") is None
        assert parse_watched_field("tt1:1") is None
        assert parse_watched_field("tt1:x:AAAA") is None
        assert parse_watched_field("tt1:1:not base64!") is None
        assert parse_watched_field("tt1:1:" + base64.b64encode(b"not zlib").decode()) is None

    def test_season_one_from_the_first_episode_maps_every_set_bit(self):
        item = parse_library(
            [
                library_item(
                    SERIES,
                    "series",
                    "GoT",
                    watched=watched_field(f"{SERIES}:1:5", 5, [0, 1, 4]),
                )
            ]
        )[0]
        assert watched_episodes(item) == {(1, 1), (1, 2), (1, 5)}

    def test_a_later_season_anchor_proves_only_the_anchor(self):
        # Index 12 is not "episode 3" of season 2: the earlier seasons' lengths are unknown.
        item = parse_library(
            [
                library_item(
                    SERIES,
                    "series",
                    "GoT",
                    watched=watched_field(f"{SERIES}:2:3", 13, [0, 1, 12]),
                )
            ]
        )[0]
        assert watched_episodes(item) == {(2, 3)}

    def test_an_unset_anchor_bit_or_foreign_anchor_proves_nothing(self):
        unset = parse_library(
            [library_item(SERIES, "series", "x", watched=watched_field(f"{SERIES}:2:3", 13, [0]))]
        )[0]
        foreign = parse_library(
            [library_item(SERIES, "series", "x", watched=watched_field("tt9999999:1:2", 2, [1]))]
        )[0]
        assert watched_episodes(unset) == set()
        assert watched_episodes(foreign) == set()


class TestMapping:
    def test_a_movie_maps_to_its_resume_position(self):
        item = parse_library(
            [library_item(MOVIE, "movie", "Shawshank", timeOffset=5_400_000, duration=8_520_000)]
        )[0]
        (entry,) = map_item(item)
        assert entry.id == MOVIE
        assert entry.type == "movie"
        assert entry.position_ms == 5_400_000
        assert entry.watched is False
        assert entry.last_watched == "2026-11-20T19:30:00.000Z"
        assert entry.poster == "https://images.example.com/poster.jpg"

    def test_a_played_movie_is_watched(self):
        item = parse_library([library_item(MOVIE, "movie", "Shawshank", timesWatched=1)])[0]
        assert map_item(item)[0].watched is True
        flagged = parse_library([library_item(MOVIE, "movie", "Shawshank", flaggedWatched=1)])[0]
        assert map_item(flagged)[0].watched is True

    def test_a_series_maps_watched_episodes_and_the_resume_episode(self):
        item = parse_library(
            [
                library_item(
                    SERIES,
                    "series",
                    "Game of Thrones",
                    timeOffset=3_450_000,
                    duration=3_600_000,
                    video_id=f"{SERIES}:1:3",
                    watched=watched_field(f"{SERIES}:1:2", 2, [0, 1]),
                )
            ]
        )[0]
        by_id = {m.id: m for m in map_item(item)}
        assert set(by_id) == {f"{SERIES}:1:1", f"{SERIES}:1:2", f"{SERIES}:1:3"}
        assert by_id[f"{SERIES}:1:1"].watched is True
        assert by_id[f"{SERIES}:1:2"].watched is True
        resume = by_id[f"{SERIES}:1:3"]
        assert resume.watched is False
        assert resume.position_ms == 3_450_000
        assert (resume.season, resume.episode) == (1, 3)
        assert resume.title_id == SERIES

    def test_a_resume_on_an_already_watched_episode_keeps_both(self):
        item = parse_library(
            [
                library_item(
                    SERIES,
                    "series",
                    "GoT",
                    timeOffset=60_000,
                    video_id=f"{SERIES}:1:2",
                    watched=watched_field(f"{SERIES}:1:2", 2, [0, 1]),
                )
            ]
        )[0]
        by_id = {m.id: m for m in map_item(item)}
        assert by_id[f"{SERIES}:1:2"].watched is True
        assert by_id[f"{SERIES}:1:2"].position_ms == 60_000

    def test_the_one_millisecond_offset_after_advancing_is_no_resume(self):
        item = parse_library(
            [library_item(SERIES, "series", "GoT", timeOffset=1, video_id=f"{SERIES}:1:4")]
        )[0]
        assert map_item(item) == []

    def test_a_series_without_an_episode_video_id_resumes_at_series_level(self):
        item = parse_library(
            [library_item(SERIES, "series", "GoT", timeOffset=90_000, video_id=SERIES)]
        )[0]
        (entry,) = map_item(item)
        assert entry.id == SERIES
        assert entry.position_ms == 90_000
        assert entry.is_episode is False

    def test_removed_items_and_malformed_entries_are_left_out(self):
        removed = library_item(MOVIE, "movie", "Gone")
        removed["removed"] = True
        items = parse_library(
            [removed, "junk", {"name": "no id"}, library_item(MOVIE, "movie", "")]
        )
        assert items == []

    def test_map_library_counts_the_unmapped_items(self):
        payload = [
            library_item(MOVIE, "movie", "Shawshank", timeOffset=100_000),
            library_item(SERIES, "series", "GoT", video_id=f"{SERIES}:1:1", timeOffset=5_000),
            library_item("kitsu:1234", "series", "An Anime"),
            library_item("local123", "movie", "A Local File"),
            library_item("tt7654321", "other", "Odd"),
        ]
        mapped, unmapped = map_library(payload)
        assert unmapped == 3
        assert {m.id for m in mapped} == {MOVIE, f"{SERIES}:1:1"}

    def test_map_library_of_a_non_list_is_empty(self):
        assert map_library({"libraryItem": {}}) == ([], 0)


class TestIds:
    def test_parse_episode_id_splits_a_series_id_and_leaves_a_movie(self):
        assert parse_episode_id("tt0944947:1:2") == ("tt0944947", 1, 2)
        assert parse_episode_id("tt0111161") is None
        assert parse_episode_id("") is None


def item_at(item_id, kind, name, mtime, **fields):
    """A library item with its own ``_mtime``; ``fields`` override item-level keys, ``state`` the state."""
    state = fields.pop("state", {})
    raw = library_item(item_id, kind, name, **state)
    raw["_mtime"] = mtime
    raw.update(fields)
    return raw


class TestContinueWatching:
    """The rule of stremio-core ``LibraryItem::is_in_continue_watching`` and the model that lists it."""

    def test_a_partly_watched_movie_is_in_the_list(self):
        raw = library_item(MOVIE, "movie", "Shawshank", timeOffset=5_400_000, duration=8_000_000)
        [entry] = continue_watching([raw])
        assert (entry.id, entry.title_id, entry.type) == (MOVIE, MOVIE, "movie")
        assert (entry.position_ms, entry.duration_ms) == (5_400_000, 8_000_000)

    def test_no_progress_means_not_in_the_list(self):
        assert continue_watching([library_item(MOVIE, "movie", "Seen", timesWatched=2)]) == []

    def test_a_removed_item_is_out_unless_it_is_temporary(self):
        removed = item_at(MOVIE, "movie", "Gone", "2026-11-20T10:00:00Z", removed=True)
        removed["state"]["timeOffset"] = 1000
        temp = item_at(
            "tt0068646", "movie", "Peeked", "2026-11-20T10:00:00Z", removed=True, temp=True
        )
        temp["state"]["timeOffset"] = 1000
        assert [e.title_id for e in continue_watching([removed, temp])] == ["tt0068646"]

    def test_the_type_other_is_out(self):
        raw = library_item("custom:1", "other", "Home video", timeOffset=5000)
        assert not is_in_continue_watching(parse_library([raw])[0])
        assert continue_watching([raw]) == []

    def test_a_series_that_advanced_to_the_next_episode_stays_with_that_episode(self):
        raw = library_item(
            SERIES, "series", "Show", timeOffset=1, video_id=f"{SERIES}:1:3", duration=0
        )
        [entry] = continue_watching([raw])
        assert (entry.id, entry.season, entry.episode) == (f"{SERIES}:1:3", 1, 3)
        assert entry.position_ms == 1

    def test_a_finished_series_with_no_offset_is_out(self):
        raw = library_item(SERIES, "series", "Show", timeOffset=0, video_id=f"{SERIES}:1:3")
        assert continue_watching([raw]) == []

    def test_a_series_whose_video_is_not_one_of_its_episodes_stays_on_the_title(self):
        raw = library_item(SERIES, "series", "Show", timeOffset=9000, video_id="other:1:1")
        [entry] = continue_watching([raw])
        assert (entry.id, entry.season, entry.episode) == (SERIES, 0, 0)

    def test_the_order_is_newest_modification_first_and_the_list_is_cut_at_100(self):
        raws = [
            item_at(
                f"tt{1000000 + n}",
                "movie",
                f"M{n}",
                f"2026-11-{1 + n % 28:02d}T10:{n % 60:02d}:00Z",
            )
            for n in range(120)
        ]
        for raw in raws:
            raw["state"]["timeOffset"] = 1000
        entries = continue_watching(raws)
        assert len(entries) == 100
        stamps = [e.mtime_ms for e in entries]
        assert stamps == sorted(stamps, reverse=True)

    def test_an_id_that_is_not_imdb_is_left_out(self):
        raw = library_item("kitsu:1", "series", "Anime", timeOffset=5000)
        assert continue_watching([raw]) == []


ADDON = "https://v3-cinemeta.strem.io"


def manifest(name: str, catalogs: list[dict]) -> dict:
    return {"id": "org.test", "name": name, "version": "1.0.0", "catalogs": catalogs}


class Collection:
    """A fake ``addonCollectionGet`` endpoint: the installed add-ons with their manifests."""

    def __init__(self, addons: list[dict]):
        self.seen: dict | None = None
        self.addons = addons

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.seen = json.loads(request.content)
            return httpx.Response(200, json={"result": {"addons": self.addons}})

        return httpx.MockTransport(handler)


class Catalog:
    """A fake add-on catalog endpoint: ``metas`` for a ``(type, id)`` and a ``skip`` value."""

    def __init__(self, metas: list[dict], *, status: int = 200):
        self.metas = metas
        self.status = status
        self.seen: list[str] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            query = f"?{request.url.query.decode()}" if request.url.query else ""
            host = request.headers["host"]
            self.seen.append(f"{request.url.scheme}://{host}{request.url.path}{query}")
            return httpx.Response(self.status, json={"metas": self.metas})

        return httpx.MockTransport(handler)


def meta(item_id: str, kind: str, name: str, **fields) -> dict:
    return {
        "id": item_id,
        "type": kind,
        "name": name,
        "poster": "https://images.example.com/p.jpg",
        "description": "A film.",
        "releaseInfo": "1994",
        "imdbRating": "9.3",
        **fields,
    }


def descriptor(**overrides):
    from utubot.stremio import CatalogDescriptor

    values = {
        "addon": "Cinemeta",
        "transport_url": ADDON,
        "type": "movie",
        "id": "top",
        "name": "Popular",
        "skip": True,
    }
    values.update(overrides)

    return CatalogDescriptor(**values)


class TestAddonCollection:
    def test_catalogs_keep_the_stremio_order_and_skip_search_and_other_types(self):
        from utubot.stremio import parse_addon_collection

        addons = [
            {
                "transportUrl": ADDON + "/manifest.json",
                "manifest": manifest(
                    "Cinemeta",
                    [
                        {"type": "movie", "id": "top", "name": "Popular"},
                        {"type": "series", "id": "year", "name": "New"},
                        {"type": "channel", "id": "tv", "name": "TV"},
                        {
                            "type": "movie",
                            "id": "search",
                            "name": "Search",
                            "extra": [{"name": "search", "isRequired": True}],
                        },
                    ],
                ),
            },
            {
                "transportUrl": "http://127.0.0.1:9999/manifest.json",
                "manifest": manifest("Other", [{"type": "movie", "id": "list", "name": "List"}]),
            },
        ]
        found = parse_addon_collection({"addons": addons}, 40)
        assert [(d.addon, d.type, d.id, d.name) for d in found] == [
            ("Cinemeta", "movie", "top", "Popular"),
            ("Cinemeta", "series", "year", "New"),
            ("Other", "movie", "list", "List"),
        ]
        assert found[0].transport_url == ADDON
        assert found[2].transport_url == "http://127.0.0.1:9999"
        assert found[0].skip is False

    def test_a_catalog_that_supports_skip_is_paged(self):
        from utubot.stremio import parse_addon_collection

        raw = {
            "addons": [
                {
                    "transportUrl": ADDON,
                    "manifest": manifest(
                        "Cinemeta",
                        [
                            {
                                "type": "movie",
                                "id": "top",
                                "name": "Popular",
                                "extra": [{"name": "skip"}],
                            }
                        ],
                    ),
                }
            ]
        }
        assert parse_addon_collection(raw, 40)[0].skip is True

    def test_a_limit_cuts_the_catalogs(self):
        from utubot.stremio import parse_addon_collection

        raw = {
            "addons": [
                {
                    "transportUrl": ADDON,
                    "manifest": manifest(
                        "Cinemeta",
                        [{"type": "movie", "id": f"c{n}"} for n in range(5)],
                    ),
                }
            ]
        }
        assert len(parse_addon_collection(raw, 2)) == 2

    def test_an_unreadable_collection_is_a_format_error(self):
        from utubot.stremio import parse_addon_collection

        with pytest.raises(StremioError) as exc:
            parse_addon_collection({"nope": 1}, 40)
        assert exc.value.reason == "format"

    async def test_it_posts_the_addon_collection_get_with_the_auth_key(self):
        fake = Collection([])
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        assert await client.addon_collection("the-auth-key") == {"addons": []}
        assert fake.seen == {
            "type": "AddonCollectionGet",
            "authKey": "the-auth-key",
            "update": True,
        }


class TestCatalogClient:
    def test_the_url_names_the_type_and_id_with_skip_only_when_asked(self):
        from utubot.stremio import catalog_fetch_url

        assert catalog_fetch_url(ADDON, "movie", "top") == ADDON + "/catalog/movie/top.json"
        assert (
            catalog_fetch_url(ADDON + "/", "series", "year", skip=100)
            == ADDON + "/catalog/series/year.json?skip=100"
        )

    def test_only_imdb_movies_and_series_are_kept(self):
        from utubot.stremio import map_catalog_meta

        kept = map_catalog_meta(meta(MOVIE, "movie", "Shawshank"))
        assert kept["id"] == MOVIE
        assert kept["rating"] == "9.3"
        assert kept["release_info"] == "1994"
        assert map_catalog_meta(meta("kitsu:1", "series", "Anime")) is None
        assert map_catalog_meta(meta(MOVIE, "channel", "TV")) is None
        assert map_catalog_meta({"id": MOVIE, "type": "movie"}) is None

    async def test_the_catalog_is_fetched_from_the_addon_and_mapped(self):
        fake = Catalog([meta(MOVIE, "movie", "Shawshank"), meta("kitsu:1", "movie", "X")])
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        page = await client.catalog(descriptor())
        assert [item["id"] for item in page.items] == [MOVIE]
        assert page.has_more is False
        assert fake.seen == [ADDON + "/catalog/movie/top.json"]

    async def test_a_later_page_asks_for_the_skip(self):
        fake = Catalog([meta(MOVIE, "movie", "Shawshank")])
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        await client.catalog(descriptor(), skip=200)
        assert fake.seen == [ADDON + "/catalog/movie/top.json?skip=200"]

    async def test_a_catalog_http_error_is_a_service_error(self):
        client = StremioClient(
            cfg(), transport=Catalog([], status=503).transport(), resolver=public
        )
        with pytest.raises(StremioError) as exc:
            await client.catalog(descriptor())
        assert exc.value.reason == "service"

    async def test_a_full_page_says_more_even_when_some_items_are_unusable(self):
        fake = Catalog([meta(MOVIE, "movie", "Shawshank"), meta("kitsu:1", "movie", "X")])
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        page = await client.catalog(descriptor(), page_size=2)
        assert [item["id"] for item in page.items] == [MOVIE]
        assert page.has_more is True
        assert page.next_skip == 2

    async def test_a_second_page_continues_after_its_skip(self):
        fake = Catalog([meta(MOVIE, "movie", "Shawshank")] * 2)
        client = StremioClient(cfg(), transport=fake.transport(), resolver=public)
        page = await client.catalog(descriptor(), skip=100, page_size=2)
        assert page.has_more is True
        assert page.next_skip == 102
