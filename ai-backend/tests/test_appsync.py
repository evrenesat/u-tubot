from __future__ import annotations

import hashlib
import json
import logging
import stat
from pathlib import Path

import httpx
import pytest

from tests import axml
from utubot import appsync, forge, releasenotes
from utubot.apkmanifest import ApkManifest
from utubot.cli import main
from utubot.config import AppConfig, Config, ServerConfig
from utubot.db import Database

FIXTURES = Path(__file__).parent / "fixtures"
SIGNED_APK = (FIXTURES / "signed-v2.apk.bin").read_bytes()
SIGNED_APK_CERT = "cf434ab77f7f706af4224aacf9dd43b9b75eea61cbb09d729c746667c8d8a6b3"
REPO = "example/u-tubot"
PIN = "ab" * 32
OTHER_PIN = "cd" * 32
ABIS = ("arm64-v8a", "armeabi-v7a", "universal")
API_RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
DOWNLOAD_BASE = f"https://github.com/{REPO}/releases/download"


def apk_bytes(
    version: str,
    abi: str,
    code: int | None = None,
    *,
    package: str = appsync.APPLICATION_ID,
    declared_version: str | None = None,
) -> bytes:
    """A small APK whose binary manifest declares the package, versionName and versionCode of the release."""
    return axml.apk(
        package,
        code if code is not None else appsync.derive_version_code(appsync.parse_version(version)),
        declared_version or version,
        extra=f"APK {version} {abi}\n".encode() * 50,
    )


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_cfg(tmp_path: Path, **app) -> Config:
    app_cfg = {
        "github_repo": REPO,
        "signing_cert_sha256": PIN,
        "apksigner_path": str(fake_apksigner(tmp_path)),
        **app,
    }
    return Config(
        server=ServerConfig(
            data_dir=str(tmp_path / "data"),
            app_dir=str(tmp_path / "app"),
            public_base_url="https://utubot.example.com",
        ),
        app=AppConfig(**app_cfg),
    )


def fake_apksigner(tmp_path: Path) -> Path:
    """Prints the certificate in $FAKE_CERT and fails when $FAKE_REJECT is set, like apksigner verify --print-certs."""
    path = tmp_path / "fake-apksigner"
    if not path.exists():
        tmp_path.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "#!/bin/sh\n"
            'if [ -n "$FAKE_REJECT" ]; then echo "DOES NOT VERIFY" >&2; exit 1; fi\n'
            'echo "Signer #1 certificate DN: CN=test"\n'
            'echo "Signer #1 certificate SHA-256 digest: ${FAKE_CERT:-' + PIN + '}"\n'
        )
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class Github:
    """A mocked GitHub: the release list, the release assets and a log of every request."""

    def __init__(self) -> None:
        self.releases: list[dict] = []
        self.latest_release: dict | None = None
        self.tag_releases: dict[str, dict] = {}
        self.files: dict[str, bytes] = {}
        self.requests: list[httpx.Request] = []
        self.status: int | None = None
        self.headers: dict[str, str] = {}
        self.api_headers: dict[str, str] = {}
        self.api_statuses: list[int] = []

    def add_release(
        self,
        version: str,
        code: int | None,
        *,
        abis=ABIS,
        manifest: bool = True,
        sums: bool = False,
        draft: bool = False,
        prerelease: bool = False,
        body: str = "",
        tamper: str | None = None,
        apk_data: bytes | None = None,
        apk_kwargs: dict | None = None,
    ) -> None:
        tag = f"utubot-v{version}"
        assets = []
        apks = {
            abi: apk_data or apk_bytes(version, abi, code, **(apk_kwargs or {})) for abi in abis
        }
        files_meta = {}
        for abi, data in apks.items():
            name = f"u-tubot_{version}_{abi}.apk"
            served = data + b"x" if tamper == abi else data
            self.files[f"{DOWNLOAD_BASE}/{tag}/{name}"] = served
            assets.append(self.asset(tag, name))
            files_meta[abi] = {"file": name, "sha256": digest(data), "size": len(data)}
        if manifest:
            meta = {
                "schema": 1,
                "tag": tag,
                "version_name": version,
                "version_code": code,
                "abis": list(abis),
                "files": files_meta,
                "changelog": ["first", "second"],
            }
            self.files[f"{DOWNLOAD_BASE}/{tag}/release.json"] = json.dumps(meta).encode()
            assets.append(self.asset(tag, "release.json"))
        if sums:
            text = "".join(f"{m['sha256']}  {m['file']}\n" for m in files_meta.values())
            self.files[f"{DOWNLOAD_BASE}/{tag}/SHA256SUMS"] = text.encode()
            assets.append(self.asset(tag, "SHA256SUMS"))
        self.releases.append(
            {
                "tag_name": tag,
                "draft": draft,
                "prerelease": prerelease,
                "body": body,
                "assets": assets,
            }
        )

    @staticmethod
    def asset(tag: str, name: str) -> dict:
        return {"name": name, "browser_download_url": f"{DOWNLOAD_BASE}/{tag}/{name}"}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status:
            return httpx.Response(self.status, headers=self.headers)
        url = str(request.url)
        if url == API_RELEASES:
            body = json.dumps(self.releases).encode()
            etag = f'"{hashlib.sha256(body).hexdigest()}"'
            headers = {"etag": etag, **self.api_headers}
            status = 304 if request.headers.get("if-none-match") == etag else 200
            self.api_statuses.append(status)
            if status == 304:
                return httpx.Response(304, headers=headers)
            return httpx.Response(200, content=body, headers=headers)
        if url == f"https://api.github.com/repos/{REPO}/releases/latest":
            if self.latest_release is None:
                return httpx.Response(404)
            return httpx.Response(200, content=json.dumps(self.latest_release).encode())
        if url.startswith(f"https://api.github.com/repos/{REPO}/releases/tags/"):
            tag = url.rsplit("/", 1)[-1]
            if tag in self.tag_releases:
                return httpx.Response(200, content=json.dumps(self.tag_releases[tag]).encode())
            return httpx.Response(404)
        if url in self.files:
            return httpx.Response(200, content=self.files[url])
        return httpx.Response(404)

    def api_calls(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.host == "api.github.com"]

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler), follow_redirects=True)

    def downloads(self) -> list[str]:
        return [str(r.url) for r in self.requests if r.url.host == "github.com"]


