"""Where the app's releases and commit checks live: GitHub (the default) or a Forgejo server (`[app] forge = "forgejo"`).

The release sync and the deploy script's CI check both go through a `Forge`. GitHub behaves as the sync always has.
Forgejo serves the same release shape (`tag_name`, `draft`, `prerelease`, `assets[].browser_download_url`) under
`/api/v1`. Each forge reads only its own token: GitHub `[app] github_token_env`, Forgejo `UTUBOT_FORGE_TOKEN`. The
Forgejo token is sent in the Authorization header to the Forgejo API and to asset downloads on the same host and port;
no token goes to any other host. A token is never put in a log line or an exception text (the traceback is cut with `from None`).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .config import Config

FORGE_GITHUB = "github"
FORGE_FORGEJO = "forgejo"
FORGES = (FORGE_GITHUB, FORGE_FORGEJO)
FORGE_ENV = "UTUBOT_FORGE"
FORGEJO_URL_ENV = "UTUBOT_FORGEJO_URL"
FORGE_TOKEN_ENV = "UTUBOT_FORGE_TOKEN"
GITHUB_API = "https://api.github.com"
GITHUB_HOST = "https://github.com"
GITHUB_API_VERSION = "2022-11-28"
HASH_CHUNK_BYTES = 1 << 20
MAX_METADATA_BYTES = 1 << 20
CI_SUCCESS = "success"
CI_PENDING = "pending"
CI_FAILURE = "failure"
CHECK_PASSING = ("success", "neutral", "skipped")
DEFAULT_PORTS = {"https": 443, "http": 80}
CHECK_RUNS_PER_PAGE = 100
CHECK_RUNS_MAX_PAGES = 50


class SyncError(Exception):
    """The release cannot be published: bad metadata, failed verification, wrong configuration."""


class TransientError(SyncError):
    """The forge could not be reached or is rate limiting; try again later."""

    def __init__(self, message: str, *, notice: bool = True, rate_limit_reset: int = 0) -> None:
        super().__init__(message)
        self.notice = notice
        self.rate_limit_reset = rate_limit_reset


def as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def rate_limit_reset(headers: httpx.Headers) -> int:
    return as_int(headers.get("x-ratelimit-reset"))


def reset_text(reset: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(reset))


def _json(response: httpx.Response, label: str) -> Any:
    try:
        return response.json()
    except json.JSONDecodeError as exc:
        raise SyncError(f"{label} returned unreadable JSON") from exc


def _asset_of(release: dict, name: str) -> dict:
    for asset in release.get("assets", []):
        if isinstance(asset, dict) and asset.get("name") == name:
            return asset
    raise SyncError(f"{name!r} is not attached to {release.get('tag_name')}")


def _origin(url: str) -> tuple[str, str, int | None]:
    parsed = httpx.URL(url)
    return parsed.scheme, parsed.host, parsed.port or DEFAULT_PORTS.get(parsed.scheme)


@dataclass(frozen=True)
class Forge:
    name: str
    label: str
    repos_api: str
    web: str
    token: str = field(default="", repr=False)

    @property
    def is_forgejo(self) -> bool:
        return self.name == FORGE_FORGEJO

    @property
    def token_advice(self) -> str:
        if self.is_forgejo:
            return f"{FORGE_TOKEN_ENV} to a token for the Forgejo server"
        return "a token in the env var named by [app] github_token_env"

    def asset_headers(self, url: str) -> dict[str, str]:
        """Headers for an asset download. The Forgejo token goes only to the configured forge's own host and port."""
        if self.is_forgejo and self.token and _origin(url) == _origin(self.web):
            return {"Authorization": f"token {self.token}"}
        return {}

    def headers(self) -> dict[str, str]:
        if self.is_forgejo:
            headers = {"Accept": "application/json"}
            if self.token:
                headers["Authorization"] = f"token {self.token}"
            return headers
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def releases_url(self, repo: str, per_page: int) -> str:
        if self.is_forgejo:
            return f"{self.repos_api}/{repo}/releases?limit={per_page}"
        return f"{self.repos_api}/{repo}/releases?per_page={per_page}"

    def tag_url(self, repo: str, tag: str) -> str:
        return f"{self.repos_api}/{repo}/releases/tags/{tag}"

    def status_url(self, repo: str, sha: str) -> str:
        return f"{self.repos_api}/{repo}/commits/{sha}/status"

    def check_runs_url(self, repo: str, sha: str, page: int = 1) -> str:
        return f"{self.repos_api}/{repo}/commits/{sha}/check-runs?per_page={CHECK_RUNS_PER_PAGE}&page={page}"

    def request(
        self,
        client: httpx.Client,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        accept_not_modified: bool = False,
        api: bool = True,
    ) -> httpx.Response:
        """A GET to the forge. `api=True` adds the API headers; asset requests pass `asset_headers(url)`, which carries
        only the Forgejo token, and only to the forge's own host and port."""
        base = self.headers() if api else {}
        try:
            response = client.get(url, headers={**base, **(headers or {})})
        except httpx.HTTPError as exc:
            raise TransientError(
                f"cannot reach {httpx.URL(url).host}: {type(exc).__name__}"
            ) from None
        if response.status_code == 429 or (
            response.status_code == 403 and response.headers.get("x-ratelimit-remaining") == "0"
        ):
            reset = rate_limit_reset(response.headers)
            until = f"; not asking again until {reset_text(reset)}" if reset else ""
            raise TransientError(
                f"{self.label} rate limit reached{until}; set {self.token_advice}",
                rate_limit_reset=reset,
            )
        if response.status_code >= 500:
            raise TransientError(f"{self.label} answered HTTP {response.status_code}")
        if accept_not_modified and response.status_code == 304:
            return response
        if response.status_code != 200:
            raise SyncError(f"GET {httpx.URL(url).path} answered HTTP {response.status_code}")
        return response

    def latest_release(self, client: httpx.Client, repo: str) -> dict | None:
        """The newest published release: GitHub's `/releases/latest`; on Forgejo the first non-draft, non-prerelease
        entry of the release list. None when there is none."""
        if not self.is_forgejo:
            data = _json(
                self.request(client, f"{self.repos_api}/{repo}/releases/latest"), self.label
            )
            return data if isinstance(data, dict) else None
        releases = _json(self.request(client, self.releases_url(repo, 50)), self.label)
        for release in releases if isinstance(releases, list) else []:
            if (
                isinstance(release, dict)
                and not release.get("draft")
                and not release.get("prerelease")
            ):
                return release
        return None

    def asset_url(self, repo: str, tag: str, asset: dict) -> str:
        """The download URL of an asset, accepted only when it points into this repository's releases on this forge."""
        url = str(asset.get("browser_download_url", ""))
        expected = f"{self.web}/{repo}/releases/download/{tag}/".lower()
        if not url.lower().startswith(expected):
            raise SyncError(f"asset {asset.get('name')!r} has an unexpected download URL")
        return url

    def fetch_asset(self, client: httpx.Client, url: str) -> bytes:
        """A small asset (release.json, SHA256SUMS) read into memory."""
        body = self.request(client, url, headers=self.asset_headers(url), api=False).content
        if len(body) > MAX_METADATA_BYTES:
            raise SyncError(f"{httpx.URL(url).path} is larger than {MAX_METADATA_BYTES} bytes")
        return body

    def download_asset(self, client: httpx.Client, url: str, dest: Path, max_bytes: int) -> str:
        """Stream an asset to `dest` and return its SHA-256 hex digest; more than `max_bytes` is refused."""
        digest = hashlib.sha256()
        size = 0
        try:
            with client.stream("GET", url, headers=self.asset_headers(url)) as response:
                if response.status_code != 200:
                    raise (TransientError if response.status_code >= 500 else SyncError)(
                        f"download of {dest.name} answered HTTP {response.status_code}"
                    )
                with dest.open("wb") as out:
                    for chunk in response.iter_bytes(HASH_CHUNK_BYTES):
                        size += len(chunk)
                        if size > max_bytes:
                            raise SyncError(
                                f"{dest.name} is larger than the {max_bytes} byte limit"
                            )
                        digest.update(chunk)
                        out.write(chunk)
        except httpx.HTTPError as exc:
            raise TransientError(f"download of {dest.name} failed: {type(exc).__name__}") from None
        return digest.hexdigest()

    def commit_ci_state(self, client: httpx.Client, repo: str, sha: str) -> str:
        """`success`, `pending` or `failure` for a commit. The combined status counts, and on GitHub so do its check
        runs. Forgejo's `error` is a `failure`; a commit with nothing reported yet is `pending`."""
        states = [s for s in (self._combined_state(client, repo, sha),) if s]
        if not self.is_forgejo:
            states.extend(self._check_states(client, repo, sha))
        if not states or CI_PENDING in states:
            return CI_PENDING
        if CI_FAILURE in states:
            return CI_FAILURE
        return CI_SUCCESS

    def _combined_state(self, client: httpx.Client, repo: str, sha: str) -> str | None:
        data = _json(self.request(client, self.status_url(repo, sha)), self.label)
        if not isinstance(data, dict):
            return CI_PENDING
        if not self.is_forgejo and as_int(data.get("total_count")) == 0:
            return None
        state = str(data.get("state", ""))
        if state == CI_SUCCESS:
            return CI_SUCCESS
        if state in (CI_FAILURE, "error"):
            return CI_FAILURE
        return CI_PENDING

    def _check_states(self, client: httpx.Client, repo: str, sha: str) -> list[str]:
        states: list[str] = []
        for page in range(1, CHECK_RUNS_MAX_PAGES + 1):
            data = _json(self.request(client, self.check_runs_url(repo, sha, page)), self.label)
            runs = data.get("check_runs", []) if isinstance(data, dict) else []
            runs = runs if isinstance(runs, list) else []
            for run in runs:
                if not isinstance(run, dict):
                    continue
                if run.get("status") != "completed":
                    states.append(CI_PENDING)
                elif run.get("conclusion") in CHECK_PASSING:
                    states.append(CI_SUCCESS)
                else:
                    states.append(CI_FAILURE)
            if len(runs) < CHECK_RUNS_PER_PAGE:
                return states
        return states + [CI_PENDING]


