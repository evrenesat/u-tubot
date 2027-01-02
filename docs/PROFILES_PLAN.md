# u·tubot profiles: inventory and design (checkpoint B0, UTB-1107)

Status: design, for Fable review before B1. No code changed by this note. Read-only inventory of the branch merge-base `1d7b3114e` against
`origin/main` of the u-tubot repo (`origin/main` was `6145151b6` at the B0 review, `7a30ef22a` at fix round 2, `54da31226` at the round 2
review, `cfc3d9a2f` at fix round 3, `7dc50b8e4` at round 4, `8dc8ad31d` at round 5, `358a32e02` at fix round 6, `670f15fbf` at fix round 7
and is `24d07ef2e` at fix round 8 (after `9050f7819`; `cb5243078` at the round 7 review); the branch merge-base is `1d7b3114e`, the parent of the branch's
first commit `3438ca771`, and `1d7b3114e` carries UTB-4049 on top of `670f15fbf` (UTB-4024), which carries `661b4e68f` (UTB-4014), which
carries `358a32e02` (PR #1196 on top of `33a28ca80`, which carries UTB-3550, UTB-3976, UTB-3873, UTB-1161, UTB-3989, UTB-3994 and UTB-3996);
`origin/main` `24d07ef2e` adds a happy-path script fix after `9050f7819` (UTB-4088), which follows `cb5243078` (UTB-4063) and `e5da39d2e` (UTB-1071); none of those commits changes backend routes or tables;
every line anchor below is from the branch merge-base `1d7b3114e`, and the route counts give both the merge-base and the current post-merge
`origin/main`), the sibling `MediaServiceCore`
checkout (`/root/code/u-tubot/MediaServiceCore`), and the voice plan
(`ai/VOICE_CONTROL_PLAN.md`) with `realtime/internal/intent/tools.go`. Source of the plan: `/var/tmp/utubot-plans/voice-remote-and-profiles-plan.md`
(r2) and its review (section 7 is the build list). Paths below are relative to `ai-backend/src/utubot/` unless they start with a repo folder.

The TCL and onn TVs were not touched: no app launch and no adb action. Every TV fact below is from source, and the emulator proof of the
account fields is recorded in section 3.6. The open TV checks are listed there too.

## 0. Summary

- The server keys every per-user row by a text column `user` (the bare user name from `users.toml`). 64 tables carry it: 59 in `db.SCHEMA`
  and 5 in the watchalong schema (`watchalong/schema.py`) that the same database loads (`db.py` l.598). Section 1 classifies all 64.
- Profiles are a sub-key inside the paired user: a profile-scoped row is keyed `data_key = <user>` (default profile, no row moves) or
  `<user>#<profile id>`. Shared TV settings, stream keys, cuts, budgets and consent stay on the user.
- The YouTube account the TV reports is a link key, never an authentication decision. Its stable form is an HMAC of the lower-cased email
  when the email is present, else the requested fallback: an HMAC of the account's int id plus name. A signed-out account with neither
  name nor email has no link key; the TV asks once (section 3.2) and keeps its current/default profile until the user answers; B2a/B3a
  assigns the anonymous profile when the answer is "use no profile" (section 6.1).
- The TV keeps its progress, continue list, states, subtitle prefs, per-series stream choices and outbox per TV, not per account. Those
  stores must be partitioned by profile before B2b enables a switch (section 4).
- B1's migration adds exactly the three named tables (`profiles`, `profile_links`, `profile_devices`) and moves no rows; B1 writes none of them either. Backup, integrity check and counts are part of the procedure (section 5). The nullable `cut_requests.profile_key` column carrying the requesting profile is added later with the profile switch (B2a/B3a, section 2.1a), not in B1.

## 1. Inventory: every per-user table (`db.SCHEMA` plus watchalong)

Classification: **P** = profile-scoped (a profile's own watching and choices), **U** = user-scoped (the household's or the server's),
**A** = auth, tokens and infrastructure (not per profile, not per TV choice). The "where" column names the code that reads or writes it.

### 1.1 Profile-scoped (P): 20 tables

| table (`db.py` line) | what it holds | where | notes |
|---|---|---|---|
| `film_progress` (l.345) | continue/resume rows per title | `film_progress.py`, `film_progress_routes.py`, `film_continue_routes.py`, `stremio_sync.py`, `film_episodes.py` (l.441 global scan), `film_ratings.py` (l.312 global scan), `taste_profile.py` (l.496, l.657 global scan) | the core of "continue/resume"; PK (user,id); the global scans read P rows of all keys and must account for profile keys |
| `film_progress_conflicts` (l.353) | progress conflicts to resolve | `film_progress.py` | follows progress |
| `film_progress_stremio_base` (l.358) | Stremio last-watched bases | `film_progress.py` | **P, but Stremio-bound**: see B4 |
| `film_continue_seen` (l.362) | the Continue watching `seq` and fetch time per paired device (`record`, `film_continue_seen.py` l.24) | `film_continue_seen.py` (`record` l.24, `behind` l.33-75 joining `device_tokens` l.57), `film_continue_routes.py` l.104 (`GET /v1/films/continue` records the fetch), `app.py` l.1480 (`GET /v1/admin/services` calls `continue_behind` l.1487) | **P**: the cursor belongs to one profile's `film_progress.seq`; `behind` is an all-key scan over `film_progress` (l.41-45) and joins `device_tokens` via the bare user (l.57), so a profile key maps through `base_user` for that join; never copied on take-over (device fetch cursor, section 6.2) |
| `film_states` (l.333) | want_to_watch, watched, liked, disliked (`film_states.py` l.22-28) | `film_states.py`, `film_state_routes.py`, `film_continue_routes.py`, `stremio_sync.py`, `film_episodes.py` (l.442 global scan), `film_ratings.py` (l.314 global scan), `taste_profile.py` (l.504, l.657 global scan) | the likes, dislikes and Want list of the plan; there is no separate likes or Want table; the global scans read all keys |
| `film_titles` (l.301) | titles the profile has seen (name, poster) | `film_states.py`, `stremio_sync.py`, `film_ratings.py` (l.313 global scan), `taste_meta.py` (l.113, one passed key), `taste_profile.py` (l.511, l.657 global scan) | P; the global scans read all keys |
| `film_prefs` (l.338) | `stremio_sync` flag, `synced_at`, `last_json`, `subtitle_json`, `progress_conflict` (added by `_add_missing_columns`, `db.py` l.489) | `film_subtitle_prefs.py`, `film_progress.py`, `stremio_sync.py` | **P with one U column**: `subtitle_json` and the Stremio fields are P (Stremio-bound); `progress_conflict` is U (the per-user conflict rule, `film_progress.py` l.425-446), stays on the bare user key and is never copied into a profile |
| `film_stream_prefs` (l.342) | the stream chosen per series | `film_stream_prefs.py`, `film_state_routes.py` | P (a viewing choice) |
| `films_library` (l.299) | the Stremio library snapshot, one JSON per user | `stremio_library.py`, `stremio_routes.py`, `taste_profile.py` (l.514, l.657 global scan) | **P, Stremio-bound**: never copied (section 6); the global scan in `taste_profile.users` reads all keys |
| `inbox` (l.269) | AI results for the viewer, read and dismiss state | `inbox.py`, `cuts.py` (`_finish` l.3858, `inbox.add` l.3867 ready cut), `app.py` (producers l.1771/1873/2020; inbox routes l.2122-2157) | P (plan says inbox is per profile) |
| `research_tasks` (l.381) | research questions and answers | `research.py`, `research_sessions.py`, `watchalong/session.py` | P; `id` is AUTOINCREMENT |
| `research_sessions` (l.388) | the session per subject | `research_routes.py`, `research_sessions.py`, `research.py` | P; `id` is AUTOINCREMENT |
| `research_urls` (l.396) | URL dedupe per user | `research.py` | P (per task); `task_id` follows `research_tasks.id` |
| `voice_commands` (l.282) | command history (text, outcome) | `voice.py`, `playback/routes.py` | P for the history page; retention is user-level |
| `screen_asks` (l.376) | questions asked about a TV screen | `screens.py`, `app.py` | P (follows the viewer) |
| `cut_choices` (l.243) | a viewer's cut choice per video | `cuts.py` | P |
| `briefings` (l.411) | stored briefing documents per viewer | `briefing.py` l.320-352 (`BriefingStore`), `briefing_writer.py`, `device_commands.py` l.337 (`POST /v1/me/command`) | P; `id` is server-made and kept under the profile key; the briefing view tokens (`BriefingViews` l.354) are bound to the profile key |
| `taste_profiles` (l.417) | computed taste profile document and brief | `taste_profile.py` l.531 (`stored`), l.600 (`recompute`), l.688 (`recompute_due`) | P (derived from this profile's watching); UTB-1093 is now in the schema |
| `taste_exclusions` (l.420) | excluded titles and channels | `taste_profile.py`, `taste_routes.py` | P |
| `taste_prefs` (l.422) | taste switch | `taste_profile.py`, `taste_routes.py` | P |

All 59 `db.SCHEMA` tables with a `user` column are classified here. The plan's taste profile (UTB-1093) is no longer missing: its three
tables are in the schema and P, and `film_continue_seen` (UTB-4049) is P. The phone's chosen profile is not a user-column table; it lives in `profile_devices` (section 5).

### 1.2 User-scoped (U): 30 tables in `db.SCHEMA` (the 5 watchalong U tables are in 1.3a)

These are the household's, shared by every profile of the user, or they describe the TV rather than a viewer.

| table | holds | where | why U |
|---|---|---|---|
| `settings_values`, `settings_rev`, `settings_audit`, `device_settings_state` (l.117-127) | TV and server settings per user and device | `devicesettings.py`, `auth.py`, `settingsschema.py` | "TV settings" are shared by the household (plan: settings stay shared) |
| `policy_overrides` (l.114) | per-user policy overrides | `settings.py`, `devicesettings.py`, `auth.py` | policy is the user's |
| `user_default`, `user_panel_default` (l.52-53) | prompt defaults | `settings.py`, `prompts.py` | U |
| `prompt_sets` (l.49) | prompt sets | `prompts.py` | U |
| `user_secrets`, `user_secret_rev`, `user_secret_deliveries` (l.138-143) | encrypted secrets, incl. the stream add-on address, RD token and the Stremio secret `films_stremio_auth` | `secretstore.py`, `stremio_library.py`, `userproviders.py` | **U, not A**: stream keys stay on the user (section 0). The AAD binds the user name (`secretstore.py` l.169): a rename breaks ciphertext. The Stremio secret is per profile when B4 lands; it is re-keyed then, not moved |
| `user_providers` (l.296) | the user's own upstream and api key | `userproviders.py`, `screens.py`, `research.py`, `app.py`, `captions/jobs.py` | U (per user upstream) |
| `user_usage` (l.365), `tier2_usage` (l.47) | cost and calls per day, tier 2 usage | `userproviders.py`, `llm.py`, `app.py`, `webauth.py`, `assess.py`, `status.py` | budget is per user |
| `user_voice` (l.280) | voice retention days | `voice.py` | U (retention is the household's) |
| `device_voice` (l.275) | voice consent per device | `voice.py`, `auth.py` | U; consent is per device, which is per TV |
| `cut_requests` (l.168) | director's cut requests | `cuts.py`, `autocuts.py`, `studio*.py`, `shelf.py`, `processed.py`, `watch/service.py` | a U job keyed by bare user; the nullable `profile_key` column carrying the requesting profile is added later in B2a/B3a, not in B1 (section 2.1a) |
| `cut_channel_modes`, `auto_cut_channels`, `auto_cut_seen_channels`, `auto_cut_log`, `cut_names`, `cut_last_presets` (l.179-251) | cut modes, auto-cut channels and log, names, last presets | `cuts.py`, `autocuts.py`, `app.py` | U (settings of the cut feature) |
| `studio_runs` (l.219) | studio run per user | `studio.py` | U |
| `batch_tasks`, `user_subscriptions`, `verdicts` (l.64-72) | assessment queue, subscription state, verdicts | `batch.py`, `assess.py`, `app.py`, `artifacts.py` | U: the plan's rule says subscription state is per user and video, shared by the household |
| `transcript_requests` (l.25) | transcript request per user | `transcript_source.py` | U |
| `screen_state`, `screen_history` (l.368-372) | the TV's latest and past screen reports | `screens.py` | **U**: keyed by device; a device is a TV, and the TV's screen is not a viewer's data |

Ambiguous, decided here: `cut_choices` is **P** (a viewer's pick); `cut_requests` is **U** (a job keyed by the bare user, with the requesting profile carried in a nullable `profile_key` column added later in B2a/B3a, section 2.1a). `film_prefs.progress_conflict` is a
U column in a P table: it stays on the bare user key. All three are in the B1 test matrix.

### 1.3 Auth, tokens and infrastructure (A): 9 tables, never partitioned

User-scoped secrets (`user_secrets`) are not here; they stay U in section 1.2 because stream keys stay on the user.
`device_tokens` (l.98), `pair_codes` (l.101), `web_logins` (l.105), `enrollments` (l.109), `sessions` (l.154), `user_passwords` (l.152),
`device_reports` (l.145), `feedback` (l.165), `jobs` (l.75; `jobs.user` is the owner of a captions job). `device_tokens.user` is the one
link from a TV to its user: it does not change in the profile design. `job_events` has no `user` column (keyed by `jobs.id`) and is not
counted.

### 1.3a Watchalong (U): 5 user-column tables, plus 4 without a user column

`watchalong/schema.py` has nine tables. Five carry a `user` column and are U in B1 (watch rooms are the household's; an assumption, section 8):
`personas` (l.4), `room_sessions` (l.19), `utterances` (l.43), `role_calls` (l.52), `watch_settings` (l.62). The other four have no `user`
column and are not counted: `persona_versions` (keyed by `persona_id`), `context_items` and `prewatch_jobs` (keyed by `subject_key`) follow
their parent and are U; `alias_probes` (keyed by model alias) is global.

### 1.3b Totals

Checked by a script that creates `db.SCHEMA` and `watchalong/schema.py` in memory and lists the tables with a `user` column:
59 in `db.SCHEMA` (20 P + 30 U + 9 A, none missing or extra) and 5 in watchalong (U). **64 in all**: 20 P, 35 U, 9 A.
The plan said "about 55"; the taste tables, `film_continue_seen` and the 5 watchalong tables make the difference.

### 1.4 Routes that read the user (the resolver's call sites)

`ai-backend/src/utubot/app.py` `current_user` (l.813) and `authenticated` (l.790) resolve the `UserConfig`. Counted in the top-level
`src/utubot/*.py` modules at the branch merge-base `1d7b3114e`: 241 route decorators (`@app.get/post/put/delete`) across 19
modules; the three `mcp_server.py` routes are themselves `@app.post/get/delete` decorators (`mcp_server.py` l.119, l.141, l.149) and are already included in that 241 count, and `mcp_server.py` has no `@router` decorators; 176 exact `Depends(current_user)` dependencies plus one `Depends(current_user_or_query)` (`app.py` l.2163), i.e. 177 dependencies across 18 modules; and `user.name` in 273 occurrences
across 20 top-level modules (265 of them in the 19 decorator modules; `auth.py`, `research.py` and `webauth.py` add the other 8; `film_continue_routes.py` l.104 adds the 273rd with `record(svc.db, user.name, device_id, answer["seq"], now)`).
`watchalong/routes.py` and `playback/routes.py` add more. At current `origin/main` `24d07ef2e` (after `9050f7819`; `cb5243078` at the round 7 review) the counts are the same: 241 decorators (UTB-4014's two admin routes `GET /v1/admin/users/{name}/secrets` and `POST /v1/admin/tv-accounts` in `app.py` are already in the merge-base `1d7b3114e`), 177 dependencies and 273 `user.name` occurrences; the main commits after `1d7b3114e` (UTB-1071, UTB-4063, UTB-4088 and the happy-path script fix `24d07ef2e`) touch no backend route module. B1 is built from post-merge main and checks its matrix against 241/177/273 (also 241/177/273 at the merge-base `1d7b3114e`). The web UI (`web/`) reaches the same routes through a cookie session.

Route groups that read a P table (B0 grouping; every module is named so B1 can check the list against `app.routes`):

| route group (prefix) | modules | P tables touched | class |
|---|---|---|---|
| `/v1/films/progress`, `/v1/films/continue` | `film_progress_routes.py`, `film_continue_routes.py` | `film_progress`, `film_progress_conflicts`, `film_states`, `film_continue_seen` (GET `/v1/films/continue` records the fetch seq under the profile key, `film_continue_routes.py` l.104 via `film_continue_seen.py` l.24), `taste_profiles` (PUT progress recomputes via `svc.taste.mark`, `film_progress_routes.py` l.95) | P |
| `/v1/films/prefs/progress` (GET, PUT) | `film_progress_routes.py` l.55, l.60 | `film_prefs.progress_conflict` (the U column, stays on the bare user key) | U |
| `/v1/films/states*`, `/v1/films/stream-prefs/{series}` | `film_state_routes.py` | `film_states`, `film_titles` (`film_states.py` l.119,125,131,162,234-239; route `/v1/films/states/titles` l.120), `film_stream_prefs`, `taste_profiles` (`svc.taste.mark` at `film_state_routes.py` l.93,116) | P |
| `/v1/films/prefs/subtitles`, `/v1/films/subtitles*` | `filmroutes.py` | `film_prefs.subtitle_json` (the choice, P); the subtitle files are a shared cache | P |
| `/v1/films/library`, `/v1/films/catalog*`, `/v1/films/search`, `/v1/films/stremio/*` | `stremio_routes.py` | `films_library`, `film_progress_stremio_base`, `film_prefs.stremio_sync` (P, Stremio-bound); the Stremio secret in `user_secrets` (U, B4) | P (B4) |
| `/v1/me/research*` | `research_routes.py` | `research_tasks`, `research_sessions`, `research_urls` | P |
| `/v1/me/briefings`, `/v1/me/briefings/{id}`, `/v1/me/briefings/{id}/assets/{asset_id}`, POST `/v1/device/briefings/{id}/view`, `/b/{briefing_id}`, POST `/v1/me/briefings` | `briefing.py` l.409, l.413, l.420, l.447, l.463; `briefing_writer.py` l.302 | `briefings` | P; the view-token routes (`briefing.py` l.399 `briefing_user`, `BriefingViews` l.354) resolve the base user and bind the token to the profile key, so `/b/{briefing_id}` and the document/asset routes read only that profile's briefing |
| `/v1/me/command` (POST) | `device_commands.py` l.317 (`svc.briefings.get` l.337) | `briefings` (P validation); device ownership and queueing stay on the user | P |
| `/briefing/` (GET, static template) | `app.py` l.999 | none; the page fetches the briefing routes above | none |
| `/v1/me/taste` (GET, PUT) | `taste_routes.py` l.40, l.44 | `taste_profiles`, `taste_exclusions`, `taste_prefs` | P |
| `/v1/inbox`, `/v1/inbox/videos`, `/v1/inbox/read`, `/v1/inbox/read-all`, `/v1/inbox/dismiss`, `GET /v1/videos/{video_id}/insight`, `GET /v1/videos/{video_id}/summary`, `GET /v1/videos/{video_id}/captions` | `app.py` l.2122-2157 (the five inbox routes; `/v1/inbox/videos` is UTB-3550's, `svc.inbox.list_videos(user.name, limit)`), l.1771 (insight; `svc.inbox.add` l.1789), l.1873 (summary; add l.1912), l.2020 (captions; add l.2039); `inbox.py`; `cuts.py` `_finish` l.3858 (`inbox.add` l.3867, ready cut) | `inbox` | P; every producer adds under the profile key, not `user.name` or the U `cut_requests.user`; cuts' ready cut uses `cut_requests.profile_key` when the column exists (B2a/B3a, section 2.1a) |
| `/v1/voice/commands*`, `/v1/me/playback*` | `voice.py`, `playback/routes.py` | `voice_commands` (history; retention is U in `user_voice`) | P |
| `/v1/me/screen/ask*` | `screens.py` | `screen_asks` | P |
| `/v1/me` (GET) | `app.py` l.1158 | none; gains the `profile` field (B1) | none |
| `/v1/processed`, `/v1/shelf` | `app.py` l.2106, l.2114; `processed.py`, `shelf.py` | `jobs` (A; `jobs.user` owner), `cut_requests` (U), `summaries` (no user column) | U |
| `/v1/device/screen` (POST) | `screens.py` l.1674 | `screen_state`, `screen_history` (U; keyed by device) | U |
| `/v1/admin/services` (GET) | `app.py` l.1480 (call `continue_behind` l.1487); `film_continue_seen.py` l.33-75 (`behind`) | `film_continue_seen`, `film_progress` (P), `device_tokens` (A) | admin route (`Depends(admin_user)`, not a `current_user` route); all-key scan of P rows: maps each profile key through `base_user` for the `device_tokens` join (`film_continue_seen.py` l.57) |
| cuts (`cut_choices`), settings, policy, budgets, secrets, providers, voice consent, studio, batch, verdicts, `/v1/me/voice*`, `/v1/me/screen` and `screen_state`/`screen_history` | `cuts.py`, `app.py` (`GET /v1/videos/{video_id}/cuts` l.2182, reading `cut_choices` via `cuts.py` l.1633/2744; `PUT /v1/videos/{video_id}/cut-choice` l.2316), `settings*.py`, `userproviders.py`, `voice.py`, `screens.py`, `studio*.py`, `batch.py`, `assess.py` | the U tables of section 1.2; `cut_choices` is P; `cut_requests` is U with `profile_key` carrying the requesting profile once added in B2a/B3a; `cut_last_presets` stays U; `film_prefs.progress_conflict` stays U | U (except `cut_choices`) |

Modules that touch a P table without being a route are the B1 risk: `film_progress.py`, `film_states.py`, `film_subtitle_prefs.py`,
`film_stream_prefs.py`, `stremio_library.py`, `stremio_sync.py`, `film_continue.py` (pure derivation, receives rows), `film_continue_seen.py`,
`film_episodes.py`, `film_ratings.py`, `taste_meta.py`, `taste_profile.py`, `watchalong/session.py`, `research.py`, `research_sessions.py`, `briefing.py`,
`briefing_writer.py`, `inbox.py` and `cuts.py`.
They take the profile key as an explicit argument, not from a request, so B1 threads the key through them as well as through the routes.
Global scans that read P rows of all keys must stay global or be adapted deliberately. Each scan treats the stored `user` column as a
data key; where it needs a U row or the base user (auth, `user_voice` retention, devices), it maps the key through `base_user(data_key)`
(the text before `#`, a new helper in `profiles.py`, B1):

- `film_ratings.py` `_series_ids` (l.308-323), `film_episodes.py` `due_titles` (l.438-445) and `taste_profile.py` `users` (l.655-660)
  union P tables over all keys: stay global; `taste_meta.py` `missing(user)` (l.109-120) reads `film_titles` for one passed key (the profile key).
- `film_continue_seen.py` `behind` (l.33-75) scans every `film_progress` key (l.41-45) and joins `film_continue_seen` on that key
  (l.54-60); it stays global across profile keys, maps each profile key through `base_user` for the `device_tokens` join (l.57),
  and `record` (l.24) writes `film_continue_seen` under the profile key from `GET /v1/films/continue` (`film_continue_routes.py` l.104).
  `GET /v1/admin/services` (`app.py` l.1480, call l.1487) calls `behind` (`continue_behind`).
- `voice.py` `prune_all` (l.201-206) scans `SELECT DISTINCT user FROM voice_commands` (P keys) and passes each key to `prune`
  (l.193-199), whose `retention_days(user)` (l.148-153) queries U `user_voice` by the bare user name. B1 maps each key through
  `base_user` for `retention_days`/`user_voice` and deletes `voice_commands` rows for that P key by its base user's retention.
  `set_retention` (bare U user) prunes every P key of that user (or `prune_all` for that base user), so retention 0 drops all profile
  histories; `add_command` and `commands` take the P key for `voice_commands` but `base_user` for `retention_days` and
  `auth.list_devices`.
- `screens.py` all-key scans `requeue_stale` (l.1458), `prune` (l.1472) and `start` queue (l.1485-1488) stay global across keys; the worker
  `run_one` (l.1511-1516) takes the row's P key for `screen_asks` and `auth.user_config(base_user(row["user"]))` for auth.
- `research.py` all-key scans `requeue_stale` (l.2607), `prune` (l.2615), `prune_frames` (l.2634), `start` queue (l.2655) and
  `resume_speech` (l.2671) stay global across keys; the worker `run_one` (l.2714-2729) uses the P key for the task row and
  `auth.user_config(base_user(row["user"]))` for auth.
- `briefing.py` `prune` (l.347) deletes by `created_at` across all keys (global, deliberate).
- `research_sessions.py` `backfill` (l.81-106) scans all `research_tasks` with `session_id IS NULL` and joins/creates sessions under
  the same P key `row["user"]`; it needs no base-user lookup and stays global.

The per-route list (241 decorators on post-merge main `24d07ef2e` and at the merge-base `1d7b3114e`) is generated from `app.routes` in B1 and checked by the isolation
test (section 7, item 2). `watchalong/routes.py` touches only the watchalong U tables of section 1.3a. `shelf.py` reads the U `jobs` and
`cut_requests` tables and only imports the `THUMBNAIL_URL` constant from `inbox.py`; it touches no P table.

## 2. Data-key design

### 2.1 The key

- `data_key(user, profile) -> str`: the default profile (`profile_id is None` or the profile row with `kind = 'default'`) returns the bare
  `user` name. Every existing row already belongs to the default profile, so zero rows change (B1 writes no data).
- Any other profile returns `f"{user}#{profile_id}"`. `#` is not allowed in a user name (`USER_NAME_RE`, `auth.py` l.106 allows only
  `A-Za-z0-9._-`), so a profile key never collides with a real user.
- Anonymous profile: `f"{user}#anon-{device_group}"` (section 6).
- The key is stored in the P tables' existing `user` column. No column is renamed; no type changes. The P rows of a new profile are
  inserted under the new key. The index `(user, ...)` on each P table already serves the lookup.
- Mixed table `film_prefs`: its P columns (`subtitle_json`, `stremio_sync`, `synced_at`, `last_json`) are read and written under the
  profile key; its U column `progress_conflict` is always read and written under the bare user key (`film_progress.py` l.425-446), including
  the `/v1/films/prefs/progress` route (`film_progress_routes.py` l.55, l.60). A profile row's `progress_conflict` is ignored (the default
  `ask`); the bare user row is the one source of the per-user conflict rule.
- `base_user(data_key)` helper: returns the text before `#` (the bare user name) when a P key reaches a U lookup or auth call
  (`auth.list_devices`, `auth.user_config`, `user_voice` retention). It never changes a P-table query: those keep the full data key.

### 2.1a Cuts: U job carrying the requesting profile

`cut_requests` stays a U job keyed by the bare user name (`cut_requests.user`): queue caps, ownership checks, studio, shelf, `processed.py`,
`watch/service.py` and U `cut_last_presets` all use it. The requesting profile is carried in one nullable additive column
`cut_requests.profile_key TEXT`, added with the profile switch in B2a/B3a, not in B1 (B1's migration adds only the three named tables,
task text, section 5). NULL means "no profile key recorded": a background/server-created job, or a viewer request written before the
column existed (adding the nullable column leaves existing rows NULL); such a row routes to the bare user key, the default profile, so
existing rows need no rewrite. `cuts.create` stores the requesting profile key (`current_profile_key`) in `profile_key` for a new
viewer request: the bare user name for the default profile (section 2.2), `<user>#<profile id>` for a named or anonymous profile;
background/server-created jobs store NULL. A backfill or acceptance check treats NULL as the bare user key (default profile) for inbox
routing, not as proof that the job is background, and a default-profile viewer request must store the bare user name explicitly, never NULL.

- `cuts.choose(user, profile_key, video_id, ...)` writes P `cut_choices` under `profile_key` and U `cut_last_presets` under the bare
  `user` (preset lookup stays on the bare user's prompt sets). `_remember_request(row, profile_key)` passes `row["user"]` and the
  requesting `profile_key` (the row's `profile_key` when set, else bare user) to `choose`; `_finish` adds the ready-cut `inbox` row under
  `row["profile_key"]` (bare user when NULL, the default profile for a legacy request or a background job), never under `row["user"]` when a profile key is set. `dismiss` checks ownership with bare
  `user` and deletes the profile's `cut_choices` row (`profile_key`); fill uses the request row's `profile_key`.
- The routes `/v1/videos/{video_id}/cut-choice` (`app.py` l.2316) and `/v1/videos/{video_id}/cuts` (`app.py` l.2182, reading
  `cut_choices` via `cuts.py` l.1633/2744), cuts creation and fill pass `current_profile_key` beside `current_user`; `cut_requests`
  lookups by user and `cut_last_presets` keep the bare `user.name`. An existing active request reused across profiles keeps its stored
  creator `profile_key` for the ready inbox row while `_remember_request` records the caller's own P `cut_choices` under the caller's
  profile key.

### 2.2 The resolver: one function

One function, called once per request by the auth dependency; routes never compute keys themselves:

```
profile_key(principal, request) -> str   # ai-backend/src/utubot/profiles.py (new, B1)
```

It reads the device's active profile id (section 2.3), returns the `data_key`, and puts the profile name and id on
`request.state` for the response (`GET /v1/me` gains `profile` with the name). A device with no `profile_devices` row (every device after B1)
resolves to the default profile (`profile_id = None`, bare user key); B1 never writes a `profile_devices` row. Named and anonymous profiles
are resolved only after B2a/B3a has stored the device's assignment (section 6.1). Routes that need a P table take the key from a dependency
`current_profile_key` (new), not from `user.name`. U tables keep `user.name`. Routes reached with a briefing view token (`briefing_user`,
`briefing.py` l.399) resolve the base user from the token and take the profile key from the token's binding (recorded by
`POST /v1/device/briefings/{id}/view` from the requesting profile), not from the request's device or header.

Where it lives: `app.py` `authenticated` (l.790) returns a `UserConfig`; `current_profile_key` is a new dependency beside
`current_user` (l.813). `current_user` itself is unchanged. `ai-backend/tests/test_webui.py::test_every_data_route_requires_authentication`
(l.266-278) requests every non-public route anonymously and asserts 401; it does not assert a `Depends(current_user)` dependency, so it
cannot by itself catch a route that was not wired to `current_profile_key`/`current_user`. B1's route matrix (section 7 item 2) and a
route dependency check in B1 must assert that each P route takes the profile key (or `current_user` where it still reads only the user).

### 2.3 How a device or request names its profile

- **TV (device token):** the device's active profile is stored in a new table `profile_devices(device_id, profile_id)` (additive,
  section 5). The device id comes from `auth.device_id_of(principal)` (`auth.py` l.484), never from a parameter. The TV's active profile
  is set by the TV's own choice (B3a) or by the YouTube account link (B2a). No row -> default profile (bare key).
- **Phone (page or app):** each phone is set to ONE profile (owner answer, 7 Dec 18:58). The phone is a paired device too, so the same
  rule applies: `profile_devices` names its profile; no row -> default. The phone may send an `X-Utubot-Profile` header only to choose a
  profile of its own user for that request.
- **Web session or config token:** no device id (`device_id_of` returns None). A web session uses the default profile of the user unless
  the request sends `X-Utubot-Profile`, validated the same way. A config token has no device and no profile choice beyond the default;
  it does not use the header.
- **`X-Utubot-Profile` header:** its value is the profile id (`profiles.id`, exact string), never the profile name. It is optional. On a
  device it takes precedence over the stored `profile_devices` row for that request only (the stored row is not rewritten); without it the
  order is the stored device profile, then the default. The server validates the id against `profiles` for the authenticated user: an
  unknown id or a profile of another user is refused 404 (the same as an unknown profile, section 7 item 1).

## 3. How the TV reports its YouTube account

### 3.1 What the TV has today (source)

- `MediaServiceManager.getSelectedAccount()` (`common/src/main/java/com/liskovsoft/smartyoutubetv2/common/misc/MediaServiceManager.java`
  l.515) returns `mSignInService.getSelectedAccount()`. `addAccountListener(AccountChangeListener)` (l.500) registers; the listener
  gets `onAccountChanged(Account)` (l.94-96), fired at l.532-533.
- The `Account` interface (`MediaServiceCore/mediaserviceinterfaces/.../oauth/Account.java`) has `int getId()`, `String getName()`,
  `String getEmail()`, `getProfileName()` (a per-TV local name, not Google), `getSharedProfileName()`, `hasChannel()`, `isEmpty()`.
  The plan did not list `getProfileName()`; it is a local label and is not a link key.
- The implementation (`MediaServiceCore/youtubeapi/.../googlecommon/service/oauth/YouTubeAccount.java`):
  - `from(AccountInt)` (l.27-39) copies name, email, selected, channel, page token, channel name. It **does not set `mId`**, so an account
    built from the live API has `getId() == 0`.
  - `from(String spec)` (l.41-70) reads `mId` from field 0 of the persisted spec, which `YouTubeAccountManager` wrote earlier. So `getId()`
    is a per-TV index that can be reused or lost when the account list is rebuilt. It is not a Google id.
  - `getEmail()` (l.98) is copied from `AccountInt`. `AccountSettingsPresenter` l.223 and `AccountSelectionPresenter` l.141 both guard
    `getEmail() != null`; so it is nullable in practice.
  - `isEmpty()` (l.113) is true when name and email are both null: that is the "signed out / no account" state.
- `ANONYMOUS_PROFILE_NAME = "anonymous"` (l.14) names the signed-out profile of the YouTube side. `getProfileName()` (l.121-122)
  returns the stored local profile label `mProfileName` when it is set; otherwise it falls back to `getNameProfileName()` (l.133-134),
  which returns the account name with spaces replaced by `_`, or `anonymous` for an account with no name. A profile that renamed its
  local label therefore keeps that stored label, independent of the account name.
- No u-tubot code reads the account today (confirmed with a grep for `getSelectedAccount` and `AccountChangeListener` in
  `common/src/main/java`, all SmartTube features, none u·tubot profile code).

### 3.2 The link key

- **Email present:** `link_kind = 'email'`, `link_hmac = HMAC_SHA256(server_key, lower(strip(email)))`, computed on the server. The TV sends the email once over
  TLS to its own server (open, section 8), and the server stores only the HMAC (no raw email at rest). The HMAC key is a
  server secret from `security.*` config (env var named in config, never in the tree).
- **No email (fallback, as the task requested):** `link_kind = 'id_name'`, `link_hmac = HMAC_SHA256(server_key, "<int id>\0" + strip(name))`
  computed on the server: the account's int id in decimal plus its trimmed name, separated by NUL. The TV sends the id and name once; the
  server stores only the HMAC. This is the requested stable-id fallback when there is no email. Caveats from section 3.1: `getId()` is 0
  for a live API account (`from(AccountInt)` does not set `mId`) and a per-TV index from the persisted spec (`from(String spec)`), and
  the name can change (`YouTubeAccountManager.java` l.372-373: the account is matched by its sign-in, "not by the name, which changes,
  e.g. when a channel is created"). The fallback is still the link key for accounts without an email, best-effort on those facts; it
  is not an authentication decision. A signed-out account with no name and no email (`isEmpty()` true) has no link key.
- **Existing precedent:** `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/storage/AccountKeys.java` l.33-43 already derives
  the account settings key from the same inputs: email trimmed and lower-cased (empty when absent) plus trimmed name, SHA-256 with a
  fixed `electriceel` prefix. The server link uses the same normalised inputs but keyed by the server HMAC secret, and `link_kind`
  separates the email-only HMAC from the id-plus-name fallback.
- **No link key:** the owner's answer (`voice-remote-and-profiles-plan.md` r2, "Owner answers (7 Dec 18:58 NL)",
  item 1) asks once on the TV for a new, unseen account: start a new empty profile, link it to an existing profile, or use no profile
  (B2a, the prompt; section 6 for the empty start). A signed-out account (`isEmpty()` true, no name, no email) gets the same prompt; the
  owner's answer covers any unseen account, the signed-out case is an assumption (section 8). Until the user answers, the device keeps
  its current profile (the default after B1); if the answer is "use no profile", B2a creates and assigns the anonymous profile (section 6.1).
- The TV reports `{"link": {"kind": "email", "hmac": ...}}`, `{"link": {"kind": "id_name", "hmac": ...}}` or `{"link": null, "label": <name>}`.
  The raw email, id and name are sent once to the server (for the HMAC) and only the HMAC is stored (open, section 8). Whether the TV can
  send them in a request at all is a server policy decision recorded for B2a.

### 3.3 Why not a server user per account

A server user is an authentication unit (token, password, budget, upstream, `users.toml` block). A TV that reports an account id would
choose its server user from an unauthenticated claim. The profile design keeps the token as the only authentication, and the account is
a lookup from `profile_links` inside the paired user (section 5).

### 3.4 What it means for the device

- `profile_devices` gives each device one profile. A linked account on the TV selects that profile (B2a: reported, shown, nothing
  switches; B2b: the switch is enabled after section 4).
- Same account on another TV: the same HMAC gives the same profile row, so the two TVs show the same profile. The link is in
  `profile_links`, one row per (user, link_kind, link_hmac).
- Two Google accounts on one TV: the TV reports the selected one only. Switching accounts is the switch.

### 3.5 Stable id proposal (for the owner's review)

`profile_links(user, link_kind, link_hmac, profile_id)` with `link_kind in ('email', 'id_name')`. `email` is the HMAC over the normalised
email (lower-cased, trimmed); `id_name` is the HMAC over the decimal int id and trimmed name separated by NUL. One email gives one
email link; the fallback gives one id-name link for accounts with no email. A future kind (Stremio id, a custom id) adds a row kind,
not a column.

### 3.6 Account fields: emulator proof and the TV checks

Status of the proof: the field facts in section 3.1 are from source, and the emulator half was run for this checkpoint. The TCL and onn
TVs were not touched (no app launch and no adb action on them).

Emulator run: x86 TV image 1920x1080 (AVD `tv`, port 5554), a `stutubot` debug APK built from this tree, `-dns-server 192.0.2.1` so no
route out and no YouTube contact. A temporary debug-only harness (removed after the run; no code committed) constructed accounts with
`YouTubeAccount.from(AccountInt)` and `YouTubeAccount.from(String spec)` on the emulator and logged `getId()`, `getEmail()`, `getName()`,
`isEmpty()` and `getProfileName()`:

- `from(AccountInt)` with name "Ada", email "ada@example.com": `id=0`, `email=ada@example.com`, `name=Ada`, `isEmpty=false`,
  `profile=Ada`. Live API path: `getId()` is 0, `getEmail()` is the account email.
- `from(spec)` with stored id 7, email "ada@example.com", name "Ada": `id=7`, `email=ada@example.com`, `name=Ada`, `isEmpty=false`.
  Persisted path reads the stored id.
- `from(spec)` with stored id 7, no email, name "Ada": `id=7`, `email=null`, `name=Ada`, `isEmpty=false`. `getEmail()` is nullable.
- `from(spec)` with stored id 0, no email, name "Ada": `id=0`, `email=null`, `name=Ada`, `isEmpty=false`.
- `from(spec)` with no name and no email, and `fromToken`: `id=0`, `email=null`, `name=null`, `isEmpty=true`, `profile=anonymous`.

So on the emulator: `getId()` is 0 for a live API account and reads the stored index from the persisted spec; `getEmail()` is non-null
when present and null when absent; `isEmpty()` is true for a signed-out account; with no stored `mProfileName` the emulator showed
`getProfileName()` falling back to `getNameProfileName()` (`Ada`, or `anonymous` when there is no name).
The real-TV checks remain open for B2a (the facts on the TCL and the onn, not done here):
1. Does `Account.getEmail()` return a non-null email for a signed-in account (Settings > Accounts shows it in `AccountSettingsPresenter`
   l.223 when present)?
2. Is `getId()` 0 (from the live API) or the stored index (from the persisted spec) after a reboot?

No owner comment is cited for the no-account case. The design assumes it (section 8): profiles must work with no account, and with no
account there is no link. Until the prompt of section 3.2 is answered the device keeps its current profile (the default after B1); if
the owner answers "use no profile", B2a creates and assigns the anonymous profile (section 6.1). What needs the owner's TV is listed
above; the coordinator asks the owner ONE question (one card) covering both TV facts: "On your TV, does Settings > Accounts show your
Google email under your name, and after a reboot does the account keep the same stored id/index or does `getId()` become 0?" No second
owner card is sent for B0.

## 4. TV local stores and sync cursors (not per account)

All stores are `SharedPreferences` in `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/utubot/`. `UtubotSettings.java` l.18
says the settings are "shared by every account". The stores that hold a viewer's data must be partitioned by profile id before B2b
enables a switch, or person A's local progress is uploaded to person B's profile.

| store (prefs name) | class | what | partition needed |
|---|---|---|---|
| `utubot_films_progress` + `utubot_films_progress_sync` (`seq`) | `UtubotFilmsProgress.java` l.38, l.118-120 | progress and its upload cursor | **yes**: the cursor `seq` belongs to one profile's `film_progress.seq` |
| `utubot_films_continue` | `UtubotFilmsContinue.java` l.30 | the TV's copy of the server's `GET /v1/films/continue` list (derived from P `film_progress`), keeping `body`, `etag` and `fetched_at` | **yes**: per profile, like progress; a switch must not show A's Continue row or reuse A's ETag/fetched_at |
| `utubot_films_episodes`, `utubot_films_episode_times`, `utubot_films_episode_names`, `utubot_films_episode_requests`, `utubot_films_dismissed`, `utubot_films_progress_base`, `utubot_films_progress_conflicts` | same, l.108-125 | episodes, times, names, dismissals, Stremio bases, conflicts | **yes** |
| `utubot_film_states` (`seq`) | `UtubotFilmStates.java` l.33, l.36 | likes, dislikes, Want, watched and their cursor | **yes**: cursor `seq` per profile (`film_states_seq`) |
| `utubot_film_states` sync | `UtubotFilmStatesSync.java` | upload of states | **yes** |
| `utubot_films_watchlist` | `UtubotFilmsWatchlist.java` l.23 | the owner's Stremio library import (My list, resume positions, watched marks), matching the Stremio-bound server `films_library`; not the Want list (`film_states`) | **yes**: Stremio-bound data becomes per profile in B4; a new profile's Stremio data starts empty (section 6) |
| `utubot_film_subtitle_prefs` | `UtubotFilmSubtitlePrefs.java` l.22 | subtitle choice per title | **yes** (a viewing choice) |
| `utubot_film_subtitles`, `utubot_film_audio`, `utubot_film_releases`, `utubot_film_lengths` | `UtubotFilmSubtitles.java` l.26, `UtubotFilmAudioChoice.java` l.22, `UtubotFilmReleases.java` l.22, `UtubotStreamLength.java` l.85 | caches and per-title choices | caches: no (shared, per TV); choices: **yes** |
| `utubot_cut_outbox` (`UtubotCutOutbox.java` l.36, l.143) | outbox of cut requests and events | **yes** while a request is pending (it would be sent under the wrong profile) |
| `utubot_cut_waiting` (`UtubotCutWaitlist.java` l.25) | cut waitlist | **yes** |
| `utubot_settings` (`UtubotSettings.java` l.40, l.82, l.955-960) | url, token, settings, and the per-series stream choice `films_stream_prefs` (l.82, l.955-960; mirrored to the server's P `film_stream_prefs` via `UtubotStreamPrefs.java`) | **mixed**: url, token, household settings and the U `films_progress_conflict` stay shared (no partition); **`films_stream_prefs` must be partitioned per profile** (key `<prefs name>.films_stream_prefs.<profile key>` or a separate per-profile store) |
| `utubot_settings_sync`, `utubot_settings_pre_sync` (`UtubotSettingsSyncRunner.java` l.34-35) | settings sync state and pre-sync copy | no (the household's settings) |
| `utubot_sidebar_usage`, `utubot_whats_new`, `utubot_update_state` | usage counts, what's new, update state | no (per TV) |
| `utubot_film_states` disk caches, `UtubotDiskCache.java`, `UtubotBrowseCache.java`, `SummaryCache.java`, `UtubotCaptionStore.java` | caches | no (keyed by video and shared) |

Rule for B2b: a store that is "yes" is keyed `<prefs name>.<profile key>` (or a file per profile) and a switch clears nothing: the old
profile's files stay for the switch back. The emulator proof (plan B2b) runs two fake accounts and checks that progress written under A
never appears under B.

## 5. Migration procedure for B1

Principle: **B1 adds exactly the three named tables and moves no rows.** The owner's data is the default profile of the user. A rollback is a code
revert; the tables can stay (the repo's rule: additive only, `ai-backend/tests/test_db_migrations.py`).

Additive tables only (in `db.SCHEMA`, `CREATE TABLE IF NOT EXISTS`), as the task text requires. B1 adds no other table or column:
the `cut_requests.profile_key` column of section 2.1a is added later in B2a/B3a with the profile switch, not in B1, so a B1 acceptance
or migration check written against "only the three additive tables" passes:

```sql
CREATE TABLE IF NOT EXISTS profiles(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,   -- kind: default|named|anonymous
  created_at REAL NOT NULL, hidden_at REAL,
  copied_from TEXT, copied_at REAL);   -- take-over idempotency: sorted source key(s) joined by commas and time, NULL until a take-over
CREATE TABLE IF NOT EXISTS profile_links(
  user TEXT NOT NULL, link_kind TEXT NOT NULL, link_hmac TEXT NOT NULL, profile_id TEXT NOT NULL,
  PRIMARY KEY(user, link_kind, link_hmac));
CREATE TABLE IF NOT EXISTS profile_devices(
  device_id TEXT PRIMARY KEY, user TEXT NOT NULL, profile_id TEXT NOT NULL, set_at REAL NOT NULL);
```

Name note: these are the checkpoint acceptance names `profiles`, `profile_links`, `profile_devices` (the review's build list calls the
device table `device_profile`). This note follows the acceptance names and `ai/CONTRACT.md` uses the same. Take-over idempotency is
stored in `profiles.copied_from` and `profiles.copied_at`, not in a fourth table, so the additive table list stays the three named
tables.

Empty tables: all three are created empty. B1 writes no row to any of them: `profiles`, `profile_links` and `profile_devices` stay at
zero rows through B1. The default profile is implicit (`profile_id = None` -> bare user key) and needs no row; `profiles` rows (default,
named or anonymous), `profile_links` and `profile_devices` are written only in later checkpoints (B2a/B3a, sections 6.1 and 8).

Procedure (B1 runbook, in `docs/server.md`):

1. Before deploy: `sqlite3 <data_dir>/utubot.sqlite ".backup <backup>/utubot.before-B1.sqlite"` (safe while the service runs, `docs/server.md`
   l.1252). Keep `users.toml` and `config.toml` next to it (`docs/server.md` "Backups", l.1370).
2. `PRAGMA integrity_check` on the backup: must print `ok`.
3. Row counts before: for each of the 20 P tables and the 35 U tables (30 in `db.SCHEMA`, 5 watchalong), `SELECT COUNT(*)` and
   `SELECT COUNT(DISTINCT user)`; saved to a file with the backup's name.
4. Deploy the code. The three tables are declared in `db.SCHEMA` with `CREATE TABLE IF NOT EXISTS` and are created by
   `executescript(SCHEMA)` in `Database.__init__` (`db.py` l.597) on the first start, before `_migrate` runs; `_migrate` (`db.py` l.608)
   only calls `_add_missing_columns` (defined at `db.py` l.602, calls from l.609) and adds no tables (no data written). B1 adds no other table or column.
5. After deploy: the same counts for the 55 tables above; must match exactly. Immediately after schema load (`executescript(SCHEMA)`) the three new tables must have
   zero rows. The check asserts exactly that: `SELECT COUNT(*) FROM profiles|profile_links|profile_devices` = 0 each. B1 writes none of
   them: the default profile is implicit (no `profiles` row, sections 6.1 and 8); `profile_devices` is written only when a device is assigned
   a profile (B2a or B3a), `profile_links` only when an account is linked (B2a).
6. The isolation tests (section 7) run on a copy of the live database before step 4, and on the backup in CI-like form.
7. Rollback: revert the code. The three tables stay and are ignored by the older code (the repo's rule, `docs/server.md` l.1246-1252).
   No database step is needed because no row was written. If the owner wants the tables gone, `DROP TABLE` is a separate, manual step.

What B1 does NOT touch: `user_secrets` (the AAD binds the user name, `secretstore.py` l.169), `users.toml`, sessions, device tokens,
TV sync cursors. Re-keying any of them is not in B1; it is a later decision if ever.

## 6. Anonymous profile and "take over the anonymous watching"

### 6.1 Anonymous profile

- The anonymous profile: `kind = 'anonymous'`, key `<user>#anon-<device group>`. A device group is the paired user's device (one TV or
  one phone). It holds the P data a viewer makes before any account is linked when the device is set to anonymous. No account needed.
- It is created and assigned in B2a/B3a when a device enters the anonymous state (an unseen or signed-out account whose owner answers
  "use no profile", or a device that chooses no account). It is idempotent: one row per (user, device group), stored in
  `profile_devices` in the same checkpoint. A user may therefore have several anonymous profiles at once (a TV's and a phone's); each
  device group's data stays under its own key. B1 creates no anonymous row and writes no `profile_devices` row; a device with no row uses the
  default profile (section 2.2).

### 6.2 "Take over the anonymous watching" (copy, never move)

Offered when the owner creates a named profile (B3a): "Start empty, or take over what the anonymous profiles have watched so far?"

- **Source set:** the take-over source is ALL anonymous profiles of the user: every `profiles` row of that user with `kind = 'anonymous'`,
  one per device group that entered anonymous, sorted lexicographically by key. If the user has no anonymous profile, only Start empty
  is offered. A take-over copies from every key in the source set in one transaction, so a TV's and a phone's anonymous watching are
  merged into the new profile and neither device's watching is left behind. `profiles.copied_from` stores that source set as the sorted
  keys joined by commas (one key when one), so the source is deterministic for the copy-count test and the idempotency check.
- **Start empty:** a new profile with no P rows. Nothing copied.
- **Take over:** copy every P row of every key in the source set (section 1.1) to the new key, by `INSERT ... SELECT` in one transaction.
  The P data left out is the Stremio-bound data, the device fetch cursor `film_continue_seen` (a new profile starts with no fetch cursor so each device fetches its list) and the U column `film_prefs.progress_conflict`; non-watching P rows (inbox,
  research, briefings, taste, voice history, screen asks) belong to the anonymous viewer and are copied too. When the same natural key
  appears in more than one source key, keep the newest row by its timestamp (`film_progress.updated_ms`, `film_states.changed_ms`,
  `film_titles.updated_ms`, `film_stream_prefs.updated_ms`, `cut_choices.updated_at`, `film_progress_conflicts.created_ms`,
  `briefings.created_at`, `taste_profiles.computed_at`, and for `research_urls` its mapped task's `created_at`), ties broken by the
  lexicographically first source key; `taste_exclusions` is the union of all sources and `taste_prefs.enabled` is 1 if any source has
  it enabled. Copied:
  - `film_progress` (all columns except `user`, `user` set to the new key; `id` kept), `film_progress_conflicts` (all columns except
    `user`; `id` kept; follows the copied progress ids), `film_states` (`user` set to the new key; PK kept), `film_titles` (`user` new;
    `title_id` kept), `film_prefs` P columns (`subtitle_json` merged by the rule below; `stremio_sync` set to 0; `synced_at` and
    `last_json` are Stremio fields and stay empty), `film_stream_prefs` (`user` new; `series` kept), `inbox` (`user` new; `id` re-issued by AUTOINCREMENT),
    `voice_commands` (`user` new; `id` re-issued by AUTOINCREMENT; history kept, retention stays U in `user_voice`), `screen_asks`
    (`user` new; `id` re-issued by AUTOINCREMENT; `device_id` kept as the asking device), `research_sessions` (`user` new; `id`
    re-issued), `research_tasks` (`user` new; `id` re-issued; `session_id` and `parent_id` remapped), `research_steps` (dependent, no
    `user` column; `task_id` remapped, `seq` kept), `research_urls` (`user` new; `task_id` remapped; `url` kept), `cut_choices` (`user`
    new; `video_id` kept), `briefings` (`user` new; `id` kept), `taste_profiles`, `taste_exclusions` and `taste_prefs` (`user` new; their
    natural keys kept after the collision rule above).
  - **Never copied:** `films_library` (the Stremio library, another Stremio account's), `film_progress_stremio_base` (Stremio bases),
    the Stremio secret `films_stremio_auth` (in `user_secrets`), and the Stremio fields of `film_prefs` (`stremio_sync` stays 0,
    `synced_at` and `last_json` stay empty). These belong to a Stremio account, not a viewer, so the new profile starts without
    Stremio (plan B4). `film_prefs.progress_conflict` is also never copied: it is the U per-user conflict rule and stays on the bare
    user key. `film_continue_seen` is never copied either: it is the device's Continue list fetch cursor keyed by the profile's progress `seq`, and the new profile starts with no row so each device fetches its own list.
  - **Never** `screen_state` and `screen_history` (device-keyed screen reports, U), devices, tokens, settings, budgets, consent, and the
    U cut tables (`cut_requests` and the rest of section 1.2).
- **`film_prefs.subtitle_json` collision rule (deterministic, no timestamp exists):** `subtitle_json` is one JSON document per key with no
  `updated_ms` column (`db.py` l.488 adds it as `TEXT NOT NULL DEFAULT ''`), so the newest-row rule above cannot pick between two sources.
  The take-over merges the documents instead of choosing one, by the same order as the source set (sorted keys): start from the empty
  document `{"default": DEFAULT_CHOICE, "titles": {}}` (the `DEFAULT_CHOICE` definition at `film_subtitle_prefs.py` l.27 and the empty document built at l.88) and apply each source in sorted-key order, so the
  last source wins on every field it sets. `default` is taken from the lexicographically last source whose document is non-empty (its
  `''` means "never chose", which never overwrites a real default); `titles` is the union of all sources' `titles`, keyed by title id, with
  the lexicographically last source's choice for a title id present in more than one. The merged document goes through
  `film_subtitle_prefs.validate()` before it is written, so a bad source document is refused rather than copied, and `MAX_TITLES` (500)
  bounds the union: when the union exceeds it, the copy keeps the first 500 title ids in sorted-key order and logs the drop. The result is
  one deterministic document for a given source set, so the B3a copy-count test has an expected value; `subtitle_json` counts as one copied
  `film_prefs` row per target key whatever the number of sources.
- **Ids:** a copied row keeps its natural key where the PK is under `user` (`film_progress.id`, `film_progress_conflicts.id`,
  `film_states` PK, `film_titles.title_id`, `film_stream_prefs.series`, `cut_choices.video_id`, `briefings.id`, taste keys).
  Rows whose PK is a global `AUTOINCREMENT` are re-issued: `inbox.id`, `voice_commands.id`, `screen_asks.id`, `research_sessions.id` and
  `research_tasks.id`. `research_sessions.id` and `research_tasks.id` are global table ids, not per user; B1 builds old-to-new maps in the
  same transaction for every source key: copy sessions first (map each old session id to its new id), then tasks (`session_id` and
  `parent_id` mapped through the session/task maps, `NULL` stays `NULL`), then `research_steps` (each copied task's steps under the new
  task id) and `research_urls` (new `user` key, `task_id` mapped to the new task id). No research row keeps a parent or task id of any
  anonymous source key, so no step/url row is orphaned.
  `film_progress.seq` and `film_states.seq` are re-issued for the new key: in the same transaction, the copied rows of each table are
  ordered by source key (lexicographic) then old `seq` ascending and assigned fresh per-key sequence numbers `1..N` (`N` is the number
  of copied rows after the collision rule). No copied row keeps an anonymous profile's `seq`; the new profile's feed starts at its own
  sequence (a TV cursor at 0 reads all copied rows through `seq > 0`), and later writes continue at `N+1` by the normal `MAX(seq)+1`
  rule.
- **Idempotent:** the copy sets `profiles.copied_from = <sorted source keys joined by commas>` and `profiles.copied_at = <now>` on the
  target profile row in the same transaction as the copy. `profile_id` is the target; a second take-over for the same target is refused
  when `copied_at` is not null, not repeated. The anonymous source profiles are not modified: "the anonymous profile stays as it was".
- A profile delete sets `hidden_at`; it erases nothing.

## 7. Isolation test plan (B1 and each later checkpoint)

A cross-profile matrix grows with each checkpoint. B1 writes the first version; later ones add rows.

1. **Unit, resolver:** `data_key` for default, named and anonymous profiles; `#` never in a user name; a request with a profile of another
   user is refused (404, the same as an unknown profile).
2. **Route matrix (P tables):** for every route in section 1.4, a request with profile A never returns a row of profile B (progress,
   states, inbox, research, briefings, taste, screen asks, voice history, cut choices, continue-seen cursors). One test per P table; the fixture writes one row per profile first.
   The matrix covers the briefing asset/view/b routes, `/v1/me/command`, the inbox-producing insight/summary/captions routes, cuts'
   ready-cut inbox add and `cut_choices` under the requesting profile, the `taste_profiles` recompute on progress/states routes (profile
   B's progress/states must recompute only B's taste profile), `film_titles` isolation on `/v1/films/states/titles`, the
   `/v1/films/continue` write of `film_continue_seen` under the requesting profile key (never another profile's), the `behind` all-key
   scan behind `/v1/admin/services` reading every profile key and mapping it through `base_user` for the `device_tokens` join, and
   `/v1/films/prefs/progress` tested as U: the same value under profile A and B.
3. **U tables are the same for every profile:** settings, policy, cuts, secrets and `film_prefs.progress_conflict` read the same value under
   profile A and B.
4. **Device choice:** a device of user X can never name a profile of user Y (`X-Utubot-Profile` and `profile_devices` both checked).
5. **Take over:** the source set is all anonymous profiles of the user (`profiles` rows `kind='anonymous'`, sorted; `copied_from` stores
   the comma-joined keys); copy count equals the distinct copied row count of that source set for every copied table after the collision
   rule (including `voice_commands`, `screen_asks`, dependent `research_steps` and mapped `research_urls`); a second copy is refused
   (`profiles.copied_at` is set); the source rows are unchanged; no Stremio table rows are copied; no `film_continue_seen` row is copied; no `film_prefs.progress_conflict` value
   is copied; no research step/url row keeps an anonymous task id; copied `film_progress.seq` and `film_states.seq` are fresh `1..N`
   (none equals an anonymous `seq`). The merged `film_prefs.subtitle_json` equals the expected document of section 6.2 for a two-source
   fixture (last non-empty `default`, union of `titles`, last source wins per title id), and one target row is written whatever the number
   of sources.
6. **Migration:** the B1 counts before and after match (a copy of a real-shaped database, not the live file; 20 P + 35 U = 55 tables, including `film_continue_seen`); the three tables are
   created and empty; B1 adds no other table or column (the `cut_requests.profile_key` column comes with B2a/B3a); `ai-backend/tests/test_db_migrations.py` still passes.
7. **No YouTube, no real host:** the fixtures use `block_youtube()` (the repo's rule, `ai-backend/tests/conftest.py`). No token or key in a test.

Named tests for B1 (to add): `ai-backend/tests/test_profiles.py` (items 1, 3, 4, 5), `ai-backend/tests/test_profile_isolation.py` (item 2), extended
`ai-backend/tests/test_db_migrations.py` (item 6).

## 8. Assumptions and open points

- Assumption: the 5 watchalong user-column tables stay U in B1 (watch rooms are the household's); the owner has not said.
- Assumption: `film_continue_seen` is P (the Continue list cursor belongs to one profile's `film_progress.seq`), keyed by the profile data key, and is never copied on take-over (a device fetch cursor; the new profile starts with no row so devices fetch its list); `behind` maps profile keys through `base_user` for the `device_tokens` join.
- Assumption: `cut_choices` is P and `cut_requests` is U (section 1.2), with the nullable `cut_requests.profile_key` column carrying the requesting profile into the job once it is added in B2a/B3a (section 2.1a); NULL there means no recorded key (legacy row or background job) and routes to the bare user key, while a new default-profile viewer request stores the bare user name; `film_prefs.progress_conflict` is U and stays on the bare user key;
  B1 confirms in its test matrix. B1's migration is exactly the task's three additive tables (`profiles`, `profile_links`, `profile_devices`) and adds no extra column (section 5).
- Assumption: a take-over merges `film_prefs.subtitle_json` by the deterministic rule of section 6.2 (last non-empty `default`, union of
  `titles`, last source wins per title id, `validate()`d) rather than picking one source document, because the column has no timestamp to
  break a tie with.
- Assumption: the default profile is implicit in B1 (`profile_id = None` -> bare user key); B1 creates no `profiles` row, so the zero-row
  check in section 5 step 5 holds. A `profiles` row (`kind='default'`, `named` or `anonymous`) is created only in B2a/B3a when a profile
  is created or assigned.
- Assumption: a device with no `profile_devices` row uses the default profile (section 2.2); the first-link prompt (section 3.2) is the
  only question asked on the TV. The anonymous profile is created and assigned in B2a/B3a when the owner answers "use no profile" (section
  6.1); a take-over merges all anonymous profiles of the user into the new named profile (section 6.2). The no-email fallback link (`id_name`) is the requested stable id; the live-API `getId() == 0` and changing-name caveats are
  recorded in section 3.2.
- Open, for the owner through the coordinator, not asked here: ONE owner question (one card) covering the two real-TV checks of the email
  and the id after reboot (section 3.6); the emulator proof is done.
- Open: whether the server may receive the raw email, id and name at all (section 3.2); default: yes, once, to compute the HMAC, never stored.
- Not in this note: the command channel (A0), voice grammar (A1), Stremio per profile (B4 detail).

## 9. Checkpoint list (from the review, section 7) for the profile part

B1 (this design, after Fable approves) → B4 → B2a → B2b → B3a → B3b → B3c. Android checkpoints (B2a, B2b, B3a) run one at a time on the
p100 queue, interleaved with Part A's Android work (review section 7).
