# Watch along: review of version 1 and improvement plan

Date: 2 December 2026. Scope: `ai-backend/src/utubot/watchalong/`, the phone page (`web/ui/js/phone/watchalong.js`,
`watchlogic.js`), `ai/CONTRACT.md` ("Watch along"), `ai/WATCH_ALONG_PLAN.md` (branch `plan/watch-along`), `tests/test_wa_*.py`.
Code state: `main` at `6456dfe9`. No code is changed by this document. Paths below are relative to
`ai-backend/src/utubot/` unless they start with `tests/` or `ai/`.

## Part 1: for the owner

1. Rule for the new version (your requirement of 2 December): no transcript, no remark. The persona comments only on the part of the video it has heard. Picture notes alone never produce a remark. Speaking without caption timings is not the fix and is not in the plan.
2. Why nothing was spoken: a remark is spoken only in a pause between caption lines, and this video had no transcript at all. The gauge was saved and used, but it has no part in that decision.
3. Why there was no transcript: watch along never asks for one. It only reads the cache. On top of that YouTube is rate-limiting the server's caption requests (30 minute cooldown, 5 strikes), and the TV did not deliver captions for this video.
4. The plan makes one transcript pipeline the core: creator captions, automatic captions, captions the TV uploads from its own YouTube session, film subtitles (the stream's own track, the film catalogue), and transcription of the audio as the automatic last step. The result is cached once and shared with research and cuts.
5. When YouTube blocks the server: the TV is the way in. It already uploads caption tracks. New: it tells the server "this video has no captions", and it relays the audio in 10 minute pieces so the server can transcribe. The server stops asking YouTube for captions while a TV plays the video, so it earns no new strikes.
6. A 90 minute film: the audio is about 34 MB at the smallest YouTube audio format, sent as 9 pieces. The Mac Whisper engine needs about 17 seconds per piece, about 155 engine-seconds in total (estimate from the configured speed factor, not measured). The first piece is ready about one minute after the start, and the transcript then stays far ahead of the playhead.
7. The page shows it: "Listening to the video: transcribed until 12:30 (Turkish, speech to text)", or "YouTube limits the server; getting the audio from the TV", or "Cannot hear this video yet: no remarks".
8. Why the remarks were poor: the persona had the title and six picture descriptions, the prompt asks for questions, and the language is fixed to English. The new prompt is grounded in the transcript, plot-aware (a spoiler-free premise), without closing questions, in the video's language.
9. Your edit was live at once (2 seconds). A restart is not needed. The page does not show which persona version runs; it will.
10. Option check: of 40 controls, 21 work as written (3 of them weakly or without a test), 12 work only in part, 3 change nothing, 1 is broken, 3 do not exist on the page (voice preview, a "good" button, picture interval per persona). The table is in Part 2.
11. Turkish voice: the server has none (KittenTTS is English only). First step: the phone's own voice reads Turkish remarks. A Turkish server voice is a later bake-off.
12. Testing: wave 1 (tasks 0 to 8) is server and page code and covers every video whose captions the server or the TV can get. The audio relay from the TV (task 9) needs one TV release; your Turkish film needs it unless the server's audio access to YouTube is healthy.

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

This is the exact condition: **`session.py:748`, no timings**. Expiry (`late_max_s`), the speech wait (`speech_wait_s`) and the release loop (`session.py:800-843`) were never reached, because the remark was never `scheduled`. The plan (`WATCH_ALONG_PLAN.md` 5.5) describes this as intended: "No gap or no timings: shown as text". The deeper defect is that a remark was made at all without a transcript (owner rule of 2 December: no transcript, no remark; section 2.4). A `text` remark is also final: nothing speaks it later, also not when the video pauses.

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
| F1 | No transcript is ever requested, and remarks are made without one. | `session.py:272` is the only transcript access; `app.py:2122-2131` passes no `Transcription`. |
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

### 2.4 The transcript pipeline: the core (question 4a, owner requirement of 2 December)

Rule: understanding what is said is a precondition. The persona decides on a remark only for the stretch of the video that has a transcript up to the playhead. Without it the gate answers `no_transcript` and no talker call is made.

**What exists today**

| Piece | Where | State |
|---|---|---|
| Server caption fetch (authored first, then automatic, in the video's language) | `transcripts.py:677` `TranscriptService.get`, through `YoutubeGate` | Works, but the `captions` class is rate-limited on the live server: `youtube gate open: class=captions reason=rate_limited cooldown_s=1800 strikes=5`. The breaker is per class (`youtube.py:38-42`), the captions cooldown is capped at 1,800 s (`config.py`, `captions_cooldown_max_s`). |
| TV caption upload | `common/.../utubot/UtubotClientCaptions.java`, `POST /v1/videos/{id}/captions/client` (`app.py:1574`), `client_captions.py` | The TV uploads at most two tracks per played video, once per app session, when the player's format info lists caption tracks: YouTube's automatic track of the spoken language (any language, so Turkish too) and the track in the user's caption language. Translated and dubbed tracks are skipped (`UtubotClientCaptions.java:165-213`). Client rows never expire (`transcripts.py:485-498`). |
| Speech to text | `transcribe.py:345` `Transcription.request`, job in `captions/jobs.py`, chunks in `captions/chunking.py`, engine chain in `captions/engines.py` | Works for videos whose audio the server can download. Engine failover, warm-up retries, wrong-language and hallucination re-listens exist (`AsrRouter`). Two engines: Mac Whisper first, XTX Nemotron as spill (English and Turkish). The transcript is stored only when every chunk is done (`captions/jobs.py:880`). |
| Audio fallback while captions are limited | `transcribe.py:121-141` `audio_fallback` | Exists: when the `media` class is healthy, the audio stands in for the captions. Media has its own breaker. |
| Media archive | `media_archive.py` | Downloaded audio is kept once per video and reused (`lookup`). |
| Film subtitles | `films.py:413` `FilmSubtitles` (catalogue add-on by IMDb id, timing checked), client upload for a film id (issue #298) | Used by film cuts. Watch along does not watch films at all: the session accepts only the `player` screen (`session.py:78`, `291`). |
| Watch along | `watchalong/session.py:272` | Reads the cache. Uses none of the above. |

**What happened to the reported video.** The database has no `transcripts`, `captions` or `no_captions` row for it. So three things failed together: (1) watch along requested nothing; (2) the server's own caption fetch is blocked by the open breaker; (3) no TV upload arrived. For (3) the code allows three causes and the evidence does not say which: the video has no caption track at all (then the TV uploads nothing and tells nobody, `UtubotClientCaptions.java:96-100`), the upload failed (logged on the TV only, line 113-117), or the TV build is older than the feature. Check: the server's access log for `POST /v1/videos/<id>/captions/client`, and the TV log.

**Design: one resolver, ordered sources**

New module `transcript_source.py` (shared: watch along, research's context pack, cuts call the same function). `ensure(video, user, playhead) -> Coverage`. It walks the sources in order, stops at the first that gives timed lines, and records every step in a small state row (`transcript_requests`: source tried, result, next retry time) so the page can say what is going on. Sources:

| Order | Source | For | Cost | Blocked when |
|---|---|---|---|---|
| 1 | Cache (`transcripts`: any source, shared) | all | free | never |
| 2 | TV upload of YouTube tracks (authored, then automatic) | YouTube | 1 or 2 timed-text requests from the TV's own session | no TV plays it, the video has no track, old TV build |
| 3 | Server caption fetch (authored, then automatic) | YouTube | 1 metadata and 1 caption request through the gate | breaker open (today) |
| 4 | Film: the stream's own subtitle track uploaded by the TV (#298) | films | TV side | no text track in the file |
| 5 | Film: catalogue subtitles by IMDb id (`FilmSubtitles`), timing checked against the stream | films | 1 add-on request | none fits |
| 6 | Speech to text, audio from the media archive | all | engine time only | audio not archived |
| 7 | Speech to text, audio downloaded by the server | YouTube | 1 metadata request and the media download | `metadata` or `media` breaker open |
| 8 | Speech to text, audio relayed by the TV in pieces | YouTube and films | TV upload | old TV build |

Order rules: while a paired TV plays the video, the server waits for source 2 for `client_captions_wait_s` (exists for cuts, 120 s) before source 3, and skips source 3 completely while the captions breaker is open or probing. Speech to text starts automatically when sources 2 to 5 gave nothing; it does not ask the user (starting a watch-along session is the explicit request). A stored transcript stays: captions never replace speech to text and the reverse (existing rule).

**When YouTube blocks the server**

| Option | What it takes | Verdict |
|---|---|---|
| A. The TV reports "no caption tracks" for a played video | TV: one call when `select()` returns nothing. Server: mark `no_captions`, go to speech to text at once. | Do first. Removes the blind wait. |
| B. The TV relays the audio | The TV player already holds the audio formats of its own YouTube session. It downloads the smallest audio format in pieces of 10 minutes, from the playhead forward, and posts each piece to a new route. The server stores them in the media archive and transcribes each piece as it arrives. | The robust path: it works with every breaker open and for films. Needs a TV release. |
| C. The TV hands over the stream address of the audio format, the server downloads it | Works only when the TV and the server leave through the same public address, because the address is bound to it. No upload from the TV. | Cheap variant of B for a home server. To be tested; keep B as the general path. The address is never logged (gate rule). |
| D. Server download as today (source 7) | Nothing new. The `media` class has its own breaker; the evidence shows only `captions` open. | Use when `gate.healthy(metadata, media)`. State of those two classes on the live server was not read. |
| E. Cookies for the server's yt-dlp (`[youtube] cookies_file` exists) | An account's cookies on the server. | Not recommended as the plan: it ties an account to automated requests. Owner decision if wanted. |
| F. Another egress address for the server | Infrastructure. | Not needed when A and B exist. |
| G. The phone records the room and the server transcribes that | Phone microphone. | No: room noise, and the phone must stay free for the owner's voice. |

Request discipline, so the server earns no strikes: watch along makes at most one caption request per video, only when `interactive_ok` is true for the caption classes and no TV plays the video; it never retries on a tick; a refused request is remembered through the existing holds (`video_holds`, `no_captions`); the single background probe of the gate stays the only request during a cooldown. With a TV playing, the server's caption requests for that video drop to zero.

**Numbers for a 90 minute film (5,400 s).** Estimates from YouTube's usual audio formats and the documented engine speed factors; none measured here.

| Item | Value |
|---|---|
| Caption track upload by the TV (when a track exists) | about 0.3 to 1 MB of timed text, 1 or 2 requests, ready within seconds of playback start |
| Audio, smallest format (about 50 kbit/s) | about 34 MB, 9 pieces of 10 minutes, about 3.8 MB each |
| Audio, common format (about 130 kbit/s) | about 88 MB; not needed for speech |
| Mac Whisper (speed factor 35, 3 pieces at once) | about 17 engine-seconds per piece, about 155 in total, plus re-listens of suspect pieces |
| XTX Nemotron on CPU (speed factor 4, 1 piece at once, spill only) | about 150 s per piece, about 1,350 s in total |
| Time until the first 10 minutes are heard | piece download and upload (seconds on the home network) plus 17 s: about one minute. Until then: no remarks |
| Lead over the playhead | the Mac engine transcribes 35 times faster than playback, so after the first piece the transcript is always ahead; even the spill engine (4 times) stays ahead |
| Server YouTube requests while a TV plays | 0 for captions; 0 for audio with option B |

**Robustness**

- Pieces: the job works in 10 minute pieces ordered from the playhead forward, then the part already passed. Each finished piece is stored at once (new table `transcript_parts`: video, start, end, lines, language, engine), so a restart repeats only the piece in flight. The full `transcripts` row is written when all pieces exist; research and cuts read it as today.
- Coverage: `Coverage` is the list of transcribed intervals. `session.segments()` reads the parts as well as the full row. The decision gate requires coverage of the last `decision_window_s` before the playhead (start value 60 s). A seek into an uncovered part moves that piece to the front of the queue and silences remarks until it is heard.
- Engines: the existing chain does failover (Mac, then XTX), warm-up retries and re-listens. Watch along adds nothing of its own here; it only passes `priority=BACKGROUND` and the language hint.
- Language: hint from metadata or the TV's track language; the engine's detection per piece; the majority over pieces is the transcript language (`dominant_language`, `captions/engines.py:524`). Turkish is served by both engines. The transcript language feeds the remark language (2.5).
- Retries: a failed piece is retried with a growing pause (existing job attempts); after `MAX` failures the piece is marked failed, the status line says so, and remarks resume when the playhead reaches covered ground.
- Sharing: one cache. The resolver is called by watch along, by the context pack of research (`RESEARCH_CONTEXT_PLAN.md` 2.5 step 3) and by cuts, so a video is transcribed once for all three.
- Spoiler rule: a transcript line knows until its own end, exactly as a caption line today. Coverage ahead of the playhead is stored but hidden by `ContextStore.visible`.

**What the page shows** (one line under the persona name, from a new `transcript` object in the session view)

| State | Line |
|---|---|
| Captions in hand | "Hearing the video: captions (Turkish, automatic)" |
| Transcribing | "Listening to the video: transcribed until 12:30 (Turkish, speech to text)" |
| Waiting for the TV | "Getting the captions from the TV" |
| Server limited, relay running | "YouTube limits the server; getting the audio from the TV: 2 of 9 parts" |
| Server limited, no relay | "Cannot hear this video yet: YouTube limits the server and this TV app cannot send the audio. No remarks." |
| Playhead ahead of the transcript | "Catching up: transcribed until 41:00, you are at 43:10. Quiet until then." |
| Failed | "Could not hear 30:00 to 40:00. Remarks pause there." |

### 2.4b The knowledge pack (question 4b and 4c)

Reuse the context pack of `ai/RESEARCH_CONTEXT_PLAN.md` (section 2.3, audience `watchalong`, phase 8) instead of a second design:

- From the TV state and `video_meta`: title, channel, length, upload year. Free.
- From the metadata request (plan phase 1.1 keeps the extra keys) or from fields the TV card carries: description, chapters, tags. While the server is limited, only the TV fields are available; the pack says what is missing.
- Premise: one planner call turns the description (and for a known film the Wikipedia lead, `research.py:1641` `_wikipedia_lead`, found by a web search for the title) into 2 or 3 sentences: genre, year, setting, main characters, the starting situation. Stored as a context row that is visible from position 0.

The spoiler rule holds:

- Chapters: a chapter title is shown only when its start is at or before `seen_until_s`.
- The description is never put in a prompt as it is. Only the premise is, and the premise prompt forbids events after the opening, the ending and any twist. A validator rejects a premise longer than the limit. A test puts a marker word in the description's last sentence and in a late chapter title and checks that no prompt ever holds it (same method as `tests/test_wa_no_spoiler.py:25`).
- The premise row is read through `ContextStore.visible` like every other row, so the one-reader rule stays.
- Risk: a model can still leak a famous twist from its own memory. `RULES` already forbids it; the evaluation counts leaks on the fixture.

### 2.5 Speaking design (question 5)

With the transcript as a precondition, timings always exist where a remark is allowed. Placement:

1. No transcript coverage at the playhead: no decision, no remark (gate reason `no_transcript`). A question from the viewer is still answered, and the answer says that this part has not been heard.
2. The video is paused: speak now (already so, `session.py:746`).
3. Otherwise: speak in the next gap between spoken lines (already so). Speech-to-text segments give the same timings as captions.
4. No gap within `late_max_s`: shown as text with the reason "no pause in the dialogue". A "Say it" button speaks it, and the newest unspoken remark is spoken when the video pauses in time. Today a `text` remark is final.
5. Later (needs a phone release): the phone's voice loop already has a VAD seam; it can confirm "quiet now" before a remark plays. This is a refinement of rule 3, not a way to speak without a transcript.

The line `session.py:748` (no timings gives text) is replaced by rule 1: such a remark is never made.

Language. Default `auto`: the remark language is the language of the transcript, and the viewer's language when that is unknown. The form offers a list (Automatic, English, Turkish, ...) instead of a free code. Reason: a Turkish comedy lives on its wording; a companion that jokes about it in another language loses the material. The owner can pin a language per persona.

Speech engines for Turkish:

| Engine | Turkish | State |
|---|---|---|
| Server: KittenTTS Nano (the only speech service in the inventory) | No, English only | In use |
| Phone: Android text to speech through `UtubotNative.speak` | Yes, when a Turkish voice is installed on the phone | Works today for the phone's default language; `speak(text)` has no language argument (`web/ui/js/phone/bridge.js:18`), so a Turkish remark on an English phone needs a small phone change |
| Server: a Turkish-capable engine | Candidates named in `WATCH_ALONG_PLAN.md` section 6 (XTTS-v2, Chatterbox) and Piper; licences and quality not checked here | Bake-off, wave 3 |

Rule: the server never sends text to a voice that cannot speak its language. `VoiceEngine` gains `languages()`. When the remark language is not supported, the item is released with speech `none` and the page uses the phone's voice (`playPlan` already has the `native` branch for released items).

Talkativeness and pause. One control "How often they speak" sets both: the threshold and the minimum gap (start values: 0% = 0.95 and 300 s, 100% = 0.0 and 30 s, linear). The page prints the result under the slider: "At most one remark every 45 s". "Pause between remarks" becomes an advanced field that overrides the derived gap. More and Less move the same value and the page shows it; at the end of the range it says so.

### 2.6 Improvement plan (question 6)

Each task is one small pull request for a small worker: the files, the test, the acceptance. Backend rules apply (`ai-backend/AGENTS.md`): tunables in `config.py` and `config.example.toml`, additive database changes, `ai/CONTRACT.md` with the wire change, no test reaches YouTube, every YouTube request through `YoutubeGate`. Client parity: the browser extension has no watch-along (phone page only, `ai/CONTRACT.md` "Clients"); the TV tasks (9, 10) concern the TV app only, and the extension's own caption upload is unchanged.

**Wave 1: transcript first (server and page only)**

| # | Task | Files | Tests | Acceptance |
|---|---|---|---|---|
| 0 | Evaluation fixture and runner (see the test plan). Record the baseline before any other task. | `tests/fixtures/watchalong/tr_comedy.json`, `tests/watchalong_eval.py`, `tests/test_wa_eval.py`, `docs/development.md` | `test_wa_eval.py` runs the scripted session on the fake model and checks the metric code | The runner prints the metrics table for the current code; the numbers are in the pull request |
| 1 | No transcript, no remark. New gate reason `no_transcript`: a decision needs transcript coverage of the last `decision_window_s` before the playhead. Remove the "no timings gives text" branch. An answer to a question without coverage says so. | `watchalong/gate.py`, `watchalong/session.py` (`_maybe_decide`, `_schedule`, `_answer` tail), `prompts.py`, `config.py`, `config.example.toml`, `ai/CONTRACT.md` | `tests/test_wa_gate_schedule.py`, `tests/test_wa_e2e_live.py` (a session with picture notes only makes zero talker decision calls) | No remark is ever built from picture notes alone |
| 2 | The resolver, server sources: `transcript_source.ensure` with sources 1, 3, 6, 7 of 2.4 and the state row `transcript_requests`. Watch along calls it when a session meets a video. One caption request per video, only when the gate allows; speech to text starts automatically (background, trigger kind `watchalong`). `WatchAlongService` gets `Transcription`. | New `transcript_source.py`, `db.py`, `app.py`, `watchalong/service.py`, `deps.py`, `session.py` (`_new_subject`), `ai/CONTRACT.md` | New `tests/test_transcript_source.py` and `tests/test_wa_transcript.py` with the fake fetcher and a fake speech engine: order, one request only, breaker open skips source 3, holds respected | A video without captions gets timed lines from speech to text with no user step; `block_youtube` records no violation |
| 3 | Wait for the TV first: while a paired TV plays the video the resolver waits `client_captions_wait_s` for a client upload before source 3, and makes no server caption request while the captions breaker is open or probing. | `transcript_source.py`, `transcripts.py` (reuse `_client_arrivals`) | `tests/test_transcript_source.py` | With a TV playing and the breaker open, the server sends zero caption requests and uses the upload when it arrives |
| 4 | Pieces and coverage: speech-to-text jobs store each finished piece (`transcript_parts`), ordered from the playhead; `Coverage`; `session.segments()` reads parts; a seek re-orders the queue; resume after a restart repeats only the piece in flight. | `captions/jobs.py`, `captions/chunking.py`, `transcripts.py`, `db.py`, `transcript_source.py`, `session.py` | `tests/test_transcript_parts.py`, `tests/test_wa_transcript.py`, `tests/test_db_migrations.py` | Lines of the first piece are usable before the job ends; research and cuts still read the full row |
| 5 | The status line: session view gains `transcript` {source, language, kind, covered intervals, state, reason, parts done and total}; the page prints the lines of 2.4; also persona name and version, remark language, threshold and gap in words. | `session.py` (`view`), `watchalong.js` (`sessionView`), `watchlogic.js`, `ai/CONTRACT.md` | `tests/test_wa_routes.py`, `tests/js/watchalong.test.mjs` | Every state of the 2.4 table has a tested line; after a persona edit the page shows the new version within one poll |
| 6 | Pre-watch on the new base: digests are made per covered stretch; while there are no digests the prompt is the live log; remove the false "(nothing has happened yet)" past the start. Why a remark was shown and not spoken is stored (`utterances.text_reason`: `no_gap`, `voice_failed`, `voice_late`, `language`) and shown. | `session.py`, `watchalong/prewatch.py`, `watchalong/store.py`, `db.py`, `watchlogic.js` | `tests/test_wa_prewatch.py`, `tests/test_wa_e2e_live.py`, `watchalong.test.mjs` | Pre-watch never waits for ever; every `text` item shows one plain reason |
| 7 | Knowledge pack, metadata part (2.4b): title, channel, year, length; chapters up to the position; the premise. Uses `contextpack` when phase 1 of `RESEARCH_CONTEXT_PLAN.md` has landed; else this task does its step 1.1. | New `watchalong/knowledge.py`, `watchalong/context.py` (kinds `premise`, `chapter`), `prompts.py` (`PREMISE_SYSTEM`), `session.py`, `transcripts.py` | New `tests/test_wa_knowledge.py`; `tests/test_wa_no_spoiler.py` gains the marker tests | The talker prompt holds the channel and the premise; a marker in a late chapter or the description's end never reaches a prompt |
| 8 | Prompt rewrite and language `auto`. `RULES`: say only what the lines heard support, name people as the video names them, no question at the end (code check: one repair, then held back with reason `question`), at most one question in five remarks, never describe the picture, silence is a good answer. Trait levels become behaviour sentences (five steps). An interest scale with anchors. Two good and two bad examples. The tail lists the persona's last eight remarks and the viewer's last questions. Persona language default `auto` from the transcript language; `VoiceEngine.languages()`; an unsupported language goes to the phone voice; the form gets a list. | `watchalong/prompts.py`, `session.py`, `store.py`, `personas.py`, `voices.py`, `routes.py`, `watchlogic.js`, `watchalong.js`, `ai/CONTRACT.md` | New `tests/test_wa_prompts.py`; `tests/test_wa_personas.py`; `watchalong.test.mjs` | On the fixture with a real local model: remarks are Turkish, under 10% end in a question, the grounding score at least doubles against the baseline |

**Wave 2: robust when YouTube blocks the server (one TV release)**

| # | Task | Files | Tests | Acceptance |
|---|---|---|---|---|
| 9 | TV reports and retries: "no caption tracks" for a played video (server marks `no_captions`, resolver goes to speech to text at once); a failed caption upload is retried with a growing pause in the same playback; the device report counts uploads, failures and "no tracks". | `common/.../utubot/UtubotClientCaptions.java`, `UtubotModels`, client API class, `ai-backend/.../client_captions.py`, `app.py`, `ai/CONTRACT.md`, `ai/APP_INTEGRATION.md` | `UtubotClientCaptionsTest.java`, `tests/test_client_captions.py` | The server knows within seconds of playback start whether captions will come |
| 10 | Audio relay from the TV (2.4 option B, source 8): route `POST /v1/videos/{id}/audio/client` (piece index, start, end, format; size and count limits; stored in the media archive); the resolver asks for it through the screen-state answer or a flag in the session view the TV polls; the TV downloads the smallest audio format in 10 minute pieces from the playhead and posts them; the job of task 4 transcribes each piece. Option C (hand over the address) is tried first in the same task behind a setting, and measured. | TV: new `UtubotClientAudio.java` and its hook (listed in `ai/APP_INTEGRATION.md`); server: `app.py`, new `client_audio.py`, `media_archive.py`, `transcript_source.py`, `ai/CONTRACT.md` | TV unit tests with a fake source; `tests/test_client_audio.py`; `tests/test_transcript_source.py` (all breakers open, a transcript still arrives) | With every YouTube class blocked on the server, a 90 minute video is heard: first piece within about a minute, whole video without a server request to YouTube |
| 11 | Films: watch along accepts the `film` screen; sources 4 and 5 (the stream's own track through the client path of #298, `FilmSubtitles` with the timing check), then the audio relay. | `watchalong/session.py` (`playhead`), `transcript_source.py`, `films.py` | `tests/test_wa_film.py` | A film with catalogue subtitles is heard from the start; one without gets speech to text through the relay |

**Wave 3: honest options**

| # | Task | Files | Tests | Acceptance |
|---|---|---|---|---|
| 12 | One "How often" control (2.5): talkativeness sets threshold and gap; floor 0.0 at 100%; the pause field becomes an advanced override; the page prints the result; More and Less show the value and their limit. | `watchalong/gate.py`, `session.py`, `config.py`, `watchalong.js`, `watchlogic.js` | `tests/test_wa_gate_schedule.py`, `watchalong.test.mjs` | The page text matches the gate |
| 13 | Feedback that means something: buttons Good, Not useful, Too late. Not useful raises the threshold and puts the remark into the tail as disliked. Good lowers the bias and is listed as liked. Too late shortens `late_max_s` for the session instead of raising the threshold. | `watchalong/service.py`, `session.py`, `prompts.py`, `watchalong.js` | `tests/test_wa_e2e_live.py:98` rewritten, `watchalong.test.mjs` | Each button has a visible, tested effect; the toast text matches it |
| 14 | Trait sliders show their level word next to the number (the same five steps as the prompt). | `watchlogic.js`, `watchalong.js`, `prompts.py` | `watchalong.test.mjs`, `tests/test_wa_personas.py` | The word on the page is the word in the prompt |
| 15 | Settings card for "my setting" (depth, strategy, picture interval, hourly budget), or rename "Follow my setting" to "Server default". | `watchalong.js`, `watchlogic.js` | `watchalong.test.mjs` | "Follow my setting" follows something the page can change |
| 16 | Picture interval honesty: the view reports the measured interval; the page prints "asked 15 s, getting about 30 s" when they differ. Find the cause from `role_calls` first. | `session.py` (`view`), `watchlogic.js` (`depthText`) | `tests/test_wa_routes.py`, `watchalong.test.mjs` | The page never claims a rate the session does not reach |
| 17 | Remove or implement the weak options: "Fact-check claims" becomes a prompt rule or is removed; the persona name goes into the system text; the phone-voice line (row 29) is corrected; a "Hear it" voice preview in the form; "Say it" on a text remark and speech on pause (2.5 rule 4). | `prompts.py`, `session.py`, `routes.py`, `watchalong.js` | `tests/test_wa_personas.py`, `tests/test_wa_routes.py`, `watchalong.test.mjs` | No row of the audit table is PLACEBO or BROKEN |

**Wave 4: depth**

| # | Task | Files | Tests | Acceptance |
|---|---|---|---|---|
| 18 | Web premise for known films: search the title, take the Wikipedia lead, run the same premise prompt; counted against the persona's web allowance. | `watchalong/knowledge.py`, `research.py` | `tests/test_wa_knowledge.py` with a recorded page | A film title yields a premise with its source; the marker test passes |
| 19 | Watcher continuity: the picture prompt gets the title, the names known so far and the previous note; it reports on-screen text. Picture notes stay context only. | `prompts.py` (`FRAME_SYSTEM`), `session.py` (`_describe_frame`) | `tests/test_wa_e2e_live.py` | A picture note can name a person the transcript named |
| 20 | Phone: `UtubotNative.speak(text, language)`; then the "quiet now" check from the phone's VAD (2.5 rule 5). Needs a phone release. | `phone/` bridge and TTS holder, `web/ui/js/phone/bridge.js` | phone unit tests, `watchalong.test.mjs` | A Turkish remark is read with a Turkish voice on an English phone |
| 21 | Turkish server voice bake-off (licence, speed, memory, blind listening), then one adapter. | infra service, `watchalong/voices.py` | adapter test with a fake | The owner picks a voice from recorded samples |

Order: 0 to 8, then 9 to 11, then 12 to 17, then 18 to 21. Task 1 is first after the baseline because it is small and stops the empty remarks at once. Tasks 2, 3 and 4 build on each other. Task 7 is independent of 2 to 6. Task 8 goes after 2 and 7, because the new prompt refers to the transcript and the premise. Tasks 9 and 10 can start beside wave 1 (other files, TV side).

**Test plan (measured, repeatable)**

- Fixture `tr_comedy.json`: an invented 12 minute Turkish comedy scene written for the test (no film text is copied): timed Turkish lines with named characters, a running joke, one twist at minute 10 marked with a marker word, picture notes every 30 s, a title, a channel, a description whose last sentence gives the twist away, four chapters (the last one names the twist), and the same lines as two speech-to-text pieces.
- Scripted session with `tests/wa_helpers.py` (`stage`): the TV plays from 0 to 12:00. Variants: captions cached; captions by TV upload; no captions and speech to text in pieces; captions breaker open with a TV playing; every breaker open with the audio relay; no source at all; a seek into an uncovered part.
- Deterministic part (CI, fake model, fake fetcher, fake engines): the tests named in the tasks. Hard checks: zero talker decision calls without coverage; zero server caption requests while the breaker is open; a transcript in every variant that has any source.
- Measured part (`uv run python tests/watchalong_eval.py --alias <tier>`; local engines only, never in CI): the same session against the real talker. One row per run:

| Metric | How | Baseline expectation | Target after wave 1 |
|---|---|---|---|
| Remarks without transcript coverage | count | all of them in the reported case | 0 |
| Time to first heard line | from session start, per source variant | never | under 10 s with captions, about 60 s with speech to text |
| Spoken share | remarks `released` with audio or phone voice / accepted remarks | 0% in the reported case | at least 90% |
| Ends in a question | last character | high | under 10% |
| Language match | remark language = fixture language | 0% | at least 95% |
| Grounded | remark contains a name or a content word from the transcript window of the last 3 minutes | near 0% | at least 60% |
| Picture description | remark restates a picture note (word overlap above a limit) | high | under 10% |
| Spoiler leaks | marker word in any prompt or remark before minute 10 | 0 | 0 |
| Remarks per 10 minutes | count | about 3 | follows the "How often" value within 20% |
| Engine seconds per video minute | `role_calls` and the transcript job | recorded | recorded, inside the hourly budget |

- Run it for the fast tier and one larger local tier, before task 1 and after task 8. The two tables go into the pull request of task 8. That decides finding F10 with numbers.
- Owner test after wave 1: one server deploy. A video with captions the TV can upload: the page shows "Hearing the video: captions ..." within seconds and remarks name what was said. The reported Turkish film: the page shows either "Listening to the video: transcribed until ..." (when the server's audio access is healthy) or the plain "Cannot hear this video yet" line with no remarks. After wave 2 and a TV release the film is heard in every case.

## Not verified

- The live server configuration and the state of the `metadata` and `media` breakers were not read. Engine speed, the `stt` chain order and the voice settings are taken from the repository documents and the reports.
- Why no TV caption upload arrived for the reported video (no caption track, a failed upload, or an old TV build).
- Whether the TV can read the audio format addresses of its player session in the form option B and C need; the player holds them, the exact hook is to be found in task 10.
- Audio sizes are computed from typical YouTube audio bitrates, engine times from the example speed factors.
- Why the picture notes arrived every 30 s instead of 15 s (row 23).
- Licence and Turkish quality of any server speech engine.
