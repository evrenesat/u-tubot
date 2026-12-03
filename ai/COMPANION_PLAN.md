# Smart-TV companion, plan v2: agent plan

Status: draft, revision 1, 30 November 2026. Nothing here is implemented. It waits for the owner's decisions in
[COMPANION_OWNER.md](COMPANION_OWNER.md); this document assumes the recommended option of each.
Record: UTB-517. Epic [#189](https://github.com/evrenesat/u-tubot/issues/189), pieces
[#180](https://github.com/evrenesat/u-tubot/issues/180) to [#188](https://github.com/evrenesat/u-tubot/issues/188).
Related: [VOICE_CONTROL_PLAN.md](VOICE_CONTROL_PLAN.md) (plan v1, kept), [CONTRACT.md](CONTRACT.md),
[RESEARCH_MODE_PLAN.md](RESEARCH_MODE_PLAN.md) ([#161](https://github.com/evrenesat/u-tubot/issues/161),
[#170](https://github.com/evrenesat/u-tubot/issues/170)), [BROWSER_EXTENSION_PLAN.md](BROWSER_EXTENSION_PLAN.md) (parity rule),
`realtime/README.md`, [evrenesat/r2t4](https://github.com/evrenesat/r2t4),
[evrenesat/conduktor](https://github.com/evrenesat/conduktor) `ARCHITECTURE.md`.

Scope: a durable **task lane** between phone, backend and TV; a **skill model** on top of it; the **context snapshot**
the TV attaches to a task; and the path that merges R2T4 into a u·tubot phone app. Plan v1's **live lane** (instant
commands, audio, the Go live server) stays as designed; section 9 maps v1's checkpoints into this plan.

---

## 1. Facts checked (repository state at `82f28bd9`)

### 1.1 How TV, phone and backend talk today

- **Format.** JSON over HTTPS, described by hand in `ai/CONTRACT.md` (1,419 lines). There is no `.proto` file and no
  protobuf dependency in this repository (searched: only a `gradle.properties` hit unrelated to the wire). R2T4 has
  `proto/r2t4/v1/{upload,prompt,admin,plugin,common}.proto` (Connect-RPC); its own Android client does not use the
  generated code. The owner's "we use protocol buffers" is therefore true for R2T4 only. Owner decision 2 settles it.
- **Auth.** One bearer token per paired device (`device_tokens`: id, user, sha256 of the token, device name, last
  used). `POST /v1/pair` redeems a 6-digit code. Browsers use a cookie session with a CSRF header on writes.
- **Server to client.** Nothing pushes from the Python backend. Clients long-poll: `?wait_ms=` up to 20 s on
  `insight`, `summary`, cut state. The TV's `UtubotCutFollower` waits 10 s per poll.
- **Client to server with retry.** `UtubotCutOutbox` ([#391](https://github.com/evrenesat/u-tubot/pull/391)): the TV
  saves a cut request in `SharedPreferences` at once, a background sender delivers it with a growing pause (5 s,
  factor 3, cap 5 min), the list survives an app restart, one key per (video, preset or prompt, mode, force) makes a
  second press the same request, and an item leaves only on confirmation or on a permanent 4xx. This is a
  device-side outbox with an idempotency key. It exists only for cut requests.
- **Results.** `inbox` table: one row per ready result (`cut`, `summary`, `research`, `captions`), dedup identity
  (`kind`, `video_id`, `result_id`), read state per user across devices.
- **Jobs.** `jobs` + `job_events` (append-only stage log), `cut_requests` with state, stage and progress. Work runs
  as tasks on the backend's single event loop; the backend is one FastAPI process that restarts on every deploy.
- **Live lane (plan v1).** `realtime/` (`utubot-rt`, Go, `coder/websocket`): one WebSocket per device, frames
  `hello`, `focus`, `say`, `listen`, `heard`, `command`, `ack`, `reply`, `ask`, `answer`. Delivery rule: a command is
  sent once, expires after 10 s, is never replayed. The server keeps no file. Checkpoints 1 (backend consent and
  history) and 2 (live server without models) are merged. No client speaks the protocol yet. The service is not
  deployed ([evreniops#250](https://github.com/evrenesat/evreniops/issues/250) is open).
- **Consent.** `device_voice` (per device: enabled, listen mode, speak, consent version), `user_voice` (retention),
  `voice_commands` (text history, no audio). Routes exist and are tested.
- **Speech.** `POST /v1/speech` (dictation, nothing stored) through the model gateway; the TV has raw microphone
  capture since [#176](https://github.com/evrenesat/u-tubot/issues/176) (`AudioCapture`, `UtubotSpeechInput`).
- **Screen knowledge on the TV.** `UtubotUiHost` (is the player the screen), `FocusDebouncer` and
  `PanelCoordinator` (the focused card), `UtubotGlobalSearch`, `UtubotSearchFocus`, `UtubotSearchRoute` (search text
  and mode), `UtubotFilmsProgress`, `UtubotFilmStates` (film history), `UtubotScreen`. No class collects these into
  one object today.
- **Research mode.** Planned ([#161](https://github.com/evrenesat/u-tubot/issues/161)); no code in `ai-backend/src`.
- **Measured engine times (plan v1, 26 November):** speech to text 0.34 s median for a 3 s clip; `coder` 3.0 s
  median and `fast` 12.2 s median for a 295-token intent prompt, because both aliases reason before they answer.

### 1.2 R2T4 (`evrenesat/r2t4`, MIT since 26 November)

- `android/` (Kotlin, Compose): `CaptureService` (foreground service), `AudioRecorder` (16 kHz mono, frames and 5 s
  chunks), `PromptRecorder` (energy threshold, silence or timeout ends a prompt), `WakeWordDetector` (Picovoice
  Porcupine, custom "R2T4" keyword, needs a personal access key), `ImageCapturer` (CameraX photo every 2 s),
  `UploadManager` (three queues, retry with backoff, backlog guard at 120 s), settings in DataStore.
- `server/` (Go): upload, prompt (placeholder answer), admin, plugins, file storage. No auth, no tests, no
  speech-to-text, no model. Its skeleton is already the origin of `realtime/`.
- Recorded result: 8 hours of capture on a Moto Z Play with under 1 % chunk loss on the LAN.

### 1.3 Conduktor patterns worth copying (read from its `ARCHITECTURE.md`)

- Every open task has **exactly one next step**, enforced by a database CHECK and by one pure `transition()`
  function; no other code writes the state columns. There is no "parked" state.
- **One write path** per change, with one audit row; a question and its task change in the same transaction.
- **No question ends in silence:** answered, defaulted after a timeout, or cancelled with its task.
- A restart never loses or duplicates a run; state is rebuilt from durable records.
- No model call sits on the liveness path; scheduling rules are deterministic code.
- Thresholds are named config values.

---

## 2. Shape

```
phone page / phone app / extension panel            TV app / extension tab
   (controller: asks, reads results)                 (screen: context, shows results)
        |            \                                   /            |
        |             \____ live lane (plan v1) ________/             |
        |                   WebSocket to utubot-rt: sound, instant commands, focus, "wake" hint
        |                                                             |
        |_______ task lane (this plan): HTTPS to the backend _________|
                 POST messages (idempotent)   GET events?after=<cursor>&wait_ms=
                               |
                        backend (Python, SQLite)
                 tasks, events, questions, contexts  -> skill runner -> model gateway (local aliases)
                                                     -> existing features (cuts, captions, summary, research, inbox)
```

Two lanes, two delivery classes. They share device tokens, consent and the message definitions.

| | Live lane (plan v1, unchanged) | Task lane (new) |
|---|---|---|
| Carries | play, pause, seek, part, cut on/off, audio frames, focus | every skill, questions to the owner, results, context snapshots |
| Guarantee | at most once, expires after 10 s, never replayed | at least once delivery, idempotent handling, so each effect happens once |
| Stored | nothing (text history after the fact) | every task, event, question and result, in the backend database |
| Offline device | "The TV is not connected", at once | the task waits or continues; the device catches up from its cursor |
| Transport | WebSocket on the Go live server | HTTPS long-poll on the backend; the WebSocket only carries a "wake" hint |
| Works without the live server | no | yes |

The rule that decides the lane: an action that is wrong when it arrives late goes on the live lane. Everything else is a
task.

---

## 3. The bus: options and recommendation

### 3.1 Requirements

1. A task accepted by the server is never lost: not by a backend restart, a sleeping phone, or a TV that is off.
2. A message sent twice has one effect (idempotency by message id).
3. A device that was offline receives what it missed, in order, and old screen pop-ups do not appear late.
4. The sender learns whether a message arrived (acknowledgement) and the server retries what was not acknowledged.
5. Clients: Java TV app on a forced old OkHttp line, a phone page with no build step and no npm, a Manifest V3
   extension whose background must not rely on memory that outlives a request, later a Kotlin phone app.
6. One user, a handful of devices, a few hundred messages a day. One small server. Nothing hosted on a development
   machine.
7. Task state, results and context must be deletable by the owner and expire by a retention setting.

### 3.2 Comparison

Broker facts are from their documentation as known at writing time; none was run for this plan (section 11).

| | A. Task table + event log + cursor (HTTPS long-poll, WebSocket hint) | B. NATS JetStream | C. MQTT (Mosquitto, persistent sessions, QoS 1) |
|---|---|---|---|
| Offline phone or TV | The log keeps events for `event_retention_days`; the device reads from its cursor | Durable consumer per device; replay from the stream | Persistent session queues QoS 1 messages per client id |
| Acknowledgement | Cursor advance is a cumulative ack; receipts for events that need proof ("shown") | Per-message ack, redelivery after `AckWait` | PUBACK per message, redelivery on reconnect |
| Retries | Device outbox retries POSTs; server re-runs open steps after a restart | Built in for delivery; task retries still ours | Built in for delivery; task retries still ours |
| Idempotency | Unique `(device_id, msg_id)` in the database, in the same transaction as the effect | Publish dedup by `Nats-Msg-Id` inside a time window; consumer side still ours | None at QoS 1 (duplicates expected); ours |
| Ordering | Total order per user by sequence number | Per stream | Per topic and client, in practice |
| Task state, results, deletion, retention | Same database, same transaction | A second store beside our database: needs an outbox to publish safely, and deletion in two places | Same as B |
| Durability on a crash | SQLite transaction (WAL) | File store, synced | Persistence file written at an interval; messages since the last save can be lost unless tuned |
| Client libraries | None: HTTP and JSON everywhere | nats.java in the TV fork, a JS client vendored into the page and the extension, nats.go | Paho in the TV fork, an MQTT-over-WebSocket JS client vendored, a Go client |
| Auth | Existing device tokens and cookie sessions | Tokens must be mapped to NATS accounts or an auth callout service | Tokens must be mapped to Mosquitto users and topic ACLs (dynamic security plugin) |
| Operations | No new service; backed up with the database | One more service: deploy, upgrade, monitor, back up the stream store, proxy rule | One more service: same list |
| Push latency | One long-poll wake-up (tens of ms on the LAN), or the WebSocket hint | Low | Low |
| Extras we would use | none | key-value store, request-reply | retained message for "current screen", last will for presence |
| Our own code to write and test | Delivery rules: about 400 lines plus the fault tests of section 8 | Adapter, auth mapping, outbox publisher, plus all task logic | Same as B |

### 3.3 Recommendation: A

Reasons, in order of weight:

1. **The task must live in our database in any case.** State, result, history, retention and deletion are product
   features. With a broker the truth is in two places, and publishing safely from a database needs a transactional
   outbox, which is option A's core. A broker would add work, not remove it.
2. **Idempotency is only real when the dedup record and the effect commit together.** That is one SQLite
   transaction in A. With B or C the consumer side still needs the same table.
3. **No new client library** in a forked TV app with an old toolchain, a page without a build step, and an
   extension with strict background rules. Long-poll is already the house pattern in all of them.
4. **No new service** on a small server. The backend restarting on a deploy only delays a long-poll by one retry;
   nothing is lost because nothing lives in memory.
5. **The scale does not need a broker.** A handful of devices per user.

What A costs: we own the delivery rules. Section 8 lists the fault tests that keep them honest, and they run in CI.

Kept open (owner option D): the message envelope (section 4) does not name a transport. If measured need appears (many
users, a second producing service, fan-out the log cannot serve), a broker can carry the same envelopes. Review trigger,
written as config-free facts: more than 50 connected devices on one server, or a second service that must publish tasks.

### 3.4 Why not put the task lane into the Go live server

The live server has no database by design and no access to transcripts, models config, inbox or users. Tasks need all
of these. The live server's part in the task lane is one small thing: a `wake` frame (section 5.4).

---

## 4. Messages

### 4.1 Definition and encoding (owner decision 2, option A assumed)

- New directory `proto/utubot/companion/v1/` with `envelope.proto`, `task.proto`, `context.proto`, `skill.proto`.
  These files are the single definition. R2T4's `prompt.proto` and `common.proto` are read as input, not copied
  one to one (they describe uploads of ambient audio, which this plan does not carry).
- **Wire encoding: proto3 JSON** (`application/json`), field names in `snake_case` (`preserving_proto_field_name`).
  Reason: the phone page and the TV app read JSON with what they have. Binary (`application/x-protobuf`) is a later
  switch by `Content-Type`, with no change to the definitions.
- **No generated code in the TV app, the page and the extension in the first step.** They keep hand-written
  parsers like today. Drift is prevented by **golden fixtures**: `proto/fixtures/companion/*.json`, produced and
  checked by a backend test that round-trips every fixture through the generated Python classes, and parsed by one
  test in each client (TV unit test, extension unit test, Go test once the live server reads them). A fixture that a
  client cannot parse fails that client's CI job.
- Generated code: Python (`protobuf` runtime, generated files committed, a CI check that regeneration is a no-op)
  and later Go and Kotlin. `buf` is used for lint and breaking-change detection only; it is a development tool,
  not a runtime dependency. If the `protobuf` Python package proves unwelcome in review, the fallback is the same
  `.proto` files with hand-written `pydantic` models checked against the fixtures.
- Compatibility rules: fields are only added; numbers are never reused; unknown fields and unknown event types are
  ignored by every side (already the rule of the live lane).

### 4.2 Envelope

```proto
message Envelope {
  string msg_id = 1;        // ULID made by the sender; the idempotency key
  string type = 2;          // "task.create", "context.snapshot", "question.answer", "receipt", ...
  string task_id = 3;       // empty for task.create (the server answers with it)
  int64 sent_at_ms = 4;     // sender's clock, informational
  oneof body { TaskCreate task_create = 10; ContextSnapshot context_snapshot = 11;
               QuestionAnswer question_answer = 12; Receipt receipt = 13; TaskCancel task_cancel = 14; }
}

message Event {              // server to device
  int64 seq = 1;             // per-server increasing number; order within a user is by seq
  string type = 2;           // "task.state", "context.request", "task.question", "task.result", "show", "reset"
  string task_id = 3;
  string audience = 4;       // "all", "device:<id>", "role:screen", "role:controller"
  int64 created_at_ms = 5;
  int64 expires_at_ms = 6;   // 0 = never; a device drops an expired event without showing it
  bool needs_receipt = 7;
  oneof body { TaskState task_state = 10; ContextRequest context_request = 11; Question question = 12;
               TaskResult task_result = 13; Show show = 14; }
}
```

### 4.3 Routes (backend, all under `/v1/companion`, all behind `current_user`, feature flag `[companion] enabled`)

| Route | Use |
|---|---|
| `POST /v1/companion/messages` `{"messages":[Envelope…]}` → `{"results":[{"msg_id","status":"accepted\|duplicate\|rejected","task_id"?,"error"?}]}` | Device to server. A batch commits message by message; a duplicate returns the first answer |
| `GET /v1/companion/events?after=<seq>&wait_ms=<0..20000>&roles=screen,controller` → `{"events":[Event…],"next":<seq>,"reset":false}` | Server to device. Returns at once when events exist after the cursor, else waits |
| `GET /v1/companion/tasks?open=1\|limit=` and `GET /v1/companion/tasks/{id}` | State for pages and for a device after `reset` |
| `DELETE /v1/companion/tasks/{id}`, `DELETE /v1/companion/tasks` | Owner deletes a task with its events, questions and context |
| `GET /v1/companion/skills` | The skill list with titles, input kinds and context needs, so every client shows the same buttons |
| `GET/PUT /v1/me/devices/{id}/context` | Screen-context consent per device (section 7) |

`GET /v1/me` gains `features.companion`. `/setup.json` is unchanged.

---

## 5. Delivery guarantees

### 5.1 Device to server (at least once, effect once)

- The device writes each Envelope to a **device outbox** before sending (TV: a generalised form of
  `UtubotCutOutbox`'s storage and backoff; page: memory plus `sessionStorage` for the open tab; phone app: R2T4's
  `UploadManager` reduced to one queue). It resends until the server answers `accepted`, `duplicate` or `rejected`.
- The server inserts `(device_key, msg_id)` into `companion_seen` and applies the effect **in one transaction**. A
  unique-constraint failure means duplicate: the stored answer is returned. `device_key` is the device token's id,
  or `session:<id>` for a cookie session.
- `rejected` is permanent (unknown skill, consent off, malformed, over a limit). The outbox drops the item and shows
  the reason, as the cut outbox does for a permanent 4xx. Network errors, 5xx, 408 and 429 are retried with the cut
  outbox's named backoff values.
- The cut outbox itself is not rewritten in this plan. Sharing one outbox class is a follow-up after step 2.

### 5.2 Server to device (at least once, in order, effect once)

- Every state change appends rows to `companion_events` in the same transaction as the change (transactional outbox).
- A device reads with its own cursor (`after`). The cursor is **held by the device** (TV: `SharedPreferences`; page:
  memory, starting from "now" minus open tasks). Asking again with the same cursor returns the same events: delivery
  is at least once. The device applies an event only when `seq` is greater than its cursor, then stores the new
  cursor: each event has one effect.
- The server records the highest `after` each device has asked for (`companion_cursors`). This is the **cumulative
  acknowledgement**: every event up to it was received. It drives "delivered to the TV" in the task state and the
  presence rule (a device that polled within `presence_window_s` counts as connected).
- Events with `needs_receipt` (a result card, a question) are confirmed by a `receipt` message with
  `state: shown | dismissed | expired | failed`. A task step that waits for a receipt has a deadline (section 6.3).
- **Ordering:** total order per user by `seq` (SQLite `AUTOINCREMENT`, never reused). The reader query uses
  `seq > after AND user = ?`. A long-poll reads only committed rows; with one writer process there is no gap that
  later fills in. If a second backend process is ever added, the reader must hold back rows younger than the oldest
  open write transaction; a test documents this assumption.
- **Late pop-ups:** `show` and `context.request` carry `expires_at_ms` (`show_ttl_s`, `context_request_ttl_s`). A TV
  that returns after hours drops them. The result is not lost: it is in the task, on the Tasks page and in the Inbox.
- **Log retention:** events older than `event_retention_days` are deleted. A device whose cursor is older gets
  `reset: true` and reloads open tasks from `GET /v1/companion/tasks?open=1`. This is the snapshot-then-log pattern.
- **Wake-up:** a held long-poll is released by an in-process `asyncio.Event` per user when a row is appended. No
  model call, no other work sits between the append and the release.

### 5.3 What "rock solid" means here, as testable statements

1. A `task.create` that got `accepted` is in the database and will reach a terminal state or a visible waiting state.
2. Killing the backend at any point of a task and starting it again leaves the task in a state from which it
   continues or fails with a class; no task stays "working" forever (section 6.3).
3. Sending any message twice, or any batch twice, changes nothing the second time.
4. A device that was offline for less than the log retention sees every event for it, in order, exactly once applied.
5. No result is shown on a screen after its `expires_at_ms`.
6. Every question ends answered, defaulted or cancelled.

Each statement has a test in section 8.

### 5.4 The live lane as an accelerator (after step 6)

When a device holds a live socket, the backend sends the live server a hint (`POST /rt/v1/wake {"user"}` with the
existing shared secret, best effort, no body data). The live server sends `{"t":"wake","seq":N}` to the user's devices,
which then read `/v1/companion/events`. A lost hint costs nothing: the long-poll or the next poll delivers the event.
The hint never carries task data, so the live server still keeps no state and no file.

---

## 6. Tasks and skills

### 6.1 Tables (all additive)

```
companion_tasks(
  id TEXT PRIMARY KEY,                 -- ULID
  user TEXT NOT NULL, skill TEXT NOT NULL, skill_version INTEGER NOT NULL,
  origin_device TEXT NOT NULL, target_screen TEXT,          -- device ids
  input_json TEXT NOT NULL,            -- TaskCreate.input: text, args
  status TEXT NOT NULL,                -- open | done | failed | cancelled
  next_kind TEXT,                      -- run | waiting_device | waiting_owner | waiting_job | scheduled
  next_ref TEXT, next_at REAL,         -- step name / question id / job id; deadline or retry time
  step TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0,
  context_id TEXT, result_json TEXT, error_class TEXT, error_text TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, finished_at REAL,
  CHECK ((status = 'open') = (next_kind IS NOT NULL)))
companion_events(seq INTEGER PRIMARY KEY AUTOINCREMENT, user, task_id, type, audience, body_json,
                 created_at, expires_at, needs_receipt)
companion_seen(device_key TEXT, msg_id TEXT, answer_json TEXT, at REAL, PRIMARY KEY(device_key, msg_id))
companion_cursors(device_key TEXT PRIMARY KEY, user, acked_seq INTEGER, roles TEXT, polled_at REAL)
companion_questions(id TEXT PRIMARY KEY, task_id, text, options_json, default_option, state, answer,
                    asked_at, deadline_at, answered_at, answered_by)
companion_contexts(id TEXT PRIMARY KEY, user, device_id, task_id, taken_at, body_json, frame_path, expires_at)
companion_steps(task_id, step, attempt, state, started_at, ended_at, output_json, error_class,
                PRIMARY KEY(task_id, step, attempt))
device_context(device_id TEXT PRIMARY KEY, user, share_screen, share_history, share_frame,
               consent_version, consented_at, updated_at)
```

### 6.2 State machine (copied in spirit from Conduktor)

- One pure function `transition(state, event) -> (state, events_to_append)` in `companion/transition.py`. One
  function `_apply` is the only SQL that writes `status`, `next_*` and `step`. A test greps for other writers.
- The CHECK constraint makes "an open task with no next step" impossible to store.
- Next kinds:
  - `run`: the runner should execute step `next_ref` now.
  - `waiting_device`: a `context.request` or a `show` with receipt was sent; `next_at` is the deadline.
  - `waiting_owner`: question `next_ref` is open; `next_at` is its deadline.
  - `waiting_job`: an existing feature's job runs (a cut request, a research request); `next_ref` is its id.
  - `scheduled`: a retry at `next_at` after a transient failure.
- Events: `created`, `step_done`, `step_failed(class)`, `context_received`, `device_timeout`, `question_answered`,
  `question_defaulted`, `job_finished`, `cancel`, `deadline`.
- Failure classes: `engine_busy`, `engine_error`, `device_offline`, `consent_off`, `no_context`, `bad_input`,
  `timeout`, `internal`. Transient classes (`engine_busy`, `engine_error`) retry up to `max_attempts` with a growing
  pause; the others end the task with a sentence for the user.

### 6.3 The runner

- One in-process loop in the backend (the pattern of cut builds). On start it selects `status='open' AND
  next_kind='run'` and the waiting tasks whose `next_at` has passed, so a restart resumes everything. No lease and no
  heartbeat: there is one runner process, and the selection on start is the recovery.
- A step that was running when the process died is run again. Steps are written so that a second run is harmless:
  `companion_steps` stores each finished step's output, and the runner skips a step whose output exists. A model call
  that was cut off is simply made again.
- Deadlines are checked by the same loop from `next_at`. No model call decides whether work is stalled.
- Model calls use the existing `llm.py` with `INTERACTIVE` priority. They sit behind the model queue of
  [#402](https://github.com/evrenesat/u-tubot/issues/402), so a task shows "Queued, N ahead" like a cut.
- Limits (named in `[companion]`): open tasks per user, tasks per minute, input text length, snapshot bytes, frame
  bytes, visible items per snapshot.

### 6.4 Skill = a typed task

A skill is declared in code (`companion/skills/<id>.py`) as one frozen dataclass. No plugin loader, no DSL.

```python
Skill(
  id="what_am_i_seeing", version=1, title="What am I seeing?",
  input=InputSpec(text="optional"),                       # none | optional | required, plus typed args
  context=ContextNeeds(screen=True, playback=True, search=True, visible=True, recent=True,
                       transcript_window_s=90, frame="if_allowed"),
  steps=("need_context", "gather", "answer", "report"),
  result=ResultType.TEXT,                                 # see below
  report=Report(screen="card", controller="text", inbox=True, speak="if_on"),
  cost=Cost.INSTANT,                                      # instant | confirm
  model_task="companion.answer", prompt_key="companion/what-am-i-seeing",
  deadline_s=cfg.companion.default_deadline_s)
```

- **Step kinds** (a fixed set, each one function with a test):
  `need_context` (ask the target screen for a snapshot, wait, fall back as section 7.4 says),
  `gather` (server side: transcript window around the position, summary, cut, video or film metadata, the user's
  state for the visible items: watched, in the watchlist),
  `answer` (one model call with a prompt from a prompt set, JSON or text out, one repair round),
  `search` (the research pipeline of the research plan, when it exists),
  `job` (start an existing feature and wait for it: cut, HQ captions, summary),
  `ask_owner` (a question with 2 to 4 options, a default and a deadline),
  `report` (write the result, append `task.result` and `show`, add the Inbox row).
- **Result types:** `TEXT` (short text, optional "more"), `TEXT_WITH_SOURCES` (research), `VIDEO_LIST` (ids the TV
  shows as an ordinary result row), `STARTED` (an existing feature took over; its own notice follows), `NONE` (a
  sentence saying why not).
- Every result of every type is one `Result` message (section 13): title, Markdown, images, source references
  and actions, shown by one renderer in the style that the settings choose.
- **Reporting** is the same for all skills: `task.state` events while it works (`queued`, `looking`, `thinking`,
  `needs_answer`), then `task.result` to all devices and a `show` to the target screen with a time to live. The Inbox
  gets a row of kind `answer` (additive to the four kinds of today). Spoken output follows plan v1's rules.
- **Prompts** are prompt sets (the existing mechanism), so the owner can edit them on the Prompts page.
- **Untrusted text.** Titles, channel names, search results and page text are quoted as data in the prompt. No skill
  can delete, pay, or leave the owner's devices. A skill with `cost=confirm` always asks first (decided by code).

### 6.5 Skills planned

| Skill | Input | Context | Result | Step |
|---|---|---|---|---|
| `what_am_i_seeing` | none or a short hint | all | TEXT | 1 |
| `ask_about_this` | question (required) | playback, transcript window, metadata, frame if allowed | TEXT | 3 |
| `ask` (general purpose) | question (required) | all, used if relevant | TEXT | 3 |
| `research` | question or a research prompt key | playback, metadata | TEXT_WITH_SOURCES | 5, after [#161](https://github.com/evrenesat/u-tubot/issues/161) |
| `find_to_watch` | description | recent, visible, search | VIDEO_LIST | 5 |
| existing actions (cut, captions, summary) as `job` skills | as in plan v1's tool table | playback | STARTED | 7 |

### 6.6 Choosing a skill

- Steps 1 to 3: the client names the skill (a button, or a text box under a chosen skill). No model chooses.
- From step 7 (speech): plan v1's two stages stay. Stage 1 (phrases, no model) yields live tools. Stage 2's model
  answers one JSON object that is either a live tool or `{"skill","text"}`. An unknown or failed choice becomes the
  general `ask` skill with the heard text, never silence.

### 6.7 Questions to the owner

`ask_owner` creates a `companion_questions` row and moves the task to `waiting_owner` in one transaction. The
`task.question` event goes to all devices: the TV shows the text with up to 4 options; the phone shows the same. Any
device answers with `question.answer`; the first answer wins, later ones get `duplicate`. At `deadline_at` the default
option is applied (`question_defaulted`) or, when the skill declares no default, the task is cancelled with "No answer".
Cancelling a task cancels its open question in the same transaction.

---

## 7. Context snapshot

### 7.1 Content

```proto
message ContextSnapshot {
  string device_id = 1; int64 taken_at_ms = 2; string app_version = 3;
  Screen screen = 4;          // kind: player | browse | search | films | film_detail | inbox | menu | settings | other
                              // section: "Home", "Subscriptions", "Films", ...
  Item focused = 5;           // kind: video | film | episode | channel | playlist | chip | button; id; title;
                              // channel or year; row title; index in row
  repeated Item visible = 6;  // the row or grid on screen, at most max_visible_items, in screen order
  Search search = 7;          // text, mode (youtube | films | all), chips, result_count
  Playback playback = 8;      // source (youtube | film), id, title, channel, duration_s, position_s, playing, rate,
                              // cut {active, label, part, parts}, captions track, audio track
  repeated Recent recent = 9; // last max_recent_items opened or watched: id, kind, title, at_ms, position_s, finished
  repeated string recent_searches = 10;
  Frame frame = 11;           // only when asked and allowed: jpeg bytes ref, width, height, position_s
  repeated string omitted = 12; // parts left out and why: "frame:not_allowed", "recent:consent_off"
}
```

Plan v1's `focus` frame is the `screen` + `focused` + `playback` part of this message. From step 6 the TV builds both
from one class.

Resolved on the server, not sent by the TV: the transcript window around `position_s`, the summary, the cut, film
metadata and cast (from the films catalogue), and the user's own state of each visible item.

### 7.2 Capture

- **On demand only.** A task's `need_context` step appends `context.request` (which parts, deadline) for the target
  screen. The TV builds the snapshot on the main thread from the classes of 1.1 and sends it as a
  `context.snapshot` message through its outbox. Nothing is streamed or collected when no task asks.
- New TV classes in `common/.../utubot`: `UtubotCompanionFeed` (long-poll, cursor), `UtubotCompanionOutbox`,
  `UtubotContextSnapshot` (builder; pure function of small inputs so it is unit-tested), `UtubotRecentRing` (last
  items and searches, on disk, bounded), `UtubotCompanionCard` (overlay: "Looking…", the answer, a question with
  options; takes focus only for a question), `UtubotCompanionSettings` (consent switches). Hooks in upstream files stay
  small and go into `ai/APP_INTEGRATION.md`.
- **Target screen** is chosen by plan v1's rule: the pinned screen, else the only connected one, else the one that
  plays, else the one that polled last. "Connected" is the presence rule of 5.2.
- **Frame** (step 4, behind the gate of step 0): first choice is a picture taken by the app from its own player
  surface (`PixelCopy` on the player's surface). Whether this works on the owner's TCL for YouTube and for film
  streams is **not verified** (section 11). Second choice for YouTube and for a film whose file the server already
  has ([#403](https://github.com/evrenesat/u-tubot/issues/403)): the server takes the frame at `position_s` with the
  Watched pipeline. Third choice: the phone camera in robot mode (R2T4's `ImageCapturer`, one photo on demand).
  The snapshot's `omitted` says which was used or why none.

### 7.3 Storage and retention (owner decision 4, option A assumed)

- A snapshot is stored only as part of a task (`companion_contexts`), never on its own. Frames are files under the
  backend's data directory, named by context id, never by title.
- Retention follows the task: `retention_days` of the user (0, 7, 30; default 30; the existing `user_voice` setting
  is reused so there is one retention value). With 0 the context row and the frame are deleted when the task ends and
  only the answer stays in the Inbox until dismissed.
- Deleting a task deletes its events, steps, questions, context and frame in one transaction plus one file removal.
- Snapshots, frames, search texts and titles never appear in a log line. A test greps the log after a full task.

### 7.4 When the context cannot be had

| Case | Behaviour |
|---|---|
| No screen connected | Skill continues without a snapshot if its `context` allows; the answer says "The TV is not connected, so I could not see its screen." A skill that needs the screen ends with `device_offline` |
| Screen does not answer within `context_request_ttl_s` | Same as above, class `timeout` in the step record |
| Consent off on the target device | Task ends with `consent_off` and a sentence that names the switch; no request is sent to the TV |
| A part is not allowed (history, frame) | The TV leaves it out and lists it in `omitted`; the prompt tells the model what is missing |

### 7.5 Privacy and consent ([#188](https://github.com/evrenesat/u-tubot/issues/188))

- Three switches per device, all off by default, stored in `device_context`: **share the screen**, **share recent
  history**, **share a picture of the frame**. Switching one on shows the server's consent text (same mechanism as
  voice consent: `consent_version`).
- Indicator: the TV shows an eye symbol for `context_indicator_s` each time it sends a snapshot, and the task card
  names what was sent ("screen, history"). The phone's result shows the same line.
- All inference through the model gateway's local aliases. A cloud alias is used only if owner decision 6 option B is
  taken, only for `research`, and never receives a snapshot or a frame; a test asserts the request body of a
  cloud-routed call contains no snapshot field.
- Other apps on the TV (owner decision 3 option C) are not in this plan's steps. Step 0 researches what a
  notification-listener grant exposes and writes the finding; building it needs a new owner decision.

---

## 8. Tests

Never YouTube, never a real model, never a real microphone, never another real service (repository rule).

- **Backend unit:** `test_companion_transition.py` (every state and event pair: allowed result or refused; the CHECK
  constraint rejects an open task without a next step), `test_companion_messages.py` (accepted, duplicate with the
  same answer, rejected, batch, limits), `test_companion_events.py` (cursor, order, audience filter, expiry, reset
  after retention, long-poll wake-up within a bound), `test_companion_questions.py` (answer, second answer, default
  at the deadline, cancel with the task), `test_companion_retention.py`, route-auth enumeration, additive-migration
  test, `test_companion_fixtures.py` (golden fixtures round-trip).
- **Backend fault set (`test_companion_faults.py`), the proof of 5.3:**
  1. Stop the app object after each step boundary of a task and build a new one on the same database: the task ends
     `done` with one result and one Inbox row.
  2. Post every message of a full run twice, and the whole batch twice: database state equals the single run.
  3. A fake TV that never polls: the task ends by the rule of 7.4, never stays open past its deadline.
  4. A fake TV that polls with an old cursor, with a repeated cursor and after the retention window: it applies each
     event once, in order, and handles `reset`.
  5. A `show` delivered after its expiry is dropped by the client model and still present on the Tasks page.
  6. Engine busy twice then fine: two `scheduled` retries, one result. Engine down past `max_attempts`: `failed`
     with class `engine_busy` and a sentence.
- **Happy-path integration test (the acceptance of step 1), `test_companion_e2e.py`:** a real backend app on a
  temporary database with a scripted model, a scripted "phone" (HTTP client) and a scripted "TV" (the same feed and
  outbox logic as the app, driven by a fixture snapshot). Flow: phone posts `task.create(what_am_i_seeing)`; TV
  receives `context.request`, posts the snapshot; the model stub receives a prompt that contains the search text
  and the focused title from the fixture; both sides receive `task.result`; the TV posts `receipt shown`; the task
  is `done`; the Inbox has one row.
- **TV:** unit tests for the snapshot builder (each screen kind), the feed's cursor rule, the outbox, the card
  model, the fixture parser; an emulator run against `scripts/emulator_mock_backend.py` (which gains the companion
  routes) with screenshots of "Looking…" and the answer card, on the 1920x1080 TV image, no network route out.
- **Web UI:** the page's module tests as the other pages have; desktop and phone screenshots on live-like data
  before merge.
- **Result display (section 13):** `test_companion_result.py` (Markdown to blocks for every block kind, unsafe
  input, image references rewritten to assets, a remote image never reaches a client), `test_companion_presentation.py`
  (the order of defaults and overrides, every style), TV unit tests for the layout function (banner, side panel in
  its three modes and full screen against a caption rectangle at the top, at the bottom and absent: the rectangles
  never intersect), emulator screenshots of each style over a playing local video with the captions harness on, and
  desktop and phone screenshots of the viewer.
- **Extension, phone app, live server:** with their steps (9).

---

## 9. Checkpoints

One pull request each, tested as section 8 says before any review. Feature flag `[companion] enabled` (default
`false`); rollback of any step is that switch or a revert with no database step. The parity rule applies: the
extension's row `companion` is added to the matrix of `ai/BROWSER_EXTENSION_PLAN.md` in step 1.

| # | Scope | Proven by | Needs |
|---|---|---|---|
| 0 | **Research on screen context, no product code.** (a) Read the TV code and list, per screen kind, which fields of 7.1 are available and from which class. (b) With the owner's yes, one read-only probe build on the TCL: `PixelCopy` of the player surface for a YouTube video and a film stream; result is a picture or a named failure. (c) What a notification-listener grant exposes about other apps' playback on Android TV (documentation, then an emulator check). (d) Time and quality of the vision alias on 10 frames. (e) `buf` and the Python `protobuf` runtime in CI. Registered as a research item. | A findings table in this file (section 11 replaced by measurements); each "not verified" line is verified or assigned | owner yes for (b) |
| 1 | **First visible value: "What am I seeing?"** Backend: tables, `transition`, messages and events routes, runner, skill registry with `what_am_i_seeing` (text context only, no frame), consent routes, retention, Inbox kind `answer`, `.proto` files and fixtures, contract section "Companion". TV: feed, outbox, snapshot builder, recent ring, card, consent switches, indicator. Web UI: a "Companion" page with the skill button, the task's state and the answer; consent switches on the TVs page. Mock backend routes. Extension matrix row. | `test_companion_e2e.py`; the unit tests of section 8; emulator screenshots of the card; on the owner's server: pressing the button on the phone shows the answer on the TV and the phone | decisions 1 and 2; ten minutes at the TV |
| 2 | **Robustness proof and task handling.** The fault set, deadlines, retries with classes, cancel, delete, the Tasks page (list, state, what was sent, delete), "Queued, N ahead", log-grep privacy test, named limits. Follow-up issue for one shared outbox class with the cut outbox. | `test_companion_faults.py` passes and is a required CI step from here on | |
| 3 | **Asking.** Skills `ask_about_this` and `ask`; `gather` with transcript window, metadata and item state; `ask_owner` questions on TV and phone; text box and dictation (`POST /v1/speech`) on the Companion page; a "Ask" entry in the TV's u·tubot menu using the TV microphone capture of #176. An evaluation set of 30 question lines with fixture snapshots, scored against scripted answers in CI and against the real alias once on the owner's server. | question tests; e2e with a question and a default; the scored table recorded in the devlog | |
| 3b | **Showing results (section 13).** `Result` and `Presentation` messages and fixtures; Markdown to blocks on the backend; the asset route for images; the TV renderer with the three styles (banner, side panel with overlay, resize and crop, full screen), the subtitle rule, actions; settings (per user, per skill) on the web settings page and the per-request override; the phone viewer, the in-page notice and the notification choice of owner decision 8; the step 1 card becomes the banner style of this renderer. | the result and presentation tests of section 8; emulator screenshots of every style while a video with captions plays, none covering the captions; a research-shaped fixture result (headings, list, two images, three sources, two actions) shown on the TV and in the phone viewer | owner decisions 8 and 9 |
| 4 | **Frame as context** (only the route step 0 proved). `share_frame` consent, frame capture or server-side frame, vision step, "who is this?" with the film's cast list. | unit tests with fixture frames and a scripted vision answer; one recorded run on the owner's TV | step 0 (b) passed |
| 5 | **Research and finding.** `research` as a skill over the research pipeline, its answer a `Result` with sources and images shown by the renderer of step 3b; `find_to_watch` with `VIDEO_LIST` shown as a normal result row. | skill tests with the research plan's fakes; emulator screenshots of the research result pop-up and of the result row | research mode checkpoints of [#161](https://github.com/evrenesat/u-tubot/issues/161) |
| 6 | **Join the live lane** = plan v1 checkpoint 3 (TV as a screen: live client, focus reporter, executor, overlay) plus the `wake` hint (5.4) and one snapshot/focus builder. | plan v1's tests for its checkpoint 3; a test that a lost `wake` changes nothing but the delay | live server deployed ([evreniops#250](https://github.com/evrenesat/evreniops/issues/250)) |
| 7 | **Speech starts tasks** = plan v1 checkpoints 4 and 5 (audio, speech to text, stage 2, the Talk button, model measurement), with stage 2 able to answer a skill (6.6) and existing actions wrapped as `job` skills. | plan v1's text set extended by 30 skill lines; the measured table | 10 minutes of recordings |
| 8 | **Phone app** = plan v1 checkpoint 6, with `phone/core` holding the feed, the outbox and the message classes (section 10). | JVM tests of `phone/core` against the golden fixtures and a fake backend; a signed build pairs and runs the step 1 flow | a phone; go for the first public release |
| 9 | **Robot mode** = plan v1 checkpoints 7 to 10 (replies, questions about the video are already skills, TV microphone, wake word bake-off, spoken replies), plus the camera as an on-demand context source if decision 3 option D is taken. | plan v1's bars | an old phone, the TCL |
| 10 | **Extension**: the playing tab as a screen for the task lane (snapshot from the page: title, position, search text, visible results), the panel as a controller. Starts with the background-rules check; long-poll per request fits them better than a socket. | e2e on the stand-in pages; the matrix row tied to tests or to a recorded exception | |
| 11 | **Privacy finish and the owner's evening** = plan v1 checkpoints 11 and 13 for both lanes. | every line of 7.5 and of plan v1's 2.13 has a test or a recorded check | an evening |

Mapping of plan v1's checkpoints: 0, 1, 2 done; 3 → step 6; 4, 5 → step 7; 6 → step 8; 7, 9, 10 → step 9; 8 → step 3
(as a skill, without waiting for speech); 11, 13 → step 11; 12 → step 10. Plan v1's file gets a status line pointing
here in step 1's pull request; its contract and its measured numbers stay valid.

Order rule: step 0 runs beside step 1 and blocks only step 4. Steps 1 to 5 (3b included) need no live server.
Step 3b may run before step 3 if the owner wants the display first; it depends only on steps 1 and 2. One Android build
runs at a time on the build host.

---

## 10. R2T4 merge path

Owner decisions 1 and 2 of plan v1 (26 November) already say: one phone app with two modes in this repository, R2T4's
`android/` and `server/` copied under MIT. Plan v2 changes what the phone app connects to, not that decision.

| Stage | What moves | Result |
|---|---|---|
| M0 (done) | `server/` skeleton → `realtime/`; `scene-analyser/` → `ai-backend/src/utubot/watch/` | listed in the two `THIRD_PARTY.md` files |
| M1 (step 1) | Ideas only: R2T4's `prompt.proto` and `common.proto` are read when `proto/utubot/companion/v1/` is written | one message definition for all clients |
| M2 (step 8) | `android/` → `phone/` (`dev.utubot.phone`): `AudioRecorder`, `PromptRecorder`, `CaptureService` shell, settings pattern kept; `R2T4Client` replaced by the task-lane client (feed + outbox) and the live client; `UploadManager` reduced to the one outbox queue with its retry and backlog guard; cleartext flag removed; pairing with the existing routes | classic mode: Companion screen (skills, tasks, answers), Talk, the web UI in a WebView |
| M3 (step 9) | Robot mode: foreground service with the microphone type, wake word behind `WakeWordEngine` (open engine if it passes plan v1's bar; Porcupine with the "R2T4" keyword only in a private flavour), spoken replies | hands-free: wake word → utterance → live tool or task → spoken and on-screen result |
| M4 (step 9, only with decision 3 option D) | `ImageCapturer` as an on-demand context source: one photo when a task asks, never periodic | "what am I seeing?" for apps outside u·tubot |
| M5 (after step 9) | R2T4's README points to u·tubot; the repository is archived | one code base |

Not carried over: continuous ambient audio upload, a photo every 2 seconds, file storage per device, plugins,
Connect-RPC. Reason: plan v1 decision 8 (privacy) and the task lane replacing the upload path.

UX on top of the wake word: after the wake word the TV shows the microphone symbol and "Listening…" (live lane); the
heard text appears; a live tool acts at once; a skill shows its task card with state, and the phone speaks the result
if speech is on. A task started by voice is the same task object as one started by a button, so it is on the Tasks
page and in the Inbox.

---

## 11. Risks, and what is not verified

### 11.1 Risks

| Risk | Effect | Answer |
|---|---|---|
| Home-made delivery rules have a bug | A lost or doubled task | Small rule set (5.1, 5.2), the fault set as a required CI step, transport-neutral envelope if a broker is ever wanted |
| Local model slow or busy | "What am I seeing?" takes 5 to 30 s | State events at once, the model queue's "N ahead", retry classes, a deadline with a clear sentence; measured in step 1 on the owner's server |
| Frame capture impossible on the TCL | No picture context from the TV | Step 0 probe before step 4 is planned in detail; server-side frame and phone camera as other routes |
| Snapshot holds private history | More sensitive data at rest than today | Three consent switches, retention, delete, no logging, local models only |
| Two lanes confuse the code | Duplicate focus/snapshot logic | One builder class on the TV from step 6; one message definition directory |
| Protobuf tooling friction in four builds | Slow first step | Only Python generates code in step 1; clients are held by golden fixtures; pydantic fallback named in 4.1 |
| Long-poll through the reverse proxy times out early | Needless reconnects | `wait_ms` cap stays 20 s as for the existing long-polls, which pass the proxy today |
| Plan v1 work stalls behind the undeployed live server | Voice late | Steps 1 to 5 do not depend on it |
| A result covers the picture or the subtitles at a bad moment | Annoying while watching | Banner by default during playback, the layout function keeps captions clear and is tested, one key dismisses, every style and time is a setting |
| Resizing the player surface stutters on the old player line | Side panel "resize" unusable on some streams | Overlay is the default mode; resize and crop are checked on the emulator and on the TCL in step 3b and hidden per device if they fail |
| Phone notifications need a push service | Either no notification with the page closed, or metadata through a vendor's servers | Owner decision 8; the recommended route uses only our own connection |
| Scope creep into a general agent | Never finished | Fixed step kinds, fixed skill list, no step composition by a model, anti-bloat check in each review |

### 11.2 Not verified from here

- Whether `PixelCopy` (or any in-app method) returns the video frame on the owner's TCL for YouTube and for film
  streams. Step 0 (b).
- What other apps' playback a notification-listener grant exposes on that TV. Step 0 (c).
- NATS JetStream and Mosquitto behaviour is from documentation as remembered, not from a run: the JetStream
  duplicate window, Mosquitto's persistence interval and its dynamic-security plugin. If the owner picks option B or
  C, a one-day spike must confirm these before a plan is written for it.
- Time of the `coder` alias for a snapshot-sized prompt (about 1,500 tokens in, 150 out). Plan v1 measured 295
  tokens in. Step 1 measures on the owner's server.
- Whether the committed generated Python protobuf files pass the repository's `ruff` rules without an exclusion.
- The extension's background rules against a 20 s long-poll (step 10 starts with it).
- Whether the player surface of the inherited player (ExoPlayer 2.10 line) can be scaled or cropped smoothly during
  playback on the TCL, for YouTube and for 4K film streams. Step 3b checks it; overlay mode does not depend on it.
- How the inherited subtitle view and the HQ captions place cues (bottom, top, positioned cues), and whether its
  bounds can be read and moved from u·tubot's classes with a small hook. Read in step 3b before the layout is built.
- Whether the installed phone page can show a notification with two action buttons on the owner's phone browser while
  the page is closed, without a vendor push service. Assumed no; owner decision 8 is written on that assumption.

---

## 12. New and changed files (step 1 and 2; later steps list theirs in their pull requests)

- New: `proto/utubot/companion/v1/*.proto`, `proto/fixtures/companion/*.json`, `ai-backend/src/utubot/companion/`
  (`transition.py`, `store.py`, `runner.py`, `routes.py`, `skills/`, `context.py`, generated `pb/`),
  `ai-backend/tests/test_companion_*.py`, web UI pages `companion.js` and `tasks.js`, TV classes of 7.2 with tests.
- Changed: `ai/CONTRACT.md` (section "Companion", `features.companion`, Inbox kind `answer`, "Clients"),
  `ai/APP_INTEGRATION.md`, `ai/BROWSER_EXTENSION_PLAN.md` (matrix row), `ai/VOICE_CONTROL_PLAN.md` (status line),
  `ai-backend` (`db.py`, `app.py`, `config.py`, `config.example.toml`, `inbox.py`, `webroutes.py`),
  `scripts/emulator_mock_backend.py`, `.github/workflows/utubot-ci.yml` (fixture and regeneration checks),
  `docs/server.md`, `docs/development.md`, the devlogs.

---

## 13. Showing results (owner requirement, 30 November)

Owner's words: research results pop up on the TV as Markdown on a semi-transparent modal, with images. Styles: full
screen; a half-screen side panel, with or without cropping or resizing the content behind it; a top banner for answers
while something plays. The phone is notified too and shows the result, with preview or open from the notification.
All of it configurable.

### 13.1 Result model

One message for every skill and every client. The server builds it in the `report` step and stores it as
`companion_tasks.result_json`.

```proto
message Result {
  string task_id = 1; string skill = 2;
  string title = 3;                 // one line, plain text
  string summary = 4;               // at most summary_max_chars, plain text: the banner and the notification show this
  string markdown = 5;              // the full answer as written by the skill (kept for export and re-rendering)
  repeated Block blocks = 6;        // the same content, parsed by the server; clients render blocks, not Markdown
  repeated Image images = 7;        // id, asset path on our server, width, height, alt text, source ref index
  repeated SourceRef sources = 8;   // n, title, site name, url, quote (the research plan's source record)
  repeated Action actions = 9;      // id, label, kind, args
  Presentation presentation = 10;   // the resolved style for the target screen (13.3)
  int64 created_at_ms = 11;
}
message Block {                     // kind: heading | paragraph | list | quote | code | image | table | rule
  string kind = 1; int32 level = 2; bool ordered = 3;
  repeated Span spans = 4;          // text with bold, italic, code, link (-> source ref n or action id)
  repeated Block items = 5;         // list items, table rows and cells
  string image_id = 6;
}
```

- **Markdown subset:** headings (3 levels), paragraphs, bold, italic, inline code, ordered and unordered lists (2
  levels), block quotes, code blocks, images, links, simple tables, rules. Raw HTML is dropped as text.
- **One parser, on the backend** (`companion/markdown.py`, a small own parser for exactly this subset with tests; no
  Markdown library in the TV app, the page, the extension or the phone app). Clients draw `blocks`. This is what makes
  "one renderer" true across four clients: they share the block list, and each has one small drawing routine.
- **Images.** A skill may reference an image by URL (research) or attach bytes (a frame, a poster). The backend
  fetches a remote image once through the existing address guard (`urlguard.py`), checks type and size, scales it to
  `image_max_px`, stores it under the task and serves it at `GET /v1/companion/assets/{id}` (authenticated, the
  task's user only). A client never loads an image from a third-party address, so no outside site learns what the TV
  shows. An image that cannot be fetched becomes its alt text. Limits: `images_per_result`, `image_max_bytes`.
- **Source references** are numbered. A link in the text points to a source number. On the TV a source is not a web
  link to follow; the "Sources" action lists them and "Send to phone" opens the chosen one in the phone viewer.
- **Actions** are typed, never free code: `open_video {id}`, `open_film {…}`, `play_at {position_s}`, `start_skill
  {skill, text}` (a follow-up such as "Tell me more" or "Research this"), `show_sources`, `send_to_phone`,
  `expand` (banner to side panel to full screen), `keep` (stays in the Inbox), `dismiss`. A client ignores an action
  kind it does not know. Running an action from the TV or the phone is a message on the task lane (`action.run`,
  idempotent by `msg_id`), so a double press runs once.

### 13.2 The TV renderer

One class family, `UtubotResultView` (layout function, block drawing, focus and keys), replaces step 1's card. It
draws a `Result` in one of three styles:

| Style | What it is | Playback | Keys |
|---|---|---|---|
| `banner` | A strip at the top: title, `summary`, at most one small image, up to two actions. Semi-transparent. Leaves after `banner_seconds` unless focused | Continues | Down or OK expands to the configured larger style; Back dismisses |
| `side_panel` | Half of the screen (`panel_width_fraction`, `panel_side` left or right), scrollable blocks, images at panel width, actions at the end | Continues by default (`pause_playback` setting) | Up and down scroll; left or Back returns focus to the player; OK on an action runs it |
| `fullscreen` | The whole screen, semi-transparent over the content (`backdrop_opacity`), wide text column, images up to `image_max_px` | Pauses by default (`pause_playback` setting) | As the text view of today, with auto-scroll |

Side panel modes (`behind`), the owner's "with or without cropping or resizing the content behind it":

- `overlay`: the panel is drawn over the picture, which stays as it is. The default; needs nothing from the player.
- `resize`: the picture is scaled into the free part of the screen and keeps its aspect ratio (bars above and below).
- `crop`: the picture fills the free part and its sides are cut off.

**Subtitle rule.** The layout is one pure function: `layout(style, mode, screen, captions_rect, settings) ->
(result_rect, player_rect, captions_rect')`. Its contract: `result_rect` and `captions_rect'` never intersect.

- Banner: it sits at the top; captions are at the bottom, so normally nothing moves. When a cue is placed in the top
  area (positioned cues, a top-placed caption style), the captions are moved down below the banner for as long as the
  banner shows, then go back.
- Side panel `overlay`: the captions are re-centred and wrapped inside the uncovered width.
- Side panel `resize` and `crop`: the captions follow the player rectangle.
- Full screen: the captions are hidden while it shows (playback is paused by default; if the owner sets it to
  continue, the captions stay hidden and this is said in the setting's text).

The function is unit-tested with caption rectangles at the top, the bottom and absent, for every style and mode, and
shown in emulator screenshots with the captions harness. The banner also stays clear of the player's own top bar
(title, clock) when the controls are visible: it is drawn below them.

A second result while one shows: banners queue (`banner_queue_max`, one at a time); a new panel or full-screen result
arrives as a banner over the open one ("New answer: …, OK to open"). A result never steals focus from the player; only
a question (6.7) does.

### 13.3 Which style is used

```proto
message Presentation {
  string style = 1;            // banner | side_panel | fullscreen | inbox_only
  string behind = 2;           // overlay | resize | crop   (side_panel only)
  string panel_side = 3;       // left | right
  double panel_width_fraction = 4; double backdrop_opacity = 5;
  int32 banner_seconds = 6; bool pause_playback = 7;
  string while_playing = 8;    // style used when the screen is playing; empty = same as style
  string phone = 9;            // off | when_tv_absent | always
}
```

Resolved by the server in the `report` step, field by field, first match wins:

1. the request's override (`TaskCreate.presentation`: "show this one full screen"),
2. the user's setting for this skill,
3. the user's general setting,
4. the skill's own default (declared in its `Skill` dataclass: `research` → side panel, `what_am_i_seeing` → banner),
5. the server default (`[companion.presentation]`).

Then the screen state from the context snapshot is applied: when the target screen is playing, `while_playing`
replaces `style` (default `banner`, which the owner expands with one key). `inbox_only` shows nothing on the screen
and only files the result. The resolved values travel in `Result.presentation`, so the TV does not decide; it draws.

Settings live in the existing settings store (`ai/settings/schema.json`, group "Companion results"): the general
values, and one optional block per skill. They appear on the web settings page and in the TV's u·tubot settings. No
value is hard-coded in a client.

### 13.4 The phone

- **Viewer.** The Tasks page's task view draws the same `blocks`, images, sources (here real links) and actions.
  Address `/ui/#/tasks/<id>`. The phone app (step 8) shows the same page in its WebView in classic mode.
- **Notice in the page.** While the page is open, a new `task.result` shows a notice with **Preview** (the summary
  opens in place) and **Open** (the viewer). Step 3b.
- **Notification with the page closed** (owner decision 8, option A assumed): from the phone app, which holds its own
  connection to our server (the task feed in a foreground service). An Android notification per result: title,
  `summary`, the first image as the large picture, the actions **Preview** (expands the notification text) and
  **Open** (the viewer). `phone` in `Presentation` decides when: `off`, `when_tv_absent` (no screen connected, or the
  `show` was not confirmed within `show_ttl_s`), `always`. Delivered with step 8; step 3b builds everything up to it
  and the in-page notice.
- A notification's text is the result's `summary`. The setting "Hide content in notifications" replaces it with
  "An answer is ready" for a locked phone.

### 13.5 Events and receipts

- `show` carries the task id and the resolved `Presentation`; the client loads the `Result` from the `task.result`
  event it already has or from `GET /v1/companion/tasks/{id}`. `show` has a time to live as before (5.2).
- The screen's `receipt` states are extended: `shown`, `expanded`, `dismissed`, `timed_out` (banner left by
  itself), `expired`, `failed`. `timed_out` and `expired` leave the Inbox item unread; `expanded` and `dismissed`
  after reading mark it read. `when_tv_absent` uses these receipts.
- Parity: the extension draws the same styles in its panel and as an overlay on the playing tab (step 10); its row in
  the parity matrix names the three styles.
