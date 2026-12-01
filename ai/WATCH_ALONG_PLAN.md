# Watch-along personas, voices, MCP and room profiles: agent plan

Status: draft, revision 2, 2 December 2026 (adds watching depth, the pre-watch and live strategies, warm context,
engine roles and the version 1 / version 2 trajectory). Nothing here is implemented. It waits for the owner's decisions
in [WATCH_ALONG_OWNER.md](WATCH_ALONG_OWNER.md); this document assumes the recommended option of each.
Record: UTB-651; parts UTB-652 (watch-along), UTB-653 (voices), UTB-654 (MCP), UTB-655 (room profiles).
Related: [CONTRACT.md](CONTRACT.md) ("Screen state, frame and asks", "Phone research", "Cut modes: Quick and Watched",
"Voice control", "Feature models", "Clients"), [CUT_MODES_PLAN.md](CUT_MODES_PLAN.md), [VOICE_CONTROL_PLAN.md](VOICE_CONTROL_PLAN.md),
`ai/COMPANION_OWNER.md` and `ai/COMPANION_PLAN.md` on branch `plan/companion-v2` (approved 30 November, not on `main`),
[BROWSER_EXTENSION_PLAN.md](BROWSER_EXTENSION_PLAN.md), the phone app on branch `phone-mic`,
[#435](https://github.com/evrenesat/u-tubot/pull/435) (merged), [#436](https://github.com/evrenesat/u-tubot/pull/436) (open).

Scope: (a) a **watch loop** with an adjustable **depth** and two **strategies** (pre-watch, live) that keeps a **warm
context** per session; (b) **personas** with versions; (c) **engine roles** with per-role routing, cost and latency;
(d) **voices**, built-in and cloned; (e) one **tool registry** for an in-app assistant and one **MCP server**;
(f) **rooms, profiles, guest attribution** and the fields for speaker identification; (g) **interests**.

Naming: the package `ai-backend/src/utubot/watch/` already exists (the Watched cut). New code goes to
`ai-backend/src/utubot/watchalong/`, config table `[watchalong]`, feature flag `features.watchalong`.

---

## 1. Facts checked (repository state at `4d0a1f53`, and the named branches)

- **Screen state.** `POST /v1/device/screen` stores one row per device and the last 50 (`screens.py`: `validate_state`,
  `ScreenStore.save/latest/history/wait`). The TV sends on each change after about 1 s and every 30 s while the player
  runs (`ai/CONTRACT.md`, "Screen state, frame and asks (addendum, UTB-605)").
- **Single frames.** `ScreenFrames` (`screens.py`): a YouTube frame needs a stream lookup through `YoutubeGate` (class
  `media`, paced), position rounded down to 5 s, at most `frame_max_concurrent` (2) ffmpeg runs, a 64 MB cache. A film
  frame reads only the first `frame_film_max_bytes` (256 MiB) of the stream and refuses HLS and DASH.
- **The image pipeline of Watched cuts** (`ai-backend/src/utubot/watch/`, adapted from `evrenesat/r2t4`):
  `video.py` `ensure_video` keeps one small video-only copy per video (360-line selector, one gated download, media
  archive, `max_video_minutes` 90); `grids.py` `build_grid_plan` finds shot cuts, makes chunks of `min_chunk_s` 4 to
  `max_chunk_s` 15 s (quiet stretches up to 45 s) and writes one 2x2 grid per chunk, at most `max_grids` 240;
  `frame_selector.py` picks four frames per chunk from a 128 px, 2 fps analysis; `describe.py` `describe_scenes` sends
  one vision request per grid with a bounded memory (`memory.py`: last 3 windows' transcript lines, last 2 visual
  summaries), returns `{visual_summary, kind, on_screen_text, same_as_previous}`, writes each finished segment to the
  cache, and resumes from `existing_tdt`; it takes `should_stop`, `yield_check` and `on_segment`. Results are cached in
  `video_scenes` and `scene_descriptions` (keyed by video hash, settings key, model, prompt hash, transcript hash).
  `describe.py` and `service.py` call the model with `priority=INTERACTIVE`. `film.py` downloads a film release the TV
  names into a bounded cache. Planning numbers in `[cuts.watched]`: `eta_grids_per_minute` 3.5, `eta_s_per_grid` 14.
- **Transcripts.** `TranscriptService.cached(video_id)` returns segments `(start, end, text)` (`transcripts.py`).
  `ResearchService._transcript_near` (`research.py`) takes lines with `abs(start - position) <= 90`, so it includes
  lines **after** the position; it runs only for `screen == "player"` with a `video_id`. Films have no transcript there.
- **Research.** `ResearchService.submit/run_one`: quick and accurate, steps context, vision, search, read, write; cache;
  at most 4 active tasks per user; `priority=INTERACTIVE`. #436 adds documents, `research_sessions`, follow-ups
  (`parent_id`) and server speech (`GET /v1/me/research/{id}/speech`, `[research] tts_*`).
- **Model calls.** `llm.py` has two priorities, `INTERACTIVE` and `BACKGROUND`, inside the backend's own queue. It has
  no streaming call, so the backend cannot measure time to first token today.
- **Feature models.** A feature key runs on an alias: config default, admin override in `feature_models`, each call's
  wall time, tokens and cost in `feature_calls`, with median and p90 on `GET /v1/admin/features` (`feature.py`,
  `ai/CONTRACT.md` "Feature models"). The switch is effective on the next call.
- **Model gateway (modelgate `README.md`).** Aliases; engine class `local` or `cloud`; `403 cloud_not_allowed` without
  `allow_cloud`; `<model>:cloud-fallback` variants try the local chain first; `allow_cloud`, `cloud_fallback`, budgets
  and `per_client_rpm` are file-only policy; an engine queue is FIFO with `max_queue` and `queue_timeout_s` (the README
  names no priority between clients); usage reports cached prompt tokens (`prompt_tokens_details.cached_tokens`);
  metrics have latency, TTFT and queue-wait histograms; `POST /v1/audio/transcriptions` exists with an `stt` alias; the
  README names no speech-synthesis route. Local engines: the XTX machine (24 GB GPU, about 2.2 GB free with the model
  loaded per `docs/engines-observed.md`) and the Mac Studio (oMLX).
- **Server speech engine.** KittenTTS Nano on the XTX machine, CPU, English only, eight voices, no cloning, one
  synthesis at a time (evreniops `infra/services/kitten-tts/README.md`).
- **Accounts.** Everything is keyed by `user` (`auth.py`, `users.toml`); a device token belongs to one user. No
  profile, room or guest concept. Settings have scopes `user` and `device` (`settingsschema.py`).
- **Voice.** `device_voice`, `user_voice`, `voice_commands` (`voice.py`). The live server `realtime/` is not deployed.
- **Phone app (branch `phone-mic`).** `phone/app/src/main/java/dev/utubot/phone/`: `shell/Shell.kt` (WebView around
  `/phone/`, bridge `UtubotNative`), `voice/VoiceLoop.kt` (the transcript goes to the page), `voice/WakeWordDetector.kt`
  (Porcupine), `voice/AndroidSpeaker.kt`, `voice/VoiceService.kt`.
- **MCP.** No MCP code or dependency in `ai-backend/`.
- **Tests.** `scripts/happy_path.sh`, `scripts/emulator_mock_backend.py`; tests never contact a real service.

---

## 2. Shape

```
TV / extension ─ POST /v1/device/screen ─► screen_state ──► WatchSession (one per room session)
                                                              │ playhead, seen_until_s
   PRE-WATCH job (background, chunks ahead of the playhead)   ▼            LIVE feeder (as the playhead moves)
   transcript + cached/new scene descriptions ──► context_items (position-stamped, append-only) ◄── captions + frames
   planner ──► plan_items (remarks at positions)              │
                                                              ▼ visible(playhead): the only reader
                              warm prefix (persona + video facts + items up to the playhead) ──► talker
                                                              │ remark / answer            ▲ question (voice or text)
phone page ◄─ GET /v1/me/watch/events ◄── utterances ◄── schedule ◄── speech (tts role)    │
phone page ── POST /v1/me/assistant ──► ToolRegistry ◄── MCP server                        │
```

One process, the existing backend. No new service in version 1. Flag `[watchalong] enabled` (default `false`).

---

## 3. Data model (all additive; `user` stays the account key)

```
profiles(id TEXT PK, user, name, language, avatar, pin_hash, profiling INTEGER DEFAULT 1, is_default, created_at, archived_at)
profile_voiceprints(id PK, profile_id, engine, dim, vector BLOB, samples, consent_version, consented_at, created_at)
rooms(id TEXT PK, user, name, created_at)
room_devices(room_id, device_id, role, PRIMARY KEY(room_id, device_id))          -- screen | controller
room_sessions(id TEXT PK, room_id, user, active_profile_id, guest INTEGER DEFAULT 0, guest_label,
              persona_id, persona_version, state,          -- off | watching | quiet
              depth, strategy, strategy_used,              -- overrides; what "auto" resolved to
              talk_delta INTEGER DEFAULT 0, quiet_until, subject_key, seen_until_s REAL, started_by_device,
              switched_by, started_at, ended_at)
personas(id TEXT PK, user, owner_profile_id, slug, name, category, description, system_prompt, traits_json, voice_id,
         research_json, talkativeness INTEGER, cooldown_s INTEGER, language,
         depth TEXT,                                        -- listen | glance | follow | next_to_me
         strategy TEXT,                                     -- auto | prewatch | live
         roles_json,                                        -- optional alias per role; empty = the server's role alias
         builtin INTEGER DEFAULT 0, version INTEGER, created_at, updated_at, archived_at, UNIQUE(user, slug))
persona_versions(persona_id, version, body_json, changed_by_kind, changed_by_id, source, utterance_id, summary,
                 created_at, PRIMARY KEY(persona_id, version))                    -- append only
voices(id TEXT PK, user, name, category, kind, engine, engine_voice, languages_json, status, sample_path,
       sample_sha256, sample_seconds, consent_kind, consent_path, consent_profile_id, consented_at, created_at, deleted_at)
context_items(id INTEGER PK AUTOINCREMENT, subject_key, kind,     -- caption | scene | digest | key_moment | fact
              start_s REAL, end_s REAL, knows_until_s REAL NOT NULL, text, source, settings_key, created_at)
plan_items(id INTEGER PK AUTOINCREMENT, room_session_id, persona_id, persona_version, at_s REAL,
           knows_until_s REAL NOT NULL, say, interest REAL, needs_research, state, created_at)
                                                            -- planned | released | used | stale
prewatch_jobs(subject_key, depth, stage, done_until_s REAL, total_s REAL, state, error, engine_s REAL, updated_at,
              PRIMARY KEY(subject_key, depth))
utterances(id INTEGER PK AUTOINCREMENT, user, room_session_id, device_id, at, role, source, text, persona_id,
           persona_version, speaker_profile_id, speaker_kind,          -- profile | guest | unknown
           attribution_method,                                         -- active_profile | guest_mode | manual | voiceprint
           attribution_confidence REAL, attribution_scores_json, video_id, film_id, position_s, interest,
           state, drop_reason, speak_at_position, expires_position, speech_path, research_task_id, plan_item_id, reply_to)
role_calls(id INTEGER PK AUTOINCREMENT, room_session_id, role, alias, engine_class, at, queue_ms, ttft_ms, total_ms,
           prompt_tokens, cached_tokens, completion_tokens, cost, prefix_epoch INTEGER)
interests(id PK, profile_id, topic, kind, weight, evidence, first_at, last_at, hidden, UNIQUE(profile_id, topic))
interest_evidence(interest_id, kind, ref, at)
tool_confirmations(id TEXT PK, user, profile_id, client, tool, args_json, summary, state, created_at, expires_at)
tool_audit(id PK AUTOINCREMENT, user, profile_id, guest, client, tool, args_json, outcome, at)
```

Rules:

- `context_items` belongs to the content, not to a person: a second viewer or a second persona reuses it. Captions and
  scenes are facts about the video; digests are made by the planner with a fixed neutral prompt. Persona-specific
  output lives only in `plan_items` and `utterances`.
- **Spoiler rule, enforced in one place.** Every row has `knows_until_s`: the latest video position its text depends
  on. `visible(session)` is the only function that reads `context_items` and `plan_items` for a talker prompt or an
  answer, and it returns rows with `knows_until_s <= seen_until_s`. `seen_until_s` is the highest position reached
  while playing; a forward seek does not raise it past the new playhead's own progress (the skipped part is marked
  "skipped"). A test greps for any other reader. The planner works chunk by chunk in time order and sees only earlier
  chunks, so a planned remark cannot contain later knowledge.
