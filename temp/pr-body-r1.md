- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      n/a — Import setup is shared setup plumbing, not an AI feature. The TV app already has Import setup; this change is the extension's side of the plan's `setup-import` row (checkpoint 4 of `ai/BROWSER_EXTENSION_PLAN.md`).
- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      No wire change: the page uses the existing `GET /setup.json` and the existing `setup.fetch` / `setup.apply` messages; no endpoint, request or response field changes, so `ai/CONTRACT.md` stays unchanged.
- [x] No test or check contacts YouTube; no host, token or key in the tree.
      Tests are Node unit tests with stubbed permissions and Selenium e2e against the local mock backend and fixture pages on loopback (127.0.0.2/127.0.0.3) behind the refusing proxy; the YouTube strings are permission match patterns only and no request goes to YouTube. The diff adds no host, token or key, only the generic `utubot.example.com` placeholder.
- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      `check: pass (1 heavy steps skipped)` — run on this branch; the skipped heavy step is app-unit-tests (Android SDK/Gradle) because only extension files changed. `sh extension/scripts/e2e.sh test_setup.py` also passes (6 tests, `e2e: ok`).

## Summary

The extension's options page, first part (Import setup with the permission flows and the YouTube permission notice):

- `src/background/permissions.js`: `originPattern(url)` turns a URL into its host permission match pattern (scheme and lowercased host without the port, with `/*` for every path) and throws the existing `SetupError` for an invalid address.
- `src/pages/options.js` and `options.html`: the page builds its DOM with `textContent` only and talks to the background only through messages. The YouTube section is first; on every open it checks `permissions.contains` for both YouTube origins and shows "u·tubot is not allowed to run on YouTube" with "Allow on YouTube" when missing, whose click requests both origins directly in the handler. Import setup binds a label to its server-address input, resolves the typed address synchronously with `resolveUrl`, requests its origin directly in the click handler before any await, then fetches `/setup.json`. A same-origin setup is applied, shows `Server: <address>` and "Next step: Pair with code". A setup on another origin applies nothing until "Allow access to `<origin>`" is clicked, then removes the typed origin's permission when it differs from the backend's. A refused request stores nothing and shows "Permission was not given"; a public `http` address keeps the existing `SetupError` text without a request. Untrusted clicks are ignored.
- `src/pages/pages.css` (new): plain light/dark `prefers-color-scheme` page styles readable at 100% and 200% zoom, with bound labels, visible focus outlines and wrapping for long addresses.
- Tests: `tests/unit/permissions.test.js` (12 cases: pattern, helpers, bound label, YouTube check on every open, synchronous requests in click handlers, untrusted clicks, refused Import and Allow access, same-origin and differing-origin flows, private/public `http`, failed fetch, stylesheet rules); `tests/e2e/test_setup.py` (import, differing origin and permission removal, YouTube notice on every open, public `http` refusal, half-width layout, request after await refused by Firefox); `tests/e2e/test_shots.py` adds the `options-import` scene and `docs/screenshots/extension/r1/options-import-light.png`.
- Docs: `extension/DEVLOG.md`.
