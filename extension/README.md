# u·tubot browser extension

Firefox first (desktop and Android), Chromium browsers on desktop after it. It talks to the user's own u·tubot server over the
same contract as the TV app. The plan, parity matrix and checkpoints are in `ai/BROWSER_EXTENSION_PLAN.md`.

## What release 1 does

On-demand summaries on desktop Firefox (`www.youtube.com` and `m.youtube.com`), against your own server:

- **Import setup** and **Pair with code** on the settings page, with the connection test after pairing and *Advanced*
  (server address, token) below it.
- On a video page: a collapsed **u·tubot** bar; **Summarize** draws the short summary and the long Summary with the prompt
  list; a summary the session already holds shows by itself when the page opens; the video's own states (no captions,
  transcribing, delayed, failed, slow) and every way the connection can fail each say their plain line.
- The toolbar button opens the same summary for the tab you are on, in a popup.

Release 1 is built by `plans/extension-r1.md` (steps s01 to s08); the releases after it are roadmapped in
`plans/extension-later.md`. The plain release note is `docs/extension-release-notes.md`. It does not do yet: marks and
hiding on cards, the AI answer, HQ captions, director's cuts, the phone, the other browsers.

## The scripts

- `scripts/check.sh` — the one check command: dependencies, lint, unit tests, the release builds and `web-ext lint`;
  ends with `check: ok`.
- `scripts/e2e.sh [pytest arguments...]` — the one end-to-end command: the `firefox-test` build and the pytest suite in
  the pinned Firefox against the mock backend on loopback, behind the refusing proxy; ends with `e2e: ok`.
  `--shots test_shots.py` writes the pictures of `docs/screenshots/extension/r1/` (their table is in that directory's
  `README.md`).

## The release script

`scripts/release.mjs` builds the signed unlisted Firefox package: it reads `version`, needs `UTUBOT_EXT_UPDATE_URL` (the
update address, from the environment only), builds `firefox-unlisted`, lints it, signs it with the Mozilla keys from
`AMO_JWT_ISSUER` and `AMO_JWT_SECRET` (environment only), and writes `u-tubot-<version>.xpi`, `SHA256SUMS` and
`updates.json` into `--out` (default `release/`). `--dry-run` builds and lints without signing and sends nothing;
`--publish-dir DIR` copies the package and, last, `updates.json` into the server's directory. A higher `version` on
`main` is built, signed and published on the server by itself by `scripts/ext-release/` (docs/development.md,
"Extension release"); no GitHub Release and no add-on store listing are made.

Development: `AGENTS.md`. Build and test: `docs/development.md`. Install: `docs/install.md`. Privacy: `docs/privacy.md`.