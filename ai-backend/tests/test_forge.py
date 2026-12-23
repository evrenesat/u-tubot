"""The forge switch: GitHub (default) and Forgejo behind `[app] forge` / `UTUBOT_FORGE`, fake HTTP transports only."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest

from tests.test_appsync import (
    REPO,
    Github,
    apk_bytes,
    digest,
    make_cfg,
    write_config,
)
from utubot import appsync, forge
from utubot.cli import main
from utubot.config import Config

FORGEJO = "https://forge.example.com"
FORGEJO_API = f"{FORGEJO}/api/v1/repos/{REPO}"
FORGEJO_WEB = f"{FORGEJO}/{REPO}/releases/download"
TOKEN = "placeholder-forge-token"
SHA = "a" * 40


class Forgejo:
    """A fake Forgejo: the release list (same shape as GitHub's), the assets and the commit status."""

    def __init__(self) -> None:
        self.releases: list[dict] = []
        self.files: dict[str, bytes] = {}
        self.requests: list[httpx.Request] = []
        self.status_state = "success"
        self.status_code = 200

    def add_release(
        self, version: str, code: int | None, *, draft: bool = False, prerelease: bool = False
    ) -> None:
        tag = f"utubot-v{version}"
        assets = []
        files_meta = {}
        for abi in ("arm64-v8a", "universal"):
            name = f"u-tubot_{version}_{abi}.apk"
            data = apk_bytes(version, abi, code)
            url = f"{FORGEJO_WEB}/{tag}/{name}"
            self.files[url] = data
            assets.append({"name": name, "browser_download_url": url})
            files_meta[abi] = {"file": name, "sha256": digest(data)}
        meta = {
            "schema": 1,
            "version_name": version,
            "version_code": code,
            "files": files_meta,
            "changelog": ["one"],
        }
        url = f"{FORGEJO_WEB}/{tag}/release.json"
        self.files[url] = json.dumps(meta).encode()
        assets.append({"name": "release.json", "browser_download_url": url})
        self.releases.append(
            {
                "tag_name": tag,
                "draft": draft,
                "prerelease": prerelease,
                "body": "",
                "assets": assets,
            }
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if self.status_code != 200:
            return httpx.Response(self.status_code)
        if url.startswith(f"{FORGEJO_API}/releases?"):
            return httpx.Response(200, json=self.releases)
        if url == f"{FORGEJO_API}/commits/{SHA}/status":
            return httpx.Response(200, json={"state": self.status_state, "total_count": 1})
        if url in self.files:
            return httpx.Response(200, content=self.files[url])
        return httpx.Response(404)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler), follow_redirects=True)


@pytest.fixture
def forgejo(monkeypatch) -> Forgejo:
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    monkeypatch.delenv(forge.FORGE_ENV, raising=False)
    monkeypatch.delenv(forge.FORGE_TOKEN_ENV, raising=False)
    return Forgejo()


def forgejo_cfg(tmp_path: Path) -> Config:
    return make_cfg(tmp_path, forge="forgejo", forgejo_url=FORGEJO)


def test_default_forge_is_github(tmp_path, monkeypatch):
    monkeypatch.delenv(forge.FORGE_ENV, raising=False)
    chosen = forge.resolve_forge(make_cfg(tmp_path))
    assert chosen.name == forge.FORGE_GITHUB
    assert chosen.repos_api == "https://api.github.com/repos"


def test_config_and_env_select_forgejo(tmp_path, monkeypatch):
    monkeypatch.delenv(forge.FORGE_ENV, raising=False)
    assert forge.resolve_forge(forgejo_cfg(tmp_path)).is_forgejo
    monkeypatch.setenv(forge.FORGE_ENV, "github")
    assert not forge.resolve_forge(forgejo_cfg(tmp_path)).is_forgejo
    monkeypatch.setenv(forge.FORGE_ENV, "forgejo")
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    assert forge.resolve_forge(make_cfg(tmp_path)).is_forgejo