@pytest.fixture
def github() -> Github:
    return Github()


def sync(cfg: Config, github: Github, **kwargs):
    return appsync.sync_github(cfg, REPO, client=github.client(), **kwargs)


def test_publishes_the_newest_release_and_verifies_every_apk(tmp_path, github):
    github.add_release("0.3.0", 3000)
    github.add_release("0.3.1", 3001)
    github.add_release("0.2.9", 2009)
    cfg = make_cfg(tmp_path)
    result = sync(cfg, github)
    assert result.status == "published"
    assert (result.version_name, result.version_code) == ("0.3.1", 3001)
    app_dir = tmp_path / "app"
    for abi in ABIS:
        assert (app_dir / f"u-tubot_0.3.1_{abi}.apk").read_bytes() == apk_bytes("0.3.1", abi, 3001)
    latest = json.loads((app_dir / "latest.json").read_text())
    assert latest["version_code"] == 3001
    assert latest["changelog"] == ["first", "second"]
    update = json.loads((app_dir / "update.json").read_text())
    assert update["0.3.1"]["versionCode"] == 3001
    assert update["package"]["downloadUrlList_arm64-v8a"] == [
        "https://utubot.example.com/app/u-tubot_0.3.1_arm64-v8a.apk"
    ]
    assert not [p for p in app_dir.iterdir() if p.name.startswith(".sync-")]


def test_second_run_is_a_no_op_without_downloading(tmp_path, github):
    github.add_release("0.3.1", 3001)
    cfg = make_cfg(tmp_path)
    sync(cfg, github)
    first_downloads = len(github.downloads())
    result = sync(cfg, github)
    assert result.status == "up-to-date"
    assert len(github.downloads()) == first_downloads + 1  # only release.json is fetched again


def test_release_list_is_conditional_and_304_reuses_the_cached_list(tmp_path, github):
    github.add_release("0.3.1", 3001)
    cfg = make_cfg(tmp_path)
    sync(cfg, github)
    state = json.loads((tmp_path / "app" / appsync.SYNC_STATE_FILE).read_text())
    assert state["etag"]
    result = sync(cfg, github)
    assert result.status == "up-to-date"
    assert github.api_statuses == [200, 304]
    list_calls = [r for r in github.api_calls() if r.url == API_RELEASES]
    assert list_calls[1].headers["if-none-match"] == state["etag"]


def test_rate_limit_reset_is_remembered_and_later_runs_skip_github(tmp_path, github, monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(appsync.time, "time", lambda: now)
    github.status = 403
    github.headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 300)}
    cfg = make_cfg(tmp_path)
    with pytest.raises(appsync.TransientError) as first:
        sync(cfg, github)
    assert first.value.notice
    assert len(github.requests) == 1
    with pytest.raises(appsync.TransientError) as second:
        sync(cfg, github)
    assert not second.value.notice
    assert "not asking again" in str(second.value)
    assert len(github.requests) == 1

    monkeypatch.setattr(appsync.time, "time", lambda: now + 301)
    github.status = None
    github.headers = {}
    github.add_release("0.3.1", 3001)
    result = sync(cfg, github)
    assert result.status == "published"
    assert any("rate limit cleared" in line for line in result.lines)


def test_a_token_ignores_the_anonymous_backoff(tmp_path, github, monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(appsync.time, "time", lambda: now)
    github.status = 403
    github.headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 300)}
    cfg = make_cfg(tmp_path)
    with pytest.raises(appsync.TransientError):
        sync(cfg, github)
    github.status = None
    github.headers = {}
    github.add_release("0.3.1", 3001)
    monkeypatch.setenv(cfg.app.github_token_env, "token-value")
    assert sync(cfg, github).status == "published"


def test_exhausted_quota_on_a_successful_response_is_remembered(tmp_path, github, monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(appsync.time, "time", lambda: now)
    github.add_release("0.3.1", 3001)
    github.api_headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 300)}
    cfg = make_cfg(tmp_path)
    assert sync(cfg, github).status == "published"
    requests = len(github.requests)
    with pytest.raises(appsync.TransientError) as exc:
        sync(cfg, github)
    assert not exc.value.notice
    assert len(github.requests) == requests


def test_cli_warns_once_per_rate_limit_state(tmp_path, github, monkeypatch, capsys):
    now = 1_700_000_000
    monkeypatch.setattr(appsync.time, "time", lambda: now)
    github.status = 403
    github.headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 300)}
    assert run_cli(tmp_path, github, monkeypatch) == appsync.EXIT_TEMPFAIL
    assert "rate limit" in capsys.readouterr().err
    assert run_cli(tmp_path, github, monkeypatch) == appsync.EXIT_TEMPFAIL
    assert "rate limit" not in capsys.readouterr().err


