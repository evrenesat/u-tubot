# Custom director's cut by voice (plan)

Status: draft 4, 2027-01-01. Step 1 findings from code and emulator baseline (recorded below).
Scope: one-press custom cut description by voice on the TV (TV microphone; the remote's own mic key belongs to
Google assistant and is not relied on, `ai/VOICE_CONTROL_PLAN.md:102-104`) or phone, coordinated
by a stronger engine, follow-up versions, inbox naming, and extension parity.
Related: `ai/CUT_MODES_PLAN.md`, `ai/FILM_CUTS_PLAN.md`, `ai/CONTRACT.md` ("Director's cuts"),
`ai/BROWSER_EXTENSION_PLAN.md` (parity rule), `ai/VOICE_CONTROL_PLAN.md`.

---

# Part 1: owner plan

## What changes for you

- One press from the player and from a video's menu starts "Describe the cut by voice…"; the TV microphone
  (the remote's own mic key belongs to Google assistant and is not relied on) or the phone microphone records,
  the recognised words are shown in an editable box, and you can say more to add to them before building: a
  further recording appends the new words to the words already shown (never wipes them) on the TV, the phone
  web sheet and the native phone app.
- A described cut goes through a coordinator on a stronger engine: it turns your words into a cut brief
  (keep, drop, target length, order, picture needed), chooses tools (transcript, scene descriptions),
  builds, checks the result against the brief and repairs it once. It asks at most one short question,
  only when a wrong guess would change the cut; the question is shown on the TV, phone and extension cut
  sheets, the build waits for the answer, and if nobody answers before the server's wait limit it proceeds
  with the coordinator's stated default assumption, recorded in the cut. Dismissing cancels the build.
- The coordinator engine has its own setting on the server's model page, separate from the presets,
  named by role (a tier alias), and it ships configured: the Director card is on the model page without
  the owner adding a table, and described cuts run on it out of the box. Its default is chosen by
  measuring the usual `[llm.cuts]` engine and the named stronger local aliases (`glm-5.3-flash`,
  `vision`/`utubot-vision`, and `deepseek-v4.1-flash` where time allows; earlier `heavy`/`heavy-alt`/`light`
  if still served) on described requests in `scripts/cut_bench.py`, reporting quality and time; the
  measured default alias ships in `config.py`, `config.example.toml`, `docs/server.md` and
  `ai-backend/fixtures/cuts/CHOICE-<date>-director.md`.
- A finished cut can be followed up ("shorter", "keep the interview part") from its ready cut on the TV,
  phone or extension; each follow-up is a new version (`cut_version`) linked to its parent and every
  version is kept.
- The ready result goes to the Inbox as something you asked for on purpose (`intentional` true), with the
  owner's description (truncated as today's cut label) or the own-cut name once renamed as its `label`; its
  `title` stays the video title, its `prompt_key` is the cut's root key, and a rename updates existing
  Inbox rows of that cut.

## Assumptions made (reviewer/owner can change)

- Setting: `[llm.cuts_director]` is a configured task `LLMConfig.cuts_director: LLMTask` (not optional
  `None`), feature `cuts_director`, role label "Director (described cuts)", on the existing model
  page/feature override plumbing; presets keep `[llm.cuts]`. Its task defaults are
  `reasoning_effort = "medium"` and `max_tokens = 4000` (the LLMTask defaults applied when the table
  names only `model`); its `model` is the measured director alias shipped as the default in `config.py`
  and `config.example.toml`, so the Director card is always listed on the model page and described cuts
  always run on `cuts_director` without the owner adding a table. There is no `None` task and no
  fallback to `[llm.cuts]`.
- Default engine is selected from a measured `scripts/cut_bench.py` run over described requests, not
  guessed. Checkpoint 3 runs the measurement and records the pick in
  `fixtures/cuts/CHOICE-<date>-director.md`, `config.py`, `config.example.toml` and `docs/server.md`;
  until that run, the shipped default alias is `glm-5.3-flash`, the best-quality local alias in
  `CHOICE-2026-11-29.md`, and checkpoint 3 replaces it with the described-request pick.
