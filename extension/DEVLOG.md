## 2027-01-02 (UTB-4179 fix r1: Stremio hook wired into the extension)

- The Stremio progress path is live in the extension: `src/content/stremio.js` is bundled by `build.mjs` as `stremio.js`, the manifest injects it on the Stremio web origins, and `site.js` watches Stremio playback (`createStremioWatcher`) and sends one `stremio.report` message per finished episode. `messages.js` accepts Stremio senders for the content-set message and leaves the episode id out of the YouTube video-id check; `main.js` instantiates `createStremioHook` and the router dispatches `stremio.report` to it. `stremio-hook.js` decodes the Stremio watched bitfield (zlib bits via `DecompressionStream`) so a library item marked watched at offset 0 counts as finished, accepts season 0 specials and uses the hook's `device` option when the report names none. Tests: `node --test src/background/progress-sync.test.js` (13 pass), `tests/unit/stremio.test.js` (3 pass), full `npm test` (359 pass), lint, three release builds and `web-ext lint` (0 errors/warnings). No real service contacted.

## 2027-01-02 (UTB-4179: Stremio episode completion write path)

- New background modules `progress-sync.js` (item builder for `PUT /v1/films/progress`, bearer only to the stored backend, retry once, log on the second failure without throwing) and `stremio-hook.js` (reads a Stremio playback completion or library item, ignores unfinished reports, calls the sync). `package.json` runs `src/background/*.test.js` in `npm test` and adds `test:progress`. `ai/CONTRACT.md` documents the write path. Tests: `node --test src/background/progress-sync.test.js` (8 pass, mock server only). No server route changed; no real service contacted.

# u·tubot browser extension devlog

## Browser extension 0.1.x

- Versions of release 1: 0.0.11 (s01: a cached summary opens by itself, the visibility refresh, the 300 ms working delay),
  0.0.12 (s02: the toolbar popup with the same controller and view, `page.video` and `page.refresh`), 0.0.13 (s03: the
  plain connection-failure lines, the `refused` code, `/__mock/status`), 0.0.14 (s04: the transcript-state proof and walk
  rows 9 to 15, the updated-panel line with Reload, the mock controls), 0.0.15 (s05: the connection test after pairing,
  Advanced with the server address and token, `connection.read` and `backend.clear`), 0.1.1 (s06 docs and the visual
  pack; s07 the first full release), 0.1.2 (s07 the update proof).
- Package hashes: `u-tubot-0.1.1.xpi` sha256
  `f547cfb292b1cfd1a1ddd1ee125fd2009076eed7ec9ad06f9f59da024c8507b5`, built from main commit `00831b49b`, signed
  unlisted on 25 Dec 22:00 (NL time), live-checked in Firefox 140 and published at 22:07. The hash and time of
  `u-tubot-0.1.2.xpi` are recorded on the Conduktor record of s07, not in this tree; the timer signs, checks, tags and
  publishes it from main.
- What release 1 built: on-demand summaries on desktop Firefox (`www.youtube.com` and `m.youtube.com`) against the user's
  own server. The settings page imports the setup, pairs with a code, tests the connection and holds Advanced; on a video
  page the collapsed **u·tubot** bar draws the short summary and the long Summary with the prompt list, a summary already
  made shows by itself and re-reads on visibility; the toolbar popup shows the same summary for the tab and refreshes the
  page; every connection failure and video state says one plain line with the one button that helps; docs
  `docs/install.md`, `docs/privacy.md`, `docs/extension-release-notes.md` and the 24 screenshots under
  `docs/screenshots/extension/r1/`.
- Deferred, and the release that brings it: the About section of the settings page (s05's 400-line rule moved it to a
  follow-up after release 1); row 10 of the failure walk (not named by the plan, unwalked); director's cut on the computer
  in release 2; summaries on the phone in release 3 and director's cut on the phone in release 4; marks and hiding on
  cards, the AI answer, HQ captions and the Processed list after release 2 on the computer; Chromium browsers after that;
  the add-on store listing and the toolbar badge are not in release 1 (`plans/extension-later.md`).
- The release note is `docs/extension-release-notes.md` (32 lines, plain prose plus the plan's `Changelog:` lines).
  Assumption: the flow pull requests of s01, s04 and s05 have no PR body in this tree, so their lines are the recorded
  owner-facing lines of `ai-backend/src/utubot/changelog_corrections.json`; s02's line is its branch commit line, s03's
  line is its committed PR body, s06 and the 0.1.2 bump carry `Changelog: none`, s07's release line is PR #999 and s08's
  line is the one the plan names.
- Evidence: `test $(wc -l < docs/extension-release-notes.md) -le 40` (32), `test -s` and `grep -q 'release 2'`;
  `sh scripts/check.sh --base origin/main` ends `check: pass` (2 changed files, 10 steps, 69 s, no heavy step needed).
  No test contacted YouTube or any other service.
- Fix round 1: the pull request body was refused for missing template items; it now copies the template verbatim,
  ticks all four boxes (parity n/a, no wire change, no YouTube or secret, `check: pass` in 46 s with no heavy step
  needed) and carries `Changelog: New: u·tubot summaries in Firefox on the computer.` as the plan names.

## 2026-12-31 (task branch synced with main after R1 landed)

- The R1 work is already on main: s01 to s08 of `plans/extension-r1.md` landed through their flow pull requests, up to the
  0.1.2 update proof and the release note. This task branch still held the earlier 0.1.0 preview and the old
  `utubot-extension-release.yml` workflow, so its pull request could not merge without bringing back the used-up 0.1.0
  package and a release path main replaced with the timer and the server routes.
- The branch is synced to main, keeping main's controller, view, panel model, options page and release wiring; no version
  bump and no package change. The only open item from the release record is the owner's Firefox showing 0.1.1 update
  itself to 0.1.2, which is an owner check.
## 2026-12-31 (UTB-3552 review r1: stale responses, repeated Summarize, popup captions)

- `site.js` checks a page caption response belongs to the current video: `videoDetails.videoId` must match the expected id
  when present, and the timedtext URL's `v` must match it before any fetch, so a stale `ytInitialPlayerResponse` of video
  A on SPA-navigated video B is never picked or uploaded as B's track.
- `controller.js` keeps the first Summarize's whole preparation promise (`initializing`) and awaits it on every later click
  until the caption read and upload settle, so a second click during the caption read cannot ask summaries before the
  upload; a disposed video drops the promise with the generation.
- The toolbar popup supplies the controller's `captions` dependency through the tab channel: it sends `page.captions`
  with the video id to the tab's content script, which answers the watched page's own track only when that id is still the
  page's video, and uploads it before the popup's first summary. `page.captions` stays out of both router message sets,
  as the other tab-channel names do.
- `extension/AGENTS.md` names the one same-origin timedtext fetch a content script makes on Summarize, matching the
  plan's decision 6. Tests: unit site cases for a stale response and stale timedtext URL, a controller case for a second
  Summarize during a held caption read, popup handoff cases and the messages set check; e2e `test_popup.py` uploads the
  fixture's Turkish track from the popup before its summary.
- Evidence: `npm test` (340 pass), `npm run lint`, `sh extension/scripts/e2e.sh test_captions.py` (4 pass) and
  `test_popup.py -k uploads_the_watched_page_captions` (1 pass), `sh scripts/check.sh --base origin/main` (`check: pass`,
  28 changed files, 11 steps, backend tests ran 79 of 254 files, no heavy step needed). No test contacted YouTube or any
  other service.
- Review r2: `captionResponseNow` now tries the page node's `wrappedJSObject` player (and both page and content-script
  player nodes in order), so Firefox's Xray wrapper on `#movie_player` no longer hides `getPlayerResponse` when the
  initial response is stale after SPA navigation. A unit case and the e2e fixture mode `?captions=player` (stale initial
  response, current tracks only on the player) cover it; the PR body uses the task's `Changelog: New:` line.
- Evidence r2: `npm test` (341 pass), `npm run lint`, `sh extension/scripts/e2e.sh test_captions.py -q` (5 pass,
  `e2e: ok`), `sh scripts/check.sh --base origin/main` (`check: pass`, 28 changed files, 11 steps, no heavy step needed).
  No test contacted YouTube or any other service.


## 2026-12-31 (UTB-3552: the watch page's own captions before summarizing)

- `version`: 0.1.3. It carries the caption read and upload from the watch page's own track. On the first Summarize of a
  video the content script reads the page world's player response (Firefox `window.wrappedJSObject`, copying the track
  fields because Xray denies array methods on page arrays), picks the original language first and manual before auto,
  fetches the timed text through the page's own session within 4 s, and uploads it with
  `POST /v1/videos/{id}/captions/client` before either summary is asked; only the track text and its language leave the
  browser. No usable track, or a read that fails or runs out its 4 s, sends nothing and today's path stays; the
  extension does not send the `none` form.
- Captions stored are reused for every later summary and question (the backend test pins the question path too). The
  e2e fixture (`watch-captions.html`) carries a Turkish manual track and its automatic sibling plus English, with
  `none`, `fail` and `slow` cases; the mock backend stores uploaded tracks and skips transcribing or `needs_transcript`
  when one is stored.
- Evidence: `sh extension/scripts/check.sh` (`npm test` 334 pass, lint clean, three builds and `web-ext lint` 0/0/0,
  `check: ok`); `sh extension/scripts/e2e.sh` (88 passed, 24 skipped, `e2e: ok`, including 4 `test_captions.py` cases:
  Turkish upload before summary with no transcribe, no caption-limited message while the page has captions, the
  no-track today's path, and the 4 s failed-read fallback); `sh scripts/check.sh --base origin/main` (`check: pass`, 22
  changed files, 11 steps; backend tests include the new question reuse test). No test contacted YouTube or any other
  service.
- Assumptions: Chromium content scripts have no page-world response access yet, so the parity row notes its bridge is
  checkpoint 19; the `none` form stays TV-only, as the task keeps today's path for a page without tracks. The release
  timer publishes 0.1.3 from main after this merge; the signed hash and the owner's update proof are not this pull
  request's.

## 2026-12-30 (checkpoint s07: the update proof, 0.1.2)

