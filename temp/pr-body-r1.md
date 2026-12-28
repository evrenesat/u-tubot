The subtitle sync job (`subsync_service.py`, checkpoint a2 of the `subsync-autosync` plan): the server listens to sampled
windows of a film through the guarded proxy, transcribes them, stores what was said and the per-subtitle verdict in two
shared tables, and answers every failure with one line. Backend only: no route and no client piece yet (a3, a4).

Changelog: none

- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      Reason: backend-only checkpoint of the subtitle auto-sync feature: no route and no client code, so neither client has
      anything to show yet; the extension's side is the note added in `ai/BROWSER_EXTENSION_PLAN.md` ("Parity notes for
      backend-only cut changes"), and the TV and extension pieces land with the route in the plan's a3/a4.
- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      Reason: no wire change in this checkpoint: it adds an internal service and two additive shared tables, and no route is
      added or changed, so `ai/CONTRACT.md` stays as it is.
- [x] No test or check contacts YouTube; no host, token or key in the tree.
      Reason: the new tests inject the window listener and fake the films and ASR stands on a loopback address
      (`127.0.0.1`); `tests/conftest.py` `block_youtube()` fails any real YouTube contact, and
      `scripts/check_no_secrets.py` passes over every changed file.
- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      Reason: it ends `check: pass` with the six light steps (backend sync, lint, format, the full backend
      test suite, the JS tests and the secrets check); the two heavy app steps were skipped on this host
      (no Android SDK) and nothing in the change touches app or phone code.