- At most one question is part of the coordinator response; no question when the brief is unambiguous. The
  question and its default assumption ride on the cut request card/document, are answered with
  `PUT /v1/cut-requests/{id} {"answer"}` while `state="asking"`, and a timeout proceeds with the default
  after `cuts.question_wait_s` (tunable in `config.py` and `config.example.toml`, default 60 s).
- Each follow-up is a new request with `parent_request_id`, `root_key` and `cut_version`, so every version
  stays stored and replayable under its own cut cache key. The cut document's existing `version` stays
  `CUT_DOC_VERSION` (schema version); the chain version is a distinct key `cut_version`.
- The Inbox item for an intentional described cut carries the additive field `intentional: true` and the
  existing `prompt_key` field set to its `root_key` (null for preset/background cuts and other kinds; the
  contract is updated at checkpoint 6); `title` stays the video title, `label` is the renamed own-cut name
  if set else the prompt truncated to 80 chars, and a rename updates existing Inbox rows for that root.

---

# Part 2: agent plan

## 1. Findings from today's code (Step 1)

### 1.1 The three "Describe" ways

| Path | Entry point | How it works | What works | Failures seen in code |
|---|---|---|---|---|
| "Describe on phone…" (TV) / "Describe the cut…" (tablet) | `UtubotMenu.showCutsDialog` -> `describeOnPhone` (`UtubotMenu.java:936`) -> `UtubotCutQrView` | Creates `cut_requests` row with `await_prompt=true` (`waiting`). TV shows QR/address to `/cuts/{id}`; touch sheet (`UtubotCutQrView.buildTouchSheet`) types text or opens browser sheet. Phone sheet (`web/ui/js/pages/cuts.js`) has text box + `Speak` mic (`MediaRecorder`/`getUserMedia`) -> `POST /v1/speech`, text lands in editable box; Build -> `PUT /v1/cut-requests/{id}`. | Waiting request, QR, phone typed and phone voice upload work when speech configured and browser can record. | No speech engine: "Speech is not configured on this server; type the cut instead."; no browser recorder/mic; empty recording "No speech heard"; speech engine busy/failed (`speech.py` MSG_BUSY/MSG_FAILED); cut engine busy (`LLMError` -> "The model service is busy; try again."); no captions (`needs_transcript` / transcript wait); empty prompt validation. |
| "Describe by voice…" (TV) | `UtubotMenu.describeByVoice` (`UtubotMenu.java:955`) -> `UtubotCutSpeechView` | `UtubotSpeechInput.describe` captures TV mic via `AudioCapture` (`AudioRecord`, 16 kHz mono PCM; sources `VOICE_RECOGNITION` then `DEFAULT` then `MIC`), 120 s cap and `DESCRIBE_END_SILENCE_MS=4000`; uploads WAV to `POST /v1/speech`; sheet shows editable transcript; Use calls `POST /v1/videos/{id}/cuts {"prompt"}`. | Reachable from cuts menu, which opens from video menu (`UtubotMenu.java:87`), player (`UtubotCutController.java:463`) and film details; transcript edit/re-record works. | No usable TV mic/permission (`ERROR_NO_MIC`: "This TV has no usable microphone; type the description."); silent recording (`ERROR_EMPTY`); speech busy/failed; silence gate ends early/no speech; no captions; engine busy; sheet cancels capture on detach/hidden. |
| Phone sheet voice (web UI) | `cuts.js` `micButton` on waiting cut sheet | `getUserMedia` + `MediaRecorder` -> multipart `POST /v1/speech` -> appends text to description box; Build sends prompt. | Works on the phone browser cut sheet; text editable before build. | Same speech failures; browser permission/no MediaRecorder; upload/network error. |

The native phone app has voice capture plumbing (`phone/.../voice/PromptRecorder.kt`, `UtubotApi.speech`)
but no cut-request UI/routes, so today its microphone is not wired to cuts.

There is no one-press entry from the player/video menu directly to voice: it is a row inside the cuts menu
("Describe by voice…"), and on TV "Describe on phone…" only opens a QR waiting sheet; phone voice lives on
the browser sheet. Emulator check: `adb` and AVDs `tv`, `tablet` exist on this host, but no emulator instance
was running at write time. The emulator baseline was run on the `tv` AVD with
`scripts/emulator_mock_backend.py` (and its `/v1/speech` and `/__mock/cuts?fail=` controls) and its findings
are recorded in section 1.7 below.

