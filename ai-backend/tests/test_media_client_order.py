"""A media download asks yt-dlp's own default clients first, then android_vr, then the configured ones; a client's "no such format"
goes on to the next, and when none has one the viewer is not told that YouTube refused. The walk is the gate's: one paced slot per
player client."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import yt_dlp

from utubot import screens
from utubot.captions import pipeline as pipeline_mod
from utubot.captions.pipeline import download_audio
from utubot.config import Config
from utubot.llm import BACKGROUND
from utubot.watch import video as video_mod
from utubot.youtube import (
    CLASS_MEDIA,
    REASON_FORBIDDEN_MEDIA,
    REASON_NO_AUDIO_FORMAT,
    YoutubeBlocked,
    YoutubeGate,
    YoutubeVideoError,
    classify_failure,
    media_clients,
)

VID = "abcdefghijk"
NO_FORMAT = "ERROR: [youtube] abcdefghijk: Requested format is not available. Use --list-formats for a list of available formats"
FORBIDDEN = "ERROR: unable to download video data: HTTP Error 403: Forbidden"
TOO_MANY = "ERROR: HTTP Error 429: Too Many Requests"
MAX_DURATION_S = 3600


class ScriptedYDL:
    """yt-dlp stand-in: the client of each step comes from the options; `answers` says what each client does."""

    answers: dict[str | None, str | None] = {}
    asked: list[str | None] = []

    def __init__(self, opts):
        self.opts = opts
        self.client = (
            opts.get("extractor_args", {}).get("youtube", {}).get("player_client") or [None]
        )[0]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=True):
        ScriptedYDL.asked.append(self.client)
        failure = ScriptedYDL.answers.get(self.client)
        if failure:
            raise yt_dlp.utils.DownloadError(failure)
        if not download:
            return {"url": "https://s.example/v.mp4", "http_headers": {}}
        Path(self.opts["outtmpl"].replace("%(ext)s", "webm")).write_bytes(b"media")
        return {
            "duration": 60,
            "format_id": "251",
            "requested_formats": [{"format_id": "251", "vcodec": "none"}],
        }

    def prepare_filename(self, info):
        return self.opts["outtmpl"].replace("%(ext)s", "webm")


@pytest.fixture
def ydl(monkeypatch):
    ScriptedYDL.answers, ScriptedYDL.asked = {}, []
    for module in (pipeline_mod, video_mod, screens):
        monkeypatch.setattr(module.yt_dlp, "YoutubeDL", ScriptedYDL)
    monkeypatch.setattr("utubot.youtube.time.sleep", lambda _s: None)
    return ScriptedYDL


def cfg() -> Config:
    config = Config()
    config.youtube.min_interval_s = 0.0
    config.youtube.jitter_s = 0.0
    config.youtube.forbidden_backoff_s = 0.0
    return config


async def audio(tmp_path):
    """The audio download the way the caption pipeline runs it: the gate walks the player clients,
    one paced slot each, and `download_audio` asks the client the gate set."""
    config = cfg()
    gate = YoutubeGate(config.youtube, None)

    async def fetch(started):
        return await download_audio(
            VID,
            tmp_path,
            started,
            fmt="bestaudio/best",
            max_duration_s=MAX_DURATION_S,
            max_bytes=1 << 30,
        )

    return await gate.run_started(
        fetch,
        BACKGROUND,
        key=VID,
        classes=(CLASS_MEDIA,),
        players=media_clients(config.youtube.player_clients),
        forbidden_backoff_s=config.youtube.forbidden_backoff_s,
    )


async def watched_video(tmp_path):
    """The watched video download the way `ensure_video` runs it: the gate walks the player clients,
    one paced slot each, and `download_video` asks the client the gate set."""
    config = cfg()
    gate = YoutubeGate(config.youtube, None)

    async def fetch(started):
        return await video_mod.download_video(
            VID, tmp_path, started, cfg=config, network_retry_s=60.0
        )

    return await gate.run_started(
        fetch,
        BACKGROUND,
        key=VID,
        classes=(CLASS_MEDIA,),
        players=media_clients(config.youtube.player_clients),
        forbidden_backoff_s=config.youtube.forbidden_backoff_s,
    )


def test_the_client_order_is_default_then_android_vr_then_the_configured_ones():
    assert media_clients(["web", "android"]) == [None, "android_vr", "web", "android"]
    assert media_clients(["android_vr", "tv"]) == [None, "android_vr", "tv"]
    assert media_clients([]) == [None, "android_vr"]


async def test_audio_is_asked_with_the_default_clients_first(tmp_path, ydl):
    await audio(tmp_path)
    assert ydl.asked == [None]


async def test_audio_goes_on_to_android_vr_when_the_default_set_has_no_format(tmp_path, ydl):
    ydl.answers = {None: NO_FORMAT}
    await audio(tmp_path)
    assert ydl.asked == [None, "android_vr"]


async def test_audio_goes_on_to_the_configured_clients_after_a_403(tmp_path, ydl):
    ydl.answers = {None: FORBIDDEN, "android_vr": NO_FORMAT, "web": FORBIDDEN}
    await audio(tmp_path)
    assert ydl.asked == [None, "android_vr", "web", "android"]


async def test_no_format_anywhere_is_not_reported_as_a_refusal(tmp_path, ydl):
    ydl.answers = {client: NO_FORMAT for client in (None, "android_vr", "web", "android")}
    with pytest.raises(YoutubeVideoError) as caught:
        await audio(tmp_path)
    assert ydl.asked == [None, "android_vr", "web", "android"]
    assert caught.value.reason == REASON_NO_AUDIO_FORMAT != REASON_FORBIDDEN_MEDIA
    assert "refused" not in caught.value.message.lower()
    assert not caught.value.can_transcribe


async def test_a_real_403_everywhere_stays_a_refusal(tmp_path, ydl):
    ydl.answers = {client: FORBIDDEN for client in (None, "android_vr", "web", "android")}
    with pytest.raises(YoutubeVideoError) as caught:
        await audio(tmp_path)
    assert caught.value.reason == REASON_FORBIDDEN_MEDIA


async def test_a_429_stops_at_the_first_client_and_opens_the_gate(tmp_path, ydl):
    ydl.answers = {None: TOO_MANY}
    with pytest.raises(YoutubeBlocked) as caught:
        await audio(tmp_path)
    assert ydl.asked == [None]
    assert caught.value.klass == CLASS_MEDIA


def test_a_missing_format_is_told_apart_from_a_refused_download_by_the_classifier():
    no_format = classify_failure(
        yt_dlp.utils.DownloadError(NO_FORMAT), 60.0, media=True, klass=CLASS_MEDIA
    )
    refused = classify_failure(
        yt_dlp.utils.DownloadError("ERROR: try again later"), 60.0, media=True, klass=CLASS_MEDIA
    )
    assert no_format.reason == REASON_NO_AUDIO_FORMAT
    assert refused.reason == REASON_FORBIDDEN_MEDIA


async def test_the_watched_video_download_walks_the_same_clients(tmp_path, ydl):
    ydl.answers = {None: NO_FORMAT}
    await watched_video(tmp_path)
    assert ydl.asked == [None, "android_vr"]


async def test_the_watched_video_download_with_no_format_anywhere_is_not_a_refusal(tmp_path, ydl):
    ydl.answers = {client: NO_FORMAT for client in (None, "android_vr", "web", "android")}
    with pytest.raises(YoutubeVideoError) as caught:
        await watched_video(tmp_path)
    assert caught.value.reason == REASON_NO_AUDIO_FORMAT


async def frame_stream():
    """The frame's stream lookup the way `ScreenFrames._video` runs it: the gate walks the player
    clients, one paced slot each, and `youtube_stream` asks the client the gate set."""
    config = cfg()
    gate = YoutubeGate(config.youtube, None)

    async def resolve():
        return await asyncio.to_thread(screens.youtube_stream, config, VID)

    return await gate.run(
        resolve,
        BACKGROUND,
        key=VID,
        classes=(CLASS_MEDIA,),
        players=media_clients(config.youtube.player_clients),
        forbidden_backoff_s=config.youtube.forbidden_backoff_s,
    )


async def test_the_frame_stream_lookup_walks_the_same_clients(ydl):
    ydl.answers = {None: NO_FORMAT}
    source = await frame_stream()
    assert ydl.asked == [None, "android_vr"]
    assert source.url == "https://s.example/v.mp4"


async def test_the_frame_stream_lookup_with_no_format_anywhere_is_not_a_refusal(ydl):
    ydl.answers = {client: NO_FORMAT for client in (None, "android_vr", "web", "android")}
    with pytest.raises(YoutubeVideoError) as caught:
        await frame_stream()
    assert caught.value.reason == REASON_NO_AUDIO_FORMAT
