- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      n/a — the microphone release is phone-page behaviour; the browser extension has no phone app or microphone (`ai/CONTRACT.md`, "Microphone release": "Clients: the browser extension has no phone app or microphone (`n/a`)").

- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      yes — the "Microphone release" section now describes the release hook (the page has no form, so no `submit` event is waited for), the `held` check in the resume timer and the re-take on a visible page, changed together with `bridge.js` and `main.js`.

- [x] No test or check contacts YouTube; no host, token or key in the tree.
      The change is phone-page JavaScript and its unit tests (`node --test tests/js/*.mjs`, 217 pass); no test or check contacts YouTube or any service, and no host, token or key is added.

- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      check: pass — run on this branch; the heavy step app-unit-tests (Android SDK/Gradle) was skipped: no app or phone (Android) code changed, only backend-served phone-page JS, its tests and docs.

## Summary

Fix round 1 for the microphone release (review r0 of commit `3b6afaf33`, PR #818):

- **Blocker — the `submit` listener never fired.** The phone page has no `<form>`, and a DOM `submit` does not bubble, so a typed question never released the held mic pause. `trackTextFocus` (`ai-backend/src/utubot/web/ui/js/phone/bridge.js`) now returns `{ stop, release }`, and `main.js` calls `release()` from `ask()` — the one place every question the page sends goes through (ask bar Send/Enter, chips, follow-up). The dead `submit` listener is gone.
- **The resume timer now checks `held`** before resuming, so a late timer after a hide-release (or a blur without a preceding focus) sends no second resume — the contract's "a resume is sent only while a pause is held, never twice" is enforced in code.
- **Returning to a visible page re-takes the pause** while a text field still has focus, so a hide-release no longer leaves a focused field uncovered; a sent question keeps the microphone back until the field loses focus, so the wake word does not die again after a background cycle.
- Tests: `ai-backend/tests/js/phone-mic.test.mjs` — the send releases at once, no resume without a pause, the timer and the return path; the new behaviour tests fail on the pre-fix bridge (verified by running them against it). `node --test tests/js/*.mjs`: 217 pass.
- Docs: `ai/CONTRACT.md` ("Microphone release"), `ai-backend/DEVLOG.md`, `DEVLOG-utubot.md`. The Android half (leaving the app clears the pause) stays UTB-995-2.
