# Speech-start screen context (F1) and long listening (F2): agent plan

Owner version: `ai/LONG_LISTEN_OWNER.md`. Request: owner voice note, 2 Dec 2026. Status: draft, revision 1, not reviewed. Nothing is built.
Related: `ai/WAKEWORD_PLAN.md` (branch `plan/wakeword-oww`, PR 440: openWakeWord engine, `WakeDetector` seam, training tool), `ai/RESEARCH_MODE_PLAN.md`, `ai/VOICE_CONTROL_PLAN.md`, `ai/CONTRACT.md` ("Screen state, frame and asks", "Phone research"). A parallel research is choosing the echo strategy (the app hearing itself); this plan only states what it needs from it (section 7.4).
Clients (AI feature parity rule): F1 and F2 are for the phone and the TV app (F1 needs a TV app change). The browser extension has no TV screen and no phone microphone, so it has no part in either. Both rows go into `ai/CONTRACT.md` ("Clients") and the parity matrix of `ai/BROWSER_EXTENSION_PLAN.md` with "Not applicable: no TV screen to describe, no microphone shell" in the first build pull request.
Scope note: `phone/` lives on branch `phone-mic` (not on `main` yet) and the wake-word rewrite on `feat/wakeword-oww`. Phone phases start only when `phone/` is on `main` (phase 0). Server, page and TV phases do not wait.

## 0. Facts read for this plan (2 Dec 2026)

Server (`ai-backend/src/utubot`, `main` at 913e4feb):
- `screens.py`: `POST /v1/device/screen` validates a closed document (`validate_state`: `screen` one of 7 kinds, `title`, `video_id`, `film`, `position_s`, `duration_s`, `paused`, `focused{video_id,title,thumbnail}`, `query`, `visible` at most `VISIBLE_MAX` 30 `{video_id,title}`, `at`). `ScreenStore.save` overwrites `screen_state` (one row per device) and appends `screen_history` (`history_keep` 50 per device, by count only, no age bound). `ScreenStore.history(device, limit)` exists but nothing reads it for lookups. `at` is the TV's own clock and is stored, never used. `received_at` is the server clock.
- `research.py` `ResearchService.submit` reads `self.screens.latest(user, device)` at submit time and stores that snapshot in `research_tasks.screen`; the session is `SessionStore.join` (one session per video / film / day, `subject_of`); `_context` writes screen, title, position, focused card, visible card titles and the transcript near `position_s` into the model prompt; `cache_key` uses a position bucket. Follow-ups use `parent_id` inside one session. `submit(..., no_future, background)` already exists (watch-along uses it). `max_active` gives 429.
- `watchalong/service.py` `ask(user, text, source)` and `session.ask` use the session's live `position_s`; no onset.
- `POST /v1/speech` (app.py): multipart `audio`, answers `{"text"}`, no timestamps. `SpeechService.transcribe` returns text only, cuts WAV at quiet points past `chunk_s` 45 s (modelgate refuses a chunk over about 55 s), `max_upload_bytes` 8 MiB, `per_user_per_min` 10. `[speech] max_record_s` 50, `long_record_s` 120.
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
4. **F2 transport: local VAD, record to disk, upload finished speech segments in batches.** No continuous streaming. Why: streaming keeps the radio busy for hours; one upload per about 30 to 60 s of finished speech keeps the radio asleep in between, survives a dropped network (segments stay on disk), and needs no new server protocol (`/v1/speech` pattern). Streaming is a later opt-in (section 11).
5. **F2 audio format: WAV 16 kHz mono PCM16 in v1** (the speech route and `split_wav` already take it; a 45 s segment is 1.4 MB). Opus is a measured optimisation in phase 5 (server decodes with the ffmpeg it already has); not needed to start.
6. **Keywords: three words on one engine.** The ask word, the long-listening start word and the stop word are three small openWakeWord classifiers on the same shared mel and embedding features (the cost of the extra two is two 0.4 MB models and two tiny matrix runs per 80 ms chunk, no extra feature work). Which classifiers are scored depends on the loop state (7.2). Needs `ai/WAKEWORD_PLAN.md` phase 1.
7. **Tap and cancel always work.** Long listening is never only keyword-driven: a button starts it, a tap ends it, a cancel discards it. So phase 5a ships without any keyword.
8. **Items are put in work at once** (owner: "now process into items and put them in work"), with a visible undo (dismiss, redo). Research items are submitted in the background class one at a time so they never starve interactive asks and never hit `max_active` 429.
9. **Transcripts are stored; audio is not.** Segment audio is deleted right after it is transcribed; after a failure it stays at most `[listen] audio_retry_s` (3600) for a retry. `ai/CONTRACT.md` says "no audio is stored" for the speech route; the F2 section must say exactly this exception (owner question 1).

## 3. F1: speech-start context

### 3.1 Phone: when did he start talking

New pure class `voice/OnsetTracker.kt` (JVM-testable, no Android).
- Input per 512-sample frame: its sample index and a `voiced` flag from an adaptive energy VAD (new `voice/EnergyVad.kt`: noise floor = slow minimum-tracking average, voiced = energy above floor times `VAD_MARGIN` and above an absolute minimum; the fixed `SILENCE_THRESHOLD` 500 of `PromptRecorder` is kept for the end-of-prompt rule so push-to-talk behaves as today).
- Ring: the last `ONSET_RING_MS` (5000) of frame flags, 157 entries.
- `FrameClock` maps sample index to `SystemClock.elapsedRealtime()`: anchored at start and re-anchored every second with `AudioRecord.getTimestamp(TIMEBASE_MONOTONIC)` when the device gives it, else with the time the frame was read minus one frame length. Drift stays under 50 ms per hour with re-anchoring. Elapsed realtime is monotonic and counts deep sleep; no wall clock is read on the phone for this feature.
- Onset rules (constants in one file, no magic numbers):
  - Wake-word turn: walk back from the hit frame while frames are voiced, bridging gaps shorter than `ONSET_GAP_BRIDGE_MS` (400), at most `ONSET_MAX_BACKTRACK_MS` (3000). Onset = start of that voiced run (the start of the wake phrase). No voiced run found (a whisper): onset = hit minus the phrase length from the model's `meta.json` (`phrase_ms`), then clamped. Source `wake`.
  - Push-to-talk turn: onset = first voiced frame after the tap (the recorder reports it), minus `ONSET_PREROLL_MS` (200). A tap with no speech: no onset (the turn is empty anyway). Source `vad`.
  - A turn that began with the wake phrase and then a pause: the wake onset is used (he started talking then). The later question onset is also kept as `speech_ago_ms` for the log and a later "which of the two" tuning; the server uses `onset_ago_ms`.