- `version`: 0.1.2. It carries the background call for the films rows (#1065), the package's only change since 0.1.1.
- 0.1.1 is released. The timer `utubot-ext-release` built it from main commit `00831b49b`, signed it unlisted on 25 Dec
  22:00 (NL time), checked the signed file in Firefox 140 against the live server and one real YouTube page, and
  published it at 22:07. sha256 of `u-tubot-0.1.1.xpi`:
  `f547cfb292b1cfd1a1ddd1ee125fd2009076eed7ec9ad06f9f59da024c8507b5`, the hash `/ext/updates.json` serves today.
- When this commit is on main with a green gate, the same timer signs, checks, tags and publishes 0.1.2 (the tag step is
  #1116). A tag `utubot-ext-v0.1.2` set earlier on a branch commit was wrong; only the timer sets it.
- Not proved here, because it comes after the merge: the hash and time of 0.1.2, and 0.1.2 in about:addons of the
  owner's Firefox. They go on the Conduktor record of this step.
- The look at YouTube with the unsigned build in a fresh profile (plan step c) was not done as a separate step; the
  check of the signed file on a real YouTube page took its place.

## 2026-12-29 (extension release: the timer tags the released main commit)

- Cause of the stuck s07 card: the release pipeline signed, live-checked and published a higher version, but never made the
  `utubot-ext-v<version>` tag. That tag was a coordinator-only hand step; the Conduktor flow worker could not do it, so
  acceptance failed on `git tag -l utubot-ext-v0.1.2`, and a later fix round placed the tag on an unreleased branch commit
  instead of the released main commit.
- Fix: `scripts/ext-release/driver.py` gains a `tag` step after the live check and before publish. It creates
  `utubot-ext-v<version>` on the release commit through the forge tags API, keeps an existing tag that already points
  there, and moves a stale tag to that commit; a failed tag keeps the signed package and is retried on the next tick.
  A tick also moves the tag of an already served version when it points at another commit, without signing, checking or
  publishing again. `plan.py` lists `tag` in the steps and decides that correction; `docs/development.md` ("Extension
  release") names the new step.
- Tests: `python3 -m unittest discover -s scripts/ext-release/tests` (59 pass; new cases for the created tag, an existing
  correct tag, a stale tag moved, a tag failure retried without signing or live-checking again, and a stale tag of a
  published version moved without signing, checking or publishing). No test contacted YouTube or any other service.

## 2026-12-25 (checkpoint s07: the first full release, 0.1.1)

- `version`: 0.1.1, the first full release. 0.1.0 is used up at Mozilla and is never signed again (`sign.sh` refuses
  it, `plan.py` refuses it), so the number after 0.0.15 is 0.1.1. Nothing else in the package changes — the release is
  the number: the timer `utubot-ext-release` on p100 builds, signs unlisted, live-checks and publishes it from main by
  itself once that commit's `conduktor/gate` is green (`docs/development.md`, "Extension release"), and no signing, no
  store listing and no hand step belong to this pull request.
- What the owner can do with it (release 1, `plans/extension-r1.md` steps s01 to s06, all of it in this package):
  import his server's setup and pair with a code on the settings page, with the connection test after pairing and
  *Advanced* (server address, token) below it; on a YouTube video page, a collapsed **u·tubot** bar whose **Summarize**
  draws the short summary and the long Summary with his prompt list, and a summary the session already holds shows by
  itself when the page opens with nothing sent; the video's own states (no captions with **Transcribe in background**
  and its progress, YouTube's delay with its countdown, failed, slow) and every way the connection can fail each say
  one plain line with the one button that helps; the toolbar button opens the same summary for the tab he is on in a
  popup, and a summary made there shows on the page; Firefox updates it by itself from his server's
  `/ext/updates.json`, about once a day.
- The open findings of s05 and s06 stay open and none of them is broken for the owner: the shot run's race (the
  temporary add-on's install tab can take the window over during the first scene) lives in `tests/e2e/test_shots.py`
  and `conftest.py`, is test-only, and the committed pictures are the right ones; the About section of the settings
  page — the s05 owner table names it, s05's 400-line rule moved it to a follow-up and `identity-about` is not marked
  `R1` — is a missing nicety, not a fault, and `src/pages/options.js` is not this checkpoint's file.
- Evidence: `sh extension/scripts/check.sh` (`check: ok`, `npm test` 310 pass, lint clean, the three release builds
  and `web-ext lint` 0 errors 0 warnings 0 notices); the release dry run with `UTUBOT_EXT_UPDATE_URL` leaving a
  non-empty `u-tubot-0.1.1.xpi` whose `updates.json` names 0.1.1 and its own hash; `sh scripts/check.sh --base
  origin/main` ends `check: pass` (5 steps, no heavy step needed). No test contacted YouTube or any other service.
- Assumptions: the update proof of the plan (0.1.2 on the owner's Firefox, and the two tags) is not this pull
  request's — the timer publishes 0.1.1 from main on its own and a later bump proves the update path; the About
  section stays the follow-up s05 named, because this checkpoint's files are `version` and this devlog.

## 2026-12-25 (checkpoint s06: the docs and the visual pack)

- `docs/install.md` gains **Browser extension (Firefox on the computer)**: install from the server's link, Import
  setup, Pair with code, where Summarize and the toolbar popup are, how updates arrive (by themselves, about once a
  day; `Check for updates` in about:addons forces it) and how to remove it. `docs/privacy.md` gains **Browser
  extension**: what leaves the browser and only to the user's own server (video id, title, channel, duration, pairing
  code, device name, token), that YouTube cookies, account and history are never read or sent, that the summary text is
  drawn inside the host's closed shadow root (`src/content/ui/host.js`, `attachShadow({ mode: "closed" })`) which
  YouTube's scripts cannot read, and that nothing goes to the authors.
- `extension/README.md`: what release 1 does, the two scripts (`scripts/check.sh`, `scripts/e2e.sh`) and the release
  script (`scripts/release.mjs`, with `scripts/ext-release/` behind it). `ai/BROWSER_EXTENSION_PLAN.md`: a status box
  at the top (release 1 = on-demand summaries on desktop Firefox, built by `plans/extension-r1.md`; the release wiring
  of sections 9 and 12 and decisions 20 and 21 are replaced by the release script and the server's `/ext` routes; the
  rest stays the reference), the matrix rows release 1 delivers marked `R1`, and the decision 7 text corrected to
  `MAX_SUMMARIES` 500. `plans/extension-r1.md` and `plans/extension-later.md` join the tree: they sat on
  `docs/extension-plans`, and the checkpoint's success commands test them on the branch.
- `docs/screenshots/extension/r1/README.md` (new): one table of every scene the `--shots` run writes — light and dark,
  both widths for the watch-page scenes, plus the before picture. All 24 pictures regenerated from the final code with
  `sh extension/scripts/e2e.sh --shots test_shots.py` (24 passed) and committed past the directory's ignore rule so
  the table resolves.
- The full run showed a race: the temporary add-on's `onInstalled` opens the options page in a new tab, and during the
  first shot test that tab can take the window over, so `before-1440-light.png` came out as the options page. Rerunning
  that scene alone gives the right picture (its pixels match the previously committed one); `test_shots.py` and
  `conftest.py` are not this checkpoint's files and stay as they are.
- No version bump: nothing here changes the package.
- Evidence: `sh extension/scripts/check.sh` (`check: ok`), `sh extension/scripts/e2e.sh --shots test_shots.py`
  (24 passed), the success `grep`s and `test -s` on the six paths. No test contacted YouTube or any other service.
- Assumptions: the install link is written as `https://utubot.example.com/ext/u-tubot-<version>.xpi`, the server's real
  route (`GET /ext/<file>`), not the plan decision's `https://<your server>/ext/latest`, which the backend does not
  serve; `working-indicator` and `extension-version` are marked `R1` because the shipped code does what their desktop
  column says on the surfaces release 1 has (the toolbar badge is explicitly out, the s02 decision), while
  `identity-about` is not marked (About moved to a follow-up in s05); the whole picture set is committed, not only the
  seven the tree already named, so the README's table resolves on the forge.

## 2026-12-25 (checkpoint s05: the settings page tests the connection after pairing, and Advanced is by hand)

- The connection test after the pairing and the Test button say `Connected: backend <address>, user <user>` — the TV's
  `utubot_test_ok`, which the page had been filling with a literal `"ok"` — and a pairing whose test failed says
  `Paired as <user>, but the connection test failed: <reason>` (the TV's `utubot_paired_test_failed`). A 429 on the
  pairing itself shows the wait the server named (`utubot_pair_limited`, from `retry_after_s`).
- `Advanced`, closed by default: the address with **Save**, whose click requests the new origin under the private-host
  rule before any await, stores it on grant and removes the previous origin's permission; a refused request stores
  nothing and says "Permission was not given". **Clear** removes the address, its permission and the token. The token
  field is never filled from storage — the page shows only `a token is stored` / `Not set` — with **Save** and
  **Clear** (`token.set`; an empty token clears it, as it always did).
- Two page-only messages, in `shared/messages.js` and the router: `connection.read` (the stored address and whether a
  token is stored, never the token) and `backend.clear` (the address, the token, the user and the session caches; it
  names the address the page then releases). `backend.set` cannot clear the address (`requireUrl` throws) and no
  message returned the stored address, so the page had no way to show either.
- **About is not in this checkpoint**: `src/pages/options.js` passes 400 lines with Advanced alone (505 now), so the
  checkpoint's rule moves About to a follow-up.
- `tests/e2e/test_pairing.py` (new) walks the pairing and Advanced against the mock backend: the Connected line, the
  wrong code, the lockout's wait, a pairing whose test failed, Advanced saving another origin (granted, the old one
  released), a public http address refused with no request, Clear, and the token field never showing the stored token.
  `test_shots.py` gains the paired scene: `docs/screenshots/extension/r1/options-paired-light.png`.
- Version 0.0.15.
- Evidence: `sh extension/scripts/check.sh` (`check: ok`, `npm test` 310 pass, lint clean, `web-ext lint` 0 errors
  0 warnings 0 notices), `sh extension/scripts/e2e.sh test_pairing.py test_setup.py` (14 passed), the paired shot,
  and the release dry run with `UTUBOT_EXT_UPDATE_URL` leaving a non-empty `u-tubot-0.0.15.xpi`. No test contacted
  YouTube or any other service.
- Assumptions: `Connected: backend <version>` names the stored address, as the TV's `UtubotConnectionTest` does
  (`client.getBaseUrl()`) — the health answer carries no version to the page and `client.js` and `models.js` are not
  this checkpoint's files; the Advanced address is a whole URL held to the rule `backend.set` holds it to
  (`requireUrl`), not a bare host as Import takes; the page re-reads the connection after an import and after a
  pairing, so Advanced and the token line are never stale.

## 2026-12-25 (preview 0.0.14: the video's own states are proved, and the updated panel says so)

- `tests/e2e/test_transcript_states.py` (new) walks the mock backend's transcript states as the viewer walks them:
  `needs_transcript` shows the server's message as written, Transcribe starts the job, the progress moves and the
  summary arrives; the caption-limited message of the real server ("Captions are temporarily unavailable from YouTube;
  transcribe the audio instead (~240 s)?") is shown as written; `auto_transcribe` follows the progress with nothing to
  press; `delayed` with `retry_after=5` asks no summary inside the wait and one after it; `failed` with
  `reason=private` offers nothing, and a failure without a reason retries through the backend's retry route (POST
  `.../retry`, then GET); a summary the backend keeps computing ends in the pending line with Retry after six long
  polls per block and makes no seventh; and with a transcription running for video A, navigating to B makes no
  transcript request for A afterwards.
- `tests/e2e/test_failure_walk.py` gains rows 9 to 15: no captions and cannot transcribe (the server's message, no
  button), the summary job failed, the slow server (the working line, then the summary), navigation mid-request (the
  second video keeps its idle line, nothing of the first is drawn when the held requests land), the extension reloaded
  while the page is open (the updated line with its Reload button, no error in the page console, and the Reload
  button brings the panel back), and the panel's place missing (`?bare=1`: the fixed box shows and works) with the
  panel removed mid-request (it comes back with the request's result). Row 10 is not named by the plan and stays
  unwalked.
- The orphaned content script no longer takes the panel off the page: `ui/host.js` `handleOrphan` keeps the host
  mounted (its watchers come down) and `main.js` `showUpdated` draws the view's `reloaded` problem — "u·tubot was
  updated: reload this page" with the Reload button — so the locale line `utubot_error_reloaded` is drawn at last.
  The orphan listeners in `main.js` and the mount's `onOrphaned` now spend `showUpdated`; `turnOff` (the thrown-error
  path) still unmounts.
- Firefox keeps an open page's content script connected across a reload of its temporary add-on (`runtime.reload()`)
  and halts it outright on uninstall, so the gone-context state cannot be staged there for real: the conftest helper
  `reload_extension` performs the real reload and the row proves no error reaches the page console across it, and the
  test build's orphan switch (`data-utubot-orphan`, behind `__UTUBOT_TEST__` like the view and site hooks) spends the
  same handler the orphan listeners spend.
- The mock backend gains the controls the rows need, additively (defaults unchanged): `mode=pending` (a bare
  `pending` every time, so the poll cap can be walked), `can_transcribe=0` on `/__mock/set` (the real server's "No
  captions are available for this video." with no action) and `POST /v1/videos/ID/retry` (`{"ok":true,...}`, the
  client ignores the outcome). `docs/development.md`'s control table names them;
  `ai-backend/tests/test_emulator_mock.py` still passes.
- Unit tests: `panelmodel.test.js` pins the release timings to the TV's (`MAX_POLLS` 6, `TRANSCRIPT_POLL_VIEW_MS`
  4000, `DEFAULT_RETRY_MS` 10000); `controller.test.js` pins that navigating away during a transcription makes no
  transcript request for the video left.
- Version 0.0.14.
- Evidence: `sh extension/scripts/check.sh` (`check: ok`), `npm test` (298 unit tests), `npm run lint`,
  `sh extension/scripts/e2e.sh test_transcript_states.py test_failure_walk.py` (22 passed), the full e2e suite in the
  pinned Firefox (76 passed, 23 shots skipped), `sh scripts/check.sh --base origin/main` (`check: pass`) and the
  release dry run with `UTUBOT_EXT_UPDATE_URL` leaving a non-empty `u-tubot-0.0.14.xpi`. No test contacted YouTube or
  any other service.
- Assumptions: row 10 of e12 is not named by the plan and stays unwalked (the named rows are 9 and 11 to 15); the
  updated line reuses the locale `utubot_error_reloaded` and the button `utubot_view_reload_page` (no new key, so
  `_locales/en/messages.json` is unchanged); the orphan row's gone-context state is spent through the test build's
  orphan switch because Firefox does not orphan a running content script on an add-on reload; `controller.js`,
  `panelmodel.js` and `view.js` needed no change — the proof found the logic already there, and the one fix the proof
  showed is the orphan handler; `test_shots.py` needed no change.

## 2026-12-25 (fix r2: the failure walk's eight rows, after review r1)

- The test build's 2.5 s request ceiling is no longer global. `router.js` reads a ceiling a test stores in the session
  storage (`utubot.testTimeoutMs`) and applies it to the summary request only: the walk's timeout row still ends in a
  timeout in a run, while every other request keeps its 15 s / 30 s. The stale-answer case of checkpoint 6 (a 4 s hold
  released into an answer, `test_summary.py`) and the 20 s holds of the Android and Chromium gates (checkpoints 10 and
  19) are answered as the plan names them. `tests/unit/router.test.js` pins both halves: the stored ceiling cuts a
  summary and leaves a page `me` alone, and without it a summary keeps its own timeout.
- Row 7 of the walk no longer races its own countdown: the staged `retry_after` is 5 s, clearly longer than the 1.5 s
  settle window, so the row reads its request count and its line before the countdown's re-ask can land, and the
  `COUNTDOWN` pattern allows 1 to 5 s.
- `temp/pr-body-r1.md` is untracked again: it sat under the ignored `temp/` and travelled with the branch.
- The orphan key `utubot_error_permission` is gone from `_locales/en/messages.json`: `view.js` moved the server's
  permission line to `utubot_error_server_permission`, and the YouTube permission line is the options page's own
  hardcoded string, not that key.
- The comments that pointed at "the plan's section 4" now name step e12 and the 0.0.13 entry below, and the countdown
  comment of `view.js` says only the rate-limit row counts down.
- Evidence: `npm test` (296 unit tests), `npm run lint`, the e2e suite in the pinned Firefox (62 passed, 23 shots
  skipped, `test_failure_walk.py` and `test_summary.py` among them) and `sh scripts/check.sh --base origin/main`
  (`check: pass`, 13 steps, 1 heavy step skipped). No test contacted YouTube or any other service.

## 2026-12-24 (preview 0.0.13: every way the connection can fail says its plain line)

- `tests/e2e/test_failure_walk.py` walks the eight rows read off the task (step e12) as the viewer walks them: one
  table-driven test, each row stages one failure on the mock backend, opens the fixture watch page, presses Summarize
  with a real Tab and Enter, and asserts the exact line the panel shows, the one action it offers, and what the
  request log says did not happen. Rows 4 to 6 (`can't connect to the server`, `the server did not answer in time`,
  `the server answered with an error`) already said what the plan asks and keep their words; rows 1, 2, 3, 7 and 8 are
  the plain sentences now — `Import your server's setup first`, `Pair with your server first`, `Your server refused
  this browser. Pair again.`, `The server is limiting requests.` and `Allow access to your server in the settings`.
- A 401 or 403 answered to a request that **carried** the token is a new code, `refused`: `client.js` marks the
  `HttpError` with `carriedToken` and the router maps it to `refused` (Open settings, no automatic retry) instead of
  `not_paired`. The pairing itself goes out without a token, so a wrong code stays `not_paired` with its 403 and the
  options page still reads `status === 403` to say the code was wrong.
- The rate-limit line carries the countdown behind it (`problemWords` appends `retryIn`, the way the delayed line
  does) and offers nothing while it counts; the walk pins what the model already did — no request inside the wait,
  exactly one more per block after it, and a second 429 leaving the viewer the Retry button and no further request.
  The server's own permission is now worded by its own key (`utubot_error_server_permission`); the YouTube permission
  line is the options page's own hardcoded string, not a locale key (fix r2 dropped the orphan
  `utubot_error_permission` this entry once named).
- The timeout row needs a timeout a test can wait for: `createClient` takes a `maxTimeoutMs` ceiling and the router
  injects 2.5 s in the test build only (`isTest`, from `__UTUBOT_TEST__`), so a held request ends in `timeout` in a
  run. A release build keeps its 15 s and 30 s.
- The mock backend gains `GET /__mock/status?status=CODE[&retry_after=S][&count=N][&path=PREFIX]`: the next `N`
  matching requests (default 1, default path `/v1/videos/`) are answered with that status and, when given, a
  `Retry-After` header; `status=0` clears. `docs/development.md`'s control table names it, and
  `ai-backend/tests/test_emulator_mock.py` pins that it answers the next matching requests and then clears.
- Version 0.0.13.
- Evidence: `npm test` (294 unit tests), `npm run lint`, the e2e suite in the pinned Firefox (62 passed, 23 shots
  skipped) and `sh scripts/check.sh --base origin/main`. No test contacted YouTube or any other service.
- Assumptions: the plan's section 4 is not in the tree, so the rows were read off the task and the row order is
  1 no setup, 2 no pairing, 3 refused, 4 unreachable, 5 timeout, 6 server error, 7 rate limited, 8 no permission; the
  countdown joins the rate-limit line with a space (the plan writes it as one line) rather than the newline
  `delayedWithCountdown` uses; the test-build timeout was a ceiling on every request, not only on a summary — review r1
  found that weakens the stale-answer case of checkpoint 6 and the 20 s holds of the Android and Chromium gates, and
  fix r2 scopes it to the summary request the walk stores a ceiling for (the entry above).

## 2026-12-24 (fix r4: the popup e2e waited for the wrong paint)

- `test_the_popup_shows_the_summary_the_page_already_made` failed on acceptance with `drawn["long"]["text"]` being
  `None` although the popup had drawn blocks. The cause is a race in the test, not in the popup: the controller's cache
  read starts both slots at once (`models.short.start({ cacheOnly: true })` and the long one), each publishes its own
  state when its `summary.cached` answer lands, and every publish repaints. The test waited for "a paint with blocks",
  which the *first* of the two answers already satisfies — when the short (glance) read landed first, that paint holds
  the glance but the long block is still idle and empty, and the very next assertions read its text. On a fast machine
  the long read usually wins the race and the test passed; on the acceptance run it lost.
- The wait now asks for the state the test asserts: a paint whose blocks hold both the long summary's text and the
  glance's lead (`both_summaries`, built from the same `blocks()` helper the assertions use). The popup shot scene in
  `test_shots.py` had the same weak predicate and could screenshot a half-drawn popup; it waits for both summaries too.
- Evidence: `sh extension/scripts/e2e.sh` (54 passed, 23 skipped — the shot scenes with `--shots`), `npm test` (291
  unit tests), `npm run lint`, `sh scripts/check.sh --base origin/main` (`check: pass`). No test contacted YouTube or
  any other service.

## 2026-12-24 (review r2 fixes for the toolbar popup)

- Decision 6 said the `page.video` answer "carries no address, token, user or title"; the title part was wrong —
  `videoMeta()` puts the page's `document.title` in `meta.title`, the unit suite pins that the popup's controller
  reads it (`tests/unit/popup.test.js`), and every summary request sends it on (`controller.js` `mapMeta`), as
  checkpoint 6 requires. The sentence now says what the code does: the answer carries nothing of the server's (no
  backend address, no token, no user name), its diagnostics text holds no title either (decision 15), and the video's
  own facts — `title`, `channel`, `duration_s` (decision 16) — are what it carries. The r1 entry below carried the same
  claim and now repeats the corrected wording. Docs only; no code or test change.

