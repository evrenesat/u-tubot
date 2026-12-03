# Voice-controlled playback: skip this scene, jump to a point, ad hoc cuts (plan, revision 2)

Status: draft 1 written 3 Dec 2026, reviewed by Fable the same day (APPROVE WITH CHANGES), revision 2 below. Nothing is built.
Record: UTB-762. Related: `ai/VOICE_CONTROL_PLAN.md` (command channel, live server, fixed tool list), `ai/CUT_MODES_PLAN.md`, `ai/FILM_CUTS_PLAN.md`, `ai/WATCH_ALONG_REVIEW.md` (transcript chain), `ai/CONTRACT.md`.
Clients (AI feature parity): the TV app (alone, no phone), the phone app and page, and the Firefox extension (it calls `resolve` and seeks its own player; extension row in `ai/BROWSER_EXTENSION_PLAN.md`).

# Part 1: owner plan

1. You say, to the TV itself through a mic button in the TV player (or to the phone): "these guys are politicians talking, skip this scene". Jarvis takes the second where you started speaking, works out where that scene ends from what is said, jumps there (landing about 2 seconds before the end of the old scene, so you still see it finish) and tells you in one line where it went. Back returns to the exact second. "Right" or "more" skips the next part too.
2. It is not only picture cuts: it reads the dialogue, so it can tell a new scene from the same scene seen from another angle, and "skip until they stop talking about the budget" works.
3. Other jumps: "skip the intro", "next scene", "go to where they mention the bridge", "skip 5 minutes" (that one is the existing seek). A custom cut ("make a cut without the politicians") comes later and uses the director's cut engine.
4. The TV alone is enough. It listens through the TV's own microphone, the same way dictation on the TV already works (the app records into memory and sends the recording to the server; it does not use the remote's microphone, which Android does not give to apps). A command is only a few seconds long, so that recording path is plenty (it already allows up to 50 seconds). You start it with a mic button in the player, and the same button stops it: one press turns the microphone on and pauses the video, the next press turns the microphone off and resumes the video. A paused film is silent, so the TV's microphone hears you and not the film, and the position you skip from is exactly the paused second. If the video was already paused when you pressed, it stays paused; if the content cannot be paused (a live stream), the sound is muted instead. The phone adds hands-free talking later.
5. If the video has no text yet, Jarvis says so honestly and starts getting the text; it does not guess.
6. Done when: on 60 test clips at most 3 of 60 requests land more than 5 seconds late and at most 2 skip past something you wanted; an answer comes within 4 seconds when the video's text and segment map are ready and never later than 8 seconds; undo returns to the exact starting second every time.

# Part 2: requirements (revised)

