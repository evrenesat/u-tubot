"""The real ai-backend of this checkout for the happy-path suite, with only its outside world replaced:
Stremio's HTTP and the ratings service of the films scores by fixtures.py, the editor model by the mock OpenAI server of the
backend tests, YouTube by `[youtube] offline`: recorded cassettes answer metadata and captions, and the media archive holds the
demo video's recorded audio and video (seeded here from the suite's local media file, never committed).

    uv run python scripts/happy_path/backend.py serve CONFIG.toml PORT [AUDIO VIDEO]
    uv run python scripts/happy_path/backend.py seed CONFIG.toml AUDIO VIDEO
    uv run python scripts/happy_path/backend.py model PORT [DELAY_S]
"""
import re
import sys
from pathlib import Path

import uvicorn

DEMO_ID = "utubot_demo"

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "ai-backend"))


def cut_answer(system, user):
    ids = [int(n) for n in re.findall(r"^#(\d+) \[", user, re.M)] or [1]
    top = max(ids)
    if "Keep the highlights" in user:
        first_end = max(1, top * 20 // 100)
        second_start = max(2, first_end + 2)
        second_end = max(second_start, top * 85 // 100)
        # The happy-path film resumes at 1:00 (unit 9 of the 41 cues), so the Highlights cut drops that unit.
        return {"parts": [{"from": 1, "to": first_end, "label": "The opening"},
                          {"from": second_start, "to": second_end, "label": "The turn"}],
                "summary": "A short cut of the film.", "kept_s": 227}
    # about 70 % of the film, so a cut that must keep a minimum length (the Trailer) is accepted too
    return {"parts": [{"from": 1, "to": max(1, top * 45 // 100), "label": "The opening"},
                      {"from": max(2, top * 55 // 100), "to": max(2, top * 85 // 100), "label": "The turn"}],
            "summary": "A short cut of the film.", "kept_s": 210}


def seed(config, audio, video):
    """Put the local demo media into the archive as the recorded audio and video of `utubot_demo`.

    The large files stay in the archive (under the data dir), never in git. Returns the archived
    video path so the emulator's local stream stub serves those recorded bytes.
    """
    import os
    os.environ["UTUBOT_CONFIG"] = config
    import shutil
    from utubot.config import load_config
    from utubot.db import Database
    from utubot.media_archive import KIND_AUDIO, KIND_VIDEO, MediaArchive

    cfg = load_config(config)
    db = Database(cfg.db_path)
    archive = MediaArchive(cfg, db)
    for kind, media in ((KIND_AUDIO, audio), (KIND_VIDEO, video)):
        if archive.lookup(DEMO_ID, kind) is not None:
            continue
        source = Path(media)
        scratch = cfg.media_dir / f"seed-{kind}{source.suffix}"
        scratch.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, scratch)
        archive.store(DEMO_ID, scratch, kind=kind, original=1)
    video_entry = archive.lookup(DEMO_ID, KIND_VIDEO)
    path = archive.path_of(video_entry)
    db.close()
    return path


def serve(config, port, audio=None, video=None):
    import os
    os.environ["UTUBOT_CONFIG"] = config
    # the ratings service needs a key of its own; the fixture transport below answers it, so the key is a fixture too
    os.environ.setdefault("UTUBOT_OMDB_API_KEY", "fixture-key")
    from utubot.app import create_app
    from utubot.config import load_config
    import fixtures

    if audio and video:
        seed(config, audio, video)

    async def public(host, port):
        return ["93.184.216.34"]

    cfg = load_config()
    # the films of this suite are served from loopback by the mock add-on, and the sync job reads its windows through the
    # guarded proxy, whose host rule (`[cuts] film_stream_hosts`) is empty by default
    cfg.cuts.watched.film_stream_hosts = ["127.0.0.1"]
    # The mock says its five-minute film is 11 GB, so the default byte cap would cut the windows to 40 s and leave too few lines
    # for a sure answer; the windows of a real film are long, and nothing is read here (the listener is the suite's own).
    cfg.films.sync.max_bytes = fixtures.SYNC_MAX_BYTES
    # the mode file of the suite may lower the sync's own limits (a short job timeout for the `timeout` mode, no job at all for `busy`)
    for name, value in fixtures.mode_of()["sync"].items():
        setattr(cfg.films.sync, name, value)
    app = create_app(cfg, stremio_transport=fixtures.TRANSPORT, stremio_resolver=public)
    app.state.svc.film_ratings.transport = fixtures.TRANSPORT
    app.state.svc.film_ratings.resolver = public
    # the window step of the sync job is the suite's: no film audio, no speech-to-text engine (fixtures.py)
    app.state.svc.subsync._listener = fixtures.sync_listener(app.state.svc.subsync, cfg)
    start_sync = app.state.svc.subsync.start

    def start_from_host(source, file_name, size, subtitle, stream_url, *rest):
        # the TV names the film as the emulator reaches this host (10.0.2.2); from the host itself the same film is on loopback
        return start_sync(source, file_name, size, subtitle, stream_url.replace("//10.0.2.2:", "//127.0.0.1:"), *rest)

    app.state.svc.subsync.start = start_from_host
    # As the real server does (cli.py): the TV keeps an idle connection for 30 s, and uvicorn's own 5 s closes it under the app
    uvicorn.run(app, host="127.0.0.1", port=port, proxy_headers=False, log_level="warning",
                timeout_keep_alive=cfg.server.keep_alive_s)


def model(port, delay):
    from tests.mock_openai import MockOpenAI

    stub = MockOpenAI()
    stub.cut_answer = cut_answer
    stub.delay_s = delay
    uvicorn.run(stub.app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(sys.argv[2], int(sys.argv[3]), *sys.argv[4:6])
    elif sys.argv[1] == "seed":
        print(seed(sys.argv[2], sys.argv[3], sys.argv[4]))
    else:
        model(int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 3.0)
