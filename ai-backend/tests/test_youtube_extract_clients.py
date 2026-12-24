"""The metadata and caption call asks the caption clients in order, on the raw yt-dlp answer, until one
gives caption text; a video that is really unavailable keeps its own classification."""

from __future__ import annotations

import httpx
import pytest
import yt_dlp

from tests.fakes import FakeClock
from tests.test_youtube_fetch import CAPTIONS, VID, info
from utubot.config import Config
from utubot.db import Database
from utubot.transcripts import NoCaptions, TranscriptService, YoutubeFetcher
from utubot.youtube import (
    REASON_AGE_RESTRICTED,
    REASON_EMPTY,
    REASON_MEMBERS_ONLY,
    REASON_PRIVATE,
    REASON_UNAVAILABLE,
    YoutubeDelayed,
    YoutubeGate,
    YoutubeVideoError,
    each_player,
)

TRACK = "https://captions.example/api/timedtext?v=abcdefghijk&lang=en&fmt=json3&c={client}"
NO_FORMAT = "ERROR: [youtube] abcdefghijk: Requested format is not available. Use --list-formats"


def answer(client: str, track: bool = True) -> dict:
    out = info(captions=False)
    if track:
        out["automatic_captions"] = {"en": [{"ext": "json3", "url": TRACK.format(client=client)}]}
    return out


class FakeYoutubeDL:
    """Stands in for yt_dlp.YoutubeDL: `answers` maps a player client to what it gives."""

    answers: dict[str, object] = {}
    calls: list[tuple[str, dict, dict]] = []

    def __init__(self, opts: dict):
        self.opts = opts
        self.player = opts["extractor_args"]["youtube"]["player_client"][0]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url: str, download: bool = True, **options):
        type(self).calls.append((self.player, self.opts, options))
        given = type(self).answers[self.player]
        if isinstance(given, Exception):
            raise given
        return given


@pytest.fixture
def ydl(monkeypatch):
    FakeYoutubeDL.answers = {}
    FakeYoutubeDL.calls = []
    monkeypatch.setattr("utubot.transcripts.yt_dlp.YoutubeDL", FakeYoutubeDL)
    monkeypatch.setattr("utubot.youtube.time.sleep", lambda _s: None)
    return FakeYoutubeDL


def service(tmp_path, bodies: dict[str, str] | None = None) -> TranscriptService:
    """`bodies` maps a client to the caption body its track downloads; the default is the full text."""
    cfg = Config()
    cfg.youtube.min_interval_s = 0.0
    cfg.youtube.jitter_s = 0.0
    cfg.youtube.forbidden_backoff_s = 0.0
    db = Database(tmp_path / "t.sqlite")

    def handler(request: httpx.Request) -> httpx.Response:
        client = request.url.params["c"]
        return httpx.Response(200, text=(bodies or {}).get(client, CAPTIONS))

    fetcher = YoutubeFetcher(cfg, None, httpx.MockTransport(handler))
    return TranscriptService(cfg, db, fetcher, YoutubeGate(cfg.youtube, db, FakeClock()))


def clients(ydl) -> list[str]:
    return [player for player, _opts, _options in ydl.calls]


def test_the_caption_clients_default_to_android_first_and_web_last():
    assert Config().youtube.caption_clients == ["android", "android_vr", "web"]


async def test_the_call_reads_the_raw_answer_and_never_swallows_a_format_error(tmp_path, ydl):
    ydl.answers = {"android": answer("android")}
    await service(tmp_path).get(VID)
    (_player, opts, options) = ydl.calls[0]
    assert options == {"process": False}
    assert "ignore_no_formats_error" not in opts


async def test_the_first_client_with_the_text_ends_the_asking(tmp_path, ydl):
    ydl.answers = {"android": answer("android"), "android_vr": answer("android_vr")}
    transcript = await service(tmp_path).get(VID)
    assert transcript.source == "youtube_captions" and "Hello world." in transcript.text
    assert clients(ydl) == ["android"]


async def test_a_client_that_lists_no_track_is_followed_by_the_next_one(tmp_path, ydl):
    ydl.answers = {"android": answer("android", track=False), "android_vr": answer("android_vr")}
    svc = service(tmp_path)
    assert (await svc.get(VID)).source == "youtube_captions"
    assert clients(ydl) == ["android", "android_vr"]
    assert not svc.no_captions(VID)


