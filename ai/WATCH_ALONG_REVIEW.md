# Watch along: review of version 1 and improvement plan

Date: 2 December 2026. Scope: `ai-backend/src/utubot/watchalong/`, the phone page (`web/ui/js/phone/watchalong.js`,
`watchlogic.js`), `ai/CONTRACT.md` ("Watch along"), `ai/WATCH_ALONG_PLAN.md` (branch `plan/watch-along`), `tests/test_wa_*.py`.
Code state: `main` at `6456dfe9`. No code is changed by this document. Paths below are relative to
`ai-backend/src/utubot/` unless they start with `tests/` or `ai/`.

## Part 1: for the owner

1. Nothing was spoken because the video had no caption timings. The code speaks a remark only in a pause between caption lines. With no captions it never tries: it stores the remark as "shown, not spoken". The gauge was saved and used, but it has no part in this decision.
2. Watch along never asks for captions or for a transcription. It only looks in the cache. For your film the cache was empty, so the persona had no dialogue at all, for the whole film.
3. You chose Pre-watch. Without a transcript, Pre-watch gives the persona only the picture notes of the last 3 minutes, and a line that says "nothing has happened yet". Live would have given it all picture notes. So the persona knew about six short picture descriptions and the title. That is why the remarks were empty.
4. The prompt asks for questions ("a question worth asking"; Mira "asks the question the viewer is half thinking"). With no plot knowledge a question is all the model can produce.
5. The remarks were English because the persona language is fixed to `en`. It is not taken from the video. The server voice (KittenTTS) is English only.
6. The gauge "How much they talk" only moves a score limit. At 100% it still drops remarks under 0.35, and the pause of 90 seconds is a separate field. The model gave 0.8 to every remark, so every gauge value from 25% to 100% behaves the same.
7. Your edit was live at once. A running session reads the new persona version on its next tick (2 seconds). A restart is not needed. The page does not show which version runs, so you could not see this.
8. Option check: of 40 controls, 21 work as written (3 of them weakly or without a test), 12 work only in part, 3 change nothing, 1 is broken, 3 do not exist on the page (voice preview, a "good" button, picture interval per persona). The table is in Part 2.
9. Plan: first make it speak without caption timings, then get a transcript for every video (captions, else transcription of the audio on the Mac Studio in the background), then a short spoiler-free "what this video is" note, then a new prompt, then an honest page.
10. A 90 minute Turkish film is feasible: about 2.5 engine-minutes on the Mac Whisper engine (estimate from the configured speed factor, not measured here), once per video.
11. Turkish voice: the server has none. First step: the phone's own voice reads Turkish remarks. A Turkish server voice is a later choice (bake-off).
12. You can test after wave 1 (tasks 0 to 8). All of it is server and page code: a server deploy is enough, no new phone or TV app.

## Part 2: findings

### 2.1 Why nothing was spoken (question 1)

Trace of one remark in the reported session (persona version 2, talkativeness 100, bias 0.05, strategy pre-watch, no transcript):

| Step | Code | What happened |
|---|---|---|
| Threshold | `watchalong/gate.py:55-59`, called at `watchalong/session.py:691-697` | `0.95 + (0.35 - 0.95) * 100/100 + 0.05 = 0.40`. Interest 0.8 passes (`session.py:698`). Interest 0.2 is stored `dropped`, `below_threshold` (`session.py:703-719`). This matches the database. |
| Placement | `session.py:746-751` | `immediate` is false and the video is not paused, so line 748 runs: `elif not self.timings(): speak_at = None`. |
| Timings | `session.py:267-281` | `timings()` comes from `segments()`, which reads only `transcripts.cached(video_id)` (`session.py:272`). No cached transcript, so the list is empty. |
| State | `session.py:753-754` | `speak_at is None` gives `STATE_TEXT`. |
| Speech | `session.py:775`, `779-780` | For `STATE_TEXT` the speech state is `none` and no speech job is started. No audio is ever made. |
| Page | `web/ui/js/phone/watchlogic.js:121-127`, `129-133` | `playPlan` answers `"none"` for every item whose state is not `released`. So the phone's own voice stays silent too. The pill says "Shown, not spoken" with no reason. |

This is the exact condition: **`session.py:748`, no timings**. Expiry (`late_max_s`), the speech wait (`speech_wait_s`) and the release loop (`session.py:800-843`) were never reached, because the remark was never `scheduled`. The plan (`WATCH_ALONG_PLAN.md` 5.5) describes this as intended: "No gap or no timings: shown as text". The design is the defect. A `text` remark is final: nothing speaks it later, also not when the video pauses.

