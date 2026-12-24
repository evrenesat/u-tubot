- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      n/a — not an AI feature: this is the extension's content-layer site knowledge for watch pages (video id and facts, in-page navigation, panel anchor, diagnostics); the TV app already owns its own player page and no AI feature behaviour or wire changes.

- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      Not changed and not needed: no wire change. `site.js` reads the watch page's existing `VideoMeta` facts (title, channel, duration_s, is_live); `diagnostics.report` is the extension's internal content-to-background message, not a backend endpoint.

- [x] No test or check contacts YouTube; no host, token or key in the tree.
      Unit tests run on a fake DOM and clock (`site.test.js`); the Selenium cases drive the local watch fixture served on loopback (`test_site.py`, `fixture_server.py`). No test contacts YouTube and the diff adds no host, token or key (the `www.youtube.com`/`m.youtube.com` strings are site-kind constants).

- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      `check: pass (1 heavy steps skipped)` — extension install, lint, tests (215), builds and web-ext lint pass; the skipped heavy step is app-unit-tests (needs the Android SDK), and the change touches only extension files so no heavy step is needed.

## Summary

The extension's site layer for the watch page:

- New `extension/src/content/site.js`: recognises `www` and `m` sites, parses watch/shorts/live video ids, watches navigation through `yt-navigate-start`/`yt-navigate-finish`, the Navigation API, `popstate` and a 500 ms poll, reads the playing video's facts (`video_id`, `title`, `channel`, `duration_s`, `is_live`) without taking a hover preview, picks `#secondary-inner`/`#below` or a 5 s fixed fallback box for the panel anchor, reports privacy-safe diagnostics, and tears down timers/listeners when the extension context is orphaned.
- `main.js` mounts the host on watch pages, unmounts elsewhere and collapses the bar on a video change; `host.js` takes an anchor resolver, exposes `collapse()` and checks the runtime id before restoring or observing.
- Watch fixture gains MediaSource durations and in-page navigation, and the unit/e2e suites cover the layer; the four tracked watch screenshots are regenerated.