async def test_an_empty_download_goes_on_to_the_next_clients_track(tmp_path, ydl):
    ydl.answers = {
        "android": answer("android"),
        "android_vr": answer("android_vr"),
        "web": answer("web"),
    }
    svc = service(tmp_path, {"android": "", "android_vr": ""})
    transcript = await svc.get(VID)
    assert "Hello world." in transcript.text
    assert clients(ydl) == ["android", "android_vr", "web"]


async def test_every_download_empty_is_an_empty_response_never_no_captions(tmp_path, ydl):
    ydl.answers = {c: answer(c) for c in ("android", "android_vr", "web")}
    svc = service(tmp_path, {"android": "", "android_vr": "", "web": ""})
    with pytest.raises(YoutubeDelayed) as raised:
        await svc.get(VID)
    assert raised.value.reason == REASON_EMPTY
    assert not svc.no_captions(VID)


async def test_no_track_on_any_client_is_no_captions_with_the_metadata(tmp_path, ydl):
    ydl.answers = {c: answer(c, track=False) for c in ("android", "android_vr", "web")}
    svc = service(tmp_path)
    with pytest.raises(NoCaptions):
        await svc.get(VID)
    assert clients(ydl) == ["android", "android_vr", "web"]
    assert svc.no_captions(VID) and svc.cached_meta(VID)["title"] == "A title"


async def test_a_client_that_refuses_after_an_answer_keeps_that_answer(tmp_path, ydl):
    ydl.answers = {
        "android": answer("android", track=False),
        "android_vr": yt_dlp.utils.DownloadError("HTTP Error 500: server error"),
    }
    svc = service(tmp_path)
    with pytest.raises(NoCaptions):
        await svc.get(VID)
    assert svc.no_captions(VID)


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        ("ERROR: [youtube] abcdefghijk: This video is unavailable", REASON_UNAVAILABLE),
        (
            "ERROR: [youtube] abcdefghijk: Video unavailable. This video has been removed",
            REASON_UNAVAILABLE,
        ),
        (
            "ERROR: [youtube] abcdefghijk: Private video. Sign in if you've been granted access",
            REASON_PRIVATE,
        ),
        (
            "ERROR: [youtube] abcdefghijk: Join this channel to get access to members-only content",
            REASON_MEMBERS_ONLY,
        ),
        (
            "ERROR: [youtube] abcdefghijk: Sign in to confirm your age. This video may be inappropriate",
            REASON_AGE_RESTRICTED,
        ),
    ],
)
async def test_a_video_that_cannot_be_read_keeps_its_own_classification(
    tmp_path, ydl, said, reason
):
    ydl.answers = {c: yt_dlp.utils.DownloadError(said) for c in ("android", "android_vr", "web")}
    svc = service(tmp_path)
    with pytest.raises(YoutubeVideoError) as raised:
        await svc.get(VID)
    assert raised.value.reason == reason
    assert clients(ydl) == ["android"]
    assert svc.hold(VID)["reason"] == reason


def test_each_player_asks_one_client_per_step():
    asked: list[str] = []

    def run(player: str) -> str:
        asked.append(player)
        return player

    steps = each_player(run, ["a", "b", "c"], 0.0)
    assert next(steps) == "a" and asked == ["a"]
    assert next(steps) == "b" and asked == ["a", "b"]


def test_each_player_goes_on_after_a_client_specific_refusal(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("utubot.youtube.time.sleep", sleeps.append)

    def run(player: str) -> str:
        if player == "a":
            raise yt_dlp.utils.DownloadError(NO_FORMAT)
        return player

    assert list(each_player(run, ["a", "b"], 2.5)) == ["b"]
    assert sleeps == [2.5]


def test_each_player_raises_when_nothing_was_given_and_stops_quietly_after():
    def fails_first(player: str) -> str:
        raise yt_dlp.utils.DownloadError("This video is unavailable")

    with pytest.raises(yt_dlp.utils.DownloadError):
        list(each_player(fails_first, ["a", "b"], 0.0))

    def fails_second(player: str) -> str:
        if player == "b":
            raise yt_dlp.utils.DownloadError("This video is unavailable")
        return player

    assert list(each_player(fails_second, ["a", "b"], 0.0)) == ["a"]
