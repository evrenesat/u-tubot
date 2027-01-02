# Deploying u·tubot

Nothing here is installed automatically. Target layout:

- checkout: `/opt/utubot/ai-backend` (any path; edit `utubot.service` to match)
- config: `/etc/utubot/config.toml` (copy `config.example.toml`, set `data_dir = "/var/lib/utubot"`)
- secrets: `/etc/utubot/env`, mode 0600, one `NAME=value` per line: the provider keys named by `api_key_env`
  (for example `UTUBOT_LLM_API_KEY=...`), optionally `UTUBOT_HF_TOKEN=...` (pyannote read token).
- service binds `127.0.0.1:8790` only.

## Install

```sh
cd /opt/utubot/ai-backend
uv sync --frozen --extra asr --extra research        # builds .venv; add --extra diarization for pyannote (torch, large)
install -d -m 0750 /etc/utubot /var/lib/utubot /var/lib/utubot/app
cp config.example.toml /etc/utubot/config.toml    # then edit
install -m 0600 /dev/null /etc/utubot/env         # then fill in
cp deploy/utubot.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now utubot
```

The unit starts `.venv/bin/utubot` directly (no `uv run`, so nothing syncs or downloads at
start; rerun `uv sync --frozen --extra asr --extra research` and restart after updating the checkout). It is
hardened (`ProtectSystem=strict`, `ReadWritePaths=/var/lib/utubot`, read-only home) and keeps
Hugging Face, torch and yt-dlp caches under `/var/lib/utubot/cache` via `HF_HOME`, `TORCH_HOME`
and `XDG_CACHE_HOME`. ffmpeg must be installed on the host (`/usr/bin/ffmpeg`). The first admin:

```sh
UTUBOT_CONFIG=/etc/utubot/config.toml .venv/bin/utubot user add owner --admin
```

## Public-input safety

Prompt-set import (`POST /v1/prompts/import`, refresh) fetches user-supplied URLs. Every hop,
redirects included (max 5), must be http/https on the default port and resolve only to public
addresses (loopback, RFC1918, link-local, CGNAT/tailnet, ULA, multicast, reserved and
mapped/6to4 forms are refused), and the connection is pinned to the validated IP, which closes
DNS rebinding between check and connect. `summary.import_allow_hosts` lists exact hostnames that
bypass the check; keep it empty unless needed. API errors never include upstream bodies or
internal URLs; details go to `journalctl -u utubot`.

## Reverse proxy and exposure

The service binds loopback. Put a TLS reverse proxy (nginx, Caddy) or Tailscale Serve in front of it and set
`server.public_base_url` to the public URL. `security.trusted_proxies` lists the peers whose `X-Forwarded-For` is
believed (default loopback only); add the address your proxy connects from if it is not loopback. The client IP is the
right-most entry that is not a trusted proxy, and drives rate limits and the pairing lockout. Examples for nginx, Caddy and
Tailscale Serve are in `docs/server.md`.

## Pairing a TV

```sh
uv run utubot user pair NAME        # prints a 6-digit code, valid 15 minutes, single use
```

The app posts it to `POST /v1/pair` and receives a per-device token. List and revoke with
`utubot user devices` / `utubot user revoke ID` or in the admin section of the web UI.

## Publishing an app update

```sh
uv run utubot app publish u-tubot_0.2.0_arm64-v8a.apk u-tubot_0.2.0_armeabi-v7a.apk u-tubot_0.2.0_universal.apk \
  --version-name 0.2.0 --version-code 2 --changelog "line one
line two"
```

One APK per ABI; the ABI comes from the `_<abi>.apk` file name (`--abi` for a single file named otherwise). The APKs are
copied into `app_dir`, `update.json` (Electric Eel format, with `downloadUrlList_<abi>` keys) and `latest.json` are rewritten.
All are served without auth: `/app/update.json`, `/app/<file>.apk`, the stable `/app/latest/<abi>.apk` redirect and
`/app/info.json` for the landing page.