Why there were no timings: the watch-along package has exactly one line that touches transcripts (`session.py:272`, cache read). It never calls `TranscriptService.get` (caption fetch) and never calls `Transcription.request` (speech to text). The service is not even given the `Transcription` object (`app.py:2122-2131`). The pre-watch job then loops for ever in "waiting for captions" (`watchalong/prewatch.py:306-317`). Captions reach the cache only when another feature fetched them (summary, assess, a TV upload).

Does the gauge influence speaking? No. `talkativeness` is read in one place (`session.py:692`) and only sets the interest threshold. It does not touch placement, speech, or the rate. The rate is capped by `cooldown_s` (`session.py:605`, `gate.py:43`, video seconds since the last accepted remark) and by `decision_interval_s` = 30 (`config.py:723`). At 100% with a 90 second pause the persona can say at most one remark per 90 seconds of video.

What does a restart do? `start_session` loads the current persona row and stores its version (`watchalong/service.py:192`, `207-208`). A running session calls `_check_persona` on every tick (`session.py:404`, `417-425`): a new version replaces the persona and the system prompt at once (test: `tests/test_wa_personas.py:160`). So the edit to talkativeness 100 was in force about 2 seconds after Save. A new session resets `talk_delta` and `threshold_bias` to 0; the 0.05 in the report comes from one tap on "Too late" or "Not useful" in that session (`service.py:356-358`). The session view carries the version (`session.py:1188-1192`) but the page prints only the name (`watchalong.js:522-523`).

### 2.2 Option audit (question 2)

Verdicts: WORKS (does what the label says), PARTIAL (has an effect, but less than or different from the label), PLACEBO (saved or shown, no behaviour), BROKEN (the page says one thing, the code does another), ABSENT (named in the request, not on the page).