- A persona edit appends `persona_versions`; undo appends the earlier body. `traits_json` is a flat map (`humor`,
  `skepticism`, `warmth`, `formality` 0 to 100; `expertise`, `catchphrases` lists), rendered into the prompt by code.
- Guest: `room_sessions.guest = 1` writes `speaker_kind = 'guest'`, `speaker_profile_id = NULL`,
  `attribution_method = 'guest_mode'`; guest rows never feed interests or a profile's research sessions.
- `profile_id` (nullable) and `guest` on `research_tasks`, `research_sessions`, `screen_asks`, `voice_commands` come
  with profiles (checkpoint 7). `NULL` means the default profile.
- Files under `<data_dir>/voices/` and `<data_dir>/watchalong-speech/`, mode `0700`, deleted with their row.
- Every limit is a named `[watchalong]`, `[voices]`, `[mcp]` or `[profiles]` setting.

---

## 4. API contract sketch (behind `current_user`; a state-changing browser call needs the CSRF header)

| Route | Purpose |
|---|---|
| `GET/POST /v1/me/personas`, `GET/PUT/DELETE /v1/me/personas/{id}`, `.../versions`, `.../versions/{n}/restore` | personas (filter `category`, `q`), history, undo |
| `GET /v1/me/voices?category=&q=&language=`, `POST /v1/me/voices` (sample + consent), `DELETE`, `POST .../preview` | voice catalogue, cloning, test sentence |
| `POST /v1/me/watch` `{"persona","device"?,"depth"?,"strategy"?}`, `PUT /v1/me/watch` `{"state"?,"talk"?,"quiet_s"?,"depth"?,"strategy"?}`, `DELETE` | start, quiet, more, less, depth and strategy for this session, stop |
| `GET /v1/me/watch` | session state, `strategy_used` and why, pre-watch progress, budget used this hour, per-role numbers |
| `GET /v1/me/watch/events?after=&wait_ms=<=25000` | remarks and answers to show or speak, state changes (long poll) |
| `POST /v1/me/watch/ask` `{"text","source":"voice"\|"text"}` → `202 {"id"}`; the answer arrives as an event | a question to the persona, answered from the warm context |
| `GET /v1/me/watch/utterances/{id}/speech`, `PUT .../utterances/{id}` `{"feedback"?,"speaker_profile"?,"guest"?}` | audio; feedback; manual attribution |
| `GET /v1/me/watch/roles`, `PUT /v1/me/watch/roles/{role}` `{"alias","fallback"?}` | role routing with live cost and latency (section 7); admin for the server default, each user for a persona |
| `GET/PUT /v1/me/watch/settings` `{"depth","strategy","engine_s_per_hour"}` | the quick global setting |
| `GET/POST /v1/me/profiles`, `PUT/DELETE /v1/me/profiles/{id}`, `GET /v1/me/room?have=&wait_ms=`, `PUT /v1/me/room` | profiles, the room state, the switch, guest |
| `POST /v1/me/assistant`, `POST /v1/me/assistant/confirm`, `GET/PUT/DELETE /v1/me/interests...`, `POST /mcp` | sections 9, 10, 12 |