def test_older_or_equal_release_does_not_replace_the_channel(tmp_path, github):
    github.add_release("0.3.1", 3001)
    cfg = make_cfg(tmp_path)
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "latest.json").write_text(
        json.dumps({"version_name": "0.4.0", "version_code": 4000})
    )
    assert sync(cfg, github).status == "up-to-date"
    assert not any(app_dir.glob("*.apk"))


def test_version_code_decides_not_the_date_or_list_order(tmp_path, github):
    github.add_release("0.3.0", 3000)
    github.add_release("0.10.0", 10000)
    github.add_release("0.9.0", 9000)
    assert sync(make_cfg(tmp_path), github).version_name == "0.10.0"


def test_drafts_and_prereleases_are_skipped_unless_asked(tmp_path, github):
    github.add_release("0.3.0", 3000)
    github.add_release("0.3.1", 3001, draft=True)
    github.add_release("0.3.2", 3002, prerelease=True)
    assert sync(make_cfg(tmp_path), github).version_name == "0.3.0"
    assert sync(make_cfg(tmp_path / "pre"), github, include_prerelease=True).version_name == "0.3.2"


def test_no_matching_release(tmp_path, github):
    github.releases.append({"tag_name": "v1.0", "assets": []})
    assert sync(make_cfg(tmp_path), github).status == "no-release"


def test_sha256_mismatch_publishes_nothing(tmp_path, github):
    github.add_release("0.3.1", 3001, tamper="armeabi-v7a")
    cfg = make_cfg(tmp_path)
    with pytest.raises(appsync.SyncError, match="does not match"):
        sync(cfg, github)
    assert not (tmp_path / "app" / "update.json").exists()
    assert not any((tmp_path / "app").glob("*.apk"))


def test_certificate_must_match_the_pin(tmp_path, github, monkeypatch):
    github.add_release("0.3.1", 3001)
    monkeypatch.setenv("FAKE_CERT", OTHER_PIN)
    with pytest.raises(appsync.SyncError, match="not the pinned"):
        sync(make_cfg(tmp_path), github)
    assert not (tmp_path / "app" / "update.json").exists()


def test_apksigner_rejection_publishes_nothing(tmp_path, github, monkeypatch):
    github.add_release("0.3.1", 3001)
    monkeypatch.setenv("FAKE_REJECT", "1")
    with pytest.raises(appsync.SyncError, match="DOES NOT VERIFY"):
        sync(make_cfg(tmp_path), github)
    assert not (tmp_path / "app" / "update.json").exists()


def test_configured_but_missing_apksigner_refuses_instead_of_weakening_the_check(tmp_path, github):
    github.add_release("0.3.1", 3001)
    cfg = make_cfg(tmp_path, apksigner_path=str(tmp_path / "nowhere" / "apksigner"))
    with pytest.raises(appsync.SyncError, match="apksigner_path"):
        sync(cfg, github)
    assert not (tmp_path / "app").exists()


@pytest.fixture(autouse=False)
def fixture_manifest(monkeypatch):
    """The signed fixture APK declares another package and no version; make it look like release 0.3.1."""
    monkeypatch.setattr(
        appsync.apkmanifest,
        "read_apk_manifest",
        lambda apk: ApkManifest(appsync.APPLICATION_ID, 3001, "0.3.1"),
    )


def builtin_cfg(tmp_path: Path, **app) -> Config:
    return make_cfg(
        tmp_path, **{"apksigner_path": "", "signing_cert_sha256": SIGNED_APK_CERT, **app}
    )


def test_builtin_verifier_publishes_a_correctly_signed_apk(tmp_path, github, fixture_manifest):
    github.add_release("0.3.1", 3001, apk_data=SIGNED_APK)
    result = sync(builtin_cfg(tmp_path), github)
    assert result.status == "published"
    assert (tmp_path / "app" / "u-tubot_0.3.1_arm64-v8a.apk").read_bytes() == SIGNED_APK


def test_builtin_verifier_refuses_another_certificate(tmp_path, github, fixture_manifest):
    github.add_release("0.3.1", 3001, apk_data=SIGNED_APK)
    with pytest.raises(appsync.SyncError, match="not the pinned"):
        sync(builtin_cfg(tmp_path, signing_cert_sha256=OTHER_PIN), github)
    assert not (tmp_path / "app" / "update.json").exists()


def test_builtin_verifier_refuses_an_apk_changed_after_signing(tmp_path, github, fixture_manifest):
    changed = bytearray(SIGNED_APK)
    changed[0] ^= 0xFF
    github.add_release("0.3.1", 3001, apk_data=bytes(changed))
    with pytest.raises(appsync.SyncError, match="changed after signing"):
        sync(builtin_cfg(tmp_path), github)
    assert not any((tmp_path / "app").glob("*.apk"))


def test_builtin_verifier_refuses_an_unsigned_apk(tmp_path, github):
    github.add_release("0.3.1", 3001)
    with pytest.raises(appsync.SyncError, match="failed signature verification"):
        sync(builtin_cfg(tmp_path), github)


def test_a_pin_is_required_to_publish(tmp_path, github):
    github.add_release("0.3.1", 3001)
    with pytest.raises(appsync.SyncError, match="signing_cert_sha256"):
        sync(make_cfg(tmp_path, signing_cert_sha256=""), github)


