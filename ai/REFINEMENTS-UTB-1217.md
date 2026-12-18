# UTB-1217 refine: #184 "Voice control 5: phone app: push-to-talk and wake word, transcribed by our Whisper backend" (outcome c)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (c): already done and partly obsolete.
The issue was closed with its evidence at 11:08Z
(<https://github.com/evrenesat/u-tubot/issues/184#issuecomment-7838564096>). No PR and no owner
card: the playbook says a closure states the evidence and does not ask the owner.

## What the issue asks

Owner vision of 2026-11-26, part of the voice epic #189: a native phone app captures speech (a
push-to-talk button, an optional wake word from R2T4's setup), sends the audio to the reusable
speech endpoint of #176 (our own Whisper backend, never Google's recogniser) and shows the
transcript and the TV's reaction. Its Expected section (comment of 07:18Z) names checkpoints 6
("phone app, classic mode") and 10 ("robot mode") of `ai/VOICE_CONTROL_PLAN.md` section 4.

## What the plan says

Section 2.11 is the phone app: `phone/` as its own Gradle project, modules `phone/core` and
`phone/app`, the identity `dev.utubot.phone`, a Talk screen plus the web UI in a WebView signed in
with the device token, a share target, and a `phone` CI job with a release leg
(`GET /app/phone/update.json`). Section 2.6 and checkpoint 10 are the robot mode: a foreground
service, a wake word behind `WakeWordEngine`, openWakeWord measured against the bar of 2.6, the
endpoint tuned to a 700 ms silence wait and a 15 s cap, spoken replies, and tap-to-talk as the
fallback below the bar.

## What the code says (checked on `main`, c1368e2e2)

The app exists and has been iterated for three weeks; the plan's shape was not the one built.

- The app: `phone/` is its own Gradle project (`phone/settings.gradle.kts`, root project
  `utubot-phone`, one module `:app`), `dev.utubot.phone`, name u·tubot
  (`phone/app/src/main/res/values/strings.xml`), minSdk 26, Compose. Built by `37d64897f` for
  issue #427 ("Phone MVP C"): pairing with the server address and code and from a QR picture, the
  TV's screen and frame, the ask list with Markdown answers. The research page runs in a WebView
  shell signed in with the device token (UTB-646, `phone/app/src/main/java/dev/utubot/phone/shell/`).
- Push-to-talk and wake word: `phone/app/src/main/java/dev/utubot/phone/voice/VoiceLoop.kt` holds
  the states `Idle, Listening, Recording, Transcribing, Asking, Speaking`, the `WakeDetector` seam
  is in the same file, and `ui/Screens.kt` shows "Listening. Tap to send." with the elapsed and
  timeout clocks. The engine is openWakeWord (`voice/OpenWakeWordDetector.kt`,
  `phone/THIRD_PARTY.md` pins the models by URL and sha256 and fetches them at build time);
  Picovoice is gone (PR 442, `ai/WAKEWORD_PLAN.md`).
- Our own transcription: `phone/app/src/main/java/dev/utubot/phone/net/UtubotApi.kt:109` posts the
  WAV to `v1/speech`, and `ai-backend/src/utubot/speech.py` forwards it to the gateway's
  `/v1/audio/transcriptions`. No audio is stored (`ai/CONTRACT.md`).
- The robot-mode shape: `voice/VoiceService.kt` is a foreground service with
  `foregroundServiceType="microphone"` (`phone/app/src/main/AndroidManifest.xml`) and a permanent
  notification (`voice/VoiceNotifier.kt`); spoken replies go through the offline `AndroidSpeaker`
  (UTB-1015, UTB-1026); the wake counters are reported per device (`ai/CONTRACT.md`, "Phone wake
  word counters", UTB-650). Both modes exist, so the plan's fallback below the bar is the `push`
  listen mode of `PUT /v1/me/devices/{id}/voice`.
- CI and updates: the `phone` job of `.github/workflows/utubot-ci.yml:131` runs the unit tests and
  a debug APK (the APK is never uploaded, because the shipped wake model is CC BY-NC-SA); the
  update feed is `GET /app/phone.json` (`ai-backend/src/utubot/app.py:1332`,
  `ai-backend/src/utubot/appchannel.py`) and the app updates itself (UTB-750, UTB-848).

## What the Expected asked for that was not built, and why it is no longer work

- The `phone/core` + `phone/app` split and the share target: the app was built as one module around
  the voice loop and the page shell (#427). Nothing built since asks for either.
- "silence wait 700 ms, 15 s cap": the capture became explicit — it ends by a second tap, the wake
  phrase, Cancel or the timeout, and never on silence (UTB-740, `voice/PromptRecorder.kt`,
  `ai/CONTRACT.md` UTB-675 addendum). There is no silence wait left to tune.
- `GET /app/phone/update.json`: the feed exists, as `GET /app/phone.json`.
- The target picker: one screen is paired; the two-screen choice is the live server's `ask`
  (plan 2.3), not the app's.
- "shows ... the TV's reaction": driving the TV is not the phone app's work. #182 (command
  understanding) and #183 (the TV carries out commands) carry it; the command channel is PR 613.

## What stays open, and where

- The wake word's false-trigger bar: the counters run on the owner's phone and the gate is judged
  after 20 listening hours (`ai/WAKEWORD_PLAN.md` §2 and phase 1.5). It is a measurement on the
  owner's device, not phone-app code, and no issue of this repository owns it.
- The first public release: it waits for the owner's go and for the clean-licence recipe, because
  the shipped wake model is CC BY-NC-SA (`phone/THIRD_PARTY.md`).

## Why not (a), (b) or (d)

Not (a): the issue already carried its Expected section and `tier:heavy`, and the work it describes
is merged — an Expected section would queue a heavy task to rebuild an app that is on the owner's
phone. Not (b): its two checkpoints are one app, both built, and the pieces that remain are single
goals owned by #182, #183 and `ai/WAKEWORD_PLAN.md`. Not (d): no decision is missing — the public
release gate and the licence rule are already written down, and the playbook forbids a card for a
closure.

## Checked by running the app's own build (2026-12-18, this worktree)

The two steps of the CI `phone` job, with `JAVA_HOME=/opt/jdk-25`, `/opt/android-sdk` and a
wakeword cache outside the repository:

- `./gradlew testDebugUnitTest` — BUILD SUCCESSFUL, 413 tests, 0 failures, 0 skipped
  (`phone/app/build/test-results/testDebugUnitTest`).
- `./gradlew assembleDebug` — BUILD SUCCESSFUL, the debug APK is built with the pinned wake models
  fetched (`phone/THIRD_PARTY.md`).

Nothing else was re-run: the instrumented smoke test needs an emulator, and the wake word's
false-trigger bar is a measurement on the owner's phone.