| # | Control (page label) | Backend reader | Effect in the running path | Test | Verdict |
|---|---|---|---|---|---|
| 1 | Persona form: Name | `session.py:1190` (view only) | Label. Not in the prompt: `system_text` uses `system_prompt` only (`session.py:254-262`). A new persona does not know its own name. | `tests/test_wa_personas.py:42` (stored) | PARTIAL |
| 2 | Form: Kind | `personas.py:336-337` (list filter) | Label only. | `test_wa_personas.py:42` | PLACEBO (label) |
| 3 | Form: In a line | `personas.py:343` (search) | Label only. | `test_wa_personas.py:42` | PLACEBO (label) |
| 4 | Form: What they are like | `session.py:256` | First part of the system message of every talker call. | `test_wa_personas.py:160` | WORKS |
| 5 | Form: Humour, Scepticism, Warmth, Formality | `prompts.py:105-127`, `session.py:256` | One word per trait from three steps (0-33, 34-66, 67-100), e.g. "warmth: friendly". 21 slider positions give 3 results. The owner's change (warmth 80 to 40, formality 20 to 75) changed "very warm" to "friendly" and "casual" to "formal". | `test_wa_personas.py:140` | PARTIAL |
| 6 | Form: Knows about | `prompts.py:123-124` | One clause in the prompt. | `test_wa_personas.py:140` | WORKS (weak) |
| 7 | Form: Phrases | `prompts.py:125-126` | One clause in the prompt. | `test_wa_personas.py:140` | WORKS (weak) |
| 8 | Form: Voice | `session.py:787-789`, `voices.py:43` | Used when the server makes speech. Ignored when the phone's own voice reads. No remark got speech in the report, so it was never used. | `tests/test_wa_e2e_live.py:27` | PARTIAL |
| 9 | Form: How much they talk | `session.py:691-698`, `gate.py:55-59` | Interest threshold only, 0.95 to 0.35. Does not change the rate or speaking. The model rated every remark 0.8, so 25% to 100% are the same. | `tests/test_wa_gate_schedule.py:48`, `test_wa_e2e_live.py:8` | PARTIAL |
| 10 | Form: Pause between remarks (s) | `session.py:605`, `gate.py:43` | Minimum video seconds between two accepted remarks. | `test_wa_gate_schedule.py:44`, `test_wa_e2e_live.py:64` | WORKS |
| 11 | Form: Checks a hour | `session.py:892-899` | Upper limit of web checks a session starts. A check starts only when the model fills `research` on a remark that passes the threshold. | No test of the limit found | WORKS (untested) |
| 12 | Form: Fact-check claims they hear | `session.py:720` | Only chooses which of two optional model fields becomes the web query. Nothing makes the persona check claims. Without a transcript it hears no claims. | None | PARTIAL |
| 13 | Form: How closely | `session.py:235` | Session depth when the session has no own choice. The pre-watch job key ignores it (`session.py:477`, `prewatch.py:303` use the session value or `glance`). | `tests/test_wa_budget.py:35` | WORKS |
| 14 | Form: How it keeps up | `session.py:429-449` | Chooses live or pre-watch. Pre-watch without a transcript gives the persona less than live (finding 2.3, F3). | `tests/test_wa_strategy_auto.py:74` | PARTIAL |
| 15 | Form: Language | `session.py:257-258` | Adds "Speak in the language with code xx." when not `en`. Free text, default `en`, not taken from the video. The voice ignores it (`voices.py:39-56`); `/v1/me/voices` hard-codes `["en"]` (`routes.py:144`). | None | PARTIAL |
| 16 | Form: "Follow my setting" (in 13, 14) | `settings.py:29-32` | "My setting" is `watch_settings`. No page can change it (only `PUT /v1/me/watch/settings`). It is always the server default: glance, auto, 30 s. | `test_wa_budget.py:147` (API) | PLACEBO |
| 17 | Form: Earlier versions, Restore | `personas.py:450-461`, `session.py:417-425` | Appends the earlier body as a new version; a running session takes it on the next tick. | `test_wa_personas.py:93` | WORKS |
| 18 | Form: Remove | `personas.py:422-429` | Archives the persona. | `test_wa_personas.py:112` | WORKS |
| 19 | Form: picture interval per persona | `session.py:252` | The field exists in the data (`frame_s`) but the form has no input for it (`watchalong.js:694-707`). | `test_wa_personas.py:66` (API) | ABSENT on the page |
| 20 | Form: engine roles per persona | `service.py:467-475`, `roles.py:51-53` | Not in the form. Set from the Engines card with "This persona", only while a session runs. | `tests/test_wa_roles.py:42` | WORKS (other place) |
| 21 | Picker: persona card | `service.py:192` | The session's persona. | `tests/test_wa_routes.py:55` | WORKS |
| 22 | Picker and session: How closely / Depth | `service.py:211`, `session.py:235`, `1127-1128` | Listen stops pictures; glance takes them. | `test_wa_routes.py:55`, `test_wa_budget.py:35` | WORKS |
| 23 | Picker and session: A picture about every | `session.py:250-252`, `499-512` | A minimum distance, not a rate: one picture job at a time (`session.py:509`), each waits for the frame and the vision model. The report shows 15 s chosen and about 30 s between notes. The page says "A picture about every 15 s". The cause was not measured (`role_calls`, purpose `frame`, would show it). | `test_wa_routes.py:74-82` (value echoed only) | PARTIAL |
| 24 | Picker and session: How it keeps up / Keeping up | `session.py:1129-1130`, `436-449` | As row 14. Can change mid-video. | `test_wa_strategy_auto.py:74`, `:80` | PARTIAL |
| 25 | Session: Quiet | `session.py:1117-1121`, `gate.py:33-34`, `session.py:804-808` | No decisions, waiting remarks dropped, answers still come. | `test_wa_e2e_live.py:80`, `tests/test_wa_review.py:90` | WORKS |
| 26 | Session: More, Less | `session.py:1020-1024`, `gate.py:58` | Moves the threshold by 15 points. Clamped at 0 and 100: at talkativeness 100 "More" changes nothing and the page still says "Talking more". The value is not shown. | `test_wa_e2e_live.py:80`, `test_wa_routes.py:94` | PARTIAL |
| 27 | Session: Stop (x) | `service.py:269-274` | Ends the session. | `test_wa_e2e_live.py:135` | WORKS |
| 28 | Session: Tap to allow sound | page only (`watchalong.js:304-308`) | Starts the audio queue after the browser blocked it. | `tests/js/watchalong.test.mjs` | WORKS |
| 29 | Session: line "The server has no voice on: remarks are read out by this phone when it can." | `watchlogic.js:121-127` | The phone reads only `released` items. A remark without timings is `text`, so the phone does not read it. | `watchalong.test.mjs:101` (proves the silence) | BROKEN |
| 30 | Ask box and mic | `session.py:992-1111` | One interactive talker call from the current context. The answer is spoken without timings (`session.py:1097-1109`). Its knowledge is the same thin context. | `tests/test_wa_ask_warm.py:25`, `:135` | WORKS |
| 31 | Remark: Too late | `service.py:356-358` | Same as "Not useful": threshold +0.05 for the session, at most +0.30, never lowered again. Nothing about timing changes. | `test_wa_e2e_live.py:98` | PARTIAL |
| 32 | Remark: Not useful | `service.py:356-358` | Raises the threshold for every remark. The toast says "it will say less like that"; the content of the remark is not used. | `test_wa_e2e_live.py:98` | PARTIAL |
| 33 | Remark: good | `service.py:353` (stored) | No button on the page (`watchalong.js:555-558`). The server stores `good` and does nothing with it. | `test_wa_routes.py:141` (stored) | ABSENT (server side PLACEBO) |
| 34 | Remark: Play again | page (`watchalong.js:554`) | Only for remarks that have server audio. Not offered for "Shown, not spoken". | `watchalong.test.mjs` | WORKS |
| 35 | Remark: Sources | `session.py:941-949` | Link to the research document. | `test_wa_ask_warm.py:69` | WORKS |
| 36 | Held back list | `session.py:703-719`, `watchlogic.js:143-148` | Shows remarks under the threshold. | `test_wa_e2e_live.py:8`, `watchalong.test.mjs:286` | WORKS |
| 37 | Engines: budget bar and text | `budget.py:49-74` | Display works. No page control for the hourly budget (API only, `routes.py:279`). Role shares are server config only (`config.py:668-673`). | `test_wa_budget.py:17-74` | WORKS (display); budget and shares controls ABSENT |
| 38 | Engines: role rows, Change model (This session / This persona) | `service.py:441-482`, `roles.py:42-57` | Next call uses the new model; cloud models refused. | `test_wa_roles.py:16`, `:42`, `:86` | WORKS |
| 39 | Engines: Measure prompt memory | `service.py:484-500`, `probe.py:82-128` | Stores a probe; only the Automatic strategy reads it. | `test_wa_strategy_auto.py:96` | WORKS |
| 40 | Voice preview | none | No preview exists in the page or the API. | None | ABSENT |

