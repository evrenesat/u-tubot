# Speech-start screen context (F1) and long listening (F2): agent plan

Owner version: `ai/LONG_LISTEN_OWNER.md`. Request: owner voice note, 2 Dec 2026. Status: draft, revision 2 (Fable review applied: APPROVE WITH CHANGES). Nothing is built.
Related: `ai/WAKEWORD_PLAN.md` (branch `plan/wakeword-oww`, PR 440: openWakeWord engine, `WakeDetector` seam, training tool), `ai/RESEARCH_MODE_PLAN.md`, `ai/VOICE_CONTROL_PLAN.md`, `ai/CONTRACT.md` ("Screen state, frame and asks", "Phone research"). A parallel research is choosing the echo strategy (the app hearing itself); this plan only states what it needs from it (section 7.4).
Clients (AI feature parity rule): F1 and F2 are for the phone and the TV app (F1 needs a TV app change). The browser extension has no TV screen and no phone microphone, so it has no part in either. Both rows go into `ai/CONTRACT.md` ("Clients") and the parity matrix of `ai/BROWSER_EXTENSION_PLAN.md` with "Not applicable: no TV screen to describe, no microphone shell" in the first build pull request.
Scope note: `phone/` lives on branch `phone-mic` (not on `main` yet) and the wake-word rewrite on `feat/wakeword-oww`. Phone phases start only when `phone/` is on `main` (phase 0). Server, page and TV phases do not wait.

## 0. Facts read for this plan (2 Dec 2026)

Server (`ai-backend/src/utubot`, `main` at 913e4feb):
- `screens.py`: `POST /v1/device/screen` validates a closed document (`validate_state`: `screen` one of 7 kinds, `title`, `video_id`, `film`, `position_s`, `duration_s`, `paused`, `focused{video_id,title,thumbnail}`, `query`, `visible` at most `VISIBLE_MAX` 30 `{video_id,title}`, `at`). `ScreenStore.save` overwrites `screen_state` (one row per device) and appends `screen_history` (`history_keep` 50 per device, by count only, no age bound). `ScreenStore.history(device, limit)` exists but nothing reads it for lookups. `at` is the TV's own clock and is stored, never used. `received_at` is the server clock.
- `research.py` `ResearchService.submit` reads `self.screens.latest(user, device)` at submit time and stores that snapshot in `research_tasks.screen`; the session is `SessionStore.join` (one session per video / film / day, `subject_of`); `_context` writes screen, title, position, focused card, visible card titles and the transcript near `position_s` into the model prompt; `cache_key` uses a position bucket. Follow-ups use `parent_id` inside one session. `submit(..., no_future, background)` already exists (watch-along uses it). `max_active` gives 429.
- `watchalong/service.py` `ask(user, text, source)` and `session.ask` use the session's live `position_s`; no onset.
- `POST /v1/speech` (app.py): multipart `audio`, answers `{"text"}`, no timestamps. `SpeechService.transcribe` returns text only, cuts WAV at quiet points past `chunk_s` 45 s (the gateway refuses a chunk over about 55 s), `max_upload_bytes` 8 MiB, `per_user_per_min` 10. `[speech] max_record_s` 50, `long_record_s` 120.
- The phone page asks through `main.js` `ask()` -> `POST /v1/me/research` (body: question, mode, device, parent_id, utc_offset_min) or `along.ask(text)` in the watch view. The native shell hands a transcript to the page (`VoiceHub.transcripts` -> `PagePort.transcript` -> `window.utubotPhone.ask`); the page, not the shell, makes the request.
- `inbox.py` is the per-user list of finished AI results (cut, summary, research, captions); `db.py` adds columns with `*_COLUMNS` dicts.

Phone (`phone-mic`, `phone/app/src/main/java/dev/utubot/phone/voice/`):
- `FrameCapture`: 16 kHz mono PCM16, 512-sample frames, source VOICE_RECOGNITION, AEC and NS when present; one thread `voice-capture` calls `VoiceLoop.onFrame`.
- `VoiceLoop`: states `Idle, Listening, Recording, Transcribing, Asking, Speaking`; wake word only in `Listening` (`WakeDetector.detect(frame): Boolean`); `Speaking` (set by `PlaybackGate` start/end from the page audio and the phone TTS) ignores every frame. `PromptRecorder` starts at the trigger, in-memory PCM, energy VAD (`SILENCE_THRESHOLD` 500, 1.5 s of silence ends it, `timeoutS` caps it), time counted in samples. It does not remember when speech started. Transcript: `api.speech(wav)` -> `onTranscript(text)`.
- A prompt has no time stamp anywhere on the phone, and the page's request carries none.

TV app (`common/.../utubot/UtubotScreen{State,Reporter,Share}.java`, `smarttubetv/.../utubot/UtubotPanelController.java`, `UtubotAppHooks.java`):
- `UtubotScreenShare` keeps `sScreen`, `sQuery`, `sFocused`, `sVisible`, `sPlayback`. `changed()` arms a send after `DEBOUNCE_MS` 1 s; a heartbeat every `HEARTBEAT_MS` 30 s runs only while the player plays. The document is built on the network thread at send time and `at` is that time (TV clock), not the time of the change. Position is re-read from the player before each send (`refreshPlayback`).
- `visible` comes from `UtubotPanelController.visibleVideos()`: a walk of the activity's view tree for views tagged `R.id.utubot_card_video`, using `View.isShown()` (not "inside the screen"), so a card scrolled out of the viewport may count. It is the cards only, and a card without a YouTube video id of 11 characters is dropped (`UtubotScreenState.isYouTubeId`).
- The screen kind comes from the activity class name (`screenKindOf`): `Search`, `Channel`, `Settings`, `Browse`, else `other`. No screen title, no row names, no list items other than video cards.

## 1. Gaps (what is missing today)

1. No speech-start time anywhere: phone, page, server.
2. The server answers about the state at submit time. Between the start of speech and the end of the transcript (about 3 to 15 s with a model round trip) the TV can change.
3. `screen_history` is bounded by count only, so its age depends on how busy the TV is; there is no lookup by time.
4. The state does not say when the change happened (the document is stamped when it is built), and TV, phone and server clocks differ.
5. Menus and lists are not reported: settings rows, dialog options, rows of the home screen, tab names, non-video cards, films without a YouTube id, the screen's own title, the row title, `selected` and `checked`. `visible` can include off-screen cards. More than 30 cards are silently cut.
6. A TV that sits on a static screen sends nothing (no heartbeat outside the player), and a TV that left the app sends nothing, so a state can be hours old and still look current.
7. Watch-along ignores when the question was spoken.