- Output: `Onset(elapsedMs: Long, source: "wake"|"vad")` attached to the turn and to the `Transcript` the loop emits.

### 3.2 Phone to page to server

- `VoiceHub.transcripts` becomes `SharedFlow<Transcript(text, onsetElapsedMs: Long?, source: String?)>`. `PagePort.transcript` calls `window.utubotPhone.ask(text, mode, meta)` with `meta = {onset_ago_ms, source}` computed at the moment of the call (`elapsedRealtime - onsetElapsedMs`). An old page with two arguments ignores the third.
- Page (`ai-backend/src/utubot/web/ui/js/phone/main.js`, `bridge.js`): `ask(question, mode, fromVoice, parentId, meta)` stores `meta.received = performance.now()` and sends, at request time, `onset_ago_ms = meta.onset_ago_ms + (performance.now() - meta.received)` and `onset_source`. Both `POST /v1/me/research` and `along.ask(text, meta)` -> `POST /v1/me/watch/ask` carry them. A typed ask carries neither.
- Retry (`Try again`) keeps the original screen context: the page sends `snapshot_of: <task id>` and the server copies that task's stored snapshot (no clock arithmetic on the page).

### 3.3 Server: the history ring and the resolver

`screens.py`, `config.py` (`[screens]`), `db.py`:
- Table `screen_history` gains `changed_at REAL` (server clock estimate of when the state became true) and `sampled_at REAL` (server clock estimate of when `position_s` was read); additive columns. Index `(device_id, changed_at)`.
- `ScreenStore.save` computes, from the document's new optional fields `changed_ago_ms` and `sampled_ago_ms` (both default 0): `changed_at = received_at - changed_ago_ms/1000`, `sampled_at = received_at - sampled_ago_ms/1000`. Validation: finite, 0 to `AGO_MAX_MS` (600 000), else 400. An old TV that sends neither gets `changed_at = received_at - SEND_DELAY_DEFAULT_S` (1.0, the TV debounce).
- Bounds, named constants in `[screens]`: `history_keep` raised from 50 to `HISTORY_KEEP` 600 rows per device, plus `history_keep_s` 7200 (rows older than this are deleted on insert), plus a per-device byte cap `history_keep_bytes` 8 MiB (`max_state_bytes` is 32 KiB; menu states are about 10 KiB). The three bounds are applied together in `save`; whichever bites first wins. Rows whose body equals the previous row's body except for `position_s`, `duration_s`, `at` and the two ago fields are stored as a small "beat" (`body` = only `position_s`, `duration_s`, `paused`, flag `beat=1`) to keep heartbeat rows cheap; a lookup merges a beat onto the last full row.
- New `ScreenStore.state_at(user, device, t) -> Resolved`: the newest row with `changed_at <= t` for the device (device = the named one, else the user's most recently reporting TV at `t`). Result `Resolved{state, rev, kind, age_s, device}`:
  - `kind = "exact"`: the row exists and the next row (if any) started after `t`, and the row (or its latest beat) is younger than `SCREEN_STALE_S` (150, two missed 60 s heartbeats) at `t`.
  - `kind = "stale"`: the row is older than `SCREEN_STALE_S` at `t` (the TV may have left the app). The state is still used, marked stale, and the prompt says so.
  - `kind = "none"`: no row at or before `t` (ring too short, or no TV): falls back to the latest state with `kind = "latest"` when one exists, else an empty state.
  - Playback position at `t`: for `player` and `film` rows that are not paused, `position_s + (t - sampled_at)`, clamped to `0..duration_s`; a paused row keeps `position_s`. `extrapolated_s` is returned so the page can show it. A later pause or seek inside `(sampled_at, t]` is a later row by construction (the TV calls `changed()` on both), so it is not extrapolated across.
  - Lookup is one indexed query; cost is negligible.
- `ScreenStore.digest(state) -> str` (one line for the page and for prompts, section 3.5).
- `SCREEN_STALE_S`, `AGO_MAX_MS`, `SEND_DELAY_DEFAULT_S` live in `[screens]` with the other numbers.

### 3.4 Clock handling in one place (what remains)

- Phone to server: `onset_at = received_at - onset_ago_ms/1000 - ONE_WAY_DELAY_S` (default 0.05, configurable). The error budget: uplink delay of the request, `evaluateJavascript` delay (ms), `getTimestamp` anchor (under 50 ms). Total under 150 ms; far below the TV's 1 s debounce.
- TV to server: change time uncertainty is the debounce (known) plus the one-way delay. The resolver treats `changed_at` with a tolerance `RESOLVE_SLACK_S` (0.5): if `t` falls within the slack before a row's `changed_at`, the newer row wins (a state change just before he spoke counts as visible; a change just after it does not).
- Sanity: `onset_ago_ms` over `ONSET_MAX_AGO_S` (600) or negative is ignored (source `none`, the latest state is used, the task says so). Wall-clock `at` of the TV is only written to the log with the server's estimate, so a skewed TV clock is visible in logs and never harmful.
- Server restarts or a server clock step (NTP) between save and lookup: `changed_at` values are server clock; a step back makes rows look "from the future". `state_at` ignores rows with `changed_at > now`. Acceptable and tested.

### 3.5 What the asks use, and what the page shows

- `ResearchService.submit(..., onset_ago_ms=None, onset_source=None, snapshot_of=None)`: if `onset_ago_ms` is valid, `resolved = screens.state_at(user, device, now - ago/1000 - delay)`, else `screens.latest` as today. The stored `screen` JSON is the resolved state with `position_s` replaced by the extrapolated position, plus an `_onset` object `{source, onset_at, kind, age_s, extrapolated_s, device}`. `research_tasks` gains `onset_at REAL`, `onset_source TEXT` (additive columns); the session join uses the resolved state, so a question spoken over video A and answered after he moved on is filed under video A's session.
- `cache_key` keeps working on the resolved position bucket.
- `_context` adds one line `At the moment you started speaking: <digest>` (and `This state may be out of date` for stale). For a menu the line is followed by the full menu (3.6), bounded by `context_max_chars`. The existing `Visible cards`, `Focused card` lines stay.
- `POST /v1/me/screen/ask` (`screens.ask`): same two fields, same resolver; `screen_asks.screen` stores the resolved state.
- Watch-along: `POST /v1/me/watch/ask` takes `onset_ago_ms`; `WatchSession.ask(text, source, onset)` stores the question's `position_s` as the resolved position (so the persona and the "late" feedback see when it was spoken) and adds a line to the answer prompt. The live session position is not touched.
- Task view (`ResearchService.view`) gains `about`: `{text, kind, onset_at, position_s, screen, device}` where `text` comes from `digest`:
  - video: `Video "<title>" at 12:03`; film: `Film "<name>" at 1:12:40`; paused adds `(paused)`;
  - menu or list: `<screen title>: <row or menu title> - focused: <item> (<n> items visible)`;
  - none: `No TV state at that moment` (page shows nothing in that case, never a guess).
- Page: `main.js` answer head (`answer-head`) and research list rows show `About: <about.text>` as a muted line under the question (also on follow-ups, and the doc view). A small "details" disclosure shows the full visible list the answer used (so he can see why an answer is about the wrong thing). JS tests in `ai-backend/tests/js`.

### 3.6 TV app: report everything visible

Goal: a menu or list is described by every item the user can see, with titles, the focused one and the screen name, without screenshots.

New optional document fields (all bounded; the old fields stay for older servers; `ai/CONTRACT.md` documents them):
- `screen_title` (string 300): the visible title of the screen or dialog (a settings section name, "Subscriptions", a channel name).
- `row` (string 300): the title of the row or group that holds the focus.
- `items` (list, at most `ITEMS_MAX` 60): `{text (120), kind: "card"|"row"|"tab"|"menu_item"|"button"|"toggle"|"text", row?: string (80), focused?: bool, selected?: bool, checked?: bool, video_id?: string, subtitle?: string (80)}`. Cards keep `video_id` (still must match the YouTube id rule when present; films and other non-YouTube cards are allowed without it). Order is visual: rows top to bottom, items left to right.
- `items_total` (int): how many were visible before the cut, so truncation is known. When over `ITEMS_MAX`, the cut keeps the focused item and its row first, then visual order.
- `changed_ago_ms`, `sampled_ago_ms` (3.3), and `beat: true` on heartbeat posts that carry no change.
- `SCREENS` gains `away` (the TV app went to the background: the heartbeat sends it once on `onPaused`/`onStop` of the last resumed activity) so a missing state is never read as "still on the last screen".

TV implementation (`UtubotScreenShare`, `UtubotScreenState`, a new `UtubotScreenWalker` in `common/.../utubot`, a hook in `UtubotAppHooks`):
- `UtubotScreenWalker.collect(Activity)`: one walk of the resumed activity's decor view collecting, for every view that is on screen (`getGlobalVisibleRect` intersects the window with an area of at least `MIN_VISIBLE_PX` and `isShown()`): text of `TextView`s, `contentDescription` of focusable views, `isFocused`, `isSelected`, `isChecked`, parent row title (the leanback `RowHeaderView` of the row's container, found by walking up to the `ListRowView`). Video cards are matched by the existing `R.id.utubot_card_video` tag so they keep `video_id`. This replaces `visibleVideos()`'s `isShown()` rule with the true on-screen test for both `visible` and `items`.
- Dialogs: leanback guided steps and the app's own dialogs are fragments inside the activity window (covered by the same walk). `android.app.Dialog` and `PopupWindow` windows are not; they are listed in the device test (phase 2.3), and any menu that the walk misses is fixed by a hook on its presenter (`AppDialogPresenter` shows) that calls `UtubotScreenShare.setMenu(title, items)` directly. The list of menus checked (home rows, channel, search results, settings sections, the cut menu, the player's own menus, film details, update dialog) is in the test table.
- When a send happens: on focus change (existing `ViewTreeObserver.OnGlobalFocusChangeListener`), on screen change, on playback change, and on layout change of a dialog (a debounced `OnGlobalLayoutListener`, max one walk per `WALK_MIN_INTERVAL_MS` 500). A walk whose result equals the previous one (ignoring position) sends nothing; a heartbeat every `HEARTBEAT_MS` 60 s runs on every screen, not only the player (a `beat` post, small).
- `changed_ago_ms`: `changed()` records `SystemClock.elapsedRealtime()` at the call (not at the build), and the post computes the difference when it is built. `sampled_ago_ms`: `refreshPlayback()` records its own time.
- Share setting off: unchanged (`off()` sends only `screen: other`). Items are as private as the existing titles; they cross the same trust boundary and are subject to the same setting.
- Cost on the TV: one tree walk of a few ms at most twice a second while the user navigates; nothing while idle.
- `ai/APP_INTEGRATION.md` lists every touched upstream file. Unit tests (`UtubotScreenStateTest`, new `UtubotScreenWalkerTest` on a fake view tree with Robolectric or a hand-built `ViewGroup`): caps, truncation keeps focus, kinds, off-screen exclusion, ids rule, byte size under `max_state_bytes`.

