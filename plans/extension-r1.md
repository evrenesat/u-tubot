# u·tubot in Firefox: the rest of release 1, a new version after every step you can see

Written 24 Dec 2026 against `main` at `731b882a` (extension 0.0.10, merged as PR 842). It replaces plan run 13 from step e09 on.
The old plan is `/root/code/temp/ext-r1-20261223/plan.md`; the roadmap after release 1 stays in `later.md` beside it.

---

# Part 1: owner plan

## What you get, step by step (every step ends in a package you can install)

| After step | Version | You can |
|---|---|---|
| s01 | 0.0.11 | Open a YouTube video you summarized before and see its summary at once, with nothing sent. A summary made in another tab shows when you come back to the tab. |
| s02 | 0.0.12 | Click the toolbar button and get the same summary for the tab you are on, in a popup. Made in the popup, it shows on the page, and the other way round. |
| s03 | 0.0.13 | Read a plain line, with one button, for every way the connection can fail (no setup, not paired, refused, slow, error, limit, permission removed). |
| s04 | 0.0.14 | Same for the video itself: no captions (with Transcribe and its progress), YouTube delay with a countdown, failed, slow. The page tests prove each one. |
| s05 | 0.0.15 | Settings page with Advanced (change server, clear token), About, and a connection test after pairing. |
| s06 | none | Docs: how to install, what leaves the browser, what the extension does. |
| s07 | 0.1.1 | The first full release, signed by Mozilla, installed by you, with the proof that updates arrive by themselves (0.1.2). |
| s08 | none | The release note. |

After step 1 you can already use something new. 0.0.10 is what you have now.

## Decisions made for you, and why

| Decision | Why |
|---|---|
| Steps are cut by what you notice, not by layer. | You asked twice why it was not ready. |
| A step is done when its package builds. The coordinator signs and publishes it. | Signing needs the vault; no worker has the keys. |
| No second controller or view. Every step builds on `controller.js`, `view.js` and `panelmodel.js` that are on main. | They are tested and in your hands since 0.0.10. A second copy would conflict and double the bugs. |
| The popup uses the same controller and view as the page panel. | One behaviour in two places; your words of 23 Dec. |
| The first full release is 0.1.1, the update proof 0.1.2. | Mozilla already holds 0.1.0 (burned by mistake). A version number is signed once. |
| The failure lines are the plain lines of the old plan, section 4 (they are in this plan too). | They were written for you and checked; the walk proves each one. |
| Every step is heavy, none deep. | Your rule of 24 Dec: the big model only on evidence. |

## What you do

Nothing before step 1. After each package: the coordinator signs, publishes, sends you the install link. You install it.

## Out of scope

Director's cut (release 2), phone (releases 3 and 4), marks and hiding on cards, the AI answer, HQ captions, Chrome and Edge, the
add-on store listing.

---

# Part 2: agent plan

## 1. Library survey

No new library. Everything needed is on main: `shared/panelmodel.js` (state machine, cache-first start, countdown, polls),
`content/controller.js` (per video: short and long model, kept prompt, retry, transcribe), `content/ui/view.js` (draws every
state), `shared/statetext.js` (TV wording), `background/router.js` (messages, caches), `scripts/release.mjs` (package), the e2e
suite with the mock backend `scripts/emulator_mock_backend.py`. Firefox's own `browserAction` popup is the toolbar popup.

## 2. What is on main now (read before every step)

- `extension/src/content/controller.js`: `createController({send, meta, draw, openSettings, reload, timer})` returns
  `{show, summarize, dispose, handlers, hint, getVideoId, getViewState}`. Opening a page asks nothing and draws the hint.
  **Do not write a second controller or view.** Add to these files.
- `extension/src/shared/panelmodel.js`: `start()` reads `summary.cached` first, asks the backend only when nothing is cached.
- Kept prompt: messages `prompt.kept.read` and `prompt.kept.write`, `storage.local` key `utubot.keptPrompt`.
- Failed video reasons are told in plain words (`utubot_reason_*` in `_locales/en/messages.json`, `view.js` `failedWords`).
- The toolbar button opens the settings page (`background/main.js` `onActionClicked`); `pages/popup.js` is a stub. An orphaned content script unmounts the panel; nothing draws `utubot_error_reloaded`.
- `pages/options.js`: Import setup, YouTube notice, Pair with code, Test connection. No Advanced, no About.
- e2e files on main: `test_summary.py` (11 cases), `test_setup.py`, `test_site.py`, `test_host.py`, `test_view.py`, `test_shots.py`.
- `docs/install.md` and `docs/privacy.md` have no extension section. `extension/version` is `0.0.10` (no trailing newline).

## 3. Shared facts every checkpoint must respect

- Read `extension/AGENTS.md` and the root `AGENTS.md` first. Network only in the background; DOM with `textContent` only; the
  server address, token and user name never enter a page-visible node. No host, token or key in the tree.