## 2. Decisions

1. **No wall clocks between devices.** Every device sends elapsed time, the server uses only its own clock. The phone says "my speech started `onset_ago_ms` before this request". The TV says "this change happened `changed_ago_ms` before this post" and "this position was read `sampled_ago_ms` before this post". The server computes `onset_at = received_at - onset_ago_ms` and the same for the TV. Error is the one-way network delay (tens of ms on the home LAN). Wall-clock fields (`at`) are kept only as a log value and are never used for ordering. Clock skew then does not exist as a problem; section 3.4 covers what is left.
2. **Resolve at the earliest safe moment.** F1 asks resolve at submit. F2 segments resolve when the segment arrives, and the snapshot is stored with the segment, so the ring only has to reach back minutes, not the whole talk.
3. **The snapshot is stored with the task** (as today) with `onset` facts added; a task never re-reads the ring.
4. **F2 transport: local VAD, record to disk, upload finished speech segments in batches.** No continuous streaming. Why: streaming keeps the radio busy for hours; one upload per about 30 to 60 s of finished speech keeps the radio asleep in between, survives a dropped network (segments stay on disk, the phone spool is the only retry queue), and uses the `/v1/speech` pattern: each segment is transcribed inside its own request. Streaming is a later opt-in (section 8).
5. **F2 audio format: WAV 16 kHz mono PCM16 in v1** (the speech route and `split_wav` already take it; a 45 s segment is 1.4 MB). Opus is a measured optimisation in phase 5.6 (server decodes with the ffmpeg it already has); not needed to start.
6. **Keywords: three words on one engine.** The ask word, the long-listening start word and the stop word are three small openWakeWord classifiers on the same shared mel and embedding features (the cost of the extra two is two 0.4 MB models and two tiny matrix runs per 80 ms chunk, no extra feature work). Which classifiers are scored depends on the loop state (4.2). The wake-word plan keeps the mel and embedding features shared and the classifiers in a list. Needs `ai/WAKEWORD_PLAN.md` phase 1.
7. **Tap and cancel always work.** Long listening is never only keyword-driven: a button starts it, a tap ends it, a cancel discards it. So phase 5a ships without any keyword.
8. **Items are put in work at once** (owner: "now process into items and put them in work"), with a visible undo (dismiss, edit and resubmit) and only when the talk ended on purpose (decision 10). Research items are submitted in the background class one at a time so they never starve interactive asks and never hit `max_active` 429.
9. **No audio is stored on the server.** A segment is transcribed inside the request that carries it (like `/v1/speech`); the server keeps the text and the screen snapshot only. The contract line becomes: "transcripts of long talks are stored". Audio is never written to disk on the server. The phone spool is the only retry queue.
10. **A false start must never start work.** Items start by themselves only when the end reason is `keyword` or `tap`. For `timeout`, `disk` or a recovered session the cards are made but wait for a tap on the page. The start word uses the stricter stop-word threshold and patience.
11. **One VAD interface.** The wake gate and `LongRecorder` use one `Vad` interface (research issue 433 plans it, Silero next); F2 adds no separate energy VAD class. The adaptive energy VAD is the first implementation behind that interface if 433 has not landed.
12. **Processing is instant at stop.** No resume window in v1; false stops are counted in trial 6.3 and a resume is added only if needed.
13. **Retention.** Transcripts and items: `[listen] transcript_keep_days` 30. Cards are kept until dismissed.

## 3. F1: speech-start context (F1a first, F1b later)

F1 is two releases. **F1a** is small and gives the whole value for video and film: the resolver, the onset fields, the About line, and a small TV change. It uses today's `visible` cards. **F1b** is the TV walker that reports every visible menu item; it is its own release.

### 3.1 Phone: the onset (F1a)