### 3.7 F1 acceptance

- Server integration (`tests/test_screens_history.py`, `tests/test_research_onset.py`, fake clock): a state change at t=100, a question with `onset_ago_ms` that lands before and after it picks the right state; slack rule; stale; none falls back to latest; extrapolated position (playing, paused, seek in between); ring prunes by count, by age and by bytes; beat rows merge; old TV without the new fields works; 400 and clamp cases; task view `about`; session join uses the resolved subject; retry with `snapshot_of`.
- Page JS: `about` line, the meta arithmetic (`performance.now()` mocked), a typed ask sends no onset, watch-along ask carries it.
- Phone JVM: `OnsetTrackerTest` (wake with a voiced run, whisper fallback, gap bridging, 3 s cap, push-to-talk first voiced frame, no speech), `FrameClockTest` (re-anchor), `VoiceLoopTest` (the transcript carries the onset, a cancelled turn emits none).
- Device (Galaxy XCover7, wireless adb, APK into `/root/code/temp/phone-preview/`; TV: emulator or the owner's TV with `tv-install`): play a known video, say a question and change screen (back to the home menu) 2 s after starting to speak: the answer and "About" name the video at the position at speech start. Repeat on a menu (settings list with focus): the answer lists the visible items. Push-to-talk and wake turns both.
- Gate: the resolved state equals the true state at speech start in 18 of 20 scripted trials (scenes changed 1 to 3 s after onset), the other 2 within one adjacent state.

## 4. F2: long listening

### 4.1 Keywords

| Word | Role | Interim (pretrained, now) | Target (trained later) |
|---|---|---|---|
| ask | short wake ask (as today) | "hey jarvis" (WAKEWORD_PLAN phase 1) | "R2T4" or the owner's choice |
| start | enter LongListening | "hey mycroft" | proposal: "hey notebook" |
| stop | end it and process | "hey rhasspy" | proposal: "notebook done" |

- Pretrained openWakeWord models today: alexa, hey mycroft, hey jarvis, hey rhasspy, current weather, timers. Licence rule of the wake-word plan decision 4 applies (fetched, never committed). "alexa" is not used: TV advertising makes it a false-trigger source.
- Rules for a good stop word: it must not occur in ordinary talk, because the owner is talking when it is scored (a false stop ends the capture early). So a stop phrase is a deliberate, uncommon, two- or three-word phrase, never "that is all", "okay", "stop", "done" alone. Start and stop differ in their first syllable so one cannot confuse the other. The proposals above are defaults for the owner to accept or replace (question 2).
- Training later (WAKEWORD_PLAN phase 2, one command per word): the gate for the stop word is stricter than the ask word because it runs during speech: at most 10 triggers in 50 hours of held-out audio that contains normal long speech (the TV corpus plus read and conversational speech), and the stop word is also scored against 10 hours of the owner's own long-talk transcripts rendered with TTS (no real voice needed). In-home: at most 0.5 false stops per listening hour after 20 hours of LongListening use.
- Settings: three keyword pickers (Ask, Start, Stop), each "Off" or one of the phrases the manifest lists; start/stop default to the interim words once phase 5b ships; with either off, the button and the tap still work.

### 4.2 State machine (VoiceLoop)

New state `LongListening` (and a transient `Finishing`). Existing transitions stay as they are.

```
Idle/Listening --start word | button--> LongListening
LongListening --stop word | tap | max duration | disk cap--> Finishing --uploaded+ended--> Listening/Idle
LongListening --cancel button | silence-only timeout--> (discard) Listening/Idle
Speaking: if a long session is open it is suspended, not ended (see 4.4)
Recording/Transcribing/Asking: a start word is ignored; the button is disabled
```
- `VoiceLoop.onFrame` in `LongListening`: (1) `OnsetTracker`/`EnergyVad` as in F1, (2) `LongRecorder.onFrame` (4.3), (3) `wake.detect(frame, WordSet.STOP)`. The wake model runs on every frame in this state, same thread, same chunking as `Listening`, so the stop word costs nothing extra beyond one classifier.
- `WakeDetector` becomes `detect(frame: ShortArray, words: Set<Word>): WakeHit?` with `WakeHit(word, frameIndex)`; the existing `detect(frame): Boolean` stays as a default method for the ask word so current tests and callers keep working. `reset()` (from WAKEWORD_PLAN) is called on every state entry.
- Silence-only timeout: no voiced frame for `LONG_IDLE_START_S` (20) after the start word cancels the session (a false start) with a short cue and a notice "Long listening ended: nothing heard". After speech, long silence does not end it (he may be thinking), only the stop word, tap or `LONG_MAX_S` (1800 default, setting up to 7200, hard cap 7200).
- Resume: the start word within `LONG_RESUME_S` (90) after a stop reopens the same session (a false stop costs one phrase). The server item split happens after `resume_window_s` expires or when the page asks (`POST .../process`), not instantly at stop, so a resumed talk is split as one. Without this a false stop splits a thought in two. Open point: it adds up to 90 s delay before cards appear; the page shows "Processing in 90 s, say start again to continue" (question 5).
- Cues: `Cue.heard()` at start (a distinct two-tone), `Cue.finished()` at stop; a long-press-free haptic tick every `LONG_TICK_MIN` (10 min) is off by default.
- UI (shell and page share `VoiceStatus`): `VoiceStatus` gains `longElapsedS`, `longSegments`, `longUploadedSegments`, `longError`. The mic button area shows state `long` with the label "Long listening", elapsed time `mm:ss`, the live level meter (same `LEVEL_STEPS` mechanism), the line "Say <stop phrase> when done" (phrase from the manifest/settings; "Tap to finish" when stop is off), a main button "Finish" and a smaller "Cancel" (a confirm tap if more than 30 s were recorded). Notification text while active: "u·tubot is listening (long)" with Finish and Cancel actions, because the screen is likely off. `voiceui.js` `VOICE_VIEWS` gets `long` and `finishing` views (accessible live-region text changes only at state changes, as today). `VOICE_STATES` in `bridge.js` gets `"long"`.
- The foreground service takes a `PARTIAL_WAKE_LOCK` only while `LongListening`/`Finishing` is active (released in all exits and with a `LONG_MAX_S` timeout as a backstop), so the CPU keeps running capture and VAD with the screen off on a power bank.

### 4.3 Recording strategy

New `voice/LongRecorder.kt` (pure, JVM-testable) and `voice/SegmentSpool.kt` (files).
- Frames go through `EnergyVad`. A segment opens at the first voiced frame (with `SEG_PREROLL_MS` 400 taken from the onset ring) and closes after `SEG_END_SILENCE_MS` (1500) of silence or at `SEG_MAX_S` (40, below the server's 45 s cut and the 55 s engine limit). Segments shorter than `SEG_MIN_MS` (600) with low energy are dropped as clicks. Silence is never stored, so a 1-hour talk with 60 percent talking is about 70 MB of WAV, not 115 MB.
- Each segment keeps its `offset_ms` on the session timeline (the start time relative to the session start, from `FrameClock`) and `duration_ms`. Gaps are therefore known; the server sees "segment 7 at +00:41 for 12 s".
- Audio goes straight to the app cache directory (`cacheDir/long/<session>/<seq>.wav`), never held in memory beyond the current segment (at most 1.3 MB) plus the 5 s ring (160 KB). Memory bound: under 4 MB regardless of duration.
- Disk bound: `LONG_SPOOL_MAX_MB` 200; at 90 percent the cue plays and the session ends and processes by itself (never silently stops capturing); uploaded segments are deleted after the server confirms them, so the spool normally stays small. Free space is checked at start (refuse under `LONG_MIN_FREE_MB` 300 with a message).
- Upload: `LongUploader` in the service scope. Trigger: pending speech of at least `UPLOAD_BATCH_S` (30) closed segments, at most one request in flight, at least `UPLOAD_MIN_INTERVAL_S` (30) between requests, a final flush at stop. One request per segment (`PUT /v1/me/listen/{id}/segments/{seq}`, multipart, idempotent per seq) so a failure repeats one segment; the batching is in timing, not in a single body. Failure: exponential retry from `UPLOAD_RETRY_MIN_S` 15 to 600, any network; segments survive an app restart (spool index file); on restart an open session with spooled segments is reported in the UI as "unfinished talk, send it?" (never silently re-sent). No upload of audio while the talk is not wanted: Cancel deletes the spool and calls `DELETE /v1/me/listen/{id}`.
- Radio and power: one burst about every 30 to 60 s of speech, none during silence; compare this with the wake-only baseline in the battery checkpoint (5.5). Audio source and AEC/NS settings are the ones `FrameCapture` already uses (changed only by the wake-word plan's NS/AEC test).
- Opus: not in v1. If the 1-hour test shows upload bytes matter on mobile data (more than `UPLOAD_MB_PER_HOUR_GATE` 80 MB/h), phase 5.6 adds the Opus encoder (`MediaCodec`, API 29+, 24 kbit/s, about 11 MB/h) and server-side ffmpeg decode.
- A better VAD if the TV makes the energy VAD fire all the time (measured in 5.5: kept ratio over 70 percent with the TV on): Silero VAD through the `onnxruntime-android` the wake word already brings (about 1 MB model, tens of microseconds per 32 ms frame).

### 4.4 Playback and the stop word: never trigger on the app's own speech

- During `LongListening` the app is silent: the page does not speak answers, watch-along utterances are held (the watch view queues them and plays them after the session; `canPlay` in `watchalong.js` already returns false while recording, extended to `long`), the phone TTS is not called, cues are short and fixed.
- If anything still plays (`PlaybackGate.playing()`, page audio or TTS, for example an audio notice that was already running): frames are not scored for the stop or start word and not recorded, the recorder closes the segment and writes a marker; recording resumes `AFTER_PLAYBACK_HOLD_MS` (the 300 to 500 ms constant of the wake-word plan, one shared constant) after `playbackEnded`. The session is suspended, not ended; the elapsed clock keeps running so offsets stay true. This is the same gate the existing `Speaking` state uses, extended to keep the session instead of replacing the state.
- The TV and other room sound are not app audio and the gate cannot see them. The stop word is the only word that matters here (it ends the capture): defenses, in order: a dedicated uncommon phrase (4.1), `STOP_PATIENCE` 3 of the last 4 chunks above threshold and a higher stop threshold than the ask word (`meta.json` thresholds, not hard-coded), a refractory period, the training gate with long speech, and the cheap undo (resume, 4.2). The echo strategy chosen by the parallel research (reference signal, AEC settings, a second classifier stage, or speaker-aware gating) plugs in at the same seam (`WakeDetector` decides, `PlaybackGate` suppresses); this plan adopts whatever that research recommends for the Speaking state and applies it unchanged in `LongListening`.
- Self-trigger test (device): the app speaks (TTS says the stop phrase text) while a long session is open: no stop. A TV clip containing the phrase text: counted, reported, not a gate (it is real speech).
- The stop phrase itself is in the audio: the last `STOP_TRIM_MS` (`phrase_ms` from `meta.json` plus the hit latency) of the final segment are cut before upload, so the phrase does not reach the transcript.

### 4.5 Server: sessions, segments, transcription, items

New module `ai-backend/src/utubot/listen.py` (routes in `listen_routes.py`, installed like `research_routes`), config `[listen]` in `config.py`, docs in `ai/CONTRACT.md` ("Long listening", with the code), `docs/server.md`.

Routes (user token, or the user's own paired device token; the phone's token):
- `POST /v1/me/listen` `{started_ago_ms, language?, tv_device?, resume_of?}` -> `201 {id, resume_window_s}`; at most `max_active` 1 open session per user (409 for a second; resume reopens).
- `PUT /v1/me/listen/{id}/segments/{seq}` multipart `audio`, form `offset_ms`, `duration_ms`, `trimmed_tail_ms?` -> `204`. Idempotent per seq. Body limit raised for this path like `/v1/speech` (`max_bytes_for_path`). The server resolves the screen at `session_started_at + offset_ms` with `state_at` right away (3.3), stores the digest and the full state, queues transcription, and answers at once.
- `POST /v1/me/listen/{id}/end` `{ended_ago_ms, reason: "keyword"|"tap"|"timeout"|"disk"}` -> `202`; `POST /v1/me/listen/{id}/process` forces the item split before the resume window expires. `DELETE /v1/me/listen/{id}` discards everything (audio, transcripts, items not yet started; research tasks already started are not deleted).
- `GET /v1/me/listen/{id}` `?have=<rev>&wait_ms=` long poll (the same pattern as `/v1/me/screen`) -> `{id, status, rev, started_at, elapsed_s, segments:{received,transcribed,failed}, transcript?, items:[...]}`; `GET /v1/me/listen?limit=` list; `PUT /v1/me/listen/{id}/items/{n}` `{state: "dismissed"|"redo", kind?, text?}`.
- Per-user rate limit key `listen:<user>` separate from `speech:<user>` (segments arrive one by one), `[listen] segments_per_min` 20.

Tables (additive, `db.py`):
- `listen_sessions(id, user, device_id, tv_device, status open|ended|processing|done|failed|discarded, started_at, ended_at, end_reason, language, resume_until, timeline TEXT, rev, created_at, updated_at)`. `timeline` = compact digests of the TV states during the talk (at most `TIMELINE_MAX` 200 entries `{t_ms, digest, key}` read from `screen_history` between start and end at end time; cheap, and it is the base for the later "on the TV now" marks).
- `listen_segments(session_id, seq, offset_ms, duration_ms, audio_path, state queued|working|done|failed, text, error, screen TEXT (resolved state JSON), screen_kind, onset_at, updated_at)` primary key `(session_id, seq)`.
- `listen_items(id, user, session_id, n, kind question|research|note|task, text, source_segments TEXT, onset_at, onset_offset_ms, screen TEXT, about TEXT, state new|started|stored|dismissed|failed, research_task_id, parent_item, subject_key, created_at, updated_at)`.
- `research_tasks` gains `listen_item_id`; the existing `onset_at`/`onset_source` columns come from F1.

Transcription: `ListenWorker` (one worker, `[listen] transcribe_workers` 1, so it does not starve the engine lanes) calls `svc.speech.transcribe` per segment (WAV, at most 45 s so `split_wav` is not needed) with the user's speech alias and language; text stored; audio file deleted at once on success, kept at most `audio_retry_s` on failure (retry with backoff, `attempts` max 3, then `failed` with a fixed public message and the item split carries on with the other segments, marking a gap). Restart: segments `working` go back to `queued`; files older than `audio_retry_s` are removed at start (same pattern as `ScreenAskWorker.requeue_stale`).

Because the phone cuts at pauses, each segment text has a true onset without word timestamps from the speech model. Words inside a segment (up to 40 s) share the segment onset; this is accurate enough for screen context (the snapshot tolerance is a second or two) and avoids depending on timestamped output. If modelgate later returns segments with timestamps, `transcribe` is extended to return them and items can carry finer onsets (question 6).

Splitting the transcript (`listen_split.py`):
- Input: the ordered segments as `[#3 +00:41 | TV: Video "X" at 12:03] text`. The digest per segment comes from the stored snapshot, so "this one", "that scene", "the second row" can be resolved by the model.
- Model call: summary-tier alias (`[llm.summary]`, BACKGROUND class, JSON output, repair loop as `validate_answer`), a fixed system prompt in `prompts.py`. Output schema: `{"items":[{"kind":"question|research|note|task","text":"...","segments":[3,4],"follows":null|<index of an earlier item>,"mode":"quick|accurate"}]}`. Rules in the prompt: keep the speaker's wording, make each item stand alone (resolve "it" with the digest), merge one thought across segments, drop filler and false starts, at most `ITEMS_MAX` 30 items, never invent. `validate_split` rejects bad kinds, empty text, segment ids that do not exist, and cycles in `follows`.
- Long talks: the transcript is cut into windows of at most `SPLIT_WINDOW_CHARS` (12000) at segment boundaries with `SPLIT_OVERLAP_SEGMENTS` 2; items are merged by (segment set, text similarity) and de-duplicated in the overlap. Unvalidated model output after one repair is turned into one `note` item holding the plain transcript, never lost.
- Each item's onset is the earliest `offset_ms` of its source segments; its snapshot is the stored snapshot of that segment (so the item is tied to the screen at its own onset). `about` is the digest. No snapshot (TV off): the item has `about = null`, and research falls back to "other" session.

Put in work (`ListenItemRunner`, a background worker per user, one item at a time):
- `question` and `research`: `ResearchService.submit(user, text, mode, device, parent_id, session_id, utc_offset, snapshot=<stored>, background=True)`; a new optional `snapshot` argument makes `submit` use the given state instead of `latest`/`state_at` (the F1 resolution has already been done per segment). The mode is `quick` for `question`, `accurate` for `research`. The submit's own 429 (`max_active`) is handled by waiting: the runner retries when a slot frees, items show `waiting`.
- Session reuse: `SessionStore.join(state)` files each task under the session of its snapshot's subject (one session per video or film, or "other" of the day), so ten questions about one video during one talk land in that video's session, and the page already shows them as a tree. Branching: an item whose model output has `follows` gets `parent_id` = the task of the item it follows, if that task is in the same session (else it is a root of its own session). Everything else is a sibling root, which matches what he said (separate questions), and a later follow-up from the page continues the same tree as today.
- `note` and `task`: stored as items with state `stored` (a note is the item itself plus its snapshot `about`); also posted to the inbox (`inbox.py`, new kind `note`) so the existing "new results" badge shows them; there is no separate notes product (question 4). A `task` has no executor in this plan; it is a stored, dismissible card. A task about the TV ("play X") is explicitly out of scope.
- Item states and "redo": dismissed items are kept 7 days; redo re-runs the split for that item's segments with the owner's edited text or kind.

### 4.6 Page

`ai-backend/src/utubot/web/ui/js/phone/` new `listen.js` and `listenlogic.js` (pure, unit-tested like `watchlogic.js`), a route `#/listen/<id>`, entry in the home view and in `bridge.js` (`startLong()`, `finishLong()`, `cancelLong()` feature-detected on `UtubotNative`):
- Live view while recording: elapsed, level, segments sent counter ("3 of 4 sent"), Finish, Cancel; text-only fallbacks for a browser without the shell (the page can start a session manually only through the shell; without it the view says so).
- After Finish: progress ("transcribing 2 of 5", "splitting"), then cards. A card: kind chip, the item text (editable inline), `About: <digest>` with a thumbnail where a video id exists, state (waiting, researching with a link to the answer, stored), actions Dismiss, Redo, Change kind. A card for a research item links to the research session tree.
- Long-poll on `GET /v1/me/listen/{id}` like `screenLoop`; the home view lists the last sessions with their item count.
- The ask bar, chips and the "About" of F1 stay as they are.

### 4.7 Phone code map

New: `voice/OnsetTracker.kt`, `voice/EnergyVad.kt`, `voice/FrameClock.kt`, `voice/LongRecorder.kt`, `voice/SegmentSpool.kt`, `voice/LongUploader.kt`, `voice/LongListenSettings.kt` (max duration, keywords), `net/ListenApi.kt` (extends `PhoneApi`). Changed: `VoiceLoop.kt` (state, `WakeHit`, onset, long handling), `VoiceHub.kt` (`Transcript`, long status), `VoiceService.kt` (wake lock, notification actions, start/finish/cancel intents), `WakeWordDetector`/`OpenWakeWordDetector` (word sets, from the wake-word plan), `FrameCapture.kt` (an injectable `FrameSource` interface so tests and the device test can feed a WAV file), `PhoneWebScreen.kt` (`PagePort` meta, bridge calls), `VoiceSettings.kt`, `SettingsScreen.kt` (three keyword pickers, max duration). Tests mirror the existing ones in `phone/app/src/test/.../voice/`. Versions: `versionName` and `versionCode` bumped in each phone phase that ships.

## 5. Phases, checkpoints, acceptance

Order: F1 first (small, high value). A phase is done when its tests pass and the checkpoint output is in the PR. Every pull request keeps `DEVLOG-utubot.md`, `ai/CONTRACT.md` and `ai/APP_INTEGRATION.md` current (checklist of the PR template). No test contacts YouTube.

**Phase 0: prerequisites (no code here).** `phone/` on `main` (the phone-mic PR); WAKEWORD_PLAN phase 1 for the keyword phases (5b onward); the echo research result for 7.4. F1 server and TV phases do not wait.

**Phase 1: F1 server (checkpoints 1.1 to 1.4)**
- 1.1 Ring and resolver: `changed_at`/`sampled_at`, bounds (count, age, bytes), `state_at`, beats, `digest`. Tests: unit (fake clock) per 3.7.
- 1.2 Asks: `onset_ago_ms`, `onset_source`, `snapshot_of` in research, screen ask and watch ask; `_onset` in the stored state; context line; `about` in the task view. Integration tests with the app test client and the fake TV poster.
- 1.3 Page: About line, details disclosure, meta arithmetic. `node --test ai-backend/tests/js`.
- 1.4 CONTRACT, `docs/server.md`, DEVLOG. Gate: `uv run pytest -q && uv run ruff check && uv run ruff format --check` in `ai-backend`.
- Ships behind no flag; an old TV and an old phone work as before (no onset: latest state).

**Phase 2: F1 TV app (parallel with 1)**
- 2.1 Document: new fields, `away`, 60 s heartbeat for all screens, `changed_ago_ms`, `sampled_ago_ms`, truncation (`items_total`). `UtubotScreenStateTest` and reporter tests.
- 2.2 `UtubotScreenWalker` and the focus/layout hooks; `visible` switched to the on-screen test.
- 2.3 TV check (emulator with `scripts/emulator_mock_backend.py`, then the owner's TV only with `tv-install --require-pass`): the menu table: home rows, channel, search results, settings sections, cut menu, player menus, film details, update dialog. For each, the posted document is read back and compared with what is on the screenshot: every visible item is present, the focused one is marked, the screen title is right. Misses are fixed per menu or recorded as known gaps in the PR.
- 2.4 `scripts/happy_path.sh` still passes (the rule for changes to screens it walks); `ai/APP_INTEGRATION.md`, `ai/CONTRACT.md`.
- A merge touching the app releases automatically (repository rule), so 2.x is merged only with the happy-path suite green.

**Phase 3: F1 phone** (needs phase 0)
- 3.1 `EnergyVad`, `FrameClock`, `OnsetTracker` with JVM tests.
- 3.2 `VoiceLoop` and `VoiceHub` carry `Transcript`; `PagePort` meta; page sends the fields (page part in phase 1.3 already accepts them).
- 3.3 Device test on the XCover7 (3.7) with the debug `FrameSource` WAV injection for repeatable onset timing (fixed offsets: speech starts 1.2 s into the file), then real voice. Gate in 3.7.
- F1 is complete and releasable here. Owner check: three real asks over a video and a menu.

**Phase 4: F2 server**
- 4.1 `listen.py`, tables, routes, rate limit, body limit, session open/segment/end/delete/resume.
- 4.2 Transcription worker (fake speech transport, restart requeue, retention delete, failure marks a gap).
- 4.3 Splitter (fake LLM transport): validation, repair, windows and overlap, onset and snapshot per item, fallback note item.
- 4.4 Runner: research submit with `snapshot`, waiting on 429, session reuse, `follows` branching, notes to inbox, dismiss and redo.
- 4.5 Contract and docs, including the audio exception wording. Integration test of a whole fake talk: five segments, two TV states, expected items, expected research tasks in the expected sessions with the right snapshots.
- Gate: pytest, ruff; the talk fixture produces 6 expected items from a scripted 5-minute transcript.

**Phase 5: F2 phone, tap first, keywords second**
- 5a (no keyword): `LongRecorder`, `SegmentSpool`, `LongUploader`, `LongListening` state, UI, notification actions, wake lock, button start and tap finish, cancel. Tests: `LongRecorderTest` (segment cut rules, offsets, preroll, max segment, min segment), `SegmentSpoolTest` (bounds, restart index, delete after confirm), `LongUploaderTest` (batch timing, retry, idempotence), `VoiceLoopTest` (every transition, ignore frames while Speaking, suspend and resume on playback, cancel deletes, resume window).
- 5b keywords: `WakeDetector` word sets, three classifiers, start and stop words, stop trim, resume window, the self-trigger test. Needs the wake-word plan phase 1; pretrained interim phrases.
- 5.5 Soak and battery on the XCover7 (screen off, power bank, wireless adb): one hour of LongListening with a TV playing a talk show nearby, one hour of the same without LongListening (wake-only), alternating order twice. Record: CPU time of `voice-capture` (`/proc/<pid>/task/*/stat`), battery charge delta (`dumpsys batterystats`), bytes uploaded, uploads per hour, kept-audio ratio, false stops, memory (`dumpsys meminfo`). Gates: extra battery at most 2 percent per hour over wake-only; at most 80 MB/hour uploaded; kept ratio at most 70 percent with the TV on (else Silero VAD); zero crashes; no false stop in 4 hours of TV with LongListening open and nobody talking (informational beyond that, the in-home gate counts from there).
- 5.6 Opus and Silero, only if a gate in 5.5 missed.
- Gate for 5b: stop word recall at least 9 of 10 at 1 m with the TV at normal volume; false stops 0 in the 4-hour TV run; the app's own speech never triggers.

**Phase 6: page and end to end**
- 6.1 `listen.js` view, cards, JS tests (`listenlogic.js`).
- 6.2 End to end on the device: the owner (or a recorded script played near the phone) talks 5 minutes with the TV changing screens; the stop word ends it; cards appear; research tasks start; notes are stored; each card's About matches the screen at its onset. Gate: at least 90 percent of scripted items correct in kind and text, each About right in at least 90 percent of items.
- 6.3 Owner trial for a day; counters (sessions, minutes, items, dismissed, false stops, cancelled) reported once, not to the owner as a stream.

**Phase 7: trained keywords** (WAKEWORD_PLAN phase 2, phase 3 for server delivery): train the two target phrases with the stricter stop gate, publish through the manifest (the phone gets word set entries `ask`, `start`, `stop` from `GET /v1/wakeword`). Replaces the interim phrases with no phone release.

## 6. What ships first

1. Phases 1 and 2 (server + TV) together, then 3 (phone): F1. It changes nothing for a user who does not speak into the phone, and old clients keep working.
2. Phase 4 then 5a (tap long listening) then 6: usable long listening with a button and a tap, before any keyword.
3. 5b keywords (interim words), then phase 7.

## 7. Risks and edge cases

1. Menus built from dialogs/popups that the view walk cannot see: found in 2.3, fixed per presenter, recorded when not.
2. The TV is off, asleep, or the share setting is off: `away`/stale/none states are shown honestly, and the model is told "the screen is unknown" instead of guessing.
3. Two TVs: the device the page names, else the TV that was reporting most recently at onset. A wrong pick is visible in `About` (and the details list).
4. Energy VAD with a TV on keeps firing: measured in 5.5; Silero is the planned fix. Echo of the TV into the long recording is normal (the transcript will contain TV speech) and cannot be separated by this plan; the splitter prompt says "ignore speech that is clearly from a TV or another person" and items stay editable. Whether the parallel echo research offers a reference-signal approach is the lever.
5. Long audio and the server's speech engine: segments are 40 s at most, one worker, so a 1-hour talk (about 60 segments) transcribes in about the time of its speech or less; the page shows progress. A slow engine delays cards, never loses audio (it is spooled until confirmed, then until transcribed).
6. A false stop word splits a thought (mitigated by the resume window, at the cost of up to 90 s of delay; question 5). A false start word records a few seconds of nothing (mitigated by the 20 s silence cancel).
7. Privacy: a long talk can contain private speech. Audio leaves the phone only as segments to the owner's own server and is deleted after transcription (decision 9); the page shows a persistent "listening" notification, and an audible cue marks start and end. The on-screen items are as private as titles already are.
8. Foreground service types and Android 14 microphone limits: the microphone service type exists; the wake lock is only during the session; battery optimisation exemption is checked in 5.5 (the wake-word plan also checks it).
9. Mixed versions: an old page against a new server (no meta: works), a new page against an old server (ignores unknown fields: the research body gains fields the old server drops, `extra` handling checked in 1.2), an old TV against a new server (3.3 defaults).

## 8. Later (designed for, not built)

- **Streaming transcription and prefill while he talks.** The segment is already the unit. A later `listen` mode `live` opens a WebSocket (`/v1/me/listen/{id}/stream`, Wi-Fi and charging or screen-on only, opt-in) and sends 2 to 4 s chunks instead of finished segments; the worker transcribes each as it arrives (the same `listen_segments` rows, smaller). The splitter prompt is built as a stable prefix (system prompt, TV timeline digest, earlier segments) plus a growing tail, so the model's prompt cache holds the prefix and the final call at the stop word is a small delta; partial items can be shown as "forming" cards. No schema change: `listen_segments.state` gains `partial`, `listen_sessions.mode` gains `live`. The phone keeps recording to disk in both modes (a dropped stream falls back to batch upload).
- **"On the TV now" marks inside a long talk.** The session already stores `timeline` (the screen digests during the talk) and each segment its own snapshot. A mark is a phrase in the transcript (a spoken "on the TV now", "on the screen") or a phone gesture (a tap mark button, or a third keyword) that records an elapsed offset; table `listen_marks(session_id, offset_ms, kind, snapshot)`; the splitter receives marks as `[MARK +02:10 | TV: ...]` lines and ties the item that follows it to that snapshot instead of its segment's. Word-level offsets are needed for the spoken form (timestamped speech output, question 6); the gesture and keyword forms are exact without it.
- Opus upload, Silero VAD, on-device transcription for offline use.

## 9. Open questions for the owner

1. Audio on the server: long listening uploads audio. It is deleted right after it is transcribed (kept up to an hour only after a failure). The contract line "no audio stored" gets this exception. Is that acceptable? (Default: yes.)
2. Words: interim start "hey mycroft" and stop "hey rhasspy" (ready-made), target "hey notebook" and "notebook done". Keep these, or choose others? The stop word should be a phrase you never say in normal talk.
3. Maximum talk length: 30 minutes default, up to 2 hours in settings. OK?
4. Notes and tasks: stored as cards and shown in the inbox only. Do you want a separate notes list or an export now, or later?
5. After the stop word the cards appear after a 90 s resume window (so a false stop can be undone by saying the start word again). Prefer instant processing with no undo?
6. Does the speech model route return timestamps? If it does, items get finer onsets and the spoken "on the TV now" mark is exact. Checked at checkpoint 4.2 with the live route (not by this plan).
7. Research items from a long talk run in the background class (they wait behind your live questions). OK, or should they run at normal priority?
8. TV share setting: items and row names now go to the server under the same "share what the TV shows" setting. Should menu items have their own switch?