- Tests never contact YouTube or any real service. Commands: `sh extension/scripts/check.sh` and
  `sh extension/scripts/e2e.sh <pytest arguments>`. No polling and no series against YouTube from p100 (docs/development.md).
- A worker never signs and never runs `release.mjs` without `--dry-run`. The version number of the step is set in
  `extension/version` (no trailing newline) in the step's own pull request; `extension/tests/unit/release.test.js` reads it.
- Pull request body: the template's boxes, exactly one `Changelog:` line, before and after screenshots for a visible change
  (`docs/screenshots/extension/r1/`, light and dark, on the live-like fixture). No AI attribution anywhere.
- Each checkpoint ends with a self-review in a fresh context with the `checkpoint-review` skill, then hands over.
- Each checkpoint updates `extension/DEVLOG.md`. One checkpoint adds at most 400 lines; if it would, the worker stops and
  reports the split it proposes. Phones and TVs are not touched.
- Wording: a message the server wrote is shown as written; where the TV has a string, use it; the lines of section 4 are binding.

## 4. Failure lines (the walk of s03 and s04; the wording is binding)

| # | Situation | Line shown | Way out | Must not happen |
|---|---|---|---|---|
| 1 | No setup imported | Import your server's setup first | Open settings | any backend request |
| 2 | Not paired | Pair with your server first | Open settings | any backend request |
| 3 | Token refused (401, 403) | Your server refused this browser. Pair again. | Open settings | automatic retry |
| 4 | Server down | can't connect to the server | Retry | a retry loop |
| 5 | Server slow, request times out | the server did not answer in time | Retry | a spinner without end |
| 6 | Server error | the server answered HTTP 500 | Retry | automatic retry |
| 7 | Rate limit (429) | The server is limiting requests. Retrying in N s | waits, asks once, then Retry | a request before the wait ends; a second automatic try |
| 8 | Permission for the server removed in Firefox | Allow access to your server in the settings | Open settings | a silent failure |
| 9 | No captions | the server's message | Transcribe in background (when allowed) | a made-up summary |
| 10 | Transcript delayed by YouTube | the server's error, Retrying in N s | waits, asks once | a request before `retry_after_s` |
| 11 | Summary job failed | the server's error | Retry (none when a reason is given) | the failure kept in the cache |
| 12 | Summary slow | The backend is still working on it | Retry, after 6 long polls | a seventh poll |
| 13 | Navigation to another video mid-request | the new video's collapsed bar | Summarize | the old video's text on the new video |
| 14 | Extension updated while the page is open | u·tubot was updated. Reload this page. | Reload | console errors, a dead button |
| 15 | The panel's place is missing, or YouTube removes the panel | panel below the player or floating; put back | none needed | a broken page |

Today the locale says, for rows 1, 2, 7, 8, 14: "no u·tubot server is set up yet", "pair with the u·tubot server first",
"the server is rate limiting us", "Permission was not given" (the YouTube one is "u·tubot is not allowed to run on YouTube"),
"u·tubot was updated: reload this page". Row 3 has no line of its own. Rows 4, 5, 6 already match.

## 5. Phases and tiers

One phase, one tier: **p1, tier `heavy`**, s01 to s08. No `deep`. No calibration probe (nothing here is above hardness 3).
Each of s01 to s05 is a version of its own (0.0.11 to 0.0.15), s07 is 0.1.1.

## 6. Checkpoints