def test_unknown_forge_is_refused_plainly(tmp_path, monkeypatch):
    monkeypatch.delenv(forge.FORGE_ENV, raising=False)
    with pytest.raises(appsync.SyncError, match="unknown forge 'gitea'; use github or forgejo"):
        forge.resolve_forge(make_cfg(tmp_path), "gitea")
    monkeypatch.setenv(forge.FORGE_ENV, "bogus")
    with pytest.raises(appsync.SyncError, match="unknown forge 'bogus'"):
        forge.resolve_forge(make_cfg(tmp_path))


def test_forgejo_needs_a_base_url(tmp_path, monkeypatch):
    monkeypatch.delenv(forge.FORGEJO_URL_ENV, raising=False)
    with pytest.raises(appsync.SyncError, match="forgejo_url"):
        forge.resolve_forge(make_cfg(tmp_path), "forgejo")


def test_forgejo_publishes_the_newest_release_and_verifies_every_apk(tmp_path, forgejo):
    forgejo.add_release("0.3.0", 3000)
    forgejo.add_release("0.3.1", 3001)
    forgejo.add_release("0.3.2", 3002, prerelease=True)
    forgejo.add_release("0.3.3", 3003, draft=True)
    result = appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())
    assert result.status == "published"
    assert (result.version_name, result.version_code) == ("0.3.1", 3001)
    app_dir = tmp_path / "app"
    assert (app_dir / "u-tubot_0.3.1_arm64-v8a.apk").read_bytes() == apk_bytes(
        "0.3.1", "arm64-v8a", 3001
    )
    latest = json.loads((app_dir / "latest.json").read_text())
    assert latest["version_code"] == 3001


def test_forgejo_latest_picks_the_highest_version_not_the_first_listed(tmp_path, forgejo):
    forgejo.add_release("0.3.5", 3005)
    forgejo.add_release("0.3.4", 3004)
    result = appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())
    assert result.version_name == "0.3.5"


def test_forgejo_download_hash_mismatch_publishes_nothing(tmp_path, forgejo):
    forgejo.add_release("0.3.1", 3001)
    url = f"{FORGEJO_WEB}/utubot-v0.3.1/u-tubot_0.3.1_universal.apk"
    forgejo.files[url] = forgejo.files[url] + b"x"
    with pytest.raises(appsync.SyncError, match="does not match"):
        appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())
    assert not (tmp_path / "app" / "update.json").exists()


def test_forgejo_asset_urls_must_point_into_its_own_releases(tmp_path, forgejo):
    forgejo.add_release("0.3.1", 3001)
    forgejo.releases[0]["assets"][0]["browser_download_url"] = (
        "https://evil.example.com/u-tubot.apk"
    )
    with pytest.raises(appsync.SyncError, match="unexpected download URL"):
        appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())


def test_forgejo_ci_state_mapping(tmp_path, forgejo):
    client = forgejo.client()
    f = forge.resolve_forge(make_cfg(tmp_path, forge="forgejo", forgejo_url=FORGEJO))
    for state, expected in (
        ("success", forge.CI_SUCCESS),
        ("pending", forge.CI_PENDING),
        ("failure", forge.CI_FAILURE),
        ("error", forge.CI_FAILURE),
    ):
        forgejo.status_state = state
        assert f.commit_ci_state(client, REPO, SHA) == expected


def test_forgejo_ci_check_has_no_check_runs_call(tmp_path, forgejo):
    f = forge.resolve_forge(make_cfg(tmp_path, forge="forgejo", forgejo_url=FORGEJO))
    f.commit_ci_state(forgejo.client(), REPO, SHA)
    assert [r.url.path for r in forgejo.requests] == [f"/api/v1/repos/{REPO}/commits/{SHA}/status"]