Must
- R1 Intent: two tools only, `skip {kind: scene|until|to|intro|recap|credits|sponsor, text?}` and `undo_skip`. `skip by N seconds` stays the existing `seek`. Phrases in English, Turkish and Dutch; "more" and "back" are part of it.
- R2 Where am I: on the TV the position is taken at the mic press; on the phone it is the speech start (`onset_ago_ms`, `screens.state_at`). "This scene" means the scene on screen at that moment, skipped to its end even if it began earlier. If the description does not match what is said there, say so and do not jump.
- R3 Two signals. The transcript is the main one (required when the video has text). A slice of the picture is the second, and it is cheap: keyframe-only sampling of the window ahead (ffmpeg `-skip_frame nokey`; measured on the live server on a real film stream: 49 keyframes of 180 s in 2.0 s) gives a thumbnail strip; a cheap change score (colour histogram or perceptual hash between neighbouring keyframes) finds shot and scene changes; the local vision model looks at only the 4 to 6 frames at the top candidates, together with the caption lines around them, and judges "same scene or not". Chapters and shot cuts snap the final time (within 2 s). For videos without text the picture slice is the only signal and the answer says so.
- R4 Undershoot by default: earliest plausible end, landing 2 s before it. Confidence 0.7 or more: jump. 0.4 to 0.7: jump to the earliest candidate and show "Right = more, Back = undo". Below 0.4 or no text: do not guess a scene; jump to the next chapter or 30 s and say so. Ask a question only when the skip would be over 5 minutes or over 15% of the video. Minimum skip 15 s (speech start plus answer time). The horizon and the transcript window are one setting (default 10 min); a longer scene gets the sentence "still going after 10 minutes, skipped 10". Rules in order, not a weighted score, until there is data.
- R5 Undo kept on the device (works with the server down): last 5 positions for the session, exact second; the Back key keeps a 15 s window.
- R6 TV alone: capture with the TV app's own microphone path (`AudioCapture`, record into memory, then upload, as the existing dictation does; not the remote's microphone and no streaming needed for a 3 to 8 second command); one HTTP call with audio or text; the TV applies the returned seek itself. One toggle button: on = microphone on and video paused (remembering whether it was already paused), off = microphone off and video resumed unless it was paused before or the command moved the position and the user wants it paused; content that cannot be paused is muted instead. Phone: the live server, after its checkpoint 3.
- R7 API order: `resolve` (dry run, the core), `say`, `boundaries` first; `execute` and `undo` once a push channel to the TV exists; MCP tools after that (dry run by default). Same device-token auth as `/v1/me`; the API never accepts a URL (the video comes from focus or a known id); the model answers with a candidate index, not a free time; one resolve at a time per user; `execute` only on the caller's own devices.
- R8 Local models only (`fast` tier; `vision` tier for the late picture check); features `playback_intent`, `playback_boundary`, `playback_vision` in the model registry (UTB-754).
- R9 Sources: YouTube videos and films or episodes from Stremio. Live streams and DRM apps: "I cannot see inside this player".
- R15 No text for this video: a fixed honest answer and the transcript job starts.
- R16 With a director's cut on, a skip stays inside the kept ranges; past the part end it becomes `next_part`.
- R17 Extension parity (see above).
- R18 An answer never comes later than 8 s; after that the TV says it gave up.
Should
- R10 Ad hoc cut from ranges ("make a cut without X"), after the segment map exists.
- R11 One explanation line and optional speech ("Skipped the interview, 2:10, to 14:32. Back to undo.").
- R12 Boundaries cached per video; a background segment map built after 2 minutes of play for videos with text, one job at a time, lowest priority.
- R13 Chapters and the TV's own sponsor segments as extra evidence; server-side use of the SponsorBlock database only after its licence is checked.
Could
- R14 Speaker turns, only when a caption job already produced them (no pyannote run for a skip).
Safety and privacy: command audio is never stored; the heard text goes to the voice history under its retention; the TV mic path needs the device's voice consent switch; a skip never marks a film finished or breaks resume (one test).

# Part 3: facts that shaped the revision (checked in the code)

- F1 `video_scenes` is filled only inside a Watched-cut build after the whole file was downloaded; almost no video has a scene map. So "next scene from cached cuts" works on almost nothing.
- F2 ffmpeg `select=gt(scene,0.4)` finds shot changes (every few seconds in a debate), not scenes. It is a snap grid, not proof that a scene ended. That filter decodes every frame, which is slow on a remote stream; a keyframe-only pass is not (measured 2.0 s for 180 s of a real film; 1 s per single seek; four parallel seeks to the same debrid host got 14 of 24 through, so use at most 2 in parallel).
- F3 The TV app in this tree has no live-server client; nothing can push a command to the TV today. The TV-alone path (the TV asks and applies the answer itself) is the easy one; the phone path waits for the voice plan's checkpoint 3.
- Reusable: `AudioCapture`, `UtubotSpeechInput`, `POST /v1/speech`, the platform recogniser fallback, `cuts.parse_chapters`, YouTube word times, `screens.state_at`, `captions/diarize.py`, sponsor segments in `UtubotCutSkipper`.
- 340 transcripts are stored on the server (299 with timed segments), almost all from YouTube captions.

