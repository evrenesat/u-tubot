"""Subtitle sources in order, numbering fallbacks, the file hash, the attempts report and the timing check.

The add-on and the catalogue are fixtures answering by path (no network). A series is Stargate SG-1 S1E22 in
the catalogue's numbering: the id form finds nothing, the neighbour episode E21 holds the subtitle whose release
names the episode's title.
"""

from __future__ import annotations

import re

import httpx
import pytest

from tests.test_films import cues, public, srt
from utubot.config import FilmsConfig
from utubot.db import Database
from utubot.episode_titles import EpisodeTitles
from utubot.films import (
    HOW_HASH,
    HOW_ID,
    HOW_NEIGHBOUR,
    FilmRefused,
    FilmSubtitles,
    catalogue_episodes,
    film_hash,
    film_source,
    meta_series_url,
    opensubtitles_hash,
    title_in,
)

SERIES = "imdb:tt0118480:S1E22"
SERIES_FILE = "Stargate.SG-1.S01E22.The.Ascension.1080p.WEB.x264-GROUP.mkv"
META = {
    "meta": {
        "videos": [
            {"season": 1, "episode": 1, "name": "Children of the Gods", "id": "tt0118481"},
            {"season": 1, "episode": 21, "name": "Cold Lazarus", "id": "tt0118501"},
            {"season": 1, "episode": 22, "name": "The Ascension", "id": "tt0118502"},
            {"season": 0, "episode": 1, "name": "Special"},
        ]
    }
}


def sub(sid: str, name: str, season: int, episode: int, lang: str = "eng", url: str = "") -> dict:
    return {
        "id": sid,
        "url": url or f"http://subs.test/{sid}.srt",
        "lang": lang,
        "subtitleFileName": name,
        "season": season,
        "episode": episode,
    }


class Answers:
    """A source answering by request path: the JSON answer of each add-on path, and the subtitle files."""

    def __init__(
        self,
        lists: dict[str, list[dict]],
        files: dict[str, bytes],
        meta=META,
        only_host: str | None = None,
    ):
        self.lists, self.files, self.meta = lists, files, meta
        self.only_host = only_host
        self.requests: list[str] = []

    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            self.requests.append(url)
            path = request.url.path
            if path.startswith("/meta/series/"):
                return httpx.Response(200 if self.meta else 404, json=self.meta or {})
            if "/subtitles/" in path:
                if self.only_host and f"/{self.only_host}/" not in path:
                    return httpx.Response(200, json={"subtitles": []})
                tail = re.sub(r"^.*/subtitles/(movie|series)/", "", path)
                video = tail.split("/")[0]
                if "/videoHash=" in path:
                    video = (
                        "videoHash=" + path.split("videoHash=", 1)[1].split("/")[0].split("&")[0]
                    )
                return httpx.Response(200, json={"subtitles": self.lists.get(video, [])})
            body = self.files.get(path)
            return httpx.Response(200, content=body) if body is not None else httpx.Response(404)

        return httpx.MockTransport(handler)


def service(answers: Answers, **cfg) -> FilmSubtitles:
    base = {"subtitles_url": "http://addon.test", "meta_url": "http://meta.test"}
    return FilmSubtitles(FilmsConfig(**{**base, **cfg}), answers.transport(), public)


def requests_of(answers: Answers, needle: str) -> list[str]:
    return [u for u in answers.requests if needle in u]


class TestCatalogue:
    def test_specials_are_left_out_and_absolute_order_counts_the_rest(self):
        episodes = catalogue_episodes(META["meta"]["videos"])

        assert [(e.season, e.episode, e.absolute) for e in episodes] == [
            (1, 1, 1),
            (1, 21, 2),
            (1, 22, 3),
        ]
        assert episodes[1].imdb_id == "tt0118501" and episodes[1].name == "Cold Lazarus"

    def test_a_bad_row_is_skipped(self):
        assert (
            catalogue_episodes([{"season": "x"}, None, {"season": 1, "episode": 2}])[0].episode == 2
        )


class TestTitle:
    def test_the_title_must_appear_whole_and_in_order(self):
        assert title_in("Stargate.SG-1.S01E21.Cold.Lazarus.720p.WEB", "Cold Lazarus")
        assert not title_in("Stargate.SG-1.S01E21.Lazarus.Cold.720p", "Cold Lazarus")
        assert not title_in("Stargate.SG-1.S01E21.Coldlazarus", "Cold Lazarus")
        assert not title_in("anything", "")