def test_forgejo_token_goes_only_to_its_own_host_and_port(tmp_path, forgejo, monkeypatch):
    forgejo.add_release("0.3.1", 3001)
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())
    assert forgejo.requests
    for request in forgejo.requests:
        carries = request.headers.get("authorization") == f"token {TOKEN}"
        assert carries == (request.url.host == "forge.example.com")


def test_github_ci_state_uses_status_and_check_runs(tmp_path):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"state": "success", "total_count": 1})
        return httpx.Response(
            200, json={"check_runs": [{"status": "completed", "conclusion": "failure"}]}
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    f = forge.resolve_forge(make_cfg(tmp_path, forge="github"))
    assert f.commit_ci_state(client, REPO, SHA) == forge.CI_FAILURE
    assert seen == [
        f"/repos/{REPO}/commits/{SHA}/status",
        f"/repos/{REPO}/commits/{SHA}/check-runs",
    ]


def test_github_ci_state_reads_every_check_run_page(tmp_path):
    pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"state": "success", "total_count": 1})
        page = int(request.url.params["page"])
        pages.append(request.url.params["per_page"] + "/" + str(page))
        runs = [{"status": "completed", "conclusion": "success"}] * 100
        if page == 2:
            runs = [{"status": "completed", "conclusion": "success"}] * 30 + [
                {"status": "completed", "conclusion": "failure"}
            ]
        return httpx.Response(200, json={"check_runs": runs, "total_count": 131})

    f = forge.resolve_forge(make_cfg(tmp_path, forge="github"))
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert f.commit_ci_state(client, REPO, SHA) == forge.CI_FAILURE
    assert pages == ["100/1", "100/2"]


def test_github_ci_state_failure_on_run_31_is_seen(tmp_path):
    runs = [{"status": "completed", "conclusion": "success"}] * 30 + [
        {"status": "completed", "conclusion": "failure"}
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"state": "success", "total_count": 1})
        assert request.url.params["per_page"] == "100"
        return httpx.Response(200, json={"check_runs": runs, "total_count": 31})

    f = forge.resolve_forge(make_cfg(tmp_path, forge="github"))
    assert (
        f.commit_ci_state(httpx.Client(transport=httpx.MockTransport(handler)), REPO, SHA)
        == forge.CI_FAILURE
    )


def test_github_ci_state_pending_when_a_check_is_running(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"state": "pending", "total_count": 0})
        return httpx.Response(
            200, json={"check_runs": [{"status": "in_progress", "conclusion": None}]}
        )

    f = forge.resolve_forge(make_cfg(tmp_path, forge="github"))
    assert (
        f.commit_ci_state(httpx.Client(transport=httpx.MockTransport(handler)), REPO, SHA)
        == forge.CI_PENDING
    )


def test_token_never_reaches_a_log_or_an_error_text(tmp_path, forgejo, monkeypatch, caplog):
    forgejo.add_release("0.3.1", 3001)
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    forgejo.status_code = 503
    caplog.set_level(logging.DEBUG)
    with pytest.raises(appsync.TransientError) as caught:
        appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())
    assert TOKEN not in str(caught.value)
    assert TOKEN not in caplog.text


def test_github_token_is_not_logged(tmp_path, monkeypatch, caplog):
    github = Github()
    github.add_release("0.3.1", 3001)
    monkeypatch.setenv("UTUBOT_GITHUB_TOKEN", "placeholder-github-token")
    caplog.set_level(logging.DEBUG)
    appsync.sync_github(make_cfg(tmp_path), REPO, client=github.client())
    assert "placeholder-github-token" not in caplog.text


def test_github_never_reads_the_forge_token(tmp_path, monkeypatch):
    monkeypatch.delenv("UTUBOT_GITHUB_TOKEN", raising=False)
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, "forgejo-only-token")
    assert forge.resolve_forge(make_cfg(tmp_path), "github").token == ""
    monkeypatch.setenv("UTUBOT_GITHUB_TOKEN", "github-token")
    assert forge.resolve_forge(make_cfg(tmp_path), "github").token == "github-token"


