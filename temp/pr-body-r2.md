- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      AI feature (the summary view): the TV app has it (`UtubotSummaryOverlay`); this change builds the extension's side, and row `summary-view` is in `ai/BROWSER_EXTENSION_PLAN.md` (section 3). The words and buttons stay the TV's (`statetext.js`, `State.action()`), which the review fixes keep.
- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      No wire change: the view draws the state objects `panelmodel.js` already publishes, and the review fixes add no endpoint, request or response field, so `ai/CONTRACT.md` stays.
- [x] No test or check contacts YouTube; no host, token or key in the tree.
      Tests are DOM-only (`view.test.js`) and the Selenium scenes run on the local watch fixture behind the refusing proxy; no test contacts YouTube, and no host, token or key appears in the diff.
- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      Ends with `check: pass (1 heavy steps skipped)`; the skipped heavy step is app-unit-tests (Android SDK) — the change touches only extension files, so nothing needs it.

## Summary

The extension's Summary view: `src/content/ui/view.js` draws the whole panel body (short and long summary, prompt list, every state) from plain data with no state, no request and no page knowledge; the words and buttons follow the TV's (`statetext.js`, `State.action()`); `host.js` exposes the body element; `main.js` adds the test-only DOM hook; `styles.css` the view's classes.

Review fixes (round 2):

- the state line and the action row speak for the block that has something to say (`speakingState`: a working block first, the long one then the short one, else a block that offers an action, else the long one then the short one), so a working short summary is never invisible behind a long one that is not working — the panel's first paint and a pending short summary that could be neither seen nor asked again;
- `bad_request`, the code the background gives a refused message, is worded ("the request was refused") instead of falling through to "Failed: bad_request";
- the session-kept prompt button carries an `aria-label` ("<label> kept") so the marker no longer runs into the name;
- the clipboard fallback attaches a catch, so a write the browser refuses stays inside the content script;
- `.gitignore` ignores `docs/screenshots/extension/r1/`, so a `--shots` run no longer leaves the seventeen regenerated PNGs untracked.

Tests: 18 unit cases in `view.test.js` (the four new ones cover the review's two block mixes, a failed short block's Retry, the `bad_request` wording, the kept button's label and the clipboard catch); `npm test` 186 pass, `npm run lint` clean, `sh extension/scripts/e2e.sh test_view.py` passes (7 tests), `sh scripts/check.sh --base origin/main` passes with the Android heavy step skipped. No test contacted YouTube or any other service.