### 1.2 Current described-cut build

- A prompt is stored on `cut_requests.prompt`; `CutService._instruction` returns it as the task text
  (`cuts.py:3786`). `CutService._label` returns `row["prompt"]` for described cuts (`cuts.py:3815`), and
  `cut_document` stores it as `label[:80]` (`cuts.py:1425`). `cuts_model` uses `[llm.cuts]` (`cuts.py:108`).
- Quick path: one transcript-only model pass with `[llm.cuts]` (`CUT_SYSTEM`, no reasoning effort by
  default), `parse_cut_answer`, optional target from `parse_length_intent`, `finalize_parts`. There is no
  coordinator/brief, no tool choice, no check against the owner's words, and no semantic result-vs-brief
  repair. Both Quick and Watched have a format repair round and a target-length retry; Quick also has a
  rank retry (`choose_problem`), Watched does not.
- Watched path (`watch/service.py`) does have scene descriptions via `[llm.cuts_vision]` and an editor
  pass on `[llm.cuts]`, but still no brief/coordinator, no result-vs-brief check, and picture is chosen by
  mode rather than by what the words need. Its `_ask_watched` (`watch/service.py:612`) has the same
  format repair round and target-length retry as Quick; Quick's `_ask_parsed`/`_ask_parts`
  (`cuts.py:4071`, `cuts.py:4140`) perform one format repair and one target-length retry (plus Quick's
  rank retry); neither path checks the result semantically against the owner's brief.
- "Your cuts" (`cuts.py` `own_cuts`, `rename_own_cut`) keys described cuts by `prompt_key` and keeps a
  name from the first words; it does not keep versions or follow-ups. A follow-up prompt today creates a
  separate description, not a version of the finished cut.

### 1.3 Failures and gaps to cover

