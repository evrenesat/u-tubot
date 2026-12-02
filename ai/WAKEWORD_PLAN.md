# Wake word plan: open-source wake word (openWakeWord), retrainable for any phrase (phone app)

Owner version: `ai/WAKEWORD_OWNER.md`. Research: conduktor issue 432 (https://conduktor.tail0fad23.ts.net/task/r25-wake-word-without-picovoice), build tracked in UTB-650.
Scope note: `phone/` lives on branch `phone-mic` (not yet on `main`); the build starts after that branch lands.
Owner decision 2 Dec: remove all Picovoice code, use open source; the word need not be R2T4; retraining for another word must be one repeatable command. Scope: phone app only (`phone/`). Not an AI feature of the TV app or the browser extension (parity: phone-only).

## 0. Facts read for this plan (2 Dec 2026)

- Today: `WakeWordDetector` wraps Porcupine 4.0.0 (`ai.picovoice:porcupine-android`) with raw resource `r_two_t_four.ppn` and the key from Settings (`VoiceSettings.porcupineAccessKey`, `wakeWordConfigured` needs a non-blank key). `VoiceService.open()` builds the detector, passes it to `VoiceLoop(wake=...)`; `WakeWordErrors.kt` maps Picovoice exceptions to text (only used there plus its test).
- `FrameCapture` records 16 kHz mono PCM16 in 512-sample frames (Porcupine's frame length) from `VOICE_RECOGNITION`, with AEC and noise suppressor where present. `VoiceLoop.onFrame` runs the detector only in `Listening`. `Speaking` (the new `playbackStarted/playbackEnded` from `PlaybackGate`, page audio plus phone TTS) ignores all frames, so the detector never hears the app's own voice. `VoiceLoop` interface `WakeDetector.detect(ShortArray): Boolean` is the seam to keep.
- Picovoice free keys ended 30 Jun 2026 (issue 432). `ai/VOICE_CONTROL_PLAN.md` section 1.3 already says: openWakeWord code is Apache-2.0, its shipped pretrained models are CC BY-NC-SA 4.0. See section 1, Licence.
- Reachability checked from p100 with the pinned agent aliases: `xtx-agent` works (16 CPUs, 62 GB RAM, `rocm-smi` present, no torch installed, root disk 92% used, only about 39 GB free). `macstudio-agent` works (`/usr/bin/python3` only, no torch, 310 GB free). Plain `ssh xtx` fails host-key verification (not loosened). p100: 12 cores, 21 GB RAM, no GPU.

## 1. Decisions

1. **Engine:** openWakeWord pipeline: `melspectrogram.onnx` -> `embedding_model.onnx` -> a small classifier `.onnx` (about 0.4 MB), run by `onnxruntime-android` (arm64-v8a only).
   - Pipeline details (verified against upstream source in checkpoint 1.0): per 1280-sample (80 ms) chunk the mel model gets the chunk plus 480 samples of left context; mel output is transformed `x/10 + 2`; the embedding model takes 76 mel frames, stride 8, gives 96 values; the classifier window length (16 embeddings for pretrained models) is read from the classifier's ONNX input shape, not hard-coded; the first 5 predictions after a reset are forced to zero (buffers refilling).
2. **Android code: write our own, about 200 lines** (`OpenWakeWordDetector.kt`), depending only on `onnxruntime-android`. Re-MENTIA/openwakeword-android-kt (read from its GitHub page only) is Apache-2.0, derived from an Apache-2.0 port, 21 stars, a multi-model multi-worker engine with a Flow API and 2 s cooldown we do not need, no stated frame size, no visible tests. We use it and upstream `utils.py` as references and copy no code (any copied line gets attribution in `phone/THIRD_PARTY.md`).
3. **One engine, no switch.** No `wakeEngine` setting: Porcupine is removed in phase 1. The transition safety net is the git history and the bundled "hey jarvis" model, not a runtime choice.
4. **Licence.** u·tubot is the owner's personal home project; personal, non-commercial use is accepted. Rules:
   - The public repository never contains NC-licensed files: not the pretrained openWakeWord models (CC BY-NC-SA 4.0), not any model trained on the ACAV100M features. These are fetched at build time by pinned URL and sha256 (a Gradle task, checksum verified, cached), or served from the owner's server (phase 3).
   - The two feature models (melspectrogram, embedding) follow the same fetch rule unless checkpoint 1.0 confirms their own licence is Apache-2.0 from upstream's files, in which case they may be committed under `phone/app/src/main/assets/wakeword/`.
   - Every model has a `licence` field in its `meta.json` (SPDX-style id plus source); `phone/THIRD_PARTY.md` carries the attribution (openWakeWord, the feature models, piper tools, data sets).
   - A clean-licence recipe (only permissive data, shippable publicly) is later work, not in this plan.
5. **Training venue: Mac Studio** (`macstudio-agent`, 310 GB free, agent-run, no owner action), our own scripts, a persistent dataset cache there (reused across words). XTX is the second choice (ROCm; 39 GB free disk, 92% full, needs cleanup first). No Colab. p100 does not train: a CPU run on 12 cores would be roughly 3 to 6 hours (unmeasured), holding the single heavy-job slot; p100 runs only unit tests, a short smoke run and the Android build.
6. **Piper tools:** `piper-tts` 1.3.0 (macOS arm64 wheel) with `piper-sample-generator` 3.2.0, used only as generation tools. piper-tts is GPL; nothing of it ships in the APK or the repository's shipped files, and the generated audio is not redistributed.
7. **No audio leaves the phone.** The server promises that no audio is stored (`ai/CONTRACT.md`). No `POST /v1/wakeword/clips`. Clips stay on the phone and move by adb.
8. **Second-stage verifier** (only if the gate in phase 2 or the in-home gate fails): on a trigger, check the buffered audio with the existing speech route, a request only on triggers. It conflicts with the no-audio promise only if audio were stored; it is not, so it is decided at that point, not built up front.

## 2. The one gate number

False triggers are counted the same way everywhere:
- **Offline gate (phase 2):** at most **10 triggers in 50 hours** of held-out TV-like audio (0.2 per hour).
- **In-home gate (phase 1 and 3 builds):** at most **0.5 false triggers per listening hour after at least 20 listening hours**, where a trigger is false if the prompt is cancelled or the transcript is empty.
- Note: the upstream validation set (about 11 hours, shipped with openWakeWord) is not held-out evidence: its negatives overlap the training sources. It is reported, never a gate.
- Recall targets: at least 90% on a synthetic held-out positive set (unseen voices and augmentation); with the optional owner's 10 clips (if he records them), reported as a real-voice number with the noise suppressor and echo canceller both on and off.

## 3. Phase 1: OpenWakeWordDetector, remove ALL Porcupine, ship "hey jarvis"

Goal: Picovoice is gone in the first build; the pretrained "hey jarvis" model (same 16x96 classifier interface) proves the engine.

Files:
- New: `voice/OpenWakeWordDetector.kt`, `voice/AudioChunker.kt` (pure Kotlin), `phone/THIRD_PARTY.md`, Gradle fetch task with pinned URLs and sha256 for NC or unconfirmed-licence models (point 4), `assets/wakeword/` for any model whose licence permits committing, `hey_jarvis.meta.json` (phrase, version, sha256, thresholds, feature-model revision, input shape, licence).
- Removed: `WakeWordDetector.kt` (Porcupine), `res/raw/r_two_t_four.ppn`, `ai.picovoice` lines in `libs.versions.toml` and `build.gradle.kts`, Picovoice branch of `WakeWordErrors.kt` (keep a plain "wake word model could not load, push to talk still works" text) and its test, the key field in `SettingsScreen`, `porcupineAccessKey` in `VoiceSettings` and the store (the old preference is ignored, then cleared), `wakeWordConfigured` no longer needs a key.
- Changed: `WakeDetector` gains `reset()`; `VoiceService.open()` builds the new detector; Settings: wake-word toggle, Sensitivity (Low/Medium/High mapped to thresholds from the model's meta, never hard-coded), label "Wake word: hey jarvis" taken from the meta phrase; `versionName` and `versionCode` both bumped (0.3.4).
- Docs: `ai/VOICE_CONTROL_PLAN.md` section 1.3 and the Picovoice mentions, `DEVLOG-utubot.md`, `phone/THIRD_PARTY.md`.

Behaviour:
- Frames: `FrameCapture` stays at 512 samples; `AudioChunker` builds 1280-sample chunks with 480 samples left context. Inference runs synchronously in `onFrame` (cheap); the loop counts overruns (a chunk taking longer than 80 ms) and exposes the counter; chunks are never dropped.
- Decision: score at least threshold in 2 of the last 3 chunks (patience), refractory 2 s, then `beginPrompt()` as today.
- Reset on every entry to Listening, including after a cancelled recording (`VoiceLoop` calls `wake.reset()` in `rest()` when going to Listening); scores are suppressed until the buffers refill (first 5 predictions zero). After `playbackEnded` the loop waits 300 to 500 ms (constant from the settings file) before listening, so the tail of the app's own speech is not scored.
- In-app counters: listening hours and triggers per day, false-trigger count (prompt cancelled or empty transcript). Counts go to the server through the existing device report (counters only, no audio). A debug build also keeps a 3-second clip per trigger on the phone, pulled with `adb pull`.

Checkpoints and tests:
- **1.0 Read and pin.** Read upstream `openwakeword` (`utils.py`, model code) and the feature-model licences; confirm the pipeline details of decision 1 and the licence decision of point 4; record revisions and sha256 in the README. Gate: no unknown licence in anything committed.
- **1.1 Parity fixture.** A checked-in 2 s synthetic wav; the expected scores come from the **upstream Python package** (`openwakeword.Model` on the same pretrained model), stored as JSON; the Kotlin pipeline matches to 1e-3 (JVM test with onnxruntime, models fetched by the same pinned task). Also tests: chunker boundaries (512 into 1280 plus 480 context), patience and debounce, reset and first-5-zero, no trigger while Speaking, no trigger within the hold-off, `VoiceLoopTest` for reset after a cancelled recording, no Porcupine symbol left (grep test).
- **1.2 First APK.** Build (`cd phone && ./gradlew testDebugUnitTest assembleDebug`, check task names in `docs/development.md`), copy to `/root/code/temp/phone-preview/` (auto-install on the Galaxy XCover7 over wireless adb). Verify: model load and chunk timing in `adb logcat -s UtubotVoice`; "hey jarvis" triggers 10 of 10 at 1 m; push-to-talk still works; the answer's own speech never self-triggers (the app says the phrase); listening resumes after playback.
- **1.3 NS/AEC test.** Recall (10 phrase repeats, a TV-on and a TV-off pass) with the noise suppressor and echo canceller on and with both off (a debug flag in `FrameCapture`); keep whichever is better, record both numbers in the plan's DEVLOG entry.
- **1.4 Battery.** Primary gate: CPU time of the `voice-capture` thread (`/proc/<pid>/task/*/stat`) at most 5% of one core. Secondary: `dumpsys batterystats` battery charge counter delta over 2 to 3 hours per variant, screen off, alternating order (baseline with no detector, detector, baseline, detector) so drift cancels. Porcupine cannot be a baseline (keys disabled). If missed: int8 models, larger stride; then fallback (section 8).
- **1.5 In-home counting** begins; the in-home gate is judged after at least 20 listening hours.

## 4. Phase 2: the training tool (tools/wakeword/)

One repeatable command: **`tools/wakeword/train "<phrase>"`**. It generates phrase variants and adversarial negatives, trains, evaluates against the gate, exports ONNX plus `meta.json`, and **exits non-zero on a gate miss**. Everything else is internal steps of this command.

Files: `tools/wakeword/{README.md,pyproject.toml,train,recipe.yaml,variants.py,generate.py,augment.py,fit.py,evaluate.py,export.py,tests/}`; `recipe.yaml` holds every number (no magic numbers in code). Own scripts, not upstream `train.py`: upstream does not run as is on the Mac Studio (CUDA-only device choice, old `generate_samples` layout, old tensorflow pin). We reuse upstream's feature models and its idea of a small DNN classifier on frozen embeddings, with the 16x96 interface so phase 1's detector loads any output unchanged. Scratch and cache are named under the Mac Studio's `~/wakeword/` (persistent dataset cache: feature sets, impulse responses, TV corpus features, per-voice TTS cache); never in git.

Data recipe:
- **Variants:** from the phrase, a script proposes spellings and spoken forms (letters, digits, "R2T4" -> "R two T four", "are two tee four"), the owner or the agent confirms them by listening to 20 clips each; weak variants are dropped.
- **Positives:** piper-sample-generator over all speakers of the multi-speaker voice, speed 0.8 to 1.2, noise variation, about 30,000 clips.
- **Adversarial negatives:** automatically from the phrase: phonetic neighbours, sub-phrases, word swaps and common words that sound alike (generated by a word list plus a phoneme-distance script; for "R2T4": "R2D2", "tea four", "are two", "our tutor"...), TTS-generated.
- **TV corpus from the server's own media (the main negative source and the held-out set):** the media archive (`ai-backend/src/utubot/media_archive.py`) and the film cache (`ai-backend/src/utubot/watch/film.py`): decode audio, convert to 16 kHz mono, split **by video id** (no id in both sets), then add room impulse responses, TV loudness and a phone-mic band limit. At least **50 hours are held out** and never used in training; the rest are negatives. Corpus stays on the owner's servers (private, never in git, never leaves the home network); the tool reads it from the cache path in `recipe.yaml`.
- **General negatives:** the ACAV100M 2,000-hour features (NC-trained models, licence rule in point 4), LibriSpeech/Common Voice speech and MUSAN music/noise (licences read in 1.0).
- **Augmentation:** RIRs (MIT IR survey), noise at 0 to 20 dB SNR, gain, phone-mic band limit.
- **Public cross-check:** DiPCo (multi-speaker dinner-party speech, CC BY, far-field) scored once at the end as an independent set; reported, not the gate.
- **Training:** small DNN (a few sizes), weights on false positives, fixed seeds; model chosen by false rate at fixed recall on a validation split of the training negatives, then scored once on the held-out set.

Gate (exit code): synthetic held-out recall at least 90%; **at most 10 triggers in the 50 hours of held-out TV corpus** at the exported threshold, streamed through the real chunked pipeline with the app's patience and debounce (same code as Android, ported and tested against it). Output: `out/<slug>/{model.onnx,meta.json,report.md,threshold_curve.csv}`; `meta.json` has phrase, version, sha256, thresholds for the three sensitivity levels, feature-model revision, input shape, recipe hash, data sources and `licence`.

Checkpoints:
- **2.0 Probe on the Mac Studio** (10 minutes): `uv` venv with torch, piper-tts 1.3.0, piper-sample-generator 3.2.0; 20 clips timed; recorded in README; projected full-run time (acceptable up to about 4 hours; else XTX after cleanup).
- **2.1 Smoke run on p100** (light, under 5 minutes, only when no Android build runs): 200 positives, tiny negative set, 500 steps; the whole chain exports a model that the phase 1 Kotlin test loads (shapes check).
- **2.2 Full run** for "R2T4" on the Mac Studio (one logged background job, checkpoint every 5k steps, resumable). Gate: exit 0.
- **2.3 Second word** ("computer" or another) from the same command with no code change, to prove repeatability; both outputs' reports linked in the PR.
- **2.4 README "retrain for a new word":** command, expected duration, cache location, where to read the report, how to publish it to the server (phase 3).
Tests: pytest (recipe parsing, variant generation, adversarial list, id-split leakage check, augmentation determinism, false-trigger counter equals the Kotlin state machine on shared score fixtures, exit code on a forced gate miss).

## 5. Phase 3: server-served model

- **Server** (`ai-backend/`, documented in `ai/CONTRACT.md` with the code): `GET /v1/wakeword` returns a manifest `{phrase, version, sha256, size, thresholds{low,medium,high}, feature_model_revision, input_shape, licence}` and `GET /v1/wakeword/model` returns the classifier (about 0.4 MB). The owner's models sit in a server data directory; `tools/wakeword/train` ends with `publish` (a copy plus manifest update). Auth as other phone routes. No audio is ever sent to the server.
- **Phone:** checks the manifest on start and daily; downloads, checks size and sha256, loads the model in a throwaway ONNX session, checks input and output shapes against the manifest, then swaps it in atomically at the next entry to Listening. Keeps the last good model; if anything fails it keeps using it, and falls back to the bundled "hey jarvis" if none exists. The feature models stay in the APK (or are fetched once under the point 4 rule). The wake-word label in Settings and on the main screen shows the active phrase.
- Tests: server route tests (manifest, hash, size cap, auth), phone: swap on good model, reject wrong hash, reject wrong shape, keep last good, fall back to bundled, label updates.
- On the phone: publish "R2T4" (phase 2 output); the phone picks it up with no reinstall; unplug the server mid-download to prove the old model keeps working; in-home gate repeated for the new word (20 listening hours).

## 6. Phase 4 (optional, late): the owner's own voice

The owner may say the word 10 times once (a debug-build recording screen saves 16 kHz wavs on the phone; pulled by `adb pull` into a private scratch directory; never uploaded, never committed). Used first for a real-voice recall number (NS/AEC on and off). Fine-tuning on them (augmented 20x, 3 kept out for test) is shipped only if recall rises at an equal or lower false-trigger rate on the held-out corpus.

## 7. Risks

- Short phrases give more false accepts; mitigations: adversarial negatives, patience, held-out 50 h corpus, optional server check.
- Synthetic voices may differ from the owner's voice and phone mic; optional real-voice number, phone-mic augmentation, NS/AEC test.
- The TV corpus is the media the server holds, not the owner's exact living-room acoustics: the in-home counting gate closes that gap.
- Licences: pretrained and ACAV100M-trained models are NC; fetch rule, not committed, personal use only. A change of purpose (public distribution of models) needs the clean-licence recipe first.
- Young, unproven Android wrapper libraries: avoided by own inference.
- Samsung background audio limits: foreground service with microphone type exists; battery optimisation exemption is checked in 1.4.
- Mac Studio busy: XTX after cleanup. No Colab.

## 8. Fallback trigger to sherpa-onnx keyword spotting

Apache-2.0, open vocabulary. Switch if, after one retrain loop with the false-trigger clips added as negatives, any holds: (a) the offline gate stays above 10 triggers in 50 hours; (b) the in-home gate stays above 0.5 per hour after 20 hours; (c) synthetic recall below 90% or real-voice recall below 70% with the TV off; (d) battery gate 1.4 missed after int8; (e) checkpoint 1.0 finds a licence we cannot accept. Fallback: `SherpaKeywordDetector` behind the same `WakeDetector` seam, keywords file from the phrase's token variants, same tests and gates; phases 1 and 3 reuse as they are.

## 9. Open questions

1. Is the Mac Studio free for the one multi-hour training job (XTX after cleanup otherwise)?
2. Which second word proves repeatability in 2.3 (default "computer")?
3. How much audio do the media archive and film cache hold (50 hours held out plus negatives)? Checked in 2.0.
4. May the debug build keep 3-second trigger clips on the phone, or counts only?
5. Exact phone Gradle task and JDK (`docs/development.md`), confirmed in 1.2.