`GET /v1/me` gains `features.watchalong`, later `profile` and `room`.

---

## 5. Watching: depth, strategies, warm context

### 5.1 Depth (per persona; overridden per session; one quick global default)

| Depth | Text | Pictures | Picture source |
|---|---|---|---|
| `listen` | captions or transcript | none | automatic fallback when no vision alias answers |
| `glance` (default) | captions or transcript | one frame about every `glance_frame_s` (30) | version 1: `ScreenFrames`; version 2: the stored video copy |
| `follow` | the same | one 2x2 grid per chunk, chunks widened to 20 to 45 s | the Watched pipeline with a reduced profile |
| `next_to_me` | the same | one 2x2 grid per chunk at the Watched cut's own chunk plan (4 to 15 s) | the Watched pipeline |

The Watched pipeline is reused, not copied: `ensure_video` (one gated download, then every frame is read from the local
file, so no YouTube request per frame), `build_grid_plan`, `describe_scenes`. Needed changes there, all small:
(1) a `priority` parameter instead of the fixed `INTERACTIVE`; (2) a profile argument that overrides chunk lengths,
`grid_cell_max_px` and `max_grids` ("lower bandwidth and throughput": fewer, smaller grids); (3) a start position and
an order (from the playhead outwards) so describing can run just ahead of the viewer; (4) `on_segment` writes
`context_items` rows of kind `scene` with `knows_until_s = chunk end`. A reduced profile has its own `settings_key`,
so it never overwrites a cut's cache; a full-profile cache made by an earlier Watched cut is read as is.
Text source order: cached transcript; else the caption pipeline's result for the video; else none (`listen` then has
nothing and the session says so). The depth drops one level by itself when the hour's budget (7.3) is nearly used
or when the engine queue wait passes `busy_queue_ms`, and says so in `GET /v1/me/watch`.