- Nothing heard: speech empty/silence gate (`ERROR_EMPTY`, MSG_EMPTY) and TV `ERROR_NO_MIC`.
- Engine busy: speech MSG_BUSY; cut `LLMError` message; coordinator must say its own busy reason.
- No captions: `needs_transcript`, transcript wait, "This transcript has no timed speech to cut."
- No picture data: Quick ignores picture; Watched unavailable without `[llm.cuts_vision]`/Pillow or fails
  on download/describe and offers Quick (the server's real wording is `NOT_CONFIGURED`, `NOT_INSTALLED`,
  `Watched could not describe the video: ... Use Quick instead.` or `This video has no speech or picture
  to cut.`; the mock's `fail=no_picture` stages the last of these). Coordinator choosing picture tool must
  handle absent picture with a plain reason and fall back to transcript when the brief allows it.
- Inbox today (`cuts.py:_finish` -> `inbox.add`) uses `KIND_CUT` with `title` = the video title and
  `label` = `doc["label"]`; for described cuts `_label` returns the prompt (`cuts.py:3815`) and
  `cut_document` truncates it to 80 chars (`cuts.py:1425`), so the label already carries the owner's
  description (truncated). Only the renamed own-cut name (`cut_names`) is unused, `prompt_key` is null for
  cuts (`inbox.py:149`, `ai/CONTRACT.md:1184`), `title` is the video title, and described cuts are not
  marked as "asked for on purpose" differently from presets.
- No coordinator engine setting, no measured default in `scripts/cut_bench.py`, no follow-up versions.

### 1.4 Question wire, client surfaces and waiting/default behavior

- Wire fields: a cut request in state `asking` carries `question = {"text": "<one short question>",
  "default": "<the assumption the coordinator will use if unanswered>"}` on the `GET /v1/cuts/{id}` /
  `GET /v1/cut-requests` card. The finished cut document carries
  `question = {"text": "...", "answer": "...", "answered_by": "owner"|"default"}` (or `null` when no
  question was asked). DB columns on `cut_requests` are additive: `question`, `question_default`,
  `question_answer`, `question_expires_at`, all nullable/defaulted; `question` is cleared or marked
  answered once resumed. The coordinator response may contain at most one question; a second is refused
  and reported as a plain coordinator failure.
- Answer route: `PUT /v1/cut-requests/{id}` accepts `{"answer": "<words>"}` while `state="asking"`
  (not a `prompt`; `409` otherwise, empty answer refused); it stores `question_answer`, records
  `answered_by="owner"` and resumes the build (`state="building"`). `DELETE /v1/cut-requests/{id}`
  dismisses and cancels an asking request. Clients poll `GET /v1/cuts/{id}` while `asking`; the answer
  does not create a new request or re-queue the job.
- Waiting/default behavior: the build waits in `asking` for the owner's answer, bounded by
  `cuts.question_wait_s` (a tunable in `config.py` `CutsConfig`, default 60 s, with its comment and
  example in `config.example.toml`, not a magic number). On timeout the coordinator proceeds with
  `question.default`, marks `answered_by="default"` and writes that assumption into the cut's summary;
  dismissing cancels without a cut. No build proceeds silently before the wait limit.
- Client surfaces: TV cut sheet (`UtubotCutSpeechView` / cut follower sheet) shows the question and an
  editable answer box (text plus TV microphone voice), phone web cut sheet (`cuts.js`) shows the question
  and answer box with its mic, the native phone app cut sheet shows the question and answer box, and the
  extension Cut tab shows the question and text answer box (no microphone per `cut-speech`). Every
  surface sends `PUT /v1/cut-requests/{id} {"answer"}` and shows the resumed build or the timeout
  default.
- Tests: backend tests for the question card/document fields, answer route and `409`/empty refusals,
  timeout default recorded in the summary, dismiss cancellation and second-question refusal; Java unit
  and web/extension JS tests for showing the question, sending the answer and the asking state.

### 1.5 Follow-up version wire, parent context, DB identity, routes and client entry points

- DB identity (additive columns on `cut_requests`, nullable/defaulted): `parent_request_id TEXT`,
  `root_key TEXT`, `cut_version INTEGER NOT NULL DEFAULT 1`, and `brief TEXT` (the coordinator brief as
  JSON, nullable). A standalone described cut has `root_key = prompt_key(prompt)` and `cut_version = 1`
  (so existing prompt-key behavior stays compatible); a preset root uses `root_key = "preset:<preset_id>"`.
  A follow-up names a ready parent request with `parent_request_id`; the server sets `root_key` to the
  parent's `root_key` (falling back to the parent's `prompt_key` or preset root for old rows),
  `cut_version = parent.cut_version + 1`, and never creates a separate root description. `cut_names`
  renaming is keyed by `root_key` (same value as `prompt_key` for standalone descriptions), so a rename
  covers every version of that cut group.
- Parent lookup and refusal (`POST /v1/videos/{id}/cuts` with `parent_request_id`): the server loads the
  parent `cut_requests` row by id for the caller's user. A missing/unknown parent or another user's parent
  answers `404 {"error":"No such cut request."}` (no other user's existence leaked); a parent whose
  `video_id` differs from the target video answers `400 {"error":"The parent cut belongs to another video."}`;
  a parent whose `state != "ready"` answers `400 {"error":"The parent cut is not ready yet."}`. The parent
  must have its ready cut document.
- Coordinator parent context: the follow-up passes the parent's prompt, parent brief (from `cut_requests.brief`
  or the cut document's additive `brief`; for old rows derived from the parent prompt and the ready cut's
  `parts`, `kept_ms`, `target_s`, `label` and `summary`) and the parent's ready cut parts into the
  coordinator, so "shorter" or "keep the interview part" modifies that cut (e.g. tightening the target or
  restoring parent dropped transcript ranges when the transcript still holds them). A standalone
  description has no parent context and builds a fresh brief.