Also checked: the depths "Follow" and "Next to me" are not offered and the server refuses them (`personas.py:123-124`). That is honest.

### 2.3 Why the remarks are poor (question 3)

What the talker saw on a typical tick of the reported session (pre-watch, no transcript; `session.py:586-594`, `570-584`):

1. System message (`session.py:254-262`): the persona's `system_prompt`; one line "Your manner: humor: playful; skepticism: questioning; warmth: friendly; formality: formal; you know about film, explainers."; `RULES` (`prompts.py:8-12`); no language line (language is `en`); `The video is titled: "...", <length> long.`
2. User message: the header "Notes from the video so far"; "Summary of what has happened so far: (nothing has happened yet)"; "The last minutes:" with the picture notes of the last 180 seconds (`epoch_keep_s`, `config.py:745`), about six lines such as "(on screen) A man with a mustache wearing a red fez..."; the boundary; `DECISION_TAIL` (`prompts.py:14-17`) with the position and the last three remarks.

Plot knowledge: none. No dialogue, no channel, no description, no premise, no earlier scenes, no names.

| # | Finding | Evidence |
|---|---|---|
| F1 | No transcript is ever requested. | `session.py:272` is the only transcript access; `app.py:2122-2131` passes no `Transcription`. |
| F2 | No knowledge about the video beyond the title. | `session.py:259-261`. Channel, description, chapters and `video_meta` are never read by the package. |
| F3 | Pre-watch without a transcript is worse than live. | `assembled_context` (`session.py:570-584`) shows only the last 180 s of lines plus digests; there are no digests because the job waits for captions (`prewatch.py:308-317`). Live would send every picture note up to 6,000 tokens (`prefix.py`). The text "(nothing has happened yet)" (`session.py:84`) is false at minute 40. |
| F4 | The prompt asks for questions. | `prompts.py:11`: "a fact, a question worth asking, a joke that fits, a correction". Mira's own prompt (`prompts.py:48`): "ask the question the viewer is half thinking". With no facts, a question is the only honest output. |
| F5 | Traits are one adjective each. | `prompts.py:105-127`. Nothing says what "playful" means for a remark. No example of a good or a bad remark. |
| F6 | Interest is a self-score with no scale. | `prompts.py:17`. The model answered 0.8 seven times. The threshold then does not select anything. |
| F7 | Language is fixed to `en`. | `prompts.py:61`, `personas.py:199`, `session.py:257`. Not derived from the video or the viewer. |
| F8 | Picture notes have no continuity. | `prompts.py:33-34`, `session.py:83`: "Describe this picture." The watcher does not get the title or the previous note, so it cannot name anybody. |
| F9 | The persona does not see the conversation. | Only the last three remarks are in the tail (`session.py:81`, `626`). The viewer's questions, the answers and feedback are not in the context. It cannot build on a running joke. |
| F10 | The talker is the smallest tier. | Reported: talker on the fast tier. One decision per 30 to 90 seconds of video leaves room for a larger local tier. To be measured with the test plan, not assumed. |

What a good companion needs, compared:

| Need | Today | Target |
|---|---|---|
| What is said | Nothing without cached captions | Captions, else transcription, for every video |
| What the video is | Title | Title, channel, year, genre, a premise without twists, chapters up to the position |
| What happened so far | Last 3 minutes of pictures | Digests of everything seen, plus the last minutes word for word |
| Who is who | Nothing | Names from the transcript and the premise; the watcher gets them too |
| Its own voice | One adjective per trait | Behaviour rules per trait level, examples, the viewer's language |
| Its own history | Last three remarks | Its remarks and the viewer's questions of this session |

### 2.4 What the persona should know and how to get it (question 4)

**(a) Transcript for every video.** The server already has everything needed:

- Captions: `TranscriptService.get(video_id, BACKGROUND)` through the YouTube gate (`transcripts.py:677`).
- Speech to text: `Transcription.request(user, video_id, priority=BACKGROUND, trigger=...)` queues the existing transcript job (`transcribe.py:345`), which downloads the audio once (media archive), cuts it into chunks (`captions/chunking.py`), runs the engine chain (`captions/engines.py`) and stores timed segments (`transcripts.py:572`, `store_asr`). `session.segments()` then finds them on its next cache look (`caption_retry_s` = 20 s) with no further change.
- Starting a watch-along session is an explicit act of the user, so this is an explicit trigger, not the passive `auto_transcribe` policy.

Feasibility for a 90 minute Turkish film (5,400 s of audio). These are estimates from the documented engine settings, not measurements:

| Engine | Language | Chunking | Speed factor (config example) | Engine seconds | Wall time |
|---|---|---|---|---|---|
| Mac Studio, Whisper large-v3-turbo (first in the `stt` chain) | Turkish yes | 600 s chunks, 3 in parallel | 35 | about 155, plus re-listens of suspect chunks | about 1 to 2 minutes, plus the audio download (about 20 to 40 s) |
| XTX, Nemotron on CPU (spill only) | Turkish yes | at most 540 s per request, 1 at a time | 4 | about 1,350 | about 23 minutes |

Use the Mac engine. The XTX CPU engine is a spill path only (owner rule: no long CPU inference). `Transcription.estimate_s` gives the real number for the live configuration; the session view should show it. Limit: the job stores the transcript only when all chunks are done (`captions/jobs.py:880`). On the Mac that is fine (ready after about 2 minutes of watching). For a slow engine, wave 2 adds chunk order from the playhead and partial storage.

**(b) Knowledge pack.** Reuse the context pack of `ai/RESEARCH_CONTEXT_PLAN.md` (section 2.3, audience `watchalong`, phase 8) instead of a second design:

- From the TV state and `video_meta`: title, channel, length, upload year. Free.
- From the metadata request (plan phase 1.1 keeps the extra keys): description, chapters, tags.
- Premise: one planner call turns the description (and for a known film the Wikipedia lead, `research.py` `_wikipedia_lead`, found by a web search for the title) into 2 or 3 sentences: genre, year, setting, main characters, the starting situation. Stored as a context row that is visible from position 0.

**(c) The spoiler rule holds.**

- Transcript segments keep `knows_until_s = end`, as captions do today.
- Chapters: a chapter title is shown only when its start is at or before `seen_until_s`.
- The description is never put in a prompt as it is. Only the premise is, and the premise prompt forbids events after the opening, the ending and any twist. A validator rejects a premise longer than the limit. A test puts a marker word in the description's last sentence and in a late chapter title and checks that no prompt ever holds it (same method as `tests/test_wa_no_spoiler.py:25`).
- The premise row is read through `ContextStore.visible` like every other row, so the one-reader rule stays.
- Risk: a model can still leak a famous twist from its own memory. `RULES` already forbids it; the evaluation (2.6) counts leaks on the fixture.

### 2.5 Speaking design (question 5)

Placement rule, in this order:

1. The video is paused: speak now (already so, `session.py:746`).
2. Caption or transcript timings exist: speak in the next gap (already so).
3. No timings: **speak now**, when the remark is short (at most `untimed_max_chars`, start value 140, about 9 seconds). A longer one is shown as text with the reason. A setting `speak_without_timings` (`now`, `never`; default `now`) keeps the old behaviour available.
4. Later (needs a phone release): the phone hears the TV. Its voice loop already has a VAD seam. The phone can report "quiet now" and the server releases an untimed remark in that pause. Third value of the setting: `pause`.
5. A remark shown as text can be spoken afterwards: a "Say it" button on the item, and the newest unspoken remark is spoken when the video pauses within `late_max_s`.

Once transcription works (2.4 a), case 3 only covers the first minutes of a video and videos with no speech.

