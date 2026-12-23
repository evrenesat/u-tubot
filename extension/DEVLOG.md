# u·tubot browser extension devlog

## 2026-12-23 (checkpoint e07: the update address from the environment, a release script with a dry run)

- `build.mjs`: the constant that pointed at a `raw.githubusercontent.com` branch (which never existed; GitHub is only a mirror
  now) is gone. `firefox-unlisted` takes `gecko.update_url` from `UTUBOT_EXT_UPDATE_URL`, which must be an https URL (anything
  else is an error); without the variable the build has no update URL and prints one warning line — a hand-loaded development
  build. No server name is in the tree.
- `scripts/release.mjs` (new): `--dry-run`, `--out DIR`, `--publish-dir DIR`. It reads `version`, refuses without
  `UTUBOT_EXT_UPDATE_URL`, builds `firefox-unlisted`, runs `web-ext lint` (0 errors) and, unless `--dry-run`, signs with the
  web-ext library on the `unlisted` channel — keys from `AMO_JWT_ISSUER` and `AMO_JWT_SECRET` in the environment only, never an
  argument, never a file, never printed, 15 minute approval timeout. The package is `u-tubot-<version>.xpi`; the out directory
  gets `SHA256SUMS` and `updates.json` (`update_link` is the update address with `updates.json` replaced by the file name,
  `update_hash` is `sha256:<hex>`, `strict_min_version` comes from the built manifest). `--publish-dir` copies the package
  first and `updates.json` last, each through a temporary name and a rename, keeping the five newest packages. A dry run puts
  the unsigned zip in place of the package and sends nothing; missing keys without it end with exit code 2 and the line
  `Signing keys are not in the environment; nothing was signed`. Decided where the plan left it open: the refusal without the
  update address is exit code 1 (only the missing keys are 2), `SHA256SUMS` covers the package alone, and `--publish-dir`
  copies the package and `updates.json` only.
- `tests/unit/release.test.js` (new): the options, the package name, the update link, the `updates.json` shape, the SHA-256,
  the keys from the environment only, the temporary-name-and-rename publish, the five newest packages, and the two refusals
  (no update address, no keys). `tests/unit/manifest.test.js`: the update URL now comes from the environment, must be https,
  and the listed variant never carries one.
- `.gitignore`: `release/` joins `dist/` and `web-ext-artifacts/`; `package.json` gains `npm run release`.
  `docs/development.md` ("Releasing the extension") has the two commands and the environment variables.
- Evidence: `sh extension/scripts/check.sh` passes (95 unit tests, `web-ext lint` 0 errors, `check: ok`);
  `UTUBOT_EXT_UPDATE_URL=https://updates.example.invalid/ext/updates.json node scripts/release.mjs --dry-run --out release/dry`
  exits 0 and leaves a non-empty `updates.json` and `SHA256SUMS` beside `u-tubot-0.1.0.xpi`; publishing six dry runs in a row
  keeps five packages and `updates.json`. No test or run contacts a real service; no key is in the tree.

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
