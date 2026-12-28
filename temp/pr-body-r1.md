Every listed subtitle of a film's picker is scored against the words the server already heard of that release (checkpoint b1 of the
`subsync-autosync` plan): `GET /v1/films/subtitles/fit` reads the release's stored evidence, reads no film byte and runs no speech engine,
matches the heard windows against each listed subtitle's cues, fits them, stores every verdict in `film_subtitle_sync` exactly as the sync of
that file would store it (so a later `POST .../sync` of the same file answers at once), and answers `{"evidence": ..., "best": ...,
"subtitles": [...]}` with the one subtitle worth starting. Backend only: no client calls the route yet — the TV's picker keeps using
`POST /v1/films/subtitles/{id}/sync` — and the wire is in `ai/CONTRACT.md` ("Subtitle sync").

Changelog: none

- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      Reason: the feature is the film subtitle sync, which the browser extension cannot have — it has no film player and no film subtitle
      picker — and `ai/CONTRACT.md` ("Clients") says so on the new route's own line, as it does for the two sync routes; the matrix row
      `film-subtitle-sync` is already there and unchanged, and the note under `ai/BROWSER_EXTENSION_PLAN.md` ("Parity notes for backend-only
      cut changes") now says the same for this checkpoint. No `extension/` file changed.
- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      Reason: the wire changed — the new route, its query, its two bodies, `best` and the statuses — and `ai/CONTRACT.md` ("Subtitle sync":
      "Scoring every listed subtitle at once", and the endpoint list) changed in the same branch as `ai-backend/src/utubot/filmroutes.py` and
      `ai-backend/src/utubot/subsync_service.py`, with `docs/server.md` and the backend DEVLOG entry.
- [x] No test or check contacts YouTube; no host, token or key in the tree.
      Reason: `ai-backend/tests/test_subsync_fit_all.py` injects a picker stand-in, writes the evidence straight into the database and passes a
      listener that fails the test when it is called, and the route tests drive the app in process through `httpx.ASGITransport` (no socket, no
      real service); `ai-backend/tests/conftest.py` `block_youtube()` turns any real YouTube contact into a failure, and the `no-secrets` step
      of the check run below passes over the tree.
- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      Reason: it ends `check: pass (2 heavy steps skipped)`; the two heavy app steps (the Gradle unit tests and the preview manifest) need the
      Android SDK and Gradle and were skipped on this host, and nothing in the change touches app or phone code. Every step that ran passed:
      the backend sync, lint and format, the backend tests (130 of the 239 test files can see this change), the JS tests, the extension
      install, lint, tests and build, and the static and secrets checks.