def test_pin_accepts_colons_and_upper_case(tmp_path, github):
    github.add_release("0.3.1", 3001)
    pin = ":".join(PIN[i : i + 2] for i in range(0, len(PIN), 2)).upper()
    assert sync(make_cfg(tmp_path, signing_cert_sha256=pin), github).status == "published"


def test_malformed_pin_is_refused(tmp_path, github):
    github.add_release("0.3.1", 3001)
    with pytest.raises(appsync.SyncError, match="64 hex"):
        sync(make_cfg(tmp_path, signing_cert_sha256="12345"), github)


def test_dry_run_downloads_no_apk_and_writes_nothing(tmp_path, github):
    github.add_release("0.3.1", 3001)
    result = sync(make_cfg(tmp_path), github, dry_run=True)
    assert result.status == "would-publish"
    assert github.downloads() == [f"{DOWNLOAD_BASE}/utubot-v0.3.1/release.json"]
    assert not (tmp_path / "app").exists()


def test_dry_run_warns_about_missing_pin_and_apksigner(tmp_path, github):
    github.add_release("0.3.1", 3001)
    cfg = make_cfg(tmp_path, signing_cert_sha256="", apksigner_path=str(tmp_path / "missing"))
    lines = sync(cfg, github, dry_run=True).lines
    assert any("signing_cert_sha256 is not set" in line for line in lines)
    assert any("not an executable" in line for line in lines)


def test_dry_run_names_the_signature_check(tmp_path, github):
    github.add_release("0.3.1", 3001)
    assert any(
        "built-in" in line for line in sync(builtin_cfg(tmp_path), github, dry_run=True).lines
    )
    assert any(
        "fake-apksigner" in line for line in sync(make_cfg(tmp_path), github, dry_run=True).lines
    )


def test_release_without_manifest_falls_back_to_checksums_and_file_names(tmp_path, github):
    github.add_release(
        "0.2.2",
        None,
        abis=("arm64-v8a", "x86"),
        manifest=False,
        sums=True,
        body="- fix one\n  continued\n- fix two",
    )
    cfg = make_cfg(tmp_path)
    result = sync(cfg, github)
    assert result.status == "published"
    assert result.version_code == 2002
    latest = json.loads((tmp_path / "app" / "latest.json").read_text())
    assert sorted(latest["files"]) == ["arm64-v8a", "x86"]
    assert latest["changelog"] == ["fix one continued", "fix two"]
    assert sync(cfg, github).status == "up-to-date"


def test_fallback_compares_version_names_with_the_channel(tmp_path, github):
    github.add_release("0.2.2", None, manifest=False, sums=True)
    cfg = make_cfg(tmp_path)
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "latest.json").write_text(json.dumps({"version_name": "0.2.2", "version_code": 4}))
    assert sync(cfg, github).status == "up-to-date"


def test_fallback_needs_a_checksum_for_every_apk(tmp_path, github):
    github.add_release("0.2.2", None, manifest=False, sums=True)
    sums_url = f"{DOWNLOAD_BASE}/utubot-v0.2.2/SHA256SUMS"
    github.files[sums_url] = github.files[sums_url].splitlines(keepends=True)[0]
    with pytest.raises(appsync.SyncError, match="SHA-256"):
        sync(make_cfg(tmp_path), github)


def test_manifest_asset_name_and_url_are_validated(tmp_path, github):
    github.add_release("0.3.1", 3001)
    meta_url = f"{DOWNLOAD_BASE}/utubot-v0.3.1/release.json"
    meta = json.loads(github.files[meta_url])
    meta["files"]["arm64-v8a"]["file"] = "../evil.apk"
    github.files[meta_url] = json.dumps(meta).encode()
    with pytest.raises(appsync.SyncError):
        sync(make_cfg(tmp_path), github)

    other = Github()
    other.add_release("0.3.1", 3001)
    other.releases[0]["assets"][0]["browser_download_url"] = "https://evil.example.com/x.apk"
    with pytest.raises(appsync.SyncError, match="unexpected download URL"):
        sync(make_cfg(tmp_path / "other"), other)


def foreign_host_github(version: str = "0.3.1", code: int = 3001) -> Github:
    other = Github()
    other.add_release(version, code)
    meta_url = f"{DOWNLOAD_BASE}/utubot-v{version}/release.json"
    meta = json.loads(other.files[meta_url])
    meta["files"]["arm64-v8a"]["file"] = f"u-tubot_{version}_arm64-v8a.apk"
    other.releases[0]["assets"][0]["browser_download_url"] = "https://evil.example.com/x.apk"
    return other


def test_a_foreign_apk_host_refuses_a_dry_run(tmp_path):
    other = foreign_host_github()
    with pytest.raises(appsync.SyncError, match="unexpected download URL"):
        sync(make_cfg(tmp_path), other, dry_run=True)
    assert not [d for d in other.downloads() if d.endswith(".apk")]


def test_a_foreign_apk_host_refuses_a_release_not_newer_than_the_channel(tmp_path):
    github = Github()
    github.add_release("0.3.1", 3001)
    assert sync(make_cfg(tmp_path), github).status == "published"
    other = foreign_host_github()
    with pytest.raises(appsync.SyncError, match="unexpected download URL"):
        sync(make_cfg(tmp_path), other)
    assert json.loads((tmp_path / "app" / "latest.json").read_text())["version_code"] == 3001


