# All u·tubot configuration through one registry and an MCP server: plan

Status (23 Dec 2026)

- Slice 1 of this plan is built only for `[research]` (UTB-1081, `server_settings.py`, admin routes
  `/v1/admin/server-settings`).
- The MCP endpoint is UTB-654 slice 2 (`POST /mcp`, admin tools over that registry).
- The per-user and device tools (plan phase 1) and the app appliers (phase 3) are not built.
- The in-app assistant (phase 4) is not built.
- The rows of section 1 marked "No MCP code" are out of date.

Status: draft 1, 2 December 2026. Nothing here is implemented. Record: UTB-680. It replaces the MCP parts of the
watch-along plan (sections 8 and 9 of [WATCH_ALONG_PLAN.md](WATCH_ALONG_PLAN.md), PR #437) and the `dev_request` idea.
Related: [WEB_SETTINGS_PLAN.md](WEB_SETTINGS_PLAN.md) (the schema, the device channel, the history),
[CONTRACT.md](CONTRACT.md) ("Web settings", "Per-user settings", "Feature models", "Watch along"),
`ai/settings/schema.json`, `ai-backend/src/utubot/settingsschema.py`, `ai-backend/src/utubot/devicesettings.py`,
`ai-backend/src/utubot/config.py`, `ai-backend/config.example.toml`.

---

# Part 1: owner plan

- Every setting of the server, your accounts, your TVs and your phone can be read and changed in one place, by an agent
  or by the app's own assistant. Nobody edits the database or a config file by hand again.
- An agent reaches the server through one MCP endpoint, with a token it was given. A local tool (`utubot mcp`) does the
  same on the server machine.
- Every change is logged (who, which token, what before and after, when), can be undone, and can be checked first
  ("dry run" shows the diff).
- Risky changes need your confirmation: cloud engines, budgets, anything that sends data out of the home network, and
  pairing or revoking a device.
- Secrets are write-only. Nothing, not even an agent with full rights, can read a secret back.
- The assistant in the phone and TV apps uses the same list. "Turn the wake word off" becomes a confirmed change.
- No tool changes code, files or another person's data. Nobody asks for a code change by voice.
- Changes reach the phone and the TV through the device settings the server already serves; the apps do not need a
  release for a value change.
- Step one is small: user and device settings, the log, undo and the endpoint, tested end to end. Then admin settings
  and pairing, then the phone's settings, then the assistant.

---

# Part 2: agent plan

## 1. Facts checked (repository state at `4e11c2b9` on `main`, 2 December 2026)

| Fact | Where |
|---|---|
| The settings schema has 42 keys: 36 of scope `user`, 6 of scope `device`, 2 of type `secret`. Keys have `group`, `title`, `description`, `type`, `default`, `min`/`max`, `scope`, `remote` (`rw`, `ro`, `none`), `store`, `clients`, `since`, `phase`, `device_override` | `ai/settings/schema.json` (`schema_version` 3) |
| The server's own validation (type, range, choices, list size) is `check_value`; the schema is checked at load (`validate`) | `ai-backend/src/utubot/settingsschema.py` |
| User values live in `policy_overrides` (`UserPolicy` fields), prompt defaults in their own tables, the rest in `settings_values` (device `''` for the user, a device id for a TV) | `ai-backend/src/utubot/devicesettings.py` header, `db.py` |
| One audit table `settings_audit(user, device_id, key, old_json, new_json, by_user, via, actor_device_id, at, outcome)`; every key change writes a row | `db.py` |
| Device document: `GET/POST /v1/device/settings` (paired token), browser `GET/PUT /v1/me/devices/{id}/settings`; `device_settings_state` keeps `applied_version`, `schema_version`, `last_sync_at` | `devicesettings.py`, `ai/CONTRACT.md` "Web settings" |
| The TV syncs 18 schema keys (`clients` contains `tv`) and reads the document with a long poll; the phone never reads it | `UtubotSettingsSync.java`, `ai/CONTRACT.md` |
| The phone's local settings are `VoiceSettings`: `wake_word_enabled` (bool, true), `wake_sensitivity` (Low, Medium, High; Medium), `prompt_timeout_s` (5 to 60; 15), `read_aloud` (bool, true), `theme_mode` (auto, light, dark; auto). They live in DataStore `utubot_voice` | `phone/app/src/main/java/dev/utubot/phone/voice/VoiceSettings.kt`, `ui/ThemeMode.kt` |
| The phone has no microphone source choice, no gain, no listening-mode choice. Capture is fixed at `MediaRecorder.AudioSource.VOICE_RECOGNITION` | `voice/FrameCapture.kt` |
| The TV keeps 36 preference keys in `utubot_settings`. Of these, 18 are in the schema (16 user or device keys plus the 2 secrets). The others are connection and state (`url`, `token`, `update_url`, `dismissed_update*`, `pair_prompt_done`, `setup_prompt_done`, `cut_legend_shown`, `pending_prompt_sets`), dev-only (`search_fixture_url`) or films settings with no schema key (`films_clock`, `films_show_disliked`, `films_catalog_url`, `films_imdb_id`, `films_few_streams`, `films_preferred_gb`, `film_cache`, `film_cache_gb`) | `common/.../utubot/UtubotSettings.java` |
| Config: 721 leaf keys in 32 top-level sections (`Config` in `config.py`). Biggest: `captions` 133, `cuts` 119, `llm` 96, `watchalong` 74, `research` 55, `security` 41, `films` 28, `screens` 26 | `config.py`, generated list in the task's working notes |
| `UserPolicy` (the per-user defaults and overrides) has 23 fields; `[default_policy]` and `[[users]] policy` set them | `config.py` |
| The server has no config write path. `config.toml` is read at start; the only writes are `user add/prime/passwd/secret set/pair/revoke` and the web and device routes | `cli.py`, `webroutes.py` |
| Pairing: `utubot user pair` (CLI) makes a 6-digit code, `POST /v1/me/pair` (web), `POST /v1/me/devices/enroll`; `utubot user revoke <device-id>`; `device_tokens(id, user, token_sha256, device, created_at, last_used)` | `cli.py`, `webroutes.py`, `db.py` |
| Roles: `[watchalong.roles]` (`watcher`, `planner`, `talker`, default `watch-vision`, `watch-plan`, `watch-talk`); a role resolves per call as session, persona, admin override in `feature_models`, config. A cloud alias is refused | `config.py` `WatchAlongRoles`, `watchalong/roles.py` `refuse_cloud` |
| Secrets: `user_secrets` (encrypted with the key from `[security] secrets_key_env`), `device` secrets routes; `[research] tts_key_file` and `[transcripts] cookies_file` are file paths | `secretstore.py`, `db.py`, `config.py` |
| No MCP code or dependency exists in `ai-backend/` or in the apps | grep, 2 December 2026 |

## 2. Coverage inventory

Counts are leaf keys of `config.py` (721) and the schema (42). Columns: **where** (now), **type, range, default**,
**scope** (who may write it), **apply** (`restart`: read at start; `live`: read on each use; `sync`: the device gets it
through its document), **secret**, **tier** (see 4.3). `admin` = the server's administrator; `user` = one account; `device`
= one paired device; `guest` = a guest session (never writes).

### 2.1 Settings that already exist in the schema (42 keys)

| Key(s) | Where now | Type, range, default | Scope | Apply | Secret | Tier |
|---|---|---|---|---|---|---|
| `ai.assess`, `ai.mark_only`, `ai.answer_in_menu`, `ai.summary_panel`, `ai.auto_captions`, `ai.auto_cuts`, `cuts.auto_trailer`, `ai.wait_ms`, `ai.panel_delay_ms` | `settings_values` / `policy_overrides` | bool (defaults true, false, true, false, true, false, true); `wait_ms` int 0 to 3000 default 1200; `panel_delay_ms` int 0 to 10000 default 1800 | user (device override for TV) | sync (tv, extension) | no | T1 |
| `filtering.hide_topics`, `filtering.mark_topics` | `policy_overrides` | list of text; default empty | user | sync (web) | no | T1 |
| `filtering.hide_clickbait_above`, `filtering.mark_clickbait_above`, `filtering.hide_low_quality_above`, `filtering.mark_low_quality_above`, `filtering.mark_inflated_ratio_below` | `policy_overrides` | float 0 to 1.01; defaults 0.9, 0.6, 0.9, 0.65, 0.35 | user | sync (web) | no | T1 |
| `filtering.inflated_min_duration_s` | `policy_overrides` | int 0 to 86400; 300 | user | sync (web) | no | T1 |
| `filtering.answer_in_label` | `policy_overrides` | bool; false | user | sync (web) | no | T1 |
| `summaries.language`, `summaries.auto_long` | `policy_overrides` | text (`en`); bool false | user | sync (web) | no | T1 |
| `transcripts.auto_transcribe`, `transcripts.auto_transcribe_max_minutes`, `transcripts.captions_translate_to` | `policy_overrides` | enum `on_open`, `on_dwell`, `off` (on_open); int 1 to 600 (30); text (off) | user | sync (web) | no | T2 (translate sends captions to a model) |
| `cuts.cut_mode`, `cuts.cuts_model` | `policy_overrides` | enum `quick`, `watched` (quick); model alias text | user | sync (web, tv) | no | T3 when the alias is cloud |
| `updates.checks` | `policy_overrides` | bool; true | user (TV override) | sync (tv, web) | no | T1 |
| `prompts.default`, `prompts.panel_default` | prompt tables | prompt reference (`builtin/tldr`, `builtin/glance`) | user | sync (web) | no | T1 |
| `models.glance`, `models.summary`, `models.answer`, `models.triage`, `models.analysis` | `policy_overrides` `models` | model alias text; empty = config default | user | sync (web) | no | T3 when cloud |
| `voice.speech_alias` | `policy_overrides` | alias text | user | sync (web) | no | T3 when cloud |
| `ai.auto_scroll_speed` (enum 30, 45, 60), `ai.cut_jump` (`left_right`, `up_down`, `off`) | `settings_values` device row | enum; 45, `left_right` | device | sync (tv) | no | T1 |
| `updates.interval_minutes` (enum 5, 15, 60, 360), `updates.development_mode` | device row | enum (5); bool (true for the built-in build) | device | sync (tv) | no | T2 (development mode installs test builds) |
| `browse.refresh_minutes` (enum 5, 10, 20, 30, 60) | device row | enum (10) | device | sync (tv) | no | T1 |
| `screen.share` | device row | bool; true | device | sync (tv) | no | T2 (sends the screen state) |
| `secrets.films_rd_token`, `secrets.films_addon_url` | `user_secrets` | secret | user | sync (tv, via the secret channel) | **yes** | T4 |

### 2.2 Configuration in `config.toml` (721 leaf keys; not in the schema)

Every key is listed by the registry generator in checkpoint 1 (a test counts them against `Config`). The table gives the
sections; key names in brackets are the ones an owner or agent is likely to change.

| Section (leaf keys) | Where now | Scope | Apply | Secret | Tier |
|---|---|---|---|---|---|
| `[server]` (7): `host` 127.0.0.1, `port` 8790, `data_dir`, `users_file`, `app_dir`, `public_base_url`, `keep_alive_s` 75 | `config.py` `ServerConfig` | admin | restart | no | T4 |
| `[security]` (41): `[rate_per_token_per_min]` 240, `[pair_code_digits]` 6, `[pair_code_ttl_s]` 900, `[max_devices_per_user]` 20, `[session_ttl_s]`, `[scrypt_*]`, `[trusted_proxies]`, `[client_ip_header]`, `secrets_key_env` (names an env variable; the key itself is never in the file) | `SecurityConfig` | admin | restart | env names only | T4 (read-only over MCP in phase 1 and 2) |
| `[auth]` (2): `tailscale_identity`, `tailscale_users` | `AuthConfig` | admin | restart | no | T4 |
| `[llm]` (96): `[llm.providers.*].base_url` (a model gateway address), `api_key_env` (env name), `default_provider`, timeouts, retries, task aliases `[llm.triage]`, `[llm.summary]`, `[llm.answer]`, `[llm.analysis]`, `[llm.captions]`, `[llm.smart]`, `[llm.cuts]`, `[llm.cuts_vision]`, `[llm.changelog]` (model, provider, `max_tokens`, `reasoning_effort`) | `LLMConfig` | admin | restart (providers), live (task aliases through `feature_models`) | env names only | provider or `base_url`: T4; alias to a cloud engine: T3 |
| `[models]` (8): `cache_ttl_s`, `error_ttl_s`, `refresh_interval_s`, `default_summary_model` | `ModelsConfig` | admin | live | no | T1 |
| `[assess]` (13), `[batch]` (5) | `AssessConfig`, `BatchConfig` | admin | restart | no | T1 |
| `[youtube]` (16): `[youtube] offline` (answers from fixtures), `js_runtime`, `player_clients`, `min_interval_s`, cooldowns | `YoutubeConfig` | admin | restart | no | T3 (changes the traffic to YouTube); `offline` is T2 |
| `[archive]` (5): `path`, `quota_bytes`, `eviction` | `ArchiveConfig` | admin | restart | no | T3 (disk) |
| `[transcripts]` (13): `cookies_file` (a path to a cookie file), `cache_ttl_s`, `fetch_timeout_s`, `default_language` | `TranscriptConfig` | admin | restart | path to a secret file | cookies_file T4; rest T1 |
| `[summary]` (17): `token_budget`, `chunk_tokens`, `import_allow_hosts`, `import_timeout_s`, `auto_long` (default for users) | `SummaryConfig` | admin | restart (`auto_long` is also in the user policy) | no | `import_allow_hosts`: T3 (outbound) |
| `[cuts]` (119) and `[cuts.watched]` (56), `[cuts.auto]` (7), `[cuts.studio]` (7): `default_mode`, `choosable_models`, `reuse_models`, `max_active_per_user` 2, `max_queued_per_user` 100, `model_slots`, `ffmpeg_threads`, `watched.max_grids` 240, `watched.film_cache_bytes` (48 GiB), `watched.max_video_minutes` 90 | `CutsConfig`, `WatchedCutsConfig` | admin | restart | no | `choosable_models` and `reuse_models`: T3; disk and throughput limits: T2; `auto.enabled`: T2 |
| `[films]` (28): `download_hosts`, `stremio.*` hosts, `film_cache_bytes`, `subtitles_url` | `FilmsConfig` | admin | restart | no | host lists: T3 (outbound); cache sizes: T3 (disk) |
| `[reports]` (3): `keep_days`, `max_bytes_per_user` | `ReportsConfig` | admin | restart | no | T1 |
| `[screens]` (26): `frame_width`, `frame_max_concurrent`, `ask_workers`, `history_keep_s`, `long_poll_max_ms` | `ScreensConfig` | admin | restart | no | T1 |
| `[research]` (55): `search_url` (the search service address; queries leave the home network), `search_results`, `read_pages`, `quick_model`, `accurate_model`, `plan_model`, `vision_model` (aliases), `tts_enabled`, `tts_url` (the speech service address), `tts_key_file` (a path to a key file), `tts_voice`, `tts_speed`, `max_active` 4, `timeout_s` 240, `keep_days` | `ResearchConfig` | admin | restart (`search_url`, `tts_*`); the model aliases live through `feature_models` | path to a secret file (`tts_key_file`) | `search_url`, `tts_url`, `tts_enabled`: T3 (leaves the network); `tts_key_file`: T4 (path); aliases to cloud: T3; the rest T1 |
| `[watchalong]` (74): `enabled` (false), `provider`, `roles.watcher|planner|talker`, `shares.*`, `engine_s_per_hour` 600, `busy_queue_ms`, `glance_frame_s` 30, `threshold_*`, `talk_step` 15, `cooldown_s` 90 | `WatchAlongConfig` | admin (roles, budget); user (the session values in `/v1/me/watch/settings`) | restart (`enabled`, `provider`); live (`roles` through the role routing; `engine_s_per_hour`) | no | `enabled`: T3; `roles.*` change: T3 and refused for a cloud alias; `engine_s_per_hour`: T3 (spend); the rest T1 |
| `[classes]` (10): `prime`, `normal` limits (`[classes.prime]`, `[classes.normal]`) | `ClassesConfig` | admin | restart | no | T3 (capacity of other users) |
| `[speech]` (9): `alias`, `provider`, `max_upload_bytes`, `per_user_per_min` 10 | `SpeechConfig` | admin | restart | no | `provider`: T3; limits T2 |
| `[voice]` (7): `enabled`, `realtime_path`, `retention_days` 30, `commands_per_min` 120 | `VoiceConfig` | admin | restart | no | `enabled`: T2; the live server address: T3 |
| `[settings_sync]` (7): `enabled` (false), `audit_days` 180, `long_poll_max_ms` 20000 | `SettingsSyncConfig` | admin | restart | no | `enabled`: T2 |
| `[captions]` (133): caption engine, timing modes, translation, proofreading, `[captions.asr]` (`[captions.asr.*]` engines) | `CaptionsConfig` | admin | restart | no | an engine at an outside address: T3; the rest T1 |
| `[app]` (13): `github_repo`, `github_token_env` (env name), `signing_cert_sha256`, `apksigner_path`, `keep_versions` | `AppConfig` | admin | restart | env name only | T4 (release signing and the update channel) |
| `[usage]` (5): `price_usd_per_million`, `window_days`, `user_budget_usd` 0, `user_requests_per_min` 0 | `UsageConfig` | admin (and per user in `[[users]]`) | live | no | `user_budget_usd`, price: T3 (spend) |
| `[ledger]` (1): `keep_days` 90 | `LedgerConfig` | admin | restart | no | T1 |
| `[setup]` (8): `[setup.defaults]` (the switch values applied on import), setup file | `SetupConfig`, `SetupDefaults` | admin | restart | no | T1 |
| `[default_policy]` (23) and `[[users]] policy` (23 each): the `UserPolicy` fields listed in 2.1 | `UserPolicy` | admin (defaults); user (own values) | live | no | as in 2.1 |
| `[[users]]`: `name`, `admin`, `prime`, `token_sha256`, `policy` | `UserConfig` | admin | restart (new users live through the CLI) | token hash | `admin`, `token_sha256`: T4 |

### 2.3 Settings that exist only in the apps (to join the registry)

| Setting | Where now | Type, range, default | Scope | Apply | Secret | Tier |
|---|---|---|---|---|---|---|
| Phone wake word on or off | `VoiceSettings.wakeWordEnabled` (DataStore `utubot_voice`, `wake_word_enabled`) | bool; true | device (phone) | sync, at the next listening start | no | T2 |
| Phone wake word sensitivity | `wake_sensitivity` | enum `low`, `medium`, `high`; medium | device (phone) | sync, at the next listening start | no | T2 |
| Phone prompt timeout | `prompt_timeout_s` | int 5 to 60; 15 | device (phone) | sync | no | T1 |
| Phone read aloud | `read_aloud` | bool; true | device (phone) | sync | no | T1 |
| Phone theme | `theme_mode` | enum `auto`, `light`, `dark`; auto | device (phone) | sync | no | T1 |
| Phone microphone source, gain, listening mode | **not in the app** (fixed `VOICE_RECOGNITION`; no gain; no mode) | none | device (phone) | would be sync | no | not registered until the app has them (phase 3) |
| TV films: show disliked, clock, few streams, preferred size, cache on and size | `UtubotSettings` (`films_*`, `film_cache*`) | bool, int; defaults in the class | device (TV) | sync (the TV reads it) | no | T1 (cache size T2) |
| TV films catalogue and IMDb id | `films_catalog_url`, `films_imdb_id` | text | device (TV) | sync | no (URLs) | T3 (outbound) |
| TV Real-Debrid token and add-on address | `films_rd_token`, `films_addon_url` (in the schema as secrets) | secret | user | secret channel | **yes** | T4 |
| TV's own server address and token | `url`, `token` | text, secret | device | not a setting: pairing | the token **yes** | T4 (never in the registry; pairing only) |

### 2.4 Other configuration that changes behaviour

| Item | Where now | Scope | Apply | Secret | Tier |
|---|---|---|---|---|---|
| Personas: name, category, description, prompt, traits (`humor`, `skepticism`, `warmth`, `formality`), voice, talkativeness, cooldown, language, depth, strategy, roles | `personas` table (watch-along plan section 3; API `/v1/me/personas`) | user | live | no | T1 (a persona's roles: T3 when cloud, refused) |
| Watch session: state, depth, strategy, talk | `room_sessions` / `/v1/me/watch` | user, guest may only pause and stop | live | no | T1 |
| Watch global: `depth`, `strategy`, `engine_s_per_hour` | `/v1/me/watch/settings` | user (budget: admin ceiling `engine_s_per_hour_max`) | live | no | T1; budget T3 |
| Feature model per feature (admin override) | `feature_models(feature, alias, changed_at, changed_by)`; `GET /v1/admin/features` | admin | live (next call) | no | cloud alias: T3 |
| Devices: pair a new device, list, revoke | `device_tokens`, `pair_codes`; CLI `utubot user pair`, `user devices`, `user revoke`; `/v1/me/pair`, `/v1/me/devices` | user (own devices); admin (any) | live | a pair code is one-time and shown once | T4 |
| Voice consent per device | `device_voice` | device | live | no | T2 |
| Users: create, prime class, password | CLI `utubot user add|prime|passwd`, `/v1/users` | admin | live | password and token never returned | T4 |
| Secrets (user): set, delete, status | `user_secrets`, `/v1/me/secrets` | user | live | write-only | T4 |
| Research sessions and tasks, screen asks | tables, routes | user | not a setting | no | not configuration |

Counted: 42 schema keys, 721 config leaves, the app keys of 2.3 and the items of 2.4. Missing in code today, named by the owner and not present: an answer-length setting (the
assistant's "make answers shorter" has no key to set; see section 8.4).

## 3. Architecture

### 3.1 One registry, four outputs

`ai/settings/schema.json` stays the one file for user and device keys, and gains the fields `tier`, `apply`
(`restart`, `live`, `sync`), `source` (`schema` or `config:<section>.<key>`), `mcp` (true when a tool may read or write
it) and `owner` (the layer that writes it: `admin`, `user`, `device`, `app`). Config leaves are added to the same file
by the generator in checkpoint 1 from `Config` (so the file can never drift from the code: a test fails when a `Config`
field has no entry, or an entry has no field). One loader, `settingsschema.py`, validates the whole list.

From the registry, generated and never written by hand:

1. the MCP tool list and its JSON schemas (section 5),
2. the web settings pages (groups, search, history, field help),
3. `docs/settings.md` (a test fails when the committed file differs),
4. the in-app assistant's list of settings (section 8).

### 3.2 Layers, lowest to highest (a value wins from the top)

| Layer | Stored in | Written by | Reloaded |
|---|---|---|---|
| 1. Code defaults | the registry `default` | nobody | restart |
| 2. `config.toml` | the file | the owner (file) | restart |
| 3. Admin overlay | new table `settings_overlay(key, value_json, version, changed_by, changed_at)` | admin (MCP, web, CLI) | live for `apply: live` keys; for `restart` keys the change is saved and the page shows "applies at restart" |
| 4. User values | `policy_overrides`, `settings_values` (device `''`) | the user (web, MCP, assistant) | live |
| 5. Device values | `settings_values` (device id) | the device (its own sync) or the user (web, MCP) | at the device's next sync |

Config and overlay keys are read through one function `settings.value(key, scope)`. The overlay is loaded at start and
after each change of an `apply: live` key; the existing `Config` object is replaced atomically (new object, same
shape), so a running request keeps the old value. No code reads `config.toml` values for a live key except through
this function (a test greps for direct reads of the live keys).

### 3.3 Audit, undo, dry run

- **Audit:** the existing `settings_audit` gains `actor_kind` (`web`, `tv`, `phone`, `mcp`, `assistant`, `cli`), `token_id`
  (the token row's id, never the token), `tool` (the MCP tool name), `request_id`. Each change writes one row with
  `old_json` and `new_json`, `actor_kind` and `token_id`; a batch writes one row per key with the same `request_id`.
  Retention: `[settings_sync] audit_days` (180) and `audit_max_rows_per_user`. Config and overlay changes use user `''`.
- **Undo:** `settings_undo(audit_id)` writes the old value back as a new change. It is compare-and-set on the current
  revision: if the value moved since, the undo is refused with the new value shown. An undo is itself audited and
  can be undone. Undo never reverses a secret (secrets have no history).
- **Dry run:** every write takes `dry_run: true`. The answer is `{"diff": [{key, from, to, apply, tier}], "needs":
  "none" | "confirm" | "refused", "reason"}` and writes nothing.
- **Confirmation:** a change that needs confirmation returns `{"needs_confirmation": {"id", "summary", "expires_at"}}`
  and changes nothing. `settings_confirm(id)` applies it. The id expires after 60 s (the same rule as the watch-along
  `tool_confirmations`; one table, `tool_confirmations`, shared). A confirmation can be used once and only by the
  token that asked.

### 3.4 Device document (the apps)

Phone and TV read and write settings only through the device document the server already serves
(`GET/POST /v1/device/settings`, [CONTRACT.md](CONTRACT.md), "Web settings"). A server change of a
`sync` key reaches the device at its next long poll. A device change goes back with `base_rev`; a stale change is
`superseded`. Nothing new is needed on the server for the wire: the phone becomes a client of the same document, with
`clients: ["phone"]` on its keys.

## 4. Tiers, scopes, secrets, guests

### 4.1 Scopes and who may write

| Scope | Tokens that may write | Tokens that may read |
|---|---|---|
| user | the user's own browser session or user token (MCP) | the user |
| device | the device's own token (its own document); the user's token for its devices (MCP, web) | the device and its user |
| admin | an admin's session, admin token, CLI on the host (`utubot mcp` stdio) | admin |
| guest | nothing: a guest never writes a setting | the guest's own view |

A device token never writes another device's values, and never writes user or admin keys. A user token never writes an
admin key, even for itself.

### 4.2 Secrets

- Secrets are write-only. The registry gives a secret key `type: secret`. The read tools return `{"set": true, "last4"}`
  only. There is no MCP tool that returns a secret value, and no tool that sets one in phase 1 or 2 (a secret is set on
  the web settings page or with `utubot user secret set`). From phase 3 an agent may set a secret only with a
  confirmation whose summary names the key and not the value, and the value must never appear in the tool's arguments
  log: the audit stores `"[secret]"`.
- A path to a secret file (`[research] tts_key_file`, `[transcripts] cookies_file`) is shown as a path, never read.
- Env variable names (`secrets_key_env`, `api_key_env`, `github_token_env`) are shown; the values are not.

### 4.3 Risk tiers

| Tier | What | Rule |
|---|---|---|
| T1 | Display, look, wording, reading limits, reversible toggles with no outside effect | changed at once; audited; undo |
| T2 | Changes how a device behaves or how much work the server does (wake word, budgets for disk or time, development mode, screen sharing, voice consent) | changed at once; audited; undo; the summary is shown to the user |
| T3 | Spends money or budget, sends data out of the home network (search, speech, cloud aliases, outbound hosts), or changes other people's capacity | needs a confirmation (`settings_confirm`) |
| T4 | Identity, access, release signing, secrets, pairing, revocation, server address, admin flags | not writable over MCP in phases 1 and 2; from phase 2 an admin confirms on the web page or on the host through the CLI; never by an assistant |

A cloud alias is refused in every write path, whatever the tier: a role or feature whose alias is `class: cloud` or
ends in `:cloud-fallback` is refused with the reason (watch-along `refuse_cloud`). The refusal is an error, not a
confirmation.

## 5. Auth and MCP endpoint

- `POST /mcp`: MCP over HTTP (Streamable HTTP, JSON responses, stateless). Methods: `initialize`, `tools/list`,
  `tools/call`, `resources/list`, `resources/read` (the generated docs as `utubot://docs/<topic>`). Library: the official
  Python MCP SDK only if its dependencies pass review; else a small JSON-RPC handler. The decision is recorded in the
  DEVLOG of checkpoint 1.
- Auth: `Authorization: Bearer <token>`. Accepted tokens: a user token, a device token (paired), an admin token. A
  browser session is refused (the CSRF rule of the web plan does not apply to bearer tokens, so the endpoint never reads
  a cookie). Off unless `[mcp] enabled = true` (new section, default false); with it off the route answers 404.
- `[mcp]` keys (new, all in the registry): `enabled` (false), `max_body_bytes` (65536), `rate_per_token_per_min` (60),
  `confirm_ttl_s` (60), `admin_tools` (false; admin tools are off until checkpoint 2 is on).
- Local stdio: `utubot mcp` runs the same server over stdin and stdout for agents on the server machine. It does not
  open the database. It reads the admin token from a file the owner names in `[mcp] stdio_token_file` (mode `0600`,
  never in the repository) and calls `POST /mcp` on `127.0.0.1`. Its calls are audited with `actor_kind: mcp` and the
  admin token's id, like the HTTP ones.
- Guests: `X-Utubot-Guest: 1` (watch-along plan section 10) is read-only: every write tool refuses it.
- Rate limit per token (`rate_per_token_per_min`). Request size limit (`max_body_bytes`). Tool results are bounded
  (`[mcp] max_result_chars`, 20000).
- No tool returns a token, a password, a secret value or a pair code except the one-time pair code, shown to the admin
  who asked and never stored in clear (the `pair_codes` table keeps its hash).

## 6. MCP tools (phase 1 and 2)

`*` needs confirmation (4.3 T3). `#` is admin only. Every tool has the same arguments pattern: `key`, `scope`,
`value`, `dry_run`, `reason` (free text, stored in the audit).

| Tool | Phase | Does |
|---|---|---|
| `settings_list` `{"group"?, "scope"?, "q"?}` | 1 | keys the caller may read, with title, type, current value, default, apply, tier |
| `settings_get` `{"key", "scope"?, "device_id"?}` | 1 | one value, its layer (`device`, `user`, `overlay`, `config`, `default`), its revision |
| `settings_set` `{"key", "value", "scope"?, "device_id"?, "base_rev"?, "dry_run"?, "reason"?}` | 1 | one write; for T3 returns `needs_confirmation`; for T4 or a secret, refused in phases 1 and 2 |
| `settings_confirm` `{"id"}` | 1 | applies a confirmed change (only the asking token) |
| `settings_history` `{"key"?, "limit"?}` | 1 | the audit rows of the caller's scope |
| `settings_undo` `{"audit_id"}` | 1 | writes the old value back (compare-and-set) |
| `device_list` | 2 | the caller's paired devices: id, name, last used, applied version |
| `device_pair_start` `{}` `#` | 2 | a 6-digit code for one device, shown once; `*` for an admin pairing for another user |
| `device_revoke` `{"device_id"}` `*` `#` | 2 | revokes one device token and its settings state |
| `role_list`, `role_set` `{"role","alias"}` `*` | 2 | `watch-*` roles of watch along; refused for a cloud alias |
| `secret_status` `{"key"}` | 2 | `set` and `last4` only |
| `admin_setting_set` `{"key","value"}` `*` `#` | 2 | a config or overlay key of `apply: live` or `restart` (restart keys are saved and marked) |
| `watch_*`, `persona_*`, `screen_*`, `research_*`, `profile_*` | per the watch-along plan | not part of this plan; the registry only lists them |

Tool descriptions come from the registry (title, description, examples). A test regenerates `docs/settings.md` and the
tool list and fails on a difference.

## 7. Web settings and the apps

- The web Settings page is rendered from the registry: one group per `group`, search, field help from `description`, a
  "restart needed" badge for `apply: restart`, a "Waiting for <device>" line for `sync` keys (WEB_SETTINGS_PLAN).
- The admin page lists the overlay and the config keys with the same view, read-only for T4.
- **Phone applier** (new, in the phone app): a `DeviceSettingsApplier` reads `GET /v1/device/settings` with the phone's
  token, applies the phone keys to `VoiceSettingsStore`, reports `applied_version`, and posts its own changes with
  `base_rev` (the same protocol as the TV). It runs at start, on a long poll while the app is open, and before the
  listening starts. The wake word setting takes effect at the next listening start (the app already says so).
- **TV applier:** already exists (`UtubotSettingsSync`). Work: add the films keys (section 2.3) to its synced table with
  `since: 4` and `clients: ["tv"]`, and make its preference keys read from the synced value. No new route.

## 8. The in-app assistant

### 8.1 What it is

The phone page and the TV's assistant send one sentence to `POST /v1/me/assistant` (the same route as in the watch-along
plan). The server gives the model the registry's list (keys the caller may write, title, description, type, range,
current value) as tools, and the model answers with one or more `settings_set` calls. Each call goes through the same
write path as MCP: validation, tier, dry run, confirmation, audit.

### 8.2 Rules

- A T1 or T2 change is applied and the reply says what changed ("Wake word is off."); undo is offered in the reply.
- A T3 change returns a confirmation prompt built from the diff by code ("Talker role: watch-talk to a cloud alias.
  Refused."; or "Search service: set to https://... . Say yes to apply."). The user answers yes or no; the confirmation
  expires after 60 s.
- The assistant never sees a secret value, never writes T4 keys, and never writes outside the caller's scope.
- The assistant has no code or file tool.

### 8.3 Acceptance sentences

| Sentence | Result |
|---|---|
| "Turn the wake word off" | phone `wake_word_enabled` false, at the next listening start; audited with `actor_kind: assistant` |
| "Make the wake word less sensitive" | phone `wake_sensitivity` medium to low |
| "Show the summary panel" | user `ai.summary_panel` true |
| "Use the cloud model for the talker" | refused (cloud) |
| "Switch the search on" | `research.search_url` is an admin key (T3): a user is refused; an admin gets a confirmation |
| "Make answers shorter" | refused: no such setting exists (8.4) |
| "Delete my test phone" | a device revocation is T4: refused in the assistant; the answer tells the user to use the Devices page |

### 8.4 Missing settings

The assistant can change only what the registry holds. Today there is no answer-length or verbosity setting; the
persona `talkativeness` and the prompt sets change behaviour but no key says "short". Adding one is a product decision
for a separate plan (a `answers.length` key with a prompt effect); this plan does not add it.

## 9. Coverage acceptance set (the manual changes of 2 December 2026)

These are the changes the coordinator made by hand on 2 December 2026. Each one is an acceptance test of the phase that
covers it.

| # | Manual change made by hand | Covered by | Acceptance |
|---|---|---|---|
| 1 | `/etc/utubot/config.toml` `[research] search_url` | phase 2 (`admin_setting_set`, T3 confirm, restart) | the value is set through MCP with a confirmation; the audit row has the token id; the value is in `settings_get` with layer `overlay` after restart |
| 2 | `[research] tts_enabled` | phase 2 | as 1; restart needed; the page says so |
| 3 | `[research] tts_url` | phase 2 | as 1 |
| 4 | `[research] tts_key_file` (a path) | phase 2 (shown, never read) | `settings_get` returns the path and "set"; the key file is not opened by the tool |
| 5 | `[watchalong] enabled` | phase 2 (T3, restart) | as 1 |
| 6 | `[watchalong] roles` watcher, planner, talker | phase 2 (`role_set`, T3) | each role set and read back; `watch-talk` set to a cloud alias is refused with the reason |
| 7 | pair a new device (`utubot user pair`) | phase 2 (`device_pair_start`) | a 6-digit code is returned once; pairing completes with the code; the device appears in `device_list` |
| 8 | revoke a test device (`utubot user revoke`) | phase 2 (`device_revoke`, T4, confirmation by an admin on the page or the CLI) | the device's token stops working on its next call; `device_list` no longer has it |
| 9 | switch the talker role to a cloud alias | phase 2 | refused; nothing changes; the audit has one refused row |
| 10 | the phone's wake word on or off | phase 3 (phone applier; `wake_word_enabled`) | changed through `settings_set` on the phone's device scope; the phone shows it after its next sync; no app release |
| 11 | the phone's wake word sensitivity | phase 3 | as 10; the new value is used at the next listening start |
| 12 | the TV selector choice | phase 1 if it is `ai.cut_jump` or `ai.auto_scroll_speed` (device scope); to be confirmed by the owner at checkpoint 1 (the word "selector" is not in the code) | the TV shows the new value after its next sync |

## 10. Phases and checkpoints

One pull request per checkpoint; each keeps the flags off by default. Every checkpoint updates `ai/CONTRACT.md`
and `ai-backend/DEVLOG.md`. Tests use the fake clients of the suite; no test contacts a real service.

| # | Phase | Scope | Acceptance tests | Flag and default |
|---|---|---|---|---|
| 0 | this plan | documents only | the plan is merged; watch-along sections 8 and 9 point here | none |
| 1 | **1** | Registry: `schema.json` gains `tier`, `apply`, `source`, `mcp`, `owner`; loader and validation for the whole list; the generator of 2.2 is run once and its output checked in (`ai/settings/config_keys.json`); `settings_audit` gains `actor_kind`, `token_id`, `tool`, `request_id` (additive migration); `settings_list`, `settings_get`, `settings_set` (user and device scope only, T1 and T2), `settings_history`, `settings_undo`, dry run; the MCP endpoint `POST /mcp` with user and device tokens; `[mcp] enabled` | `test_mcp_registry.py` (every `Config` leaf has an entry; every schema key validates; a secret key never returns a value; a T3 or T4 key is refused in phase 1); `test_mcp_settings.py` (set, get, list; dry run writes nothing; `base_rev` conflict; undo is compare-and-set and audited; a guest is refused; a device token writes only its own device); `test_mcp_endpoint.py` (initialize, tools/list, tools/call; bearer auth; a browser cookie is refused; rate limit; body limit); end to end: a fake MCP client sets `ai.summary_panel`, the device document shows it at the next long poll, the audit row has the token id, undo restores it | `[mcp] enabled` false |
| 2 | **2** | Admin scope: `settings_overlay` table and `settings.value()`; live reload of `apply: live` keys; restart marking; `admin_setting_set`; `device_list`, `device_pair_start`, `device_revoke`; `role_list`, `role_set` with the cloud refusal; `secret_status`; `utubot mcp` stdio shim; web Settings page generated from the registry; `docs/settings.md` generated | `test_mcp_overlay.py` (overlay wins over `config.toml`; live key changes without restart; restart key marked; overlay change is audited; direct-read grep for live keys); `test_mcp_devices.py` (pair code shown once and stored hashed; revoke stops the token on its next call; the admin confirmation path); `test_mcp_roles.py` (cloud alias refused for each role, including `:cloud-fallback`); the 9 manual changes of section 9 replayed in a test on a temporary config | `[mcp] admin_tools` false |
| 3 | **3** | Phone: `DeviceSettingsApplier`, phone keys with `clients: ["phone"]`, `since: 4`; TV films keys in the synced table; secrets write through MCP with the confirmation rule of 4.2; microphone source, gain and listening mode only if the phone app gains them in a separate change | phone unit tests (applier maps each key; a server change applies at the next sync; a local change posts with `base_rev`); TV synced-table test (a test compares it with the schema); `scripts/happy_path.sh` step "settings from the server" on the mock backend; device settings document test for schema 4 | `[settings_sync]` as today |
| 4 | **4** | The assistant: `POST /v1/me/assistant` over the registry (8); confirmations by sentence; the acceptance sentences of 8.3; phone and TV entry points | scripted model tests: each sentence of 8.3 gives the listed result; a T4 key and a cloud alias are refused in every path; a test that the assistant's tool list is generated from the registry and contains no code or file tool | `[mcp] assistant` false |

Order: 1, then 2 (the manual changes need it), then 3 and 4 in either order after 2. Checkpoint 3 needs the phone
app's own change first (the applier), so its server half lands with the app release.

## 11. Changes to other documents (this checkpoint)

- `ai/WATCH_ALONG_PLAN.md`: sections 8 and 9 replaced by a pointer to this plan (the assistant and the MCP server are
  this plan's registry; `dev_request` removed; the section 9 tool table becomes the watch tools only); section 3 table
  `tool_confirmations` and `tool_audit` are the registry's; section 4 last row; section 12 row 6; section 13 row
  "MCP entry point".
- `ai/CONTRACT.md`: a short section "Configuration registry (plan, UTB-680)" that points here, until checkpoint 1 lands.
- `ai-backend/DEVLOG.md`: an entry for this plan.

## 12. Risks

| Risk | Effect | Answer |
|---|---|---|
| An agent sets a T3 key by mistake | Money or data leaves the home network | Confirmation for T3 by the asking token only; a cloud alias is always refused |
| A token leaks | Changes made in its scope | Scopes (4.1); tokens are hashed; device tokens revocable; audit with the token id; rate limit |
| An admin overlay hides a config change a reader expected | Confusion | `settings_get` shows the layer; the page shows the source |
| A restart key is changed and the server is not restarted | The value is not used yet | Saved and marked "applies at restart"; never shown as applied |
| The generated list drifts from `Config` | A key is missing or extra | The test of checkpoint 1 fails on any drift |
| The phone's applier misreads an unknown key | Bad state on the phone | Keys the client does not know are ignored (the rule of the device channel); tests of 10 |
| Undo restores a value the user has since changed | Lost work | Compare-and-set: undo is refused and shows the current value |
| Secret leaked through an argument log | Credential exposure | Audit stores `[secret]`; no tool returns a secret; tests grep the logs for a planted secret |

Not verified from here: the official MCP Python SDK's dependency weight (checked in checkpoint 1); whether the phone
keeps a long poll open in the background on its OS; how the TV's `films_*` preferences map to the schema's `store`
values; the owner's meaning of "TV selector" (12 in section 9).

Assumption: the "TV selector choice" of the manual list is a device setting (`ai.cut_jump` or `ai.auto_scroll_speed`),
because no other TV setting is a selector.