def test_forgejo_never_reads_the_github_token(tmp_path, monkeypatch):
    monkeypatch.delenv(forge.FORGE_TOKEN_ENV, raising=False)
    monkeypatch.setenv("UTUBOT_GITHUB_TOKEN", "github-only-token")
    assert forge.resolve_forge(forgejo_cfg(tmp_path)).token == ""


def test_forge_token_repr_is_hidden(tmp_path, monkeypatch):
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    chosen = forge.resolve_forge(forgejo_cfg(tmp_path))
    assert chosen.token == TOKEN
    assert TOKEN not in repr(chosen)
    assert TOKEN not in str(chosen)


def run_cli(tmp_path, monkeypatch, client, *args) -> int:
    monkeypatch.setattr(appsync, "new_client", lambda cfg: client)
    return main(["--config", str(write_config(tmp_path)), "app", *args])


def test_sync_github_alias_forces_github_even_when_forgejo_is_selected(
    tmp_path, monkeypatch, capsys
):
    github = Github()
    github.add_release("0.3.1", 3001)
    monkeypatch.setenv(forge.FORGE_ENV, "forgejo")
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    assert run_cli(tmp_path, monkeypatch, github.client(), "sync-github") == 0
    assert "published 0.3.1 (3001)" in capsys.readouterr().out
    assert any(r.url.host == "api.github.com" for r in github.requests)


def test_sync_release_follows_the_switch_and_the_flag(tmp_path, monkeypatch, capsys):
    forgejo = Forgejo()
    forgejo.add_release("0.3.1", 3001)
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    monkeypatch.delenv(forge.FORGE_ENV, raising=False)
    assert (
        run_cli(tmp_path, monkeypatch, forgejo.client(), "sync-release", "--forge", "forgejo") == 0
    )
    assert "published 0.3.1 (3001)" in capsys.readouterr().out
    assert all(r.url.host == "forge.example.com" for r in forgejo.requests)


def test_sync_release_defaults_to_github(tmp_path, monkeypatch, capsys):
    github = Github()
    github.add_release("0.3.1", 3001)
    monkeypatch.delenv(forge.FORGE_ENV, raising=False)
    assert run_cli(tmp_path, monkeypatch, github.client(), "sync-release") == 0
    assert all(r.url.host in ("api.github.com", "github.com") for r in github.requests)


def test_unknown_forge_flag_is_a_plain_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        appsync,
        "new_client",
        lambda cfg: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))),
    )
    code = main(
        ["--config", str(write_config(tmp_path)), "app", "sync-release", "--forge", "gitea"]
    )
    assert code == 1
    assert "unknown forge 'gitea'" in capsys.readouterr().err


def test_github_calls_never_carry_the_forgejo_token(tmp_path, monkeypatch, capsys):
    github = Github()
    github.add_release("0.3.1", 3001)
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    monkeypatch.setenv(forge.FORGE_ENV, "forgejo")
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    monkeypatch.delenv("UTUBOT_GITHUB_TOKEN", raising=False)
    assert run_cli(tmp_path, monkeypatch, github.client(), "sync-github") == 0
    assert run_cli(tmp_path, monkeypatch, github.client(), "sync-release", "--forge", "github") == 0
    assert github.requests
    for request in github.requests:
        assert TOKEN not in str(request.headers)
        assert "authorization" not in request.headers


def test_v1_updates_github_lookup_never_carries_the_forgejo_token(tmp_path, monkeypatch):
    import asyncio

    from utubot.status import UpdatesStatus

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[])

    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    monkeypatch.setenv(forge.FORGE_ENV, "forgejo")
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    monkeypatch.delenv("UTUBOT_GITHUB_TOKEN", raising=False)
    cfg = make_cfg(tmp_path, forge="forgejo", forgejo_url=FORGEJO)
    status = UpdatesStatus(cfg, transport=httpx.MockTransport(handler))
    asyncio.run(status.github(force=True))
    assert seen
    for request in seen:
        assert request.url.host == "api.github.com"
        assert "authorization" not in request.headers
        assert TOKEN not in str(request.headers)