### 5.2 Strategy A, pre-watch (slow but free engines)

Starts when a session meets a new subject. `prewatch_jobs` row first; resumable; `priority=BACKGROUND`; pauses on
`engine_busy` and when the budget is used. Stages, each in chunks ordered from the playhead forward:

1. **Captions**: the whole transcript into `context_items` (kind `caption`, `knows_until_s = end`). No model.
2. **Scenes**: version 1 reads `scene_descriptions` only when a cache row for the video exists (made by a Watched cut);
   version 2 runs the pipeline at the session's depth profile.
3. **Digest** (planner role): per `digest_chunk_s` (90) of captions and scenes, with the digests of earlier chunks as
   input: `{summary, facts[], key_moments[{at_s, kind, why}]}` → `context_items` (kinds `digest`, `fact`, `key_moment`).
4. **Plan** (planner role with the persona prompt; version 2): `{at_s, say, interest, needs_research}` per chunk →
   `plan_items`. Validator: `at_s` inside the chunk; `knows_until_s` = the chunk end unless the reply names an earlier
   evidence line; `say` length; at most `plan_per_chunk`. A persona edit marks later `planned` rows `stale`.

Runtime: at each tick the session releases plan items with `knows_until_s <= seen_until_s` and `at_s` near the
playhead, applies the threshold and schedule of 5.5, and speaks. Research for `needs_research` items runs one chunk
before they are due (inside the allowance), so the sources are ready. A question is answered from `visible(session)`
at once. Cost is paid once per video and depth; a second viewing is free.

### 5.3 Strategy B, live (learn as you go)

No work ahead of the playhead. The talker prompt is one **append-only prefix**:

```
[system: persona prompt + rules]  [video facts: title, channel, duration]        <- fixed for the session
[log: caption lines and scene lines in time order, appended as the playhead passes, never edited or reordered]
---- cache boundary: everything above is byte-identical to the previous call plus new lines at the end ----
[tail: the instruction of this call (decide a remark | answer this question), last remarks]   <- small, changes
```

- **Prime calls.** After each appended block the session may send the prefix with a one-token reply limit, so the
  engine processes the new lines before a question arrives ("processing the prompt without expecting an answer").
  This is on only when the capability probe says the alias caches prompts; without a cache it is pure waste and off.
- **Capability probe** (per alias, at first use and daily, recorded in `role_calls`): the same 2,000-token prefix
  twice, then with 200 tokens appended; it reads `cached_tokens` from the usage and the time to first token. An alias
  is `cache_capable` when the second call reports cached tokens or its time to first token is under
  `cache_ttft_ratio` (0.5) of the first.