def test_a_foreign_apk_host_refuses_a_real_run_and_writes_no_changelog_row(tmp_path):
    cfg = make_cfg(tmp_path)
    with pytest.raises(appsync.SyncError, match="unexpected download URL"):
        sync(cfg, foreign_host_github())
    assert not (tmp_path / "app" / "latest.json").exists()
    db = Database(cfg.db_path)
    try:
        rows = db.all(
            "SELECT version FROM changelog WHERE kind = 'app' AND version = ?", ("0.3.1",)
        )
    finally:
        db.close()
    assert rows == []


def test_manifest_must_agree_with_the_tag(tmp_path, github):
    github.add_release("0.3.1", 3001)
    meta_url = f"{DOWNLOAD_BASE}/utubot-v0.3.1/release.json"
    meta = json.loads(github.files[meta_url])
    meta["version_name"] = "0.3.2"
    github.files[meta_url] = json.dumps(meta).encode()
    with pytest.raises(appsync.SyncError, match="tag is"):
        sync(make_cfg(tmp_path), github)


class _StubForge:
    def asset_url(self, repo: str, tag: str, asset: dict) -> str:
        return f"https://forge.example.com/{repo}/{tag}/{asset['name']}"


_ABSENT = object()


def manifest_info(changelog, sources=_ABSENT, version: str = "0.3.1", code: int = 3001):
    name = f"u-tubot_{version}_arm64-v8a.apk"
    data: dict = {
        "schema": 1,
        "version_name": version,
        "version_code": code,
        "files": {"arm64-v8a": {"file": name, "sha256": PIN}},
        "changelog": changelog,
    }
    if sources is not _ABSENT:
        data["changelog_sources"] = sources
    assets = {name: {"name": name}}
    return appsync._manifest_info(
        _StubForge(), REPO, data, f"utubot-v{version}", appsync.parse_version(version), assets
    )


def test_manifest_changelog_sources_are_read_and_cut_with_the_lines():
    lines = [f"New: line {n}" for n in range(1, 26)]
    sources = [
        {"pr": n, "task": f"UTB-{n}", "pr_url": f"https://forge.example.com/o/r/pulls/{n}"}
        for n in range(1, 26)
    ]
    info = manifest_info(lines, sources)
    assert len(info.changelog) == appsync.MAX_CHANGELOG_LINES
    assert len(info.changelog_sources) == appsync.MAX_CHANGELOG_LINES
    assert info.changelog_sources[0] == {
        "pr": 1,
        "task": "UTB-1",
        "pr_url": "https://forge.example.com/o/r/pulls/1",
    }
    assert info.changelog_sources[-1]["pr"] == appsync.MAX_CHANGELOG_LINES


def test_a_manifest_without_changelog_sources_behaves_as_before():
    info = manifest_info(["first", "second"])
    assert info.changelog == ["first", "second"]
    assert info.changelog_sources is None


def test_a_sources_list_that_does_not_fit_is_dropped_and_logged(caplog):
    with caplog.at_level(logging.INFO, logger="utubot.appsync"):
        info = manifest_info(["first", "second"], [{"pr": 1}, {"pr": 2}, {"pr": 3}])
    assert info.changelog == ["first", "second"]
    assert info.changelog_sources is None
    assert "changelog_sources ignored" in caplog.text
    with caplog.at_level(logging.INFO, logger="utubot.appsync"):
        assert manifest_info(["first"], "nope").changelog_sources is None
        assert manifest_info(["first"], [5]).changelog_sources is None
    assert caplog.text.count("changelog_sources ignored") == 3


def test_a_bad_pr_url_or_task_key_is_dropped_but_the_line_stays():
    sources = [
        {"pr": 7, "pr_url": "javascript:alert(1)", "task": "bad key", "extra": "x"},
        {"pr": True, "task": "UTB-1261", "pr_url": "https://forge.example.com/o/r/pulls/8"},
    ]
    info = manifest_info(["New: one", "Fixed: two"], sources)
    assert info.changelog == ["New: one", "Fixed: two"]
    assert info.changelog_sources == [
        {"pr": 7, "task": None, "pr_url": None},
        {"pr": None, "task": "UTB-1261", "pr_url": "https://forge.example.com/o/r/pulls/8"},
    ]
    assert appsync._source_item({"pr_url": "http://forge.example.com/pulls/1"})["pr_url"] is None
    assert (
        appsync._source_item({"pr_url": "https://forge.example.com/" + "x" * 300})["pr_url"] is None
    )
    assert appsync._source_item({"task": "UTB-" + "1" * 25})["task"] is None


def test_the_task_key_rule_is_the_release_notes_own():
    # One rule at the release and at the server: a key the release parses (a digit in its prefix, "AB1-2")
    # is kept, never nulled by the server's check.
    assert appsync.TASK_KEY_RE is releasenotes.TASK_KEY_RE
    assert appsync._source_item({"task": "AB1-2"})["task"] == "AB1-2"
    assert appsync._source_item({"task": "ab-1"})["task"] is None
    assert appsync._source_item({"task": "AB1-2 "})["task"] is None


def test_the_source_parsing_never_raises():
    assert appsync._line_sources(None, 2) is None
    assert appsync._line_sources([], 0) == []
    assert appsync._line_sources([{"pr": 1}, None], 2) is None
    info = manifest_info(["New: one"], [{"pr": 1, "pr_url": "://broken"}])
    assert info.changelog_sources == [{"pr": 1, "task": None, "pr_url": None}]