```checkpoint
id = "s01"
title = "A summary you already have shows by itself when the page opens (e09, the rest)"
goal = "Build on main's `extension/src/content/controller.js` and `extension/src/shared/panelmodel.js`; do not write a second controller or view. Add what e09 still lacks. (1) `panelmodel.js`: `start({ cacheOnly: true })` reads `summary.cached` and publishes `ready` when the answer is cached, and otherwise stays idle and sends no `summary` request (today `start()` asks the backend when nothing is cached). (2) `controller.js`: `show(id)` reads the kept key with `prompt.kept.read` alone (not through `restoreKept`, whose `ensurePrompts()` is a backend request) and starts the two models cache-only: the glance with prompt `panel`, the long one with the kept key, else with the server's default key. The default key is learnt without a backend call: `background/router.js` stores `defaultKey` in `storage.session` (under the `utubot.cache.` prefix, cleared with the other caches) on every `prompts.list` answer, and `summary.cached` without a prompt falls back to it (the long summary is cached as `video|<default key>`, not under an empty prompt). When at least one is cached the panel opens expanded with the text, with no backend call at all (the prompt list is not asked; the prompt row appears on the first Summarize, as today). When nothing is cached the idle hint stays. A later Summarize asks only the blocks that are not ready. (3) A tab that becomes visible again (`visibilitychange`, wired in `content/main.js`, injected into the controller for tests) re-reads the cache for the blocks that are not ready and never disturbs a block that is running, so a summary made in another tab shows without a click. (4) The working indicator of a request shows only after `WORKING_DELAY_MS = 300` (an injected timer), so a fast answer never flashes it. (5) Tests: the three missing e2e cases of e09 and the two changed ones. Bump `extension/version` to 0.0.11 and add the DEVLOG entry."
depends_on = []
repo = "evrenesat/u-tubot"
risk = "code"
size = "S"
tier = "heavy"
phase = "p1"
hardness = 3
hardness_why = "three small changes across the model, the controller and the page script, with a race against the stale-answer rule, and a default key that must reach the content script without a backend call"
files = [
  "extension/src/shared/panelmodel.js",
  "extension/src/content/controller.js",
  "extension/src/content/main.js",
  "extension/src/background/router.js",
  "extension/tests/unit/panelmodel.test.js",
  "extension/tests/unit/controller.test.js",
  "extension/tests/unit/router.test.js",
  "extension/tests/e2e/test_summary.py",
  "extension/version",
  "extension/DEVLOG.md",
]
tests = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_summary.py test_site.py",
]
success = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_summary.py",
  "sh -c 'cd extension && UTUBOT_EXT_UPDATE_URL=https://utubot.evren.io/ext/updates.json node scripts/release.mjs --dry-run --out ../temp/pkg-0.0.11 && test -s ../temp/pkg-0.0.11/u-tubot-0.0.11.xpi'",
  "sh -c 'test \"$(cat extension/version)\" = 0.0.11'",
]
verify = []
rollback = [
  "git revert HEAD",
]
decisions = [
  "e2e, with the mock: summarize video A; open A again in a fresh page load: both texts show before any click and the request log shows no `/v1/` request after the load (the old test `test_a_second_visit...` is changed to assert this before pressing Summarize). Open B (never summarized): the idle hint, zero requests.",
  "e2e: a summary made in one tab shows in a second tab of the same video when that tab becomes visible, with no new request (the test drives `visibilitychange` through the test hook); a running block is not replaced.",
  "e2e: mock mode `panel=404` makes the glance fall back to the first prompt (the request log shows the 404 and then the first prompt, once); with `/__mock/hold` on video A's long summary only, navigating to B never shows A's long text for 3 s, and A's text is in the cache under A.",
  "e2e: no node of the document and no attribute of the host holds the backend address, the token or the user name (the test searches the whole page text and the host's attributes; the closed shadow root is excluded by design).",
  "Unit: the router stores the default key on `prompts.list` and answers `summary.cached` without a prompt from it; a first-ever visit (no list asked yet) simply shows the hint.",
  "Unit: the 300 ms delay (an answer after 100 ms never draws the loading line; one after 400 ms does) and cache-only start (cached gives ready with no `summary` call; not cached gives idle with none).",
  "Package: `release.mjs --dry-run` builds `u-tubot-0.0.11.xpi`; the step is done then; the coordinator signs and publishes it.",
]
owner = "owner"
requests = []
```