- **Epochs.** When the prefix reaches `prefix_max_tokens` (a share of the alias's context window), a new epoch starts:
  the log is replaced once by the digests so far plus the last minutes verbatim. That is one planned cache miss,
  counted in `role_calls.prefix_epoch`. Nothing else may rewrite the prefix; a test builds 50 ticks and asserts each
  prefix is a strict extension of the last within an epoch.
- **Known limit:** an engine with one slot loses the cached prefix when another client's request runs in between.
  The hit rate is therefore measured per alias in real use, not assumed.
- Frames in live: version 1 one `ScreenFrames` frame per `glance_frame_s`, described by the watcher role with a short
  single-frame variant of the Watched prompt, appended as a scene line; version 2 uses the grid pipeline just behind
  the playhead on the stored copy.

### 5.4 Choosing the strategy

`strategy = auto` (default): `live` when the talker alias is `cache_capable` and its measured time to first token on a
warm prefix is under `live_ttft_ms`; else `prewatch`. A persona or a session may force one. The result and its reason
are stored (`strategy_used`) and shown. Both strategies write the same `context_items`, so a session may switch
mid-video, and pre-watch output warms the live prefix when it exists.

### 5.5 Remarks: gate, decision, threshold, schedule

- **Gate (no model).** Skip when paused, quiet, inside the cooldown, nothing new since the last decision, a decision
  call still running, or the budget used.
- **Decision.** Live: one talker call on the warm prefix, reply `{"interest","say","note","research","fact_check"}`,
  validated with one repair. Pre-watch: the released plan item is the decision; a talker call only rewrites it when
  the conversation since planning makes it stale.
- **Threshold.** Speak when `interest >= threshold(talkativeness + talk_delta)`, linear from 0.95 (0) to 0.35 (100).
  "More" and "less" move `talk_delta` by 15; feedback `bad` or `late` raises the session threshold. A remark below
  the threshold is stored `dropped`, so the owner can see what was held back.
- **Schedule (never over dialogue).** Duration = characters / `chars_per_s`. The schedule reads caption **timings**
  between the playhead and `late_max_s` (20) ahead (timings only, never text: the one allowed look ahead) for a gap of
  the duration plus `gap_margin_s`. No gap or no timings: shown as text, spoken only if the video pauses in time.
  Past `expires_position`: `dropped` (`late`). Speech is made as soon as a remark is planned or released.
- **Research while watching (version 1 simple form).** Inside `research_json.per_hour`, `ResearchService.submit`
  (quick, the subject's session); its `answer.spoken` is rephrased by the talker; the document stays in the session.

### 5.6 Questions: no cold start

`POST /v1/me/watch/ask` adds only the question to the tail; the prefix is already built (live) or assembled from
`visible(session)` without a model call (pre-watch). No transcript fetch, frame grab or search happens before the
first answer. If the answer needs the web, the persona answers what it knows at once and a research task follows as a
second utterance. The session keeps the prefix warm while it is open: after a pause longer than `warm_idle_s` a prime
call runs when the viewer returns to the page, if the alias is cache-capable. Target: question text to first audio
3 s on a warm local alias (to be measured, section 7.4).

### 5.7 Where it speaks

Version 1: the phone page plays the MP3 (`<audio>`, CSP from #436) and falls back to `UtubotNative.speak`. Later: the
TV with lowered video volume, the extension in the tab. Until then the TV shows only a "persona is watching" mark.

---

## 6. Voices

Built-in English voices: KittenTTS today, Kokoro as a candidate. Cloning and Turkish: the winner of the bake-off in
checkpoint 0 among XTTS-v2, F5-TTS and Chatterbox, run as its own small service with the KittenTTS API shape plus a
sample upload, loaded on demand, on the Mac Studio or the XTX machine as measured (the XTX GPU has little free memory).
The backend talks to a `VoiceEngine` interface (`voices()`, `speak(text, voice, language)`, `clone(sample)`) with one
adapter per engine and a fake for tests. Bake-off per candidate and machine: licence read from the source, Turkish,
audio seconds per compute second for 220 characters, time to first audio, peak memory, cold load, blind listening by
the owner. From memory and **not checked here**: XTTS-v2 lists Turkish and has a non-commercial model licence; F5-TTS
base weights are English and Chinese with a non-commercial weight licence; Chatterbox is MIT with a multilingual
model; Kokoro is Apache-2.0, no cloning, no Turkish.

Cloning flow (owner decision 3, option A): sample (10 to 60 s, checked) → consent (own voice: the active profile
confirms; another person: a recorded consent sentence stored as `consent_path`) → `clone` → `preview` → usable. A
cloned voice is visible to its account only, never exported, never sent to a cloud engine; delete removes everything.

---

## 7. Engine roles, routing, cost and the development flow

### 7.1 Roles

| Role | Does | Feature key | Default routing |
|---|---|---|---|
| `watcher` | describes frames and grids | `watch_vision` | local vision alias (the `[llm.cuts_vision]` default) |
| `planner` | digests, key moments, planned remarks | `watch_plan` | local, large context, slow is fine |
| `talker` | remarks and answers on the warm prefix | `watch_talk` | local, fastest warm time to first token |
| `researcher` | the research write step | `watch_research` | as phone research today |
| `tts` | speech | `watch_tts` | `VoiceEngine` setting (modelgate has no speech-synthesis route yet) |
| `stt` | dictation and voice commands | `watch_stt` | the existing speech alias |

- Resolution order per call: session override → persona `roles_json` → the role's admin override (`feature_models`) →
  `[watchalong.roles]` in the config. This extends the existing feature-model mechanism; no second router.
- On the gateway each role gets its own alias (`watch-vision`, `watch-plan`, `watch-talk`, `watch-research`) with a
  local primary, and a `:cloud-fallback` variant where the owner allows it. Granting `allow_cloud` or `cloud_fallback`
  is file-only on the gateway, so that part is an operations change (a task in evreniops), not a UI switch. A role
  whose alias is of class `cloud` shows a cloud mark; a persona may use it only with owner decision 2's switch.
- **Switching** is one call (`PUT /v1/me/watch/roles/{role}`), from the "Engines" card of the Watch along page, by
  voice or MCP (`role_set`, with confirmation), effective on the next call. The card shows per role, live from
  `role_calls`: alias, class, calls, median and p90 total time, time to first token, queue wait, cache hit share,
  tokens, cost this hour and this week. `llm.py` gains a streaming call path used by the talker and the probe, so
  time to first token is a measured number.

### 7.2 Placement

Loop, gate, schedule, storage, ffmpeg frame and grid work: the backend on `svc`, as Watched cuts do today (grid work is
ffmpeg at 128 px analysis with `ffmpeg_threads` 2; no model inference on `svc`, nothing minutes-long on its CPU beyond
what the cut pipeline already runs, and at `BACKGROUND` niceness). Vision, planner, talker: the XTX machine or the Mac
Studio as the alias routes. Speech: the XTX machine CPU today. Speaker embeddings (later): never on `svc`.

### 7.3 Not disturbing development work

1. Every watch-along model call uses `priority=BACKGROUND` in the backend, except an answer to a direct question.
2. Watch-along uses its **own gateway client token**, so `per_client_rpm` and budgets cap it apart from the rest of
   u·tubot and from development clients.
3. **Hourly budget** `engine_s_per_hour` (default 600) across roles, with a share per role; pre-watch stops first,
   then the depth drops, then remarks stop; questions always pass. Shown on the page.
4. **Back-off:** a `503 engine_busy`, a queue timeout or a queue wait over `busy_queue_ms` pauses pre-watch for
   `busy_pause_s` and drops the depth one level. Watch-along never triggers a cloud fallback because an engine is busy.
5. **Gap, to be filed as a modelgate issue in checkpoint 0:** the gateway's engine queue is FIFO and the README names
   no client priority. Until a priority class exists there, points 2 to 4 are the protection, and a pre-watch job
   holds at most one request in an engine queue.

### 7.4 Budget per minute of video (targets; checkpoint 0 replaces them with measurements)

| Depth, strategy | Vision calls | Text calls | Note |
|---|---|---|---|
| `listen`, live | 0 | up to 2 decisions | prime calls only on a cache-capable alias |
| `glance`, live | 2 single frames | up to 2 decisions | version 1 default |
| `glance`, pre-watch | 0 (cached scenes only in version 1) | 0.67 digests, once per video | runtime calls near zero |
| `follow` | 1.3 to 3 grids | as above | version 2 |
| `next_to_me` | about 3.5 grids (`eta_grids_per_minute`), about 14 s each today (`eta_s_per_grid`) | as above | about 49 s of vision per video minute at today's planning numbers: slower than real time on one slot, so live `next_to_me` needs a faster vision alias or pre-watch |

Latency targets: a live remark from caption line to audio ready 8 s; a question to first audio 3 s on a warm prefix;
a remark that misses its gap is dropped, never spoken late.

---

## 8. Assistant: voice first, text as the failsafe

`POST /v1/me/assistant` takes one sentence (the phone's `VoiceLoop` already hands the transcript to the page; the page
has a text box; the text path is built first). One model call with the tool registry as functions. A read tool runs
and is answered; a write tool returns `{"id","summary"}` where the summary is built from the diff by code ("Mira:
humor 40 → 70. Say yes to apply."), expires in 60 s, and "undo" restores the earlier version. Session controls
(`quiet`, `more`, `less`, `stop`, `depth`) apply without confirmation: they are reversible and a late "quiet" is worse
than a wrong one. **Self-modification (owner decision 1, option A):** the registry has configuration tools only. No
tool writes code, files, shell commands, gateway policy or another user's data. `dev_request(title, text)` writes a
development task through a configured adapter (`[mcp] dev_task_url` with a key file; the owner's server points it at
Conduktor; empty means it is stored and listed on the settings page). A guest may use read tools and session controls.

## 9. MCP server

- One server for the suite in the backend process: `POST /mcp`, MCP Streamable HTTP, stateless JSON responses. It is a
  thin adapter over the same `ToolRegistry`. Library: the official Python MCP SDK if its dependency weight passes
  review, else a small JSON-RPC handler for `initialize`, `tools/list`, `tools/call`, `resources/list|read`.
- Auth: bearer user token or paired device token; a browser session is refused. Acting profile = the room's active
  profile; `X-Utubot-Profile` may name another profile of the account; `X-Utubot-Guest: 1` marks a guest. Rate limit
  per token. Off unless `[mcp] enabled`.
- Tools (* = needs confirmation):

| Group | Tools |
|---|---|
| personas | `persona_list`, `persona_get`, `persona_create`*, `persona_update`*, `persona_versions`, `persona_restore`*, `persona_archive`* |
| voices | `voice_list`, `voice_preview`, `voice_assign`*, `voice_delete`* |
| engines | `role_list` (with cost and latency), `role_set`*, `probe_run` |
| settings | `settings_list`, `settings_get`, `settings_set`* (keys of `settingsschema.py`, scope `user` or `device`, never policy) |
| screen, research | `screen_get`, `screen_frame`, `screen_ask`, `research_start`, `research_get`, `research_sessions`, `research_session_get` |
| playback | `playback_pause`, `playback_play`, `playback_seek` (need the live lane; `not_available` until it is deployed) |
| watch session | `watch_start`, `watch_stop`, `watch_quiet`, `watch_more`, `watch_less`, `watch_depth`, `watch_strategy`, `watch_status`, `watch_ask` |
| profiles, room | `profile_list`, `room_get`, `room_switch_profile`*, `room_guest_on`, `room_guest_off`, `utterance_reattribute`* |
| interests, meta | `interest_list`, `interest_hide`*, `interest_delete`*, `confirm`, `undo_last`, `dev_request`, `docs_search` |

- A * tool returns `{"needs_confirmation": {"id","summary","expires_at"}}` and changes nothing; `confirm` applies it.
  Token ids in `[mcp] trusted_clients` may pass `confirm: true` in the same call. Every call writes `tool_audit`.
- Documentation has one source, the registry (description, schema, examples per tool). Generated from it:
  `tools/list`, MCP resources `utubot://docs/<topic>`, the searchable Help section, `docs/mcp.md` (a test fails when
  the committed file differs). Pages "Personas", "Voices", "Engines", "Profiles", "Interests": categories, search,
  version diff, preview, the field documentation beside each field.

## 10. Profiles, rooms, guests, speaker identification (owner decision 5, option A)

- A default profile and room are made at first use; every paired device joins the room. `GET /v1/me/room` is the
  single truth; devices long-poll it with `have=<rev>`. `PUT /v1/me/room {"profile"}` ends the room session and opens
  a new one; a profile with `pin_hash` asks for the PIN. The TV gets a profile row in the u·tubot menu and a badge.
- Switched with profiles: persona choice, watch sessions, utterances, research sessions and tasks, screen asks,
  interests. Not yet: film states, the Later shelf, cut presets, web settings, the inherited player's YouTube sign-in.
  The checkpoint starts with a table of every `user`-keyed table in `db.py` and a rule per table.
- Guest mode: `PUT /v1/me/room {"guest": true}`; ends by a second call, a switch, or after `guest_max_hours`.
- Speaker identification, data only: the attribution fields and `profile_voiceprints` exist with profiles. Methods
  today: `active_profile`, `guest_mode`, `manual` (confidence 1.0). A later detector writes `voiceprint` with its
  confidence; below `[profiles] auto_min_confidence` the row is `unknown`; it never switches the room without a
  setting; enrolment needs consent per profile; raw audio is not stored.

## 11. Interests (owner decision 6, option A)

After a session ends, a `BACKGROUND` job reads per profile: watched and abandoned videos, questions, feedback. One
planner call proposes topics of fixed kinds (`topic`, `person`, `genre`, `channel`, `format`) with evidence rows.
Weight decays. Nothing about health, politics, religion or sexuality (filter list, prompt rule, test). Guests and
`profiling = 0` are skipped. The page shows each interest with its evidence; hide and delete work per row and for all.

---

## 12. Trajectory and checkpoints

One pull request each, tested before review, flags default off. Without a TV: a scripted screen (fixture posts to
`POST /v1/device/screen`), a scripted model with a fake usage (cached tokens, first-token delay), a fake `VoiceEngine`,
fixture `scene_descriptions` rows, the phone page's node tests, `scripts/emulator_mock_backend.py` for TV steps;
`scripts/happy_path.sh` stays green in every TV change.

| # | Version | Scope | Acceptance tests | Needs |
|---|---|---|---|---|
| 0 | - | **Measurements, no product code.** Per candidate alias: decision call time for 1,500 tokens; the capability probe of 5.3 (cached tokens, cold and warm time to first token); single-frame and grid describe time; queue wait while a development job runs. KittenTTS time for 220 characters. Voice bake-off (section 6). The modelgate issue of 7.3. Filed as a research record. | A table in this file replaces the targets of 7.4 and names each alias `cache_capable` or not | owner's voice sample for the bake-off |
| 1 | **1** | **Live watch-along on the phone, YouTube.** Tables `personas`, `persona_versions`, `voices` (built-ins), `room_sessions` (default room and profile), `context_items`, `utterances`, `role_calls`. Session, live feeder (captions; `ScreenFrames` frame at the glance interval), append-only prefix with epochs, gate, decision, threshold, schedule, speech through the `[research] tts_*` settings behind `VoiceEngine`, `ask` from the warm prefix, depth `listen` and `glance` (frame interval adjustable per persona and globally), roles `watch_vision`, `watch_talk`, `watch_tts` with the Engines card, the hourly budget and back-off, the streaming call path. Phone page: Watch along switch, three seeded personas, persona form, depth control, remark list with audio, Quiet and More, a question box. Contract section "Watch along", "Clients" note, extension row `watch-along`. | `test_wa_e2e_live.py` (scripted TV; one high and one low interest; one `spoken` in a caption gap, one `dropped`); `test_wa_no_spoiler.py` (marker word after the playhead never reaches a prompt; the grep for other readers); `test_wa_prefix.py` (strict extension over 50 ticks, one miss per epoch); `test_wa_ask_warm.py` (an ask makes exactly one model call and no fetch); `test_wa_budget.py` (hard stop, depth drop, questions still pass); gate, schedule, persona version and restart tests; role switch effective on the next call; page screenshots at 412x915, light and dark. On the owner's server: one 10 minute video, the per-role table. | decisions 1 and 2; ten minutes at the TV |
| 2 | **1** | **Pre-watch, simple form.** `prewatch_jobs`; stages captions, cached scenes, digest; role `watch_plan`; `strategy` auto, prewatch, live with the probe; answers from `visible(session)`; progress and `strategy_used` on the page; research and fact-check remarks inside the allowance. | `test_wa_prewatch.py` (resumes after a restart; chunks ordered from the playhead; a fixture scene cache is used, none is built); spoiler test on digests (a question at minute 2 cannot be answered with a minute 8 fact); `test_wa_strategy_auto.py` (fake probe results choose each side); pause on `engine_busy`; second viewing makes no model call | #436 merged |
| 3 | **2** | **Vision-rich depths.** The Watched pipeline changes of 5.1; `follow` and `next_to_me`; grids from the stored copy for live and pre-watch; pre-watch scenes for videos with no cached analysis. | Pipeline tests with fixture video and scripted vision; a cut's cache row is never overwritten; `BACKGROUND` priority asserted; the gate is called once per video (fake gate counter); measured engine seconds per video minute per depth | disk check for stored copies |
| 4 | **2** | **Planned interjections and cache tuning.** Stage 4 (`plan_items`), release, stale marking on a persona edit, research prepared ahead; prime calls; hit-rate and time-to-first-token report per alias; tuning of chunk sizes, epoch size and prime timing from the recorded numbers. | Planner validator tests; release gating by `knows_until_s`; a persona edit stales later items only; a recorded before/after table of cache hit share and time to first token on the owner's server | |
| 5 | **2** | **Voices.** The chosen engine as a service (operations task in evreniops), adapter, cloning with consent, Turkish, the catalogue. | Adapter contract tests; consent refusal paths; delete removes every file; no voice route can target a non-private address | decisions 3 and 4; engine deployed |
| 6 | **2** | **Assistant and MCP.** `ToolRegistry`, assistant, confirmations, undo, audit, `dev_request`, `/mcp`, generated docs, Help search. | Per-tool tests (schema, permission, guest refusal, confirmation); 40 scripted sentences in English and Turkish, scored; protocol tests; a test that no tool writes outside the configuration tables; docs regeneration check | |
| 7 | **2** | **Room profiles and guest.** Section 10, the `user`-keyed table audit, phone and TV switch, TV badge and persona mark, voiceprint table (empty). | Two scripted devices see the switch within one poll; no guest row reaches a profile's sessions or interests; additive-migration test; emulator screenshots; a happy-path step "profile switch" on the mock backend | decision 5; a second person |
| 8 | later | **Interests.** | Scripted extraction; sensitive-category filter; delete-all leaves no row | decision 6 |
| 9 | later | **TV speech, extension, films (subtitles and frames), speaker identification research.** | With their own plans; parity row closed or its exception recorded | live lane deployed (evreniops#250), phone app merged |

Order: 0 beside 1. Version 1 = checkpoints 1 and 2. In version 2, checkpoints 3 to 7 are independent of each other
except 4 after 3; 5 waits for 0. One heavy build at a time on the build host.

---

## 13. Risks, and what is not verified

| Risk | Effect | Answer |
|---|---|---|
| The local engine does not cache prompts, or loses the cache to other clients | Live strategy is slow | The probe decides; `auto` falls back to pre-watch; hit rate is recorded per alias in real use |
| Watch-along takes engine time from development work | Slower coding agents | 7.3: background priority, own client token, hourly budget, back-off; the gateway priority gap is filed |
| `next_to_me` is slower than real time at today's planning numbers | Live vision falls behind | Pre-watch for rich depth; a faster or cloud vision alias per role; the depth drops by itself |
| Pre-watch of a video the viewer leaves after a minute | Wasted compute | Chunks only a lead ahead of the playhead until `prewatch_commit_s` of viewing, then the rest |
| A planned remark leaks later content | Spoiler | `knows_until_s` on every row, one reader, causal planner, two marker tests |
| Stored video copies fill the disk | Failed downloads | The archive's existing limits; storage check before the checkpoint; reduced-profile grids are not kept |
| Decision calls too slow | Remarks late and dropped | Checkpoint 0 measures; a small alias for the decision is the fallback |
| Films: no transcript, single frames only near the start | A persona is nearly blind in films | Stated in the owner plan; checkpoint 9 (`film.py` shows a route for the file) |
| Caption timings wrong | A remark overlaps speech | `gap_margin_s`, feedback `late`, text-only fallback |
| Cloned voices, MCP entry point, profiles over `user` tables | Misuse, unwanted changes, mixed history | Consent and local-only; tokens, confirmations, no code tools, audit; the table audit, `NULL` = default profile |
| Prompt injection through captions or web pages | A persona tries to act | The watch loop has no tools; only its JSON fields are read |

Not verified from here: any alias's time, cache behaviour or time to first token; whether the gateway passes the
upstream's cached-token usage through for local engines; queue behaviour under a development job; frame and grid
times in production; whether the Watched pipeline's stages can start mid-video without a full grid plan; disk use of
stored copies; whether the phone page may start audio without a tap in the native shell; every licence and language
statement of section 6; free GPU memory for a voice engine; whether film subtitles reach the backend with timings; the
dependency weight of the Python MCP SDK; how the inherited player stores its YouTube account; any speaker model.

## 14. Out of version 1, and files of checkpoint 1

Out of version 1: `follow` and `next_to_me`; building scene analysis for watch-along (only an existing cache is
read); planned remarks; prime-call tuning; cloning and Turkish speech; the assistant, voice edits and MCP (role and
depth switches are UI only); profiles other than the default and the guest UI; interests; any TV or extension code;
speaking on the TV; films; the companion task lane (own long-poll route now, its events later); speaker identification.

New: `ai-backend/src/utubot/watchalong/` (`session.py`, `context.py` with `visible`, `prefix.py`, `live.py`,
`prewatch.py`, `gate.py`, `schedule.py`, `roles.py`, `probe.py`, `personas.py`, `voices.py`, `engine.py`, `store.py`,
`routes.py`), `ai-backend/tests/test_wa_*.py`, phone page modules. Changed: `ai/CONTRACT.md`,
`ai/BROWSER_EXTENSION_PLAN.md` (row `watch-along`), `ai-backend` (`db.py`, `app.py`, `config.py`, `config.example.toml`,
`llm.py` streaming path, `feature.py` role keys), `docs/server.md`, the devlogs. Checkpoint 3 changes `watch/describe.py`,
`watch/grids.py`, `watch/service.py` (priority and profile parameters).
