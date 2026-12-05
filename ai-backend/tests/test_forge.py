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


def test_forgejo_ci_state_mapping(forgejo):
    client = forgejo.client()
    f = forge.resolve_forge(make_cfg(Path("/tmp"), forge="forgejo", forgejo_url=FORGEJO))
    for state, expected in (
        ("success", forge.CI_SUCCESS),
        ("pending", forge.CI_PENDING),
        ("failure", forge.CI_FAILURE),
        ("error", forge.CI_FAILURE),
    ):
        forgejo.status_state = state
        assert f.commit_ci_state(client, REPO, SHA) == expected


def test_forgejo_ci_check_has_no_check_runs_call(forgejo):
    f = forge.resolve_forge(make_cfg(Path("/tmp"), forge="forgejo", forgejo_url=FORGEJO))
    f.commit_ci_state(forgejo.client(), REPO, SHA)
    assert [r.url.path for r in forgejo.requests] == [f"/api/v1/repos/{REPO}/commits/{SHA}/status"]


def test_forgejo_token_goes_only_to_the_api(tmp_path, forgejo, monkeypatch):
    forgejo.add_release("0.3.1", 3001)
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, TOKEN)
    appsync.sync_release(forgejo_cfg(tmp_path), REPO, client=forgejo.client())
    for request in forgejo.requests:
        carries = request.headers.get("authorization") == f"token {TOKEN}"
        assert carries == (
            request.url.host == "forge.example.com" and "/api/v1/" in request.url.path
        )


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


def test_forge_token_env_is_the_fallback_for_github(tmp_path, monkeypatch):
    monkeypatch.delenv("UTUBOT_GITHUB_TOKEN", raising=False)
    monkeypatch.setenv(forge.FORGE_TOKEN_ENV, "fallback-token")
    assert forge.resolve_forge(make_cfg(tmp_path), "github").token == "fallback-token"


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
