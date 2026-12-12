# Director's cut evaluation pipeline and watch-history sync: agent plan

Date: 2026-11-29 (all clock times Europe/Amsterdam). Repo: [evrenesat/u-tubot](https://github.com/evrenesat/u-tubot), read at `main` = `e9afe4f`.
Research: [r23-cut-eval, conduktor #376](https://github.com/evrenesat/conduktor/issues/376), [r7-mac-vision-model, conduktor #141](https://github.com/evrenesat/conduktor/issues/141).
Owner plan: `/tmp/cut-eval-plan/owner-plan.md`. This is a plan. No repo and no host was changed.

Paths below are relative to `ai-backend/` unless they start with `common/`, `ai/` or `docs/`.
TV paths: `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/` is written as `common/.../`.

## 0. Facts checked (read-only)

### 0.1 Cuts today

- `src/utubot/cuts.py`: `CutEngine.pick_parts` asks once when the transcript fits `[cuts] max_input_tokens` (80000), else `_map_reduce` (excerpts of `map_chunk_tokens` 30000, 4 shared units, 4 in parallel, then `_reduce` over candidates). Excerpts do not carry state to the next excerpt.
- The model returns **kept** unit ranges (`parse_cut_answer`). Removed time is the complement (`skip_ranges_ms`). `finalize_parts` pads, merges and applies the keep guards.
- Cache key: `CutService._cache_key(video_id, version, model, thash)`; `_version` hashes the instruction and the target. The system prompt is not in the key.
- Prompts: `CUT_SYSTEM`, `REDUCE_SYSTEM`, `MAP_NOTE`, `REDUCE_NOTE` are constants in `cuts.py`. `CutEngine._ask(..., system=CUT_SYSTEM)` is the only injection point. **Defect found:** `prompts.py` line 64 holds a second, older `CUT_SYSTEM` (no rank and no `removed` rules) that nothing imports. Checkpoint E4 removes it.
- Presets (`prompts.py` `CUT_PRESET_INSTRUCTIONS`): `no-filler`, `no-filler-tight`, `answer`, `demo`, `highlights-5`, `skim-film`. **No preset is a content filter.** "Remove all violence" is a typed prompt or a saved preset (`PromptStore.save_cut_preset`, id `cut-mine-<hash>`). `YOUTUBE_ONLY_PRESET_IDS` = no-filler, answer, demo.
- `src/utubot/cutbench.py` + `scripts/cut_bench.py`: 6 invented transcripts, 19 requests, hand-marked keep and skip spans, score = keep - (1 - skip) - excess, a model callable `ModelFn`. `fixtures/cuts/CHOICE-2026-11-20.md` records the last pick. The transcripts are about 2.5 minutes long; none tests a content filter.
- Model choice in production: `FeatureModels` (`src/utubot/feature.py`, tables `feature_models`, `feature_audit`, routes under `/v1/admin/features`) overrides `[llm.cuts]` and `[llm.cuts_vision]` with no restart. `feature_calls` holds time and tokens per call; [PR #273](https://github.com/evrenesat/u-tubot/pull/273) says cut calls are missing from it.

### 0.2 Watched mode

- `src/utubot/watch/`: `grids.build_grid_plan` (2x2 grids, at most `max_grids` 240), `describe.describe_scenes` (one vision call per grid, bounded context from `memory.BoundedSceneMemory`), `tdt.assemble`, `join.watched_serialize` (S lines + # units), `service.WatchedBuilder`.
- A label vocabulary exists: `watch/tdt.py` `CATEGORIES` (violence, gore, sex, nudity, language, drugs, frightening, flashing), intensity 0 to 3, confidence 0 to 1, `LABEL_VOCAB_VERSION = 1`, table `scene_labels`, writer `WatchedBuilder._store_labels`. **But `describe.SYSTEM_PROMPT` does not ask for `content`, so no label is produced today.** The parser and the table are ready.
- Films: `FILM_WATCHED_MESSAGE` refuses watched mode. A film is cut from subtitles (`films.FilmSubtitles.fetch`, `CutService._film_transcript`). The server has no film file unless `utubot media import <video_id> <file>` put one in the archive.
- Watched mode never ran in production; all 38 ready cuts are quick mode ([#355](https://github.com/evrenesat/u-tubot/issues/355)).

### 0.3 TV and stores

- `common/.../utubot/UtubotPlayerLog.java` ([PR #303](https://github.com/evrenesat/u-tubot/pull/303)): a ring of 512 free-text events for crash work, redacted, sent gzipped by `common/.../diagnostics/ReportUploader.java` to `POST /v1/device/reports`, kept 30 days (`devicereports.py`). **Its events carry no video id** (`player.open` says only `film|video <source class>`). It is not a history source and must stay a diagnostics log.
- The real hook points are in `common/.../app/models/playback/controllers/VideoStateController.java`: `savePosition()` (YouTube, writes `VideoStateService.State`: video, positionMs, durationMs, speed, timestamp; up to 5000 states) and `saveFilmProgress()` (films, writes `UtubotFilmsProgress.Entry`: id, type, titleId, name, season, episode, positionMs, durationMs, updatedAt). Both skip in incognito; `updateHistory()` also skips when `isHistoryPaused()`.
- Server side already knows some watched titles: `cut_requests`, `processed.py`, `films_library` (Stremio import), `film_states` (watched marks, [#351](https://github.com/evrenesat/u-tubot/issues/351)). `film_states.py` shows the house pattern for a per-user change feed (`seq`).
- **`docs/privacy.md` says: "The app does not send your YouTube account, cookies or watch history to the backend."** History sync changes a public promise (owner decision 1).

### 0.4 Related plans, to reuse and not to copy

- [#355](https://github.com/evrenesat/u-tubot/issues/355) (running): benchmarks the local candidates on `cutbench` and a few real transcripts, measures engine seconds and peak memory, makes a local-only alias, proves watched mode. **This plan takes from it:** the candidate alias list, the chosen default alias, the engine-seconds and peak-memory measuring method, seconds per cut by length. **This plan does not:** re-run the model bake-off, create aliases, or change engine priority.
- `ai/FILM_CUTS_PLAN.md` ([PR #271](https://github.com/evrenesat/u-tubot/pull/271), open): story map (`stage_cache` stage `story_map`), paper-cut page, table `cut_reviews`, checks A1 to A8. This plan uses its paper-cut page and `cut_reviews` for owner scores and adds no second review table.
- [#88](https://github.com/evrenesat/u-tubot/issues/88): "filters are a query, not a new model call". Method `labels` below is that idea.
- `conduktor-analytics/README.md`: "Metadata and hashes only, never prompts, outputs or secrets."

### 0.5 Not verified

- The production database content (how many transcripts are stored, whether `scene_labels` is empty).
- What modelgate reports per call for engine seconds and memory; this comes from #355.
- The exact store of a new per-user switch; `AGENTS.md` requires it to be declared in `ai/settings/schema.json`.

## 1. Design in one view

```
TV player hooks -> watch_sessions (server) -> eval_items (stratified, seeded)
                                                   |
owner label page -> content_labels (gold)          v
silver labeller  -> content_labels (silver) -> runner (quiet hours, budget)
                                                   |  variant = model x prompt pack x method x vision
                                                   v
                                    eval_results (scores, cost) + eval_judgements (coherence)
                                                   |
                              report page  ->  adopt.propose  ->  FeatureModels / cut_defaults
```

New backend package `src/utubot/cuteval/`: `store.py`, `sample.py`, `rubric.py`, `labels.py`, `variants.py`, `methods.py`, `score.py`, `judge.py`, `runner.py`, `adopt.py`, `routes.py`. New module `src/utubot/watch_history.py` + `watch_history_routes.py`. New module `src/utubot/cutprompts.py`. All tables are additive (`tests/test_db_migrations.py`). All tunables go to `config.py` and `config.example.toml` as `[history]` and `[cut_eval]`.

Two hard rules for every checkpoint:

- **Local only.** `runner.check_local(alias)` refuses an alias that is not in `[cut_eval] local_aliases`. A refused task is recorded as `refused: not local`, never retried on another alias. Watch history and labels never leave the server; no fallback to a cloud alias.
- **Paired runs.** Every variant in a run sees the same items. A result without its pair is not used for a comparison.

## 2. Track H: watch history on the server

Independent of the evaluation track. The evaluation starts without it (E0 seeds from data the server already has).

### H1. Server store, API, web page

- Table `watch_sessions(user, device_id, client_id, source_kind, video_id, title_id, season, episode, title, channel, channel_id, started_ms, ended_ms, start_pos_ms, end_pos_ms, duration_ms, played_ms, speed, cut_request_id, left_cut, origin, eval_ok INTEGER DEFAULT 1, seq, PRIMARY KEY(user, device_id, client_id))`. One row per playback session, not per tick. `origin` is `tv`, `backfill` or `server`. `left_cut` = the viewer pressed "Watch the full version" ([#348](https://github.com/evrenesat/u-tubot/issues/348)): a free quality signal.
- `watch_history.py`: `WatchHistory.record(user, device_id, sessions)`, `.titles(user, before_ms, limit, kind)` (grouped by title with SQL at read time; no rollup table), `.delete_title`, `.delete_all`, `.set_eval_ok`, `.prune(user)`, `.seed_from_server(user)` (rows from `cut_requests`, `processed`, `films_library`, `film_states`).
- Routes (`install_watch_history_routes`, each depends on `current_user`): `POST /v1/history/sessions` (paired TV token; at most `[history] max_sessions_per_post`; same `client_id` twice is not an error), `GET /v1/history`, `PUT /v1/history/{title}/eval`, `DELETE /v1/history/{title}`, `DELETE /v1/history`.
- Privacy and retention:
  - `[history] enabled = false` for the server, and a per-user switch `history_sync` (default off) declared in `ai/settings/schema.json`. With the switch off the POST answers 403 and the TV drops its queue. Copy the consent pattern of `voice.py` (`user_voice`).
  - `[history] keep_days = 0` (0 = no limit), `min_played_s = 30` (shorter sessions are not stored).
  - A user reads only their own rows; no admin web view of another user's history. No title or video id in a log line.
  - `video_id` passes `check_video_id`. Film ids follow `film_states.parse_episode`.
  - Update `docs/privacy.md` ("What leaves the TV", "What the server stores"), `docs/server.md`, `ai/CONTRACT.md`.
- Web: `src/utubot/web/ui/js/pages/watched.js`, route `#/watched`, linked from `more.js`. (`history.js` is the voice history; do not reuse the name.) A paged list, fixed-height rows: title, kind, last played, share watched, plays, "use for tests" toggle, delete. A "delete all" button with a confirm step.
- Tests: `tests/test_watch_history.py` (consent off = 403, idempotent post, grouping, delete, retention, own rows only), `tests/test_webui.py` route list.

**Minimum Usable test:** on the staging backend, turn the switch on, run `WatchHistory.seed_from_server`, open `#/watched` on a phone: the titles of the stored cuts and the film library show, one delete works, and after the switch is turned off a POST gets 403.
**Anti-bloat:** no statistics, charts, search or recommendations. No rollup table. No sync back to YouTube or Stremio.

### H2. TV recorder and backfill

- `common/.../utubot/UtubotWatchHistory.java`: a session object opened on player open and closed on release; a file-backed queue of at most 500 closed sessions. Hooks: `VideoStateController.savePosition()` and `saveFilmProgress()` update the open session; both keep their incognito checks, and the YouTube hook adds the `isHistoryPaused()` check that `updateHistory()` uses. List the hooks in `ai/APP_INTEGRATION.md`.
- `common/.../utubot/UtubotWatchHistorySync.java`: sends while nothing plays, on the schedule of `ReportUploader` (after start, 30 s after the player closes, every 6 hours, doubling wait after a failure). Rules of `UtubotFilmStatesSync`: a 400 drops the record, a 403 clears the queue.
- One-time backfill after the switch is turned on: `VideoStateService` states and `UtubotFilmsProgress` entries become sessions with `origin = backfill` and their stored timestamps.
- `UtubotPlayerLog` is not changed and not parsed.
- Tests: `UtubotWatchHistoryTest` (session bounds, incognito, history paused, queue cap), `UtubotWatchHistorySyncTest` (never while playing, 400, 403). Emulator check with `scripts/emulator_mock_backend.py`; no YouTube contact.

**Minimum Usable test:** on the emulator with the mock backend, play a local video for 40 s and a film stub for 40 s, close the player: two sessions arrive within a minute; an incognito playback sends nothing.
**Anti-bloat:** no per-second position stream, no seek log, no new screen on the TV.

### H3. Browser extension (parity rule), after H2 is proven

The Firefox extension posts the same session object from its YouTube page hook. One checkpoint, same server route. Not part of the MVP.

## 3. Track E: evaluation

### E0. Seed, vocabulary, rule book (no model, no TV change)

- Tables: `eval_items(item_id, user, video_id, source_kind, genre, genre_by, length_band, duration_s, thash, has_video, added_ms, sample_seed, state)`; `label_categories(user, id, name, description, anchors_json, version, created_ms)`; `content_labels(id, item_id, source, labeler, rubric_version, vocab_version, category, intensity, start_ms, end_ms, evidence, note, state, created_ms)` with `source` in `gold|silver|candidate`; `label_sessions(item_id, user, categories_json, state, seconds_spent, done_ms)`.
- Why not `scene_labels`: it is keyed to one vision description and rewritten with it. Gold labels must outlive every model. The vocabulary, the intensity scale and `LABEL_VOCAB_VERSION` are shared.
- `label_sessions` is required for precision: a title marked done for category X means "no label = no X here". An item that is not done for X is not scored for X.
- `cuteval/rubric.py`: `RUBRIC_VERSION`, and per category a definition, intensity anchors 1, 2, 3, "does not count" lines (for example: violence that is only talked about is `evidence = speech`, intensity by what is described), and one boundary rule (first unit where it is evident to last unit; the lead-in only when it makes no sense alone). Owner categories (for example `own-cringe`) are rows in `label_categories` with his own text; the same text is given to every labeller and cut model.
- `cuteval/sample.py` `seed_items(user)`: items from `WatchHistory.seed_from_server` that have a stored transcript.
- CLI in `cli.py`: `utubot cut-eval seed|status`.

**Minimum Usable test:** `utubot cut-eval seed` on the production backend lists at least 10 items with a transcript, of both kinds (YouTube, film), and `rubric.render("violence")` prints one page of text the owner agrees with.
**Anti-bloat:** no item is fetched from YouTube here. No category beyond violence, sex/nudity and one owner category until these three work end to end.

### E1. Gold labels and the score (the MVP)

- Web: `src/utubot/web/ui/js/pages/label.js`, route `#/label/<item_id>`; routes in `cuteval/routes.py`: `GET /v1/eval/items`, `GET /v1/eval/items/{id}/units`, `GET|PUT|DELETE /v1/eval/items/{id}/labels`, `POST /v1/eval/items/{id}/done`.
  - The page shows the transcript units (`cuts.build_units`) as lines with times. Tap the first line and the last line of a scene, choose a category, choose intensity 1 to 3. A YouTube item has a link that opens YouTube at that time.
  - Candidate markers: `labels.candidates(item)` puts neutral "check here" marks (no category, no intensity) from a high-recall pass. The owner can mark any other range. The share of gold scenes outside the candidates is recorded: it is the measured miss rate of the candidate pass.
  - Build the timeline as one component in `components.js`; the report (E2) and the paper-cut page of `ai/FILM_CUTS_PLAN.md` 2.11 use the same one.
- `cuteval/score.py` (pure functions, no model):
  - `targets(labels, filter)`: filter = `{category: min_intensity}`.
  - `recall_weighted(targets, skips)` = sum(w x seconds removed inside the scene) / sum(w x scene seconds), `w = [cut_eval] intensity_weights` (default 1, 2, 4).
  - `worst_leak(targets, skips)`: the highest intensity of a scene with less than `caught_frac` (0.8) removed. Reported alone; a mean hides it.
  - `precision(targets, skips, pad_s)` = removed seconds inside a target scene (plus `pad_s`) / all removed seconds; `collateral_s_per_hour`.
  - `boundary_errors(targets, skips)`: signed start and end error per caught scene; report the median absolute error and the share within `boundary_ok_s` (2.0); `edges_in_speech(skips, segments)` counts cut points inside a spoken segment.
  - `style(skips)`: number of skips, mean skip length, share of scenes removed whole or trimmed. This answers "by what method" at the level of the result.
  - Uncertain silver ranges are excluded from every sum. Make `cutbench._overlap_ms` public (`overlap_ms`) and reuse it.
- `utubot cut-eval score-cut <cut_key> --filter violence>=2`: scores one stored cut against the gold labels.
- Tests: `tests/test_cuteval_score.py` (hand-built cases for each function, an excluded range, an item not done), `tests/test_cuteval_labels_api.py`, `tests/test_webui.py` (no `innerHTML`, routes authenticated).

**Minimum Usable test:** the owner labels one title for violence on his phone in 10 minutes or less; then a cut requested in production with the typed prompt "remove all violence" is scored with `score-cut` and the page shows recall, precision, worst leak and boundary error for it.
**Anti-bloat:** no silver, no runner, no judge, no video player in the page. If labelling one title takes more than 15 minutes, fix the page before anything else is built.

### E2. Variants, runner, storage, bare report

- `cuteval/variants.py`: `Variant(model, pack_id, method, vision, params)`; `variant_id` = first 12 hex of sha256 of its canonical JSON; `family_of(alias)` from `[cut_eval.families]`. Registry file `eval/cut_variants.toml` (the `eval/` folder exists). The baseline variant is "what production runs now" and is in every run.
- `cuteval/methods.py`, one function per method, each returns `MethodResult(parts, raw, calls)` and uses the production code:
  - `whole`: `CutEngine.pick_parts` on a transcript that fits.
  - `map_reduce`: the existing long path, as the baseline for long items.
  (`chunked_carry` and `labels` come in E4, vision in E6.)
- `cutprompts.py`: `CutPrompts(system, reduce_system, map_note, reduce_note, methodology, id)`, `DEFAULT`, `pack_hash()`. `CutEngine.__init__` takes `prompts: CutPrompts = DEFAULT`; `_ask`, `_map_chunk`, `_reduce` read from it. With `DEFAULT` the output is byte-identical (test). `CutService._version` adds `pack_hash()` only when the pack is not `DEFAULT`, so stored cuts keep their keys.
- Tables: `eval_variants(variant_id, json, created_ms)` (holds the full prompt text of the pack, so a later file edit cannot change history), `eval_runs(run_id, started_ms, ended_ms, spec_json, state)`, `eval_tasks(task_id, run_id, item_id, variant_id, request_json, state, attempts, error)`, `eval_results(task_id, parts_json, scores_json, calls, prompt_tokens, completion_tokens, wall_ms, engine_ms, peak_mem_mb, refused, format_error, repairs, seed)`.
- Requests per item: every built-in preset that applies (`YOUTUBE_ONLY_PRESET_IDS` not for films) and every filter prompt with a done `label_sessions` row. Presets have no category labels; they get: refusal and format rate, `length_err` against the target (as `cutbench.RequestResult`), kept share, and later the judge (E5) and the owner's `cut_reviews` marks.
- `cuteval/runner.py` `CutEvalRunner`, started in the app lifespan like `FilmsLibrary`'s refresh loop; all state in the tables, so a restart continues.
  - `may_run()`: inside `[cut_eval] window` ("01:00-07:00", `timezone = "Europe/Amsterdam"`), `engine_seconds_per_night` not used up, no `cut_requests` row in `BUILDING_STATES`, `ClassGate.prime_active()` false, no `watch_sessions` row ended in the last `idle_after_play_min`. Checked before every model call; a running call is not cancelled.
  - Order: tasks grouped by model so the engine loads each model once per night; within a model, whole item blocks (all variants of one item) before the next item.
  - Cost: wall time and tokens from the call; engine seconds and peak memory by the method #355 delivers. Until then `engine_ms = wall_ms` and the report column is marked "wall time".
  - A baseline-variant result of a built-in preset is also written to the normal `cuts` cache (same key as production), so that cut is ready when the owner opens the video.
- Report: `src/utubot/web/ui/js/pages/cuteval.js`, route `#/cut-eval` (admin). One table: variant, n items, recall, worst leak, precision, boundary, refusals, engine seconds per video hour. A click on a cell opens the item timeline with gold scenes against removed ranges. A status line: last run, tasks waiting, budget used.
- Staleness as a failing check: `GET /v1/status` gets `cut_eval: {last_run_ms, pending, stale}`; `utubot cut-eval status` exits non-zero when no task finished for `[cut_eval] stale_after_days`.
- Tests: `tests/test_cuteval_runner.py` (window, budget, yields to a building cut, resume after restart, not-local alias refused, paired blocks) with `tests/mock_openai.py`; `tests/test_cutprompts.py` (DEFAULT is byte-identical; cache key unchanged).

**Minimum Usable test:** one night, two variants (baseline alias and the #355 pick), the gold items: the next morning `#/cut-eval` shows both rows with n and all E1 scores, the budget line shows what was used, and a cut requested by the owner during the window made the runner wait.
**Anti-bloat:** no scheduler framework, no parallel runs, no charts. Two methods only. No statistics beyond n and the mean yet.

### E3. Sample from history, silver labels, agreement

- `sample.stratified(frame, per_cell, seed)`: cells = genre (talk, tutorial, vlog, film, episode) x length band (under 10 min, 10 to 30, 30 to 90, over 90). Order inside a cell = sha256(seed, video id), so a re-run is stable and new history adds items without a reshuffle. Items with `eval_ok = 0` are never taken. Prefer items with a stored transcript.
- `sample.classify_genre(item)`: film and episode from `source_kind` and season; YouTube genre from one small local call on title, channel and the first units, stored with `genre_by = model`; the owner can correct it on `#/watched` (`genre_by = owner`).
- Transcripts for new items: `TranscriptService.get` at background priority through `YoutubeGate`, at most `[cut_eval] fetches_per_night`. Never a direct YouTube call. Tests use fakes only.
- `labels.silver(item, categories, alias)`: sequential chunks (`cuts.plan_chunks`) with a short carry note (open scene, running summary); answer `{"scenes":[{"from","to","category","intensity","evidence","quote_unit"}]}`; `labels.parse_scenes` checks ids like `parse_cut_answer` and requires `quote_unit` inside the range. Stored as `content_labels` with `source = silver`, keyed by (thash, alias, `RUBRIC_VERSION`).
- Two labellers of different families when two fit the budget: `labels.reconcile(a, b)` keeps scenes both found (overlap at least `agree_iou`); the rest become `state = uncertain`, are excluded from scores and are the first choice for the owner's spot check.
- `labels.agreement(item, category)` on gold items: per-unit Cohen's kappa, scene recall, scene precision, intensity within 1. **Gate:** silver scores a category only when kappa >= `silver_min_kappa` (0.6) and recall >= `silver_min_recall` (0.8) on gold. Else the report shows that category as gold-only.
- Spot check: `GET /v1/eval/spotcheck` gives 10 silver scenes and 10 silver-empty windows; the label page shows them as yes/no + intensity. The rolling agreement with its Wilson interval is on the report.
- Integrity rule: the headline ranking uses gold items only. Silver gives breadth and regression alarms. A variant whose cut model has the family of the silver labeller is flagged on silver rows.
- `score.paired_bootstrap(results, baseline, n=1000, seed)`: the report shows the difference to the baseline with a 90% interval and says "no clear winner" when the interval contains 0.

**Minimum Usable test:** silver labels exist for all gold items; the report shows kappa and recall per category against gold, and at least one category passes or is plainly shown as gold-only; the sample table shows how many items each cell has.
**Anti-bloat:** no third labeller, no label editing by a model, no active-learning code beyond "uncertain first". An empty cell stays empty until history fills it; do not download titles the owner did not watch.

### E4. Methods and the methodology prompt

- Remove the dead `CUT_SYSTEM` from `prompts.py`. Move the four cut constants to `cutprompts.py` (re-exported from `cuts.py` so imports keep working).
- Prompt packs as files `prompts/cuts/<id>.toml` (`id`, `parent`, `axes`, texts). `cutprompts.load(id)`; the run stores the full text in `eval_variants`.
- Methodology v1 (`methodology` field, added after the task line by `serialize_units(note=...)`), a written procedure for removal tasks:
  1. State the test: "a unit matches when ..." with the rule-book text of each asked category.
  2. Find: read in order and list every matching scene: first unit, last unit, category, intensity, the unit that proves it.
  3. Decide: remove scenes at or above the asked intensity. In doubt at intensity 2 or 3: remove (pack axis `strict`) or keep (`lenient`).
  4. Boundaries: whole units only; start at the first unit of the scene; no kept piece shorter than `min_part_s` between two removed scenes.
  5. Continuity: when a removed scene holds a fact that a later kept scene needs, name it in `"notes"`; do not keep the scene.
  6. Check: read the kept units next to each removal again; none may match.
  7. Answer: `"scenes"` (the list of step 2), then `"parts"`. `parse_cut_answer` ignores extra keys, so the format stays compatible. Code checks that `parts` is the complement of the removed `scenes` and records a mismatch.
- Variations are generated, not hand-written: `cuteval/promptgen.py` `expand(base, axes)` over: methodology on/off, `scenes` in the answer on/off, strict/lenient, rule book none/short/full, one worked example yes/no (from an invented `cutbench` fixture, never real captions). `promptgen.paraphrase(pack, alias, n=3)` makes 3 reworded copies of one pack with a local model.
- **Noise floor:** the same variant twice, and its 3 paraphrases, give the spread that is not a real difference. The report shows it; a variant "wins" only above it.
- New methods in `methods.py`:
  - `chunked_carry`: sequential excerpts; each gets the carry note (what is open at the end of the last excerpt); removal decisions are joined by code, no reduce call.
  - `labels`: stage 1 = `labels.silver` scenes (cached per item and rule book, reused for every filter); stage 2 = `methods.cut_from_labels(units, scenes, filter, cfg)`, code only. A typed prompt becomes a filter through one small call `methods.filter_from_prompt(text, categories)`; text it cannot map goes to the `whole` method.
- Screening so the grid stays small: stage A = every variant on the gold items; stage B = the best 4 on the full sample; one axis is changed at a time from the baseline (method first, then pack). `variants.plan_run(budget)` drops what the nightly budget cannot finish in `max_run_nights`.
- Tests: `tests/test_cuteval_methods.py` (carry note passed on, labels-to-cut complement, filter mapping), `tests/test_promptgen.py` (deterministic expansion, ids stable), `tests/test_cutbench.py` still green with `DEFAULT`.

**Minimum Usable test:** on the gold items the report compares `whole`, `chunked_carry` and `labels`, each with methodology off and on (6 rows), with the noise floor printed, and for "remove all violence" names either a winner above the noise floor or "no clear winner".
**Anti-bloat:** at most 5 axes, 12 packs in one run. No prompt optimiser, no model-written methodology. The story-map method stays in `ai/FILM_CUTS_PLAN.md`; when it lands it is one more entry in `methods.py`.

### E5. Coherence judge with bias controls

- `cuteval/judge.py`:
  - `render_cut(units, parts)`: the kept text with a neutral mark at each seam (`--- 42 s removed ---`). No variant id, no model name, no summary or label text written by the cut model.
  - `JUDGE_RUBRIC` (versioned): four scores 0 to 3 with anchors: can a first-time viewer follow; seams (cut mid-thought, dangling reference); pacing and balance; nothing lost that the task did not ask to remove. Each lost point must name a seam number.
  - `judge_single(...)` and `judge_pair(a, b)` for the final two variants. Temperature 0.
- Bias controls, all in code:
  - Blind: `render_cut` strips identity. Order of pairs from a stored seed.
  - Swap: each pair is judged twice with A and B exchanged; two different verdicts count as a tie.
  - Family: `variants.family_of(judge) != family_of(cut model)`; when no other family is available the row is stored with `same_family = 1` and shown apart from the headline.
  - Planted defects: `judge.corrupt(parts, kind)` makes a worse copy by code (cut inside a sentence, drop the last part, drop a random middle part). The judge must rank the copy lower in at least `judge_min_defect_rate` (0.8) of pairs or its scores are not used.
  - Owner calibration: the owner's 1 to 5 scores in `cut_reviews` (paper-cut page of `ai/FILM_CUTS_PLAN.md` 2.11) against the judge; the report shows Spearman's rho and n. Below `judge_min_rho` (0.5) the judge column is shown but not used for ranking.
- Table `eval_judgements(task_id, judge_alias, rubric_version, order_seed, swapped, scores_json, evidence_json, same_family)`.
- The judge never scores adherence when labels exist; adherence is the arithmetic of E1.
- Tests: `tests/test_cuteval_judge.py` (identity stripped, swap logic, planted-defect gate, same-family flag).

**Minimum Usable test:** the judge passes the planted-defect gate on the gold items, and the report shows a coherence column for the E4 variants with the same-family rows marked.
**Anti-bloat:** one judge model, one rubric. No multi-judge panel, no free-text review in the report.

### E6. Vision arm (after #355 proves watched mode on local engines)

- Variant field `vision = true` runs `WatchedBuilder` for YouTube items up to `[cuts.watched] max_video_minutes`; at most `[cut_eval] vision_items_per_run`; check free bytes against `[cuts.watched] min_free_bytes` and the archive quota before each download.
- A describe-prompt variant that asks for `content` labels (the parser `tdt.parse_description` and `_store_labels` already accept them). It changes `tdt.prompt_hash`, so descriptions are built again: count that cost in the budget.
- Films: only a title whose file the owner imported with `utubot media import`. The report gives, per category, recall on films from subtitles alone; that number is the measured size of the "no pictures" limit.
- Evidence split: recall for gold scenes with `evidence = picture` against `speech`, vision off against on.

**Minimum Usable test:** for 3 YouTube gold items the report shows recall on `evidence = picture` scenes with vision off and on, and the engine seconds of each.
**Anti-bloat:** no film download path, no new frame sampler. The model choice for vision is r7 and #355, not this checkpoint.

### E7. Adoption, weekly re-run, export

- What "production default" is:
  - model: the existing `FeatureModels` override for `cuts` and `cuts_vision` (audit in `feature_audit`);
  - prompt pack and removal method: new table `cut_defaults(key, value, changed_ms, changed_by)` read by `CutService` (`prompt_pack`, `removal_method`), with `[cuts]` config values as the fallback.
- `cuteval/adopt.py` `propose(run_id)` returns a proposal only when all hold on gold items: refusals and format errors at most `adopt_max_fail` (0.02); `worst_leak` below 3 for every filter; recall difference to the current default above 0 with the 90% interval and above the noise floor; precision at least `adopt_min_precision` (0.85); engine seconds per video hour at most `adopt_max_cost_ratio` (1.5) times the default; coherence not lower when the judge is calibrated.
- `adopt.apply(proposal, by)` writes the overrides, records before and after, and sends one inbox notice (`inbox.py`) with the numbers and a link to `#/cut-eval`. `adopt.revert(proposal_id)` restores the stored "before". Whether `apply` runs by itself is owner decision 4.
- After a switch: the gold items run again on the next night with the new default; a regression against the stored numbers reverts by itself and reports it.
- Stored cuts: the cache key holds the model and (for a non-default pack) the pack hash, so old cuts stay valid as built. Raise `CUT_BUILD_VERSION` (the existing repair path) only when the old default let an intensity-3 gold scene through.
- Record of each adoption: `fixtures/cuts/CHOICE-<date>.md` (the existing convention): variant ids and numbers only, no titles.
- Weekly run (`[cut_eval] weekly_day`): new history items enter by the seeded order; `drift_share` (0.2) of the budget runs the current default on new items, the rest explores. A new alias in `model_seen`, a new owner category or a new pack file queues a run.
- Export: `utubot cut-eval export --out <file>` writes JSON Lines with variant id, alias, method, pack hash, scores, n, engine seconds and a hash of the item id. No title, no video id, no prompt text. The conduktor collector copies it to `conduktor-analytics/bench/cut-eval/`. Post the summary table on [conduktor #376](https://github.com/evrenesat/conduktor/issues/376) after each adoption.
- Tests: `tests/test_cuteval_adopt.py` (each gate, revert, auto-revert on regression), `tests/test_cuteval_export.py` (no title or id in the output).

**Minimum Usable test:** on the staging backend with mock results, `propose` refuses a variant with one intensity-3 leak and accepts a clean better one; `apply` changes what `CutService` uses for the next cut with no restart; `revert` restores it; the export file contains no title.
**Anti-bloat:** no A/B serving to users, no per-user defaults, no dashboard in conduktor until the export exists.

## 4. Order and dependencies

| Step | Needs | Can run beside |
|---|---|---|
| E0, E1 | nothing | H1 |
| H1 | owner decisions 1 and 2 | E0, E1 |
| H2 | H1; one TV release | E2 |
| E2 | E1; #355's alias list (else baseline alias only) | H2 |
| E3 | E2; H1 for the sample frame | |
| E4 | E2 | E3 |
| E5 | E2; `cut_reviews` from PR #271 for calibration (else planted defects only) | E4 |
| E6 | #355 watched-mode proof | |
| E7 | E3, E4 | |

- Each checkpoint is one pull request with `uv run pytest -q`, `ruff check`, `ruff format --check`, the `DEVLOG.md` entry, and (UI checkpoints) phone and desktop screenshots on live-like data before merge.
- Blocks others: `cutprompts.py` (E2) touches `cuts.py`; land it before or after [PR #352](https://github.com/evrenesat/u-tubot/pull/352) and PR #271, not at the same time.
- Is blocked by: PR #273 for cost per call from `feature_calls`; until then cost comes from the runner's own timing.

## 5. Risks

- **Small gold set.** Six titles give wide intervals. The report prints n and intervals everywhere; adoption needs the interval, not the mean.
- **Circular scores.** A cut model scored against silver labels of its own family looks better than it is. Headline = gold only; family flags on silver.
- **Subtitle-only films.** Picture-only scenes cannot be found. E6 measures the size; it does not hide it.
- **Label anchoring.** Candidate marks carry no category and no intensity, and the miss rate of the candidate pass is measured.
- **Engine contention.** `may_run()` is checked before each call, tasks are grouped by model, and the nightly budget is a hard stop.
- **Privacy.** History sync is off by default, refused by the server without consent, local-only in the runner, and deletable. The export carries hashes only.