- Wire shape: `POST /v1/videos/{id}/cuts` accepts optional `parent_request_id` alongside `prompt` (and
  `mode`); the request card from `GET /v1/cuts/{id}` / `GET /v1/cut-requests` and the cut document add
  `parent_request_id`, `root_key`, `cut_version` (plus `parent_cut_key` on the document, and the additive
  cut document `brief`). The cut document's existing `"version": CUT_DOC_VERSION` stays the document schema
  version (`cuts.py:153,1421`, `ai/CONTRACT.md:820`); the chain version is `cut_version`, never `version`.
  `GET /v1/own-cuts` groups entries by `root_key` and stays additive: each entry keeps the old top-level
  fields (`key` = `root_key`, `name`, `prompt`, `state`, `request_id`, `video_id`, `titles`, `updated_at`,
  and `title`/`duration_s`/`stage`/`progress`/`ahead`/`error`/`mode`/`kept_s`/`parts`/`cut` when present)
  for the newest version so `UtubotOwnCutsMenu.java` and `web/ui/js/pages/cuts.js` keep working before
  their update, and adds `versions` newest-first `[{request_id, cut_version, parent_request_id, prompt,
  state, cut}]`; with `video_id`, the same grouping applies to `cuts` and `elsewhere`. `PUT
  /v1/own-cuts/{key}` renames the root group. `POST /v1/videos/{id}/own-cuts` keeps building the root
  description as `cut_version = 1`.
- Cache/identity rules: the prompt cache key stays `(video, prompt key, sha256 of prompt content,
  language)` per `ai-backend/AGENTS.md`. The cut cache key for a described version includes `root_key`,
  `cut_version`, the prompt content hash, model and source/transcript identity, so every version has its
  own `cuts.cache_key` row and `cut_requests.cut_key`; a follow-up never joins or overwrites the parent's
  cut or its cache key (the `_active_same` join must include the version identity), and older versions stay
  stored and replayable.