# Part 4: design (revised)

Resolver in the Python backend only (the Go live server gets one `skip` tool that forwards the words, so the phrase rules exist once).
`POST /v1/me/playback/resolve` {text, video + position or device (position by `screens.state_at`), mode: dry_run|execute} returns `{actions:[{tool,args}], explanation, confidence, alternatives, evidence, latency_ms}`.
1. Candidates (pure functions): sentence gaps, chapter starts, optional shot cuts and speaker turns from the transcript units and word times.
2. The fast local model gets the user's hint and the transcript from 1 minute before to the horizon after the onset, and answers with a candidate index or "none" plus a confidence.
3. The rules of R4 pick the action; the action is a `seek` (or `next_part` inside a cut) with `reason`, `from_s`, `to_s`.
4. The TV applies it, shows the banner and keeps the undo stack locally.
Transports: HTTP `say` for the TV alone (audio or text, same limits as `/v1/speech`, 8 s); the live server later.
Precompute (R12): the segment map turns most skips into a lookup.

# Part 5: evaluation

60 labelled clips from 6 kinds of material (news debate, talk show, film dialogue, sitcom, documentary interview, sports studio) with the phrase and the true boundary second. Bar stated as counts (R6 of the owner plan). Overshoot defined in seconds past the true boundary. Opt-in script `scripts/playback_eval.py`; a fixture subset in CI; thresholds set from the data.

# Part 6: implementation plan (checkpoints)

Each checkpoint is one pull request, 1 to 3 days of Haiku work, base branch main, with the PR-template parity box. Tests never use YouTube, a real model or a real microphone.