class TestHash:
    def test_the_hash_is_the_size_plus_the_little_endian_words_of_both_ends(self):
        head = (1).to_bytes(8, "little") + (2).to_bytes(8, "little")
        tail = (3).to_bytes(8, "little") + (4).to_bytes(8, "little")

        assert opensubtitles_hash(head, tail, 1000) == f"{1000 + 1 + 2 + 3 + 4:016x}"

    def test_the_sum_wraps_at_64_bits(self):
        big = (2**64 - 1).to_bytes(8, "little")

        assert opensubtitles_hash(big, big, 5) == f"{(5 + 2 * (2**64 - 1)) % 2**64:016x}"

    def test_a_short_or_empty_window_has_no_hash(self):
        assert opensubtitles_hash(b"", b"", 10) is None
        assert opensubtitles_hash(b"1234567", b"12345678", 10) is None

    async def test_a_generated_file_hashes_from_its_two_windows(self):
        film = bytes(range(256)) * 4096  # 1 MiB: both windows are 64 KiB and do not overlap

        async def read(start: int, length: int) -> bytes:
            return film[start : start + length]

        expected = opensubtitles_hash(film[:65536], film[-65536:], len(film))
        assert await film_hash(read, len(film)) == expected
        assert expected == opensubtitles_hash(film[:65536], film[-65536:], len(film))

    async def test_a_short_read_gives_up_the_hash(self):
        async def short(start: int, length: int) -> bytes:
            return b"x" * 8

        assert await film_hash(short, 1 << 20) is None


class TestOrderedSources:
    async def test_the_sources_are_asked_in_the_configured_order_without_repeats(self):
        cfg = FilmsConfig(
            subtitles_url="http://first.test",
            subtitles_urls=["http://second.test", "http://first.test/", " "],
        )
        assert cfg.source_urls() == ["http://first.test", "http://second.test"]

    async def test_the_second_source_answers_when_the_first_has_nothing(self):
        neighbour = sub("n1", "Stargate.SG-1.S01E21.The.Ascension.720p.srt", 1, 21)
        answers = Answers(
            {"tt0118480:1:21": [neighbour]},
            {"/n1.srt": srt(cues(60))},
            only_host="second",
        )
        svc = FilmSubtitles(
            FilmsConfig(
                subtitles_url="http://first.test",
                subtitles_urls=["http://second.test/second"],
                meta_url="http://meta.test",
            ),
            answers.transport(),
            public,
        )
        found = await svc.fetch(film_source(SERIES, SERIES_FILE, 600_000), file_name=SERIES_FILE)

        assert found.source == "second.test" and found.found_by == HOW_NEIGHBOUR
        first = [a for a in found.attempts if a["source"] == "first.test"]
        assert first and all(a["count"] == 0 for a in first)


class TestNeighbourFallback:
    async def test_the_neighbour_episode_with_the_title_in_its_release_is_used(self):
        neighbour = sub("n1", "Stargate.SG-1.S01E21.The.Ascension.720p.WEB.x264-GROUP.srt", 1, 21)
        answers = Answers(
            {"tt0118480:1:22": [], "tt0118480:1:21": [neighbour]},
            {"/n1.srt": srt(cues(60))},
        )
        found = await service(answers).fetch(
            film_source(SERIES, SERIES_FILE, 600_000), file_name=SERIES_FILE
        )

        assert found.found_by == HOW_NEIGHBOUR
        assert [a["how"] for a in found.attempts] == [HOW_ID, HOW_NEIGHBOUR]
        assert found.attempts[-1]["count"] == 1

    async def test_a_neighbour_without_the_title_is_not_used(self):
        wrong = sub("n1", "Stargate.SG-1.S01E21.Some.Other.Title.720p.srt", 1, 21)
        answers = Answers(
            {"tt0118480:1:21": [wrong]},
            {"/n1.srt": srt(cues(60))},
        )
        with pytest.raises(FilmRefused) as refused:
            await service(answers).fetch(
                film_source(SERIES, SERIES_FILE, 600_000), file_name=SERIES_FILE
            )

        assert refused.value.reason == "none"
        assert "neighbour episode" in refused.value.message

    async def test_the_episode_own_imdb_id_is_asked_when_the_catalogue_gives_it(self):
        own = sub("own", "The.Ascension.720p.srt", 1, 22)
        answers = Answers({"tt0118502": [own]}, {"/own.srt": srt(cues(60))})
        found = await service(answers).fetch(
            film_source(SERIES, SERIES_FILE, 600_000), file_name=SERIES_FILE
        )

        assert found.found_by == "episode_id"
        assert requests_of(answers, "tt0118502")

    async def test_the_absolute_order_is_asked_for_a_later_season(self):
        meta = {
            "meta": {
                "videos": [
                    {"season": 1, "episode": 1, "name": "A", "id": "tt1"},
                    {"season": 2, "episode": 1, "name": "B", "id": "tt2"},
                ]
            }
        }
        absolute = sub("abs", "Show.S02E01.B.720p.srt", 1, 2)
        answers = Answers({"tt0000001:1:2": [absolute]}, {"/abs.srt": srt(cues(60))}, meta=meta)
        found = await service(answers).fetch(
            film_source("imdb:tt0000001:S2E1", "Show.S02E01.B.mkv", 600_000),
            file_name="Show.S02E01.B.mkv",
        )

        assert found.found_by == "absolute"

    async def test_no_catalogue_means_only_the_id_form_is_asked(self):
        answers = Answers({}, {}, meta=None)
        with pytest.raises(FilmRefused) as refused:
            await service(answers).fetch(
                film_source(SERIES, SERIES_FILE, 600_000), file_name=SERIES_FILE
            )

        assert [(a["how"], a["count"]) for a in refused.value.attempts] == [
            (HOW_ID, 0),
            (HOW_NEIGHBOUR, 0),
        ]
        assert (
            "No subtitles found: tried addon.test by id, addon.test by neighbour episode."
            in refused.value.message
        )


