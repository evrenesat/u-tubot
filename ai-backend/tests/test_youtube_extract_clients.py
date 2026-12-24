"""The metadata call asks every player client before it says a video has no captions, and a missing
download format is no reason to call a video unavailable."""

from __future__ import annotations

import httpx
import pytest
import yt_dlp

from tests.fakes import FakeClock
from tests.test_youtube_fetch import CAPTIONS, TRACK_URL, VID, info
from utubot.config import Config
from utubot.db import Database
from utubot.transcripts import NoCaptions, TranscriptService, YoutubeFetcher
from utubot.youtube import YoutubeGate, retry_forbidden

NO_FORMAT = "ERROR: [youtube] abcdefghijk: Requested format is not available. Use --list-formats"


class FakeYoutubeDL:
    """Stands in for yt_dlp.YoutubeDL: `answers` maps a player client to what it gives."""

    answers: dict[str, object] = {}
    calls: list[dict] = []

    def __init__(self, opts: dict):
        self.opts = opts
        self.player = opts["extractor_args"]["youtube"]["player_client"][0]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url: str, download: bool = False):
        type(self).calls.append(self.opts)
        answer = type(self).answers[self.player]
        if answer == "no-format":
            if self.opts.get("ignore_no_formats_error"):
                return {
                    **info(captions=False),
                    "formats": [],
                    "automatic_captions": {"en": [{"ext": "json3", "url": TRACK_URL}]},
                }
            raise yt_dlp.utils.DownloadError(NO_FORMAT)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def ydl(monkeypatch):
    FakeYoutubeDL.answers = {}
    FakeYoutubeDL.calls = []
    monkeypatch.setattr("utubot.transcripts.yt_dlp.YoutubeDL", FakeYoutubeDL)
    monkeypatch.setattr("utubot.youtube.time.sleep", lambda _s: None)
    return FakeYoutubeDL


def service(tmp_path) -> TranscriptService:
    cfg = Config()
    cfg.youtube.min_interval_s = 0.0
    cfg.youtube.jitter_s = 0.0
    cfg.youtube.forbidden_backoff_s = 0.0
    db = Database(tmp_path / "t.sqlite")
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=CAPTIONS))
    fetcher = YoutubeFetcher(cfg, None, transport)
    return TranscriptService(cfg, db, fetcher, YoutubeGate(cfg.youtube, db, FakeClock()))


async def test_a_video_without_a_download_format_still_gives_its_captions(tmp_path, ydl):
    ydl.answers = {"web": "no-format", "android": "no-format"}
    svc = service(tmp_path)
    transcript = await svc.get(VID)
    assert transcript.source == "youtube_captions" and "Hello world." in transcript.text
    assert all(opts["ignore_no_formats_error"] for opts in ydl.calls)
    assert svc.hold(VID) is None


async def test_a_client_that_lists_no_caption_track_is_followed_by_the_next_client(tmp_path, ydl):
    ydl.answers = {"web": info(captions=False), "android": info()}
    svc = service(tmp_path)
    transcript = await svc.get(VID)
    assert transcript.source == "youtube_captions"
    assert [c["extractor_args"]["youtube"]["player_client"] for c in ydl.calls] == [
        ["web"],
        ["android"],
    ]
    assert not svc.no_captions(VID)


async def test_no_caption_track_on_any_client_is_still_no_captions(tmp_path, ydl):
    ydl.answers = {"web": info(captions=False), "android": info(captions=False)}
    svc = service(tmp_path)
    with pytest.raises(NoCaptions):
        await svc.get(VID)
    assert len(ydl.calls) == 2 and svc.no_captions(VID)


async def test_the_first_client_with_a_track_ends_the_asking(tmp_path, ydl):
    ydl.answers = {"web": info(), "android": info(captions=False)}
    await service(tmp_path).get(VID)
    assert len(ydl.calls) == 1


async def test_a_later_client_that_fails_keeps_the_metadata_already_found(tmp_path, ydl):
    ydl.answers = {"web": info(captions=False), "android": yt_dlp.utils.DownloadError(NO_FORMAT)}
    svc = service(tmp_path)
    with pytest.raises(NoCaptions):
        await svc.get(VID)
    assert svc.no_captions(VID)


def test_retry_forbidden_keeps_the_most_complete_answer_of_the_unaccepted_ones():
    answers = {"web": {"id": "x"}, "android": {"id": "x", "title": "T"}}
    got = retry_forbidden(lambda p: answers[p], ["web", "android"], 0.0, accept=lambda r: False)
    assert got == answers["android"]
    got = retry_forbidden(lambda p: answers[p], ["android", "web"], 0.0, accept=lambda r: False)
    assert got == answers["android"]


def test_retry_forbidden_without_accept_returns_the_first_answer():
    calls: list[str] = []

    def run(player: str) -> str:
        calls.append(player)
        return player

    assert retry_forbidden(run, ["web", "android"], 0.0) == "web" and calls == ["web"]


def test_a_failed_client_after_an_unaccepted_answer_returns_that_answer():
    def run(player: str):
        if player == "web":
            return {"id": "x", "title": "T"}
        raise yt_dlp.utils.DownloadError(NO_FORMAT)

    got = retry_forbidden(run, ["web", "android"], 0.0, accept=lambda r: False)
    assert got == {"id": "x", "title": "T"}
