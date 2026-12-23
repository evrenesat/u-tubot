from __future__ import annotations

import socket
import sqlite3
import threading
import time
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
import yt_dlp

from tests.fakes import FakeClock
from tests.mock_openai import MockOpenAI
from utubot.app import create_app
from utubot.auth import hash_token
from utubot.captions.asr import make_asr
from utubot.config import Config, UserConfig, UserPolicy
from utubot.transcripts import FetchResult

YOUTUBE_HOST_SUFFIXES = (
    "youtube.com",
    "youtu.be",
    "googlevideo.com",
    "ytimg.com",
    "youtube-nocookie.com",
)
YDL_METHODS = ("extract_info", "download", "urlopen", "process_ie_result")
# Resolver-level chokepoint: catches urllib, raw sockets and every library that resolves DNS,
# even one the httpx/yt-dlp patches above would miss.
RESOLVERS = ("getaddrinfo", "gethostbyname")
NO_YOUTUBE = "tests and demos never reach YouTube: use a fake fetcher, downloader or yt-dlp"
# A test that replays a recorded cassette (or otherwise must touch a YouTube host) opts out with
# `@pytest.mark.youtube_fixture`; the guard is then off for that test only.
YOUTUBE_FIXTURE_MARK = "youtube_fixture"
# Every refused request of the running test, kept even when the code under test caught the error
# (a broad `except` would hide the AssertionError, so the autouse fixture fails the test from here).
# The fixture swaps in a fresh list for each test under the lock; a guard installed by an earlier
# test keeps appending to that earlier test's list, so a background thread that outlives its test
# cannot record into the next one.
VIOLATIONS: list[str] = []
VIOLATIONS_LOCK = threading.Lock()


def fresh_violations() -> list[str]:
    """Swap in a fresh list for the running test and return it."""
    global VIOLATIONS
    with VIOLATIONS_LOCK:
        VIOLATIONS = []
        return VIOLATIONS


def expect_refusals() -> None:
    """Forget the refusals this test made on purpose; the fixture fails only on the others."""
    with VIOLATIONS_LOCK:
        VIOLATIONS.clear()


def normal_host(host: str) -> str:
    """Lowercase ASCII (IDNA) form without the trailing dot; a fullwidth or other IDNA-equivalent name maps to ASCII."""
    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError:
        ascii_host = host  # not a valid IDNA name: judge the raw text
    return ascii_host.lower().rstrip(".")  # a trailing dot is a valid absolute DNS name


def is_youtube_host(host: str) -> bool:
    name = normal_host(host)
    return any(name == s or name.endswith("." + s) for s in YOUTUBE_HOST_SUFFIXES)


def refuse_request(detail: str, violations: list[str] | None = None) -> None:
    """Record the attempt against the test's list (default: the running one), then raise."""
    message = f"{NO_YOUTUBE} ({detail})" if detail else NO_YOUTUBE
    with VIOLATIONS_LOCK:
        (VIOLATIONS if violations is None else violations).append(message)
    raise AssertionError(message)


