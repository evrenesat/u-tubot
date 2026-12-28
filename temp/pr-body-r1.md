The two subtitle sync routes of the film's picker (checkpoint a3 of the `subsync-autosync` plan): `POST` and `GET /v1/films/subtitles/{id}/sync`
start a sync of one listed subtitle against the stream and answer the job's state, the verdict and one line for the viewer; the stream's address
travels in the body only, never stored, logged or echoed. Backend only: the TV's "Sync this subtitle" button (already on main) now has the server
routes it calls, and `scripts/try_subsync.py` proves a stored recording against a subtitle file.

Changelog: New: The TV's "Sync this subtitle" now aligns an internet subtitle with the film instead of refusing.

- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      Reason: the TV side is already on main (the "Sync this subtitle" button, the apply and undo) and this change adds the two server routes it
      calls, so the feature works on the TV; the browser extension has no film player and no film subtitle picker, so its side stays "Not
      applicable" — the matrix row `film-subtitle-sync` (unchanged, already there from a4) and the note added in `ai/BROWSER_EXTENSION_PLAN.md`,
      and `ai/CONTRACT.md` ("Clients") says TV only.
- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      Reason: the wire changed — the two routes, their body, the five statuses, the verdicts and every message — and `ai/CONTRACT.md` ("Subtitle
      sync") was rewritten in the same branch as `ai-backend/src/utubot/filmroutes.py`, with `docs/server.md` and the backend DEVLOG entry.
- [x] No test or check contacts YouTube; no host, token or key in the tree.
      Reason: the new tests inject the window listener and fake the films, the ASR and the track probe on a loopback address (`127.0.0.1`);
      `ai-backend/tests/conftest.py` `block_youtube()` fails any real YouTube contact, and `scripts/check_no_secrets.py` passes over every
      changed file (the check run below).
- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      Reason: it ends `check: pass (2 heavy steps skipped)`; the two heavy app steps (the Gradle unit tests and the preview manifest) were
      skipped on this host (no Android SDK) and nothing in the change touches app or phone code. Every light step passed: the backend sync, lint
      and format, the 126 backend test files this change can see, the JS tests, the extension install, lint, tests and build, and the static and
      secrets checks.