def _env_token(name: str) -> str:
    return os.environ.get(name, "").strip() if name else ""


def github_token(cfg: Config) -> str:
    """The GitHub token: only the env var named by [app] github_token_env. UTUBOT_FORGE_TOKEN is never sent to GitHub."""
    return _env_token(cfg.app.github_token_env)


def resolve_forge(cfg: Config, name: str | None = None) -> Forge:
    """The forge named by `name`, else UTUBOT_FORGE, else [app] forge; GitHub when none is set."""
    chosen = (name or os.environ.get(FORGE_ENV) or cfg.app.forge or FORGE_GITHUB).strip().lower()
    if chosen not in FORGES:
        raise SyncError(f"unknown forge {chosen!r}; use {FORGE_GITHUB} or {FORGE_FORGEJO}")
    if chosen == FORGE_GITHUB:
        return Forge(FORGE_GITHUB, "GitHub", f"{GITHUB_API}/repos", GITHUB_HOST, github_token(cfg))
    url = (os.environ.get(FORGEJO_URL_ENV) or cfg.app.forgejo_url).strip().rstrip("/")
    if not url.startswith(("https://", "http://")):
        raise SyncError(
            f"set [app] forgejo_url or {FORGEJO_URL_ENV} to the Forgejo server's address (https://...)"
        )
    return Forge(FORGE_FORGEJO, "Forgejo", f"{url}/api/v1/repos", url, _env_token(FORGE_TOKEN_ENV))


def new_client(cfg: Config) -> httpx.Client:
    return httpx.Client(
        timeout=cfg.app.sync_timeout_s,
        follow_redirects=True,
        headers={"User-Agent": "utubot-sync"},
    )