def test_forgejo_token_never_reaches_a_foreign_asset_host(tmp_path, forgejo, monkeypatch):
    forgejo.add_release("0.3.1", 3001)
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    for asset in forgejo.releases[0]["assets"]:
        asset["browser_download_url"] = asset["browser_download_url"].replace(
            FORGEJO, "https://cdn.example.net"
        )
    for url in list(forgejo.files):
        forgejo.files[url.replace(FORGEJO, "https://cdn.example.net")] = forgejo.files[url]
    with pytest.raises(appsync.SyncError, match="unexpected download URL"):
        appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())
    assert all(TOKEN not in str(r.headers) for r in forgejo.requests)


def test_forgejo_asset_download_carries_the_token_on_its_own_forge_only(tmp_path, monkeypatch):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"apk")

    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    own = forge.resolve_forge(make_cfg(tmp_path), "forgejo")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    own.download_asset(client, f"{FORGEJO_WEB}/utubot-v0.3.1/a.apk", tmp_path / "a.apk", 100)
    own.fetch_asset(client, f"{FORGEJO_WEB}/utubot-v0.3.1/release.json")
    assert [r.headers.get("authorization") for r in seen] == [f"token {TOKEN}"] * 2

    seen.clear()
    other_port = "https://forge.example.com:8443/" + REPO + "/releases/download/utubot-v0.3.1/a.apk"
    other_host = "https://cdn.example.net/" + REPO + "/releases/download/utubot-v0.3.1/a.apk"
    for url in (other_port, other_host):
        own.download_asset(client, url, tmp_path / "b.apk", 100)
    assert [r.headers.get("authorization") for r in seen] == [None, None]


def test_forgejo_asset_token_needs_the_same_scheme(tmp_path, monkeypatch):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"apk")

    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    own = forge.resolve_forge(make_cfg(tmp_path, forge="forgejo", forgejo_url=FORGEJO))
    client = httpx.Client(transport=httpx.MockTransport(handler))
    own.download_asset(
        client,
        "http://forge.example.com:443/" + REPO + "/releases/download/utubot-v0.3.1/a.apk",
        tmp_path / "a.apk",
        100,
    )
    assert seen[0].headers.get("authorization") is None
    assert own.asset_headers("http://forge.example.com:443/x") == {}
    assert own.asset_headers(FORGEJO_WEB + "/x") == {"Authorization": f"token {TOKEN}"}


def test_forgejo_asset_default_port_counts_as_the_same_host(tmp_path, monkeypatch):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"apk")

    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    cfg = make_cfg(tmp_path, forge="forgejo", forgejo_url="https://forge.example.com:443")
    own = forge.resolve_forge(cfg)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    own.download_asset(
        client, f"{FORGEJO}/{REPO}/releases/download/utubot-v0.3.1/a.apk", tmp_path / "a.apk", 100
    )
    assert seen[0].headers.get("authorization") == f"token {TOKEN}"


def test_forgejo_rate_limit_cleared_message_names_forgejo(tmp_path, forgejo, monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(appsync.time, "time", lambda: now)
    forgejo.add_release("0.3.1", 3001)
    cfg = forgejo_cfg(tmp_path)
    limited = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(429, headers={"x-ratelimit-reset": str(now + 300)})
        )
    )
    with pytest.raises(appsync.TransientError):
        appsync.sync_release(cfg, REPO, client=limited)
    monkeypatch.setattr(appsync.time, "time", lambda: now + 301)
    result = appsync.sync_release(cfg, REPO, client=forgejo.client())
    assert result.status == "published"
    assert any("Forgejo rate limit cleared" in line for line in result.lines)
    assert not any("GitHub" in line for line in result.lines)