def block_youtube(violations: list[str] | None = None):
    """Make any real request to YouTube (yt-dlp, timedtext, googlevideo) fail loudly.

    yt-dlp's extract/download/urlopen raise, the real httpx transports refuse YouTube hosts, and
    the resolver refuses to look a YouTube name up at all (a last line for anything unpatched).
    Each refusal is also appended to `violations` (default: the running `VIOLATIONS` list), which
    the autouse fixture turns into a test failure. Tests that stand in for `yt_dlp.YoutubeDL`
    replace the class itself and are not affected. Returns the function that undoes it.
    """
    real_ydl = yt_dlp.YoutubeDL
    originals = {name: getattr(real_ydl, name) for name in YDL_METHODS}
    sync_send = httpx.HTTPTransport.handle_request
    async_send = httpx.AsyncHTTPTransport.handle_async_request
    real_resolvers = {name: getattr(socket, name) for name in RESOLVERS}

    def refuse(*_args, **_kwargs):
        refuse_request("", violations)

    def guard(host: str) -> None:
        if is_youtube_host(host):
            refuse_request(host, violations)

    def sync_guarded(self, request):
        guard(request.url.host)
        return sync_send(self, request)

    async def async_guarded(self, request):
        guard(request.url.host)
        return await async_send(self, request)

    for name in YDL_METHODS:
        setattr(real_ydl, name, refuse)
    httpx.HTTPTransport.handle_request = sync_guarded
    httpx.AsyncHTTPTransport.handle_async_request = async_guarded

    def resolve_guarded(name):
        original = real_resolvers[name]

        def guarded(host, *args, **kwargs):
            if isinstance(host, bytes):
                guard(host.decode("idna"))
            elif isinstance(host, str):
                guard(host)
            return original(host, *args, **kwargs)

        return guarded

    for name in RESOLVERS:
        setattr(socket, name, resolve_guarded(name))

    def restore() -> None:
        for name, original in originals.items():
            setattr(real_ydl, name, original)
        httpx.HTTPTransport.handle_request = sync_send
        httpx.AsyncHTTPTransport.handle_async_request = async_send
        for name, original in real_resolvers.items():
            setattr(socket, name, original)

    return restore


class NoFsyncConnection(sqlite3.Connection):
    """A test database that never waits for the disk: opening one (schema, WAL, close) was most of the suite's run
    time, about 4000 databases at 0.5 s each on a slow disk. The Database class sets `synchronous=NORMAL`; here it
    becomes OFF."""

    def execute(self, sql, *args, **kwargs):
        if isinstance(sql, str) and sql.replace(" ", "").lower() == "pragmasynchronous=normal":
            sql = "PRAGMA synchronous=OFF"
        return super().execute(sql, *args, **kwargs)


@pytest.fixture(autouse=True)
def no_database_fsync(request, monkeypatch):
    """Databases opened by a test skip fsync, unless the test is marked `real_sync` (it checks the real setting)."""
    if request.node.get_closest_marker("real_sync"):
        return
    connect = sqlite3.connect

    def fast_connect(*args, **kwargs):
        kwargs.setdefault("factory", NoFsyncConnection)
        conn = connect(*args, **kwargs)
        conn.execute("PRAGMA synchronous=OFF")
        return conn

    monkeypatch.setattr(sqlite3, "connect", fast_connect)


@pytest.fixture(autouse=True)
def no_films_meta_network(monkeypatch):
    """The episode lists of a series are fetched on a progress write: a test that does not set its own answer gets a refusing one."""
    from utubot.film_episodes import FilmEpisodes

    original = FilmEpisodes.__init__

    def init(self, db, cfg, transport=None, resolver=None, clock=None):
        if transport is None:
            transport = httpx.MockTransport(lambda request: httpx.Response(503))
        original(self, db, cfg, transport, resolver or no_films_meta_resolver, clock or time.time)

    monkeypatch.setattr(FilmEpisodes, "__init__", init)


async def no_films_meta_resolver(host, port):
    return ["93.184.216.34"]


@pytest.fixture(autouse=True)
def no_films_ratings_network(monkeypatch):
    """The scores of a title are asked from a public ratings service: a test that does not set its own
    answer gets a refusing one, so no test can spend the owner's key or reach the service by accident."""
    from utubot.film_ratings import FilmRatings

    original = FilmRatings.__init__

    def init(self, db, cfg, transport=None, resolver=None, clock=None):
        if transport is None:
            transport = httpx.MockTransport(lambda request: httpx.Response(503))
        original(self, db, cfg, transport, resolver or no_films_meta_resolver, clock or time.time)

    monkeypatch.setattr(FilmRatings, "__init__", init)