class TestHashStage:
    async def test_the_hash_is_asked_after_the_id_form_and_cached_per_release(self):
        film = bytes(range(256)) * 4096
        digest = opensubtitles_hash(film[:65536], film[-65536:], len(film))
        answers = Answers({}, {})

        async def read(start: int, length: int) -> bytes:
            return film[start : start + length]

        svc = service(answers)
        source = film_source("imdb:tt0111161", "Film.mkv", 600_000)
        stages = [
            s
            async for s in svc.stages(
                source, file_name="Film.mkv", size_bytes=len(film), read_range=read
            )
        ]

        assert [s.how for s in stages] == [HOW_ID, HOW_HASH]
        assert svc.cache.get(f"hash|{source.key}|{source.release_key}|{len(film)}") == digest
        assert len(requests_of(answers, f"videoHash={digest}")) == 1

    async def test_a_matching_hash_answer_is_used_for_a_series(self):
        film = bytes(range(256)) * 4096
        digest = opensubtitles_hash(film[:65536], film[-65536:], len(film))
        hashed = sub("hash", SERIES_FILE, 1, 22)
        answers = Answers(
            {"tt0118480:1:22": [], "videoHash=" + digest: [hashed]},
            {"/hash.srt": srt(cues(60))},
        )

        async def read(start: int, length: int) -> bytes:
            return film[start : start + length]

        svc = service(answers)
        source = film_source(SERIES, SERIES_FILE, 600_000)
        stages = [
            s
            async for s in svc.stages(
                source, file_name=SERIES_FILE, size_bytes=len(film), read_range=read
            )
        ]

        assert [s.how for s in stages][:2] == [HOW_ID, HOW_HASH]
        assert stages[1].usable and stages[1].attempt["count"] == 1

    async def test_a_read_failure_skips_the_hash_without_failing(self):
        async def refuse(start: int, length: int) -> bytes:
            raise OSError("refused")

        answers = Answers({}, {})
        stages = [
            s
            async for s in service(answers).stages(
                film_source(SERIES, SERIES_FILE, 600_000),
                file_name=SERIES_FILE,
                size_bytes=1 << 20,
                read_range=refuse,
            )
        ]

        assert HOW_HASH not in [s.how for s in stages]


class TestTimingRefusal:
    async def test_a_subtitle_that_does_not_fit_is_not_listed_and_is_marked_with_show_all(self):
        short = sub("short", "Stargate.SG-1.S01E22.The.Ascension.720p.srt", 1, 22)
        answers = Answers({"tt0118480:1:22": [short]}, {"/short.srt": srt(cues(40))})
        film = film_source(SERIES, SERIES_FILE, 600_000)

        hidden = await service(answers).listing(film, file_name=SERIES_FILE, duration_ms=600_000)
        assert hidden.subtitles == [] and hidden.attempts[0]["count"] == 1
        assert hidden.reason.startswith("Subtitles were found but none fits this stream.")

        shown = await service(answers).listing(
            film, file_name=SERIES_FILE, duration_ms=600_000, show_all=True
        )
        assert shown.subtitles[0]["id"] == "short"
        assert "may_be_out_of_sync" in shown.subtitles[0]
        assert "best" not in shown.subtitles[0]

    async def test_without_a_length_the_picker_lists_the_file(self):
        short = sub("short", "Stargate.SG-1.S01E22.720p.srt", 1, 22)
        answers = Answers({"tt0118480:1:22": [short]}, {"/short.srt": srt(cues(40))})
        listed = await service(answers).listing(
            film_source(SERIES, SERIES_FILE, 600_000), file_name=SERIES_FILE
        )

        assert [s["id"] for s in listed.subtitles] == ["short"]
        assert listed.subtitles[0]["best"] is True

    async def test_the_attempts_list_every_query_made_in_order(self):
        answers = Answers({}, {}, meta=META)
        listed = await service(answers).listing(
            film_source(SERIES, SERIES_FILE, 600_000), file_name=SERIES_FILE
        )

        assert listed.subtitles == []
        assert [a["how"] for a in listed.attempts] == [HOW_ID, HOW_NEIGHBOUR, "episode_id"]
        assert listed.reason == (
            "No subtitles found: tried addon.test by id, addon.test by neighbour episode, "
            "addon.test by episode's own id."
        )