Language. Default `auto`: the remark language is the language of the video's transcript (or metadata), and the viewer's language when that is unknown. The form offers a list (Automatic, English, Turkish, ...) instead of a free code. Reason: a Turkish comedy lives on its wording; a companion that jokes about it in another language loses the material. The owner can pin a language per persona.

Speech engines for Turkish:

| Engine | Turkish | State |
|---|---|---|
| Server: KittenTTS Nano (the only speech service in the inventory) | No, English only | In use |
| Phone: Android text to speech through `UtubotNative.speak` | Yes, when a Turkish voice is installed on the phone | Works today for the phone's default language; `speak(text)` has no language argument (`web/ui/js/phone/bridge.js:18`), so a Turkish remark on an English phone needs a small phone change |
| Server: a Turkish-capable engine | Candidates named in `WATCH_ALONG_PLAN.md` section 6 (XTTS-v2, Chatterbox) and Piper; licences and quality not checked here | Bake-off, wave 2 |

Rule: the server never sends text to a voice that cannot speak its language. `VoiceEngine` gains `languages()`. When the remark language is not supported, the item is released with speech `none` and the page uses the phone's voice (`playPlan` already has the `native` branch).

Talkativeness and pause. One control "How often they speak" sets both: the threshold and the minimum gap (start values: 0% = 0.95 and 300 s, 100% = 0.0 and 30 s, linear). The page prints the result under the slider: "At most one remark every 45 s". "Pause between remarks" becomes an advanced field that overrides the derived gap. More and Less move the same value and the page shows it; at the end of the range it says so.

### 2.6 Improvement plan (question 6)

Each task is one small pull request for a small worker: the files, the test, the acceptance. Backend rules apply (`ai-backend/AGENTS.md`): tunables in `config.py` and `config.example.toml`, additive database changes, `ai/CONTRACT.md` with the wire change, no test reaches YouTube. Client parity: the browser extension has no watch-along (phone page only, `ai/CONTRACT.md` "Clients").

**Wave 1: the owner's next test (server and page only)**

| # | Task | Files | Tests | Acceptance |
|---|---|---|---|---|
| 0 | Evaluation fixture and runner (see the test plan). Record the baseline before any other task. | `tests/fixtures/watchalong/tr_comedy.json`, `tests/watchalong_eval.py`, `tests/test_wa_eval.py`, `docs/development.md` | `test_wa_eval.py` runs the scripted session on the fake model and checks the metric code | The runner prints the metrics table for the current code; the numbers are in the pull request |
| 1 | Speak without timings (2.5 rule 3). | `watchalong/session.py` (`_schedule`), `config.py`, `config.example.toml`, `ai/CONTRACT.md` | `tests/test_wa_e2e_live.py`: no transcript, high interest gives `scheduled` then `released` with speech `ready`; `never` gives `text`; a long remark gives `text` | The existing "no gap" test still passes; the owner's case speaks |
| 2 | Store and show why a remark was not spoken. New nullable column `utterances.text_reason` (`no_timings`, `no_gap`, `too_long`, `voice_failed`, `voice_late`, `language`). | `db.py`, `watchalong/store.py`, `session.py`, `watchlogic.js` (`dropText`), `ai/CONTRACT.md` | `tests/test_db_migrations.py`, `test_wa_e2e_live.py`, `tests/js/watchalong.test.mjs` | Every `text` item shows one plain reason on the page |
| 3 | Request a transcript when a session meets a video: captions through the gate at background priority; when there are none or YouTube refuses, `Transcription.request` (background, trigger kind `watchalong`). One attempt per video and session, with the existing holds respected. | `watchalong/service.py`, `deps.py`, `app.py` (pass `Transcription`), `session.py` (`_new_subject`, a `transcript_state()` helper), `ai/CONTRACT.md` | New `tests/test_wa_transcript.py` with the fake fetcher and a fake speech engine: one request; segments arrive; captions are fed; a remark is then placed in a gap | A video with no captions has timed lines in `context_items` after the job; nothing is requested twice; `block_youtube` records no violation |
| 4 | Pre-watch falls back to the live prompt while it has no digests; remove the false "(nothing has happened yet)" for a position past the start. | `session.py` (`messages`, `assembled_context`), `watchalong/prewatch.py` (state text) | `tests/test_wa_prewatch.py`, `tests/test_wa_ask_warm.py:57` | With no transcript the pre-watch prompt holds every visible note inside the token limit |
| 5 | Session status on the page: persona name and version, remark language, transcript state ("Captions", "Transcribing 40%, about 2 min", "No transcript: pictures only"), the threshold and gap in words. | `session.py` (`view`), `watchalong.js` (`sessionView`), `watchlogic.js`, `ai/CONTRACT.md` | `test_wa_routes.py`, `watchalong.test.mjs` | After a persona edit the page shows the new version within one poll |
| 6 | Knowledge pack, metadata part: title, channel, year, length; chapters up to the position; the premise from the description (planner call, stored as a context row visible from 0). Uses `contextpack` when phase 1 of `RESEARCH_CONTEXT_PLAN.md` has landed; else this task does its step 1.1 (`extract_meta` keeps description and chapters). | New `watchalong/knowledge.py`, `watchalong/context.py` (kinds `premise`, `chapter`), `prompts.py` (`PREMISE_SYSTEM`), `session.py` (`system_text` or the log head), `transcripts.py` | New `tests/test_wa_knowledge.py`; `tests/test_wa_no_spoiler.py` gains the marker tests of 2.4 c | The talker prompt holds the channel and the premise; a marker in a late chapter or the description's end never reaches a prompt |
| 7 | Prompt rewrite. `RULES`: grounded in the lines heard, name people as the video names them, no question at the end, at most one question in five remarks, no description of the picture, silence is a good answer. Trait levels become behaviour sentences (five steps). An interest scale with anchors. Two good and two bad examples. The tail lists the persona's last eight remarks and the viewer's last questions. Code check: a remark that ends in "?" gets one repair, then is held back with reason `question`. Seed prompts (Mira) lose "ask the question". | `watchalong/prompts.py`, `session.py` (`_decide`, `_handle_decision`), `watchalong/store.py` | New `tests/test_wa_prompts.py`; `tests/test_wa_personas.py:140` updated | On the fixture with a real local model: share of remarks ending in a question under 10%; the runner's grounding score at least doubles against the baseline |
| 8 | Language `auto`: persona default `auto`; the session resolves it from the transcript language, then metadata, then the viewer's language; the system line names the language in words; `VoiceEngine.languages()`; unsupported language gives speech `none` and the page reads with the phone voice. The form gets a list. | `watchalong/personas.py`, `session.py`, `voices.py`, `routes.py` (`/v1/me/voices`), `watchlogic.js`, `watchalong.js`, `ai/CONTRACT.md` | `test_wa_personas.py`, new cases in `test_wa_e2e_live.py`, `watchalong.test.mjs` | On the Turkish fixture the remarks are Turkish and no Turkish text is sent to the English voice |

