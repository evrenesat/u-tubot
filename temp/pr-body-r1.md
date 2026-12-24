- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`. (Not an AI feature: tick and write "n/a".)
      n/a — update delivery is not an AI feature; `ai/CONTRACT.md` ("Clients") lists `GET /ext/updates.json` as extension only, because Firefox updates extensions itself (the TV uses `/app/update.json`).

- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      yes — commit 6c8e4d4d5 adds the `GET /ext/updates.json` and `GET /ext/{filename}` routes and updates `ai/CONTRACT.md` in the same change ("Extension updates" section and the "Clients" exception).

- [x] No test or check contacts YouTube; no host, token or key in the tree.
      The tests drive the app in process (httpx ASGITransport, `tmp_path` fixtures) with the placeholder host `utubot.example.com`; conftest's `block_youtube()` fails any real YouTube contact; the `/ext` routes serve files from `app_dir` and carry no token. Verified: `uv run pytest -q tests/test_ext_updates.py` → 6 passed, `ruff check` clean.

- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      check: pass — run on this branch; only process files under `temp/` changed, so the heavy step app-unit-tests (Android SDK/Gradle) was skipped; android-static passed.

## Summary

Backend serving of the extension's update file and signed package: `GET /ext/updates.json` (the Firefox update manifest, `Cache-Control: no-cache`, 404 "no update published" when absent) and `GET /ext/<filename>` (the signed `u-tubot-<version>.xpi`, only names matching `^u-tubot-[0-9]+\.[0-9]+\.[0-9]+\.xpi$`), reading from `<app_dir>/ext/`; documented in `ai/CONTRACT.md` ("Extension updates") and `docs/server.md`.

The change itself is already on the default branch (merged as #801, commit 6c8e4d4d5); this branch carries only the process files of the fix rounds.