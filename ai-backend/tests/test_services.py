from __future__ import annotations

import json
import tomllib
from pathlib import Path

import httpx

from tests.conftest import OTHER_TOKEN
from utubot.config import Config, ProviderConfig, ServicesConfig
from utubot.services import ServicesStatus, targets
from utubot.youtube import YoutubeGate

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"


def gate(cfg: Config) -> YoutubeGate:
    return YoutubeGate(cfg.youtube, None)


def answered(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


class ChunkStream(httpx.AsyncByteStream):
    """A body of `total` bytes in `piece`-byte chunks; `read` counts what the probe pulled."""

    def __init__(self, total: int, piece: int):
        self.total, self.piece, self.read = total, piece, 0

    async def __aiter__(self):
        sent = 0
        while sent < self.total:
            self.read += self.piece
            sent += self.piece
            yield b"x" * self.piece


def test_targets_list_every_configured_dependency():
    cfg = Config()
    found = {row["id"]: row for row in targets(cfg)}
    expected = {"llm:default", "films:subtitles:0", "films:meta", "films:ratings", "films:stremio"}
    expected |= {
        f"asr:{engine.name}"
        for engine in cfg.captions.engines()
        if engine.kind == "openai" and engine.url
    }
    assert set(found) == expected
    assert found["llm:default"]["group"] == "models"
    assert found["llm:default"]["url"].endswith("/models")
    assert found["films:subtitles:0"]["group"] == "films"
    assert found["films:ratings"]["url"] == "https://www.omdbapi.com/"
    assert found["films:stremio"]["url"] == "https://api.strem.io/"
    assert not [row for row in found.values() if row["group"] == "research"]
    assert not [row for row in found.values() if row["id"] == "app:forge"]


async def test_probe_marks_up_and_down():
    cfg = Config()
    cfg.llm.providers = {
        "well": ProviderConfig(base_url="http://well.example/v1"),
        "guarded": ProviderConfig(base_url="http://guarded.example/v1"),
        "broken": ProviderConfig(base_url="http://broken.example/v1"),
        "silent": ProviderConfig(base_url="http://silent.example/v1"),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "guarded.example":
            return httpx.Response(401)
        if host == "broken.example":
            return httpx.Response(503)
        if host == "silent.example":
            raise httpx.ConnectTimeout("no answer", request=request)
        return httpx.Response(200)

    status = ServicesStatus(cfg, gate(cfg), transport=answered(handler))
    rows = {row["id"]: row for row in (await status.snapshot())["services"]}
    assert rows["llm:well"]["state"] == "up" and rows["llm:well"]["detail"] == "HTTP 200"
    assert rows["llm:guarded"]["state"] == "up" and rows["llm:guarded"]["detail"] == "HTTP 401"
    assert rows["llm:broken"]["state"] == "down" and rows["llm:broken"]["detail"] == "HTTP 503"
    assert rows["llm:silent"]["state"] == "down" and rows["llm:silent"]["detail"] == "timed out"
    assert rows["llm:silent"]["latency_ms"] is None
    assert rows["llm:well"]["latency_ms"] is not None


async def test_no_key_or_url_is_shown():
    cfg = Config()
    cfg.llm.providers = {
        "default": ProviderConfig(base_url="http://user:pw@10.0.0.5:8787/v1?key=abc")
    }
    status = ServicesStatus(cfg, gate(cfg), transport=answered(lambda request: httpx.Response(200)))
    snapshot = await status.snapshot()
    row = next(row for row in snapshot["services"] if row["id"] == "llm:default")
    assert row["host"] == "10.0.0.5:8787"
    shown = json.dumps(snapshot)
    for secret in ("pw", "abc", "/v1"):
        assert secret not in shown


async def test_cache_and_refresh():
    cfg = Config()
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        return httpx.Response(200)

    status = ServicesStatus(cfg, gate(cfg), transport=answered(handler))
    first = await status.snapshot()
    second = await status.snapshot()
    assert second is first and len(calls) == len(targets(cfg))
    await status.snapshot(refresh=True)
    assert len(calls) == 2 * len(targets(cfg))


def test_example_config_matches_defaults():
    section = tomllib.loads(EXAMPLE.read_text())["services"]
    defaults = ServicesConfig().model_dump()
    assert set(section) == set(defaults)
    for key, value in section.items():
        assert defaults[key] == value, key


async def test_a_malformed_url_never_breaks_the_snapshot():
    cfg = Config()
    cfg.llm.providers = {
        "v6": ProviderConfig(base_url="http://[::1/v1"),
        "well": ProviderConfig(base_url="http://well.example/v1"),
    }
    assert "llm:v6" not in {row["id"] for row in targets(cfg)}
    status = ServicesStatus(cfg, gate(cfg), transport=answered(lambda request: httpx.Response(200)))
    rows = {row["id"]: row for row in (await status.snapshot())["services"]}
    assert rows["llm:well"]["state"] == "up"


async def test_an_ipv6_dependency_keeps_its_brackets_and_is_probed():
    cfg = Config()
    cfg.llm.providers = {"v6": ProviderConfig(base_url="http://[::1]:8000/v1")}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "::1" and request.url.port == 8000
        return httpx.Response(200)

    status = ServicesStatus(cfg, gate(cfg), transport=answered(handler))
    row = next(row for row in (await status.snapshot())["services"] if row["id"] == "llm:v6")
    assert row["host"] == "[::1]:8000"
    assert row["state"] == "up" and row["detail"] == "HTTP 200"


async def test_a_probe_body_is_read_only_up_to_the_cap():
    cfg = Config()
    cfg.llm.providers = {"big": ProviderConfig(base_url="http://big.example/v1")}
    cfg.services.max_bytes = 4096
    stream = ChunkStream(total=1024 * 1024, piece=4096)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "big.example":
            return httpx.Response(200, stream=stream)
        return httpx.Response(200)

    status = ServicesStatus(cfg, gate(cfg), transport=answered(handler))
    row = next(row for row in (await status.snapshot())["services"] if row["id"] == "llm:big")
    assert row["state"] == "up" and row["detail"] == "HTTP 200"
    assert 0 < stream.read <= cfg.services.max_bytes


async def test_an_error_detail_never_shows_the_exception_text():
    cfg = Config()
    cfg.llm.providers = {"angry": ProviderConfig(base_url="http://angry.example/v1")}

    def handler(request: httpx.Request) -> httpx.Response:
        raise RuntimeError("boom at http://angry.example/v1?key=abc")

    status = ServicesStatus(cfg, gate(cfg), transport=answered(handler))
    snapshot = await status.snapshot()
    row = next(row for row in snapshot["services"] if row["id"] == "llm:angry")
    assert row["state"] == "down" and row["detail"] == "error"
    assert "boom" not in json.dumps(snapshot) and "abc" not in json.dumps(snapshot)


async def test_a_url_that_names_a_host_but_no_scheme_is_one_error_row():
    cfg = Config()
    cfg.research.search_url = "//noscheme.example/v1"
    status = ServicesStatus(cfg, gate(cfg), transport=answered(lambda request: httpx.Response(200)))
    row = next(
        row for row in (await status.snapshot())["services"] if row["id"] == "research:search"
    )
    assert row["host"] == "noscheme.example"
    assert row["state"] == "down" and row["detail"] == "error"


async def test_route_is_admin_only_and_returns_services(env):
    env.svc.services._transport = answered(lambda request: httpx.Response(200))
    res = await env.client.get("/v1/admin/services")
    assert res.status_code == 200
    ids = {row["id"] for row in res.json()["services"]}
    assert "youtube" in ids
    other = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    assert (await other.get("/v1/admin/services")).status_code == 403