**Wave 2: honest options**

| # | Task | Files | Tests | Acceptance |
|---|---|---|---|---|
| 9 | One "How often" control (2.5): talkativeness sets threshold and gap; floor 0.0 at 100%; the pause field becomes an advanced override; the page prints the result; More and Less show the value and their limit. | `watchalong/gate.py`, `session.py`, `config.py`, `watchalong.js`, `watchlogic.js` | `tests/test_wa_gate_schedule.py`, `watchalong.test.mjs` | At 100% a remark with any interest above 0 passes; the page text matches the gate |
| 10 | Feedback that means something: buttons Good, Not useful, Too late. Not useful raises the threshold (as today) and puts the remark into the tail as "the viewer did not like this". Good lowers the bias and is listed as liked. Too late lowers `late_max_s` for the session instead of the threshold. | `watchalong/service.py`, `session.py`, `prompts.py`, `watchalong.js` | `test_wa_e2e_live.py:98` rewritten, `watchalong.test.mjs` | Each button has a visible, tested effect; the toast text matches it |
| 11 | Trait sliders show their level word next to the number (the same five steps as the prompt), so a move that changes nothing is visible. | `watchlogic.js`, `watchalong.js`, `prompts.py` (levels exported through `/v1/me/personas`) | `watchalong.test.mjs`, `test_wa_personas.py` | The word on the page is the word in the prompt |
| 12 | Settings card for "my setting": depth, strategy, picture interval, hourly budget. Or, if the owner prefers fewer controls, rename "Follow my setting" to "Server default". | `watchalong.js`, `watchlogic.js` | `watchalong.test.mjs` | "Follow my setting" follows something the page can change |
| 13 | Picture interval honesty: the view reports the measured interval of the last five notes; the page prints "asked 15 s, getting about 30 s" when they differ by more than half. Find the cause from `role_calls` first and note it in the pull request. | `session.py` (`view`), `watchlogic.js` (`depthText`) | `test_wa_routes.py`, `watchalong.test.mjs` | The page never claims a rate the session does not reach |
| 14 | Remove or implement the weak options: "Fact-check claims" becomes a prompt rule ("name a claim to check when you hear one") or is removed; the persona name is added to the system text; the page line about the phone voice (row 29) is corrected by task 1 and 2 and its text is checked. Voice preview: a "Hear it" button in the form that speaks one fixed sentence. | `prompts.py`, `session.py`, `routes.py` (preview route), `watchalong.js` | `test_wa_personas.py`, `test_wa_routes.py`, `watchalong.test.mjs` | No row of the audit table is PLACEBO or BROKEN |

