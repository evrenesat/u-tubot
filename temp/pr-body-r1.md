Voice search on the TV opens the recorder on the voice-recognition source and, when that one cannot open, on the default and the
plain mic (`AudioCapture.ChainSource`), so a TV whose speech source is stuck, held or missing still records. Every source that
fails to open, a source used after failures and a read error are one `mic.source`/`mic.read` line of the player log, so a report
names the reason without a live logcat capture. All sources failing still reports `ERROR_NO_MIC`, a healthy TV adds no line, and
no speech engine is started.

This round fixes what the first review found: a record a failed open built is now released in a `finally` of `RecordSource.open`,
so a source whose `startRecording()` threw does not hold the microphone for the next one; the logged reason leads with the
exception message; a read error on the first chunk is one `mic.read` line, not two; `getState()` is read once.

Changelog: Fixed: Voice search tries the TV's other microphone sources before saying there is no microphone, and the log says why.

- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      Reason: n/a - the TV's own microphone path: the extension has no microphone UI (`ai/CONTRACT.md`, "Clients": describe-by-voice
      recording is TV only), so there is no extension side to add and no parity row to change.
- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      Reason: no wire change: the recorder, its source chain and the player-log lines are all inside the app, and no request,
      field or setup key changes.
- [x] No test or check contacts YouTube; no host, token or key in the tree.
      Reason: the new tests drive `AudioCapture` with fakes and with a Robolectric shadow of `AudioRecord` (no device, no audio,
      no network); `scripts/check_no_secrets.py` passes over the changed files.
- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      Reason: it ends `check: pass` with every step, the heavy ones included (the Android SDK and the pinned sibling checkouts are
      on this host, so `--heavy` ran the Gradle unit tests and the app compile).