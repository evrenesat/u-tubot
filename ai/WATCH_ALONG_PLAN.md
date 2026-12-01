# Watch-along personas, voices, MCP and room profiles: agent plan

Status: draft, revision 1, 1 December 2026. Nothing here is implemented. It waits for the owner's decisions in
[WATCH_ALONG_OWNER.md](WATCH_ALONG_OWNER.md); this document assumes the recommended option of each.
Record: UTB-651; parts UTB-652 (watch-along), UTB-653 (voices), UTB-654 (MCP), UTB-655 (room profiles).
Related: [CONTRACT.md](CONTRACT.md) ("Screen state, frame and asks", "Phone research", "Voice control", "Feature
models", "Clients"), [VOICE_CONTROL_PLAN.md](VOICE_CONTROL_PLAN.md) (live lane), `ai/COMPANION_OWNER.md` and
`ai/COMPANION_PLAN.md` on branch `plan/companion-v2` (task lane, skills, local-only data; approved 30 November, not on
`main`), [BROWSER_EXTENSION_PLAN.md](BROWSER_EXTENSION_PLAN.md) (parity matrix), the phone app on branch `phone-mic`,
[#435](https://github.com/evrenesat/u-tubot/pull/435) (merged), [#436](https://github.com/evrenesat/u-tubot/pull/436) (open).

Scope: (a) a **watch loop** that lets a persona follow playback and produce remarks; (b) **personas** with versions;
(c) **voices**, built-in and cloned; (d) one **tool registry** used by an in-app assistant (voice or text) and by one
**MCP server**; (e) **rooms, profiles, guest attribution** and the fields for speaker identification; (f) **interests**.

---

## 1. Facts checked (repository state at `4d0a1f53`, and the named branches)

- **Screen state.** `POST /v1/device/screen` stores one row per device and the last 50 for history
  (`ai-backend/src/utubot/screens.py`: `validate_state`, `ScreenStore.save/latest/history/wait`; tables `screen_state`,
  `screen_history` in `db.py`). The TV sends on each change after about 1 s and every 30 s while the player runs
  (`ai/CONTRACT.md`, "Screen state, frame and asks (addendum, UTB-605)"). `GET /v1/me/screen?have=&wait_ms=` long-polls.
- **Frames.** `ScreenFrames` (`screens.py`) serves `GET /v1/me/screen/frame`: a YouTube frame needs a stream lookup
  through `YoutubeGate` (class `media`, paced), position rounded down to 5 s, at most `frame_max_concurrent` (2) ffmpeg
  runs, cache `frame_cache_mb` (64). A film frame reads only the first `frame_film_max_bytes` (256 MiB) of the stream,
  refuses HLS and DASH, and gives up after `frame_total_timeout_s` (180 s). Offline mode answers 404.
- **Transcript near the position.** `ResearchService._transcript_near` (`research.py`) takes cached transcript segments
  `(start, end, text)` with `abs(start - position) <= transcript_window_s` (90). It runs only for `screen == "player"`
  with a `video_id`. It includes lines **after** the position. A film has no transcript in this path.
- **Research.** `ResearchService.submit/run_one` (`research.py`), routes in `research_routes.py`: modes quick and
  accurate, steps context, vision, search (SearXNG), read, write; answer `{spoken, blocks}`; cache per (question, subject,
  30 s bucket, mode); at most `max_active` (4) tasks per user. Model calls use `priority=INTERACTIVE`; `llm.py` also has
  `BACKGROUND`. #436 adds `document`, `research_sessions` (one per video, film or day), `parent_id` follow-ups and server
  speech (`GET /v1/me/research/{id}/speech`, MP3 built sentence by sentence through `[research] tts_*`).
- **Server speech engine.** KittenTTS Nano 0.8 INT8 on the XTX machine, CPU ONNX, English only, eight voices (Bella,
  Jasper, Luna, Bruno, Rosie, Hugo, Kiki, Leo), no cloning, OpenAI-compatible `POST /v1/audio/speech`, one synthesis at
  a time (a second gets 429), worker unloads after five idle minutes (evreniops `infra/services/kitten-tts/README.md`).
- **Model gateway.** modelgate `README.md`: clients ask for an alias; engines have a class `local` or `cloud`; a client
  without `allow_cloud` gets `403 cloud_not_allowed`; `allow_cloud`, budgets and classes are file-only; cloud aliases
  have spend caps (`budgets`); `POST /v1/audio/transcriptions` exists. The README names no speech-synthesis route.
  Local engines are on the XTX machine (RX 7900 XTX 24 GB; `docs/engines-observed.md` records about 2.2 GB of VRAM free
  with the model loaded) and on the Mac Studio (oMLX).
- **Feature models.** A feature runs on an alias; `feature_models`, `feature_calls`, `feature_audit` record the choice,
  each call's wall time, tokens and cost (`ai/CONTRACT.md`, "Feature models"; `feature.py`).
- **Voice consent and history.** `device_voice`, `user_voice`, `voice_commands` (text only, no audio) and their routes
  (`voice.py`). The live server `realtime/` is built and not deployed (`ai/VOICE_CONTROL_PLAN.md`, status line).
- **Accounts.** Everything is keyed by `user` (an account in `users.toml`, `auth.py`). A device token belongs to one
  user (`device_tokens`). There is no profile, room or guest concept. Settings have scopes `user` and `device`
  (`settingsschema.py`).
- **Phone app (branch `phone-mic`, not on `main`).** `phone/app/src/main/java/dev/utubot/phone/`: `shell/Shell.kt`
  (WebView around `/phone/`, bridge `UtubotNative`, same-origin rule), `voice/VoiceLoop.kt` (idle, listening, recording,
  transcribing, asking, speaking; the transcript goes to the page), `voice/WakeWordDetector.kt` (Porcupine, keyword file
  `r_two_t_four.ppn`), `voice/AndroidSpeaker.kt` (Android TextToSpeech), `voice/VoiceService.kt` (foreground service).
- **MCP.** No MCP code or dependency in `ai-backend/` (searched `src/utubot` and `pyproject.toml`).
- **Tests.** `scripts/happy_path.sh` walks seven TV steps on an emulator with no route out (`docs/development.md`,
  "Happy-path suite"); `scripts/emulator_mock_backend.py` is the mock. Tests never contact a real service (`AGENTS.md`).
- **Measured times (26 November, quoted from `ai/COMPANION_PLAN.md` 1.1):** speech to text 0.34 s median for a 3 s clip;
  `coder` 3.0 s median for a 295-token prompt. Aliases have moved since; checkpoint 0 measures again.

---

## 2. Shape

```
TV app / extension tab ── POST /v1/device/screen ──► screen_state ─┐
                                                                   ▼
phone page /phone/ (and its native shell)                 WatchLoop (one per room session)
   │  GET /v1/me/watch/events (long poll)  ◄── utterances ◄─ gate → decide (persona alias) → schedule → speech
   │  POST /v1/me/assistant {text}                              │            │
   ▼                                                            ▼            ▼
Assistant (model with tools) ──► ToolRegistry ◄── MCP server   ResearchService   voice engine (TTS)
                                   │  (personas, voices, settings, research, screen, playback, sessions, profiles)
                                   ▼
                    confirmations → versions → audit          dev_request → development task (never live code)
```

One process, the existing backend (FastAPI, SQLite). No new service in steps 1 to 3. Feature flag `[watch] enabled`
(default `false`); with it off every route below answers 404 after authentication, as `[voice]` does.

---

## 3. Data model (all additive; `user` stays the account key everywhere)

```
profiles(id TEXT PK, user, name, language, avatar, pin_hash, profiling INTEGER DEFAULT 1,
         is_default INTEGER, created_at, archived_at)            -- one default profile per user is made at first use
profile_voiceprints(id PK, profile_id, engine, dim INTEGER, vector BLOB, samples INTEGER,
                    consent_version, consented_at, created_at)   -- empty until speaker identification exists
rooms(id TEXT PK, user, name, created_at)                        -- one default room per user
room_devices(room_id, device_id, role TEXT, PRIMARY KEY(room_id, device_id))   -- role: screen | controller
room_sessions(id TEXT PK, room_id, user, active_profile_id, guest INTEGER DEFAULT 0, guest_label,
              persona_id, persona_version INTEGER, state TEXT,   -- off | watching | quiet
              talk_delta INTEGER DEFAULT 0, quiet_until REAL, subject_key, started_by_device,
              switched_by TEXT, started_at, ended_at)            -- switched_by: text | voice | mcp | auto
personas(id TEXT PK, user, owner_profile_id, slug, name, category, description, model_alias, system_prompt,
         traits_json, voice_id, research_json, talkativeness INTEGER, cooldown_s INTEGER, language,
         cloud INTEGER DEFAULT 0, builtin INTEGER DEFAULT 0, version INTEGER, created_at, updated_at, archived_at,
         UNIQUE(user, slug))
persona_versions(persona_id, version INTEGER, body_json, changed_by_kind, changed_by_id, source, utterance_id,
                 summary, created_at, PRIMARY KEY(persona_id, version))          -- append only
voices(id TEXT PK, user, name, category, kind TEXT, engine, engine_voice, languages_json, status,
       sample_path, sample_sha256, sample_seconds, consent_kind, consent_path, consent_profile_id, consented_at,
       created_at, deleted_at)                                   -- kind: builtin | cloned; user NULL for builtin
utterances(id INTEGER PK AUTOINCREMENT, user, room_session_id, device_id, at REAL, role TEXT,  -- human | persona
           source TEXT, text, persona_id, persona_version,
           speaker_profile_id, speaker_kind TEXT,                -- profile | guest | unknown
           attribution_method TEXT,                              -- active_profile | guest_mode | manual | voiceprint
           attribution_confidence REAL, attribution_scores_json,
           video_id, film_id, position_s REAL, interest REAL, state TEXT,   -- planned | ready | spoken | shown | dropped
           drop_reason, speak_at_position REAL, expires_position REAL, speech_path, research_task_id, reply_to)
watch_notes(room_session_id, subject_key, notes, seen_until_s REAL, frames_json, updated_at,
            PRIMARY KEY(room_session_id, subject_key))           -- the persona's memory of what it has seen
interests(id PK, profile_id, topic, kind, weight REAL, evidence INTEGER, first_at, last_at, hidden INTEGER,
          UNIQUE(profile_id, topic))
interest_evidence(interest_id, kind TEXT, ref TEXT, at REAL)     -- kind: watch | question | feedback
tool_confirmations(id TEXT PK, user, profile_id, client, tool, args_json, summary, state, created_at, expires_at)
tool_audit(id PK AUTOINCREMENT, user, profile_id, guest INTEGER, client, tool, args_json, outcome, at)
```

Rules:

- `traits_json` is a flat map of named sliders and tags (`humor`, `skepticism`, `warmth`, `formality` 0 to 100;
  `expertise` list; `catchphrases` list). The prompt is built from `system_prompt` + a fixed rendering of the traits,
  so a voice edit of one trait changes one field, and a diff of two versions is readable.
- `research_json`: `{"enabled", "fact_check", "mode": "quick"|"accurate", "per_hour"}`.
- A persona edit never updates in place: it appends `persona_versions` and moves `personas.version`. Undo appends the
  earlier body as a new version. A running session keeps the version it started with until the next tick.
- Guest: `room_sessions.guest = 1` writes `speaker_kind = 'guest'`, `speaker_profile_id = NULL`,
  `attribution_method = 'guest_mode'`. Guest rows never feed `interests`, never join a profile's research session and
  are listed under "Guests" with their own delete button.
- Profile columns on existing tables come later (checkpoint 5): `profile_id` nullable and `guest` on `research_tasks`,
  `research_sessions`, `screen_asks`, `voice_commands`. `NULL` means the default profile, so old rows stay valid.
- Voice samples, consent recordings and speech files live under `<data_dir>/voices/` and `<data_dir>/watch-speech/`,
  mode `0700`, deleted with their row. Retention of utterances follows `user_voice.retention_days`.
- Every limit is a named `[watch]`, `[voices]`, `[mcp]` or `[profiles]` setting (no bare numbers in code).

---

## 4. API contract sketch (all behind `current_user`; a state-changing browser call needs the CSRF header)

| Route | Purpose |
|---|---|
| `GET/POST /v1/me/personas`, `GET/PUT/DELETE /v1/me/personas/{id}` | list (filter `category`, `q`), create, read, edit (appends a version), archive |
| `GET /v1/me/personas/{id}/versions`, `POST .../versions/{n}/restore` | history with summaries and who changed it; undo |
| `GET /v1/me/voices?category=&q=&language=`, `POST /v1/me/voices` (multipart sample + consent), `DELETE`, `POST /v1/me/voices/{id}/preview` | voice catalogue, cloning, a short test sentence |
| `GET/POST /v1/me/profiles`, `PUT/DELETE /v1/me/profiles/{id}` | profiles of the account |
| `GET /v1/me/room?have=<rev>&wait_ms=`, `PUT /v1/me/room` `{"profile"?, "guest"?, "guest_label"?}` | the room state every device follows; the switch |
| `POST /v1/me/watch` `{"persona","device"?}`, `PUT /v1/me/watch` `{"state"?, "talk"?: "more"\|"less", "quiet_s"?}`, `DELETE /v1/me/watch` | start, quiet, more, stop |
| `GET /v1/me/watch/events?after=<id>&wait_ms=<=25000` | utterances to show or speak, session state changes (long poll, like research) |
| `GET /v1/me/watch/utterances/{id}/speech` | `audio/mpeg`, 404 until ready |
| `PUT /v1/me/watch/utterances/{id}` `{"feedback": "good"\|"bad"\|"late"}`, `{"speaker_profile"?, "guest"?}` | feedback for the threshold and interests; manual attribution |
| `POST /v1/me/assistant` `{"text","source":"voice"\|"text"}` → `{"say","confirm"?:{"id","summary"},"result"?}`; `POST /v1/me/assistant/confirm` `{"id","yes"}` | one sentence in, tools run, confirmation out |
| `GET /v1/me/interests`, `PUT/DELETE /v1/me/interests/{id}`, `DELETE /v1/me/interests` | read with evidence, hide, delete one, delete all |
| `POST /mcp` (Streamable HTTP) | the MCP server (section 8) |

`GET /v1/me` gains `features.watch`, `profile` `{id,name}` and `room` `{id,guest}`. The TV and the extension read the
room state from `GET /v1/me/room`; a paired device token may read it and may switch (same user only).

---

## 5. The watch loop

### 5.1 Trigger and inputs

One `WatchLoop` task per open room session, in the backend's event loop (the pattern of `ScreenAsks` and
`ResearchService`: row first, restart re-opens sessions in state `watching`). A tick runs when `ScreenStore.wait`
returns a new `rev` for the room's screen device, at most once per `tick_min_s` (15), and at least each `tick_max_s`
(45) while the state says playing. Inputs of a tick:

1. **Screen state**: subject (video or film), `position_s`, `paused`, title.
2. **New transcript lines**: segments with `seen_until_s < start <= position_s`. A new helper
   `transcript_until(video_id, from_s, to_s)` replaces the symmetric window for this use. **No line after the position
   is ever given to the persona** (the "discovers as I watch" rule; a unit test asserts it with a transcript whose later
   lines contain a marker word).
3. **Notes**: `watch_notes.notes` (what the persona has seen so far, at most `notes_max_chars`), its last five remarks.
4. **Frame description** (checkpoint 3): at most one frame per `frame_every_s` (90), from `ScreenFrames`, described by
   the vision alias, appended to `frames_json`. A 404 from the frame route is normal and skipped silently.
5. **Profile hints** (checkpoint 6): the top interests of the active profile; none for a guest.

After a seek backwards the loop keeps its notes; after a seek forward it marks the gap as "skipped", not as seen.

### 5.2 Gate, decision, schedule

- **Gate (no model).** Skip the tick when: paused; state `quiet` or `quiet_until` in the future; the cooldown since
  the last spoken remark has not passed; fewer than `min_new_chars` (200) of new transcript and no new frame; a
  decision call of this session is still running; the minute's budget (5.4) is used.
- **Decision (one call, persona alias, `priority=BACKGROUND`, feature key `watch`).** Prompt: persona prompt, notes,
  new lines, frame description. Reply JSON, validated like research answers with one repair:
  `{"interest": 0..1, "say": string|null, "note": string, "research": {"query","why"}|null, "fact_check": string|null}`.
  `note` always updates the notes. `say` is at most `say_max_chars` (220).
- **Threshold.** Speak when `interest >= threshold(talkativeness + talk_delta)`; the map is linear from 0.95
  (talkativeness 0) to 0.35 (100). "More" and "less" move `talk_delta` by 15. Feedback `bad` or `late` raises the
  session threshold by a step; `good` lowers it. Below threshold the remark is stored `dropped` (`below_threshold`),
  so the owner can see what it held back.
- **Research (checkpoint 3).** Inside `research_json.per_hour`, the loop calls `ResearchService.submit` (quick, with
  the session of the subject and the profile or guest attribution). When it finishes, a second decision call turns
  `answer.spoken` into a remark in the persona's manner; the document stays in the research session.
- **Schedule (never over dialogue).** Estimated duration = characters / `chars_per_s` (15). The loop looks in the
  transcript **timings only** (no text) between the position and `position + late_max_s` (20) for a gap of at least
  the duration plus `gap_margin_s`. Found: `speak_at_position` is the gap start. Not found, or no timings: the
  remark is `shown` as text and spoken only if the video pauses before `expires_position`. Past `expires_position`
  it is `dropped` (`late`). The phone page speaks at `speak_at_position` by following `GET /v1/me/screen` positions.
- **Speech.** Synthesis starts as soon as a remark is planned (sentence-sized requests, one retry on 429, as
  #436 does). The event reaches the phone only when the audio is ready or the text-only rule applies.
- **Commands while watching.** "Quiet", "more", "less", "stop", "who are you" and a direct question to the persona go
  through the assistant (section 7). A direct question is answered by the persona at once, outside the threshold.

### 5.3 Where it speaks

Step 1: the phone page plays the MP3 with its `<audio>` element (CSP `media-src 'self'` from #436) and falls back to
`UtubotNative.speak`. Later: the TV plays it and lowers the video volume for its length, over the task lane of the
companion plan or the live lane; the extension does the same in the tab. Until then the TV shows only a small
"persona is watching" mark, read from the room state.

### 5.4 Budget per minute of video (targets; checkpoint 0 replaces them with measurements)

| Item | Cap per video minute | Size | Engine |
|---|---|---|---|
| Decision calls | 2 (gate passes) | about 1,500 tokens in, 150 out | persona alias (local by default) |
| Vision calls | 0.67 (one per 90 s) | one 1280 px JPEG, 150 tokens out | vision alias (`[llm.cuts_vision]` path) |
| Research | `per_hour` / 60 (default 6 per hour) | one quick research | as research today |
| Speech | 0.67 remarks (cooldown 90 s) | at most 220 characters | voice engine |
| Engine time, all of the above | 15 s of engine wall time, hard stop for the rest of the minute | | recorded in `feature_calls` |

Latency target: transcript line to audio ready in at most 8 s (decision 5 s, speech 3 s). A remark that misses its
gap is dropped, never spoken late. The loop records per session: ticks, gate skips by reason, calls, engine seconds,
remarks by state. `GET /v1/me/watch` returns these, so "is it worth its engine time" is a number.

---

## 6. Voices and engine placement

| Work | Engine | Machine | Note |
|---|---|---|---|
| Decision, assistant | the persona's or the assistant's alias through modelgate | XTX machine or Mac Studio, as the alias routes | cloud only for a persona with `cloud = 1` (owner decision 2) and a gateway client that has `allow_cloud` |
| Vision | vision alias | as today for Watched cuts | pictures never go to a cloud alias: the loop refuses a vision alias of class `cloud` |
| Built-in English voices | KittenTTS (today); Kokoro as a candidate | XTX machine, CPU | sentence-sized; one synthesis at a time |
| Cloning and Turkish | winner of checkpoint 0: XTTS-v2, F5-TTS or Chatterbox | Mac Studio or the XTX machine, decided by measurement | its own small service with the KittenTTS API shape plus a `voice sample` upload; on-demand load, idle unload |
| Speech to text | existing alias (`POST /v1/speech`) | as today | unchanged |
| Speaker embeddings (later) | a small speaker-verification model | not on `svc` if it takes more than a second per clip | research in checkpoint 7 |
| Loop, gate, scheduling, storage | backend | `svc` | no model inference on `svc`; ffmpeg frame grabs as today |

Rules: no inference that runs for minutes on the CPU of `svc`. A voice engine is reached only over the tailnet with a
key file (as `[research] tts_key_file`). The backend talks to a small `VoiceEngine` interface
(`voices() -> list`, `speak(text, voice, language) -> mp3`, `clone(sample) -> engine_voice`), with one adapter per engine
and a fake for tests, so an engine swap is a config change.

Checkpoint 0 bake-off, per candidate and machine: licence read from the source (code and weights; whether personal,
non-commercial use is enough), Turkish support, seconds of audio per second of compute for a 200-character remark,
time to first audio, peak memory, cold load, quality on the owner's English and Turkish sample (owner listens blind).
Statements to verify, from memory and **not checked here**: XTTS-v2 lists Turkish and clones from a few seconds but
has a non-commercial model licence; F5-TTS base weights are English and Chinese with a non-commercial weight licence;
Chatterbox has an MIT licence and a multilingual model; Kokoro has an Apache-2.0 licence, ready voices, no cloning and
no Turkish. The XTX GPU has little free memory beside the loaded model, so a GPU voice engine there needs the measured
headroom first.

Cloning flow (owner decision 3, option A): upload sample (10 to 60 s, mono, checked for length and loudness) →
consent step (own voice: the active profile confirms; another person: a recorded sentence "I, <name>, allow u·tubot on
this server to use my voice", stored as `consent_path`) → engine `clone` → `preview` → usable. A cloned voice is
visible to its account only, is never part of an export, and delete removes sample, consent, engine data and cached
speech. The catalogue UI groups by category (built-in, cloned, language) with search and a preview button.

---

## 7. Assistant: voice first, text as the failsafe

`POST /v1/me/assistant` takes one sentence. The phone's `VoiceLoop` already hands the transcript to the page
(`phone-mic`), and the page has a text box, so voice and text enter the same route; the text path is built and tested
first. One model call with the tool registry (section 8) as functions and the room state as context. Outcomes:

- a **read** tool runs and the answer is said;
- a **write** tool returns a confirmation: `{"id","summary"}` where `summary` is a fixed sentence built from the diff
  ("Mira: humor 40 → 70. Say yes to apply."), never model text. "Yes" or the button applies it; 60 s expiry; "undo"
  restores the earlier version;
- a wish that no tool covers becomes `dev_request` (below);
- low-risk session controls (`quiet`, `more`, `less`, `stop`) apply without confirmation, because a late "quiet"
  is worse than a wrong one and each is reversible.

**Self-modification (owner decision 1, option A).** The registry contains only configuration tools. There is no tool
that writes code, files, shell commands, model gateway policy or another user's data. `dev_request(title, text)`
writes a development task through a configured adapter (`[mcp] dev_task_url` with a key file; the owner's server
points it at Conduktor; empty means the request is stored in `tool_audit` and listed on the settings page). The task
carries the sentence, the profile, the screen state and the tool list, and is built by the normal flow with tests and
review. A guest can use read tools and session controls only; a guest's write is refused with a sentence.

---

## 8. MCP server

- **One server for the suite**, in the backend process: `POST /mcp`, MCP Streamable HTTP, stateless JSON responses
  (no server-sent stream in step 2). It is a thin adapter over the same `ToolRegistry` the assistant uses, so a tool
  exists once, with one schema, one permission rule and one test set. Library: the official Python MCP SDK if its
  dependency weight is acceptable in review; else a hand-written JSON-RPC handler for `initialize`, `tools/list`,
  `tools/call`, `resources/list`, `resources/read` (decided in checkpoint 2 with the measured dependency list).
- **Auth.** `Authorization: Bearer` with an existing user token or a paired device token (`device_tokens`); a browser
  session is refused (no CSRF surface). The acting profile is the room's active profile; `X-Utubot-Profile` may name
  another profile of the same account; `X-Utubot-Guest: 1` marks a guest. A device token is limited to its own room.
  Rate limit per token (`[mcp] calls_per_min`). Origin header checked when present. Off unless `[mcp] enabled`.
- **Tools** (each with a JSON schema, a description, examples and a `writes` flag):

| Group | Tools |
|---|---|
| personas | `persona_list`, `persona_get`, `persona_create`*, `persona_update`* (field patch or trait delta), `persona_versions`, `persona_restore`*, `persona_archive`* |
| voices | `voice_list`, `voice_preview`, `voice_assign`*, `voice_delete`* (cloning needs a sample upload and stays an HTTP route) |
| settings | `settings_list`, `settings_get`, `settings_set`* (only keys of `settingsschema.py` with scope `user` or `device`, never policy keys) |
| screen | `screen_get`, `screen_frame`, `screen_ask` |
| research | `research_start`, `research_get`, `research_sessions`, `research_session_get` |
| playback | `playback_pause`, `playback_play`, `playback_seek` (these need the live lane; until it is deployed they answer `not_available`) |
| watch session | `watch_start`, `watch_stop`, `watch_quiet`, `watch_more`, `watch_less`, `watch_status`, `watch_say` (ask the persona directly) |
| profiles and room | `profile_list`, `room_get`, `room_switch_profile`*, `room_guest_on`, `room_guest_off`, `utterance_reattribute`* |
| interests | `interest_list`, `interest_hide`*, `interest_delete`* |
| meta | `confirm`, `undo_last`, `dev_request`, `docs_search` |

- **Confirmation.** A tool marked * returns `{"needs_confirmation": {"id","summary","expires_at"}}` and changes
  nothing. `confirm {"id","yes":true}` applies it. An MCP client cannot skip this; a client with the config flag
  `[mcp] trusted_clients` (token ids) may pass `confirm: true` in the same call for automation. Every call writes
  `tool_audit`.
- **Built-in documentation.** One source: each tool's description and examples in the registry. From it are
  generated (a) `tools/list`, (b) MCP resources `utubot://docs/<topic>` (personas, voices, watch-along, profiles,
  privacy), (c) the "Help" section of the web settings page with search, (d) `docs/mcp.md`. A test fails when the
  committed `docs/mcp.md` differs from the generated one.
- **UI.** "Personas", "Voices", "Profiles" and "Interests" pages in the web UI and the phone page: categories,
  a search box, version history with diff, a preview button, and the documentation of each field beside it.

---

## 9. Profiles, rooms, guests, speaker identification (owner decision 5, option A)

- A default profile and a default room are created on first use; every paired device of the account joins the room.
  `GET /v1/me/room` is the single truth; devices long-poll it with `have=<rev>` and apply the new state when `rev` changes.
- **Switch:** `PUT /v1/me/room {"profile"}` ends the open room session and opens a new one. Phone page, TV and
  extension show the profile name within one long-poll. A profile with `pin_hash` asks for the PIN on the device
  that switches. The TV gets a profile row in the u·tubot menu and a badge (checkpoint 5).
- **What switches in checkpoint 5:** persona choice, watch sessions, utterances, research sessions and tasks, screen
  asks, interests. **Not yet:** film states, the Later shelf, cut presets, web settings, the YouTube sign-in of the
  inherited player. Checkpoint 5 starts with a table of every `user`-keyed table in `db.py` and a rule per table
  (per profile, shared, later); the result is added to this file.
- **Guest mode:** `PUT /v1/me/room {"guest": true, "guest_label"?}`. Attribution rule in section 3. Ends by a second
  call, by a profile switch, or after `guest_max_hours`.
- **Speaker identification, data only now.** `utterances.attribution_method`, `attribution_confidence`,
  `attribution_scores_json` and `profile_voiceprints` exist from checkpoint 5. Today's methods are `active_profile`,
  `guest_mode` and `manual` (confidence 1.0). A later detector writes `voiceprint` with its confidence; below
  `[profiles] auto_min_confidence` the active profile stays and the row is marked `unknown`; a detector never switches
  the room by itself without a setting. Enrolment needs consent per profile, as device voice consent does. Raw audio
  is not stored; only the embedding.

## 10. Interests (owner decision 6, option A)

A background job (after a session ends, `priority=BACKGROUND`) reads, per profile: finished and abandoned videos of
the session (from `screen_history` and utterance positions), questions asked, feedback on remarks. One model call
proposes topics from a closed set of kinds (`topic`, `person`, `genre`, `channel`, `format`); each becomes
`interests` + `interest_evidence`. Weight decays with age. Nothing is inferred about health, politics, religion or
sexuality: a filter list and a prompt rule, with a test. Guests and sessions with `profiling = 0` are skipped.
The page shows each interest with its evidence lines; hide stops its use; delete removes evidence too.

---

## 11. Checkpoints

One pull request each, tested before review, flags default off. Without a TV: backend tests with a scripted screen
(posts to `POST /v1/device/screen` from fixtures), a scripted model and a fake `VoiceEngine`; the phone page's node
tests; `scripts/emulator_mock_backend.py` for TV steps; `scripts/happy_path.sh` stays green in every TV change.

| # | Scope | Acceptance tests | Needs |
|---|---|---|---|
| 0 | **Measurements, no product code.** Decision call time and tokens for a 1,500-token prompt on three local aliases; frame grab and vision time on 10 positions (fixtures in offline mode, then once on the owner's server); KittenTTS time for 220 characters; the voice bake-off of section 6. Filed as a research record. | A table in this file replaces 5.4's targets and section 6's unverified lines | owner's voice sample for the bake-off |
| 1 | **First usable step.** Tables `personas`, `persona_versions`, `voices` (built-ins read from the engine's voice list), `room_sessions` (default room and profile, `guest` flag stored), `utterances`, `watch_notes`. `WatchLoop` with screen state and transcript only; gate, decision, threshold, schedule, speech through the existing `[research] tts_*` settings behind `VoiceEngine`; routes of section 4 for personas, voices (list, preview), watch, events, speech; three seeded personas; phone page: Watch along switch, persona form, remark list with audio, Quiet and More. Contract section "Watch along", "Clients" note (TV: indicator only, in checkpoint 5; extension row `watch-along`). | `test_watch_e2e.py`: scripted TV plays a fixture video; scripted model returns one high and one low interest; exactly one utterance becomes `spoken`, placed in a transcript gap; the low one is `dropped`. `test_watch_no_spoiler.py`. `test_watch_gate.py` (each skip reason). `test_watch_schedule.py` (gap found, no gap, no timings, late). `test_personas.py` (versions append, restore). Restart test: session resumes, no remark twice. Budget test: the hard stop holds. Phone page screenshots at 412x915, light and dark. Measured on the owner's server: one 10 minute video, table of ticks, calls, engine seconds, remarks. | decisions 1 and 2; ten minutes at the TV |
| 2 | **Assistant and MCP.** `ToolRegistry`, `POST /v1/me/assistant`, confirmations, undo, `tool_audit`, `dev_request` adapter, `/mcp`, generated docs, the Help search. | `test_tools_*.py` per tool (schema, permission, guest refusal, confirmation required); `test_assistant.py` with 40 scripted sentences in English and Turkish (text), scored; `test_mcp_protocol.py` (initialize, list, call, bad token, foreign profile); a test that greps the registry for any tool that writes outside the configuration tables; docs regeneration check. | |
| 3 | **Vision and research while watching.** Frames into the loop, research allowance, fact-check remark with sources in the session. | Fixture frames and a scripted vision answer; allowance test; research failure keeps the loop alive; the YouTube gate is never called more often than `frame_every_s` allows (counted on a fake gate) | #436 merged |
| 4 | **Voices.** The engine chosen in checkpoint 0 as a service (operations task in evreniops), its adapter, cloning with consent, Turkish, the catalogue UI. | Adapter contract tests against the fake and a recorded engine reply; consent refused paths; delete removes every file; `local_only` test: no voice route can target a non-private address | decisions 3 and 4; the engine deployed |
| 5 | **Room profiles and guest.** `profiles`, `rooms`, `room_devices`, `/v1/me/room`, the `user`-keyed table audit, `profile_id` columns, phone and TV switch, TV badge and persona mark, guest attribution, voiceprint table (empty). | `test_room_switch.py` (two scripted devices see the new profile within one poll); `test_guest_attribution.py` (no guest row reaches a profile's sessions or interests); additive-migration test; emulator screenshots of the TV badge; a new happy-path step "profile switch" against the mock backend | decision 5; a second person for ten minutes |
| 6 | **Interests.** Job, tables, page, persona hints. | Scripted extraction; sensitive-category filter test; delete-all leaves no row; guest and `profiling = 0` skipped | decision 6 |
| 7 | **TV speech, extension, speaker identification research.** Remarks on the TV with volume lowering; the extension as screen and speaker; a research record on speaker embeddings with consent. | With their own plans; parity row closed or its exception recorded | live lane deployed (evreniops#250), phone app merged |

Order rule: 0 runs beside 1. 2 and 3 are independent after 1. 4 waits for 0. 5 may run before 4.

---

## 12. Risks, and what is not verified

| Risk | Effect | Answer |
|---|---|---|
| Decision calls too slow on the local alias | Remarks arrive late and are dropped | Checkpoint 0 measures; a small alias for the gate decision and the persona alias only for wording is the fallback |
| The loop takes engine time from cuts and asks | Slower interactive work | `priority=BACKGROUND`, the hard budget, one decision call per session at a time, numbers in `feature_calls` |
| Frames of YouTube videos load the paced gate | Fewer frames than planned, or other YouTube work waits | `frame_every_s`, the frame cache, a counter test; text-only is the working baseline |
| Films: no transcript, frames only near the start | A persona is nearly blind in films | Stated in the owner plan; film subtitles and TV-side frames are follow-ups (companion plan step 0 probes the TV frame) |
| Transcript timings wrong (auto captions) | A remark overlaps speech | `gap_margin_s`, feedback `late` raises the margin for the session; text-only fallback |
| Cloned voices of real people | Misuse | Consent record, local only, per-account visibility, delete everything |
| MCP as a new entry point | Unwanted changes | Token auth, confirmations, no code tools, audit, rate limit, off by default |
| Prompt injection through transcript or web pages | A persona tries to call tools | The watch loop has no tools; only its JSON fields are read. Tools run only from the owner's sentence or an authenticated MCP call |
| Profiles on top of `user`-keyed tables | Mixed history | Audit table first in checkpoint 5; `NULL` = default profile; nothing destructive |
| Scope | Never finished | Step 1 is small and complete; each later checkpoint is useful alone |

Not verified from here: the time of any alias for the decision prompt; frame grab time in production; whether the
phone page's audio may start without a tap inside the native shell when a remark arrives; every licence and language
statement of section 6; free GPU memory for a voice engine; whether film subtitles the TV picks reach the backend with
timings; the dependency weight of the Python MCP SDK; how the inherited player stores its YouTube account (for
profile switching); any speaker-embedding model.

---

## 13. Explicitly out of the first step

Voice edits and the assistant; MCP; frames, vision and research in the loop; cloning and Turkish speech; profiles
other than the default, guest UI (the `guest` column exists and is `0`); interests; any TV or extension code; speaking
on the TV; wake word changes; the companion task lane (step 1 uses its own long-poll route and moves onto the task
lane's events when that lane is merged); speaker identification.

## 14. New and changed files (checkpoint 1)

- New: `ai-backend/src/utubot/watch/` (`loop.py`, `gate.py`, `schedule.py`, `store.py`, `routes.py`, `personas.py`,
  `voices.py`, `engine.py`), `ai-backend/tests/test_watch_*.py`, `test_personas.py`, phone page modules for the switch,
  the persona form and the remark list.
- Changed: `ai/CONTRACT.md` ("Watch along", `features.watch`, "Clients"), `ai/BROWSER_EXTENSION_PLAN.md` (row
  `watch-along`), `ai-backend` (`db.py`, `app.py`, `config.py`, `config.example.toml`, `transcripts.py` for
  `transcript_until`), `docs/server.md`, the devlogs.
