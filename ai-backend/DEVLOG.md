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