@pytest.fixture(autouse=True)
def no_research_network(monkeypatch):
    """Research reaches a search engine, pages and pictures: a test that does not set its own mock gets a refusing one."""
    from utubot.research import ResearchService

    original = ResearchService.__init__

    async def nowhere(host, port):
        return ["93.184.216.34"]

    def init(self, *args, **kwargs):
        kwargs.setdefault("transport", httpx.MockTransport(lambda request: httpx.Response(503)))
        kwargs.setdefault("resolver", nowhere)
        original(self, *args, **kwargs)

    monkeypatch.setattr(ResearchService, "__init__", init)


# The second guard (research mode plan 2.12): any non-loopback httpx request or DNS lookup from the
# research package fails the test. A service built without its own transport/resolver gets refusing
# ones, and every refusal is recorded (like `block_youtube`), so the test fails even if the code
# under test caught the error.
NO_RESEARCHMODE_NETWORK = (
    "research mode tests never reach the web: inject a fake transport and resolver"
)
RESEARCHMODE_VIOLATIONS: list[str] = []
RESEARCHMODE_VIOLATIONS_LOCK = threading.Lock()


def fresh_researchmode_violations() -> list[str]:
    global RESEARCHMODE_VIOLATIONS
    with RESEARCHMODE_VIOLATIONS_LOCK:
        RESEARCHMODE_VIOLATIONS = []
        return RESEARCHMODE_VIOLATIONS


def expect_researchmode_refusals() -> None:
    """Forget the refusals this test made on purpose; the fixture fails only on the others."""
    with RESEARCHMODE_VIOLATIONS_LOCK:
        RESEARCHMODE_VIOLATIONS.clear()