def test_download_size_cap(tmp_path, github):
    github.add_release("0.3.1", 3001)
    with pytest.raises(appsync.SyncError, match="larger than"):
        sync(make_cfg(tmp_path, sync_max_apk_bytes=10), github)


def test_network_and_rate_limit_errors_are_transient(tmp_path, github):
    github.add_release("0.3.1", 3001)
    github.status = 503
    with pytest.raises(appsync.TransientError):
        sync(make_cfg(tmp_path), github)
    github.status = 403
    github.headers = {"x-ratelimit-remaining": "0"}
    with pytest.raises(appsync.TransientError, match="rate limit"):
        sync(make_cfg(tmp_path), github)

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    client = httpx.Client(transport=httpx.MockTransport(boom))
    with pytest.raises(appsync.TransientError):
        appsync.sync_github(make_cfg(tmp_path), REPO, client=client)


def test_missing_repository_is_a_hard_error(tmp_path, github):
    github.status = 404
    with pytest.raises(appsync.SyncError) as caught:
        sync(make_cfg(tmp_path), github)
    assert not isinstance(caught.value, appsync.TransientError)


def test_token_goes_only_to_the_api(tmp_path, github, monkeypatch):
    github.add_release("0.3.1", 3001)
    monkeypatch.setenv("UTUBOT_GITHUB_TOKEN", "secret-token")
    sync(make_cfg(tmp_path), github)
    for request in github.requests:
        has_token = request.headers.get("authorization") == "Bearer secret-token"
        assert has_token == (request.url.host == "api.github.com")


def test_prune_keeps_the_newest_versions_and_only_apk_files(tmp_path, github):
    cfg = make_cfg(tmp_path, keep_versions=2)
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    for version in ("0.2.0", "0.2.1", "0.2.2"):
        (app_dir / f"u-tubot_{version}_arm64-v8a.apk").write_bytes(b"old")
    (app_dir / "notes.txt").write_text("keep me")
    (app_dir / "u-tubot_custom.apk").write_bytes(b"not a release name")
    github.add_release("0.3.0", 3000)
    result = sync(cfg, github)
    assert "u-tubot_0.2.0_arm64-v8a.apk" in " ".join(result.lines)
    names = {p.name for p in app_dir.iterdir()}
    assert "u-tubot_0.2.0_arm64-v8a.apk" not in names
    assert "u-tubot_0.2.1_arm64-v8a.apk" not in names
    assert {"u-tubot_0.2.2_arm64-v8a.apk", "notes.txt", "u-tubot_custom.apk"} <= names
    assert "u-tubot_0.3.0_universal.apk" in names


def test_keep_zero_prunes_nothing(tmp_path, github):
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "u-tubot_0.1.0_universal.apk").write_bytes(b"old")
    github.add_release("0.3.0", 3000)
    sync(make_cfg(tmp_path), github)
    assert (app_dir / "u-tubot_0.1.0_universal.apk").exists()


def test_repository_name_is_validated(tmp_path, github):
    with pytest.raises(appsync.SyncError, match="OWNER/NAME"):
        appsync.sync_github(make_cfg(tmp_path), "not a repo", client=github.client())


def write_config(tmp_path: Path, extra: str = "") -> Path:
    path = tmp_path / "c.toml"
    path.write_text(
        f'[server]\ndata_dir="{tmp_path}/d"\napp_dir="{tmp_path}/app"\n'
        'public_base_url="https://utubot.example.com"\n'
        f'[app]\ngithub_repo="{REPO}"\nsigning_cert_sha256="{PIN}"\n'
        f'apksigner_path="{fake_apksigner(tmp_path)}"\n{extra}'
    )
    return path


def run_cli(tmp_path, github, monkeypatch, *args) -> int:
    monkeypatch.setattr(appsync, "new_client", lambda cfg: github.client())
    return main(["--config", str(write_config(tmp_path)), "app", "sync-github", *args])


