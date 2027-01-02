## 2027-01-02 (UTB-4217: article mode gets its own worker lane, timeout and background priority)

- `src/utubot/research.py`: `ResearchService` adds `_article_queue`; `start` routes queued article rows to it and
  starts one dedicated worker alongside the normal `workers`; `_worker(queue)` serves the given lane; `submit` puts
  article tasks on the article queue and counts only non-article queued/working tasks against `max_active`, so an
  article is accepted even while the normal slots are full. `run_one` uses `article_timeout_s` for article rows and
  `timeout_s` for the others. `_pipeline` sets `CALL_PRIORITY` to `BACKGROUND` for article tasks (as well as
  background watch-along tasks), keeping the resolver for article (only `background` skips it).
- `src/utubot/config.py`, `config.example.toml`: `article_timeout_s` (default 600 s) beside `timeout_s`.
- Settings/docs: `ai/settings/server_schema.json` gains `research.article_timeout_s`; `ai/CONTRACT.md` and
  `docs/server.md` state the own lane, background priority, separate timeout and exclusion from `max_active`.
- Tests: `tests/test_article_mode.py` adds the max_active exclusion, own worker lane while the normal worker is held,
  separate timeout (normal fails on short `timeout_s`, article finishes on longer `article_timeout_s`), and
  background-priority model calls for article versus interactive for accurate.
- Checks: `uv run pytest -q tests/test_article_mode.py tests/test_research_general.py` (22 passed),
  `tests/test_server_settings.py tests/test_config.py tests/test_research.py tests/test_research_cancel.py`
  (189 passed), `uv run ruff check`, `uv run ruff format --check`.
## 2027-01-02 (UTB-4182: small review remarks on research, admin apps, verdict article and settings tests)

- `test_research_browse.py`: the no-`research_browser` case asserts the `reading_sites` row stayed at zero visits and `sign_in_required`; a fallback read ending `BROWSER_FAILED` (busy, timeout, captcha) leaves `Could not read <site>`, no notice and no reading-site row.
- `appsdevices.py`: TV notes are omitted when `latest.json`'s changelog is not a list of strings, so `/v1/admin/apps` still answers; `app.py` logs a phone-feed history failure separately from the deploy history.
- `challenge.py`: every claim section prints `**Claim:**` (falling back to `Claim <id>`) and the verdict label is title-cased.
- `test_phone_settings_displayed_help.py`: pins the join/`MIC_SOURCE_HELP` in the microphone-source row, `MIC_SOURCE_HELP` built from the join, and each schema phrase wholly in description or help.
## 2027-01-02 (UTB-4226: daily server consistency check for watch progress across devices)

- `film_continue_seen.py`: `consistency_findings` reuses `behind` and adds one plain `message` per device naming the device, missed changes and age of its last fetch; `users` limits the check to active accounts and no finding appears within the wait. `check_consistency` runs it for every active user's devices, logs each finding as a warning and returns them; `ConsistencyCheck` runs it at most once per `continue_seen_check_s`.
- `config.py` + `config.example.toml`: `[films] continue_seen_check_s` (86400 s), the daily check interval.
- `stremio_library.py`: the daily loop runs the consistency check when due, catching a failure so the other passes continue.
- `film_continue_routes.py`: `GET /v1/admin/continue-consistency` (admin only) returns `{"findings":[...]}`; `cli.py`: `utubot films continue-check` prints the findings. Docs: `ai/CONTRACT.md`, `docs/server.md`.
- Tests: `tests/test_film_continue_consistency.py` covers no finding within the wait, the finding's device/missed/age/message, reuse of `behind`, active-user filtering, scheduled logging, the configured interval, the daily loop call and the admin route.
- Checks: `cd ai-backend && uv run pytest -q tests/test_film_continue_seen.py tests/test_film_continue_consistency.py tests/test_film_continue_table.py tests/test_film_continue_property.py tests/test_film_continue_routes.py` (90 passed), plus `test_stremio_library.py`, `test_config.py`, `test_webui.py`; `uv run ruff check`, `uv run ruff format --check`.

## 2027-01-02 (UTB-4136: the Continue answer carries the authoritative watched set)

- `film_continue_routes.py`: `continue_answer` adds `watched_ids`, the sorted watched ids from `film_states` (`video_id` or `title_id`), covered by the ETag; the route docstring and `film_continue.py` module text name it. `ai/CONTRACT.md` and `ai/APP_INTEGRATION.md` updated.
- Tests: `tests/test_film_continue_routes.py` checks `watched_ids` is empty before a watched state, then carries the film and episode ids after, changes the ETag, and drops the watched film from `items` to `hidden`.
## 2027-01-02 (UTB-4141: follow-ups of reading sites and challenge evidence, plus profiles note wording)

- `research.py`: `mark_reading_site` inserts with `ON CONFLICT(url) DO UPDATE SET visit_count=visit_count+1, last_read_at=excluded.last_read_at`, so a concurrent mark of an unknown url cannot fail on the primary key; existing `site_name` and `sign_in_status` stay.
- Tests: `test_research_reading_sites.py` checks no-token `401` on both admin aliases for list and mark-read, and a concurrent insert during mark-read raises the count to 2; `test_research.py` asserts the research-browser success and sign-in branches record the site (`ok`, one visit; `sign_in_required`, zero visits); `tests/js/readingsites.test.mjs` renders the page and clicks `Mark read`, checking the encoded POST and reloaded visit count.
- `challenge.py`: a default `SearchService` built when only `fetcher` is injected inherits its `clock`, `transport` and `resolver` (mirroring the existing search-to-fetcher inheritance); a failed search records the original claim query, not the folded/truncated tool query.
- Tests: `test_challenge_claims.py` checks fetcher-only injection reaches the mock world with its clock/transport/resolver, and a failed query with whitespace/truncation keeps the claim query text.
- Docs: `docs/PROFILES_PLAN.md` corrects the `_migrate` description (it also creates indexes, runs cleanup statements and the two data-writing migrations, though it adds no tables), says most TV stores are SharedPreferences and names the file-backed caches, splits the film subtitle/audio/release/length row (only subtitle and audio choices are viewer choices), and names `default.lang` as the non-empty field in the subtitle take-over merge; `ai/BROWSER_EXTENSION_PLAN.md` gains the `reading-sites` parity row (server admin page, not applicable to either client).

## 2027-01-02 (UTB-4079: the Continue answer carries the stored episode lists)

- `film_continue_routes.py`: `continue_answer` adds `episodes`, mapping each series of the user's live progress rows whose stored list exists to compact `{"season","episode","name","released_ms"}` entries; the ETag includes it, so a new list changes the ETag.
- `ai/CONTRACT.md`: the Continue answer shape and `episodes` rule updated; the TV fills its episode cache from the answer and keeps the per-TV catalogue fetch as the offline fallback.
- Tests: `tests/test_film_continue_routes.py` gains the episodes map with a stored list, the empty map without one, and the ETag changing when a list arrives.
## 2027-01-02 (UTB-987: the phone feed carries release notes and the admin sees versions, notes and update badges)

- `appchannel.py`: `load_phone_feed` accepts optional plain-text `notes` (at most 2000 characters) and `notes_title`
  (at most 120), leaving out a non-text or oversized field so the feed still serves; it refuses a feed without a
  plain non-blank `versionName` of at most 64 characters (404 like the other invalid fields).
- `changelog.py`/`db.py`: additive `phone_changelog` table; `record_phone_release` keeps one row per versionCode
  (an edited note updates it, a legacy `changelog` list becomes the notes, a missing versionName records nothing)
  and `phone_history` returns newest first, at most 20 (versionName, versionCode, UTC ISO 8601 date, notes_title, notes).
- `app.py`: `GET /app/phone.json` records the feed's release on each read and every server start; `GET /app/phone-changelog.json`
  serves the list with `Cache-Control: no-cache`; `GET /v1/admin/apps` (admin only) returns the latest phone/TV/extension
  channel version, time and notes and every paired device's kind, installed version, last seen and badge against its
  channel, updates first; a paired phone that never reported is kind phone with status unknown.
- `appsdevices.py`/`updates.js`: the Apps and devices card shows the channels' latest versions and notes and the device
  rows; with no phone row it renders the plain sentence that the phone has not reported its installed version yet even
  while TV or extension rows are listed.
- Round 3: `updates.js` `channelCard` shows every note line (a "Show all N lines" details control past six lines), and
  `ai/CONTRACT.md` moves the Apps and devices card out of the any-user "today" list into an admin-only addendum line;
  `tests/js/admin-pages.test.mjs` covers the long-notes card.
- Docs: `ai/CONTRACT.md` (feed validation, phone changelog route, admin apps shape, today's admin page texts),
  `docs/server.md`, `ai-backend/deploy/README.md` ("Phone release notes").
- Tests: `tests/test_app_phone_feed.py` (notes/title limits, versionName refusal, changelog order/cap/legacy fallback,
  refused feeds not recorded), `tests/test_apps_devices.py` (channels, devices, badges, order, settings sync, extension,
  phone never reported, invalid feed), `tests/test_changelog.py` (record/update/history/versionName guard),
  `tests/js/admin-pages.test.mjs` (pinned page texts, admin cards, Apps and devices card phone empty state).

## 2027-01-01 (UTB-4014: add a TV for someone else with its own account and shared film keys)

- `tvaccounts.py`: `add_tv_account` validates the source, target, chosen film keys and optional old
  device before changing anything, makes the passwordless account with `WebAuth.create_user`, copies
  only the chosen keys through `SecretStore.copy` (decrypted and re-encrypted under the target user),
  creates one enrollment link and revokes the old pairing with its device-level keys and deliveries.
- `secretstore.py`: `FILM_SECRETS`, `SecretStore.copy` and a `_bump` that only uses the settings counter
  and refuses a missing counter or a revision above 32-bit signed max (2^31-1); a millisecond clock can
  no longer be written, so the TV never reads a negative `secrets_rev` and believes there are no keys.
- `auth.py`/`db.py`: additive enrollment columns `route` and `created_by`; `redeem_enrollment` returns
  the new device id and route. `app.py` applies the `direct` marker to the new device at redemption;
  `GET /v1/admin/users/{name}/secrets` lists shareable film keys without values; `POST /v1/admin/tv-accounts`
  runs the flow for admins (device-originated callers refused).
- `cli.py`: `utubot user add-tv SOURCE NAME [--key ...] [--device] [--route] [--revoke]` prints the one link
  and never a value; without `--key` it shares every film key the source holds.
- `admin.js`: the Admin page card "Add a TV for someone else" lists the source's keys as switches, lets
  the admin choose the route and an old pairing to revoke, and shows the QR and link.
- Docs: `ai/CONTRACT.md` (admin routes, enrollment route, 32-bit secrets revision rule), `docs/server.md`.
- Tests: `tests/test_add_tv_account.py` (only chosen keys shared, no value in response/log/raw DB/audit,
  history/settings/Stremio/YouTube separate, direct vs tunnel at redemption, old pairing revoked,
  refusals before any change, admin-only access, no master key 503, copy without counter or with a
  millisecond clock refused, positive 32-bit revision read by the TV, CLI output) and
  `tests/js/addtv.test.mjs` (the card's switches, POST body and link).
- Parity: backend/admin-only flow; the TV and extension need no change (existing enrollment and secret
  delivery carry the link, route marker and film keys).
- Assumption: "tunnel address" is the Real-Debrid proxy address (`films_rd_proxy_url`) with its optional
  login (`films_rd_proxy_user`, `films_rd_proxy_password`), and all five deliverable film secrets are
  selectable; the new account has no web password and can get one later through Admin.

## 2027-01-01 (UTB-4007: Films rows and search without a Stremio account)

- `stremio_catalogs.py`: for an account without a Stremio login, the rows and the search come from the public
  catalogue (`[films] meta_url`, its `/manifest.json`, cached like the rows). Connecting or removing Stremio
  drops the cached rows at once. Nothing about the user is sent to the public catalogue.
- `/v1/films/catalogs`, `/catalog` and `/search` no longer refuse such an account; library and status still say
  that none is connected.
- Verified: `uv run pytest -q tests/test_stremio_catalogs.py`, `sh scripts/check.sh --base origin/main`.

## 2027-01-01 (UTB-3933: the emulator test server answers a spoken request and can show a failed cut)

- `scripts/emulator_mock_backend.py`: `POST /v1/speech` reads the multipart `audio` part and answers
  the configured transcript or a staged failure (400 empty, 413 too large, 502 failed, 503 busy or not
  configured); `/__mock/speech?configured=&mode=&text=` sets it and the `/v1/me` `speech` feature
  fields (`speech`, `speech_max_s`, `speech_long_s`). `/__mock/cuts?fail=no_captions|no_picture|busy|none`
  marks the next described/preset builds failed with the plain reason (the Watched failure keeps its
  Quick fallback) and sets `delay`/`watched_delay`.
- `ai-backend/tests/test_emulator_mock.py`: `test_speech_route_answers_and_failures` and
  `test_cut_failure_control_fails_a_described_build` cover both controls; the `no_picture` reason is the
  real server's `Watched could not describe the video: no picture data. Use Quick instead.`
- Taken from `conduktor/UTB-3556` (closed PR 1156), nothing else from that branch.
- Verified: `cd ai-backend && uv run pytest -q tests/test_emulator_mock.py` (26 passed),
  `uv run ruff format --check`, `uv run ruff check`, `sh scripts/check.sh --base origin/main`.
## 2027-01-01 (UTB-3872: custom cut by voice, step C: a described cut is built from the brief)

- `src/utubot/cuts.py`: `CutService._director(preset_id, mode)` returns `cfg.llm.cuts_director` only
  for a described cut (`preset_id is None`) in `quick` mode, else None. `_version` gained keyword
  `director: str | None = None` (appends `|director=<model>`); the config model is passed at exactly
  `_transcript_phase`, `_ready_cut` and `_release_sibling_cut`, leaving presets, Watched cuts,
  automatic cuts and `prompt_version` unchanged.
- In `_run_model_build`'s quick leader, after `_wait_for_prime` and before `pick_parts`, one
  `chat_json` call on `cuts_director` (`priority=INTERACTIVE`, no `model=`/`session_id=`, feature
  `cuts_director`) inside the `Director: what you asked for` step produces the brief; its
  `brief_instruction` replaces the cut instruction, its length becomes the local `target_s` when the
  request named none (used by `pick_parts`, `keep_guards`, `cut_document` and the checking event),
  and `doc["brief"]` is added after `cut_document` only when parsed. LLM/busy/value errors log and
  emit `events.WARN` on `model`, and the cut builds as before without `brief`.
- Docs: `ai/CONTRACT.md` (additive `brief` field, director identity and failure rule).
- Tests: `tests/test_cut_director.py` — brief call and Keep line in the cut call, no table no call,
  busy director still ready without brief, preset no call, preset/Watched versions unchanged by the
  table, and an old described cut not returned by `_ready_cut` after the table appears.
- Assumption: the brief length changes only the local build target, not the stored version/cache
  key (as the task specifies), so a cut built with a brief-target length is still keyed by the
  request words and the director model.
## 2027-01-01 (UTB-3599 r5: emulator changelog history around the debug build)

- `scripts/emulator_mock_backend.py`: `GET /v1/changelog?kind=app|backend` answers fixed newest-first histories with constant epoch-second dates; app has six versions around the installed debug build `0.3.0-dev`, with `0.2.9` empty and the other five carrying features/fixes/other lines; backend has two deploys with one fixes line each and `current` `"mock"`; app `current` is null. The `/__mock/changelog` control and `CHANGELOG_INSTALLED` are removed, and blank query values are kept only inside the changelog route.
- `tests/test_emulator_mock.py`: both kinds (six and two entries newest first), 400 for `kind=x` and blank `kind`, and the app list under `tv_compare` with exactly two non-empty versions above and two below `0.3.0-dev`; the control test is removed.
- Tests: `uv run pytest -q tests/test_emulator_mock.py` (26 passed).
- Emulator check: the emulator check follows after the merge on UTB-3551.
- Verified: `sh scripts/check.sh --base origin/main` → `check: pass`.

## 2027-01-01 (UTB-3871: custom cut by voice, step B: the director engine setting and test model)

- `src/utubot/config.py`: `LLMConfig.cuts_director: LLMTask | None = None`, tagged with feature
  `cuts_director` in `_tag_features` when configured, and `"cuts_director"` added to `FEATURE_KEYS`;
  like `cuts_vision`, it is listed on the model page only once configured.
- `src/utubot/web/ui/js/pages/admin.js`: label "Director (cuts you describe)" and hint "Works out
  what you asked for and checks the finished cut."
- `config.example.toml`: commented `[llm.cuts_director]` example table (`model = "heavy"`,
  `reasoning_effort = "medium"`, `max_tokens = 4000`).
- `tests/mock_openai.py`: `respond` handles `BRIEF_SYSTEM` and `CHECK_SYSTEM` prompts before the
  `director's cut` branch, recording user text in `brief_calls`/`check_calls` and answering from
  `brief_answers`/`check_answers` (popped first) else the default brief and `{"ok": true, "problem": ""}`.
- Docs: `docs/server.md` (`[llm]` task list) and `ai/CONTRACT.md` (`FEATURE_KEYS` paragraph).
- Tests: `tests/test_feature.py` — `test_cuts_director_feature_is_listed_only_when_configured` covers
  absent/configured listing, override and reset.
- Verified: `cd ai-backend && uv run pytest -q tests/test_feature.py tests/test_config.py
  tests/test_own_cuts.py` (29 passed), `uv run ruff check`, `uv run ruff format --check`.
- Assumption: the example `max_tokens` for `cuts_director` is 4000, the value the custom-cut plan names
  for the coordinator task.
## 2027-01-01 (UTB-1161 fix round 2: cached slot queries, pruning without Pillow, live pictures)

- Fixes from review r1-a3 of PR #693: `AssetStore.fetch` prunes before the Pillow check; `briefing_queries(query,
  language, asset_id, created_at)` stores slot query links, pruned with the asset links and rows, and
  `BriefingResolver.resolve` answers a cached query and language from the store without Wikipedia/Commons requests.
- `briefing_writer.py` module docstring names slot picture resolution and the typographic fallback; `scripts/
  briefing_live.py` wires `AssetStore` and `BriefingResolver` into `BriefingWriter(pictures=...)`; the `assets_dir`
  config comment and `ai/CONTRACT.md` now say an empty folder still serves cached JPEG bytes.
- Tests: asset route tests insert `created_at` from `env.svc.briefing_assets.clock()`, query cache pruning, language
  key and pruning on `fetch` without Pillow in `test_briefing_assets.py`, and the cached repeat in
  `test_briefing_resolve.py` makes no new API requests.
- Verified: targeted briefing tests (154 passed), `uv run ruff check`, `sh scripts/check.sh --base origin/main`
  ended `check: pass`.

## 2027-01-01 (UTB-3869: prune keeps only the version each paired TV runs now)

- `src/utubot/appsync.py`: `paired_tv_versions(db)` now returns the `app_version` of the newest report
  (`received_at`, then `id`) per `(user, device_id)` instead of every version ever reported, ignoring empty or
  NULL versions; no age limit, so a switched-off TV keeps its version. `prune_old_versions` unchanged.
- `tests/test_appsync.py`: `test_prune_keeps_the_newest_report_of_each_paired_tv` — dev1 reports 0.2.0 then
  0.2.1, dev2 reports 0.1.0, `keep_versions=1`, release 0.3.0 synced: 0.1.0, 0.2.1 and 0.3.0 stay, 0.2.0 and
  0.2.2 are removed.
- Verified: `uv run pytest -q tests/test_appsync.py` (65 passed).
## 2027-01-01 (UTB-3870: custom cut by voice, step A: the pure brief module)

- `src/utubot/cut_brief.py`: new pure module with frozen `CutBrief` (`reading`, `keep`, `drop`,
  `target_s`, `needs_picture`), limits `MAX_KEEP`/`MAX_DROP` 6 entries of `MAX_ENTRY_CHARS` 160 and
  `MAX_READING_CHARS` 240; `BRIEF_SYSTEM` and `CHECK_SYSTEM` without the phrase `director's cut`;
  `brief_messages` (system + user JSON-only prompt, cut only removes parts in order, `target_s` null
  unless a length was named, no invented wishes); `parse_brief` (validates object, non-empty reading,
  non-empty lists or length; trims, drops empty entries, clamps, invalid `target_s` becomes None);
  `brief_instruction` (viewer words first unchanged, then `Understood as:`, optional `Keep:` and
  `Leave out:`, no length line); `check_messages` clipping lines to `CHECK_LINE_CHARS` 160 and lists
  to `CHECK_MAX_LINES` 400 by evenly spaced selection; `parse_check` returning None for ok or any
  malformed answer and the problem clipped to 300 characters.
- Tests: `tests/test_cut_brief.py` — limits/frozen brief, prompt prefixes and forbidden phrase,
  message shape and rules with Dutch words, parse trimming/clamping/length-only/bad data/bad target,
  instruction order and omitted empty lists, both clipping limits, check ok/problem/malformed.
- Parity: backend-only pure module, nothing calls it yet; no client change.
- Verified: `cd ai-backend && uv run pytest -q tests/test_cut_brief.py` (20 passed),
  `uv run ruff check`, `uv run ruff format --check`, `sh scripts/check.sh --base origin/main`.
## 2027-01-01 (UTB-1161 fix round 1: slot resolution, Wikipedia lookup, cached asset route)

- Fixes from review r0 of PR #693: `BriefingResolver` chains the Wikipedia/Commons search, candidate choice and `AssetStore.fetch`; `briefing_writer.py` fills every slot query from the model reply (image/gallery/cover slots) with the stored asset's id, origin, credit and licence, lists the id in `assets`, and leaves an unresolved slot without an asset for the typographic fallback; `app.py` constructs the store and resolver and passes them to the writer; `GET /v1/me/briefings/{briefing_id}/assets/{asset_id}` serves the cached JPEG bytes for an asset listed in the owner's briefing.
- `WikipediaResolver` searches articles (`generator=search`, namespace 0, `pageimages` original/name) and reads each lead picture's licence, author and size from its Commons file info; Commons file search remains the fallback.
- `AssetStore.data` and `stored_for` prune expired rows on read, HTML entities are unescaped before tag stripping in credit/licence, the missing-imageinfo test uses the formatversion=2 list shape, the fixture docstring says the Commons answer is hand-written, and GIF/WebP paths are covered in the store and resolver tests.
- Tests: `test_briefing_resolve.py` (Wikipedia lookup, Commons file info, escaped markup, GIF/WebP candidates, slot-to-stored-picture chain and cached repeat), `test_briefing_assets.py` (GIF/WebP kept, prune on `data` and `stored_for`), `test_briefing_writer.py` (slot fill, unresolved fallback, prompt types, POST route fills slots), `test_briefing_schema.py` (asset route owner, listing, other user, 404/400/auth); `test_rd_proxy_audit.py` lists `WikipediaResolver._get`.
- Check: `sh scripts/check.sh --base origin/main` ends `check: pass` (239 of 258 backend test files run; lint and format clean).
## 2027-01-01 (UTB-3599 r4: prescribed changelog fixture, blank kind and route-accurate `current`)

- `scripts/emulator_mock_backend.py`: the installed control replaces only the middle entry of the prescribed
  `0.9.3`–`0.8.9` app history, keeping the empty `0.9.0` changes list; `GET` uses `parse_qs(..., keep_blank_values=True)`
  so `kind=` answers 400; app `current` is `null` and backend `current` is the mock build version `2026.12.30`.
- `tests/test_emulator_mock.py`: `test_changelog_installed_control_renames_the_middle_version` pins the middle-row
  replacement with `installed=0.3.0-dev` and the empty `0.9.0` entry; `kind=` and both `current` fields are asserted.
- Tests: `uv run pytest -q tests/test_emulator_mock.py` (25 passed); `sh scripts/check.sh --base origin/main` →
  `check: pass`.

## 2027-01-01 (UTB-3599 r3: emulator changelog control rebuilds around the installed row)

- `scripts/emulator_mock_backend.py`: the installed control now rebuilds five app versions around the installed
  version (two newer, installed in the middle, two older) via `changelog_app_versions`, so the TV sorts the installed
  row third for any value. Both kinds return the task's literal `current: "0.3.9+mock"`. The default list without the
  control stays `0.9.3` through `0.8.9` with the empty `0.9.0` entry.
- `tests/test_emulator_mock.py`: the control test uses `installed=0.3.0-dev` and checks both the control answer and a
  later `GET /v1/changelog?kind=app`, exercising the renaming and its persistence.
- Tests: `uv run pytest -q tests/test_emulator_mock.py` (25 passed); `sh scripts/check.sh --base origin/main` →
  `check: pass`.

## 2026-12-31 (UTB-3599 r2: emulator changelog fixture and response reconciliation)

- Restored the prescribed app history `0.9.3` through `0.8.9`, with an empty `0.9.0` entry and the installed control replacing only the middle row. Kept epoch-second timestamps and the real route's `current` values (app `null`, backend build version); the task's literal `0.3.9+mock` example is inconsistent with that contract.
- Tests: `uv run pytest -q tests/test_emulator_mock.py` (25 passed); `sh scripts/check.sh --base origin/main` and `--heavy` pass (no heavy step needed).

## 2026-12-31 (UTB-1099-8: cuts, watched cuts, picture descriptions and the accurate writer run under named routes)

- `src/utubot/llm_routes.py`: `ROUTE_CUTS`, `ROUTE_WATCHED_CUT`, `ROUTE_FRAMES`, `ROUTE_VISION`,
  `ROUTE_ACCURATE_WRITE`, `PICTURE_ROUTES = (ROUTE_FRAMES, ROUTE_VISION)`, appended to `ROUTE_NAMES`.
- `src/utubot/cuts.py`: `routed_cuts_task(cfg, task, route)` routes the call only when the request did not
  name another alias than `[llm.cuts].model`; a viewer's own choice stays unrouted with no fallback.
  `cuts_task` and `cuts_model` remain unrouted so the cut cache key and local-alias checks still read
  `[llm.cuts].model`. `CutEngine` receives the config and routes the `chat_json` call with `ROUTE_CUTS`,
  passing an explicit `model=` only for the viewer's own choice so the route alias answers the default.
- `src/utubot/watch/service.py`: both the watched editor call and its repair round use
  `routed_cuts_task(self.cfg, task, ROUTE_WATCHED_CUT)` (same viewer-choice rule); `src/utubot/watch/describe.py`
  passes `route_task(ROUTE_FRAMES, task)` for frame grids while the stored TDT model stays the vision task's.
- `src/utubot/research.py`: the vision task is routed with `ROUTE_VISION`; the accurate writer with
  `ROUTE_ACCURATE_WRITE` when not `quick` (the quick branch stays `ROUTE_QUICK_WRITE`). Explicit
  `rc.vision_model` and `rc.accurate_model` keep winning.
- `src/utubot/config.py`: `_routes_privacy` refuses a `PICTURE_ROUTES` route that is not `personal`, or whose
  alias/fallback resolves off the provider of `[llm.cuts_vision]` (or `default_provider` when unset), naming
  the route and alias; pictures never go to another provider. `_vision_fallback_same_provider` stays.
- `config.example.toml`: five commented example tables on `heavy` at `background` priority: `accurate_write`
  600 s/60000 personal, `vision` 240 s/16000 personal, `frames` 240 s/16000 personal, `watched_cut`
  900 s/60000 personal, `cuts` 900 s/80000 not personal (the transcript is public and `serialize_units` carries
  only video facts, chapters, task and transcript units, no viewer watch state).
- `ai/CONTRACT.md`: the addendum lists all 20 routed call-site names (slices 6–8), the picture-route rule,
  `cuts_task`/`cuts_model` staying unrouted and `routed_cuts_task`'s viewer-choice rule; `watchalong` and
  `changelog.py` polish stay unrouted (watchalong passes an explicit per-role alias and needs its own busy and
  budget rules).
- Tests: `tests/test_llm_route_sites.py` — cuts route call and actual alias, viewer choice wins unrouted, cut
  cache key stays `[llm.cuts].model`, `routed_cuts_task`, frames route, example numbers/personal routes,
  accurate write route, extended `test_no_route_table_changes_nothing`; `tests/test_llm_routes.py` — picture
  route not personal, alias/fallback on another provider refused, picture routes on the vision provider load;
  `tests/test_cuts_watched.py` — watched cut and frames routes through both editor calls including repair;
  `tests/test_research_vision_strip.py` — vision route, explicit vision model beats it, accurate write route,
  explicit accurate model beats it.
- Parity: backend only; the TV, phone page and Firefox extension reach these paths through unchanged endpoints.
- Verified: `uv run pytest -q tests/test_llm_route_sites.py tests/test_llm_routes.py tests/test_cuts.py
  tests/test_cuts_watched.py tests/test_watch_grids.py tests/test_research_vision_strip.py tests/test_config.py`
  (219 passed), `uv run ruff check`, `uv run ruff format --check`, `sh scripts/check.sh --base origin/main`
  (`check: pass`, backend-tests 237 files).
- Assumption: `cuts` is not personal because `serialize_units` carries no watch state; the example aliases,
  timeouts and caps are examples the owner changes in his own `config.toml`; the viewer's own cut model wins
  over the route.

## 2026-12-31 (UTB-3653: review r1 of the background routes — routed chat calls honour the route timeout)

- `src/utubot/llm.py`: `chat_result` and `chat_json` now compute the deadline with `route_priority` and
  `_route_deadline(task, deadline_s)` (as `complete` and `stream_complete` do), so a routed `chat_result` uses the
  route's `timeout_s` instead of the priority default; a caller `deadline_s` still beats the route timeout.
- `config.example.toml`: the route-table comments no longer say priority, `timeout_s` and `max_prompt_tokens` are
  inert; they describe priority promotion, route deadlines and prompt-cap refusals.
- `ai/CONTRACT.md`: the deadline bullet names `chat_result` too and the promoted priority.
- Tests: `tests/test_llm_routes.py` — `test_chat_result_uses_the_route_timeout` (route 300 s, caller 5 s wins);
  `tests/test_llm_route_sites.py` — `test_summary_chat_result_honours_the_route_timeout` (summary endpoint at 300 s).
- Checks: `uv run pytest -q tests/test_llm_routes.py tests/test_llm_route_sites.py tests/test_backpressure.py`
  (108 passed), `uv run ruff check`, `uv run ruff format --check`, `sh scripts/check.sh --base origin/main`
  (`check: pass`, backend-tests 225 files).

## 2026-12-31 (UTB-1099-7: the background text jobs run under their own named routes)

- Port of slice 7 of `conduktor/UTB-1099` onto current main (`08e0db8d` baseline; the branch hunks were re-applied by name).
  `src/utubot/llm_routes.py` gains `ROUTE_TRIAGE`, `ROUTE_DEEP_CHECK`, `ROUTE_TRANSLATE`, `ROUTE_PROOFREAD`,
  `ROUTE_CONDENSE`, `ROUTE_SUMMARY`, `ROUTE_INSIGHT`, appended to `ROUTE_NAMES`.
- Call sites: `assess.py` triage and tier-2 deep check, `captions/pipeline.py` translation, `captions/proofread.py`
  proofreading (`self.llm.cfg.llm.route_task(ROUTE_PROOFREAD, self.task)`), `content.py` condense map, non-glance
  summary and insight; only the `task` argument changes and `feature=` stays the unrouted feature. The glance stays
  on `preset`; interactive routes (slice 6) and heavy local routes (slice 8) are out of scope.
- Failure paths: triage and deep check still reach `assess.py`'s `(LLMError, ValueError)` handler (pending, one attempt);
  proofreading keeps the original cue lines and warns; translation catches the prompt-cap refusal (`LLMError` naming
  `max_prompt_tokens`) per batch and keeps the source cue lines (counted as untranslated) without retrying the unchanged
  prompt, while other LLM failures still fail the job and stay retryable.
- `config.example.toml`: seven commented example `[llm.tasks.<name>]` tables on local `heavy` at `background`
  priority. `triage` and `insight` are `personal = true`; the public-caption routes (`summary`, `condense`,
  `deep_check`, `proofread`, `translate`) allow the placeholder `fast_cloud:fast` fallback with `cloud_ok = true`.
  Caps are examples: `summary` 30000, `insight` 26000, `condense` 24000, `proofread`/`translate` 12000,
  `deep_check` 26000 (the branch's 24000 equals the 24000-token condensed transcript before the header, so it is
  raised), `triage` 20000 (25 videos at the config caps and a topic list reach about 15k tokens; the branch's 8000
  would refuse a working batch). The placeholder cloud provider and `cloud_aliases` stay slice 6's.
- Tests (`tests/test_llm_route_sites.py`): one route test per site (triage, deep check, translate, proofread,
  condense, summary, insight); the deep-check prompt carries no topic list; the example's personal routes have no
  cloud alias and load as a config; one refused prompt gives one attempt for triage, proofread and translate, with
  triage pending, proofread original lines and translation source lines; `test_no_route_table_changes_nothing` is
  extended to the seven background sites. The slice-6 name-coverage tests pass with the new names.
- Parity: backend only; the TV, phone and Firefox extension call these through the server endpoints, not directly.
- Verified: `uv run pytest -q tests/test_llm_route_sites.py tests/test_assess.py tests/test_assess_context.py
  tests/test_captions.py tests/test_proofread.py` (97 passed), `uv run ruff check`, `uv run ruff format --check`.
- Assumption: the example aliases, timeouts, prompt caps and fallbacks are examples the owner changes in his own
  `config.toml`; `triage` and `insight` stay personal and the public-caption routes allow a cloud fallback.

## 2026-12-30 (UTB-1032 rebase: reader safety already on main)

- Rebase onto `origin/main` found checkpoint B3 (URL pre-check, final-URL check, foreign snapshot retry, registrable domain, snapshot size cap, `research_browser` owner gate) already in `web_reader.py` and `tests/test_web_reader_safety.py`, merged from UTB-1032 into `read_page` in UTB-1046 (PR 587).
- Kept main's implementation and tests (`unsafe`, `login_required`, publicsuffix2, size cap enforced while the body is read) and dropped the PR's duplicate standalone reader file and duplicate config lines in `config.py` and `config.example.toml`.

## 2026-12-24 (UTB-1228-4: the owner can save the home proxy address and login on the web Settings page)

- The three secrets `films_rd_proxy_url`, `films_rd_proxy_user`, `films_rd_proxy_password` are in `ai/settings/schema.json` and
  `secretstore.py` (PR 717, on main): addresses `http://host:port`, `socks5://host:port` or `socks5h://host:port` with an empty or `/` path
  are accepted (`400` with "must be http://host:port or socks5://host:port" otherwise); `hint_of` shows only the host for the address and
  nothing for the user and password; a short user or password is allowed; empty (not set) means no proxy. The secret routes need no change.
- `web/ui/js/pages/settings.js`: `HOST_HINT_SUFFIXES = ["addon_url", "proxy_url"]` names the host-showing suffixes in one constant; `secretState`
  reads "Set, host <hint>" for them, plain "Set" for an empty hint and "Set, ends in <hint>" otherwise. The constant `RD_DIRECT_TEXT`
  ("Real-Debrid is used directly from this device's connection.") is drawn in the "Accounts and services" card under the Real-Debrid rows
  when `films_rd_token` is set and `films_rd_proxy_url` is not, from the same secrets list the page loads; it disappears once the proxy
  address is set.
- Tests: `tests/test_rd_proxy_secrets.py` covers accepted and refused addresses (route `400` and `InvalidSecret`), the short login, host-only
  hint, the three values reaching a paired TV with no raw bytes in the database, a malformed address leaving `GET /v1/me/secrets` not set, and
  the missing master key's `503` with no value in the log. `tests/js/settings.test.mjs` covers the direct line with and without the token and
  proxy, and the proxy secret states.
- Parity: `ai/BROWSER_EXTENSION_PLAN.md` row `film-rd-proxy` (TV feature; contract secrets; the extension has no films section and makes no
  Real-Debrid request). Contract: the Real-Debrid proxy bullet names the three secrets, the address forms, host-only display and empty meaning
  no proxy, and says the server's own downloads use `UTUBOT_RD_PROXY_URL` (`film_rd_proxy_env`), not these secrets.
- Not in this slice: UTB-1228-5 to 8 (the TV stores, syncs and uses them); UTB-1228-1 to 3 (the server's own proxy from the environment).
## 2026-12-30 (UTB-3439: the Real-Debrid proxy server core is already delivered on main)

- Why: UTB-3439 is slice 1 of UTB-1228, the server core that decides how a hop to a Real-Debrid host leaves the server; PR 717
  (`UTB-1228-rd-proxy`) merged it before this branch was cut, and later slices are on main too.
- Finding on main: `urlguard.py` has `RD_HOST_SUFFIXES` (including `rdb.so`), `RdProxyUnreachable`, `RdProxyInvalid`,
  `check_rd_proxy_url`, `is_rd_host` and `guarded_get(proxy_url=)`; `config.py` has `film_rd_proxy_env` and `rd_proxy_url()`;
  `pyproject.toml` has `httpx[socks]>=0.27`; `tests/test_rd_proxy.py` carries the server-core tests. The task's `git grep` prints
  matches, so the feature is no longer absent and no code change is in scope.
- This entry gives the branch a real diff instead of an empty marker commit.
- Verified: `sh scripts/check.sh --base origin/main` -> `check: pass` (docs only, no heavy step).
## 2026-12-30 (UTB-3441 / UTB-1228-2: the server film-fetch proxy checkpoint is already on main)

- Why: UTB-3441 is the server-side checkpoint UTB-1228-2 of the Real-Debrid proxy ("every server fetch of a film goes through the home proxy"). Its runs failed twice; the last finished without a result because the branch stood at origin/main with no diff. Verified fresh on this branch against origin/main (`ab315f7f7`): the checkpoint is already delivered on main via PR #717 (`874c8832e`).
- Callers: `download_film` passes `proxy_url=watched.rd_proxy_url()` (`src/utubot/watch/film.py:137`) and maps `RdProxyUnreachable` / `RdProxyInvalid` to `FilmDownloadError` with `RD_PROXY_UNREACHABLE` / `RD_PROXY_INVALID` (`:160-165`); `FilmSeekProxy.read_range` (`src/utubot/screens.py:1115`) and `_forward` (`:1167`) pass `proxy_url=watched.rd_proxy_url()` and catch both errors before the generic clause, recording `rd_proxy_unreachable` / `rd_proxy_invalid` and answering `b""` / 404 (`:1132-1136`, `:1203-1207`).
- Proof and tests: `tests/test_rd_proxy_audit.py` classifies every outgoing HTTP call in `src/utubot` (RD_CAPABLE callers pass the proxy, NOT_REAL_DEBRID gives reasons, stale entries fail); `tests/test_rd_proxy_callers.py` proves unreachable/malformed fail plainly with no direct send; `tests/test_subsync_audio.py:164` supplies `rd_proxy_url=lambda: None`; `ai/CONTRACT.md` names both refusal reasons.
- Runs: `uv run pytest -q tests/test_rd_proxy.py tests/test_rd_proxy_callers.py tests/test_rd_proxy_audit.py tests/test_cuts_film_watched.py tests/test_screen_film_frames.py tests/test_subsync_audio.py tests/test_film_subtitle_fallbacks.py tests/test_research_transcribe_tool.py` (179 passed); `uv run ruff check` and `uv run ruff format --check` clean; `sh scripts/check.sh --base origin/main` pass (docs only).
- Conclusion: no code change warranted; the checkpoint is delivered and green. This entry gives the task branch a diff of its own so the run delivers.
## 2026-12-30 (UTB-3446 / UTB-1228-3: the admin status proxy state is already on main)

- The slice is already delivered on main by PR #717 (`874c8832e`): `rdproxy_status.py` answers `off`, `invalid`,
  `reachable` or `unreachable` with one TCP connect bounded by `film_rd_proxy_probe_s` and never the address;
  `GET /v1/admin/status` carries `rd_proxy.state`; `config.py`, `config.example.toml`, `ai/CONTRACT.md` and
  `tests/test_rd_proxy_status.py` are in place. Nothing is absent on main, so no code change is made here.
- This branch records the finding as the real diff; the empty marker commit on it is not a delivery.
## 2026-12-30 (UTB-3438 / UTB-852-1: subtitle auto-sync checkpoint 2: fit the anchors, give a verdict, retime the cues)

- `subsync.py`: `SyncResult` (verdict, offset, scale, confidence, window and anchor counts, inlier share,
  median and 95th percentile residual, message), `fit_anchors` (identity first, scale-1 median offset,
  every known frame-rate ratio tried directly alongside a free scale snapped to a known ratio when close,
  with offset refit and the free-scale residual gate, per-window median spread check for `different_cut`,
  limits, dead band, held-out window, high/medium/low confidence) and `retime` (shifted cues moved to
  `scale * t + offset`, clamped at zero, cues ending before zero dropped, `words=None`, input untouched;
  other verdicts keep times).
- `config.py` / `config.example.toml`: `FilmSyncConfig` gains the fit thresholds (`min_anchors`,
  `min_windows`, `inlier_share`, `tolerance_s`, `scale_gain`, `cut_spread_s`, `dead_band_ms`,
  `max_offset_s`, `max_median_error_ms`, `scale_min`, `scale_max`, `scale_snap_tolerance`,
  `scale_min_windows`, `free_scale_median_ms`, `high_windows`, `high_windows_short`, `short_film_s`,
  `high_anchors`, `high_p95_ms`, `heldout_share`, `medium_anchors`, `medium_median_ms`), all commented
  beside the existing sync keys.
- Fix round 2: `_fit_line` evaluates every `KNOWN_RATIOS` entry (gain gate, best share) instead of only
  scale 1 plus a snap-or-free candidate, so jittered frame-rate anchors whose free slope falls outside
  `scale_snap_tolerance` still fit the exact ratio; `_heldout_ok` passes `len(rest)` (the post-holdout
  group count) to `_fit_line` so a 3-group holdout fit needs 3 remaining groups for a scale.
- Tests (`tests/test_subsync_fit.py`): table cases for a constant shift, in-sync, snapped frame-rate
  ratio, wrong anchors, two-step different cut, too few anchors/windows, offset beyond max and retime.

## 2026-12-30 (UTB-3352 / issue 264: offline replay of every YouTube answer, emulator demo from recorded files)

- `youtube_fixtures.py`: `OfflineYoutubeFetcher` now answers the metadata alone (`meta`, the metadata class)
  and the recorded player answer (`player_answer`, the yt-dlp info dict with formats and caption tables) beside
  the captions (`__call__`); an unrecorded video raises `YoutubeOffline` with the clear offline message. New
  `OfflineDownloader` replays recorded audio and video from the media archive (`MediaArchive.lookup`, both kinds),
  copying the file into the work directory and calling `started`; an unrecorded video raises `YoutubeOffline`
  (`CLASS_MEDIA`). Main's pipeline already reads the archive before the gate, so offline media works without an
  extra config flag; large media stays in the archive, never git, and recording stays owner-only.
- Tests (`tests/test_youtube_fixtures.py`): each proxied kind is served from a recorded file (metadata, captions,
  player answer, archive audio and video) and each unrecorded answer fails with the clear offline message; the
  autouse YouTube guard proves no network call.
- Happy-path harness (`scripts/happy_path/backend.py`, `scripts/happy_path.sh`, `scripts/happy_path/run.py`): the
  suite seeds `utubot_demo`'s recorded audio (`demo.m4a`) and video (`film.mp4`) into the media archive under the
  run's data dir (never committed); `emulator_mock_films.py` serves those archived video bytes, and step 5's
  harness plays the demo video with cassette id `utubot_demo` in the namespace with no route out.
- Docs: `docs/development.md` ("Offline mode" and step 5), `ai-backend/README.md`, `config.example.toml`, root and
  backend `AGENTS.md` name the media archive as part of offline answers.

## 2026-12-29 (UTB-3295 / UTB-1094-4: a misheard name is repaired with the cast and its confidence is read)

- Slice 4 of UTB-1094 on main's thread-based resolver: `RESOLVE_SYSTEM` gains the cast and misheard-name rule (a
  word not in the context that sounds like a cast name is repaired to it; a real name in the context is kept), the
  `changed` field (`[[heard, meant]]`, empty when nothing changed) and keeps `confidence` (0 to 1, how sure of the
  meaning) and "Never ask the viewer to clarify". `Resolved` gains `changed` and `confidence` (default 1.0).
- `parse_resolution` (pure, from the branch's `parse_interpretation`): confidence outside 0 to 1 is clamped, a
  boolean or non-number is 0.0, NaN or infinity is 0.0, missing is 1.0; a `changed` entry that is not a pair of
  strings is dropped and words are cut to `SHORT_MAX_CHARS`; unusable JSON keeps `resolve_fallback(state)` and the
  repair never replaces the question with an empty string. `_resolve` adds "Cast and characters of this title:
  <names>" (`cast_line`, `scene_cast_max`) from the cached list when `_cast_of(state)` is non-empty.
- `_pipeline`: when `changed` is non-empty two context steps show "Heard: <raw>" and "Understood as: <question>";
  a repaired question naming a cast member (`names_cast_of`: whole word, at least `MIN_CAST_NAME_CHARS = 4`
  letters, case-insensitive) puts the question about the screen; when `changed` is non-empty and confidence is
  below `interpret_min_confidence`, `LOW_CONFIDENCE_NOTE` joins the writer context, telling it to say what it
  understood and answer from the best reading with the scene brief, never asking the viewer back. A failed or
  timed-out resolver keeps the question as heard and adds `INTERPRET_FAILED_STEP`.
- Config: `ResearchConfig.interpret_min_confidence = 0.6` (name kept from the branch; it governs the resolver, not
  a separate interpret call), commented in `config.example.toml`, with a live entry in
  `ai/settings/server_schema.json`. Not added: the branch's separate `interpret_model`, `interpret_max_tokens`,
  `interpret_timeout_s` (the resolver already has `resolve_model`, `resolve_max_tokens` and quick's time budget).
- Tests: `tests/test_research_resolve.py` adds the eleven tests (Kit-for-Kid repair with changed word and confidence,
  unusable reply keeping the question as heard, confidence clamp/NaN/bool/missing, dropped malformed changed pair,
  resolver prompt with the cast, real unknown name left alone not announced, failed resolver keeping the question
  and saying so, low-confidence note telling the writer what it understood and never to ask, confident repair with
  no note, repaired cast-naming question about the screen, cast word whole-word match) and keeps the prompt test
  green. Contract: `ai/CONTRACT.md` resolver paragraph. Parity: server only (phone, TV and extension get the repaired
  question through the same research route). Not in this slice: word confidences from the recogniser.
## 2026-12-29 (UTB-3291: no gateway product name in docs, READMEs, DEVLOG and fixtures, step 4 of 6)

- Wording only: `docs/server.md`, `docs/policy.md`, `ai-backend/README.md`, `DEVLOG-utubot.md`,
  `ai-backend/DEVLOG.md` and the two cut fixtures say "the gateway"; the engine header in `docs/server.md`
  is "the gateway's engine header (`--engine-header`, default `x-gateway-engine`)". The private tracker ids
  (in `docs/server.md`, `DEVLOG-utubot.md` and this log), the backup path and machine name in
  `CHOICE-2026-11-29.md` went with it; the alias, engines, dates and facts stayed.
  `cuts-scores-2026-11-20.json` changes only the `measured` text; every number stays.
- Verified: the product-name grep over docs, READMEs, DEVLOGs and fixtures is empty; the JSON loads;
  `uv run pytest -q tests/test_cutbench.py tests/test_config.py` (29 pass).
## 2026-12-29 (UTB-3286: the Research page in the web interface, slice 3 of UTB-683)

- Port of `conduktor/UTB-683` slice 3 (web only). `src/utubot/web/ui/js/pages/research.js` (new): `#/research` lists
  the sessions newest first, 20 a page (`PAGE`), with "Older sessions" sending `before=<next>` and a search box sending
  `q` (max 200 chars); `#/research/<id>` shows the session's entries in order (follow-ups indented under the question
  they follow), with the answer as the phone shows it (article for a document, blocks otherwise, spoilers hidden until
  tapped), the sources, the steps collapsed and the video link. "Copy as Markdown" and "Download .md" fetch the session
  `.md` route once and use its text; a refused clipboard falls back to the download and says so, a failed fetch shows
  its error in a toast and keeps the buttons usable, an unknown session and a failed list load show the shell's failure
  with Retry, and an empty search names the question searched for. Built only with `h()`.
- `main.js`: `import * as research` and the `research` route (icon `info`) after `later`, with a pinned nav-routes test
  so the new entry is the only change. `app.css`: the page's answer, sources, steps and spoiler styles.
- Tests: `tests/js/research.test.mjs` (session links, newest-first list, paging and search, empty-search text, entries
  in order with answer/About line/steps/video, follow-up indentation, Copy/Download route fetch, clipboard fallback,
  failed fetch keeps buttons usable, no markup from strings, spoiler stays hidden until tapped, unknown session and
  failed list reject to the shell failure) and `tests/test_webui.py` (nav routes pinned, page registered and calls the
  routes). Contract in `ai/CONTRACT.md` ("Research as Markdown"), docs in `docs/server.md` ("Research in the web
  interface").
- Assumption: the About line uses the phone helper on main (`aboutLine` now says "Context: ..."), so the page follows
  that wording rather than the branch's older "About: ...". Parity: web only; the phone page is the phone client, the
  TV has no research page, the extension row `phone-research` opens the phone page.

## 2026-12-29 (UTB-3351: cut model calls record feature, alias, tokens, time and cost)

- Cause: a cut task built directly (not through config validation) carried no `feature`, and
  `FeatureUsage.record` skips rows with no feature, so quick and watched cut calls left no
  `feature_calls` rows.
- `cuts.py`: `cuts_task` now pins the task to `feature="cuts"` (keeping the request alias override
  and fallback rules); both the quick engine and the watched editor use it. `watch/describe.py`
  pins the vision describe task to `feature="cuts_vision"`.
- Tests: `tests/test_feature.py` builds a quick and a watched cut with the mock model (and fake
  token usage), asserts one `feature_calls` row per model call with its feature, alias, tokens,
  elapsed time and priced cost; no call is recorded twice.
## 2026-12-29 (UTB-1094-3: the scene brief knows the cast and the episode synopsis)

- Slice 3 of UTB-1094 (the misheard-word question repair): the scene brief now names the cast and the episode on screen.
  `ResearchService` takes `episodes` (app.py passes `svc.film_episodes`); `_catalogue_of(state)` reads only the cached
  episode list (`FilmEpisodes.list_of`) when the screen is `film` and the film id/source key is a series IMDb id
  (`imdb:tt\d{5,10}` via `_title_id`), never a network call, and `_cast_of(state)` returns its cast or `[]`.
- `_scene` adds "Cast and characters of this title: <names>" (`cast_line`, `scene_cast_max` 20; 0 leaves it out) and,
  outside watch-along (`no_future`), "Episode synopsis (may reveal later events; `SPOILER_BLOCK_NOTE`):" with
  `synopsis_of` (`scene_synopsis_max_chars` 600) for the season and episode in `state["film"]`. `SCENE_SYSTEM` gets
  `SCENE_CAST_RULE`: use the cast names for who is who, never a character from another title, and write nothing from the
  synopsis that happens after the position unless the question asks about the future. Watch-along keeps the cast and
  leaves the synopsis out; no cached list or a non-series screen leaves the brief as before; a failed scene call keeps
  `SCENE_FAILED_STEP` and the synopsis never enters a step line.
- Config: `ResearchConfig.scene_cast_max` and `scene_synopsis_max_chars`, with their commented keys in
  `config.example.toml` and entries in `ai/settings/server_schema.json`. `ai/CONTRACT.md` ("Scene brief") records the
  cast, synopsis, spoiler guard and watch-along.
- Tests: `tests/test_research_scene.py` adds the eight tests (cast and synopsis in the scene prompt, cast max zero,
  cast cut to the limit, pure `synopsis_of`, watch-along, series with no cached list, non-series title, and a synopsis
  event after the position kept out of the answer's text blocks through the existing spoiler leak check).
- Parity: server only (the brief is part of the research answer shown by the phone page, TV and web page); Firefox
  extension not applicable. Not in this slice: cast-aware question repair (slice 4) and recogniser context (slice 5).
## 2026-12-29 (UTB-499-2: the Services page, one admin page over the health list)

- Slice 2 of UTB-499: the owner asked to see every service the server depends on with its health. Slice 1 (UTB-3054) built
  `GET /v1/admin/services`; this one draws it for the admin.
- `src/utubot/web/ui/js/pages/services.js` (new): `render(view)` reads the snapshot once and draws a "Checked <fmtAgo>" line,
  a Refresh button (`?refresh=true`, then a redraw) and one `card` per group in the order models, speech, research, films,
  youtube. A row is the label, the `host` in a muted `mono` small, an `up`/`down` pill (`ok`/`bad`) and the `detail` with the
  latency ("42 ms") muted. Built with `h()` only; an empty group is not drawn and an empty list shows the empty text.
- `main.js`: `import * as services` and the `services` route (`adminOnly`, icon `admin`) after `admin`; `more.js`: the
  description of the page under More.
- Tests: `tests/js/services.test.mjs` (one card per group and their titles, the row's label/host/detail/latency, the ok and
  bad pills, the checked line, Refresh asking `refresh=true` and redrawing, the empty list, an unnamed group keeping its own
  title) and `tests/test_webui.py::test_the_web_ui_has_the_services_page`.
- `docs/server.md`: the `[services]` paragraph names the page.
- Assumption: a group the page does not name (today `app`, the forge) keeps its own capitalised name as the card title, so a
  dependency is never dropped for want of a title.
## 2026-12-29 (UTB-3206: cut evaluation step 1, the score arithmetic)

- Slice 1 of the cut evaluation epic (UTB-500, `ai/CUT_EVAL_PLAN.md` E1): the pure score functions in
  new `src/utubot/cuteval/score.py` (`Scene`, `merge_spans`, `overlap_ms`, `removed_share`,
  `recall_weighted`, `worst_leak`, `precision`, `collateral_s_per_hour`, `boundary_errors`,
  `boundary_summary`, `score_cut`), all times in milliseconds, no model, no I/O, no imports from
  `cuts.py` or `cutbench.py`. Zero-length scenes are skipped; scenes of one category are scored
  together and the caller filters by category and minimum intensity before the call.
- `config.py` gains `CutEvalConfig` (`intensity_weights` [1, 2, 4] with a length validator,
  `caught_frac` 0.8, `boundary_ok_s` 2.0, `pad_s` 2.0) and `Config.cut_eval`; `config.example.toml`
  carries the same defaults under `[cut_eval]`.
- Tests: fourteen new in `tests/test_cuteval_score.py` with hand-built cases and the expected numbers
  written out; the example block matches the defaults. Not in this slice: 500-2 tables and rubric
  (`eval_items`, `content_labels`, `label_sessions`), 500-3 label page and routes (`edges_in_speech`,
  `style`), 500-4 variants and runner, 500-5 report, 500-6 silver labels and judge.
## 2026-12-29 (UTB-3214: the admin LLM routing page, UTB-1099 slice 5)

- Port of slice 5 of `conduktor/UTB-1099` (re-applied on current main). `app.py`: `GET /v1/admin/llm-routes` (`Depends(admin_user)`) before the ledger route returns `{"window_hours": 24, "routes": [...]}` — every configured `[llm.tasks.<name>]` sorted by name with `alias`, `fallback`, `priority`, `cloud_ok`, `personal`, `timeout_s`, `max_prompt_tokens` and the `RouteUsage.table` row (calls, errors, fallbacks, p50_ms, p90_ms, ttft_p50_ms, prompt_tokens, completion_tokens, aliases); zeros/nulls for a route with no calls; no key, base URL, prompt or answer.
- `web/ui/js/pages/llmroutes.js` (new): the table and flags, dashes for null times, `failure(err, load)` with a retry on a failed request, and the empty line "No [llm.tasks.<name>] route is configured." with a docs link. The table sits in `.table-wrap` (new rule in `app.css`, `overflow-x: auto`) so it scrolls on phone width instead of widening the page. `admin.js`: the "LLM routing" card after "Feature models" and the `llm-routes` branch in `render` (re-applied by name; the card text had moved since the branch).
- Tests: `tests/test_llm_routes.py` gains the endpoint tests (the branch's 200/alias/priority/calls=0/no-secret test, 401 anonymous + 403 ordinary user, and sorted fields with a recorded call and no base URL); `tests/js/llmroutes.test.mjs` (new) renders a row with calls, dashes for null times, the empty line with docs link, and the failure box with a retry. `tests/test_webui.py` route enumeration stays green.
- `ai/CONTRACT.md` ("LLM routes") records the endpoint and page (web admin only; the phone, TV and extension do not call it).
- Screenshots: `docs/screenshots/webui/llm-routes-desktop.png`, `llm-routes-phone.png`, `llm-routes-admin-card.png` from the demo server with six routes and recorded calls; phone width verified no page sideways scroll and the table wrapper scrolls.

## 2026-12-29 (UTB-3218: prime engine claim, step 1: the claim client, wire contract only)

- `config.py` and `config.example.toml`: `EngineClaimConfig` with the contract's nine keys (`url`, `token_env`, `engine`
  required; `ttl_s` 1800, `renew_every_s` 300, `renew_retry_s` 20, `claim_wait_max_s` 900, `release_idle_s` 60,
  `claim_retry_max` 1, all positive integers) and `Config.engine_claim: EngineClaimConfig | None = None`; the commented
  `[engine_claim]` example block.
- `engine_claim.py` (new): `Claim.parse` (aware UTC datetimes, optional `waiting_for`/`link`/`reason`, `ClaimError("bad
  answer")` on a missing field), `ClaimRefused` (`reason`, `holder_kind`), `ClaimLost` (`reason`), the nine contract
  sentences with `sentence(reason, holder_kind)` and the owner-specific `held` text, and `EngineClaimClient` (`ask`,
  `lookup`, `get`, `renew`, `release`; token from `os.environ[cfg.token_env]` per call, one `httpx.AsyncClient` per call,
  bearer and JSON headers, transport errors as `ClaimRefused("engine_down")`, release errors swallowed and logged without
  the url).
- `tests/mock_claims.py` (new): `MockClaimService` with one open claim, the five contract endpoints, `refuse_with` for a
  forced 409 and `expire()` for the service's clock.
- Tests: nine new in `tests/test_engine_claim.py` (request body and bearer header; forced held owner 409; every reason's
  sentence; renewal and expiry loss; double release and lookup of another ref; transport error without the url; required
  `url`; default `Config().engine_claim is None`; missing field in `Claim.parse`).
- `docs/server.md`: the `[engine_claim]` paragraph (keys; the route `claimed` is off without it). `tests/test_rd_proxy_audit.py`
  classifies the five client calls as not Real-Debrid. No module imports the client yet. Not in this slice: 509-2 the `ClaimHolder` with the renewal timer, shared claims and idle release, restart
  lookup; 509-3 use in the watched build for prime users, the job report `claim` stage, the Quick offer and contract docs.
## 2026-12-29 (UTB-654-2: an admin MCP endpoint over the server settings registry)

- The owner asked (UTB-654) for the suite to expose an MCP server so agents can change all configuration out of band,
  exposed gradually, minimum surface first. This is the first slice: a stateless JSON-RPC 2.0 route `POST /mcp` over the
  `[research]` registry `server_settings.py` already serves at `/v1/admin/server-settings`. Not the MCP SDK's own ASGI
  app: the SDK app brings its own session manager, lifespan and auth hook, and the existing admin token check and audit
  token id are reused. A client that speaks Streamable HTTP can talk to a server that answers every POST with one JSON body.
- `mcp_server.py` (new): `install_mcp_routes(app, d)`; `initialize`, `notifications/initialized` (202, empty), `ping`,
  `tools/list` and `tools/call`; `GET`/`DELETE` answer 405 (no server-initiated stream, no session); invalid JSON is
  400 with -32700, a batch -32600, an unknown method -32601. The admin token check runs first (an anonymous caller is
  401 whatever the flag says, as `tests/test_webui.py` requires of every data route), then the flag: while off every
  method of an authenticated caller answers 404. Two tools: `server_settings_list` (the document) and
  `server_settings_set` (`changes`: key to value or null; the same validation, one transaction and audit as the PUT
  route; the audit token id is the caller's). A refused change is `isError: true` with the message, never a JSON-RPC
  error. Secrets are never returned (the document omits them).
- `config.py` and `config.example.toml`: `[mcp]` (`enabled` false by default, `protocol_version` "2025-06-18",
  `server_name` "utubot"); `app.py` installs the route next to the watch-along ones.
- Tests: eleven new in `tests/test_mcp_server.py` (the flag off; admin only; initialize; the 202; the two tool names;
  the list and set round trips with the audit row; a bad value writes no row; -32601; the 400; the 405s).
- `ai/CONTRACT.md` gains "MCP endpoint (UTB-654-2)"; `docs/server.md` a short section. A subset of
  `ai/MCP_CONFIG_PLAN.md`; the per-user and device tools, dry run, undo, pairing and the assistant are later slices.
  Parity: backend only, no client uses the endpoint yet.
## 2026-12-29 (UTB-3148: every routed model call leaves one measurement row, kept a week)

- Port of slice 4 of `conduktor/UTB-1099` (re-applied on current main). New `src/utubot/llm_routes.py`: `RouteUsage`
  records one row per routed call attempt in `llm_route_calls` (table + `(route, ts)` index in `db.py`, additive
  `CREATE TABLE IF NOT EXISTS` next to `feature_calls`) and serves `table(routes)` for the last 24 h (p50/p90 of
  `total_ms` of successful calls, p50 of `ttft_ms`, token sums, per-alias success counts, fallbacks, errors; zeros for
  a route with no calls, `median_p90` from `feature.py`). Only numbers and the alias string are stored.
- Two additions over the branch: a failed insert is caught, logged at warning with the route name and never raised
  (a full disk or a locked database cannot fail a model call), and a sweep throttled to `SWEEP_INTERVAL_S` drops rows
  older than `ROUTE_KEEP_DAYS` (7) from `record`, so the table stays bounded (the branch never deleted).
- `llm.py`: `self.routes = RouteUsage(db)`; `_record_route` hooks in `complete` (each failed alias attempt as
  `ok=0` with that alias; the success with the answering alias, `fallback_used = idx > 0`, tokens, `total_ms`,
  `queue_ms`) and in `stream_complete` (slot-wait timeout as `ok=0` with the wait in `total_ms`; success with
  `ttft_ms`). `_call` stores the slot wait on `resp.extensions["queue_ms"]`. A refused prompt and an empty chain
  raise before the loop and record nothing.
- Tests: eleven new in `tests/test_llm_routes.py` (row contents; fallback; failure counts as error; unrouted, refused
  prompt and empty chain write no row; a raising `Database` does not fail the call; old rows swept and throttled by
  `SWEEP_INTERVAL_S` with a fake monotonic clock; the table's zeros and its one-day window; the stream row's first
  token). `tests/test_db_migrations.py` unchanged and green. `ai/CONTRACT.md`, "LLM routes": the recorded columns.
- Not in this slice: the admin endpoint and page (slice 5). Parity: backend only, clients not applicable.
- Review r0 (fix round r1): the three gaps that broke "every routed attempt leaves one row" are closed. A streamed
  call that fails after the send (429/500 answer, deadline mid-stream, dropped connection) records `ok=0` with the
  `ttft_ms` reached and the slot wait (`finally` in `stream_complete`, `streamed` flag); a 200 whose body cannot be
  parsed records `ok=0` with the counted tokens instead of vanishing before `_record_route` (`complete`); and
  `LLMError`/`LLMBusyError` now carry `queue_ms`, so failure rows keep the slot wait the attempt paid (the slot-wait
  timeout in `_call` carries the deadline-bound wait; the stream slot-wait row carries its wait in `queue_ms` too).
  A comment notes the failure row's `total_ms` is "time until failure" (earlier fallback attempts included). Three
  new tests: stream 500 leaves a row, malformed 200 leaves a row, a queued-then-failed call keeps its wait.
## 2026-12-29 (UTB-3169: no gateway product name in the bench script, web UI, config example and a Java comment, step 2 of 6)

- `scripts/cut_bench.py`: `ENGINE_HEADER` defaults to `x-gateway-engine`; new `--engine-header NAME` passes the
  gateway's header name down to the model call (same shape as `--local-engine`); the docstring and help text say
  "the gateway's engine header" and note a gateway may use another name.
- `tests/test_cutbench.py`: the fake response sends `X-Gateway-Engine`; `_bench_client` takes the header name;
  one new test passes a custom name through `engine_header`.
- `config.example.toml`: "the gateway" in the `context_windows` comment and the two `[speech]` comments. The web UI
  and the Java comment were reached in earlier steps (admin.js/settings.js already say "gateway alias"/"the gateway";
  `UtubotClient.java` line ~1001: "session affinity at the gateway").
- Verified: `uv run pytest -q tests/test_cutbench.py tests/test_webui.py` (48 pass),
  `node --test tests/js/settings.test.mjs` (35 pass), `uv run ruff check`, `uv run ruff format --check`;
  the product-name grep over `ai-backend/scripts`, `ai-backend/tests/test_cutbench.py`,
  `ai-backend/src/utubot/web`, `ai-backend/config.example.toml` and `common` is empty. The owner's bench
  command now needs the gateway's engine header name (`--engine-header`) on the command line; it is not
  stored in the repo.
## 2026-12-29 (UTB-1094-2: the kept episode list of a series also keeps its cast)

- Port of `conduktor/UTB-1094` (PR 655), slice 2 of UTB-1094. The catalogue item the server already fetches for the
  episode list (`[films] meta_url`) carries the cast; today it is thrown away. Slice 4 (misheard-word repair) and slice 5
  (priming the recogniser) need the names of the cast of the series on screen.
- `db.py`: `FILM_EPISODE_LIST_COLUMNS = {"cast_json": "TEXT NOT NULL DEFAULT ''"}` and its `_add_missing_columns` call;
  additive, an old row reads as no cast.
- `film_episodes.py`: `MAX_CAST = 30`; `_cast_json(meta)` reads `meta["cast"]` (a list of names or of objects with `name`
  and optional `character`), applies `clean_name`, writes `"Name (Character)"` when the character is named, drops duplicates,
  caps at `MAX_CAST`, stores as a JSON list; `_cast_names(raw)` reads it back (corrupt JSON gives `[]`). `_fetch` now returns
  the whole `meta` dict (`{}` when the answer has none); `refresh` passes `meta.get("videos")` to `_episode_rows` and stores
  `cast_json`; `list_of` adds `"cast": [...]`. A failed refresh keeps the old list and old cast.
- `filmroutes.py`: the route docstring names `cast` in the reply.
- Tests: four new in `tests/test_film_episodes.py` (the cast is kept with the list; duplicates and empty names are dropped
  and the cap holds; a malformed cast gives `[]`; an old row without the column reads as no cast; a corrupt `cast_json`
  reads as no cast). The `Meta` test helper gained a `cast` argument.
- `ai/CONTRACT.md`, "Episode lists on the server": the reply gains `"cast"` (list of text); the table note names `cast_json`;
  a new paragraph describes where the cast comes from and how it is kept.
## 2026-12-29 (UTB-3149: the list of research sessions can be searched by the words of a question)

- Port of `conduktor/UTB-683` (PR 496), slice 2 of UTB-683. The owner asked for research entries to be reachable from the web
  interface; a list that grows with every question needs a search box, so the page can find an old question by a word of it.
- `research_sessions.py`: `page` and `listing` gain `query: str | None = None`; when present, the SQL adds an `EXISTS` clause
  over `research_tasks.question` with a case-insensitive `LIKE`, escaping `\`, `%` and `_` so a search for `50%` matches only a
  question containing `50%`. A blank or whitespace-only query means no filter. Ordering and the `before` cursor are unchanged.
- `research_routes.py`: `SEARCH_MAX_CHARS = 200`; `GET /v1/me/research/sessions` gains `q: str | None = Query(None, max_length=SEARCH_MAX_CHARS)`,
  passed to `page`. A `q` over the limit is a 400 from the app's validation handler.
- Tests: nine new in `tests/test_research_sessions_search.py` (a search returns only matching sessions; wildcards are literal;
  search is case-insensitive; blank means no filter; pagination works with search; anonymous requests are rejected; too-long query
  is 400; ordering is preserved; underscore is literal).
- `ai/CONTRACT.md`, "Phone research": the sessions endpoint documents the `q` parameter.
- Review r1 fixes: the search term is stripped before the pattern is built (`" bridge "` now matches like `"bridge"`, as the
  ported original did); a padded-query test added, and the user-scoping test now inserts a partner session the owner must not see;
  the contract line says letters fold case for ASCII only and whitespace is ignored.

## 2026-12-29 (UTB-738: a film is heard from the subtitle lines the TV sends)

- Watch-along followed a film but stayed quiet: `segments()` read only the transcript cache and the pieces store, and for a film
  nothing is stored unless a director's cut was built or the TV uploaded its own track. The TV already sends the lines around the
  playhead in every screen state (`film.subtitles_near`), which `research._subtitles_near` reads for questions and watch-along did not.
- `watchalong/session.py`: `_tv_lines` (time to text, reset with the subject) is filled by `_take_tv_lines()` on every tick before
  `_feed_captions()`, from the TV's latest state and only for a film; a time already kept stays as it is and over `film_lines_max`
  lines the earliest go. `segments()` falls back to those lines when nothing is stored: a line runs to the next one or `film_line_s`,
  whichever is first. A cached transcript or stored parts still win, `_feed_captions` stores what is played as a `caption` note and
  `hear()` finds it through `ctx.heard_until`, so the remark placement and the status line work as before.
- `config.py` and `config.example.toml`: `[watchalong] film_line_s` (4.0) and `film_lines_max` (600).
- Tests: three new in `tests/test_wa_film.py` (a film is heard from the TV's lines and the view says `ready`; a film without them
  stays quiet with `no_transcript` and no remark; a stored transcript wins over the TV's lines).
- `ai/CONTRACT.md`, "Film context": the TV's lines are what a film is heard from when nothing is stored; a stretch the TV did not
  send is not heard, and with no subtitle track selected on the TV the old quiet note stays.
## 2026-12-29 (UTB-3103: the rebased "What's new" branch follows main's suite rule in one test)

- `tests/test_ci_changes.py`: `test_developer_scripts_do_not_start_an_app_release` no longer lists
  `scripts/happy_path/run.py` — main's #1080 SUITE rule makes it start the release that carries it, and the branch's
  older assertion failed on the rebased tree (the stuck PR #1073 rebase cycle). Main's own
  `test_a_repaired_suite_makes_the_release_that_carries_it` keeps the new behaviour; 47 pass.

## 2026-12-29 (UTB-731-1: the credited cast of a film or an episode, from TMDB)

- First slice of the "who is that actor on screen" plan (`/root/code/temp/plans/who-is-on-screen-plan.md`, v2): the
  frame beside the credited cast photos is the first useful result, and this is the cast half of it. Source only — no
  route, no answer block, no client shows it yet (the side-by-side card is UTB-731-3), so no wire change. The exact
  onset film frames are already on main (PR 484). Started from main; `origin/conduktor/UTB-737` (PR 524) and PR 719
  were read for the response parsing and not merged (737 is stale and deletes frame-cache code main still has).
- `castlist.py` (new): `TitleInfo`, `parse_title` (`Stargate SG-1 S01E19`, with or without a dash, is an episode;
  `Dune (2021)` and a plain title are films; a zero number, a mark with no show name, an empty text and one over 200
  characters are not parsed), `CastPerson`, `CastList` and `TmdbCast.resolve`. Episode: `/3/search/tv` then
  `/3/tv/{id}/season/{s}/episode/{e}/credits`, `cast` as main and `guest_stars` as guest, scope `episode`; film:
  `/3/search/movie` (with the year when the title carries one) then `/3/movie/{id}/credits`, scope `film`. Photos come
  from `/3/configuration` (read once per object) as `secure_base_url` + `w185` + `profile_path`, credited "Images:
  TMDB". Names and characters are plain text (no markup, no `<`). A non-200, an answer that is not JSON, an oversized
  body, a title the service does not know and an empty cast all answer None.
- The key: `[cast] tmdb_key_env` names the environment variable (`UTUBOT_TMDB_KEY` by default) and the key is read
  there when a cast is asked for. It rides in the query as `api_key` and is in no log line, no exception message and no
  value handed back (`CastRefused` carries one of four fixed lines); an empty variable costs no request at all. Every
  request goes through `urlguard.guarded_get` (one host, no redirects, `timeout_s`, the body read in chunks under
  `response_max_bytes`), and `tests/test_rd_proxy_audit.py` lists the new call as never Real-Debrid.
- `config.py`: `CastConfig` (`tmdb_key_env`, `timeout_s` 10, `people_max` 30, `response_max_bytes` 1 MiB) and
  `Config.cast`. A new section, so `ai/settings/server_schema.json` (which covers `[research]` only) is untouched.
- Nothing is cached and no face is compared: the Wikidata and Commons fallback and the cache are UTB-731-2, and a model
  never names a person from a face.
- Parity: server only, and no wire change — the parity row comes with the card (UTB-731-3).
- Tests: `tests/test_castlist.py` (new, 27) against `httpx.MockTransport` with invented JSON — a fake show, fake
  actors and a fake image host, no real data and no network: the title table; an episode gives main then guest people
  with photos and the credit; the episode path is built from the numbers and the key rides in the query; a film with
  its year; the image base is read once; no key (missing or blank) means zero requests; a 404, an empty cast, a
  non-JSON answer and an unknown title give None; the key is in no error text and no log line; people are cut at
  `people_max`; markup in a name is stripped. `tests/test_config.py` gains the example-documents-every-key check.
- Docs: `ai/CONTRACT.md` ("Cast list of a title"), `docs/server.md` (`[cast]`), `config.example.toml` (`[cast]`).

## 2026-12-29 (UTB-3052: a voice recording can carry a context the recogniser is biased toward)

- Port of `conduktor/UTB-1094` (PR 655), slice 1 of UTB-1094. The owner asked "Is KID a spy?" in Stargate SG-1; the
  recogniser heard "Kit" and the whole answer failed. The first defence is to tell the recogniser what to expect: names
  from the title on screen. This slice only lets a caller pass such a context; which context it is (the screen, the cast)
  comes in slice 5, and the question repair that fixes what still goes wrong is slice 4.
- `speech.py`: `PROMPT_MAX_CHARS = 600`; `transcribe_detected` gains `prompt: str | None = None`, stripped and cut to
  the limit, sent as the OpenAI-style `prompt` form field on every chunk of a long recording; empty or missing means no
  field (the old request exactly). `_transcribe_piece` gained the same argument. When the recogniser refuses a request
  that carried a prompt (`400` or `422`) the piece is asked once more without it, logged once; a refusal of the prompt
  itself never turns into a failed question. The prompt text is never logged (it holds what the viewer is watching).
- `app.py`: the speech route reads an optional `context` form field (`max_fields` 4 to 5); a non-blank string is passed
  as `prompt`, anything else (a file part, blank) is ignored. The prompt never changes the language hint, the model alias
  or the cut into chunks.
- Parity: server only. The phone page and the native phone voice path send no `context` yet; the Firefox extension does
  not record voice. Slice 5 makes the server fill it from the TV's screen when the client sends none.
- Tests: seven new in `tests/test_speech.py` (the context rides as the prompt; no context means no prompt; the prompt is
  cut to 600; blank sends nothing; every chunk of a long recording carries it; a recogniser that refuses the prompt is
  asked once more without it and the text comes back with two requests only; the prompt text is not logged). Existing
  speech tests unchanged. `ai/CONTRACT.md` gains the `context` field of `POST /v1/speech`.
## 2026-12-29 (UTB-3049: no gateway product name in the backend source, step 1 of 6)

- Wording only, no behaviour change: the product name is gone from `speech.py`, `config.py`, `app.py`, `feature.py`,
  `settings.py`, `userproviders.py`, `tests/test_speech.py` and the two admin/settings JS pages ("the gateway",
  "gateway alias"); the private tracker ids and the gateway's issue references went with it, the facts stayed.
  Three test function names in `test_speech.py` follow the wording; the engine header in `test_cutbench.py`
  is a wire value and belongs to step 2. The product-name grep over `src` and `tests/test_speech.py` is empty.
- Verified: `uv run pytest -q tests/test_speech.py tests/test_settings.py tests/test_config.py tests/test_feature.py
  tests/test_userproviders.py` (136 pass), `tests/test_webui.py` (22 pass), `uv run ruff check`,
  `uv run ruff format --check`.
## 2026-12-29 (UTB-3075: "challenge this video" picks the checkable claims of a video)

- First slice of UTB-1033 (row E1 of `research-agent-tools-plan.part4.review.md`): `src/utubot/challenge.py` (new) holds
  `Claim`, `ClaimSet` and `extract_claims(llm, cfg, *, transcript, title, channel, statement=None, priority)`. One
  `chat_json` call on `[llm.analysis]` with `CLAIMS_SYSTEM` and the title, channel, statement (or `none`) and the
  transcript; no search, no verdict, no route yet.
- Code keeps only what it can check, never the model's word: a claim survives only as `kind: "fact"` with text and two
  non-empty queries; `ts` is read from `mm:ss`/`h:mm:ss` (anything else is `None`); the quote survives only when its
  lower-cased, whitespace-collapsed text is in the transcript, and an invented quote takes its `ts` with it, so no claim
  without a line of the video reaches a verdict. At most `[research] challenge_max_claims` claims are kept in model
  order, ids are 1..n after filtering, and `left_out` counts what the cap cut. A reply that is not an object with a
  `claims` list raises `ValueError("claims output is not valid")`. `video_silent` is true only with a statement the
  model says the video never mentions.
- `[research] challenge_max_claims` (6) in `src/utubot/config.py`, `config.example.toml` and
  `ai/settings/server_schema.json` (the schema owes one entry per `[research]` field, `tests/test_server_settings.py`).
- Tests: `tests/test_challenge_claims.py` with a scripted `FakeLLM` — opinions and predictions dropped, an invented
  quote cleared with its time, the cap held and `left_out` counted, a statement that differs from the title driving the
  prompt, a statement the video never mentions giving `video_silent` (and `False` without a statement), a bad reply
  raising. No model and no YouTube.
- Extension side: a parity note in `ai/BROWSER_EXTENSION_PLAN.md` (3a) — no route and no client surface in this slice;
  the challenge row lands with E10.
- Assumption: the plan review names the module `challenge_claims.py` and a `[challenge]` section; the checkpoint asks for
  `challenge.py` and one tunable in `[research]`, so the checkpoint wins and the later rows (E2 to E6) keep their own
  names.
## 2026-12-29 (UTB-3054: every external dependency with its health, one admin route)

- `src/utubot/services.py` (new): `targets(cfg)` lists every dependency the config names as `{id, group, label, url}` —
  `llm:<name>` (its `/models`), `asr:<name>` (an openai-kind engine's origin), `research:search|browser|gateway|tts`,
  `films:subtitles:<n>` and `films:meta` — skipping an empty url. `ServicesStatus(cfg, gate, transport, clock)` probes them
  all at once (`asyncio.gather`, one `httpx.AsyncClient`, no auth header, no redirect) and caches the snapshot for
  `[services] cache_ttl_s`: an answer below 500 is `up`, a 5xx, a timeout or a refusal is `down`, `detail` is `HTTP <code>`,
  `timed out`, `refused` or `error`. `host` is `hostname[:port]` only, so a key, a path or a query never leaves; the
  `youtube` entry reads the circuit breaker and is never probed.
- `[services] timeout_s` (3) and `cache_ttl_s` (30) in `src/utubot/config.py` and `config.example.toml`; `Config.services`
  next to `usage`.
- `src/utubot/app.py`: `Services.services`, built next to `updates`, and `GET /v1/admin/services[?refresh=true]` after
  `admin_status` (admin only).
- Tests: `tests/test_services.py` — the target list of a default `Config()`, the up/down/timeout marks, the no-key-no-url
  rule, the cache and `refresh`, the example block against the defaults, and the route (200 for an admin with a `youtube`
  entry, 403 for an ordinary user). `tests/test_webui.py` lists the route among the admin-only ones;
  `tests/test_rd_proxy_audit.py` classes the probe as never carrying a Real-Debrid address.
- Docs: `ai/CONTRACT.md` ("Status and updates") and `docs/server.md` (the `[services]` keys) state the route, the entry
  fields and that the probes send no credentials.
- Assumption: a 5xx keeps its measured `latency_ms` (the plan nulls it only for `youtube` and for a probe that got no
  answer); slice 2 (`UTB-499-2`) is the web page, this is the route alone.

## 2026-12-29 (UTB-3027: the MCP configuration plan reaches main)

- `ai/MCP_CONFIG_PLAN.md` is on main now, copied from the unmerged `conduktor/UTB-680` branch (only this file).
  `server_settings.py`'s docstring and `ai/CONTRACT.md` already cite it, so the name resolves. No contract change.
- A "Status (23 Dec 2026)" block sits under the title: slice 1 is built only for `[research]` (UTB-1081,
  `server_settings.py`, admin routes `/v1/admin/server-settings`); the MCP endpoint is UTB-654 slice 2 (`POST /mcp`,
  admin tools over that registry); the per-user and device tools (phase 1) and the app appliers (phase 3) are not
  built; the in-app assistant (phase 4) is not built; the rows of section 1 marked "No MCP code" are out of date
  (`mcp` 2.3 is now a dependency).
## 2026-12-29 (UTB-3026: the server takes "this video has no caption track" from the TV, port of UTB-705-1)

- Server half of watch-along task 9 (`ai/WATCH_ALONG_REVIEW.md`, option A): `POST /v1/videos/{id}/captions/client` takes
  `{"tracks":[],"none":true}`, the player's word that the video lists no caption track. `ClientCaptions.none` and the `none` branch
  of `store_upload`; `TranscriptService.client_no_captions` writes the `no_captions` memory a fetch that found nothing leaves
  (expires after `[transcripts] no_captions_ttl_s`), keeps a stored copy (`kept_existing`) and returns `NO_CAPTIONS_REPORTED`.
- The addition the ported branch could not have (`wait_for_client_captions` landed on main later): after the write the arrival
  event of the video is set, so every waiter (watch-along's resolver, the cut build) goes on at once to its next source instead
  of sitting out `client_captions_wait_s` (120 s) — speech to text starts within seconds.
- Not proof, and it stays that way: the mark is the household's own client speaking, it expires like a fetch's answer, a later real
  upload clears it, and a wrong word only holds the server's own caption fetch off for at most the TTL (an `asr` transcript is
  made meanwhile). `ai/CONTRACT.md`: the "No track" paragraph of `captions/client` and the parity line.
- Tests: `tests/test_client_captions.py` — the report marks the video, no YouTube call follows, an empty list without `none` is
  still `400`, a stored copy is kept, a later upload clears the mark, the report wakes a waiter at once, `none` next to tracks is
  an ordinary upload. TV side is UTB-705-2; the extension stays "TV only for now".
- Verified: `uv run pytest -q` over the caption and transcript test files (224 pass), `uv run ruff check`,
  `uv run ruff format --check`. No test contacts YouTube.
## 2026-12-29 (UTB-3051: a routed model call keeps to its route, UTB-1099 slice 2)

- Port of `conduktor/UTB-1099` (`llm.py` hunks for `route_priority`, `_private`, `_check_prompt`, `_route_deadline` and `PROMPT_CHARS_PER_TOKEN`). The card's pre-check ("unchanged on main since `c1368e2e`") did not hold: four commits (UTB-2344, UTB-2413, UTB-2543, UTB-2936 — the own-upstream work) touched `llm.py` and `mock_openai.py` since, so the hunks were re-applied by name on the moved code instead of applying cleanly.
- `src/utubot/llm.py`: `PROMPT_CHARS_PER_TOKEN = 4` (the same chars-per-token estimate as the cut engine's `[cuts].chars_per_token`, but fixed — a route cap needs one number for every call site). `route_priority(task, priority)`: no route or an unknown route keeps the caller's priority; an `interactive` route promotes to `INTERACTIVE`; a `background` route keeps the caller's priority unchanged (deviation from the branch, on purpose: the branch demoted an interactive caller to background, but the cut engine passes `INTERACTIVE` when nobody paused it and the viewer is waiting, so a route may promote but never demote). `_private(task, chain)`: for a `personal` or not-`cloud_ok` route every `is_cloud` target is dropped from the chain (a per-request `model=` can name one even though the config was valid); an empty chain makes `complete` and `stream_complete` raise `LLMError("no alias this route may use: <route>")` before any send. `_check_prompt(task, messages)`: a route with `max_prompt_tokens` is refused before any send when text characters (string `content`, or the `text` of each `{"type": "text"}` part; image parts do not count) floor-divided by `PROMPT_CHARS_PER_TOKEN` exceed the cap — an `LLMError` naming the route, the estimate and the limit, no fallback or retry (the same prompt on another alias is the same size). `_route_deadline(task, deadline_s)`: the caller's `deadline_s`, else the route's `timeout_s`, else null (the priority default). Wired into `complete` and `stream_complete` (check prompt, priority for the limiter and record, deadline) and into `chat_json`'s own deadline computation, so a JSON call on a route gets the route's deadline too. Unrouted calls (`task.route` null) take exactly the old path.
- `tests/mock_openai.py`: the optional async `hold` hook, awaited inside each request after the slot is taken (copied from the branch; no test uses it yet — slice 3's slot-pool tests will).
- Tests: `tests/test_llm_routes.py` appended (slice 2): priority promotion and no demotion (and an unknown route), the route timeout as default deadline, the caller deadline beating it, a route without a timeout keeping the priority default, a personal route dropping a cloud target named per request, a `cloud_ok` route keeping its cloud fallback, the empty chain refusing before any send (`mock_llm.calls == []`), the prompt cap (over refused before send, at the limit sent, no cap sends a large prompt, image parts do not count), `chat_json` not retrying a refused prompt (one attempt), the stream path refusing an oversized prompt, and an unrouted task untouched by all of it.
- Contract: `ai/CONTRACT.md` ("LLM routes" addendum) now states the runtime privacy filter and its empty-chain refusal, the priority rule (promote, never demote), the deadline precedence and the prompt cap with its fixed chars-per-token estimate; slice 1's "parsed but not yet read" line is gone.
- Verified: `uv sync --frozen --extra watched --extra research`, `uv run pytest -q tests/test_llm_routes.py tests/test_llm_tools.py tests/test_feature.py` (66 pass), plus `tests/test_backpressure.py tests/test_wa_stream.py tests/test_userproviders.py tests/test_cuts_api.py` (218 pass, the moved `llm.py` paths), `uv run ruff check`, `uv run ruff format --check`. No test contacts YouTube.
- Assumption: "the caller's priority, never lower" for a background route means the priority is returned unchanged (INTERACTIVE stays INTERACTIVE); `max(priority, BACKGROUND)` would have demoted an interactive caller, which the card's deviation note rules out.

## 2026-12-29 (UTB-3000: picture analysis follows the speed setting, port of UTB-714-3)

- Port of `conduktor/UTB-714` (PR 501), slice 3 of UTB-714. The slice had already landed on `main` with UTB-2504 (PR #995):
  `speed.frame_interval` in `WatchSession.frame_interval_s` (wired to `Auth.analysis_speed` through `WatchSettings.speed_of`),
  `speed.vision_model` in `ResearchService._vision` with both callers passing `speed.clean(user.policy.analysis_speed)`, and
  `[research] vision_fast_model` / `vision_accurate_model` (empty: `vision_model`). Checked hunk by hunk against the card; no
  code change was needed, the research hunk is already re-applied on the moved `_vision` (frame strip, `local_only`).
- What this adds, the parts of the card the landed change did not cover: `tests/test_analysis_speed.py`
  `test_the_scaled_interval_stays_inside_the_configured_range` (the clamp at `glance_frame_max_s` and `glance_frame_min_s`
  through the session, and a persona `frame_s` still winning), and `tests/test_research.py`
  `test_a_speed_without_its_own_alias_uses_the_configured_vision_model` (a server with no fast or accurate alias behaves as
  today at every speed, the `model=` the fake LLM saw). `ai/CONTRACT.md` gains the "Research" bullet of the addendum: the
  per-question cue still picks the mode, the speed only changes the alias, and a refused alias ends the step as any vision
  failure does with no second try.
- Verified: `uv run pytest -q tests/test_analysis_speed.py tests/test_research.py tests/test_research_vision_strip.py
  tests/test_wa_personas.py tests/test_wa_budget.py tests/test_config.py` (199 pass), `uv run ruff check`,
  `uv run ruff format --check`. No test contacts YouTube.
## 2026-12-29 (UTB-762-1: the `say` route, fixed phrases without a model)

- New `src/utubot/playback/phrases.py`: a pure table of fixed skip phrases in English, Turkish and Dutch. `fold()` casefolds, folds the
  accents with NFKD (and `ı` to `i`), drops punctuation and collapses spaces, so "Giriş atla" and "giris atla" are the same phrase;
  `parse()` answers a `Phrase(kind, seconds)` or None. Kinds are the resolver's (`scene`, `intro`, `recap`, `credits`, `sponsor`);
  "skip N seconds/minutes", "N saniye/dakika atla" and "sla N seconden/minuten over" give seconds, in the `[playback]
  seconds_per_minute` unit the caller passes; `0`, and a number over `[playback] say_skip_max_s` (new, 3600), is not a skip. No model
  anywhere in this module.
- New `POST /v1/me/playback/say`: the heard words in, one action out. The body takes `text`, `device`, `video_id`, `position_s`,
  `onset_ago_ms` and `onset_source` only (a URL and any other field are `400`, as in `parse_ask`, which now shares its field, video and
  device checks with the new `parse_say`, in the order `parse_ask` has always had). A number of seconds answers one `seek` with no
  resolver and no model call: `seconds_seek` lands at `position + seconds`, keeps `[playback] end_margin_s` before the end as the
  resolver does (the stored length of the video when the video is not the one on the TV) and says the video ends there when the end cut
  the skip short; the owner spoke the number, so it is never asked back. A kind runs the resolver as a `dry_run` resolve of that kind;
  anything else answers `200` with no action and `reason_code: "not_a_skip"`. The answer is the resolve body plus `"phrase"`, and the
  phrase stays in the history row of a `say` refused as `busy` too. The code after `parse_ask` moved into one local `answer()` (plus
  `finish()` for the body and the history row) that both routes call, so the 409s, the busy lock, the history and the payload stay one
  piece of code; the rate limit is still checked in each route, before the body is read.
- Not in this slice, as the plan says: audio input (the existing `POST /v1/speech`), the TV executor and undo, the mic button, films,
  "more" and "back". The TV applies the action itself; nothing is pushed to it.
- Docs: `ai/CONTRACT.md` ("Playback control") gains the `say` route, the `not_a_skip` reason and the `phrase` in the history args;
  `docs/server.md` gains a `say` paragraph; `config.example.toml` `[playback]` gains `say_skip_max_s`. Review round 1 adds to
  `ai/CONTRACT.md`: the confirmation rule is the resolver's and a number the owner spoke is never asked back, the `say` landing keeps
  `end_margin_s` and falls back to the stored length, `0` is not a skip, and "Clients" names the three routes;
  `ai/BROWSER_EXTENSION_PLAN.md` (section 3) gains the `playback-say` parity row.
- Tests: `tests/test_playback_phrases.py` (new) walks every phrase of every table, the numbers, the accents and case, a phrase inside a
  longer sentence and the cap; `tests/test_playback_routes.py` gains the `say` cases (seek to 220 from 100 of 600 with no model call,
  the end of the video, a kind reaching the resolver, not a skip, over the cap, no video, the refused fields, the token and the voice
  switch, the history rows, the rate limit). Round 1 adds: the landing at 595 of 600 with the end said, the stored length when the video
  is not on the TV, no confirmation question on a long spoken skip, the config minute unit, `skip 0 seconds`, the phrase in a `busy` row
  and the device checked before the kind on `resolve`.
## 2026-12-29 (UTB-998: the answer page reads the follow-up questions before the Sources)

- Owner report 6 Dec: on the answer page the "follow-up questions" section came after the Sources. The reading order is now
  answer, gallery, held cards, follow-up box, then the Sources last. `article.js` gains `answerPageSections`, the page's child
  list in reading order (missing parts are null); `main.js` `renderDocument` builds the page from it and moves
  `renderSources(links)` out of `body` into its own `sources` slot. The non-document branch keeps its sources inside the blocks.
  The citation chips still scroll to `#src-N` and open the `<details>` of the clicked source.
- Port of the ordering half of PR 597 (`conduktor/UTB-1001`, f30d05fa4) onto the current main; the task's signature also
  threads the `thread` section through, which `renderDocument` passes as before.
- Tests: new `tests/js/answer-order.test.mjs` (the order, nulls stay in place, the Sources keep their ids);
  `tests/js/phone-answer.test.mjs` passes unchanged. One sentence in `ai/CONTRACT.md`, "Phone research".
- Screenshots: `docs/screenshots/phone-answer/` (before and after, desktop 1440 and phone 390, the page served by
  `utubot serve` with the research view stubbed in `capture.cjs`, which also checks the child order).
## 2026-12-29 (UTB-683-1: research entries and sessions as Markdown)

- `research_markdown.py`: the renderers (`about_line`, `task_entry`, `entry_markdown`, `session_markdown`, the block
  renderers). A `spoiler` block is `**Spoiler:** <warning>` plus its text as a block quote; an unknown block type or a
  known type missing its field is skipped. No token, no frame bytes, no screen state beyond the About line.
- `research_routes.py`: `GET /v1/me/research/{id}.md` and `GET /v1/me/research/sessions/{id}.md`, registered before
  `/sessions` and `/{task_id}`, `text/markdown`, `Cache-Control: no-store`; non-digit, foreign and missing ids are `404`.
- `research_sessions.py`: `SessionStore.task_rows(user, session_id)`, the session row and its task rows oldest first.
- Tests: `test_research_markdown.py` (the About line, every block type incl. spoilers, the document, failed and
  unfinished entries, escaped link labels, session order and nesting, unknown blocks, the routes' auth and scoping).
  Contract in `ai/CONTRACT.md` ("Research as Markdown").

## 2026-12-28 (UTB-2936: upstream slot limit as a config setting)

- `LLMConfig` gains `upstream_max_concurrent` (default 2, ge=1) and `upstream_reserved_interactive` (default 1, ge=0);
  the own-upstream branch in `llm.py limiter()` now reads those fields instead of the hardcoded `(2, 1, 0)`.
- `config.example.toml` `[llm]` section gains both keys with a comment line each.
- Three new tests: slot pool follows config; defaults match the old hidden numbers; zero is refused at load.

## 2026-12-24 (UTB-1093-10: extension parity row for taste)

- Slice 10 of UTB-1093, the parity step. Added one row to `ai/BROWSER_EXTENSION_PLAN.md` (the feature-parity matrix, section 3):
  id `taste`, TV feature "Taste profile (UTB-1093)", contract `GET /v1/me/taste` and `PUT /v1/me/taste`, extension side planned
  (an options-page section "Taste" with the same four controls, built from the shared helpers in
  `ai-backend/src/utubot/web/ui/js/taste.js`; the extension reads the server only), Firefox for Android same.
- The row records that the taste page lives on the phone page and the web admin; the TV app has no taste page (typing-heavy and
  personal), so it only benefits through better answers. Flagged as a decision for the owner in the PR text, not in the plan.
- No code change: slice 7 already wrote the contract block (`ai/CONTRACT.md`, "Taste profile (addendum, 2026-12-24, UTB-1093-7)").

## 2026-12-28 (UTB-1093-9: the Taste view on the phone page)

- Port of `conduktor/UTB-1101` (slice 9 of UTB-1093). The branch built the view but never linked to it: the only way in was
  typing `#/t`. New `src/utubot/web/ui/js/phone/taste.js` draws the same cards as the web admin's Taste page with the phone's
  `h` and `mount`; `phone/logic.js` `parseRoute` knows `#/t` (`#/tx` stays home); `phone/main.js` keeps one `tasteRoot`, draws it
  in `drawStage` behind `!app.signedOut`, and the start screen links to it under the "Watch along" entry; `phone.css` gains the
  `.taste-*` rules.
- The page loads only `phone.css`, so the switch gets its own knob rules there (the web admin's live in `app.css`).
- Four changes from the branch: titles only, as slice 8 decided; a Back button at the top (the branch's view had no way back but
  the browser's); a save the server refuses shows the reason on the page and keeps the typed ids, and the switch goes back to
  where it was (the branch let the error escape and its message was wiped by the redraw that followed); the Back bar does not
  stick over the "Now on TV" strip the way the document's does.
- Failure paths stay on the page: a load that fails shows one error line and the Back button, a 401 falls back to the sign-in
  state through `onExpired`, and `#/t` while signed out shows the sign-in state and not an empty page. Nothing retries by itself.
- Not in this slice: channel exclusions (the server stores them, nothing uses them yet), the TV app and the extension (slice 10
  records both in the extension plan). Run 10 of the phone cleanup may move the start screen's entries; the link is one line.
- Tests: `tests/js/taste.test.mjs` (the phone route) and `tests/js/phone-taste.test.mjs` (the real page with a stubbed DOM and
  backend: the start screen link opens the view, the cards and the titles-only editor, the switch, a refused save, a load that
  fails, Back, and a signed-out session).
- Verified: `node --test tests/js/*.test.mjs` (356 pass) and the phone page at 412x915 from the demo server — the four pictures
  in `docs/screenshots/webui/taste-phone-*.png`, no console error and no sideways scroll at 360 px.
## 2026-12-28 (UTB-2917: `article` is a research mode the API accepts (UTB-1034, plan row D1, first half))

- `src/utubot/research.py`: `ARTICLE = "article"` joins the mode constants and `MODES`; the refusal text of an unknown mode
  is now "mode must be auto, quick, accurate or article". `detect_mode` and `resolve_mode` are unchanged: a named mode is
  kept as asked and `auto` never resolves to article. Only the pipeline's quick test (`row["mode"] == QUICK`) decides
  anything, so an article task runs the Accurate pipeline; the cache key holds the resolved mode, so an article never
  shares an answer with an Accurate one. A one-line comment beside `MODES` records that decision.
- No setting, no table column, no phone change: the phone pill still shows anything that is not quick as "Accurate"
  (the "Article" choice is plan row D7), and the article lane, the kept shelf and the voice cue are later slices of
  UTB-1034.
- Tests: `tests/test_article_mode.py` (new) — `article` is accepted, stored and echoed on the finished view; an article
  task makes the same model calls as an accurate one; an article does not read the cache of an accurate answer of the
  same words; `detect_mode("make an article of this", "auto")` is accurate; an unknown mode is still refused with the new
  text.
- Contract: `ai/CONTRACT.md` (`POST /v1/me/research` bullet: `mode` may also be `article`, kept as given, runs the
  Accurate pipeline today).
- Checks: `uv run pytest -q tests/test_article_mode.py tests/test_research.py` (133 passed), `uv run pytest -q tests/ -k
  research` (764 passed), `uv run ruff check`, `uv run ruff format --check`.

## 2026-12-28 (UTB-2905: the phone starts speaking the answer after the first sentence)

- Why (slice 2 of UTB-671, and UTB-2703 already put every sentence of the voice in a file of its own on main): the owner
  waited about 13 seconds before a 30 second spoken answer began, because the page waited for `speech` to be `ready` — the
  whole answer — and then played the one joined MP3. The server lists the sentences it has made on
  `GET /v1/me/research/{id}/speech/segments` since UTB-2703; nothing on the page read them.
- `src/utubot/web/ui/js/phone/segments.js` (new): the queue. `load(view)` takes the answer of the segments route, the next
  sentence starts when the one playing ends, and the sentence after it is fetched (`prefetch`, a plain `fetch` that fills
  the HTTP cache, since the route sends `max-age`) while it plays. `onStart` runs once at the first sentence and `onEnd`
  once after the last, after `stop()`, or after a failure the listener already heard; `onFail` runs instead of both when
  the first sentence cannot play. The shape is the one `origin/conduktor/UTB-671` had; here the first sentence counts as
  heard only once its `play()` resolves, so a `play()` that the first sentence refuses is a failure before the start and
  leaves the answer to the caller, and one after it has been heard ends the answer quietly.
- `src/utubot/web/ui/js/phone/main.js`: `speakAnswer` asks the segments route while `speech` is `pending` or `ready` and
  feeds the queue; a 404 (a server without the route) falls back to the joined file as before, and `SPEECH_POLLS` polls
  without a new sentence end the wait — the phone's own voice then, but only when nothing of the answer was heard. The
  shell's `playback.start`/`playback.end` come from the queue and `playback.track(audio, "answer")` is gone: the element's
  own `ended` between two sentences would otherwise tell the shell the answer is over and reopen the microphone. `spoke`
  and `recordSpoken` run at that first start, as with the joined file; the player says "Preparing the voice" until the
  first sentence plays and can be paused while the answer runs.
- Not in this slice: concurrent requests on the server, and the watch-along page player (it plays whole remarks).
- Tests: `tests/js/segments.test.mjs` (the queue: order, one start and one end, a sentence that is not there yet, `stop`,
  both failures, the prefetch once per sentence and never for one that is not ready) and
  `tests/js/phone-segments-flow.test.mjs` (the real page with a stubbed DOM, `fetch` and audio element: one shell start and
  one shell end for a segmented answer, the joined file on a 404, the phone's voice when the first sentence cannot play,
  and no second voice when one fails after the first was heard).
- Verified: `node --test tests/js/*.mjs` (363 pass), `uv run pytest -q tests/test_webui.py` (22 pass), `uv run ruff check`,
  `uv run ruff format --check`. The sound itself is checked on the phone with the next phone build.

## 2026-12-28 (UTB-2937: review r2 — a route cannot move a call to a cloud endpoint the privacy rule cannot see)

- Why: review r1 of PR #1033 found one medium hole in the route table this branch adds. `route_task` clears the base task's `provider`, so a bare route alias runs on `default_provider`; with `default_provider = "cloud"` and `cloud_aliases` left at its default `[]` (the shape `config.example.toml` does not discourage), a fixed task pinned to `local` moved to the cloud endpoint and `_routes_privacy` could not see it, because `is_cloud` only consults the owner-declared list. `personal = true` bought nothing while that list was empty.
- `src/utubot/security.py`: `is_local_host(host)` (and `PRIVATE_HOST_SUFFIXES`) — the host classification the module already half-owned (`is_loopback`) and `secretstore` kept for itself: loopback, `localhost`, a single-label name, a private suffix (`.local`, `.lan`, `.home`, `.internal`, `.ts.net`) or a loopback/link-local/private address; a public host, and an empty one, is not local. `src/utubot/secretstore.py` now uses it for the add-on URL rule instead of its own copy (same behaviour: `check_addon_url` never sees an empty host).
- `src/utubot/config.py`: the privacy rule has a second limb — a route that is `personal` or lacks `cloud_ok` may not name an alias whose resolved provider is off the owner's own network (`provider_is_local`, refused at load naming the route, the alias and the provider), so the rule no longer depends on `cloud_aliases` being complete; `cloud_ok = true` is the owner's explicit opt-in and a `personal` route stays local even with it. `LLMRoute.alias` is `min_length=1` (an empty alias loaded and resolved to `[('default', '')]`), and the `priority` comment names the two queue classes it stands for. A prefix that is not a configured provider stays part of the model name (r0), so a typo'd provider still fails at the call, not at load — now stated in the contract.
- `ai/CONTRACT.md` ("LLM routes"), `docs/server.md`, `ai-backend/README.md`, `config.example.toml`: the rule's two limbs, what counts as the owner's own network, the `alias`/`timeout_s`/`max_prompt_tokens` bounds, that `priority` is `llm.INTERACTIVE`/`llm.BACKGROUND` and not a third naming, that a route alias also outranks `[models] default_summary_model`, and that `[cuts].choosable_models` is a separate list nothing ties to `cloud_aliases`.
- `ai-backend/DEVLOG.md`: the 2026-12-26 slice-1 entry moves up beside the two entries about the same table (it was appended at the bottom of the file by the branch's first commit) and its stale claims (`ROUTE_PRIORITIES`, "the three privacy refusals", the unknown-provider refusals) are corrected; the missing blank line before the UTB-2898 heading is added. `temp/pr-body-r1.md` is untracked (`temp/` is gitignored).
- Tests: `tests/test_llm_routes.py` — the measured hole (cloud `default_provider`, empty `cloud_aliases`, bare alias, fixed task pinned local) is refused and loads with `cloud_ok = true`; a `personal` route is refused on a cloud provider even with `cloud_ok`; a cloud fallback is refused; private/localhost providers are allowed; an empty alias, a bad `priority`, `timeout_s = 0` and `max_prompt_tokens = 0` are refused; `priority` is pinned to the names `captions.events.PRIORITY_NAMES` prints. `tests/test_tailscale.py` — `is_local_host`, beside `is_loopback`.
- Checks: `uv run pytest -q` (5006 passed; the run predates moving `test_is_local_host` from `tests/test_security.py` to `tests/test_tailscale.py`, which the gate's `backend-tests` step then re-ran), `uv run ruff check`, `uv run ruff format --check` (445 files), and `sh scripts/check.sh --base origin/main` → `check: pass (2 heavy steps skipped)`; the two app steps need the Android SDK and this change is backend and docs only. The first full run stopped at `tests/test_status_version.py::test_status_version_matches_health` (the build-version load flake the UTB-2848 entry records, a file this change does not touch); it passed in isolation here and on origin/main's tree in the same venv, and the run above passed without it.

## 2026-12-28 (UTB-2865: the Turkish voice remote reads a capital İ and I, and the owner's own phrases)

- Why (PR 1042 put the Turkish and Dutch grammar on main, and two things its duplicate PR 1010 handled were missing):
  measured on main on 28 December with `parse_command(text, 'tr')`, `'İleri 10 saniye'` and `'10 SANİYE İLERİ'` gave
  `None` — speech to text writes a capital at the start of a sentence, so this is the normal case — because Python
  casefold turns "İ" into "i" plus a combining dot above, which `PUNCT_RE` cuts and so splits one word in two, and
  turns "I" into "i" instead of "ı"; and `'Altyazıyı aç'` gave `open_title` with the title `altyazıyı`, so the TV would
  have looked for a film instead of switching the subtitles on.
- `src/utubot/voice_commands.py`: `normalise(text, language)` puts the two Turkish i's in place for `tr` before the
  casefold ("İ"→"i", "I"→"ı") and every loader reads the words of its file with that language; English and Dutch keep
  the plain casefold. The rules, the sections and the files keep the shape main has: PR 1010's parser (`ahead`,
  `for_words`, `on_words`, `link_words`, `the_words`) is not brought back.
- `src/utubot/voice_phrases/tr.toml` and `nl.toml`: the words PR 1010 had and main lacked — the owner's "altyazıyı aç"
  and "altyazıyı kapat" and "altyazıları" (tr); "ga naar home", "zet ondertitels aan/uit", "terug naar vorige
  aflevering", "ga naar volgende aflevering", "volgende hoofdstuk", "vorige hoofdstuk", "beginnen", "onderbreek",
  "herstarten", "wat is er te zien", "wat speelt", "huidige video" (nl) — with "bir sonraki bölüm", "bir önceki bölüm",
  "sonraki parça", "önceki parça", "videoyu başlat", "sıfır", "saat", "hoeveel", "uur", "uren", "versnel" and
  "terugspoelen" beside them. `atla` (tr) and `spring` (nl) stay the gap words of main's seek family, and the Turkish
  question particles stay in `[question] anywhere`, which reaches further than PR 1010's leading question words.
- Tests: `tests/test_voice_command_grammar_languages.py` — the owner's nine phrases of 7 December per language in lower
  case, with a capital first letter and in all capitals (the Turkish capitals are Turkish ones), plus the two measured
  cases and `normalise` itself; the existing tables are unchanged and still pass.
- Verified: `uv run pytest -q tests/test_voice_command_grammar.py tests/test_voice_command_grammar_languages.py`
  (281 pass), `uv run ruff check`, `uv run ruff format --check`, and `'İleri 10 saniye'` → `seek {'by_s': 10}`,
  `'10 SANİYE İLERİ'` → `seek {'by_s': 10}`, `'Altyazıyı aç'` → `subtitles`, `'ga naar home'` (nl) → `home`.
## 2026-12-28 (UTB-2904: review r0 of the command channel — the ack needs a delivery, the args need their bounds)

- Why: review r0-a1 of the A0 slice asked for changes. Its finding 1: `ack` checked only ownership, so a TV could ack a
  command no poll ever handed it and the `sent` flag was dead state, while `ai/CONTRACT.md` promised `404` for "a device
  that never got it" and the test acked without polling. Findings 2 and 3 rode along: the claim that the frames are the
  Go live server's "without a change on either side" is not true (theirs are `tool` and `refused`, ours `action` and
  `unsupported`, and the busy cap and the 2 s `received` are not carried), and `check_args` had lost the reference's
  finiteness and total-size bounds and anchored its address filter where the grammar's searches anywhere.
- `src/utubot/device_commands.py`: `ack` now needs `cmd.sent` (an ack of a command no poll took is `404 "unknown or
  expired command"`), the same state twice is `{"ok": true}` and leaves the record as it is, and another state is `409`.
  `check_args` refuses a non-finite float (400), arguments over `max_args_bytes` in total (413, the bound the filed
  history already uses) and an address anywhere in a text — the grammar's own shapes (`://`, `www.`, digit-dot-digit),
  not only a leading one. The module docstring says the rules are 2.3's and the names are this channel's.
- `ai/CONTRACT.md` ("Device commands"), `docs/server.md` and `ai/VOICE_CONTROL_PLAN.md` (section 4): the same three
  corrections — the ack's delivery and double-ack rules, the argument bounds, and a line recording step A0 and what a
  move to the Go live server renames.
- `app.py`: `Services.remote` is typed `DeviceCommands` instead of `Any`.
- Tests: `tests/test_device_commands.py` — the ack test polls before it acks and covers the undelivered `404`, the
  repeated same state and the `409`; the late-ack test polls first; the enqueue refusals gain a non-finite float, an
  address inside a text and arguments over `max_args_bytes`; the action list is now compared with equality against the
  grammar minus `whats_playing`.

## 2026-12-28 (UTB-1104 A0: the server holds commands for a TV, long poll and ack)

- Why (step A0 of the voice remote plan): the phone says a command and "the TV that is on right now does it", but the
  backend has no way to reach a TV — `playback/routes.py` answers `no_push_channel` for `mode=execute`. Plan r2 (the owner's
  answer of 7 Dec and the Fable review) took a Python long poll with the rules of `ai/VOICE_CONTROL_PLAN.md` 2.3, so the
  channel can move to the Go live server later (the names of its frames differ; see the entry above). The unmerged reference
  (`origin/conduktor/UTB-1147`, 418 lines) carried the phone route and the playback change too; this slice leaves both out.
- `src/utubot/device_commands.py` (new): `DeviceCommands` holds one in-memory queue per device. `enqueue` refuses an action
  outside the closed list (400), a device the user does not own (404) and arguments that are not plain values, that are
  addresses (`scheme://`, a leading `www.`) or longer than `command_arg_chars` (400); `poll` hands over the queued,
  unexpired commands and marks them sent, so a command is never replayed after a reconnect, and holds the request on a
  per-device `asyncio.Event` until one arrives or `wait_ms` is over (checked against a hung-up client every `POLL_STEP_S`,
  as the settings long poll is); `ack` records `done|failed|unsupported` for the device the command was made for only, and
  keeps a command past its expiry marked late. `connected(device_id)` reads the last poll time (open, or ended under 30 s
  ago) for the checkpoint that picks a TV.
- In memory on purpose: the backend is one process and a command lives ten seconds, so a restart dropping one is the
  correct behaviour; the records of commands older than `command_keep_s` are dropped on every `enqueue`.
- `config.py` and `config.example.toml`: `[voice] command_ttl_s` (10), `command_poll_max_ms` (25000), `command_keep_s`
  (600), `command_arg_chars` (200). `app.py`: `Services.remote`, built next to `voice`, and the two routes installed next
  to the voice ones. Both answer `404` while `[voice] enabled` is false and `403` without a device token; the device id
  always comes from the token, never from a parameter.
- Not in this change: no route queues a command yet (`POST /v1/me/command`, the grammar, the choice between two TVs and
  the wait for the ack are later steps), `mode=execute` still answers `no_push_channel`, and no client changes. The wire is
  in `ai/CONTRACT.md` ("Device commands"); the rollback is a revert, no database step (nothing is stored).
- Tests: `tests/test_device_commands.py` (new) — a fake TV polling with `wait_ms=2000` is answered in under a second when a
  command is queued, the wait is held at most `command_poll_max_ms`, a command is delivered once and an expired one never,
  the ack and its 404/400 refusals, a late ack kept and marked late, the enqueue refusals, `403` for a user token and a
  browser session, `404` while voice is off, one user's TV never getting another's command, and the closed action list
  being the grammar's without `whats_playing`.

## 2026-12-26 (UTB-1099-1: a server can name a route for each model call, and a config that breaks the privacy rule does not start)

- `src/utubot/config.py`: `LLMTask.route` (the `[llm.tasks.<name>]` a call belongs to; `None` is the fixed task, unchanged); `LLMRoute` (`alias`, `fallback`, `priority` interactive/background, `cloud_ok`, `personal`, `timeout_s` null = the priority's deadline, `max_prompt_tokens`); `LLMConfig.cloud_aliases`, `LLMConfig.tasks`, helpers `split_alias` (a `provider:` prefix counts only when that provider is in `providers`, as `LLMClient.resolve` does), `is_cloud` and `route_task(name, base)` (without the table it returns `base` itself; with one, `model`/`fallback`/`route` are replaced and the rest of the task stays the caller's).
- Validator `_routes_privacy` refuses the config at load with a `ValueError` naming the route and alias when a route that is `personal` or lacks `cloud_ok` names an alias `is_cloud` lists. The process does not start; nothing is dropped silently. (The two review rounds above supersede this entry's validator and `route_task` details: r0 dropped the unknown-`provider:`-prefix refusals — an unconfigured prefix is part of the model name, as `LLMClient.resolve` treats it — and r2 added the second limb of the rule, a provider that is not on the owner's own network.)
- Precedence stays as `effective_model` defines it (explicit model > admin feature override > task model, now the route alias): a route never overrides a viewer's own choice or an admin override (`ai/CONTRACT.md`, "LLM routes").
- `config.example.toml`: `cloud_aliases = []` and a neutral comment block explaining routes and the privacy rule with one commented example pair (no host, hardware or provider names, UTB-876).
- Tests: `tests/test_llm_routes.py` (slice 1 of UTB-1099; later slices append) — route resolution, unrouted identity, the privacy refusals, `timeout_s` default, precedence of explicit model and feature override over the route alias, and the example config still loads. No existing test changed (the later rounds added and changed some).
- Assumption: no call site uses routes yet (slices 2 to 7), so no behaviour changes for an install without the table; parity not applicable (no client sees routes).

## 2026-12-28 (UTB-2898: review fixes for the LLM route table, UTB-1099 slice 1)

- Why: review r0 of PR #1033 found two code defects in the route table this branch adds. The load-time privacy check refused any `:` in a route alias, fallback or `cloud_aliases` entry whose prefix is not a configured provider, so the tagged model name the example config advertises (`llama3.1:8b`, normal for Ollama/llama.cpp/vLLM/LM Studio) stopped the server while the same string on a fixed task loaded; and `route_task` left the base task's `provider` in place, so a `personal` route on a bare alias could still reach a cloud alias through the task's provider — the pair the validator checked was not the pair that ran.
- `src/utubot/config.py`: `_routes_privacy` no longer refuses an unconfigured `:` prefix; it mirrors `LLMClient.resolve` (a prefix counts as a provider only when configured, else the whole string is the model on the default provider), keeping only the `is_cloud` privacy refusal. `route_task` clears `provider` so the checked pair is the running pair. The dead `ROUTE_PRIORITIES` constant is gone. (Review r1 corrected this entry: the `priority` `Literal` is not the only source of the two strings — `llm.INTERACTIVE`/`llm.BACKGROUND` and `captions.events.PRIORITY_NAMES` own them too; the contract now states the mapping and a test pins it.)
- `ai/CONTRACT.md`: the privacy rule now says a `:` prefix counts only when the provider is configured, that the rule covers the alias the route names and not the call (an explicit `model=`, an admin override and a viewer's own upstream beat the route; runtime enforcement lands with the call sites), and that `route_task` clears the provider. `priority`, `timeout_s` and `max_prompt_tokens` are noted as parsed but not yet read.
- `config.example.toml`: `priority`, `timeout_s` and `max_prompt_tokens` are marked "parsed, not yet used"; the tagged-alias route example now loads.
- `docs/server.md`, `README.md`: `[llm].cloud_aliases` and `[llm.tasks.NAME]` are now in the config reference.
- Tests: `tests/test_llm_routes.py` — the two unknown-provider refusal tests become "an unconfigured prefix is part of the model name" and "a tagged model in `cloud_aliases` loads"; new tests resolve a routed task end to end through `LLMClient.chain` (with a `local` provider), resolve a tagged bare alias on the default provider, and pin that a personal route does not inherit the base task's provider. Full suite: 4935 passed.

## 2026-12-28 (UTB-2803: the voice command grammar in Turkish and Dutch, step A1b)

- Why (step A1b of the voice remote plan, after UTB-2400 landed English only): the owner speaks Turkish and Dutch, and
  `parse_command` could only read English. The words were half in the phrase file and half in the code — the seek verbs,
  the search rows and their scopes, the link words and the `open|play` + article + kind pattern were Python constants and
  English regexes — so a second language meant editing the rules, and the earlier three-language branches
  (`origin/conduktor/UTB-1105`, `UTB-1149`) carried a different parser shape that main had dropped on purpose.
- `src/utubot/voice_commands.py`: every word of a family now comes from the phrase file and nothing else. `[seek]` names
  the words that lead a seek per direction plus the gap words between them and the count; the count, its unit and the
  direction words are read as a set, so they may stand in any order and in any language ("skip 30 seconds",
  "30 seconden vooruit", "30 saniye ileri git"), and a body naming both directions is no seek. `[search]` names the
  search verb, the rows with the scope each one names, the preposition that carries a query to a row and the words that
  alone are no query; `[open_title]` the verbs that open a title and the article or preposition and the kind word behind
  them. `verb_last` (top level) reads the search and the open from the end of the sentence, which is how Turkish says
  them ("dune ara", "dune aç"); English and Dutch keep the verb first. New `[question] anywhere`: a word that marks a
  question wherever it stands — the Turkish particle `mi`/`mı`/`mu`/`mü` and its forms — so "bu film iyi mi" stays a
  question instead of opening a title. The loader refuses a phrase file without `[search] verbs` or `[open_title] verbs`,
  and a row that names no scope of `youtube|films|all`.
- `src/utubot/voice_phrases/en.toml`: the same words, moved into the new sections; the 125 English tests pass unchanged.
- `src/utubot/voice_phrases/tr.toml` and `nl.toml` (new): the wake words, the fillers, the question words, the exact
  phrases of the thirteen actions that carry no argument, the numbers, the units (second and minute, as in English), the
  seek, search and open words. Turkish is `verb_last`; its seek direction words are `ileri`/`geri` with `atla`/`git` as
  gap words, so "geri sar" stays one word. Dutch has no question particle. Both keep the casefolded query and title of
  the transcript, Turkish suffixes with an apostrophe and all ("stargate'i" is the title it heard).
- Not in this change: still no route, no client and no wire change (`ai/CONTRACT.md`, "Voice command grammar", says so),
  so nothing calls the grammar in any language yet and the rollback is a revert. The hour is not a unit in any language:
  the clamp is the same ±86400 s.
- Tests: `tests/test_voice_command_grammar_languages.py` (new) — a command table per language (36 and 37 rows over every
  action at least twice, the wake word, the politeness, the seek at the clamp, every search scope, the open), a question
  table per language that must stay `None`, a cross-language table of 22 commands where the same command said in English,
  Turkish and Dutch must give one action and one set of arguments, that the three files hold the same shape and name the
  same actions, and that the Turkish particle makes a question anywhere. `tests/test_voice_command_grammar.py` is
  unchanged and still passes.
- Verified: `uv run pytest -q tests/test_voice_command_grammar.py tests/test_voice_command_grammar_languages.py`
  (262 pass), `uv run ruff check`, `uv run ruff format --check`, and
  `uv run python -c "...print(p('dune için ara', 'tr'))"` printing
  `Command(action='search', args={'query': 'dune', 'scope': 'all'}, confirm=False)`.
## 2026-12-24 (UTB-1093-8: the Taste page in the web admin)

- Port of `conduktor/UTB-1101` (slice 8 of UTB-1093). New `src/utubot/web/ui/js/taste.js`: the pure helpers of the page (heading,
  summary, brief, lists, key parsing, and the count and length check that refuses before anything is sent). New
  `src/utubot/web/ui/js/pages/taste.js`: the page itself — the switch and "Clear profile", the brief the answers see, the lists the
  server holds (Genres, Languages, In progress, Finished recently, Stopped early, Liked, Disliked) and the titles to leave out.
  `main.js` gains the import and the route after `tvs`, so the page is in "More" and opens at `/#/taste`.
- Two changes from the branch: the sentence under the switch names the answers only (the TV does not use the profile) and the off
  summary reads "Your taste is not used until you turn it back on."; the page offers titles only (`EXCLUDE_KINDS = ["title"]`),
  because channel exclusions are stored by the server but change nothing until a YouTube watch history exists on it, so a channel
  editor would promise something that does not happen. Not in this slice: channel exclusions.
- The page's `MAX_EXCLUDE` and `MAX_KEY_CHARS` mirror the `[taste] max_exclude` and `max_key_chars` settings; the server's
  `check_body` stays the real check, so the page's check only saves a round trip.
- Failure paths stay on the page: a load that fails shows one error line and no cards, a save that fails toasts the reason and
  keeps what was typed (no redraw, no success claim), a refused switch goes back to where it was, and an empty profile reads
  "No profile yet" and "No titles yet.". Nothing retries by itself.
- Tests: `tests/js/taste.test.mjs` (the helpers, the off summary naming no TV, titles as the only exclusion kind, the route in
  `main.js`; the phone route test is slice 9).
## 2026-12-28 (UTB-2908: every listed subtitle is scored against the stored transcript, checkpoint b1)

- Why (plan run 15, checkpoint b1): a2 stores what was heard of a release and a3 exposes the sync of one subtitle, so a
  viewer who opens the picker on a film the server has already listened to gets nothing until each file is synced one by
  one. This scores the whole list from the evidence at hand, without reading the film again.
- `subsync_service.py`: `SubtitleSync.fit_all(source, file_name, size_bytes, lang, duration_ms)` reads the release's
  evidence (`film_audio_evidence`) and answers `{"evidence": false, "subtitles": []}` when there is none; else it takes
  the ids of `FilmSubtitles.listing(..., show_all=True)` with the picker's own facts, downloads each through the
  add-on's one-hour cache (`cues_of`), matches the stored windows against its cues (`text_anchors` + `subsync_fit.fit`
  in `asyncio.to_thread`, `_match`), stores each verdict in `film_subtitle_sync` by the sha1 of the file's bytes (the
  same rows a sync job writes, so a later `start` of that file answers from the store), and answers
  `{"evidence": true, "best": <id|null>, "subtitles": [...]}`. `best` (`_best_row`) is the `in_sync` or `shift` at
  confidence `high` with the most anchors, a tie going to the smaller absolute offset, and `null` when none qualifies.
  A subtitle whose file cannot be downloaded is listed `uncertain` with 0 anchors and no row. No proxy, no window, no
  speech engine: the listener is never called and no film byte is read.
- `_store_result` now takes the two keys instead of the `_Job` (the job's caller passes `job.file_key`,
  `job.subtitle_sha`), so the scoring stores through the same statement.
- `filmroutes.py`: `GET /v1/films/subtitles/fit` with the list route's query (`source_key`, `file_name`, `size`, `lang`,
  `duration_ms`), `current_user`, the release key checked as everywhere else (400) and a refused list answered with the
  list's own refusal (`refused`).
- Assumptions: (1) the scoring always refits rather than answering a stored row for the same sha1, as the checkpoint
  says ("run `text_anchors` per stored window and `subsync_fit.fit`, store each result"); the stored row is what makes
  the next `start` cheap. (2) The language check of a job (`other_language`) is not part of the scoring: the checkpoint
  names the fit's own verdicts, and a subtitle in another language lands as `uncertain` anyway. (3) A list the add-on
  refuses is the route's refusal, not an empty score: the viewer sees the same line the picker shows.
- Tests: `tests/test_subsync_fit_all.py` (18) — no evidence means the list is never asked and nothing is stored, another
  release's evidence is not used, every listed subtitle is scored and stored with its sha1 and anchor count, a shift
  keeps its offset, the picker's facts arrive as the list route's, no confident verdict means no `best`, an
  undownloadable subtitle is `uncertain` with no row, the matching runs in a thread, `_best_row` on its own (most
  anchors, the tie, nothing confident, empty), and the route: the body and the facts, the optional ones, a bad release
  key as 400, the anonymous caller, a refused list, and a real service over the fake picker whose listener fails the
  test when called. `tests/test_webui.py`'s route walk covers the new route's authentication without a change.
- Docs: `ai/CONTRACT.md` ("Subtitle sync": "Scoring every listed subtitle at once"), `docs/server.md` ("Subtitle sync
  of a film"), `ai/BROWSER_EXTENSION_PLAN.md` (the b1 note under the parity notes).
- Checks: `uv run pytest -q tests/test_subsync_fit_all.py tests/test_subsync_service.py tests/test_webui.py` (66 pass),
  `uv run ruff check`, `uv run ruff format --check`.
- `sh scripts/check.sh --base origin/main`: `check: pass` (8 changed files, 13 steps; `backend-tests` ran 130 of the 239 test
  files, the rest cannot see this change; the two heavy app steps were skipped on this host, no app or phone code changed).

## 2026-12-28 (UTB-2808: the two subtitle sync routes and the contract, checkpoint a3)

- Why (plan run 15, checkpoint a3): a2 built the job (`subsync_service.py`) and a4 the TV button, but no route reached
  the job, so the TV's "Sync this subtitle" got a 404 and told the owner the server does not support it. This is the wire.
- `filmroutes.py`: `POST /v1/films/subtitles/{subtitle}/sync` and `GET /v1/films/subtitles/{subtitle}/sync`, the query
  facts (`source_key`, `file_name`, `size`) and the id length check exactly as the `.vtt` route, and the body a small
  pydantic model `SubtitleSyncBody` (`stream_url` at most 4096 characters and `repr=False`, `duration_ms >= 1`,
  `audio_lang` at most `MAX_LANG_CHARS`), which the app's validation handler answers 400 for. Both call
  `svc.subsync.start` / `.status` and answer its body through `sync_answer`: 202 `running`, 409 `busy`, 404
  `subtitle_unavailable`, 200 for a stored or a finished answer (`done`, `failed`, `none`). The address is never echoed:
  the body the service answers has no field for it and the model keeps it out of its `repr`.
- New `scripts/try_subsync.py <file_key> <subtitle.srt> [--shift-ms N] [--scale F] [--db PATH]`: the coordinator's proof.
  It opens the server's database read-only, reads one release's stored evidence, shifts the listed subtitle's cues by
  `scale * old + shift`, fits them with `subsync_fit.fit` and prints the verdict and the offset (exit 0 for `in_sync`, 1
  for any other verdict, 2 with no evidence or no cue). No film is read, no address is used, nothing is stored and no
  engine runs. Checked by hand on a stored row of three windows: `shift` at -2400 ms unshifted, `in_sync` at 0 with
  `--shift-ms -2400`.
- Assumptions: (1) `SubtitleSync` collapses both subtitle refusals into `reason=subtitle_unavailable` (`cues_of` raises
  `FilmRefused` reason `none` for an id the list does not carry, `service` for a file it cannot read) while the plan asks
  for 404 on reason `none`, so the route answers 404 for the whole reason; the TV shows its "not supported" line for a
  404, which is the right line for a subtitle the server cannot use, and carrying the refusal's own reason would mean
  editing a2's file, which this checkpoint does not touch. (2) `state=none` (nothing known for this subtitle yet) is
  answered 200 like every other finished answer: the plan names 200/202/400/404/409 and `none` is no failure. (3) The
  parity row `film-subtitle-sync` is already in the matrix from a4 and says "Not applicable", so this checkpoint's
  extension side is the note under section 3a, not a second row.
- Tests: `tests/test_film_subtitle_sync_routes.py` (24): the facts and the body the job is given (and the two optional
  ones left out), every answer's status on both routes (eight cases), a bad release fact, six bad bodies, the unknown id
  on both routes, the anonymous caller, and the whole round trip over a real `SubtitleSync` with the window step
  injected (202, then the stored `shift` at -2400 ms, then a second start answered from the store with no second job), a
  subtitle the server does not offer as 404, and no address in an answer or in the job's one log line. The route walk in
  `tests/test_webui.py` covers the authentication of both new routes without a change. No real service is contacted.
- Docs: `ai/CONTRACT.md` ("Subtitle sync": the two routes and their statuses, the one body, the verdicts, the sign of
  `offset_ms`, every message, what is stored and the byte and job limits, `Clients: TV only`; the picker's endpoint list
  points at it), `docs/server.md` ("Subtitle sync of a film": `[films.sync]`, the one log line, the script),
  `ai/BROWSER_EXTENSION_PLAN.md` (the a3 note under the parity notes).
- `sh scripts/check.sh --base origin/main`: `check: pass` (6 changed files, 10 steps; `backend-tests` ran 126 of the 235
  test files, the rest cannot see this change).
## 2026-12-28 (UTB-2842: review round 1 — a pinned model keeps its colon)

- `src/utubot/llm.py`: `resolve` ran the pinned name through the `provider:` prefix split too, so a pinned id with a colon (`llama3.1:8b`,
  the shape an Ollama tag has) was sent as `8b`; the upstream answered model-not-found and, a pinned name collapsing the chain to a single try,
  every call of that user failed. The pinned name is now returned exactly as stored; the strip stays on the requested-name path.
- `src/utubot/app.py`: `PUT /v1/me/provider` checks the whitespace of `model` before the list check, so a spaced name gets the documented
  `400 {"error":"the model name must not contain spaces"}` instead of "is not listed by the upstream" (both 400, nothing stored either way).
- Tests (`tests/test_userproviders.py`): `test_a_pinned_model_with_a_colon_is_sent_whole` (pin a colon id, the call sends it whole),
  `test_resolve_keeps_a_colon_in_the_pinned_model` (the chain), and `test_a_model_with_spaces_is_refused` asserts the message. Both new
  tests fail on the previous revision and pass now.
- Docs: `ai/CONTRACT.md` and `docs/server.md` say the pinned id is sent as listed, colon and all, and that the whitespace check comes first.

## 2026-12-28 (UTB-2810: a speed that cannot be read never fails a job)

- The speech rules of the speed setting (the engine order, the chunk sizes, the re-listen) are on main with UTB-2504; this branch
  keeps the one piece main does not have: `JobQueue._bind_speed` guards the owner's lookup. A lookup that raises logs one warning
  with the traceback and binds nothing (`balanced`); the job goes on and nothing is retried because of the speed. A speed is a
  preference, never a requirement.
- Tests: `tests/test_audio_fallback.py` (`test_a_failed_speed_lookup_runs_balanced`: the job runs ready at the default and warns
  once; the owner-speed test shares one helper with it), `tests/test_analysis_speed.py` (a zero chunk limit stays "no cutting" at
  every speed, the `chunking` event names the limit that was used, a penalized engine stays behind an unpenalized one at fast).
- Contract: the "Analysis speed" addendum in `ai/CONTRACT.md` names the `chunking` event's limit and the failed-lookup behaviour.

## 2026-12-28 (the server stops at once while a taste recompute waits)

- Since the taste profile is recomputed after a film event, the shutdown sat out the 60 s debounce: every server stop took up
  to a minute (systemd killed it once) and two backend tests hung the whole gate (31 cut-off checks on 25 and 26 Dec).
  `TasteService.close()` drops a recompute that only waits for its debounce (the daily pass makes it up) and finishes one
  that already runs.

## 2026-12-26 (UTB-1000-1: measuring the spoken-answer stall)

- New `src/utubot/web/ui/js/phone/stalls.js`: a pure stall detector. `waiting`/`stalled` open a stall (start time, answer id,
  position); `playing`, `ended`, `pause`, `emptied` and `error` close it, and a stall of at least `STALL_MIN_MS` (200 ms) is
  reported once as `{ id, at_ms, stalled_ms, currentTime }`. `reportStall` writes it as one `speech_stall {...}` console line, which
  a WebView puts in logcat, so `adb logcat -d | grep speech_stall` says whether the answer really waits for data.
- `phone/main.js` builds the detector with `reportStall` and listens to the seven events on its audio element; the player UI's own
  listeners are unchanged. Log only: no server change, no contract change. Next slice fixes the cause once this measures it.
- Tests: `tests/js/stalls.test.mjs` (the reported line, a `stalled` after `waiting` not opening a second stall, a short blip,
  an end with no stall open, an error closing one, the console line).

## 2026-12-26 (UTB-2728 / UTB-513-4: the stream lookup joins the gate walk)

- `screens.youtube_stream` no longer walks the player clients itself: one `YoutubeDL` call per attempt, the client from the gate's
  `CURRENT_PLAYER` (`with_player_client`). `ScreenFrames._video` and `research_transcribe._youtube_source` now run it through
  `YoutubeGate.run(..., players=media_clients(...), forbidden_backoff_s=...)`, so a refused download (403, `REASON_FORBIDDEN_MEDIA`)
  retries the next player client on the gate's clock, one paced slot each, breakers hear the outcome once. A lookup every client refuses
  ends as before: `FrameUnavailable`/`SliceUnavailable` with `YOUTUBE_DOWN` (frame route answers `404`).
- `retry_forbidden` and `with_client` are deleted from `youtube.py` — `screens.py` was their last caller (the DEVLOG's UTB-2556 entry
  reserved this deletion for exactly this slice). `is_forbidden_error` and `each_player` stay: `transcripts.py` still uses them.
- Tests: the two frame-stream tests in `test_media_client_order.py` now drive the lookup through a real gate (they asserted the old
  hand-rolled walk's order); new `test_screens.py` tests for a refused-then-retried lookup and an all-refused lookup; new
  `test_research_transcribe_tool.py` test for the slice path's retry. `test_youtube_retry.py` loses the four `retry_forbidden` tests.
- Contract: the "Refused download" addendum in `ai/CONTRACT.md` gains the 26 Dec sentence.

## 2026-12-24 (UTB-1093-7: the taste endpoint)

- Port of `conduktor/UTB-1101` (slice 7 of UTB-1093). New `src/utubot/taste_routes.py`: `GET /v1/me/taste` returns the
  stored profile document, brief, source counts, exclusions and switch for the signed-in user only; `PUT /v1/me/taste`
  takes `{"enabled"?, "exclude"?: {"title"?, "channel"?}, "clear"?, "refresh"?}` and returns the same view. Exclusions
  replace the list they name; `clear` deletes the stored profile (the next pass rebuilds it); a switch change, an exclusion
  change or `refresh` schedules a debounced recompute through `taste.mark`. The whole body is checked before anything is
  written (`check_body`: unknown kind, long key, too many excludes, non-bool flags, blank keys, a non-object body), so a
  bad field changes nothing.
- `app.py` installs the routes after the film continue routes. `taste.mark` is called through `getattr` because this port
  lands before slice 4's change to it (the method exists on main already; the guard keeps the route working if it does not).
- Tests: `tests/test_taste_routes.py` (view with no profile yet, signed-in only, switch off and on, exclusion replace,
  clear, per-user isolation, bad body writes nothing, non-object body refused, PUT while switched off still stores, another
  user never reads the profile, eight `check_body` cases). The route walk in `test_webui.py` (anonymous gets 401) and
  `test_classes_p1.py` (no 5xx on spoofed bodies) cover the new routes.
- Docs: `ai/CONTRACT.md` ("Taste profile" addendum, UTB-1093-7): the endpoint, the privacy rule, and the clients note
  (phone page and web admin in slices 8 and 9; TV and extension not yet, parity row `taste` in slice 10).

## 2026-12-26 (UTB-1027-1: a page the pipeline read refused says it may need a sign-in)

- `src/utubot/research.py`: `SIGN_IN_STATUSES = frozenset({401, 403, 429})`; `_get` takes an optional `refused: list[int] | None`
  and appends a refusal status in that set when it is given (the search and Wikipedia callers do not pass it). In `_read.one`, a
  page read that came back `None` with a non-empty `refused` writes the step `<site> did not let me read it (it may need you signed
  in)`; every other failure keeps `Could not read <site>`. No browser fallback here (that is UTB-1027-2).
- Tests (`tests/test_research.py`): `World.handle` answers 403 at `members.example/a` and 500 at `broken.example/a`; a refused page
  is reported as needing a sign-in while the other page still reads (task `done`), and a 500 keeps the old step text.
- Docs: `ai/CONTRACT.md` ("Phone research" addendum) states the two step texts of the plain read.
## 2026-12-26 (UTB-665: review r1 — the heartbeat detection fires against a real TV, and the phone predicts the new tiebreak)

- `_screen_identity` (`screens.py`) now drops `at` and `film.subtitles_near` beside `position_s`. The TV stamps a fresh
  `at` on every report, heartbeats included (`UtubotScreenReporter`/`UtubotScreenState`), so the two identities always
  differed and `changed_at` was carried entirely by `changed_ago_ms`; the comparison is no longer dead against a real TV.
- `GET /v1/me/screen/tvs` carries `changed_age_s` (seconds since the screen last changed; `received_at`-based on a row
  that predates the column), so the phone can reproduce the server's `changed_at` ranking. `autoRow`
  (`web/ui/js/phone/tvlogic.js`) ranks live TVs by a playing one first, then the smallest `changed_age_s`, not the newest
  report. `ai/CONTRACT.md` documents the field and the ranking.
- Tests: `tests/test_screen_tvs.py` — the two-tv and real-change no-turn tests drive Auto the way `UtubotScreenReporter`
  does (a moving `at` plus a `changed_ago_ms`), and a new test holds Auto on an old TV that heartbeats with a moving `at`
  and no `changed_ago_ms` (the identity fallback; it takes turns without the fix). `tests/js/tvselect.test.mjs` — Auto
  follows the TV whose screen changed last, not the one that reported last, and falls back to the report age.
## 2026-12-26 (UTB-671-1: the server keeps each spoken sentence as its own file as soon as it is made)

- `research_speech.py`: new `FIRST_SEGMENT_MAX_CHARS` (120) and `CLAUSE_MARKS` (`,`, `;`, `:`) — assumptions from the first measurement of
  the wait, not tuned on a service. New `first_clause(sentence, limit)` (a first sentence longer than `limit` is cut after its last clause
  mark within `limit`, and stays whole without one) and `split_sentences(text, limit, first=None)` applying it to the first sentence only.
  New `synthesize_sentences(sentences, ..., on_segment)`: the sentences are asked for in order, one request at a time, and `on_segment(index,
  mp3)` runs as each comes back; `synthesize` is now a wrapper over it, so watch along (`watchalong/voices.py`) is unchanged.
- `research.py`: `_speak` splits the spoken answer, stores `speech_count` once before the first request, writes `<data_dir>/research-speech/
  <id>-<n>.mp3` as each sentence returns and keeps `speech` `pending`; the joined file and `ready` come when the last one is stored. A
  refused sentence (or a store that fails) deletes the segment files of that task and marks `failed`, as today. New `_segment_path`,
  `_drop_segments`, `_drop_speech` (used by cancel, prune and `resume_speech`, which also drops the stale segments of a task it makes
  again), and `segments_of`/`segment_of` for the two routes. `_start_speech` clears `speech_count` with the pending state.
- `db.py`: `"speech_count": "INTEGER"` in `RESEARCH_COLUMNS` (additive; `tests/test_db_migrations.py` stays green).
- `research_routes.py`: `GET /v1/me/research/{id}/speech/segments` (`{"count","ready","done","state"}`, `no-store`) and
  `GET /v1/me/research/{id}/speech/segments/{index}` (`audio/mpeg`, `private, max-age=3600`, 404 until the file exists). Both depend on
  `current_user`; a ready task with no segment files (a cached copy, or one made before this change) answers count 1 and ready [0], the
  joined file being its segment 0.
- `ai/CONTRACT.md`: the "Server speech" bullet and the research view line, plus the addendum "each spoken sentence is a file of its own".
- Tests: `tests/test_research_speech_split.py` (new, the pure splitting); `tests/test_research.py` — the first segment exists before the
  last is made, the segments are served in order and unknown ones are 404, a refused sentence fails the voice and removes the segments, a
  cached answer has one segment, deleting a task removes its segments, the route is per user. `tests/test_research_cancel.py` keeps its
  `_synthesize` fakes on the new signature. The joined-file test is unchanged. `tests/test_rd_proxy_audit.py`: the speech-engine entry
  follows the call into `synthesize_sentences`. Slice 1 of 2 for UTB-671 (the page plays the segments in
  UTB-671-2).

## 2026-12-25 (UTB-1228: a TV with a fixed server key and the Real-Debrid proxy)

- The settings routes answer a caller that is no paired device with `400` and `no_device`, or `no_device_proxy` when its user keeps a
  proxy address for the account or for any one TV (`SecretStore.has_rd_proxy`). The TV lifts its film block on `no_device` only.

## 2026-12-25 (UTB-2610: the no-paired-device tests, rebased onto UTB-1228's codes)

- This PR's own `not_a_device` code was superseded by UTB-1228's `no_device`/`no_device_proxy` (the entry above); the rebase keeps
  main's behaviour. What remains is the test coverage main lacked: `tests/test_device_settings.py` asserts the code on `GET`/`POST
  /v1/device/settings` and `GET /v1/device/secrets` for a browser session or config token.
## 2026-12-25 (UTB-2605: the sync job listens to the film and answers every failure with one line, `subsync_service.py`)

- Why (plan run 15, checkpoint a2): a1 (`subsync_fit.py`) turned window anchors into a verdict, but nothing
  fed it. This is the job: listen to a few windows of the film through the guarded proxy, store what was
  said, fit, and answer. No route and no client piece yet (a3, a4).
- New `src/utubot/subsync_service.py`: `SubtitleSync(cfg, db, films, asr, resolver=system_resolver,
  listener=None)` with `start(source, file_name, size_bytes, subtitle, stream_url, duration_ms, audio_lang)`
  and `status(source, file_name, size_bytes, subtitle)`, both answering the one body of plan section 4
  (`state` none/running/done/failed, `reason`, `message`, `verdict`, `offset_ms`, `scale`, `confidence`).
  Keys: `file_key = 'rel:' + source.video_id + ':' + str(size_bytes or 0)`, `subtitle_sha` = sha1 of the
  downloaded subtitle bytes. One job server-wide (`max_jobs`): a second film is `busy`, the same release
  joins the running job, the whole job is under `asyncio.timeout(job_timeout_s)`. A stored result answers
  with no job; stored evidence for the release is matched with no film read; else one `FilmSeekProxy`
  (`max_bytes`) probes the tracks (`research_transcribe.probe_film_tracks`/`pick_track`, imported not
  copied), plans the windows (`subsync_audio.plan_windows`) and listens in the order first, last, middle,
  then the rest. The default window step (`listener`, the seam tests and the emulator replace) cuts a window
  with `extract_window` in a thread (a truncation with seconds > 0 keeps what arrived), transcribes it
  (`asr.transcribe`, `want_words`, `priority=INTERACTIVE`, words get the window start added). After the
  third window and each later one, `subsync.text_anchors` per window and `subsync_fit.fit`, stopping at an
  `in_sync`/`shift` of `high` confidence. An `uncertain` fit whose heard language (majority of the windows'
  ASR language, else the track tag) differs from the subtitle's in two-letter form (`research_transcribe.
  _alpha2`) is `other_language`. Jobs live in memory, so after a restart `status` answers `none`; a `failed`
  job stores nothing but the evidence already heard. One log line per finished job (seconds, `proxy.sent`
  bytes, windows, anchors, verdict), never an address.
- `films.py`: `FilmSubtitles.cues_of(source, file_name=, size_bytes=, subtitle=) -> (cues, lang, body)`;
  `webvtt_of` is rewritten on top of it with its answer unchanged. `db.py`: the two shared tables
  `film_audio_evidence(file_key PK, audio_lang, evidence_json, updated_ms)` (at most `evidence_max_files`
  rows, the oldest goes) and `film_subtitle_sync(file_key, subtitle_sha, verdict, offset_ms, scale,
  confidence, anchors, windows, median_error_ms, updated_ms, PK(file_key, subtitle_sha))`. `app.py`:
  `Services.subsync`; `build_services` builds one `FilmSubtitles` and one ASR (`asr or make_asr(cfg.captions)`)
  shared by the caption pipeline, the cut service and `SubtitleSync`.
- Assumptions for the reviewer: the plan's section-4 message lines and reason wording live on the Conduktor
  side (as in a1), so the body shape and the ten reason lines (`busy`, `subtitle_unavailable`, `no_audio`,
  `tracks_unreadable`, `budget`, `stream_refused`, `window_failed`, `asr_failed`, `timeout`, `failed`) are the
  simplest choice, to be swapped for the plan's exact wording if it differs; a film whose length is unknown
  (`duration_ms` none/0, so `plan_windows` is empty) fails as `failed` and stores nothing, so a later start
  with a length can succeed; `other_language` is raised only over an `uncertain` fit.
- Tests: `tests/test_subsync_service.py` (26: the window order and the proxy reason as pure helpers, the
  stored result and stored evidence paths, the shift/in-sync fits and the early stop, the language verdict,
  the one-job limit, the same-release join, the job timeout, the restart, every failure's one line, the
  default listener's window-start and engine ask, and the log line with no address) plus the two tables in
  `tests/test_db_migrations.py` and `cues_of`/`webvtt_of` in `tests/test_films.py`. The window step is the
  injected listener and the track probe a fake, so no film is read and no engine runs; no real service is
  contacted. Full backend suite 4692 passed; `sh scripts/check.sh --base origin/main` passes.

## 2026-12-24 (UTB-1085-10: extension parity row for the browse context)

- `ai/BROWSER_EXTENSION_PLAN.md`: new matrix row `screen-browse-context` after `screen-share`: when the extension's screen share is
  built it sends `section`, `row`, `rows` (video, channel and playlist cards with progress) and `filter` for YouTube pages, in page
  order with the focused shelf and card marked `focused`; film and series cards, years and scores of films and `detail` are not
  applicable in a browser (no Films section). No code, no endpoint.
- `ai/CONTRACT.md` ("Screen state: what is being browsed"): one "Client scope" bullet — the TV sends all keys, the extension sends
  `section`, `rows`, `row` and `filter` when its screen share lands, `detail` and film or series cards are TV only, the phone page
  sends none.

## 2026-12-24 (UTB-1085-9: a recommendation is never a refusal)

- `research.py`: new constants `NO_WEB_SOURCES` (the no-source "Sources:" line when titles are on screen, both modes),
  `RECOMMEND_RULE` (appended to the writer's system text when the pipeline has titles: never say you cannot answer,
  recommend 2 to 4 titles from the list, say what the picks are based on), `NO_ANSWER_RE` (the refusal shapes the
  English and Turkish answers use: "can't/cannot answer", "can't/cannot tell", "no sources (were) found", "no web
  results", "cevaplayamıyorum", "kaynak bulunamadı"), `NO_ANSWER_SHARE` (0.6: the share of the answer's text the
  matched words must make for it to count as a refusal), `BEST_PICKS` (4) and `PICKS_HEAD` with `picks_head(lang)`
  (the pick list head per answer language, the same eight as `CHATTER_ANSWERS`, English fallback). New functions
  `refused(answer)` (a give-up, or a refusal whose matched words are at least the share of the spoken line plus the
  text blocks) and `best_effort_answer(question, titles, found, cfg, state, lang)` (up to `BEST_PICKS` titles, the
  focused one first, each `- <title> (<kind>, <year>, <rating>/100)` with only the facts the card has, no prose,
  under the head of the answer language, built with `fallback_answer` so it lists the sources read and is not cached).
- `_write_prompt` and `_write` take `titles`: with no sources and titles, the "Sources:" line is `NO_WEB_SOURCES`
  plus "Titles on screen: …" in both modes; the old no-source lines stay when no titles are listed. `_pipeline`
  passes `pick_titles` to both `_write` calls and, after the accurate give-up rounds, replaces a `refused` answer
  with `best_effort_answer` when `pick_titles` is not empty; a refusal with no titles is kept, and the replaced
  answer is never cached. No extra writer call or round is added.
- `ai/CONTRACT.md`: bullet under the browse addendum — a recommendation question never ends as a refusal when titles
  are on screen.
- Tests: `tests/test_research_browse.py` — the quick no-source line asks for a pick when titles are listed; the old
  no-source lines stay when none are; the writer prompt carries the recommend rule only with titles; a refusal with
  titles on screen becomes a pick list; the pick list puts the focused title first and has at most four lines; the
  head follows the answer language and falls back to English; a refusal without titles is kept; a good answer that
  only mentions "no sources" in passing is kept; the replaced pick list is not cached; the replacement adds no extra
  writer call. Slice 9 of 10 for UTB-1085.

## 2026-12-24 (UTB-1085-8: a recommendation question searches the titles on screen)

- `research.py`: new patterns `RECOMMEND_RE` and `JUDGE_RE` (English and Turkish: "what should I watch", "recommend",
  "suggest", "best", "is X good", "worth it", "reviews", "what is this about", "ne izlesem", "öner…", "tavsiye…"),
  constant `PICK_QUERY_TITLES` (3 titles in the search text; the number of titles passed on stays slice 2's
  `BROWSE_TITLES_MAX`). New functions `is_recommendation`, `is_judgement` (a recommendation or `JUDGE_RE`),
  `screen_titles(state, limit)` (focused card first, then the row cards in order, then `visible`, no repeats) and
  `fallback_query(question, titles)` (a recommendation gets `best <first three titles>` cut at `TITLE_MAX_CHARS`, a
  judgement `<question> <titles>` cut the same).
- `_pipeline`: after the resolver block, when the resolver was tried and did not answer (down, failed or timed out) and
  the question is a recommendation or judgement on a screen that lists titles, the question counts as about the screen
  (context step `PICK_STEP`: "The resolver did not answer; the question asks for a pick, so the screen list is used").
  A resolver answer of `False` stands and the watch-along path (`row["background"]`) is unchanged. The titles travel as
  `pick_titles` through `_scene_plan_search` to `_plan_and_search` in both modes.
- `_plan_and_search`: when the planner returned no query and `pick_titles` is not empty, one search runs on
  `fallback_query(question, pick_titles)` instead of the "No web search is needed" step, in quick and accurate mode.
  Other questions with no planner query keep today's behaviour, and without a search service configured the function
  still returns at once.
- `ai/CONTRACT.md`: bullet under the browse addendum — a recommendation or judgement question on a screen that lists
  titles is answered with one search on those titles, in quick and accurate mode.
- Tests: `tests/test_research_browse.py` — the question classes are recognised (English and Turkish); screen titles put
  the focus first and skip repeats; the fallback query for a recommendation and for a judgement; a quick and an
  accurate recommendation with no planner query make one search on the titles; a plain question with no planner query
  is not searched with the titles; a recommendation with a down resolver uses the screen list; a resolver that says
  not about the screen is not overridden; a recommendation on a screen with no titles changes nothing; a watch-along
  remark does not use the judgement rule; the forced search is not repeated for the same question and screen. Slice 8
  of 10 for UTB-1085.
## 2026-12-25 (UTB-2556: the watched cut's video download retries a refused download with the next player client)

- `watch/video.py`: `download_video` loses its own `retry_forbidden` walk and its `with_client` step. One call asks the player client the gate set (`with_player_client`) and classifies its own yt-dlp error inside the attempt (`classify_failure(..., media=True, klass=CLASS_MEDIA)`), because the gate retries on the classified error.
- `watch/video.py`: `ensure_video` passes `players=media_clients(cfg.youtube.player_clients)` and `forbidden_backoff_s=` to `gate.run_started`, so every player client is its own paced start, the wait between two is on the gate's clock (never a blocking sleep), and the breakers hear the outcome once: an intermediate refusal opens nothing and adds no strike. The length cap, the archive and the job events are unchanged, and a cut whose every client refuses ends as before (`failed` with the refusal message).
- Assumption: `players` is `media_clients(...)`, not the bare `[youtube] player_clients` the plan names. The plan was checked against `08e0db8d`, before #855: the bare list would drop yt-dlp's default clients and `android_vr` from this walk, losing #855's fix on the path (UTB-2317 kept it on the audio path the same way). The walk is the default set, `android_vr`, then the configured clients, as `ai/CONTRACT.md` ("Refused download") says.
- Not done here, and why: `retry_forbidden` and `with_client` stay for their last caller, `screens.youtube_stream` (UTB-513-4).
- Tests: `tests/test_cuts_watched.py` (`TestRefusedVideoDownload`, three: a refusal of the first clients is retried with the next and the cut builds, every client asked in the order the gate walks them; every client refusing ends the request as a refused watched download always did — `failed`, the refusal message, no slot held, nothing archived; a too-long video is refused before any download, so no client is walked), `tests/test_media_client_order.py` (the two watched video tests drive `download_video` through the gate now, as `ensure_video` does).
- Contract: `ai/CONTRACT.md` ("Refused download"): the gate's paced retry names the watched cut's own video download beside the caption audio.
## 2026-12-24 (UTB-1093-6: the taste brief reaches the writer)

- The writer gets the user's stored taste brief (`TasteService.brief_for`) for a question about taste (the cue words; the planner returns no class) and only when every `(provider, model)` of the writer's own routed chain (`llm.chain`, fallbacks included) is an engine the gateway's cached class list names `local`. A cloud, unknown, empty chain or the user's own upstream gets none, and the answer is written as today.
- `TasteService`: the `_classes` cache, `is_local`, `refresh_classes` (the daily pass runs it first; a failed read keeps the last good map, a provider never inherits another's). The request path reads the cached map only, never the gateway.
- `research.py`: `_taste_part` and `_write(taste_question=)`; `_pipeline` passes the viewer's words in both writer calls, not the resolver's rewrite, so a rewrite cannot add a taste cue. The gate and the call use the same chain, so they cannot differ.
- An answer written with a brief carries the internal `taste` flag (copied by `conform_language` like `fallback`); `_reuse` never serves it, so a switched-off or cleared profile, or a writer moved to a cloud engine, answers again with the current switch and engine. The flag is bare and never holds brief text, and is not in the task view (like `fallback`).
- Privacy: the brief is never logged, never in a step text and never in the prompt log (which stores sizes only); the context step says "Using your viewing history" when a brief was added.
- `app.py`: `svc.research.taste = svc.taste`.
- Tests: `tests/test_taste_research.py` (the brief in the writer prompt, none for a factual question, a cloud alias or a cloud fallback, no cache reuse, the flag through the language clean-up, no brief in steps or logs, the viewer's words not the rewrite) and the engine-gate tests in `tests/test_taste_store.py` (stored brief only, cloud, unknown, cloud fallback, per-user upstream, empty chain, factual, switch off, failed read keeps the map, no inheritance).
- Contract: the taste heading with the writer bullets (the routes and pages are UTB-1093-7 to 9).

## 2026-12-25 (UTB-2479: the settings page says what it holds of the Real-Debrid proxy)

- `secretState` (`web/ui/js/pages/settings.js`): the proxy address shows "Set, host …" as the add-on address does, and the proxy user and password show "Set" alone. `hint_of` keeps nothing of a login, so the page used to read "Set, ends in " with a blank.
- Tests: `tests/js/settings.test.mjs` (the three proxy rows, and a token whose hint is empty).

## 2026-12-25 (UTB-1228: PR 717 finishing — every hop through the proxy, one TV by device id, admin status)

- `guarded_get(proxy_url=)`: with a proxy set every hop leaves through it except a host in `film_stream_hosts` (the add-on's own host may hand the caller's address to Real-Debrid); `NO_PROXY` and friends cannot send a hop direct. `rdb.so` joined `RD_HOST_SUFFIXES`.
- `FilmSeekProxy.read_range` records `rd_proxy_unreachable` / `rd_proxy_invalid` like `_forward`.
- `GET /v1/admin/status` carries `rd_proxy.state` (`off`, `invalid`, `reachable`, `unreachable`; one TCP connect, never the address).
- A secret can be kept for one TV: stored as `<name>@<device id>` in `user_secrets`, wins over the user's value on that TV, delivered with `films_rd_proxy_required`. `PUT|DELETE /v1/admin/devices/{id}/secrets/{name}`, `GET /v1/admin/devices/{id}/rd-proxy` and `utubot device secret set <device_id> <name>` (value from stdin).
- Tests: `test_rd_proxy_callers.py`, `test_rd_proxy_audit.py` (every outgoing HTTP call is classified), `test_rd_hosts_parity.py`, `test_rd_proxy_status.py`, `test_rd_proxy_device.py`.

## 2026-12-23 (UTB-1320: PR 717 review — a malformed Real-Debrid proxy setting is a plain error)

- A malformed `UTUBOT_RD_PROXY_URL` (no scheme, `socks4`, no host) reached httpx, whose `ValueError` quotes the address (host and user). `urlguard.check_rd_proxy_url` now refuses it before the client is built, raising `RdProxyInvalid` with the fixed message "Real-Debrid proxy setting is invalid" (no address); `film.py` and the two `screens.py` film reads map it like `RdProxyUnreachable` (a `FilmDownloadError`, a refuse reason, an empty byte range).
- Tests: `tests/test_rd_proxy.py` (28): the four malformed settings are refused with no address in the message and nothing sent, and a valid setting with a login is still used.

## 2026-12-18 (UTB-1228: Real-Debrid proxy)

- `urlguard.guarded_get(proxy_url=)`: a hop to a Real-Debrid host (`real-debrid.com`, `rdeb.io`, `debrid.it`, subdomains) goes through the proxy, the host is still validated, other hops are pinned and direct as before. A proxy that does not answer raises `RdProxyUnreachable`, never a direct call. `[cuts.watched] film_rd_proxy_env` names the environment variable with the address (default `UTUBOT_RD_PROXY_URL`); `film.py` and the two `screens.py` film reads pass it.
- Secrets `films_rd_proxy_url` (http, socks5, socks5h with a port; hint is the host), `films_rd_proxy_user`, `films_rd_proxy_password` (no hint) in the schema and `secretstore`.
- `httpx[socks]` (socksio) in `pyproject.toml` and `uv.lock`.
- Tests: `tests/test_rd_proxy.py`.
## 2026-12-25 (UTB-2543: A user can name the model their own upstream serves)

- Why (issue 281, gap 4; slice 9 of 10 of UTB-423): with an own upstream the model names were not
  mapped — the server's alias (minus any `provider:` prefix) was sent as the model name, so the
  upstream had to happen to serve the server's alias names, and there was no per-user model choice.
  A user may now pin one model name for their upstream: when set, every call of that user on the
  upstream sends it; when empty, the server's alias without its `provider:` prefix is sent, as today.
- `src/utubot/db.py`: `USER_PROVIDER_COLUMNS = {"model": "TEXT NOT NULL DEFAULT ''"}` and
  `_add_missing_columns("user_providers", …)` in `_migrate` (additive only; the `CREATE TABLE` stays,
  so an old row reads as `''` and a rollback needs no database step).
- `src/utubot/userproviders.py`: `UserProvider.model` (third field, default `""`, so the two-argument
  `UserProvider(base, key)` calls keep working); `set(..., model="")` trims the name and refuses one
  with whitespace (`ValueError("the model name must not contain spaces")`); `get_live` returns the
  3-tuple `(base_url, key, model)` (`row["model"] or ""`); `describe` returns `model` only when it is
  set, so the existing exact-dict assertions stay true.
- `src/utubot/models.py`: `ProviderBody.model: str = Field("", max_length=200)` — the name the
  upstream serves.
- `src/utubot/app.py`: `PUT /v1/me/provider` passes `body.model` to `set`; a non-empty model must be
  one of the ids the UTB-423-8 reachability `list_upstream_models` call already returned, else
  `400 {"error":"the model '<name>' is not listed by the upstream"}` and nothing is stored. An empty
  model is allowed and keeps today's behaviour. `GET` shows the stored `model` through `describe`.
- `src/utubot/llm.py`: `resolve` uses `name = up.model or (model or task.model)`; the provider-prefix
  split stays, so every fallback name collapses to the pinned one and `chain` dedupes to a single try.
- Failure paths: a name the upstream does not list is refused at save time (400, nothing stored); a
  user who later loses that model at the upstream gets the upstream's own error at call time (no
  silent fallback to the server's models, no retry on the same inputs); an old row (no model) reads
  as `""` and behaves as before.
- Tests (`tests/test_userproviders.py`, `tests/test_secrets.py`): the `get_live` assertions become
  3-tuples; new `test_a_pinned_model_is_stored_shown_and_used`,
  `test_a_model_the_upstream_does_not_list_is_refused`, `test_without_a_pinned_model_the_server_alias_is_sent`,
  `test_a_model_with_spaces_is_refused`, `test_set_refuses_a_model_with_spaces`,
  `test_an_old_row_without_a_model_column_reads_as_empty`, `test_resolve_uses_the_pinned_model_for_every_fallback`.
- Docs: `ai/CONTRACT.md` (`/v1/me/provider` bullet) and `docs/server.md` ("Per-user upstream") state
  the optional `model`, its list/whitespace checks at save time, and that the pinned name is sent on
  every call.
- Parity: server only; no client sets this (UTB-423-1). The `user-provider` row of
  `ai/BROWSER_EXTENSION_PLAN.md` stays "Not applicable". Not in this slice: a web form for it, and one
  model per task (a single name is the first version).
- Assumption: the pinned model is checked against the same `GET <base_url>/models` list the
  reachability guard already fetches (no second probe), so a name the upstream does not serve is
  refused at save time with a clear message.

## 2026-12-25 (UTB-2459: the phone's own voice reads a long answer to its end, in pieces)

- Why (UTB-761, slice 8 of 8 of UTB-682): with the server voice off, the phone page reads the answer with the
  phone's own voice, and `AndroidSpeaker.speak` handed the whole text to one `tts.speak`. Android's text to speech
  refuses a text over its input length (`TextToSpeech.getMaxSpeechInputLength()`, 4000 characters) and a Full answer
  can be 6000 (`spoken_full_max_chars`), so the call ended at once and the owner heard nothing, with no message.
- `../phone/app/src/main/java/dev/utubot/phone/voice/AndroidSpeaker.kt`: `SPEECH_CHUNK_MAX_CHARS = 3500` (the margin
  under the engine's limit) and `speechChunks(text, max)`, pure: whole sentences (split after `.`, `!`, `?` followed
  by a space) are packed into pieces of at most `max`, a longer sentence is cut at its last space before `max` (at
  `max` when it has no space), and the pieces joined by single spaces say the same words in order. `speak` queues the
  pieces (the first `QUEUE_FLUSH`, the rest `QUEUE_ADD`, each with its own utterance id) and resumes when the last
  piece is done, stopped or in error (a counter), so `NativeBridge.speak` and the playback gate still end exactly
  once; `stop()` and a cancelled coroutine drop the queued pieces as before. A piece the engine refuses ends only
  that piece and writes one `Log.w` line with the piece number and the result code, never the text; the rest are
  still spoken, and when every piece is refused the call ends at once as it did.
- Port of the chunking hunk of UTB-840 (PR 548, `origin/conduktor/UTB-882`), re-applied by hand on today's main. Not
  taken from that diff: its `onStart` callback and the `spokeStarted` page call — main records the spoken text when
  the call starts (`Shell.kt`, `NativeBridge.speak` → `onSpoke`), so the phone's own-voice check is unchanged.
- Parity: the phone app only. The TV has no spoken research answers, and the browser tab reads with the browser's own
  voice, which has no such limit, so the `phone-research` row of `ai/BROWSER_EXTENSION_PLAN.md` stays "Same" and needs
  no code. Not in this slice: the native echo filter for a long speech (UTB-682-7, item 6) and the server voice
  (UTB-682-4).
- Tests: `../phone/app/src/test/java/dev/utubot/phone/voice/SpeechChunksTest.kt` (six, pure: one piece for a short
  text, 400 sentences under the limit at sentence ends with the words in order, a long sentence cut at a space, one
  with no space cut at the limit, a text over 4000 characters in several pieces, blank text no pieces). No Android
  stub: the `Log` call stayed out of `speechChunks`.
- Verified: `./gradlew :app:testDebugUnitTest --tests '*SpeechChunksTest' --tests '*SpokenEchoTest' --tests '*BridgeTest'
  --tests '*WebLoginTest' --tests '*PageHandOffTest' --tests '*VoiceLoopTest' :app:assembleDebug` from `phone/`
  (101 pass), then `sh scripts/check.sh --base origin/main --heavy`: `check: pass` (phone-unit-tests, 422 s).
## 2026-12-24 (UTB-1093-5: title facts for the taste profile)

- Why (task UTB-1093, "watching habits and recent trends"): a habit like "likes crime dramas in
  English" needs the genres and languages of each title, and the server's own records hold only the
  title's id and name. Since slice 3 the profile's `genres` and `languages` were always empty because
  `taste_title_meta` was never filled.
- New `taste_meta.py`: `TasteMeta` fetches one title's facts from the same public catalogue the
  episode lists use (`[films] meta_url`, Cinemeta by default) at `/meta/<type>/<imdb>.json`; only the
  IMDb id and the type (`movie` or `series`) leave the server. One pass fills at most `[taste]
  meta_per_run` titles; a title with facts is never asked again; a failed fetch (network, a redirect
  to a private address, bad JSON, a refused host, a title the catalogue does not know) is recorded in
  `taste_meta_state` and retried after `[taste] meta_retry_s`, doubling up to `meta_retry_max_s`.
  Facts are cleaned and bounded (`MAX_FACTS` names, year 1800 to 3000, runtime under 100000 minutes).
- `TasteService.fill_meta(user)` runs a pass in the background: a failing one is logged
  (`log.exception("taste title facts pass failed")`) and returns 0, it never stops the taste pass.
  `daily()` fills the facts for every user, then recomputes the due profiles; `_after_debounce`
  fills before the recompute, as the branch does. `app.py` builds `TasteMeta` with the same transport
  and resolver as the episode lists, so tests that fake one fake both.
- Port of branch `origin/conduktor/UTB-1101`: `taste_meta.py` and `tests/test_taste_meta.py` copied
  (names kept), the `app.py` hunk applied by hand (main moved since the merge base). Verified absent
  from `origin/main` before the port. Parity: server only. Privacy: only the film's public id and
  kind leave the server. What the owner sees: nothing yet; his Taste page (slice 9) names genres.
- Tests: `tests/test_taste_meta.py` — cleaning and bounds, the per-type escaped URL, one fetch per
  touched title, the series asked by its type, no repeat for a known title, the per-run cap, the
  doubling retry then stop, the private-address redirect refused and recorded, bad JSON a failure, a
  catalogue miss a recorded failure, the daily pass filling then recomputing, the genres reaching the
  profile, and a failing facts pass not stopping the recompute. No test contacts YouTube.
## 2026-12-25 (UTB-2462: from anchors to a verdict: the subtitle-sync fit, `subsync_fit.py`)

- Why (plan run 15, checkpoint a1): the text anchors of the sampled windows (`subsync.py`, UTB-856) and the
  audio windows (`subsync_audio.py`, UTB-857) existed, but nothing turned them into an answer for the viewer.
  This is the pure fit: what the windows said in, one verdict out. No route, no job, no client piece yet (a2, a3).
- New `src/utubot/subsync_fit.py` (pure stdlib, no I/O): `fit(windows, cfg)` takes one inner list of
  `TextAnchor` per window and returns a frozen `SyncResult` (`verdict`, `offset_ms`, `scale`, `confidence`,
  `anchors`, `windows`, `median_error_ms`, `message()`). The line is `new cue time = scale * old + offset_ms`,
  so at scale 1 the offset is minus the median `delta`. The rules run in the plan's order: fewer than
  `min_anchors` anchors or `min_windows` windows with anchors, `uncertain`; `inlier_share` of the deltas within
  `tolerance_s` of zero, `in_sync`; scale 1 kept unless a `films.FRAME_RATE_PAIRS` direction (both ways) beats
  its share by `scale_gain` with anchors from at least 3 windows; when no candidate sits on a line at
  `inlier_share`, the per-window medians more than `cut_spread_s` apart give `different_cut`, else `uncertain`;
  the dead band (scale 1, `|offset| < dead_band_ms`) gives `in_sync`; beyond `max_offset_s`, `uncertain`; else
  `shift`, `high` only up to `max_median_error_ms`. `confidence` is `high` only for `shift` and `in_sync`.
- Config: `FilmSyncConfig` (`[films.sync]`, the `sync` field of `FilmsConfig`) with the plan's defaults
  (12, 2, 0.7, 0.5, 0.2, 1.5, 250, 600, 250) and the sync job's five keys already defined so checkpoint a2
  adds no config (`max_bytes` 2 GiB, `window_timeout_s` 45, `job_timeout_s` 180, `max_jobs` 1,
  `evidence_max_files` 200). Every key documented in `config.example.toml`.
- Assumptions for the reviewer: the plan's section-4 message lines live on the Conduktor side and are not in
  the repo, so `message()` returns one plain line per verdict case, five in all (in sync; plain shift; shift
  at another frame rate; different cut; uncertain), to be swapped for the plan's exact wording if it differs;
  the rule-4 "per-window medians" are measured at the chosen scale; `anchors` and `windows` are counts;
  the dead band and `max_offset_s` compare the offset's magnitude.
- Tests: `tests/test_subsync_fit.py` (21): every rule and its boundary (12 anchors / 2 windows exactly,
  `inlier_share` reached, `scale_gain` not reached, the 3-window gate), both frame-rate directions, the dead
  band, the max offset, the loose line, the frozen result, the documented example keys, and the convention
  end to end from real `text_anchors` (cues 2.4 s ahead of the words, offset -2400 ms).
  `sh scripts/check.sh --base origin/main`: pass (the backend suite's one flaky `test_youtube_offline.py`
  test passed on its retry; this change touches no YouTube code).
## 2026-12-25 (UTB-2485: an answer may not repeat the after-position captions outside a spoiler block)

- Why (owner, 7 Dec 19:55, UTB-1097): the writer now sees the whole title, and the spoiler rule (UTB-1014,
  `SPOILER_RULE`) says anything after the viewer's position may only appear in a spoiler block. The server check
  (`spoiler_leaks` over `_secret_phrases`) compared only the words of the answer's own spoiler blocks with its
  public parts, so a model that wrote the after-position twist in the spoken line or in a text block and made no
  spoiler block at all was not caught. With the 3000 characters near the position that gap was small; with the
  whole title in front of the writer it is the main risk. This slice makes the server check it, not only ask for it.
- `src/utubot/research_context.py`: `hidden_runs(after_text, seen_text, size)` — the `size`-word runs (casefolded,
  `\w+`, as `_spoiler_phrases`, and with the `[mm:ss]` row labels stripped, so a run that crosses two caption rows
  is one run) of the after text that the seen text does not hold; `StableCaptions(text, after, seen)`;
  `stable_captions(...)` builds the block and its two halves (the fenced zones; the lines before the position and
  the earlier episodes), each without its heading and its fence, the episode heading coming from the one
  `episode_head(...)`. `stable_context(...)` is gone: it had no caller outside the tests, which read `.text` now.
- `src/utubot/research.py`: `_stable_captions` returns `StableCaptions`; `_write` builds
  `hidden = hidden_runs(stable.after, stable.seen + "\n" + context + "\n" + question, HIDDEN_NGRAM)` once per
  write call — the question and the screen are what the viewer knows, so a run in them is not a spoiler — and
  passes it to `validate_answer`, which builds the secret once (`_secret_phrases(answer, known, hidden)`) and hands
  it to both the check (`_leaves`) and the repair (`_redact`), so one build serves the attempt.
  `_secret_phrases` groups the runs by length and `_shows` generates the runs of the (short) public text and looks
  them up, so the cost follows the length of the text and not the size of the hidden set: at the review's middle
  budget (370k characters, 55k runs, a 200k character article) the check and the repair together took 0.06 s,
  where scanning every run of the set against every text took seconds and stalled the worker's event loop.
  The problem text the writer gets on a leak names the captions after the position as well. The rest is as before:
  the spoiler blocks stay out of the public parts, the first attempt asks the writer again, the second cuts the
  leaking sentences and gives an empty spoken line the standard spoiler line, and there is no third try. `hidden`
  defaults to the empty set in all four, so a call without it behaves exactly as it did.
- No new setting. The hidden run is `HIDDEN_NGRAM` (6), one word longer than the `SPOILER_NGRAM` (5) the spoiler
  blocks use: the hidden set is every run of the whole remainder of the title, so a phrase of ordinary dialogue
  that happens to be exclusive to it would otherwise cut an answer that never meant to spoil (review r0 finding 3).
- Tests: `tests/test_research_context.py` — the pure run set (a run also seen before the position is not hidden, a
  five-word text gives nothing at `HIDDEN_NGRAM` and does at `SPOILER_NGRAM`), a twist split over two caption rows
  is still hidden and its leak is caught, no run holds a timestamp digit, a twist in the spoken line without a
  spoiler block is a leak, the same twist inside a spoiler block is not, a run the viewer already said is not, a
  run also found before the position is not, the check and the repair stay under 2 s on a whole title of hidden
  runs, and through the `world` fixture: two leaking replies are cut and the answer is `done`, one leaking reply is
  asked again, and a watch-along question has no hidden runs. `sh scripts/check.sh --base origin/main`: pass
  (backend 121 of 223 files, the rest cannot see this change).
- Not verified: how often a real model repeats a six-word run by accident (a false cut). The `research prompt:`
  log of UTB-1097-2 and the stored answers show it after a week of use; if answers are cut too often, raise
  `HIDDEN_NGRAM` in a follow-up.
- Parity: server only. `ai/CONTRACT.md`, the "whole captions in the context" addendum, carries the rule.
## 2026-12-25 (UTB-2480: the review findings of PR 983, the "What's new" notes)

- `changelog.apply_corrections`: a `was` match counts only for the release the correction names (`entry["version"] == version`), so the old line seven corrections share ("Fixed: Find and fix") no longer writes one release's correction into another's. A stored line made from a release body ends with the page's source suffix ("... (PR 886, UTB-2000)", the markdown-link form too): `_change_source` reads the number inside as the line's pull request, and `was` stays for lines that never learned one. In the committed file 894's `was` is now empty (893 holds the same text within 0.3.203 and both drop the line, so the result is unchanged); a test keeps the `was` texts unique within a version.
- `changelog.load_corrections` skips a malformed entry (a key that is not a number, a `line` that is neither null nor `{group, text}`, a `was` that is not a list of strings) with a warning instead of losing the whole file or stopping the history; `record_app_release` takes `corrections`, and `appsync.record_history` loads the file once per sync instead of once per release.
- `releasenotes.explain` reads the body before the file list: a written `Changelog:` line wins over internal paths (ai/settings/, assets/ and the rest), while a commit without one and only developer files still gives no line. `DANGLING_END_RE` keeps only the words a sentence cannot end with (and, or, but, the, a, an, of, than, as), so "Subtitles can be turned on" is a line; `pure` left `DENY_TEXT_RE`.
- `scripts/utubot_release.py`: `commit_files_batch` stops asking for file lists after the first failed fetch (the remaining commits are judged by their message alone); one refused API call is no longer one call per remaining commit.
- Tests: `test_changelog.py` (the version-tied `was`, the committed uniqueness, the source suffix, the malformed entry, the once-per-sync load), `test_releasenotes.py` (the written line over internal paths, the kept titles), `test_release_script.py` (the stopped fetch), `UtubotChangelogTest` (`isRecordable`).

## 2026-12-25 (UTB-2441: release lines in plain words, corrections of the stored history)

- `releasenotes.resolve`/`explain` take the files a commit changed (all internal: no line, even with a `Changelog:` line) and the title fallback keeps a whole readable sentence or gives none (`to_line(whole=True)`); `scripts/utubot_release.py` reads each commit's files and logs the pull requests without a line.
- `changelog_corrections.json` (by pull request number: version, line or null, and `was`, the line the old title rule gave) is applied by `changelog.rebuild` to every stored app row and by `record_app_release` to new ones; idempotent, corrected rows carry the source keys so a later rebuild leaves them alone. Tests: `test_changelog.py`, `test_releasenotes.py`, `test_release_script.py`, `test_ci_changes.py`.

## 2026-12-25 (UTB-2377: a failed voice recording is in the error ledger, and a client report cannot fill it)

- Why (issue 284, task UTB-407 slice 4): a voice recording that cannot be turned into text (the speech
  engine is busy, not configured, too large, refused) was answered to the phone with an error and recorded
  nowhere, so the error ledger missed a whole failure class. And a client report could carry any length of
  operation and message, so one broken client could fill the ledger with huge rows.
- `POST /v1/speech` records a `SpeechError` as component/operation `speech` with the client, then re-raises
  it so the phone gets the same answer as before. Recorded: an engine failure (status 500 and up,
  `SPEECH_LEDGER_MIN_STATUS`) or a too-large recording (413, `SPEECH_LEDGER_TOO_LARGE_STATUS`); not
  recorded: a 4xx like an empty upload (the phone's mistake, not a failure). A ledger fault is logged with
  `log.warning(..., exc_info=True)` and never replaces the `SpeechError`. `record` already maps the text
  ("busy" gives `model-error`, "not configured" gives `config`).
- `LEDGER_COMPONENTS` moved from `app.py` to `ledger.py` and gained `speech` and `content` (the server
  already records `content` rows). `LedgerReport.operation` and `.message` are bounded with
  `Field(max_length=...)` from the new `LEDGER_OPERATION_MAX_CHARS = 128` and `LEDGER_MESSAGE_MAX_CHARS =
  2000`; an oversized report is the existing validation 400. `LedgerService.record` cuts `operation` and
  `message` with the same constants. The TV and extension never send reports that long (they abbreviate),
  so no client change.
- Port of the ledger/speech hunks of PR 320 (`origin/conduktor/flow-f612887a-172`), re-applied by hand:
  the speech route now calls `transcribe_detected` and returns the detected language, and the cut-failure
  and client-masking parts of that PR are other slices. Not in this slice: UTB-407-5 (the client
  operation names). Parity: server side only; the extension's voice is not built.
- Tests: `tests/test_speech.py` (a busy engine writes one `speech` row with the client; an empty upload
  answers 400 and writes none), `tests/test_ledger.py` (an operation of 129 and a message of 2001 are
  each a 400; the service truncates an oversized operation to 128; a client may report the `speech`
  component). `ai/CONTRACT.md` matches the bounds and the 400s. No test contacts YouTube.
## 2026-12-25 (UTB-2400: the voice command grammar in English, step A1 of the voice remote)

- Why (owner, 7 Dec 18:43 NL, part A of the voice remote plan): the owner says the wake word and a
  short command to the phone — "play next episode", "pause", "search for Stargate on YouTube",
  "search films for Dune", "go back", "open series The Expanse" — and anything that is not a
  command stays a question as today. Nothing in the backend could turn a phrase into an action:
  `intentgate.py` only decides accidental voice versus a real question, and the Go live server's
  phrase matcher is not used by the phone. Unmerged work (`origin/conduktor/UTB-1105`,
  `origin/conduktor/UTB-1149`) had a three-language parser with a confidence score and a
  `CommandResult`; this slice starts from main, is English only and keeps the shape the plan asks
  for: `Command(action, args, confirm)` or `None`.
- `src/utubot/voice_commands.py` (new): `parse_command(text, language="en")` and the `ACTIONS`
  list (the live server's tool names where they exist: `play, pause, resume, seek, restart, stop,
  next_episode, previous_episode, next_part, previous_part, search, open_title, back, home,
  subtitles, whats_playing`). Rules only, in this order: an address (`://`, `www.`, a
  digit-dot-digit) or a text over `MAX_ARG_CHARS` (200) is refused; normalise (casefold, other
  punctuation to spaces); a leading wake word and the politeness around the command come off; a
  text starting with a question word is a question, except the `whats_playing` phrases, which are
  exact matches read before that rule; then the exact phrases, the seek family (`by_s`, clamped to
  `MAX_SEEK_S` 86400, "go back" alone being `back`), the search family (`query` and `scope`,
  `series`/`movies` meaning `films`) and `open`/`play` + a title (`confirm` true). A title of more
  than 8 words, or one holding a question word, stays a question: "play the part again where he
  laughs" is a question about the show, not a title. The phrase set is read once per language
  (`functools.cache` + `tomllib`); an unknown language raises `ValueError`. No model, no network,
  no database: the module imports the standard library only, and a test reads its AST to keep it so.
- `src/utubot/voice_phrases/en.toml` (new): the wake words, the fillers, the question words, the
  exact phrases per action, `[numbers]` (one to sixty) and `[units]` (seconds and minutes). The
  words live in the file, the rules in the code, so a phrase can be added without a code change.
  Turkish and Dutch are UTB-1104-2.
- Not in this change: no route, no client and no wire change (`ai/CONTRACT.md`, "Voice command
  grammar", says so), so nothing calls the grammar yet and the rollback is a revert. The intent
  gate is untouched: a command it would have held still reaches it, and a `None` from the grammar is
  the today's path.
- Assumption: the card names `tests/test_voice_commands.py` for the grammar, but main already has
  that file for the command history of UTB-1657, so the grammar tests are
  `tests/test_voice_command_grammar.py` and the old file is untouched.
- Tests: `tests/test_voice_command_grammar.py` — 74 commands over every action (seek by digits and
  by words, both directions and the clamp, every search scope, wake-word prefixes, trailing
  punctuation), 42 questions and chat lines that must stay `None`, the argument and address limits,
  the unknown language, and that no model is imported or called.
- Verified: `uv run pytest -q tests/test_voice_command_grammar.py` (125 pass), `uv run ruff check`,
  `uv run ruff format --check`, and the acceptance line
  `uv run python -c "...print(p('hey jarvis, search films for Dune'))"` printing
  `Command(action='search', args={'query': 'dune', 'scope': 'films'}, confirm=False)`.
## 2026-12-25 (UTB-2504: the "Speed of analysis" setting works: transcription, captions and picture analysis follow it)

- Why: the setting (`analysis_speed`, `fast` | `balanced` | `accurate`, default `balanced`) reached the web Settings page in
  UTB-714-1 (PR #978) with the rules in `src/utubot/speed.py` and no effect on any pipeline, so choosing Fast changed nothing
  the owner could see. The flow item was stuck on a run that ran out of time; this lands the effects in one change.
- Speech to text (`captions/engines.py`): `AsrRouter` reads the bound speed for the chunk limit (`_chunk_s`), for the
  re-listen (`_relisten`, so `fast` never reviews a chunk) and for the engine order (`candidates`: at `fast` the quickest
  healthy engine of the chain goes first, `speed_factor` descending). `balanced` keeps every value as configured.
- The value reaches the router through `speed.CURRENT`, bound by the job runner for the claimed job
  (`JobQueue._bind_speed`, looked up with the new `Auth.analysis_speed`, wired in `build_services`), so the captions and
  transcript code keeps its signatures and a job with no owner runs at `balanced`.
- Picture analysis: the research vision call runs on the alias of the speed (`[research] vision_fast_model`,
  `vision_accurate_model`, empty falls back to `vision_model`), and `WatchSession.frame_interval_s` scales the watch-along
  picture interval (`WatchSettings.analysis_speed`, wired to the same `Auth.analysis_speed`), inside
  `glance_frame_min_s`/`glance_frame_max_s`, unless the session or the persona set one.
- Tests: `tests/test_analysis_speed.py` (the pure rules, the policy, the engine order, the chunk sizes of the three
  speeds, the skipped re-listen, the watch settings and the picture interval), `tests/test_audio_fallback.py` (a claimed
  job runs with its owner's speed and unbinds it after), `tests/test_research.py` (the vision alias of each speed),
  `tests/test_settings.py` (the section's value, the round trip, `null` resets, an unknown value is a 400). No test
  contacts YouTube.
- Docs: `ai/CONTRACT.md` ("Analysis speed", and the "Clients" exception), `docs/server.md`, `docs/policy.md`,
  `config.example.toml`, and the `analysis-speed` row of `ai/BROWSER_EXTENSION_PLAN.md` (web-only setting, no client row).

## 2026-12-25 (UTB-2391: the Continue watching rule is checked on 300 random mixes of rows, not only on the table)

- Why: `derive_continue` was pinned by `tests/test_film_continue_table.py` alone, one hand-made case per shape
  (UTB-793 slice 3, design checkpoint 4). A change could keep every one of those cases and still drop a series
  the owner finished (UTB-1003) or lose a title that has a live row, because no test drew a random mix.
- `tests/test_film_continue_property.py` (new): `make_case(random.Random(seed))` draws 2 to 4 imdb titles
  (`tt9000001` and up) plus one non-imdb id, 0 to 6 rows per title with the 13 fields the table uses, positions
  from the shapes that matter (0, under the floor, above it, 94 percent of a long duration, the 1 ms mark),
  title removals, dismissals, watched ids and an episode list per series with some episodes aired after the
  clock. No new dependency: the standard library `random` with a fixed seed, so a failing case is replayable.
- Seven invariants, one test each over `SEED_COUNT = 300` seeds, each failure naming its seed: the output
  ignores the order of the rows and of the watched ids; every title with a live row appears exactly once in
  `items` or `hidden`, only with a reason of `HIDDEN_REASONS`, and a title with only removed rows appears in
  neither; `items` are ordered by their anchor `(-updated_ms, -seq, title_id)` with no title twice; a `next`
  card names an episode of the title's list that is aired, after the anchor and neither watched nor a finished
  row; a live row under the floor never changes a card; a removal hides a title only when it is newer than its
  anchors; a watched mark never hides a series that still has an aired unfinished episode after its anchor.
- `src/utubot/film_continue.py` is unchanged: no seed broke a rule, so there was nothing to fix.
- Verified: each invariant was checked against a broken rule (the air-date check dropped, the sort of `items`
  dropped, removals ignored, the oldest anchor picked, any watched mark hiding a series, under-floor rows
  counted as anchors, the `below_floor` entry dropped) and each was caught by the invariant that names it.
  `uv run pytest -q tests/test_film_continue_property.py tests/test_film_continue_table.py
  tests/test_film_continue_routes.py` (57 pass; the new file 0.33 s), `uv run ruff check`,
  `uv run ruff format --check`.
## 2026-12-25 (UTB-2350: the echo window follows the length of the spoken answer and matches nearby)

- Why: a Full answer reads for minutes, and the page only counted a heard turn as its own voice within a fixed
  120 s of the speech starting (`OWN_VOICE_MS`), so from the third minute on the microphone heard the page's own
  voice and sent it as a question. The match was also whole-text: on a 1000-word answer a real question ("can you
  see the opera") found its words in order somewhere in it and was thrown away as own voice, and the owner heard
  nothing but "ignored".
- `web/ui/js/phone/logic.js`: `OWN_VOICE_MS` is gone. `SPEECH_WORDS_PER_MIN = 160` (the speaking rate the window
  is estimated from), `OWN_VOICE_TAIL_MS = 15_000` (added after the estimated end of the speech) and
  `OWN_VOICE_WINDOW = 1.5` replace it; `ownVoiceWindowMs(text)` is the speaking time of the text, rounded up, plus
  the tail, and `isOwnVoice` counts the window from `spoken.at`, which `main.js` `recordSpoken` sets when the
  audio really started. A short answer keeps a window of about 15 to 20 s, so the old behaviour is unchanged.
- `isOwnVoice` now slides a stretch of at most `ceil(OWN_VOICE_WINDOW x heard words)` spoken words over the whole
  answer and accepts when any position reaches `OWN_VOICE_SHARE` of the heard words in order, so an echo has to be
  nearby, not merely somewhere. A heard turn that is a question (ends with "?", or starts with a question word)
  counts as own voice only when every heard word is found in that stretch, so "can you see the opera" is sent even
  when the answer names the opera. `turnCheck` is unchanged; an empty or missing spoken text and a turn shorter
  than `OWN_VOICE_MIN_WORDS` are still never own voice, and nothing throws on empty text. A wrong "own voice" is
  never silent: the ignored turn still draws the notice and the "Ask anyway" card (`held.js`).
- Port of the page-logic part of UTB-840 and UTB-854 (PR 548 and PR 555, `origin/conduktor/UTB-882`), re-applied
  by hand on today's main: only the `isOwnVoice` hunks. Not taken from that diff: the cue table, the
  `SPOKEN_AUTO` level and `OWN_VOICE_MIN_WORDS = 4` (it stays 3 here).
- Not in this change: the phone app's native echo filter (`phone/app/src/main/java/dev/utubot/phone/voice/
  SpokenEcho.kt`) still has a 30 s window and a whole-text overlap, so it has the same two problems for a long
  Full text. It needs an ordered, windowed match in Kotlin and is its own task (UTB-660 is the nearest) before
  Full is judged on the phone app. The phone page is shared by the phone app and the browser tab, so this covers
  both of them.
- Tests: `tests/js/ignored.test.mjs` keeps its own-voice tests as they are and adds the window (`ownVoiceWindowMs`
  is the speaking time plus the tail), an echo of a long answer five minutes in, a short text past its window, a
  real question whose words only match far apart, a question-word turn needing every word, a heard fragment from
  the middle of a long answer, and an empty spoken text.
- Verified: `node --test tests/js/ignored.test.mjs tests/js/askanyway.test.mjs` (27 pass),
  `node --test tests/js/*.mjs` (328 pass), `uv run ruff check`.
## 2026-12-25 (UTB-2344: the per-user daily budget counts only calls on a user's own upstream, and prices them)

- Why (issue 281, owner): the budget did not mean what the docs say — `user_budget_usd` applied to every
  caller and the cost came from the server's price table, so a call on an own upstream (alias `self:<model>`,
  never priced) added 0 and never reached the ceiling. Assumption for this slice: the docs are right and the
  code changes — the budget is the daily ceiling for calls on the user's own upstream; calls on the server
  default are the owner's spend and are not counted against it.
- `config.py`: `[usage] own_upstream_price_usd_per_million` (default 0) — the price in US dollars per 1M
  prompt+completion tokens charged to a user for calls on their own upstream; 0 means not priced, so the
  budget never fills.
- `feature.py`: `own_upstream_cost()` next to `cost_for` — the call's tokens at that one price.
- `llm.py` (`complete` and `stream_complete`): refuse only when the caller's own upstream is active
  (`own_upstream_active()`); the cost is `own_upstream_cost` for an own-upstream call and `cost_for`
  otherwise (the feature telemetry record keeps using this `cost`, so an own-upstream row now carries the
  priced or zero cost instead of null); `user_usage.add` runs only for own-upstream calls.
  `user_requests_per_min` is untouched: it still caps every caller. A refused call raises before the send
  (`UserBudgetError` -> 429 with `Retry-After`), nothing is recorded and there is no retry; an unpriced
  own-upstream user is never blocked.
- Docs: `config.example.toml`, `docs/server.md` and `ai/CONTRACT.md` now say the ceiling counts calls on
  the user's own upstream only, that those calls cost `own_upstream_price_usd_per_million` (default 0:
  unpriced, so no ceiling is ever reached; set it to make the ceiling work) and that the admin page's
  per-user usage therefore shows own-upstream spend only.
- Tests: `test_the_budget_is_enforced_before_a_send` now asserts an owner with no own upstream is not
  refused (200 on the insight route) and is refused (429 with `retry-after`) once an own upstream is
  stored; added `test_an_own_upstream_call_is_priced_and_counted`,
  `test_a_server_default_call_is_not_counted_against_the_user` and
  `test_the_streaming_path_obeys_the_same_rule`. `test_complete_enforces_the_budget_per_user` passes
  unchanged.
- Not in this slice: per-user price per model; the per-user budget for the server default (the owner pays
  it; per-feature cost telemetry stays in `feature_calls`).
## 2026-12-25 (UTB-1097-4: the other episodes of the series, with the captions the server holds, join the context)

- `src/utubot/research.py`: `_series_episodes(state, no_future=...)` reads the `video_meta` rows of the same IMDb id
  (`source_key` in the range `imdb:<tt>:` ... `imdb:<tt>;`, the `video_meta_source_key` index, never a `LIKE`), keeps
  the `film` rows whose `(season, episode)` is not the current one, reads their stored lines with `_title_lines`
  (cached only: another episode is never fetched), drops the ones without lines, keeps the release with more lines per
  episode (a tie: the smaller video id), and orders the earlier episodes nearest first, then the later ones nearest
  first. `_stable_captions` passes them to `stable_context` with `max_other_episodes`; the "nothing stored" note needs
  neither title lines nor episodes.
- `src/utubot/research_context.py`: `Episode.later`; a later episode is written under `LATER_HEAD` inside a fence (the
  fence counted in the budget, as in `after_block`), an earlier one as before under `OTHER_HEAD`.
- `src/utubot/db.py`: one additive index `video_meta_source_key` on `json_extract(json,'$.source_key')`.
- `src/utubot/config.py` + `config.example.toml`: `[research] max_other_episodes = 8` (0 turns the episodes off),
  and its entry in `ai/settings/server_schema.json` (every `[research]` field has one: `tests/test_server_settings.py`).
- The branch `conduktor/UTB-1129` was reading material, not a port: its `LIKE f"{imdb}:%"` never matched a source key
  (its tests never ran the query), its later episodes went in as plain text (a spoiler for a viewer in the middle of
  an episode) and two releases of one episode were both added. None of the three is here.
- Tests: `tests/test_research_context.py` — the fence and the budget (pure), the real query with an episode of another
  series beside it, the two releases, the episode without captions, the cap, the fenced later episode, the watch-along,
  a movie and a non-film row, and `EXPLAIN QUERY PLAN` naming the index.
- Not verified: the query cost on the real `video_meta` table (the index is there for it).
## 2026-12-25 (UTB-2348: a valid reply whose `spoken` is JSON no longer speaks the JSON)

- Why the card was stuck: the fallback path already kept raw JSON out of the answer (`fallback_answer` sanitises the
  spoken line and the blocks), and the plain test command had json-repair (UTB-2313), so the whole suite was green
  (4352 passed). The gap was the other path: `validate_answer` takes the spoken line from the reply's `spoken` field
  with `cut_short`, which never removes JSON, so a writer that returned a valid reply whose `spoken` was itself JSON
  (or a fragment of it) had that JSON spoken and stored. The tests only ever fed a plain `spoken`, so nothing caught it.
- `research.py` `validate_answer`: the `spoken` field is used only when it is not itself JSON (`looks_like_json`); a
  JSON-shaped `spoken` takes the first text block's words instead, the same stand-in a missing `spoken` already used.
- Tests: `tests/test_research_reply.py` — the unit case (a JSON `spoken` in a valid reply gives the block's words, not
  the JSON) and the end-to-end case (the answer's spoken carries plain words). The research suite is green (687).
- `ai/CONTRACT.md`: the "Phone research: reply handling" addendum notes the valid-reply case.

## 2026-12-25 (UTB-2313: the plain backend test command has json-repair, the last missing research test import)

- Why the card was stuck: the check ran the plain backend test command (`uv sync --frozen && uv run pytest -q`,
  the command `README.md` and `docs/development.md` give) on a fresh worktree, and `tests/test_research_reply.py::
  test_a_cut_reply_is_parsed_but_marked_truncated` failed there — `parse_reply` needs `json-repair` to read a
  reply cut mid-string, and the package lived only in the optional `research` extra, so a default sync never
  installed it. The same head failed the same way after a merge from main: the code was never the problem.
- `pyproject.toml`: the `dev` group now also holds `json-repair>=0.30`, the same fix UTB-1560 made for
  `trafilatura` and `lingua-language-detector`. The `research` extra keeps it for installs that ask by name;
  the gate (`scripts/check_plan.py`, backend-sync) and CI keep their explicit `--extra research` unchanged.
- `uv lock`: the package was already in the lock via the extra, so the diff only adds the dev-group references.
- `scripts/check_allowlist.txt`: one line for `ai-backend/uv.lock` — the nvidia-cuda wheel versions in the lock
  (`13.4.1.x`, `9.26.0.x` and friends) read as public IP addresses to the no-secrets check, which only sees a
  lock file once it changes; a lock holds versions and registry URLs, never hosts. No lock file had changed
  since that rule landed (UTB-1609), so this was the first change to meet it.
- The server install does not grow: `uv sync --frozen --no-dev --extra asr --extra research` installs neither.
- Verified: after a plain `uv sync --frozen` the package imports and the two research files pass (167); the whole
  suite passed before the change with only this one test failing (4345 passed, 1 failed); `ruff check` and
  `ruff format --check` pass.
## 2026-12-25 (UTB-2334: a very long voice text that is not a question is held as "sounded like the show")

- `src/utubot/intentgate.py`: `rules()` gains one rule after the filler check and before the question-start rule: a voice text longer than `[intent] tv_audio_max_chars` (400, about 70 words) that does not end with a question mark is held as `Verdict(ACCIDENTAL, "tv_audio_suspect")` — the wake word had fired on the TV's own dialogue and 1,900/3,000-character monologues went out as questions (UTB-1096 record). Typed text and `force: true` still skip the gate; the held card with "Ask anyway" is unchanged.
- `src/utubot/config.py` + `config.example.toml`: `[intent] tv_audio_max_chars = 400`.
- `web/ui/js/phone/logic.js`: `IGNORED_REASON` gains `tv_audio_suspect: "sounded like the show"`.
- Tests: `tests/test_intent.py` — rules (the 520-character text is held; the same text with `?` is clear by `question-mark`; 300 characters is still `long`; a 60-character text is held with `tv_audio_max_chars=50`) and route (`held` with `tv_audio_suspect`, no task, no judge call, no research, no speech; `force: true` creates the task); `tests/js/ignored.test.mjs` — the chip text.
- Docs: `docs/server.md` ("Intent gate", the `[intent]` key list) and `ai/CONTRACT.md` (Intent gate addendum: the rule and the reason code; the acknowledged-input mapping).
## 2026-12-25 (UTB-2317: the caption audio's refused download is retried by the gate, one paced slot per player client)

- `captions/pipeline.py`: `download_audio` loses `player_clients`, `forbidden_backoff_s` and its
  `retry_forbidden` walk. One attempt asks the player client the gate set (`with_player_client`) and
  classifies its own yt-dlp error inside the attempt (`classify_failure(..., media=True,
  klass=CLASS_MEDIA)`), because the gate retries on the classified error. The error that finally
  reaches a caller is the classified one, so the job's failure text and reason are unchanged.
- `captions/pipeline.py`: `AudioPipeline` passes `players=media_clients(cfg.youtube.player_clients)`
  and `forbidden_backoff_s=` to `gate.run_started`, so every player client is its own paced start, the
  wait between two is on the gate's clock (never `time.sleep`), and the breakers hear the outcome once:
  an intermediate refusal opens nothing and adds no strike. The downloader lambda lost the two
  arguments; `Downloader` is unchanged.
- `youtube.py`: `_retryable_via_player` also retries `REASON_NO_AUDIO_FORMAT`. Since #855 a client's
  missing download format classifies as that reason, and the gate's rule is what decides the walk —
  without it the gate would stop retrying the text the old sleeping retry walked (#855's fix would be
  lost on this path).
- Not done here, and why: `retry_forbidden`, `is_forbidden_error` and `each_player` stay. The plan
  (checked against `08e0db8d`) predates three merges. #855 gave `retry_forbidden` two more callers —
  `screens.youtube_stream` and `watch.video.download_video`, the stream address and the watched video
  that UTB-513-3/4 own — so deleting it here would break them. UTB-841 replaced the metadata request's
  `retry_forbidden` with `each_player` over `[youtube] caption_clients`: that walk asks the next client
  when one lists no caption track, not only when one refuses, which the gate's refusal-only `players=`
  retry cannot express, so passing `players=` there would undo UTB-841. `is_forbidden_error` is also
  what `each_player` decides with. The deletion belongs to the slice that moves the last caller.
- Tests: `tests/test_audio_fallback.py` (two: a refusal on the first player client is retried with the
  next, the job ends `ready`, two paced gate waits and no `youtube_forbidden` count; every client
  refused fails the job as before, with the breaker untouched), `tests/test_gate_player_retry.py` (a
  missing format is retried with the next player), `tests/test_youtube_retry.py` (the classified
  refusals are the retryable ones; a gone, private or rate-limited answer is not),
  `tests/test_media_client_order.py` (the audio walk is now driven through the gate, as production
  does), `tests/test_transcript_flow.py` (the 403 test expects one call per player client),
  `tests/test_cuts_api.py` (its two forbidden-download polls move the gate's clock with the poll and
  wait for the captions message, not for the state alone: the job now takes three gate waits to fail).
## 2026-12-25 (UTB-2325: the taste schedule's dedup and per-user exclusion, review r2 fixes)

- `taste_profile.py`: `mark` now treats a *present* key as scheduled. `self._pending.get(user)` could not tell
  "no key" from "the `None` placeholder a queued `_start` left", so two marks before the loop turned queued two
  `_start`s and two recomputes. The new branch checks key membership under the lock: a running task marks the user
  dirty, the `None` placeholder returns (one `_start` is already queued), a done task is popped and rescheduled.
  Two marks in one loop step now schedule exactly one run, matching the DEVLOG invariant.
- `taste_profile.py`: `recompute` is serialized per user. A daily-pass recompute and a debounced recompute can meet
  for the same user (the import marks a user, then the episode pass lands on a due profile) and used to run at once,
  last-write-wins plus a doubled LLM call. `recompute` now takes a per-user lock (`_compute_lock`) around the actual
  `_recompute`, so only one runs at a time for any user.
- Tests: `tests/test_taste_schedule.py`: the two-marks test now counts `recompute` calls (exactly one, not just
  `stored`); a new mutual-exclusion test drives the daily pass and a debounced mark for the same user and asserts
  they never overlap (max concurrency 1).

## 2026-12-25 (UTB-2258: shared caption tracks always proofread and translate on the server's own models)

- `userproviders.py`: `server_default_calls()` context manager — temporarily clears `_CURRENT_PROVIDER`
  so model calls inside the block resolve to the server's default upstream; the caller identity stays
  bound. Used by the caption pipeline so a job owned by a user with an own upstream does not build the
  shared track on that user's endpoint.
- `captions/proofread.py`: `_polish_batch` wraps its `chat_json` call in `server_default_calls()`.
- `captions/pipeline.py`: `_ask_translation` wraps its `chat_json` call in `server_default_calls()`.
- Cost effect: the owner's server pays for proofreading and translation even when the job owner brought
  an upstream; moving the cost back would need a per-user caption track, which nobody asked for.
- Tests: `tests/test_own_upstream_captions.py` (four: proofread on server models, translation on server
  models, block restores provider and keeps user, block restores after exception).
## 2026-12-25 (UTB-682-6: in a browser tab the owner picks how much is read aloud)

- `js/phone/logic.js`: `HEAR_LABELS` (Off, Short, Medium, Full) and `HEAR_HELP` (the one line each level shows, the
  same words as the phone app's Settings screen). Slice 6 of 8 of UTB-682; the browser side of the phone Settings
  selector, so the extension's tab (the plan's `phone-research` row, "Same") needs no code of its own.
- `js/phone/main.js`: `buildHear()` and `paintHear()` next to the ask bar. A `div.toggle.wide` (`role="group"`,
  `aria-label="Read answers aloud"`) with the four `button.seg` and the help line under it is built only when
  `hasVoice()` is false — a plain browser tab or the extension's tab; with the phone app around nothing is added and
  the app's Settings stays the only selector. A click calls the page's `setSpokenDetail(level)` (UTB-1121-4: stores
  it, remembers it, stops the audio when Off), which repaints the mark, so a level the shell sends lands on the page
  too. The first paint shows the level the page started with (`?spoken=`, the saved level, else Medium) and the mark
  is the level the next question sends, so a level the page does not know is never shown as chosen. No new CSS: the
  existing `.toggle.wide` / `.seg` and `.muted .small` rules carry it.
- Tests: `tests/js/hear-selector.test.mjs` (seven: the four choices with the current one marked, no selector with the
  phone app around, Full marks and posts `spoken_detail full`, Off stops the playing audio and posts `off`, Short
  while a question waits changes only the next question, a refusing storage keeps the choice and shows no error, the
  help line follows the level).
- `../ai/CONTRACT.md`: the addendum "Phone research: the browser tab picks how much is read aloud" (UTB-682-6) — the row
  is built only without `UtubotNative.startVoice`, the words are the phone Settings words, a pick is remembered page-local
  and sent as `spoken_detail`, the extension's tab is the `phone-research` row "Same", the TV has no research page. The
  UTB-682-5 "Not in this slice" line and the "Page:" line now point at it.
## 2026-12-25 (UTB-2273: The server keeps the film's source key, so the series and the episode are known)

- `screens.py` `validate_state`: a film's `source_key` is kept when `films.parse_source_key` accepts it
  (`_film_source`), and fills `imdb`, `season` and `episode` from it where the TV sent nothing (a sent value
  always wins; a film key fills `imdb` only). A key that does not parse, or a value that is not a string, is
  dropped like the other optional film facts: the state is stored, nothing is refused. The four key names are
  constants (`FILM_SOURCE_KEY`, `FILM_IMDB`, `FILM_SEASON`, `FILM_EPISODE`).
- `research.py` `_context`: the kept episode list is looked up by `film.source_key` first and `film.id` second,
  so a real TV (whose `film.id` is the derived `f...` id) gets `Season:`, `Episode:`, `Episode name:`,
  `Previous episode:` and `Next episode:` in the context, and the states that carry the key as `id` still work.
- Side effect on a real TV: `playback_subject.subject_of` now keys a series episode
  `film:imdb:<tt>:<season>:<episode>` instead of `film:<film.id>`, so the watch-along subject (and what keys on
  it) is the same across releases of one episode — what `_episode_key` was written for. `public_state` keeps
  `source_key` (an IMDb id is not secret) and still hides `stream_url`.
- Contract: `ai/CONTRACT.md` ("Screen state, frame and asks"), the paragraph of the film's release facts.
- Tests: `tests/test_screens.py` (five: a series key fills the three facts, a film key fills `imdb` only, a sent
  value wins over the key, an invalid or oversized key is dropped and nothing is refused, a state without a key
  is stored as before), `tests/test_research_resolve.py` (one: a real TV's film id and source key get the
  episode lines).
- Not in this slice: using the key to find other episodes (UTB-1097-4). `screen_next.next_episode` still reads
  the title from `film.id`, so the derived `next` of `GET /v1/me/screen` stays empty for a real TV.

## 2026-12-25 (UTB-2234: the gate retries a refused download with the next player client, each try paced)

- `youtube.py`: `CURRENT_PLAYER` (a context variable, default None), `current_player()` and
  `with_player_client(opts)` — the options of the operation the gate is running, with the player
  client merged into any `extractor_args` the caller already has, and unchanged when no player is set.
  Only the gate sets the variable, so no caller and no fake has to carry a player argument.
- `youtube.py`: `YoutubeGate.run` and `run_started` take keyword-only `players` and
  `forbidden_backoff_s`. With no `players` nothing changes (one attempt, `current_player()` is None);
  with them every client is one try in its own paced slot (`_paced`), the player is set around the
  call (before the transfer task is made in `run_started`, so the task and its thread see it), and a
  retryable refusal (`_retryable_via_player`: a `YoutubeBlocked` 403 or a `YoutubeVideoError`
  media 403) leaves the slot and waits `forbidden_backoff_s` on the gate clock — never `time.sleep` —
  before the next try asks for its own slot and pacing. A rate limit, a bot check, a gone, private or
  unavailable video, a network error and everything else surface at once, and a `YoutubeCooldown` from
  a later attempt propagates as it is.
- `youtube.py`: the breakers hear the outcome once, at the end (`_gated`): a success reports ok, a
  final refusal reports as before, an intermediate refusal opens nothing and adds no strike. When
  every player is refused the last error is raised. `run_started` retries only a refusal before
  `started()`, and awaits the task of the attempt that started (`tasks[-1]`, not the first).
- Not yet used by a caller: `retry_forbidden` and its two callers stay until UTB-513-2/3/4 move them.
- Tests: `tests/test_gate_player_retry.py` (ten: no players runs once with no player, a refusal is
  retried after the backoff, every try is paced, the breaker is told once, a rate limit and a private
  video are not retried, the last error is raised, `run_started` retries only before the transfer
  starts, cancelling during the backoff frees the slot, `with_player_client` merges options).

## 2026-12-25 (UTB-407-2: a refused YouTube download is one "YouTube refused" row in the ledger)

- `cuts.py`: `CutService._forbidden_refusals` — the request ids whose download YouTube refused (HTTP
  403) and that wait for the TV's own captions. In memory only: a server restart during the wait
  loses it, and the cut then ends through `_fail` as an ordinary failure row (the restart ends the
  wait anyway because the build task is gone).
- `cuts.py`: `_wait_for_client_captions` adds the id to the set where the day counter was (the
  counter stays until UTB-407-3 retires it), removes it when the TV's captions arrive and writes one
  ledger row with the category `youtube-refused` (guarded like the failure rows: a missing ledger
  writes nothing, a raising `record` logs a warning and the build carries on), and removes it when
  the request is dismissed (the loop check or the cancellation of the build task).
- `cuts.py`: `_fail` — when the request is in the set it removes it and passes
  `category=CATEGORY_YOUTUBE_REFUSED` to the row it writes, so the failure that ends the wait is
  that one row and not a second one; the early return for a missing or dismissed request also
  discards the id, so a dismissed request leaves no stale entry and no row.
- The category is given explicitly: the final failure text ("YouTube refused the server and the TV
  sent no captions within N s.") maps to no `youtube-refused` pattern, so without it the row would
  be sorted as `transcript`.
- Tests: `tests/test_cuts_api.py` (`TestForbiddenTranscriptFallback`: the recovery test asserts one
  `youtube-refused` row linking to the transcript job, the no-captions test asserts exactly one row
  carrying the failure text, the dismissed test asserts no row and an empty set).

## 2026-12-25 (UTB-407-1: a cut that fails shows up in the admin error ledger)

- `cuts.py`: `CutService.__init__` takes `ledger: LedgerService | None`; `_fail` records one row in the
  error ledger (component `cut`, operation `cut`, video id, the failure message, `job_id=<id>` detail).
  A dismissed cut writes no row; a ledger fault is logged and swallowed so the cut failure is never hidden.
- `app.py`: passes the `ledger` to the `CutService` constructor.
- Tests: `tests/test_cuts_api.py` class `TestCutLedger` (five: refused cut, busy model, unexpected error
  flagged for triage, dismissed cut writes no row, ledger fault does not hide the failure).

## 2026-12-25 (UTB-682-5: a spoken cue sets how much is read back)

- `config.py`, `config.example.toml`, `ai/settings/server_schema.json`: `spoken_short_cues` (default
  `["briefly", "in short", "quickly", "kısaca"]`) and `spoken_full_cues` (default `["in detail", "tell me
  everything", "read it all"]`), both lists, live settings like `chatter_phrases`.
- `research_spoken.py`: `spoken_cue(text, rc)` — `(level, rest)` when the text starts or ends with a cue of either
  list (ignoring case and extra spaces, longest cue wins, a cue in the middle is no cue); `_cue_in` does the matching.
- `research.py` `submit`: after `resolve_mode`, the cue is read from the cleaned words as asked (never from the text
  the speed step already cleaned, so "briefly" still chooses Quick mode); when one is found and the request's level is
  not `off`, that level is stored with the task; the text also loses a spoken cue the speed step left ("in detail").
  The cache key still uses the text without cues. `off` is never overridden; a cue-only question keeps the default
  question and still sets the level; `raw_question` keeps the owner's exact words.
- Tests: `tests/test_research_spoken.py` (nine: start/end cues found and removed, full cues, longest wins, middle is
  no cue, case and spaces, none, empty lists), `tests/test_research_levels.py` (five end to end: the view reads the
  full text and the next question is back at the request's level, a short cue still chooses Quick mode and the short
  text, off is never overridden, a cue-only question keeps the default question, `raw_question` keeps the cue words).
## 2026-12-25 (UTB-2173: A watched cut and its scene descriptions on an own upstream stay private)

- `watch/service.py`: `cut_cache_key` hashes `f"{video_id}|{version}|{model}|{thash}|watched|{desc_key}{cache_scope()}"`, so a server watched cut keeps its key and an own-upstream build is stored and read under its caller's scope alone; the `INSERT INTO cuts` writes `row["user"] if own_upstream_active() else None` (the column UTB-423-4 added).
- `_describe` reads no stored `scene_descriptions` row while an own upstream is active, so `existing` is `None` and the whole video is described as for a first build. `_store_description` returns at once for the same caller, before `_store_labels` and the insert, which covers all three call sites (the partial-answer callback, the final store and the store in `build`): no `scene_descriptions` and no `scene_labels` row is written. The description stays in the build (`_describe` returns `result.tdt`), which is all the build needs, and the readers that pick a description of a video by video alone (`cuts.py`, `studio.py`, `studioroutes.py`, `watchalong/prewatch.py`) never see one made on an own upstream.
- A describe failure on the own upstream raises `CutRefused("Watched could not describe the video: ... Use Quick instead.")` exactly as today, stores nothing partial and is not retried. An interrupted own-upstream build starts the description again, since there is no stored partial to resume from.
- Cost: a second preset on the same video by an own-upstream user describes the video again (the server default reuses the stored descriptions); it is the user's own spend.
- Tests: `tests/test_own_upstream_cache_watched.py` (new, three): the owner's watched cut is stored under `owner` with no `scene_descriptions` and no `scene_labels` row while the partner's build of the same preset describes the video itself and stores `user` NULL; the partner builds first and the owner's second preset still describes on `Bearer pk-owner`; the watched cut key equals the server key unbound and differs while a caller is bound. `tests/test_cuts_watched.py` and `tests/test_cuts_api.py` stay green.
- Parity: server only, the TV, the phone and the extension use the same cut routes (`user-provider` row of `ai/BROWSER_EXTENSION_PLAN.md`). Not in this slice: the admin cut studio views of `scene_descriptions` (they show nothing for an own-upstream build, which is the intent) and the quick cut path (UTB-423-4).
## 2026-12-24 (UTB-1093-4: the taste profile is recomputed daily and after events)

- `taste_profile.py`: `TasteService` gains the schedule. `daily(now)` runs `recompute_due` in a thread and returns how
  many profiles were recomputed; `bind(loop)` stores the server's event loop; `mark(user)` schedules one debounced
  recompute after `[taste] debounce_s`, safe from any thread, and marks the user dirty when an event arrives during a
  wait or a run so one more run follows. `_start`, `_after_debounce` and `drain` manage the tasks; a failed run is
  logged and picked up by the next daily pass. `recompute_due` wraps each user's compute so one failure does not stop
  the others. The defect from the branch is fixed: `mark` treats a present key (task or `None`) as scheduled, so two
  marks before the loop turns schedule one run, not two.
- `stremio_library.py`: `FilmsLibrary.run` calls `taste.daily()` after the episode pass, inside its own `try`/`except`
  so a failed taste pass does not stop the Stremio refresh; `refresh` calls `taste.mark(user)` after storing the payload.
- `film_progress_routes.py`: after `StremioStateSync(svc).kick_progress(user.name)` in `PUT /v1/films/progress`, add
  `svc.taste.mark(user.name)`.
- `film_state_routes.py`: after `StremioStateSync(svc).kick(user.name)` in both `PUT /v1/films/states` and
  `DELETE /v1/films/states/{title_id}`, add `svc.taste.mark(user.name)`.
- `app.py`: the lifespan calls `svc.taste.bind(asyncio.get_running_loop())` after creating the library task, and
  `await svc.taste.drain()` on shutdown after draining the assessor.
- Tests: `tests/test_taste_schedule.py` (new, 14): the daily pass recomputes only due profiles and survives one failing
  user; a significant event schedules one debounced recompute, safe from a worker thread, and says so when no loop is
  bound; an event during a run reschedules it; two marks before the loop turns schedule one run; a failed run is not
  repeated until the next event or day; no schedule when the feature is off; the progress, state and clear-state routes
  mark the user; the Stremio refresh marks the user; the library loop survives a failing taste pass.

## 2026-12-24 (UTB-669: opening check)

- `research.py`: the spoken line is checked for its opening and asked once more when it opens with what is
  playing. `OPENING_RE` matches "you are watching", "you're watching" (straight or curly apostrophe), "this is
  the/an episode, video or film" at the start of `spoken`; a name of at least `MIN_NAME_CHARS` characters counts
  as a problem when it stands as a whole word of the first sentence with its capitals kept, so a film called "Her"
  does not reject the pronoun "her". `_names_for` takes those names from the screen (the `title` of a player
  screen, `film.name` then `title` of a film screen; no other screen carries one), drops them when the question
  asks for the title (`IDENTITY_RE`) or already names one, and reads the viewer's own words
  (`row["raw_question"]`), not the resolver's question, which may carry the title he never said.
- `_write` gains `names`: on the first attempt only it reads the opening before the language and consistency
  checks and asks again with `OPENING_PROBLEM` in the repair note (step "Rewriting the answer"); the second
  answer is always kept, so a repeated opening goes out with one log line `research opening kept: <task id>` and
  never a third call. A give-up, the fixed wording of a film with no picture and a chatter line (which the
  pipeline answers before the writer) are never asked again for it. `_pipeline` computes the names once and
  passes them to both write calls, the first answer and the round after a give-up.
- `PROMPT_PARTS` gains the two pattern sources, `OPENING_PROBLEM` and `MIN_NAME_CHARS`, so a changed rule
  changes `PROMPT_VERSION` and an answer checked by the old rules is not served from the cache.
- Tests: `tests/test_research_opening.py` (new, 16): the stock openings and the title in the first sentence are
  problems, the pronoun and a two-character name are not, a name with an apostrophe is matched; the names of a
  browse screen, of a question that asks the title and of a name the question carries are none; the writer is
  asked twice and the second answer is kept, a repeated opening is kept with its log line, a model error on the
  repeat keeps the first answer, both write calls get the same names, and the rule moves `PROMPT_VERSION`.
## 2026-12-24 (UTB-1078-8: Send after in the phone Settings)

- `phone/.../voice/VoiceSettings.kt`: `sendAfterS` (default `DEFAULT_SEND_AFTER_S` 3, `MIN_SEND_AFTER_S` 0 sends at once,
  `MAX_SEND_AFTER_S` 10 — the page's `SEND_AFTER_DEFAULT_S`, `SEND_AFTER_MIN_S` and `SEND_AFTER_MAX_S`), stored as
  `send_after_s` and clamped on read, so a value outside the range from an older build cannot reach the page;
  `clampSendAfter` and `sendAfterLabel` ("At once" at 0, else the seconds).
- `phone/.../shell/Shell.kt`: `sendAfterScript(seconds)` and `PagePort.sendAfter`, guarded like the other calls, so a page
  without `setSendAfter` ignores it.
- `phone/.../shell/PhoneWebScreen.kt`, `phone/.../MainActivity.kt`: the value is a `PhoneWebScreen` parameter held by
  `ShellHolder`, sent on every change (`LaunchedEffect(sendAfterS)`) and again in `onPageFinished`, because a reload makes
  the page forget it; a page that never gets it keeps its own default of 3 s (UTB-1078-5).
- `phone/.../ui/SettingsScreen.kt`: the "Send after" slider with its help line under Spoken answers, saved like the Prompt
  timeout slider, and its row in the settings search (`SEND_AFTER_HELP`, the "Voice" section).
- `phone/.../screenshotTest/ScreenPreviews.kt`: `SETTINGS_HEIGHT_DP` 2708 -> 2850, so the pinned Settings picture still shows the
  whole screen (the new row is 141 dp); the two references were written by `screenshotUpdate` and the rest are untouched.
- Not in `ai/settings/schema.json`: a setting of this phone app only, not a synced one. No server change, no contract change
  (the wire is UTB-1078-4/-5, `ai/CONTRACT.md` "Send after").
- Tests: `PromptTimeoutTest` (`sendAfterDefaultsToThreeSecondsAndSurvivesASave`, `aStoredSendAfterIsClampedToTheRange`,
  `theSendAfterLabelIsAtOnceAtZeroAndSecondsOtherwise`), `ShellTest` (`sendAfterReachesThePageAsSeconds`),
  `AppSettingsStoreTest` (`savingTheVoiceSettingsKeepsTheSendAfterOfTheAppStore`: the two stores read one file, so saving the
  app settings keeps the send-after). The whole phone unit test suite passes.
- Assumption: the slider saves when the drag ends (like the Prompt timeout slider on main) and needs no page reload, since a
  later `setSendAfter` re-times the next question (`ai/CONTRACT.md`, UTB-1078-5).

## 2026-12-24 (UTB-1093-3: storage for the taste profile)

- `db.py`: five tables added to `SCHEMA` (`taste_profiles`, `taste_exclusions`, `taste_prefs`,
  `taste_title_meta`, `taste_meta_state`) and `TASTE_META_COLUMNS` (`languages`, `cast_names`, `type`)
  added to `taste_title_meta` next to the `film_prefs` call — all additive, so an existing database
  gains them on open without loss (`test_db_migrations.py` stays green).
- `taste_profile.py`: `TasteService` — `inputs`/`stored`/`enabled`/`exclusions`/`recompute`/`clear`/
  `set_enabled`/`set_exclusions`/`users`/`due`/`recompute_due`. `recompute` writes one row in one
  transaction and logs only the source counts, never the profile; a user with no data gets a stored
  empty profile; the switch off keeps the stored row but `enabled` is false. `llm` and `meta` are
  stored for the later slices (the daily pass, the writer); nothing calls the service on a schedule
  and no route exposes it yet.
- `app.py`: `Services.taste` and `svc.taste = TasteService(cfg, svc.db, svc.llm)` after the research
  service.
- Tests: `tests/test_taste_store.py` (new, twelve): the recompute stores the profile and brief,
  exclusions are per user and leave the stored profile, clear forgets it, the switch off keeps the
  row but says disabled, a missing row is `None` and never raises, the profile is never logged in
  full, an empty user still gets a stored profile, `due` and `recompute_due` follow `max_age_s`, an
  old database gains the tables and columns, and the app wires `svc.taste`.
## 2026-12-25 (UTB-2129: the answer writer reads the whole captions of the title that is playing)

- Ported from `origin/conduktor/UTB-1129` (PR 651) by hand onto today's `research.py` (the branch was
  "applies cleanly: not tested" and predates ~850 lines here). The other-episodes wiring (`_series_episodes`,
  `max_other_episodes`, `Episode`) is UTB-1097-4 and is **not** in this slice: `stable_context` is called with
  `episodes=[]`, `max_other=0`.
- `research.py`: `_write_alias(quick)` names the alias the writer call runs on (`quick_model`/`accurate_model`,
  else `[llm.summary]`/`[llm.answer]`). `_title_lines(video, fetch, split, no_future)` reads
  `transcripts.cached`, splits the segments at the position bucket into `(before, after)` by segment **end**,
  fetches once through `transcripts.get` only in accurate mode on the `player` screen (`NoCaptions`/`YoutubeError`
  → no lines, never retried in the question), and treats a transcript with text but no segments as after the
  position (dropped for watch-along). `_stable_captions(state, quick, alias, no_future)` sizes the block to
  `budget_chars(window, share, answer_reserve_tokens, chars_per_token)`, the window from `context_windows[alias]`
  else `context_window_default`, and returns `NO_CAPTIONS_NOTE` / `BUDGET_NOTE` / the block. `_log_prompt` writes
  `research prompt: task= estimated_tokens= stable_prefix_chars= stable_prefix_set=` (never the text).
- `_pipeline` computes `stable` once, gated by `about_screen`, and passes it to both `_write` calls (the first
  round and the give-up round); `_write`/`_write_prompt` take a keyword-only `stable` and put it first, before
  `Question:`. A watch-along (`no_future`) never gets a line after the pause.
- `config.py` / `config.example.toml`: five `ResearchConfig` fields after `context_max_chars`
  (`context_share` 0.6, `quick_context_share` 0.3, `answer_reserve_tokens` 8000, `context_window_default` 100000,
  `context_windows`); the example shows `context_windows = { "utubot" = 1048576, "heavy" = 1048576 }` (the gateway
  declared 1,048,576 for these aliases, UTB-1097) and notes the real values live in the owner's own config.
- `ai/CONTRACT.md`: new subsection "Phone research: whole captions in the context (addendum, UTB-1097)".
- Tests: `tests/test_research_context.py` gains thirteen async tests (whole captions before the question; identical
  prefix in one bucket; the twist only inside the fence; quick < accurate share; the two notes; the alias window;
  fetch in accurate mode only; watch-along drops the after lines; untimed text fenced and dropped; a non-screen
  question carries none; the give-up round sends the same block; the log line has the size and never the text).
- Two `tests/test_research_resolve.py` assertions were relaxed from `startswith("Question:")` / first-line equality
  to containment: the stable block (here `NO_CAPTIONS_NOTE`, the SG-1 fixture stores no captions) now precedes
  `Question:` by design, so the old prompt-shape pin no longer holds; the tests still check the resolved question
  reaches the planner and writer.
- Known, not from this change: `tests/test_research_language.py` (18) and `tests/test_research_tools.py` (1) were
  reported failing on main at `08e0db8d`; on this branch (newer) they pass and are untouched here.

## 2026-12-25 (UTB-2129: the answer writer reads the whole captions of the title that is playing)

- Ported from `origin/conduktor/UTB-1129` (PR 651) by hand onto today's `research.py` (the branch was
  "applies cleanly: not tested" and predates ~850 lines here). The other-episodes wiring (`_series_episodes`,
  `max_other_episodes`, `Episode`) is UTB-1097-4 and is **not** in this slice: `stable_context` is called with
  `episodes=[]`, `max_other=0`.
- `research.py`: `_write_alias(quick)` names the alias the writer call runs on (`quick_model`/`accurate_model`,
  else `[llm.summary]`/`[llm.answer]`). `_title_lines(video, fetch, split, no_future)` reads
  `transcripts.cached`, splits the segments at the position bucket into `(before, after)` by segment **end**,
  fetches once through `transcripts.get` only in accurate mode on the `player` screen (`NoCaptions`/`YoutubeError`
  → no lines, never retried in the question), and treats a transcript with text but no segments as after the
  position (dropped for watch-along). `_stable_captions(state, quick, alias, no_future)` sizes the block to
  `budget_chars(window, share, answer_reserve_tokens, chars_per_token)`, the window from `context_windows[alias]`
  else `context_window_default`, and returns `NO_CAPTIONS_NOTE` / `BUDGET_NOTE` / the block. `_log_prompt` writes
  `research prompt: task= estimated_tokens= stable_prefix_chars= stable_prefix_set=` (never the text).
- `_pipeline` computes `stable` once, gated by `about_screen`, and passes it to both `_write` calls (the first
  round and the give-up round); `_write`/`_write_prompt` take a keyword-only `stable` and put it first, before
  `Question:`. A watch-along (`no_future`) never gets a line after the pause.
- `config.py` / `config.example.toml`: five `ResearchConfig` fields after `context_max_chars`
  (`context_share` 0.6, `quick_context_share` 0.3, `answer_reserve_tokens` 8000, `context_window_default` 100000,
  `context_windows`); the example shows `context_windows = { "utubot" = 1048576, "heavy" = 1048576 }` (the gateway
  declared 1,048,576 for these aliases, UTB-1097) and notes the real values live in the owner's own config.
- `ai/CONTRACT.md`: new subsection "Phone research: whole captions in the context (addendum, UTB-1097)".
- Tests: `tests/test_research_context.py` gains thirteen async tests (whole captions before the question; identical
  prefix in one bucket; the twist only inside the fence; quick < accurate share; the two notes; the alias window;
  fetch in accurate mode only; watch-along drops the after lines; untimed text fenced and dropped; a non-screen
  question carries none; the give-up round sends the same block; the log line has the size and never the text).
- Two `tests/test_research_resolve.py` assertions were relaxed from `startswith("Question:")` / first-line equality
  to containment: the stable block (here `NO_CAPTIONS_NOTE`, the SG-1 fixture stores no captions) now precedes
  `Question:` by design, so the old prompt-shape pin no longer holds; the tests still check the resolved question
  reaches the planner and writer.
- Known, not from this change: `tests/test_research_language.py` (18) and `tests/test_research_tools.py` (1) were
  reported failing on main at `08e0db8d`; on this branch (newer) they pass and are untouched here.

## 2026-12-25 (UTB-2078: a cut built on a user's own upstream stays out of the shared cut menu)

- `db.py`: `CUTS_COLUMNS` gains `"user": "TEXT"` — nullable and additive, so `test_db_migrations.py`
  stays green and a rollback needs no step. NULL is every cut the server made and every row that
  exists today.
- `cuts.py`: `_cache_key` hashes `f"{video_id}|{version}|{model}|{thash}{cache_scope()}"`, so a server
  cut keeps its key and an own-upstream build is stored, read and led (`_inflight`) under its caller's
  scope alone. Both `INSERT INTO cuts` statements (the build and `_store_adjusted`) write
  `row["user"] if own_upstream_active() else None`. The four readers that choose a stored cut by
  video, version and model — `_ready_cut`, `_release_sibling_cut`, `_adjust_offer`, `_adjust_source` —
  now read `user IS NULL`; the two delivery reads by `cache_key` are not filtered, the key already
  carries the scope. A build refused or failed on the own upstream writes no row (nothing is written
  before the check step, as before), and a request that finds no shared cut builds one on the
  caller's upstream once. A user without an upstream is unchanged.
- Follow-ups, not in this slice: the watched cuts and their scene descriptions (UTB-423-5), the admin
  cut studio (`studio.py`, which lists every cut of a video for the owner), the repair job
  (`repair_near_full`) and a build resumed after a restart (`start`), which runs with no caller bound
  and so on the server's model.
- Tests: `tests/test_own_upstream_cache_cuts.py` (new, six): the owner's cut reaches the owner alone
  while the partner builds their own on the server; an own-upstream caller is not served a server cut
  (the last call carries their own key); an own-upstream cut of another release is neither offered as
  `adjust_from` nor carried over, while the server's still is; the `user` column is added to an old
  database; the server's cut key does not change. All six fail on the previous revision.
## 2026-12-25 (UTB-2073: the server voice reads the level the task was asked with, and the whole Full answer)

- `research.py`: all three places that start a voice now read the text of the level the task was asked with,
  through `spoken_for(answer, spoken_detail)`: `run_one` after the answer is stored, the cached path `_reuse`
  and the restart path `resume_speech` (which now selects `spoken_detail` too). Before, all three read the
  stored `spoken` short line, so a `full` ask got the one-line voice.
- `research.py` `_reuse`: the earlier MP3 is copied only when the asked level and the earlier task's level read
  the same text (`new_text == old_text`); otherwise a voice is made for the asked level. An answer stored
  before the levels read as its short line at every level, so such a copy is still correct.
- `config.py`, `config.example.toml`, `ai/settings/server_schema.json`: `tts_max_chars` default 2000 -> 6000
  (`spoken_full_max_chars`), the cap `attach_levels` already stores the levels with, so the `full` level is
  read to its end and the voice cut `spoken[: tts_max_chars]` no longer bites; a smaller owner value still
  cuts at a sentence end with "There is more on the page."
- `ai/CONTRACT.md`: the "Server speech" bullet now says the job reads the asked level's text and a cached
  answer copies the file only when both levels read the same text (review r1, UTB-2086 finding 1).
- Tests: `tests/test_research_levels.py` gains nine tests in its voice section — short says only the short line, the default
  (`medium`) says the medium text (review r1, finding 3), full says every sentence, a text longer than 2000 is
  spoken to its last sentence, a cached answer with the same level copies the voice, a cached answer with
  another level makes a new voice, a restart makes the voice again from the asked level, a failing service
  marks the speech failed, and `tts_max_chars >= spoken_full_max_chars`. Six of them fail on the previous
  revision; the `medium` test guards the default level's voice content. Two assertions in
  `tests/test_research.py` name `spoken_detail="short"` because the default `medium` now adds the card caption.
  Slice 4 of 8 of UTB-682 (the voice-level slice UTB-1963 promised).

## 2026-12-25 (UTB-2056: review r1 — the scoped triage read in the summary, and Retry after an own-upstream failure)

- `content.py`: `_title_question` reads `WHERE video_id=? AND instr(topics_hash, CACHE_SCOPE_MARK)=0`, the same guard
  `batch.py` already had. Without it a server-default `GET /v1/videos/<id>/summary` could pick an own-upstream
  caller's scoped triage row (`LIMIT 1`, no ordering) and put their `title_question` in the shared prompt — the leak
  the scope was added to stop, through `_focus`/`_generate`.
- `assess.py`: the tier2 key is `(cache_scope(), video.video_id)` instead of `video.video_id + cache_scope()`. The
  video id stays the key's second item, so `TaskRegistry.forget_video` (the Retry button, `artifacts.retry`) clears a
  scoped failure like a bare one; the scope still keeps one caller's failure from suppressing the next's.
- Tests: `tests/test_own_upstream_cache_assess.py` gains three (the summary title question skips a scoped row, the
  shared panel prompt carries no scoped question, Retry clears an own-upstream and a server analysis failure). All
  three fail on the previous revision. Full backend suite 4238 pass, `ruff check`/`ruff format --check` clean,
  `sh scripts/check.sh --base origin/main` ends `check: pass`.
## 2026-12-24 (UTB-1078-7: a spoken cancel or stop)

- `web/ui/js/phone/main.js`: `queueAsk` drops a spoken `cancel` or `stop` (the whole turn, `isCancelWord` from slice 4)
  before `turnCheck`: it takes the onset the turn carries and calls the new `cancelByVoice`, which stops whatever there
  is in order — `cancelAnswer` (a held question, a running answer, or a question on its way, slice 6), then `silenceAll`
  while `playback.active()` (the voice of a finished answer that is playing stops too) — and says "Nothing to cancel"
  when there was nothing to stop. A typed "cancel" and a longer spoken sentence ("stop the music") stay ordinary
  questions. Slice 7 of 8 for UTB-1078.
- `web/ui/js/phone/logic.js`: `NOTHING_TO_CANCEL_NOTICE = "Nothing to cancel"`.
- `ai/CONTRACT.md`: one bullet under the cancel addendum (UTB-1078-1).
- Tests: `tests/js/grace-page.test.mjs` gains five tests (a spoken cancel during the wait sends nothing and is not asked;
  a spoken stop cancels the running answer once and posts no question; nothing to cancel says "Nothing to cancel"; a
  spoken stop while the answer's audio plays stops the audio; a typed "cancel" and a spoken "stop the music" are ordinary
  questions — the typed one typed in the ask field, since the bridge's ask is always a voice turn).
  `node --test tests/js/*.test.mjs` passes (288 tests).

## 2026-12-25 (UTB-2022: "Follow my setting" is renamed to what it follows)

- `web/ui/js/phone/watchlogic.js`: new export `FOLLOW_DEFAULT_LABEL = "Server default"`.
- `web/ui/js/phone/watchalong.js`: the persona form's `choice` (depth and strategy selects) now uses that constant
  for the empty option, so the label names what it actually follows — the server default from
  `GET /v1/me/watch/settings`, which no page can change yet. A settings card is a later feature.
- Tests: `tests/js/watchalong.test.mjs` gains one test (the constant reads "Server default"; `watchalong.js` no
  longer contains "Follow my setting"). `node --test tests/js/*.test.mjs` passes (283 tests).
## 2026-12-24 (UTB-669: answer-first writer prompt)

- `research.py`: `WRITE_SYSTEM` gains one paragraph before the block types — answer the question he asked, about the
  moment he started speaking, in the first sentence; never open with what he is watching; never restate the title,
  season, episode or position unless the question asks for them; no episode summary and no encyclopedia entry unless
  the question asks for it. The document hint is now a short lead paragraph that holds the answer, then `##` sections
  only where the question needs them (for example Key facts as a table or list, People or places involved); "What
  you're seeing", "Background" and "Why it matters" are out. `SPOKEN_RULE` and every other pinned rule are untouched
  (the spoken sentence belongs to UTB-682-2).
- Styles: `ACCURATE_STYLE` is "Be compact: lead with the answer, then only the detail that helps it; never pad to reach
  a length."; the document styles no longer ask for a range to fill — `QUICK_DOCUMENT_STYLE` and
  `ACCURATE_DOCUMENT_STYLE` are built from `QUICK_DOCUMENT_WORDS_MAX = 300` and `ACCURATE_DOCUMENT_WORDS_MAX = 900` as
  "As short as the answer allows, at most N words.". `QUICK_STYLE` stays.
- `PROMPT_VERSION`: a 12-character sha256 computed once at import from the parts named in `PROMPT_PARTS`
  (`WRITE_SYSTEM`, the four styles, `REPAIR_NOTE`), never a number to remember to bump, and the last element of the
  list `cache_key` hashes. A prompt change now misses the cache instead of serving an answer written by the old prompt
  for up to `cache_ttl_s`; UTB-669-2 and UTB-682-2 add their parts to `PROMPT_PARTS`.
- Tests: `tests/test_research_prompt.py` — nine tests (the answer-first paragraph, no episode restatement, no stock
  document sections, no length to reach in the document styles, the pinned rules still in the prompt, the version is
  the hash of the parts and moves when a part moves, the cache key moves with the version, a patched version starts a
  new run). The two `tests/test_research.py` assertions that pinned "400 to 900 words" and "120 to 300 words" now
  check the new constants. The research suites, `ruff check` and `ruff format --check` pass.

## 2026-12-24 (UTB-1093-2: the taste brief and the question gate)

- Ported from UTB-1101 into `taste_profile.py`: `brief(profile, cfg)` builds a short plain-text brief for the model —
  kinds, genres and languages; usual part of the day and device; series in progress with their share; finished
  recently; abandoned; liked and disliked; rising and falling titles — cut on a sentence boundary, at most
  `brief_max_chars`, never mid-word; an empty profile gives `""`. `_has_cue` matches a cue as whole words only
  (`wann` does not match inside `wanna`), case-folded with spaces collapsed, blank cues skipped. `wants_taste(question,
  cfg, question_class=None, preset=False)` is the gate: off when `cfg.enabled` is false, never for a scene, factual or
  visual class, true on a taste cue from `cfg.cue_words` (any language), false on a factual cue alone, else the preset
  flag or a class in `TASTE_CLASSES`. `TASTE_CLASSES` and `SCENE_CLASSES` added as module constants. The question text
  is lowercased once, so a very long question costs linear work. Slice 2 of 10 for UTB-1093; the gate is not used by
  an answer yet (slice 6).
- Tests: `tests/test_taste_profile.py` gains `TestBrief` (fits the limit and is plain sentences, cut on a sentence
  boundary, empty profile gives an empty brief) and `TestRelevanceGate` (taste questions use the brief, parametrised;
  factual questions never do, parametrised; whole-word cues only; a recommendation wins over a factual cue; a factual
  cue alone is not taste; a preset question counts; the switch turns the gate off; a blank cue never matches). The
  suite (45 tests), `ruff check` and `ruff format --check` pass.
## 2026-12-25 (UTB-1097-1: the whole-captions block of a title)

- `research_context.py`: new pure builder for the stable context block — the whole captions of the playing title before
  and after the viewer's position, plus other episodes of the series, sized to the answering alias's window. The fill
  order is the lines before the position (oldest dropped first with `CUT_NOTE` when lines are left out), then the lines
  after the position inside a spoiler fence headed `AFTER_HEAD`, then other episodes (previous first, each group nearest
  first) at most `max_other`. The whole text never passes `budget`; a budget too small for any line gives the empty
  string. The same inputs give the same text (a stable prefix the provider's prompt cache can reuse). Sizes are
  estimated with the project's `chars_per_token`, as `content.py` does. Dataclasses `CaptionLine` and `Episode`;
  functions `budget_chars`, `row`, `before_block`, `after_block`, `episode_block`, `stable_context`. No network, no
  database, no model; nothing imports it yet (UTB-1097-2 connects it to the writer). First of five slices for UTB-1097.
- Tests: `tests/test_research_context.py` — thirteen pure tests (budget maths, three-hour transcript in a million-token
  window, small window drops oldest, fill order, spoiler zone never read into before text, other episodes capped and
  ordered, cut note only when lines are left out, quick vs accurate budget, cap keeps nearest episode) plus three new
  ones (nothing gives empty string, `max_other` zero adds no episode, an episode without lines adds no heading).
## 2026-12-24 (UTB-1085-2: the writer sees the browse list)

- `research.py`: new constants `BROWSE_LIST_MAX_CHARS` (1500), `BROWSE_TITLES_MAX` (6), `BROWSE_ROWS_SHOWN_MAX` (8).
- New function `browse_text(state)`: reads the section, filter, film page detail, focused row, and the rows with their cards
  (title, kind, year, rating, progress, focused marker); the focused card goes first in each row; cut at 1500 characters.
- `_context`: after the "Visible cards" line, appends the browse text when it is not empty.
- `screen_key`: for a non-player, non-film screen with rows or section, appends a 12-char hash of the stored rows and section
  so two different home pages get different cache keys.
- `_context_step`: when rows exist, the step text ends with ", N rows" (N = number of rows).
- `ai/CONTRACT.md`: bullet under the browse addendum — the answer context lists the section, filter, film page, and rows with
  their cards; the cache key follows the rows.
- Tests: `tests/test_research_browse.py` — browse_text lists section, rows, cards and focus; marks the focused card and puts
  it first; is cut at the limit and empty without rows; survives a row list with no usable card; the writer gets the rows when
  the question is about the screen; the context step shows the row count; the screen key changes with the rows; an old client
  without rows gets the same context; browse_text includes filter, detail and focused row. Slice 2 of 10 for UTB-1085.
## 2026-12-25 (UTB-1980: a device-only settings key)

- `tests/test_settings_schema.py`: `context_menu_keys` (which colour keys open the menu on this TV) joins `DEVICE_ONLY`, so it stays out of
  `ai/settings/schema.json` and the server's list agrees with the TV's. No schema, endpoint or sync change.

## 2026-12-24 (UTB-1078-6: Cancel a running answer, the Cancelled state)

- `web/ui/js/phone/main.js`: `cancelAnswer` now stops a running answer as well as a held question — it ends the long poll
  (`app.token += 1`), silences the voice and queued remarks, drops the view and posts
  `POST /v1/me/research/{id}/cancel` (`cancelTask`), which says "Cancelled" only when the server agreed and
  "Could not cancel" otherwise. A Cancel pressed while the question is still on its way (`posting > 0`, no id yet) sets
  `cancelOnAccept`, says "Cancelling", and `ask` cancels it the moment its id comes back. The finished states
  (`watch`, `showDocument`, `renderNode`, `currentView`) use `isFinished`, so a `cancelled` answer ends the poll and reads
  "Cancelled" instead of "Working" for ever; the answer and document views show one "Cancelled" line and a Cancel button
  only while the run is not finished. Slice 6 of 8 for UTB-1078.
- `web/ui/phone.css`: `.cancel-run` (the Cancel button under the steps).
- `ai/CONTRACT.md`: bullets under the cancel addendum — Send after reaches the page through `setSendAfter`, a spoken or
  typed question (also a follow-up) waits it with a Cancel, `cancel()`/`setSendAfter()` before ready are kept for `ready()`,
  Cancel drops a waiting question and cancels a running answer and says "Cancelled" only when the server agreed; phone page only.
- `ai/BROWSER_EXTENSION_PLAN.md`: the `phone-research` row notes the "Send after" grace with a Cancel and that a running
  answer can be cancelled.
- Tests: `tests/js/grace-page.test.mjs` — one Cancel stops a held question and the running answer together, a cancelled
  answer shows exactly one Cancelled and no Working, a cancelled task in a session thread reads Cancelled, Cancel while the
  question is on its way cancels it when its id comes back, and a cancel the server refuses does not claim Cancelled.
  `node --test` passes 273 of 273.
## 2026-12-25 (UTB-1963: an answer carries its short, medium and full spoken text, and the task shows the level it was asked with)

- `research_spoken.py`: new `attach_levels(answer, rc, cap)` — stores `build_levels` under `spoken_levels` in the
  answer when the short line is not empty, and leaves the answer as it is otherwise.
- `research.py` `run_one`: one `attach_levels(answer, rc, rc.tts_max_chars)` call before the final `_set(DONE)`, so
  a written, fallback, chatter or language-conformed answer all carry the levels; the cap is the voice limit
  (`tts_max_chars`). A failure inside it is caught: one warning line with the task id and the exception type, the
  answer stored without levels (the view then falls back to the short line).
- `research.py` `client_answer(answer, frame_url=None, detail=DEFAULT_LEVEL)`: the returned `spoken` is
  `spoken_for(answer, level_of(detail))` — the text of the level the task was asked with, `off` reading as medium;
  `spoken_levels` is never sent to a client. `view()` passes `row["spoken_detail"]`; `one()` selects the column.
- The stored `spoken` stays the short line: follow-up context, the session tree, watch along, history, the cache
  (`_reuse` copies the stored JSON with its levels, so one cached answer serves any level) and the spoiler and
  give-up checks keep reading it; an answer stored before this slice has no levels and reads as its short line.
- Docs: `ai/CONTRACT.md` (the "Spoken answers" bullet and the task-view line say the view's `spoken` is the asked
  level's text; history and the session tree keep the short line).
- Tests: `tests/test_research_levels.py` (stored short line plus three levels, the view per level with no
  `spoken_levels` key, off as medium, history short, an old answer without levels, a cached answer serving the
  asked level, a cut full with "There is more on the page.", a spoiler block in no level, a failed `attach_levels`
  leaving the answer and one warning line); one assertion in `tests/test_research_spoiler.py` updated to the view
  showing the medium text. Slice 3 of 8 of UTB-682; the server voice reads the level in UTB-682-4.

## 2026-12-25 (UTB-1962: the phone answer page starts with the spoken-answer level and stays silent when it is Off)

- `web/ui/js/phone/logic.js`: `SPOKEN_DETAIL_KEY`, `spokenDetailOf(value, last)` (an unknown value keeps the level the page
  knew, never the default), `spokenFromSearch(search)` (`?spoken=` of the page address), `startSpokenDetail(search, storage)`
  (the address wins, else the saved level, else the default; a storage that throws counts as nothing saved) and
  `rememberSpokenDetail(storage, level)` (saves a valid level, survives a storage that refuses).
- `web/ui/js/phone/bridge.js`: `setSpokenDetail` keeps the last level on an unknown value and records that one was received;
  `ready()` replays it to the page only then, so a level sent before the page was ready is not lost and the default is never
  sent as if the shell had named a level (the page's own start value from the address survives).
- `web/ui/js/phone/main.js`: the page starts at `startSpokenDetail(location.search, browserStorage())`; `SPEECH_OFF` marks an
  answer no voice will play; with the level off `speakAnswer` makes no sound, `renderDocument` shows the player for a finished
  answer, `updatePlayers` enables its button with "Listen to the answer", and the new `listen` reads `answer.spoken` in the
  phone's own voice once per tap (nothing when the answer has no spoken line). `setSpokenDetail` remembers the level and stops
  what is playing when it turns off; it replaces the inline handler in the `install({...})` call.
- Port of the page part of `conduktor/UTB-1313` (PR 672) onto today's main, by hunks; the shell side that puts `?spoken=` in
  the page address is UTB-1121-5, the server side UTB-1121-3. Watch-along remarks keep their own path (`watchalong.js`), unchanged.
- Tests: `tests/js/phone.test.mjs` (the level and the last known level, a level sent before `ready()`, a bridge that was never
  told a level sends none, a page started with `?spoken=off` stays off, the question carries `spoken_detail` off, a storage that
  throws on read and on write) and `tests/js/phone-off.test.mjs` (the real page with `?spoken=off`: the manual player, its text
  and button, one read per tap in the phone's own voice, no audio source from the server, an answer with no spoken line says
  nothing). `node --test tests/js/*.mjs` passes 283 of 283.
## 2026-12-25 (UTB-423-3: own-upstream triage and deep analysis stay out of the shared caches)

- `assess.py`: imports `cache_scope`/`own_upstream_active`; new `OWN_DEEP_MAX = 200` and `self._own_deep` (own-upstream deep analyses live in memory, the `deep` table has no room for a caller).
- Triage keys all carry the scope: `_enqueue` `qkey` and the `_pending`/`_pending_topics`/`_flush`/`_flush_later` annotations become `tuple[str, str | None, str]`; `_cached_triage`, the `_inflight` key in `assess` and the matching `_run_batch` pop keys, the `_run_batch` INSERT and the `reassess_subscribed` INSERT use `thash + cache_scope()` (the server key stays `thash`, so a batch a user queues never takes another's videos).
- Deep analysis: `_deep` returns `self._own_deep.get((video_id, cache_scope()))` on own-upstream (never the table); `_deep_analysis` stores into `_own_deep` (cleared at `OWN_DEEP_MAX`, like `ASK_CACHE_MAX`) and skips the `INSERT INTO deep` on own-upstream; the tier2 running/failure/start key becomes `video_id + cache_scope()`.
- `batch.py`: `_title_question` reads `WHERE video_id=? AND instr(topics_hash, CACHE_SCOPE_MARK)=0`, so a scoped triage row is never the title question of another user.
- Failure paths unchanged: an own-upstream triage or analysis that fails stores nothing and `_run_batch` still swallows and releases its futures.
- Docs: `ai/CONTRACT.md` — one sentence on the UTB-423-2 bullet naming triage and the deep analysis.
- Tests: new `tests/test_own_upstream_cache_assess.py` (own-upstream triage not stored for others and not read from the shared row, deep analysis kept in memory and bounded, the title question skips a scoped row, the server triage key unchanged). `test_own_upstream_cache_assess.py`, `test_assess.py`, `test_assess_context.py`, `test_transcript_flow.py`, `test_batch.py` pass; `ruff check` and `ruff format --check` clean.

## 2026-12-24 (UTB-1085-1: the server accepts the browse context)

- `screens.py`: new named constants next to `VISIBLE_MAX` — `BROWSE_ROWS_MAX` 12, `BROWSE_CARDS_MAX` 30 per row,
  `BROWSE_CARDS_TOTAL_MAX` 150, `CARD_KIND_MAX_CHARS` 20, `CARD_YEAR_MIN`/`CARD_YEAR_MAX` 1800/2200,
  `CARD_RATING_MAX` and `CARD_PROGRESS_MAX` 100.0 (percent watched, a whole number 0 to 100 as the TV sends it),
  `CARD_KINDS` (`video`, `movie`, `series`, `channel`, `playlist`).
- New helpers: `_clip` (text trimmed and cut, `None` when empty), `_card_text`, `_card_number` (a number inside the
  range or `None`; a bool or a string is `None`), `_card_year`, `_card` (`None` for a card with no title; a bad field
  is dropped and the card kept; `video_id` optional so a film or series card passes) and `_browse_rows`.
- `validate_state` after the `visible` block keeps `section` (text, or an object whose `label` is stored as text; any
  other type dropped), `row`, `filter` (both clipped like `query`), `detail` (`{title, year, season, episode}`, only
  valid fields, an empty one left out) and `rows` (at most 12 rows of at most 30 cards each, 150 in all; past a cap or
  on a wrong container type 400 with the limit named; a card with no title is dropped before the cards are counted; a
  row left with no card is left out). The old `visible` list keeps working unchanged. Slice 1 of 10 for UTB-1085: this
  only stores the context; slice 2 makes the answer use it, slices 3 to 6 make the TV send it.
- Docs: `ai/CONTRACT.md` ("Screen state: what is being browsed", addendum 2026-12-24) and one clause on the
  `POST /v1/device/screen` line naming the new keys.
- Tests: `tests/test_screens_browse.py` (fields kept, section object as label, wrong-type section dropped, progress as
  whole percent, row/filter/detail kept, a film detail without an episode, text clipped not refused, out-of-range year
  rating and progress dropped with the card kept, unknown kind dropped, a title-less card dropped before counting, an
  empty row left out, the caps refused naming the limit, wrong container types refused, `visible` unchanged, a focused
  film card without a `video_id`, and over the route: the browse context stored and read back, a state over the byte
  limit 413). The suite, `ruff check` and `ruff format --check` pass.
## 2026-12-24 (UTB-1078-5 review r2: capture the grace bar during the hold, set the heard text once)

- `phone/scripts/voice-e2e.sh`: `case_tap_speech` and `case_wake_phrase` capture the page (`Heard:`) from the moment the
  recording ends, before the log checks. The bar shows only during the 3 s "Send after" hold and is gone for good once the
  hold ends, so the old order (two `wait_log` polls, then a `uiautomator dump`) could land its first snapshot after the
  window and fail the release-gating case with no recovery. The self-test stubs the case's collaborators and pins the
  capture order (23 of 23 checks).
- `web/ui/js/phone/main.js`: the grace bar's heard text (the one live region) is set only when it changed, so it fires one
  content mutation per hold instead of one per 500 ms `graceTick`.
- `ai/CONTRACT.md`: the e2e "What it asserts" bullet notes the page is captured during the hold.
- Tests: `tests/js/grace-page.test.mjs` (the heard text is set once, not per tick). `node --test` passes 268 of 268;
  `check.sh --base origin/main` passes (11 steps) and `--heavy` passes (`phone-unit-tests`).

## 2026-12-24 (UTB-1078-5 review r1: the e2e waits out the hold, a quiet live region, ordered replay)

- `phone/scripts/voice-e2e.sh`: `case_tap_speech` polls for the new research task (`wait_new_task`, up to 10 s) instead of one
  read — the question now waits its 3 s "Send after" before the task exists, so the single read raced the hold. A failed read
  still fails the case with the reason (rc 2, never read as "no new task"). The self-test covers the wait, the timeout and the
  failed read (21 of 21 checks pass).
- `ai/CONTRACT.md`: the UTB-783 "Never silent" bullet and the e2e "What it asserts" / "Notices" bullets describe the hold (the
  bar, the countdown, Cancel, the 3 s default; the 6 s `Heard:` toast only when the hold is off); the e2e addendum names UTB-1078.
  Also stated there: a later `setSendAfter` re-times the next question, not one already held (the slider is UTB-1078-8).
- `web/ui/js/phone/main.js`: the grace bar is no longer one `role="status"` region — the heard question is the live region
  (announced once per hold) and the ticking countdown is `aria-hidden`, so a screen reader is not re-read twice a second.
- `web/ui/js/phone/bridge.js`: calls that arrive before `ready()` (asks and cancels) replay in arrival order from one queue;
  `pendingCancel` is gone, so a cancel no longer drops an ask that arrived after it.
- Tests: `tests/js/grace-page.test.mjs` (the bar holds one live region, the hidden span is the countdown),
  `tests/js/bridge-ready.test.mjs` (the order), `tests/js/grace-view.test.mjs` (trailing newline). `node --test` passes 262 of 262.

## 2026-12-24 (UTB-1906: taste profile arithmetic, slice 1)

- Ported the taste profile arithmetic from UTB-1101 (lines 1–378): `taste_profile.py` with `Inputs`, `weight_of`,
  `device_of`, `part_of`, `_events`, `compute`, `_title_ref`, `_stopped_early`, `_trends`. Counting and recency
  weighting only: a title's weight halves every `half_life_days`; the profile shows genres, languages, series in
  progress, finished titles, abandoned titles, liked/disliked shares, trends (what rose or fell), viewing time and
  device. The result is a JSON document; storage, engine integration and routes are later slices.
- Added `TasteConfig` to `config.py`: `enabled`, `half_life_days`, `window_days`, `trend_days`, `brief_max_chars`,
  `abandon_days`, `max_age_s`, `debounce_s`, `top_n`, `list_n`, `share_min`, `abandon_min_frac`, `meta_per_run`,
  `meta_retry_s`, `meta_retry_max_s`, `max_exclude`, `max_key_chars`, `utc_offset_min`, `cue_words`, `factual_cues`.
- Added `taste: TasteConfig` field to `Config` (after `research`).
- Config example: added `# [taste]` block after the `[research]` section with all defaults and comments.
- Docs: `docs/server.md` carries a `**[taste]**` paragraph before `**[default_policy]**`, explaining the profile,
  the window, trends, abandoned titles, background fetches of title facts, exclusions and the clock offset.
- Tests: `tests/test_taste_profile.py` with fixtures (40 progress rows over 90 days, two movies finished, one
  abandoned, a series in progress, Stremio imports) and tests for genres following recency, Stremio filling only
  titles the server lacks, series in progress showing how far, abandoned titles, liked/disliked shares, device and
  time of day, trends, languages from title facts, removed rows not counting, excluded titles left out, half-life
  changing weights, empty inputs giving an empty profile, window_days limiting what counts, trend_days limiting the
  trends window, device classes, part_of using the viewer offset, weight_of halving at the half life. The suite and
  `ruff check` pass.
## 2026-12-24 (UTB-1907: with the spoken answer set to Off the server makes no voice at all)
## 2026-12-24 (UTB-1907: the spoken answer level off — the contract, the tests and the merge driver)

- No server change in this task: UTB-1793 (#879, `58a901be7`, an ancestor of this branch) already made the server read
  `spoken_detail` and obey `off` — no speech job, no call to the voice service, `speech_reason` `off`, a cached answer copies no
  voice. The first entry of this task listed those source changes as new here and said no Python file read the level; both were
  wrong, and this entry replaces it.
- `ai/CONTRACT.md`: the phone addendum no longer says "The server parameter is read by UTB-761; older servers ignore it". The
  `POST /v1/me/research` body carries `spoken_detail`, its 400s name a level outside `off`, `short`, `medium`, `full`, "Server
  speech" says the level of the task decides first (a cached answer included), and the addendum's Tests line names
  `tests/test_research_reply.py`.
- Tests: the six this task had added to `tests/test_research.py` repeated the seven #879 already keeps in
  `tests/test_research_reply.py`, so they are dropped; the two assertions that were not there yet (the cached task is marked
  `cached`, and its `/speech` URL is 404) go into #879's cached test. That test asked "same", short enough to be read as a
  follow-up of the task before it, so it never reached the cache: it asks "the same words" now and the cache hit is asserted.
- `.gitattributes`: `ai-backend/DEVLOG.md` gets `merge=union` as `DEVLOG-utubot.md` and `CHANGELOG.md` already have (UTB-1822).
  Every task prepends an entry here, so the deterministic rebase of two tasks conflicted on this file and the task was stuck.
- Tests: `uv run pytest tests/test_research.py tests/test_research_reply.py -q` (167 passed), `ruff check` and
  `ruff format --check` pass, `sh scripts/check.sh --base origin/main` ends `check: pass` (no app code changed, so the heavy
  Android step is not needed).

## 2026-12-24 (UTB-1814: the spoken line starts with the answer itself and is never cut mid-sentence)

- `WRITE_SYSTEM` now carries `SPOKEN_RULE`: `spoken` is the answer itself, one or two natural sentences with the
  answer in the first sentence; no opening with what the viewer is watching, no screen description unless asked,
  an honest "I do not know" said plainly. The old "2 to 4 natural sentences, warm and lively" line is gone; no
  repair round and no second writer field were added (UTB-854 showed repairs on this line destroy good answers).
- `research_spoken.cut_short(text, limit)`: the text when it fits, else the longest run of whole sentences from
  the first that fits, else the words that fit cut at the last space with a trailing `, ; : -` removed; never
  empty for a non-empty text.
- `validate_answer` reads the writer's `spoken` as a string, collapses spaces and shortens it with `cut_short`
  (the second `[: spoken_max_chars]` cut is gone); a too-long line is shortened, never a problem, never retried.
  `speakable` (the no-writer-line fallback) keeps `SPEECH_FALLBACK_SENTENCES` and ends with `cut_short` instead
  of `[:limit]`, so a missing line now ends at a sentence end; `fallback_answer` and `conform_language` inherit
  this through `speakable`.
- Comments: `spoken_max_chars` is the limit of the short spoken answer (`config.py`, `config.example.toml`).
- Docs: `ai/CONTRACT.md` ("Write step output" bullet) states the new rule.
- Tests: `tests/test_research_spoken.py` (`cut_short` fitting text, whole sentences, one long sentence at a
  space, never empty) and `tests/test_research.py` (a long writer line cut at a sentence end through
  `validate_answer`, a missing writer line cut at a sentence end, the writer prompt asks for the answer first).
  The suite, `ruff check` and `ruff format --check` pass.
## 2026-12-24 (UTB-1078-5: a question waits Send after, with a Cancel)

- `web/phone.html` wraps the ask bar in `<div class="dock">` with a `#grace` slot above it, so a held question's bar shows
  in the document and watch-along views too (they hide the ask bar, not the dock).
- `web/ui/phone.css`: `.dock` is the one sticky bottom strip and carries the blur and border; `.askbar` keeps its padding;
  `.grace`, `.grace:empty`, `.grace-bar` and `.grace-text` draw the held question, and in the two views that hide the ask bar
  the slot takes the bottom padding and the view's own ask box (`.followup`, `.wa-ask`) yields while a question is held.
- `web/ui/js/phone/bridge.js`: `setSendAfter(seconds)` and `cancel()`, both kept for a page that is not ready yet and replayed
  by `ready()` (`sendAfter` first, then the asks, then the cancel once); the header names the two new shell calls.
- `web/ui/js/phone/main.js`: `queueAsk` holds a spoken or typed question in `createGrace` from `logic.js` and draws the bar with
  `renderGrace` ("Heard: …", "Sending in N s", Cancel); `sendGraced` sends it when the timer fires; `cancelAnswer` drops the held
  question and says `CANCELLED_NOTICE`; a second question inside the wait replaces the first and says `REPLACE_NOTICE`. Chips,
  "Ask anyway", "Try again", the default question and a question the intent gate holds are never delayed. `ask` takes `presetOnset`
  and `checked`, so the onset taken while the question waited is not lost and the turn check runs once.
- The owner-visible default is 3 seconds; UTB-1078-8 adds the Settings slider that turns it off ("At once"). Cancelling an answer
  that already runs is UTB-1078-6.
- Tests: `tests/js/grace-page.test.mjs` (new: the wait, the countdown, Cancel, the follow-up's parent id, the bar in the document
  and watch-along views, the replace notice), `tests/js/grace-view.test.mjs` (new: the slot is outside the ask bar and no rule
  hides it, the dock, or the bar), `tests/js/bridge-ready.test.mjs` (new: the two calls replay on `ready()`);
  `tests/js/askanyway.test.mjs` gains the `grace` element and `setSendAfter(0)`, so its voice questions still send at once.
  The page harness leaves a research it never names pending: an answer that keeps answering "working" spins the page's watch loop
  for ever and holds the `node --test` process open.
## 2026-12-24 (UTB-423-2: own-upstream calls skip the shared caches)

- Added `CACHE_SCOPE_MARK`, `own_upstream_active()` and `cache_scope()` to `userproviders.py`.
- `content.py`: `summary_task_key` appends `cache_scope()` when non-empty (server key unchanged); `_find_summary` returns `None` early on own-upstream; `_start_summary` job skips the `INSERT INTO summaries`; `schedule_long` returns `False` for own-upstream callers; `condensed` disables store/read/write on own-upstream; `insight` skips cache read, scopes the task key, skips the `INSERT INTO insights`, and answers from `task.result()` instead of re-reading the table; `_ask_task_key` appends `cache_scope()`.
- Known effect: a video summarised only on an own upstream is not listed by `processed.py:99` (it reads `summaries`), because nothing is stored.
- New tests in `tests/test_own_upstream_cache_content.py`: summary/insight/ask/condensed/schedule_long/cache_scope/summary_task_key coverage. All pass; `test_glance.py`, `test_backpressure.py`, `test_userproviders.py` still pass.
## 2026-12-24 (UTB-1793: spoken answer off makes no voice)

- `RESEARCH_COLUMNS` gains `spoken_detail TEXT NOT NULL DEFAULT 'medium'` (additive).
- `ResearchService.submit()` accepts `spoken_detail`; a value outside `(off, short, medium, full)` raises 400. The INSERT stores it.
- `_start_speech()` checks the detail: when `off`, sets `speech_state=none, speech_reason=off` and returns before any voice or queue check.
- The finished-answer call passes `row["spoken_detail"]`. The cached-answer path skips `_copy_speech` and calls `_start_speech` with off when the level is off.
- `research_routes.py` reads `spoken_detail` from the POST body, validates it, and passes it to `submit`. A body without the field defaults to medium.
- Tests: seven new tests in `test_research_reply.py` covering off (no voice, no synthesis call, 404 on speech URL), on (voice still works), unknown level (400), cached answer with off, voice question with off, old client without the field, and restart with an off task.

## 2026-12-24 (UTB-423-1: only a browser session can set or clear a user's own upstream)

- `PUT /v1/me/provider` and `DELETE /v1/me/provider` now depend on `browser_user` instead of
  `current_user`. `browser_user` (added next to `admin_user` in `create_app`) calls `current_user`,
  then refuses with `403 {"error":"forbidden"}` when the principal is absent, is not a session token
  (`SESSION_TOKEN_ID`), or is device-originated (`svc.auth.is_device_originated`). A paired TV's
  token, a config-file token (`CONFIG_TOKEN_ID`), and a browser session made by a one-time web-login
  link are all refused. `GET /v1/me/provider` stays on `current_user` so a device may read the
  fingerprint. The route bodies are unchanged; the non-admin SSRF guard is untouched.
- Tests (`tests/test_userproviders.py`): helpers `browser(env, user)` (password login, returns
  client + CSRF headers) and `device_token(env, user)` (pair a device, return its token). Existing
  provider-write tests switched to `browser()`. New tests: `test_device_token_cannot_set_the_upstream`,
  `test_device_token_cannot_clear_the_upstream`, `test_config_token_cannot_set_the_upstream`,
  `test_web_login_session_cannot_set_the_upstream`, `test_device_token_pasted_into_login_cannot_set_the_upstream`,
  `test_device_token_can_read_the_upstream`. All pass; `tests/test_webui.py` still passes.
- Docs: `ai/CONTRACT.md` (`/v1/me/provider` bullet) and `docs/server.md` ("Per-user upstream") now
  state that `PUT` and `DELETE` require a browser session (cookie plus `X-CSRF-Token`) and answer
  `403` to every other token; `GET` works with any token.

## 2026-12-24 (UTB-1750: sessions that exist before the fix are closed on their first request after it)

- Extended `test_old_token_and_web_login_sessions_are_device_originated` into
  `test_sessions_made_before_the_fix_are_closed_on_the_first_request_after_it`. The test now covers
  all five stored `via` values (`web-login`, `token`, `password`, `tailscale`, and an unknown value)
  for both users (`owner` and `partner`), confirming the check is per-session, not per-user.
  `web-login` and `token` answer 403; `password`, `tailscale` and an unknown value answer 200.
- No code change: `resolve_session` already reads the stored `via` on every request (UTB-424-1), so
  existing sessions are closed by their stored value from the first request after the deploy. The
  test proves it and pins the unknown-via behaviour (treated as not device-originated).

## 2026-12-24 (UTB-1726: the settings history names the credential that wrote a change)

- `PUT /v1/me/settings` recorded every change as `via="web"` in the settings audit, even when a
  paired TV's token, a web-login session or a pasted device token made it (issue 282, 28 Nov
  2026). `webroutes.settings_via(request)` now returns `devicesettings.VIA_EXTENSION`
  (`"extension"`) when `svc.auth.is_device_originated` sees the caller, else `VIA_WEB`; only
  `put_my_settings` changed, `put_user_settings` stays `"admin"` and the TV's own device-channel
  writes stay `"tv"`. `from_browser` is untouched, so every browser session, including a
  web-login one, still sends the settings `version` and the 428 lost-update guard is unchanged.
- `web/ui/js/pages/settings.js` `whoWhere` names the new source: "Extension or sign-in link";
  the History tab is web only, the TV and the phone do not write through this route, and the
  Firefox extension is a paired device, so its document writes are the ones named `extension`.
- Tests: `tests/test_device_settings.py` (a TV-token write and a web-login session write are
  `extension`, a config-token and a password-session write are `web`, a missing `version` still
  answers 428 with no audit row) and `tests/js/settings.test.mjs` (`whoWhere`).
## 2026-12-24 (UTB-1664: a long voice question is proved end to end)

- `tests/test_voice_long.py`: one real 60-second question (16 kHz mono PCM16, sound where a phrase is) is posted to `POST /v1/speech`
  the way the phone posts it (field `audio`, `recording.wav`, `audio/wav`) and comes back `200` with the answer — never the `413` the
  phone turns into "That recording was too long; please ask a shorter question". The minute is over `[speech] chunk_s` (45 s), so the
  test also proves every sample of it reaches the engine (`speech: ... bytes=` per piece adds up to the recording's samples) and that no
  piece is over the chunk cap the recogniser refuses over. Nothing else changed: the default `[speech] max_upload_bytes` (8 MiB) is the
  only size rule the route has, and the test asserts the recording fits under it.
- `tests/synth_speech.py`: `make_timeline(..., long_pause=False)` is one continuous talk (the timing tests keep the 25 s pause).
## 2026-12-24 (UTB-1663: a voice question is answered and read in the language it was asked in)

- Why: the phone's voice path never sent `question_language`, so the server guessed the answer's language from the words the
  recogniser wrote, and `[research] tts_voices` held one English voice. A question spoken in Turkish or Dutch got an English
  answer and, with speech on, no spoken one at all ("no voice for Turkish").
- `src/utubot/config.py`: `tts_voices` has an entry for every language of `answer_languages` by default (`en Jasper`, `tr Bella`,
  `de Luna`, `fr Bruno`, `es Rosie`, `it Hugo`, `pt Kiki`, `nl Leo` — the built-in voice names, `answer_default_lang` keeping
  `tts_voice`). `voice_of` is unchanged: a language with no entry still gets no audio and the reason, and `tts_voice` stays the
  one fallback, for `answer_default_lang`. `config.example.toml` and `ai/settings/server_schema.json` carry the same default and
  the two help texts (`test_every_default_is_the_code_default` holds them together).
- `src/utubot/web/ui/js/phone/logic.js`: `spokenLanguage(meta)` — the language the shell heard with the words, as the plain code
  the server answers in (`tr-TR` is `tr`), null when it said none or the value is not a code. `main.js` sends it as
  `question_language` of a spoken ask (`source: "voice"`), never for a typed one, so the server's `asked` beats its guess from
  the transcript (`research.py answer_language`, unchanged). A question the intent gate held keeps the language on its card, so
  "Ask anyway" sends the question the way it was asked.
- Tests: `tests/test_voice_language.py` (15, new): the recogniser's language wins over English words, a Turkish and a Dutch voice
  question are answered in that language and read with that language's voice, a region code is used as its language, a code
  outside `answer_languages` or an unreadable one is no instruction, the `language` of `POST /v1/speech` is what
  `POST /v1/me/research` takes, every answer language has a voice by default, and the fallback when no voice is configured.
  `tests/js/spoken-language.test.mjs` (2, new): `spokenLanguage` and the body a spoken ask carries.
  `tests/js/askanyway.test.mjs` (+1, the real `main.js` on a stubbed DOM and backend): a spoken question sends
  `question_language`, a typed one sends none, and a question the gate held keeps it through "Ask anyway"
  (`addHeld` and `holdQuestion` carry it on the card). `tests/test_research_language.py`: the "no Turkish voice" case
  narrows the map, now that the default covers every answer language.
- Parity: the phone app and its page. The TV has no voice question yet (`ai/VOICE_CONTROL_PLAN.md` checkpoint 9) and the
  extension none (checkpoint 12); the `voice-control` row of the parity matrix already says so.

## 2026-12-24 (UTB-1078-4: the page logic for Send after)

- `src/utubot/web/ui/js/phone/logic.js` gains the pure helpers of the "Send after" hold, ported from `conduktor/UTB-1327`:
  `sendAfterOf` (empty or bad is the default 3 s, whole seconds clamped to 0..10; `SEND_AFTER_MIN_S`, `SEND_AFTER_DEFAULT_S`,
  `SEND_AFTER_MAX_S`, `MS_PER_S` name the numbers), `isCancelWord` (the whole trimmed text is "cancel" or "stop", any case, trailing
  spaces or `.!?` allowed; a named `CANCEL_WORD` pattern, so "stop the music" and "cancel my subscription" are not cancel words),
  `isFinished` (`done`, `failed`, `cancelled`) and `createGrace({ send, now, timer, clear })`: `begin(item, seconds)` replaces any
  held item and holds nothing when the seconds are 0 (returns `false`), `cancel()` returns the held item or `null`, `current()` the
  held item, `left()` whole seconds left rounded up, never below 0. When the timer fires it clears its own state before calling
  `send(item)`, so a throwing send leaves nothing held. Notices for the page: `CANCELLED_NOTICE`, `REPLACE_NOTICE`,
  `CANCELLING_NOTICE`, `CANCEL_FAILED_NOTICE`. Nothing on screen uses them yet (slice 5).
- Tests: `tests/js/grace.test.mjs` (the ported seven plus three new: a throwing send leaves nothing held, `left()` rounds up and
  never goes below zero, `isCancelWord` ignores a longer sentence that contains the word).
## 2026-12-24 (UTB-1656: research reads the sites that need a sign-in through the owner's browser)

- The read step of the research pipeline (`research.py::_read`) had one way to read a page: a plain guarded fetch. The browser
  reader (`web_reader.py`, UTB-1030/UTB-1061) and the login-wall classifier (`page_outcome.py`, UTB-1031) were only ever called
  from tests, so a page behind a sign-in was "Could not read" and the answer said nothing about why.
- `[research] browser_read_hosts` (host suffixes, empty by default) lists the sites read through the research browser instead of
  a plain fetch. `ResearchService` builds its driver once from the config (`_reader_of`, `WebReader.from_config`; `None` when no
  browser is configured, so nothing changes without the setting) and takes one in the constructor for the tests.
- `_read` sends a page of a listed host to `web_reader.read_page` when the viewer has `research_browser = true`; the snapshot goes
  through `page_outcome.classify`. An `ok` page becomes the source text (folded, cut at `page_max_chars`) and the step says
  "Read <site> through the browser". Every other end leaves the source without text and the step says "Could not read <site>".
- Only a real sign-in wall is named in the answer (`_browser_page` returns `BROWSER_READ` / `BROWSER_SIGN_IN` / `BROWSER_FAILED`:
  `read_page`'s `login_required`, or a snapshot `classify` calls `login_required`). A busy browser (the one process-wide lock, held
  past `reader_wait_s` while a read runs `reader_timeout_s`), a browser that is down, a gateway `not_allowed`, a refused URL, an
  oversized snapshot or a captcha page are not sign-in walls and say nothing about one.
- `SIGN_IN_NOTICES` (one line per answer language, English when the language has none — the shape of `CHATTER_ANSWERS`) is added to
  the answer as one text block per site (`sign_in_blocks`, which names a site two pages of once), so the phone is served it in
  `answer.blocks` and not only in a step.
- `config.py`, `config.example.toml` and `ai/settings/server_schema.json` carry the new key (live, group "Research: pages and
  images"); `ai/CONTRACT.md` has the addendum, `docs/server.md` the owner's paragraph, `ai/RESEARCH_MODE_PLAN.md` 2.5 the note
  on where the browser read landed.
- Tests: `tests/test_research.py` (+9 functions, +15 cases): a listed site is read through the browser and never with plain HTTP;
  an unlisted site and the empty default are plain; a login form and a redirect to a login site each put the notice in the served
  answer; six other ends (busy, timeout, unavailable, not_allowed, failed, captcha) leave the step and never ask for a sign-in;
  a site two pages could not read is named once; the notice is in the answer's language and in the payload the phone gets.

## 2026-12-24 (fix: a media download asks yt-dlp's default clients first)

- The audio download (`captions/pipeline.py download_audio`), the watched-video download (`watch/video.py download_video`) and the frame
  stream lookup (`screens.py youtube_stream`) asked `[youtube] player_clients` (`web`, `android`) only. Today those two give 4 to 5 formats
  without a usable audio one, where yt-dlp's own default clients give 48. A viewer's "Transcribe in background" failed with
  "Requested format is not available" and read "YouTube refused".
- `youtube.media_clients` is the order for all three: the yt-dlp default set (no `player_client` argument), `android_vr`, then the
  configured clients (no repeats); `with_client` builds the options of one step. `retry_forbidden` walks them: a 403 or a client's "no such
  format" goes on to the next; a 429 or the bot check stops at the first client and opens the gate; the failure is classified once.
- "Requested format is not available" after every client is `REASON_NO_AUDIO_FORMAT` (`no_audio_format`, "No audio or picture format of
  this video could be read just now. Try again later."), not `forbidden`; it is not a hold-the-audio-can-stand-in case (`can_transcribe`
  false). The web page job text and the extension panel have plain words for it (Retry offered). Other refusals (`try again later`, a
  real 403 on the media) stay `forbidden`.
- Tests: `tests/test_media_client_order.py` (fake clients for audio, watched video and frame stream).

## 2026-12-24 (UTB-1638: the audio window test no longer fails under load)

- `test_every_planned_window_of_a_4_minute_film_finds_every_beep` cut four 90 s windows with the production
  `FFMPEG_TIMEOUT_S = 45`; on a loaded machine one cut passed 45 s, ffmpeg was killed and the window came back
  short, so the test failed on machine speed, not timing.
- `watch/ffmpeg.run` (and its `_wait`) now takes `timeout_s=None` for "no deadline"; `extract_window` passes it
  through (`timeout_s: float | None = FFMPEG_TIMEOUT_S`, the production default unchanged). The test's `extract`
  helper cuts with `timeout_s=None`: the cuts prove beep timing, and no wall clock decides.
- Checked: the test green 5 times in a row with four other test processes running; `sh scripts/check.sh --base
  origin/main` passes.
## 2026-12-24 (UTB-1121-2: an answer the model wrote badly shows plain sentences, never its JSON)

- `src/utubot/research.py`: `fallback_answer(raw, found, cfg, question="", screen="", lang="en")` reads the reply
  with `parse_reply` instead of `extract_json`. A parsed document gives its text blocks and `spoken` line as before
  (spoiler blocks still dropped); a reply that is JSON but unparsed gives `extract_text`'s `markdown` or `spoken`;
  plain prose stays prose. Text that still looks like JSON, or any text of an unparsed reply, goes through
  `clean_text`; when nothing readable is left the block is `screen_fallback(screen)` ("On screen: <the TV shows>.")
  and only then `FALLBACK_NOTE`. The spoken line goes through `sanitise_spoken`, and the note when it is empty.
  The answer carries `answer_quality: "fallback"`, which `client_answer` copies to the client and
  `conform_language` keeps, so a fallback that went through the language fix still says it is one.
- `ResearchService`: `self.ledger = None`; the writer's nested `ask` helper is replaced by `_ask(task, model,
  messages, shorter)`, which doubles the answer limit (`TRUNCATION_RETRY_FACTOR`) after a reply cut short
  (`CUT_MARK`) and reports `(text, truncated)`. The writer loop reads each reply with `parse_reply`, asks again
  with `SHORTER_NOTE` when the reply was cut and gave no valid answer, and never repeats an identical call.
- A reply that was received but never parsed is written to the ledger by `_log_reply_failure`: component
  `research`, category `bug`, message `REPLY_FAILED_LEDGER`, detail `raw_for_log(raw)` (4000 characters), and a
  warning line without the reply text. A ledger error is caught and logged, so it never fails the answer.
- `app.py`: `"research"` joins `LEDGER_COMPONENTS`; `svc.research.ledger = svc.ledger` after the service is built.
- Ported from `origin/conduktor/UTB-1313` (PR 672), research part only; the `spoken_detail` hunks are UTB-1121-3.
  `QUALITY_OK` of that branch is not ported: nothing reads it.
- `ai/CONTRACT.md`: new section "Phone research: reply handling (UTB-1121)" at the end.
- Tests: `tests/test_research_reply.py` — every broken reply becoming a clean answer or a clean fallback, the screen
  standing in for an unreadable reply, the note when there is no screen, plain prose kept, plain words of an
  unparsed reply kept (UTB-1336), the quality surviving the language fix, a cut reply asked again with a bigger
  budget and a shorter note, the quick writer limit, two broken replies publishing the fallback and the ledger
  entry, the 4000-character cap, and a ledger that fails not failing the answer.

## 2026-12-24 (UTB-1641: the server learns which extension version a paired browser runs)

- `device_tokens` gains `ext_version` and `ext_seen_at` (`DEVICE_TOKEN_COLUMNS`, additive): the extension version a paired browser last reported and when it did. `Auth.record_extension_version(token_id, version)` keeps the last report of one device token and `Auth.browsers(user)` lists the devices that have reported one (newest report first). The device rows of `list_devices` keep their five keys, so `GET /v1/me/devices` and `GET /v1/admin/users` answer exactly what they answered before; `utubot user devices` reads `browsers()` and prints `ext <version>` after the name of a browser that reported one.
- `app.py`: an authenticated call whose `X-Utubot-Extension-Version` header names a plain version (`auth.clean_extension_version`: a digit first, then `0-9A-Za-z.+-`, at most 64 characters) is recorded on that caller's device token. A call without the header (a TV, the phone, the web UI), a caller that is not a paired device and a version that is not a version write nothing, and the call still answers. New admin route `GET /v1/admin/browsers` -> `{"browsers":[...]}`, `403` for an ordinary user.
- Tests: `tests/test_extension_version.py` (a paired browser reports 0.0.10 and the server returns it; a device that never reported is not a browser; the last report stands; junk is dropped; only an admin reads the list), `tests/test_db_migrations.py` (an old `device_tokens` table gains the columns). Contract: `ai/CONTRACT.md` ("Extension version", the admin route list). Docs: `docs/server.md` ("Users, pairing, devices", the CLI line). Parity: row `extension-version` of `ai/BROWSER_EXTENSION_PLAN.md`.
- Assumption: a "paired browser" is a device token that has reported a version. The TV app already reports its app version through settings sync (`app_version`) and the phone app has no version to report, so neither sends the header.

## 2026-12-24 (fix: a video with no download format is no longer "unavailable")

- Since 18 Dec many videos ended as "unavailable". The metadata call (`YoutubeFetcher._extract`) asked yt-dlp for
  one player client; yt-dlp raised "Requested format is not available" although it had the title and the caption
  tracks, and `classify_failure` read "not available" as an unavailable video.
- The call now uses `extract_info(..., process=False)`: no format selection, so no format error; a video that is
  unavailable, private, members-only or age-gated still raises its own error and keeps its classification
  (`This video is unavailable` now matches `REASON_UNAVAILABLE` too). `ignore_no_formats_error` is not used: it
  swallowed those errors. Checked on 3 videos: `extract_meta` of the raw answer equals that of the processed one.
- The caption clients are their own list, `[youtube] caption_clients` (default `android`, `android_vr`, `web`):
  `web` and `web_safari` list a track whose download is an empty answer, or no track at all, where `android` and
  `android_vr` give the text. `youtube.each_player` yields one client's answer per step; `YoutubeFetcher.__call__`
  asks the next client when one lists no track or its track downloads empty (`_Outcome` remembers what was seen).
  Only when every download is empty is it `empty_response`; no track on any client is "no captions". It is one fetch
  for the gate, the clients `forbidden_backoff_s` apart. `retry_forbidden` is unchanged (caption audio uses it).
- `db`: a `migrations_done` table marks one-time statements (`_once`); the hold clean-up (`failed`/`unavailable` rows
  of this fault) runs once, so videos held by it are asked again after the deploy.
- Other yt-dlp calls (`screens.youtube_stream`, caption audio, watch video) need a real format; a missing one stays
  an error there.
- Tests: `tests/test_youtube_extract_clients.py`, `tests/test_video_hold_repair.py`.
## 2026-12-24 (UTB-1626: a device token pasted into the sign-in form no longer becomes a full browser session)

- The second door to the hole UTB-424-1 closed (step 1 refused a paired device's token at `POST /v1/auth/login`
  outright): pasting a TV's token into the web sign-in form now signs in (the owner may do it on purpose), but the
  session it makes is device-originated, so the browser-only settings and secrets routes answer
  `403 {"error":"forbidden"}` from the first request.
- `src/utubot/auth.py`: two new markers next to the other `VIA_*` constants — `VIA_DEVICE_TOKEN = "device-token"`
  (a session made from a paired device's token) and `VIA_USER_TOKEN = "user-token"` (a config or user token, which
  keeps the browser powers the token itself has). `VIA_TOKEN = "token"` stays: it is the value every token
  sign-in stored BEFORE this change, and the row does not say whose token was pasted, so it cannot be told apart
  and counts as device-originated too. `DEVICE_ORIGINATED_VIAS` is now `{web-login, device-token, token}`;
  `resolve_session` reads the stored `via` on every request, so sessions that exist at the deploy are refused the
  browser-only routes at once and nothing has to be deleted.
- `src/utubot/webauth.py` `login_token`: after `resolve`, `via = VIA_DEVICE_TOKEN` when
  `auth.device_id_of(principal)` is not None, else `VIA_USER_TOKEN`; the step-1 `401` refusal is gone. The sign-in
  itself still succeeds for a device token; an unknown token still answers the generic `invalid token` error and is
  counted as a failed sign-in, as today. No other code reads the stored `via` for display (`GET /v1/auth/session`
  reports cookie vs bearer, not the stored value), so the account page needed no change.
- Cost: an owner who signed in with his own user token before the deploy signs in again after it (the new sign-in
  stores `"user-token"` and Settings opens as before); a password or Tailscale sign-in is unaffected.
- `ai/CONTRACT.md` ("Auth") and `docs/server.md` (Sign-in): the device-token paragraph now says a pasted device
  token signs in but stays device-originated, and old `"token"` sessions count as device-originated.
- Tests: `tests/test_device_settings.py` — a pasted TV token signs in with `via "device-token"` and gets `403` on
  `/v1/me/settings/status|history`; a pasted config token gets `via "user-token"` and `200`; hand-inserted old
  rows (`via "token"`, `via "web-login"`) are refused while `via "password"` stays open; an unknown token answers
  `401` and creates no session. `tests/test_principal_kind.py` — the `("session", VIA_TOKEN)` row now expects
  `True`, plus rows for `VIA_DEVICE_TOKEN` (`True`) and `VIA_USER_TOKEN` (`False`).
  `tests/test_websession.py` — the old refusal test now asserts the signed-in, device-originated session.
## 2026-12-24 (UTB-1325: changelog sources)

- Owner (23 Dec, UTB-1325): "Changelogs are completely useless. Make them useful. Their sources should be useful." UTB-1325-1 gave every pull request one `Changelog:` line and UTB-1325-2 made the release use that line with its source; this slice (the `ai-backend` parts of `conduktor/UTB-1325`/PR 780, the branch's flaw fixed) makes the server keep those lines as the authors wrote them and the Updates page show their links.
- `appsync.py`: `ReleaseInfo.changelog_sources` and `_manifest_info` read `release.json`'s `changelog_sources`, used only when it is a list of the same length as the accepted `changelog` (before the cut) and each item is an object; each item is read for `pr` (int, not bool, or null), `task` (the release notes' own key rule, `releasenotes.TASK_KEY_RE` matched whole, at most `TASK_KEY_MAX_CHARS`, else null) and `pr_url` (`_https_url`, at most `URL_MAX_CHARS`, else null), anything else dropped. A list that does not fit is dropped with one `changelog_sources ignored: <reason>` log line, the lines stay; the cut at `MAX_CHANGELOG_LINES` applies to both lists with the same slice. `record_history` passes the picked release's sources; the parsing returns None instead of raising, so the sync never fails over sources.
- `changelog.py`: `record_app_release(..., sources=None)` keeps a sourced release's lines as written — no `normalize`, no six-line cap, no "+ N smaller fixes" — clipping only at `SOURCED_LINE_MAX` and storing an unlabelled line under `Changed:`; `releasenotes.as_changes(lines, sources=...)` puts `pr`, `task` and `pr_url` into each change — when `sources` is given the two new keys are on every change, null when the release does not know them. `_is_short_form` treats a row whose changes carry the `task` or `pr_url` key (present on every sourced row) as sourced, so `rebuild` leaves it alone even when a source carries only a pr number. `polish`/`polish_latest_deploy` still touch backend deploys only; an app release is never sent to the model.
- `releasenotes.py`: `SOURCED_LINE_MAX = CHANGELOG_LINE_MAX` (the checker's cap, imported not retyped), the `sources` parameter of `as_changes` and the clip rule as public `clip` (no module reaches into another's `_clip`).
- `web/ui/js/pages/changelog.js`: `sourceLinks(change)` draws the release's own PR link from `pr_url` (https only, `safeHref`, `rel="noopener noreferrer"`) and the task key as plain text (the page has no task base url); the GitHub `prHref` pull link is gone, `releaseHref` (the GitHub release link) stays — a defect to follow up, the owner rule is not to show GitHub links.
- `ai/CONTRACT.md`: `GET /v1/changelog` change items carry `task` and `pr_url` on a sourced row (null when the release does not know them; unsourced and older rows carry neither); the app-entry sentence now says each line is under its own group, not "all in group `other`".
- Tests: `test_appsync.py` (sources read and cut with the lines, a manifest without them, a list that does not fit dropped and logged, a bad pr_url or task key dropped but the line kept, the task-key rule is the release notes' own, the parsing never raises); `test_changelog.py` (sources reach the endpoint, a sourced release keeps every line as written, an unlabelled line under Changed:, sourced rows survive rebuild — a pr-only source too, unsourced rows still normalised, app releases never sent to polish, the route returns pr/task/pr_url); `test_releasenotes.py` (`as_changes` carries the source keys when sources are given, null when unknown); `tests/js/changelog.test.mjs` (`sourceLinks`, a pr_url shows a PR link, javascript:/http urls not linked, no sources no links, no github.com link drawn; the `prHref` test removed).
- Parity: the data goes to every client through `GET /v1/changelog`. Not in this slice: the TV "What's new" screen shows text only (it reads `update.json` lines), the phone view with links (UTB-981-2, open), the Firefox extension has no what's-new screen yet (the plan's whats-new row lists the options-page "Updates" section as planned, not built), the GitHub release link in the web page (follow-up; it needs a task key so it is not forgotten — none open yet).
- Review r1 (UTB-1675, PR #853): the rebuild protection marked a sourced row only through a known `task` or `pr_url`, but the release workflow sets no `UTUBOT_PR_URL_BASE` and a commit message need not carry a task key, so a pr-only sourced row was re-normalised at the next server start (the author's lines and PR links lost). `as_changes` now puts the two keys on every change of a sourced row (null when unknown); the rebuild test covers the pr-only shape. The clip rule is public (`releasenotes.clip`), the task-key rule is the release notes' own in `appsync` (one rule at the release and the server: `AB1-2` parses and is kept, not nulled), and the plan's whats-new row now says planned, not built. Full suite green here (3978 passed); the first run's one `test_status_version` failure did not reproduce (it passes in isolation and on the second full run; on origin/main in the same environment the suite passes, 3998) — a load flake in a test this change does not touch.

## 2026-12-24 (UTB-1601: the pure reader that makes the short, medium and full spoken text of an answer)

- `src/utubot/research_spoken.py` (new): pure reading code for the three spoken levels. `build_levels(answer, rc, cap)`
  returns `{"short", "medium", "full"}` from a finished answer: short is the writer's `spoken` line cleaned; medium adds
  the first text block and card captions up to `rc.spoken_medium_max_chars`; full reads every block in page order (text,
  heading, card, quote, table row, timeline item) up to `min(rc.spoken_full_max_chars, cap)`. A sentence already said is
  never said twice; a cut full ends with "There is more on the page." Spoiler blocks are never read. `spoken_for(answer, detail)`
  reads the asked level or falls back to the `spoken` line for old answers without levels.
- `config.py`: `spoken_medium_max_chars: int = Field(700, ge=50)` and `spoken_full_max_chars: int = Field(6000, ge=100)`
  after `spoken_max_chars`. `config.example.toml` and `ai/settings/server_schema.json` updated with the two new fields.
- Tests: `tests/test_research_spoken.py` — short unchanged, medium adds first block and captions, full reads every block
  in page order, cut at sentence end with more-on-page tail, spoiler never read, clean removes markup and spells symbols,
  list items are sentences, empty short gives no levels, malformed blocks skipped, off/unknown read as medium, spoken_for
  falls back for old answers.

## 2026-12-24 (UTB-1121-1: a tolerant reader for the writer's reply, no JSON ever shown as words)

- `src/utubot/research_reply.py` (new): pure reading code for the phone research writer's reply.
  `parse_reply` reads it tolerantly — strict JSON first, then fenced objects, then the first balanced
  `{...}` repaired by `json-repair` (imported inside `_repair`, so a missing library gives
  `REPAIR_FAILED`, never an exception); a cut object comes back with `truncated=True`; nothing raises.
  `looks_like_json` only decides that a reply is JSON. `extract_text` pulls the `spoken` and first
  `markdown` strings from a reply that is JSON but could not be parsed. `sanitise_spoken` and
  `clean_text` strip citations, links and JSON leftovers; `raw_for_log` caps a raw reply at
  `MAX_RAW_LOG_CHARS` (4000) for the log. Not wired into the answer yet (that is UTB-1121-2).
- UTB-1336 fix: the cleanup removes JSON key words only in their JSON shape — a quoted `"type"` key with
  its short identifier value (`JSON_TYPE_PAIR_RE`) and a quoted key of `JSON_KEYS` followed by a colon
  (`JSON_KEY_RE`, either quote style) — never as bare words, so "the type of bridge", "Blood type: O"
  and "spoken word" survive the cleanup. The branch's `JSON_KEY_WORD_RE` deleted them from any text.
- `pyproject.toml` / `uv.lock`: `json-repair>=0.30` in the optional extra `research`; `THIRD_PARTY.md`
  lists it (MIT, used as a library). Parity row `phone-research` in `ai/BROWSER_EXTENSION_PLAN.md` is
  "Same", covered by slice UTB-1121-4.
- Tests: `tests/test_research_reply.py` — the owner's reply shape, a cut reply marked truncated, the
  sanitiser, `looks_like_json`, every broken reply reading as words or nothing, plain JSON-key words
  surviving both cleanups, JSON-shaped keys removed, a missing repair library, empty replies.

## 2026-12-24 (UTB-1560: the plain backend test command runs with everything the tests need)

- `pyproject.toml`: the `dev` group now also holds `trafilatura>=2.0` and `lingua-language-detector>=2.2`, the two the
  research tests import, so a fresh worktree's `uv sync --frozen && uv run pytest -q` no longer fails 20 tests
  (`test_research_language`, `test_research_tools`, `test_research_final_review`). The `research` extra keeps both for
  installs that ask by name; the gate (`scripts/check_plan.py`, backend-sync) and CI keep their explicit
  `--extra research` unchanged for now.
- `uv lock`: both packages were already in the lock via the extra, so the diff only adds the two dev-group references.
- The server install does not grow: `uv sync --frozen --no-dev --extra asr --extra watched` (the cd script in evreniops
  moves to `--no-dev` in its own change) installs neither package, so the dev group can grow without touching it.
- Verified on a clean checkout: the three research files pass with the plain command, and the whole suite passes
  (3857 passed); after the server-shaped sync `uv pip list` shows neither package.

## 2026-12-24 (UTB-1078-2: cancelling an answer stops and clears its voice)

- `src/utubot/research.py`: a per-task map of speech jobs (`self._speaking`). `_start_speech` stores the job in
  `_speaking[task_id]` with a done callback that removes it only when the entry still holds that same job (a newer job
  is not removed by an older one finishing). `cancel` pops the job and cancels it, then clears the voice state: a
  cancelled task loses both pending and ready voices (`speech_state` `none`, file deleted); a finished task loses only a
  pending voice. A ready voice of a finished answer stays.
- Tests: `tests/test_research_cancel.py`: four speech tests (a pending voice is cleared and the job stops, a ready voice
  is cleared so the audio is not fetchable, a done answer keeps its ready voice, cancelling releases the speech lock).
  Contract: `ai/CONTRACT.md`, "Phone research: cancel".

## 2026-12-24 (UTB-1078-1: cancel a waiting or running answer)

- `src/utubot/research.py`: the status `cancelled` (`CANCELLED`, `CANCELLED_TEXT` "the research was cancelled") next to
  `done` and `failed`. `_set` never writes over a cancelled row (the UPDATE takes `AND status<>?` unless the new status
  is `cancelled` itself), so a late finish, a failure or a speech job cannot undo a cancel. New `cancel(user, task_id)`:
  a queued or working task becomes `cancelled` with `error` and `finished_at` and its running pipeline task is
  cancelled; anything else (finished, unknown, another user's) is left alone and the current view is returned.
- `run_one` keeps the pipeline in `self._running[task_id]` under `asyncio.wait` with the `[research] timeout_s` deadline
  instead of `asyncio.wait_for`: after the timeout it cancels the pipeline and stores `failed` (`TOO_LONG_TEXT`); a
  cancelled pipeline returns without a status write (the row is already `cancelled`); after an answer it re-reads the
  row and stores `done` only while it is neither gone nor `cancelled`. A task cancelled just after `working` was set is
  seen on a re-read before the pipeline starts, so it runs no engine and makes no chat call. Worker shutdown still
  cancels the pipeline before re-raising.
- `prune` deletes old `cancelled` tasks like `done` and `failed`; `wait` (the long poll) ends at once on `cancelled`.
- `src/utubot/research_routes.py`: `POST /v1/me/research/{task_id}/cancel` (session or token, `Cache-Control: no-store`)
  -> the task view, 404 "no such research" for an unknown or another user's id. No body, no audit row, like
  `POST /v1/me/research`.
- `src/utubot/watchalong/session.py`: `_await_research` ends its wait on `cancelled` too, so a cancelled background
  answer does not keep the persona waiting until its deadline.
- Tests: `tests/test_research_cancel.py` (a running task stops and stores no answer, the long poll answers
  `cancelled`; a queued task never runs; a cancel as it starts runs no pipeline or model call; idempotent and a finished
  answer stays; cancel twice while running; another user and an unknown id get 404, no session 401; a cancelled task is
  not answered from the cache and is listed as `cancelled`; a browser-session cancel needs the CSRF header; prune deletes
  an old cancelled task). `tests/test_wa_review.py`: a cancelled research task ends the persona wait at once. Contract:
  `ai/CONTRACT.md`, "Phone research: cancel"; parity row `phone-research` in `ai/BROWSER_EXTENSION_PLAN.md`.
## 2026-12-24 (UTB-1550 r2: a TV's key can no longer choose a password or administer users through the admin routes)

- Review r1 F1 (major): the property this PR claims ("holds through every door") was still false through the user-administration surface:
  `PUT /v1/users/{name}/password` is gated only on `admin_user`, and the owner pairs their TVs under the owner account, which is the
  admin, so a paired TV's key chose the owner's password (`set_password`), signed in with it and reached the browser-only routes with a
  `via=password` session — and `set_password` ending every session made it a lockout vector. The same key could `POST /v1/users` to
  create an account of its own and `PUT /v1/users/{name}` to make it admin.
- `webroutes.py`: one helper, `refuse_device_originated`, answers `403 {"error":"forbidden"}` to a device-originated caller (a paired
  device's token, or a session a one-time web-login link made — the same `svc.auth.is_device_originated` as `browser_only` in
  `devicesettings.py`). `PUT /v1/me/password` uses it (r1's inline check, moved), and the three user-administration writes use it too,
  before `known_user` and before any write: `POST /v1/users`, `PUT /v1/users/{name}`, `PUT /v1/users/{name}/password`. The r1 decision
  stands for the rest of the admin surface: `GET /v1/users`, `/v1/admin/*` and `/v1/users/{name}/settings` stay open to an admin's
  device token (they open no session and choose no password); the admin page's user forms answer `403` in a web-login session until
  UTB-424-3 gives the page a sentence, like the Account page's password form (review r1 F3).
- Review r1 F2 (minor, docs only): `docs/server.md` ("Sign-in and sessions") now says a session minted before the device-token refusal
  lives on until it expires or the password is changed — the row does not record which token made it, so it cannot be revoked
  selectively. No code change: the fix is forward-looking.
- Tests: `tests/test_websession.py` — a device token is refused all three admin writes and stores no password, creates no user,
  promotes no one, and the password it chose does not sign in (both new tests fail against the pre-fix code); a web-login session of
  the admin is refused the admin password door; a user token still sets a password. `sh scripts/check.sh --base origin/main`: pass
  (the Android heavy step skipped, backend-only change).
- Contract and docs: `ai/CONTRACT.md` ("Auth", "User administration"), `docs/server.md` ("Sign-in and sessions"). No route shape
  changed; the three writes answer `403` to a caller they answered `200` before. Clients: no client calls these routes (the TV, the
  phone and the extension do not administer users), so there is no parity slice.

## 2026-12-24 (UTB-1533 r1: a TV's key cannot open a browser session through token sign-in or the first password)

- Review r0 F1 (blocker): `POST /v1/auth/login` with a token exchanged any resolvable token — including a paired device's — and minted a
  full browser session (`via=token`) that `browser_only` let through: the identical escalation, one POST, with a leaked or malicious TV's
  key. `login_token` now refuses a `KIND_DEVICE` principal (`401 {"error":"invalid token"}`, counted as a failed sign-in like any bad
  token), so the form exchanges only a config or user token; no client (TV app, extension, phone page) signs in with a device token.
- Review r0 F2: `PUT /v1/me/password` called `set_password` for any authenticated caller when no password was stored, so a paired
  device's token chose the user's password — and `set_password` ends every session, so it was also a lockout vector; password sign-in
  then opened the browser-only routes. The route now refuses a device-originated caller (`403 forbidden`): a paired device's token and a
  web-login session alike. A user token still sets the first password (the CLI and the page keep working).
- Review r0 F3: `principal_kind` is no longer dead code — the token sign-in branches on it and refuses `KIND_DEVICE`.
- Review r0 F4: `fresh_session` passes `VIA_PASSWORD`, not the `"password"` literal.
- Tests: `tests/test_websession.py` — a device-token token sign-in is refused (no cookie, no session row) and a user token still yields
  a session; a device token is refused the first password and a user token still sets it. `tests/test_device_settings.py` — a user-token
  session still reaches the browser-only routes (the fix closes the device door only), and a web-login session is refused the first
  password. The three refusal tests fail against the pre-fix code.
- Docs: `ai/CONTRACT.md` ("Auth"), `docs/server.md` ("Sign-in and sessions"). Clients: none change — no client token-signs-in with a
  device token or sets a password with one; in the web admin the Account page's password form is refused in a web-login session until
  UTB-424-3 gives the page a sentence (like the Settings page).

## 2026-12-24 (UTB-995-1 r1: the release hook replaces the `submit` listener)

- Review r0: the phone page has no form, so the `submit` listener never fired and a typed question never released the pause. `trackTextFocus`
  (`src/utubot/web/ui/js/phone/bridge.js`) now returns `{ stop, release }`, and `main.js` calls `release()` from `ask()` — the one place every
  question the page sends goes through (ask bar Send/Enter, chips, follow-up). The dead `submit` listener is gone.
- The resume timer checks `held` before resuming (a late timer after a hide-release, or a blur without a focus, sends nothing), and returning to a
  visible page re-takes the pause while a text field still has focus — unless a question was sent, which keeps the microphone back until the field
  loses focus. `MIC_RESUME_MS`, `micPause`, `micResume` and the pause order are unchanged.
- Tests: `tests/js/phone-mic.test.mjs` (the send releases at once; no resume without a pause; the timer and the return path; the new behaviour tests
  fail on the pre-fix bridge). Contract: `ai/CONTRACT.md`, "Microphone release".

## 2026-12-24 (UTB-995-1: the microphone comes back after a typed question)

- `trackTextFocus` (`src/utubot/web/ui/js/phone/bridge.js`) keeps a `held` flag (true from `pause()` to the next `resume()`) and a `releaseNow()`
  that cancels the pending timer and resumes once. Two new listeners on the tracked target: `submit` (a typed question was sent; the Android
  keyboard closing does not blur the field, so no `focusout` ever came) and `visibilitychange` while `target.hidden` (the page is hidden). The
  timer path clears `held` too, so a resume is never sent twice. `MIC_RESUME_MS`, `micPause`, `micResume` and the pause order are unchanged.
- Tests: `tests/js/phone-mic.test.mjs` (submit and hide resume at once; no resume without a pause; a second resume is not sent; stop removes the
  new listeners). Contract: `ai/CONTRACT.md`, "Microphone release".
## 2026-12-24 (UTB-1489: the phone's screen long poll wakes from `save`, not from polling)

- `ScreenStore` keeps one `asyncio.Event` per user (`_changed`, `_event`); `save` sets the user's event after it writes the row. `wait` now clears the event, reads the store once, then `asyncio.wait_for(event.wait(), ...)` instead of sleeping in a 0.2 s loop, so an idle waiter does almost no database work and a TV report wakes it within milliseconds. The order is clear, read, wait: a `save` between the read and the wait sets the event, so no report is lost (everything runs on one event loop thread, no lock). `LONG_POLL_STEP_S = 0.2` becomes `LONG_POLL_IDLE_S = 2.0`, the longest an idle waiter sleeps without a wake (it still notices a disconnect and a TV that goes quiet); `devicesettings.py` keeps its own `LONG_POLL_STEP_S` for its poll. No route, contract text or setting changed.
- Tests: `tests/test_screens.py` adds `test_the_long_poll_wakes_from_save_not_from_polling` (raises `LONG_POLL_IDLE_S` to 30 s, so a wake under 2 s can only come from `save`) and `test_an_idle_waiter_reads_the_store_rarely` (counts `latest`/`followed` calls, at most 3 for a 1 s idle poll, about 6 before). The old long poll tests pass unchanged.
## 2026-12-24 (UTB-1508: a TV's key can no longer open a browser session that reaches Settings and saved keys, issue #282)

- The bypass: `POST /v1/web-login` refuses only a browser session, so a paired TV's token (or an extension or a config token) mints a one-time
  link, and `GET /web-login/{token}` spends it as a full browser session for that user. `browser_only` in `devicesettings.py` asked only
  `device_id_of(principal) is not None`, and a session principal carries no device, so with two requests a TV token reached
  `GET /v1/me/settings/status`, `GET /v1/me/settings/history`, `GET` and `PUT /v1/me/devices/{id}/settings`, and the secrets routes
  (`GET /v1/me/secrets`, `PUT` and `DELETE /v1/me/secrets/{name}`). The session's `via` was stored but never read back: `resolve_session`
  selected only `user, last_seen, expires_at` and `Principal` had no `via`.
- One helper per caller in `auth.py`: `principal_kind` (`device` / `session` / `config`), `is_web_login_session` and `is_device_originated`
  (a paired TV's token, or a browser session minted by web-login). A session now carries how it was made (`Principal.via`, `SessionInfo.via`,
  read back by `resolve_session`), and `browser_only` refuses a device-originated caller: the same `403 {"error":"forbidden"}` as before,
  nothing written, no retry and no downgrade.
- Decision: every session made by web-login is device-originated, whether a device token or a config token asked for the link, because the
  link does not record which kind asked. Admin routes (`/v1/admin/*`) are not changed: a web-login session of an admin keeps admin access,
  as its device token had.
- The session constants (`SESSION_TOKEN_ID`, `VIA_PASSWORD`, `VIA_TOKEN`, `VIA_TAILSCALE`, `VIA_WEB_LOGIN`) and the new kind constants move
  to `auth.py`; `webauth.py`, `app.py` and `webroutes.py` read them from there. `from_browser` and the settings audit are untouched (the
  audit naming the credential is UTB-424-4).
- Contract: one paragraph in `ai/CONTRACT.md` ("Auth") on what each kind of caller may do.
- Tests: `tests/test_device_settings.py` — a web-login session made from a device token and one made from the config token are both refused
  the browser-only routes and write nothing (both fail against the pre-fix code), and a password sign-in still reaches them;
  `tests/test_principal_kind.py` — the kind and device-originated table over every caller, and a session records the way it was made.
- Clients: the phone and the TV only mint links (`UtubotApi.webSession`, `UtubotClient.webLogin`), so neither changes; the Firefox extension
  has no web-login entry, so there is no parity slice. In the web admin the Settings page, its secrets card and the Filters link are closed
  in a web-login session until UTB-424-3 gives the page a sentence.

## 2026-12-24 (UTB-681-2: the context pack builder; answers use real context, not the thumbnail)

- New `src/utubot/contextpack.py` (plan `ai/RESEARCH_CONTEXT_PLAN.md` sections 2.1 to 2.3 and 2.6, phase 1.2): the frozen dataclasses `Subject`,
  `Fact`, `Body` and `Pack` (version 1, `private_texts()` for the writer-only facts), plus `subject_of` (screen snapshot to subject: `video`,
  `card`, `film`, `menu`, `none`), `intent_of` (closed list by copied English and Turkish patterns: `summarize`, `so_far`, `creator`, `visual`
  only while playing, `pick`, `fact`, `menu`; the empty and default question asks for a summary, never a picture), `build` (ranked facts from the
  stored meta row, the subscription flag and the transcript, with the caps `CHAPTERS_MAX` 10, `DESCRIPTION_MAX_CHARS` 600 and `OTHERS_MAX` 10) and
  `render` (the `<Label>: <text> [<source>]` lines, the transcript heading or the "could not be read" line, then the visible titles for `pick`).
- Pure standard library only: no import of `research.py`, the database or the config; the pipeline switches over in a later slice (UTB-681-3).
- Tests: `tests/test_contextpack.py`, 24 tests, the owner's case first (browse card "Some Scientists Say AI Will Never Outsmart Us" plus "Just
  summarize" names the creator and the subscription and uses the transcript; no `Focused card:` line), then subjects per screen, every intent,
  Turkish questions, the missing-transcript gap, the private relation and the caps.

## 2026-12-24 (UTB-981-1: the phone update feed can carry "what is new" notes)

- Owner (6 Dec, UTB-981): "I wanted version number to be visible. Updates to be what is new. Is there an update? This information to be visible in
  the u·tubot admin." The server half: `GET /app/phone.json` may now carry an optional `changelog`, and the server serves only a clean list.
- `appchannel.py`: `PHONE_CHANGELOG_MAX_ITEMS = 8`, `PHONE_CHANGELOG_MAX_CHARS = 200` and `phone_changelog()`, called by `load_phone_feed` after
  the existing validation. Notes are the non-empty strings of the list, stripped, cut to 200 characters, 8 at most; a `changelog` that is not a
  list (or leaves no note) is dropped with `feed.pop`, so a bad one never turns the feed into a 404. Old files without the key are unchanged.
- Contract: `ai/CONTRACT.md` ("Phone updates (addendum, 2026-12-02, UTB-750)", the Feed bullets) and `docs/server.md` (the `/app/phone.json`
  bullet). The tool that writes `phone.json` next to the APK is outside this repo (UTB-645) and is not changed here; the phone client reads the
  notes in UTB-981-2.
- Tests: `tests/test_app_phone_feed.py` (`test_changelog_notes_are_served`, `test_changelog_is_cleaned`,
  `test_changelog_that_is_not_a_list_is_dropped`); the feed without notes still answers exactly `VALID`.

## 2026-12-23 (UTB-681-1: the metadata cache keeps the channel and video facts)

- `extract_meta` (`src/utubot/transcripts.py`) keeps `subscriber_count`, `view_count`, `like_count`, `upload_date`, `channel_verified`, `chapters`
  (`_chapters_of`, 40 at most, titles 200 chars), `categories` and `tags` (15 at most) from the yt-dlp answer; the existing `store_meta` writes
  them into `video_meta` as it does the rest. Old keys and values are unchanged; no caller changes, and no endpoint returns the new keys yet.
- Tests: `tests/test_transcript_flow.py` (extraction, the caps, the cache round trip), `tests/test_youtube_fixtures.py` (the offline cassette
  serves the facts). Contract: `ai/CONTRACT.md`, "Video facts in the metadata cache".
## 2026-12-24 (UTB-588: Later shows only the work that is still waiting or processing)

- Owner (1 Dec): "Processed, Inbox and now Later almost showing the very same contents. At least 'later' should become empty once done and moved to
  processed / inbox." Cause: `ShelfService.groups` kept a third `ready` group - a ready job, a ready cut and every non-dismissed Inbox row put the video
  in it - so finished work stayed in Later next to Inbox and Processed.
- `shelf.py`: `STATE_READY`, `JOB_READY`, `CUT_READY`, `INBOX_KINDS`, the Inbox query and the `ready` set are gone and `GROUP_ORDER` is
  `(waiting, processing)`. Jobs are read with `status IN (queued, running)` and cuts with `state IN (waiting, needs_transcript, building)`; a video is
  `processing` when any of its work runs, else `waiting`, and work that is only ready, failed or cancelled lists nothing. The item keeps `video_id`,
  `title`, `thumbnail`, `duration_s`, `updated_at`, `progress`, `state` and drops the four result flags; the `transcripts.cached_meta` and
  `THUMBNAIL_URL` fallbacks stay. `app.py`'s `/v1/shelf` docstring says "waiting and processing".
- Web UI: `pages/later.js` draws the two cards, with no "Ready" card and no result pills, and its note says finished work is in Inbox and Processed.
- No TV change: `UtubotParser.parseShelf` walks the groups the server sends, so the TV shows the fix once the server is deployed. The dead `ready`
  handling in the TV is UTB-588-2 (not written), and `ai/APP_INTEGRATION.md`'s line about the three flattened groups stays until then.
- Contract: `ai/CONTRACT.md` ("Later shelf") - two groups, no result flags, a video leaves when its requested work is finished, and what a client that
  still reads a `ready` group sees. Parity row `later-shelf` in `ai/BROWSER_EXTENSION_PLAN.md`.
- Tests: `tests/test_shelf.py` (two empty groups; `test_finished_work_is_not_in_the_shelf` - a ready job, a ready cut and a non-dismissed Inbox summary
  list nothing; an Inbox result alone lists nothing; processing still wins over waiting; the limit caps across the two groups and finished work uses
  none of it; another user's rows stay invisible), `tests/js/later.test.mjs` (two cards, only the state pills, and a `ready` group a server still sends
  is not drawn), `tests/test_webui.py` (the `"ready" in later` clause is gone).
- Checked: `uv run pytest -q tests/test_shelf.py tests/test_webui.py` 35 passed, `node --test tests/js/later.test.mjs` 3 passed, ruff clean. On a local
  server with one ready job, `GET /v1/shelf` answered `{"groups":[{"state":"waiting","videos":[]},{"state":"processing","videos":[]}]}`.

## 2026-12-23 (UTB-1397: a follow-up stays in the conversation of the answer it was asked on)

- Two places on the phone page lost the parent of a spoken follow-up. `followup.js` gains `renew()`: a recording runs as long as the user lets
  it, so `setVoice` renews the mark when `transcribing` starts and the 60 s window is not used up by a long recording. `addHeld` keeps a
  `parent` (`logic.js`); `holdQuestion` takes one and both `holdQuestion` callers in `ask` pass the `parentId`, so a follow-up the intent gate
  held keeps it when "Ask anyway" sends with `force`.
- Contract: `ai/CONTRACT.md`, the "Phone research" page paragraph.
- Tests: `tests/js/followup.test.mjs` (a long recording keeps the mark once transcription starts; renew without a mark does nothing),
  `held.test.mjs` (a held card keeps the answer it follows), `askanyway.test.mjs` (a held follow-up's "Ask anyway" POST carries `parent_id`).
- The server side already joins the parent's session (`research.submit`); no server change. Wake-word questions asked with an answer page open
  stay new questions; `FOLLOW_UP_MAX_MS` is unchanged.

## 2026-12-23 (UTB-1316: PR 444 up to date with main; the stopped review round finished)

- Merged `origin/main` into `feat/phone-tv-selector`; the backend conflicts were the two DEVLOGs and `docs/server.md` (main's film-frame paragraph
  plus the new `GET /v1/me/screen/tvs` sentence). `screens.py`, `auth.py`, `phone.css`, the contract and the parity row auto-merged.
- `ScreenStore.latest()` is main's again (the most recent report) for every call that names no device (research, the frame, an ask, the intent gate,
  the agent tools); the Auto ranking moved to `ScreenStore.followed()`, which only the screen poll uses. Main's research session test caught it:
  inside `latest()` a browse report lost to an older playing TV and two subjects shared one session.
- The review round the stopped worker left unfinished: it renamed `deviceField`/`offlineLine` to `askDevice`/`createTurnDevice`/`quietLine` and
  `offline` to `quiet`, and left `tests/js/tvselect.test.mjs` on the old names, so the file could not load. Rewritten (19 tests: the renames, the
  Auto ranking, the stale list, the away tier). `ai/CONTRACT.md` now says what the page says (`No report for <age>`), the ranking and the `active`
  window instead of `Offline`. Nothing else from that round was missing.
- The phone page's new 20 s TV list timer held the `node --test` process open (`tests/js/askanyway.test.mjs` imports the real page), so the DOM
  stub's intervals are unref'd; `chooseTv` no longer writes `app.frameKey`, a field main removed with the frame cache.
- Tests: `uv run pytest -q` 3781 passed; `node --test tests/js/*.test.mjs` 202 passed; `ruff check` and `ruff format --check` clean.

## 2026-12-02 (phone: choose which TV the phone follows)

- Owner report (2 Dec): the phone page could not pick a TV, so a second TV or another room was not handled; the server picked the most recently active one.
- Server: `GET /v1/me/screen/tvs` -> `{"tvs":[{device,name,age_s,active,screen,title}]}`, newest report first, only this user's devices that reported a screen
  (`ScreenStore.tvs`, `tv_title`); `active` is a report within `ACTIVE_HEARTBEATS` (2) x `[screens] heartbeat_s`.
- Page: the "Now on TV" eyebrow is a button with the TV's name and a chevron (`tvpicker.js`), a list of TVs with what each shows and how fresh it is, "Auto (most
  recently active)" first and the default; one TV hides the chevron and the list. Pure logic in `tvlogic.js` (stored choice, labels, freshness, offline hint).
- The choice (`localStorage` `utubot_phone_tv`, in a try/catch) restarts the screen loop and goes out as `device` on the poll, the frame, research and the watch-along
  start; Auto sends none, so the server picks. A choice that is no longer listed falls back to Auto; a TV quiet for 15 min shows Offline with a one-tap
  "Switch to <active TV>" (never switched silently); a running watch-along session keeps its TV.
- Known edges: under Auto with two TVs reporting at once the server's "most recent" can alternate between them (pick one to pin); `GET /v1/me/screen/asks` takes no
  `device` (it lists the user's asks of every TV) and the page does not call the ask routes.
- Tests: `tests/test_screen_tvs.py`, `tests/js/tvselect.test.mjs`, the watch-along start test (`getDevice`). Checked in Chromium at 390 px, dark and light, with a stubbed API
  (keyboard, aria, storage blocked, revoked TV, offline hint); no Android change. Contract: "Which TV the phone follows"; parity row `tv-selector` (not applicable).

## 2026-12-20 (a cut the server built by itself is generated, not applied, UTB-1251)

- Owner (19 Dec): "By default, for movies, it applies trailer cut. It shouldn't be applied by default. It should be by default generated but not applied." Cause: `CutService._selection` answers what a video opens with — the viewer's choice for it, else the preset used last when it has a ready cut — and a ready cut built by a background request counted as that one. Once the Trailer had been picked once, `cut_last_presets` named it, so every film whose Trailer the server built by itself opened with the cut applied: no pick, and past the TV's "Apply ready cuts automatically" (`ai.auto_cuts`, default off) entirely.
- Fix: `_selection` skips a ready cut whose request for this user, video and preset is `background` and `ready` (`_built_by_the_server`: the request row is the record of who asked; its mode is not read from the cut document). The answer then carries no `selection`, the TV offers the cut (its picker row and the ready-cut offer) and it plays only when the viewer picks it. A choice the viewer made is untouched, and a viewer asking for an automatic cut promotes it (`background=0`, and it becomes their choice), so that one still opens with the cut. `cuts.auto_trailer` (default on) still builds the Trailer; `ai.auto_cuts` stays the only switch that applies a ready cut on its own.
- Tests: `tests/test_auto_cuts.py` `TestTheTrailerIsGeneratedButNotApplied` — a generated Trailer leaves `selection` null with its row ready (with the owner's state: the Trailer picked once on another title, so the preset used last is it), one the viewer asked for still opens with it, the preset used last does not apply to another release, a channel-rule cut is not applied on its own, a generated cut remembers no choice and no preset used last, and a generated cut whose request carries another mode is still no selection. Four of the six fail without the fix; the mode test fails on the reviewed `mode=?` predicate. The cuts, settings and device-settings suites: 298 passed. The whole suite on this machine: 3658 passed, 19 failed, every one in `tests/test_research_language.py` and `tests/test_research_tools.py`, which need the optional `research` extra (`lingua-language-detector`, `trafilatura`) this checkout's venv does not carry — nothing in the cuts path. Ruff check and format clean.
- Review fixes (UTB-1264, PR 728): the acceptance test passed without the fix — in a fresh environment nothing had used the Trailer preset, so `_last_preset` was not it, `_selection` never reached the guarded branch and the assertion held anyway. It now carries the precondition and was checked red with the guard removed. `_built_by_the_server` matched the mode on the ready cut document against `cut_requests.mode`: a document's `mode` need not name the request's mode, and a build that missed would still be answered as a selection, so the predicate is gone and the request row decides. `docs/server.md` said "a cut request created or filled remembers its preset/request as the choice" next to the new sentence; it now says only a request the viewer made does, and a background request remembers neither. The review's open questions, checked: `Database.one` is a `fetchone()`, so it is `None` on no row and `row is not None` is the right guard; `cut_requests` carries both `mode` and `background`; a background request remembers neither the choice nor the preset used last (`test_a_generated_cut_remembers_nothing_for_the_viewer`); the UTB-1251 line of `CHANGELOG.md` sits under `## Unreleased`. Red without the fix, verified here: against the `cuts.py` of `main` four of the six fail, the acceptance test among them.
- Minor after PR 747 (UTB-1322): `_built_by_the_server` only checked this user's ready background row. Ready cuts are shared, so when user `partner` opened a film first and the server built its Trailer, the owner (last preset `cut-trailer`, no own background row) still got `source: "last"` and the cut applied by itself. Fix: `_viewer_made_this_cut` replaces the guard — `source: "last"` needs a ready request this user made (background=0) for that preset and video; a stored choice never reaches the branch (the choice path returns earlier), so no `cut_choices` query is needed. Tests: `test_another_viewer_generated_cut_is_not_applied_on_last` (partner opens details, owner's last preset is Trailer, selection stays null; red with the old check), plus `test_the_viewers_own_ready_interactive_request_still_applies_on_last`, `test_a_viewer_who_takes_over_an_automatic_cut_still_gets_it`, `test_a_choice_still_wins_over_last` and `test_a_queued_or_failed_own_request_does_not_open_a_cut` pinning what must not change. Cuts, cuts-api and cuts-queue suites: 153 passed.
## 2026-12-20 (UTB-1256 review round: `enabled: false` answers no items)

- Final review of PR 734: `film_ratings.items()` answered the stored items even when the feature was off, so a server that had run once with the key and then lost it returned `{"enabled":false,"items":[{...}]}` — against the route docstring, `ai/CONTRACT.md` and the emulator mock, all of which say `items` is empty when `enabled` is false. The TV ignores `items` when `enabled` is false, so no visible bug, but the contract and the mock disagreed with the server.
- Fix: `items()` returns `[]` when `not self.enabled()`. Pinned by `tests/test_film_ratings.py::TestCache::test_a_stored_score_is_not_answered_once_the_key_is_gone` and `TestRoute::test_the_key_removed_after_a_score_was_kept_answers_no_items`. `ruff check`/`ruff format --check` green.

## 2026-12-20 (UTB-1256: the scores of a title, asked by IMDb id and kept on the server)

- Owner ask: the IMDb and Rotten Tomatoes scores on every film and series. The backend fetches and caches; the clients only read.
- `film_ratings.py`: one public ratings service by IMDb id (`[films.ratings] url`, OMDb by default), asked at `?apikey=<key>&i=<id>&plot=no` through the address guard. The key is the environment variable `[films.ratings] api_key_env` names: never in the tree, never logged, never in an answer, never sent to a client, and only to that host. `imdbRating` is the IMDb score; the `Ratings` entries whose source names a tomato are the Rotten Tomatoes ones (the critics' score, and an audience one when a source names one - the service names the critics' score today).
- `film_ratings(title_id, type, imdb, imdb_votes, rt_critics, rt_audience, year, runtime, fetched_ms, ok_ms, error)`, one row per title, additive. A score is kept `ttl_s` (a month); a title the service does not know, or a failed fetch, is asked again after `retry_s` (a day), so no row is fetched twice in a row. One call fetches at most `max_ids` (120) titles, `max_parallel` (6) at a time.
- `GET /v1/films/ratings?ids=` (signed in) -> `{"enabled","items":[...]}`; `400` for an id that is not an IMDb id and for more ids than `max_ids`. Without the key: `{"enabled":false,"items":[]}` and no fetch at all.
- Tests: `tests/test_film_ratings.py` (14: the parse and its ranges, the audience apart from the critics, a title with no score, the cache, a month-old score asked again, an unknown title asked once, a failure kept and retried after the wait, the key only to our host, no key no ask, the route's order and dedupe, both 400s, anonymous 401) and the conftest guard `no_films_ratings_network` (a test without its own transport gets a refusing one, like the episode lists).
- Docs: `ai/CONTRACT.md` ("Scores of a title: IMDb and Rotten Tomatoes"), `docs/server.md`, `config.example.toml`.
- Verified: `uv run pytest -q` 3668 passed (the 19 failures are this sandbox and the base: 18 in `tests/test_research_language.py`, `lingua` is not installed, and 1 in `tests/test_research_tools.py`, which fails at base `f2496eb90` too), `ruff check`, `ruff format --check`.
- Lint fix after the push: the timeout guard of `items()` catches the builtin `TimeoutError`, not the `asyncio` alias (`ruff` UP041; the two are the same class since 3.11, so `test_a_slow_service_does_not_hold_the_call` still pins the call's bound).
## 2026-12-20 (research: the PR 725 review fixes, UTB-1243)

- Fable's final review of PR 725 (the UTB-1243 branch on pre-squash PR 723 commits): rebase first, then five scope items, the Turkish give-up regex misses and false positives, and three minors. All fixed here, backend only, offline fakes only.
- Rebase: the branch's last two commits replayed onto `main` (the PR 723 squash), so the PR is the real change again; the task branch carries them.
- Scope: `episode_name` now drops a spelled-out "Season N, Episode N" and the quotes from the resolver's subject ('Stargate SG-1, Season 5, Episode 10, "2001"' keeps "2001"), so the canonical plot query and the subject terms stay short and the evidence round stops firing always; `wider_queries` gives a YouTube video only the subject (no "film plot", "wiki", "episode guide"); the give-up round searches the film only when the question is about the screen (`about_screen`, no `is_film_screen` fallback); each extra round searches queries no earlier round searched (the wider list split in pieces) and stops when none are left; `with_screen_names` no longer tacks the current SxxExx onto a query that names another episode (an SxxExx code or the name of a related episode).
- Turkish `GIVEUP_RE`: the review's seven give-ups are read ("Kaynaklarda bu konuda bilgi yok", "Kaynaklar bunu söylemiyor", "bundan bahsetmiyor", "bilgi bulamadım", "yeterli bilgi bulunmuyor", "hangi bölümü kastettiğinizi" — `kasted` was not a form, `kastetti` is —, "dizinin adını söyler misiniz" — the genitive of a vowel-final noun takes a buffer n, `dizinin`); bare `bilinmiyor/bilmiyorum/bilemiyorum` count only with a source or subject word within three words (a bare one is a fact of a good answer), `söylemiyor` the same, `netle[ştir]` is `netle(?:ş|ştir)` and the asked verbs reject their infinitive ("filmi söylemek gerekirse" is no give-up). `BELOW_SPOILER_RE` catches "spoiler içinde", "spoiler olarak aşağıda", "spoiler bölümünde" and the PR's own Turkish spoken default line.
- Minors: the leak exemption's `known` is the viewer's words of the whole thread (`known_words`: this turn's `raw_question` plus the earlier turns' in the chain), not the current one alone; the repair lines are tested in every answer language and the German spoken line is informal ("deiner Stelle", like the others).
- Tests: `tests/test_research_final_review.py` (the spelled-out subject keeps "2001"; the video's wider queries; the give-up in front of a film the question is not about is not searched again; the give-up rounds search new queries and stop; the review's Turkish give-ups read, the good Turkish answers do not; the current episode code stays off a related-episode query, in the function and end to end; the Turkish pointer forms; the repair lines in every language; a spoiler run said in an earlier turn is not a leak), `tests/test_research_resolve.py` (the give-up test names its screen question, the review's rule; the plot page of the test world answers the Host header, the urlguard pins the connection to the resolved IP, so `request.url.host` is the IP and the read of the page never answered). Full suite 3712 passed; `ruff check` and `ruff format --check` clean.
- Contract: `ai/CONTRACT.md`, "Phone research: the review follow-ups of the spoiler repair".

## 2026-12-19 (research: the two open follow-ups of the PR 723 final review, UTB-1243)

- Cause (Fable's final review of PR 723, confirmed by running that branch's code): `GIVEUP_RE`, `BELOW_SPOILER_RE`, `SPOILER_SPOKEN_DEFAULT` and `SPOILER_WARNING_DEFAULT` were English only, so a Turkish give-up ("Kaynaklar ... bilgi vermiyor", "yeterli bilgi yok", "hangi film olduğunu bilemiyorum") was never searched again and was cached like a good answer (`_reuse`, `thread_about_screen`), a Turkish pointer at a spoiler the answer does not carry ("spoiler'ın arkasında") was not a consistency problem, and a repair could put an English line in a Turkish answer. And `validate_answer` exempted the spoiler runs the *resolver's rewritten* question held: the rewrite names the subject and the topic, so a real leak passed (`spoiler_leaks(answer, None, rewrite) == []` on the SG-1 "2001" spoiler while the viewer asked "will the message stop them repeating").
- Fix: `GIVEUP_RE` and `BELOW_SPOILER_RE` carry Turkish forms next to the English ones (the way `DEICTIC_RE`, `VAGUE_RE` and `MULTI_CUE_RE` already do); the other answer languages keep the English shapes until a card names them. The two repair lines come from `SPOILER_WARNING_DEFAULTS` / `SPOILER_SPOKEN_DEFAULTS` (one per answer language, English as the fallback, the shape of `CHATTER_ANSWERS`) and `validate_answer`, `redact_spoiler_leaks`, `fallback_answer` and `_kept_spoilers` take the answer language. `validate_answer` takes `known`, the viewer's own words, for the exemption and falls back to `question`; `_pipeline` passes `research_tasks.raw_question`.
- Not changed, the review accepted them: `_kept_spoilers` keeps a well-formed spoiler block without the full block validation; a general question misses the cache per position bucket.
- Tests: `tests/test_research_final_review.py` (a Turkish give-up and a Turkish pointer; the repair lines in the answer language and the English fallback; the exemption on the viewer's words and not on the rewrite; a Turkish give-up searched again and not cached; a leak the rewrite would hide is repaired end to end). Full suite 3695 passed; `ruff check` and `ruff format --check` clean. Offline fakes only: no live model or search run (the owner rule).
- Contract: `ai/CONTRACT.md`, "Phone research: the review follow-ups of the spoiler repair".

## 2026-12-19 (UTB-1246: a user who never chose has no subtitle language of their own)

- Cause (owner, 19 Dec): the TV opens a film with subtitles on in the language of the remembered choice, and `DEFAULT_CHOICE` pinned a new user to `"en"`, so the viewer's subtitle language of the TV's settings never applied until they picked a track by hand.
- Now: `DEFAULT_CHOICE` is `{"on": true, "lang": "", "last": null}`. An empty `lang` is "no language of its own": the TV turns subtitles on in its own subtitle language (English when that is empty). `_choice` already keeps an empty `lang`, so no validation change; an older TV resolves `""` to English as before, and a document the TV PUTs keeps the empty language instead of being filled in.
- Tests: `tests/test_film_subtitle_prefs.py` (7): the new user reads the empty language, an empty `lang` survives a PUT and a GET, an unreadable stored document still reads as the default. `ruff check`/`ruff format --check` clean.

## 2026-12-19 (research: final-review fixes, UTB-1238)

- Fable's final review of PR 723 found the plot machinery firing outside films. Fixed: canonical plot queries, the evidence round and the subject-first order run only for a film or an episode on screen (`is_film_screen`), never for a YouTube video; the planner always keeps at least one query slot; a question that is not about the screen drops the resolver's subject.
- A give-up is read from the spoken line only (`is_giveup`): "historians cannot determine..." in a good answer's text no longer triggers a wider round. The give-up and evidence rounds merge their sources into the first round's (`merge_found`) and do not run when there is nothing wider to search.
- The resolver is skipped for watch-along remarks (background) and for a quick question the word gate already puts on the screen with no thread; in quick mode it runs under `quick_budget_s`. Watch-along drops `ASKS_FUTURE_NOTE` and the "Next episode" context line. Unusable resolver JSON puts the question on the screen only for a film, not a video.
- `redact_spoiler_leaks` re-checks after the sentence cut and drops whatever public part still shows a spoiler run (a run across a sentence boundary).
- Tests: `tests/test_research_final_review.py` (video gets no plot queries and keeps the planner query, no evidence round for a video, the film keeps a planner query, give-up from spoken only, a general question written once, quick fast path skips the resolver, watch-along has no resolver/future note/next episode, a cross-sentence leak). Full suite 3690 passed; ruff clean. Live owner query re-run (single and thread): both answer from the "2001" wiki page with the ending in a spoiler block.

## 2026-12-19 (research: a spoiler leak is repaired, not thrown away, UTB-1238)

- Cause (live run of the owner's Stargate SG-1 "2001" question with real models and search, after UTB-1239/1240/1241): the writer produced a correct answer with the ending in a spoiler block, but its public text repeated a 5-word run of the spoiler ("the note from the future"). Both writes were rejected for the leak and `fallback_answer` dropped every spoiler block, so the answer said "the outcome is in the spoiler below" and had none.
- Fix: `validate_answer(..., repair_leaks=...)` — the first leak still goes back to the model; on the last attempt `redact_spoiler_leaks` drops the leaking sentences (text, spoken, cards, document) and keeps the spoiler block. Spoiler runs the question already holds are not secrets (`_secret_phrases(answer, known=question)`). `fallback_answer` keeps well-formed spoiler blocks hidden (`_kept_spoilers`).
- Tests: `tests/test_research_spoiler_repair.py` (built from the live reply); two tests in `tests/test_research_spoiler.py` now assert the spoiler stays only inside its block instead of nowhere. Full suite 3682 passed; ruff clean.
- Live check (`/root/code/temp/utb1238-live/live.py`, single question and the two-turn thread): both answer the question about the episode, cite stargate.fandom.com/wiki/2001_(episode), keep the ending in a spoiler block.

## 2026-12-19 (UTB-1241: short plain queries and plot pages first, answers never hedge when a plot page was read, UTB-1238 addendum)

- Cause (live evidence, third report on UTB-1238): the resolver now names the episode, but retrieval fails. The generated queries are long, quoted and stuffed ("Stargate SG-1 Season 5 Episode 10 \"2001\" ... S05E10 warning message outcome") and SearXNG returns junk (Facebook, podcasts, Babylon 5); the plain "Stargate SG-1 2001 episode plot" returns the plot page. The answer then hedges ("sources don't cover the plot"); the follow-up says "the answer is below, behind a spoiler" and has no spoiler block.
- Fix 1 — query style: `PLAN_SYSTEM` asks for short plain keyword queries (3 to 7 words, no quotes, no question words or abstract phrasing, an `S05E10` code only when it stands alone). `plot_queries` builds the canonical plot query from the screen's own fields (series + episode name from the resolver's subject or the screen title, never the planner): `<series> <episode name> episode plot`, a film `<title> <year> film plot`, and one per related episode. `_plan_and_search` always merges them into the planner's queries (capped at `max(count, len(canonical))`), so a bad planner cannot lose them; `wider_queries` (round 2 and the give-up set) carries them too and keeps the resolver's subject as the first fallback.
- Fix 2 — source quality: `[research] preferred_source_hosts` (fandom, wikipedia, imdb, gateworld, tvtropes, reddit) and `low_quality_source_hosts` (facebook, instagram, tiktok, twitter, x, pinterest, telegram, podcasts, spotify) are host-suffix lists, settings not code. `_read` ranks `found.sources` with them (stable, each group keeping its search rank) before reading the top `read_pages`, so the plot pages are read and seen first and the social pages only fill in while no better result exists.
- Fix 3 — evidence judge: in accurate mode, after the first read, when no read page's text carries both the series and the episode name (`subject_terms`/`any_mentions_subject`), one more round runs `wider_queries` and reads again before writing; `subject_first` then gives the writer the pages that name the episode first.
- Fix 4 — answer consistency: `consistency_problems` flags an answer whose text points at a spoiler block it does not carry (`BELOW_SPOILER_RE`) or a spoken give-up while a read page names the episode; `_write` rewrites once with the problem named (`CONSISTENCY_NOTE`) and keeps the second answer.
- Config and schema: `preferred_source_hosts`, `low_quality_source_hosts` in `config.py`, `config.example.toml` and `ai/settings/server_schema.json` (both live lists). No wire change, no new column.
- Tests: `tests/test_research_queries.py` — the canonical plot query is built from the fields and searched and the plot page read and cited while the junk social page is not; the evidence round fires when no read page names the episode and the plot page is then cited; `plot_queries`/`series_name`/`episode_name`/`wider_queries`/`rank_sources`/`subject_first`/`consistency_problems` as units; an answer that points at a missing spoiler and a hedge a read page contradicts are each rewritten once. The full suite stays green (`uv run --extra research --extra asr pytest -q`, 3678 passed) and `ruff check`/`ruff format --check` pass.
- Self-review (checkpoint): the canonical query is gated on the resolver's `subject` (a general question on no screen, or a deictic question with the resolver down, gets none); the evidence judge and `subject_first` are gated the same way, so a bridge question on a video screen is not forced into an episode round. `wider_queries` keeps the resolver's subject (with its `S05E10`) as the first fallback because `test_wider_queries_name_the_series_episode_wiki_guide_and_related` pins it; the short plain style lives in `PLAN_SYSTEM` and the canonical queries. `_plan` keeps its nine-argument signature (the quick-budget test monkeypatches it), so the merge is in `_plan_and_search`. The consistency rewrite shares the write repair budget (one rewrite in all); a schema-broken first reply therefore forgoes the consistency rewrite. Assumption: the acceptance live run (cases A and B) is the coordinator's — the SG-1 "2001" plot page is reached by the canonical query and cited without a hedge, which the offline fakes mirror; the live harness at `/root/code/temp/utb1238-live/` is outside this sandbox.
- `ai/CONTRACT.md` (the UTB-1241 addendum) and `docs/server.md` ("Phone research") record the query style, the two host lists, the evidence round and the consistency rewrite.

## 2026-12-19 (UTB-1240: follow-ups carry the earlier question and the screen, UTB-1238 addendum)

- Cause (owner, second report on UTB-1238): "When it can talk about the episode, it acted like it didn't know about my question, and when it is talking about my question, it doesn't." UTB-1239 added `_resolve` and passed `earlier` (the thread) to it, but nothing made a follow-up carry the earlier question: each turn still decided on its own words. A follow-up that only adds context ("I mean this episode, it continues the 2010 episode") searched for the episode and lost the question; a follow-up whose parent gave up re-asked nothing; `PLAN_SYSTEM` still said "Build each query from the question's own words".
- Fix 1 — the resolver merges the thread: `RESOLVE_SYSTEM` now says that when the context has "Earlier in this conversation" the question follows those turns and the thread is one question — a follow-up that only adds context or corrects the subject is the earlier unanswered question restated with that context, a follow-up after a give-up answer is that earlier question asked again, and the repaired question is the whole thread in one self-contained question naming the title and the episode, never the follow-up alone.
- Fix 2 — `about_screen` is inherited from the thread (`thread_about_screen`): true when a screen state exists and a turn of the chain described the scene (`research_tasks.scene`, written only on an about-screen turn) or its stored answer is the give-up one (`stored_giveup`, the `giveup` mark UTB-1239 added); the chain is walked as `conversation` walks it, bounded by `followup_depth`. The inheritance holds even when the resolver is down, so a follow-up keeps the screen without a model call.
- Fix 3 — the resolver runs for follow-ups: the gate in `_pipeline` is `state or earlier` instead of `state`, so a follow-up with no screen state (an old report, no TV) still merges the thread; the regex fast path no longer skips it. `_resolve` skips the `Screen:` part when there is no screen, and the "Resolved the question" step compares the screen before and after (it used to compare the resolver's own `about_screen` with the regex).
- Fix 4 — the planner builds from the resolved question: `PLAN_SYSTEM` says so in place of "from the question's own words"; the writer already got the resolved question (`_write`, `_scene` and `validate_answer` are called with it), the raw words stay in `research_tasks.raw_question`.
- Tests: `tests/test_research_resolve.py` — the two-turn thread (turn 1 the garbled question with the search finding nothing, a give-up answer; turn 2 "I mean this episode, it continues the 2010 episode" with `parent_id`): the resolver input holds turn 1's question and the screen lines, the planner and the writer question line is the resolved question, every query names Stargate SG-1 and the answer cites the plot page and is not a give-up; a follow-up with no deictic word inherits the screen of its thread, whether the parent gave up or described the scene, and a follow-up whose parent had no screen of its own inherits it from the turn before that (the chain walk, not only the parent); a follow-up with no screen still merges the thread; the prompt rules; `stored_giveup`. `World.chat` takes a callable `resolve_reply` so the test's resolver can echo what it was given. Without this change the three inheritance tests, the no-screen follow-up, the prompt rules and `stored_giveup` fail; the thread test guards the merge the prompt asks of the model, which a fake resolver cannot show.
- No wire change, no new setting: the task view, the steps and the cache key are as UTB-1239 left them. `ai/CONTRACT.md` (the resolve addendum) and `docs/server.md` record the merge, the inherited screen and the planner rule.

## 2026-12-19 (UTB-1239: resolve the on-screen subject before searching, UTB-1238)

- Cause (Fable review of UTB-1238): a dictated question with no deictic word ("...the message eventually will be enough from the future...") failed the `refers_to_screen`/`is_visual` regex, so the screen was dropped everywhere (no scene brief, planner context "", no title/S05E10 in the queries, no screen lines for the writer); the prompts told the model to give up ("say so when they do not tell", "answer from the context only and say so"); accurate mode was one pass; UTB-1115's `cache_key` dropped the screen; `_context` had no episode name or neighbours.
- Fix 1 — resolve step: `_resolve` (RESOLVE_SYSTEM, `[research] resolve_model`/`resolve_max_tokens`, empty = `[llm.summary]`) runs whenever a screen state exists, on the question, the screen lines (with the subtitles and the episode fields), the earlier conversation and the raw spoken words. It returns `{about_screen, confidence, question, subject, related, asks_future}`; the repaired question is used for planning and writing (the raw one stays in `research_tasks.raw_question`), the subject goes to the planner, `asks_future` adds one line to the writer context. The regex stays only as a fast path to `about_screen=true`; unusable JSON takes the question to the screen when a film or video is on it (`resolve_fallback`); a model failure keeps the old regex gate. A step ("Resolved the question: ...") is logged only when the resolver changed something.
- Fix 2 — planner: PLAN_SYSTEM with a subject makes every query name it (title, season, episode, episode name), one for the plot or ending, one for related episodes; `with_screen_names` still applies whenever the resolver says `about_screen`.
- Fix 3 (minimal) — accurate rounds: after writing, a give-up answer (`is_giveup`: the sources do not tell, or the viewer is asked to name the film/episode) triggers one more round of wider queries (series + episode name, wiki, episode guide, related episodes), a read and a write, up to `[research] accurate_rounds` (2) in all.
- Fix 4 — writer: WRITE_SYSTEM never asks the viewer to name the film or episode when the context names one and gives the most likely answer with its uncertainty when the evidence is thin; the accurate no-source prompt no longer says "answer from the context only and say so" (quick keeps it).
- Fix 5 — cache: a give-up answer is marked `GIVEUP_KEY` and never served from the cache (like `FALLBACK_KEY`); `cache_key` holds the screen whenever a screen exists (UTB-1115's screen-less keying for on-screen questions is gone; a general question with no screen is unchanged).
- Fix 6 — context: `_context` adds `Season:`, `Episode:`, and the episode name with the previous and next episode names from the kept list (`film_episodes`, via the film source key) when known.
- Config and schema: `resolve_model`, `resolve_max_tokens`, `accurate_rounds` in `config.example.toml` and `ai/settings/server_schema.json`; the ten `tool_*`/`transcribe_*` fields UTB-1088 added get their schema entries too, so `test_server_settings.py::test_every_research_field_has_a_schema_entry_or_is_a_secret_pointer` passes (it failed on main).
- Tests: `tests/test_research_resolve.py` — the review's regression (SG-1 S05E10 "2001" paused at 848 s: accurate, planner has the film lines, every query names Stargate SG-1, one mentions 2010/sequel, writer has the screen lines, the answer cites the plot page and keeps the future in the spoiler block), the resolver bad-JSON fallback, the second round when the first found nothing, the give-up answer searched again and never cached, the episode fields, and no resolver call without a screen. The `World` fake answers the resolver with what the old regex gate answered, so the existing tests keep their behaviour; `test_research_general.py`'s cache test now pins the new keying.
- Known, not from this change: the `test_research_language.py` failures here need the optional `lingua` extra (not installed in this worktree) and `test_research_tools.py::test_a_link_found_in_a_read_page_becomes_openable` fails on main too.
- No wire change: the task view keeps its shape; the resolve step is a `context` step and only appears when the resolver changed something.
## 2026-12-09 (UTB-1159: G3 briefing writer, one call over public pages)

- Cause: G1 stored briefings but nothing wrote one; a briefing needs pages read and a model that writes the magazine document.
- Now: `briefing_writer.py` plans up to `[briefing] search_queries` queries (`summary` task), reads public pages through the research mode's search and page reader (`[researchmode]` lists, caches and pacing), makes one call on `[llm.briefing]` (alias `heavy`, feature `briefing`, deadline `[briefing] write_deadline_s`), checks the document with the G1 validator (one repair call names the problems) and stores it. `POST /v1/me/briefings` `{subject, language?, mode?}` returns `201 {id, mode, page_count}`; a bad body is 400, a failed writer 502 with a plain reason.
- Only open-web pages are read, so a briefing is never `private`; a model reply that claims private is stored as not private. No media is filled (G4); `assets` stays empty.
- The server makes the id; a model id is ignored. Research mode off or no search URL refuses before any model call.
- `GET /v1/me/briefings` now reports `page_count` (was `pages`, a count), as the G1 review asked.
- Assumptions (no owner answer in this run): default mode `accurate` (10 pages); the route is `POST /v1/me/briefings` to match G1's prefix; the heavy alias is a new `[llm.briefing]` task rather than `[llm.smart]`; a cloud alias is allowed only because the writer reads public pages alone.
- Tests: `tests/test_briefing_writer.py` (22: a stubbed model and the research mode's fake web; page count by mode, repair, refusals, server id, private, route auth and 400/502). Mutation check: no repair, the model's id trusted, and the research switch ignored each fail a test.
- Fix round 1 (review of PR #695): the POST response returns `page_count` (was `pages`), `_tag_features` tags `briefing` so a loaded `[llm.briefing]` keeps its feature for overrides and telemetry, a non-string `mode` and a subject with markup are 400, and the fallback title is capped at 120 characters; tests cover the example config, non-string mode, markup subject and a long subject without a model title.
- Known, not from this change: `tests/test_server_settings.py::test_every_research_field_has_a_schema_entry_or_is_a_secret_pointer` fails on `origin/main` too (UTB-1115 entry).
- Live model: `scripts/briefing_live.py` is for the owner by hand; it was not run here (no model endpoint or search engine in this worktree).
- Not in G3: the TV host, template, media fill, presence and the phone. The phone and TV do not read briefings yet.
## 2026-12-09 (UTB-1161: G4a picture store and G4b Commons resolver for briefings)

- Cause: a briefing slot needs a real, licensed picture with its credit, kept on the server, never hot-linked. Nothing did that: the research picture route serves only URLs the research recorded, from a memory cache.
- Now: `briefing_resolve.py` asks Commons once per slot query (licence and author from `extmetadata`, size floor, raster types only, rank order, no repeats). `briefing_assets.py` fetches a chosen picture through the guarded client, sniffs it, re-encodes it as a JPEG with the metadata dropped, resizes the longest side to `[briefing] asset_max_side`, dedupes by the sha256 of the kept bytes and keeps it for `asset_keep_days`.
- Schema: additive `briefing_assets` (with `data` BLOB) and `briefing_resolved` (source url to asset). `[briefing]` config section with eight `asset_*` fields.
- Not built here: the page compiler that picks a candidate and the typographic fallback (G3a), the web-image resolver (G4c), clip finder (G4d), AI illustrations (G4e), the person-slot rule (G4e). The G1 schema is on `conduktor/UTB-1117`, not on main; the picture fields follow its slot shape (`origin`, `credit`, `license`).
- Tests: `tests/test_briefing_assets.py` (21 cases: JPEG and PNG kept, resize and no upscale, EXIF dropped, dedupe, repeat source not fetched, text and error answers refused, a BMP that Pillow can decode refused by the sniff, declared and streamed size caps, minimum side, pixel cap, broken body, private address, prune at `asset_keep_days`, refetch after prune, no Pillow); `tests/test_briefing_resolve.py` (17 cases; hand-written Commons-shaped answer in `fixtures/briefing/commons/search-harbour.json` (not a recorded API answer; to be replaced by a recording): licence, author with HTML stripped, no-licence, SVG, too small and repeat dropped; request shape; empty, error, non-JSON and private-address answers); `tests/test_config.py` (the `[briefing]` example matches the defaults).
- Found while testing: the request asked for `formatversion=1` but the parser expected the list shape of version 2; the request now asks for version 2 and the fixture uses it.
- Found while testing: the host is pinned to its IP for the connection, so a test that checks the request URL sees the IP; the tests check the `Host` header instead.

## 2026-12-08 (UTB-1115: G0a general questions with no TV)

- Cause: research assumed a TV. The writer prompt said "what is on their TV", the cache key always took the screen position (a general question missed the cache every 30 s of playback), and `submit` took the TV's last state with no age limit (yesterday's film became the subject of "who is he").
- Now: `_fresh_screen` gives no screen for no report, a report older than `[research] screen_max_age_s` (600 s, live) or screen `away`. The writer prompt is a research assistant whose screen context is optional. `cache_key` keys the screen only for a question that points at it. A general question joins the `other` session and a vague follow-up with no screen links to the last one, without a position check.
- Step text: "No screen is in use; answering from the question alone".
- Tests: `tests/test_research_general.py` (empty, away and 10-minute-old state; same key at two positions; on-screen question unchanged; no "on their TV" in the prompt; session and follow-up with no screen). Three older tests moved to on-screen or non-vague wording where they pinned the old keying: the position-bucket test asks an on-screen question now, and the fallback-cache and TTS-cache tests ask a question with a subject of its own, because a short question with no subject is now a follow-up (no cache by design).
- Self-review fix: a state with no known `screen` kind is no screen too (`SCREENS` check), tested with a state that has no screen key and with a 10-minute-old state on the onset path.
- Known, not from this change: `tests/test_server_settings.py::test_every_research_field_has_a_schema_entry_or_is_a_secret_pointer` already fails on main (the `tool_*` and `transcribe_*` fields have no schema entry).
- Live proof on svc is not run here (no svc access from this worktree).
## 2026-12-08 (UTB-1117: briefing schema, validator, store, fixture; G1)

- `briefing.py`: the document (`Briefing`, pydantic, closed page types, closed animation list, `extra=forbid`). `problems(doc)` returns each error with its path; cross-field checks (page count by mode, asset ids, related video ids, sources page) run after the schema passes.
- Store: table `briefings(user, id, json, created_at)`; `created_at` is stamped by the store's clock, so the 30-day TTL counts from storage (`[briefing] keep_days`). Pruned on every write and read. Routes `GET /v1/me/briefings` and `GET /v1/me/briefings/{id}`; another user's id is a 404.
- CLI `utubot briefing-check <file>` (exit 0 valid, 1 with problems, 2 not JSON).
- Fixture `fixtures/briefing/demo.json` (10 pages, every type) with five generated placeholder JPEGs in `fixtures/briefing/assets/` (drawn with Pillow for this repo, CC0, no real pictures). Its video ids are synthetic.
- Survey (library first): pydantic (already a dependency) for the schema, its error paths and the JSON schema; no new packages.
- Tests: `tests/test_briefing_schema.py` (every page type, budgets, counts, asset ids, TTL at 31 days, another user 404, CLI exit codes).
- Not in G1: the TV host, template, writer, fill skills, presence. The phone and TV do not read briefings yet.

## 2026-12-07 (UTB-1090: server settings review fixes, PR 640)

- Restart baseline is taken after `apply()` from the effective config, so a restart key already stored does not stay flagged after a restart.
- `change()` builds the candidate config, writes the transaction, then swaps `cfg.research`; a failing write leaves config and overlay unchanged.
- A stored row that no longer fits is skipped back to the file value and named in `document()` (`from: config`, `note`); boot continues. When two stored rows conflict, the later key in sort order is the one skipped.
- `min_len` is enforced for string and model settings.
- Schema covers the seven `[research]` fields UTB-1082 added (`frames_max_count`, `quick_budget_s`, `followup_window_min`, `followup_position_s`, `scene_model`, `scene_max_tokens`, `scene_max_chars`), all live.
- Test through a real service: a live `frame_keep_days` change reaches `ResearchService.prune_frames()`.
- Module docstring now says `[research]` only; the admin surface is not the per-user settings search.

## 2026-12-07 (UTB-1082: quick mode and scene brief review fixes)

- Quick mode: scene, plan and search run as one lane and vision in parallel, each under the quick budget; a test now fails if they run one after another.
- Vague auto-link skips watch-along and background questions on both sides, and needs the playback position within `followup_position_s` (120) of the last question.
- Phone: the answer-mode store reads `localStorage` through a guard, so blocked storage cannot break the module.
- Not done: a phone Settings entry for the default answer mode; it is only the page toggle for now (follow-up).

## 2026-12-07 (UTB-1073: research scene brief and vague follow-ups)

- Scene brief step (`research.py`, `_scene`): from the screen title and episode, the captions near the position and the picture description, one model call writes a short brief (who is on screen, who is meant, what happens). It goes to the planner and the writer; a failure only drops it.
- Queries about the screen carry the title and episode (`with_screen_names`, `screen_names`): `Blade Runner 2099 Shea Whigham S01E03`. The writer is told a recognised person gets his role in the title on screen.
- Vague follow-ups: a question with no subject of its own (pronoun, why, at most 3 words) on the same title within `followup_window_min` (10) minutes links to the last question automatically (`_followed_task`). An explicit question never links. Follow-ups do not use the cache of the same words.
- Config: `followup_window_min`, `scene_model`, `scene_max_tokens`, `scene_max_chars`; column `research_tasks.scene` (additive).
- Tests: `tests/test_research_scene.py` (actor in title, failed brief, vague link, window and title limits, explicit question); existing research tests updated for the new step and for the cache test's question.
- Assumption: a scene brief is made only for questions about the screen (deictic or visual), so chatter and plain questions cost no extra call.
## 2026-12-07 (UTB-1088: agent tools C1 and C3 final-review fixes, films first-class, tool registry)

- `research_tools.py` holds one `TOOLS` registry (name, description, JSON schema) for the agent loop (C4): `captions`, `search_web`, `read_page`, `screen`, `transcribe` and `frames`. `ToolSession` is one research question: its `TaskReach` and its own `TranscribeBudget`, so the question's transcription total is never shared with another question. Unknown tools and malformed arguments are refusals, never raises.
- Films: `captions` refuses a non-YouTube id as before; a film is read by `film_captions` from `film.subtitles_near` (the TV's subtitle lines near the pause, each running to the next line or `tool_film_cue_s`). Nothing from a film is stored (the lines change with every pause).
- `captions` counts lines from the filtered list. The condensed cache key uses the picked segments' bounds (`span`, three decimals), so ranges under a second apart get their own rows.
- Condensed rows gain `unit` (`tokens` for a whole video, `chars` for a span; the column defaults to `tokens`, so old rows keep their meaning). Every reader filters on it. `artifacts.py` lists and purges span rows as `<video_id>@<span>`, matched by prefix length (no LIKE wildcards).
- `transcribe(...)` takes `budget` as a required keyword. The source is validated (playlist, video id, playing screen) before any budget is taken; a refused slice gives its seconds back. A film cut is always mono 16 kHz (`channels=1`, the 6-channel downmix is ffmpeg's `pan`). A window the byte cap cut short keeps what arrived: `clamped` is `short` and `end_s` is lowered. The track probe timeout is `[research] transcribe_probe_timeout_s`. Type guards: a bad `film`, `position_s`, `duration_s` or `video_id` is a fixed refusal, never an exception.
- Pages: `reach.learn_page` makes a link found in a read page openable (tested).
- `screen()` stays synchronous: it reads one row from the store and does no I/O.
- Tests: `tests/test_research_tools.py` (films, span cache, purge, registry, session), `tests/test_research_transcribe_tool.py` (six-channel film is mono 16 kHz, three calls stop at the total, refund, truncation, ASR timeout, end of title, no audio and unreadable tracks, bad types).
- Config: `tool_film_cue_s`, `transcribe_probe_timeout_s`; `config.example.toml` updated.

## 2026-12-07 (UTB-1081: server settings route for [research], admin only, audited)

- Survey (library first): the UTB-680 registry (`ai/MCP_CONFIG_PLAN.md`) is a plan on its own branch, not in `main`; nothing to reuse as code. Reused its model only: an admin overlay over `config.toml`, an audit row per change, restart flags. No new dependency.
- New `ai/settings/server_schema.json` (68 keys, one per `[research]` field except `tts_key_file` and `browser_token_env`), with defaults checked against `ResearchConfig` by a test. Kept out of `ai/settings/schema.json` so the user and TV schema (Java and web) does not change.
- New `src/utubot/server_settings.py`: the loader and validator, the overlay (`server_settings` table), the audit (`server_settings_audit`, token id only), `apply()` at start before services are built, and `change()`: all changes validated as one configuration, then one transaction; `null` removes the overlay.
- Routes in `app.py`: `GET`/`PUT /v1/admin/server-settings`, `GET /v1/admin/server-settings/history`; all `admin_user` (non-admin `403`).
- Restart keys: `workers` and `image_cache_mb` are read at construction; `browser_mcp_url` and `browser_gateway_url` are not read by the running server (only the CLI reader), so they are marked restart. Every other key is read per use and applies at once.
- Packaging: `pyproject.toml` ships the server schema in the wheel.
- Tests: `tests/test_server_settings.py` (39): schema completeness, defaults match code, type checks, precedence over the file, restart flag, batch validity, audit, admin refusal.
- Full suite: 18 failures in `tests/test_research_language.py`, the same on the clean base (not caused by this change; not fixed here).

## 2026-12-06 (UTB-1046: research browser reader on the official MCP SDK, fail closed, safety merged)

- `web_reader.py` now uses the official MCP Python SDK (`mcp` 2.3, `streamable_http_client` + `ClientSession`) instead of the hand-written HTTP client. Thin wrapper kept: the global lock, the two-tool allowlist, `RESEARCH_MCP_TOKEN`, timeouts and outcomes. One session per read, ended when the read finishes.
- Fail closed: a snapshot with no `Page URL:` line is `failed`, never the requested URL. An `isError` tool result is `failed`.
- The snapshot cap (`[research] browser_snapshot_max_bytes`, 256 KiB) is enforced while the body is read, not after.
- Safety merged from UTB-1032 into `read_page` (`web_reader.py`): owner-only gate (`users.toml` `research_browser`), URL pre-check and final-URL check (`unsafe`), foreign-host snapshot discarded and retried once, cross-domain result is `login_required`.
- Registrable domain from `publicsuffix2` (bundled public suffix list, no network) instead of `TWO_LABEL_SUFFIXES`.
- Dependencies added with uv: `mcp>=2.3`, `publicsuffix2`.
- Tests: `tests/test_web_reader.py` (protocol against a fake server through the SDK transport) and `tests/test_web_reader_safety.py` (`read_page`).
- UTB-1032 (PR 587) is merged into this branch and closed as superseded.
- Live proof on svc (`utubot reader-check`) is still pending the I0 infrastructure gate.

## 2026-12-06 (UTB-1030 checkpoint B1: the research browser reader, MCP over HTTP client)

- New `src/utubot/web_reader.py` (`WebReader`): Playwright MCP over Streamable HTTP. `initialize`, `notifications/initialized`, `Mcp-Session-Id` on later calls, JSON or SSE answers, one re-initialize when the session is gone, bearer token from the env var named in `[research] browser_token_env`. Only `browser_navigate(url)` and `browser_snapshot()` are sent.
- One process-wide asyncio lock (`_browser_lock`): a caller waits `reader_wait_s` (20) then gets `busy`; a read is cut at `reader_timeout_s` (30) with `timeout`. Returns `(final_url, snapshot_text)`.
- Config: `[research] browser_mcp_url` (empty, no default host), `browser_token_env`, `reader_wait_s`, `reader_timeout_s`; in `config.example.toml`.
- CLI `utubot reader-check <url>`: prints final URL, outcome and the first 300 characters.
- Not here by design: login detection, URL safety, owner gate (B2, B3); the pipeline is unchanged.
- Tests: `tests/test_web_reader.py` (14) against a fake MCP HTTP server: JSON and SSE, session header, token header, only the two tools, lost session re-initialized once, lost twice is `failed`, refused token, lock wait gives `busy`, one read at a time, read timeout releases the lock, unreachable server, config needs URL and token, `reader-check` output.
- Contract: "Phone research: research browser reader" addendum (outbound only, phone wire unchanged).
- Live proof on svc (`utubot reader-check`) is pending the I0 infrastructure gate (firewall and token on svc); not run here.
## 2026-12-06 (UTB-1055: GET /v1/films/continue, checkpoint 3 of the watch-progress design)

- `film_continue_routes.py`: the signed-in route runs `derive_continue` over the user's `film_progress` rows, `film_states` watched rows and the stored episode lists, at the server clock. Answer `{"seq","generated_ms","more","items","hidden"}`; the newest 100 cards, `more` true when cut.
- `seq` is the top progress seq; the strong ETag hashes the answer without `generated_ms`, so `If-None-Match` answers `304` when nothing changed.
- A series with a missing or stale list starts a background fetch (`FilmEpisodes.kick`, at most `episodes_kick_max` per call); the answer never waits for it.
- Dismissals are not read yet (the per-user dismissal store comes with the TV checkpoint); `dismissed` is driven by title-level removal rows only.
- Tests: `tests/test_film_continue_routes.py` (shape, auth, seq and ETag, per-user isolation, missing list starts one fetch and answers `finished_unknown`, stored list answers `next`, removed title hidden with its reason, 100 cards and `more`).
- Contract: `ai/CONTRACT.md`, "Continue watching on the server"; `docs/server.md`, "Continue watching".
## 2026-12-06 (UTB-1047: review fixes on the page outcome, no false login walls)

- `page_outcome.py`: the login rules (password, login button on a form, login phrase) apply to a page under 150 words in total (`small`), not to prose under 80 words. A header button "Log in" or "Sign in" on a list, a table or a short brief no longer makes the page login_required.
- `FORM_ROLES` drops `searchbox`: a search box alone is not a login form.
- A login button sets `login_button` only; the phrase flag is for headings, paragraphs and text. `LOGIN_PHRASE` has word boundaries on the Latin phrases ("catalog in" is not "log in").
- `researchmode/fetch.py`: a final login path is refused only when the requested URL was not a login path too, as `classify` does. Test: a requested `/account/signin` that stays there is read.
- Fixtures (synthetic): short news brief with a header "Log in" and a searchbox, front page of 40 listitems with a header "Sign in", stats table with a header "Log in"; the short help page about signing in stays login_required.
- Tests: `tests/test_page_outcome.py` (+9), `tests/test_research_fetch.py` (+2, run with `--extra research`).

## 2026-12-06 (UTB-1021: review fixes on the spoilers, short spoilers and the fallback)

- `spoiler_leaks`: a spoiler shorter than 5 words counts whole (1 to 2 words) or by its 3-word runs (3 to 4 words), so "Snape kills Dumbledore." repeated in spoken or a text block is caught. Longer spoilers keep the 5-word runs.
- `fallback_answer`: drops every text block that shows a spoiler phrase, and takes the spoken line only when it is safe; with nothing safe left it returns the plain note.
- Tests: `tests/test_research_spoiler.py` (short-spoiler cases, two leaky replies end to end and in `fallback_answer`). Research tests 169 passed; full backend 3231 passed; node 166 passed; ruff check and format clean.

## 2026-12-06 (UTB-1014: answers keep spoilers past the viewer's position in a hidden block)

- Prompt: `SPOILER_RULE` (next to the screen rule) says the position is the present for a film or series; later events are spoilers and go only in `{"type":"spoiler","warning","markdown"}`. An ambiguous subject ("that device") is named in one line.
- Validation: the spoiler block is accepted and kept whole. `spoiler_leaks` rejects a reply whose 5-word run of a spoiler shows in the spoken line, a text, the document, a card, a quote or the warning (one repair call). The spoken answer, the article and the fallback text never read spoiler blocks.
- Phone: a blurred "Spoiler: tap to show" box with its warning, tap to show and tap to hide. An answer with a spoiler opens with a toast that leaves after 4 s (`SPOILER_TOAST_MS`), via `toast.js`.
- Tests: `tests/test_research_spoiler.py` (10), `tests/js/spoiler.test.mjs` (4). Full backend run: 3201 passed; node suite 166 passed; ruff check and format clean.
- Screenshots (412x915, synthetic fixture, before = HEAD, after = this branch) were taken outside the repo and are not committed.
- Extension: n/a, it renders no research answers yet (`ai/CONTRACT.md` "Spoilers").
## 2026-12-06 (UTB-1029 checkpoint A2: gateway client with tools and tool_calls)

- `llm.py`: `complete()` and `chat_result()` take optional `tools` and `tool_choice`; the body gets them only when `tools` is set. `_parse()` keeps `message.tool_calls` as `ToolCall(id, name, arguments, raw_arguments, error)` (`parse_tool_call`): malformed or non-object arguments stay raw with `error` set, never dropped. `chat_result()` returns a content-less reply that has tool calls instead of raising "no answer"; a reply with neither text nor calls still raises.
- Tests: `tests/test_llm_tools.py` (14): request body with and without tools, single and parallel calls, malformed and non-object arguments, empty arguments, unusable entries, the unchanged text path, a malformed `tool_calls` value.
- Contract: "Gateway tool calls" addendum in `ai/CONTRACT.md`. No client change.
## 2026-12-06 (UTB-1028 checkpoint A1: tool-calling probe per gateway alias)

- New `scripts/probe_tools.py` (opt-in, not in CI): for each alias (`--alias`, else every `[llm.<task>]` model and fallback) sends three single-tool requests (`get_time`) and one two-call request. Prints a Markdown table: tool_calls yes/partial/no, arguments valid JSON, parallel calls, p50 latency of the three calls, and the HTTP or transport error class (never a URL or key). Providers and key env vars come from the config; the key is never printed.
- Tests: `tests/test_probe_tools.py` (13) on an `httpx.MockTransport`: good alias, plain-text alias, malformed and non-object arguments, partial use, HTTP and transport errors, key sent from env and not printed, alias collection, table shape, no-alias exit.
- Real run against the gateway (6 Dec, key from the owner's local key file, host from a temporary config outside the tree):

| alias | tool_calls | args valid JSON | parallel | p50 s | error |
|---|---|---|---|---|---|
| utubot | no | no | error | - | http 403 |
| utubot-haiku | yes (3/3) | yes (3/3) | yes (2) | 0.54 | - |
| utubot-watchdog | yes (3/3) | yes (3/3) | yes (2) | 0.52 | - |
| fast | no | no | error | - | http 403 |
| worker | no | no | error | - | http 403 |
| light | no | no | error | - | http 403 |

  Read: the key used for the probe reaches `utubot-haiku` and `utubot-watchdog`, both with native tool calls and parallel calls. `utubot` and the local-style aliases answer 403 to this key, so they could not be probed; the agent alias decision needs a key that is allowed `utubot` (open point for the owner).
- No wire change: `ai/CONTRACT.md` untouched (the script is not served).
## 2026-12-06 (UTB-1020: review fixes on the picture strip, subtitles to vision)

- The vision transcript window has no fallback: a pause in a silent gap gets no transcript section (`_transcript_near` returns nothing when a windowed call finds no line; the writer's whole-transcript fallback is unchanged).
- The YouTube frames of a research question are exact (`_video(exact=True)`, `@exact<bucket>` keys), so the four strip offsets at 63 s are four frames; watch-along keeps the rounded step.
- `film.subtitles_near` reaches the vision prompt, filtered to the vision window (-20..+5 s) and labelled with times relative to the pause; the writer's context keeps the same filter. The YouTube transcript in the vision prompt is labelled the same way.
- Tests: `tests/test_research_vision_strip.py` (silent gap, relative subtitles, window filter, relative transcript labels), `tests/test_screens.py` (four exact video offsets, watch-along keeps the step).
- Contract: "Phone research: the picture strip and the subtitles" updated.
## 2026-12-06 (UTB-964: research mode checkpoint 2 — search, fetch, extraction and caches, no model)

- Checkpoint 2 of `ai/RESEARCH_MODE_PLAN.md` (issue #566, epic #161): the new package
  `src/utubot/researchmode/` lands `search.py` (SearXNG JSON, canonical URLs, ranking, per-host cap,
  deny and allow lists, pacing, the search cache), `fetch.py` (`urlguard.guarded_get`, the streamed
  size cut, content types, `robots.txt` once per host honoured and cached, refused-page detection,
  per-host pacing, the page and fail caches), `extract.py` (`trafilatura`, whitespace-folded text,
  title and date; "not installed" without the extra), `store.py` (the three caches), `urls.py` and
  `body.py`, and `probe.py` behind the owner command `utubot research-probe "<query>"` (hosts, sizes,
  times and cache state, never page text; it refuses under tests and CI like `youtube-record`).
- Naming (assumption, for the reviewer): the plan's `utubot/research/` package and `[research]`
  section are taken by the landed phone research (`research.py`, `ResearchConfig`), so this
  checkpoint uses `researchmode` for the package, the `[researchmode]` section and `ResearchModeConfig`
  (the `watchalong` precedent). The tables, the extra `research` and the command name keep the plan's.
  Checkpoint 1 (#170, not on main) and checkpoint 3 adapt to these names when they land.
- The plan's precondition (checkpoint 1 merged, its migration bringing the cache tables) did not hold:
  #170 is stale wip. The three cache tables of 2.6 (`research_searches`, `research_pages`,
  `research_robots`) are therefore added here, additive (`CREATE TABLE IF NOT EXISTS`); checkpoint 1's
  migration is a no-op over them when it lands. `urlguard.guarded_get` now carries the real final URL
  in `resp.extensions["final_url"]` (the response URL is the pinned IP one) for the login-redirect
  check and the page cache.
- Config: `[researchmode]` (off by default; `search.url` has no default — a personal address never
  enters the tree), the deny list defaults to YouTube's hosts, and every tunable is in
  `config.example.toml`. `trafilatura` (Apache-2.0) is pinned in the new optional extra `research`
  (`THIRD_PARTY.md`).
- Tests: `tests/test_research_search.py` and `tests/test_research_fetch.py` (every case of 2.12 for
  the two files, offline: one MockTransport world in `tests/researchmode_world.py`, a fake resolver
  and `FakeClock`), and a second autouse guard in `tests/conftest.py` next to `block_youtube`: a
  research-mode service built without its own fakes gets refusing ones, and any request or DNS lookup
  fails the test. No model calls; the package is unused until checkpoint 3 (rollback: the switch off,
  or reverting the PR). Owner step, still to do on the owner's server: one `research-probe` recorded
  here (searches answered, pages read, refused and skipped, seconds, the second run fully cached).
- Fix round 1: the backend CI failed because it synced only `--extra watched`, so `trafilatura` was
  missing and the 12 fetch tests that read and extract pages failed. `utubot-ci.yml` now syncs
  `--extra watched --extra research` (CI carries ffmpeg, Pillow and trafilatura, as before for the
  first two), and those 12 tests carry a `NEEDS_RESEARCH_EXTRA` skip so a plain local sync without the
  optional extra skips them instead of failing — the same arrangement as the ffmpeg and Pillow tests.
  The guard, size-cut, content-type, robots-fetch, login and probe-off tests run with or without it.
- Fix round 2 (review r1): the deny and allow lists are now checked on the final URL too
  (`fetch.list_skip`, called on the URL asked for and on `resp.extensions["final_url"]` before the
  body is read), so a host that answers `302` to `youtube.com` or outside a restrictive `allow_hosts`
  is skipped and nothing of its page is extracted or stored. `[researchmode] enabled` is read by both
  entry points (`SearchService.search`, `PageFetcher.fetch` answer a `disabled` outcome), so the
  switch holds whatever calls them and checkpoint 3 cannot forget it. Docs: `[researchmode]` and
  `utubot research-probe` are in `docs/server.md` (config reference, CLI) and the CLI block of
  `ai-backend/README.md`, with the `uv sync --extra research` step pages need. Nits: the SearXNG
  `url` joins `settings_version` (another engine invalidates the stored answers), the filtered count
  is stored with the cached hits so a cached run reports it, the per-host pacing table forgets idle
  hosts past `PACING_HOSTS_MAX` instead of growing for the life of the process, and the probe asks
  `SearchService.configured`. Tests: 8 more (the two redirect-list cases and `list_skip`, both
  switches, the cached count, the engine URL, the pacing table); `uv run pytest -q` → 3185 passed,
  `ruff check` and `ruff format --check` clean.

## 2026-12-06 (UTB-1031 checkpoint B2: page outcome classifier, research browser reads)

- New `page_outcome.py`: `classify(requested_url, final_url, status, text)` returns `Outcome(kind, reason, confidence)`, kind `ok|login_required|blocked|failed`. Pure: input is the Playwright accessibility snapshot text (YAML-like tree), no HTML, no network, no site list.
- Rules, in order: redirect to a login path or login host (not when the request was already one); status 403/429 blocked; captcha / unusual traffic / access denied phrases on a page under 150 words; password field or login button in a form on a page with under 80 words of prose; login phrases in several languages on such a page; status 401 login; other 4xx/5xx failed; under 15 words failed; else ok.
- A login link in the header of a normal article stays ok (the prose-length guard).
- Fixtures `tests/fixtures/page_outcome/`: synthetic social login wall, photo login wall, news article with a header "Sign in" link, captcha page, empty page. Hosts are example placeholders.
- Tests: `tests/test_page_outcome.py` (22): the fixtures, redirects, statuses, multilingual phrases, long-article false-positive guards.
- No wire change (internal module; B4 wires it into the reader). `ai/CONTRACT.md` unchanged.
- Full suite: 3233 passed. Ruff check and format clean.

## 2026-12-06 (UTB-1005: watch progress checkpoint 1, the server episode list cache)

- Tables `film_episodes(title_id,season,episode,name,released_ms)` and `film_episode_lists(title_id,fetched_ms,ok_ms,episode_count,error)`, added in `db.py` by `CREATE TABLE IF NOT EXISTS` (no migration of rows, nothing rewritten; rollback needs no database step).
- New `film_episodes.py` (`FilmEpisodes`): reads the series from `[films] meta_url` with the guarded client, stores the list in one transaction, keeps the old list on any failure and records `error` and `fetched_ms`. Specials are left out, as the TV does.
- Refresh: on each series progress write (`PUT /v1/films/progress`, background, due only) and daily in `FilmsLibrary.run` for every series with a live row or a watched episode. Route `GET /v1/films/episodes/{title_id}` fetches a missing list once.
- Config: `[films] episodes_max_age_s` (86400), `episodes_retry_s` (3600) and `episodes_kick_max` (5: background fetches one progress write may start; the rest wait for the daily pass), in `config.example.toml`.
- Tests: `tests/test_film_episodes.py` (18): list from a fake meta answer, failed fetch keeps the old list, empty or non-JSON answer keeps it, refresh after a day and not before, failed list asked again after the wait, daily pass scope, background fetch on a series write and none on a movie write, route fetches once, route needs a user and checks the id, migration of an old database keeps its rows. `conftest.py` refuses real meta requests in every test (autouse, like the research guard).
- Red run: without `film_episodes.py` the test module fails to import (collection error, all 17 red).
- Review fixes: the daily pass of `FilmsLibrary.run` catches an episode-pass failure and logs it, so the Stremio refresh runs on the next pass (`tests/test_stremio_library.py`, 1); one progress write starts at most `episodes_kick_max` fetches (test with 50 series, 1 more in `test_film_episodes.py`).
- Full suite: 3182 passed. Ruff check and format clean.

## 2026-12-06 (UTB-1012: the research picture is a strip around the pause, and film subtitles)

- The picture of a question is a strip: the paused moment and `[research] vision_offsets_s` (default `[-3.0, -1.5, 0.0, 1.0]`) around the position, fetched concurrently through the existing frame cache. A failed offset is left out; the moment must arrive, as before.
- The vision model gets the frames as several labelled images in time order, or one contact sheet when `vision_multi_image = false` (`vision_strip.py`, Pillow, no wider than `[screens] frame_width`).
- The YouTube transcript in the vision prompt is `vision_transcript_before_s` (20) and `vision_transcript_after_s` (5); the writer's context keeps `transcript_window_s`.
- A film's `film.subtitles_near` (`{t_s, text}`, the TV reports it in a separate task) goes into the context as `Subtitles near the position:`. `validate_state` keeps the well-formed lines and drops the others.
- Assumption: the offsets reuse the existing frame cache keys (YouTube buckets of `frame_position_step_s`, film exact buckets), so two offsets in one bucket cost one grab; identical JPEGs are sent once.
- Tests: `tests/test_research_vision_strip.py` (22); `tests/test_research_frames.py` now expects four exact grabs for a film question.
- Contract: "Phone research: the picture strip and the subtitles" and "Screen state, frame and asks" (`film.subtitles_near`).

## 2026-12-06 (UTB-1007 checkpoint 5: removal identity and time, clock correction)

- A removal keeps the type, name and device of the stored row (before: `movie`, empty name and device, so no one could tell who removed what). A title with no stored row takes the optional `kind`, `name` and `device` of the DELETE.
- `DELETE /v1/films/progress/{id}` takes optional `at_ms` (the TV clock at the removal, corrected by `sent_ms`): the removal is dated then, never after server time, and progress stored after it is kept. Without `at_ms` the old rule holds.
- `PUT /v1/films/progress` takes optional `sent_ms`: an item's `updated_ms` is shifted by server time minus `sent_ms` when they differ by more than 5 s (`film_progress.clock_shift`). A slow TV clock is no longer ignored; without `sent_ms` nothing changes.
- Tests: `tests/test_film_progress_removal_clock.py` (29). The red run on the code before the change: 23 failed, 6 passed (the 6 pin behaviour that must not change).
- Design rows 8, 9 and 17 of `watch-progress-stable-design.md`. Contract: "Watch progress: removal identity and clock correction". TV not changed in this checkpoint.
## 2026-12-06 (UTB-1003 checkpoint 2: derive_continue, the pure rule of Continue watching)

- New `src/utubot/film_continue.py`: `derive_continue(progress_rows, watched_states, episode_lists, dismissals, now_ms)` returns `(items, hidden)` for rules R1-R8 of the design (`watch-progress-stable-design.md` section C). Pure: no clock, database or route. Route is checkpoint 3.
- Table test `tests/test_film_continue_table.py` (40 cases, one per shape of section B) on synthetic fixtures `tests/fixtures/film_continue/rows.json` and `episodes.json`: invented ids and names, a fixed `now_ms`. The real export stays out of git. Before the module existed the test failed at collection, so every case was red.
- Decision: a series next card uses the first aired, unwatched and unfinished episode after the anchor; `watched_states` and finished rows both skip. Assumption for the reviewer: a dismissal and a title removal are both `hidden` with reason `dismissed`.
- Tests: ai-backend `uv run pytest -q` 3163 passed; `node --test tests/js/*.mjs` 161 passed; ruff check and format clean.

## 2026-12-06 (UTB-959: the voice retention job is wired; checkpoint 11 of the voice plan, issue #188)

- `VoiceService.prune` existed but was never called on a schedule. Added `prune_all` (every user whose
  `voice_commands` holds rows, each by that user's own `retention_days`; 0 drops everything) and `prune_loop`
  (the shape of `screens.prune_loop` and `research.prune_frames_loop`), started in `app.py`'s lifespan next
  to the other two prunes and cancelled on shutdown. The interval is `[voice] prune_interval_s` (a day by
  default, `config.example.toml` updated).
- Tests in `tests/test_voice_api.py`: expired rows go by each user's own days (the 30-day default, a chosen 7, and a
  0 user keeps nothing); a user who keeps nothing holds no row beyond the request that filed it, and a stray row does
  not survive the job's walk; the loop runs `prune_all` and sleeps the configured interval.
- Docs: the CONTRACT.md voice addendum now states what is stored, where it is processed, the three off switches and
  which checkpoint owns the platform recogniser (9, #185) and the "Record for evaluation" switch (4, #182). The
  recorded checks of plan section 2.13 line by line are in `realtime/DEVLOG.md`; the deployed-server pass waits for
  the deployment (evrenesat/evreniops#250).

## 2026-12-06 (UTB-943: PR 551 review round 6, fixed in place: a pulled row holds Stremio's position)

- Fix (blocking review 6 of 551, finding 1): the `pulled` set counted a row whose `seq` changed and whose device is `Stremio`, even when it held the server's position after a furthest server win. A failed put then recorded the server's 20 min as synced while Stremio held 12 min, so Stremio's later 13 min overwrote 20. `_pull_progress` now also requires `position_ms == clean.position_ms`.
- Tests in `tests/test_stremio_progress_conflicts.py`: `TestRewindAfterAServerWinInAFailedPut` (the reviewer's sequence: 20 min after a pull, a TV post of 10 min re-stamped by the server, a failed put of Stremio's rewind, then 13 min is kept out) fails without the position condition; `TestIgnoredStremioRowInAFailedPut` (a row the write left untouched, same device and position) fails without the `seq` condition.

## 2026-12-05 (UTB-937: PR 551 review round 4, fixed in place: pulled set and rollback by playable id)

- Fix (blocking review 4 of 551, finding 1): the rollback covered every episode of a pulled series, so a failed put could mark an unsent TV episode (40 min) as synced; Stremio's later 12 min move then overwrote it in `ask` and `furthest`. `reconcile` now keys the pulled set and the rollback by playable id (film or episode), not by title.
- Fix (finding 2): a furthest conflict that Stremio wins is stamped with the current time, so the check "stored `updated_ms` equals Stremio's" missed it and the base kept the old copy. A row now counts as pulled when its `seq` changed and it holds Stremio's position (`_pull_progress`). Without it, the failed put pushed 20 min back over a rewind to 12 min.
- Tests in `tests/test_stremio_progress_conflicts.py`: `TestPulledPlayableAfterAFailedPut` (episode 1 at 40 min, episode 2 pulled, failed put, Stremio moves episode 1 to 12 min: ask parks it and keeps 40, furthest keeps 40) and `TestFurthestWonPullInAFailedPut` (furthest stores 20, failed put of the same film, a rewind to 12 min is kept and nothing pushes 20). The three tests fail on the code before this fix.
- Not verified against a live Stremio account.

## 2026-12-05 (UTB-924: a failed put rolls back only its own titles; a pulled title gets the fetched base)

- Fix (blocking review 3 of 551): a failed put restored the whole saved base, so a title only pulled (Stremio at 20 min, the server row pulled to match) went back to 5 min. The next Stremio move then parked a false conflict in `ask` and undid a rewind in `furthest`. `StremioStateSync.sync` now passes `restore` only the titles the failed put carried; a title the pull also stored gets Stremio's fetched copy and the pulled server row as its base.
- `reconcile(..., undo=...)` replaces `wrote`: it records the rows it wrote, the titles pushed and the rollback base of the pulled titles.
- `_save_base` docstring corrected (a resolve is part of the base because it is read after the fetch, and `save` overwrites the rows). `save` and `restore` docstrings updated.
- Tests in `tests/test_stremio_progress_conflicts.py`: `TestPulledTitleAfterAFailedPut` (a Stremio move after a failed put is no false conflict in `ask` and no undone rewind in `furthest`; a pulled title in the failed put gets the fetched base), `TestResolveDuringFailedPut` (a resolve during a failing put is kept). Probes: restoring every title fails 2 tests; dropping the rollback fails 2; dropping `if not ours` fails the resolve test.
- Not verified against a live Stremio account.

## 2026-12-05 (UTB-853 review 2: a successful put after a resolve during fetch keeps the Stremio base)

- Fix (blocking review 2 of 551): a resolve made during the Stremio library fetch left the base at Stremio's old copy after a successful put, so the next `ask` sync parked a false conflict and `furthest` undid a TV rewind. `save` no longer skips a row stamped after `now_ms`; `sync` reads the base after the fetch; a library fetch error returns without `restore`.
- Tests in `tests/test_stremio_progress_conflicts.py`: `TestResolveDuringFetch` (ask: a 25 min move is pushed; furthest: a 5 min rewind is kept) and `TestFailedFetch` (no put, no base write). Probes: removing each of the three changes fails its test.
- Not verified against a live Stremio account.

## 2026-12-05 (UTB-853: a freshly parked Stremio conflict is never pushed; replaces 549)

- Fix (blocking review of 549): `reconcile` adds the ids parked by this sync's pull (`_pull_progress` returns them) to `parked` before the push targets and the base are computed. A parked id is never pushed and keeps its old base. An episode parked for a series blocks the other episodes of that title from being pushed over it.
- `StremioBase.restore(user, saved, written_ms)` keeps a base row another write changed after the sync started (its `seen_ms` is neither the saved one nor the sync's start); a resolve now stamps `seen_ms`.
- Tests: `TestParkedNeverPushed` and `TestRestore` in `tests/test_stremio_progress_conflicts.py` (the 40 min / 20 min sequence, the series case, a resolve during a failed sync). The parked tests fail on the 549 code.
- Not verified against a live Stremio account.
## 2026-12-05 (UTB-933: round 6 on PR 557, in place: the server side of the kept unsent row)

- No server change in this round: the TV re-dates its kept unsent row to `reply.updated_ms + 1`, which the server's `updated_ms` rule accepts as newer than the resolved row.
- `film_progress.py` (already in the PR) keeps the watched-first `furthest` ranking; its tests pass.

## 2026-12-05 (UTB-926: progress conflict retry must not overwrite unsent progress, round 5 on PR 557, in place)

- Round order: the batch's writes and removals go out before the due automatic resolves are retried (`UtubotFilmProgressSync.round`). The retry compares the row as it was sent (snapshot taken when the batch is built), so a save made during the batch is kept.
- `takeResolved` keeps an unsent local row (queued, and a removal or further than the reply by `furthest`) and only sets the base; an older reply never replaces it, whatever the dialog answer.
- Tests (TV, `UtubotFilmProgressSyncTest`, 62 pass): a write and a watched mark between a failed resolve and its retry; a save during the batch send; the unsent row with Furthest, This TV and Other. Six of them fail on the previous code. The 30 s clock-ahead test is renamed (it said seventeen seconds).
- Server: `film_progress.py` is changed in the PR (`furthest` watched-first ranking), not only the TV; the tests of progress and conflicts pass (132).

## 2026-12-05 (UTB-905: progress conflicts round 3 on PR 557, in place; TV clock ahead)

- Both TV resolve paths (automatic `dropPassedConflicts` and the dialog's `UtubotProgressConflictDialog.resolve`) set the base from the reply and take the reply row through `UtubotFilmsProgress.takeResolved`, unless the row changed after the request (snapshot compare). No TV-clock comparison: a TV clock ahead of the server no longer keeps the old row or reopens the conflict.
- The automatic resolve's network failure is retried at the start of the next round.
- Tests: the three clock-ahead scenarios, a round after the resolve parks nothing, the dialog's real `resolve`, a local change in flight, dialog triggers.
- Server unchanged in this round.

## 2026-12-05 (UTB-885: progress conflicts review fixes on PR 557, in place)

- `furthest` (`ProgressPrefs.resolve`) picks a watched side over any position (`_furthest_key`), and the incoming side of `_furthest` the same way: a finished mark (1 of 1) is not lost to a parked position.
- Test: `test_furthest_keeps_a_watched_mark_over_a_larger_parked_position` in `test_film_progress_resolve.py`.
## 2026-12-05 (UTB-923: PR 554 review round 2, fixed in place)

- Flaky cap test (`test_a_cap_at_a_realistic_share_of_the_read_reports_budget`): the proxy's byte count for the same window varies run to run. It now expects `budget` only when `sent` reached the cap; otherwise a full window with no reason. Strict truncation checks stay at 30 and 50 %. 90 runs of the cap test: 0 failures (before: about 14 of 90).
- Stereo late-audio test (`test_late_starting_stereo_audio_is_aligned_to_the_window_start_at_zero`, 0.5 s late stream, window at 0): fails with `aresample` removed from the stereo chain.
- `extract_window` deletes `target` before ffmpeg runs; a spent cap with an old WAV at the target now raises `budget` with 0 s (test fails without the unlink).
- `FilmSeekProxy._forward` records the spent cap before writing the chunk that uses it; a client drop on that chunk still records `budget` (test with a fake writer fails without the reorder).
- Test counts: `tests/test_subsync_audio.py` 28 (was 25 in the review), screens tests with it 84 passed, three runs in a row. Full suite 3042 passed; `node --test tests/js/*.mjs` 161 passed.
- Not verified: live streams (owner only).

## 2026-12-05 (UTB-857: checkpoint 3 review fixes: cap reason, empty and short windows, beep test, late audio)

- A client disconnect (ffmpeg dropping a seek) is no origin failure: writes to the client that fail are swallowed, so a successful uncapped cut no longer ends with `origin_refused_host`; a spent cap reports `budget`, and only then.
- `extract_window` counts the WAV frames (the 78-byte empty WAV passed the old `<= 44` check). A window under 90 % of its planned length raises `AudioWindowTruncated` (`budget` or `short`, with the seconds that arrived); an empty window is truncated with 0 s. The `proxy=` argument tells a spent cap from a failed read.
- `aresample=first_pts=0` on the 5.1 and stereo chains: a film whose audio starts 0.5 s late gives its beeps at film time (checked: 2.5 s became 3.0 s on a 0.5 s late stream before the fix).
- Beep test: one onset per beep (gap > 0.5 s), every planned window of a 240 s film (4 windows, 5.1 and stereo), and a negative test: a window cut 200 ms late fails the 50 ms tolerance. Byte cap tests at 30/50/70/90 % of the real read of the synthetic MKV.
- Temporary directory: this module neither creates nor removes one; the test that wrote into a scratch directory is replaced by one that checks the WAV is written into the target directory.
- Measured on this run (synthetic 60 s 5.1 film, one 20 s window at 50 %): caps at 30/50/70 % stopped at 2.6/6.4/12.3 s of audio (`budget`); 90 % of the read arrived as a success (315227 of 320000 frames).

## 2026-12-05 (UTB-857: subtitle auto-sync checkpoint 3: window plan, audio windows, byte cap)

- New `subsync_audio.py`: `plan_windows(duration_s, size_bytes, budget_bytes)` (4 windows at 10/35/60/85 % under an hour, 6 at 8/24/40/56/72/88 % from an hour, 90 s windows shrunk by the 2 GiB budget to 40..90 s) and `extract_window(url, window, channels=, target=)` (ffmpeg through the loopback proxy, `-ss` before `-i`, centre channel `pan=mono|c0=FC` for 6+ channels, plain downmix otherwise, 16 kHz mono WAV). Errors are classified (`AudioWindowError`, `from None`).
- `FilmSeekProxy(max_bytes=None)`: opt-in byte cap. A spent cap stops the read and sets `reason` to `budget`; default none, so frame grabs are unchanged.
- Tests: `tests/test_subsync_audio.py` (14). Synthetic MKVs from ffmpeg lavfi: 5.1 with the beep on the centre channel only, stereo, and 5.1 with a 0.5 s container audio offset; beeps found within 50 ms in each extracted window; plan table for 30 min, 2 h and 60 GB; cap and `read_range` cap; no address in an error or in `utubot` log records.
- Not measured: bytes and seconds on a live stream (M0, owner only).
- Not verified: `tests/test_shelf.py::test_another_users_pipeline_is_not_visible` failed once in the full run and passes alone and on main; not investigated further.
## 2026-12-05 (UTB-928: in-place fix of PR 564 after review round 2)

- Text: `config.example.toml` says `github_token_env` is GitHub only and that `UTUBOT_FORGE_TOKEN` is Forgejo's token, which GitHub never reads. The `Forge.request` docstring now states that asset requests pass `asset_headers(url)`, which carries only the Forgejo token and only to the forge's own host and port.
- `asset_headers` compares scheme, host and port, so `http://forge.example.com:443` no longer gets the Forgejo token (test `test_forgejo_asset_token_needs_the_same_scheme`).
- The rate-limit cleared notice names the forge in use (`Forgejo rate limit cleared`); the GitHub wording is unchanged (test `test_forgejo_rate_limit_cleared_message_names_forgejo`).
- `ci-state` pages through GitHub check runs (`per_page=100`, up to 50 pages). A run past the first 30 that failed is seen (tests `test_github_ci_state_reads_every_check_run_page`, `test_github_ci_state_failure_on_run_31_is_seen`). Hitting the page cap reports pending.
- Tests: `tests/test_forge.py`, `tests/test_appsync.py`, `tests/test_status_version.py`, `tests/test_setup_app.py`: 104 passed.
- Not verified against live GitHub or Forgejo (fake transports only).

## 2026-12-05 (UTB-883: forge switch for the release sync and the CI-state check, behind a flag)

- New `src/utubot/forge.py`: `Forge` for GitHub (default) and Forgejo, chosen by `[app] forge` (`github`|`forgejo`), env `UTUBOT_FORGE` wins, unknown value refused with `unknown forge`. Methods: `latest_release`, `download_asset` and `fetch_asset`, `commit_ci_state` (combined status; GitHub also check runs; Forgejo `error` = failure).
- `[app] forgejo_url` (no default). GitHub reads only `[app] github_token_env` (`Bearer`); Forgejo reads only `UTUBOT_FORGE_TOKEN` (`token` header). The Forgejo token goes to the Forgejo API and to asset downloads on the same host and port, never to another host. `Forge.token` has `repr=False`, the token is stripped, and transport errors raise `from None`.
- `appsync.sync_release(forge=...)` is the forge-aware sync; `sync_github` is a thin alias forcing GitHub. `utubot app sync-release [--forge]` is the new subcommand; `sync-github` stays as an alias (the CD script calls it).
- GitHub behaviour unchanged: the existing 52 appsync and status tests pass unmodified.
- Review fixes (PR 564, in place): GitHub never reads `UTUBOT_FORGE_TOKEN`; a Forgejo token never goes to a foreign host (asset downloads keep it only on the forge's host and port). Every APK URL is checked while the release info is built, so a dry run, a not-newer release and a real run all refuse a foreign host before anything is written. The three GitHub messages are back word for word (asserted in tests). `app ci-state --sha <sha> [--forge]` prints `success|pending|failure`, exits `0|2|1` (unreachable `75`). The sync state keeps the GitHub entry at the top of `sync-state.json` and each other forge under `sources` (`forge:repo`), so a backoff of one forge never blocks another. Token errors are cut with `from None`; the token is stripped.
- Tests: `tests/test_forge.py` (fake transports): switch and default, unknown forge, Forgejo publish and latest pick, hash mismatch, asset URL check, CI mapping for both forges, token never in logs or errors, GitHub never carries the Forgejo token (sync-github, sync-release, `/v1/updates`), Forgejo asset token by host and port, `repr` hidden, ci-state, backoff per forge; `tests/test_appsync.py`: foreign APK host in dry run, not-newer and real run, the three GitHub messages.
- Deploy switch documented in `deploy/README.md` ("Forge switch"); the CD script on CT 401 is outside the repo and is changed later by the coordinator.
- Not verified against a live Forgejo or GitHub server (tests use fake transports only).

## 2026-12-05 (UTB-889: shelf tests no longer race the caption worker)

- Flaky CI `test_limit_caps_the_videos_across_the_groups` (`assert [] == [VID1]`): the test env starts the real caption worker, which polls every 50 ms (`job_poll_s = 0.05` in tests). It claimed the test's `queued` row and ran it to `ready` before the request read the shelf, so the row moved groups.
- Reproduced in isolation: a queued row set by the test is `ready` after 0.3 s and the shelf shows it under `ready`.
- Fix: `tests/test_shelf.py` stops the caption worker in an autouse `idle_jobs` fixture (the same pattern as `tests/test_audio_fallback.py`). No production code changed, no sleeps or widened tolerances.
- Regression test `test_queued_rows_stay_queued_while_the_shelf_is_read`: waits 0.2 s and checks the row stays queued. Without the fixture the shelf test file fails 3 of 3 runs; with it, it passes.
- Not verified: the "Event loop is closed" lines in CI come from other tests' subprocess transports; they are only warnings here and were not changed.
## 2026-12-05 (UTB-890: review fixes on PR 494, in place)

- Blocker: a piece of a long video with no speech (music, silence) raised `ASR returned no words` and stopped every retry at that piece.
  The piece loop now passes `silence_ok`: the empty piece is stored with `speechless` = 1 (additive column on `transcript_parts`) and the job
  goes on. An engine error still fails the piece (`optional_asr` stays False).
- A subject change cancels the resolver task and clears its retry gate; `_resolve` stores nothing for a subject that is no longer current.
- Watch-along film research (`no_future`) on a film takes no frame and calls no vision model (`ResearchService._vision(local_only=...)`), so no
  film frame leaves for a cloud alias. The answer uses the existing no-picture text.
- A film or another player never reads YouTube's caption limit (`caption_block`), so it never shows the YouTube block message.
- Phone card: the title shows once (Following line), the session note is not repeated when it equals the heard line.
- Docs: `ai/CONTRACT.md` names the real film message (`Listening to the video: no transcript`) and the status line's use of the request row and
  pieces; `docs/server.md` says films too; the devlog names `playback_subject.py` and `tests/test_wa_film.py`.
- Tests: `tests/test_transcript_parts.py` (silent piece in the middle, engine error in the middle, marker), `tests/test_wa_transcript.py`
  (switch cancels the old request, old result never reaches a film), `tests/test_research_frames.py` (watch-along film takes no picture),
  `tests/test_wa_film.py` (no YouTube block on a film), `tests/js/watchalong.test.mjs` (film card shows title and sentence once).

## 2026-12-02 (UTB-745: review fixes on PR 452, film guard)

- `Playhead` carries `subject`; the transcript focus reads `ph.subject.media_id` (no AttributeError on seek).
- Removed `REASON_SILENT`, `silent_subject`, `picture_seen`, `SILENT_NOTE`: a picture alone never makes a remark. `view["note"]` is `heard.text`.
- `_resolve_transcript` returns unless `subject_kind == video`: a film never asks YouTube for captions or queues a transcript job.
- `kind == other` shows "No transcript for this player" in `heard.text`. The "waiting for captions" state is for YouTube videos only.
- Film `imdb`/`season`/`episode` are accepted and unused beyond the episode key (the TV does not send them yet).
- Tests: `tests/test_wa_film.py` (no picture-only remark, zero fetches for a film, other player text).

## 2026-12-02 (watch along follows any playback, UTB-672)

- Cause: the session read only `screen == player` with a `video_id`, so a film or series episode showed "nothing is playing" (the v1 plan had scoped checkpoint 1 to YouTube; that was a planning choice).
- `playback_subject.py`: `PlaybackSubject` and `subject_of(state)` (video, film, series episode by imdb/season/episode when the TV sends them, other titled player by a hash of the title). YouTube keys stay `video:<id>`.
- Session: playhead, captions, frames and onset go through the subject. A film frame takes its stream address from the TV's latest state; no stream means no picture, not a failed vision call.
- Film context: a Watched cut's scene analysis loads even before captions (prewatch loaded it only after them). Spoiler guard added to the system prompt of film and other subjects.
- Quiet degrade: no captions and no picture means no spontaneous remark (gate `no_captions_or_picture`), with the note in the session view.
- Page: "Following: <title> at <position>"; a film or other player no longer shows "nothing is playing".
- Tests: `tests/test_wa_film.py`, `tests/js/watchalong.test.mjs` (subject helpers).

## 2026-12-02 (UTB-744: status line on pieces, no database read in the view, resolver lines)

- `WatchSession.segments()` keeps the source of the loaded lines (`_heard_source`: source, caption kind, origin, language); a stored piece
  (`transcript_parts`) reads as speech to text in the piece's language, so the line is "Listening to the video: transcribed until 12:30 (Turkish, speech to text)" while pieces arrive.
- `heard_status()` and `view()` read no database: the source is remembered from the reload, and the resolver's `transcript_requests` row is read once
  per run (`_resolve`, kept as `transcript_row` with the resolution's state and reason).
- Resolver lines (`hearing.resolver_line`, `TV_WAIT_LINE`): "Getting the captions from the TV" while the TV is asked, "Cannot hear this video yet:
  <reason>. No remarks." for `unavailable`, "Could not hear this video: <reason>. Remarks pause there." for `failed`.
- Tests: `tests/test_wa_transcript.py` (one stored piece, no transcript read in the view, one row read per run, the resolver lines).

## 2026-12-02 (watch along: transcript resolver, UTB-698)

- `transcript_source.py`: `TranscriptSources.ensure` walks the cache, one YouTube caption request (only while the metadata and caption classes are
  healthy), then speech to text queued in the background with trigger `watchalong` (archive when kept, else download). The session asks it once per
  `caption_retry_s` while it has no timed lines. `WatchAlongService` takes `Transcription`. Table `transcript_requests` (additive).
- Config: `[watchalong] transcript_retry_s` (900). Captions without timings never count as a transcript; speech to text replaces them.
- Tests: `tests/test_transcript_source.py` (fake fetcher, fake job service), `tests/test_wa_transcript.py` (session on the stage: one caption request,
  no request with cached lines, a background job without a user step).
- Task 3 (wait for the TV first): while a TV plays the video the resolver waits `[watchalong] client_captions_wait_s` (120) for the TV's own
  caption upload (`TranscriptService.wait_for_client_captions`, same arrival event as a running fetch) before it asks YouTube. The caption
  request is skipped while the captions class is open or probing (`interactive_ok`), so no server caption request goes out while blocked.
- Task 4 (pieces and coverage): speech to text of a video longer than `[captions] asr_part_min_s` (3600) is stored piece by piece in
  `transcript_parts` (video, start, end, lang, engine, model, segments; one row per `asr_part_s` (600) of the video, written when the piece
  finishes). Shorter videos keep the one run the HQ captions and cuts reuse (`CONTRACT.md` sharing rule; three reuse tests would fail otherwise). The job orders the pieces from
  the viewer's position forward (`jobs.focus_s`, set by `JobQueue.set_focus` on a seek, read before each piece), then the pieces before it,
  and skips pieces already stored, so a restart repeats only the piece in flight. The full `transcripts` row is assembled from the pieces when
  all are done, so research and cuts read it as before. `session.segments()` reads the parts when the full row has no timed lines.
  `captions/pipeline.py` `_audio` (the archive or download, WAV, duration check) is split out of `_recognise`; `transcribe_parts` is the piece loop.
  Code: `captions/parts.py` (`PartStore`, `Coverage`, `order_spans`). Tests: `tests/test_transcript_parts.py`, `tests/test_wa_transcript.py`.
  Coverage gates remarks in task 1 (not yet landed on this branch).

## 2026-12-05 (UTB-897: phone self-update, review 2 of PR 552)

- Phone only (no backend change): the saved status is restored against the installed `versionCode` (`restoredState`), so a success after the package is replaced is not offered again and a restart with a newer version known is never "up to date"; the install receiver attaches the store, so failure and cancel results are kept too.
- The banner and the Settings Install stay while a newer version is known, with the reason (failed download, install permission, offline). Install without the install permission opens the question even when answered before, and the install continues on return.
- "Ready" text: "Update X ready (tap Install)" (Settings and banner); the test pins it.
- Mobile data: "Check now" no longer asks before the feed check; "Not now" still runs the check without the download; a verified cached APK is installed without the question.
- The notification question is asked once; "Allow" opens the notification page where the system prompt cannot appear. The install question follows it.
- Automatic download over Wi-Fi only: a one-time pass that requires an unmetered network (`scheduleOnUnmetered`).
- The notification tap runs only for a new intent (not a restored Activity or a launch from history).
- Tests: `UpdatePolicyTest` (banner after failures, notification question once, notification action per SDK, tap rule, cached APK, download wait), `UpdateStatusStoreTest` (restart after install, restart with newer known, saved Ready/Failed kept, Ready text).
- Not verified on a device (no adb run). Robolectric is not in the build, so the worker and the screens are covered through their decision functions only.
- Contract: "Phone updates" in `ai/CONTRACT.md`.

## 2026-12-05 (UTB-848: phone self-update fixes on PR 547; replaces 547, 544, 540, 493)

- Phone: IntentCompat for the install confirm extra (minSdk 26 crash), the notification tap follows "Only on Wi-Fi" (asks once), distinct PendingIntent request codes, the permission dialog closes at once and is asked once per version in every mode.
- Tests: `UpdatePolicyTest` (tap decision, Draft refused for manual install, request codes differ, permission ask once per version, dialog state flow).
- Parity: not applicable (phone only).

## 2026-12-05 (UTB-841: phone self-update, the nine findings; replaces 544, 540, 493)

- Phone only (no backend change): the install asks the user every time (`USER_ACTION_REQUIRED`), the prompt opens from an Activity or a notification, `Draft` and every update path wait for a voice turn to end, the downloaded APK and partial files are deleted after each install outcome, Wi-Fi only covers every download path, the 30 s background rule uses a persisted leave time, one download at a time with unique part names, and a one-time install-permission dialog.
- Tests: `UpdatePolicyTest` (Draft, manual install during a recording, user-action required, Wi-Fi, persisted background time), `UpdateDownloaderTest` (cleanup, concurrent downloads queue).
- Contract: "Phone updates" in `ai/CONTRACT.md`.
- Not verified on a device (no adb run); the system prompt and the notification tap are unexercised on Android.

## 2026-12-05 (UTB-884: in-place fix of PR 558 review; judge-unclear reason wording)

- Reviewer finding: the page showed `Heard "..." and ignored it (not a question)` for a judge-held text, repeating the owner's complaint.
- `judge-unclear` now reads `didn't sound like a finished question`; `short` keeps `not a question`. Changed in `phone/logic.js`, `tests/js/ignored.test.mjs` and `ai/CONTRACT.md`.
- Not verified against a live server or the phone.

## 2026-12-05 (UTB-866: the intent gate clears real questions by rule; the judge holds only short unclear texts)

- Owner report: a real spoken question was held as "not a question" by the fast-tier judge (`judge-unclear` on texts of 4 to 12 words).
- `intentgate.rules`: a text that starts with a question word or a command verb, or ends with a question mark, and has `min_words` words is clear by rule (`question-start`, `question-mark`); no model call. The wake phrase is stripped first.
- The judge holds only when it says `clear: false`, the text has at most `judge_hold_max_words` (new, 5) words and no question word or command verb. Otherwise `judge-clear`. `judge_max_words` default lowered from 12 to 8.
- Log line on a held verdict: `intent held kind reason words=<n> source=<voice|listen> start=<question|command|other>`. Never the text.
- Known conflict: fixture `where the store` is labelled unclear, but the question-start rule (spec) clears it. The fixture test accepts that one case explicitly (`RULE_OVER_LABEL`).
- Tests: `tests/test_intent.py` (question-start at 3, 4, 9 words without a model; command verb; four-word statement to the judge; question mark; wake phrase; judge hold at 3 words, clear at 7; cue never held; log context).
- Not verified against a live server or the phone.
## 2026-12-05 (UTB-856: subtitle auto-sync checkpoint 1, text anchors)

- New `src/utubot/subsync.py`, pure stdlib (no numpy): `normalize` (lower case, NFKD without diacritics, tokens `[^\W_]+`), `strip_sdh` (markup via `films.MARKUP_RE`, `[sound]`/`(sound)` captions, `SPEAKER:` names, music notes, leading dashes; markup and captions are removed from the whole cue text first, then dashes and speakers line by line, with accented and digit names and `#` (`MAN #1:`) accepted), `gram_index` (3-grams that occur in at most `MAX_GRAM_CUES` = 2 cues of the file), and `text_anchors(words, cues)`.
- `text_anchors`: 3-gram votes per film window, candidate cues confirmed with `difflib.SequenceMatcher` on tokens (ratio >= 0.7, cue >= 3 tokens and >= 10 characters, `cutalign.MIN_TEXT_CHARS`). An anchor is `TextAnchor(cue, sub_s, film_s, ratio)`; film time is the first matched word's start minus the median word length (the mean was pulled up by stretched words) for unmatched leading tokens. Anchors are kept within `DELTA_KEEP_S` (0.6 s) of the window's delta mode (0.25 s bins).
- Named constants at the top of the module, to move into `FilmSyncConfig` in checkpoint 2.
- Measured on the synthetic talk with fake Whisper flaws, +2.4 s shift, 300 s, seeds 1, 2, 3, 7: coverage 100 % of phrases with >= 3 words, median |delta - 2.4| about 3 ms, max 0.41 s (the flawed squeezed run).
- Fix (review of this checkpoint): `cue_tokens` joins cue lines with a newline, so a speaker name is stripped on every line (`JOHN: ...` / `MARY: ...`, `- MARY:` mid-line anchors); `text_anchors` tests cover two speakers, dash lines, accented names, `MAN #1:`, a caption over two lines, and the median word length.
- Tests: `tests/test_subsync_anchors.py` (40 cases: normalise, SDH and markup, speaker and caption lines, index limit, confirm, coverage and median on the shift, repeated line, far offset, median word length).
- No wire change: `ai/CONTRACT.md` is not touched in this checkpoint (internal module only). Nothing reaches a client yet.

## 2026-12-05 (UTB-837: progress conflicts resolve by sequence, not by clock; replaces 542)

- Fix (blocking review of 542): `film_progress.resolve` decides "a row written after the parking" by sequence (`current.seq != theirs.seq`, the parked snapshot's seq), not by `updated_ms` against `created_ms`. A fast TV clock no longer keeps its row over a parked `mine`; a slow TV's row saved after the parking is no longer overwritten.
- The resolved row is dated `max(now, current.updated_ms + 1)`, so a replay of an older write after a resolve stays ignored.
- Tests: `TestClockSkew` in `tests/test_film_progress_resolve.py` (fast clock and slow clock for `mine`, `theirs`, `furthest`; replay after resolve ignored).
- Contract: the resolve sentence in "Films progress conflicts" in `ai/CONTRACT.md` says sequence and the dating rule.
- Not verified against a live server.

## 2026-12-05 (UTB-831 part A: progress conflicts on the server)

- Conflict rule (`film_progress.classify_write`): a write conflicts only with a base the writer knew (`base_updated_ms` > 0), a stored change since that base, both positions >= 30 s, >= 60 s apart, no removal and not both watched. Otherwise the old newest-wins rule.
- Setting `film_prefs.progress_conflict` (default `ask`, `furthest`, `newest`) at `GET|PUT /v1/films/prefs/progress`. In `ask` a conflict is parked in `film_progress_conflicts` and listed in the PUT reply; `furthest` stores the larger position at once.
- `GET /v1/films/progress/conflicts` and `POST /v1/films/progress/conflicts/{id}/resolve` (`furthest`, `mine`, `theirs`; new row with device `resolved`; idempotent; `mine`/`theirs` keep a row newer than the conflict).
- Tests: `tests/test_film_progress_classify.py` (each condition flipped alone), `tests/test_film_progress_conflicts.py` (the setting, the API), `tests/test_film_progress_resolve.py` (park, the three modes, the batch, resolve, newer-row rule, isolation).
- Not done: the Stremio pull rule (part B) and the TV dialog.

## 2026-12-05 (UTB-830: old dismissals never override newer progress; replaces 538)

- Replaces 538, 536, 528 and 533 (on top of UTB-821). No server code touched.
- Migration: `UtubotFilmsProgress.migrateDismissals` skips a title when any stored entry of it, episodes included, is newer than the old removal (`newerThan`), as before for a finished mark. Migrated removals are flagged in the queue (`isMigrated`).
- Round: before a flagged removal is sent, `UtubotFilmProgressSync` pulls the feed once (`pull`, shared with the normal pull) and drops the removal when the merged store holds anything newer for the title or its episodes. The DELETE is dated by the server now, so sending a stale removal would hide newer progress (series watched again, another TV's 40:00). Ordinary removals are not flagged and are sent at once.
- `removeFromContinue` takes an entry at exactly `MIN_RESUME_MS` (`>=`).
- Tests: `UtubotFilmProgressSyncTest` (series watched again, another TV's newer 40:00, old removal with nothing newer is sent and stays hidden, ordinary removal in the same round sent, flag only while migrated, 30 s removal). The fake server dates DELETE like the backend.
- Not verified on a device or against a live server.

## 2026-12-05 (UTB-821: watch progress TV fixes on the UTB-816 pull request: send floor, old dismissals, Stremio rows, device label)

- Replaces 536, 528 and 533 (the TV half of watch progress, on top of UTB-816). No server code touched.
- Send floor: `UtubotFilmProgressSync` no longer sends an unwatched position below 30 s; such an entry is cleared from the queue. A watched mark and a removal are still sent. Fixes a 3 s start overwriting a 40:00 position from another TV.
- Old dismissals: the `utubot_films_dismissed` store is migrated once to title-level removals (dated by the old removal, queued); newer progress or a finished mark keeps the title.
- Stremio rows: a Stremio Continue row is hidden when its title has a removal newer than the row's `lastWatched`.
- Device label: `<model> (<4 hex of the SHA-256 of the pairing token>)`. The pairing reply has no device id, so the token hash is used; the token is never sent.
- Tests: `UtubotFilmProgressSyncTest` (3 s, 0, 29_999, 30_000, watched mark, removal, server keeps 40:00, label for two TVs of one model, migration runs once), `UtubotFilmsProgressTest` (Stremio row hidden by a newer removal, shown when newer than the removal).
- Assumption: the pairing token hash prefix is the device label suffix; a re-paired TV gets a new label.
- Not verified on a device or against a live server.

## 2026-12-05 (UTB-816: watch progress removal keeps watched marks, TV half steps 1 and 2)

- Replaces 528 and 533. `UtubotFilmsProgress.removeFromContinue` no longer rewrites finished entries: unfinished entries of the title become removals (queued), and a title-level removal (the title's IMDb id) is stored and queued. The row hides a title whose title-level removal is newer than its newest progress; new progress brings it back. A remote removal never overwrites a watched entry.
- Tests: `UtubotFilmsProgressTest` (series removal keeps finished marks, "Next:" card hidden by the dismissal and back after new progress, film removal keeps its mark), `UtubotFilmProgressSyncTest` (queue of a series removal, remote title removal merge, two TVs: removal leaves B's row and keeps its marks). Fake server dates a DELETE with its own clock, as the backend does.
- TV unit tests `:common:testStutubotDebugUnitTest --tests '*utubot*'`: 1373 run, 0 failed, 1 skipped. `:smarttubetv:compileStutubotDebugJavaWithJavac` passes.
- Not verified on a device or against a live server.

## 2026-12-05 (UTB-801: watch progress, TV half step 2: HTTP client, player send, pulls, resume label, removal)

- TV only (no server code). `UtubotClient.putProgress` / `progress(since)` / `deleteProgress` and `UtubotFilmProgressSource` (a 400 is `Refused`). The round sends the queue (PUT for positions, DELETE for removals), then pulls the feed.
- Player: `VideoStateController.saveFilmProgress` takes the send reason (PLAYING on each tickle, PAUSED on pause, FINISHED on play end, EXIT on engine release) and flushes through `UtubotFilmProgressSync.flushAsync` when `UtubotProgressSendPolicy` says it is due.
- Pulls: the settings cycle and the films browse run the progress round after the states round (`UtubotFilmsLibrarySync.outcomeInApp`); the 5-minute gate reuses the existing scheduler.
- Resume line: `Resumed from <device> at mm:ss` when the entry came from another TV (`UtubotFilmsProgress.resumedFrom`).
- Assumption: the player's tickle is one minute, so PLAYING sends happen about once a minute, not every 20 s; the policy still caps them at 20 s.
- Assumption: a removal's DELETE is queued like a PUT and retried on failure.
- Tests: `UtubotProgressClientTest` (request shapes, 400 is a refusal, 500 is not, feed, delete), `UtubotFilmProgressSyncTest` (+ removal sends DELETE, retry after failure, resume label for another device, a title watched on another TV in Continue watching after one pull). Full `:common:testStutubotDebugUnitTest --tests '*utubot*'`: 1365 tests, 0 failures, 1 skipped. `:smarttubetv:compileStutubotDebugJavaWithJavac` passes.
- Not verified on a device or against the server (the server half is not in this branch).

## 2026-12-05 (UTB-801: watch progress shared between TVs, Stremio and the server, TV half step 1)

- TV side only in this step: `UtubotFilmsProgress` gains `device`, `removed` entries, a pending queue and `merge`; `UtubotFilmProgressSync` (batches of 50, a 400 batch is dropped, paged feed from the stored seq) and `UtubotProgressSendPolicy` (playing at most every 20 s). No HTTP and no player wiring yet (step 2).
- Tests: `UtubotFilmProgressSyncTest` (13: merge rules, pending and clearPending, removal, round, paging, refused batch, failed round, two TVs through one fake server, old-format parse, send policy). `UtubotFilmsProgressTest` and `UtubotFilmStatesTest` still pass.
- Contract: "Watch progress (UTB-801)" in `ai/CONTRACT.md`. The backend half of this task is not in this branch.

## 2026-12-05 (UTB-822: Ask anyway sends the source voice; replay records the spoken text)

- Bug: "Ask anyway" on an own-voice echo sent `source: "text"` (`askAnyway` passed `fromVoice=false`). It now sends a voice turn with `force: true`, and `turnCheck` skips the own-voice check when `force` is set, so the text is not ignored a second time.
- The Conversation view (`renderSession`) draws the held cards too, so an ignored echo there has its "Ask anyway" button, as the notice promises. `holdQuestion` redraws that view.
- "Listen to the answer" records `app.spoken` once its audio really starts (`playSpeech`), so an echo of the replay is caught.
- Tests: `tests/js/askanyway.test.mjs` runs the real `main.js` with a stubbed DOM and backend (click sends source voice and force, not ignored twice; the Conversation view card; the Listen replay echo). All three fail on the old code.
- Replaces 534, 530, 523 and 521.

## 2026-12-05 (UTB-812: Ask anyway on the answer view for an ignored own voice)

- Bug: the held card was drawn only on the home view, so an own-voice echo during an answer showed the toast and no button. `main.js` now draws the held cards on the home, answer and document views (`heldSection`), and `holdQuestion` redraws those views.
- Tests: `tests/js/ignored.test.mjs` (answer-view echo has Ask anyway, click sends the question with `source: "voice"`, `force: true`; the main view and the source of the sections).
- Replaces 530, 523 and 521.

## 2026-12-05 (UTB-802: own-voice echo matches whole words, only when audio played)

- Own voice (`logic.js` `isOwnVoice`): at least 3 words, at least 80% of them in order in the spoken text (whole words, token sequences), within 120 s. Shorter turns are never own voice, so "Is he?", "who is he", "is Tom", "is her" after a long answer are sent.
- Own-voice turns keep an "Ask anyway" card in both the answer view and the watch view (`heldAsk` in `watchalong.js`).
- `app.spoken` is recorded only when audio starts playing (`recordSpoken` in `main.js`); a silent answer (spoken answers off) records nothing. Watch-along speech is recorded too (`spoken` callback of `createWatchAlong`).
- Tests: `tests/js/ignored.test.mjs` (probes, echo with Ask anyway path, short turns, whole words, nothing spoken), `tests/js/watchalong.test.mjs` (watch-along speech recorded).
- Replaces 523 (merged the acknowledgement branch with `origin/main`; DEVLOG keeps both entries).

## 2026-12-04 (UTB-786: ignored input is acknowledged, a blank question is never "What am I seeing?")

- Server: a blank or whitespace research question answers `400 {"error":"no question"}` before the intent gate, unless `default_question: true`.
  The page sends that flag only for the "What am I seeing?" chip.
- Page: ignored input shows a 6 s notice `Heard "<text>" and ignored it (<reason>)`, reasons from the gate's codes plus `my own voice` (echo of the
  last answer). A blank voice or typed turn shows `I didn't catch any words` and sends nothing. Watch along shows the same notice for held asks.
- One notice mechanism (replaces 521's chip, UTB-790): the page toast `showNotice`, with `NOTICE_MS` (6 s) from `logic.js`. The PR 520 notices
  (`heardNotice`, `NO_WORDS_NOTICE`, `askBody`) use it too, so an ignored input or a blank turn shows one message, never two.
- Tests: `tests/test_research.py` and `tests/test_intent.py` (blank refused, flag accepted, blank voice creates nothing),
  `tests/js/ignored.test.mjs` (reason text, blank turn, own-voice echo, notice lifetime).
- Contract: "Acknowledged input and blank questions (addendum, 2026-12-04, UTB-786)".

## 2026-12-05 (UTB-794: watch progress shared across TVs, server half)

- New additive table `film_progress` (`db.py`), keyed by user and id (an IMDb id or `<imdb>:<season>:<episode>`), with `seq` and an index for the change feed.
- `film_progress.py` (`FilmProgress`: `put_many`, `snapshot`, `changes`, `remove`; item checks in `clean_item`): newest `updated_ms` wins, equal keeps the larger position, a far-future clock is clamped, removals are rows with `removed` and position 0.
- `film_progress_routes.py`: `PUT`, `GET` (snapshot and `since` feed, 200 per page), `DELETE /v1/films/progress/{id}`; installed after the film state routes in `app.py`.
- Tests: `tests/test_film_progress.py` (validation, newest wins, clamp, feed and paging, removal and resurrection, two devices, per-user isolation, API).
- Contract ("Films progress") updated. The TV and Stremio sync are later tasks; `stremio_sync.py` is untouched.

## 2026-12-04 (UTB-788: the phone voice end-to-end test with an injected microphone file)

- No backend Python changed. The phone side is in `DEVLOG-utubot.md` (same date): the debug-only `Injected file` microphone source, `phone/scripts/voice-e2e.sh`, and the contract addendum "Phone voice end-to-end test". The script reads the research tasks over the existing `GET /v1/me/research`; no route changed.
- Checks: `uv run ruff check`, `uv run ruff format --check`, `uv run pytest -q`, `node --test tests/js/*.mjs`.

## 2026-12-04 (UTB-784: details path plays the remembered stream)

- The TV's Play on a series' details page plays the stored signature's match when it is available (`UtubotStreamPrefs.preferred`), else the ranked first; the "Using your usual stream" line shows only when the remembered stream is the one that plays (`UtubotStreamPrefs.remembered`).
- Tests: `UtubotStreamPrefsTest` (remembered available, remembered missing, no stored signature). `ai/CONTRACT.md` ("Films stream prefs") updated. Backend unchanged.
- Merged `origin/main` into the branch; the DEVLOG conflict keeps both entries.
## 2026-12-04 (UTB-780: films_stream_prefs is device only)

- `films_stream_prefs` (the stream that worked per series on this TV) is not in the synced schema: `ai/CONTRACT.md` has no synced films section for it, and the signature is a local choice of this device. Added to `DEVICE_ONLY` in `tests/test_settings_schema.py` with a comment. This fixes the failing backend CI check on PR 511.
- Replaces 511 (same commits plus this fix).
## 2026-12-03 (UTB-769: per-series stream preference on the server)

- New additive table `film_stream_prefs(user, series, signature, updated_ms)` (`db.py`), one signature per user and series.
- `film_stream_prefs.py`: signature keys checked (known keys only, short strings, height 0 to 4320, `pack` a bool, at most 2000 characters); `GET`, `PUT`, `DELETE /v1/films/stream-prefs/{series}` in `film_state_routes.py`.
- Tests: `tests/test_film_stream_prefs.py` (store round trip per user, bad input refused, migration of an existing database that has other tables, API round trip and bad input).
- Contract ("Films stream prefs") updated. The TV does not mirror to this route yet (see the contract).
## 2026-12-04 (UTB-783: a quiet microphone is voiced, normalised and never silent)

- No Python changed. The phone voice path is in `DEVLOG-utubot.md` (same date): adaptive voicing, normalised speech, and the "I didn't hear words" / "I didn't catch any words" messages.
- The phone page: a voice turn with no words asks nothing and shows "I didn't catch any words" (`NO_WORDS_NOTICE`); a voice turn shows "Heard: <text>" (`heardNotice`) for 5 s before its answer. Notices stay 5 s (`NOTICE_MS`).
- Checks: `node --test tests/js/*.mjs` (134 pass), `uv run ruff check`, `uv run ruff format --check`, `uv run pytest -q` (2624 passed).

## 2026-12-04 (phone 0.3.12: one open at launch, UTB-779)

- No backend Python changed. The phone's voice service fix is in `DEVLOG-utubot.md` (same date): one start at launch, a stale open creates nothing, `FrameCapture` refuses a second live capture, selfcheck OK or FAIL.
- Checks: `uv run ruff check`, `uv run ruff format --check`, `uv run pytest -q` (2481 passed), `node --test tests/js/*.mjs` (132 pass).

## 2026-12-02 (UTB-740: phone push-to-talk, explicit recording and green-mic states)

- No backend Python changed. The phone's push-to-talk is now explicit: a recording runs until a second tap, a Cancel, the wake phrase again (last 1.5 s trimmed) or the cap; nothing ends it on silence. The page shows the green recording mic with a level ring, an mm:ss timer and "Listening. Tap to send.", "Understanding..." while transcribing, and a `draft` line for a wake recording at the cap. Empty audio shows "I didn't hear anything" and is never spoken.
- JS test fixes in `tests/js`: `dom-stub.mjs` gains `style.setProperty` (the level ring was untestable before); `turns.test.mjs` matches the new captions ("Listening. Tap to send." / "Understanding..."), the mm:ss timer, the `draft` view and the corrected live-label DOM selector. `node --test tests/js/*.test.mjs`: 127 pass.

## 2026-12-02 (UTB-751: intent gate, held card for accidental or partial voice input)

- `intentgate.py`: rules first (empty, filler and speech-engine filler, the wake phrase alone, fragments under `[intent] min_words`), then one
  fast-tier judgement for up to `judge_max_words` (12) words, timeout `judge_timeout_s` (3 s). A failed or timed-out judgement is clear.
- Gated: `POST /v1/me/research` and `POST /v1/me/watch/ask` with `source` `voice` or `listen`, unless `force: true`. A held request answers
  `200 {"held","text","reason"}` with no task, no answer, no speech. Typed text is never gated. The existing `no_question` check is untouched.
- Page: a held card "I wasn't sure this was a question" (Ask anyway = same text with `force`, Dismiss), nothing spoken, last 5 kept, 24 h.
- Counters: `intent_verdicts(day, kind, reason, n)`. Read them with `GET /v1/admin/status` (`intent`, last 7 days): the rows show how often the
  gate holds, by kind (`accidental`, `unclear`) and reason code. The text is never stored or logged.
- Tests: `tests/test_intent.py` (rules, the 70 + 12 fixture, judge fake, timeout and error as clear, force, typed, held creates no task or model
  call, counters), `tests/js/held.test.mjs` and a watch-along page test (card, no `speak`, force re-send). Eval: `scripts/eval_intent.py`
  (opt-in, calls the fast tier, prints precision and recall on the fixture; not run in CI).
- `tests/test_wa_ask_warm.py`: the failing-model case asks a clear question now ("Anything?" is held by the gate).

## 2026-12-02 (UTB-757: browser headers to the film host, and the reason a frame was refused)

- Root cause: the film host (behind Cloudflare) answered 403 to every request without a browser User-Agent, so `FilmSeekProxy` got 403 and ffmpeg 404 within 0.1 s. The proxy now sends browser headers (`browser_headers.py`: the User-Agent shared with research, `Accept: */*`, `Accept-Language`) plus the ffmpeg `Range` on every hop. The TV's headers and cookies are never forwarded.
- Other server-side fetches of a film or stream address: the film download (`watch/film.py`, `download_film`) now sends the same browser headers. The subtitle fetch goes to the add-on service, not the film host, and keeps its headers. Research and the frame thumbnail were already covered or go to other hosts.
- Reason codes on `FrameUnavailable.reason`: `origin_403`, `origin_not_range`, `origin_timeout`, `origin_refused_host`, `not_media`. Logged once per grab with the host name only. The research step says "The picture of the film could not be taken (the film host refused the request)" when a code is known.
- `scripts/try_film_frame.py state.json [--exact]` runs the grab for a stored state and prints the reason and the JPEG size (not in CI).
- Tests: `tests/test_screen_film_frames.py` (origin that needs a browser agent, header and cookie checks, reason codes, real ffmpeg grab skipped without ffmpeg), `tests/test_research_frames.py` (step text with a reason).
- Contract ("Screen state, frame and asks") updated.
## 2026-12-02 (UTB-758: the words lead, chatter gets one line, transcripts are cleaned)

- Cause: the planner searched the screen for a question without a screen reference ("I'm just testing" with a film on, the film's
  episode was searched and described); the writer got the screen context for every question.
- `clean_question` / `is_asr_loop` (repeats, trailing "...", filler, cut-off word) and `is_chatter` (the cleaned text made only of
  `[research] chatter_phrases`) in `research.py`; the chatter short-circuit answers one sentence with no model call. `asr_loop` is an additive
  column on `research_tasks`.
- The screen (context and picture) goes to the planner and the writer only when `refers_to_screen` / `is_visual` says the question refers to it;
  the planner returns no queries for a question that needs no search and then no search runs. The writer prompt has the background rule.
- Page: the answer title is the document title or the question (`answerTitle`); the screen line is "Context", collapsed under the question.
- Tests: `tests/test_research_chatter.py` (cleaning, loops, chatter, screen references, planner and writer inputs, Turkish), `tests/js/phone.test.mjs`
  (answer title), `tests/js/onset.test.mjs` (Context line). `tests/fixtures/intent_cases.json` does not exist yet (UTB-751), so it is not extended.
- Contract ("Phone research: the words lead, chatter, clean transcripts") and `docs/server.md` updated.
## 2026-12-03 (UTB-770: remembered subtitle choice and "Request subtitles")

- `film_prefs.subtitle_json` (additive, `''` until saved) keeps the account default (on, language, last choice) and one choice per title.
  `GET|PUT /v1/films/prefs/subtitles` validates every value (`film_subtitle_prefs.py`, a bad value is a 400 and the last good document stays).
- `GET /v1/films/subtitles?fresh=true` asks the add-on again instead of its one-hour cache: the TV's "Request subtitles".
- Tests: `tests/test_film_subtitle_prefs.py` (round trip, series default unchanged, refusals, defaults, cache bypass, signed-in only).
- Contract: "Film subtitles: remembered choice, request and every track". The full suite has one timing-sensitive failure under load
  (`test_cuts_api.py::TestAwaitPrompt`) that passes alone with and without this change.
## 2026-12-03 (UTB-765: playback routes, boundaries, dry run)

- New `src/utubot/playback/routes.py`, installed in `app.py` after the voice routes: `POST /v1/me/playback/resolve` (dry run; `execute` is `409 no_push_channel`; `busy` per user; the voice command rate limit; an 8 s timeout that answers `gave_up`; a 4 KiB body cap; a URL or unknown field is `400`) and `GET /v1/me/playback/boundaries` (candidates for a span, capped, cached in the new `playback_boundaries` table keyed by a hash of the transcript, the chapters and `[playback]`).
- The focused video is read through `screens.onset_state` / `state_at` at speech start; a named `video_id` needs no screen. The transcript comes from `TranscriptService.cached` and a missing one queues a transcript job (`BACKGROUND`, trigger `playback`), once per video per `no_text_job_cooldown_s`.
- Every call files one `voice_commands` row (`tool: skip`, heard text, outcome, `resolve_ms`); a refused `execute` and a `busy` refusal too.
- Routes answer `404` while `[voice] enabled` is false, as the voice routes do (the first test caught that the new routes had not been gated).
- `[playback]` gained `resolve_timeout_s`, `resolve_body_max_bytes`, `no_text_job_cooldown_s`, `boundaries_max`, `boundaries_span_max_s` (`config.py`, `config.example.toml`).
- Tests: `tests/test_playback_routes.py` (auth, no URL, bad fields, dry run on the debate fixture through the real transcript store, execute 409, busy, timeout, history rows, one job per 10 minutes, boundary cache and recompute on a changed transcript or chapters, the 404 while voice is off, existing voice and research routes unchanged).
- `ai/CONTRACT.md` ("Playback control") and `docs/server.md` updated.

## 2026-12-03 (UTB-764: playback resolver, skip this scene)

- New `src/utubot/playback/resolver.py`: `resolve(request, deps)` runs the rules in order (no text, no match, jump at `jump_conf`, undershoot to the earliest candidate at least `min_skip_s` after the onset at `ask_conf` with "Right = more", low confidence to the next chapter or `no_text_jump_s`), then the limits (min skip, horizon with "still going" sentence, `duration_s - end_margin_s`), the active cut (inside stays, past the part end becomes `next_part`) and the confirmation flag (`ask_over_s` or `ask_over_frac`). The model never writes a time; the explanation is built from numbers.
- `kind` scene uses candidates from `candidates.py` plus a horizon candidate; intro/recap/credits/sponsor match chapter titles against `[playback]` word lists; until/to return `not_supported_yet`.
- New `src/utubot/playback/prompts.py`: the viewer's words and description are quoted JSON strings (data), the transcript window and the numbered candidates follow; the answer is `{"index","confidence","why"}`; one repair round names the fault; then `unparsed`. The prompt says the words may be English, Turkish or Dutch.
- Model call: feature `playback_boundary`, `[llm.playback_boundary]` (fast tier, reasoning off). The UTB-754 registry is not in the tree, so the config path is used.
- `[playback]` gained the resolver thresholds and word lists (`config.py`, `config.example.toml`); the config-equals-defaults test covers them.
- Tests: `tests/test_playback_resolver.py` (fake scripted model: every rule, repair, -1, mismatch, horizon, no text, cut mapping, confirmation, determinism, hostile hint quoted as data, Turkish words, no number literal outside config).
- No wire change: `ai/CONTRACT.md` untouched; the route comes in checkpoint 3.

## 2026-12-03 (UTB-763: playback boundary candidates, pure functions)

- New `src/utubot/playback/candidates.py`: `build_candidates` (sentence gaps from a pause of `gap_min_s` or a sentence end plus `sentence_pause_s`, chapters, optional shot cuts and speaker turns that only snap and add strength) and `transcript_window` ("mm:ss text" lines, cut at a line boundary). Units are `cuts.build_units`; word starts stand in when there are no units; chapters come from `cuts.parse_chapters`.
- Output is after the onset and within the horizon, de-duplicated (`dedupe_s`), capped (`max_candidates`), sorted by time; a chapter wins a tie. No model, no network, no route; no wire change.
- New `[playback]` section (`PlaybackConfig`) in `config.py` and `config.example.toml`; a test keeps the example equal to the defaults.
- Tests: `tests/test_playback_candidates.py` with fixtures in `tests/fixtures/playback/` (debate with pauses, monologue, chapters, word times only).
## 2026-12-03 (UTB-752: phone page: no fake orb, honest tagline, Now on TV never an empty box)

- Owner feedback on the phone page: the hero orb was a decoration with no handler (removed with its breathing animation; the bottom bar keeps the one microphone); the tagline promised pictures that are not shown yet (now "Answers come with sources.", pictures return with UTB-753).
- Now on TV: a YouTube player shows `https://i.ytimg.com/vi/<id>/mqdefault.jpg`; a film shows its live frame (`GET /v1/me/screen/frame`) or the title on a dark card with a film icon; other screens show their name and icon; nothing playing is one text line. A picture that fails to load falls back to the card (`app.broken`).
- Diagnosis of the grey box: the CSP (`img-src 'self' data: https://i.ytimg.com` plus the film poster origins) and `referrerpolicy="no-referrer"` allow the YouTube poster, and the TV does send `video_id` at the top of a `player` state (`UtubotScreenState.putPlayback`). In headless Chromium a playing YouTube video loads its poster. The grey came from the `.thumb` gradient background, which showed whenever no picture loaded (films, browse, settings, a failed image). The background is gone; the card sits under the images.
- Film frames: the state of a film has `film` and no `video_id`, so a frame is only asked for on a `film` screen with a film name (not for a focused browse card).
- Tests: `tests/js/phone.test.mjs` (`stripContent` cases: poster, broken poster, film card, frame, broken frame, browse, settings, search, nothing playing).
- Screenshots: `docs/screenshots/phone-{idle,youtube,film-no-frame,film-frame}.png` (390x844, headless Chromium, fake state through the real page code).

## 2026-12-03 (merge: UTB-770 + UTB-771 + UTB-772 on main)

- `fresh=true` threads through `FilmSubtitles.listing` / `stages` / `_source_stages` / `_list`, so every staged query of every source asks the add-on again.
- One `meta_series_url` helper in `films.py` builds `/meta/series/<imdb>.json` for the catalogue and the episode-name lookup (`episode_titles.py`); `IMDB_RE` comes from `film_states.py`.
- Picker route keeps `duration_ms`, `show_all` and `fresh` together. Contract keeps the three addenda.
- Tests: `tests/test_film_subtitle_fallbacks.py::TestFreshAndEpisodeNames` (a fresh request runs the staged neighbour query and skips the cache; a series episode with no catalogue name finds its subtitle through E-1 and the name falls back to the kept name).

## 2026-12-03 (UTB-771: subtitles for every episode)

- Subtitle sources are an ordered list (`[films] subtitles_urls`; `subtitles_url` stays first). Each source is asked in this order and a
  query is made only while the ones before it found nothing usable: the id form, the OpenSubtitles file hash (`videoHash`, `videoSize`, read
  through `FilmSeekProxy.read_range`, cached per release), the neighbour episode E-1 (its catalogue title must appear in the release), the
  episode's own IMDb id (the catalogue `videos[].imdb_id`/`id`), the absolute number (seasons after the first).
- The catalogue is Cinemeta-style `[films] meta_url` `/meta/series/<imdb>.json`, read only when the id form fails. Specials (season 0) are left out.
- `GET /v1/films/subtitles` answers `attempts: [{source, how, count}]` and `reason` ("No subtitles found: tried ... by id, ..."). `show_all`
  lists subtitles whose timing does not fit as `may_be_out_of_sync`; with `duration_ms` the timing check drops them otherwise.
- The cut builder passes the watched stream's hash reader; a picker request has no stream, so it asks without the hash.
- Tests: `tests/test_film_subtitle_fallbacks.py` (path-keyed add-on and catalogue fixtures, hash vectors, order, attempts, refused timing),
  `tests/test_film_subtitle_picker.py` (route attempts and reason). `scripts/try_subtitles.py` is the opt-in check against the real sources.
## 2026-12-03 (UTB-772: episode title in the player header)

- Episode title is `Series · S01E22 · Episode name` (`EpisodeTitle.format` on the TV, zero-padded, no double spaces). The name comes from the
  series meta in memory, the TV's kept name, the server, then the release file name after its SxxEyy tag.
- Server: `GET|POST /v1/films/episode-title` (`episode_titles.py`), the meta add-on at `[films] meta_url` (Cinemeta), cache table `film_episode_titles`.
- Tests: `tests/test_episode_titles.py` (meta parse, cache, failure refused, routes, auth). TV: `EpisodeTitleTest` (format table, chain order, file-name parse).
- Contract "Episode names (addendum, 2026-12-03, UTB-772)".

## 2026-12-02 (UTB-736: who is that, the exact onset frame and no-picture answer)

- Film research questions take the frame at the exact onset position (0.5 s buckets, `@exact` cache key); watch-along keeps the rounded step (`ScreenFrames.frame(exact=True)`).
- A film question without a picture stores no frame, says "I could not get the picture from the film." in one sentence and names no one; a reply without it gets one repair call.
- `research_tasks.frame` is cleared after `[research] frame_keep_days` (7) by a daily job (`prune_frames_loop`); the answer stays.
- Tests: `tests/test_screens_exact_frame.py` (ffmpeg colour-bar clip made in the test, read through a range server: 3.2 s shows second 3, the rounded path shows 0), `tests/test_research_frames.py` (no-picture answer, repair, prune with a fake clock).
- Contract ("Screen state, frame and asks", "Film frames at the exact onset") and `docs/server.md` updated.

## 2026-12-02 (UTB-750: phone feed route)

- `GET /app/phone.json`: the phone's update feed next to the APK, public, `Cache-Control: no-cache`. `load_phone_feed` validates it on every read (package, versionCode, file name, sha256, size); anything else answers 404 with no details. Tests: `tests/test_app_phone_feed.py`; the route is listed as public in `tests/test_webui.py`.

## 2026-12-02 (UTB-676: film frames at the playback position)

- A film frame is seeked, never downloaded: ffmpeg reads the film through `FilmSeekProxy` (a loopback range server) and each range is one
  guarded GET (`film_stream_hosts`, pinned, redirects checked). The 256 MiB head download and its scratch files (`FilmFiles`) are gone,
  so a position past 256 MiB no longer returns 404. A seek that fails, a missing ffmpeg or an origin that ignores ranges is the no-picture answer.
- Cache keyed by film id (address when missing) and 5 s bucket; output capped by `[screens] frame_max_bytes` (8 MiB). `frame_film_*` settings removed (unknown keys are ignored).
- Tests: `tests/test_screen_film_frames.py` (fake ffmpeg on PATH, real loopback range server); the old head-download tests are replaced.
- Contract ("Screen state, frame and asks") and `docs/server.md` updated.

## 2026-12-02 (phone: release the microphone for keyboard dictation, UTB-715)

- Cause: the phone's foreground voice service keeps an `AudioRecord` open for the wake word, and Android gives the microphone to one client, so keyboard voice typing failed while it ran.
- Phone: `FrameCapture` pauses (releases the `AudioRecord`) and resumes (opens it again); `VoiceHub.pause(reason)`/`resume(reason)` with a `paused` StateFlow; `MicPauseControl` follows it (the loop goes to Idle while paused and back to Listening on resume; a busy microphone is retried with 2 s back-off up to 30 s); `OtherAppRecording` registers an `AudioManager.AudioRecordingCallback` and resumes 2 s after another app stops recording.
- Shell: `UtubotNative.micPause()` / `micResume()` call `VoiceHub` (reason `page`); the page calls them from `trackTextFocus` in `bridge.js` (text input or textarea focus, resume 1 s after blur).
- Tests: `FrameCaptureTest` (pause releases the recorder, resume reopens the honoured source), `MicPauseTest` (fake capture: back-off, pause during retries, loop Idle while paused, reasons, recording counts) and `tests/js/phone-mic.test.mjs` (focus and blur calls, the delay, the stop function).
- Not verified on a device: the Android keyboard dictation path needs a phone and was not run here.
## 2026-12-02 (watch along: no remarks without understanding, honest status, live persona reload)

- Gate: no decision (and no talker call) while the persona has not heard the speech up to the playhead (`hearing.py`, `heard_state`); `gap_tolerance_s` 20 s.
- `heard` on the session view with readable texts: `Listening to the video: not yet (waiting for captions)`, `Captions found: waiting for the first spoken line`, `Heard up to 12:30`, `Blocked: ... retrying in 01:40` (a countdown, not a clock time), `No captions found`; no text while no video plays. `gate_text` says why no remark is made.
- `no_gap_mode` per persona (`speak` default, `text`) with `gap_wait_s` 4 s; `speak` releases at the playing line, `text` keeps the remark as text (`no_gap_text`).
- Persona versions reload at the next tick; `Updated to vN` shows for `watchalong.reload_notice_s` (300) and is then cleared on the page. The phone header reads `Name vN`.
- Drop texts: `held back: below your talkativeness`, `dropped: late`, `dropped: you asked for quiet`, `shown as text: no quiet gap in the dialogue`.
- Fixes from review of PR 465: the blocked text was an epoch as a clock; `heard` now has its own waiting text when captions exist without a spoken line yet; the placement assertions (speak at the playhead, not over a line) are back; `transcript` rows count as prompt context.

## 2026-12-02 (UTB-725: test fixes on PR 476)

- Tests only: the quiet-gap placement test asserts the remark is placed after the playhead (`speak_at > position_s`); it fails when `find_gap` is stubbed to None.
- The reload notice test runs without captions and asserts one `changed()` call at the expiry tick and none before; it fails when the expiry call is removed.

## 2026-12-02 (UTB-723: review fixes on PR 464, phone wake word diagnostics)

- Phone: the Settings window starts at its first tick; the log line reads the live detector gain; the mic source reset is its own write (a failed write is logged, the listening goes on); "Back" replaces "Back without saving" (the sliders save as they move).
- Refactors with tests: `honouredSource` (fallback and VoiceRecognition failure), `applySliders`, `levelsLogLine`; `theDetectorGainLeavesTheCapturedFrameAndTheRecorderRaw` now runs the recorder on the same frame.

## 2026-12-02 (UTB-701: status line: what has been heard, persona version, remark language)

- Session view: `heard.line` (the transcript's source, language and how far it reaches, from the cached transcript row) reads
  `Catching up` while the playhead is past the heard point; `persona.language` (name), `persona.rules` (threshold and gap in words, the same gate values).
- `hearing.py`: `heard_kind`, `heard_line`, `catching_up_line`, `threshold_words`, `gap_words`, `language_name` (the language table of `captions/asr.py`).
- Page: `heardText` prefers the server's line; `rulesText` prints the remark language and the rules under the status line.
- Tests: `tests/test_wa_hearing.py` (every line, the view fields); `tests/js/watchalong.test.mjs` (`rulesText`, the line preference). Full suite 2472 passed.
- Not yet: the sources of tasks 2 to 4 (server caption request, speech to text pieces, the relay). The line shows what the cache holds today.

## 2026-12-02 (UTB-709: review fixes on wake word diagnostics)

- Phone: sliders apply live to the running detector and are saved on release (the Settings line reacts while dragged). The best score on the Settings line is held for 3 s; with the wake word off it shows "Wake word off" and the 5 s log is skipped. The 5 s log names the source that opened (a refused source falls back to VoiceRecognition and the stored value is reset). A settings change made while the model loads is applied when the detector is ready.
- Reading the scores (review): Medium (0.4) sits 0.01 under the look-alike clip's peak (0.41 on a chunk; patience 2 of 3 saves it) and High (0.25) fires on the look-alike. hey jarvis still scores about 1.0 at 1/16 amplitude even with gain 4, so a quiet microphone is an unlikely cause and the diagnostics are the useful part.
- Tests: `WakeMeterHoldTest`, `VoiceSettingsStoreTest` (round trip of mic source and gain, slider settings reach the detector), gain reaches the scorer 3x larger while the recorder stays raw.

## 2026-12-02 (UTB-675: wake word diagnostics, real sensitivity, microphone source)

- Phone: sensitivity thresholds are now 0.6 / 0.4 / 0.25 (meta file). The 5 s log line `wake levels` (rms, peak, best score) and the 2 Hz Settings
  line show what the microphone and the detector hear. Input gain 0.5x to 4x is applied to the int16-scale floats before the detector;
  a hidden microphone source picker (debug builds) is used on the next start.
- Reading the scores: the committed clips score hey jarvis at about 0.999 and the look-alike at 0.41, so a threshold never explained "no trigger";
  the device log decides between a quiet microphone and a wrong input scale.
- Tests: `WakeMeterTest`, `WakeInputTest` (sine of known amplitude through the chunker), `MicSourceTest`, live sensitivity and meta threshold tests.
- Contract: "Phone wake word diagnostics and input" addendum.

## 2026-12-02 (F1a: answers use the screen at speech start)

- Server: `screen_history` keeps full rows bounded by age (`history_keep_s` 2 h) and bytes (`history_keep_bytes` 8 MiB) instead of 50 rows; new columns `changed_at`, `sampled_at`
  (old rows backfilled). `ScreenStore.state_at` resolves the screen at a server time (slack 0.75 s, `exact`/`stale`/`latest`/`none`, position moved on by `speed`).
  Research, screen asks and watch-along accept `onset_ago_ms` (`onset_source`); the task stores the resolved snapshot with `_onset`, `onset_at`, `onset_source`; the view
  and the session tree gain `about`. TV timing is elapsed offsets only (`changed_ago_ms`, `sampled_ago_ms`); `speed` and `away` are validated.
- TV: the reporter forces a send 3 s after the first unsent change, reports `changed_ago_ms`, `sampled_ago_ms`, `speed`, `away`, and heartbeats on every screen (30 s player, 60 s idle).
- Page: `onset.js` (native onset, mic tap, change to recording, first typed character), the About line, wake label from `wakePhrase()`, `setDuck`, `UtubotNative.spoke`.
- Review fixes: ages over 10 min are clamped (server) and capped (TV); the heartbeat nearest the moment is used and a stale state is not moved past last report + 60 s; `away` waits 1 s and keeps the player's facts, no heartbeat while away; `snapshot_of` retry; typed onset capped at 60 s; history pruned at start and every 10 min. Deploy the server first.
- Tests: `tests/test_screen_onset.py`, `tests/js/onset.test.mjs`, TV reporter, state, share and player tests. The menu walker (F1b) and `lastOnsetAgoMs` in the phone shell are not here.

## 2026-12-02 (phone turns: review fixes)

- One mic control for the ask bar and the watch view (`voiceui.js`), the live text changes only with the turn; audio counts as playing from the `play()` call;
  a tap stops all sound first; recording or transcribing pauses sound and keeps waiting remarks; the manual play buttons wait for the turn; the wake view needs a shell with the playback calls.

## 2026-12-02 (phone: clear push-to-talk turns, never record playback)

- Owner report: the mic always said Listening and the phone recorded its own voice. Cause: the page played the server voice in the WebView while the native loop
  did not know, a tap during playback recorded over it, and the loop went back to Listening with no wake word.
- Page: turn views (`logic.js`: `turnView`, `micAction`, `userHasTurn`, `heldSpeechPlan`), label, timer, level meter and cancel on the ask bar, mic states in `phone.css`;
  `bridge.js` playback tracker tells the shell `playbackStarted/Ended`; answer voice and watch-along remarks are held while the user records or waits for the transcript.
- Tests: `tests/js/turns.test.mjs`, a hold test in `tests/js/watchalong.test.mjs`. Contract: "Phone push to talk" addendum.

## 2026-12-02 (watch along review fixes)

- Engine vets every alias (cloud never, unlisted never from a session or persona); persona roles checked on save and restore; model switch needs `confirm: true`.
- Quiet holds in flight; stale TV states and idle pages end a session; probe back-off; watched intervals (`watched.py`) replace the highest-point rule, so a peek ahead
  neither blinds the persona nor hides what is watched later; prune covers role calls, sessions and stale pre-watch jobs with their notes.
- Budget-used answers, a total call deadline in `stream_complete`, a late dialogue-gap check after waiting for a voice.
- `[research] search_url` has no personal default; empty means no web search and a clear step line.

## 2026-12-02 (watch along, version 1)

- New package `watchalong/` (config `[watchalong]`, flag `features.watchalong`, default off). Live strategy with an append-only prefix and epochs, pre-watch
  (transcript, cached Watched-cut scenes, digests from the playhead forward, resumable), the cache probe and the automatic choice, personas with versions
  (three ready ones), roles with per-call numbers, an hourly budget with role shares and a busy back-off, remarks with gate, threshold, gap schedule and server
  speech, questions answered from the warm context, research and fact-check remarks (`research_tasks.no_future`, `background`).
- Spoiler rule: `ContextStore.visible` is the only reader of `context_items` (a test greps for others); forward seeks mark skipped parts.
- `LLMClient.stream_complete` (time to first token, queue wait, cached tokens) and `list_model_classes`; no retry or failover on a busy engine.
- Phone page: view `#/w` (`watchalong.js`, `watchlogic.js`): persona picker and form with versions, depth and picture interval, Quiet/More/Less, question box,
  remark list with audio and held-back remarks, Engines card with a confirmed model switch. Screenshots at 412x915 and 412x400, dark and light, against
  `tests/watchalong_demo.py`.
- Tests: `tests/test_wa_*.py`, `tests/js/watchalong.test.mjs`. Not in version 1: follow/next_to_me depths, planned remarks, voices and cloning, assistant/MCP, profiles.

## 2026-12-02 (phone research: documents, themes, sessions, server speech)

- Write step returns a long-form `document` (validated, one repair, else built from the blocks); document view at `#/r/<id>` with hero, article
  typography, citation chips to a Sources list (site initials: the backend offers no favicons), gallery, share link, follow-up input, audio player.
- `?theme=auto|light|dark` on the page address; every colour is a CSS variable in both themes. Layout: the page scrolls, the ask bar is sticky at the
  bottom (`min-height:100dvh`), checked at 412x915 and 412x400.
- Mode transparency: `mode_reason` stored per task (`toggle`, `cue:<words>`, `default`), the raw question is logged in the context step.
- Sessions (`research_sessions`, `session_id`/`parent_id` on tasks, `research_sessions.py`): one per video/film, an `other` one per day, follow-ups as a
  tree, backfill of old tasks; list and thread views on the page; the writer of a follow-up sees the thread.
- Server speech (`research_speech.py`): KittenTTS through an OpenAI-compatible `audio/speech`, sentences joined as MP3, stored on disk, `GET .../speech`.
- Review fixes: `guarded_get` drops a caller's `Host` header in any case; `/` in Wikipedia titles is `%2F`. Now-on-TV shows the YouTube thumbnail until the
  frame arrives; blank questions never render as a blank title.
- Tests: `tests/test_research.py`, `tests/js/phone.test.mjs`.

## 2026-12-01 (phone research live fixes)

- `guarded_get` takes `headers`, sent on every hop (the pinned `Host` still wins). Research page reads, the Wikipedia summary call and the image proxy
  send a browser User-Agent with Accept/Accept-Language; `*.wikipedia.org` / `*.wikimedia.org` get `u-tubot/1.0 (personal research assistant)`.
- Pictures: the SearXNG image category returns nothing in production, so the lead picture of each read Wikipedia article comes from the REST summary
  endpoint (listed first), then page `og:image`/`twitter:image`. The writer sees at most 4; a card without a picture gets the first one. All of them are
  recorded in `research_urls` for the proxy.
- TV frame for a YouTube video: yt-dlp selector `bv*[height<=720]/bv*/b`; the chosen stream's `http_headers` go to ffmpeg (`-headers`) with the address.
- Tests: `tests/test_research.py`, `tests/test_screens.py`.

## 2026-12-01 (phone research, UTB-646)

- `research.py` + `research_routes.py`: `POST /v1/me/research`, long-poll `GET /v1/me/research/{id}`, history, image proxy and frame; tables
  `research_tasks|steps|urls`; `[research]` config. Fixed pipeline context -> vision -> plan -> SearXNG -> read pages -> write JSON; blocks validated,
  one repair, then a text fallback with the sources. Search, pages and pictures only through `guarded_get`; the proxy serves only addresses that
  appeared in the user's results. 1 h cache by question, screen bucket and mode.
- Phone page `/phone/` (`web/phone.html`, `ui/phone.css`, `ui/js/phone/*`): Now-on-TV strip, ask bar with Quick/Accurate toggle and chips, live
  step timeline, block cards, history, native bridge (`UtubotNative`, `utubotPhone`), one reload on 401.
- Tests: `tests/test_research.py`, `tests/js/phone.test.mjs`. Screenshots at 412x915 were taken against a local demo backend with mocked results.

## 2026-12-01 (cut listing follows the shown model)

- `GET /v1/videos/{id}/cuts` takes an optional `model` (validated like POST, else the user's effective default); `_ready_cut` looks that
  model up and prefers it, so a cloud-only build shows ready and the user's default wins when both are stored. The TV sends its pick.
- Filling a waiting row whose model is NULL builds on `[llm.cuts].model`, not the user's `cuts_model`.

## 2026-12-01 (cut-model review fixes)

- The effective model is resolved once at enqueue (explicit `model`, else the user's `cuts_model` while it is still choosable, else
  `[llm.cuts].model`) and stored in `cut_requests.model`; dedupe, reads and the build use the stored value. Picking the local model
  no longer runs the user's cloud default, and the list's `default` follows the user's effective default.
- `cuts_task` keeps the `[llm.cuts].fallback` chain unless the model differs from `[llm.cuts].model`.
- `PUT /v1/cut-requests/{id}` accepts and validates `model`. The `x-session-id` is derived on the server (hash of user, video,
  model); the client header is ignored. The `session_id` column is no longer written.

## 2026-12-01 (cut-model: a model a cut builds with)

- A cut can now build on a model the viewer picks. `GET /v1/videos/{id}/cuts` lists the choosable `models` (`{id,label,local,default}`
  — the local one first, then the owner's `[cuts] choosable_models`); `POST /v1/videos/{id}/cuts` takes an optional `"model":"<alias>"`
  (400 unless the server lists it, no fallback); the cut document's `model` says which one built it, and a request with its own model
  never joins another one. Every cut model call carries one `x-session-id` per video (a stable id the client picks) so the model's
  session and prompt cache stay with the cut across its map/reduce excerpts and repair rounds; the backend stores it on the request.
- `cuts.py` `cut_models()` resolves the server's model list, `resolve_model()` picks the alias (the request's `model`, else the
  viewer's `cuts_model` setting, else `[llm.cuts].model`) and `x-session-id` is threaded through the build. `cut_requests` gains a
  `session_id` column holding the video's id for the build.
- The per-user `cuts_model` setting (the `cuts` section of `GET/PUT /v1/me/settings`, `ai/settings/schema.json`): the model a cut builds
  with when the phone does not name one; an unknown alias is refused (`400`). Changing it does not start a build.
- Tests: `tests/test_cuts_api.py` (the model choice, the refused unknown alias, the `x-session-id` threading, per-model isolation),
  `tests/test_settings.py` (`cuts_model`). Additive schema (a `session_id` column on `cut_requests`; no DB step to roll back). Fake
  fetcher, mock LLM, the autouse YouTube guard: no YouTube, no host, token or key in the tree. Wire and the extension parity row are in
  `ai/CONTRACT.md` and `ai/BROWSER_EXTENSION_PLAN.md`.

## 2026-11-30 (the later shelf, issue 16)

- `GET /v1/shelf` combines the caller's captions/transcript jobs, cut requests and Inbox results for one list. Every video is in one group by its furthest work: `waiting`, `processing`, then `ready`; failed and cancelled work is left out, and a video that still has another row keeps its group. Groups are always all three, newest change first inside one, and `limit` (default 50, 1..200) caps the videos in group order.
- An item has `video_id`, `title`, `thumbnail`, `duration_s`, `state`, `progress`, `summary`, `captions`, `cuts`, `research` and `updated_at`; the shelf reads storage and writes none. Metadata comes from the transcript cache, the thumbnail falls back to `i.ytimg.com`. The transcript cache is shared, so the Inbox is the source of a ready result's flags.
- Web: `#/later` (also on the home page) draws the three groups with state, progress, ready result pills and the video's YouTube link; it refreshes every 5 s. `js/pages/later.js`, route in `main.js`.
- Tests: `tests/test_shelf.py` (grouping, order, limit, per-user isolation, failed work, metadata fallback), `tests/js/later.test.mjs`, a route/page check in `test_webui.py`. Wire and the extension parity row are in `ai/CONTRACT.md` and `ai/BROWSER_EXTENSION_PLAN.md`.

## 2026-11-30 (one-step onboarding: first admin, Link a TV, #10)

- First run: a server with no users shows the create-first-admin form on the web UI's sign-in page. `GET /v1/bootstrap` (public) reports `{"onboarding","name"}`; `POST /v1/bootstrap {"name","password"}` creates the admin, signs them in (same JSON and cookie as `POST /v1/auth/login`) and is `409` once a user exists. An in-process `asyncio.Lock` makes the check-and-create atomic; same-origin checked, rate limited per address (`security.bootstrap_attempts_per_ip_per_min`). Password/name rules are the existing `webauth.create_user` ones (`PairError` -> 400).
- Link a TV: `POST /v1/me/devices/enroll` (bearer/session) -> `{"device","link","expires_in_s"}`, `link = <public_base_url>/enroll/<etrk_...>`. `GET /enroll/<token>` (public) answers the setup file **plus** `"token"`, `no-store`, `no-referrer`; single use, `security.enrollment_ttl_s` (900 s), per-IP limited. The device limit is checked before the atomic claim, so a full account gets `409` without burning the link.
- Table `enrollments` (additive: `user`, `token_sha256` UNIQUE, `device`, `created_at`, `expires_at`, `used`, `used_at`) and `auth.create_enrollment` / `redeem_enrollment` (`etrk_` prefix, hashed at rest, expired rows purged). Config: `enrollment_ttl_s`, `enrollment_attempts_per_ip_per_min`, `bootstrap_attempts_per_ip_per_min`, `qr_max_chars`.
- QR: `GET /v1/qr?data=<url>` (authenticated, `qr_max_chars` validated) returns a PNG drawn by `segno` (added dependency); the web UI's *Link a TV* shows it with the link and a countdown. `setup_payload()` is shared by `/setup.json` and `/enroll/<token>`.
- Tests: `tests/test_onboarding.py` (first admin, closed after one user, weak password/name, link end to end and its setup fields, default label, per-user links, expiry, junk tokens, limit-not-burned, QR auth/limits); `test_webui.py` lists the three public routes. `ai/CONTRACT.md` (public list, onboarding block, setup `token` key), `docs/server.md`, `docs/install.md`.

## 2026-11-30 (batch: preload summary/answer/assess for the visible rows, the feed snapshot)

- `POST /v1/batch` (the feed snapshot): the TV sends the visible rows' video ids with the `summary`, `answer` and `assess` tasks to preload; `GET /v1/batch` reports each user's progress. Every task is queued at background priority (`batch.py`, `BACKGROUND`) so a feed snapshot never displaces a viewer's interactive work, and each result is stored per user. This is also the "feed snapshot" that drives preloading (R6).
- The draft endpoint did not run: `BatchQueue.submit` called a `_snapshot` method that did not exist (500 on POST), and `_finish` inspected the summary/ask job before awaiting it (`InvalidStateError`). Added `_snapshot` (the submitted rows, in order, with each task's status) and awaited the job in `_finish` (a `UserBudgetError` still propagates).
- `BatchConfig` (`[batch]` in `config.example.toml`): `max_videos_per_request` 50, `max_tasks_per_request` 150, `wait_ms_cap` 3000, `retention_s` 7 days, `failure_cooldown_s` 120. New table `batch_tasks` (additive; a rollback to the previous revision needs no DB step).
- Tests: `tests/test_batch.py` (queueing, background priority order, per-user progress, dedup of a re-submitted snapshot, answer without a question fails only that task, the 400s). Fake fetcher, mock LLM, the autouse YouTube guard: no YouTube, no host, token or key in the tree.
- Wire: `ai/CONTRACT.md` documents both endpoints and the `BatchVideo`/`BatchTaskStatus` objects; the "Clients" note and the `feed-snapshot` parity row in `ai/BROWSER_EXTENSION_PLAN.md`.

## 2026-11-30 (Cut studio: the steps of every build, kept and searchable, UTB-529)

- Owner: the web cut page showed only a title, "building · describing the scenes (62%)" and Dismiss. It should read like a studio / eval harness: every cut of a video in one place, the images the model analysed with its description of each scene, the model's prompt and reasoning, and search.
- Stored per build (`studio.py`, `[cuts.studio]`, default 30 days, then deleted; the cuts stay): tables `studio_runs` (request, user, video, `desc_key`, frame sha, cut key), `studio_calls` (one row per model call: step label, alias, model, effort, prompt messages as sent, reasoning when the provider returns `reasoning_content`/`reasoning`, raw answer, parsed JSON, tokens, ms, error), `studio_frames` (path, size per thumbnail) and the FTS5 table `studio_fts` (created at start; no FTS5 means search says so). Thumbnails are cropped from the 2x2 grid the vision model was sent (`describe_scenes(on_grid=...)`), 192 px wide JPEG q55, under `<data_dir>/studio/frames/<video>/<sha16>/<t_ms>.jpg`. Descriptions are not copied: they are read from `scene_descriptions`, so a second cut on the same video shows the same scenes.
- Recording is one hook: `LLMClient.complete` hands every call (vision, editor, retries, failures) to the recorder bound for the build (`studio.RECORDER`, bound in `CutService._build_slot`). `studio.step(label)` names the call ("Describe 2:00 to 3:00", "Map: ...", "Reduce: ...", "Choose the parts (retry)"). A stored prompt keeps its system message whole; a long user message keeps `message_head_chars` and `message_tail_chars` with the transcript lines between left out; pictures are replaced by a note; no key and no URL is stored. A record that cannot be written never fails a build.
- Routes (all `current_user`, own videos only): `GET /v1/studio/videos`, `/search?q=`, `/videos/{id}` (every cut of the video: kept parts for the shared timeline, state, stage, calls, tokens), `/requests/{id}` (instruction, models, scenes with frames, calls), `/calls/{id}` (full call), `/frames/{video}/{sha}/{t_ms}.jpg`. A request that took over a shared build reads the leader's calls and frames (`Studio.run_for`).
- Search: one box over video titles and channels, cut labels and prompts, frame descriptions (and on-screen text) and model answers, reasoning and task lines; per user (a viewer finds only videos they asked cuts for); unindexed videos are indexed on the first search.
- Web: `js/pages/studio.js`, route `#/studio[/video[/request[/call/id]]]`; the Cuts page links to it, and `#/cuts/{id}` (the QR target) opens the studio for any request that left "waiting". The wide layout lifts the page's 720 px limit.
- Size per build (measured): one thumbnail is about 4 KB on photographic frames; a 15 scene watched build is about 60 frames (about 240 KB) and 16 calls (about 20 KB, prompts compressed); the 240 grid ceiling is under 4 MB. The first search index is about the size of the text.
- Tests: `tests/test_studio.py` (recording, frames, reuse, retention, search, privacy, off switch, quick build), `tests/js/studio.test.mjs`; screenshots from `tests/studio_seed.py` through `tests/webui_demo.py`.
- Not done: builds made before this change have no calls or thumbnails (their cuts and descriptions still show); the eval harness of `plan/cut-eval` (runs as rows, scores beside the timeline) reuses `studio_calls` and the timeline but is not started.

## 2026-11-30 (built-in cut presets are editable, UTB-520)

- `GET/PUT/DELETE /v1/cut-presets/builtin[/{id}]`: each built-in shows its effective instruction, the shipped one, an `edited` flag and the shared editor rules (read-only). An edit is a per-user override stored as a prompt with the built-in's id in the user's `cut-presets` set (`PromptStore.set_builtin_cut_override`); `cut_prompts` already let it win, so cut building uses it. Reset removes it; the shipped text counts as no override. Saved presets (`own_cut_presets`, delete) ignore the override rows.
- Cut identity is unchanged code: `CutService._version` hashes the effective instruction, so default cuts keep their key (no rebuild) and an edited prompt gets its own. `cutbench` still reads the shipped defaults.
- Web: `js/builtin_presets.js` card on the Prompts and Cuts pages (edit, Save, Reset to default, "edited" mark). Tests: `tests/test_builtin_presets.py`, `tests/test_webui.py`.
## 2026-11-30 (automatic cuts: a film's Trailer and channel rules, UTB-521)

- `cut-trailer` ("Trailer"): a built-in film-only preset (`prompts.py`, listed for films, a YouTube video is not offered it and a request for it is `409`). Target 180 s (`[cuts] preset_target_s`); the model picks only from the first `[cuts.auto] trailer_story_frac` (0.7) of the film's units (`CutService._story_units`), so the ending cannot be shown whatever it answers. It is an ordinary built-in, so the editable-presets work (UTB-520) picks it up with the others.
- `autocuts.py` (`AutoCuts`, `svc.autocuts`): `POST /v1/videos/{id}/auto-cuts` (film facts as on the cut routes) asks for the Trailer once per (user, release) when the viewer's switch `cuts.auto_trailer` (schema, user scope, default on, `store: values`, TV pref `auto_trailer`) is on and the film is not an episode; `auto_cut_log` keeps the record, so a building, ready, failed or dismissed Trailer is not asked for again. Channel rules: table `auto_cut_channels`, routes `GET|PUT|DELETE /v1/auto-cuts/channels[/{id}]`; `auto_cut_seen_channels` lists the channels a device showed, for the web page's "Add a channel".
- New videos: the backend has no feed of a channel's uploads and never polls YouTube, so a video counts as new when a device first shows it: `POST /v1/assess` (every card of a feed answer) and `GET /v1/videos/{id}/cuts` with a `channel_id` (an opened video). Filters in `[cuts.auto]`: not short or live, at most `max_duration_s`, at most `max_age_h` old by the card's English "N hours ago" text, else (age unreadable) only when the video was never seen before; `max_per_request` cuts per feed answer; `max_pending_per_user` waiting or building automatic cuts. Gap: a channel's videos that no device shows are not cut until one does.
- Priority: `cut_requests.background` (additive column). A background cut takes no build seat of the user, does not count against `max_queued_per_user`, adds nothing to the inbox, asks its transcript job at `BACKGROUND` priority and its model call at `BACKGROUND` LLM priority. The model line (`_model_order`) serves every viewer's request before any background one, and a background build gives its model slot up between two model calls (`CUT_YIELD`, `_yield_model`) while a viewer's request waits, then takes a place at the back. A viewer asking for the cut an automatic request is already building takes it over (`_promote_background`: it becomes theirs, at the front).
- Tests: `tests/test_auto_cuts.py` (Trailer preset and its story limit, once per release, series excluded, switch off, dismissed not asked again, channel rule on a feed answer and on an opened video, old/short/live/long skipped, age text, caps, background ordering, yielding between model calls, takeover, no seat and cap use, no inbox entry); `test_cuts.py`, `test_glance.py`, `test_settings_schema.py` list the new preset and key.

## 2026-11-30 (cuts: one model queue, waiting is not failing, #402)

- Cause: a cut's model call carried the 45 s interactive deadline, which also covered the wait for a model slot and the model service's own queue; the read timeout was not retried.
- Quick cut builds (watched builds have their own single slot) now take one place in a server-wide line (`[cuts] model_slots`, default 1) before their model work; a wait never fails. The card (and a preset's state) carries `ahead` and stage `queued` while it waits; contract in `../ai/CONTRACT.md`.
- Cut model calls use `[cuts] model_deadline_s` (1800) and `model_read_timeout_s` (900); read/write/pool timeouts are retried like connection errors (`llm.RETRYABLE_TRANSPORT`), and a call that stays busy is retried `model_busy_retries` times with doubling `model_busy_backoff_s`. A hard failure still fails with its reason.
- Tests in `tests/test_cuts_queue.py` (mock model with a slot count).
## 2026-11-30 (Watch it for films, #403)

- `watch/film.py`: one guarded download of the release into `<media_dir>/film_watch/` (bounded by `film_max_bytes`, free space, `film_cache_bytes`, `film_cache_hours`), reused by later presets; the stream address (`stream_url` of the cut request) lives in memory only (`CutService._film_streams`) and never reaches a log, event, row or answer.
- `WatchedBuilder` builds film releases: `prepare` takes the film's duration and the `film_max_minutes` limit, `_video_and_grids` downloads instead of yt-dlp, descriptions and cuts are cached on a release-id hash. `_resolve_mode` allows `watched` for films (409 when Watched is not configured or the stream is missing); the Watched mode label for films is "Watch it". The request card gains `stage_progress` (download and analysis share).
- Tests in `tests/test_cuts_film_watched.py`, `tests/test_cuts_film.py`; contract in `../ai/CONTRACT.md`, keys in `config.example.toml`.

## 2026-11-30 (processed film facts, #393)

- `GET /v1/processed`: an item of a film release carries `film` (source key, release key, title and progress ids, type, name, season, episode, file name, stream size, poster, release length) from the facts the TV stated with the cut request; `processed.film_facts`. Nothing new is stored, YouTube items have none. Tests in `tests/test_processed.py`; contract in `../ai/CONTRACT.md`.
- Cause: half cut 675edfafa45f ranked 38 scenes (4427 of 4889 s); ranks 20-38 were in film order, so the rank trim kept ranks 1-19 and dropped the end of the film.
- `cuts.ranked_tail_in_time_order` / `is_non_selection` / `choose_problem`: an answer is "not chosen" when it keeps more than `non_selection_factor` (2.5) times the target or maximum, or when its distinct ranks follow video order over `rank_tail_min` (6) parts while the total is over the asked amount plus the band. Tied ranks are not a judgement and never count.
- One-pass, reduce and map excerpts re-ask once with "choose about N s (M min) ... rank only the parts you keep". If trimming is still needed, `spread_select` splits the video into windows of half `max_skip_s` (600) and trims inside each window by rank, so no stretch the trim removes exceeds `max_skip_s` (a gap the model itself left stays). Used by `select_for_target` and `trim_to_cap` for non-selection answers only; normal answers trim as before.
- Tests: `tests/test_cuts_rank_trim.py` (a recorded answer shaped like the half cut, no real model; detection, spread, the re-ask once, a normal answer asked once).
## 2026-11-27 (UTB-319, review r2 fixes for UTB-295)

- Worker safety on secret rotation: `_bind_user` in `src/utubot/captions/jobs.py` now runs inside `run_one`'s `try` (with
  `provider_token` initialised to `None`) and no longer raises when a stored own-upstream key fails its MAC. A rotated/wrong
  `security.provider_secret_env` falls back to the server default upstream so the claimed job still runs and is still charged to
  that user's budget, instead of killing the worker task, skipping `_fail`/retry, leaking the class context var and suppressing the
  STARTED event. `authenticated()` in `src/utubot/app.py` handles the same decrypt failure the same way (no more `500` on every
  authenticated request). Covered by `tests/test_userproviders.py`.
- `GET /v1/users` now returns `usage_window` (`{cost, calls}`) via the new `PerUserUsage.for_user_window` used by `describe_user`,
  so both user routes match `ai/CONTRACT.md` (only the admin route returned it before). The admin window (`for_admin` /
  `for_user_window`) is exactly `window_days` calendar days (today included) instead of `window_days + 1`.
- Tests: the two rotation paths (a claimed job falling back to the server default, and an authenticated request not `500`), the
  `usage_window` field on `describe_user`, and the exact `window_days` boundary; `tests/test_webui.py` expected dict updated. Full
  suite green (1617 passed).

## 2026-11-27 (UTB-295, follow-up to #247)

- Per-user overrides: each user in `users.toml` may set `user_budget_usd` / `user_requests_per_min` (leave `null` for the server value).
  A user's own value overrides the `[usage]` global for just them, so an owner keeps the global key and issues a user a lower cap. The
  per-user daily budget and request cap are read per caller. Background jobs claimed by the worker now run with their owner bound, so the
  model calls they make are charged to that user's daily budget and run on their own upstream, not the server default.
- Encryption at rest: a user's own provider key is kept in the secret store (`src/utubot/secretstore.py`), keyed by `security.secrets_key_env`
  (default `UTUBOT_SECRETS_KEY`), AES-256-GCM with the user and the key name as associated data. Without a master key set the key stays plain
  (the 0600 database file is the only protection) and old plain values stay readable; `PUT /v1/me/provider` is the route that stores one.
- Admin page: `GET /v1/users` and `GET /v1/admin/users` now include per-user `usage_window` (`{cost, calls}`) over the last `[usage]
  window_days` days, in addition to today's `usage`.
- Own-provider base url: a non-admin's `PUT /v1/me/provider` base url must not point at a private, loopback or otherwise internal address
  (SSRF) or it is refused with `400`; admins are exempt and may point at a LAN upstream (`src/utubot/urlguard.py`).
- Tests: `tests/test_userproviders.py`
  (per-user override resolution and route-level cap, admin window usage, SSRF guard for non-admins with admin exemption, a claimed job
  running with its user and own upstream bound); the secret store's at-rest encryption of the provider key is covered by `tests/test_secrets.py`.
- Contract/docs: `ai/CONTRACT.md` (per-user overrides, at-rest encryption, admin `usage_window`, SSRF refusal), `docs/server.md` (`[usage]`
  per-user overrides, a *Per-user upstream* section with the SSRF and at-rest notes, `[security]` `secrets_key_env`) and
  `config.example.toml` (`secrets_key_env`, per-user override fields) document the feature.

## 2026-11-29 (speech: long WAV recordings are cut and joined, #379 part 1)

- `[speech] long_record_s` (120) is announced as `speech_long_s` in `GET /v1/me` for the TV's describe-a-cut recording. `SpeechService.transcribe` splits a 16-bit PCM WAV longer than `[speech] chunk_s` (45) at the quietest 100 ms window in the last 5 s of each piece, transcribes the pieces one after the other and joins the text with spaces; other formats go through whole as before. `max_upload_bytes` default 8 MiB.
- Tests in `tests/test_speech.py`; `docs/server.md`, `ai/CONTRACT.md`, `config.example.toml` updated.
## 2026-11-29 (own cuts: one entry per described cut, rename, build several, #379 part 2)

- `GET /v1/own-cuts[?video_id=]`: without a video, one entry per description with its newest request; with a video, `cuts` (tried on it, with the state there) and `elsewhere` (descriptions of other titles that can be used on it). Entries carry name, prompt, state, request id, kept seconds, part count and the cut. `PUT /v1/own-cuts/{key}` renames (empty returns to the name from the first five words, table `cut_names`). `POST /v1/videos/{id}/own-cuts` `{keys}` queues several descriptions on a video; each keeps its own request, an identical active one is returned as it is, a refusal (queue cap) is reported per key.
- Key = SHA-1 of the lower-cased, whitespace-normalised description (12 hex).
- Tests in `tests/test_own_cuts.py`.

## 2026-11-29 (film id: one key spelling, legacy ids, the refusal names the expected id, #378)

- Cause: `film_source` stripped the release key before hashing, the TV did not (and the Java and Python spellings of whitespace, Unicode form and broken surrogates differ), so a decorated add-on title gave two ids and `check_film_meta` answered 400.
- `films.normalize_release_key` (NFC, runs of an explicit whitespace set to one space, trim, lone surrogate to U+FFFD) is now the key every film id and stored `release_key` uses; the TV does the same. Shared vectors: `ai/film_id_vectors.json` (`tests/test_film_id_vectors.py`; `UtubotFilmIdVectorsTest` on the TV).
- `check_film_meta` accepts the canonical id and the ids older builds derived (`legacy_film_video_ids`: key stripped, key raw), and returns the id to use: a release whose facts are stored under an old id keeps it, so its cuts stay reachable (lookup by source key + release key through the stored facts). A refused id answers `... (got X, expected Y)`.
- Known gap: `PUT /v1/videos/{id}/cut-choice` has no film facts, so for a release stored under an old id whose key has inner odd whitespace the choice is saved under the canonical id.

## 2026-12-02 (watch along: pieces reload, focus, coverage review, UTB-743)

- Session reloads the timed lines while they came from the stored pieces or the video's transcript job is active (`_reload_due`, `jobs.transcript_active`); the reload stops once the full row is read. `Deps.jobs_active` is wired by `WatchAlongService`.
- `_resolve` sets the job's `focus_s` to the playhead after the resolver ensures the job, so a viewer resuming at 40:00 is served from there.
- Coverage gates the hearing (`hear()`): a playhead inside a covered piece is heard even when its last line ends earlier.
- Test fixes: `play()` keeps the duration set by `tv()`; the caption check of the transcript job is a second YouTube request by design (recheck), so the tests expect two calls.
- Tests: `tests/test_wa_transcript.py` (later piece reload, focus on resolve, seek through the TV), `tests/test_wa_hearing.py` (coverage gate), `tests/test_transcript_parts.py` (`set_focus`).
## 2026-12-03 (UTB-760: phone prompt timeout (off by default) and the spoken-answer level)

- Phone only: the prompt timeout (`prompt_timeout_s`, 0 to 300, 0 = off and the default) is back in the explicit recorder: a tap-started recording ends as if tapped at the timeout, a wake-started one as a draft. The cap `max_record_s` still wins when smaller. The green timer shows `mm:ss / mm:ss` while a timeout is on.
- Migration: a stored 15 (the old default) reads as not set until the setting is saved once, so existing installs get off; any other stored value is kept.
- "Read answers aloud" is now the level selector `spoken_detail` (off, short, medium, full; default medium), migrated from `read_aloud`. The page sends it with every research request and speaks by it; the phone's text-to-speech fallback obeys off.
- Assumption: the timeout setting was removed by UTB-740 (replaced by `max_record_s`); it is reintroduced under its old key `prompt_timeout_s`.
- Backend: no change. The server ignores `spoken_detail` until UTB-761 reads it.
- Tests: `PromptTimeoutTest`, new cases in `PromptRecorderTest` and `VoiceLoopTest`, and `tests/js/phone.test.mjs` (level values, request body, bridge). `ai/CONTRACT.md` has the addendum.

## 2026-12-05 (UTB-796: watch progress travels with the Stremio library, both ways)

- `stremio_sync.py` now syncs the resume position of `film_progress` with Stremio's Continue watching, next to the states. Pull: a newer Continue-watching position (`lastWatched` after the stored `updated_ms`, 5 s tolerance) is stored as device `Stremio`. Push: a newer row is written into `state.timeOffset`, `duration`, `video_id`, `lastWatched`, and a watched row (>= 0.9 duration) also counts as watched and zeroes the offset.
- A TV or web PUT of progress schedules one Stremio push per user at most every 60 s (`Services.stremio_progress_push`), only with the switch on; errors go to `film_prefs.last_json`, never to the PUT.
- Tests in `tests/test_stremio_progress.py`; contract in `ai/CONTRACT.md` (the films progress entry).

## 2026-12-05 (UTB-809: Stremio half fixes on PR 527, replaces 527)

- The state wins over an older position: a watched state changed after the row's `updated_ms` (`changed_ms`) is not re-marked and its offset and lastWatched are not overwritten (`StremioStateSync._state_wins`). Both cases (marked after a stop, un-marked after a finish) are tested.
- A pending progress push checks the switch again when its timer fires; a switch turned off meanwhile writes nothing.
- `reconcile` re-reads the server's rows after the state pulls (UTB-813): a state Stremio changes in the same sync is seen by the position check, so an un-mark is not re-pushed as `timesWatched=1` and a stop is not written over a watched episode. A pending state push re-checks the switch when its timer fires too.
- Tests: `test_a_film_unmarked_in_stremio_during_the_sync_is_not_re_marked`, `test_an_episode_marked_watched_in_stremio_during_the_sync_keeps_its_offset`, `test_a_state_push_waiting_for_the_timer_is_dropped_when_the_switch_goes_off`.
- An undecryptable Stremio key (`SecretsUnavailable`) is logged in `kick_progress`; the PUT still answers 200 with the rows stored.
- Tests: `TestStateWinsOverPosition`, `test_a_push_waiting_for_the_timer_is_dropped_when_the_switch_goes_off`, `test_an_undecryptable_stremio_key_does_not_fail_the_put` in `tests/test_stremio_progress.py`.

## 2026-12-05 (UTB-800: watch progress server half, review fixes on PR 525)

- Batch atomic: `FilmProgress.put_many` checks every item, then writes the batch in one `Database.transaction()` (one commit, rollback on any error). A failure partway stores nothing and the seq does not move.
- Bad input is a 400 naming the id: `duration_ms` at most 100 hours, text that cannot be encoded as UTF-8 (`name`, `device`, `id`), a `poster` that does not parse. Before, these raised OverflowError, UnicodeEncodeError or ValueError.
- Removal dated `max(server clock, stored updated_ms)`: a replay of a fast-clock write after a removal is ignored; a newer write brings the title back.
- Tests: `TestAtomicBatch`, `TestBadItemsAreRefused`, `TestRemovalDate`, and `test_the_api_answers_400_for_each_bad_item_and_stores_nothing` in `tests/test_film_progress.py`.

## 2026-12-05 (UTB-843: progress conflicts part B, the Stremio pull rule)

- Table `film_progress_stremio_base` (the base of each playable id: Stremio's `lastWatched` and offset and the server row's `updated_ms` at the end of the last successful sync). Written by `StremioStateSync.reconcile`; a Stremio error restores the previous base.
- `_pull_progress` uses `film_progress.classify_write` (the same rule as the TV and web PUT) with the base as `base_updated_ms`: `ask` parks the Stremio position, `furthest` stores the larger one and the push sends it to Stremio, `newest` keeps the old rule. No base is the old rule. A title with an open conflict is not re-parked by a later sync.
- A resolve moves the base to the resolved state, so the next sync pushes the choice to Stremio instead of parking it again.
- Tests: `tests/test_stremio_progress_conflicts.py` (base equals both sides, no base, sequential, both changed in each mode, small gap / short position, resolve then sync, a Stremio error keeps the base, per-user isolation). Contract: `ai/CONTRACT.md`, "Films progress conflicts", Stremio pull paragraph.
- Assumption: a furthest-mode winner that is the stored row is pushed to Stremio even though the row is dated now (the row is newer than Stremio's `lastWatched` by design), and a push that would write Stremio's own position back is skipped.

## 2026-12-05 (UTB-879: a resolve during a failed Stremio push survives the restore)

- Reviewer defect on PR 551: `sync()` read the base before the Stremio fetch, so a resolve during the fetch was undone by `restore` after a failing put (the base went back to the pre-resolve row and the same conflict was parked again).
- `StremioBase.save` skips a row whose `seen_ms` is newer than the sync's start and returns the rows it wrote; `reconcile` reports them through `wrote`; `restore(user, saved, written_ms, wrote)` puts back only rows that are still the sync's own write (`seen_ms` and content), keeps every other row as it stands.
- Tests: `TestRestore` in `tests/test_stremio_progress_conflicts.py` goes through `sync()` (the resolve hooks the fake Stremio's fetch, `datastorePut` returns 500, the conflict is not parked again); a failed push restores the base it had. The direct `restore` test was replaced.
## 2026-12-05 (UTB-845: TV progress conflicts, the schema list)

- Server code unchanged. `films_progress_conflict` is listed device-only in `tests/test_settings_schema.py` (the rule has its own route, `/v1/films/prefs/progress`); the TV keeps the same classification in `UtubotSettingsSchemaTest`.
- Contract: the TV half is in `ai/CONTRACT.md` ("Films progress conflicts", TV half).

## 2026-12-05 (UTB-865: progress conflicts on the TV, fixes on PR 550)

- Server code unchanged. The three TV defects are fixed in the app: resume from the furthest of the local entry and both parked sides; a passed conflict is resolved `furthest` on the server; the dialog gate checks the player and the foreground in `showNext`; a refused batch keeps its base.
- Tests: the probes in `UtubotFilmPlayTest`, `UtubotFilmProgressSyncTest` (refused base, passed conflict, resolve round), `UtubotProgressClientTest` (rule GET and PUT), `UtubotProgressConflictsTest` (dialog gate, snooze).
- Contract: `ai/CONTRACT.md` ("Films progress conflicts", TV half, UTB-865 lines).


## 2026-12-23 (UTB-1395: serve the extension's update file and signed package)

- Two public routes next to the `/app` ones, reading `<app_dir>/ext/`: `GET /ext/updates.json` (the Firefox update manifest, `application/json`, `Cache-Control: no-cache`, else 404 `{"error":"no update published"}`) and `GET /ext/<filename>` (`application/x-xpinstall`, only `^u-tubot-[0-9]+\.[0-9]+\.[0-9]+\.xpi$` and only when the file exists). No listing, no upload, nothing outside that directory; both are rate limited like `/app/update.json` and set no cookie. The e07 release script writes the files.
- Tests: `tests/test_ext_updates.py`; `tests/test_webui.py`'s PUBLIC set lists both routes. Contract: `ai/CONTRACT.md` ("Extension updates" + a Clients line). Docs: `docs/server.md` ("Extension updates").
- Assumption: the ext directory is `app_dir/ext` (next to `update.json` and the APKs), as the checkpoint text says.

## 2026-12-24 (UTB-739-1: the spoken stop phrase at the end of a transcript)

- `src/utubot/stopphrase.py`: `strip_stop_phrase(text, phrases)` removes a stop phrase from the last words of a transcript and says whether one was found. Words are matched like `intentgate.words_of` (lower case, `[^\W_]+(?:'[^\W_]+)*`, `İ` folded); the name word (the phrase's last word, 5 letters or more) tolerates a Levenshtein distance of 2, so `jarvus` and `jervis` end a capture and `jar` does not. The longest phrase wins, a phrase anywhere else is left alone, the rest of the text keeps its spelling and punctuation, trailing spaces and commas are trimmed. No dependency, no new acoustic model.
- `[speech] stop_phrases` (config + `config.example.toml`), default `["send it jarvis", "goodbye jarvis"]`; `thanks jarvis` is opt-in (Whisper invents `thank you` on silence). Nothing calls the function yet: the `/v1/me/listen` streaming slice does. `/v1/speech` is unchanged.
- Tests: `tests/test_stopphrase.py` (tail match, punctuation and capitals, close and far name words, mid-text phrase kept, longer phrase wins, empty inputs, only-the-phrase, Turkish `İ`). Docs: `docs/server.md` ("Voice prompts").

## 2026-12-24 (UTB-869-1: the persona knows its name, trait words in five steps)

- `src/utubot/watchalong/prompts.py`: `TRAIT_WORDS` has five words per trait (lowest to highest) and `_level` picks the word with `TRAIT_STEP = 20` (`value // TRAIT_STEP`, last word from 80 up), so the slider has five results instead of three. `render_traits` keeps its shape.
- `src/utubot/watchalong/session.py`: `system_text` starts with `Your name is <name>.`, so a persona made in the form knows what it is called; a name edit reaches the prompt at the next tick, like every other field.
- Tests: `tests/test_wa_personas.py` (`test_traits_become_words_in_the_prompt_by_code` on the new words, `test_trait_words_have_five_steps`, `test_the_system_text_names_the_persona`). Contract: `ai/CONTRACT.md` ("Watch along", persona lines).
- Assumption: the name line goes before `system_prompt` and is not repeated when the prompt already names the persona.

## 2026-12-24 (UTB-1567: a missing optional part is shown, never skipped in silence)

- `src/utubot/optional_parts.py`: one table of the optional parts (`research` = lingua + trafilatura, `watched` = PIL, `asr` = faster_whisper). Each row names the modules probed with `importlib.util.find_spec` (never an import, so `/v1/health` stays fast), the plain words of what does not work without it, and `used_by_config` (research: research mode on or a phone-research search endpoint set; watched: watch along or a picture feature on; asr: an engine of the captions chain is the local one). `missing(cfg)` returns the rows that are missing, `used_and_missing(cfg)` the ones the config uses, `health_rows(cfg)` the `/v1/health` field.
- `GET /v1/health` adds `optional_missing`: every missing part as `{"part","used","effect"}`; `ok`, `version`, `commit` and `cache_schema` are unchanged. The admin page shows a "Missing parts" card with each line's effect and install line (`uv sync --extra <part>`); nothing is shown when no part is missing.
- `scripts/train/deploy_check.py`: the backend check reads `optional_missing` and answers `red` naming the parts when one with `used: true` is missing; `used: false` and an answer without the field (an older server) stay as the commit says.
- Tests: `tests/test_optional_parts.py` (the table with a fake find_spec: present, missing, used, unused per part; health rows shape), `tests/test_app.py` (the health answer shape and rows), `tests/js/admin.test.mjs` (the card and the page wiring), `scripts/train/tests/test_deploy_check.py` (red, ok unused, ok no field). Contract: `ai/CONTRACT.md` (`GET /v1/health`).
- Assumption: "research is on" for `used_by_config` means research mode enabled or a phone-research `search_url` set (the phone research feature has no separate switch); a missing part the config does not use is still listed in `optional_missing` with `used: false`, so the admin page shows it and the deploy check stays ok.
- Review r1: the three classes of `tests/test_optional_parts.py` now follow pytest's `Test*` pattern (`TestProbe`, `TestUsed`, `TestHealthRows`); the `…Tests` suffix matched no class pattern, so the file collected zero tests and the table shipped without coverage.

## 2026-12-24 (UTB-1078-3: a cancelled question is no part of the thread)

- `src/utubot/research.py`: `_followed_task` adds `AND status<>?` with `CANCELLED`, so a cancelled question is never the parent of the next vague question; `conversation`, `known_words` and `thread_about_screen` select `status`, move the parent read up and skip a cancelled turn (its own parent still counts); a missing parent row still ends the walk, a cancelled one contributes nothing.
- Tests: `tests/test_research_scene.py` (`test_a_cancelled_question_is_neither_a_parent_nor_known_words`, `test_a_cancelled_turn_in_the_middle_of_a_thread_is_skipped`).
- Review r1 F1: `ai/CONTRACT.md` now says it — "Vague follow-ups" (a cancelled question is no parent) and the cancel addendum (a cancelled turn is skipped by `conversation`, `known_words` and `thread_about_screen`; its own parent still counts). No wire change, no client row moves.

## 2026-12-24 (UTB-1718: the Settings page says why it is closed after a TV or phone link sign-in)

- `src/utubot/web/ui/js/pages/settings.js`: `render` wraps its first `loadAll()` in try/catch; an `ApiError` with status 403 (`FORBIDDEN_STATUS`, the answer UTB-424-1's server gives to a link-made session on `/v1/me/settings/status`) mounts one card, "Settings" plus the exported `SIGN_IN_LINK_REFUSED_TEXT`, and returns no stop function (no poll). Every other error is re-thrown, so a lost connection or a 500 still shows `main.js`'s failure card with "Try again". The Filters link opens this page when settings sync is on (`main.js`), so it gets the message too; Models, Prompts, Devices and the job pages call no browser-only route.
- Tests: `tests/js/settings.test.mjs` — a 403 status shows the sentence with no "forbidden" and no "Try again" and starts no poll; a 500 still rejects as an `ApiError`; a normal session draws its groups. No server or contract change; parity: the TV and phone apps do not draw this page, the Firefox extension's options page links to the same web admin.

## 2026-12-25 (UTB-2220: an answer's frame link shows the picture it was asked about)

- `src/utubot/db.py`: `screen_asks` gains `frame BLOB` (`SCREEN_ASK_COLUMNS`, added by `_migrate`; the `CREATE TABLE` names it too, so a new database matches an old one).
- `src/utubot/screens.py`: `ScreenAsks` takes the service's `ScreenFrames` as `frames`. `run_one` grabs the picture of the ask's own screen at its exact position and stores it with the ask (`_store_frame`) before the answer is made, so `frame_url` is the ask's own route (`ASK_FRAME_ROUTE`, `/v1/me/screen/asks/{id}/frame`) and the `[Frame]` line of the answer is added only when a picture was stored; no picture (`FrameUnavailable`, `YoutubeError`, no grabber, nothing on the screen) means no link and no line, and the answer still arrives. New route `GET /v1/me/screen/asks/{ask_id}/frame` serves the stored bytes as `image/jpeg` (`Cache-Control: private, max-age=86400`), 404 `no frame` for an ask that is not the user's or has none; it selects only `frame`. `ask_view` never carries the blob and the two ask routes read only `ASK_VIEW_COLUMNS` (as the research routes do, so a list of asks drags no JPEG), `requeue_stale` clears `frame` with the answer, and `GET /v1/me/screen/frame` is unchanged (the live frame of a device's latest state); `FRAME_ROUTE`, the constant that built the old live link, had no other user and is gone.
- `src/utubot/app.py`: `ScreenAsks(...)` is built with `frames=svc.screen_frames`.
- Tests: `tests/test_screens.py` — `test_a_finished_ask_keeps_its_own_frame` (the TV moves to another title, the old answer still serves its own JPEG), `test_an_ask_without_a_grabbable_frame_has_no_frame_link`, `test_another_users_ask_frame_is_404`; the live-frame assertion of `test_an_ask_about_a_video_goes_queued_then_done` now reads the ask route and the stored bytes. An old database (the table without `frame`) opens and takes a write: checked with a hand-built `screen_asks` before the column existed.
- Contract: `ai/CONTRACT.md` ("Screen state, frame and asks (addendum, 2026-12-01, issue 425 part A)" and the phone line under "Clients").
- Assumption: the stored picture is taken with `exact=True` (the ask's own position, as a research question takes it), not rounded to the 5 s bucket of the live frame.

## 2026-12-25 (UTB-2434: a user's own upstream is checked for reachability before it is stored)

- `src/utubot/userproviders.py`: `validate` splits out of `set` (base url normalization only), so a route can normalize before it probes. `set` calls it, the stored shape is unchanged.
- `src/utubot/llm.py`: `list_upstream_models(up, timeout_s)` lists a user's own upstream's models (`GET <base_url>/models`, bearer key when one is set), mirroring `list_models`: same status floor (`HTTP_ERROR_FLOOR`), same body parsing, same error wording, and no URL or key in a message (`type(exc).__name__`, the status code or "unreadable model list"). A 3xx has no JSON body, so it fails closed as unreadable.
- `src/utubot/app.py`: `PUT /v1/me/provider` runs SSRF guard (`assert_not_private`, non-admin) -> `validate` -> probe -> `set`, with `svc.cfg.models.timeout_s` (default 10 s). A failed probe raises `LLMError` and the route answers `400 {"error":"the upstream is unreachable: <detail>"}` without storing, so nothing is written and a previously stored upstream survives a failed replacement.
- Tests (`tests/test_userproviders.py`): `test_a_reachable_upstream_is_stored` (bearer header seen by the mock), `test_an_unreachable_upstream_is_refused` (503), `test_a_rejected_key_is_refused` (401), `test_an_unreadable_model_list_is_refused`, `test_a_failure_does_not_leak_the_key_or_address` (response body and `caplog`), `test_a_private_address_is_refused_before_any_network_call` (non-admin, request count unchanged), `test_a_replaced_upstream_is_checked_again`. `tests/mock_openai.py` serves `models_body` (raw body for the unreadable case) at its `/v1/models` route, which is why the own-upstream tests base on `.../v1`.
- Docs: `ai/CONTRACT.md` (`/v1/me/provider` bullet) and `docs/server.md` ("Per-user upstream") now state the reachability refusal — a `400` for an unreachable upstream, an error status or an unreadable model list, nothing stored, and the detail names no address or key. Review r1 (UTB-2460) asked for exactly these two bullets plus this entry.
- Assumption: an unreachable upstream is refused rather than stored and retried on the first call, because the endpoint's promise is that the stored upstream serves the caller's next calls; the two-client rule does not bite (no TV or extension client touches `me/provider`).

## 2026-12-28 (UTB-2809: the phone page stops its long-poll when it is hidden)

- `src/utubot/web/ui/js/phone/visibility.js` (new): `watchVisibility(doc, { onHidden, onVisible })` listens for `visibilitychange` and calls the matching callback only on a real change of `doc.hidden` (initial state = `doc.hidden`, so a page that starts hidden reports nothing until it flips); returns a function that removes the listener.
- `src/utubot/web/ui/js/phone/main.js`: `start()` wires `watchVisibility(document, …)` next to `trackTextFocus(document)` — `onHidden` bumps `app.loop`, which ends the running screen loop when its pending `/v1/me/screen` call returns (the existing contract of `startScreenLoop`); `onVisible` restarts it with `startScreenLoop()` while signed in. The research watch and the watch-along timers are untouched in this slice; no server change.
- Tests: `tests/js/phone-visibility.test.mjs` — hidden then visible calls each callback once; repeated events with the same value call nothing twice; a page that starts hidden stays quiet until it flips; the returned function removes the listener (fake doc, no DOM stub).
- Note: the Android WebView only reports `hidden` when the shell pauses it (UTB-984-3 does that while asleep); until then this has an effect in browsers and in a shell that hides the page.
## 2026-12-25 (UTB-2599: a voice text that repeats the show's own subtitles is held)

- `src/utubot/intentgate.py`: `subtitle_words(state, cfg)` is the words of the `film.subtitles_near` lines whose `t_s` is within `tv_audio_window_s` of `position_s` (the screen kind is not read: a film carries its lines on `film`, a video on `player`; a malformed line is left out as `research._subtitles_near` does). `tv_audio_overlap(text, reference)` is the share of the text's body words that appear in the reference in order (a subsequence match: one cursor, advanced on each hit), 0.0 when either list is empty. `heard_from_subtitles` is true at `min_words` words and that share or more. `held_by_gate` runs it after the source and `force` checks and before the judge, and holds with `tv_audio_suspect`, recorded like every other verdict (no task, no speech, no model call).
- `[intent] tv_audio_window_s` (90) and `tv_audio_overlap` (0.6) in `src/utubot/config.py` and `config.example.toml`.
- Tests: `tests/test_intent.py` — `test_tv_audio_overlap_is_the_share_of_the_words_heard_in_order` (1.0 for the same words, 0.0 without a reference, about 0.5 for half, order matters), `test_subtitle_words_reads_the_lines_near_the_position_and_not_the_screen` (outside the window and the edge of it, no `position_s`, a video state, a line without a time), `test_heard_from_subtitles_is_true_for_a_line_of_the_show_and_false_for_a_question`, and the route tests `test_a_voice_text_that_repeats_the_shows_own_subtitles_is_held` (a `film` state on a paired TV, held, counted, no judge call), `test_a_text_of_the_shows_subtitles_goes_through_with_force` and `test_a_real_question_about_the_same_film_is_not_held`.
- Docs: `ai/CONTRACT.md` ("Intent gate") and `docs/server.md` ("Intent gate", the rule and the `[intent]` key list).
- Assumption: the slice's test note "states that are not `player`" means a state that carries no `film.subtitles_near` (the `player` fixture), not a screen check: change item 2 says the screen is not tested, and the route test stages a `film` screen.

## 2026-12-28 (UTB-2848: review r1 — the subtitle hold no longer catches a real question)

- Review r0 of UTB-2599 asked for four fixes; all four are in.
- HIGH — `held_by_gate` ran the subtitle rule before `rules()` and the judge, so at `tv_audio_overlap` (0.6) it held ordinary short questions while a film with a subtitle track played: `who is that?` scores 1.00 against the 30-line reference the TV sends, and `rules()` clears it as `question-start`. The rule now runs only for a text `rules()` does not decide (`rules(text, conf) is None`, the review's first option), so a text the rules clear is never subtitle-held and one the rules hold never reaches it; the judge and its `_holds` guard are unchanged.
- LOW — the rule no longer shares `tv_audio_suspect` with the `tv_audio_max_chars` rule: a new reason code `tv_audio_subtitles` (`R_TV_AUDIO_SUBTITLES`), so `intent_verdicts`, `GET /v1/admin/status` and the held log line tell the two apart. Listed in `ai/CONTRACT.md` ("Intent gate": the reason list and the page mapping) and mapped in the page's `IGNORED_REASON` (`src/utubot/web/ui/js/phone/logic.js`) to the same "sounded like the show".
- LOW — the `subtitle_words` docstring no longer claims a video carries its lines on `player`: the TV reports `subtitles_near` only inside a film's state and never for a YouTube video (`common/.../UtubotScreenState.java`, `ai/CONTRACT.md` "Film subtitle lines"), so any state that carries the lines is the show's own words. The screen kind is still not read.
- LOW — the `tv_audio_window_s` comment (`src/utubot/config.py`, `config.example.toml`) no longer suggests a filter that never bites: the TV sends lines only in `[position_s - 20, position_s + 5]`, so the 90 s window only bounds a state from another client. The value is unchanged (the wider window is the safe side).
- Tests: `tests/test_intent.py` — `test_a_short_question_is_not_held_over_a_tv_sized_reference` (a 30-line, 192-word `BIG_FILM_STATE`: the review's five questions each score at least `tv_audio_overlap` against it and each is cleared by `rules()`, and `who is that?` goes through with no judge call) and `test_a_line_of_the_show_is_still_held_over_a_tv_sized_reference` (`BIG_SHOW_LINE`, undecided by `rules()`, is held with `tv_audio_subtitles`); the held route test now expects `tv_audio_subtitles`. `tests/js/ignored.test.mjs` maps the new code.
- Docs: `ai/CONTRACT.md` ("Intent gate") and `docs/server.md` ("Intent gate") state the rule's place after the rules and the new code.
- Checks: `uv run pytest -q` (4735 passed), `uv run ruff check`, `uv run ruff format --check`, `node --test tests/js/*.test.mjs` (334 passed), `sh scripts/check.sh --base origin/main` (`check: pass`). One earlier full-suite run failed `tests/test_status_version.py::test_status_version_matches_health` once; it passed on re-run and in isolation, and origin/main's full suite in the same environment passed (4922) — a load flake in the build version (`/v1/health` reads a per-app `buildinfo.detect()`, `/v1/status` the process-cached `running_version()`), files this change does not touch.

## 2026-12-29 (UTB-3093: review r1 of the Services page — a malformed url, IPv6, two missing dependencies, a body cap, two pins)

- Review r0 of PR #1078 asked for changes; all five findings are in.
- MAJOR (finding 1) — `host_of` (`src/utubot/services.py`) now guards `urlsplit`, `hostname` and `port` together: a malformed address (an unmatched `[`) names no host (`""`), so `targets()` skips it and `snapshot()` never raises before the first probe. One typo in one `base_url` no longer answers 500 for the whole route and stops the cache refreshing.
- (finding 2) — `host_of` brackets an IPv6 host (`[::1]:8000`, display and probe alike) and `origin_of` builds the origin from the bracketed form, so `httpx` accepts the probe url and the row's host can be copied into curl.
- (finding 3) — `targets()` gained `films:ratings` (`[films.ratings] url`), `films:stremio` (`[films.stremio] datastore_url`, one row for the endpoints) and `app:forge` (`[app] forgejo_url`, only when set), so the route lists the dependencies the docs name. `[setup] prompt_set_urls` stays out: the server never fetches it (clients read it from `/setup.json`).
- (finding 4) — a probe streams (`client.stream`) and reads at most `[services] max_bytes` (8192, new in `ServicesConfig`/`config.example.toml`) of the answer body, then drops it: only the status counts, like the capped fetches elsewhere (`film_ratings`, `prompts`).
- (finding 5) — two tests pin the documented outcomes: a handler that raises gives one `error` row with no exception text in the snapshot, and a url naming a host but no scheme (`//host/v1`) is one `error` row, never an exception.
- Tests: `tests/test_services.py` — the default-targets set now includes `films:ratings`/`films:stremio` and excludes `app:forge` (empty default); new `test_a_malformed_url_never_breaks_the_snapshot`, `test_an_ipv6_dependency_keeps_its_brackets_and_is_probed`, `test_a_probe_body_is_read_only_up_to_the_cap` (a 1 MiB body, read ≤ `max_bytes`), `test_an_error_detail_never_shows_the_exception_text`, `test_a_url_that_names_a_host_but_no_scheme_is_one_error_row`.
- Docs: `ai/CONTRACT.md` (the `/v1/admin/services` bullet: the new rows, the bracketed IPv6 host, the body cap) and `docs/server.md` (the `[services]` paragraph: the new rows and `max_bytes`).

## 2026-12-29 (UTB-3357: the voice recogniser is primed with the TV screen when no client context is sent)

- `src/utubot/research.py`: `ResearchService.asr_context(user, device=None)` reads the user's latest screen (`ScreenState.latest`), keeps it only through `_fresh_screen` (within `research.screen_max_age_s`, app in front), and builds the prompt from `screen_names` (title, episode tag) plus `_cast_of` cut to `research.scene_cast_max`; an absent, stale, `away` or malformed screen answers `""`. Review r1: the cast line is appended only when non-empty, so `scene_cast_max = 0` leaves the cast out without a trailing `.`.
- `src/utubot/app.py`: `POST /v1/speech` uses the client `context` when non-blank, else `svc.research.asr_context(user.name)`; any failure building the context is caught and logged without the prompt text, and the recording is still transcribed with no prompt.
- Tests: `tests/test_asr_context.py` — fresh SG-1 screen yields title, episode tag and cast; client context wins; stale screen, no TV and corrupted screen yield no prompt and still transcribe; the prompt carries no position or synopsis spoiler; `scene_cast_max = 0` leaves the cast out cleanly. `uv run pytest -q tests/test_asr_context.py tests/test_speech.py tests/test_research_scene.py` (59 passed), `uv run ruff check`, `uv run ruff format --check`.
- Contract: `ai/CONTRACT.md` (`POST /v1/speech` bullet: a blank or missing client context sends no client prompt and the server builds the prompt from the TV's latest fresh screen).
- Assumption: server-only feature (the phone page sends no context; the extension has no voice recording), so parity is n/a.

## 2026-12-30 (UTB-3528: PR 1010's Turkish and Dutch voice leftovers are already on main)

- Why: rebase r0 of PR 1010 (`conduktor run 5432: leftovers`) conflicted in `src/utubot/voice_commands.py`, `tests/test_voice_command_grammar_languages.py` and `ai/CONTRACT.md` because main already carries the same Turkish and Dutch grammar work from UTB-2803 (PR 1042) and its extension UTB-2865 (PR 1049).
- Resolved: all three conflicts keep main's side — `normalise(text, language)` with "İ"→"i" and "I"→"ı" for `tr` (English and Dutch keep the plain casefold), the expanded language tests with the owner's phrases and capitals, and the contract's explanation of both Turkish i's. The one PR assertion main lacked, `İstanbul aç` → `open_title {"title": "istanbul"}`, is ported into `test_a_turkish_capital_i_stays_one_word`.
- Checks: `uv run pytest -q` (5391 passed), `uv run ruff check`, `uv run ruff format --check`; `sh scripts/check.sh --base origin/main` after the rebase.
- Note: no push here; the pipeline pushes the rebased branch with `--force-with-lease`.
## 2026-12-29 (UTB-1099-6: the quick, interactive model calls run under their own named routes)

- `src/utubot/llm_routes.py`: the route-name constants `ROUTE_INTENT`, `ROUTE_PRESET`, `ROUTE_QUESTION`, `ROUTE_SCREEN_QUESTION`, `ROUTE_RESOLVE`, `ROUTE_SCENE`, `ROUTE_PLAN`, `ROUTE_QUICK_WRITE` and `ROUTE_NAMES`.
- `src/utubot/intentgate.py`, `playback/resolver.py`, `content.py`, `screens.py`, `research.py`: each call site passes `cfg.llm.route_task(ROUTE_X, task)` and keeps its `feature=` and `model=` arguments. The resolver routes once at the top of `_ask`, so the repair round uses the same route; the glance branch of `content.py` is `preset` and its summary branch stays unrouted (slice 7); the research writer routes `quick_write` only when `quick`, and the accurate path stays unrouted (slice 8). Prompts, parsing and `model=` precedence are unchanged.
- `config.example.toml`: a commented placeholder `[llm.providers.fast_cloud]`, a commented `cloud_aliases = ["fast_cloud:fast"]`, and eight commented `[llm.tasks.<name>]` example tables: `intent`, `preset`, `question` and `plan` on the fast cloud alias (`cloud_ok`, interactive, with `heavy` fallback); `screen_question`, `resolve`, `scene` and `quick_write` on the local `heavy` alias (`personal = true`, interactive). The numbers are examples the owner changes in his own `config.toml`.
- Tests (`tests/test_llm_route_sites.py`): every route name has an example table and every example table is a route name; each route constant is used by `route_task(` in the sources; the intent gate, both resolver rounds, the question, the glance, the screen question, the research resolve/scene/plan and the quick write pass their route while the accurate write stays unrouted; an oversized prompt raises `LLMError` and each site's existing handler still runs (intent clears with `judge-error`, the resolver gives up with `model_unavailable`, the research plan falls back to the question); with `cfg.llm.tasks == {}` every site passes the old fixed task unchanged.
- Parity: backend only; these calls serve the TV, the phone page and the Firefox extension through the same endpoints, so every client gets them. Not in this slice: the batch routes (slice 7), the heavy local routes (slice 8) and `changelog.py` polish (unrouted).
- Assumption: the example route values (aliases, timeouts, prompt limits and fallbacks) are examples the owner changes in his own `config.toml`.
## 2026-12-30 (UTB-3549: a series nobody watches no longer jumps to the front of Continue watching)

- Cause: a watched episode bit Stremio's item could not prove (`watched_episodes` only maps the anchor and season-1 bits) was pushed at every sync; `_apply_ops` set the series item's `lastWatched` to the sync clock, so the next pull stored the item's current short error clip as the newest progress row and put the series first.
- `src/utubot/stremio_sync.py`: `_apply_ops` compares the watched bits before and after `place_episode`; unchanged bits restore the field and push nothing (only applied ops count in `pushed`). Watched marks (film and episode) carry `changed_ms` and set `lastWatched` to it, kept later than the item's own newer `lastWatched` (never the sync clock). `decide` is unchanged; a bit that cannot be placed still counts as `skipped`.
- `src/utubot/film_continue.py`: `_row_started` returns false for a row whose duration is under `MIN_FINISH_DURATION_MS` (120 s), so a pulled error clip never anchors a Continue watching card (a title with no other anchor is hidden `below_floor`).
- `src/utubot/db.py`: one-time migration `film_progress_stremio_error_clips_v1` deletes progress rows with device `Stremio`, duration under two minutes and position under 30 s; additive database rule kept.
- Tests: `tests/test_stremio_sync.py` (watched bit pushed once then no push on two further syncs with `lastWatched` kept at the mark time; bit already in the item pushes nothing; existing newer `lastWatched` is kept), `tests/test_stremio_progress.py` (three syncs leave order and `lastWatched` unchanged; a real Stremio episode still moves the series first; migration removes only Stremio short-clip rows; existing watched-film test now expects the mark time), `tests/test_film_continue_routes.py` (Stremio short error clip makes no card).
- Docs: `ai/CONTRACT.md` (Stremio mapping and progress bullets, Continue watching bullet) and `docs/server.md` ("Continue watching").
- Checks: `cd ai-backend && uv run pytest -q tests/test_stremio_sync.py tests/test_stremio_progress.py tests/test_film_continue_routes.py` (72 passed), related film/stremio tests (222 passed), `uv run ruff check`, `uv run ruff format --check`.
- Assumption: "never later than the item's own newer value" means keeping the item's existing `lastWatched` when it is later than the mark's `changed_ms`, else using `changed_ms`; the short-clip guard applies to every live row under two minutes, not only device `Stremio`, which keeps the rule one pure function.
## 2026-12-30 (UTB-3437: the briefing document schema and validator, step G1)

- `src/utubot/briefing.py` (existing module): pydantic v2 models (`extra="forbid"`), text fields stripped and length-limited by named constants, markup refused with "must not contain HTML or markup"; page types discriminated by `type`; `Slot`; `problems(raw)` reports `path: message` (pydantic error location with the page type tag dropped, `(document)` for the root) and adds the cross-checks (mode page count, unique assets, slot asset ids in assets, video slot origin youtube, related video item youtube_id, sources page needs sources, generated slot credit starts with "Generated"); `check(raw)` returns a plain dict or raises `BriefingInvalid(problems)`. No store, route or TV code in this slice.
- Fixture `tests/fixtures/briefing/quick.json`: valid 5-page quick briefing about an invented subject, example.org URLs and a fake 11-character video id.
- Tests: `tests/test_briefing_schema.py` (fixture valid, each page type positive and negative, markup in text, title and source URLs refused, extra-field refusal, bad slot on page 1 named `pages.1.slots.0.alt`, every cross-check failing from an edited fixture, deep 20 passes and quick 6 fails).
- Contract: `ai/CONTRACT.md` ("Briefing document (G1)").
- Review r1: source `Url` now runs `plain` after its scheme pattern, so a markup-bearing source URL such as `https://example.org/<b>x</b>` is refused; `test_markup_in_a_source_url_is_refused` pins `sources.0.url` and `BriefingInvalid`.
- Review r2: `_path` drops the page type tag for pydantic locations, so a slot validation error on page 1 is `pages.1.slots.0.<field>`; the single markup-start regex lives in `briefing.py` and the writer strips complete tags with its own `MARKUP_TAG`; `tests/test_briefing_schema.py` adds title markup, page-1 slot path and fixture-edited cross-check coverage; `ai/CONTRACT.md` has the `Briefing document (G1)` addendum with asset/source maximums, id/language bounds and slot/source/related field budgets.
- Checks: `ruff check`, `ruff format --check`, `tests/test_briefing_schema.py` and `tests/test_briefing_writer.py` pass; `sh scripts/check.sh --base origin/main` ends `check: pass`.

## 2027-01-01 (UTB-3873: a described cut is checked against the brief and repaired once)

- `src/utubot/cuts.py` (`_run_model_build`, quick branch): after the first `pick_parts`, only when a brief was parsed and `self.engine.fits(...)` is true, the units are split into kept and dropped lines by whether the middle of their time range lies inside a part (`unit_line`), one `chat_json` call asks `check_messages(row["prompt"], brief, kept_lines, dropped_lines)` under `step("Director: check the cut")` with the same arguments as the brief call, and `parse_check` reads the problem.
- A problem calls `pick_parts` one more time with `instruction + "\nA check of the first cut found: " + problem` and uses that result without another check. If the rebuild raises `LLMError`, `LLMBusyError` or `CutRefused`, the first result is kept and `events.WARN` is emitted. A failed check call itself also emits `events.WARN` and keeps the first result.
- Tests: `tests/test_cut_director.py` (`TestDirectorCheck`: problem rebuilds once with the problem and the check lines carry kept/dropped units; ok check leaves one cut call; refused rebuild and busy check keep the first cut ready with a warn event; a transcript that does not fit one pass gets no check call).
- Checks: `uv run pytest -q tests/test_cut_director.py tests/test_cuts_api.py tests/test_own_cuts.py tests/test_cuts_length.py` (166 passed), `sh scripts/check.sh --base origin/main`.

## 2027-01-01 (UTB-3976: a described cut whose brief names what to keep may keep a small part)

- Cause: `_run_model_build` used `keep_guards(...)`, which refused a cut under `min_keep_frac` ("would remove almost everything") unless it had a target length or a short preset; a viewer asking for only the conclusion got a refusal because keeping little was the request.
- `src/utubot/cuts.py` (`_run_model_build`, checking stage): `if brief is not None and brief.keep: guard = False`. `guard_max` stays unchanged, so a brief keeping nearly everything is still refused as "Nothing to cut"; presets, a described cut without a brief (no director configured or a failed director) and a brief with only `drop` entries keep the refusal, and an empty cut still fails "Nothing was worth keeping".
- Tests: `tests/test_cut_director.py` (`TestDirectorKeepGuard`): a 40-unit transcript with units 1 to 2 under 10 % and a brief with a Keep entry and no length builds ready; the same answer with a brief that only has drop entries, without the `cuts_director` table, and an answer keeping everything are still refused ("remove almost everything" / "Nothing to cut").
- Docs: `ai/CONTRACT.md` (keep-fraction exception for a described cut whose brief names what to keep) and `docs/server.md` (`min_keep_frac` exception).
- Checks: `uv run pytest -q tests/test_cut_director.py tests/test_cuts.py tests/test_cuts_api.py tests/test_own_cuts.py` (205 passed), `uv run ruff check`, `uv run ruff format --check`, `sh scripts/check.sh --base origin/main`.


## 2027-01-02 (UTB-4049: a TV that stopped fetching Continue watching is named as behind)

- `src/utubot/db.py`: additive table `film_continue_seen(user, device_id, seq, at_ms)`, primary key `(user, device_id)`.
- `src/utubot/film_continue_seen.py`: `record(db, user, device_id, seq, now_ms)` upserts the seq a paired device was just given and the fetch time; `behind(db, now_ms, after_ms)` returns one entry per device whose stored seq is below its user's newest progress seq for longer than `after_ms`, with `user`, `device_id`, `device` (name), `age_ms` (age of its last fetch) and `missed` (changes missed). A device whose token is revoked or whose `last_used` (seconds) is before the newest progress change (`updated_ms`, ms) is off and not named; another user's progress never counts. `wait_ms(hours)` converts the config hours.
- `src/utubot/film_continue_routes.py`: `GET /v1/films/continue` records the answer seq for a paired device (`auth.device_id_of`) on both `200` and `304`, with the same `now_ms` used for the answer; the answer and its ETag are unchanged and a config token or browser session is not recorded.
- `src/utubot/config.py` + `config.example.toml`: `[films] continue_seen_wait_hours` (24.0); no wait number in the code.
- `src/utubot/app.py`, `src/utubot/web/ui/js/pages/services.js`: `GET /v1/admin/services` adds `continue_behind` computed fresh beside the cached service snapshot, and the admin Services page draws a plain line per device ("TV living room shows a list from 2 days ago, missing N changes.").
- Tests: `tests/test_film_continue_seen.py` (fetch and 304 recorded, no device token not recorded, less than wait silent and after wait named with age and misses, revoked/unused off, another user's changes ignored, only the device before the change named, admin services line data); `tests/js/services.test.mjs` (the plain line and no card when up to date). `tests/test_film_continue_table.py`, `tests/test_film_continue_property.py`, `tests/test_film_continue_routes.py`, `tests/test_services.py`, `tests/test_config.py` pass; `uv run ruff check`, `uv run ruff format --check`, `node --test tests/js/services.test.mjs`.
- Assumption: the admin health page is the Services page (`#/services`); "used since the change" compares `device_tokens.last_used` (seconds) against the newest progress row's `updated_ms` (ms), and the wait is measured from that change time.

## 2027-01-02 (UTB-1027-3: reading sites of the research pipeline)

- `src/utubot/db.py`: additive table `reading_sites(url, site_name, visit_count, last_read_at, sign_in_status)`, `url` primary key, defaults for `site_name`, `visit_count` and `sign_in_status`, nullable `last_read_at`, index on `last_read_at`.
- `src/utubot/research.py`: `READING_SITE_OK`, `READING_SITE_SIGN_IN`, `READING_SITE_UNKNOWN`; `reading_site_row`, `reading_sites`, `reading_site`, `record_reading_site` (upsert: a successful read counts a visit and sets `last_read_at`/`ok`, a sign-in refusal sets `sign_in_required` without counting a visit) and `mark_reading_site` (counts one more visit and stamps now; creates an unknown url as `unknown`). The read step calls it after a successful plain or browser page read, and marks a plain 401/403/429 or browser sign-in wall as `sign_in_required`.
- `src/utubot/app.py`: admin `GET /v1/admin/reading-sites` (and `/admin/reading-sites`) -> `{"sites":[...]}`, and `POST /v1/admin/reading-sites/{url}/mark-read` (and `/admin/reading-sites/...`) -> the updated row; admin only.
- `src/utubot/web/ui/js/pages/readingsites.js` (new) and `admin.js`: the Admin page links to `#/admin/reading-sites`, listing each site with status, visit count and last read time plus a `Mark read` button.
- Tests: `tests/test_research_reading_sites.py` (fresh and old-database table, recording, sign-in refusal, mark-read counts/time, admin list/mark-read/alias and non-admin refusal, pipeline records successful and refused sites, admin page link and source). `tests/test_research.py` and `tests/test_db_migrations.py` pass.
- Docs: `ai/CONTRACT.md` ("Phone research: reading sites").
- Assumption: a recorded site is keyed by the page URL with `site_name` its host (`site_of`); `sign_in_status` uses `ok`, `sign_in_required` and `unknown`; the `/admin/...` paths are aliases beside the `/v1/admin/...` convention.

## 2027-01-02 (UTB-4124: evidence search for each challenge claim)

- Second slice of UTB-1033 (row E2 of `research-agent-tools-plan.part4.review.md`): `src/utubot/challenge.py` adds
  `EvidenceResult`, `QueryEvidence`, `ClaimResults`, `ClaimEvidence` and `search_evidence(llm, cfg, claims)`.
- `search_evidence` runs each claim's neutral and opposite queries through `research_tools.search_web` (the research-mode
  search tool), keeps every hit's query text, URL, snippet and ok status, and reads the top hit's page through
  `research_tools.read_page` (the fetch tool), keeping its text when the page is read. `ClaimEvidence` is a mapping from
  claim id to `ClaimResults(neutral, opposite)`. A failed query records a failed `QueryEvidence` with its reason and never
  blocks the other query or another claim. No model call: the claims already carry their two queries.
- `search_evidence` accepts optional injected `search`, `fetcher`, `store`, `clock`, `transport` and `resolver`; without
  them it builds the research-mode services (sharing the injected search's transport/resolver/clock when it is supplied).
- Tests: `tests/test_challenge_claims.py` keeps the six E1 tests unchanged and adds four E2 tests with the researchmode
  `World` (a MockTransport): the mapping carries neutral and opposite query/snippet/url/ok, a failed query leaves the other
  query and the second claim working, the three-argument call runs with fake services and calls no model, and the top hit
  page is read through the fetch tool. No YouTube and no live model.
- Extension side: parity note in `ai/BROWSER_EXTENSION_PLAN.md` (3a) — this step is backend-only, reaches no client and
  changes no wire field or matrix row; the challenge entry lands with E10.
- Assumption: the plan review's E2 signature keeps `llm` for the challenge pipeline while E2 itself searches
  deterministically from the claim's two queries, so `llm` is unused here; the top hit's page is read with `read_page`
  and its text is kept beside the search hit's snippet.

## 2027-01-02 (UTB-4156: verdict rules for challenge claims)

- Third slice of UTB-1033 (row E3 of `research-agent-tools-plan.part4.review.md`): `src/utubot/challenge.py` adds
  `Verdict(claim_id, verdict, confidence, summary)` and the pure `rule_verdict(claim, evidence) -> Verdict`.
- `rule_verdict` takes the claim's words (lower-cased, stopwords removed) and the usable snippets of the neutral and
  opposite evidence; a snippet is strong when at least half the claim's words appear in it. Both sides strong is
  `mixed`, only opposite strong is `refuted`, only neutral strong is `confirmed`, both searches failed or returned no
  usable snippet is `insufficient` with confidence 0, and usable snippets that do not bear on the claim are
  `insufficient` with confidence 0.1. Confidence rises with the number of strong agreeing snippets (0.55 for one,
  0.65 for two, capped 0.95), drops slightly when the other side returned usable snippets, and is lower for mixed
  (0.4 to 0.6) than for confirmed or refuted.
- Tests: `tests/test_challenge_claims.py` keeps the E1 and E2 tests unchanged and adds six E3 tests for confirmed with
  an opposite search that fails to refute, refuted from opposite results, mixed from both sides, insufficient for
  failed or empty snippets, and confidence rising with more agreeing results and falling for mixed/sparse evidence.
  No model, no YouTube and no network: `rule_verdict` reads only the supplied dataclasses.
- Extension side: parity note in `ai/BROWSER_EXTENSION_PLAN.md` (3a) — this step is backend-only, reaches no client and
  changes no wire field or matrix row; the challenge entry lands with E10.

## 2027-01-02 (UTB-1027-2: browser fallback for refused pages in the research pipeline)

- `src/utubot/research.py`: `_read` now calls the research browser for a plain page read refused with 401, 403 or 429
  when the server has a browser, the viewer has `research_browser = true` and the accurate writer's whole routed chain
  is local (`_local_answer_model`: `[llm.answer]` through `[llm.tasks.accurate_write]`, `accurate_model` and fallbacks,
  checked against the gateway's cached engine classes through the taste service). `_browser_fallback` gates it and
  `_browser_page` takes `fallback=True` for the success step `Read <site> via your browser`. A fallback success sets
  the source text and records the site as read (`ok`, one visit); a fallback sign-in wall records `sign_in_required`,
  adds the sign-in text block and the notice, and keeps `Could not read <site>`; other browser failures keep
  `Could not read <site>` and record nothing. Without a local model, the setting or a server browser, and for plain
  failures other than 401/403/429, the old sign-in warning path is unchanged.
- `tests/test_research_browse.py`: the browser fallback tests appended beside the browse-context tests (401/403/429
  fallback success with snapshot text in the writer prompt and reading site ok; cloud-only/unknown writer skips and
  keeps the old warning and `sign_in_required`; no `research_browser` setting skips; a 500 never calls the browser;
  a fallback sign-in wall names the sign-in block and notice).
- Docs: `ai/CONTRACT.md` ("Phone research: browser fallback for refused pages", addendum UTB-1027-2).
- Tests: `cd ai-backend && uv run pytest -q tests/test_research_browse.py` and `tests/test_research.py` (168 passed).
- Assumption: the "local model" gate is the gateway's cached engine-class list the taste service already uses (all
  writer-chain targets `local`, fallbacks included), not the provider's network address; a fallback sign-in wall uses
  the same sign-in block and notice as a direct browser read, and a fallback failure for another reason never asks for
  a sign-in.

## 2027-01-02 (UTB-4195: TV-first verdict article for challenge claims)

- Fourth slice of UTB-1033 (row E4 of the challenge plan): `src/utubot/challenge.py` adds the pure, deterministic
  `render_article(title, channel, statement, verdicts)` that returns the markdown verdict article from the video
  metadata and the list of `Verdict` objects, with no model call and no network.
- `Verdict` carries `claim_text`, `neutral_snippets` and `opposite_snippets` (populated by `rule_verdict` from the
  claim and its usable evidence), so the article needs only the verdicts.
- The article opens with a heading naming the title and a metadata line for the channel (and the viewer's statement
  when given), then an overall summary line like `3 of 5 claims confirmed` plus refuted, mixed and not-checked counts.
  Each claim gets a section with its text, verdict label, confidence percentage, summary, and the neutral and opposite
  evidence snippets (or `No usable snippets.` for a side with none). A closing section lists the insufficient claims
  rather than omitting them; with none it says all claims were checked.
- Tests: `tests/test_challenge_claims.py` keeps the E1–E3 tests unchanged and adds five E4 tests: `rule_verdict` carries
  text and snippets, title heading and summary, per-claim text/label/percentage/both sides' snippets and statement,
  closing list of unchecked claims, and determinism including empty verdicts. No model, no YouTube and no network.
- Extension side: parity note in `ai/BROWSER_EXTENSION_PLAN.md` (3a) — this step is backend-only, reaches no client and
  changes no wire field or matrix row; the challenge entry lands with E10.

## 2027-01-02 (UTB-4205: challenge route and in-memory task storage)

- Fifth slice of UTB-1033: `src/utubot/challenge.py` adds `ChallengeTasks` (an in-memory `tasks` dict keyed by task id),
  `run_challenge` (extract claims -> search evidence -> rule verdict per claim -> render article) and
  `install_challenge_routes(app, d)`.
- `POST /challenge` (authenticated, `202`) takes JSON with `video_id`, `title`, `channel`, `transcript` and optional
  `statement`, checks the fields and video id, creates a `pending` task, schedules the pipeline in a background task
  and returns `{"task_id": ...}` at once. `GET /challenge/{task_id}` returns the task's status
  (`pending`/`running`/`done`/`error`); when done it carries `article` and the serialized `verdicts`, when a stage
  raises it carries a safe `message` and `error`. Tasks belong to the requesting user: another user's or unknown task
  is `404`. No database table or migration is added.
- `src/utubot/app.py`: imports and calls `install_challenge_routes(app, deps)` beside the research routes; the default
  search and fetch services share the server's `ResearchStore` database.
- Tests: `tests/test_challenge_claims.py` keeps the E1-E4 tests unchanged and adds E5 tests with fake stages and
  injected services (no model, no YouTube, no network): POST returns a task id and GET reports running then done with
  the ordered pipeline and article/verdicts; each of the four stages failing sets `error` with a message; GET reports
  `pending`, refuses unknown and another user's tasks; bad POST bodies are refused with `400`.
- Docs: `ai/CONTRACT.md` ("Challenge route"), parity note in `ai/BROWSER_EXTENSION_PLAN.md` (3a): this step is
  backend-only and reaches no client yet; the challenge entry, statement field and claim table remain row E10.
## 2027-01-02 (UTB-1027-5: bounded research agent loop behind the research.agent flag)

- `src/utubot/research_agent.py` (new): `openai_tools()` wraps the `TOOLS` registry as OpenAI function schemas;
  `run_agent(session, llm, task, messages, max_iterations=...)` runs the bounded conversation with a `ToolSession`,
  executes each tool call through `session.call` (refusals, never raises), feeds each result back capped at
  `tool_result_max_chars`, stops at `agent_iterations` tool-call rounds with `capped=True` and returns the partial
  answer (`text`, `spoken`, `blocks`, `iterations`, `tool_calls`, `capped`, `results`). Default cap is 5.
- `src/utubot/config.py`, `config.example.toml`, `ai/settings/server_schema.json`: `[research] agent` (bool, default
  false) and `agent_iterations` (int, default 5).
- `src/utubot/research.py`: the pipeline branches on `cfg.research.agent` before the quick/accurate path; off keeps
  the old pipeline byte-for-byte, on builds a `ToolSession` and delegates to `_agent_pipeline`, which calls
  `run_agent`, collects tool sources into `Found`, validates a JSON reply or falls back to the assembled text with
  those sources, keeps the pick fallback and give-up marking, and records images. `src/utubot/app.py` exposes the ASR
  backend on `Services` and passes the content service, ASR backend and YouTube gate to `ResearchService`.
- Tests: `tests/test_research_agent.py` (flag default off and cap 5, tool schemas, tool execution and conversation,
  default/configurable cap partial answers, bad arguments/unknown tools, result cap, old pipeline with the flag off,
  agent delegation with the flag on); `tests/test_research.py`, `tests/test_server_settings.py`, `tests/test_config.py`
  pass; `uv run ruff check`, `uv run ruff format --check`.
- Docs: `ai/CONTRACT.md` ("Phone research: bounded agent loop", addendum UTB-1027-5).
- Assumption: "research.agent" is the `[research] agent` boolean field (`research.agent` server-settings key), and
  the pipeline delegates the whole research step (search/read/write) to the agent loop, leaving resolution and the
  common answer contract in place.


## 2027-01-02 (UTB-4236: input and output safety checks for the challenge route)

- Sixth slice of UTB-1033 (row E6): `src/utubot/challenge.py` adds `validate_input` (rejects a transcript over
  `challenge_transcript_max_chars`, a statement over `challenge_statement_max_chars`, and an empty title) and
  `sanitize_article` (strips raw HTML tags from the rendered markdown). `render_article`, `run_challenge` and the
  task completion apply sanitisation before storing or returning the article.
- `POST /challenge` calls `validate_input` before creating or scheduling a task and answers `422` with the reason as
  `detail`; a per-user per-video cooldown (`challenge_cooldown_s`, default 60 s) answers `429` for a duplicate inside
  the window and lets the same video through again once it expires.
- `[research] challenge_transcript_max_chars` (50000), `challenge_statement_max_chars` (2000) and `challenge_cooldown_s`
  (60.0) added in `src/utubot/config.py`, `config.example.toml` and `ai/settings/server_schema.json`.
- Tests: `tests/test_challenge_claims.py` keeps the E1–E5 tests unchanged and adds E6 tests for the validation limits
  and configurable maxima, tag stripping in `sanitize_article` and `render_article`, `422` with no task started,
  the `429` cooldown and its expiry, and sanitised stored articles. No model, no YouTube and no network.
- Docs: `ai/CONTRACT.md` ("Challenge route") and parity note in `ai/BROWSER_EXTENSION_PLAN.md` (3b): backend-only,
  reaches no client yet; the challenge entry, statement field and claim table remain row E10.