```checkpoint
id = "s02"
title = "The toolbar popup shows the same summary for the tab you are on (e14)"
goal = "`extension/src/pages/popup.html` and `popup.js` (today a stub that draws a heading) become the popup, 420 px wide and up to 560 px high. It uses main's `createController` and `ui/view.js` `render`, injected with the popup's own `send` (`shared/api.js` `sendMessage`), `meta` and `draw`; do not write a second controller or view, and draw into a shadow root on one popup element that holds `<link rel=stylesheet href=../content/ui/styles.css>` (the file sets all colours on `:host` and `:host([dark])`, so a plain stylesheet link in the page would give none; the build already copies the file); set the `dark` attribute from `prefers-color-scheme`. The toolbar button now opens this popup: add `action.default_popup` to `manifest.base.json` and remove the `onActionClicked` handler in `background/main.js` (the settings page stays reachable from the popup footer and from the install tab). On open the popup asks the active tab of the current window (`api.js` gains `tabsQueryActive` and `tabsSendMessage`; no new permission, the YouTube host permission makes the tab's address readable). On a YouTube watch tab it asks the content script with the runtime message `page.video` (the content script in `content/main.js` answers only when `sender.id` is this extension, with the video id, `site.videoMeta()` and the diagnostics text); when it does not answer (page still loading, or orphaned) the popup takes the video id from the tab's address alone (export the existing pure parser of `site.js`). Then it calls `controller.show(id)`, which shows cached summaries at once (s01), and draws a Summarize button that calls `controller.summarize()`. The background makes the requests and caches them, so a request in flight when the popup closes still ends in the cache. A toolbar popup does not hide the tab, so `visibilitychange` never fires on the page: when a block of the popup becomes ready the popup sends the runtime message `page.refresh` to the tab, and the content script re-reads the cache for the blocks that are not ready (the same code as s01's visibility re-read). Other states: not a YouTube video tab: `Open a YouTube video to summarize it`; no setup or not paired: the lines of section 4 with Open settings (the controller already makes them); YouTube permission missing: `u·tubot is not allowed to run on YouTube` with `Open settings` (the settings page already has the `Allow on YouTube` button; a permission prompt from a closing popup is not relied on). Footer row: Settings (`options.open`) and the diagnostics text with Copy, collapsed. Bump `extension/version` to 0.0.12, DEVLOG entry, screenshot `docs/screenshots/extension/r1/popup-ready-light.png`."
depends_on = [
  "s01",
]
repo = "evrenesat/u-tubot"
risk = "code"
size = "M"
tier = "heavy"
phase = "p1"
hardness = 3
hardness_why = "a second host for an existing controller and view; the new parts are two tab calls, one message and the empty states"
files = [
  "extension/src/pages/popup.html",
  "extension/src/pages/popup.js",
  "extension/src/pages/pages.css",
  "extension/src/shared/api.js",
  "extension/src/background/main.js",
  "extension/manifest.base.json",
  "extension/src/content/main.js",
  "extension/src/content/site.js",
  "extension/src/content/controller.js",
  "extension/tests/unit/popup.test.js (new)",
  "extension/tests/e2e/test_popup.py (new)",
  "extension/tests/e2e/test_shots.py",
  "docs/screenshots/extension/r1/popup-ready-light.png (new)",
  "extension/version",
  "extension/DEVLOG.md",
]
tests = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_popup.py test_summary.py",
]
success = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_popup.py",
  "test -s docs/screenshots/extension/r1/popup-ready-light.png",
  "sh -c 'cd extension && UTUBOT_EXT_UPDATE_URL=https://utubot.evren.io/ext/updates.json node scripts/release.mjs --dry-run --out ../temp/pkg-0.0.12 && test -s ../temp/pkg-0.0.12/u-tubot-0.0.12.xpi'",
  "sh -c 'test \"$(cat extension/version)\" = 0.0.12'",
]
verify = []
rollback = [
  "git revert HEAD",
]
decisions = [
  "Selenium cannot click the toolbar button: the e2e opens `popup.html` in a tab with a test-only query (behind `__UTUBOT_TEST__`) that names the tab to read; a unit test covers the active-tab path with a fake tabs API.",
  "e2e: a summary made on the page shows in the popup at once with no new request; a summary made in the popup shows on the page through `page.refresh` with no new request; a tab that is not a watch page shows `Open a YouTube video to summarize it`; with the YouTube permission removed the popup shows the permission line and `Open settings`. The test build has the YouTube permission optional and absent: the test grants it first.",
  "No toolbar badge. The popup draws no prompt row until Summarize, as the panel.",
  "Package: `release.mjs --dry-run` builds `u-tubot-0.0.12.xpi`; done then; the coordinator signs and publishes.",
]
owner = "owner"
requests = []
```

