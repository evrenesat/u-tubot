# Third-party components of the phone app

## Wake word: openWakeWord (pinned, fetched at build time)

- Project: <https://github.com/dscripka/openWakeWord> (Apache-2.0 code). Pinned release: `v0.5.1`, commit
  `1eec2158c5c54150ac5f4c15065adacb1003b1e7`. The pipeline (chunking, `x/10 + 2`, 76-frame embedding windows, classifier
  window from the model's input shape, first five predictions zeroed, patience and debounce) was read from the upstream
  Python package 0.6.0 (`openwakeword/utils.py`, `model.py`); `OpenWakeWordDetector.kt` is our own code and copies none of it.
- The models below are **never committed**. `./gradlew fetchWakewordModels` (run by every build and every unit test)
  downloads them by the pinned URL, checks the sha256 and puts them into the app's generated assets. The pins are in
  `phone/wakeword/models.lock.json`; the cache is `wakeword-cache` in the Gradle user home, outside the repository (`-PwakewordCache=DIR` overrides it; CI caches that folder keyed on the lock file).

| File | Licence | Pinned URL (release `v0.5.1`) | sha256 |
|---|---|---|---|
| `hey_jarvis_v0.1.onnx` | CC BY-NC-SA 4.0 (upstream README, "License": all included pre-trained models) | `https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/hey_jarvis_v0.1.onnx` | `94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb` |
| `melspectrogram.onnx` | not confirmed (release asset; the README names no separate licence) | `.../v0.5.1/melspectrogram.onnx` | `ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f` |
| `embedding_model.onnx` | not confirmed (re-implementation of Google's speech_embedding, Apache-2.0 on TFHub; the converted file has no licence statement of its own) | `.../v0.5.1/embedding_model.onnx` | `70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f` |

Personal, non-commercial use only (CC BY-NC-SA 4.0 for the wake word model). The repository does not redistribute these files;
a public release of the APK would, so it needs the clean-licence recipe first (`ai/WAKEWORD_PLAN.md`, decision 4).
`phone/app/src/main/assets/wakeword/hey_jarvis.meta.json` (ours) carries phrase, version, licence, input shape and thresholds.

## Runtime

- ONNX Runtime 1.32.0 (MIT): `com.microsoft.onnxruntime:onnxruntime-android` in the app (arm64-v8a only) and
  `com.microsoft.onnxruntime:onnxruntime` (the JVM build) for unit tests.

## Test fixture (`phone/app/src/test/resources/wakeword/`)

- Clips of synthetic speech made with Piper (`piper-tts`, GPL, used as a build-time tool only; nothing of it ships) and the voice
  `en_US-ljspeech-medium` (LJ Speech data, public domain), plus seeded noise. `expected_scores.json` holds the upstream package's
  scores for them. Regenerate: `uv run phone/scripts/wakeword_parity_fixture.py MODELS_DIR VOICE_ONNX OUT_DIR`.

## Test tooling

- Compose Preview Screenshot Testing (`com.android.compose.screenshot:screenshot-test-gradle-plugin` 0.0.1-alpha16 and `com.android.tools.screenshot:screenshot-validation-api` 0.0.1-alpha16, Apache-2.0): a test-only dependency; it renders the previews in `phone/app/src/screenshotTest/` to PNGs on the JVM with layoutlib.