def test_cli_publishes_and_reports(tmp_path, github, monkeypatch, capsys):
    github.add_release("0.3.1", 3001)
    assert run_cli(tmp_path, github, monkeypatch) == 0
    assert "published 0.3.1 (3001)" in capsys.readouterr().out
    assert (tmp_path / "app" / "update.json").exists()
    assert run_cli(tmp_path, github, monkeypatch) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_cli_dry_run(tmp_path, github, monkeypatch, capsys):
    github.add_release("0.3.1", 3001)
    assert run_cli(tmp_path, github, monkeypatch, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "dry run:" in out and "would download" in out
    assert not (tmp_path / "app").exists()


def test_cli_exit_codes(tmp_path, github, monkeypatch, capsys):
    github.add_release("0.3.1", 3001, tamper="universal")
    assert run_cli(tmp_path, github, monkeypatch) == 1
    assert "does not match" in capsys.readouterr().err
    github.status = 503
    assert run_cli(tmp_path, github, monkeypatch) == appsync.EXIT_TEMPFAIL


def test_cli_needs_a_repository(tmp_path, capsys):
    path = tmp_path / "c.toml"
    path.write_text('[server]\ndata_dir="d"\n')
    assert main(["--config", str(path), "app", "sync-github"]) == 1
    assert "github_repo" in capsys.readouterr().err


def test_refuses_an_apk_of_another_package(tmp_path, github):
    github.add_release("0.3.1", 3001, apk_kwargs={"package": "com.example.other"})
    with pytest.raises(appsync.SyncError, match="not 'dev.utubot.tv'"):
        sync(make_cfg(tmp_path), github)
    assert not any((tmp_path / "app").glob("*.apk"))


def test_refuses_an_apk_whose_version_name_differs_from_the_release(tmp_path, github):
    github.add_release("0.3.1", 3001, apk_kwargs={"declared_version": "0.2.0"})
    with pytest.raises(appsync.SyncError, match="declares versionName '0.2.0'"):
        sync(make_cfg(tmp_path), github)
    assert not (tmp_path / "app" / "update.json").exists()


def test_refuses_an_apk_whose_version_code_differs_from_release_json(tmp_path, github):
    github.add_release("0.3.1", 3001)
    manifest_url = f"{DOWNLOAD_BASE}/utubot-v0.3.1/release.json"
    meta = json.loads(github.files[manifest_url])
    meta["version_code"] = 9999
    github.files[manifest_url] = json.dumps(meta).encode()
    with pytest.raises(
        appsync.SyncError, match="declares versionCode 3001 but release.json says 9999"
    ):
        sync(make_cfg(tmp_path), github)


def test_a_release_without_release_json_skips_the_version_code_comparison(tmp_path, github):
    github.add_release("0.3.1", None, manifest=False, sums=True)
    assert sync(make_cfg(tmp_path), github).status == "published"


def test_refuses_an_apk_without_a_readable_manifest(tmp_path, github):
    github.add_release("0.3.1", 3001, apk_data=b"not a zip file at all")
    with pytest.raises(appsync.SyncError, match="AndroidManifest.xml"):
        sync(make_cfg(tmp_path), github)


def test_lagging_list_is_corrected_by_the_direct_lookups(tmp_path, github):
    # Only the older release is in the list; the newest is only reachable through /releases/latest and the
    # tag lookups. The sync must pick the newest and report that the list lagged.
    github.add_release("0.3.0", 3000)
    github.add_release("0.3.1", 3001)
    # The list lags: hide the newest release from it (it stays only in the direct endpoints).
    hidden = github.releases[1]
    github.releases = [github.releases[0]]
    github.latest_release = hidden
    github.tag_releases["utubot-v0.3.1"] = hidden
    result = sync(make_cfg(tmp_path), github)
    assert result.status == "published"
    assert (result.version_name, result.version_code) == ("0.3.1", 3001)
    assert any("not in the list" in line for line in result.lines)


def test_direct_lookups_are_used_when_the_list_is_empty(tmp_path, github):
    # No releases at all in the list, but the latest endpoint knows one.
    github.add_release("0.3.1", 3001)
    # The list lags: empty it (the release object and its files stay in the direct endpoints).
    hidden = github.releases[0]
    github.releases = []
    github.latest_release = hidden
    result = sync(make_cfg(tmp_path), github)
    assert result.status == "published"
    assert result.version_name == "0.3.1"


def test_prune_keeps_the_versions_each_paired_tv_runs(tmp_path, github, monkeypatch):
    # A paired TV still runs 0.2.0; it must not be pruned even though it is older than the newest `keep`.
    cfg = make_cfg(tmp_path, keep_versions=1)
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    for version in ("0.2.0", "0.2.1", "0.2.2"):
        (app_dir / f"u-tubot_{version}_arm64-v8a.apk").write_bytes(b"old")
    # Record that a paired TV runs 0.2.0 in the device_reports table.
    from utubot.db import Database

    db = Database(cfg.db_path)
    db.execute(
        "INSERT INTO device_reports(user, device_id, device_name, received_at, app_version, size, body) "
        "VALUES(?,?,?,?,?,?,?)",
        ["owner", "dev1", "Den TV", 1700000000.0, "0.2.0", 0, b""],
    )
    db.close()
    github.add_release("0.3.0", 3000)
    result = sync(cfg, github)
    assert "u-tubot_0.2.1_arm64-v8a.apk" in " ".join(result.lines)
    assert "u-tubot_0.2.2_arm64-v8a.apk" in " ".join(result.lines)
    names = {p.name for p in app_dir.iterdir()}
    assert "u-tubot_0.2.0_arm64-v8a.apk" in names  # kept: a paired TV runs it
    assert "u-tubot_0.2.1_arm64-v8a.apk" not in names
    assert "u-tubot_0.2.2_arm64-v8a.apk" not in names


def test_prune_keeps_the_newest_report_of_each_paired_tv(tmp_path, github, monkeypatch):
    # A paired TV's older report must not keep an old APK alive: only the version each device runs now counts.
    cfg = make_cfg(tmp_path, keep_versions=1)
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    for version in ("0.1.0", "0.2.0", "0.2.1", "0.2.2"):
        (app_dir / f"u-tubot_{version}_arm64-v8a.apk").write_bytes(b"old")
    from utubot.db import Database

    db = Database(cfg.db_path)
    db.execute(
        "INSERT INTO device_reports(user, device_id, device_name, received_at, app_version, size, body) "
        "VALUES(?,?,?,?,?,?,?)",
        ["owner", "dev1", "Den TV", 1700000000.0, "0.2.0", 0, b""],
    )
    db.execute(
        "INSERT INTO device_reports(user, device_id, device_name, received_at, app_version, size, body) "
        "VALUES(?,?,?,?,?,?,?)",
        ["owner", "dev1", "Den TV", 1700000100.0, "0.2.1", 0, b""],
    )
    db.execute(
        "INSERT INTO device_reports(user, device_id, device_name, received_at, app_version, size, body) "
        "VALUES(?,?,?,?,?,?,?)",
        ["owner", "dev2", "Buero TV", 1600000000.0, "0.1.0", 0, b""],
    )
    db.close()
    github.add_release("0.3.0", 3000)
    sync(cfg, github)
    names = {p.name for p in app_dir.iterdir()}
    assert "u-tubot_0.1.0_arm64-v8a.apk" in names  # kept: dev2 runs it now
    assert "u-tubot_0.2.1_arm64-v8a.apk" in names  # kept: dev1 runs it now
    assert "u-tubot_0.2.0_arm64-v8a.apk" not in names  # dev1 moved past it
    assert "u-tubot_0.2.2_arm64-v8a.apk" not in names
    assert "u-tubot_0.3.0_universal.apk" in names


def test_prune_runs_on_an_up_to_date_sync_and_reports_removals(tmp_path, github, monkeypatch):
    # The second sync is up-to-date, but it must still prune old APKs.
    cfg = make_cfg(tmp_path, keep_versions=1)
    github.add_release("0.3.1", 3001)
    github.add_release("0.3.0", 3000)
    sync(cfg, github)
    # Put an extra old APK in place so the next sync has something to remove.
    app_dir = tmp_path / "app"
    (app_dir / "u-tubot_0.1.0_arm64-v8a.apk").write_bytes(b"old")
    result = sync(cfg, github)
    assert result.status == "up-to-date"
    assert "removed old APK files" in " ".join(result.lines)
    assert "u-tubot_0.1.0_arm64-v8a.apk" in " ".join(result.lines)
    assert not (app_dir / "u-tubot_0.1.0_arm64-v8a.apk").exists()


def test_prune_never_deletes_the_version_it_just_published(tmp_path, github):
    # keep_versions unset (0) and a paired TV on an older version: the new release must stay downloadable
    # (29 Nov: 0.3.105 and 0.3.106 were published and deleted in the same sync; TVs got 404 'update error').
    cfg = make_cfg(tmp_path)
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "u-tubot_0.3.99_arm64-v8a.apk").write_bytes(b"old")
    from utubot.db import Database

    db = Database(cfg.db_path)
    db.execute(
        "INSERT INTO device_reports(user, device_id, device_name, received_at, app_version, size, body) "
        "VALUES(?,?,?,?,?,?,?)",
        ["owner", "dev1", "Den TV", 1700000000.0, "0.3.99", 0, b""],
    )
    db.close()
    github.add_release("0.3.106", 3106)
    sync(cfg, github)
    names = {p.name for p in app_dir.iterdir()}
    assert "u-tubot_0.3.106_universal.apk" in names
    assert "u-tubot_0.3.99_arm64-v8a.apk" in names


