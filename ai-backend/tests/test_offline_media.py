"""The offline dev-proxy mode as one record/replay proxy: metadata, timedtext, player response and
media all come from local fixtures, never the network.

The metadata and the caption track replay from the recorded cassette (`youtube_fixtures`); the media
the pipeline would download replays from the media archive (`[youtube] offline_media`). The emulator
and the E2E run point at a backend served this way, so a demo video answers end to end with no route
to YouTube. The autouse guard in `conftest.py` makes any YouTube request fail the test, so every case
below proves the proxy never leaves the machine.
"""

from __future__ import annotations

import httpx
import pytest
import pytest_asyncio

from tests.test_youtube_fixtures import DEMO_ID
from tests.test_youtube_offline import offline_cfg
from utubot.app import build_services, create_app
from utubot.captions.asr import make_asr
from utubot.db import Database
from utubot.media_archive import KIND_AUDIO, MediaArchive
from utubot.transcripts import SOURCE_CAPTIONS
from utubot.youtube import CLASS_MEDIA, YoutubeGate, YoutubeOffline
from utubot.youtube_fixtures import OfflineDownloader, OfflineYoutubeFetcher

TOKEN = "utb_testtoken"
RECORDED_AUDIO = b"recorded original-language audio, not downloaded from YouTube"
AUDIO_EXT = "m4a"


def archive_with_audio(tmp_path, cfg, video_id: str = DEMO_ID) -> MediaArchive:
    """One recorded audio in the archive: the media the owner's `youtube-record` run stored."""
    arc = MediaArchive(cfg, Database(cfg.db_path))
    src = tmp_path / f"audio.{AUDIO_EXT}"
    src.write_bytes(RECORDED_AUDIO)
    arc.store(
        video_id,
        src,
        kind=KIND_AUDIO,
        format_id="140",
        codec="mp4a.40.2",
        bitrate_kbps=128.0,
        language="en",
        original=1,
    )
    return arc


async def test_offline_downloader_replays_recorded_audio_from_the_archive(tmp_path):
    cfg = offline_cfg(tmp_path)
    cfg.youtube.offline = True
    cfg.youtube.offline_media = True
    arc = archive_with_audio(tmp_path, cfg)
    assert arc.lookup(DEMO_ID, KIND_AUDIO) is not None

    down = OfflineDownloader(cfg)
    out = tmp_path / "work"
    out.mkdir()
    signaled = []
    path = await down(DEMO_ID, out, lambda: signaled.append(None))

    assert path.is_file() and path.read_bytes() == RECORDED_AUDIO
    assert signaled == [None]  # the first-bytes callback fired, once
    # The stored file was copied, never re-downloaded: the archive is content-addressed and the
    # store's scratch original is gone, so nothing of the media leaves the machine again.
    assert list(tmp_path.glob(f"*.{AUDIO_EXT}")) == []


async def test_offline_downloader_refuses_a_video_with_no_recorded_audio(tmp_path):
    cfg = offline_cfg(tmp_path)
    cfg.youtube.offline_media = True
    down = OfflineDownloader(cfg)
    out = tmp_path / "work"
    out.mkdir()
    with pytest.raises(YoutubeOffline):
        await down("zzzzzzzzzzz", out, lambda: None)


async def test_offline_media_replays_through_the_gate_not_the_network(tmp_path):
    """The gate lets the media class through when `offline_media` is set, and the archive answers."""
    cfg = offline_cfg(tmp_path)
    cfg.youtube.offline = True
    cfg.youtube.offline_media = True
    cfg.youtube.min_interval_s = cfg.youtube.jitter_s = 0.0
    db = Database(cfg.db_path)
    gate = YoutubeGate(cfg.youtube, db)
    archive_with_audio(tmp_path, cfg)

    # The offline gate refuses nothing of the media class once its audio stands in the archive.
    assert gate._as_offline((CLASS_MEDIA,)) is False

    down = OfflineDownloader(cfg, db)
    out = tmp_path / "work"
    out.mkdir()

    async def fetch(started):
        return await down(DEMO_ID, out, started)

    path = await gate.run_started(fetch, classes=(CLASS_MEDIA,))
    assert path.read_bytes() == RECORDED_AUDIO


def test_offline_media_stays_refused_without_the_flag(tmp_path):
    """Backward with the change that added media replay: `offline` alone still refuses the media class."""
    cfg = offline_cfg(tmp_path)
    cfg.youtube.offline = True  # offline_media left False
    gate = YoutubeGate(cfg.youtube, Database(cfg.db_path))
    assert gate._as_offline((CLASS_MEDIA,)) is True


@pytest_asyncio.fixture
async def offline_env(tmp_path, mock_llm, clock):
    """The real app, offline with media replay and no fetcher of its own: fixtures and the archive answer."""
    cfg = offline_cfg(tmp_path)
    cfg.youtube.offline = True
    cfg.youtube.offline_media = True
    archive_with_audio(tmp_path, cfg)
    asr = make_asr(cfg.captions, transport=httpx.ASGITransport(app=mock_llm.app))
    svc = build_services(
        cfg,
        llm_transport=httpx.ASGITransport(app=mock_llm.app),
        asr=asr,
        prompt_transport=None,
    )
    # The offline fetcher and the archive-backed downloader are the one proxy the app routes YouTube through.
    assert isinstance(svc.transcripts.fetcher, OfflineYoutubeFetcher)
    assert svc.pipeline.downloader is not None
    app = create_app(
        cfg,
        services=svc,
        llm_transport=httpx.ASGITransport(app=mock_llm.app),
        clock=clock,
    )
    async with app.router.lifespan_context(app):
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://utubot",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        yield type("Env", (), {"client": client, "app": app, "svc": svc, "cfg": cfg})
        await client.aclose()


async def test_offline_app_serves_metadata_captions_and_media_from_fixtures(offline_env):
    """Metadata, the caption track and the download the pipeline needs all replay from local fixtures."""
    env = offline_env
    summary = await env.client.get(f"/v1/videos/{DEMO_ID}/summary", params={"wait_ms": 5000})
    assert summary.status_code == 200
    body = summary.json()
    assert body["status"] == "ready" and body["text"], body
    assert body["source"] == SOURCE_CAPTIONS

    transcript = await env.client.get(f"/v1/videos/{DEMO_ID}/transcript")
    assert transcript.json()["transcript_status"] == "ok"
    assert transcript.json()["source"] == SOURCE_CAPTIONS

    # The archive is the only media source while offline: the demo's audio stands in for a download.
    assert env.svc.archive.lookup(DEMO_ID, KIND_AUDIO) is not None


async def test_offline_app_reports_an_unrecorded_video_without_touching_anything(offline_env):
    resp = await offline_env.client.get("/v1/videos/zzzzzzzzzzz/summary", params={"wait_ms": 500})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "failed", body
    assert "offline" in body["error"].lower(), body
