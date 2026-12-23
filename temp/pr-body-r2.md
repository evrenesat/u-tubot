- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`. (Not an AI feature: tick and write "n/a".)
      n/a — release tooling is not an AI feature; it packages the extension for distribution.

- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      ai/CONTRACT.md was not changed; this change does not touch the wire contract.

- [x] No test or check contacts YouTube; no host, token or key in the tree.
      All tests use mocks and fixtures; the release script reads signing keys from environment variables only (AMO_JWT_ISSUER, AMO_JWT_SECRET) and the update URL from UTUBOT_EXT_UPDATE_URL. No hardcoded hosts, tokens or keys.

- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      check: pass — all 10 steps passed including backend tests, extension lint, extension tests, and extension build. Heavy steps (Android SDK) were not needed for this change.

## Summary

Release tooling for the browser extension: the update address comes from the environment (UTUBOT_EXT_UPDATE_URL), a release script with --dry-run support, and comprehensive tests.

**Changes:**
- `build.mjs`: firefox-unlisted takes gecko.update_url from UTUBOT_EXT_UPDATE_URL (https only); no raw.githubusercontent.com constant; without the variable, no update_url and one warning line.
- `scripts/release.mjs` (new): reads extension/version, refuses without the update address, builds firefox-unlisted, runs web-ext lint (0 errors), signs with AMO_JWT_ISSUER/AMO_JWT_SECRET from environment only, writes u-tubot-<version>.xpi, SHA256SUMS and updates.json. --publish-dir copies package first and updates.json last through temporary names, keeping newest five packages. --dry-run uses unsigned zip and sends nothing. Missing keys without --dry-run: exit 2 with one line message.
- `.gitignore`: keeps release/ out.
- `package.json`: gains release and release:dry-run commands.
- `docs/development.md`: documents both commands.
- Tests: 13 new cases in tests/unit/release.test.js, manifest/icons tests pin the environment paths.

**Assumption:** The 15-minute approval timeout is passed to web-ext's approvalTimeout parameter (its default is the same).  
**Assumption:** check.sh and CI build firefox-unlisted without UTUBOT_EXT_UPDATE_URL — a warning line there is expected.
