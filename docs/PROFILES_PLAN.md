# u·tubot profiles: inventory and design (checkpoint B0, UTB-1107)

Status: design, for Fable review before B1. No code changed by this note. Read-only inventory of `origin/main` (`f3e090ca8`) of the
u-tubot repo, the sibling `MediaServiceCore` checkout (`/root/code/u-tubot/MediaServiceCore`), and the voice plan
(`ai/VOICE_CONTROL_PLAN.md`) with `realtime/internal/intent/tools.go`. Source of the plan: `/var/tmp/utubot-plans/voice-remote-and-profiles-plan.md`
(r2) and its review (section 7 is the build list). Paths below are relative to `ai-backend/src/utubot/` unless they start with a repo folder.

The TCL and onn TVs were not touched: no app launch and no adb action. Every TV fact below is from source, and the open ones are listed in section 3.6.

## 0. Summary

- The server keys every per-user row by a text column `user` (the bare user name from `users.toml`). 59 tables carry it: 54 in `db.SCHEMA`
  and 5 in the watchalong schema (`watchalong/schema.py`) that the same database loads (`db.py` l.488). Section 1 classifies all 59.
- Profiles are a sub-key inside the paired user: a profile-scoped row is keyed `data_key = <user>` (default profile, no row moves) or
  `<user>#<profile id>`. Shared TV settings, stream keys, cuts, budgets and consent stay on the user.
- The YouTube account the TV reports is a link key, never an authentication decision. Its stable form is an HMAC of the
  lower-cased email when the email is present. Without an email the account has no link key: the TV asks once (section 3.2) and
  keeps its anonymous profile (section 6.1) until the user answers the prompt.
- The TV keeps its progress, states, subtitle prefs and outbox per TV, not per account. Those stores must be partitioned by profile
  before B2b enables a switch (section 4).
- B1's migration adds four tables and moves no rows. Backup, integrity check and counts are part of the procedure (section 5).

## 1. Inventory: every per-user table (`db.SCHEMA` plus watchalong)