def test_forgejo_rate_limit_message_names_the_forgejo_token(tmp_path, monkeypatch):
    monkeypatch.delenv(forge.FORGE_TOKEN_ENV, raising=False)
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(429, headers={"x-ratelimit-reset": "0"})
        )
    )
    with pytest.raises(appsync.TransientError) as caught:
        forge.resolve_forge(forgejo_cfg(tmp_path)).request(client, f"{FORGEJO_API}/releases")
    assert str(caught.value) == (
        "Forgejo rate limit reached; set UTUBOT_FORGE_TOKEN to a token for the Forgejo server"
    )


def test_a_token_with_a_newline_is_stripped_and_the_traceback_is_clean(tmp_path, monkeypatch):
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, f"{TOKEN}\n")
    assert forge.resolve_forge(forgejo_cfg(tmp_path)).token == TOKEN

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused {request.headers.get('authorization')}")

    client = httpx.Client(transport=httpx.MockTransport(boom))
    with pytest.raises(appsync.TransientError) as caught:
        forge.resolve_forge(forgejo_cfg(tmp_path)).request(client, f"{FORGEJO_API}/releases")
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__
    assert TOKEN not in str(caught.value)


def test_ci_state_command_prints_the_state_and_sets_the_exit_code(tmp_path, monkeypatch, capsys):
    forgejo = Forgejo()
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    monkeypatch.setenv(forge.FORGE_ENV, "forgejo")
    monkeypatch.delenv(forge.FORGE_TOKEN_ENV, raising=False)
    cases = (("success", 0), ("pending", 2), ("failure", 1), ("error", 1))
    for state, code in cases:
        forgejo.status_state = state
        monkeypatch.setattr(appsync, "new_client", lambda cfg: forgejo.client())
        result = main(
            [
                "--config",
                str(write_config(tmp_path)),
                "app",
                "ci-state",
                "--sha",
                SHA,
                "--forge",
                "forgejo",
                "--repo",
                REPO,
            ]
        )
        assert result == code
        assert capsys.readouterr().out == ("failure\n" if state == "error" else f"{state}\n")


def test_ci_state_command_github_default_and_errors(tmp_path, monkeypatch, capsys):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"state": "success", "total_count": 1})
        return httpx.Response(200, json={"check_runs": []})

    monkeypatch.setattr(
        appsync, "new_client", lambda cfg: httpx.Client(transport=httpx.MockTransport(handler))
    )
    monkeypatch.delenv(forge.FORGE_ENV, raising=False)
    config = ["--config", str(write_config(tmp_path))]
    assert main([*config, "app", "ci-state", "--sha", SHA, "--repo", REPO]) == 0
    assert capsys.readouterr().out == "success\n"
    assert seen and all(r.url.host == "api.github.com" for r in seen)
    assert main([*config, "app", "ci-state", "--sha", "zz", "--repo", REPO]) == 1
    assert main([*config, "app", "ci-state", "--sha", SHA, "--repo", "not a repo"]) == 1
    assert main([*config, "app", "ci-state", "--sha", SHA, "--forge", "gitea"]) == 1
    assert "unknown forge 'gitea'" in capsys.readouterr().err


def test_ci_state_command_exits_75_when_the_forge_is_unreachable(tmp_path, monkeypatch):
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, FORGEJO)
    monkeypatch.delenv(forge.FORGE_TOKEN_ENV, raising=False)

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(
        appsync, "new_client", lambda cfg: httpx.Client(transport=httpx.MockTransport(boom))
    )
    code = main(
        [
            "--config",
            str(write_config(tmp_path)),
            "app",
            "ci-state",
            "--sha",
            SHA,
            "--forge",
            "forgejo",
        ]
    )
    assert code == appsync.EXIT_TEMPFAIL
