# Running the u·tubot backend

The backend is a small Python service (FastAPI, SQLite) in `ai-backend/`. It does all model work: LLM calls through any
OpenAI-compatible endpoint, yt-dlp downloads, speech recognition, per-user policy and caching. The TV app only sends video
metadata and shows results. Wire details: [../ai/CONTRACT.md](../ai/CONTRACT.md).

## Requirements

- Linux (or macOS) with Python 3.12 and [uv](https://docs.astral.sh/uv/).
- `ffmpeg` on `PATH` (HQ captions).
- An OpenAI-compatible chat-completions endpoint: [llm-providers.md](llm-providers.md).
- Optional: `faster-whisper` for local speech recognition (CPU, `--extra asr`), `pyannote.audio` for speaker labels
  (`--extra diarization`, pulls torch).
- A TLS name reachable from the TVs for use outside your LAN (below).

## Install and first run

```sh
git clone https://github.com/evrenesat/u-tubot.git
cd u-tubot/ai-backend
uv sync                          # core; add --extra asr and/or --extra diarization
cp config.example.toml config.toml
$EDITOR config.toml              # providers, models, public_base_url
export UTUBOT_LLM_API_KEY=...    # only if your provider needs a key (the env var named by api_key_env)
uv run utubot user add owner --admin   # prints the token once; only its hash is stored
uv run utubot serve              # 127.0.0.1:8790
```

Open `http://127.0.0.1:8790/`: on a server with no users the page asks for the first admin's username and
password and creates it (no CLI step needed); afterwards it shows the sign-in form. Sign in with that
username and password (or paste a token). The phone-first [web UI](#web-ui) steers everything: models,
prompts, filtering, transcripts, TVs, updates, users. Without a session the page shows the sign-in form
and the public Download section only.

The config file is `$UTUBOT_CONFIG` or `./config.toml`; `utubot --config PATH SUBCOMMAND` overrides it. Config changes need a
restart; `users.toml` changes are picked up live.

## CLI

```
utubot [--config PATH] serve [--host H] [--port P]
utubot user add NAME [--admin]      create a user, print a token once
utubot user prime NAME on|off       put a user in the prime class or back to normal
utubot user passwd NAME [--stdin]   set the web sign-in password (prompts twice; --stdin reads one line)
utubot user pair NAME               one-time 6-digit code (15 minutes) for a TV
utubot user devices [NAME]          list paired devices (id, user, name, extension version when reported)
utubot user revoke DEVICE_ID        revoke one device token
utubot app publish APK... --version-name V --version-code N [--changelog TEXT] [--abi ABI]
utubot app sync-release [--repo OWNER/NAME] [--forge github|forgejo] [--prerelease] [--dry-run]
                                    publish the newest release of the app from GitHub or Forgejo (see Updates)
utubot app sync-github ...          alias of sync-release --forge github (the CD script's name)
utubot app ci-state --sha SHA [--repo OWNER/NAME] [--forge github|forgejo]
                                    print a commit's CI state: success, pending or failure (exit 0, 2, 1)
utubot prompts validate FILE        check a prompt set file
utubot films continue-check         report the devices behind the newest Continue watching progress beyond the wait
utubot research-probe "QUERY"       run one research-mode search and read its top pages: hosts, sizes,
                                    times and cache state, never page text. Owner only, like
                                    youtube-record: it reaches your search engine and the open web
                                    (needs [researchmode] enabled, [researchmode.search] url and
                                    `uv sync --extra research`); it refuses under tests and CI
```

## Configuration reference

`config.example.toml` lists every option with its default. All sections:

**`[server]`**: `host`, `port` (bind; keep loopback behind a proxy), `data_dir` (SQLite database `utubot.sqlite`, `users.toml`,
media scratch), `app_dir` (APKs and `update.json`, served without auth under `/app/`), `public_base_url` (the URL TVs use;
published in `/setup.json` and in APK download links), `users_file` (default `data_dir/users.toml`).

**`[security]`**: `trusted_proxies` (peers whose `X-Forwarded-For` is believed; default `["127.0.0.1", "::1"]`), `client_ip_header` and
`client_ip_header_secret_env` (name the real client through a second proxy hop, see [Reverse proxy and TLS](#reverse-proxy-and-tls)),
`rate_per_token_per_min`, `rate_per_ip_per_min`, `rate_per_ip_per_min_realtime` (6000) with `realtime_secret_env`
(`UTUBOT_REALTIME_SECRET`): the live server's sign-in checks count in this larger, separate bucket only with the secret,
see [The live server's rate-limit bucket](#the-live-server-s-rate-limit-bucket)), `rate_window_s`, pairing limits (`pair_code_digits`, `pair_code_ttl_s`,
`pair_attempts_per_ip_per_min`, `pair_lockout_failures`, `pair_lockout_s`, `pair_global_failures`, `pair_global_window_s`),
`max_body_bytes`, `max_device_name_chars`, `max_devices_per_user`; a user's own provider key rides the same secret store as the other
`[security]` secrets (`secrets_key_env`, default `UTUBOT_SECRETS_KEY`, AES-256-GCM; without the master key it stays as-is and the 0600
database file is the only protection); web
sign-in: `session_cookie`, `session_ttl_s` (30 days),
`session_refresh_s`, `max_sessions_per_user`, `password_min_chars` (10), `password_max_chars`, `scrypt_n` (2^17)/`scrypt_r`/`scrypt_p`/`scrypt_max_concurrent`,
`login_attempts_per_ip_per_min`, `login_lockout_failures` (5), `login_lockout_s` (15 min), `login_user_lockout_failures` (10),
`login_global_failures`, `login_global_window_s` (see [Web UI](#web-ui)); one-step onboarding: `bootstrap_attempts_per_ip_per_min` (first
admin form), `enrollment_ttl_s` (900, lifetime of a "Link a TV" link), `enrollment_attempts_per_ip_per_min` (opening those links),
`qr_max_chars` (longest string `GET /v1/qr` draws).

**`[auth]`**: `tailscale_identity` (off by default; sign in from the `Tailscale-User-Login` header of a loopback peer, see
[Tailnet only](#tailnet-only-no-public-exposure)) and `tailscale_users` (tailnet login to local user name; matching ignores
case).

**`[models]`**: the live model list behind the web UI: `cache_ttl_s` (300), `error_ttl_s` (30), `refresh_min_interval_s` (10),
`timeout_s`, `new_for_s` (3 days), `max_models_per_provider`.

**`[services]`**: the health probes behind `GET /v1/admin/services` (admin only), which lists every external dependency the config
names — the model providers, the speech-to-text engines, the research services, the film add-ons, the film ratings service, the
Stremio account and (when `[app] forgejo_url` is set) the forge — plus YouTube from its circuit
breaker, and `continue_behind`: the TVs whose Continue watching list is old (`film_continue_seen.py`, `[films] continue_seen_wait_hours`). `timeout_s` (3: one probe waits this long, then the service is "down"), `cache_ttl_s` (30: a snapshot is reused this
long; `?refresh=true` probes again at once, `0` never reuses one) and `max_bytes` (8192: a probe reads at most this much of the
answer body, then drops it — only the status counts). Each row carries `id`, `group`, `label`, `host`
(`hostname[:port]` only, an IPv6 host in brackets), `state` (`up` when the host answers below 500), `detail` (`HTTP <code>`, `timed out`, `refused` or
`error`), `latency_ms` and `checked_at`. The probes send no credentials and follow no redirect, and no key or url is ever shown.
An admin reads the list on the web UI's *Services* page (`#/services`): one card per group, when the snapshot was checked, and a
Refresh button that probes again at once.

**`[engine_claim]`**: the claim service for the big local engine (contract: [../ai/ENGINE_CLAIM_CONTRACT.md](../ai/ENGINE_CLAIM_CONTRACT.md)):
`url` (base URL, no trailing slash), `token_env` (name of the environment variable holding the bearer token), `engine` (name
sent with a claim, the token must be scoped to it), `ttl_s` (1800), `renew_every_s` (300), `renew_retry_s` (20),
`claim_wait_max_s` (900), `release_idle_s` (60) and `claim_retry_max` (1). The route `claimed` is off without it; no normal
user's request calls the service, and its address and token are never logged or shown.

**`[usage]`**: per-feature cost/time telemetry behind the admin *Features* page: `price_usd_per_million` (a map from alias to
dollars per 1M prompt+completion tokens; cost is estimated since this server has no gateway, and is unknown for an alias with no
price), `window_days` (7: the look-back for calls, tokens, cost and median/p90 time), `keep_days` (30: how long per-call rows are
 kept). The same section also carries the per-user limits: `user_budget_usd` (a daily UTC cost ceiling for calls on each user's own
 upstream only; `0` = unlimited) and `user_requests_per_min` (a per-user request cap; `0` = follow the global limit). Own-upstream calls
 cost their tokens at `own_upstream_price_usd_per_million` (default `0`: unpriced, so the ceiling is never reached; set it to make the
 ceiling work); calls on the server default are the owner's spend and are never counted against the ceiling. Either limit may also be set
 per user in `users.toml` (`user_budget_usd` / `user_requests_per_min`); a user's own value overrides the server-wide one, so an owner
 keeps the global key and issues a user a lower cap.

**`[llm]`**: `default_provider`, `timeout_s`, `retries_on_bad_json`, `json_retry_max_tokens`, `reasoning_headroom_tokens`, `retry_max_attempts`, `retry_base_s`, `retry_max_s`,
`deadline_interactive_s`, `deadline_background_s`; `[llm.providers.NAME]` with `base_url`, `api_key_env`, `max_concurrent`,
`reserved_interactive`, `json_mode`; per-task tables `[llm.triage]`, `[llm.summary]`, `[llm.glance]` (optional), `[llm.answer]`, `[llm.analysis]`, `[llm.captions]`, each with
`model`, optional `provider`, `fallback`, `reasoning_effort`, `max_tokens`, `temperature`. `[llm.glance]` runs the short side-panel
summary; when absent the glance uses `[llm.summary]` with `reasoning_effort = "none"`, and when present `reasoning_effort` defaults
to `"none"` and `max_tokens` to 160. `[llm.captions]` also defaults to `reasoning_effort = "none"`: proofreading and
translation are JSON over many short strings. `[llm.cuts]` (optional) is the model that builds director's cuts — an explicit alias, no
default; without the table every cuts route reports "not configured". `[llm.cuts_vision]` (optional) is the vision model for
Watched mode; without it Watched is unavailable, Quick still works, and every fallback in this table must name the same provider
because the grids never go elsewhere. `[llm.cuts_director]` (optional) is the director model for cuts you describe: it works out
what you asked for and checks the finished cut; without it those routes report "not configured". `[llm].cloud_aliases` lists the aliases a cloud endpoint serves (`provider:model` or a bare
model on the default provider); a route that is `personal` may not use one and a route reaches one only with `cloud_ok = true` — the
server refuses to start when a route breaks that rule. `[llm.tasks.NAME]` (optional) names a route per model call site (`alias`,
`fallback`, `priority`, `cloud_ok`, `personal`, `timeout_s`, `max_prompt_tokens`); `priority`, `timeout_s` and `max_prompt_tokens`
are parsed but not yet read. The same refusal covers a provider that is not on the owner's own network (a `base_url` host that is
neither loopback, `localhost`, a private or link-local address, a single-label name nor a private suffix such as `.local` or `.ts.net`):
a route without `cloud_ok`, and a `personal` route even with it, may only name aliases of such providers, so a bare route alias on a
cloud `default_provider` does not start the server even with `cloud_aliases` empty. Pick the cuts model with the offline test set (`uv run python scripts/cut_bench.py`,
[Director's cuts](#directors-cuts)). See [llm-providers.md](llm-providers.md).

**`[cuts]`**: the director's-cut engine. `default_mode` (`quick` or `watched`), the unit/keep rules (`unit_max_pause_s`, `unit_max_s`, `merge_gap_s`, `min_part_s`, `pad_before_s`,
`pad_after_s`, `min_keep_frac`, `max_keep_frac`, `max_input_tokens`), the queue (`max_active_per_user`,
`default_wait_ms`, `wait_ms_cap`, `transcript_wait_s`, `poll_s`, `max_report_chars`) and `release_duration_tolerance_ms`. Watched adds
`[cuts.watched]`: `enabled`, `max_video_minutes` (90), video size/format and free-space floors, the ffmpeg scene/analysis/chunk
thresholds, `max_grids` (240) with its cap, the film settings for Watch it (`film_max_minutes`, `film_max_bytes`, `film_cache_bytes`,
`film_cache_hours`, `film_timeout_s`, `film_stream_hosts`; the server downloads the release the TV names into `<media_dir>/film_watch/`), the vision context (`recent_window_count`, `carry_forward_scenes`, `describe_context_chars`,
`max_input_tokens`, `max_unseen_frac`), `describe_concurrency`/`max_concurrent`, the timeouts and the ETA/progress weights. Every
key and its default is in `config.example.toml`.

**`[assess]`**: `batch_size` (titles per triage call), `coalesce_ms`, `max_videos_per_request`, `wait_ms_cap`, `default_wait_ms`,
`background_concurrency`, `tier2_daily_cap_per_user` (transcript-based deep analyses per user per UTC day, default `30`),
`tier2_clickbait_threshold`, `triage_cache_ttl_s`, `title_max_chars`, `description_max_chars`,
`channel_description_max_chars` (channel description sent to the triage prompt), `reassess_max_per_run`
(clickbait verdicts on subscribed channels re-triaged per user by `utubot assess-fixup`).

**`[youtube]`**: pacing and circuit breaker for everything that reaches YouTube, see [YouTube limits](#youtube-limits-and-the-transcription-fallback).
`max_concurrent` (default `1`), `min_interval_s` (`3.0`), `jitter_s` (`1.5`), `cooldown_base_s` (`300`), `cooldown_max_s` (`3600`),
`captions_cooldown_max_s` (`1800`, the lower ceiling of the caption class), `captions_probe_retry_s` (`10`), `network_retry_s` (`60`),
`max_background_queue` (`5`), and the yt-dlp JavaScript runtime (`js_runtime`, `js_runtime_path`, `remote_components`).

**`[archive]`**: the media archive, see [Media archive](#media-archive): `path` (empty: `<data dir>/archive`), `quota_bytes`
(`0`: no limit), `warn_frac` (`0.9`), `eviction` (`never`, the default, or `lru`, see [Media archive](#media-archive)) and
`evict_protect_s` (`3600`).

**`[transcripts]`**: `cache_ttl_s`, `no_captions_ttl_s` (default 3 days), `video_failure_ttl_s` (15 min), `empty_track_retry_s` (15 min), `meta_retry_s` (10 min), `client_max_tracks` (10), `client_max_track_bytes` (2 MiB; caption tracks a client uploads), `fetch_timeout_s`, `default_language`, `cookies_file`
(only if YouTube blocks the host), `skip_if_longer_than_s`. (`max_concurrency` is gone: `[youtube] max_concurrent` replaces it;
an old entry is ignored.)

**`[summary]`**: `token_budget`, `chunk_tokens`, `chars_per_token`, `strategy` (`map_reduce` or `truncate`),
`default_wait_ms`, `wait_ms_cap`, `adhoc_ttl_s`, `max_summary_chars`, `failure_cooldown_s` (`120`: how long a non-busy model
failure of a summary, insight, answer or background analysis is remembered before asking again), `max_import_bytes`, `import_timeout_s`,
`import_allow_hosts`, `import_max_redirects`, `panel_prompt` (prompt for the side panel's automatic summaries, default
`"builtin/glance"`; each user can choose their own), `auto_long` (default `false`: also generate the user's default long summary in
the background after a panel summary; a user's `auto_long` policy field overrides it), `auto_long_max_concurrent` (default `2`,
background long summaries in flight including the transcript fetch; further ones are skipped until one ends, `0` disables them). See [prompt-sets.md](prompt-sets.md).

**`[captions]`**: the ASR engine chain (`[[captions.asr_engines]]`, or the single `asr_*` keys), chunking, diarization and the estimate
inputs, see [captions.md](captions.md). Also `asr_unhealthy_s` (`300`), `asr_failure_window_s` (`600`), `asr_warmup_wait_s` (`90`), `asr_warmup_retry_s` (`3`), `asr_warmup_max_step_s` (`20`), `asr_chunk_overlap_s` (`2`), `download_overhead_s` and
`download_speed_factor` (the estimate shown before a transcription), `transcribe_max_active_per_user` (default `5`), `job_max_attempts`
(`3`), `media_orphan_age_s` (`3600`), `max_download_bytes` (400 MiB), `audio_format` (yt-dlp's fallback selector), and the
`gate_*` thresholds of the offline `captions-gate` ([captions.md](captions.md)).

**`[setup]`, `[setup.defaults]`**: the public `/setup.json`: `name`, `pairing`, optional `prompt_set_urls`, and the switch values
the app applies on import (`assess`, `mark_only`, `answer_in_menu`, `summary_panel`, `auto_captions`).

**`[app]`**: `downloader_codes = { arm64-v8a = "12345", armeabi-v7a = "67890" }` shown on the landing page when non-empty.
Updates from GitHub ([Updates](#updates)): `forge` (`github` or `forgejo`), `forgejo_url`, `github_repo`, `signing_cert_sha256`, `apksigner_path`, `github_token_env`,
`keep_versions`, `apksigner_timeout_s`, `sync_timeout_s`, `sync_releases_per_page`, `sync_max_apk_bytes`; for the web UI's update
page `release_check_ttl_s` (600), `release_check_error_ttl_s` (60), `release_check_min_interval_s` (30).

**`[researchmode]`**: research mode — answers about a video looked up on the open web, with sources
(`ai/RESEARCH_MODE_PLAN.md`); off until `enabled`, and nothing is fetched while it is off. `[researchmode.search]`: `url` (your own
SearXNG JSON endpoint, no default; empty = not configured), `language`, `timeout_s`, `max_bytes`, `max_redirects`, `min_interval_s`
(at most one search in flight and this long between two searches). `[researchmode.urls]`: `deny_hosts` (suffix matches; the YouTube
hosts are in the default list — every YouTube access stays behind the gate — and shorteners and the sign-in hosts of large providers
are yours to add) and `allow_hosts` (empty: every public host; when filled, only these are fetched, on the URL asked for and on the
final URL of a redirect). Then the bounds: `results_per_query`, `max_pages`, `max_pages_per_host`, `query_max_chars`, `fetch_timeout_s`,
`page_max_bytes` (the streamed read is cut here), `page_max_redirects`, `host_min_interval_s` (one request per host at a time and this
long between their starts), `min_text_chars` (a page under it counts as refused), `page_store_chars`, and the cache lifetimes
`search_ttl_h`, `page_ttl_d`, `page_fail_ttl_h` (refused, skipped and failed pages are retried after this long), `robots_ttl_h`.
Reading pages needs the optional extra: `uv sync --extra research` (trafilatura, Apache-2.0); without it every page reports
`not installed`. Check the setup with `utubot research-probe "QUERY"` (below), which prints hosts, sizes, times and cache state and
never page text.

**`[cast]`**: the credited cast of a film or an episode (name, character, main cast or guest, and a profile photo with
its credit), read from TMDB for the research "who is that actor" question (`ai-backend/src/utubot/castlist.py`). Nothing
shows it yet — the side-by-side card is UTB-731-3 — so there is no route and no wire change. `tmdb_key_env` names the
environment variable that holds the API key (`UTUBOT_TMDB_KEY` by default): the key is never in the config file, never
logged and never in an error message, and without that variable the lookup makes no request to TMDB; an episode then falls
back to Wikidata main cast with Wikimedia Commons photos (series scope only, no guests). Every answer is cached per
title for `cache_days` (30). Tunables: `timeout_s` (10 s), `people_max` (30 people per title, main cast first and
guests after), `response_max_bytes` (1 MiB, the cap one answer is read under), `cache_days`.

**`[taste]`**: taste profile — a compact summary of what the user has been watching, precomputed on the server for local models.
The profile is personal data: it goes only to local model aliases and is never logged in full. `enabled` is the switch; `half_life_days`
weights recent watching more than old watching (a title's weight halves every `half_life_days`). The window (`window_days`) limits which
titles count towards genres, languages and trends; `trend_days` compares the last period with the one before to show what rose or fell.
The brief (`brief_max_chars`) is a short plain-text summary cut on a sentence end. A title stopped between `abandon_min_frac` and the watched
share, and not resumed in `abandon_days`, is abandoned. Title facts (genres, languages, cast) are fetched in the background: at most
`meta_per_run` titles per pass, a failed fetch waits `meta_retry_s`, doubling up to `meta_retry_max_s`. The user may exclude titles or
channels (`max_exclude`) and set their clock offset (`utc_offset_min`) for the time of day ("usually in the evening").

**`[default_policy]`** and **`[[users]]`**: see [policy.md](policy.md). They also carry the defaults of the [per-user
settings](#per-user-settings): `models`, `auto_transcribe`, `auto_transcribe_max_minutes`, `cut_mode`, `summary_delay_ms`, `update_checks`,
`mark_only`, `summary_panel`, `auto_captions`, `auto_long`.

Environment: `UTUBOT_CONFIG`, the provider key variables you named, `UTUBOT_ASR_API_KEY` and every other variable named by an
ASR engine's `api_key_env`, `UTUBOT_HF_TOKEN`. Keys never go
in the config file.

## YouTube limits and the transcription fallback

One home address asking YouTube for dozens of caption files in a few minutes gets `HTTP 429 Too Many Requests`. The backend therefore
sends **every** request that reaches YouTube (yt-dlp metadata and caption lists, the caption text, audio downloads for transcription)
through one process-wide gate. Requests belong to one of three **endpoint classes**, each with its own circuit breaker:
`captions` (the timedtext caption API), `metadata` (the watch and player pages that yt-dlp reads for the format and caption lists) and
`media` (audio downloads). YouTube limits them independently: a 429 from the caption API used to pause audio downloads that
still worked, now it only pauses caption fetches.

- **Pacing.** The pacer is shared by all classes, so the overall request rate is what you configured. At most `[youtube] max_concurrent` requests (default 1) are in flight, and they start at least `min_interval_s`
  (3 s) plus a random `0..jitter_s` (1.5 s) apart. Interactive work (a summary someone is waiting for) goes before background work
  (tier-2 analysis, caption and transcript jobs); a user who starts waiting on a queued background fetch promotes it.
- **Circuit breakers (one per class).** Only signals about the server as a whole open one: a 429, the "Sign in to confirm you're not a
  bot" check, or a 403 on the watch, player or metadata request. It opens the class that received it; the bot check comes from yt-dlp's
  player request, so it opens both yt-dlp classes (`metadata` and `media`) but not `captions`. A transcript fetch needs `metadata` and
  `captions`, a transcript job's download needs `media`. The cooldown is the `Retry-After` header when YouTube sends one, else `cooldown_base_s`
  (5 min) doubled for each consecutive block up to `cooldown_max_s` (60 min), and for the caption class up to
  `captions_cooldown_max_s` (30 min); no cooldown is longer than its ceiling, `Retry-After` included. While it is open
  interactive requests are answered at once without touching YouTube, and background work (caption and transcript jobs, tier-2)
  **waits** (it is neither failed nor dropped) and resumes when the cooldown ends. The first request afterwards is a probe: any
  answer from YouTube (a transcript, "no captions", even "this video is private") closes the breaker and resets the escalation,
  another block doubles that class's cooldown. For the **caption class the probe is never an interactive request**: once its cooldown is
  over, exactly one *background* request goes out (the first background fetch in the queue, or one the backend starts itself for the
  video somebody just asked about) while the other background fetches wait behind it, and interactive requests keep being answered
  without touching YouTube (`captions_probe_retry_s` is the retry hint if nothing else can answer) until that probe has been answered. A
  probe that finds a video with no caption track at all (a complete yt-dlp answer) counts as an answer for the caption class too and
  closes it, so back-to-back probes do not follow. The state of each class survives restarts (a state saved by the older single breaker is
  adopted by all three once). The log records each transition (`youtube gate open: class=... reason=... cooldown_s=...`,
  `half-open`, `closed`); URLs never appear in it. `GET /v1/status` shows each class (`youtube.classes`: `state`,
  `cooldown_remaining_s`, `strikes`) next to the combined `youtube.state`, and the engine chain (`asr.engines`: health, no URLs).
- **Audio instead of waiting.** While the caption class cools down or waits for its probe, or a caption fetch has just been refused
  (429, 403), the audio is usually still reachable (`media` is a separate class) and a speech engine can transcribe a 30 minute video in
  well under a minute. The request is then treated like "no captions" instead of "delayed", under the user's policy: with
  `auto_transcribe` allowing it and the video within `auto_transcribe_max_minutes` the transcription starts at once (`pending` +
  `transcribing`, `progress`, `estimate_s`; a length the client did not send is learned first with one paced `metadata` request,
  only while that class is healthy and not again for `transcripts.meta_retry_s`); otherwise it answers `needs_transcript` with `can_transcribe`, `estimate_s` and a message
  such as "Captions are temporarily unavailable from YouTube; transcribe the audio instead (~N s)?". This is never remembered (no
  "no captions" entry). "Delayed" stays for the cases where the audio cannot help: no engine serves the video, the video is live or too
  long, the `media` class cools too (a bot check blocks metadata and media together) or the problem is a network error rather than a
  limit. A transcript stored from the audio is kept: captions fetched later, even by a probe that was already in flight, never replace it,
  and a video with an `asr` transcript is not asked for captions again. In the other direction, stored captions that are still fresh
  (`transcripts.cache_ttl_s`) are kept and an expired captions row is replaced by the audio transcript; a transcription job whose
  result could not be stored fails (recorded, `failed`) instead of ending silently.
- **Problems of one video stay with that video.** A 403 or 410 on a caption or media URL and members-only, age-gated, private or
  unavailable videos are failures of that video (`transcript_status: "failed"` with a `reason`), remembered for
  `transcripts.video_failure_ttl_s` (15 min) so they are not re-fetched; they never touch the breaker.
- **Long downloads do not hold the gate.** Audio downloads take the gate only to start (a paced slot, released when the first bytes
  arrive), so a 20 minute download never stalls an interactive metadata or caption fetch. A video that yt-dlp reports as live or
  longer than `captions.max_duration_s` (3 h) is refused from the real info before anything is downloaded, and audio larger than
  `captions.max_download_bytes` is skipped.
- **Fewer fetches.** Clients upload the caption tracks they already hold (`POST /v1/videos/{id}/captions/client`, stored like a fetch with `origin = client`), so a watched video usually needs no yt-dlp request. A transcript is fetched at most once per `transcripts.cache_ttl_s` (30 days), concurrent requests share one fetch,
  and "this video has no captions" is remembered for `transcripts.no_captions_ttl_s` (3 days, then checked again). The second tier
  (inflation and answer analysis) runs only for videos with a title question or a clickbait score above
  `assess.tier2_clickbait_threshold`, at most `assess.tier2_daily_cap_per_user` (30) per user per day, only while the breaker is
  closed or probing, not for videos known to have no captions, and not while `max_background_queue` (5) background fetches are
  already waiting.

**A summary, insight or answer is never made from the title alone.** When no transcript can be had the API says why instead
(`transcript_status`, see the [contract](../ai/CONTRACT.md)):

| Situation | Response |
|---|---|
| 429, cooldown, bot check, network error, empty or incomplete YouTube answer, a caption file that parses to nothing, when the audio cannot stand in (below) | `status: "pending"`, `transcript_status: "delayed"`, a user-facing `error` ("YouTube is limiting transcript downloads; retrying in ~N min") and `retry_after_s`. Never cached as "no captions"; ask again after `retry_after_s` (a caption file that parses to nothing is held for `transcripts.empty_track_retry_s`, 15 min). |
| The caption API is limited (cooldown, probe out, 429/403 just now) and a speech engine can take the video while `media` is healthy | like "no captions" below, with the message "Captions are temporarily unavailable from YouTube; transcribe the audio instead (~N s)?": started by the policy (`pending` + `transcribing`) or offered (`needs_transcript`). Never `delayed`, never remembered. |
| Private, members-only, age-gated or unavailable video, 403/410 on its caption or media URL, too long or live | `status: "failed"`, `transcript_status: "failed"`, `error`, `reason`, `can_transcribe`. |
| YouTube lists no captions (from a complete yt-dlp answer) | `status: "needs_transcript"`, `transcript_status: "none"`, `can_transcribe`, `message` and `estimate_s`. The TV offers "Transcribe in background?". |
| No captions and the user's policy allows it (`auto_transcribe` `on_open`/`on_dwell`, video up to `auto_transcribe_max_minutes`, default 30) | the transcription is queued by the request itself and it answers `status: "pending"`, `transcript_status: "transcribing"`, `progress`, `estimate_s`. No question is asked. The side panel (`prompt=panel`) only does this for `on_dwell`. |
| The user said yes (or the policy did) | `POST /v1/videos/ID/transcribe` queues a job: audio through the gate (the original-language track at the lowest bitrate), ffmpeg, your ASR engines in chunks ([captions.md](captions.md)), stored as the transcript with source `asr`. Meanwhile summaries answer `pending` with `transcript_status: "transcribing"` and `progress`; afterwards everything works as with YouTube captions. |

`GET /v1/videos/ID/transcript` shows the state (with `job_id` only for your own job) and `GET /v1/jobs` lists your caption and transcript
jobs (`waiting`, `processing`, `ready`, `failed`). Jobs wait while the `media` breaker is open and run when it closes (a caption or metadata limit does not hold them back); a job that YouTube
keeps refusing is retried `captions.job_max_attempts` (3) times and then fails. Before spending effort on the audio a transcript job
asks YouTube once more for captions and uses them if they exist (ASR never replaces captions stored first, and captions fetched later never replace ASR). Videos that are live or longer than
`captions.max_duration_s` (3 h) cannot be transcribed (`can_transcribe: false`). With `force` (`POST /v1/videos/ID/transcribe?force=true`,
or `"force": true` for `POST /v1/videos/ID/captions`) the backend skips that caption check and builds from the audio even when captions exist;
a stored caption transcript is replaced, an existing ASR transcript is still `ready`. While a forced transcript job runs,
`GET /v1/videos/ID/transcript` answers `transcribing` even though the old captions are still stored.

A systemd service often lacks `deno` on its `PATH`: set `[youtube] js_runtime_path` (and `remote_components = ["ejs:github"]`) so yt-dlp
can solve YouTube's JavaScript challenge, see [captions.md](captions.md#youtubes-javascript-challenge).

If YouTube keeps blocking the host even at the default pace, raise `min_interval_s`, lower `tier2_daily_cap_per_user`, or set
`transcripts.cookies_file` (a credential: keep it private). Scratch directories under `data_dir/media` that a crash left behind are
removed at start when older than `captions.media_orphan_age_s` (1 h). Summaries created from the title alone by earlier versions are deleted
when the new version first starts.

Suggested production values for a home connection that was rate limited:

```toml
[youtube]
max_concurrent = 1
min_interval_s = 4.0
jitter_s = 2.0
[assess]
tier2_daily_cap_per_user = 30
```

## Media archive

Nothing downloaded from YouTube is thrown away, and nothing is downloaded twice. Every file a pipeline fetches (today: the
original-language audio of a transcription; later: low-res video for frame features) is kept in the **media archive**:
content-addressed by its sha256 under `[archive] path` (default `<data dir>/archive`, put it on a large disk), described by a
`media_archive` row per video — format id, codec, bitrate, language, original-track flag, size, sha256, fetch time. Identical
bytes are stored once; the scratch copy under `data_dir/media` is removed when the job is done, as before.

Pipelines read from the archive first: a job whose video is already archived never contacts YouTube for its audio (no gate wait,
the report shows "From the media archive"), and only a miss leads to a download, which the job then stores. Watched cuts read or
store a `kind=video` entry; `utubot media import <video_id> <file> [--kind video|audio]` adds an already-downloaded file without
network (the default kind is `video`, which is what the grid tests and offline benches use). Removing entries is
an explicit admin act — *Admin → Media archive* in the web UI (usage against the quota, one row per video with format, size,
sha256 and age, a *Remove* button) or `DELETE /v1/admin/archive/{video_id}` (`GET /v1/admin/archive` lists it). Unless the
opt-in eviction below is on, nothing in the archive is deleted automatically, and the scratch sweep of `data_dir/media` never touches
it.

Optional LRU eviction (`[archive] eviction = "lru"`, default `never`): a download that would start at or past the quota first frees the
least recently used entries (a `lookup` hit stamps `last_used_at`; an entry never read counts from its fetch time) until the usage is
below it, and a download stored while the usage is over the quota frees the least recently used entries it can (never itself) with
the same rule. Entries used within `evict_protect_s` (1 h; a job may be reading one) and the file just stored are never evicted; when
that is not enough the download is refused as without eviction. Turning it on is the owner's decision: the default keeps the "nothing
is deleted by itself" rule.

## Cache and failures

Everything generated or downloaded for a video is kept per video and reused: metadata, transcripts (captions or audio), HQ captions and
their pipeline stages, triage (keyed by the user's topics and that user's subscription state for the video), shared deep analysis,
summaries (key: video, prompt key, prompt content hash, language; the model is part of the content hash), condensed text, insights,
verdicts, and the media archive. Successes are never re-made while their key matches. Subscription state lives in `user_subscriptions`
(one row per user and video), never in the shared `video_meta` row.

Failures are the opposite, short-lived and always bypassable:

| What | Remembered for | Config |
|---|---|---|
| Language model busy (429/503, connection refused) | never | - |
| Other model failure of a summary, insight or answer | 2 min | `[summary] failure_cooldown_s` |
| Video that cannot be read (private, members-only, too long, ...) | 15 min | `[transcripts] video_failure_ttl_s` |
| Caption file that parses to nothing | 15 min | `[transcripts] empty_track_retry_s` |
| "No captions" (a complete answer, not an error) | 3 days | `[transcripts] no_captions_ttl_s` |

`POST /v1/videos/{id}/retry` (any signed-in user; the TV app's Retry action) drops every one of these memories for the video at once,
including "no captions", and keeps the stored successes.

Admin: `GET /v1/admin/videos/{id}/artifacts` lists what is stored for a video (per kind: rows, bytes, newest write) and
`DELETE /v1/admin/videos/{id}/artifacts[?kind=summary&kind=...]` removes the named kinds (all but the media archive when none is named;
`kind=archive` removes the archived media, as `DELETE /v1/admin/archive/{id}` does). Kinds: `metadata`, `transcript`, `captions`,
`triage`, `analysis`, `summary`, `condensed`, `insight`, `pipeline`, `verdict`, `archive`.

Without `eviction = "lru"`, the quota (`[archive] quota_bytes`, `0`: no limit) never frees space by itself. At `warn_frac` (`0.9`) of
the quota a warning is logged; at the quota new downloads are refused — the job fails with "The media archive is full; an admin must
free space in it (nothing is deleted automatically)" — while archived media keeps serving every pipeline. With `"lru"` the check first
evicts what it can, and a file stored over the quota is kept with a warning (it is never evicted right after its own store); the
job only fails when the protection window leaves too little to free. A download whose storage fails (the archive disk is out of
space or gone) fails the job and keeps the file in its scratch directory instead of deleting it.

## Users, pairing, devices

A *user* is a person (own settings, own prompt sets). On a server with no users yet, open the web UI and
create the first admin there (username and password); afterwards create more with `utubot user add NAME`
(token printed once, hash stored in `users.toml`), with *Admin, Add a user* in the web UI (a user without
a token that signs in with a password; `users.toml` gets a block with an empty `token_sha256`), or
declare them in `[[users]]` with `admin = true` for admins and `prime = true` for the prime class
(`utubot user prime NAME on|off` or the web UI for `users.toml` users). A person signs in to the web UI
with a password (`utubot user passwd NAME`, or the web UI) or with their token. Users declared in
`config.toml` keep their admin and prime flags there; the web UI changes them only for users that live
in `users.toml`.

TVs do not use that token. `utubot user pair NAME` (or *New pairing code* in the admin UI) prints a
single-use 6-digit code, valid 15 minutes. The TV posts it to `POST /v1/pair` and receives a separate
per-device token, so each TV is revocable:

```sh
uv run utubot user devices          # ids
uv run utubot user revoke DEVICE_ID
```

The shorter way is *TVs, Link a TV* in the web UI: it makes a one-time link and QR
(`<public_base_url>/enroll/<token>`, `enrollment_ttl_s` = 15 minutes). On the TV, *Import setup* takes
that link (or scan the QR) and applies the backend, update address, defaults and a fresh device token in
one step, without the 6-digit code. The link is spent on first use and pairs that one device; if the
account is at `max_devices_per_user` it is refused without being spent, so revoke a device and retry.

*Add a TV for someone else* (Admin page, or `utubot user add-tv SOURCE NAME [--key KEY ...] [--device NAME]
[--route tunnel|direct] [--revoke DEVICE_ID]`) makes a new account, copies only the chosen film keys
(Real-Debrid key, add-on address, tunnel address and its login) from `SOURCE` without showing them, and
gives one setup link for the TV. Its history, Stremio and YouTube stay separate. `--route direct` marks
that TV to skip the shared tunnel when the link is opened; `tunnel` lets the shared proxy apply.
`--revoke` removes an old device token of `SOURCE` (with its device-level keys and deliveries). No key
value is printed, logged or audited.

Pairing is rate limited and locks an IP out after repeated wrong codes. At most `max_devices_per_user`
devices per user. Each user makes their own codes and revokes their own TVs under *TVs* in the web UI.

A paired browser also says which extension version it runs: the extension sends
`X-Utubot-Extension-Version` on every call and the server keeps the last version and the time it was
reported on that device (`device_tokens.ext_version`, `ext_seen_at`). `GET /v1/admin/browsers` (admin only)
lists those browsers, newest report first, so a release can say whether the owner's browser has the new
version yet; a TV and the phone are not in it, and `utubot user devices` prints `ext <version>` for a device
that reported one.

`GET /v1/admin/apps` (admin only) serves the admin's Apps and devices view: the latest published version of
the phone, TV and extension channels (name, code, published time, notes) and every paired device, whether it
reported or not, with its name, kind, installed app version, last seen and a badge `up to date` or
`update available` compared with its channel (no badge when the channel has no published version; `unknown`
when the channel is published but the device never reported a version). Devices with an update come first. A
paired phone that never reported is listed as kind phone with `unknown` (and the page says its installed version
is not known yet); with no phone row the page still shows the plain sentence that the phone has not reported
its installed version yet. See "Apps and devices" in `ai/CONTRACT.md` for the response shape.

## Web UI

`GET /` serves a static, phone-first control page (plain HTML, CSS and ES modules under `ai-backend/src/utubot/web/`, no build step,
no external requests). Everything it shows comes from authenticated JSON endpoints; the shell itself carries no data.

| Section | What it does |
|---|---|
| Home | version, health, the YouTube gate (healthy, cooling down with the time left, probing), today's model calls and tokens, transcripts, deep-analysis quota, your jobs |
| Models | the model for each task (glance, summary, answer, triage, analysis), picked from the live model list; "Other model name" for anything unlisted |
| Prompts | defaults (side panel, long summary, language, background long summary), prompt sets (import from URL, refresh, edit JSON with validation messages), try a prompt on a video link or id |
| Filters | hide and mark topics as chips, thresholds as sliders, mark-only |
| Captions | the automatic-transcription policy, "transcribe this video" from a link, the job list with cancel and retry; every job links to its [detail report](#job-details) |
| TVs | *Link a TV* (one-time link and QR, the steps), linked devices with revoke, the TV settings kept on the server |
| Updates | the app version this server publishes, the newest GitHub release, the last `sync-github` run, *Apps and devices* (admin only: latest published phone, TV and extension versions with notes, and every paired TV, phone and extension with its installed version, last seen and update badge), and two histories: app versions (release time, notes) and backend deploys (time, real version, changes since the previous deploy) |
| Admin | users (add, set a password, admin flag, pairing code), *Add a TV for someone else* (new account, chosen film keys shared, one setup link, optional old pairing revoke), each user's settings and TVs, the [media archive](#media-archive) (usage, per-video entries, manual cleanup), the alias each feature runs on (last 7 days calls, tokens, estimated cost and median/p90 time, switched from the live model list; the choice overrides the config default for everyone and applies on the next call), and the LLM routing page (`#/admin/llm-routes`, `GET /v1/admin/llm-routes`): each `[llm.tasks.<name>]` route, the alias and fallback that serve it, its flags, and the last 24 hours' calls, p50/p90/first-token time, tokens, answering aliases and fallbacks/errors |

Screenshots (390 x 844 at 2x): [home](screenshots/webui/02-home.png), [models](screenshots/webui/04-models.png),
[prompts](screenshots/webui/06-prompts.png), [try a prompt](screenshots/webui/09-prompts-try.png),
[filters](screenshots/webui/11-filters-thresholds.png), [captions](screenshots/webui/13-captions-jobs.png),
[link a TV](screenshots/webui/14-tv-link.png), [updates](screenshots/webui/16-updates.png), [admin](screenshots/webui/17-admin.png),
[light theme](screenshots/webui/20-home-light.png), [job report](screenshots/webui/22-job-detail.png),
[its stage timeline](screenshots/webui/23-job-timeline.png), [a failed job](screenshots/webui/24-job-failed.png).
LLM routing: [admin card](screenshots/webui/llm-routes-admin-card.png), [desktop](screenshots/webui/llm-routes-desktop.png),
[phone](screenshots/webui/llm-routes-phone.png). `ai-backend/tests/webui_demo.py` serves the same canned data locally (mock LLM,
no network) and `docs/screenshots/webui/capture.cjs` takes them with Playwright.

### Job details

Every job in the *Captions* list (and `GET /v1/jobs`, via `detail_url`) opens a report: what was requested, what was done, what
happened and whether anything fetched the result. The page is `/#/jobs/ID`, the data `GET /v1/jobs/ID` (the owner of the job and admins
only; anybody else gets `404`). It shows

- **What was requested**: the video (id, title, channel, length, spoken language), the kind of job, who asked and from which client (a
  paired TV by the name it was linked under, "Web UI", or "API token"), the endpoint, why it was queued (asked for explicitly, or started by
  the automatic-transcription policy: `on_open` / `on_dwell`, side panel or not, the minutes limit), its priority and class
  (`normal` or `prime`).
- **What it produced**: the transcript (source, language, engine, model, size, the first 10 lines, a download of the whole text) or the
  captions track(s) (label, language, speakers, cue count, size, the first 10 cues, `.vtt` and text downloads).
- **Delivery**: which client fetched the result, how (the `.vtt`, the captions list, the transcript status, a summary, the panel summary,
  an answer, the downloaded text), how often and when last. A job that is `ready` but was never fetched says so, in the job list too
  ("Not fetched by any client yet"), which is how to tell that a TV never asked for its captions.
- **What happened**: a timeline of the stages with their duration and a status icon (done, running, skipped, warning, failed), refreshed
  every few seconds while the job runs and every 15 s afterwards.
- **Errors**, with the stage that failed, the cause and a scrubbed technical line; *Retry* (failed or cancelled) and *Cancel* (waiting),
  for the owner only.

The log is the `job_events` table: one row per event (`job_id`, `ts`, `stage`, `status`, `detail` JSON), written as the stage happens, so a
running job shows its progress and a crashed one shows where it stopped. A director's-cuts job adds `video`, `grids`, `describing`
and `in_line` to the stages below if it runs Watched. Stages: `queued`, `promoted`, `started` (attempt and time
waited, and the class), `in_line` (a normal caption or transcript job waiting for prime work: `reason`, `progress` and a message), `gate_wait` (the YouTube class and how long the gate held the job), `caption_recheck` (found, none, delayed or skipped and why; `found` also says how many YouTube word times (`words`) and which `caption_kind` (`manual|auto`) the stored captions have),
`audio_download` (format id, original/dubbed/unmarked track, language, bytes, length, seconds, and `source`: `downloaded` or `from_archive`),
`media_archive` (bytes and the sha256 prefix of what was kept; skipped when the audio came from the archive), `ffmpeg` (`audio_s`, `sample_rate`, and `start_offset_s` when the container placed the first audio sample away from time 0), `chunking` (chunks and their sizes), `asr` and `asr_chunk` (engine, model, seconds, characters, detected language per chunk),
`asr_wait` (an engine was still starting and was waited for: `engine`, `waited_s`, `attempts`, `outcome` = `ready|gave_up`; one per wait, shared by all chunks), `asr_fallback` (an engine gave up on a chunk, and why: `http_503`, `transport_timeout`, `unhealthy`, `engine_unavailable`, `language_mismatch`, `no_word_times` ...; `asr_chunk` also carries `word_timing`, `words` and `word_mode`), `asr_recheck` (a chunk heard in the wrong language, mostly made-up text or far sparser than the rest was listened to again: one event per attempt with `reason`, `action` `forced_language|smaller_window|next_engine`, `detected`, `expected`, `outcome` `replaced|kept|failed`, `flagged_share_before`/`after`; one with `action` `dropped` and `dropped_segments`, `dropped_s` when text that is not speech was removed; `skipped` = `budget|requests` when a re-listen was not done; `detected_after`; `asr` also carries `rechecked_chunks`, `unresolved_chunks`, `skipped_chunks`, `recheck_requests`, `hallucination_drops`, `dropped_s`, and `cache` = `not_stored_unresolved`), `stitching`
(seams, segments cut at overlaps, repeated words dropped), `separation` (the optional vocal separation before ASR, or skipped and why),
`word_timing` (after `asr`: whether the engine's word times were real, with the counts of words repaired — stretched, zero-length,
squeezed, out of order — and the number of silences used; `warn` when the engine returned no word times and the cue times are estimates),
`ref_check` (after `word_timing`, captions jobs only: the engine's word starts against YouTube's own word starts (or, without them, its caption rows' first words): `reference_words`, `anchors`, `anchor_share`, `median_s` (the engine's start minus YouTube's, so YouTube's lead is positive), `p10_s`, `p90_s`, `within_s` (share within `ref_agree_s` of the median), `source` = `words|rows`, `regions` = `[start_s, end_s, median_s]` stretches where the engine differs from the global median by more than `ref_region_off_s`; `ok`, `warn` when there are regions, `skipped` with `reason` = `no_reference|too_few_anchors|other_script`; it changes no times; the stored `captions.timing` keeps `ref_check` with `anchors`, `median_s`, `within_s` and the number of `regions`), `diarization` (only when `[captions] diarization` is enabled; ran, or skipped and why: no Hugging Face token, package missing), `cues`
(count, longest line), `align` (`mode` `silence`: boundaries moved to silences; `words`: cues built from word times, with the speech and
fill cue counts, `fill_from_words` (fill cues built from YouTube's word times) and `merged_short` (cues under `min_cue_s` joined to a neighbour); `captions_timing`: skipped, the caption cues kept as they are (no words, or estimated word times); `merge`: the legacy rule),
`sync_score` (after `align`: `speech_overlap`, `starts_in_silence`, `silence_share` of the finished cues against the audio, and `char_timed_cues`: cues whose times were shared over their text by character count, not taken from words), `proofread` (corrected
cues and how overflowing text was split: `split_exact`, `split_at_pause`, `split_by_chars` (no word times, so the time is by character count), `overlong`; or skipped: off, no LLM, or `translated` when the source pass is skipped because the translated text is proofread instead; per-batch warnings hang under it as `proofread_batch`; a translated track is proofread after translation, so the English output is proofread too), `text`, `translate` (the source and target language, `batches`, `retried`, `split`, `untranslated` (a batch with the wrong number of strings is retried once, then split in halves; a cue that still fails keeps its source text and the stage is `warn`; the job fails only above `translate_max_untranslated_share`), and the same split counts for translated text that does not fit a cue; skipped when the track
already is in the target language), `stored` (what was saved and
how big), `retry`, `finished`, `failed` (cause class, human message, stage) and `delivered`. A `delivered` row is added by the routes clients use (`GET /v1/videos/ID/captions`, the
`.vtt`, `GET /v1/videos/ID/transcript`, summary, insight and ask built from a transcript the audio made); the same client fetching the
same way again within `[captions] delivery_coalesce_s` (300) raises the `count` of one row instead of adding rows. At most
`[captions] job_events_max` (400) stage events are kept per job; queued, finished, failed and retry rows are always kept, and at most
`[captions] delivery_events_max` (50) delivered rows (past that, new deliveries are counted into the newest row: `count` and `merged` go up).

Nothing secret or signed is stored: details pass through `captions/events.py clean`, which drops keys that name a token, secret, cookie,
header or URL and replaces URLs, `key=value` secrets, bearer tokens and long random strings in any text with `[url]` / `[redacted]`.
Failure text is the scrubbed exception, never a raw yt-dlp message. Jobs from before the log existed get one synthetic event
("finished (no detailed log, created before event logging)") at the first start, so their page works.

### Sign-in and sessions

- **Password.** `utubot user passwd NAME` (or *Admin* / *Account* in the page) stores a scrypt hash (`[security] scrypt_n` 2^17, r 8, p 1: about 128 MiB and a few tenths of a second per
  hash, at most `scrypt_max_concurrent` at once). The parameters are part of each hash, so old hashes keep verifying and are hashed again with the
  current cost at the user's next successful sign-in. At least `password_min_chars` (10) characters. `PUT /v1/me/password` refuses a
  device-originated caller (a paired device's token, or a session a one-time web-login link made), so a TV's key cannot choose the password
  that opens the browser-only routes; the user-administration writes (`POST /v1/users`, `PUT /v1/users/{name}`,
  `PUT /v1/users/{name}/password`) refuse a device-originated caller the same way, so the admin surface cannot be used to choose one either.
- **Token.** The old way still works: paste the user token on the sign-in form. It is exchanged for a session
  (stored with `via "user-token"`, not device-originated); the page never keeps the token. A paired device's
  token (a TV's key) pasted into the form also signs in, but its session is stored with `via "device-token"`
  and is device-originated: the browser-only settings and secrets routes, `PUT /v1/me/password` and the
  user-administration writes (`POST /v1/users`, `PUT /v1/users/{name}`,
  `PUT /v1/users/{name}/password`) stay closed to it. The token itself keeps its own device channel and
  `Authorization: Bearer` for every endpoint except those. An unknown token still answers `401` with the
  generic token error.
- **Tailscale identity.** With `[auth] tailscale_identity = true`, a safe request (`GET`, `HEAD`, `OPTIONS`) from a loopback peer
  that carries `Tailscale-User-Login` signs in as the local user that login maps to in `tailscale_users`, and the page gets a normal
  session cookie. The header is ignored from any other peer, unmapped logins and unknown local users are refused, and writes still
  need the session's CSRF token. Enable it only on a tailnet-only listener; the public page keeps password and token sign-in.
- **Session cookie.** `utubot_session`, `HttpOnly`, `SameSite=Lax`, `Secure` whenever the browser reached the service over HTTPS: the
  request itself is HTTPS, or the peer is in `[security] trusted_proxies` and sent `X-Forwarded-Proto: https`. The server stores only the
  SHA-256 of the session id. A session lasts 30 days from the last use (the cookie is re-issued at most hourly) and at most
  `max_sessions_per_user` (20) exist per user. Changing a password signs the user out everywhere else. A session whose row stores
  `via "token"` (made by pasting any token before the device-token split, whose origin the row cannot tell) counts as
  device-originated from the first request after the deploy: the browser-only routes refuse it, and an owner who signed in with his
  own user token signs in again (a password or Tailscale sign-in is unaffected).
- **CSRF.** A write (`POST`, `PUT`, `DELETE`) authenticated by the cookie must carry the `X-CSRF-Token` header (a per-session value the
  page gets from sign-in or `GET /v1/auth/session`) and, when the browser sends `Origin`, the origin must be this server (the `Host`
  header or `server.public_base_url`). Requests with a bearer token need neither, since a browser never adds that header by itself.
- **Lockout.** Failed sign-ins are counted per IP address (`login_lockout_failures`, 5 in `login_lockout_s`, 15 minutes), per account
  (`login_user_lockout_failures`, 10) and globally (`login_global_failures`); a locked address, account or server answers `429` with
  `Retry-After`, even for the right password. An unknown user and a wrong password look the same (same message, same timing).
- **Behind a proxy** pass `Host` and `X-Forwarded-Proto` (the nginx example below does) and list the proxy in `trusted_proxies`, or the
  cookie is not marked `Secure` and every client shares one IP for rate limits and lockout.

### What the page can and cannot do

Every response carries a strict `Content-Security-Policy` (`default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'`,
no inline script or style), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`; `/v1/*`
answers are `Cache-Control: no-store`. The page builds its DOM with `textContent` only, so titles, prompt text and server messages
are never interpreted as markup. Provider API keys never leave the server: `GET /v1/models` reports `key: configured | missing |
not needed` and nothing else about them (admins also see the provider's base URL, without credentials).

## Per-user settings

`GET /v1/me/settings` returns one versioned document with the user's effective settings, only the values they changed (`overrides`)
and what applies when nothing is set (`defaults`). `PUT /v1/me/settings` changes some of them; admins use
`GET/PUT /v1/users/NAME/settings`. A write from a browser session must say which `version` it was made from (`428` otherwise) so two
open pages cannot overwrite each other; scripts using a bearer token may leave it out and merge their partial change. The wire format is in the [contract](../ai/CONTRACT.md#per-user-settings). The sections:

| Section | Settings |
|---|---|
| `models` | `glance`, `summary`, `answer`, `triage`, `analysis`: a model name or `provider:model` |
| `prompts` | `default` (Summary view), `panel_default` (side panel) |
| `filtering` | `hide_topics`, `mark_topics`, the five thresholds, `inflated_min_duration_s`, `answer_in_label`, `mark_only` |
| `summaries` | `language`, `auto_long` |
| `transcripts` | `auto_transcribe` (`off`, `on_dwell`, `on_open`, default `on_open`), `auto_transcribe_max_minutes` (default 30), `captions_translate_to` (subtitle language: a code such as `en`, or `off` to keep the spoken language; unset follows `[captions] translate_to`) |
| `cuts` | `cut_mode` (`quick` default or `watched`): the viewer's default director's-cut mode; a request can still choose the other mode |
| `voice` | `speech_alias`: the gateway speech alias used for this user's voice prompts; unset follows `[speech] alias`. A chosen alias must be one `GET /v1/speech/backends` lists |
| `analysis` | `analysis_speed` (`fast`, `balanced` default or `accurate`): how the analysis runs. `fast` takes the quickest healthy speech engine, longer audio chunks and no re-listen, a longer watch-along picture interval and the fast vision alias; `accurate` does the reverse (chunks never below 60 s, the interval never below its floor); `balanced` is the server's own configuration (`ai/CONTRACT.md`, "Analysis speed") |
| `tv` | `summary_delay_ms`, `summary_panel`, `auto_captions`, `update_checks` |

**Precedence**, for each setting, highest first:

1. the user's own choice (web UI or `PUT /v1/me/settings`, also `PUT /v1/me/policy` and the prompt-default calls), kept as a sparse
   override of only what they changed; `null` removes it again;
2. the user's `[users.policy]` entry (`config.toml` or `users.toml`);
3. `[default_policy]`;
4. the built-in default.

A setting still unset at that point follows the server setting it mirrors, so there is one place to change it for everyone:
`cut_mode` follows `[cuts] default_mode`; `speech_alias` follows `[speech] alias`; `auto_long` follows `[summary] auto_long`; `mark_only`, `summary_panel` and `auto_captions` follow `[setup.defaults]` (the values a
TV applies when it imports `/setup.json`); a task without a model follows its `[llm.<task>]` table (`glance` follows `[llm.glance]`,
else `[llm.summary]`); the prompt defaults follow `builtin/tldr` and `[summary] panel_prompt`. When a model is actually used a prompt's
own `model` (in the prompt set) wins over the user's model for that task, which wins over `[llm.<task>]`.

**One source of truth.** The policy fields (everything except the prompt defaults) live in the user's single override row of
`policy_overrides`, which `PUT /v1/me/policy`, the admin policy route and the settings route all write; the prompt defaults live
in `user_default` and `user_panel_default`, which `PUT /v1/prompts/default` and `panel-default` write. The settings document is a
view over them. Any change through any of these routes bumps `version`; a `PUT` that sends the `version` it read gets `409` when
someone changed the settings meanwhile.

**Models** are checked against the live list (`GET /v1/models`: every provider's `/models`, cached for 5 minutes, refreshable by
hand, models that appeared since the last list marked `new` for 3 days). A model that is not listed is refused unless an admin sends `"allow_unlisted_models": true` (the page offers "Use it anyway" to admins
only; anyone else gets `403`); the same goes for a provider whose list cannot be fetched. `PUT /v1/me/policy` refuses a `models` field
from a non-admin for the same reason.
Summaries made with a user's model are cached apart from other models (the model is part of the prompt's content hash); the shared
triage, insight and analysis caches are keyed without the model, so the first user to compute a video decides which model made it.
The triage key also carries the user's subscription state for the video; deep analysis is shared and independent of subscription.
Batches of the title triage are shared only between users with the same topics, the same subscription state and the same triage model.

**Transcript policy and TV settings** are stored and served now. The server acts on `auto_transcribe` and
`auto_transcribe_max_minutes` itself (a request that finds no captions starts the transcription, see
[captions.md](captions.md#transcripts-for-videos-without-captions)); the TV reads the other settings (and `settings_version` from
`GET /v1/me`) in a later app release.

## Per-user upstream

A user can bring their own OpenAI-compatible upstream for their cuts and answers, so those calls run on
 their key and budget instead of this server's. They store it with `PUT /v1/me/provider`
 (`{"base_url": "https://host/v1", "api_key": "...", "model": "..."}`; `model` is optional), read what is stored with `GET /v1/me/provider`
 (host, a short key fingerprint, never the key, and the pinned model when they set one, or `{"configured": false}`), and clear it with
 `DELETE /v1/me/provider` (back to the server default). `PUT` and `DELETE` require a browser session (cookie plus `X-CSRF-Token`) and answer
`403 {"error":"forbidden"}` to every other credential: a paired device's token, a config-file token, or a session a one-time web-login link made.
`GET` works with any token so a paired device can read the fingerprint. The key is needed to make the call, so it is
stored on the server, never returned in a response or a log line, exactly like the `[llm.providers]`
env-var keys. A base url that is not `http(s)://host` or an empty key is refused with `400`; a non-admin's base url must not point at a
private, loopback or otherwise internal address (SSRF) or it is refused with `400` too, while admins may point at a LAN upstream. Saving is
checked for reachability first: after those guards the server calls `GET <base_url>/models` with the caller's own key (`[models] timeout_s`,
default 10 s), so an upstream that is down, answers an error or returns something that is not a model list is refused with `400`
 ("the upstream is unreachable: …") and nothing is stored — a previously stored upstream stays as it was. So a temporarily unreachable upstream
  cannot be saved at all, and the message never repeats the address or the key. The same model list checks the optional `model`: when set it is trimmed, a name
  with any whitespace is refused first (`400`, "the model name must not contain spaces") and must be one of the ids that list served, else `400`
  ("the model '<name>' is not listed by the upstream") — in both cases nothing is stored. When empty (the default) the caller's calls send the server's alias, as before;
  when set, every call they make on their upstream sends that name exactly as listed, colon and all (`llama3.1:8b` stays whole). The key is stored on the server; in the
secret store (`[security] secrets_key_env`, default `UTUBOT_SECRETS_KEY`, AES-256-GCM) when a master key is
set, and stays as-is otherwise; the 0600 database file is the only protection in that case. The database file is owner-only (0600); keep
backups of it equally private.

Their calls still run under their own limits: `user_budget_usd` (`[usage]`, a daily UTC cost ceiling for calls on their own upstream,
`0` = unlimited) is checked before each send and a `UserBudgetError` surfaces as `429` with a `Retry-After`; the ceiling counts own-upstream
calls only, priced at `own_upstream_price_usd_per_million` (default `0`: unpriced, so an unpriced user is never blocked and the ceiling is
never reached — set the price to make the ceiling work). `user_requests_per_min` (`[usage]`) caps their requests, on any upstream, and also
returns `429`. Either limit may be overridden for just one user in `users.toml` (`user_budget_usd` / `user_requests_per_min`), which caps only that
user. Background jobs claimed by the worker run with their owner bound, so the model calls they make are charged to that user's daily budget
and run on their own upstream, not the server default. The router sends their calls to their upstream (the model they pinned when they set one, else the
requested one, any `provider:` prefix dropped since the endpoint is fixed) and falls back on the server default when they have none. Shared captions use the server's model, not your upstream: a caption track is shared by everyone who watches the video, so its proofreading and translation are paid and done by the server.
The per-user slot pool size is set by `upstream_max_concurrent` and `upstream_reserved_interactive` in `[llm]` (defaults 2 and 1); a value below the minimum is refused at startup.

The admin page shows each user's own upstream and their own-upstream cost/calls for the day (calls on the server default are the owner's
spend and are not counted), and over the last `[usage] window_days` days; both `GET /v1/users`
and `GET /v1/admin/users` include a `provider` (host + key fingerprint, or `{"configured": false}`), a `usage` (`{cost, calls, day}`) and a
`usage_window` (`{cost, calls}`) per user.

## Director's cuts

A director's cut is a model-picked list of the parts of a video worth keeping; the TV app skips
the rest with its sponsor-skip engine, and the phone can judge a cut from its parts list before
the TV plays it. Requests start on the TV ("Director's cut…" in the video menu, or "Describe on
phone…" which shows a QR code) or on the phone (the Cuts tab, paste a link, pick a preset chip
or describe the cut). Wire details: [../ai/CONTRACT.md](../ai/CONTRACT.md#directors-cuts-addendum-2026-11-20).

A cut's mode resolves in order: its own explicit `mode`, the owner's stored default for the
video's channel, the `cuts.cut_mode` setting, then `[cuts] default_mode`; the answer says which
rule decided (`request`, `channel`, `user` or `server`). A default `watched` that is unavailable
runs `quick` and still reports its rule.

The owner can store a default per channel from the TV cut sheet or the Cuts tab: the web UI lists
every channel seen in their cut requests, with its current override and a `quick` / `watched` /
"follow the user" choice. Clearing it falls back to the user's choice, then the server default.
Channel overrides belong to one user and need the video's `channel_id` (the clients send it with
the video facts). `GET|PUT|DELETE /v1/cut-channels` edit them.
`GET|PUT|DELETE /v1/cut-channels` edit them.

Cut studio (UTB-529, `[cuts.studio]`): the web page `#/studio` reads how a cut was made. Every cut of a video sits on one timeline; a cut shows
its instruction, the frames the picture model saw (192 px thumbnails, four per scene) with its description of each scene, and every model call
(prompt as sent, reasoning when the provider returns it, raw and parsed answer, tokens, time). A box searches video titles, cut prompts, frame
descriptions and model answers (SQLite FTS5). Calls and thumbnails are kept `retention_days` (30) and then deleted; the cuts stay. About 4 KB
a thumbnail, and a 15 scene watched build is about 0.3 MB. Routes: `GET /v1/studio/videos`, `/search`, `/videos/{id}`, `/requests/{id}`,
`/calls/{id}`, `/frames/{video}/{sha}/{t_ms}.jpg`; all need a signed-in user and show only that user's videos.

Automatic cuts (UTB-521, `[cuts.auto]`): a film's Trailer when its details open on the TV (switch `cuts.auto_trailer`, default on) and the
cut presets of a channel's rule for its new videos (web Settings, Director's cuts). They are background requests: they queue behind every
cut a viewer asked for, give their model slot to a waiting viewer between two model calls, hold no build seat and do not count against
`max_queued_per_user`. New videos are found when a device first shows them (a feed answer or an opened video), because the server never
polls YouTube; `GET|PUT|DELETE /v1/auto-cuts/channels` edit the rules, `POST /v1/videos/{id}/auto-cuts` asks for a film's Trailer.
They are generated, not applied (UTB-1251): a cut built by one of them is never the `selection` of a video, so the video starts uncut and
the cut is offered until the viewer picks it.

- Requests are rows in `cut_requests` (`waiting` → `building`/`needs_transcript` → `ready`/
  `failed`, or `dismissed`); the phone queue is `GET /v1/cut-requests`, the TV long-polls
  `GET /v1/cuts/{id}`. The QR target `GET /cuts/{id}` redirects into the web UI's cut sheet.
- Your cuts: `GET /v1/own-cuts[?video_id=]` lists the described cuts, one entry per description (`cuts`, and with a video also `elsewhere`, the descriptions of other titles to use on it); `PUT /v1/own-cuts/{key}` renames one; `POST /v1/videos/{id}/own-cuts` with `{"keys": [...]}` queues several at once, each with its own request.
- The viewer's choice is kept per `(user, video)` in `cut_choices` (a preset, a typed request, or
  `off`); the preset used last is kept per user in `cut_last_presets`. A video opens with the
  choice, else with the last-used preset when it has a ready cut here this viewer asked for (or
  chose); otherwise `GET /v1/videos/{id}/cuts` returns no `selection` and the TV offers the ready
  cuts. Only a cut request **the viewer made** remembers its preset/request as the choice (and a
  preset as the preset used last); a background (automatic) request remembers neither, so a cut it
  built is never a selection: the video opens uncut and the cut is offered until the viewer picks
  it (UTB-1251). A ready cut is shared, so the last-used preset alone never applies a cut another
  viewer had the server build for the same film (UTB-1322). The TV records a cut applied from its
  player or picker with `PUT /v1/videos/{id}/cut-choice`.
- Builds are their own async tasks (never the caption worker's queue) with a per-user cap
  (`[cuts] max_active_per_user`). A missing timed transcript queues a transcript job and the
  build shows `needs_transcript` until it lands (10 min, then it fails with a plain reason).
- The engine merges caption fragments into numbered sentence-like units (`[cuts]`
  `unit_max_pause_s`/`unit_max_s`; rolling auto-caption repeats are dropped), sends them with
  title, chapters and duration to the `[llm.cuts]` model, and validates its kept unit ranges:
  one repair round, then gap merging (`merge_gap_s`) and short-part dropping (`min_part_s`) on
  the model's own boundaries clamped to the video, padding (`pad_before_s`/`pad_after_s`), and
  the keep guards: `min_keep_frac` ("would remove almost everything") refuses except for a cut
  with a target length, the `short_presets` (a targeted answer or demo may be short) and a
  described cut whose brief names what to keep, and
  `max_keep_frac` ("nothing to cut") refuses only a typed prompt without a target: a named
  preset is a removal instruction, so keeping nearly all of the video is a valid result. A removal preset puts the
  result in the cut's `summary` ("Removed 1:12 of filler, 2 % of the video"), and the no-filler presets name the
  largest removed categories ("Removed 9:40: tangents 5:10, repetition 3:00, plugs 1:30") when the model gives a
  breakdown; when nothing is removed the summary says so ("No filler found") and the request is still `ready`.
  "No filler" has two strengths: the standard removal and a tighter one that also cuts tangents, repeated points,
  examples that only illustrate something already said, Q&A answers that repeat the question, and long thank-yous.
  Above `tight_suggest_after_s` (30 min by default) the tight preset is listed first and marked suggested; the
  suggestion only orders and marks it and never builds or applies a cut. A failed
  request never blocks a new one: asking for the same preset again builds a fresh request and
  keeps the failure in the history (the picker shows it with a Retry). One finished cut is
  shared per (video, preset or prompt, model, transcript) cache key, so a second identical request is
  instant; a changed transcript invalidates it.
- Long videos: a transcript that fits `[cuts] max_input_tokens` goes in one request. Set that
  value to about 80% of the context of the `[llm.cuts]` alias (the default 80000 suits a
  100k-token alias; a small local model needs a lower one). A longer transcript is cut by
  map/reduce: excerpts of at most `map_chunk_tokens` (starting on chapter boundaries where
  there are chapters, `map_overlap_units` shared with the previous excerpt) are asked in parallel
  (`map_parallel`, further capped by the provider's limiter) to apply the task to their own text,
  with their share of the target length; one final call over the candidates (id, time range,
  label, rank, `reduce_excerpt_chars` of text) picks the cut with the usual rank selection.
  Candidates that do not fit one call are narrowed in rounds (`max_reduce_rounds`). A failed
  excerpt is retried once, then the cut fails naming the part. Typed prompts keep their meaning:
  the map collects candidates for the prompt, the reduce applies it. A preset with no target
  length (`cut-demo`, a saved preset with no length) would otherwise let every excerpt stand for
  all of itself, so each excerpt is limited to its share of `map_max_keep_frac` (default 0.90) and
  the final choice is trimmed to that maximum, keeping the highest-ranked parts; the model still
  chooses what to keep. Each excerpt's decision is logged (kept and removed seconds, part count),
  and the final `reduce` event carries the kept seconds and the target or cap.
- Old near-full long cuts are repaired once: on start (unless `[cuts] repair_on_start` is false)
  and with `utubot cuts repair [--dry-run]`, a cut built by an older cut algorithm
  (`algo_version`) that kept over `repair_near_full_frac` (default 0.90) on the map/reduce path
  with no target length is superseded — its request leaves the queue and its cut row is deleted —
  and the same user, video and preset (or typed prompt) is queued again. Rebuilt cuts carry the
  current algorithm version, so a repaired cut that legitimately keeps a high share is never
  queued again. The command prints each old kept share and the new request id.
- **Watched** is opt-in picture analysis, chosen with mode `watched` (Quick is the default). It
  stores a small video copy (`bestvideo` at most 360p, up to 90 minutes/1 GiB) in the media
  archive, samples 2x2 grids with `ffmpeg`, and describes each grid with `[llm.cuts_vision]`
  (`[cuts.watched]` holds every threshold). Descriptions are cached per video and video
  description; a later preset for the same video reuses them, but each preset's editor prompt is
  built again. A silent stretch over 4 s becomes a `(no speech)` unit, so a silent demo can be
  kept by id. Boundaries may move outward up to 1 s to a real shot cut, never across a speech
  unit. One Watched build runs at a time per server; a second request shows `in_line` and waits.
  A request waiting for its transcript does not hold that slot: the transcript comes first, then
  the slot is taken.
  A grid/video cache is invalidated by a new video file or a transcript change, not by a preset.
  The watched editor reuses the target-length rank selection of Quick (the model is asked for a
  target and the server drops the lowest-ranked parts until it fits). When the answer is still under
  the length band after the one retry, a Watched build accepts it at `[cuts.watched]
  short_accept_frac` (0.75) of the target and records a warning; below that it refuses. A scene
  description longer than the asked 240 characters is shortened at a word, not rejected.
- **Watched failures offer Quick.** Over 20 % unseen scenes, a busy/absent vision endpoint, an
  over-limit video, low disk, a too-slow estimate (over `describe_s_per_grid_max` per grid) or
  the 1-hour build deadline fail the request with a plain reason; the request carries
  `fallback` = the same preset's Quick state, so the app can build Quick in one press. Quick
  itself never carries a fallback. The app can choose the mode per picker session; the viewer's
  default is `cut_mode` in Settings (web UI), following `[cuts] default_mode`.
- The stages of a build are in its job report (kind `cuts`): `transcript` → `model` →
  `checking` (long videos: `transcript` → `map` → `reduce` → `checking`; `map` events carry
  `done`/`of`, and the request document's `progress` mirrors them); Watched runs `transcript` →
  `video` → `grids` → `describing` → `model` → `checking` (cached stages report `skipped`), and a
  queued watched request shows `in_line` while another build holds the one slot, and any normal build shows `in_line` (`reason` `priority`) while it waits for prime work. The job page
  shows `progress`/`eta_s` and the new stages, with the model's raw answer trimmed into the row.
  Cut jobs never appear in the caption worker's cancel/retry paths — a cut is retried or
  dismissed from its cut sheet. Admins can read the newest TDT with
  `GET /v1/admin/videos/{id}/tdt`; removing the archive entry drops its watched caches too.
- A description typed on the cut sheet can be saved as the owner's own preset (phone only in
  v1): `POST /v1/cut-presets` stores it in the user's `cut-presets` prompt set, so it becomes a
  chip on later sheets and a row of the TV picker; `GET` lists them and `DELETE` removes one.
  The same name and description replace the earlier copy; at most 20; built-ins cannot be
  deleted here. The set stays out of the summary prompt pickers.
- Built-in presets are not a black box: `GET /v1/cut-presets/builtin` lists each with its full
  instruction (and, read-only, the shared editor rules), `PUT /v1/cut-presets/builtin/{id}` stores
  the user's own text, `DELETE` resets it. Overrides live in the same `cut-presets` set and are
  per user; the cut cache version is the hash of the effective instruction. The web Prompts and
  Cuts pages mark edited presets. `cutbench` keeps the shipped defaults.
- The web UI is installable (manifest `/manifest.webmanifest`, icons `/ui/icon-192.png` and
  `/ui/icon-512.png` rendered from `/ui/icon.svg`) and takes Android's YouTube Share button:
  the manifest's `share_target` is `/shared`, and `/sw.js` keeps the shared link in the Cache
  API before redirecting to the Cuts tab, which turns it into a waiting request. The server
  never receives the shared POST; manifest and worker are public static files. The Share target
  needs **HTTPS** and an **installed** app: Chrome builds a WebAPK only from an installed PWA,
  and a home-screen shortcut is not enough. If the menu says "Install app" but YouTube's Share
  sheet still lacks u·tubot, check Chrome's install prompt and the PNG icon sizes on the phone.
- The Cuts tab loads its queue even when the service worker does not register: taking a shared
  link waits at most 1.5 s and the queue and its poller start before that. Chrome with site data
  blocked, Firefox private windows or a proxy that does not pass `/sw.js` must not leave the
  tab blank.

**Choosing the model**: `[llm.cuts]` has no default on purpose — quality matters and the
feature stays off until an alias is named. Score the available aliases offline against the
test set (6 hand-marked transcripts and 19 requests, must-keep/must-skip spans, no network):

    cd ai-backend && uv run python scripts/cut_bench.py --list --base-url http://gateway:8787/v1
    uv run python scripts/cut_bench.py --model <alias> --base-url ... --api-key-env KEY_ENV
    uv run python scripts/cut_bench.py                           # every alias the endpoint serves

The key is read from the named environment variable and never logged. Past measurements live in
`ai-backend/fixtures/cuts/` (the 2026-11-20 pick: `fast`; the 2026-11-29 local-engine
measurement, the production switch and the table of what to expect: `CHOICE-2026-11-29.md`).

The bench sends what the backend sends (`max_tokens` 2500, `reasoning_effort` none) and stops the
run when an answer comes from an engine that is not a local one (the gateway's engine header
(`--engine-header`, default `x-gateway-engine`) against `LOCAL_ENGINES`; `--local-engine NAME` adds
one), so an eval never scores a cloud model by accident. `--allow-cloud` scores a cloud model on
purpose. `--real-db COPY.sqlite --real VIDEO_ID:PRESET[,PRESET]` runs real transcripts of a
read-only copy of the server database (no marks: read length, parts, failures and time).

**Local by default, cloud on purpose.** `[llm.cuts]` names a local-only alias and has no cloud
fallback; so does `[llm.cuts_vision]`. A cut request may name another alias in `model`
(`POST /v1/videos/{id}/cuts`) when `[cuts] choosable_models` lists it; that request runs on it with
no fallback and its cut is stored and cached under that model, apart from the default one. The
admin's per-feature override of the `cuts` feature still replaces the default model. After the
default model changes, `[cuts] reuse_models` keeps the cuts an earlier model made showing as ready.

## Processed videos

The TV's *Processed* section lists what the owner has recently processed, so the server keeps a
read-only view over rows it already has rather than a new history table. Wire details:
[../ai/CONTRACT.md](../ai/CONTRACT.md#processed-videos-addendum-2026-11-23).

- `GET /v1/processed?limit=50` (default 50, at most 200) answers `{"videos":[...]}`, one item per
  video, newest last change first. The limit counts videos, not the caption or cut entries under
  them.
- A video comes from the caller's caption jobs (`jobs`, kind `captions`) and their cut requests
  (`cut_requests`). Another user's jobs and cuts are never combined into this view; a dismissed
  cut request is not listed, and a video with only dismissed requests is absent.
- `captions` lists each caption job in the client-facing states `waiting`/`processing`/`ready`/
  `failed`/`cancelled` with language, translation target, progress and error. `cuts` lists each
  request with its state, `preset_id`, the built-in or saved preset label (null for a typed
  prompt, which rides in `prompt`) and error.
- `summary` is true when any stored summary exists for the video; summaries are shared per video.
- `updated_at` is the newest change among the item's caption jobs and cut requests. The title
  comes from cached video metadata, else the newest caption job's title. The thumbnail is the
  cached metadata URL, else YouTube's standard `mqdefault` image for the id. Nothing is stored
  for this endpoint.

On the TV, a tile's second title says what is ready there ("HQ captions: ready • Cut ready: Only
the demo • Summary ready") or where unfinished work stands. Opening a tile plays the video through
the usual playback path, selects its HQ captions even when *Select HQ captions automatically* is
off, and opens with the cut the viewer chose for that video (or the preset used last when it has a
ready cut here); with no such cut it offers every ready director's cut with one Apply each (the
player's cut controller, as at any video start).

## Episode lists of a series

The server keeps the episode list of each series it is asked about (`GET /v1/films/episodes/{title_id}`), read from the same
catalogue as the TV (`[films] meta_url`). Each row carries the episode's name, air date, a short synopsis, its own IMDb id, its
runtime in minutes and a still address (the synopsis is cut to `[films] episode_synopsis_chars`, 500, and 0 keeps it whole; a still is
kept only as an https address). It also carries a score, its source (`IMDb` or `TVmaze`), the vote count and guest stars (name and role,
first 10); an absent score or vote count is null, never 0. TVmaze (`[films] tvmaze_url`) fills a missing synopsis with its HTML removed
and carries the episode's TVmaze score; the IMDb score wins when known. Episodes match by the series IMDb id plus season and episode;
names that differ clearly do not match. TVmaze is asked slowly (at most `[films] tvmaze_max_calls`, 20, calls in `tvmaze_window_s`, 10 s)
and cached for `tvmaze_cache_days` (30); guest stars are asked only when an episode page opens (`?season=&episode=` or
`/v1/films/episodes/{title_id}/{season}/{episode}`), and a slow or failed ask delays the page by at most `tvmaze_timeout_s`. The IMDb score and votes of the owner's series and
their episodes come from IMDb's daily files (`[films.ratings] imdb_ratings_url`, `imdb_episode_url`): a daily pass checks free disk
(`imdb_min_free_bytes`) first, streams both files keeping only rows of series in the owner's lists, deletes the downloads and records the
error on failure. The TV's series screens show the four catalogue details, and ask this route for the selected episode's synopsis, score with its source and guest
stars ([../ai/CONTRACT.md](../ai/CONTRACT.md), "Episode details on the TV"); `votes` is not shown. The
list is refreshed when a series progress
row is written and the list is missing or a day old, and by the daily pass that also refreshes the library. A failed fetch keeps the
list that was there. Tunables:
`[films] episodes_max_age_s` (a day), `episodes_retry_s` (an hour) and `episodes_kick_max` (5 background fetches per progress write). The tables are in the one database file, so the backups
above cover them. Credits: TVmaze and IMDb in the app's About. Contract: [../ai/CONTRACT.md](../ai/CONTRACT.md), "Episode lists on the server".

## Continue watching

`GET /v1/films/continue` is the Continue watching list of the signed-in user, computed on the server by `derive_continue` (`ai-backend/src/utubot/film_continue.py`) from the progress rows, the watched states and the stored episode lists. It returns the newest 100 cards (`more` is true when others are left out) and the titles it hides, each with its reason. `seq` and a strong `ETag` let a client skip an unchanged list with `If-None-Match`. A series whose list is missing starts a background fetch and is shown as `finished_unknown` until the list exists. A live row of a video shorter than two minutes (an error clip pulled from Stremio) never anchors a card; a title with no other anchor is hidden `below_floor`. Contract: [../ai/CONTRACT.md](../ai/CONTRACT.md), "Continue watching on the server".
A paired TV that fetches the list (a `304` too) is recorded in `film_continue_seen(user, device_id, seq, at_ms)`; a caller without a device token is not. `behind` names the devices whose stored `seq` is below their user's newest progress `seq` for longer than `[films] continue_seen_wait_hours` (24 hours) and that were used since that change; a revoked token or a device not used since the change is off. The admin Services page shows one plain line per such device ("TV living room shows a list from 2 days ago"). It never changes a progress row.

## Scores of a film or series

`GET /v1/films/ratings?ids=<IMDb ids>` answers the IMDb score (out of ten) and the Rotten Tomatoes ones (whole percents) of the titles a
screen shows. The IMDb score and votes come from IMDb's daily files (`[films.ratings] imdb_ratings_url`, `imdb_episode_url`) kept for the
series in the owner's lists, with no key, and win when known; the IMDb scores are still answered without a key. The Rotten Tomatoes ones
and the rest of a title's facts are read from one public ratings service (`[films.ratings] url`, OMDb by default) by IMDb id and kept in
`film_ratings` for `ttl_s` (a month); a title the service does not know, or one whose fetch failed, is asked again after `retry_s` (a day).
The service needs an API key: `[films.ratings] api_key_env` names the environment variable that holds it (`UTUBOT_OMDB_API_KEY` by default)
— the key is never in the config, never logged and never sent to a client; without a key and without an IMDb row the route answers
`{"enabled":false,"items":[]}` and the films screens show no score. Only the IMDb id leaves the server. Tunables: `[films.ratings] max_ids`
(120 per call), `max_parallel` (6 at a time), `timeout_s` (10 s); IMDb daily files: `imdb_min_free_bytes`, `imdb_max_download_bytes`,
`imdb_timeout_s`, `imdb_max_age_s` (a day), `imdb_retry_s` (an hour). Contract: [../ai/CONTRACT.md](../ai/CONTRACT.md), "Scores of a title:
IMDb and Rotten Tomatoes".

## Subtitle sync of a film

The TV can ask the server to align one of a film's listed subtitles with the stream: the server listens to a few sampled
windows of the film through the guarded seek proxy, hears what is said, matches the words against the subtitle's cues and
answers one verdict (`ai-backend/src/utubot/subsync_service.py`). `POST /v1/films/subtitles/{id}/sync` starts the job and
`GET /v1/films/subtitles/{id}/sync` answers its state; the wire, the verdicts and every line the server can answer are in
[../ai/CONTRACT.md](../ai/CONTRACT.md), "Subtitle sync". Nothing of the film is changed on the server and no sound is
stored: what is kept is the heard words with their times, per film file (`film_audio_evidence`), and the verdict per
subtitle file (`film_subtitle_sync`), both shared by all users and both in the one database file the backups above cover.

One job runs at a time (`[films.sync] max_jobs`, 1): a second film is answered `busy` (409) and the same release joins
the running job. The limit of one job is `[films.sync] max_bytes` (2 GiB of film bytes through the proxy),
`window_timeout_s` (45 s for one window's ffmpeg run) and `job_timeout_s` (180 s for the whole job); the evidence of the
last `evidence_max_files` (200) releases is kept and the oldest goes. The fit's own rules — when a shift is confident,
when the file is a different cut, the dead band around zero, the frame-rate ratios and the confidence levels — are the
twenty-two fit keys of `[films.sync]` (`min_anchors`, `min_windows`, `inlier_share`, `tolerance_s`, `scale_gain`,
`cut_spread_s`, `dead_band_ms`, `max_offset_s`, `max_median_error_ms`, `scale_min`, `scale_max`,
`scale_snap_tolerance`, `scale_min_windows`, `free_scale_median_ms`, `high_windows`, `high_windows_short`,
`short_film_s`, `high_anchors`, `high_p95_ms`, `heldout_share`, `medium_anchors`, `medium_median_ms`; every one
with its default in `config.example.toml`).

The stream's address reaches the server in the request body only: it is kept in memory for the job, never stored, never
logged and never echoed. One log line per finished job carries the seconds, the bytes read, the windows, the anchors and
the verdict — `subtitle sync done: 12.3s 481234B 3 windows 36 anchors shift` — and no address.

`uv run python scripts/try_subsync.py <file_key> <subtitle.srt> [--shift-ms N] [--scale F]` fits a stored evidence row
against a subtitle file and prints the verdict and the offset, reading no film and contacting nothing: the proof that the
fit and the stored evidence agree.

`GET /v1/films/subtitles/fit?source_key=&file_name=&size=&lang=&duration_ms=` scores every subtitle of the picker's list
against the evidence already stored for that release, reading no film byte and running no speech engine: the heard words
are matched against each subtitle's cues and fitted, and each verdict is stored in `film_subtitle_sync` as the sync of
that file would store it. The answer is `{"evidence": false, "subtitles": []}` when nothing was heard of the release yet,
else `{"evidence": true, "best": <id|null>, "subtitles": [{"id","verdict","offset_ms","scale","confidence","anchors"}]}`,
`best` being the confident `in_sync` or `shift` with the most anchors (a subtitle whose file cannot be downloaded is
`uncertain`). The wire is in [../ai/CONTRACT.md](../ai/CONTRACT.md), "Subtitle sync".

## Web settings

`[settings_sync] enabled = true` switches on the Settings page of the web UI and the TV's settings sync (plan
`ai/WEB_SETTINGS_PLAN.md`, wire in `ai/CONTRACT.md` "Web settings"). Off by default: the routes answer 404 and nothing else changes.

- The page is a short list of pages (General, Films and Stremio, Director's cuts, Summaries and captions, Filters, TVs, Advanced, History) with a search over all of them; the page of a setting follows from its schema group and `advanced` flag (`pageOf` in `web/ui/js/pages/settings.js`).
- Every setting is named once in `ai/settings/schema.json` (packaged as `utubot/settings_schema.json`). The page and the TV read it;
  `GET /v1/settings/schema` serves it.
- The database gains tables only (`settings_values`, `settings_rev`, `device_settings_state`, `settings_audit`, all
  `CREATE TABLE IF NOT EXISTS`); no existing column changes, so an older backend opens the same file. Switching the setting off
  removes the routes and leaves the stored values in place.
- A TV keeps its own value per setting if it has one; a change you make on the web for all your TVs does not replace it ("Use my
  default" on the page removes it). The first time a TV syncs it sends its current values, so nothing on it changes.
- `[settings_sync]` also has `audit_days` (180), `audit_max_rows_per_user` (5000), `max_changes_per_post`, `max_body_bytes` and
  `history_max`.

## Voice prompts

The phone records a spoken cut description and posts it to `POST /v1/speech`; this backend sends
the audio on to the gateway's `POST /v1/audio/transcriptions` with `[speech] alias` and returns only
the text. Nothing is stored locally, and the log keeps the client, alias,
bytes and duration, never the audio or the words. Wire details:
[../ai/CONTRACT.md](../ai/CONTRACT.md#voice-prompts-addendum-2026-11-21).

- `[speech] alias` names the gateway's transcription alias; without it the sheet's mic says
  "Speech is not configured on this server; type the cut instead." and `GET /v1/me` features
  carries `"speech": false`.
- `GET /v1/speech/backends` (any signed-in user) lists the speech aliases the gateway offers (its `GET /v1/audio/models`, cached 30 s) with the engines behind each and whether the alias balances load; `listed` is false when the gateway cannot be asked (an older gateway), and the list then holds only the alias in use. A user picks one in the web UI under Advanced, Voice backend (`voice.speech_alias`); the Services page can reuse the same route. Failover and balancing between engines happen inside the gateway, not here.
- `[speech] stop_phrases` (default `["send it jarvis", "goodbye jarvis"]`) names the phrases that end a
  hands-free capture: the last words of a transcript that match one of them (the name word tolerates
  small spelling slips, `jarvus`) are removed by `stopphrase.strip_stop_phrase` before the text is used.
- The upload has its own cap (`[speech] max_upload_bytes`, 8 MiB default) because the global
  `security.max_body_bytes` (256 KiB) covers JSON bodies only; oversize answers `413`
  `"request too large"` before the form is read.
- A per-user rate limit (`[speech] per_user_per_min`, 10 default) stops a retry loop. Upstream
  busy (`429`/`503`/`504`), timeouts and transport failures (the gateway unreachable) answer `503
  "Speech service is busy, try again or type it."`; other refusals answer `502 "Speech could not
  be transcribed, try again or type it."`. The forwarded file part gets an extension from its
  content type when the client sent a bare filename (STT servers often pick the decoder by it).
- The text lands in the description box and stays editable; the phone never sends it itself.
  `[speech] max_record_s` (50 default) is the recording limit the sheet reads from `GET /v1/me`; `[speech] long_record_s` (120 default, `speech_long_s`) is the TV's describe-a-cut recording. A WAV longer than `[speech] chunk_s` (45 s) is cut at quiet points, transcribed piece by piece and joined, so the engine's limit never shows.
  The gateway route's oMLX whisper refuses a chunk over about 55 s (upstream `500 "Engine not
  started"`), so one recording stops below that; a longer description is
  spoken in several taps and the answers append to the same box. The phone sends the whole
  recording as one file, so keep the configured limit under 55 s.
- The page's `Permissions-Policy` allows the microphone for its own origin (`microphone=(self)`);
  camera and geolocation stay off. The microphone is requested only when the owner taps Speak.
- ffmpeg is needed on the gateway host when the phone's webm/opus cannot be passed through
  (the gateway documents the format matrix).

## Voice control

Plan: `ai/VOICE_CONTROL_PLAN.md`. Checkpoint 1 is the backend half only: consent per device, the command history, retention and the
addresses clients read. It is off by default (`[voice] enabled = false`): the voice routes answer `404`, `GET /v1/me` has
`features.voice = false` and nothing else new, `/setup.json` has no `realtime_url`, and the web UI shows no Voice page. Rolling back is
that switch or reverting the revision: the three new tables (`device_voice`, `user_voice`, `voice_commands`) are `CREATE IF NOT EXISTS`
and nothing reads them while voice is off, so no database step is needed either way.

- Config: `[voice] enabled`, `realtime_path` (`/rt`; `/setup.json` gets `realtime_url` = `public_base_url` + this), `retention_days`
  (30), `max_text_chars`, `max_args_bytes`, `history_page_max`, `commands_per_min`, `prune_interval_s`, and for the command channel
  `command_ttl_s` (10), `command_poll_max_ms` (25000), `command_keep_s` (600), `command_arg_chars` (200) (see `config.example.toml`).
- A device is off until its owner switches it on in the web UI (TVs page, Voice control) after reading the consent text the server
  serves (`consent.version` must be sent back). The all-off button switches every device off and the next switch-on asks again.
- The history is text only (what was said, the tool, its arguments, the outcome, timing marks), kept `retention_days` (the user may
  choose 0 to keep nothing) and read and deleted on the Voice page. A job started with the app (`prune_interval_s`, a day by
  default) walks every user's history and drops the expired rows. No audio is stored by this backend or, by design, by anything else.
- The live server that carries audio is a later checkpoint; until it exists the switches and the history are all that does anything.
- The command channel to a paired TV (step A0 of the voice remote plan; wire: `ai/CONTRACT.md` ("Device commands")) is two routes a TV
  calls with its own token: `GET /v1/device/commands?wait_ms=` (a long poll, held at most `command_poll_max_ms`, answered `no-store`)
   and `POST /v1/device/commands/{id}/ack`. A command is sent once, expires `command_ttl_s` after it was made and its record is kept
   `command_keep_s` for a late ack; only the device a poll handed it to may ack it, the same state twice is fine and another state is
   `409`. The queues live in the backend process's memory, so a restart drops what is at most ten seconds
   old; nothing queues a command yet (the phone route is a later step).

## Playback control

Plan: `ai/PLAYBACK_CONTROL_PLAN.md`; wire: `ai/CONTRACT.md` ("Playback control"). Behind `[voice] enabled` (off by default, `404`
otherwise). Three routes for the signed-in user: `POST /v1/me/playback/resolve` (a dry run of "where would a skip go?"; `mode:
execute` answers `409 no_push_channel` until a push channel to the TV exists), `POST /v1/me/playback/say` (the words that were
heard, see below) and `GET /v1/me/playback/boundaries` (the candidate boundaries of a span, cached per transcript). The API takes no
URL: the video is the focused one at speech start or a `video_id`.

- `say` reads the text against a fixed phrase table (`src/utubot/playback/phrases.py`, English, Turkish and Dutch, no model): a fixed
  number of seconds answers one `seek` with no model call — never past the end of the video (`end_margin_s` before it, as the resolver
  keeps) and never asked back, since the owner spoke the number — a kind ("skip this scene", "bu sahneyi atla", ...) runs the same dry run as
  `resolve`, and anything else answers `200` with no action and `reason_code: "not_a_skip"`. The TV applies the action itself; there is
  no audio on this route yet.
- Config: `[playback] resolve_timeout_s` (8), `resolve_body_max_bytes` (4096), `no_text_job_cooldown_s` (600), `say_skip_max_s` (3600),
  `boundaries_max` (200), `boundaries_span_max_s` (3600), plus the resolver settings already in `config.example.toml`.
- A video with no transcript answers `no_text` and queues the transcript job (trigger `playback`), at most once per video per cool-down.
- Every call files one voice history row (`tool: skip`). The model is the `playback_boundary` task (`[llm.playback_boundary]`, fast tier).

## What the TV shows

Plan: `ai/CONTRACT.md` ("Screen state, frame and asks"). A paired TV reports its screen (`POST /v1/device/screen`), the owner reads
it with a long poll, gets a JPEG of what is on screen (`GET /v1/me/screen/frame`: a player or film frame, else the focused card's
thumbnail) and asks about it as a durable task (`POST /v1/me/screen/ask`). `GET /v1/me/screen/tvs` lists the user's TVs that reported (name, age, whether active within two `heartbeat_s`, what they show) so the phone page can choose one. A frame of a YouTube video goes through the same paced
yt-dlp path as every YouTube request; a film frame is seeked, never downloaded: ffmpeg reads the film through a loopback range proxy (`FilmSeekProxy`) whose every range is fetched by the guarded client (pinned address, every redirect checked, the `film_stream_hosts` rule; playlists refused). Config: `[screens]` (`max_state_bytes`, `history_keep_s`, `history_keep_bytes`, `stale_s`, `resolve_slack_s`, `one_way_delay_s`, `frame_width`, `frame_cache_mb`, `frame_max_concurrent`, `frame_max_bytes`, `frame_total_timeout_s`, `ask_timeout_s`,
`ask_workers`, `ask_keep_days`; see `config.example.toml`). Tables `screen_state`, `screen_history` and `screen_asks` are
`CREATE IF NOT EXISTS`: a rollback to the previous revision needs no database step. Asks still `working` at a restart are queued again.

## Intent gate

Voice questions that are accidental or partial are held: `POST /v1/me/research` and `POST /v1/me/watch/ask` answer `200 {"held": true, "text", "reason"}`
with no task, no answer, and no speech, and the phone shows a quiet card with "Ask anyway" (the same text with `force: true`) and "Dismiss". Contract:
`ai/CONTRACT.md` ("Intent gate"). Rules decide filler, a wake phrase alone, short fragments, a voice text longer than `tv_audio_max_chars`
(400, about 70 words) that does not end with a question mark (held as the show's own dialogue, `tv_audio_suspect`), and a question (a question word or command verb first, or a
question mark, with `min_words` words), all with no model. A voice text the rules do not decide that repeats the subtitle lines the TV reported near the position
(`tv_audio_window_s` 90 s around `position_s`, whatever the screen) when `tv_audio_overlap` (0.6) of its words appear in those lines in order is held as the show's dialogue
(`tv_audio_subtitles`); a fast-tier call judges up to `judge_max_words` (8) words, with
`judge_timeout_s` (3 s), and holds only a short text (up to `judge_hold_max_words`, 5) with no question or command cue.
A failed or timed-out judgement is clear. Typed text and `force: true` are never gated.

Config `[intent]`: `enabled` (true), `min_words` (3), `judge_max_words` (8), `judge_hold_max_words` (5), `judge_timeout_s` (3.0), `judge_tier` ("fast"), `tv_audio_max_chars` (400), `tv_audio_window_s` (90), `tv_audio_overlap` (0.6),
`question_words` and `command_verbs` (lists). Counts per day, kind and reason are in `intent_verdicts`; `GET /v1/admin/status` returns them as `intent` (7 days).
The eval against the fixture is `ai-backend/scripts/eval_intent.py` (opt-in, calls the fast tier, not run in CI).

## Phone research

Plan: `ai/CONTRACT.md` ("Phone research"). The phone page (`/phone/`, static, signs in with the session cookie like the control page) asks a question
about what the TV shows (`POST /v1/me/research`) and shows the answer as rich blocks (card, text with numbered sources, pictures, timeline, table).
Each question is a durable task (`research_tasks`, stored before any work, queued again at a restart) that runs a fixed pipeline: screen context
(and the transcript lines near the position, the episode name and its neighbours when the kept list knows them), the spoken question read against
the screen and the thread it follows and repaired (`resolve`), the frame described by the vision model (accurate mode, or a question like "who is this"), one model
call that writes the search queries (1 quick, up to 4 accurate, each naming the resolved subject), SearXNG at `[research] search_url`, the top pages read (accurate only), and one
model call that writes the answer as JSON (accurate runs one more round of wider queries and a write when the answer says the sources do not
tell, up to `accurate_rounds`). The JSON is checked against the block schema (every link must be a source that was found, every outside
fact must cite a links item), repaired once, and otherwise shown as one text block. Search, pages and pictures are fetched only through the guarded
client (public addresses only, redirects checked, byte caps, timeouts); the search host alone may be private. Pictures reach the phone only through
`GET /v1/me/research/image`, which serves just the addresses that appeared in that user's results.

An `article` task runs the Accurate pipeline on its own worker lane with one dedicated worker, at background priority, with its own timeout
(`[research] article_timeout_s`, 600 s), and outside the `max_active` count of quick and accurate tasks; submitting an article while the
normal slots of a user are full still starts it.

Queries are short plain keyword searches (3 to 7 words, no quotes, no question words, an `S05E10` code only on its own); a canonical plot query
(`<series> <episode name> episode plot`, a film `<title> <year> film plot`) and one per related episode are built from the screen's own fields and always
join the planner's, so a poor planner cannot lose them. Pages are read plot-first: hosts in `[research] preferred_source_hosts` (fandom, wikipedia, imdb,
gateworld, tvtropes, reddit by default) are read before the rest and hosts in `low_quality_source_hosts` (facebook, instagram, tiktok, twitter, x,
pinterest, telegram and podcast or music services) only while no better result exists; the lists are yours to edit. After the first read, when no read page
names the episode (the series and the episode name), accurate mode searches the wider plot queries once more before writing, and the pages that name the
episode go to the writer first. An answer is rewritten once when it points at a spoiler block it does not carry ("the answer is behind a spoiler") or says
the sources do not cover the episode while a page that was read names it.

Models: quick mode uses `[research] quick_model` (empty: the `[llm.summary]` model), accurate mode `accurate_model` (empty: `[llm.answer]`), the
queries `plan_model` and the resolve `resolve_model` (empty: `[llm.summary]`) and the frame `vision_model` (empty: `[llm.cuts_vision]` when set, else `[llm.summary]`). The owner's `analysis_speed`
picks the frame alias of its speed: `vision_fast_model` at Fast and `vision_accurate_model` at Accurate, each empty
falling back to `vision_model`. Set them to gateway aliases. The words lead: a question is cleaned first (repeats, trailing "...", filler), a remark made only of `chatter_phrases` (`[research]`; testing, hello, hi, can you hear me, okay, ...) gets one acknowledgement sentence with no model call, and the screen goes to the planner and the writer when the question refers to it (this, he, the episode, what am I watching, ...), the resolver says it is about the screen, or a turn of the thread it follows was about it. `asr_loop` marks a transcript that was one phrase repeated. See `ai/CONTRACT.md`.
Answers are reused for `cache_ttl_s` (1 h) when the question, the screen's video or film and 30 s position bucket, and the mode match. The screen is in the key whenever a screen exists; a question with no screen keys on no screen, so it is reused at any position. A give-up answer (one that says the sources do not tell or asks the viewer to name the film) is never served from the cache. The TV's screen counts only when it reported within `screen_max_age_s` (600) and the app is in front (`away` is no screen); otherwise the question is answered from the question alone.
Tables `research_tasks`, `research_steps`, `research_urls` and `research_sessions` are `CREATE IF NOT EXISTS`, and the new task columns (`session_id`,
`parent_id`, `mode_reason`, `raw_question`, `speech_state`) are additive: a rollback needs no database step.

The answer's language follows the question (`[research] answer_languages`, default `en tr de fr es it pt nl`): the speech recogniser's
language when the phone sends it (a spoken question carries `question_language`, the plain code the recogniser heard; a code outside
`answer_languages` is no instruction), else the typed question judged offline by the `lingua-language-detector` library (installed with the
`research` extra, Apache-2.0, no network at runtime), else the user's last answer when the question is short or unclear, else
`answer_default_lang` (default `en`). A language the library is not sure of, or one not listed, keeps that fallback; it is never forced into English.
The spoken answer uses `tts_voices` (a map from language to voice, with an entry for every answer language by default:
`{en = "Jasper", tr = "Bella", de = "Luna", fr = "Bruno", es = "Rosie", it = "Hugo", pt = "Kiki", nl = "Leo"}` — the built-in voice names,
which the built-in service speaks in English only, so set the voices your own service offers); a language with no entry uses `tts_voice`
only for `answer_default_lang`, and any other language gets no spoken audio with the reason "no voice for <Language>".

Answers also carry a long-form `document` (shown at `/phone/#/r/<id>`), tasks are grouped in sessions (one per video or film, one `other` per day;
follow-ups form a tree), and the spoken answer is made on the server: `[research] tts_url` (an OpenAI-compatible
`/audio/speech` service such as KittenTTS; English only; off until `tts_enabled = true` and the url are set in the server's own config, then the page uses the phone's voice), `tts_model`, `tts_voice` (Bella, Jasper, Luna, Bruno, Rosie, Hugo, Kiki, Leo), `tts_speed`, `tts_key_file` (the bearer key, read
at each use), `tts_timeout_s`, `tts_retry_wait_s`, `tts_sentence_max_chars`, `tts_max_chars`, `tts_enabled`. The MP3 is kept in `<data_dir>/research-speech/`
and goes with the task after `keep_days`. A question's picture (`frame`) is cleared after `frame_keep_days` (7) by a daily job; the answer stays. The page takes `?theme=auto|light|dark`. The page's CSP gains `media-src 'self'` for the audio.

Research browser reads (`ai/CONTRACT.md`, UTB-1030 and UTB-1061): a user with `research_browser = true` may have pages read through one of two drivers, chosen in this order. With `RESEARCH_MCP_TOKEN` set and `[research] browser_mcp_url` set, the Playwright MCP server; otherwise, with `[research] browser_gateway_url` set (your own read-only gateway, e.g. at `http://gateway.example:8933`, placeholder), `GET <url>/page?url=<page>` with no token and a 30 s timeout. Neither set: browser reads are `unavailable` and the answer falls back to a plain fetch. A gateway `403` "host not allowed" is reported as `not_allowed`, so the browser does not read the page. Check a setup with `utubot reader-check <url>`.

Which pages go to the browser (UTB-1656): `[research] browser_read_hosts` lists the host suffixes research reads through the browser instead of a plain fetch — the sites that need your session. Empty (the default) reads every page with plain HTTP. A page of a listed host the browser cannot read leaves the step "Could not read `<site>`"; only a page that is really behind a sign-in (the browser ended on a login page, or the snapshot is a login form) also leaves the answer one line per site, in the answer's language: "You need to sign in to `<site>` to read that page." A browser that is busy (it takes one task at a time), down, or does not allow the host says nothing about a sign-in.

## Research in the web interface

The main web UI has a Research page (nav "Research") with the sessions (one per video, film or day of other questions; newest first, searchable by question, 20 a page). A session shows every entry in order: question, mode, time, the About line, the answer as the phone shows it (spoilers stay hidden until tapped), the sources and the steps (collapsed), and links to the video. "Copy as Markdown" and "Download .md" use `GET /v1/me/research/sessions/{id}.md`; one entry is `GET /v1/me/research/{id}.md`. Both are `text/markdown`, need a signed-in user and only show that user's entries. Contract: `ai/CONTRACT.md` ("Research as Markdown").

Briefing pictures (`ai/CONTRACT.md`, "Briefing pictures", UTB-1161, G4a and G4b): `src/utubot/briefing_resolve.py` finds a picture for a slot on Wikipedia or Wikimedia Commons (licence and author from the API), `src/utubot/briefing_assets.py` fetches it once, re-encodes it as a JPEG (metadata dropped), resizes its longest side to `[briefing] asset_max_side` and keeps it for `asset_keep_days`; the writer fills each slot query and `GET /v1/me/briefings/{briefing_id}/assets/{asset_id}` serves the cached bytes. Needs the `watched` extra (Pillow); without it no picture is kept. Config: `[briefing]` in `config.example.toml`.

## Watch along

Plan: `ai/CONTRACT.md` ("Watch along"). A persona watches the video or film the TV plays with the viewer on the phone page (`/phone/#/w`). Off by default:
set `[watchalong] enabled = true` (see `config.example.toml`). It needs the TV to send its screen state, cached captions for the video (the TV
uploads them), and, for the picture, the stream lookup that phone research already uses.

- **Model aliases the deployment needs** (role -> alias, `[watchalong.roles]`): `watcher` -> `watch-vision` (a vision model, one frame about every 30 s),
  `planner` -> `watch-plan` (digests; slow is fine), `talker` -> `watch-talk` (remarks and answers; a model that remembers prompts keeps the live
  strategy fast). Point each at a local engine. For a gateway client token of its own, add `[llm.providers.watchalong]` and set
  `[watchalong] provider = "watchalong"`; the gateway should cap that client apart from interactive and development clients. Speech uses
  `[research] tts_*` (`tts_enabled`, `tts_url`). Voice preview: the persona form has a "Hear it" button that calls
  `POST /v1/me/voices/{id}/preview`; the sentence is `[watchalong] voice_preview_text` and the rate limit is
  `voice_preview_per_min` (default 6).
- **Not disturbing other work.** Every call is in the background class (the backend queue lets interactive calls pass), an hourly budget
  (`engine_s_per_hour`, role shares) stops pre-watch, then pictures, then remarks, and a busy engine pauses it. The gateway has no client priority yet:
  a pre-watch job holds one request at a time.
- **Measuring.** `POST /v1/me/watch/probe` (or a session on `strategy = auto`) sends one 2,000 token prefix twice and once extended to the talker alias and
  stores whether it remembers prompts and the first-token times (`alias_probes`); the Engines card shows live per-role numbers.
- A film or series episode follows the TV's playhead too: it takes its captions (keyed by the film id) and the picture from the TV's stream address, and
  has no YouTube caption request or speech to text of its own. Everything it stores is local: notes (`context_items`), utterances, speech MP3s in
  `<data_dir>/watchalong-speech/` (mode 0700), removed after `keep_days`.

## Reverse proxy and TLS

Keep the service on `127.0.0.1:8790` and terminate TLS in front of it. Set `server.public_base_url` to the public URL.

`security.trusted_proxies` must list the address your proxy connects from when it is not loopback; the client IP is then the
right-most `X-Forwarded-For` entry that is not itself trusted. Wrong values either let clients spoof their IP (too wide) or make
all clients look like the proxy and share rate limits (too narrow).

### The live server's rate-limit bucket

The live server of voice control calls `GET /v1/me` for every hello and every 30 s per connected device, all from the proxy's address.
It marks each call with `X-Utubot-Client: realtime` and its shared secret in `X-Utubot-Realtime-Secret`. The backend counts a call that
carries both in a separate, larger bucket (`[security] rate_per_ip_per_min_realtime`, 6000 a minute by default) instead of the shared
`rate_per_ip_per_min` one, so a flood of well-formed junk tokens cannot starve the users behind that address; a 429 on the realtime bucket
refuses only the live server's own checks. The header alone grants nothing: anyone else who sends it stays in the users' bucket.

To turn it on, set the same random string on both sides: `UTUBOT_REALTIME_SECRET` in the backend's environment and
`UTUBOT_RT_BACKEND_SECRET` in the live server's. Generate it with `openssl rand -hex 32`. It travels in clear text on the
backend URL, so keep `backend_url` on loopback or a private network; an `http://` URL to a non-loopback host exposes it. Unset on the backend means no separate bucket. Leave the realtime limit well above
`rate_per_ip_per_min`; a device that cannot be re-checked (backend unreachable or rate limited) keeps its socket for 10 minutes.

### Two proxies in a row

When a second hop sits between your edge proxy and the service (a tunnel, Tailscale Serve, another reverse proxy), it may replace
`X-Forwarded-For` with its own address. Every client then looks like that hop and shares one bucket of the per-IP rate limit and of the
sign-in lockout. Have the **edge** proxy name the client in a header of its own and prove it with a shared secret, which the inner hop
passes through untouched:

```nginx
proxy_set_header X-Utubot-Client-IP    $remote_addr;
proxy_set_header X-Utubot-Proxy-Secret "<a long random string>";
```

```toml
[security]
trusted_proxies = ["127.0.0.1", "::1"]          # the peer the service sees: the inner hop
client_ip_header = "X-Utubot-Client-IP"
client_ip_header_secret_env = "UTUBOT_PROXY_SECRET"   # the same random string goes in this environment variable
```

The header is believed only when the peer is a trusted proxy **and** `X-Utubot-Proxy-Secret` equals the configured secret
(constant-time comparison) **and** the header holds exactly one IP address; otherwise the `X-Forwarded-For` rules above apply, so a
client that sends the header itself changes nothing. With no secret in the environment the feature is off. Keep the secret out of
the config file (it goes into the service's environment file like the provider keys) and make the edge proxy overwrite both headers,
never forward the client's own.

### Caddy (same host)

```
utubot.example.com {
    reverse_proxy 127.0.0.1:8790
}
```

Caddy gets the certificate itself. The proxy connects from loopback, so the default `trusted_proxies` works.

### nginx (same host)

```nginx
server {
    listen 443 ssl http2;
    server_name utubot.example.com;
    ssl_certificate     /etc/letsencrypt/live/utubot.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/utubot.example.com/privkey.pem;
    client_max_body_size 10m;

    location / {
        proxy_pass http://127.0.0.1:8790;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;   # lets the web UI's session cookie be marked Secure
        proxy_read_timeout 90s;     # summaries can long-poll up to the wait_ms caps
    }
}
```

### Proxy on another machine

If nginx or Caddy runs on a different host and forwards to the service over a private network, bind the service to that
interface (`--host`) or keep a tunnel, and add the proxy's address as seen by the service:

```toml
[security]
trusted_proxies = ["127.0.0.1", "::1", "10.0.0.2"]   # example proxy address
```

### Tailnet only (no public exposure)

With Tailscale, `tailscale serve --bg --https=443 http://127.0.0.1:8790` gives `https://HOST.TAILNET.ts.net` inside your
tailnet; set `public_base_url` to it. Tailscale Serve connects from loopback. TVs must be on the tailnet; the app accepts `http`
only for private addresses and `https` otherwise.

Tailscale Serve also names the signed-in tailnet user in `Tailscale-User-Login`. Map logins to local users to sign in to the web UI
without a password:

```toml
[auth]
tailscale_identity = true
tailscale_users = { "person@example.com" = "owner" }
```

The app trusts that header only when the peer is loopback (Tailscale Serve's own connection), so enable this only on a listener
that is not publicly exposed. `X-Forwarded-For` does not affect this check. Each tailnet login maps to one local user; remove the
mapping or turn the option off to go back to password sign-in. The first page load creates a session like any other sign-in, and
signing out at *Account* clears it until the next load.

### Same LAN, no TLS

`http://10.0.0.5:8790` works for a server on your network (the app allows plain http for private addresses). Bind with
`utubot serve --host 0.0.0.0` only on a network you trust.

## systemd

`ai-backend/deploy/utubot.service` is a hardened unit. Adjust the checkout path, then:

```sh
cd /opt/utubot/ai-backend
uv sync --frozen --extra asr --extra research
install -d -m 0750 /etc/utubot /var/lib/utubot /var/lib/utubot/app
cp config.example.toml /etc/utubot/config.toml        # edit; set data_dir = "/var/lib/utubot"
install -m 0600 /dev/null /etc/utubot/env             # NAME=value lines: provider keys, UTUBOT_HF_TOKEN
cp deploy/utubot.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now utubot
UTUBOT_CONFIG=/etc/utubot/config.toml .venv/bin/utubot user add owner --admin
```

The unit runs the venv binary (nothing downloads at start), keeps model caches under `/var/lib/utubot/cache`, and needs
`ffmpeg` in `/usr/bin`. Logs: `journalctl -u utubot`. After updating the checkout run `uv sync --frozen --extra asr --extra research` and restart.

### Updating and rolling back

Database changes are additive only: `utubot.sqlite` is created and extended at start (`CREATE TABLE IF NOT EXISTS`, `ALTER TABLE ...
ADD COLUMN` with a default or a nullable column), and nothing is dropped or rewritten except the cleanup of rows that must not
exist. Going back to an older revision therefore needs no database step: the older code ignores the newer tables and columns, and
the next upgrade finds them already there. A test (`tests/test_db_migrations.py`) keeps new columns that way, and a change that cannot
be additive (a rename, a type change, a dropped column) must ship as a new column or table plus a copy, with the old one left in place for
at least one release. A rollback does not undo data that the newer revision wrote, and it does not restore files; to be able to
undo even that, copy `data_dir` first (`sqlite3 utubot.sqlite ".backup utubot.before-update.sqlite"` is safe while the service runs).

## Updates

The backend version (`/v1/health`, `/v1/me`, the web UI) is `0.<series>.<commit time>+<short sha>` read from the git checkout the
server runs from; the series is the minor of `utubot.version`, the commit time the HEAD commit's date in UTC as `YYYYMMDDHHMM`
(not the commit count, which a shallow clone undercounts). Without git (an installed package) it is the package version. At every
start the server compares the running commit with the last recorded deploy and, when they differ, stores a deploy entry (time, version,
commit, the merged changes since the previous one) in the database, so a restart never adds one. `utubot app sync-github` stores the
notes and release time of the app releases it sees in the same table. `GET /v1/changelog?kind=app|backend` serves both (`ai/CONTRACT.md`).

TVs poll `/app/update.json` on your server, so the update channel is whatever is published in `app_dir`. Two ways to fill it.

### From GitHub Releases (automatic)

The same sync reads a Forgejo server's releases when `[app] forge = "forgejo"` (or `UTUBOT_FORGE=forgejo`) and `forgejo_url` is set.
GitHub takes its token only from `[app] github_token_env`; the Forgejo token is `UTUBOT_FORGE_TOKEN` and goes only to the Forgejo
host and port (also for asset downloads). The variables for the deploy script are in `ai-backend/deploy/README.md`, "Forge switch".
The default stays GitHub.

The project's release workflow publishes a GitHub Release for every app change merged to `main` (tag `utubot-v<major>.<minor>.<patch>`):
signed APKs per ABI, `SHA256SUMS` and `release.json` (version, versionCode, ABIs, SHA-256 per file). One command pulls the newest
release into your channel:

```sh
utubot app sync-release --repo OWNER/NAME        # or set [app] github_repo and omit --repo
utubot app sync-release --dry-run                 # say what would happen; no APK is downloaded, nothing is written
utubot app sync-release --forge forgejo --repo OWNER/NAME   # a Forgejo server: set [app] forgejo_url or UTUBOT_FORGEJO_URL
```

```toml
[app]
github_repo = "owner/u-tubot"
signing_cert_sha256 = "<64 hex digits>"           # SHA-256 of your release signing certificate
# apksigner_path = "/path/to/android-sdk/build-tools/<version>/apksigner"   # optional; unset uses the built-in verifier
# keep_versions = 3                               # keep the newest 3 versions (plus the version each paired TV runs); the default 0 keeps all
```

What a run does:

1. Lists the repository's releases through the GitHub API (no login needed for a public repository; a token in the environment
   variable named by `github_token_env`, `UTUBOT_GITHUB_TOKEN` by default, is the preferred setup because it raises the rate limit)
   and takes the highest `utubot-vX.Y.Z` that is not a draft (prereleases only with `--prerelease`). The request carries the last
   ETag (`If-None-Match`), so an unchanged list answers `304` and does not count against the rate limit. The ETag, the last list and
   GitHub's `X-RateLimit-Reset` are kept in `app_dir/sync-state.json` (GitHub at the top level; each other forge and repository under
   `sources`, so one forge's backoff never blocks another); while a reset is in the future the command exits `75`
   without asking GitHub and prints one warning when the limit is first hit, not on every run.
   GitHub's release list can lag a freshly published release, so the sync also asks for the latest release and for the tags a few
   steps after the channel's current one (`/releases/latest`, `/releases/tags/<tag>`) and takes the newest of everything by version;
   when the newest release comes from those lookups rather than the list, the run says so.
2. Reads its `release.json` and compares `version_code` with the channel's (`latest.json`). Equal or older: nothing to do, so the
   command is safe to run every few minutes.
3. Downloads each APK, checks its SHA-256 against `release.json`, then verifies its signature and requires every signer
   certificate to equal `signing_cert_sha256`. Nothing is published unless all APKs pass. The signature is checked by `apksigner`
   when `apksigner_path` is set (Android build-tools, needs a JRE), otherwise by a built-in pure-Python reader of the APK Signing
   Block (schemes v2, v3 and v3.1): it verifies each signature, recomputes the APK's content digest and compares it with the
   signed one, so an APK changed after signing is refused. It supports RSA keys (PKCS#1 v1.5 and PSS); for an ECDSA key set
   `apksigner_path`.
   Then it reads the APK's own `AndroidManifest.xml` and requires the package `dev.utubot.tv`, the `versionName` of the release and,
   when `release.json` gives one, its `versionCode`, so wrong metadata cannot publish an APK under another version (no `aapt2`
   needed).
4. Publishes them like `utubot app publish` (APKs first, `update.json` last) and prunes the APK files it no longer needs
   (only files named `u-tubot_<version>_<abi>.apk`): it keeps the newest `keep_versions` versions and, in addition, the version each
   paired TV currently runs, so a paired TV always has its own version downloadable (with `keep_versions` at its default `0` and no
   paired TVs nothing is pruned). The run reports the files it removed; pruning also runs when the sync is up to date.

Get the digest with `apksigner verify --print-certs u-tubot_<version>_<abi>.apk` (`Signer #1 certificate SHA-256 digest`); each
release's notes carry it too. Without `signing_cert_sha256`, or when `apksigner_path` is set but is not an executable file (the
check is never silently weakened), a real run refuses to publish and says so; `--dry-run` only warns and names the check it would use.

A release made before `release.json` existed is read from its file names and `SHA256SUMS`; its versionCode is derived from the
version (`major * 1000000 + minor * 1000 + patch`) and the channel compares version names instead.

Exit codes: `0` published or nothing to do, `1` a check failed or the configuration is wrong, `75` GitHub could not be reached or is
rate limiting (retry later). Run it from cron or a systemd timer, for example every five minutes:

```ini
# /etc/systemd/system/utubot-sync.service
[Service]
Type=oneshot
Environment=UTUBOT_CONFIG=/etc/utubot/config.toml
ExecStart=/opt/utubot/ai-backend/.venv/bin/utubot app sync-github
SuccessExitStatus=75
```

### By hand

Build or download the release APKs (`u-tubot_<version>_<abi>.apk`), then:

```sh
uv run utubot app publish u-tubot_0.2.0_arm64-v8a.apk u-tubot_0.2.0_armeabi-v7a.apk u-tubot_0.2.0_universal.apk \
  --version-name 0.2.0 --version-code 2 --changelog "First signed release"
```

The ABI comes from the file name. The command copies the files into `app_dir`, rewrites `update.json` (what TVs poll, with
`downloadUrlList_<abi>` entries) and `latest.json`. Public, unauthenticated URLs:

- `/app/update.json`, `/app/<file>.apk`
- `/app/latest/<abi>.apk`: stable redirect to the newest file, for Downloader codes
- `/app/info.json` and the Download section of `/`: version, links, checksums and your `[app] downloader_codes`
- `/app/phone.json`: the phone's update feed (see "Phone updates" in `ai/CONTRACT.md`). `utubot app publish-phone
  utubot-phone-0.2.0.apk --version-name 0.2.0 --version-code 3002` writes it next to the copied APK; it is served with
  `Cache-Control: no-cache`, and a file that fails validation (package, `versionCode`, `versionName`, `file`
  name, `sha256`, `size`) answers 404 like a missing one. An optional `changelog` of "what is new" notes is served cleaned:
  at most 8 non-empty strings of at most 200 characters, and left out when none is left. The feed may also carry optional
  plain-text release notes `notes` (at most 2000 characters) and `notes_title` (at most 120 characters); an oversized or
  non-text value is left out and the feed still serves. The host script reads them from `<apk name>.notes.txt` next to the APK
  (`ai-backend/deploy/README.md`, "Phone release notes").
- `/app/phone-changelog.json`: the phone releases, newest first, at most 20 entries (`versionName`, `versionCode`, UTC ISO 8601
  `date`, `notes_title`, `notes`), `Cache-Control: no-cache`. Each feed read and each server start records the release in
  `phone_changelog`; a legacy feed's `changelog` list becomes its notes. A missing or refused feed leaves previously recorded
  releases in the list.

Publish APKs signed with the same key as the installed app. TVs compare the manifest's `versionCode` with their own (the
`versionName` decides only when the manifest has no code).

### Extension updates

Firefox updates the browser extension only from an update manifest on an https address you host. Two files live in
`app_dir/ext/`: `updates.json` (the manifest) and the signed package `u-tubot-<version>.xpi`. The backend serves them at
`GET /ext/updates.json` (with `Cache-Control: no-cache`, 404 `{"error":"no update published"}` when the manifest is absent)
and `GET /ext/<filename>` (`application/x-xpinstall`, only names matching `^u-tubot-[0-9]+\.[0-9]+\.[0-9]+\.xpi$`); no
listing, no upload, nothing outside that directory (see "Extension updates" in `ai/CONTRACT.md`). The extension's release
script (checkpoint e07 of the browser-extension plan) writes both files.

## Backups

Back up `data_dir`: `utubot.sqlite` (caches, jobs, prompt sets, device token hashes, password hashes, web sessions, per-user settings) and `users.toml`; plus
`config.toml`, the env file and `app_dir`. Caches can be rebuilt; losing `users.toml` or the database means re-pairing.

## Server settings (`[research]` without editing the file)

Admins change `[research]` settings through `PUT /v1/admin/server-settings` (`{"settings":{"research.read_pages":2}}`; `null` removes the
change and the `config.toml` value applies again). `GET /v1/admin/server-settings` lists every key with its value, its source
(`config` or `overlay`) and whether it needs a restart. Changes are stored in the database, validated together and audited
(`GET /v1/admin/server-settings/history`, the token id only). A restart key (`workers`, `image_cache_mb`, the browser addresses)
is saved and marked `restart_needed` until the server restarts. Secrets and file paths (`tts_key_file`, `browser_token_env`) are
not settings here. Plan and contract: `ai/CONTRACT.md` ("Server settings").

## MCP endpoint

An admin agent can read and change the server settings through MCP: `POST /mcp`, a stateless JSON-RPC 2.0 endpoint
(`GET` and `DELETE` answer `405`: no server-initiated stream, no session). It is off until `[mcp] enabled = true` and
admin only (no token `401`, non-admin `403`). Two tools: `server_settings_list` (the same document as
`GET /v1/admin/server-settings`) and `server_settings_set` (the same keys, validation and audit as
`PUT /v1/admin/server-settings`). A subset of `ai/MCP_CONFIG_PLAN.md`; wire contract: `ai/CONTRACT.md`
("MCP endpoint").