Classification: **P** = profile-scoped (a profile's own watching and choices), **U** = user-scoped (the household's or the server's),
**A** = auth, secrets and infrastructure (not per profile, not per TV choice). The "where" column names the code that reads or writes it.

### 1.1 Profile-scoped (P): 15 tables

| table (`db.py` line) | what it holds | where | notes |
|---|---|---|---|
| `film_progress` (l.313) | continue/resume rows per title | `film_progress.py`, `film_progress_routes.py`, `film_continue*.py`, `stremio_sync.py`, `film_episodes.py` | the core of "continue/resume"; PK (user,id) |
| `film_progress_conflicts` (l.321) | progress conflicts to resolve | `film_progress.py` | follows progress |
| `film_progress_stremio_base` (l.326) | Stremio last-watched bases | `film_progress.py` | **P, but Stremio-bound**: see B4 |
| `film_states` (l.301) | want_to_watch, watched, liked, disliked (`film_states.py` l.22-28) | `film_states.py`, `film_state_routes.py`, `film_progress_routes.py`, `filmroutes.py`, `stremio_sync.py` | the likes, dislikes and Want list of the plan; there is no separate likes or Want table |
| `film_titles` (l.288) | titles the profile has seen (name, poster) | `film_states.py`, `stremio_sync.py` | P |
| `film_prefs` (l.306) | `stremio_sync` flag, last sync | `film_subtitle_prefs.py`, `film_progress.py`, `stremio_sync.py` | P (the flag is Stremio-bound) |
| `film_stream_prefs` (l.310) | the stream chosen per series | `film_stream_prefs.py`, `film_state_routes.py` | P (a viewing choice) |
| `films_library` (l.286) | the Stremio library snapshot, one JSON per user | `stremio_library.py`, `stremio_routes.py` | **P, Stremio-bound**: never copied (section 6) |
| `inbox` (l.256) | AI results for the viewer, read and dismiss state | `inbox.py`, `cuts.py`, `shelf.py`, `app.py` | P (plan says inbox is per profile) |
| `research_tasks` (l.346) | research questions and answers | `research.py`, `research_sessions.py`, `watchalong/session.py` | P |
| `research_sessions` (l.353) | the session per subject | `research_routes.py`, `research_sessions.py`, `research.py` | P |
| `research_urls` (l.361) | URL dedupe per user | `research.py` | P (per task) |
| `voice_commands` (l.269) | command history (text, outcome) | `voice.py` | P for the history page; retention is user-level |
| `screen_asks` (l.341) | questions asked about a TV screen | `screens.py`, `app.py` | P (follows the viewer) |
| `cut_choices` (l.236) | a viewer's cut choice per video | `cuts.py` | P |

Not yet in the schema (plan items): the taste profile (UTB-1093, unmerged) and the phone's chosen profile. The taste table, when it
lands, must be P. `film_states` covers likes and Want today.

### 1.2 User-scoped (U): 30 tables in `db.SCHEMA` (the 5 watchalong U tables are in 1.3a)

These are the household's, shared by every profile of the user, or they describe the TV rather than a viewer.

| table | holds | where | why U |
|---|---|---|---|
| `settings_values`, `settings_rev`, `settings_audit`, `device_settings_state` (l.111-124) | TV and server settings per user and device | `devicesettings.py`, `auth.py`, `settingsschema.py` | "TV settings" are shared by the household (plan: settings stay shared) |
| `policy_overrides` (l.108) | per-user policy overrides | `settings.py`, `devicesettings.py`, `auth.py` | policy is the user's |
| `user_default`, `user_panel_default` (l.48-49) | prompt defaults | `settings.py`, `prompts.py` | U |
| `prompt_sets` (l.45) | prompt sets | `prompts.py` | U |
| `user_secrets`, `user_secret_rev`, `user_secret_deliveries` (l.132-138) | encrypted secrets, incl. `films_stremio_auth` | `secretstore.py`, `stremio_library.py` | **AAD binds the user name** (`secretstore.py` l.142): a rename breaks ciphertext. The Stremio secret is per profile when B4 lands; it is re-keyed then, not moved |
| `user_providers` (l.283) | the user's own upstream and api key | `userproviders.py`, `screens.py`, `research.py`, `app.py`, `captions/jobs.py` | U (per user upstream) |
| `user_usage` (l.330), `tier2_usage` (l.43) | cost and calls per day, tier 2 usage | `userproviders.py`, `llm.py`, `app.py`, `webauth.py`, `assess.py`, `status.py` | budget is per user |
| `user_voice` (l.267) | voice retention days | `voice.py` | U (retention is the household's) |
| `device_voice` (l.262) | voice consent per device | `voice.py`, `auth.py` | U; consent is per device, which is per TV |
| `cut_requests` (l.161) | director's cut requests | `cuts.py`, `autocuts.py`, `studio*.py`, `shelf.py`, `processed.py`, `watch/service.py` | a job, not a viewer's pick (section 1.2) |
| `cut_channel_modes`, `auto_cut_channels`, `auto_cut_seen_channels`, `auto_cut_log`, `cut_names`, `cut_last_presets` (l.172-244) | cut modes, auto-cut channels and log, names, last presets | `cuts.py`, `autocuts.py`, `app.py` | U (settings of the cut feature) |
| `studio_runs` (l.212) | studio run per user | `studio.py` | U |
| `batch_tasks`, `user_subscriptions`, `verdicts` (l.50-68) | assessment queue, subscription state, verdicts | `batch.py`, `assess.py`, `app.py`, `artifacts.py` | U: the plan's rule says subscription state is per user and video, shared by the household |
| `transcript_requests` (l.23) | transcript request per user | `transcript_source.py` | U |
| `screen_state`, `screen_history` (l.333-339) | the TV's latest and past screen reports | `screens.py` | **U**: keyed by device; a device is a TV, and the TV's screen is not a viewer's data |

Ambiguous, decided here: `cut_choices` is **P** (a viewer's pick); `cut_requests` is **U** (a job). Both are in the B1 test matrix.

### 1.3 Auth, sessions and infrastructure (A): 9 tables, never partitioned

`device_tokens` (l.92), `pair_codes` (l.95), `web_logins` (l.99), `enrollments` (l.103), `sessions` (l.147), `user_passwords` (l.145),
`device_reports` (l.139), `feedback` (l.158), `jobs` (l.71; `jobs.user` is the owner of a captions job). `device_tokens.user` is the one
link from a TV to its user: it does not change in the profile design. `job_events` has no `user` column (keyed by `jobs.id`) and is not
counted.

### 1.3a Watchalong (U): 5 user-column tables, plus 4 without a user column

`watchalong/schema.py` has nine tables. Five carry a `user` column and are U in B1 (watch rooms are the household's; an assumption, section 8):
`personas` (l.4), `room_sessions` (l.19), `utterances` (l.43), `role_calls` (l.52), `watch_settings` (l.62). The other four have no `user`
column and are not counted: `persona_versions` (keyed by `persona_id`), `context_items` and `prewatch_jobs` (keyed by `subject_key`) follow
their parent and are U; `alias_probes` (keyed by model alias) is global.

### 1.3b Totals

Checked by a script that creates `db.SCHEMA` and `watchalong/schema.py` in memory and lists the tables with a `user` column:
54 in `db.SCHEMA` (15 P + 30 U + 9 A, none missing or extra) and 5 in watchalong (U). **59 in all**: 15 P, 35 U, 9 A.
The plan said "about 55"; the 5 watchalong tables make the difference.

### 1.4 Routes that read the user (the resolver's call sites)

`ai-backend/src/utubot/app.py` `current_user` (l.728) and `authenticated` (l.707) resolve the `UserConfig`. Counted in `src/utubot`:
226 route decorators (`@app.get/post/put/delete`), 180 `Depends(current_user)` dependencies (plus `current_user_or_query`), and `user.name`
in 293 places across 20 modules. The web UI (`web/`) reaches the same routes through a cookie session.

Route groups that read a P table (B0 grouping; every module is named so B1 can check the list against `app.routes`):

| route group (prefix) | modules | P tables touched | class |
|---|---|---|---|
| `/v1/films/progress*`, `/v1/films/continue` | `film_progress_routes.py`, `film_continue_routes.py` | `film_progress`, `film_progress_conflicts`, `film_states` | P |
| `/v1/films/states*`, `/v1/films/stream-prefs/{series}` | `film_state_routes.py` | `film_states`, `film_stream_prefs` | P |
| `/v1/films/prefs/subtitles`, `/v1/films/subtitles*` | `filmroutes.py` | `film_prefs.subtitle_json` (the choice, P); the subtitle files are a shared cache | P |
| `/v1/films/library`, `/v1/films/catalog*`, `/v1/films/search`, `/v1/films/stremio/*` | `stremio_routes.py` | `films_library`, `film_progress_stremio_base`, `film_prefs.stremio_sync` (P, Stremio-bound); the Stremio secret in `user_secrets` (U, B4) | P (B4) |
| `/v1/me/research*` | `research_routes.py` | `research_tasks`, `research_sessions`, `research_urls` | P |
| `/v1/inbox*` | `app.py` l.1750-1771, `inbox.py` | `inbox` | P |
| `/v1/voice/commands*` | `voice.py` | `voice_commands` (history; retention is U in `user_voice`) | P |
| `/v1/me/screen/ask*` | `screens.py` | `screen_asks` | P |
| `/v1/me` (GET) | `app.py` l.1039 | none; gains the `profile` field (B1) | none |
| cuts (`cut_choices`), settings, policy, budgets, secrets, providers, voice consent, studio, batch, verdicts, `/v1/me/voice*`, `/v1/me/screen` and `screen_state`/`screen_history` | `cuts.py`, `settings*.py`, `userproviders.py`, `voice.py`, `screens.py`, `studio*.py`, `batch.py`, `assess.py` | the U tables of section 1.2; `cut_choices` is P | U (except `cut_choices`) |

Modules that touch a P table without being a route are the B1 risk: `stremio_sync.py`, `film_continue.py`, `film_episodes.py`, `shelf.py`,
`watchalong/session.py`, `research.py`, `research_sessions.py` and `cuts.py`. They take the profile key as an explicit argument, not from a
request, so B1 threads the key through them as well as through the routes. The per-route list (226 decorators) is generated from `app.routes`
in B1 and checked by the isolation test (section 7, item 2).

## 2. Data-key design

### 2.1 The key

- `data_key(user, profile) -> str`: the default profile (`profile_id is None` or the profile row with `kind = 'default'`) returns the bare
  `user` name. Every existing row already belongs to the default profile, so zero rows change (B1 writes no data).
- Any other profile returns `f"{user}#{profile_id}"`. `#` is not allowed in a user name (`USER_NAME_RE`, `auth.py` l.63 allows only
  `A-Za-z0-9._-`), so a profile key never collides with a real user.
- Anonymous profile: `f"{user}#anon-{device_group}"` (section 6).
- The key is stored in the P tables' existing `user` column. No column is renamed; no type changes. The P rows of a new profile are
  inserted under the new key. The index `(user, ...)` on each P table already serves the lookup.

### 2.2 The resolver: one function

One function, called once per request by the auth dependency; routes never compute keys themselves:

```
profile_key(principal, request) -> str   # ai-backend/src/utubot/profiles.py (new, B1)
```

It reads the device's active profile id (section 2.3), returns the `data_key`, and puts the profile name and id on
`request.state` for the response (`GET /v1/me` gains `profile` with the name). Routes that need a P table take the key from a
dependency `current_profile_key` (new), not from `user.name`. U tables keep `user.name`.

Where it lives: `app.py` `authenticated` (l.707) returns a `UserConfig`; `current_profile_key` is a new dependency beside
`current_user` (l.728). `current_user` itself is unchanged, so the public-service test (`ai-backend/tests/test_webui.py`, which enumerates
routes that must depend on `current_user`) keeps passing.

### 2.3 How a device or request names its profile

- **TV (device token):** the device's active profile is stored in a new table `device_profile(device_id, profile_id)` (additive,
  section 5). The device id comes from `auth.device_id_of(principal)` (`auth.py` l.425), never from a parameter. The TV's active profile
  is set by the TV's own choice (B3a) or by the YouTube account link (B2a).
- **Phone (page or app):** each phone is set to ONE profile (owner answer, 7 Dec 18:58). The phone is a paired device too, so the same
  rule applies: `device_profile` names its profile. The phone may send an `X-Utubot-Profile` header only to choose a profile it is
  allowed to use (its own user's profiles); the server checks it against `profiles` and ignores anything else. Default: no header, the
  device's stored profile.
- **Web session or config token:** no device id (`device_id_of` returns None). They use the default profile of the user unless the
  request names one explicitly through `X-Utubot-Profile`, validated the same way. A config token has no device and so no profile
  choice beyond the default.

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
  - `getEmail()` (l.86) is copied from `AccountInt`. `AccountSettingsPresenter` l.223 and `AccountSelectionPresenter` l.141 both guard
    `getEmail() != null`; so it is nullable in practice.
  - `isEmpty()` (l.101) is true when name and email are both null: that is the "signed out / no account" state.
- `ANONYMOUS_PROFILE_NAME = "anonymous"` (l.14) names the signed-out profile of the YouTube side. `getProfileName()` returns the name
  with spaces replaced by `_`, or `anonymous` for an account with no name (l.134).
- No u-tubot code reads the account today (confirmed with a grep for `getSelectedAccount` and `AccountChangeListener` in
  `common/src/main/java`, all SmartTube features, none u·tubot profile code).

### 3.2 The link key

- **Email present:** `link_hmac = HMAC_SHA256(server_key, lower(strip(email)))`, computed on the server. The TV sends the email once over
  TLS to its own server (open, section 8), and the server stores only the HMAC (no raw email at rest). The HMAC key is a
  server secret from `security.*` config (env var named in config, never in the tree).
- **No email:** the account has no link key. The owner's answer (`voice-remote-and-profiles-plan.md` r2, "Owner answers (7 Dec 18:58 NL)",
  item 1) asks once on the TV for a new, unseen account: start a new empty profile, link it to an existing profile, or use no profile
  (B2a, the prompt; section 6 for the empty start). A signed-out or anonymous account (`isEmpty()` true, `getEmail()` null) gets the same
  prompt; the owner's answer covers any unseen account, the signed-out case is an assumption (section 8). Until the user answers, the
  device keeps its anonymous profile (section 6.1). This is the one no-email behaviour; §0 and §3.6 say the same.
- **Rejected: the requested fallback "app-level id plus name".** The checkpoint text asks for it when there is no email. It is not used as a
  key: `getId()` is a local index, not a Google id (section 3.1, `YouTubeAccount.from(AccountInt)` does not set `mId`), and the name can
  change (`YouTubeAccountManager.java` l.372-373: the account is matched by its sign-in, "not by the name, which changes, e.g. when a channel is created"). It is kept as a label only, shown in the prompt.
- The TV reports `{"link": {"kind": "email", "hmac": ...}}` or `{"link": null, "label": <name>}`. The raw email is sent once to the
  server (for the HMAC) and never stored (open, section 8). Whether the TV can send the email in a request at all is a server policy decision recorded for B2a.

### 3.3 Why not a server user per account

A server user is an authentication unit (token, password, budget, upstream, `users.toml` block). A TV that reports an account id would
choose its server user from an unauthenticated claim. The profile design keeps the token as the only authentication, and the account is
a lookup from `profile_links` inside the paired user (section 5).

### 3.4 What it means for the device

- `device_profile` gives each device one profile. A linked account on the TV selects that profile (B2a: reported, shown, nothing
  switches; B2b: the switch is enabled after section 4).
- Same account on another TV: the same HMAC gives the same profile row, so the two TVs show the same profile. The link is in
  `profile_links`, one row per (user, link_kind, link_hmac).
- Two Google accounts on one TV: the TV reports the selected one only. Switching accounts is the switch.

### 3.5 Stable id proposal (for the owner's review)

`profile_links(user, link_kind, link_hmac, profile_id)` with `link_kind in ('email')`. The HMAC is over the normalised email; one
email gives one link. A future kind (Stremio id, a custom id) adds a row kind, not a column.

### 3.6 What needs the owner's TV (not done here)

Status of the proof: the field facts in sections 3.1 and 3.2 are from source only. **The emulator and TV half is still open.** This
checkpoint did not build the app, start an AVD, or touch the TCL or onn TVs: no build, no `adb`, no app launch. B2a must check the
following on the emulator (`getEmail()`, `getId()`) and on the real TVs (one check each, on each TV: the TCL and the onn):

1. Does `Account.getEmail()` return a non-null email for a signed-in account (the TV app's own Settings > Accounts shows the email in
   `AccountSettingsPresenter` l.223 when it is present)? Source says it is nullable (`AccountSelectionPresenter` l.141 guards it).
2. Is `getId()` 0 (from the live API, `from(AccountInt)`) or a stable index (from the persisted spec, `from(String spec)`) after a reboot?

No owner comment is cited for the no-account case. The design assumes it (section 8): profiles must work with no account, and with no
account there is no link, and the device uses its anonymous profile (section 6.1) until the prompt of section 3.2 is answered. The coordinator may ask the owner one question for the proof: "On your TV, does
Settings > Accounts show your Google email under your name?" (not asked by this checkpoint).

## 4. TV local stores and sync cursors (not per account)

All stores are `SharedPreferences` in `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/utubot/`. `UtubotSettings.java` l.15
says the settings are "shared by every account". The stores that hold a viewer's data must be partitioned by profile id before B2b
enables a switch, or person A's local progress is uploaded to person B's profile.

| store (prefs name) | class | what | partition needed |
|---|---|---|---|
| `utubot_films_progress` + `utubot_films_progress_sync` (`seq`) | `UtubotFilmsProgress.java` l.34, l.114-116 | progress and its upload cursor | **yes**: the cursor `seq` belongs to one profile's `film_progress.seq` |
| `utubot_films_episodes`, `utubot_films_episode_times`, `utubot_films_episode_names`, `utubot_films_episode_requests`, `utubot_films_dismissed`, `utubot_films_progress_base`, `utubot_films_progress_conflicts` | same, l.104-121 | episodes, times, names, dismissals, Stremio bases, conflicts | **yes** |
| `utubot_film_states` (`seq`) | `UtubotFilmStates.java` l.33, l.36 | likes, dislikes, Want, watched and their cursor | **yes**: cursor `seq` per profile (`film_states_seq`) |
| `utubot_film_states` sync | `UtubotFilmStatesSync.java` | upload of states | **yes** |
| `utubot_films_watchlist` | `UtubotFilmsWatchlist.java` l.23 | local Want list | **yes** |
| `utubot_film_subtitle_prefs` | `UtubotFilmSubtitlePrefs.java` l.21 | subtitle choice per title | **yes** (a viewing choice) |
| `utubot_film_subtitles`, `utubot_film_audio`, `utubot_film_releases`, `utubot_film_lengths` | `UtubotFilmSubtitles.java` l.27, `UtubotFilmAudioChoice.java` l.22, `UtubotFilmReleases.java` l.22, `UtubotStreamLength.java` l.77 | caches and per-title choices | caches: no (shared, per TV); choices: **yes** |
| `utubot_cut_outbox` (`UtubotCutOutbox.java` l.36, l.143) | outbox of cut requests and events | **yes** while a request is pending (it would be sent under the wrong profile) |
| `utubot_cut_waiting` (`UtubotCutWaitlist.java` l.25) | cut waitlist | **yes** |
| `utubot_settings` (`UtubotSettings.java` l.37) | url, token, settings | no: the TV's own setup, shared by the household (plan) |
| `utubot_settings_sync`, `utubot_settings_pre_sync` (`UtubotSettingsSyncRunner.java` l.34-35) | settings sync state and pre-sync copy | no (the household's settings) |
| `utubot_sidebar_usage`, `utubot_whats_new`, `utubot_update_state` | usage counts, what's new, update state | no (per TV) |
| `utubot_film_states` disk caches, `UtubotDiskCache.java`, `UtubotBrowseCache.java`, `SummaryCache.java`, `UtubotCaptionStore.java` | caches | no (keyed by video and shared) |

Rule for B2b: a store that is "yes" is keyed `<prefs name>.<profile key>` (or a file per profile) and a switch clears nothing: the old
profile's files stay for the switch back. The emulator proof (plan B2b) runs two fake accounts and checks that progress written under A
never appears under B.

## 5. Migration procedure for B1

Principle: **B1 adds four tables and moves no rows.** The owner's data is the default profile of the user. A rollback is a code
revert; the tables can stay (the repo's rule: additive only, `ai-backend/tests/test_db_migrations.py`).

Additive tables (in `db.SCHEMA`, `CREATE TABLE IF NOT EXISTS`, no column added to an existing table):

```sql
CREATE TABLE IF NOT EXISTS profiles(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,   -- kind: default|named|anonymous
  created_at REAL NOT NULL, hidden_at REAL);
CREATE TABLE IF NOT EXISTS profile_links(
  user TEXT NOT NULL, link_kind TEXT NOT NULL, link_hmac TEXT NOT NULL, profile_id TEXT NOT NULL,
  PRIMARY KEY(user, link_kind, link_hmac));
CREATE TABLE IF NOT EXISTS device_profile(
  device_id TEXT PRIMARY KEY, user TEXT NOT NULL, profile_id TEXT NOT NULL, set_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS profile_copies(
  profile_id TEXT PRIMARY KEY, source_key TEXT NOT NULL, done_at REAL NOT NULL);
```

Name note: the review's build list (`voice-remote-and-profiles-plan.review.md`, section 3, item 3) names the device table `device_profile`; the
checkpoint's acceptance item (5) names it `profile_devices`. This note keeps `device_profile`, the review's name, and `ai/CONTRACT.md` uses the same name.
The fourth table, `profile_copies` (section 6.2), is not in the review's list: it is added here for the take-over's idempotency.

Empty tables: all four are created empty. `profiles` gets no row in B1 except as stated in section 8 (the default profile row is created
lazily, the first time a P route runs for the user, not by `_migrate`; an anonymous row is created the same way, section 6.1).

Procedure (B1 runbook, in `docs/server.md`):

1. Before deploy: `sqlite3 <data_dir>/utubot.sqlite ".backup <backup>/utubot.before-B1.sqlite"` (safe while the service runs, `docs/server.md`
   l.1048). Keep `users.toml` and `config.toml` next to it (`docs/server.md` "Backups", l.1155).
2. `PRAGMA integrity_check` on the backup: must print `ok`.
3. Row counts before: for each of the 15 P tables and the 35 U tables (30 in `db.SCHEMA`, 5 watchalong), `SELECT COUNT(*)` and
   `SELECT COUNT(DISTINCT user)`; saved to a file with the backup's name.
4. Deploy the code. The four tables are created by `_migrate` on the first start (`CREATE ... IF NOT EXISTS`, no data written).
5. After deploy: the same counts for the 50 tables above; must match exactly. The four new tables must have zero rows after `_migrate`.
   The check asserts exactly that: `SELECT COUNT(*) FROM profiles|profile_links|device_profile|profile_copies` = 0 each. `profiles` gets a
   row only when the first P route runs for a user (sections 6.1 and 8), and `device_profile` only when a device is given a profile (B2a or B3a).
6. The isolation tests (section 7) run on a copy of the live database before step 4, and on the backup in CI-like form.
7. Rollback: revert the code. The four tables stay and are ignored by the older code (the repo's rule, `docs/server.md` l.1044-1048).
   No database step is needed because no row was written. If the owner wants the tables gone, `DROP TABLE` is a separate, manual step.

What B1 does NOT touch: `user_secrets` (the AAD binds the user name, `secretstore.py` l.142), `users.toml`, sessions, device tokens,
TV sync cursors. Re-keying any of them is not in B1; it is a later decision if ever.

## 6. Anonymous profile and "take over the anonymous watching"

### 6.1 Anonymous profile

- The app starts with an anonymous profile: `kind = 'anonymous'`, key `<user>#anon-<device group>`. A device group is the paired user's
  device (one TV or one phone). It holds the P data a viewer makes before any account is linked. No account needed.
- An anonymous profile is created on first use of a P route by a device that has no `device_profile` row. It is idempotent: one row per
  (user, device group).

### 6.2 "Take over the anonymous watching" (copy, never move)

Offered when the owner creates a named profile (B3a): "Start empty, or take over what the anonymous profile has watched so far?"

- **Start empty:** a new profile with no P rows. Nothing copied.
- **Take over:** copy the P rows of the anonymous profile key to the new key, by `INSERT ... SELECT` in one transaction:
  - `film_progress` (all columns except `user`, `user` set to the new key), `film_states`, `film_titles`, `film_prefs` (with
    `stremio_sync` set to 0; this includes `subtitle_json`), `film_stream_prefs`, `inbox`, `research_sessions`, `research_tasks`
    (where a copy is meaningful), the taste table when it lands, `cut_choices`.
  - **Never copied:** `films_library` (the Stremio library, another Stremio account's), `film_progress_stremio_base` (Stremio bases),
    the Stremio secret `films_stremio_auth` (in `user_secrets`), `film_prefs.stremio_sync`. These belong to a Stremio account, not a
    viewer, so the new profile starts without Stremio (plan B4).
  - **Never** `voice_commands`, `screen_*`, devices, tokens, settings, budgets, consent, and the U cut tables (`cut_requests` and the rest of section 1.2).
- **Ids:** a copied row keeps its natural key (`film_progress.id`, `film_states` PK, `inbox.id` is re-issued by `AUTOINCREMENT`; a copy
  does not keep the inbox id). `film_progress.seq` and `film_states.seq` are re-issued for the new profile so the TV's upload cursor
  starts at a new sequence for the new key (never reuse another profile's cursor).
- **Idempotent:** the copy writes a row `profile_copies(profile_id, source_key, done_at)` in the same transaction as the copy (a fourth
  additive table, decided here; section 5). `profile_id` is the target, so a second take-over for the same target is refused, not
  repeated. The anonymous profile is not modified: "the anonymous profile stays as it was".
- A profile delete sets `hidden_at`; it erases nothing.

## 7. Isolation test plan (B1 and each later checkpoint)

A cross-profile matrix grows with each checkpoint. B1 writes the first version; later ones add rows.

1. **Unit, resolver:** `data_key` for default, named and anonymous profiles; `#` never in a user name; a request with a profile of another
   user is refused (404, the same as an unknown profile).
2. **Route matrix (P tables):** for every route in section 1.4, a request with profile A never returns a row of profile B (progress,
   states, inbox, research, screen asks, voice history). One test per table; the fixture writes one row per profile first.
3. **U tables are the same for every profile:** settings, policy and cuts read the same value under profile A and B.
4. **Device choice:** a device of user X can never name a profile of user Y (`X-Utubot-Profile` and `device_profile` both checked).
5. **Take over:** copy count equals the anonymous count; a second copy is refused; the source rows are unchanged; no Stremio table
   rows are copied.
6. **Migration:** the B1 counts before and after match (a copy of a real-shaped database, not the live file); the four tables are
   created and empty; `ai-backend/tests/test_db_migrations.py` still passes.
7. **No YouTube, no real host:** the fixtures use `block_youtube()` (the repo's rule, `ai-backend/tests/conftest.py`). No token or key in a test.

Named tests for B1 (to add): `ai-backend/tests/test_profiles.py` (items 1, 3, 4, 5), `ai-backend/tests/test_profile_isolation.py` (item 2), extended
`ai-backend/tests/test_db_migrations.py` (item 6).

## 8. Assumptions and open points

- Assumption: the 5 watchalong user-column tables stay U in B1 (watch rooms are the household's); the owner has not said.
- Assumption: `cut_choices` is P and `cut_requests` is U (section 1.2); B1 confirms in its test matrix.
- Assumption: a `profiles.kind = 'default'` row is created lazily, the first time a P route runs for the user; the default profile needs no
  row for its P rows to work (bare key). `_migrate` never writes it, so the zero-row check in section 5 step 5 holds.
- Assumption: a device with no `device_profile` row uses its anonymous profile (section 6.1), and the first-link prompt (section 3.2) is the only
  question asked on the TV.
- Open, for the owner through the coordinator, not asked here: the email proof on the TVs (section 3.6).
- Open: whether the server may receive the raw email at all (section 3.2); default: yes, once, to compute the HMAC, never stored.
- Not in this note: the command channel (A0), voice grammar (A1), Stremio per profile (B4 detail), the taste table (UTB-1093).

## 9. Checkpoint list (from the review, section 7) for the profile part

B1 (this design, after Fable approves) → B4 → B2a → B2b → B3a → B3b → B3c. Android checkpoints (B2a, B2b, B3a) run one at a time on the
p100 queue, interleaved with Part A's Android work (review section 7).