**Wave 3: depth**

| # | Task | Files | Tests | Acceptance |
|---|---|---|---|---|
| 15 | Web premise for known films: search the title, take the Wikipedia lead, run the same premise prompt; counted against the persona's web allowance. | `watchalong/knowledge.py`, `research.py` (reuse `_wikipedia_lead`) | `test_wa_knowledge.py` with a recorded page | A film title yields a premise with its source; marker test passes |
| 16 | Transcription from the playhead with partial storage, for slow engines. | `captions/jobs.py`, `captions/chunking.py`, `transcripts.py` | `tests/test_wa_transcript.py`, captions tests | Lines near the playhead are usable before the whole job ends |
| 17 | Watcher continuity: the picture prompt gets the title, the names known so far and the previous note; it reports on-screen text. | `prompts.py` (`FRAME_SYSTEM`), `session.py` (`_describe_frame`) | `test_wa_e2e_live.py` | A picture note can name a person the transcript named |
| 18 | "Say it" for a text remark and speak the newest unspoken remark on pause (2.5 rule 5). | `session.py`, `routes.py`, `watchalong.js` | `test_wa_e2e_live.py`, `watchalong.test.mjs` | A text remark can always be heard |
| 19 | Phone: `UtubotNative.speak(text, language)`; then the pause signal from the phone's VAD (2.5 rule 4). Needs a phone release. | `phone/` bridge and TTS holder, `web/ui/js/phone/bridge.js` | phone unit tests, `watchalong.test.mjs` | A Turkish remark is read with a Turkish voice on an English phone |
| 20 | Turkish server voice bake-off (licence, speed, memory, blind listening), then one adapter. | infra service, `watchalong/voices.py` | adapter test with a fake | The owner picks a voice from recorded samples |

Order: 0, 1, 2, 3, 4, 5, 6, 7, 8 (owner test), then 9 to 14, then 15 to 20. Tasks 1 and 2 touch `_schedule` and go one after the other. Tasks 3 and 6 are independent of 1 and 2 and can run beside them. Task 7 goes after 3 and 6, because the new prompt refers to the transcript and the premise.

**Test plan (measured, repeatable)**

- Fixture `tr_comedy.json`: an invented 12 minute Turkish comedy scene written for the test (no film text is copied): timed Turkish lines with named characters, a running joke, one twist at minute 10 marked with a marker word, picture notes every 30 s, a title, a channel, a description whose last sentence gives the twist away, four chapters (the last one names the twist).
- Scripted session with `tests/wa_helpers.py` (`stage`): the TV plays from 0 to 12:00; variants: with captions, without captions but with the transcription job, without any transcript.
- Deterministic part (CI, fake model): the tests named in the tasks.
- Measured part (`uv run python tests/watchalong_eval.py --alias <tier>`; local engines only, never in CI): the same session against the real talker. It prints one row per run:

| Metric | How | Baseline expectation | Target after wave 1 |
|---|---|---|---|
| Spoken share | remarks `released` with audio or phone voice / accepted remarks | 0% without captions | at least 90% |
| Ends in a question | last character | high | under 10% |
| Language match | remark language = fixture language (script and stop-word check) | 0% | at least 95% |
| Grounded | remark contains a name or a content word from the transcript window of the last 3 minutes | near 0% | at least 60% |
| Picture description | remark starts by restating a picture note (word overlap above a limit) | high | under 10% |
| Spoiler leaks | marker word in any prompt or remark before minute 10 | 0 | 0 |
| Remarks per 10 minutes | count | about 3 | follows the "How often" value within 20% |
| Engine seconds per video minute | `role_calls` | recorded | recorded, inside the hourly budget |

- Run it for the fast tier and one larger local tier, before task 1 and after task 8. The two tables go into the pull request of task 8. That decides finding F10 with numbers.
- Owner test after wave 1: one deploy of the server. Start a session on a video without captions. Expected on the page within the first minute: the version line, "Transcribing ...", a spoken remark. After about 2 minutes: "Transcript ready (speech to text, Turkish)" and remarks that name what was said.

## Not verified

- The live server configuration was not read. Engine speed, the `stt` chain order and the voice settings are taken from the repository documents and the report.
- Why the picture notes arrived every 30 s instead of 15 s (row 23).
- Whether another feature tried to fetch captions for the reported video. Watch along itself did not.
- Licence and Turkish quality of any server speech engine.