To follow the project's GitHub Releases instead of publishing by hand, set `[app] github_repo` and `signing_cert_sha256` in the
config and run `utubot app sync-github` (idempotent; every APK is checked against its SHA-256 and the pinned signing certificate
with `apksigner` or the built-in v2/v3 verifier). Run it from a timer; see `../../docs/server.md`, Updates. Give it a token through
`[app] github_token_env`: that is the preferred setup and raises GitHub's API rate limit. Without one the sync still works through
conditional requests (an unchanged list answers `304`), and a rate-limited run is remembered from `X-RateLimit-Reset` so later
timer runs skip GitHub until the window resets.

### Phone release notes (`notes`)

The phone feed `app_dir/phone.json` may carry the release notes the phone shows under "What is new": `notes` (plain text,
at most 2000 characters) and `notes_title` (optional, at most 120 characters; its first line is the title of the release).
The host script that writes the feed (outside this repository) reads them from a file next to the APK:
`<apk name>.notes.txt`, for example `utubot-phone-0.3.16.apk.notes.txt` beside `utubot-phone-0.3.16.apk`. Its first line
is `notes_title`, the rest is `notes`. A missing file means no notes; a file over the limits is cut by the script (the server
leaves an oversized field out and still serves the feed). The server keeps each release it sees in the phone changelog, served
at `GET /app/phone-changelog.json` (newest first, at most 20 entries: `versionName`, `versionCode`, `date`, `notes_title`, `notes`).
The coordinator edits the host script to read the file; this repository holds the server side only.

### Forge switch (GitHub or Forgejo)

The release sync and the CI-state check run against one of two forges, chosen by `[app] forge` (default `github`) or the
environment, which wins. Nothing changes while the variables are unset. The CD script (`/usr/local/sbin/utubot-cd` on the
deploy container; outside this repository) reads these variables:

| variable | meaning |
| --- | --- |
| `UTUBOT_FORGE` | `github` (default) or `forgejo`; an unknown value is refused with `unknown forge` |
| `UTUBOT_FORGEJO_URL` | base address of the Forgejo server, for example `https://forge.example.com`; required for `forgejo` |
| `UTUBOT_FORGE_TOKEN` | Forgejo's token (optional). GitHub never reads it; GitHub uses `[app] github_token_env`. Sent as a `token` header to the Forgejo API and to assets on the same host and port only |
| `UTUBOT_CD_REPO` | the repository, `OWNER/NAME`; the CD script passes it as `--repo` |

The CD script keeps calling `utubot app sync-github`, which is an alias of `utubot app sync-release --forge github`. To move
the release sync to Forgejo, call `utubot app sync-release --forge forgejo --repo "$UTUBOT_CD_REPO"` (or set `UTUBOT_FORGE=forgejo`
and keep `sync-github` out of the flow). For example, the CD environment for Forgejo:

```sh
UTUBOT_FORGE=forgejo
UTUBOT_FORGEJO_URL=https://forge.example.com
UTUBOT_FORGE_TOKEN=<read-only token, from the secret store>
UTUBOT_CD_REPO=owner/u-tubot
```

The Forgejo sync takes the newest non-draft, non-prerelease release of the release list (it does not call a "latest" endpoint).
Its commit status uses the combined `state` (`success`, `pending`, `failure`; Forgejo's `error` counts as `failure`).
Not verified against a live Forgejo server.

The CI-state check is `utubot app ci-state --sha <sha> [--repo OWNER/NAME] [--forge github|forgejo]`. It prints `success`,
`pending` or `failure` and exits `0`, `2` or `1`; an unreachable forge exits `75`, a configuration error exits `1`. The CD script
must call it: the repository holds no earlier CI check, and the script outside this repository is not changed by this change.

## Ops

- logs: `journalctl -u utubot`
- data: `/var/lib/utubot/utubot.sqlite` (cache, jobs, prompt sets, device token hashes)
- storage hygiene: transcripts and captions are small; media is deleted after each caption job
  unless `keep_media = true`.