def test_github_rate_limit_message_is_unchanged(tmp_path, github):
    github.status = 403
    github.headers = {"x-ratelimit-remaining": "0"}
    with pytest.raises(appsync.TransientError) as caught:
        sync(make_cfg(tmp_path), github)
    assert str(caught.value) == (
        "GitHub rate limit reached; set a token in the env var named by [app] github_token_env"
    )


def test_github_backoff_message_is_unchanged(tmp_path, github, monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(appsync.time, "time", lambda: now)
    github.status = 403
    github.headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 300)}
    cfg = make_cfg(tmp_path)
    with pytest.raises(appsync.TransientError):
        sync(cfg, github)
    with pytest.raises(appsync.TransientError) as caught:
        sync(cfg, github)
    assert str(caught.value) == (
        "GitHub rate limit reached; not asking again until 2023-11-14 22:18:20 UTC. "
        "Set a token in the env var named by [app] github_token_env"
    )


def test_oversized_metadata_message_names_the_path(tmp_path, github, monkeypatch):
    github.add_release("0.3.1", 3001)
    monkeypatch.setattr(forge, "MAX_METADATA_BYTES", 10)
    with pytest.raises(appsync.SyncError) as caught:
        sync(make_cfg(tmp_path), github)
    assert (
        str(caught.value)
        == "/example/u-tubot/releases/download/utubot-v0.3.1/release.json is larger than 10 bytes"
    )


def test_a_backoff_of_one_forge_never_blocks_the_other(tmp_path, monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(appsync.time, "time", lambda: now)
    monkeypatch.delenv("UTUBOT_GITHUB_TOKEN", raising=False)
    monkeypatch.delenv(forge.FORGE_TOKEN_ENV, raising=False)
    cfg = make_cfg(tmp_path)
    github = Github()
    github.status = 403
    github.headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 300)}
    with pytest.raises(appsync.TransientError):
        sync(cfg, github)
    state = json.loads((tmp_path / "app" / appsync.SYNC_STATE_FILE).read_text())
    assert state["rate_limit_reset"] == now + 300

    cfg.app.forgejo_url = "https://forge.example.com"
    monkeypatch.setenv(forge.FORGEJO_URL_ENV, "https://forge.example.com")
    forgejo_seen: list[httpx.Request] = []

    def forgejo_handler(request: httpx.Request) -> httpx.Response:
        forgejo_seen.append(request)
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(forgejo_handler))
    result = appsync.sync_release(cfg, REPO, forge="forgejo", client=client)
    assert result.status == "no-release"
    assert forgejo_seen

    state = json.loads((tmp_path / "app" / appsync.SYNC_STATE_FILE).read_text())
    assert state["sources"]["forgejo:" + REPO]["repo"] == REPO
    assert state["sources"]["forgejo:" + REPO]["forge"] == "forgejo"
    assert state["rate_limit_reset"] == now + 300