- Inbox marking, naming and rename propagation: an intentional described cut (standalone or follow-up
  requested by the owner's prompt) writes an Inbox row with additive `intentional: true` and `prompt_key`
  = its `root_key` (existing field; preset/background cuts and other kinds keep null; the contract's
  Inbox `prompt_key` rule is updated at checkpoint 6 to say summary prompt key or described-cut root_key,
  null otherwise, and old clients ignore the additive `intentional`). Its `title` stays the video title
  (never renamed); its `label` is the name: the root group's renamed own-cut name (`cut_names`) if set,
  else the prompt truncated to 80 chars. `PUT /v1/own-cuts/{key}` updates `cut_names` for the root and
  also updates existing Inbox rows of that user with `kind=cut` and `prompt_key=key` (`label` becomes the
  new name, or returns to the truncated prompt when cleared); future ready versions use the name. Each
  ready version writes its own Inbox row (`result_id` = its request id).
- Client entry points: TV ready cut sheet / player cut controls and film cut sheet add "Follow up…" which
  opens the same voice/text description flow carrying `parent_request_id` and lists versions; phone web
  cut sheet ready result and "Your cuts" list add "Follow up…" with `parent_request_id` and a version
  list; native phone app cut sheet adds the same; extension Cut tab ready cut and version list adds a
  text "Follow up…" sending `parent_request_id`.
- Tests: backend tests for parent/version columns and chain (`cut_version` increments, `root_key`
  inherited, parent `404` missing/another user, `400` another video/not ready), parent context passed
  into the coordinator, distinct cut cache keys and no overwrite, `own_cuts` additive top-level fields
  and grouped versions, rename across versions and Inbox rename propagation, and intentional Inbox naming
  (`intentional`, `prompt_key`, title vs label); Java unit, web JS and extension tests for the "Follow
  up…" entry sending `parent_request_id` and rendering the version list; emulator happy-path follow-up in
  checkpoint 6.

### 1.6 Coordinator engine setting, model page and measured default

- Config and plumbing: `LLMConfig.cuts_director: LLMTask = LLMTask(model=<measured director alias>,
  reasoning_effort="medium", max_tokens=4000, feature="cuts_director")` is a configured task, never
  optional `None`. The shipped `model` is the measured director alias recorded in
  `fixtures/cuts/CHOICE-<date>-director.md` (until the described measurement runs, `glm-5.3-flash` from
  `CHOICE-2026-11-29.md`; checkpoint 3 replaces it with the measured pick); `reasoning_effort = "medium"`
  and `max_tokens = 4000` are its LLMTask defaults, so an owner's `[llm.cuts_director]` table that names
  only `model` keeps them. `FEATURE_KEYS` gains `"cuts_director"`; `_tag_features` tags the configured
  `cuts_director` task with feature `"cuts_director"`; `feature_model` / `feature_fallback` /
  `feature_configured` cover it through `FEATURE_KEYS`. Because the task is configured out of the box,
  the model page lists the Director card and `feature_configured("cuts_director")` is true without the
  owner adding a table; described cuts always run on `cuts_director`, with no fallback to `[llm.cuts]`.
  `admin.js` adds `FEATURE_LABELS["cuts_director"] = "Director (described cuts)"` and
  `FEATURE_HINTS["cuts_director"] = "Coordinating described cuts: brief, tools, build, check and repair."`.
  `config.example.toml` ships the configured `[llm.cuts_director]` table (`model = "<measured alias>"`,
  `reasoning_effort = "medium"`, `max_tokens = 4000`, measurement source) and `[cuts] question_wait_s = 60`.
  `docs/server.md` adds `[llm.cuts_director]` to the `[llm]` task list and Director's cuts "Choosing the
  model", adds `question_wait_s` to the `[cuts]` paragraph, and names the feature on the model page.
  `ai/CONTRACT.md` adds `cuts_director` to the feature list (`FEATURE_KEYS` paragraph; listed as a
  configured task like `summary`/`answer`, not only once configured) and to feature model resolution at
  checkpoint 6.
- Measured default: run `ai-backend/scripts/cut_bench.py` (the actual runner behind `utubot/cutbench.py`)
  against the usual `[llm.cuts]` alias (today `utubot-local`: Bonsai on XTX, Ornith on Mac fallback) and
  the named stronger local candidate aliases from `ai-backend/fixtures/cuts/CHOICE-2026-11-29.md`:
  `glm-5.3-flash` (GLM 5.3 Flash, Mac oMLX; best hand-marked score +0.801 but ~2.5x slower and heavy
  memory), `vision` / `utubot-vision` (Ornith-1.5 35B, Mac oMLX; fast, already loaded, score +0.658) and
  `deepseek-v4.1-flash` (DeepSeek V4.1 Flash, Mac oMLX; thinking cannot be switched off, so measure only
  if the time is acceptable), plus earlier `heavy` / `heavy-alt` / `light` if the gateway still serves
  them. The cloud `utubot` (Lithos) alias is reference only with `--allow-cloud`, never a default (owner
  local rule). The bench measures described requests with the coordinator task defaults (`medium` reasoning,
  `max_tokens` 4000) and reports quality and time; the pick is recorded in
  `ai-backend/fixtures/cuts/CHOICE-<date>-director.md`, `config.py`, `config.example.toml` and
  `docs/server.md`. The measured default ships as the configured `cuts_director` task (see above), not
  as a commented example the owner must add.
- Script/report update: `ai-backend/src/utubot/cutbench.py` adds described-request fixtures (prompt
  descriptions with hand-marked must-keep/must-skip spans and brief expectations) and a scorer for the
  coordinator brief/build/check/repair path reusing `cut_brief.py`'s prompts and parsers; `ai-backend/scripts/cut_bench.py`
  gains a described-request mode (e.g. `--described`) and task options for the coordinator task (alias,
  reasoning, max_tokens) so it can run described requests, compares usual vs stronger engines, and
  writes the quality/time JSON report.
- Tests: `ai-backend/tests/test_feature.py` covers `cuts_director` always listed/configured out of the box
  with its task defaults, feature override and reset, unknown feature refusal, alias validation;
  `ai-backend/tests/test_config.py` covers `cuts_director` feature tagging and `question_wait_s`
  validation; `ai-backend/tests/test_cutbench.py` covers described fixtures/scorer/report.

## 2. Library survey (reuse, no new runtime dependency expected)

| Existing piece | What it gives | Use in this work |
|---|---|---|
| `llm.py` (`LLMTask`, `LLMClient`, `effective_model`, `chain`, `features.override_for`, `STUDIO_RECORDER`, session affinity, cost/time) | Per-task alias/provider/reasoning/max_tokens/fallback; feature override on model page; measured calls and studio recorder plumbing | New `[llm.cuts_director]` task/feature, coordinator calls with own model and reasoning; record quality/time |
| `studio.py` (`Studio`, `step`; `cuts.py:58` imports `Studio, step`) | Studio steps, call recording, run/cost/time attribution | Coordinator steps and measured coordinator calls |
| `cut_brief.py` on `origin/main` (UTB-3870 / PR #1180: `CutBrief`, `BRIEF_SYSTEM`, `CHECK_SYSTEM`, `parse_brief`, `brief_messages`, `brief_instruction`, `check_messages`, `parse_check`) | Pure brief/check module (no model call, no DB, no `cuts.py` import): parses and validates the brief JSON, builds the brief/check messages and parses the check answer | Reuse directly in the coordinator and the bench scorer instead of writing a second brief/check implementation in `cuts.py`; keep the shipped prompts and parsers the same in code and bench |
| `config.py` (`FEATURE_KEYS`, `CutsConfig`, `LLMConfig._tag_features`, model settings catalog) | Role/tier task config, feature tagging, validation, settings page metadata | Add `cuts_director` role alias/task, `FEATURE_KEYS` and tagging, `cuts.question_wait_s`, default selection/report, validation |
| `admin.js` (`FEATURE_LABELS`, `FEATURE_HINTS`) | Model page feature cards and role labels | Add "Director (described cuts)" label/hint for `cuts_director` |
| `cuts.py` (`CutEngine`, `build_units`, `serialize_units`, `parse_cut_answer`, `finalize_parts`, `cut_document`, `CutService`, cache keys, `_finish`, inbox) | Transcript units, cut document, cache, jobs, inbox | Brief/tool/build/check/repair pipeline, parent context, follow-up request chain, own-cut naming |
| `utubot/cutbench.py` (`BenchTranscript`, `BenchRequest`, scorer over `build_units`->model->`finalize_parts`) | Offline fixtures and quality/time measurement | Add described requests/fixtures and coordinator scorer; measure usual vs stronger engine; report quality and time |
| `scripts/cut_bench.py` (runner over `utubot/cutbench.py`; CLI options, gateway calls, JSON report) | Actual offline bench runner, `--model`, max_tokens/reasoning flags, real-db option | Add `--described` described-request mode, coordinator task options, quality/time report |
| `watch/describe.py`, `watch/join.py`, `watch/service.py` | Scene descriptions/TDT, watched serialization, vision task, editor retries | Picture tool and scene evidence for coordinator when picture needed |
| `speech.py`, `UtubotSpeechInput`, `AudioCapture`, `UtubotSilenceGate`, `UtubotCutSpeechView`, `UtubotCutQrView`, `cuts.js` mic | Speech upload, TV/phone recording, editable transcript, silence gate | One-press voice entry, correction by speaking more, phone/TV parity |
| `inbox.py` (`KIND_CUT`, `InboxService.add`) | Inbox result rows with `prompt_key`, `title`, `label` | Inbox item marked intentional, named by owner words / own-cut name, rename propagation |
| `phone/.../voice/PromptRecorder.kt`, `UtubotApi.speech`, `phone` app shell | Phone native microphone and `/v1/speech` | Phone app microphone path (parity with web/TV) |
| `prompts.py` (`PromptStore`, `own_cut_presets`) | Saved presets and own-cut presets | Keep presets separate from director role; version names |
| Pydantic/JSON/httpx already in backend | Validation and HTTP | Brief/question schemas; no new library needed unless a schema validator proves useful |

Extension parity: add a parity row in `ai/BROWSER_EXTENSION_PLAN.md` section 3 (custom cut by voice /
coordinator); until the Cut tab lands (R2 of `plans/extension-later.md`, old plan checkpoint 16; not
checkpoint 18, which is the Android pass/parity audit) the extension side is the row, and the extension
uses text description, the question answer box and the version list in its Cut tab when it lands (it has
no microphone UI per the existing `cut-speech` row). The existing `cut-model` row is updated to the same
Cut tab timing (checkpoint 16 / R2) and the `custom-cut-voice` row names the Inbox `intentional` and
`prompt_key` root-key fields that the contract updates at checkpoint 6.

## 3. Build checkpoints

1. **Emulator + baseline check**: run the three Describe paths on emulator with mock backend and record
   what works/fails (nothing heard, speech busy, no captions, no picture), extending the mock backend for
   `/v1/speech` if needed. Commit findings to DEVLOG/plan. Baseline findings are in section 1.7; this
   checkpoint repeats the walk against the built checkpoints' changes.
2. **Coordinator engine + brief/tools/build/check/repair** in `cuts.py`: add `[llm.cuts_director]` as a
   configured task (not optional; shipped measured default alias, task defaults `medium`/4000),
   `FEATURE_KEYS`/`_tag_features`, `admin.js` labels/hints, configured `config.example.toml` table,
   `docs/server.md` feature/model docs, contract feature list; add `cuts.question_wait_s` in `config.py` and
   `config.example.toml`; reuse `ai-backend/src/utubot/cut_brief.py` (`CutBrief`, `BRIEF_SYSTEM`,
   `CHECK_SYSTEM`, `parse_brief`, `brief_messages`, `brief_instruction`, `check_messages`, `parse_check`)
   for the brief and check instead of a second implementation inside `cuts.py`; described requests only run
   coordinator (presets unchanged); brief has keep/drop/target/order/picture_needed; tool choice transcript/scene;
   build via existing cut engine; check against brief and repair once; at most one optional question with
   the 1.4 wire fields, answer route, `asking` wait/timeout-default/dismiss behavior and client surfaces;
   failures plain. Add feature override/validation tests and coordinator tests.
3. **Measured default in `scripts/cut_bench.py`**: add described-request fixtures/scorer in `cutbench.py`
   reusing `cut_brief.py`'s prompts/parsers and `--described`/coordinator task options in
   `scripts/cut_bench.py`, run usual vs stronger candidate aliases, report quality/time in JSON and
   `fixtures/cuts/CHOICE-<date>-director.md`, set the shipped default alias in `config.py`,
   `config.example.toml` and `docs/server.md`; tests for scorer/report.
4. **Follow-up versions + inbox naming**: implement the 1.5 parent/version columns (`parent_request_id`,
   `root_key`, `cut_version`, `brief`), parent lookup with `404`/`400` refusals, coordinator parent context,
   routes, additive `own-cuts` top-level fields + `versions` groups, cache/identity rules and client entry
   points, "shorter"/"keep the interview part" paths, keep every version; Inbox item uses `intentional`,
   `prompt_key` root_key, `title` video title and `label` described name/own-cut name, rename updates
   existing Inbox rows; tests.
5. **One-press voice from player and video menu + phone mic**: add direct player/menu entry, TV mic and
   phone (web + native app) recording, recognised text shown in an editable box, and corrected by saying
   more: each further recording appends the new words to the shown transcript (never replaces/clears it)
   on TV, phone web and native phone; plus the question answer and follow-up entry surfaces; failures
   surfaced; tests (Java unit + backend tests) cover the append behavior on TV and phone web/native.
6. **Contract/docs + parity + verification**: update `ai/CONTRACT.md` endpoints/fields (question, answer,
   parent/`cut_version`, brief, Inbox `intentional` and `prompt_key` for described cuts, feature
   `cuts_director`), extension parity rows (`custom-cut-voice`, `cut-model` at checkpoint 16/R2), DEVLOG;
   run `cd ai-backend && uv run pytest -q` and `sh scripts/check.sh --base origin/main --heavy`; emulator
   happy-path/failure checks.

## 4. Risks

- Stronger engine can be slower/busy; coordinator must fail gracefully and never silently change presets.
- Picture tool needs `[llm.cuts_vision]` and watched extra; absent picture must be handled without
  pretending to see it.
- Bench fixtures are invented; measurement must report both quality and time and be repeatable offline.
- Version chain must not overwrite older cuts; cache keys need `root_key`/`cut_version` identity and the
  cut document's schema `version` stays untouched.
- Voice correction flow must preserve the transcript box on TV/phone and never send before confirmation;
  a further recording appends to the shown words on every surface instead of wiping them.
- Emulator baseline findings in section 1.7 must stay valid after checkpoint 1 re-runs the walk on the
  built changes.