0. Gates, no code (coordinator, half a day). Measure on the live server: speech-to-text plus fast model on 10 skip phrases; how many of the last 50 played videos have a transcript; on the TCL TV, does the #176 capture give usable sound in the player with the video ducked. Gate: numbers written into the plan; under 50% transcript coverage moves checkpoint 8 before 6. Owner tests: nothing.
1. Boundary candidates, pure functions. New `ai-backend/src/utubot/playback/candidates.py`: transcript units, word times and chapters (`cuts.parse_chapters`) in; ordered candidates out (sentence gaps, chapter starts, optional shot cuts and speaker turns). Tests: fixture transcripts in `ai-backend/tests/fixtures/playback/`. Gate: unit tests, same output every run. Needs: nothing.
2. Resolver. New `playback/resolver.py`, `playback/prompts.py`; `[playback]` settings in `config.py` (horizon, minimum skip, pre-roll, thresholds; no numbers in code); features `playback_intent` and `playback_boundary` in the registry if UTB-754 is merged, else config. Tests with a fake model: picks a candidate index, one repair round, the rules of R4, horizon sentence, no-text answer, description mismatch. Gate: tests pass. Needs: 1.
3. REST and contract. `playback/routes.py` wired in `app.py`: `POST /v1/me/playback/resolve` (text, plus video and position, or device resolved through `screens.state_at`), `GET /v1/me/playback/boundaries`; table `playback_boundaries` in `db.py` (cache); voice history row; rate limit; `ai/CONTRACT.md` section; mock routes. Gate: route tests; replay test shows old clients unchanged. Owner tests: on the phone page, a dry-run line for the playing video ("would skip to 14:32 because …"). Needs: 2.
4. `say`. `POST /v1/me/playback/say` taking audio (existing `speech.py` path) or text; `playback/phrases.py` (no-model table: skip this scene or part, more, back, skip N, EN/TR/NL) then the resolver; returns actions, heard text and timing marks; 8 s limit. Tests with fake speech-to-text. Gate: tests; server time for a cached video inside the checkpoint 0 number. Needs: 3.
5. TV executor, banner, undo. New `UtubotSkipPolicy.java` (pure: apply action, map through an active cut, undo stack), `UtubotSkipController.java`, banner view; `UtubotClient` call; a menu row "Skip this scene" in `UtubotMenu` that sends the fixed text; Back = undo for 15 s, Right = more. JVM tests for the policy; one emulator recording. Gate: tests and recording. Owner tests: first usable step: menu row skips the scene on the TV, Back returns to the exact second. Needs: 3. One Android build slot.
6. TV mic button (first real release). Mic button in the player; reuse `UtubotSpeechInput` and `AudioCapture` (the TV's own microphone, buffer then upload, command cap 10 s); one toggle button (press: pause the video and open the microphone; press again: close the microphone and resume, unless it was already paused; mute instead of pause for content that cannot be paused); position at press; text fallback through `UtubotSystemRecognizer`; consent switch; no button when the probe fails. Gate: on the owner's TV, "these are politicians talking, skip this scene" works with no phone. Needs: 4, 5, the #176 capture component (in the tree) and its probe result from checkpoint 0.
7. Evaluation set. `scripts/playback_eval.py`, 60 labelled clips (6 kinds of material), CI subset on fixtures; thresholds then set from data. Gate: the bar of the owner plan stated as counts and met, or the misses listed. Can run beside 5 and 6. Needs: 2. Owner: label 10 moments from his own viewing (optional).
8. Background segment map. Low-priority job in the existing job runner: after 2 minutes of play and with a transcript, build topic segments into `playback_boundaries`; resolve becomes a lookup. Gate: second skip on a video answers under 1.5 s server time; one job at a time shown in a test. Needs: 3; UTB-746 for transcripts that come from TV upload or speech-to-text (YouTube captions work without it).
9. Films and episodes. Subtitles as transcript, subtitle offset from the film-cut alignment, no-text answer, film state untouched. Gate: on a film with subtitles the skip lands inside 3 s; resume position test. Needs: UTB-747, 6.
10. Phone and live server. `realtime/internal/intent/tools.go` and `stage1.go`: tools `skip` and `undo_skip`; the live server calls `resolve` with the speech-start position and sends `seek` in a `command` frame; the TV executor of 5 handles it. Gate: socket tests with the fake backend; phone says it, TV skips. Needs: voice plan checkpoint 3 (TV as a screen) and 4 (speech and stage 2). If checkpoint 3 is more than two weeks away, an interim checkpoint 10a: the TV long-polls `GET /v1/me/playback/pending` while the player is in front; marked temporary and removed in 10.
11. More kinds. "skip until …", "go to …" (transcript search plus model), intro, recap, credits from chapter titles, sponsor from the TV's own segments. Needs: 6.
12. Slice picture analysis (moved up: runs beside 4 and 5, backend only, owner request 3 Dec). `playback/slice.py`: keyframe-only sampling of the window ahead through the film seek proxy or the YouTube stream (time-boxed, at most 2 parallel reads, 320 px), a change score between neighbouring keyframes, candidates with strength added to the resolver's list, and a vision check on at most 6 frames with the caption lines around them (local vision tier). Cached per video and window. It also serves videos with no text (the only signal there). Needs: 1, the film frame fixes (UTB-757), the seek proxy. Gate: on the live server a 10 minute window is sampled in under 10 s and the vision check adds under 8 s; the skip answer stays inside 8 s.
13. Ad hoc cut. Resolver returns several ranges; a cut with kept ranges through the cut engine; `next_part` works on it. Needs: 8, 11.
14. Open API finish. `execute`, `undo` over the push channel, MCP tools (dry run default), extension support, docs. Needs: 10.

Order: 0; 1, 2, 3 in a row; then 4, 5 and 12 side by side; 6; 7 beside 5 and 6; 8 and 9; 10 when the voice plan allows; 11, 13, 14. Three Haiku slots: backend line (1-4, 8), TV line (5, 6), evaluation line (7).


# Part 7: open items

- Whether the TCL TV's own microphone gives usable sound with the film playing (probe of issue 176, with the video paused) and real model latency are measured in checkpoint 0.
- The SponsorBlock licence (believed CC BY-NC-SA 4.0) is unverified.