@pytest.fixture(autouse=True)
def no_researchmode_network(monkeypatch):
    """Research mode reaches SearXNG and public pages: a test that builds the services without its
    own fakes gets refusing ones, and any real request or DNS lookup fails the test."""
    from utubot.researchmode.fetch import PageFetcher
    from utubot.researchmode.search import SearchService

    violations = fresh_researchmode_violations()

    def refuse(detail: str) -> None:
        message = f"{NO_RESEARCHMODE_NETWORK} ({detail})"
        with RESEARCHMODE_VIOLATIONS_LOCK:
            violations.append(message)
        raise AssertionError(message)

    async def nowhere(host, port):
        refuse(f"DNS lookup for {host}")

    def bad_request(request):
        refuse(f"httpx request to {request.url.host}")

    for service in (SearchService, PageFetcher):
        original = service.__init__

        def init(self, *args, _original=original, **kwargs):
            kwargs.setdefault("transport", httpx.MockTransport(bad_request))
            kwargs.setdefault("resolver", nowhere)
            _original(self, *args, **kwargs)

        monkeypatch.setattr(service, "__init__", init)

    yield
    with RESEARCHMODE_VIOLATIONS_LOCK:
        found = list(violations)
    if found:
        pytest.fail(
            "the test tried to reach the web from the research package "
            f"{len(found)} time(s); a test must use a fake, not the network:\n  "
            + "\n  ".join(dict.fromkeys(found)),
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def no_youtube(request):
    violations = fresh_violations()
    if request.node.get_closest_marker(YOUTUBE_FIXTURE_MARK):
        yield
        return
    restore = block_youtube(violations)
    try:
        yield
    finally:
        restore()
        with VIOLATIONS_LOCK:
            found = list(violations)
    if found:
        pytest.fail(
            "the test tried to reach YouTube "
            f"{len(found)} time(s); a test must use a fake, not the network:\n  "
            + "\n  ".join(dict.fromkeys(found)),
            pytrace=False,
        )


TOKEN = "utb_testtoken"
OTHER_TOKEN = "utb_othertoken"
TRANSCRIPT = "[00:00] Welcome. [00:20] The answer is yes. " * 5


class FakeFetcher:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.text: str | None = TRANSCRIPT
        self.lang = "en"
        self.fail = False
        self.error: Exception | None = None
        self.meta_extra: dict = {}
        self.segments: list[tuple[float, float, str]] | None = None
        self.caption_kind: str | None = None
        self.meta_calls: list[str] = []
        self.meta_error: Exception | None = None

    def _meta(self, video_id: str) -> dict:
        return {
            "video_id": video_id,
            "title": f"Title {video_id}",
            "channel": "Chan",
            "duration_s": 900,
            **self.meta_extra,
        }

    async def meta(self, video_id: str) -> FetchResult:
        """The metadata-only request (`YoutubeFetcher.meta`)."""
        self.meta_calls.append(video_id)
        if self.meta_error is not None:
            raise self.meta_error
        return FetchResult(self._meta(video_id), None, None, answered=("metadata",))

    async def __call__(self, video_id: str) -> FetchResult:
        self.calls.append(video_id)
        if self.error is not None:
            raise self.error
        if self.fail:
            raise RuntimeError("youtube blocked")
        return FetchResult(
            self._meta(video_id),
            self.text,
            self.lang,
            segments=self.segments,
            caption_kind=self.caption_kind,
        )


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def mock_llm() -> MockOpenAI:
    return MockOpenAI()


@pytest.fixture
def fetcher() -> FakeFetcher:
    return FakeFetcher()


@pytest.fixture
def example_config(tmp_path, monkeypatch) -> Config:
    """`config.example.toml` with its `users.toml` kept out of the host's data directory."""
    from utubot.config import load_config

    users_file = tmp_path / "users.toml"
    monkeypatch.setattr(Config, "users_path", property(lambda self: users_file))
    return load_config(Path(__file__).parent.parent / "config.example.toml")


@pytest.fixture
def cfg(tmp_path) -> Config:
    c = Config()
    c.server.data_dir = str(tmp_path / "data")
    c.llm.providers["default"].base_url = "http://mock/v1"
    c.assess.default_wait_ms = 2000
    c.summary.default_wait_ms = 5000
    c.security.trusted_proxies = []
    c.captions.job_poll_s = 0.05
    c.youtube.min_interval_s = 0.0
    c.youtube.jitter_s = 0.0
    c.captions.asr_url = "http://mock/v1/audio/transcriptions"
    c.security.scrypt_n = 2**10
    c.models.refresh_min_interval_s = 0
    c.users = [
        UserConfig(
            name="owner",
            token_sha256=hash_token(TOKEN),
            admin=True,
            policy=UserPolicy(hide_topics=["reaction videos"], mark_topics=["celebrity gossip"]),
        ),
        UserConfig(name="partner", token_sha256=hash_token(OTHER_TOKEN), policy=UserPolicy()),
    ]
    return c


PASSWORD = "correct horse battery staple"


def anon_client(
    env, *, base_url: str = "http://utubot", peer: str | None = None
) -> httpx.AsyncClient:
    """A client without the bearer header, with its own cookie jar; `peer` sets the socket address."""
    transport = (
        httpx.ASGITransport(app=env.app, client=(peer, 50000)) if peer else env.client._transport
    )
    return httpx.AsyncClient(transport=transport, base_url=base_url)


@pytest_asyncio.fixture
async def env(cfg, mock_llm, fetcher, clock, tmp_path):
    asr = make_asr(cfg.captions, transport=httpx.ASGITransport(app=mock_llm.app))

    async def fake_download(video_id, out_dir, started=None):
        import subprocess

        path = out_dir / "audio.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=2",
                str(path),
            ],
            check=True,
        )
        return path

    app = create_app(
        cfg,
        llm_transport=httpx.ASGITransport(app=mock_llm.app),
        fetcher=fetcher,
        clock=clock,
        asr=asr,
        downloader=fake_download,
        prompt_transport=None,
    )
    async with app.router.lifespan_context(app):
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://utubot",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        yield type(
            "Env",
            (),
            {
                "client": client,
                "app": app,
                "svc": app.state.svc,
                "llm": mock_llm,
                "fetcher": fetcher,
                "clock": clock,
                "cfg": cfg,
            },
        )
        await client.aclose()