class TestFilmSeekReads:
    async def test_the_hash_reads_go_through_the_seek_proxy_with_its_guards(self, env):
        from utubot.screens import FilmSeekProxy

        seen = []

        class Origin:
            def __init__(self, film: bytes):
                self.film = film

            def __call__(self, request: httpx.Request) -> httpx.Response:
                seen.append(
                    (
                        request.url.host,
                        request.headers.get("range"),
                        request.headers.get("user-agent"),
                    )
                )
                start, end = request.headers["range"].removeprefix("bytes=").split("-")
                return httpx.Response(206, content=self.film[int(start) : int(end) + 1])

        film = bytes(range(256)) * 4096
        proxy = FilmSeekProxy("http://stream.test/film.mp4", env.cfg.cuts.watched)
        proxy.resolver = public
        transport = httpx.MockTransport(Origin(film))
        digest = None
        import utubot.screens as screens

        original = screens.guarded_get

        def with_transport(url, **kwargs):
            return original(url, **{**kwargs, "transport": transport})

        screens.guarded_get = with_transport
        try:
            digest = await film_hash(proxy.read_range, len(film))
        finally:
            screens.guarded_get = original

        assert digest == opensubtitles_hash(film[:65536], film[-65536:], len(film))
        assert len(seen) == 2
        assert all(ua and "Mozilla" in ua for _, _, ua in seen)
        assert seen[0][1] == "bytes=0-65535"

    async def test_a_playlist_or_a_refusal_reads_as_nothing(self, env):
        from utubot.screens import FilmSeekProxy

        playlist = FilmSeekProxy("http://stream.test/index.m3u8", env.cfg.cuts.watched)
        assert await playlist.read_range(0, 10) == b""
        refusing = FilmSeekProxy("http://stream.test/film.mp4", env.cfg.cuts.watched)
        refusing.resolver = public
        assert await refusing.read_range(0, 0) == b""


class TestFreshAndEpisodeNames:
    """`fresh=true` goes through the staged sources and skips the cache; a series episode with no name in the catalogue
    still finds its subtitle through the neighbour episode (the name is timed), and the episode name falls back to the
    name the TV kept, else the catalogue, else nothing."""

    async def test_a_fresh_request_runs_the_staged_sources_and_skips_the_cache(self, tmp_path):
        nameless = {
            "meta": {
                "videos": [
                    {"season": 1, "episode": 21, "name": "Cold Lazarus", "id": "tt0118501"},
                    {"season": 1, "episode": 22, "id": "tt0118502"},
                ]
            }
        }
        neighbour = sub("n1", "Stargate.SG-1.S01E21.Cold.Lazarus.720p.WEB.x264-GROUP.srt", 1, 21)
        answers = Answers(
            {"tt0118480:1:21": [neighbour]},
            {"/n1.srt": srt(cues(60))},
            meta=nameless,
        )
        svc = service(answers)
        source = film_source(SERIES, SERIES_FILE, 600_000)

        first = await svc.listing(source, file_name=SERIES_FILE, duration_ms=600_000)
        assert first.subtitles and first.attempts[-1]["how"] == HOW_NEIGHBOUR
        cached_requests = len(answers.requests)

        again = await svc.listing(source, file_name=SERIES_FILE, duration_ms=600_000)
        assert again.subtitles and len(answers.requests) == cached_requests

        fresh = await svc.listing(source, file_name=SERIES_FILE, duration_ms=600_000, fresh=True)
        assert fresh.subtitles and fresh.attempts[-1]["how"] == HOW_NEIGHBOUR
        assert len(answers.requests) > cached_requests
        assert requests_of(answers, "tt0118480:1:22")

        titles = EpisodeTitles(
            Database(tmp_path / "titles.db"),
            "http://meta.test",
            5.0,
            answers.transport(),
            public,
        )
        assert await titles.lookup(SERIES.split(":")[1], 1, 22) == ""
        titles.remember(SERIES.split(":")[1], 1, 22, "The Ascension")
        assert await titles.lookup(SERIES.split(":")[1], 1, 22) == "The Ascension"
        assert (
            meta_series_url("http://meta.test/", "tt0118480")
            == "http://meta.test/meta/series/tt0118480.json"
        )
        assert requests_of(answers, "/meta/series/tt0118480.json")