## 2026-12-24 (review r1 fixes for the toolbar popup)

- The popup's missing-permission state ships the plan's button now, **Allow on YouTube** (decision 9, the
  `first-launch-offers` row and checkpoint 4's Done-when all name it): `createPopup`'s `allowYouTube()` calls
  `permissions.request` for both YouTube origins synchronously — inside the click, before any await, as the rule says —
  and reopens, so the notice goes on a grant and stays on a refusal. The "Open settings" button and its constant are
  gone; the footer's Settings stays.
- The plan's decision 6 names the popup's tab channel: `page.video` and `page.refresh` over `tabs.sendMessage`, not
  router messages, in neither set, answered only for this extension's sender id, carrying nothing of the server's.
  `tests/unit/messages.test.js` pins that the two names stay out of both sets.
- `tests/unit/manifest.test.js` pins `action.default_popup` for all five variants, and the dead `onActionClicked`
  wrapper is gone from `shared/api.js` (with a popup set, `action.onClicked` never fires).
- The popup shot pins its palette through a test-build `?dark=` hook (`dark=0` in the light shot), as the scenes pin
  theirs through the fixture, so the run does not depend on the machine's theme. The popup's words the locale holds go
  through `t()`: the Copy footer button and the Allow button's label.
- The e2e footer test lost its debug `print` and its dead window-switch fallback; the wait stays.
- Evidence: `npm test` (291 unit tests), `npm run lint` and `sh scripts/check.sh --base origin/main` (`check: pass`,
  11 steps, 86 s). The e2e suite was not rerun in this round — the pinned tools are not in this environment; CI runs
  it. No test contacted YouTube or any other service.

## 2026-12-24 (preview 0.0.12: the toolbar popup shows the summary of the tab you are on)

- `src/pages/popup.html` and `popup.js` are the popup now: 420 px wide and up to 560 px high, one element with a shadow
  root that links `content/ui/styles.css` — the file sets every colour on `:host` and `:host([dark])`, so a plain
  stylesheet link in the page would give none — and `pages/popup.css` for the popup's own rows; the `dark` attribute
  follows `prefers-color-scheme`. It uses main's `createController` and `ui/view.js` `render`, injected with the
  popup's own `send`, `meta` (what the page answered) and `draw`: no second controller and no second view.
- On open the popup asks the active tab of the window it is in (`shared/api.js` gains `tabsQueryActive`, `tabsGet` and
  `tabsSendMessage`; no new permission — the YouTube host permission makes the tab's address readable), asks that tab's
  content script with the runtime message `page.video` (the content script answers only when `sender.id` is this
  extension, with the video id, `site.videoMeta()` and the diagnostics text), and takes the video id from the tab's
  address alone (`site.js`'s pure `videoId`, which it already exports) when the page does not answer — still loading,
  or orphaned. `controller.show(id)` then shows the summaries the session holds at once and the Summarize button calls
  `controller.summarize()`; the background makes the requests and caches them, so one still running when the popup
  closes ends in the cache.
- A toolbar popup does not hide the tab, so the page never sees a `visibilitychange`: when a block of the popup becomes
  ready the popup sends `page.refresh` to the tab and the content script re-reads the session's cache for the blocks
  that are not ready — the same re-read the tab's visibility does (`controller.refresh()`), once per slot.
- The other states: a tab that is not a video says "Open a YouTube video to summarize it"; the YouTube permission
  missing says "u·tubot is not allowed to run on YouTube" with **Allow on YouTube** — decision 9's button: the trusted
  click requests both origins before any await and reopens the popup, so the notice goes on a grant and stays on a
  refusal (review r1 replaced the "Open settings" button this preview first shipped); no setup or not paired is
  the controller's own lines with its Open settings button. The footer row holds Settings (`options.open`) and the
  diagnostics text with Copy, collapsed.
- The toolbar button opens the popup: `action.default_popup` in `manifest.base.json`, and the `onActionClicked` handler
  is gone from `background/main.js` (the settings page stays reachable from the popup's footer and from the install
  open). `pages.css` holds the popup element's size; `content/site.js` needed no change.
- Tests: unit — `tests/unit/popup.test.js` 17 cases (the page's answer wins, the address alone when the page does not
  answer, a tab that is not a video and a missing permission ask nothing, the Allow button's request going out in the
  click and a refused grant keeping the notice, `page.refresh` once per ready slot and never
  for a popup with no video, the Summarize button and the settings link, the dark attribute, the `?tab=` hook, and the
  diagnostics line holding nothing of the server's); e2e — `tests/e2e/test_popup.py` 5 cases (the plain line of a tab
  that is not a video, the summaries the page already made showing with no `/v1/` call, the Summarize button asking
  both blocks once, the missing-permission line with its Allow on YouTube click and the notice going, and the footer
  reaching the settings page) and a
  `tidy` fixture that leaves one tab with the focus inside its page, because a Tab of the action chains belongs to the
  focused window and the next file's tests press buttons that way. The shot
  `docs/screenshots/extension/r1/popup-ready-light.png` comes from `test_shots.py` (the popup shot as its own element
  at 420x560). `scripts/check_allowlist.txt` gains one line: the e2e tests hold the YouTube match patterns as plain
  data, as `tests/e2e/test_setup.py` already does.
- Version 0.0.12.
- Evidence: `sh scripts/check.sh --base origin/main` ends `check: pass` (287 unit tests, lint, the release builds,
  web-ext lint with 0 errors, 0 warnings, 0 notices); the e2e suite passes with the pinned tools (54 tests, 23 shots
  skipped); the release dry run with `UTUBOT_EXT_UPDATE_URL` leaves a non-empty `u-tubot-0.0.12.xpi` carrying
  `pages/popup.{html,js,css}` and `content/ui/styles.css`. No test contacted YouTube or any other service.
- Assumptions: `api.js` gains a third function, `tabsGet`, for the test build's `?tab=` hook — the plan named two, but
  without it the end-to-end tests cannot hand the popup a tab that is not the one it is open in; the popup checks the
  YouTube origins every time it opens (decision 9) rather than the tab's own origin, so in the test variant the fixture
  tab needs the Allow on YouTube click like the options page; the popup's own rows live in a new `pages/popup.css`
  linked inside the shadow root, while `pages.css` (named by the plan) holds the popup element's size; the diagnostics
  text is one plain line of the site layer's report ("site www · anchor secondary-inner · video found · duration known
  · poll"), copied as it is shown.

## 2026-12-24 (automatic release)

- `scripts/ext-release/` (new, outside `extension/`) signs, checks and publishes a higher `extension/version` on main by itself: see
  `docs/development.md`, "Extension release". The version number alone starts a release; the step by hand is gone.

## 2026-12-24 (a missing audio format in plain words)

- The backend names a download with no usable format `no_audio_format` (it was "YouTube refused"). `utubot_reason_no_audio_format` tells it in
  plain words and `RETRY_REASONS` offers Retry. No version change.
## 2026-12-24 (preview 0.0.11: a summary you already have shows by itself when the page opens)

- `panelmodel.js`: `start({ cacheOnly: true })` reads the session's cache only — a ready summary is drawn, anything
  else leaves the model idle and sends no request, not even the prompt list. The long slot then reads the cache
  without a prompt; the background falls back to the default key it kept from the last prompt list.
- `background/router.js`: every `prompts.list` answer keeps its `defaultKey` in `storage.session` under
  `utubot.cache.defaultPrompt` (the `utubot.cache.` prefix, so a backend or token change clears it with the other
  caches). A `summary` asked without a prompt and a `summary.cached` read without a prompt both resolve to that key:
  the long summary is cached as `video|<default key>`, not under an empty prompt, so the cache-only read finds it.
- `controller.js`: when the page opens, `show(id)` reads the kept key with `prompt.kept.read` alone (no backend call,
  no prompt list) and starts both models cache-only — the glance with prompt `panel`, the long one with the kept key,
  else the server's default. With at least one cached the panel opens expanded with the text (`host.js` `expand`,
  injected as a dep) and no backend call happens at all; the prompt row appears on the first Summarize, as before.
  `expand` reports whether it applied, so an answer that arrives while the host is not mounted — the anchor is still
  missing, the normal case right after a navigation — keeps the one-shot, and `main.js` re-checks with
  `expandIfAnswer` after the mount (after the forced collapse, so a cached summary opens the panel there too).
  With nothing cached the idle hint stays. A later Summarize asks only the blocks that are not ready; a kept key the
  server does not list any more is dropped when the prompt list arrives.
- `controller.js` `refresh()`, wired to `visibilitychange` in `main.js`: a tab that becomes visible again re-reads
  the cache for the blocks that are not ready, so a summary made in another tab shows without a click. A block that
  is ready or has work under way (a request, a transcription, a countdown) is never touched.
- `controller.js`: the working indicator of a request shows only after `WORKING_DELAY_MS` 300 (the injected timer),
  so a fast answer never flashes it.
- Tests: unit — `panelmodel.test.js` 5 cache-only cases (drawn held answer, idle with nothing held and no request,
  the long slot's prompt-less and kept reads); `controller.test.js` the open page reads the kept key and the cache
  only, a cached summary opens the panel once and asks no prompt list, the idle hint stays with nothing cached, the
  one-shot survives an expand that did not apply and the after-mount re-check opens the panel once, a
  later Summarize asks only the block that is not ready, the working indicator both shows after the delay and never
  flashes on a fast answer, and the visibility refresh re-reads the cache without disturbing a running block;
  `router.test.js` the kept default key, the summary cached under it and the cache-only read that finds it, and the
  key cleared with the caches. E2E — `test_summary.py` 4 new cases (a cached summary opens the collapsed panel by
  itself with no `/v1/` call and no prompt row; the same when the panel anchor arrives late, the `?late-anchor=1`
  fixture switch removes the anchors at load and puts them back after a moment, and the host mounts after the cache
  was read; a summary made in another tab shows when the tab becomes visible, with no new request; a fast answer
  never draws the working indicator) and 2 changed (the second visit shows the cached summaries with no request and a
  later Summarize asks nothing; the chosen prompt is kept across the reload, read without a backend call, and the kept
  summary shows from the cache).
- Version 0.0.11.
- Evidence: `sh scripts/check.sh --base origin/main` ends `check: pass` (269 unit tests, lint, the release builds);
  the e2e suite passes with the pinned tools cached (49 tests, 22 shots skipped; `test_summary.py` alone 15, and the
  late-anchor case fails without the fix); the release dry run with `UTUBOT_EXT_UPDATE_URL` leaves a non-empty
  `u-tubot-0.0.11.xpi`. No test contacted YouTube or any other service.
- Assumptions: the `visibilitychange` listener lives in `main.js` and calls the controller's `refresh()`, which the
  unit tests drive directly; `expand` is injected into the controller so the view modules stay untouched; the
  cache-only long read sends no prompt and the router resolves the kept default key, instead of the client learning
  the key; the visibility refresh skips the blocks that are ready, loading, transcribing, delayed or counting a
  rate limit down ("never disturbs a block that is running"); the after-mount re-check runs after the forced collapse
  of a navigation, so a cached summary opens the panel there too.

## 2026-12-24 (UTB-1641: every call tells the server which version this build is)

- The background sends `X-Utubot-Extension-Version: <manifest version>` on every call to the stored backend (`client.js`
  `send`, only to a URL under the backend, beside the bearer token); the version is read once from `runtime.getManifest()`
  (`shared/api.js` `extensionVersion`) and passed through the router. The server keeps the last version and the time per
  paired browser (`ai/CONTRACT.md`, "Extension version"), so a release can say whether the owner's browser has the new
  version yet. One background bundle serves both builds, so Firefox and Chromium both send it.
- Tests: `tests/unit/client.test.js` (the header on a backend call and on a caption file, never on another origin, and not
  at all without a version), `tests/unit/router.test.js` (the router passes the version it was given).

## 2026-12-24 (preview 0.0.10: plain words for a video problem, one loading state, the chosen prompt is kept)

- A failed summary with a video reason (`unavailable`, `forbidden`, `private`, `members_only`, `age_restricted`,
  `too_long`, `live`, `offline`) is told in plain words with what the viewer can do (`utubot_reason_*` in
  `_locales/en/messages.json`; `view.js` `failedWords`). `unavailable`, `forbidden` and `offline` offer Retry
  (`panelmodel.js` `RETRY_REASONS`); a private, members-only, age-restricted, too long or live video offers nothing.
  A reason the client does not know is still shown as the server wrote it.
- Nothing is sent before Summarize is pressed, also when the panel is opened with the arrow: e2e
  `test_opening_the_panel_with_the_arrow_asks_nothing_until_summarize_is_pressed` presses the arrow three times with real
  Tab and Enter keys and sees no `/v1/` call. A real Tab reaches Summarize first and the arrow second, so a Tab and
  Enter from the top of the page presses Summarize (that was the 09:49:30 request on the live server).
- One loading state: a short block that is still working is not drawn (it had an empty label above the heading); the
  one state line below speaks for it. A block label is drawn only when there is one.
- The chosen prompt is kept across page loads: content messages `prompt.kept.read` and `prompt.kept.write`
  (`storage.local` key `utubot.keptPrompt`). The controller reads it at the first Summarize, and drops a key the server
  does not list. Nothing is read or written before Summarize.
- Version 0.0.10.

## 2026-12-24 (preview 0.0.9: Summarize on demand joined up, pairing by code, first installable package)

- Branch `ext/preview-0.0.9` = main + the heads of the e08 (site layer) and e11 (options page) pull requests, merged
  unchanged except the two real faults of the e08 review: a pending anchor wait is cancelled when the panel leaves the
  watch page (`clearFallback`) and when a newer `panelAnchor()` starts, so no stray fallback box appears on a page that is
  not a watch page. The review's third finding (the mobile `state-navigateend` event) is mobile-only and stays with e08.
- `src/content/controller.js` (new, the core of e09): per video, joins `view.js`, the two panel models and the background
  messages. Opening a watch page asks nothing and draws the idle line; Summarize asks the short (`panel`) and the long
  summary (kept prompt, else the server default) together with the page's title, channel and duration; one prompt list per
  page; a prompt click asks the long summary once and is kept for the next video; Retry asks again only the blocks that
  failed; Summarize after a fixed problem (set up, paired) asks again; two blocks in the same unfinished phase are drawn
  once (the long one speaks). A video change disposes both models, so an answer for the video the viewer left is never
  drawn (the background still caches it under its own video). Not in this preview: reading the cache when the page opens
  (a cached summary shows when Summarize is pressed, with no summary request), re-reading it when the tab becomes visible,
  the prompt kept in `storage.session` (it lives as long as the page).
- `src/content/ui/host.js`: the Summarize button opens the body and calls the controller (real clicks only); `expand()`.
- `src/pages/options.js`: "Pair with code" (6 digits, device name "Firefox (desktop)", "Paired as <user>", then health and
  me, "Connected: ..."), and "Test connection". Wrong code, lockout and "no server set up yet" are worded from the TV's
  strings. The rest of e13 (Advanced, token field, About) is not built.
- Faults found only by running the real thing: `api.js` `sendMessage` treated every answer that has an `error` field as a
  failed message, so a failed video's summary showed as "Failed: -" with no Retry (fixed: only the background's failure
  answers carry `code`); the manifest had no `options_ui`, so "Open settings" and the open-on-install did nothing (added,
  and the toolbar button opens it, there is no popup yet); the player's duration has decimals and the server refuses a
  decimal `duration_s` with HTTP 400 (rounded to whole seconds on the wire); the router's permission re-check after a
  network failure used the origin with its port (now `originPattern`).
- Version 0.0.9 (`version`), update address from `UTUBOT_EXT_UPDATE_URL` as before, so 0.1.0 replaces it by itself.
  `release.test.js` no longer pins the version.
- Evidence: `npm test` 245 pass, `npm run lint` clean, `web-ext lint` 0 errors 0 warnings 0 notices on `firefox-unlisted`,
  `sh extension/scripts/e2e.sh` (test_summary.py: 8 cases from an empty profile through Import setup and Pair with code;
  the rest unchanged), and a real Firefox with the built package against a real backend on loopback and real YouTube
  watch pages (screenshots light and dark).
## 2026-12-24 (checkpoint e11: options page Import setup with the permission flows and the YouTube notice)

- `src/background/permissions.js`: `originPattern(url)` turns a URL into the host permission match pattern — the scheme
  and lowercased host without the port (a match pattern covers every port of the host), with `/*` for every path — and
  throws the existing `SetupError` for an invalid address. The page uses the existing helpers `hasOrigins`,
  `requestOrigins` and `removeOrigins`.
- `src/pages/options.js` and `options.html`: the real settings page, first part. The YouTube section is first; on every
  open it checks `permissions.contains` for both YouTube origins and, when missing, shows "u·tubot is not allowed to run
  on YouTube" with the button "Allow on YouTube", whose click requests both origins directly in the handler. The Import
  setup section has a label bound to its server-address input (`for` and `htmlFor`), the Import button, a status line
  and the applied and Allow-access blocks. Import resolves the typed address synchronously with `resolveUrl`, computes
  the origin and pattern, calls `permissions.request` directly in the click handler before any await, and on grant sends
  `setup.fetch`. A same-origin `backend_url` sends `setup.apply`, shows `Server: <address>` and "Next step: Pair with
  code". A different origin applies nothing yet and shows "This setup uses `<origin>`" and the button "Allow access to
  `<origin>`"; its click requests that origin directly, applies the setup on grant, and removes the typed origin's
  permission after the apply when its pattern is not the backend's. A refused request stores nothing and shows
  "Permission was not given"; a public `http` address shows the existing `SetupError` text without any request. The DOM
  is built with `textContent` only, untrusted clicks are ignored, and the page talks to the background only through
  messages.
- `src/pages/pages.css` (new): plain page styles with light and dark palettes from `prefers-color-scheme`, relative
  sizes and a 44 rem column (readable at 100% and 200% zoom), visible focus outlines, hidden blocks, and wrapping for
  long addresses.
- `tests/unit/permissions.test.js` (new): 12 cases with `permissions.request` stubbed to answer false or true — the
  pattern, the helper calls, the bound label and YouTube check on every open, both YouTube and import requests running
  synchronously in the click handler, untrusted clicks, refused Import and Allow access storing nothing while showing
  "Permission was not given" and keeping the previous backend, same-origin fetch-then-apply, the differing-origin flow
  with removal of the typed permission, private `http` literals accepted and a public `http` name refused without a
  request, a failed fetch shown without applying, and the stylesheet's light/dark/focus/zoom rules.
- `tests/e2e/test_setup.py` (new): import `127.0.0.2:<port>` with a planted cookie (only `/setup.json`, no `Cookie`, no
  authorization, no `OPTIONS`), the other-origin setup waiting for "Allow access to `http://127.0.0.3:<port>`" and then
  applying it while removing `127.0.0.2`'s permission, the YouTube notice following the permission on every open, a
  public `http` address refused with the existing text, no overflow at half width, and a permission request after an
  await refused by Firefox.
- `tests/e2e/test_shots.py`: the `options-import` scene writes `docs/screenshots/extension/r1/options-import-light.png`
  at 1440x900 light (initial page: YouTube notice and Import setup form).
- Evidence: `sh extension/scripts/check.sh` passes (`check: ok`, 198 unit tests, `web-ext lint` 0 errors);
  `sh extension/scripts/e2e.sh test_setup.py test_harness.py` passes (8 tests, `e2e: ok`); the full suite without
  shots passes (24 passed, 22 skipped); `sh extension/scripts/e2e.sh --shots test_shots.py -k options_import` writes
  the named PNG (1440x900, 52936 bytes). No test contacted YouTube or any other service.
- Assumptions: `originPattern` drops the port (host permissions cover every port) and throws `SetupError` for an
  invalid address; the YouTube section sits above Import setup so a missing notice is the first thing shown on open;
  "Pair with code" is drawn as the next-step text after the server address; a refused Allow access leaves the pending
  button visible for a retry and leaves the typed permission granted, since nothing was applied; the typed permission
  is removed only after a successful apply and only when its pattern differs from the backend's; the options screenshot
  captures the initial form with the generic placeholder `utubot.example.com`; the new page labels use literal strings
  because the locale file is not in this checkpoint's file list.

## 2026-12-24 (review fixes for e08: the pending anchor wait on navigation away, and the mobile navigation event)

- `src/content/site.js`: `clearFallback()` now cancels a pending `panelAnchor()` wait, so leaving the watch page (the
  `!watchPage` branch of `syncPage`, or `turnOff`) ends the five-second wait instead of letting its deadline append
  the fallback box to a page that is not a watch page (and an older host-restore resolver reporting
  `anchor: "fallback"`). `panelAnchor()` cancels an older pending wait before it resolves from a real anchor or the
  existing fallback, so an older wait can no longer keep its timer and later move or observe the newer host with its
  own target. The mobile site's `state-navigateend` event on `window` (decision 15's list) is now watched next to the
  desktop events, the Navigation API, `popstate` and the poll, torn down with them, and named as the diagnostics'
  `navigationSignal` instead of falling through to the poll.
- `tests/unit/site.test.js`: three cases — `clearFallback` cancels a pending wait (the wait resolves null, no stray
  box, no timer left), a newer `panelAnchor` call cancels an older pending wait, and `state-navigateend` fires the
  same change check with its signal named; the unsubscribe case checks the new listener is removed.
- Evidence: `npm test` 218 pass, `npm run lint` clean, `sh extension/scripts/e2e.sh test_site.py test_host.py
  test_view.py` passes (24 tests), `sh scripts/check.sh --base origin/main` ends with
  `check: pass (1 heavy steps skipped)` — the skipped heavy step is app-unit-tests (Android SDK); the change touches
  only extension files. No test contacted YouTube or any other service.

## 2026-12-24 (checkpoint e08: the site layer for the watch page — video, navigation inside YouTube, where the panel goes)

- `src/content/site.js` (new): the only content module that knows YouTube's page. `siteKind()` is `www` or `m` (the
  test variant reads the fixture's `utubot-fixture-site` meta override, else `m.youtube.com` is mobile and anything
  else desktop). `videoId(location)` reads `/watch?v=`, `/shorts/<id>` and `/live/<id>` only when the id is exactly 11
  characters, else null. `onVideoChange(listener)` fires once per change of video id or path from `yt-navigate-start`
  and `yt-navigate-finish` on document, the Navigation API's `navigate` event (when the window has it), `popstate` and a
  500 ms URL poll; duplicate signals for the same snapshot fire nothing, and the poll only names itself when it detects
  a change. `videoMeta()` gives `video_id`, `title` (document title without the ` - YouTube` suffix, else the h1 text),
  `channel` (the owner link's text), `duration_s` when the main video's duration is finite and `is_live` when it is
  not; each field is omitted when not found. The main video is the visible `<video>` inside `#movie_player` with a
  duration, so a hover preview outside the player is never taken. `panelAnchor()` prefers `#secondary-inner`, then
  `#below` (the host is prepended as the first child), waits up to 5 s for either and then creates the fixed box
  `#utubot-fallback-anchor` at the bottom right of the window; it is looked up again after every navigation and when
  the host is removed. `diagnostics()` carries only `siteKind`, `navigationSignal`, `anchor`, `videoFound` and
  `durationKnown`, sent with `diagnostics.report` (refreshed when the main video's signature changes on the poll), with
  no title, address or token. Every timer and listener checks the extension context's runtime id first, tears
  everything down when it is gone and calls the `onOrphaned` listeners; a thrown error logs once under the `u-tubot`
  prefix, calls the `onDisabled` listeners and changes no page node.
- `src/content/main.js`: uses the site layer instead of e04's temporary selectors. On a `www` watch page it mounts the
  host into `panelAnchor()`; the mobile site mounts nothing; a page that is not a watch page unmounts and clears the
  fallback box. On a video or path change it clears the old view, unmounts, looks up the anchor again, mounts the host
  for the new video and shows its collapsed bar. The test-only hook publishes the site answers in `data-utubot-site`
  (and answers a query in `data-utubot-site-query` through `data-utubot-site-done`); the existing view hook stays.
- `src/content/ui/host.js`: mount takes a resolver for the anchor to look up again when the page removes the host,
  exports `collapse()` for a new video, and its observers and restore timer check the runtime id first and tear down
  through its onOrphaned listener.
- `tests/fixtures/site/www/watch-live.html`: a MediaSource gives the stand-in videos native durations the content
  script can see — the live main video `Infinity` and the hover preview 90 s — and the preview sits outside
  `#movie_player`; `window.fixtureNavigate()` pushes `/watch?v=secondvideo`, changes the title, h1 and channel, and
  dispatches `yt-navigate-start` and `yt-navigate-finish`, skipped with `?events=0`. `fixture_server.py` serves `/watch`
  from the watch-live fixture so the page URL has the watch shape; `test_host.py`, `test_view.py`, `view_scenes.py`
  and `test_shots.py` use the watch URL and the new anchor's Tab order.
- `tests/unit/site.test.js` (new): 29 cases on a fake DOM and clock — id parsing, site kind and the test override, the
  title/channel/duration/live fields and omitted ones, the main-video rule over visibility, duration and a preview, the
  four navigation signals and dedupe, the poll net and diagnostics signal, the anchor order, the five-second wait,
  fallback reuse and drop, diagnostics privacy, orphan teardown from a timer, an event and the anchor wait, and the
  once-only error log/panel-off without page change.
- `tests/e2e/test_site.py` (new): 10 cases on the watch fixture — mount as first child of `#secondary-inner` with the
  metadata and diagnostics; nothing mounted on `m`; anchor relookup when the host is removed and after navigation;
  the fixed fallback box after 5 s on `?bare=1`; an in-page event navigation noticed within 100 ms with the collapsed
  bar for the new video; `?events=0` noticed by the poll within 1 s; the 90 s hover preview never taken for the live
  main video, and a finite 240 s main duration known; unmount on `/results` and remount back on `/watch`; the stored
  report with no title, address or token.
- Evidence: `sh extension/scripts/check.sh` passes (215 unit tests, `web-ext lint` 0 errors, `check: ok`);
  `sh extension/scripts/e2e.sh test_site.py test_host.py test_view.py` passes (24 tests, `e2e: ok`);
  `sh extension/scripts/e2e.sh --shots test_shots.py` passes (21 tests) and regenerates the four tracked screenshots
  (`before-1440-light.png`, `collapsed-1440-light.png`, `ready-both-1440-light.png`, `ready-both-1440-dark.png`);
  `sh scripts/check.sh --base origin/main` ends `check: pass`. No test contacted YouTube or any other service.
- Assumptions: `panelAnchor()` returns a promise because the five-second wait cannot be synchronous; `durationKnown`
  means the main video's finite duration is known (a live `Infinity` reports `videoFound` true and `durationKnown`
  false); the diagnostics fields are camelCase plain data; the fixture uses MediaSource to give the content script
  native durations without loading a media file, and `/watch` is served from the watch-live fixture; `host.js` gained
  the collapse helper and the anchor resolver because the new checkpoint needs them; the test-only site hook carries
  `videoMeta` in a DOM attribute only in the test build.

## 2026-12-24 (review fixes for e05: the working block's state line, `bad_request`, the kept label, the clipboard catch)

- `src/content/ui/view.js`: the state line and the action row now speak for the block that has something to say —
  `speakingState`: a block in a working phase first (the long one, then the short one), else a block that offers an
  action, else the long one, then the short one — so a working short summary is never invisible behind a long one that
  is not working (the panel's first paint, and a pending short summary that could be neither seen nor asked again).
  `bad_request`, the code the background gives a refused message, is worded (`utubot_error_bad_request`: "the request
  was refused") instead of falling through to "Failed: bad_request" with no way out. The session-kept prompt button
  carries an `aria-label` ("<label> kept") so the marker no longer runs into the name. The clipboard fallback attaches
  a `catch`, so a write the browser refuses (an unfocused document) stays inside the content script.
- `.gitignore`: `docs/screenshots/extension/r1/` is ignored — a `--shots` run regenerates seventeen PNGs beyond the
  four the tree names, and they no longer sit untracked for the leftover commit to sweep in.
- `tests/unit/view.test.js`: the two mixes from the review (a loading short block with an idle long one; a pending
  short block with a ready long one), a failed short block offering its Retry while no block works, the `bad_request`
  wording, the kept button's `aria-label`, and the clipboard fallback's catch.
- Evidence: `npm test` 186 pass, `npm run lint` clean, `sh extension/scripts/e2e.sh test_view.py` passes (7 tests),
  `sh scripts/check.sh --base origin/main` ends with `check: pass (1 heavy steps skipped)` — the skipped heavy step is
  app-unit-tests (Android SDK); the change touches only extension files. No test contacted YouTube or any other service.

## 2026-12-23 (checkpoint e05: the summary view — short and long, the prompt list, every state drawn)

- `src/content/ui/view.js` (new): `render(root, viewState, handlers)` draws the whole panel body from plain data and
  holds no state, no request and no page knowledge, so the popup uses it unchanged. The view state is
  `{ short, long }` — the state objects `panelmodel.js` publishes for its two slots, the long one also carrying
  `prompts`, `selectedKey` and `keptKey` — so the short summary can be ready while the long one still works. Top to
  bottom: the short block (the panel prompt's label, the text with `white-space: pre-wrap`, and a first line that
  starts with "→ " drawn stronger — the port of the TV's `UtubotPanelText.split`, exported as `splitLead`); the long
  block (the heading "Summary", the prompt list as a row of buttons that wraps with the selected one marked
  `aria-current` and the session-kept one marked "kept", the text, and the source line in the TV's form
  `<prompt label> · Source: <source>`); the state line with the three-dot working indicator; and the action row.
- The words are the TV's and the server's: `statetext.js` for the transcript states and the countdown, the
  server's message, error or reason over the client's own, "Failed: <error>" for a failure, and the code's wording
  for a typed error (`not_configured`, `not_paired`, `no_permission`, `unreachable`, `timeout`, `rate_limited`,
  `server`, `http`, `reloaded`). The buttons follow the TV's `State.action()`: the transcription of a video without
  captions wins over a Retry, a failure with a reason offers nothing, pending, delayed and a retryable failure offer
  a Retry, and a typed error offers a Retry (not while its rate-limit countdown runs), "Open settings" or
  "Reload this page". Every handler is spent only for a real event (`isTrusted`), the text is selectable, a block's
  text scrolls inside the block past 60 vh, and the DOM is built with `textContent` only.
- `src/content/ui/styles.css`: the view's classes — the two blocks, the prompt row, the lead line, the source line
  with its Copy button, the state line with the three animated dots, the action row, and a visible focus outline on
  every button. `src/content/ui/host.js` gained `viewRoot()`, the body element the view draws into (the one change
  outside this checkpoint's file list: the shadow root is closed, so nothing else can reach it).
- `src/content/main.js`: the test-only hook, through the one thing the page and the content script share — the DOM:
  a view state in `data-utubot-view` on the root element is drawn and answered in `data-utubot-drawn`, and what the
  handlers spent goes to `data-utubot-calls`. A `window.__utubotView` global was the first attempt and the test
  driver could not see it (a Firefox content script's `window` is not the page's), so the hook went to the DOM.
  Both this and `?utubot-host=off` are behind `__UTUBOT_TEST__`; the release build keeps the branch as `if (false)`
  (esbuild does not drop a side-effectful dead block), so nothing in it runs there.
- `_locales/en/messages.json`: `utubot_panel_ready` ("Source: $1"), `utubot_panel_failed` ("Failed: $1"),
  `utubot_view_kept`, `utubot_view_copy`, `utubot_view_open_settings`, `utubot_view_reload_page`, and the four
  typed-error words that were missing (`utubot_error_not_configured`, `utubot_error_not_paired`,
  `utubot_error_rate_limited`, `utubot_error_server`).
- `tests/unit/view.test.js` (new): 14 cases on a DOM small enough to read — the two ready blocks with the source
  line and Copy, the lead split, the prompt marks, every phase's words and the three working phases' state line,
  the short block ready while the long one works, the action table, trusted against untrusted events, Copy to the
  handler and to the clipboard, real buttons a Tab reaches, the root replaced, and an empty state drawing nothing.
- `tests/e2e/view_scenes.py` (new) holds the twelve scenes as data and the way they are fed through the hook;
  `tests/e2e/test_view.py` (new) checks what the hook drew for every scene, the server's words over the code's, the
  estimated minutes on the Transcribe button, the long summary scrolling inside its block with selectable text, a
  real Tab and Enter spending the Retry, and no backend address in what was drawn; `tests/e2e/test_shots.py` adds
  the twelve scenes at 1440x900 in the light palette and both ready blocks in the dark one.
- Evidence: `sh extension/scripts/check.sh` passes (182 unit tests, `web-ext lint` 0 errors, `check: ok`);
  `sh extension/scripts/e2e.sh test_view.py test_host.py` passes (14 tests); `sh extension/scripts/e2e.sh --shots`
  passes (39 tests) and writes `docs/screenshots/extension/r1/`; the two it names are `ready-both-1440-light.png`
  and `ready-both-1440-dark.png` (1440x900), and a run regenerates the rest, as e04 did.
  No test contacted YouTube or any other service.
- Assumptions: the state line carries the three working phases (loading, pending, transcribing) with the indicator
  and the other phases' words are drawn inside their block, so no state is drawn twice; Copy sits in the long
  block's foot beside the source line, because the checkpoint's action row names only the four state buttons; the
  prompt row is drawn only when the state carries prompts; and the twelve scenes are shot in the light palette plus
  the dark ready-both, the palette itself being the host's and already proven by `test_host.py`.

## 2026-12-23 (checkpoint e07: release tooling — the update address from the environment, a release script with a dry run)

- `build.mjs`: the constant that pointed at `raw.githubusercontent.com` is gone (that branch never existed; GitHub is only
  a mirror now). The `firefox-unlisted` variant takes `gecko.update_url` from `UTUBOT_EXT_UPDATE_URL` in the environment;
  it must be an https URL (anything else throws). Without the variable the build has no `update_url` and prints one
  warning line — a hand-loaded development build. No server name is written in the tree; `variantManifest(variant, env)`
  takes the environment so tests can pin both paths (`tests/unit/manifest.test.js`, `icons.test.js`).
- `scripts/release.mjs` (new): reads `extension/version`; refuses when `UTUBOT_EXT_UPDATE_URL` is missing; builds
  firefox-unlisted; runs `web-ext lint` and stops on any error. Without `--dry-run` it signs through the web-ext library's
  `sign` command (`channel: unlisted`, approval timeout 15 minutes) with the keys from `AMO_JWT_ISSUER` and
  `AMO_JWT_SECRET` in the environment only — never an argument, never a file, never printed. The result is named
  `u-tubot-<version>.xpi`; `SHA256SUMS` and `updates.json` (`{addons: {<gecko id>: {updates: [{version, update_link,
  update_hash: "sha256:<hex>", applications: {gecko: {strict_min_version}}}]}}}`, the `update_link` being the update
  address with `updates.json` replaced by the file name) are written next to it in `--out` (default `release/`). With
  `--publish-dir DIR` the package is copied first and `updates.json` last, each through a temporary name and a rename;
  the newest five packages are kept. With `--dry-run` the unsigned zip stands in for the package and nothing is sent
  anywhere. Missing keys without `--dry-run` end with exit code 2 and the line "Signing keys are not in the environment;
  nothing was signed". Assumption: the approval timeout of 15 minutes goes to web-ext's `approvalTimeout` parameter (the
  library default is the same 15 minutes, so it is passed explicitly).
- `.gitignore`: `release/` joins `web-ext-artifacts/` and `dist/`. `package.json`: `npm run release` and
  `npm run release:dry-run`. `docs/development.md`: the update address and the release script under "Extension build and
  tests".
- Evidence: `sh extension/scripts/check.sh` passes (117 unit tests, `web-ext lint` 0 errors, `check: ok`); the pipeline
  dry run (`UTUBOT_EXT_UPDATE_URL=https://updates.example.invalid/ext/updates.json node scripts/release.mjs --dry-run
  --out release/dry`) leaves a non-empty `updates.json` and `SHA256SUMS`; `grep -rn raw.githubusercontent.com
  extension/build.mjs extension/src` finds nothing. New cases in `tests/unit/release.test.js` (13): the options, the
  https-only address, the environment-only keys, the update link, the updates.json shape, the dry run's three files, the
  refusal without the address, the exit-code-2 line without keys, the sign call with the environment keys, the lint
  refusal, and publish (order, temporary names, newest five). No test or check contacts any real service.
## 2026-12-23 (checkpoint e03: the summary state machine, the port of `UtubotPanelModel`)

- `src/shared/panelmodel.js` (new): `createPanelModel({ source, slot, videoId, prompt, onState, timer })` — one model
  per video and per slot, no DOM and no extension API. The source is five promise-returning calls
  (`summary(videoId, promptKey, { retry })`, `summaryCached(videoId, promptKey)`, `prompts()`, `transcribe(videoId)`,
  `transcript(videoId)`) in the parsed shapes of `models.js`; the clock and the timer are `{ now, setTimer, clearTimer }`
  as `countdown.js` takes them, and the delay counts down with that module's `createCountdown`. `slot: "glance"` asks
  `panel` and, on an HTTP 400 or 404, the first prompt of the list (kept for the rest of the model); `slot: "long"` asks
  the prompt kept for the session, else the backend's `default` from its list. The states are `idle`, `loading`,
  `ready {text, source, promptLabel}`, `pending`, `needs_transcript {message, canTranscribe, estimateMinutes}`,
  `transcribing {progressPercent, estimateMinutes}`, `delayed {error, retryInSec}`,
  `failed {error, reason, canRetry, canTranscribe}` and `problem {code, status, retryInSec}` for the typed errors of
  e01 — the last one also counts a `rate_limited` down and asks once more before it waits for the viewer.
- The rules of `ai/CONTRACT.md` "App behaviour summary": a `pending` answer is asked again (one long poll per ask) at
  most `MAX_POLLS` 6 times per request and then stays `pending` with a Retry; `delayed` counts `retry_after_s` down
  inside 1 s..10 min (`DEFAULT_RETRY_MS` 10 when the backend said nothing) and asks once at zero; a running
  transcription is followed every `TRANSCRIPT_POLL_VIEW_MS` 4 s until it is ok and the summary is asked again; a
  `failed` answer with a `reason` offers no Retry; the viewer's Retry asks with `retry: true` (the background calls the
  backend's retry route first and ignores its outcome); a cached answer is drawn only when it is ready
  (`isReadySummary`), so nothing that is not ready is kept. `dispose()` cancels every timer, and a request generation
  makes every late answer of a dropped request a no-op — after `dispose()` the listener is never called again.
- `tests/unit/panelmodel.test.js` (new): 26 cases on a fake source and a fake clock — the two slots' prompt choice, the
  404/400 fallback and no fallback on another status, the cached ready answer and a cached non-ready one, the six-poll
  cap and the Retry flag, the failed answer with and without a reason, the countdown's bounds and its one ask at zero,
  the transcription follow-up (progress, ok, failed, forgotten), the rate-limit count-down and its one ask, the problem
  state's code and status, and the three drop cases (dispose, a card the viewer left, no video).
- Evidence: `sh extension/scripts/check.sh` passes — `npm run lint` clean, `npm test` 152 pass (26 new), the three
  release builds and `web-ext lint` with 0 errors, `check: ok`. No test contacted YouTube or any other service.
- Assumptions: the transcript follow-up uses the one `TRANSCRIPT_POLL_VIEW_MS` 4 s for both slots (the checkpoint names
  that constant only, the TV's separate 20 s panel poll is not carried); the prompt list is read only when the model
  needs it (the glance's fallback, the long slot's default), so a glance with a held summary makes no request at all;
  the model exposes `start`, `retry`, `transcribe`, `dispose`, `getState` and `getPromptKey` — prompt switching of the
  Summary view comes with the panel of a later checkpoint.

## 2026-12-23 (checkpoint e01: typed errors, the Retry call, Retry-After, a cache-only summary read)

- `src/background/client.js`: `HttpError` gains `retryAfterSec`, read from the `Retry-After` header (seconds; absent or
  unparsable is null). `retry(videoId)` posts `/v1/videos/{id}/retry` and answers the backend's plain JSON. A 429 is not
  reported to the error ledger (it is the server's own answer; a test now pins it).
- `src/background/router.js`: every failure leaves `handleMessage` as one `RouterError` with a code of the closed list —
  `not_configured` (no backend stored), `not_paired` (no token stored, or HTTP 401/403), `no_permission` (the backend
  origin not granted, checked with `permissions.contains` through the injected `hasOrigin` only after a network failure),
  `unreachable` (a fetch rejected for another reason), `timeout`, `rate_limited` (429, `retry_after_s` bounded to 1..600,
  default 10), `server` (5xx, with status), `http` (any other status, with status) and `bad_request` (a refused message).
  The `summary` message with `retry: true` calls `client.retry(video_id)` first and ignores its outcome (the contract's
  Retry rule), then asks again. New content messages: `summary.cached` {video_id, prompt} answers the cached ready summary
  or null and makes no network call at all; `options.open` opens the options page and takes no payload.
- `src/background/main.js` injects `hasOrigin` (`permissions.contains` on `<origin>/*`) and `openOptions`
  (`api.js` `openOptionsPage`); `src/shared/api.js`: the failure answer is `{error, code, status, retry_after_s}` and
  `sendMessage` rejects with an Error carrying the same three fields; `src/shared/messages.js`: the two new names join
  the content set; `ai/BROWSER_EXTENSION_PLAN.md`: decision 6's content list gains them.
- Evidence: `sh extension/scripts/check.sh` passes (102 unit tests, `web-ext lint` 0 errors, `check: ok`). New cases in
  `tests/unit/{client,router,messages}.test.js`: the Retry-After parse, the retry call and its plain JSON answer, the
  nine error codes, the permission check only after a network failure, the Retry flow (retry call first, outcome ignored),
  `summary.cached` (cached answer, null, no request) and `options.open`. Assumption: the Error's fields keep the answer
  object's names (`code`, `status`, `retry_after_s`). No test or check contacts YouTube.
## 2026-12-23 (checkpoint e04: the u·tubot host on a live-like watch page, and the screenshot tool)

- `tests/fixtures/site/www/watch-live.html` (new): a hand-written live-like desktop watch page — `ytd-watch-flexy`,
  `#primary` with `#movie_player` and a `video`, the title `h1` inside `ytd-watch-metadata`, the channel link inside
  `#owner`, `#below`, and `#secondary > #secondary-inner > #related` with eight card boxes of realistic title lengths.
  Nothing is copied from YouTube and the page loads no asset. The query switches are read by a small script at the end
  of the page (the fixture server serves the file unchanged): `?dark=1` sets `html[dark]`, `?narrow=1` puts `#secondary`
  below `#primary`, `?bare=1` serves the page without `#secondary` and `#below`. It carries a stand-in set of
  `--yt-spec-*` variables for light and dark, so the host's variable use is exercised.
- `src/content/ui/host.js` (new) and `src/content/ui/styles.css` (new): `mount(anchor)` creates one `utubot-host`
  element with a closed shadow root and inserts it as the first child of the anchor; `unmount()` removes it. When the
  page removes the host, a `MutationObserver` on the anchor puts it back, debounced to at most one restore per 250 ms.
  The collapsed bar shows the brand mark, the name and one `Summarize` button; the chevron collapses and expands the
  body, and the choice is kept in the page's `sessionStorage` under the one key `utubot.host.collapsed`, whose value is
  only `"true"` or `"false"` (the default, written on mount, is collapsed). The DOM is built with `textContent` only.
  Colours follow `html[dark]` — mirrored as the `dark` attribute on the host element — and the page's `--yt-spec-*`
  variables, every one with a fixed fallback. The `Summarize` button is inert until the summary checkpoints wire it;
  the body carries one placeholder line until then.
- Two Firefox findings, both pinned by tests: content scripts cannot reach `adoptedStyleSheets` (the Xray wrapper hides
  it — reading gives `undefined`, writing throws), so `host.js` applies the bundled stylesheet with `adoptedStyleSheets`
  where the browser exposes it and with a `<style>` element in the shadow root otherwise; and headless Firefox keeps a
  134 px strip of browser chrome out of the viewport, so the screenshot tool asks for the difference back and asserts
  the viewport equals the scene size.
- `src/content/main.js`: mounts the host through a temporary selector list (`#primary`, then `body`) that checkpoint
  e08 replaces with the site layer, and keeps the `data-utubot` page mark. In the test variant only, `?utubot-host=off`
  keeps the host off the page — the test hook the screenshot tool's "before" scene uses.
- `build.mjs`: the content bundle gets esbuild's `text` loader for `.css`, so `styles.css` is bundled as text and
  imported by `host.js`.
- Screenshot tool: `--shots` in `tests/e2e/conftest.py` and `tests/e2e/test_shots.py` (new). With the option, each
  scene opens at 1440x900 and 1100x800, light and dark, and writes `docs/screenshots/extension/r1/<scene>-<width>-<theme>.png`;
  without it the eight cases skip. Scenes: `before` (the host hidden through the test hook) and `collapsed`. The tool
  writes all eight combinations; this checkpoint commits the two 1440-light ones (`before-1440-light.png`,
  `collapsed-1440-light.png`) and a run regenerates the rest.
- `tests/e2e/test_host.py` (new): the host mounts once as the first child of `#primary` with a closed shadow root and
  its stylesheet applied; it comes back when removed and the restore waits out the 250 ms window; the dark switch and
  the host's `dark` mirror and palette follow; the narrow and bare switches; the test hook hides the host; the
  sessionStorage key is one boolean and the default is the collapsed state.
- `tests/unit/lint.test.js`: the committed content sources (`src/content/main.js`, `src/content/ui/host.js`) are linted
  with the project config and must come back clean.
- Evidence: `sh extension/scripts/check.sh` passes (85 unit tests, `web-ext lint` 0 errors, `check: ok`);
  `sh extension/scripts/e2e.sh test_host.py test_harness.py` passes (9 tests, `e2e: ok`);
  `sh extension/scripts/e2e.sh --shots test_shots.py` passes (8 shots, `e2e: ok`); the full suite passes with the shots
  skipped (11 passed, 8 skipped); `sh scripts/check.sh --base origin/main` ends `check: pass`. The committed PNGs are
  1440x900 and a pixel check shows the brand colours only in the collapsed scenes. No test contacted YouTube.

## 2026-12-23 (checkpoint e02: the TV's state wording and countdown, and the strings file)

- `src/shared/strings.js` (new): `t(key, ...args)` is the one path to the extension's words. It reads the bundled copy of
  `_locales/en/messages.json`, imported as JSON (`with { type: "json" }`, inlined by esbuild), so the content script, the pages
  and the unit tests all say the same thing. A key the file does not hold comes back as itself; `$1`, `$2` take the arguments
  in order and a placeholder with no argument stays, so a missing argument is visible instead of empty.
- `_locales/en/messages.json`: 35 strings copied word for word from `common/src/main/res/values/utubot_strings.xml` (the
  Android format `%1$d`/`%1$s` becomes `$1`, `%%` becomes `%`, the escaped quote is unescaped), which is every string the
  checkpoint names: the panel's loading, pending and empty lines, Retry, the no-captions and transcribe lines with their
  estimate and hint, Transcribing… with its percent, estimate and both forms, the two retry countdowns, Prompts, the session
  prompt, the source line, Summary, the four connection errors, pairing and test connection. Six strings are new and
  browser-only, for the failure paths a browser has and the TV does not: "Permission was not given", "u·tubot is not allowed to
  run on YouTube" and its "Allow on YouTube" button (decision 9), the plain-http hint (decision 10), "u·tubot was updated:
  reload this page" (an orphaned content script, decision 15) and the cache-only summary read of checkpoint e01. The run's plan
  section "Failure paths" is not in this checkout, so those six are the browser-only failure texts `ai/BROWSER_EXTENSION_PLAN.md`
  already names; a later checkpoint adds or rewords them where the plan says otherwise.
- `src/shared/statetext.js` (new): the port of `UtubotStateText` — `noCaptionsShort`, `noCaptionsLong`, `delayed`, `retryIn`,
  `delayedWithCountdown`, `transcribing` and `transcribeAction` over the panel model's state. What the backend wrote wins: a
  non-blank `message`, else a non-blank `error`, before any of the client's words. No DOM, no extension API.
- `src/shared/countdown.js` (new): the port of `UtubotCountdown` — `createCountdown(listener, { now, setTimer, clearTimer })`
  with `start(seconds)`, `cancel()` and `isRunning()`; the seconds left come from the injected clock against the deadline, so a
  timer that fires late in a background tab reports the truth instead of a drifted count. The real `setTimeout`/`clearTimeout`
  and `Date.now` are the defaults.
- `tests/unit/{strings,statetext,countdown}.test.js` (new): the strings test fails on any `t("…")` key in `src/` that the file
  does not hold and checks every message comes back as the file holds it; the state text test is the port of
  `UtubotStateTextTest` (the server's words first, the blank-message cases, the countdown in seconds then minutes, the estimate
  forms); the countdown test drives a fake clock and timer (ticks, done, cancel, a restart dropping the running one, a late
  timer).
- `eslint.config.js`: `ecmaVersion` 2024 → 2025, so the JSON import attribute parses.
- Evidence: `sh extension/scripts/check.sh` passes — `npm run lint` clean, `npm test` 108 pass (24 new), the three release
  builds and `web-ext lint` with 0 errors, `check: ok`. The bundled modules were also built with esbuild on their own and run:
  the JSON is inlined, no Node builtin is pulled in, and `t("utubot_panel_retry_in_seconds", 42)` gives "Retrying in 42 s". No
  test contacted YouTube or any other service.
## 2026-12-23 (checkpoint e00: the baseline — one check script, one e2e script, the R1 description)

- `scripts/check.sh` (new): the one fixed check command — `npm ci`, `npm run lint`, `npm test`, the three release builds
  (`firefox-unlisted`, `firefox-test`, `chromium`) and `npx web-ext lint --source-dir dist/firefox-unlisted --self-hosted`
  (0 errors). It stops at the first failure and its last line is `check: ok`.
- `scripts/e2e.sh` (new): the one fixed end-to-end command — it builds `firefox-test` (installing the npm dependencies only
  when `node_modules` is missing; `check.sh` always runs `npm ci`), runs `uv sync --frozen` and `python3 download_tools.py`
  in `tests/e2e`, then `uv run pytest -q` with the arguments it was given. The arguments go to pytest unchanged: `--shots`
  passes through and is used from checkpoint e04 on. The suite runs behind the refusing proxy exactly as `conftest.py` sets
  it up. It stops at the first failure and its last line is `e2e: ok`. These two scripts are the fixed pair every later
  checkpoint of plan run 13 runs (`docs/development.md`, "Extension build and tests").
- `manifest.base.json`: the description is now the R1 truth — "u·tubot on YouTube in the browser: on-demand summaries of the
  video you watch, from your own u·tubot server."; `tests/unit/manifest.test.js` pins it for every variant.
- `tests/e2e/tools.lock` unchanged: both pinned downloads are alive and their SHA-256 verified at download time (Firefox
  `140.4.0esr`, geckodriver `0.36.0`), so no re-pin was needed.
- Evidence: the baseline is proven on commit `7ca129121` (today's main). Host versions: node v22.23.2, npm 10.9.8,
  Python 3.12.3, uv 0.12.1, pytest 9.2.0, selenium 4.54.0. `sh extension/scripts/check.sh` passes (84 unit tests,
  `web-ext lint` 0 errors, `check: ok`); `sh extension/scripts/e2e.sh test_harness.py test_refusing_proxy.py` passes
  (4 tests, `e2e: ok`). `run-offline.sh` does not work on this host: `unshare --net` is denied (`Operation not permitted`),
  as on 24 Nov; here and in CI the suite runs behind the proxy guard outside the namespace. No test contacted YouTube.

## 2026-12-01 (cut-model: a model a cut builds with, parity)

- A cut can now build on a model the viewer picks. `shared/models.js` parses the `GET /v1/videos/{id}/cuts` `models` list
  (`{id,label,local,default}`, the local one first) and the cut document's `model`; `background/client.js` `requestCut` sends an
  optional `model` in the body and the `x-session-id` header; `background/router.js` `cuts.request` uses the viewer's `cuts_model`
  setting as the default (an explicit `payload.model` overrides it) and makes one `x-session-id` per video; `background/cache.js`
  keeps that id in `storage.session` (cleared on a backend/token change); `background/settings.js` stores `cuts_model` (a model
  alias or null, a wrong type dropped). The extension and the TV app both carry one `x-session-id` per video on every cut model call.
- `ai/BROWSER_EXTENSION_PLAN.md`: the `cut-model` parity row (section 3) describes the "Cut" tab / chip-model segment, the model on a
  ready or failed cut, and the per-video `x-session-id`. The cut-picker UI is later work, so this is the parity box for the feature.
- Evidence: extension `npm run lint` clean, `npm test` (67 pass, new cases in `tests/unit/models.test.js`, `client.test.js` and
  `router.test.js` for the `models` list, the cut `model`, the `x-session-id` header and the `cuts_model` default); backend
  `ruff check` clean and `pytest -q` (2122 pass; the one `test_status_version` failure is a test-ordering flake that passes in
  isolation and is unrelated to the wire). No test or check contacts YouTube; no host, token or key in the tree.

## 2026-11-27 (assess: send channel and video context, issue #243)

- The assess request now carries the optional context of `ai/CONTRACT.md` (`VideoMeta`): `is_subscribed`, `upload_date`, `likes`,
  `dislikes`, `subscriber_count`, `channel_description`, `channel_titles`. `shared/meta.js` `videoToJson` adds each only where the
  meta exposes it and omits it otherwise, so an unknown signal never reads as a negative (`is_subscribed` is sent only when true,
  like the TV's `UtubotMeta`); a "1.2M" count the reader has not parsed is dropped rather than sent as `0`. The backend still fills
  the channel's usual titles itself from what it has seen.
- `ai/BROWSER_EXTENSION_PLAN.md`: decision 16 and the `assess-switch` parity row now say the extension sends the same context where
  the page or the signed-in user's subscription list exposes it, each omitted when not found. No `ai/CONTRACT.md` edit: the fields
  were already part of `VideoMeta`, so the wire is unchanged.
- Evidence: extension `npm run lint` clean, `npm test` (63 pass, new `tests/unit/meta.test.js` and the assess-context client case),
  the five builds, `web-ext lint` on the three Firefox variants (0 errors with `--self-hosted`); `scripts/utubot_ci_changes.py parity`
  ok. No test or check contacts YouTube.

## 2026-11-26 (error ledger, issue #206)

- `createClient(..., { reportFailures: true })` (the router) reports the extension's own transport and 5xx failures to `POST /v1/ledger`, throttled to one per message a minute and ten a minute (`createFailureThrottle`). Unit tests in `tests/unit/client.test.js`.

## 2026-11-26 (round 1 fix: the spoken cut description parity box)

- The spoken cut description (the TV's "Describe by voice…") is TV only: the extension has a keyboard and takes the description
  itself (`POST .../cuts {"prompt"}`), exactly as the `cut-qr` row's "Describe here". Its row in the plan's parity matrix (row `cut-speech`) says so
  and points at `POST /v1/speech`, so a change to the TV-side speech feature needs no PR parity box.
- Evidence: `scripts/utubot_ci_changes.py parity` passes with the plan touched and fails without it; backend `ruff check`/`format
  --check` clean and `pytest -q` (1403 pass); `./gradlew :common:testStutubotDebugUnitTest` (the speech client, probe and WAV
  tests) and `:smarttubetv:compileStutubotDebugJavaWithJavac`; extension `npm run lint`, `npm test` (56 pass), the five builds,
  `web-ext lint` on the three Firefox variants (0 errors) and the e2e suite (4 pass) on loopback behind the refusing proxy.

## 2026-11-25 (checkpoints 0-3: third fix round, the red CI)

- Both `Install ffmpeg` steps of `.github/workflows/utubot-ci.yml` (`backend` and `extension`) skip when the runner already has
  ffmpeg and otherwise refresh the apt index first. The stale runner index asked the mirror for a removed libssh version, which
  made both jobs red before any test ran; the backend step now carries the owner's `main` fix unchanged, so a sync merges it
  cleanly, and the extension step has the same guard.
- `ai-backend/tests/test_ci_changes.py`: a test reads the workflow and requires every ffmpeg step to start with
  `command -v ffmpeg ||` and to contain `sudo apt-get update -qq`; the test fails on the old lines.
- Evidence: `ruff check`/`format --check`, `pytest tests/test_ci_changes.py` (30 pass) and `pytest tests/test_emulator_mock.py`;
  `npm run lint`, `npm test` (55 pass), all five builds, `web-ext lint` on the three Firefox variants (0 errors); the e2e suite
  (4 pass) on loopback behind the refusing proxy in the pinned Firefox. The full backend run has 1089 pass and 3 failures that
  only this host's unreadable `/var/lib/utubot/users.toml` causes in the example-config tests; the CI runner has no such path.

## 2026-11-25 (checkpoints 0-3: second review round, fixes)

- `src/shared/messages.js`: a content script may call the names both sets share (`settings.read`, `prompts.list`); only a
  non-shared page name still needs an extension page. The test fixture sender is now a parsed URL whose `hostname` is exactly
  `127.0.0.1`, so `127.0.0.10` and `127.0.0.1.evil` are refused; `messages.test.js` covers the positive and negative cases and
  `router.test.js` calls the shared page names from the content side.
- `src/shared/models.js`: parsers return plain data only; the `is*`, `allPrompts`, `first` and `find` helpers were moved to
  exported `revive*` functions (and a `revive(type, value)` map) that attach them as non-enumerable properties on the receiving
  side. The cache and the runtime message boundary now carry JSON-safe values, and `models.test.js` checks every parser through
  `structuredClone` and JSON. `router.test.js` uses structured-clone storage, so a leak of a function fails, and revives a cached
  summary after a fresh router load.
- `tests/e2e/refusing_proxy.py`: `HEAD`, `OPTIONS` and `PATCH` are recorded and refused like the other methods; the new proxy
  test covers every method.
- `scripts/utubot_ci_changes.py`: a push whose `before` is the zero SHA returns an unknown file list (`None`), so every test job
  runs instead of being skipped; `test_ci_changes.py` covers the zero-before case directly.
- Evidence: `npm run lint`, `npm test` (55 pass), the five builds; `uv run pytest -q test_refusing_proxy.py` (2 pass);
  `ruff check`/`format --check` and `pytest tests/test_ci_changes.py` (29 pass). The Selenium harness was not started here because
  the pinned Firefox and geckodriver were not downloaded in this checkout.

## 2026-11-25 (checkpoints 0-3: first review round, fixes)

- `src/background/setup.js`: `isPrivateHost`, `hostPart` (`resolveUrl`) and `originOf` strip the brackets of an IPv6 host
  literal before comparing or matching it, and put them back when the address is written into a URL, like the TV's
  `UtubotSetup.hostOf`. `[::1]:8790`, `[fd00::1]` and `[FE80::1]` are private; `[2001:db8::1]` stays public. A test covers
  `resolveUrl`, `parseSetup`, `originOf` and `requireUrl` with bracketed addresses.
- `scripts/utubot_ci_changes.py`: a failed `gh` listing no longer fails `classify`. `gh_lines_or_none` returns `None` and the
  run falls back to the inline script's defaults: both test jobs run, release only through its own decisions, and a failed
  tag listing means "no tag yet", so a version bump is not lost. `parity` needs the list, so it still fails closed with its
  own message. Tests run a failing `gh` first on `PATH` for a pull request, a push and the parity check.
- `scripts/emulator_mock_backend.py`: `do_DELETE` records the request and honours the hold with the other methods, so
  `DELETE /v1/cut-requests/<id>` shows in `/__mock/requests` and `__mock/hold` delays it. `test_emulator_mock.py` fails on the
  old code.
- `extension/assets/icons/`: the three PNGs are now rendered from `assets/brand/utubot-symbol.svg` by `assets/brand/render.py`
  (new `EXTENSION_ICONS` targets at the manifest's 48, 96 and 128), and `tests/unit/icons.test.js` decodes them to check the
  manifest paths, the square transparent canvas and the two brand colours against the symbol.
- Evidence: `npm run lint`, `npm test` (49 pass), the five builds; `ruff check`/`format --check` and
  `pytest tests/test_ci_changes.py tests/test_emulator_mock.py` (40 pass). `render.py` itself was run from a scratch venv with
  cairosvg (no system install here) and rewrote the icons identically.

## 2026-11-24 (checkpoints 0-3: review pass and fixes)

- Checked every Done When of checkpoints 0, 1, 2 and 3 against the plan on `main`. The skeleton, classifiers, mock controls,
  background core and e2e harness are the first pass of `conduktor/UTB-7`; this pass keeps them and closes the gaps found.
- `manifest.base.json`: `content_security_policy.extension_pages = "script-src 'self'; object-src 'self'"` on every variant, so
  plain-http private servers are not upgraded (decision 10). Manifest tests also assert release variants carry no fixture/loopback
  strings and that the CSP has no `upgrade-insecure-requests`.
- `src/background/client.js`: a backend-bound call without a token throws `No token` before `fetch`; `auth.js` gained
  `isUnderBackend` for the scope check. Caption files outside the backend still need no token. `tests/unit/client.test.js` covers
  both; `tests/unit/e2e.test.js` now names every `user.js` service group of section 6.
- `scripts/emulator_mock_backend.py`: removed a stray `DELETE /v1/prompts/default` branch that read an undefined body (the plan
  names only `PUT`); the mock test adds the `panel=400` answer. `ai-backend/tests/test_ci_changes.py` and `test_emulator_mock.py`
  were reformatted and the unused import removed so `ruff check` and `ruff format --check` pass in CI.
- `scripts/utubot_ci_changes.py`: the parity rule matches u-tubot code at the module root too (`common/utubot/`,
  `smarttubetv/utubot/`), as the plan's `common/**/utubot/**` says, with a unit test. `docs/development.md` runs
  `./run-offline.sh` from the e2e directory.
- Evidence: `npm run lint`, `npm test` (45 pass), all five builds, `web-ext lint` on the three Firefox variants (0 errors);
  `ruff check`/`format --check`, `pytest tests/test_ci_changes.py tests/test_emulator_mock.py` (35 pass); the e2e suite (3 pass)
  behind the refusing proxy in the pinned Firefox. A deliberate probe fetched `refused.example.invalid` through Firefox; the final
  guard failed and printed that host (probe then removed), so a host-leaking session cannot pass. `run-offline.sh` is still not
  runnable here (`unshare --net` and bubblewrap are denied, `Operation not permitted`); CI's proxy guard is the offline check and
  the namespace run stays with the owner host.

## 2026-11-24 (checkpoint 2: background core)

- `src/background/client.js` calls every endpoint of the plan's section 1 with the contract's methods, paths, query fields
  (title, channel, duration_s on insight/summary/transcribe; is_live too on cut requests), `credentials: "omit"` and
  `cache: "no-store"` on every request. `auth.js` scopes the bearer header to the stored backend's scheme, host, port and path;
  `setup.js` resolves the typed address and the setup file, with http for private hosts only; `settings.js` keeps the TV's
  defaults and keys.
- `src/background/router.js`: the two message sets of decision 6, sender checks (extension pages for the page set; YouTube or the
  test fixture for content), video id validation, and a stateless executor: connection and settings from `storage.local`, the
  verdict/summary/captions caches and the one-shot open requests in `storage.session`, no state in memory. `cache.js` clears the
  session caches on a backend or token change. `main.js` wires the router to the real API and opens the options page on install.
- `src/shared/models.js`, `meta.js`, `messages.js`: the contract's parsers and the message sets. `tests/unit/{auth,setup,client,
  messages,router}.test.js`: the ported setup and client cases, every endpoint's method/path/query, the credentials and auth
  scoping, the sender and video-id checks and a fresh router load.

## 2026-11-24 (checkpoint 1: mock backend controls)

- `scripts/emulator_mock_backend.py`: every control of the plan's section 8, added at once: the request log (`/__mock/requests` and
  its `clear=1`), `OPTIONS` 405 (logged), `--host` and `--user`, `/__mock/setup?backend=`, `/__mock/hold`, `/__mock/assess`
  (per-video verdict, delay, failure), the panel prompt's status and a `reason` on a failed answer, the prompt writes and
  `/v1/processed` with its `items|empty|fail` switch. The existing defaults are unchanged.
- `ai-backend/tests/test_emulator_mock.py`: one test per control plus a replay of the existing defaults, started on two loopback
  addresses with `--base`. `docs/development.md` ("Mock backend controls") lists them for the extension.

## 2026-11-24 (checkpoint 0: skeleton and CI)

- `extension/` skeleton: the base, Firefox and Chromium manifests and the five variants of `build.mjs`; `src/shared/api.js`,
  the only module touching the extension API, with the eslint rules that forbid it elsewhere and forbid `window`/`document`
  under `src/background/` and HTML string insertion everywhere; empty background and content scripts; the page and locale
  stubs; icons, `AGENTS.md` (with the licence rule), `THIRD_PARTY.md` and this devlog.
- Change classification moved from the CI workflow into `scripts/utubot_ci_changes.py` (`backend`, `app`, `release`,
  `extension`, `extension_release`), with its `parity` and `ci-green` commands; `ai-backend/tests/test_ci_changes.py` covers the
  classifier, the parity box and the green-run rule. `NON_APP` now includes `extension/`, and the backend job runs for the new
  script and the mock backend.
- `utubot-ci.yml`: the `changes` job runs the script and the new `extension` job lints, unit-tests, builds all five variants and
  runs `web-ext lint` on the Firefox variants. `.github/workflows/utubot-parity.yml`: the `parity-box` job with the
  `pull_request` triggers of the plan.

## 2026-11-24 (checkpoint 3: e2e harness)

- `tests/e2e/`: `fixture_server.py` (the page fixtures on `127.0.0.1`), `refusing_proxy.py` (records method and host, answers 502,
  `/__log`), `download_tools.py` with `tools.lock` (Firefox `140.4.0esr` and geckodriver `0.36.0`, source URL and SHA-256), `user.js`
  (the named service groups, the proxy and its three loopback exemptions, the auto-grant permission preference), `pyproject.toml`
  with `uv.lock`, `conftest.py` (mock on `127.0.0.2`/`127.0.0.3`, fixture server, proxy, Firefox profile and temporary add-on,
  extension UUID from the profile's `prefs.js`), `run-offline.sh` and the one trivial test of section 6's table; `tests/unit/e2e.test.js`
  checks the groups and the lock format.
- The suite: the test variant marks the `127.0.0.1` fixture, an optional permission for `http://127.0.0.2/*` is granted by a click
  with the auto-grant preference, and the background answers `health` from the mock there. `test_refusing_proxy.py` proves a request to
  a non-loopback name is recorded and refused; `test_zz_the_refusing_proxy_recorded_nothing` runs last and fails when the session
  contacted any host.
- Fixes found by the guard: the background/content bundles were ESM and content scripts may not be modules, so both are IIFE bundles
  and only page scripts stay ESM; the remote-settings dummy server must be exactly `data:,#remote-settings-dummy/v1` and Firefox's
  test mode (`MOZ_DISABLE_NONLOCAL_CONNECTIONS=1`) makes it skip. Firefox reported `content-signature-2.cdn.mozilla.net`,
  `firefox-settings-attachments.cdn.mozilla.net` and `firefox.settings.services.mozilla.com` through the proxy before the fix; after it
  the final check passes.
- `run-offline.sh` was not executed in this environment: `unshare --net`, user-namespace mapping and bubblewrap's loopback setup are
  all denied (`Operation not permitted`), and sudo needs a password. The suite itself passed locally only behind the proxy guard,
  outside the required namespace; the namespace run remains to be done where the capability exists (owner host or CI's guard).
  `.github/workflows/utubot-ci.yml`'s `extension` job now installs the e2e dependencies, downloads the pinned tools (its only network
  step) and runs the suite; `docs/development.md` has the recipe.