No VAD work in F1a. The onset is two numbers, both from `SystemClock.elapsedRealtime()` (monotonic, no wall clock):
- Wake-word turn: onset = the time of the wake hit minus `phrase_ms` (the phrase length from the model's `meta.json`; until the wake-word plan has it, a constant `WAKE_PHRASE_MS_DEFAULT` 1200). Source `wake`.
- Push-to-talk turn: onset = the time of the tap. Source `tap`. (The owner starts talking right after the tap; the resolver tolerance covers the gap.)
The loop attaches `Onset(elapsedMs, source)` to the turn and to the transcript it emits. A cancelled turn emits nothing. A better onset from voice activity (the first voiced frame, the start of the voiced run before the wake hit) is F2 work (section 4.3): `OnsetTracker` and `FrameClock` move there, on the shared `Vad` interface (decision 10).

### 3.2 Phone to page to server

- `VoiceHub.transcripts` becomes `SharedFlow<Transcript(text, onsetElapsedMs: Long?, source: String?)>`. `PagePort.transcript` calls `window.utubotPhone.ask(text, mode, meta)` with `meta = {onset_ago_ms, source}` computed at the call (`elapsedRealtime - onsetElapsedMs`). An old page with two arguments ignores the third.
- Page (`ai-backend/src/utubot/web/ui/js/phone/main.js`, `bridge.js`): `ask(question, mode, fromVoice, parentId, meta)` keeps `meta.received = performance.now()` and sends at request time `onset_ago_ms = meta.onset_ago_ms + (performance.now() - meta.received)` and `onset_source`. `POST /v1/me/research` and `POST /v1/me/watch/ask` (`along.ask(text, meta)`) carry them. A typed ask carries neither.
- Retry (`Try again`) sends `snapshot_of: <task id>`; the server copies that task's stored snapshot (no clock arithmetic on the page).

### 3.3 Server: the history ring and the resolver (F1a)

`screens.py`, `config.py` (`[screens]`), `db.py`:
- `screen_history` gains `changed_at REAL` and `sampled_at REAL` (additive columns) and the index `(device_id, changed_at)`. `ScreenStore.save` computes `changed_at = received_at - changed_ago_ms/1000` and `sampled_at = received_at - sampled_ago_ms/1000` from the document's new optional fields (finite, 0 to `AGO_MAX_MS` 600000, else 400). An old TV without them gets `changed_at = received_at - SEND_DELAY_DEFAULT_S` (1.0).
- Bounds: **full rows only, bounded by age and bytes**: `history_keep_s` 7200 (older rows deleted on insert) and `history_keep_bytes` 8 MiB per device (oldest first). The row-count bound of 50 is removed (a count bound makes the age depend on how busy the TV is). No beat-row compaction in v1: a full row is about 1 to 3 KB with today's cards (about 10 KB after F1b), 2 hours of 30 s heartbeats is 240 rows, which fits the byte cap; measured in 1.1.
- `ScreenStore.state_at(user, device, t) -> Resolved{state, rev, kind, age_s, device, extrapolated_s}`: the newest row of the device with `changed_at <= t + RESOLVE_SLACK_S` (0.75; a change just before he spoke counts, one just after does not). Rows with `changed_at > now` are ignored (server clock step).
  - `exact`: the row is younger than `SCREEN_STALE_S` (150) at `t` (the last row or heartbeat inside that time).
  - `stale`: older than that at `t` (the TV may have left the app; an `away` row is `stale` by definition). Used, marked, and the prompt says it may be out of date.
  - `none`: no row at or before `t`: the latest state is used with `kind = "latest"`, else empty.
  - Playback at `t`: for `player` and `film` rows that are not paused, `position_s + (t - sampled_at) * speed`, with `speed` the reported playback speed (default 1.0), clamped to `0..duration_s`. A pause or seek inside `(sampled_at, t]` is a later row (the TV calls `changed()` on both), so nothing is extrapolated across it.
- `ScreenStore.digest(state) -> str` (one line, section 3.5).
- Constants `SCREEN_STALE_S`, `AGO_MAX_MS`, `SEND_DELAY_DEFAULT_S`, `RESOLVE_SLACK_S`, `ONE_WAY_DELAY_S` (0.05), `ONSET_MAX_AGO_S` (600) live in `[screens]`.

### 3.4 Clock handling (what remains)

- No wall clock is compared between devices (decision 1). Phone to server: `onset_at = received_at - onset_ago_ms/1000 - ONE_WAY_DELAY_S`. Error sources: request delay, `evaluateJavascript` delay (ms), the wake-hit latency (inside `phrase_ms`, about 100 to 300 ms): total under 0.5 s, inside the resolver slack of 0.75 s plus the TV debounce.
- TV to server: the age of a change is measured on the TV with its own monotonic clock (section 3.6, timing), so the TV's wall clock is irrelevant. `at` is only logged.
- `onset_ago_ms` over `ONSET_MAX_AGO_S` or negative is ignored (source `none`, latest state, the task says so). A server clock step: rows from "the future" are ignored (tested).

### 3.5 What the asks use, and what the page shows (F1a)

- `ResearchService.submit(..., onset_ago_ms=None, onset_source=None, snapshot_of=None, snapshot=None)`: with a valid onset, the state is `screens.state_at(...)` (position replaced by the extrapolated one) else `latest` as today; `snapshot` (F2) and `snapshot_of` use a stored state. The stored `screen` JSON gets an `_onset` object `{source, onset_at, kind, age_s, extrapolated_s, device}`. `research_tasks` gains `onset_at REAL`, `onset_source TEXT`. The session join uses the resolved state, so a question spoken over video A and answered after he left lands in A's session. `cache_key` uses the resolved position bucket.
- `_context` adds `At the moment you started speaking: <digest>` (plus a stale note), followed by the existing screen, position, focused and visible lines.
- `POST /v1/me/screen/ask` takes the same fields; `screen_asks.screen` stores the resolved state.
- Watch-along: `POST /v1/me/watch/ask` takes `onset_ago_ms`; `WatchSession.ask(text, source, onset)` stores the question's `position_s` as the resolved position and tells the prompt when it was spoken. The live session position is untouched.
- Task view gains `about`: `{text, kind, onset_at, position_s, device}`, `text` from `digest`: video `Video "<title>" at 12:03`; film `Film "<name>" at 1:12:40`; paused adds `(paused)`; a menu `<screen title>: <row> - focused: <item> (<n> items visible)` once F1b exists, before that `Browse - focused: <card title> (<n> cards visible)`; none: no About line (never a guess).
- Page: `main.js` answer head and list rows show `About: <text>` under the question (also on follow-ups and the document view), with a "details" disclosure of the visible list the answer used. JS tests in `ai-backend/tests/js`.

### 3.6 TV app

**F1a TV change (small)**, `UtubotScreenShare`, `UtubotScreenReporter`, `UtubotScreenState`, `UtubotAppHooks`:
- New fields: `changed_ago_ms`, `sampled_ago_ms`, `speed` (from `PlayerEngine.getSpeed()`, read in `refreshPlayback`), and the screen kind `away` (sent once when the last resumed activity pauses). The server validates `speed` as a number 0.1 to 4.
- Timing, because `changed()` is a trailing debounce that re-arms on every call: the reporter records `firstUnsentChangeAt = elapsedRealtime()` on the first `changed()` after a send and clears it when a send starts; `changed_ago_ms` is `now - firstUnsentChangeAt` (the age of the first unsent change, not of the last). A send is forced after at most `MAX_DEBOUNCE_MS` (3000) even when changes keep arriving (a long scroll). `sampled_ago_ms` is the age of the `refreshPlayback()` read.
- Heartbeat: the player keeps `HEARTBEAT_MS` 30 s (position accuracy while playing); every other screen gets `IDLE_HEARTBEAT_MS` 60 s, so a static screen is never stale beyond `SCREEN_STALE_S`. Share setting off: unchanged.
- Tests: `UtubotScreenStateTest`, reporter tests with the fake scheduler (forced send at 3 s, ago of the first change, speed, away, idle heartbeat).

**F1b TV change (its own release): report everything visible.** New optional fields (bounded; old fields stay; `ai/CONTRACT.md` documents them): `screen_title` (300), `row` (300), `items` (at most `ITEMS_MAX` 60: `{text (120), kind card|row|tab|menu_item|button|toggle|text, row?, focused?, selected?, checked?, video_id?, subtitle?}`, visual order, `video_id` only when it fits the id rule, so films and other cards are allowed without one), `items_total` (how many were visible before the cut; a cut keeps the focused item and its row first). A new screen kind `menu` (dialogs and option lists) next to `settings`; `SCREENS` gains `away` in F1a and `menu` here.
- Walker: new `UtubotScreenWalker.collect(Activity)` walks the activity's decor view and collects, for each view that is truly on screen (`getGlobalVisibleRect` intersects the window by at least `MIN_VISIBLE_PX`, and `isShown()`): `TextView` text, `contentDescription` of focusable views, `isFocused`, `isSelected`, `isChecked`, and the row title (the leanback `RowHeaderView` found by walking up to the `ListRowView`). Video cards keep their `R.id.utubot_card_video` tag and `video_id`. The same on-screen test replaces `isShown()` for `visible`.
- **Where it attaches (checked against the code):** `UtubotPanelController` exists only for the activities that have the leanback panel. `AppDialogActivity` extends `MotherActivity`, not `LeanbackActivity`, so it has no panel controller, and `UtubotAppHooks.onActivityResumed` skips `setScreen` for it; `PlaybackActivity` has no panel controller either. So the walker and its listeners are attached in the `UtubotAppHooks` lifecycle callbacks for every resumed activity, `AppDialogActivity` included: on resume register an `OnGlobalFocusChangeListener` and a debounced `OnGlobalLayoutListener` (at most one walk per `WALK_MIN_INTERVAL_MS` 500) on the decor view, on pause remove them. The hook sets the screen kind there: `menu` (or `settings` for a settings section) for `AppDialogActivity`. Fragment-based guided steps are inside the activity window and need nothing extra. `Dialog` and `PopupWindow` windows are not in the decor view: the menu table in 2.3 finds which ones matter, each gets a direct `setMenu(title, items)` call from its presenter.
- A walk equal to the previous one (ignoring position) sends nothing. Cost: one tree walk of a few ms, at most twice a second while the user navigates.
- Tests: `UtubotScreenWalkerTest` on a hand-built view tree (caps, truncation keeps focus, kinds, off-screen exclusion, id rule, byte size under `max_state_bytes`); the menu table on the TV (phase 2b).
- `ai/APP_INTEGRATION.md` lists every touched upstream file.

### 3.7 F1 acceptance

- Server integration (fake clock): `changed_at` before and after the onset picks the right state; slack; stale and `away`; none falls back to latest; extrapolation for playing, paused, speed 1.5 and a seek in between; the ring prunes by age and by bytes; an old TV without the new fields works; 400 and clamp cases; task view `about`; the session join uses the resolved subject; retry with `snapshot_of`; a server clock step.
- Page JS: the About line, the meta arithmetic (mocked `performance.now()`), typed ask without onset, watch-along carries it.
- Phone JVM: onset from wake (hit minus `phrase_ms`) and from tap; `VoiceLoopTest` (the transcript carries the onset; a cancelled turn emits none).
- Device (Galaxy XCover7, wireless adb, APK into `/root/code/temp/phone-preview/`; TV emulator or the owner's TV with `tv-install --require-pass`): play a known video, ask, and change screen 2 s after starting to speak: the answer and About name the video at the position at speech start. Wake and push-to-talk turns.
- Gate F1a: the resolved state equals the true state at speech start in 18 of 20 scripted trials (scene changed 1 to 3 s after onset), the other 2 within one adjacent state. F1b adds: on 8 menus the posted `items` equal the visible items (menu table), and a menu ask lists them.

## 4. F2: long listening

### 4.1 Keywords

| Word | Role | Interim (pretrained, now) | Target (trained later) |
|---|---|---|---|
| ask | short wake ask (as today) | "hey jarvis" (WAKEWORD_PLAN phase 1) | "R2T4" or the owner's choice |
| start | enter LongListening | "hey mycroft" | proposal: "hey notebook" |
| stop | end it and process | "hey rhasspy" | proposal: "notebook done" |

- Pretrained openWakeWord models today: alexa, hey mycroft, hey jarvis, hey rhasspy, current weather, timers. Licence rule of the wake-word plan decision 4 applies (fetched, never committed). "alexa" is not used: TV advertising makes it a false-trigger source.
- Rules for a good stop word: it must not occur in ordinary talk, because the owner is talking when it is scored (a false stop ends the capture early). So a stop phrase is a deliberate, uncommon, two- or three-word phrase, never "that is all", "okay", "stop", "done" alone. Start and stop differ in their first syllable so one cannot confuse the other. Interim: start "hey mycroft", stop "hey rhasspy". Targets: "hey notebook" and "notebook done"; the owner can rename them at any time with the training tool.
- Training later (WAKEWORD_PLAN phase 2, one command per word): the gate for the stop word is stricter than the ask word because it runs during speech: at most 10 triggers in 50 hours of held-out audio that contains normal long speech (the TV corpus plus read and conversational speech), and the stop word is also scored against 10 hours of the owner's own long-talk transcripts rendered with TTS (no real voice needed). In-home: at most 0.5 false stops per listening hour after 20 hours of LongListening use.
- The start word runs with the stop word's stricter threshold and patience (a false start opens a recording, which is a privacy cost, not only a nuisance).
- Settings: three keyword pickers (Ask, Start, Stop), each "Off" or one of the phrases the manifest lists; start/stop default to the interim words once phase 5b ships; with either off, the button and the tap still work.

### 4.2 State machine (VoiceLoop)

New state `LongListening` (and a transient `Finishing`). Existing transitions stay as they are.

```
Idle/Listening --start word | button--> LongListening
LongListening --stop word | tap | max duration | disk cap--> Finishing --last segment confirmed + end--> Listening/Idle
LongListening --cancel button | silence-only timeout--> (discard) Listening/Idle
Speaking: if a long session is open it is suspended, not ended (see 4.4)
Recording/Transcribing/Asking: a start word is ignored; the button is disabled
```
- `VoiceLoop.onFrame` in `LongListening`: (1) the shared `Vad` and `OnsetTracker` (4.3), (2) `LongRecorder.onFrame` (4.3), (3) `wake.detect(frame, WordSet.STOP)`. The wake model runs on every frame in this state, same thread, same chunking as `Listening`, so the stop word costs nothing extra beyond one classifier.
- `WakeDetector` becomes `detect(frame: ShortArray, words: Set<Word>): WakeHit?` with `WakeHit(word, frameIndex)`; the existing `detect(frame): Boolean` stays as a default method for the ask word so current tests and callers keep working. `reset()` (from WAKEWORD_PLAN) is called on every state entry.
- Silence-only timeout: no voiced frame for `LONG_IDLE_START_S` (20) after the start word cancels the session (a false start) with a short cue and a notice "Long listening ended: nothing heard"; nothing is sent to the server when no segment was closed. After speech, long silence does not end it (he may be thinking), only the stop word, tap or `LONG_MAX_S` (7200: the default and the hard cap, 2 hours).
- No resume window. A false stop ends and processes the talk; if the owner continues, he starts a new talk. Counted in trial 6.3.
- Cues: `Cue.heard()` at start (a distinct two-tone), `Cue.finished()` at stop; a long-press-free haptic tick every `LONG_TICK_MIN` (10 min) is off by default.
- UI (shell and page share `VoiceStatus`): `VoiceStatus` gains `longElapsedS`, `longSegments`, `longUploadedSegments`, `longError`, `longRecovered` (an unfinished talk found at start). The mic button area shows state `long` with the label "Long listening", elapsed time `mm:ss`, the live level meter (same `LEVEL_STEPS` mechanism), the line "Say <stop phrase> when done" (phrase from the manifest/settings; "Tap to finish" when stop is off), a main button "Finish" and a smaller "Cancel" (a confirm tap if more than 30 s were recorded). Notification text while active: "u·tubot is listening (long)" with Finish and Cancel actions, because the screen is likely off. `voiceui.js` `VOICE_VIEWS` gets `long` and `finishing` views (accessible live-region text changes only at state changes, as today). `VOICE_STATES` in `bridge.js` gets `"long"`.
- The foreground service takes a `PARTIAL_WAKE_LOCK` only while `LongListening`/`Finishing` is active (released in all exits and with a `LONG_MAX_S` timeout as a backstop), so the CPU keeps running capture and VAD with the screen off on a power bank.

### 4.3 Recording strategy

New `voice/LongRecorder.kt` (pure, JVM-testable) and `voice/SegmentSpool.kt` (files).
- Frames go through the shared `Vad` (decision 11). The onset of the first segment and of every segment is the start of the voiced run (`OnsetTracker`, a bridge of `ONSET_GAP_BRIDGE_MS` 400 and a 5 s ring, `FrameClock` mapping sample index to `elapsedRealtime` with re-anchoring from `AudioRecord.getTimestamp`); these two classes move here from F1. A segment opens at the first voiced frame (with `SEG_PREROLL_MS` 400 taken from the onset ring) and closes after `SEG_END_SILENCE_MS` (1500) of silence or at `SEG_MAX_S` (40; a segment never exceeds `SEG_HARD_MAX_S` 45, the server's cut and below the 55 s engine limit). Segments shorter than `SEG_MIN_MS` (600) with low energy are dropped as clicks. Silence is never stored, so a 1-hour talk with 60 percent talking is about 70 MB of WAV, not 115 MB.
- Each segment keeps its `offset_ms` on the session timeline (the start time relative to the session start, from `FrameClock`) and `duration_ms`. Gaps are therefore known; the server sees "segment 7 at +00:41 for 12 s".
- Audio goes straight to the app cache directory (`cacheDir/long/<session>/<seq>.wav`), never held in memory beyond the current segment (at most 1.3 MB) plus the 5 s ring (160 KB). Memory bound: under 4 MB regardless of duration.
- Disk bound: `LONG_SPOOL_MAX_MB` 200; at 90 percent the cue plays and the session ends and processes by itself (never silently stops capturing); uploaded segments are deleted after the server confirms them, so the spool normally stays small. Free space is checked at start (refuse under `LONG_MIN_FREE_MB` 300 with a message).
- Upload: `LongUploader` in the service scope uploads **during the talk**. One request in flight; closed segments go out oldest first, at least `UPLOAD_MIN_INTERVAL_S` (30) apart when several are waiting, a final flush at stop. `PUT /v1/me/listen/{id}/segments/{seq}` is idempotent per seq and answers 200 `{text}` after the server transcribed it. A `503` or a network error means the phone keeps the file and retries with backoff from `UPLOAD_RETRY_MIN_S` 15 to 600, any network. The spool (files plus an index file) is the only retry queue and survives an app restart: on restart a spool with segments of an open session shows "unfinished talk" (`longRecovered`); the owner taps "send it", the segments are sent, the session ends with reason `recovered`, and its cards wait for a tap (decision 10). Never re-sent silently. Cancel deletes the spool and calls `DELETE /v1/me/listen/{id}`.
- Radio and power: one burst about every 30 to 60 s of speech, none during silence; compare this with the wake-only baseline in the battery checkpoint (5.5). Audio source and AEC/NS settings are the ones `FrameCapture` already uses (changed only by the wake-word plan's NS/AEC test).
- Opus: not in v1. If the 1-hour test shows upload bytes matter on mobile data (more than `UPLOAD_MB_PER_HOUR_GATE` 80 MB/h), phase 5.6 adds the Opus encoder (`MediaCodec`, API 29+, 24 kbit/s, about 11 MB/h) and server-side ffmpeg decode.
- A better VAD if the TV makes the energy VAD fire all the time (measured in 5.5: kept ratio over 70 percent with the TV on): Silero VAD through the `onnxruntime-android` the wake word already brings (about 1 MB model, tens of microseconds per 32 ms frame).

### 4.4 Playback and the stop word: never trigger on the app's own speech

- During `LongListening` the app is silent: the page does not speak answers, watch-along utterances are held (the watch view queues them and plays them after the session; `canPlay` in `watchalong.js` already returns false while recording, extended to `long`), the phone TTS is not called, cues are short and fixed.
- If anything still plays (`PlaybackGate.playing()`, page audio or TTS, for example an audio notice that was already running): frames are not scored for the stop or start word and not recorded, the recorder closes the segment and writes a marker; recording resumes `AFTER_PLAYBACK_HOLD_MS` (the 300 to 500 ms constant of the wake-word plan, one shared constant) after `playbackEnded`. The session is suspended, not ended; the elapsed clock keeps running so offsets stay true. This is the same gate the existing `Speaking` state uses, extended to keep the session instead of replacing the state.
- The TV and other room sound are not app audio and the gate cannot see them. The stop word is the only word that matters here (it ends the capture): defenses, in order: a dedicated uncommon phrase (4.1), `STOP_PATIENCE` 3 of the last 4 chunks above threshold and a higher stop threshold than the ask word (`meta.json` thresholds, not hard-coded), a refractory period, the training gate with long speech, and the false-start guard (decision 10). The echo strategy chosen by the parallel research (reference signal, AEC settings, a second classifier stage, or speaker-aware gating) plugs in at the same seam (`WakeDetector` decides, `PlaybackGate` suppresses); this plan adopts whatever that research recommends for the Speaking state and applies it unchanged in `LongListening`.
- Self-trigger test (device): the app speaks (TTS says the stop phrase text) while a long session is open: no stop. A TV clip containing the phrase text: counted, reported, not a gate (it is real speech).
- The stop phrase itself is in the audio: the last `STOP_TRIM_MS` (`phrase_ms` from `meta.json` plus the hit latency) of the final segment are cut before upload, so the phrase does not reach the transcript.

### 4.5 Server: sessions, segments, transcription, items

New module `ai-backend/src/utubot/listen.py` (routes in `listen_routes.py`, installed like `research_routes`), config `[listen]` in `config.py`, docs in `ai/CONTRACT.md` ("Long listening", with the code), `docs/server.md`.

Routes (user token, or the user's own paired device token; the phone's token):
- `POST /v1/me/listen` `{started_ago_ms, language?, tv_device?}` -> `201 {id}`; one open session per user (409 for a second).
- `PUT /v1/me/listen/{id}/segments/{seq}` multipart `audio`, form `offset_ms`, `duration_ms`, `trimmed_tail_ms?` -> `200 {text}`. The segment (at most 45 s, so `split_wav` is not needed) is transcribed **inside the request** with the user's speech alias, like `/v1/speech`; audio is held in memory and never written to disk. The server stores only the text and the screen snapshot (`state_at(session_started_at + offset_ms)`, 3.3). `503` when the speech engine fails (the phone keeps the segment and retries); idempotent per seq (a repeated seq returns the stored text). Body limit raised for this path (`max_bytes_for_path`). Concurrent segment requests of one user are limited to 1 (the phone sends one at a time); a server-wide semaphore keeps the engine lanes free.
- `POST /v1/me/listen/{id}/end` `{ended_ago_ms, reason: "keyword"|"tap"|"timeout"|"disk"|"recovered"}` -> `202`; processing starts at once (the item split, 4.5 below). `DELETE /v1/me/listen/{id}` discards the session, its transcripts and the items not started (research tasks already started stay).
- `GET /v1/me/listen/{id}` `?have=<rev>&wait_ms=` long poll (same pattern as `/v1/me/screen`) -> `{id, status, rev, started_at, elapsed_s, segments:{received}, transcript?, items:[...]}`; `GET /v1/me/listen?limit=` list; `PUT /v1/me/listen/{id}/items/{n}` `{state: "dismissed"|"approved", kind?, text?}`. "Redo" is not a separate action: the owner edits the text or kind and resubmits that one item (`PUT` with `text` or `kind` sets state `new` and runs that item alone).
- Per-user rate limit key `listen:<user>` separate from `speech:<user>`, `[listen] segments_per_min` 20.
- Restart of the server mid-session: sessions and segment texts are in the database; the open session stays open; the phone's retry of the unconfirmed segment lands on the new process.

Tables (additive, `db.py`):
- `listen_sessions(id, user, device_id, tv_device, status open|ended|processing|done|failed|discarded, started_at, ended_at, end_reason, language, rev, created_at, updated_at)`.
- `listen_segments(session_id, seq, offset_ms, duration_ms, text, screen TEXT (resolved state JSON), screen_kind, onset_at, created_at)` primary key `(session_id, seq)`. No audio column.
- `listen_items(id, user, session_id, n, kind question|research|note|task, text, source_segments TEXT, onset_at, onset_offset_ms, screen TEXT, about TEXT, state new|held|started|stored|dismissed|failed, research_task_id, created_at, updated_at)`. `held` = made but waiting for a tap (decision 10).
- `research_tasks` gains `listen_item_id`; `onset_at`/`onset_source` come from F1a.
- Retention: a start-up and daily sweep deletes sessions, segments and items older than `[listen] transcript_keep_days` (30) that are not undismissed cards (cards are kept until dismissed).
- Deferred (not in v1): a `timeline` of TV digests per session and a `listen_marks` table (section 8), `parent_item`, `subject_key`.

Because the phone cuts at pauses, each segment text has a true onset without word timestamps. Words inside a segment (up to 45 s) share the segment onset: accurate enough for screen context. Checkpoint 4.2 tries `verbose_json` word times against the live route (as `captions/engines.py` already does); if they work, items get the word's onset, else the segment onset.

Splitting the transcript (`listen_split.py`):
- Input: the ordered segments as `[#3 +00:41 | TV: Video "X" at 12:03] text`. The digest per segment comes from the stored snapshot, so "this one", "that scene", "the second row" can be resolved by the model.
- Model call: summary-tier alias (`[llm.summary]`, BACKGROUND class, JSON output, repair loop as `validate_answer`), a fixed system prompt in `prompts.py`. Output schema: `{"items":[{"kind":"question|research|note|task","text":"...","segments":[3,4],"follows":null|<index of an earlier item>,"mode":"quick|accurate"}]}`. Rules in the prompt: keep the speaker's wording, make each item stand alone (resolve "it" with the digest), merge one thought across segments, drop filler and false starts, at most `ITEMS_MAX` 30 items, never invent. `validate_split` rejects bad kinds, empty text, segment ids that do not exist, and cycles in `follows`.
- Long talks: the transcript is cut into windows of at most `SPLIT_WINDOW_CHARS` (12000) at segment boundaries with `SPLIT_OVERLAP_SEGMENTS` 2; items are merged by (segment set, text similarity) and de-duplicated in the overlap. Unvalidated model output after one repair is turned into one `note` item holding the plain transcript, never lost.
- Each item's onset is the earliest `offset_ms` of its source segments; its snapshot is the stored snapshot of that segment (so the item is tied to the screen at its own onset). `about` is the digest. No snapshot (TV off): the item has `about = null`, and research falls back to "other" session.

Put in work (`ListenItemRunner`, a background worker per user, one item at a time):
- **End-reason rule:** items are put in work by themselves only when the session ended with `keyword` or `tap`. For `timeout`, `disk` and `recovered` all items are `held`; the page shows them with an "Approve" action (one tap starts the lot, or each card). Notes and tasks are stored either way.
- `question` and `research`: `ResearchService.submit(user, text, mode, device, parent_id, session_id, utc_offset, snapshot=<stored>, background=True)`; a new optional `snapshot` argument makes `submit` use the given state instead of `latest`/`state_at` (the F1 resolution has already been done per segment). The mode is `quick` for `question`, `accurate` for `research`. The submit's own 429 (`max_active`) is handled by waiting: the runner retries when a slot frees, items show `waiting`.
- Session reuse: `SessionStore.join(state)` files each task under the session of its snapshot's subject (one session per video or film, or "other" of the day), so ten questions about one video during one talk land in that video's session, and the page already shows them as a tree. Branching: an item whose model output has `follows` gets `parent_id` = the task of the item it follows, if that task is in the same session (else it is a root of its own session); the link is kept in the model output and the task, not in an extra column. Everything else is a sibling root, which matches what he said (separate questions), and a later follow-up from the page continues the same tree as today.
- `note` and `task`: stored as items with state `stored` (a note is the item itself plus its snapshot `about`); also posted to the inbox (`inbox.py`, new kind `note`) so the existing "new results" badge shows them; a separate notes list or export is later (decided). A `task` has no executor in this plan; it is a stored, dismissible card. A task about the TV ("play X") is explicitly out of scope.
- Edit and resubmit: changing the text or kind of one card resubmits only that item.

### 4.6 Page

`ai-backend/src/utubot/web/ui/js/phone/` new `listen.js` and `listenlogic.js` (pure, unit-tested like `watchlogic.js`), a route `#/listen/<id>`, entry in the home view and in `bridge.js` (`startLong()`, `finishLong()`, `cancelLong()` feature-detected on `UtubotNative`):
- Live view while recording: elapsed, level, segments sent counter ("3 of 4 sent"), Finish, Cancel; text-only fallbacks for a browser without the shell (the page can start a session manually only through the shell; without it the view says so).
- After Finish: progress ("transcribing 2 of 5", "splitting"), then cards. A card: kind chip, the item text (editable inline), `About: <digest>` with a thumbnail where a video id exists, state (waiting, researching with a link to the answer, stored), actions Dismiss, Approve (held items), edit text or kind (resubmits that one item). A card for a research item links to the research session tree.
- Long-poll on `GET /v1/me/listen/{id}` like `screenLoop`; the home view lists the last sessions with their item count.
- The ask bar, chips and the "About" of F1 stay as they are.

### 4.7 Phone code map

New: `voice/OnsetTracker.kt`, `voice/FrameClock.kt` (a `Vad` implementation only if issue 433 has not landed one), `voice/LongRecorder.kt`, `voice/SegmentSpool.kt`, `voice/LongUploader.kt`, `voice/LongListenSettings.kt` (max duration, keywords), `net/ListenApi.kt` (extends `PhoneApi`). Changed: `VoiceLoop.kt` (state, `WakeHit`, onset, long handling), `VoiceHub.kt` (`Transcript`, long status), `VoiceService.kt` (wake lock, notification actions, start/finish/cancel intents), `WakeWordDetector`/`OpenWakeWordDetector` (word sets, from the wake-word plan), `FrameCapture.kt` (an injectable `FrameSource` interface so tests and the device test can feed a WAV file), `PhoneWebScreen.kt` (`PagePort` meta, bridge calls), `VoiceSettings.kt`, `SettingsScreen.kt` (three keyword pickers, max duration). Tests mirror the existing ones in `phone/app/src/test/.../voice/`. Versions: `versionName` and `versionCode` bumped in each phone phase that ships.

## 5. Phases, checkpoints, acceptance

Order: F1a first. A phase is done when its tests pass and the checkpoint output is in the PR. Every pull request keeps `DEVLOG-utubot.md`, `ai/CONTRACT.md` and `ai/APP_INTEGRATION.md` current. No test contacts YouTube.

**Phase 0: prerequisites (no code here).** `phone/` on `main`; wake-word plan phase 1 for the keyword phases (5b onward), which keeps the mel and embedding features shared and the classifiers in a list; the shared `Vad` interface of research issue 433 (Silero next) for F2; the echo research result for 4.4. F1a server and TV do not wait.

**Phase 1: F1a server (1.1 to 1.4)**
- 1.1 Ring and resolver (`changed_at`, `sampled_at`, age and byte bounds, `state_at`, `digest`, `speed`). Measure row sizes. Tests per 3.7.
- 1.2 Asks: onset fields, `snapshot_of`, `_onset`, context line, `about`; watch ask; screen ask.
- 1.3 Page: About line, details, meta arithmetic (`node --test ai-backend/tests/js`).
- 1.4 CONTRACT, `docs/server.md`, DEVLOG. Gate: `uv run pytest -q && uv run ruff check && uv run ruff format --check` in `ai-backend`.
- Old TV and old phone work as before (no onset: latest state).

**Phase 2a: F1a TV (parallel with 1)**: the fields, forced send, first-change age, speed, `away`, idle heartbeat (3.6). `scripts/happy_path.sh` stays green (app merges release automatically).

**Phase 3: F1a phone** (needs phase 0): onset from wake time and tap, `Transcript`, `PagePort` meta. Device test and gate in 3.7. F1a is releasable here.

**Phase 2b: F1b TV (own release)**: walker, hook-based attach for every resumed activity including `AppDialogActivity` and `PlaybackActivity`, `menu` kind, items. Menu table on the TV: home rows, channel, search results, settings sections, cut menu, player menus, film details, update dialog; each posted document is compared with the screen. Misses are fixed per presenter or recorded as known gaps. Page About text for menus. Gate in 3.7.

**Phase 4: F2 server**
- 4.1 `listen.py`, tables, routes, rate limit, body limit; session open, segment (transcribed inside the request), end, delete.
- 4.2 Segment route with a fake speech transport; 503 on engine failure; `verbose_json` word times tried against the live route (as `captions/engines.py` does); fallback segment onset.
- 4.3 Splitter (fake LLM): validation, repair, windows and overlap, onset and snapshot per item, fallback note.
- 4.4 Runner: research submit with `snapshot`, waiting on 429, session reuse, `follows` branching, notes to inbox, dismiss, edit and resubmit; the end-reason rule (3 in 4.5).
- 4.5 Contract and docs ("transcripts of long talks are stored"). Integration test of a whole fake talk: five segments, two TV states, expected items, expected tasks in the expected sessions with the right snapshots.
- Gate: pytest and ruff; the scripted 5-minute transcript yields the 6 expected items.

**Phase 5: F2 phone, tap first, keywords second**
- 5a (no keyword): `Vad` user, `OnsetTracker`, `FrameClock`, `LongRecorder`, `SegmentSpool`, `LongUploader`, the `LongListening` state, UI, notification actions, wake lock, button start, tap finish, cancel. Tests: `LongRecorderTest` (cut rules, offsets, preroll, 40 s max segment, min segment), `SegmentSpoolTest` (bounds, restart index, delete after 200), `LongUploaderTest` (one request in flight, interval, 503 retry, idempotence), `VoiceLoopTest` (every transition, frames ignored while Speaking, suspend and resume on playback, cancel deletes).
  - Failure tests on the device: kill the app mid-talk and restart ("unfinished talk" shows, send it, the cards appear); restart the server mid-session (the phone retries the open segment, the session survives in the database); network off for 10 minutes mid-talk (segments spool, upload on return).
- 5b keywords: word sets, three classifiers, start and stop words (both with the stricter stop threshold and patience), stop trim, the self-trigger test. Needs wake-word plan phase 1; interim phrases.
- 5.5 Soak and battery on the XCover7 (screen off, power bank, wireless adb): one hour with LongListening and a TV playing a talk show nearby, one hour wake-only, alternating twice. Record `voice-capture` CPU, battery charge delta (`dumpsys batterystats`), bytes uploaded, uploads per hour, kept-audio ratio, false stops, memory. Gates: at most 2 percent per hour over wake-only; at most 80 MB per hour; kept ratio at most 70 percent with the TV on (else Silero); no crash; **TV on, nobody talking, 4 hours: 0 sessions that start work** (a false start word is allowed to open a session; a session must never reach the stage where it starts research).
- 5.6 Opus, only if a gate in 5.5 missed.

**Phase 6: page and end to end**
- 6.1 `listen.js`, cards, JS tests.
- 6.2 End to end on the device with the TV sound on at normal volume: a 5-minute scripted talk with the TV changing screens; stop word; cards; research started; notes stored; each About matches. Gates: at least 90 percent of scripted items correct in kind and text, About right in at least 90 percent, at most 1 item from TV speech per 5 minutes.
- 6.3 Owner trial for a day. Counted: sessions, minutes, items, dismissed items, false starts, false stops (a stop before he finished), cancels. Resume after a false stop is added only if false stops are a problem.

**Phase 7: trained keywords** (wake-word plan phases 2 and 3): "hey notebook" and "notebook done" with the stricter gate; published through the manifest; no phone release. The owner can rename them any time with the training tool.

## 6. What ships first

1. F1a (phases 1, 2a, 3): server, small TV change, phone onset.
2. F1b (2b) as its own release.
3. Phase 4 then 5a then 6: long listening with a button and a tap, before any keyword.
4. 5b keywords (interim words), then phase 7.

## 7. Risks and edge cases

1. Menus built from dialogs/popups that the view walk cannot see: found in the phase 2b menu table, fixed per presenter, recorded when not.
2. The TV is off, asleep, or the share setting is off: `away`/stale/none states are shown honestly, and the model is told "the screen is unknown" instead of guessing.
3. Two TVs: the device the page names, else the TV that was reporting most recently at onset. A wrong pick is visible in `About` (and the details list).
4. Energy VAD with a TV on keeps firing: measured in 5.5; Silero is the planned fix. Echo of the TV into the long recording is normal (the transcript will contain TV speech) and cannot be separated by this plan; the splitter prompt says "ignore speech that is clearly from a TV or another person" and items stay editable. Whether the parallel echo research offers a reference-signal approach is the lever.
5. Long audio and the server's speech engine: segments are 40 s at most, one worker, so a 1-hour talk (about 60 segments) transcribes in about the time of its speech or less; the page shows progress. A slow engine delays cards, never loses audio: the phone spool keeps each segment until the server answers 200 with its text (the server holds no audio).
6. A false stop word splits a thought: counted in trial 6.3, resume added only if needed. A false start word records a few seconds of nothing (mitigated by the 20 s silence cancel, the stricter start threshold, and the rule that only a keyword or tap end starts work).
7. Privacy: a long talk can contain private speech. Audio leaves the phone only as segments to the owner's own server, is transcribed inside the request and never stored there (decision 9); transcripts are kept 30 days (decision 13); the page shows a persistent "listening" notification, and an audible cue marks start and end. The on-screen items are as private as titles already are.
8. Foreground service types and Android 14 microphone limits: the microphone service type exists; the wake lock is only during the session; battery optimisation exemption is checked in 5.5 (the wake-word plan also checks it).
9. Mixed versions: an old page against a new server (no meta: works), a new page against an old server (ignores unknown fields: the research body gains fields the old server drops, `extra` handling checked in 1.2), an old TV against a new server (3.3 defaults).

## 8. Later (designed for, not built)

- **Streaming transcription and prefill while he talks.** The segment is already the unit. A later `listen` mode `live` opens a WebSocket (`/v1/me/listen/{id}/stream`, Wi-Fi and charging or screen-on only, opt-in) and sends 2 to 4 s chunks instead of finished segments; the worker transcribes each as it arrives (the same `listen_segments` rows, smaller). The splitter prompt is built as a stable prefix (system prompt, TV timeline digest, earlier segments) plus a growing tail, so the model's prompt cache holds the prefix and the final call at the stop word is a small delta; partial items can be shown as "forming" cards. No schema change: `listen_segments.state` gains `partial`, `listen_sessions.mode` gains `live`. The phone keeps recording to disk in both modes (a dropped stream falls back to batch upload).
- **"On the TV now" marks inside a long talk.** Each segment already stores its own snapshot; a later `listen_sessions.timeline` (the screen digests during the talk, read from the ring at end time, at most 200 entries) adds the in-between states. A mark is a phrase in the transcript (a spoken "on the TV now", "on the screen") or a phone gesture (a tap mark button, or a third keyword) that records an elapsed offset; table `listen_marks(session_id, offset_ms, kind, snapshot)`; the splitter receives marks as `[MARK +02:10 | TV: ...]` lines and ties the item that follows it to that snapshot instead of its segment's. Word-level offsets are needed for the spoken form (timestamped speech output, question 6); the gesture and keyword forms are exact without it.
- Opus upload, Silero VAD, on-device transcription for offline use.

## 9. Decisions taken by the owner (2 Dec, from the Fable review) and what is still open

Decided:
1. Audio on the server: none is stored (decision 9). Contract line: "transcripts of long talks are stored".
2. Phrases: interim start "hey mycroft", stop "hey rhasspy"; trained targets "hey notebook" and "notebook done"; he can rename them any time with the training tool.
3. Maximum talk length: 2 hours, default and hard cap.
4. Notes and tasks: cards plus inbox now; a list or export later.
5. Processing is instant at stop (no resume window).
6. Word times: tried with `verbose_json` at checkpoint 4.2; fallback is the segment onset.
7. Research items run in the background class.
8. Menu items follow the same TV share setting.

Open: none that block F1a. Remaining checks are measurements (row sizes in 1.1, `verbose_json` in 4.2, battery and upload in 5.5, the menu table in 2b).