```checkpoint
id = "s03"
title = "Plain lines for every way the connection can fail (e12, rows 1 to 8)"
goal = "Add `extension/tests/e2e/test_failure_walk.py`, one table-driven parametrised test over rows 1 to 8 of section 4, and fix what a row shows. Build on main's `controller.js`, `view.js` (`PROBLEM_WORDS`, `RETRY_CODES`, `SETTINGS_CODES`), `statetext.js`, `background/router.js` and `_locales/en/messages.json`; do not write a second controller or view. Each row sets up its failure, clicks Summarize and asserts three things: the exact line of section 4, the one action offered, and what the request log says did not happen. Changes the walk forces: row 1 line `Import your server's setup first` (today `no u·tubot server is set up yet`); row 2 `Pair with your server first`; row 3 is new: in `background/router.js` `typedError`, which maps 401 and 403 to `not_paired` today, a 401 or 403 answered to a request that carried a token gives the typed code `refused` (a wrong pairing code is not that: `/v1/pair` keeps its own message, and the options page reads `status === 403` there), the line `Your server refused this browser. Pair again.`, Open settings, no automatic retry; row 7 `The server is limiting requests. Retrying in N s` (today `the server is rate limiting us`), no request inside the wait, exactly one after it, and a second 429 ends in Retry with no further automatic request; row 8 new key `utubot_error_server_permission` `Allow access to your server in the settings` with Open settings (the YouTube permission line keeps its own key). Rows 4, 5 and 6 already match: the walk pins them. The new wording breaks `test_summary.py` (it asserts `no u·tubot server is set up yet`) and `test_view.py`: change those assertions in the same step; `options.js` `wordsOfFailure` gets the `refused` code. Mock backend: add to `scripts/emulator_mock_backend.py`, behind `/__mock/`, `status=CODE[&retry_after=S][&count=N][&path=PREFIX]` for the next N answers of `/v1/videos/*` (default) or of the path named, so `/v1/pair` and `/v1/me` can be staged too (s05 needs that); document it in the controls table of `docs/development.md`; `ai-backend/tests/test_emulator_mock.py` gains a test and its replay test stays green. The request timeout of row 5 is shortened through an injected value in the test build only. Bump `extension/version` to 0.0.13, DEVLOG entry."
depends_on = [
  "s02",
]
repo = "evrenesat/u-tubot"
risk = "code"
size = "M"
tier = "heavy"
phase = "p1"
hardness = 3
hardness_why = "eight failure states across page, background and mock, each with a no-repeat assertion; the pieces and the wording exist"
files = [
  "extension/tests/e2e/test_failure_walk.py (new)",
  "scripts/emulator_mock_backend.py",
  "ai-backend/tests/test_emulator_mock.py",
  "extension/src/content/controller.js",
  "extension/src/content/ui/view.js",
  "extension/src/background/router.js",
  "extension/src/background/client.js",
  "extension/src/pages/options.js",
  "extension/_locales/en/messages.json",
  "extension/tests/unit/view.test.js",
  "extension/tests/e2e/test_summary.py",
  "extension/tests/e2e/test_view.py",
  "extension/tests/unit/router.test.js",
  "docs/development.md",
  "extension/version",
  "extension/DEVLOG.md",
]
tests = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_failure_walk.py test_summary.py",
  "sh -c 'cd ai-backend && uv run pytest -q tests/test_emulator_mock.py'",
]
success = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_failure_walk.py",
  "sh -c 'cd ai-backend && uv run pytest -q tests/test_emulator_mock.py'",
  "sh -c 'cd extension && UTUBOT_EXT_UPDATE_URL=https://utubot.evren.io/ext/updates.json node scripts/release.mjs --dry-run --out ../temp/pkg-0.0.13 && test -s ../temp/pkg-0.0.13/u-tubot-0.0.13.xpi'",
  "sh -c 'test \"$(cat extension/version)\" = 0.0.13'",
]
verify = []
rollback = [
  "git revert HEAD",
]
decisions = [
  "One parametrised test so the report lists every row by name. A row that cannot be staged stays in the table marked as a unit-level row with the unit test that covers it named beside it.",
  "No row may end in a spinner that never stops: every row ends in a line with an action within its stated time.",
  "The mock's existing answers are unchanged when the new control is not used.",
  "The same rows are run against the popup of s02 as a second parameter of the walk (rows 1 to 8 need no page structure).",
  "Package: `release.mjs --dry-run` builds `u-tubot-0.0.13.xpi`; done then; the coordinator signs and publishes.",
]
owner = "owner"
requests = []
```

```checkpoint
id = "s04"
title = "The video's own states are proved: no captions, transcribing, delayed, failed, slow (e10 e2e, e12 rows 9 to 15)"
goal = "The logic is on main (panelmodel, controller, statetext); what is missing is the proof, and the fixes it shows. Add `extension/tests/e2e/test_transcript_states.py`, one test per mock mode, and rows 9 to 15 to `test_failure_walk.py` of s03. Transcript tests: `needs_transcript` (the server's message as written, Transcribe starts the job, progress moves, the summary arrives); `needs_transcript` with the caption-limited message of the real server passed as `message=`; `auto_transcribe` (progress with nothing to press); `delayed` with `retry_after=5` (no summary request inside 5 s, one after); `failed` with `reason=private` (no Retry button); `failed` without a reason (Retry sends POST `.../retry`, then GET); a held request that outlasts 6 long polls ends in the pending line with Retry and makes no seventh request; with a transcription running for video A, navigating to B makes no transcript request for A afterwards. Walk rows: 9 no captions and cannot transcribe (the server's message, no button), 11 summary job failed, 12 slow, 13 navigation mid-request, 14 extension reloaded while the page is open (the test reloads the temporary add-on through a new helper in `tests/e2e/conftest.py`): `u·tubot was updated. Reload this page.` with Reload and no error in the page console. This row is new behaviour: today an orphaned content script unmounts the panel (`turnOff`, `ui/host.js` `handleOrphan`) and the locale line (`u·tubot was updated: reload this page`) is drawn nowhere; the orphan handler must draw the line with the Reload button instead, 15 the panel's place missing (`?bare=1`: the fixed box shows and works) and YouTube removing the panel mid-request (it comes back with the request's result). Test timings come from injected timer values in the test build only; this step is mostly tests; if it would pass 400 lines of code the worker reports the split (transcript tests, then walk rows 9 to 15). A unit test pins the release values to the TV's (`MAX_POLLS` 6, `TRANSCRIPT_POLL_VIEW_MS` 4000, `DEFAULT_RETRY_MS`). Build on main's files; do not write a second controller or view. Bump `extension/version` to 0.0.14, DEVLOG entry."
depends_on = [
  "s03",
]
repo = "evrenesat/u-tubot"
risk = "code"
size = "M"
tier = "heavy"
phase = "p1"
hardness = 3
hardness_why = "timers and polling across navigation proved against server-paced retries; the code exists, this is mostly tests and the small fixes they show"
files = [
  "extension/tests/e2e/test_transcript_states.py (new)",
  "extension/tests/e2e/test_failure_walk.py",
  "extension/tests/e2e/test_shots.py",
  "extension/src/content/controller.js",
  "extension/src/shared/panelmodel.js",
  "extension/src/content/ui/view.js",
  "extension/src/content/main.js",
  "extension/src/content/ui/host.js",
  "extension/tests/e2e/conftest.py",
  "extension/_locales/en/messages.json",
  "extension/tests/unit/panelmodel.test.js",
  "extension/tests/unit/controller.test.js",
  "extension/version",
  "extension/DEVLOG.md",
]
tests = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_transcript_states.py test_failure_walk.py test_summary.py",
]
success = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_transcript_states.py test_failure_walk.py",
  "sh -c 'cd extension && UTUBOT_EXT_UPDATE_URL=https://utubot.evren.io/ext/updates.json node scripts/release.mjs --dry-run --out ../temp/pkg-0.0.14 && test -s ../temp/pkg-0.0.14/u-tubot-0.0.14.xpi'",
  "sh -c 'test \"$(cat extension/version)\" = 0.0.14'",
]
verify = []
rollback = [
  "git revert HEAD",
]
decisions = [
  "Transcribe is offered once, in the long block, and one transcription serves both blocks (already so on main; the e2e proves it).",
  "A row that cannot be staged stays in the table as a unit-level row with its unit test named.",
  "Package: `release.mjs --dry-run` builds `u-tubot-0.0.14.xpi`; done then; the coordinator signs and publishes.",
]
owner = "owner"
requests = []
```

```checkpoint
id = "s05"
title = "Settings page: connection test after pairing, Advanced, About (e13, the rest)"
goal = "On main's `extension/src/pages/options.js` (Import setup, YouTube notice, Pair with code, Test connection exist). Add what e13 lacks, in the TV's order and wording. `checkConnection` already sends `health` and `me` after pairing: only the wording changes to `Connected: backend <version>, user <user>` or `Paired as <user>, but the connection test failed: <reason>`; a lockout (429) on pairing shows the wait. `Advanced` (closed by default): the server address with Save (the click requests the new origin under the private-host rule before any await, stores it on grant, removes the previous origin's permission; a refused request stores nothing); a token field that never shows the stored token (only `a token is stored`) with Save and Clear; clearing the address removes its permission. `token.set` with an empty token already clears the token. `backend.set` cannot clear the address (`requireUrl` throws) and no message returns the stored address: add the page-only messages `connection.read` (the address, and whether a token is stored, never the token) and `backend.clear` (removes the address, its permission and the token), in `shared/messages.js` and the router, with unit tests in `messages.test.js` and `router.test.js`. If the step would pass 400 lines of code, About moves to a follow-up and the worker reports it. `About`: name, version from the manifest, the repository's public links and the unofficial disclaimer, taken from the TV's About text (`common/src/main/res/values/utubot_strings.xml`); invent no link. The page never writes the token into the DOM. Screenshot `docs/screenshots/extension/r1/options-paired-light.png`. Bump `extension/version` to 0.0.15, DEVLOG entry."
depends_on = [
  "s04",
]
repo = "evrenesat/u-tubot"
risk = "code"
size = "M"
tier = "heavy"
phase = "p1"
hardness = 3
hardness_why = "page work on top of the flows of the Import setup; the messages and client calls exist and are unit tested"
files = [
  "extension/src/pages/options.js",
  "extension/src/pages/options.html",
  "extension/src/pages/pages.css",
  "extension/src/background/router.js",
  "extension/src/shared/messages.js",
  "extension/_locales/en/messages.json",
  "extension/tests/unit/permissions.test.js",
  "extension/tests/unit/messages.test.js",
  "extension/tests/unit/router.test.js",
  "extension/tests/e2e/test_pairing.py (new)",
  "extension/tests/e2e/test_shots.py",
  "docs/screenshots/extension/r1/options-paired-light.png (new)",
  "extension/version",
  "extension/DEVLOG.md",
]
tests = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_pairing.py test_setup.py",
]
success = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh test_pairing.py",
  "test -s docs/screenshots/extension/r1/options-paired-light.png",
  "sh -c 'cd extension && UTUBOT_EXT_UPDATE_URL=https://utubot.evren.io/ext/updates.json node scripts/release.mjs --dry-run --out ../temp/pkg-0.0.15 && test -s ../temp/pkg-0.0.15/u-tubot-0.0.15.xpi'",
  "sh -c 'test \"$(cat extension/version)\" = 0.0.15'",
]
verify = []
rollback = [
  "git revert HEAD",
]
decisions = [
  "e2e: import, pair with the mock's code, `Paired as emu` and the connection line; the request log shows the Authorization header on `/v1/me` and not on `/v1/pair`; a wrong code and a lockout (429, staged with s03's `status=` control on `/v1/pair`) show their messages and store no token; a refused connection test (`/v1/me` staged) shows the `Paired as ..., but the connection test failed` line; Advanced: saving the other mock origin grants it, removes the old one and drops the token (the existing router rule); the DOM never contains the token text after pairing.",
  "One e2e from an empty profile to a shown summary: import, pair, open the watch fixture, Summarize (the R1 happy path).",
  "Switches for features release 1 does not have (marks, captions, cuts) are not shown.",
  "Package: `release.mjs --dry-run` builds `u-tubot-0.0.15.xpi`; done then; the coordinator signs and publishes.",
]
owner = "owner"
requests = []
```

```checkpoint
id = "s06"
title = "Docs and the visual pack (e15)"
goal = "(1) `docs/install.md` gains `Browser extension (Firefox on the computer)`: install from the server's link, Import setup, Pair with code, where Summarize and the toolbar popup are, how updates arrive (by themselves, about once a day; `Check for updates` in about:addons forces it), how to remove it. (2) `docs/privacy.md` gains `Browser extension`: what leaves the browser and only to the user's own server (video id, title, channel, duration, pairing code, device name, token); YouTube cookies, account and history are never read or sent; the summary text is drawn inside a closed part of the page that YouTube's scripts cannot read (check `content/ui/host.js` before writing it); nothing goes to the authors. (3) `extension/README.md`: what release 1 does, the two scripts, the release script. (4) `ai/BROWSER_EXTENSION_PLAN.md`: a status box at the top (release 1 = on-demand summaries on desktop Firefox, built by `plans/extension-r1.md`; the release wiring of its sections 9 and 12 is replaced by the release script and the server routes; decisions 20 and 21 are replaced; the rest stays the reference) and the matrix rows that release 1 delivers marked `R1`; the text of `MAX_SUMMARIES` corrected to 500. (5) `plans/extension-r1.md` (this plan) and `plans/extension-later.md` (the roadmap) are already on main (committed with the plan); the status box names them. (6) `docs/screenshots/extension/r1/README.md`: one table of every scene with its picture, light and dark, both widths, plus the before picture. Regenerate all pictures from the final code with `sh extension/scripts/e2e.sh --shots test_shots.py`. (7) `extension/AGENTS.md`: replace `The owner alone opens real YouTube` with the rule that the coordinator may open one real video page per release in a clean Firefox profile not signed in to any Google account (owner yes, 23 Dec), once, minutes apart, stopping at the first 429; workers and tests never contact YouTube. No version bump: nothing here changes the package."
depends_on = [
  "s05",
]
repo = "evrenesat/u-tubot"
risk = "docs"
size = "M"
tier = "heavy"
phase = "p1"
hardness = 2
hardness_why = "documentation from facts the earlier steps fixed; the only tool run is the screenshot script"
files = [
  "docs/install.md",
  "docs/privacy.md",
  "extension/README.md",
  "extension/AGENTS.md",
  "ai/BROWSER_EXTENSION_PLAN.md",
  "docs/screenshots/extension/r1/README.md (new)",
  "extension/DEVLOG.md",
]
tests = [
  "sh extension/scripts/check.sh",
  "sh extension/scripts/e2e.sh --shots test_shots.py",
]
success = [
  "sh extension/scripts/e2e.sh --shots test_shots.py",
  "test -s docs/screenshots/extension/r1/README.md",
  "grep -q 'Browser extension' docs/install.md",
  "grep -q 'Browser extension' docs/privacy.md",
  "test -s plans/extension-r1.md",
  "test -s plans/extension-later.md",
]
verify = []
rollback = [
  "git revert HEAD",
]
decisions = [
  "No server name, token or key appears in any doc: the install link is written as `https://<your server>/ext/latest`.",
  "The parity box of the pull request is ticked with the matrix rows named.",
]
owner = "owner"
requests = []
```

```checkpoint
id = "s07"
title = "Coordinator step: release 0.1.1, then the update proof 0.1.2 (e16, names corrected)"
goal = "Run by the coordinator, not by a worker: it needs the vault and the owner's browser. The first full release is 0.1.1 (0.1.0 is used up at Mozilla); the update proof is 0.1.2. Order: (a) the final review of the whole result has passed (a Fable review with the checkpoint-review skill on the last pull request; findings fixed). (b) `GET <server>/ext/updates.json` lists the version published before (0.0.10 and later). (c) One look at real YouTube with the unsigned build in a fresh Firefox profile that is not signed in (owner yes, 23 Dec): one video page, Summarize, another video from Up next, the popup; once, minutes apart, stop at the first 429; the diagnostics text is recorded in `extension/DEVLOG.md`; a wrong panel place is fixed in `site.js` with a fixture of that shape before signing. (d) A normal reviewed pull request sets `extension/version` to 0.1.1 (with the fixes from his use of 0.0.11 to 0.0.15, or only the number). Sign and publish: `vault-run` with the two Mozilla items, `cd extension && UTUBOT_EXT_UPDATE_URL=<server>/ext/updates.json node scripts/release.mjs --out release/0.1.1` on p100, then the same script's `--publish-dir` against the server's `<app_dir>/ext` through the deploy route the APKs use. (e) Tag `utubot-ext-v0.1.1` on the released commit of main. (f) Send the owner one link, `<server>/ext/u-tubot-0.1.1.xpi`. (g) Prove the update path the same day: a reviewed pull request raises `extension/version` to 0.1.2, sign and publish it, and confirm on his Firefox that about:addons shows 0.1.2 after `Check for updates`; tag `utubot-ext-v0.1.2`. (h) Record versions, hashes and times in `extension/DEVLOG.md` and on the Conduktor record. Nothing is listed in the add-on store and no GitHub release is made."
depends_on = [
  "s06",
]
repo = "evrenesat/u-tubot"
risk = "public"
size = "S"
tier = "heavy"
phase = "p1"
hardness = 3
hardness_why = "an outside service signs once per version number, and the update address is fixed for good in the first signed file"
files = [
  "extension/version",
  "extension/DEVLOG.md",
]
tests = [
  "sh extension/scripts/check.sh",
]
success = [
  "sh -c 'git tag -l utubot-ext-v0.1.1 | grep -q utubot-ext-v0.1.1'",
  "sh -c 'git tag -l utubot-ext-v0.1.2 | grep -q utubot-ext-v0.1.2'",
]
verify = [
  "sh -c 'curl -fsS \"$UTUBOT_PUBLIC_URL/ext/updates.json\" | grep -q extension@utubot.dev'",
  "sh -c 'curl -fsSI \"$UTUBOT_PUBLIC_URL/ext/u-tubot-0.1.2.xpi\" | grep -qi application/x-xpinstall'",
]
rollback = [
  "sh -c 'echo publish the previous updates.json again with: node extension/scripts/release.mjs --publish-dir DIR --out release/PREVIOUS; a signed version number is never reused'",
]
decisions = [
  "The owner's answer `signed, unlisted, auto-update` is the confirmation for signing; the file is reachable only on his own server.",
  "The keys are read only inside `vault-run` (issuer from the item `addons.mozilla.org api user`, secret from `addons.mozilla.org api key`); no worker prompt names the items.",
  "If the service's automatic check refuses a file, the refusal text goes on the record and the fix is a normal step; the version number is raised, never reused.",
]
owner = "coordinator"
requests = [
  "Vault items `addons.mozilla.org api user` (issuer) and `addons.mozilla.org api key` (secret), verified 23 Dec.",
]
```

```checkpoint
id = "s08"
title = "Release note for release 1 (e17)"
goal = "Write the release note of the extension's first release: a section `Browser extension 0.1.x` in `extension/DEVLOG.md` (technical: versions, hashes, what was built, what was deferred and to which release) and a plain note `docs/extension-release-notes.md` (new) of at most 15 short lines: what he can do now (Summarize on a YouTube video page in Firefox on the computer; the same in the toolbar popup; the short summary and the long Summary with his prompts; a summary already made shows by itself; it updates itself), how to install on another computer, what it does not do yet with the release that brings it (director's cut: release 2; phone: releases 3 and 4; marks on cards, AI answer, HQ captions: after release 2 on the computer), and the known limits (a YouTube page change can move or hide the panel: the popup keeps working; summaries are kept until the browser closes). Every pull request of this plan carried exactly one `Changelog:` line; collect those lines under the note. The pull request body of this step has `Changelog: New: u·tubot summaries in Firefox on the computer.`"
depends_on = [
  "s07",
]
repo = "evrenesat/u-tubot"
risk = "docs"
size = "S"
tier = "heavy"
phase = "p1"
hardness = 1
hardness_why = "a short document from recorded facts"
files = [
  "docs/extension-release-notes.md (new)",
  "extension/DEVLOG.md",
  "extension/README.md",
]
tests = [
  "sh -c 'test $(wc -l < docs/extension-release-notes.md) -le 40'",
]
success = [
  "test -s docs/extension-release-notes.md",
  "grep -q 'release 2' docs/extension-release-notes.md",
]
verify = []
rollback = [
  "git revert HEAD",
]
decisions = [
  "Plain short English, outcome first; no model or agent names anywhere.",
]
owner = "owner"
requests = []
```
