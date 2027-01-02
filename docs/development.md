# Development

## Layout

```
ai-backend/   Python backend (own README, AGENTS.md, tests)
realtime/     Go live server of voice control (own README, AGENTS.md, DEVLOG.md, tests)
ai/           CONTRACT.md (wire contract, setup file), ENGINE_CLAIM_CONTRACT.md (claim service wire contract),
              CUT_MODES_PLAN.md (director's-cut modes), APP_INTEGRATION.md (touched upstream files), FORK_SURVEY.md
common/       Android library; AI code in .../common/utubot/
smarttubetv/  Android app; panel code in .../tv/utubot/
docs/         user documentation
assets/brand/ SVG sources of the symbol, banner and wordmark; render.py makes the PNGs
```

The rest is Electric Eel (a fork of SmartTube). Keep AI code in the `utubot` packages and hooks in upstream files small; every
hook is listed in [../ai/APP_INTEGRATION.md](../ai/APP_INTEGRATION.md).

## Backend

```sh
cd ai-backend
uv sync                              # --extra asr / --extra diarization are optional
uv run pytest -q && uv run ruff check && uv run ruff format --check
uv run utubot serve
```

Tests use an in-process mock OpenAI-compatible server (`tests/mock_openai.py`) and a fake transcript fetcher; no network. HQ caption
tests call `ffmpeg`. Rules for contributors are in `ai-backend/AGENTS.md` (tunables in `config.py` and `config.example.toml`,
contract changes together with `ai/CONTRACT.md`).

### Offline mode: a backend that never reaches YouTube

Live YouTube checks: never poll or run a series from p100 or the server; at most 3 videos, once, minutes apart, and stop at the first 429 (the home address is shared with the owner's TV server).

Tests, the emulator and E2E runs must not touch YouTube (owner rule, `AGENTS.md`). The real backend has an offline dev-proxy mode for
that: every request to YouTube is refused before it is made, and answers come from what the server has locally — cached transcripts
and metadata, recorded fixtures ("cassettes", `ai-backend/fixtures/youtube/`) and the media archive (recorded audio and video).

```sh
cd ai-backend
UTUBOT_CONFIG=config.dev.toml uv run utubot serve      # config.dev.toml: [youtube] offline = true
```

A minimal dev config only needs its own data dir and the flag:

```toml
[server]
data_dir = "temp/dev-data"

[youtube]
offline = true
```

Recorded fixtures replay real YouTube answers (yt-dlp metadata, the player answer and the caption track) without the network. `utubot_demo.json` is a
hand-written demo cassette; the owner records real ones — the one command that reaches YouTube, run by hand only:

```sh
uv run utubot youtube-record VIDEO_ID [--lang en] [--note "why this video"]
```

Cassettes carry no URLs at all (signed tokens can hide in URL paths too): the recorder replaces every URL with a `<url>` placeholder
before writing, and `test_youtube_fixtures.py` checks every committed cassette for URL, signature and cookie text. Recorded media
(audio, video) is large and lives in the media archive (`[archive] path`, empty: `<data dir>/archive`), never in git; the owner
adds it with `utubot media import VIDEO_ID FILE [--kind audio|video]` (no network). In offline mode `OfflineDownloader` replays
the archived audio or video instead of downloading, and an unrecorded video raises `offline` with a clear message — no request
leaves the machine. An offline miss is not remembered as a failure: record the cassette or import the media (or turn offline off)
and the video is fetched normally again. Point the emulator or the E2E run at this backend instead of `scripts/emulator_mock_backend.py`
when you want the real routes; the mock script stays the lighter stand-in for panel checks.

### Tests without YouTube: the guard and recorded fixtures

`ai-backend/tests/conftest.py` runs an autouse fixture for every test. It refuses any request to `youtube.com`, `youtu.be`,
`googlevideo.com`, `ytimg.com` and `youtube-nocookie.com` (and their subdomains) at three points: the yt-dlp `YoutubeDL`
methods `extract_info`, `download`, `urlopen` and `process_ie_result`; the httpx sync and async transports; and name resolution
(`socket.getaddrinfo` and `socket.gethostbyname`). Each refusal is recorded in `VIOLATIONS`, so the test errors at teardown even
when the code under test caught the error (a broad `except` cannot hide it). The fixture swaps in a fresh list for each test under a
lock, and a guard keeps the list of the test that installed it, so a background thread that outlives its test cannot record into the
next one. A guard self-test that provokes refusals on purpose calls `expect_refusals()` to drop them. The guard does not see raw IP
literals, subprocesses such as an `ffmpeg -i <url>`, or a stand-in `yt_dlp.YoutubeDL` a test installs itself, so keep those out of tests.

To test code that fetches a video, use a stand-in, not the network:

- Caption and metadata fetches: the `fetcher` fixture (`tests/conftest.py`, `FakeFetcher`), or `OfflineYoutubeFetcher` over a
  cassette written with `save_cassette(tmp_path, VID, info, track)` (see `tests/test_caption_words.py`).
- Audio and video downloads: a fake `downloader` passed to `create_app`, as the `env` fixture does.
- yt-dlp itself: monkeypatch `pipeline_mod.yt_dlp.YoutubeDL` with a class that runs the match filter and hooks (see `tests/test_media.py`).

A test that must replay a recorded cassette through a transport that does touch a YouTube host opts out of the guard for that
test only, with `@pytest.mark.youtube_fixture` (registered in `ai-backend/pyproject.toml`); `test_network_guard.py` covers that
opt-out and checks the guard is back in the next test. The cassettes in
`ai-backend/fixtures/youtube/` need no opt-out because the replay path makes no request. Recording a cassette
(`utubot youtube-record`) stays an owner action, run by hand.

The web UI (`ai-backend/src/utubot/web/`) is plain HTML, CSS and ES modules served as they are: edit, reload, no build. To look at it
without a real LLM or YouTube, run `uv run python tests/webui_demo.py temp/webui-demo [PORT]` (mock LLM, canned data, owner password in
its first output line) and, for the screenshots in `docs/screenshots/webui/`,
`NODE_PATH=<dir with playwright> node docs/screenshots/webui/capture.cjs http://127.0.0.1:8791 docs/screenshots/webui`
(Playwright with Chromium; the script also fails on console errors and sideways scrolling at 360 px).
The stand view pictures in `docs/screenshots/phone-stand/` come from the same demo server with
`NODE_PATH=<dir with playwright> node docs/screenshots/phone-stand/capture.cjs http://127.0.0.1:8791 docs/screenshots/phone-stand`:
it pins the screen and research replies through `page.route` (nothing leaves for a third host), enters the stand with
`window.utubotPhone.setStand(true)` and checks the block fits 70 % of the screen, the spoiler's markdown never reaches
the stand, and the block moved between two pictures 10 s apart.
The read-aloud selector of a plain browser tab is pictured in `docs/screenshots/phone-hear/` by the same kind of script
(`docs/screenshots/phone-hear/capture.cjs`): it answers every `/v1` call itself, checks the row is built only without
`UtubotNative.startVoice`, that a pick marks and sticks, and that nothing overflows at 1440 and 390 px.
These browser scripts stop themselves: the whole run is budgeted below the shell timeout
(`BROWSER_BUDGET_MS`, default 90 s — give the shell a longer timeout), and SIGTERM/SIGINT close the
browser before exiting, so a killed run never leaves an orphaned headless Chromium behind.
`scripts/webui_cuts_check.cjs` (the director's-cuts check) also resets the demo's cut knobs at the
start and builds on per-run video ids, so it can be rerun after a killed run without a fresh demo. It
stubs `getUserMedia` and `MediaRecorder` with a fake webm blob, so the cut sheet's Speak → Stop walks
the real `POST /v1/speech` route without a microphone: the mock LLM's transcription text lands in the
description box, editable, and the request stays waiting (nothing is sent automatically). It also
forces a redraw mid-recording, then taps Build and leaves the sheet mid-recording: those cancel paths
must release the fake track and send no `/v1/speech` POST. It also holds `getUserMedia` open (a slow
permission prompt) to prove the acquisition window: the mic is disabled while it is open, cancelling
before it resolves stops the late stream instead of recording it, and a double tap starts one
acquisition. It also saves a description as a preset (the sheet's chip and the Cuts tab's list, then
Delete), and feeds the service worker a `POST /shared` carrying a YouTube link: the manifest's Share
target, the worker's redirect and the waiting request that opens all have to line up. A held upload
plus a failed Build covers the window where a cancelled recording must keep the mic disabled; the
per-run nonce is five base36 digits so a rerun over a dirtied demo uses new video ids.

## Android app

Needs JDK 25, the Android SDK (platform 37, build-tools 30.0.3, NDK 30.0.16248370) and two sibling checkouts next to this repository:

```
parent/
  u-tubot/          this repository
  SharedModules/    https://github.com/cygnusx-1-org/SharedModules   (CI pins the commit)
  MediaServiceCore/ https://github.com/cygnusx-1-org/MediaServiceCore
```

```sh
export JAVA_HOME=/path/to/jdk-25 ANDROID_HOME=/path/to/android-sdk
./gradlew :common:testStutubotDebugUnitTest :smarttubetv:assembleStutubotDebug
```

Debug APKs: `smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_<version>_<abi>.apk`. The flavor is `stutubot`, application id
`dev.utubot.tv`. Other flavors (`stbeta`, `ststable`) are Electric Eel's and must keep working.

A preview build installs beside the release app instead of replacing it: `./gradlew :smarttubetv:assembleStutubotDebug -PappIdSuffix=.preview
-PutubotVersionName=<series>.<patch>-<suffix>` gives the application id `dev.utubot.tv.preview` and the file
`u-tubot_<version>_preview_<abi>.apk`, which the release scripts refuse, so a preview can never be published as a release. The suffix reaches the search
provider's authority too (`dev.utubot.tv.preview`), the one install-time identifier the two apps must not share: the release app's authority is
`dev.utubot.tv` instead of the SmartTube `org.smarttube` literal the two would otherwise both declare, which Android refuses (conflicting provider) and
which collided with any SmartTube-family app on the device as well. The version name must start with
`<major>.<minor>.<patch>` (`utubotVersionCodeOf` derives the code from it, `UTUBOT_VERSION_CODE` sets it), and an `appIdSuffix` that is not a leading dot followed
by letters, digits and dots stops the build.

What a preview of a branch would get — its version name, its version code and the two APK names per ABI, without building anything — is
`scripts/utubot-preview --plan <branch> [--pr N] [--installed-patch N]`; the version goes one above the newest release tag and, when
`--installed-patch` names the patch a TV already carries, above that too. The build and install pipeline around it is
"Preview build of a branch" below.

An end-to-end test (`UtubotBackendE2eTest`) runs against a real backend when `UTUBOT_E2E_URL` and `UTUBOT_E2E_CODE` are set. Run that
backend in offline mode (above) so the E2E run cannot reach YouTube either; unknown videos then answer `offline` instead of a fetch.

### Checking the TV app on an emulator

The panel, the Summary view and the updates are checked on an Android TV emulator (`-no-window -no-audio -memory 2048 -cores 2`) with
`scripts/emulator_mock_backend.py`, which stands in for the backend (summaries in every state, transcripts, `/app/update.json`). Its
`/__mock/set` URL picks the state, including the server's own wording (`message`, `estimate`, `retry_after`) and `auto_transcribe`, the
automatic policy that starts a transcription itself (see the script's header).
The mock serves the version history around `0.3.0-dev`, the version a debug build installs.
Unit tests cover the logic (`UtubotPanelModelTest`, `PanelCoordinatorTest`, `UtubotPanelControllerTest`, ...); the emulator shows what
they can't: the real skins, focus and the framework's own refocusing.

Run the emulator as a non-root user: it crashes (SIGSEGV) when started as root. Create the AVDs once with the installed system image
and start one in the background. One emulator runs at a time on a host: every start takes `/tmp/utubot-emulator.lock` with `flock -n` on a
read-only fd, so a start that finds it held fails at once instead of racing the holder for memory. The happy-path suite and the release gate take the
same lock; the gate used to wait for "no qemu process" (`pgrep`) and a worker's emulator could start inside that window, which is the
20 Dec gate failure (UTB-1272). The lock is never opened for writing: with `fs.protected_regular=2` on a shared `/tmp`, an open with
`O_CREAT` or for writing of a regular file another non-root uid owns is refused, so `flock PATH …` and `exec 9>PATH` answer
"Permission denied" to whichever uid did not create the file — a worker's file locks the root gate out. `flock(2)` on a read-only fd
needs no write permission and takes the same lock for every uid. A missing lock file is created world read-write (0666), so the uid
that creates it first locks nobody out of the one emulator of the host (UTB-1300, UTB-1302):

```sh
avdmanager create avd -n tv -k "system-images;android-34;android-tv;x86" -b x86
. scripts/happy_path/emulator_up.sh    # hp_emu_lock: the lock file 0666 when missing, opened read-only on fd 9
( hp_emu_lock && exec emulator -avd tv -port 5554 -no-window -no-audio -memory 2048 -cores 2 ) &
```

Wait for `Boot completed` in the emulator log and `adb -s emulator-5554 devices` to list `emulator-5554`; the first cold boot of a fresh
AVD can crash after `Boot completed`, in which case start it again (the second boot succeeds). Then:

```sh
python3 scripts/emulator_mock_backend.py --port 18790 --static temp/update &    # temp/ is ignored by git
adb -s emulator-5554 install -r smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_<ver>_x86.apk
adb -s emulator-5554 shell run-as dev.utubot.tv sh -c 'cat > shared_prefs/utubot_settings.xml' < prefs.xml   # url, token, summary_panel
adb -s emulator-5554 shell input keyevent KEYCODE_INFO                                                      # D-pad and Info
adb -s emulator-5554 exec-out screencap -p > shot.png ; adb -s emulator-5554 shell uiautomator dump
```

`prefs.xml` is the `utubot_settings` preference file: `url` (`http://10.0.2.2:18790`), `token`, `summary_panel` true. Use `-s emulator-5554`
on every `adb` call. Skins: *Settings, User interface, Skins*; check Classic and Modern. `uiautomator dump` leaves out views that are
not visible to the user, which is how an invisible grid shows: `modern_browse_content` without children.
For an update, serve an `update.json` with a higher version (`downloadUrlList_x86` next to `downloadUrlList`) and an APK built with
`-PutubotVersionName=0.9.0`.

A wider, denser screen checks the tablet layout the same way. Create the AVD, then set the display in its `config.ini`
(`~/.android/avd/tablet.avd/config.ini`; `avdmanager` has no display options):

```sh
avdmanager create avd -n tablet -k "system-images;android-34;android-tv;x86" -b x86
```

```ini
hw.lcd.width = 1920
hw.lcd.height = 1200
hw.lcd.density = 240
hw.screen = multi-touch
```

Then start it on its own port and use `-s emulator-5556` on the `adb` calls above:

```sh
. scripts/happy_path/emulator_up.sh
( hp_emu_lock && exec emulator -avd tablet -port 5556 -no-window -no-audio -memory 2048 -cores 2 ) &
adb -s emulator-5556 shell wm density 240
```

That is a 10.1" tablet (1920×1200 at 240 dpi, multi-touch). The Android TV framework maps the emulator's physical 240 dpi to a density by the display
diagonal (329 on 1920×1200), so `wm density 240` sets the override the app draws at and the tablet layout sees 240 dpi.

### Mock backend controls

`scripts/emulator_mock_backend.py` answers the extension's and the TV's calls from the same state. Beside the state URLs above, the
extension's tests use these controls (all are local, no real service is contacted):

| Control | Answer |
|---|---|
| `--host ADDRESS` (repeatable, default `0.0.0.0`) | listens on each address; the extension's e2e passes `127.0.0.2` and `127.0.0.3`, two origins of the same server |
| `--user NAME` (default `emu`) | `POST /v1/pair` and `GET /v1/me` answer that user |
| `GET /__mock/requests[?clear=1]` | the logged requests: `method`, `path`, `query`, and whether `authorization`, `cookie` or `origin` was present (never a header value); `/__mock/*` calls are not logged |
| `GET /__mock/setup?backend=URL` | `/setup.json` answers that `backend_url`; an empty value returns to the server's own base |
| `GET /__mock/hold?path=PREFIX&seconds=S` | holds later requests whose path starts with `PREFIX` for `S` seconds (`seconds=0` clears); the stale-answer tests use it |
| `GET /__mock/status?status=CODE[&retry_after=S][&count=N][&path=PREFIX]` | answers the next `N` matching requests (default `1`, default `PREFIX` `/v1/videos/`) with `CODE` and, when given, a `Retry-After` header; `status=0` clears. The failure walk uses it for the 403, 429 and 500 rows |
| `GET /__mock/assess?video=ID&action=none\|mark\|hide[&label=TEXT][&status=ready\|pending][&answer=TEXT]` | one video's verdict; `?delay=S` delays every answer, `?fail=500` answers that status (`fail=0` clears) |
| `GET /__mock/set?panel=ok\|400\|404` | the status of a `prompt=panel` summary; `?reason=private` adds that reason to a `failed` answer |
| `GET /__mock/set?mode=pending[&can_transcribe=0]` | `pending` answers a bare `pending` every time (a client's poll cap is walked against it); `can_transcribe=0` makes a `needs_transcript` answer the real server's "No captions are available for this video." with no transcription offered |
| `POST /v1/videos/ID/retry` | `{"ok":true,"cleared":{...}}` like the real server; a client's Retry ignores the outcome and asks again |
| `POST /v1/prompts/import {"url"}`, `POST /v1/prompts/refresh`, `PUT /v1/prompts/default {"key"}` | an imported set (id = the URL's last path part), `{"ok":true}`, the changed default (`404` for an unknown key) |
| `GET /__mock/processed?state=items\|empty\|fail` | `GET /v1/processed?limit=N` answers two canned videos with loopback thumbnails, nothing, or an error |
| `GET /__mock/inbox?state=items\|empty\|fail` | `GET /v1/inbox/videos?limit=N` answers the made-up grouped Inbox (seven deliberate rows, two summary-only rows, pending progress), nothing, or an error; `__mock/thumb/<id>.png` serves a small made-up picture |
| `GET /v1/films/library`, `/v1/films/states`, `/v1/films/progress`, `/v1/films/catalogs`, `/v1/films/ratings?ids=` | the Films section: six made-up titles (posters from `--films`, `scripts/emulator_mock_films.py`), empty states and progress, no Stremio account (no catalog rows), and the made-up scores of a title — the ratings service is never contacted |
| `GET /v1/films/continue` | the Continue watching row: one film in progress and one series on its next episode, with an ETag (a re-validation answers `304`) |
| `GET /v1/films/episodes/ID/S/E` | the series episode list the episode page reads: made-up score with its source and guest stars (the TVmaze and IMDb services are never contacted) |
| `GET /__mock/ratings?on=1\|0` | the scores on or off; off answers what a server without the ratings service's key answers (`{"enabled":false,"items":[]}`), so no score is shown anywhere |

`OPTIONS` answers `405` and is logged. The tests of the controls are in `ai-backend/tests/test_emulator_mock.py`; the TV recipes above
replay the same defaults.

### Live server build and tests

`realtime/` is a Go module (no cgo, one dependency). `cd realtime && go vet ./... && go test -race -count=1 ./...` runs the unit and socket tests
(a fake Python backend, scripted screens and controllers, no model, no microphone, no YouTube); `go run ./cmd/utubot-rt bench` runs the loopback
benchmark and prints the server's own time per hop. Go 1.27 or newer is needed locally; CI pins the version in `utubot-ci.yml`. Deployment is the
owner's pipeline (`realtime/config.example.toml` shows the settings).

### Extension build and tests

Live YouTube checks: never poll or run a series from p100 or the server; at most 3 videos, once, minutes apart, and stop at the first 429 (the home address is shared with the owner's TV server).

Two fixed commands gate every extension checkpoint (plan run 13, checkpoint e00). Both stop at the first failure and end
with one line, `check: ok` or `e2e: ok`:

```sh
sh extension/scripts/check.sh                                      # deps, lint, unit tests, the three release builds, web-ext lint
sh extension/scripts/e2e.sh test_harness.py test_refusing_proxy.py # the e2e suite; its arguments go to pytest (--shots from e04)
```

The steps behind `check.sh`, for reference:

```sh
cd extension
npm ci
npm run lint && npm test
npm run build:firefox-unlisted                       # also firefox-listed, firefox-test, chromium, chromium-test
web-ext lint --source-dir dist/firefox-unlisted --self-hosted
```

The `firefox-unlisted` variant takes its update address from the environment (`UTUBOT_EXT_UPDATE_URL`, an https URL of
your server's `updates.json`); no server name is written in the tree. Without the variable the build has no `update_url`
and prints one warning line: it is a hand-loaded development build. The release script (checkpoint e07) packages and signs
the unlisted build; its dry run sends nothing anywhere:

```sh
cd extension
UTUBOT_EXT_UPDATE_URL=https://updates.example.com/ext/updates.json \
  node scripts/release.mjs --dry-run --out release/dry    # unsigned zip + SHA256SUMS + updates.json, no signing
node scripts/release.mjs                                  # signs (AMO_JWT_ISSUER and AMO_JWT_SECRET in the
                                                          # environment only) and writes the same three files;
                                                          # --publish-dir DIR copies them there, newest five kept
```

Missing signing keys without `--dry-run` end with exit code 2 and the line "Signing keys are not in the environment;
nothing was signed". The keys are never read from an argument or a file and never printed.

The e2e suite drives the `firefox-test` build in the pinned Firefox against fixture pages on `127.0.0.1`, the mock backend on
`127.0.0.2` and `127.0.0.3`, and a refusing proxy as the only route out. The committed `tests/e2e/user.js` turns off every Firefox
service by name; the suite ends with a check that fails when the proxy recorded anything.

```sh
cd extension/tests/e2e
uv sync --frozen
python3 download_tools.py                       # the only download; SHA-256 checked against tools.lock
./run-offline.sh                                  # local runs: a network namespace with loopback only
uv run pytest -q                                 # CI: hosted runner, behind the proxy guard
```

`run-offline.sh` uses `unshare --net` and brings up `lo`; run it where network namespaces are permitted (root or the needed
capability). If `unshare` is denied, do not run the suite outside a namespace: rely on the proxy guard instead, which is what
`scripts/e2e.sh` and CI do. Selenium runs with
`SE_OFFLINE=true`, explicit `FIREFOX_BIN`/`GECKODRIVER_BIN`, and Firefox's `MOZ_DISABLE_NONLOCAL_CONNECTIONS=1` test mode so its
remote-settings client skips the dummy server of `user.js`. No test opens YouTube.

### Checking the browse cache (no YouTube)

A section can be seeded as if it had loaded before: `files/utubot_browse/<section_id>.json` holds `section_type` (the layout that
made the groups), `identity` (`<locale>|<profile>`, empty profile when signed out), `loaded_at_ms` and `groups`. `0.json` is Home. A
section whose type changed (Playlists style, History shorts, Channels old look) doesn't replay the old groups: the entry is dropped,
and a style change while the presenter runs drops an entry made for another layout too (one made for the new layout stays, e.g. at
the next start). `loaded_at_ms` must be inside the
refresh window (10 minutes by default) for the focus to show it without a refresh. With the emulator in a network namespace that has
no route out, open Home by `HomeLauncherActivity` and leave it through another launcher (e.g. `MusicLauncherActivity`), then Home
again. `adb logcat -s BrowsePresenter` must show `Show cached section Home` on both focuses and must not show
`loadRowsHeader: Start loading section: Home`. The cards' thumbnail URLs may fail in that namespace; that is not the section's load.
This exercises a saved cache, not a live YouTube run.

A cached row comes from cards alone, without the page key of its row, so scrolling past the replayed cards waits for the background
refresh; a loaded row continues as before. A cache entry above 512 KiB isn't kept: the JSON is parsed and written on the section's
thread, so the cap bounds that work.

A card removed with Hide, Not interested or a playlist removal leaves the section's cache at once; removing all of an author's cards
drops the section's cache. A card removed while a cached refresh is still loading is kept out of the refresh's completion save too,
and a cache dropped then isn't written back by that completion. On Channels' uploads multi-grid a fresh cache replays both columns
without an uploads request: its replayed channels auto-select one, but the presenter keeps the cached uploads, also when "auto load"
is off. A stale refresh loads the channels, then the uploads, and a failed uploads load shows the cached uploads column again; the
failed attempt isn't retried until the refresh window passes.

```sh
$NS adb -P 5038 -s emulator-5554 shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.launchers.HomeLauncherActivity
$NS adb -P 5038 -s emulator-5554 shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.launchers.MusicLauncherActivity
```

### Checking the HQ captions

No test or check may contact YouTube. The app's own screens play YouTube videos only, so debug builds of the `stutubot` flavor include
`CaptionsHarnessActivity` (`smarttubetv/src/stutubotDebug`): it plays a media file through the real player controller with the app's
subtitle view and lists the subtitle formats on screen (Up and Down pick the previous and the next one, like the subtitle menu). The mock
backend serves the files: `--media DIR` (a local stream, with byte ranges), `--vtt FILE` (the captions), and
`/__mock/captions?video=ID&state=none|queued|running|ready|failed[&after=SECONDS][&latency=SECONDS]` sets the state of a video's captions.

```sh
ffmpeg -f lavfi -i testsrc=size=640x360:rate=25 -f lavfi -i sine=frequency=440 -t 240 -c:v libx264 -pix_fmt yuv420p -c:a aac -movflags +faststart temp/media/test.mp4
# Keep the emulator away from the internet: one network namespace with only a loopback, its own adb server on another port
unshare -n sleep 14400 &  NS="nsenter -t $! -n"   # (pid of the sleep: pgrep -n -x sleep)
$NS ip link set lo up
$NS python3 scripts/emulator_mock_backend.py --port 18790 --vtt temp/captions.vtt --media temp/media &
. scripts/happy_path/emulator_up.sh
( hp_emu_lock && exec $NS emulator -avd tv -port 5554 -no-window -no-audio -memory 2048 -cores 2 ) &
ADB="$NS adb -P 5038 -s emulator-5554"      # never the shared adb server on 5037
$ADB install -r smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_<ver>_x86.apk       # prefs as above (url, token)
$NS curl "localhost:18790/__mock/captions?video=harnessCapA&state=running&after=25"        # a job that finishes while it plays
$ADB shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.CaptionsHarnessActivity \
    --es video_id harnessCapA --es url http://10.0.2.2:18790/media/test.mp4
```

After the first run the captions are in the app's storage (`files/utubot_captions`): stop the mock, copy the MP4 into the app's files
(`run-as dev.utubot.tv cp`) and start the harness with a `file:///data/data/dev.utubot.tv/files/test.mp4` url to see them offered
without a backend. Screenshots of such a run: `docs/screenshots/captions/`. The harness is not the app's screens: the saved subtitle
choice is applied by `VideoStateController`, which only the unit tests (`UtubotCaptionsRestoreTest`) run.

### One check command

`sh scripts/check.sh --base origin/main` looks at what the branch changed (committed, uncommitted and new files) and runs the checks those files need,
areas side by side, then prints `check: pass` or `check: fail` as its last line. Pull requests are checked by Conduktor's gate on p100
(`--gate`, below), not by Forgejo: `.forgejo/workflows/check.yml` runs only every night (`--all` on `main`, runner `prx-ci-light` on VM 108) and by hand.

- Options: `--base REF` (default `origin/main`), `--all` (ignore the diff), `--list` (print the steps and exit), `--heavy` (the Android gate, below), `--gate` (the pull request gate, below), `--result FILE` (JSON), `--files FILE` (read the changed names from a file). `CHECK_PYTEST_JOBS` sets the backend test processes (default 4).
- Steps: scripts (`scripts/tests`, the happy-path shell tests, the watchdog tests); backend (`uv sync`, ruff check and format, `pytest -n`, the web
  module tests); extension (`npm ci`, lint, unit tests, the five builds, `web-ext lint`); voice server (`go test`); Android without the SDK (every
  changed Java file parses, every changed resource and manifest XML is well formed); app and phone Gradle unit tests and phone screenshot checks (`--heavy` only).
- The backend step runs only the test files a change can reach, found from the Python import graph (`scripts/check_select.py`). A change to the test
  setup, the dependencies (`pyproject.toml`, `uv.lock`) or the settings schema runs all of them. Any other committed file under `ai-backend/` — a fixture,
  a phrase table, a cassette — is data: a module or a test that names it by file name joins the changed set and the usual closure picks the tests, and data
  nobody names runs all of them. An image outside the web assets is a screenshot or frame: named it is followed like data, unnamed it is scratch and selects
  only the source readers (an emulator frame committed by a run does not cost the gate its whole suite). The step prints how many files it ran. Test databases skip fsync
  (`no_database_fsync` in `ai-backend/tests/conftest.py`; the suite opens about 4000 databases and fsync was most of its run time); a test that checks the real
  setting is marked `real_sync`.
- A step ends as `fail`, `timeout` or `missing-tool` (all fail the check), `pass`, or `skipped-heavy`. Skipped steps are named on `NOT RUN:` lines and
  counted in the last line, so a partial pass is never read as a full one. What the Forgejo run does not check: the app and phone Gradle tests, Kotlin,
  the emulator suite (it stays the release check) and the pull request parity box (`utubot-parity.yml` reads the GitHub API).
- The Android gate, `sh scripts/check.sh --base origin/main --heavy`: runs only the Gradle steps the changed files need (the app and the phone tests),
  one after the other, and nothing else. When nothing heavy changed it ends at once with `check: pass (no heavy step needed)`. Each Gradle run holds the
  host lease `android-build` (`conduktor-lease`, installed on p100) so two builds never share the host; it waits up to `CHECK_LEASE_WAIT_S` seconds
  (default 300). Exit 75 and `check: no verdict` mean the lease was not free in time: run it again, nothing was judged. Exit 3 means `settings.gradle`
  cannot find `SharedModules` or `MediaServiceCore` next to the checkout. `JAVA_HOME` and `ANDROID_HOME` default to `/opt/jdk-25` and `/opt/android-sdk`.
  Conduktor's gate on the worker runs this command. Forgejo does not: `prx-ci-light` has no SDK.
- The pull request gate, `sh scripts/check.sh --base origin/main --gate`: every step the change needs in one call. The light areas run side by side
  without the lease; the Gradle steps run one after the other under the `android-build` lease beside them. It runs at `nice 10` and inside a budget of
  `CHECK_PROCESS_BUDGET` test processes (default 4): the backend tests and the Gradle workers share it (2 and 2; the backend alone gets 4), Go runs that many
  packages at once. A failed light step stops the Gradle steps that have not started. The failed steps are printed again just before the last line
  (`FAILED: name` and their last 40 lines), because the end of the output is what Conduktor passes to the fix round. A failure beats "no verdict":
  exit 75 only when nothing failed and the lease was busy; exit 3 and 1 as for `--heavy`. Conduktor's gate on the worker runs this command
  (`[gate.repos."evrenesat/u-tubot"] ci = false`), so a pull request waits for no Forgejo run.
- Which file needs which step: `scripts/utubot_ci_changes.py` (shared with the GitHub workflow) and `scripts/check_plan.py`.

### Preview build of a branch (a fix reaches the owner's TV without a release)

`scripts/utubot-preview BRANCH` is the fast fix cycle: it builds the branch as it is, walks the happy-path suite on that build and puts
it on the owner's TVs, so a fix can be tried on the TV minutes after it is written instead of after review, merge and release. The release
train below still covers merged builds; this never publishes anything and never touches the real app's data.

```sh
scripts/utubot-preview conduktor/UTB-1145                    # build, suite, install on every TV of adb-devices
scripts/utubot-preview conduktor/UTB-1145 --no-install       # stop after the suite, say where the APK is
scripts/utubot-preview conduktor/UTB-1145 --pr 657           # the version suffix is pr657 instead of sha<8>
scripts/utubot-preview conduktor/UTB-1145 --skip-happy       # no suite; the install is then refused (exit 4)
scripts/utubot-preview conduktor/UTB-1145 --build-only       # build the TV APK too, stop before the install
scripts/utubot-preview --plan conduktor/UTB-1145             # what it would get: no build, no device
```

- Options: `--pr N` (the suffix of the version name), `--base REF` (accepted, no diff is read), `--no-install`, `--skip-happy`,
  `--devices FILE` (default the gitignored `adb-devices`), `--adb PATH` (to read the patch a TV already carries).
- Stages, each timed: `checkout` (the branch head in a detached worktree `preview-<slug>` under `UTUBOT_PREVIEW_WORKTREES`, default the
  repo's parent, because `settings.gradle` reads `SharedModules` and `MediaServiceCore` from the siblings), `build_x86`, `happy_path`,
  `build_arm` and `install`. A run that installs nothing (`--no-install`, `--skip-happy`, no device list) stops after the suite, so the
  TV build is not made. A stale worktree of that name is removed first, and only when git lists it directly inside that directory and it
  is named `preview-*`; anything else refuses the run with exit 2 and is left alone.
- Version: `<series>.<patch+1>-<suffix>`, the patch one above the newest release tag and above the patch a listed TV already carries, and
  `UTUBOT_VERSION_NAME` / `UTUBOT_VERSION_CODE` are passed to Gradle, so Android takes the preview as an update of the second app.
- Both Gradle runs hold the `android-build` host lease (`conduktor-lease --wait CHECK_LEASE_WAIT_S`, default 300) at `nice 10`, exactly as
  the check gate does, and never `flock /tmp/utubot-android.lock`: that lock belongs to the happy-path suite, which takes it and the
  emulator lock itself and is never started under one held here. A busy lease prints `preview: no verdict (build lease busy)` and exits 75
  without retrying; a failed build exits 1 with its last 40 lines.
- The x86 build carries the release application id (`dev.utubot.tv`) because that is the package the suite drives and signs off
  (`scripts/happy_path/droid.py`); the TV build carries `.preview` (`-PappIdSuffix=.preview`, `dev.utubot.tv.preview`) and installs beside
  the real app. The suite's pass file must name this version and the SHA-256 of that exact x86 APK (`HP_RESULTS=<home>/happy-path`), or
  nothing is built for the TV and nothing is installed.
- Install: `tv-install --preview <armeabi-v7a apk> --tested-apk <x86 apk>` per address of the device list, with `TV` the address and
  `PASS_DIR` the suite's results directory. One TV that fails does not stop the others; each prints `<address>: installed | failed (exit N)`.
  The app is never launched (`tv-install`'s rule, and the TCL is never opened at all).
- `<home>` is `UTUBOT_PREVIEW_HOME` (default `<repo>/temp/preview`, gitignored): `apks/<branch slug>/` keeps the two APKs, `happy-path/`
  the pass files and `timings.jsonl` one JSON line per run (branch, sha, version, the seconds of every stage, the result of every stage,
  every device, the exit code and the last line) — also when a stage failed, so a cycle is read from the log instead of remembered.
- The last line of every run is `preview: installed on N device(s)`, `preview: built, not installed (<reason>)` or `preview: failed at
  <stage>`. Exit codes: 0 done, 1 a stage failed, 2 a bad argument or a refused worktree, 4 an install asked for without a suite,
  75 the build lease was busy.
- Outside the repository, once per host: `scripts/devices/install.sh` puts `tv-install` on it, and the TV addresses go into the gitignored
  `adb-devices` (TV addresses only; a phone is installed by hand with `phone-install`, which has no preview mode).
- Not here: the impact-based test selection (the check gate's `sh scripts/check.sh --base origin/main` does that), the phone app and the
  Firefox extension, and any wiring that starts this from a push — it is run by hand, or by whoever decides to run it.

### Sprint recipe (build `devel` and put it on one TV)

`scripts/utubot-sprint` is the split, never-as-root form of the preview cycle above, for one target at a time
(`scripts/sprint-targets` holds one `name address [serial]` per line: `tv-onn`, `tv-tcl`; a TV's serial finds it at its
current address through `adb devices` or `adb mdns services` when its first-guess address does not answer with it):

```sh
scripts/utubot-sprint await COMMIT NUMBER TARGET   # start the detached job if needed; report stage or result
scripts/utubot-sprint run COMMIT NUMBER TARGET     # the job: build, then install only on a successful build
scripts/utubot-sprint build COMMIT NUMBER TARGET   # worker account: checks, preview --build-only, leaves the TV APK + build.json
scripts/utubot-sprint install NUMBER TARGET        # re-checks the JSON, then one installer call; builds nothing
```

`build` exits 75 `disk_low` under 20 GiB free, 3 `stale` when `origin/devel` moved past COMMIT, 0 with
`sprint: nothing to install on TARGET (no TV app change)` when `origin/main..COMMIT` changes no app file,
and otherwise runs `utubot-preview devel --build-only` with an empty device list kept outside the
deliverable (`<home>/devices/b<NUMBER>`), so it never calls `adb` or `tv-install`; it keeps one TV APK and
a `build.json` (commit, number, target, APK path, sha256, walk result, tested x86 APK path and sha256) in
`<home>/b<NUMBER>/` (`UTUBOT_SPRINT_HOME`, default `<repo>/temp/sprint`) and deletes nothing. The tested
x86 APK stays in the preview home and is referenced there by `build.json`. `install` refuses (exit 4,
before the installer) a changed APK, a wrong application id, an unlisted target or a missing walk pass,
and otherwise calls one configurable installer command (default `tv-install --preview`, via `--installer`
/ `UTUBOT_SPRINT_INSTALLER`) once with the TV APK and `--tested-apk <x86>` (a departure: `tv-install
--preview` requires the suite-tested APK beside the TV APK); `tv-install`
exit 3/4/6 map to 75 with ` | device_off: TARGET` / ` | device_in_use: TARGET`. The build and install
command prefixes of `run`/`await` are configurable (`--build-prefix` / `--install-prefix`, or
`UTUBOT_SPRINT_BUILD_PREFIX` / `UTUBOT_SPRINT_INSTALL_PREFIX`) because the host gives the two parts
different rights; `await` starts a `systemd-run` unit `utubot-sprint-b<NUMBER>` and exits 75 with
`sprint: started`. Its status and result name the commit and target, so an ended or running job is reused
only when both match, and `UTUBOT_PREVIEW_HOME` (or `--preview-home`) is forwarded to the detached build.
No sudo rule or wrapper ships here; infra makes those after the merge.

Install-first: with `walk = after` (the shipped default in `scripts/sprint-config`), `build` passes
`--install-first` to `utubot-preview`, which builds the TV ABI, installs it with `tv-install --sprint`
(preview application id only, no pass file, never launched), then builds x86 and walks. `build` writes
`build.json` with `installed: true` and prints `sprint: walk: pass` or `sprint: walk: fail <steps>` —
a red walk still exits 0, the build stays on the TV, and `install` only reports that walk line.
`walk = before` keeps the old order, where the walk gates the build and the install.

### Release train (a release reaches the owner's devices without a model)

`scripts/train/` is a timer-driven pipeline with no model in it. `train.py` is pure: the facts (the published releases, which versions have a
pass file, the recorded gate runs, whether the `android-build` lease is free and for how long it has been held back, whether a suite worker is waiting
or running, the load and the free memory of the host, and every device with what it runs) go in, the next actions and the reasons come out. `driver.py`
collects the facts, does the actions and
writes the status. Install it from a main checkout on p100 with `scripts/train/install.sh` (as root; `--enable` also starts the 5-minute timer
`utubot-train.timer`). It also installs `tv-install` and `phone-install` from `scripts/train/device-tools/` (the old copies stay as `.before-sync`).
The train reads the backend health at `$UTUBOT_HEALTH_URL` (no default), so the service needs it in its environment: a drop-in through
`systemctl edit utubot-train` (`Environment=UTUBOT_HEALTH_URL=https://backend.example.com/v1/health`, or an `EnvironmentFile=`); a tick without
it stops with `UTUBOT_HEALTH_URL is not set`.

- The train updates its own code first (`self_update.py`): the installed copy on p100 was of 24 Dec on 29 Dec, so UTB-2845 and UTB-3078 were merged
  but not live. After the mirror is fetched, the files it runs (`train.py`, `driver.py`, `deploy_check.py`, `self_update.py`, `utubot_ci_changes.py`)
  and the two device installers are compared with `refs/heads/main` as of that fetch; when they differ and no gate worker holds `gate.lock`, the files
  of that commit go to a temporary directory and `python3 -I driver.py status` runs from there. A copy that answers with a train line replaces the
  installed files, each one by a rename inside its own directory, so a reader sees the old file or the new one and never half of either, and a
  tick killed in the middle leaves whole files the next tick repairs (the set it replaces stays in `/var/lib/utubot-train/previous`) and its commit is
  recorded in `status.json` as `train_commit`; the new code runs at the next tick. A copy that does not answer is not installed, and `status.json`
  says why in one plain line (`train_update`). The systemd units are no code: when only they differ, the line says a person must run `install.sh`.
  To stop the train updating itself, `systemctl stop utubot-train.timer`, or make the installed folders unwritable (`chmod a-w /usr/local/lib/utubot-train
  /root/.local/bin`): the update then fails with one plain line and the tick carries on. To go back, copy the set in
  `/var/lib/utubot-train/previous` over the installed files.
- One tick runs two tracks that never wait for each other (a second tick cannot start while one runs: `tick.lock`).
  - Installs: promote a signed-off prerelease (`gh release edit --prerelease=false --latest`), then install the newest signed-off release on every device
    that is on and behind, all at the same moment. This never waits for the suite: when 0.3.190 waits for the host, 0.3.189 still reaches every device.
  - The suite: for the newest published release that has no pass (drafts are ignored, a prerelease counts; the releases in between are skipped), the tick starts
    a detached worker (`systemd-run`, unit `utubot-train-gate-<version>-<time>`, so the suite outlives the tick) that holds `gate.lock`, waits for the
    `android-build` lease and runs `scripts/happy_path_release.sh` of the release's own tag inside it. The release the worker tests is the newest one at the
    moment the lease comes (`gate-target.json`, written by every tick). When the lease is free, the worker waits at most 2 minutes for it. When the lease is
    busy (a worker's Gradle run holds it) the tick starts nothing and records since when; after 30 minutes (`train.PRIORITY_AFTER_MIN`) the suite is started
    with priority: the worker runs `conduktor-lease --priority` (waiters without `--priority` do not start while its `.want` file is fresh; the holder is
    never stopped) at nice -5 and waits up to an hour. The waiting is in the status: reason `gate_waiting_host` with the minutes and what holds the lease.
    No run is recorded while it only waits.
  - The suite goes first on the processor: its unit has `CPUWeight=10000` (`driver.GATE_CPU_WEIGHT`), every Conduktor run beside it has 100, so the
    others get slower and nothing has to stop. A high load does not hold it back (a limit of 6 was never met while Conduktor worked, so no version was
    tested on 29 Dec). It waits, holding nothing, only until `train.MIN_FREE_MB` of memory (2048 MiB, what the emulator alone asks for) is free, at most
    `driver.GATE_MACHINE_WAIT_S` (30 minutes, read every `GATE_MACHINE_POLL_S`); a machine that never had it records no run, and the status says
    `waiting for a free machine: load 27.1, 0.4 GB free` (reason `gate_waiting_machine`). It then takes two leases, `suite-host` outside `android-build`.
- A gate run ends `pass`, `fail` or `inconclusive`. Exit 0 plus a pass file is a pass. A fail file written by this run names the failed step; a build that
  failed (exit 6) is a fail at `build`. Exits 2, 5, 7 and 75 (tag or helper missing, a lock held, the host lease not free), 8 (the suite refused: a stub,
  adb or emulator port is held by another run's process — the host is not the suite's alone, UTB-3078), or an exit without a result file (the emulator never
  booted), judge nothing: they are `inconclusive`, and the run is repeated when the host is free. A failure of a run that
  waited for the processor more than `train.MAX_CPU_STALL` of its time (`cpu.pressure` of its own unit), or that ended with too little memory, is
  `inconclusive` at `host overloaded` whatever the suite said: an overloaded run is no verdict on the version, so it is not a failed run and the suite runs
  again when the machine is free (three in a row is stuck). Every run keeps the machine it ran under — the load and the free memory before it and when it
  ended, and the share of its time it waited for the processor, in `gates.json` and in the last line of its log. A release is red when the same step failed twice, or
  three runs failed; it is stuck, and also red, after three inconclusive runs in a row. A red release is not run again.
- Devices (`driver.DEVICES`): both TVs through `tv-install --require-pass VERSION` (`WAIT_MAX_S=0`: a TV that is playing in u-tubot is left alone and
  tried at the next tick; the app is never launched on the TCL, which `tv-install` enforces), and both phones through `phone-install` with the phone build
  of the newest release that carries one (`utubot-phone-<version>.apk`, fetched once into `/var/lib/utubot-train/phone/<version>/` and checked against the
  SHA-256 `release.json` gives it). A phone's `wanted` and `installed` are that version, so a phone behind reads like a TV behind. A device that is off or in use is not a failure and is not parked: it is simply tried again every tick, so a device that comes on is installed within
  5 minutes. Three real install failures in a row turn that device red; a device that goes off starts from zero again. One install per device at a time:
  `tv-install` and `phone-install` hold a lock per device (`/run/lock/utubot-install/`) and a second one (the train, the old watchdog's `tv_behind`, or a
  person) exits 6 at once; the train counts exit 6 as busy and tries again at the next tick. `/var/lib/utubot-train/state.json` holds one record per
  device (installed, last error, last seen) and the busy-since time; the gate runs are in `gates.json`, which only the worker writes.
- The status is one of `live`, `wait` or `red`. Live: the newest release is signed off, promoted, and no device that is on is still waiting for an
  install. A device that is off or in use never keeps it from being live; it is a reason (below), and a device that has been off for more than a day is not
  named at all. Wait: the suite has not passed yet, the release is not promoted, or an install is pending on a device that is on and no device of its kind
  has the build. Red: the suite failed, or every reachable device of a kind keeps failing. `utubot-train status` prints it and exits 0, 75 or 1.
- The last stdout line of `tick`, `status` and `await` is `train: <state>: <plain line> | <code>: <subject>, <code>: <subject>`; the part after ` | ` is
  absent when there is no reason. Codes: `device_off` and `device_in_use` (subject: the device), `install_pending`, `install_failing` (device),
  `gate_waiting_host` (version; `status.json` also has `minutes` and `holder`), `gate_waiting_machine` (version: the suite waits for a free machine, and
  `status.json` has the reading under `gate.machine`), `gate_running` (version), `not_promoted` (version). Conduktor reads these
  to show a device that is off as a note, not as Stuck. A live line with no device on starts `train: live: 0.3.189 passed; no device has it yet`, so it
  never reads as installed. `--json` prints the whole record (`reasons`, `gate`, `devices`) on one line.
- Whether a TV is playing comes from the TV waker (`GET /state?tv=tcl|onn` on LXC 314, token in the vault item `tv-waker-token`, which the service gets
  through `vault-run`; paused counts as idle). If the waker does not answer, the train uses `tv-install`'s own adb check. A phone counts as reachable
  when `adb mdns services` lists it.
- `utubot-train await [SHA] [--timeout S] [--first-seen EPOCH] [--json]` is the live check for one merged commit, for Conduktor's install step. It waits while
  the status is `wait` and ends with the same exit codes. With a commit it also needs (`deploy_check.py`): the app, when the merge changed an app file
  or the release suite (`scripts/happy_path*`, which is read from the release's own tag) since the newest release, a release that contains the commit (red after 4 h: the build did not run); the backend, when `ai-backend/` changed since the
  commit `/v1/health` reports, that `/v1/health` reports a commit that contains it (`utubot-cd` on the ops VM deploys main to `svc`, whose `/v1/health` the train reads; red after 3 h: CI red or a
  rollback; a health commit the mirror does not know yet is a wait: the tick refreshes the mirror, and red needs 3 h of no known commit since it was first seen). A commit with neither kind of change is live at once. A red newest release is no verdict on a
  commit whose own release is still to come: the answer is wait until that release exists. The commits are read from a world-readable mirror of main and the release tags that
  each tick refreshes (`/var/lib/utubot-train/repo.git`, fetched from the public copy, so a commit may need a few minutes to appear).
- The release workflow publishes a release as a prerelease and the train promotes it after the pass: the in-app updater and `utubot app sync-release`
  skip prereleases, so a build the suite has not signed off never reaches a phone through the updater. The train must be running (`systemctl status
  utubot-train.timer` on p100) or a release stays a prerelease.
- Not in the train: the pass file is written by the suite; the old `utubot-watchdog` keeps its own gate and install duties until the train has done one
  full release.

### Extension release (a higher extension version reaches the owner's Firefox without a hand)

`scripts/ext-release/` is a timer-driven pipeline with no model in it, in the style of the release train. `plan.py` is pure: the facts (the commit and
`extension/version` on Forgejo main, its `conduktor/gate` status, the version `https://utubot.evren.io/ext/updates.json` serves, what the state file
says about signing) go in, `idle`, `wait`, `refuse` or `run` and a plain line come out. `driver.py` collects the facts and does the steps. Install it from
a main checkout on p100 with `scripts/ext-release/install.sh` (as root; `--enable` also starts `utubot-ext-release.timer`, every 10 minutes, one
`tick.lock`). State: `/var/lib/utubot-ext-release` (root only: `state.json`, `status.json`, `signed-versions.log`, `signed/<version>/`, the pinned Firefox in `tools/`, `logs/`).
`touch /var/lib/utubot-ext-release/hold` pauses it.

- A tick runs when the version on main is higher than the served one and that commit has `conduktor/gate` = `success`, or when that
  version is already served but its forge tag does not point at the release commit (with its signed package kept). Steps, in this order:
  1. `checkout`: the forge's archive of exactly that commit (not a branch name), `extension/version` in it must be the version read.
  2. `build`: `npm ci`, then `node scripts/release.mjs --dry-run` (esbuild build and web-ext lint, nothing signed).
  3. `sign`: `sign.sh` under `vault-run "addons.mozilla.org api key"` and the inner `vault-run "addons.mozilla.org api user"`; the keys reach
     `release.mjs` through the environment only (channel unlisted, never a public listing). The package is checked (Mozilla signature, version, gecko id,
     `updates.json` hash) and kept in `signed/`.
  4. `live_check`: `live_check.py` (e2e uv project, pinned Firefox 140 ESR, headless) installs the SIGNED package, pairs with the live server using a
     fresh `utubot user pair owner` code (through the ops VM into svc), and presses Summarize on one YouTube watch page whose summary is cached
     (a video with a stored transcript and cached summaries; `UTUBOT_LIVE_VIDEO` is preferred when it qualifies). It passes when the panel grows, the
     server log shows an answered `GET /v1/videos/<id>/summary`, and the stored transcript of that video is unchanged (no new request to YouTube beyond
     the page). The test device is revoked afterwards (only the one device that appeared). One video, once: never a loop against YouTube.
  5. `tag`: the forge tag `utubot-ext-v<version>` is created on the release commit (the main commit the package was built from); a tag that already
     exists on another commit is moved there. A failed tag is retried on the next tick before publishing, with the signed package kept.
  6. `publish`: the package is copied to `/var/lib/utubot/app/ext` on svc first and `updates.json` last, each through a temporary name, a hash check and
     a rename; the newest five packages stay.
  7. `verify`: the public download `https://utubot.evren.io/ext/u-tubot-<version>.xpi` is fetched and compared by sha256, and `updates.json` must serve
     the version.
- A version is signed once. Before Mozilla is called the line `started` goes into `signed-versions.log` in the state directory (append-only, fsynced,
  never pruned; it also carries the commit and, when signing worked, `signed`). The package is written straight into `signed/<version>/` and reused
  by every later run, also after a restart or a lost `state.json` (it is adopted from disk). A version with `started` and no kept package is
  blocked: the tick answers `refuse`, sends one swarm line, and never calls Mozilla for it again until a person has looked at Mozilla and runs
  `utubot-ext-release allow-resign VERSION`. Only a failure that provably came before the upload (exit 2 or 3 of `sign.sh`: no keys, wrong version) is
  written as `aborted` and may be tried again. The tries of the last 24 h are counted from the ledger (at most 3). Before signing the tool reads the
  gate status of the commit again, checks that `release.mjs` of that tree names the `unlisted` channel and no other, and refuses `0.1.0` in any
  spelling. A failure after signing (live check, tag, publish, verify) is retried after 30 minutes with the same file; the live check, which opens a
  YouTube page, runs at most 3 times in 24 h. A version is built from the commit that was green when it first appeared; later commits on main with
  the same version are not shipped (raise the version). When Mozilla holds a version whose package was lost, bump the version; `allow-resign` is only
  for a version Mozilla does not hold.
- Any failure ends the tick with `ext-release: <version> failed at <step>: <detail>` and one swarm line with that text to `conduktor-dev` (sent as agent
  `utubot`); the same step is not reported again within 6 hours (a line the swarm did not take is sent again). A release sends one line too. Logs per step and run are in `logs/` (mode 0600, kept 14 days, key-like text and the pairing code are redacted; the pair call is not logged).
- `utubot-ext-release tick --dry-run` reads and decides and prints the facts, the decision, what svc has and the video it would use; it signs, copies and
  opens nothing. `utubot-ext-release status` prints the last status line (exit 0 idle or released, 75 wait, 1 failed or refused).
  `utubot-ext-release live-check FILE [--no-video]` runs only the live check for an already signed package (a rehearsal; it pairs and revokes a device).
- Run it under `vault-run forgejo-conduktor-bot --` (the forge token, `$FORGEJO_TOKEN`); the service does. The forge address
  `$UTUBOT_FORGEJO` has no default, so the service needs it in its environment: a drop-in through `systemctl edit
  utubot-ext-release` (`Environment=UTUBOT_FORGEJO=https://forge.example.com`, or an `EnvironmentFile=`); a tick without it
  stops with `UTUBOT_FORGEJO is not set`. Tests: `python3 -m unittest discover -s scripts/ext-release/tests`.

### Happy-path suite (the gate before a release reaches a TV)

`scripts/happy_path.sh <x86 debug apk> [--tablet]` walks the screens a viewer uses, on an emulator, in under 7 minutes (about 5 on p100). Nine steps,
each asserting something visible (uiautomator text, the activity on top, a picture that moves; a screenshot, the screen's texts and the logcat
tail on a failure, under the run directory `$HP_WORK/run-<time>/`):

1. the app starts and shows the main screen (top bar, clock, the left rail);
2. Films: OK on a film card opens the details page; the title and the streams show within 2 s, and the title's scores follow
   (the IMDb score on the facts line, the Rotten Tomatoes ones as chips, from `fixtures.SCORES` of the stub);
3. Play: the player opens, its state is PLAYING and the picture changes between two screenshots; one Back from the player is the details page and
   one Back from it is the browse screen the film was opened from, with its rows (UTB-1258);
4. Subtitle sync: the film plays again, its best internet subtitle is picked, "Sync this subtitle" is pressed and the TV shows the server's line
   that the cues move 2.4 s later while the player keeps playing (its position grows), then "Undo sync" takes it back off;
5. Cuts: the film's progress is seeded at 1:00 (the stub Highlights cut drops that second), pick the stream, the Director's cut menu opens,
   "Highlights in 5 min" builds with the stubbed editor model (real backend) until the row says "N:NN of 5:00", the cut is applied and Play
   resumes at 1:00 and jumps out of the drop; one Back from the details page is the browse screen (as in step 3);
6. a YouTube video opens from the search rows (the row data is the stub of `scripts/emulator_mock_films.py`), then the debug captions harness plays the
   recorded demo video through the app's player and its position advances: the cassette id is `utubot_demo`, the harness seeds its audio and video into the
   media archive from the suite's local film file, and the stream stub serves those archived bytes (the app cannot fetch YouTube video info offline);
7. search from Films shows rows for a query: the film from the real backend, the videos from the stub, the category chips;
8. Settings opens from the rail;
9. a briefing opens full screen with its cover, flips to the next page and Back returns to the screen it came from.

The steps are numbered in `scripts/happy_path/run.py` (`1`, `2`, `3`, `3b`, `4`, …): the subtitle-sync step is `3b`, so `--only 3,3b` runs it.

`--tablet` runs the same steps on a 10-inch tablet profile (1920x1200, density 240, multi-touch, landscape) and drives them with touch taps and swipes:
the Back gesture is a swipe from the left edge, typing and the search action are tapped on the on-screen keyboard, the briefing flips on a right swipe, and
no D-pad key is sent. The suite creates the `tablet` AVD beside the TV one, sets the display density override to 240 (the Android TV framework maps the
emulator's physical 240 dpi to a density by the display diagonal, 329 on 1920x1200) and records `"profile": "tablet-touch"` in the result instead of `"tv-dpad"`.

Stubs: the real `ai-backend` of the checkout (`scripts/happy_path/backend.py`) with Stremio's HTTP replaced by `scripts/happy_path/fixtures.py`, the editor
model by the backend tests' mock OpenAI server, `[youtube] offline` with the demo cassette and the archived demo audio/video; `scripts/emulator_mock_films.py` is the catalogue, add-on, subtitles, film file
(the archived demo bytes, byte ranges, `/__mock/media?latency=S`) and YouTube search. The sync job's window step is replaced too (`fixtures.sync_listener`, the `listener` seam of
`subsync_service.py`): it answers each window with the words of the add-on's own subtitle that fall inside it, placed a fixed 2.4 s after their cue, so the
listed subtitle measures 2.4 s early and no film audio is read and no speech-to-text engine runs. One file in the suite's state directory, `$HP_WORK/sync-mode`,
picks the answer of a run — `shift` (the default), `in_sync`, `uncertain`, `other_language` and the failures `film_unreadable`, `asr_unavailable`,
`timeout`, `busy` (the listener raises what the real one would) — either as that one word or as JSON that may also lower the job's own limits
(`{"mode": "timeout", "sync": {"job_timeout_s": 15}}`; `busy` sets `max_jobs` to 0). The suite raises the job's byte cap (`fixtures.SYNC_MAX_BYTES`): the
mock's film claims 11 GB for five minutes, and under the default cap its windows are too short for an answer with high confidence. `scripts/happy_path/sync_walk.py` is not part of the gate: it walks
every mode once on its own backend per mode, asserts the message the TV shows (read from `uiautomator events`: a message is in no screen dump, and over a
playing film a dump takes many seconds or never answers) and that the subtitle file on the TV did not change for the failures, and
saves one screenshot per line under `docs/screenshots/films/sync/`. It runs with the backend's environment (`cd ai-backend && uv run --offline python
../scripts/happy_path/sync_walk.py shift …`), not with the system python3: its fixtures import httpx. `HP_WALK="unsure_shift" scripts/happy_path.sh <apk> --only 1`
runs walk modes on the suite's own emulator after its steps; `unsure_shift` is the question the TV asks for a shift with medium confidence. The emulator runs as uid nobody under the loopback-only firewall rule of that uid (added if missing and removed again only when the run added it); without root it runs as the caller and the loopback DNS server keeps host names unreachable. The whole run holds `/tmp/utubot-android.lock` and, from before the emulator starts,
`/tmp/utubot-emulator.lock` (the one emulator of this host; a run that finds it held exits 5 at once instead of racing it, UTB-1272).
Run as root (the release gate), the suite restarts itself in a network namespace of its own once the dependencies are synced: other jobs use the same fixed
ports, and in its own network none of them can hold a port or reach its emulator.
Without root there is no such network, and a run refuses at once (exit 8, no verdict on the release) when a stub, adb or emulator port is held: on held ports the
suite would walk the other run's stubs and emulator and judge this release on them (UTB-3078). The stubs run the synced venv's python directly, so the
cleanup's kill reaches them and no run leaves one holding a port. After starting the mock model server the suite waits for it to answer its own model
list (`hp_wait_model`): a foreign server that took the model port during the dependency sync makes the model stub exit, and its "The model service is
busy; try again." answer would fail step 4; a dead stub on a held port now refuses the host (exit 8, no verdict) and a dead stub on a free port or one
that never answers fails before the emulator starts (UTB-3434).
`HP_WORK`, `HP_RESULTS` and `HP_AVD_PORT` change
the working directory, the pass-file directory and the emulator port; `--only 2,3` runs some steps (never signs off); `--keep` leaves the emulator up,
and with it the emulator lock, until that emulator is stopped.

Sign-off: a run that passes every step writes `/root/code/temp/happy-path/pass-<versionName of the apk>.json` (version, result, apk SHA-256, commit,
profile, steps and seconds); a failed run writes `last-fail-<version>.json`. The owner's TV only gets a release that has such a file: `tv-install --require-pass
 <version>` refuses otherwise (exit 5, reason in `/root/code/temp/tv-install/log.txt`). `scripts/happy_path_release.sh <version>` produces the file for a
published release: it fetches the tag and sources the lock helper from it — the watchdog runs the script extracted from the tag in a clone that may
sit on an old checkout without `scripts/happy_path/` (UTB-1304) — then takes both locks (`LOCK`, `EMU_LOCK` and `OUT` override the paths), first
the Android lock, then the emulator lock, each waited for up to `HP_LOCK_WAIT_S`, exit 7 and 5 on a timeout, both with `hp_lock`: a read-only
open of the lock file on an fd, never a write open — `fs.protected_regular=2` refuses an `O_CREAT` or write open of a regular file another,
non-root uid owns), keeps them across the build of the tag's commit as a debug x86 APK under that version name (`UTUBOT_VERSION_NAME`) and the
suite that follows, and hands both to the suite on their inherited fds (8 and 9, `HP_LOCKED=1` and `HP_EMU_LOCKED=1`), so no worker's emulator
can start between the build and the suite (UTB-1300, UTB-1302). p100's merge helper runs both after the release workflow finishes. CI does not run the suite: the self-hosted runner (VM 108) has 2 cores and 1 GB and no Android SDK, too little
for an emulator.

Proof it catches the failure it was written for (UTB-525, 0.3.118 where film details did not open): a build of 0.3.118 with an `Error` thrown in the Trailer
request of the details page, which `catch (Exception)` let through, fails step 2 (the app dies and returns to the Films rows); the fix (#411) and every other build
passes.

The suite's own machinery is tested without an emulator, a network or root: `scripts/happy_path/test_emulator_up.sh` (the two locks and the boot retry, with a
stub emulator and adb), `scripts/happy_path/test_backend_up.sh`, `scripts/happy_path/test_release_gate.sh` (the gate's two locks and its tag-sourced
helper, with a stub `flock` and `git`, the locks in a scratch dir)
and `scripts/watchdog/tests` (pytest, the probe's facts). Run each as `./scripts/happy_path/test_emulator_up.sh`; all of them take under a minute and none
contacts a real service. They run as any uid, root included: as root the checks that need a file the run may not open are skipped, because root opens every file.

### Checking a film's audio tracks

`FilmAudioHarnessActivity` (debug builds, next to the other harnesses) plays an MKV as a film of the app (real `ExoPlayerController`,
track selector and per-title audio memory), shows the audio format the decoder really gets and the rows of the audio list, and logs the
player log's `player.audio.track` lines (tag `UtubotFilmAudioHarness`). Up and Down move through the rows, Center picks one like the player's
audio list does. `scripts/make_film_audio_fixtures.sh OUTDIR [SECONDS]` makes the files (a 5.1 programme and a 2.0 commentary flagged default).

```sh
scripts/make_film_audio_fixtures.sh temp/audio 30
$ADB push temp/audio/main_then_commentary.mkv /data/local/tmp/; $ADB shell run-as dev.utubot.tv cp /data/local/tmp/main_then_commentary.mkv files/
$ADB shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.FilmAudioHarnessActivity \
    --es progress_id tt0000001 --es url file:///data/data/dev.utubot.tv/files/main_then_commentary.mkv
$ADB logcat -d -s UtubotFilmAudioHarness
```

`FilmOpenHarnessActivity` (same arguments) opens the file as a film in the app's own player screen: Center shows the controls, the HQ button opens
"Advanced playback settings", and "Audio formats" there is the real audio list (use a long file, a 30 s one ends and leaves the screen).

### Checking a film's subtitle switches

`FilmSubtitleHarnessActivity` (debug builds, next to the other harnesses) opens a local file as a film of the app (the real `ExoPlayerController`,
progressive source, track selector and subtitle view) and runs the picker's own script of switches: an internet subtitle, another one, the first
again, a track of the file, the other one of the file, the first internet subtitle once more, off. Every step logs how long the player took to move
on after it and whether it buffered, so a switch that opens the source again shows as a gap (tag `FilmSubtitleHarness`, one `summary` line at the
end). `scripts/make_film_subtitle_fixtures.sh OUTDIR [SECONDS]` makes the files: an MKV with two subtitle tracks of its own and two WebVTT files as
the subtitles from the internet are kept on the TV.

```sh
scripts/make_film_subtitle_fixtures.sh temp/subtitles 180
$ADB push temp/subtitles/film_two_subtitles.mkv /data/local/tmp/; $ADB shell run-as dev.utubot.tv sh -c \
    'cp /data/local/tmp/film_two_subtitles.mkv /data/local/tmp/en.vtt /data/local/tmp/fr.vtt /data/data/dev.utubot.tv/files/'
$ADB logcat -c
$ADB shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.FilmSubtitleHarnessActivity \
    --es url file:///data/data/dev.utubot.tv/files/film_two_subtitles.mkv \
    --es subs "en=/data/data/dev.utubot.tv/files/en.vtt,fr=/data/data/dev.utubot.tv/files/fr.vtt"
$ADB logcat -d -s FilmSubtitleHarness        # step <name> took <n> ms; the summary line of the whole run
```

What the numbers mean (UTB-1247, 0.3.0 dev on an x86 TV emulator): a step that only selects a track costs the harness's floor (300 ms, the position
has to move 300 ms on); a step that opens the source again costs 300 ms more and logs `onBuffering`. A subtitle whose file the source does not carry
yet is merged in with one open of the source, so its step buffers in every build — the fetch itself stays in the background
(`UtubotFilmSubtitlesController`). The rules themselves are unit-tested (`FilmSubtitleSwitchTest`); the harness shows the real player.

### Checking the director's cuts

`CutsHarnessActivity` (debug builds, next to `CaptionsHarnessActivity`) plays a media file through the real engine AND the real playback
controllers: the `PlaybackPresenter`'s `UtubotCutController` (and `SponsorBlockController`) get the video events, so a cut of the mock
backend is applied with the app's own skip logic. The mock backend knows the cuts routes (ai/CONTRACT.md "Director's cuts"): builds are
ready after `--cuts-delay` seconds, `{"await_prompt":true}` waits for the phone, and `/__mock/cuts?video=ID&state=ready|none|failed`
sets a cut that is ready when the video opens. The mock cut of a 240 s video skips 60–108 s and 168–204 s.
The mock also serves the Watched mode: `--cuts-watched-delay` (20 s default) builds a watched request through `video`, `grids`,
`describing` and `in_line` stages with progress and `eta_s`; `POST .../cuts` accepts `{"mode":"watched"}` (a failed watched request
answers `"fallback":"none"`), `PUT /v1/cut-requests/{id}` switches a waiting request's mode, and
`/__mock/cuts?video=ID&mode=watched&state=ready|none|failed` sets its preset state separately. The picker then shows the mode row,
the mode-specific preset labels and states, and a failed Watched preset's Retry and Use Quick.

```sh
ffmpeg -f lavfi -i testsrc=size=640x360:rate=25 -f lavfi -i sine=frequency=440 -t 240 -c:v libx264 -pix_fmt yuv420p -c:a aac -movflags +faststart temp/media/test.mp4
unshare -n sleep 14400 &  NS="nsenter -t $! -n"; $NS ip link set lo up     # no internet for the emulator
$NS python3 scripts/emulator_mock_backend.py --port 18790 --cuts-delay 6 --media temp/media &
. scripts/happy_path/emulator_up.sh
( hp_emu_lock && exec $NS emulator -avd tv -port 5554 -no-window -no-audio -memory 2048 -cores 2 ) &
ADB="$NS adb -P 5038 -s emulator-5554"      # never the shared adb server on 5037
$ADB install -r smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_<ver>_x86.apk       # prefs as above (url, token)
$ADB logcat -c
# A cut that is built while the video plays, applied when ready: the TV asks for it like the picker does
$ADB shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.CutsHarnessActivity \
    --es video_id harnessCutA --es url http://10.0.2.2:18790/media/test.mp4 \
    --ei start_ms 55000 --es request_preset cut-no-filler
$ADB logcat -d -s UtubotCutsHarness       # position=… lines; ~6 s after the start the position jumps 60 -> 108 s
# A seek into a skipped part wins and plays: Right seeks +30 s (Left -30 s)
$ADB shell input keyevent KEYCODE_DPAD_RIGHT ; $ADB shell input keyevent KEYCODE_DPAD_RIGHT
# "Describe on phone…": the QR sheet over the playing video (Back takes it away)
$ADB shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.CutsHarnessActivity \
    --es video_id harnessCutA --es url http://10.0.2.2:18790/media/test.mp4 --ez await_prompt true
$ADB exec-out screencap -p > cuts-qr-sheet.png
# A cut that is ready when the video opens but was not chosen for that video is announced ("Director's cut ready: …"),
# with a one-press Apply; a chosen or last-used cut is applied by itself instead (issue 103)
$NS curl "localhost:18790/__mock/cuts?video=harnessCutA&state=ready"
$ADB shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.CutsHarnessActivity \
    --es video_id harnessCutA --es url http://10.0.2.2:18790/media/test.mp4
```

The skip rules themselves are unit-tested (`UtubotCutSkipperTest`: one jump past a sponsor segment, the seek of the user wins, the
length check); the harness shows the real engine, the toast with Back and the ready announcement with its Apply. What the harness cannot show:
the video menu's picker, the list's picker, the player's cut button and the dimmed seek bar of the real skins — check those on a device.
The mock backend serves no browse content, and the app's list and player screens play YouTube videos only, which no check may contact, so an
emulator cannot fill a list or open a YouTube video for these entry points.

A film whose Trailer the server built by itself (UTB-1251) is checked the same way, on the Films screen instead of the harness: the real
backend of the checkout (`scripts/happy_path/backend.py`, `[youtube] offline`, the stub editor model) with `scripts/emulator_mock_films.py`,
one x86 TV emulator and one app build. The viewer picks the Trailer once on one film, another film's details page has the server build its
Trailer, and that film is played. The pair in `docs/screenshots/cuts/` is that film's player with its controls, the same run against the
backend of `main` (the cut applied by itself: 1:48, inside the cut) and against the fix (uncut: 0:00, the Cuts menu row ready). Where a
network namespace and root are not available (an agent's own worker, for one) the emulator runs as its own uid with a blackhole DNS server
(`-dns-server a documentation address`) instead: the backend stays `[youtube] offline`, the stubs are local and no screen of the run opens YouTube.

### Private builds with a baked backend

A build for your own devices may carry defaults: `-PutubotUrl=https://utubot.example.com -PutubotToken=...` or a gitignored
`utubot.properties` (`utubotUrl=`, `utubotToken=`). The published releases carry none.

### Release build and signing

```sh
export UTUBOT_KEYSTORE=/path/utubot-release.jks UTUBOT_KEYSTORE_PASSWORD=... UTUBOT_KEY_ALIAS=utubot UTUBOT_KEY_PASSWORD=...
./gradlew :smarttubetv:assembleStutubotRelease
```

or put `storeFile`, `storePassword`, `keyAlias`, `keyPassword` in a gitignored `keystore.properties` at the repo root. Without
them the release build stops with an explanation. Create a key once and keep it safe: apps signed with another key cannot
update the installed one.

```sh
keytool -genkeypair -keystore utubot-release.jks -storetype PKCS12 -alias utubot -keyalg RSA -keysize 4096 -validity 10950
```

Verify: `apksigner verify --print-certs u-tubot_0.2.0_arm64-v8a.apk` (compare the SHA-256 digest with the one in the release notes).

### Versions

`versionName` is `<major>.<minor>.<patch>`. `major.minor` (the series) is the only line in `utubot.version` at the repository root;
change it by hand to start a new series. `patch` is a counter: the release workflow takes the highest patch of the series among the
existing `utubot-v<series>.*` tags plus one (the first release of a series is `.0`) and refuses a series that would not be newer
than every existing release.

`versionCode` is derived from the name, so it grows with it and never depends on a run counter or on which path made the release:

```
versionCode = major * 1000000 + minor * 1000 + patch        (0.3.7 -> 3007; 0.2.2 shipped as 4, every later series is above it)
```

The `stutubot` flavor in `smarttubetv/build.gradle` reads `UTUBOT_VERSION_NAME` (or `-PutubotVersionName`) and derives the code;
`UTUBOT_VERSION_CODE` / `-PutubotVersionCode` override it. A local build without a name is `<series>.0-dev`. Patch stays below
1000 and minor below 1000 so the order holds. The phone has its own source and its own code rule: `phone/phone.version`
("Phone versions and signing").

### CI

`.github/workflows/utubot-ci.yml` runs on every pull request and every push to `main` and always ends with a conclusion (a
deployment can wait for the green commit). A first job lists the changed files through the GitHub API:

- the **backend** job (installs `ffmpeg`, then `uv sync --frozen`, `ruff check`, `ruff format --check`, `pytest -q`) runs when `ai-backend/`, `ai/`, `docs/`
  or `scripts/utubot_release.py` changed;
- the **realtime** job (Go 1.27.4 from `actions/setup-go`: `gofmt -l`, `go vet`, `go test -race`, then the loopback benchmark that fails when the live
  server's own time is over 20 ms at the 99th percentile) runs when `realtime/` or the pipeline changed; a change under `realtime/` does not start the
  app job or a release;
- the **app** job (`:common:testStutubotDebugUnitTest` and a compile of the TV module, with the pinned sibling checkouts, JDK 25
  and the Gradle cache) runs when anything outside the documentation, backend, scripts and `.github/` changed;
- the **phone** job (`cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug`, JDK 17 from `actions/setup-java` and the Gradle cache) runs
  when anything under `phone/` changed. The module pins JDK 17 as its Gradle toolchain, the level its `compileOptions` ask for, so the build takes a
  real JDK from the installations Gradle detects instead of the JVM that runs it: a host whose `java` is only a JRE (no `javac`) still builds.
  `BuildToolchainTest` keeps the pin.
- skipped jobs count as passed.

The sibling commits are pinned in `.github/actions/android-env/action.yml`, shared by CI and the release workflow.

The phone voice end-to-end test (`phone/scripts/voice-e2e.sh`) is not in CI: it needs a real phone or an emulator with a debug build
paired to a server. Run it by hand: `phone/scripts/voice-e2e.sh <serial> --all` (or one case with `<wav> <expected-substring>`); the
contract is in `ai/CONTRACT.md` ("Phone voice end-to-end test"). The debug build's `Injected file` source reads the WAV in place of the microphone; the script restores the phone's previous microphone source on every exit. `phone/scripts/voice-e2e.sh --self-test` checks that restore with a fake adb (no device).
A `--all` run where every case passed and none was skipped writes a pass file, `$PASS_DIR/e2e-pass-<versionCode>.txt` (`PASS_DIR` defaults to `$HOME/.cache/utubot-phone-e2e`), and a failed `--all` run removes the one of the build on the phone. The phone installer installs a build only when that file exists for its version code, so a build reaches the owner only after the real-phone test passed.

### Phone stand soak

The stand mode of the phone app is proven on a real phone for two hours by `phone/scripts/stand-soak.sh`. No CI run does it: it
needs a debug build paired to a server, it switches the phone's Wi-Fi, and the phone must be set to the wake word on with
listening "on-screen only" — step d's stop after Home happens only with that setting; with the default "always" the app keeps
listening after Home, as it should, and the step would fail a healthy phone.

```sh
phone/scripts/stand-soak.sh <serial> [--minutes 120] [--out DIR]
```

`DIR` defaults to `./temp/stand-soak` and holds `report.txt` — the same lines as stdout, with the phone model, the app version and
the times — and the screenshots. Every step is one line, PASS or FAIL; the run goes on after a FAIL and exits 1 when a step failed;
Wi-Fi is switched back on on every exit. The two intent extras it drives act only in a debug build (`debugExtraAllowed`):
`--es stand true` presses the stand button once the route is the shell, `--es crash_renderer true` loads `chrome://crash` and so
kills the page's renderer.

What each step proves:

- **a** the app starts with the stand extra and the `UtubotStand` log shows `stand: ... -> on`: the extra reaches the stand rule.
- **b** `dumpsys power` says Awake at every check, once a minute: the screen stays on for the whole run.
- **c** the `UtubotVoice` log shows one live capture and the self-check line OK, and never two captures: the stand listens with one microphone.
- **d** Home: within 2 s the voice log shows listening stopped and the stand is off; the app started again listens within 5 s. It needs the wake word on and listening "on-screen only" (the preconditions above): with the default "always" the app keeps listening after Home, as it should, so the step fails on a default phone.
- **e** Wi-Fi off for 60 s and on again, with no tap: the app keeps its process id and the `UtubotShell` log shows no `RendererGone` — the page comes back on its own polls, and the shell's `NetworkBack` line is noted when the phone's network callback fires.
- **f** the crash extra: `RendererGone` and `Recreate` in the shell log, the process id the one before, and the stand on again or still on.
- **g** the battery level at the start and the end, and the app's `dumpsys batterystats` (reset at the start): what the run cost.
- **h** a screenshot at the start, every ten minutes and at the end, listed in the report: the pictures show that the block moves.

The steps run in the order above with two deviations the run needs: the voice check (**c**) follows the launch, while the log is
still fresh, and the three steps that leave the stand (**d**, **e**, **f**) come after the idle soak (**b**).

Two looks the script cannot do, by hand at the end of a run: the green microphone dot is gone 2 s after Home; the server log shows
the page's polls stop when the app is left with listening set to on-screen only.

`phone/scripts/stand-soak.sh --self-test` runs the whole script three times against a fake adb and touches no device: one run where
every step passes, one where step d fails and the exit code is 1, and one where the phone is not ready and the run stops before the
first step.

### Phone screenshots

The phone screens are pinned by JVM screenshot tests (Compose Preview Screenshot Testing) without an emulator: the previews in
`phone/app/src/screenshotTest/` render to PNGs under layoutlib at 360 x 800 dp in the light and dark schemes (SettingsScreen as tall
as layoutlib renders, 3000 dp, as the debug build, so the preview forces `debuggable = true`; the screen is taller than that now, so
its last rows are cut from the picture and raising `SETTINGS_HEIGHT_DP` further changes nothing; the dialogs render their content
panel because layoutlib does not capture Dialog windows), and the references live in `phone/app/src/screenshotTestDebug/reference/`.
The previews cover PairScreen (empty and error), SettingsScreen (its default state and the sleep choice set to Never), ShellChrome
for every microphone status label and its error line, ShellError, UpdateBanner, the two UpdatePrompt dialogs, MobileDataDialog and
MicButton's recording and transcribing states.

```sh
cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon screenshotUpdate
cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon screenshotCheck
```

`screenshotUpdate` writes the reference pictures after an intended screen change; `screenshotCheck` fails when a rendered screen
differs from its reference. Both take the Android lock like every Gradle run on a shared host, start no emulator and touch no device.
The phone Gradle step in `scripts/check_plan.py` (`check.sh --heavy` and `--gate`) runs `validateDebugScreenshotTest` beside
`testDebugUnitTest`, so a changed screen fails the gate; `testDebugUnitTest` alone does not run the comparison.

For before and after pictures in a pull request: the before picture is the reference picture of the base commit
(`phone/app/src/screenshotTestDebug/reference/`), and the after picture is the one `screenshotCheck` renders
(`phone/app/build/outputs/screenshotTest-results/preview/debug/rendered/`); attach both PNGs for the changed preview to the pull
request body, naming which is before and which is after. Run `screenshotUpdate` after the intended change to write and commit the new
reference.

### Phone versions and signing

The phone's version has one source: `phone/phone.version`, one line `<major>.<minor>.<patch>`. Raise it by editing that line
and committing it; `phone/app/build.gradle.kts` reads it and derives the code, so no build carries a number the file does not
hold:

```
versionCode = major * 10000 + minor * 100 + patch        (0.4.0 -> 400, above every code the phones carry)
```

Keep patch below 100 so the code grows with the name. `-PphoneVersionName=<version>` names one build differently, and the
release workflow passes the release version as `UTUBOT_VERSION_NAME`; a text that is not three numbers stops the build and
names the file it came from. `VersionSourceTest` checks the built app against the file on every unit test run.

The release build is signed with the phone's key, read from `UTUBOT_PHONE_KEYSTORE` (the path), `UTUBOT_PHONE_KEYSTORE_PASSWORD`,
`UTUBOT_PHONE_KEY_ALIAS` and `UTUBOT_PHONE_KEY_PASSWORD`, or from the same four names in a gitignored `phone/keystore.properties`:

```sh
export UTUBOT_PHONE_KEYSTORE=/path/utubot-phone-release.jks UTUBOT_PHONE_KEYSTORE_PASSWORD=... \
  UTUBOT_PHONE_KEY_ALIAS=utubot-phone UTUBOT_PHONE_KEY_PASSWORD=...
cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon assembleRelease
```

With all four the release type is signed and the build writes `app-release.apk`; without them `assembleRelease` still passes
and writes `app-release-unsigned.apk`. The TV's four names are read as well, so a release built by `utubot-release.yml`, which
carries the one key of both apps, stays signed. The release type is never debuggable and minify stays off; check a build with

```sh
aapt2 dump badging phone/app/build/outputs/apk/release/app-release.apk | grep application-debuggable   # prints nothing
```

Never commit a key or a password: `*.jks` and `phone/keystore.properties` are gitignored. An update signed with another key
does not install over the installed one, so keep the key that signed the build on the phone.

### Releasing

Merging a change that touches the app to `main` releases it automatically: after the app tests pass (and the backend
tests, when they ran, did not fail), CI starts `.github/workflows/utubot-release.yml` for that commit. "Touches the app" is decided against the newest `utubot-v*` tag, so an
earlier push whose release failed or was cancelled is picked up by the next push. Documentation, backend, `scripts/` and
`.github/` changes alone never release.

The release workflow resolves the next version, builds the signed per-ABI APKs and the phone's signed APK
(`utubot-phone-<version>.apk`, from `phone/` with its own unit tests and the same key), writes `release.json` and `SHA256SUMS`,
creates the tag `utubot-v<version>` on the commit and the GitHub Release. Only one release runs at a time.

- **Notes**: the release notes are the `Changelog:` lines of the merged pull requests since the previous tag (the rule of
  `AGENTS.md`), grouped under New, Fixed and Changed, each line ending with its pull request and task key (a link when the
  release sets `UTUBOT_PR_URL_BASE` and `UTUBOT_TASK_URL_BASE`, plain text when it does not); a pull request without the
  line falls back to its title only when the title (task key, "Find and fix:" and plan-step prefixes stripped) is a whole
  readable sentence, kept whole up to 200 characters and never cut with "..."; a written `Changelog:` line wins over the
  file list, so a commit whose changed files are all internal (docs, scripts, tests, plans, devlogs) adds no line unless
  its body carries one, and a review round of a pull request in the same release adds no line of its own. The run log
  names every pull request without a line and why (`::notice::no release
  line for ...`). The server's `ai-backend/src/utubot/changelog_corrections.json` holds the owner-facing lines of
  pull requests merged without a line, by pull request number, applied to the stored history at start-up and when a
  release is recorded. On the TV, "What's new" after an update lists everything since the last seen version under New,
  Fixed and Changed, and stays away when nothing in between is visible to the owner.
  `release.json` carries the same lines without that suffix and `changelog_sources` (the pull request number, the task key
  and the pull request's https address per line), read from the `.lines.json` file the notes step writes beside the notes;
  notes can never fail a release.
- **`release.json`**: `version_name`, `version_code`, `abis`, `files` (name, SHA-256, size per ABI), `phone` (the same for
  the release's phone build, when it carries one), `changelog`,
  `changelog_sources`, `signing_cert_sha256`. A backend reads it with `utubot app sync-github` ([server.md](server.md#updates)).
- **By hand**: push a tag `utubot-vX.Y.Z` (or run the workflow with the input `tag`) to build and publish exactly that version; the
  Gradle build gets the name from the tag, the unit tests run first, and the numbers must agree with the APKs or the release stops.
  The tag must be the newest `utubot-v*` tag, its release must not exist yet, its commit must be on `main` and CI must have finished green
  for it, so a hand release can neither go backwards nor skip the tests.
- **Guards, every path**: the commit is on `main` and its app and backend tests passed — the two jobs the CI `release` job
  checks before it dispatches this workflow, and the only two the workflow asks for (a red backend blocks the automatic
  release too, because the app and the backend are one contract and a red commit is never deployed; a red extension, phone
  or live-server job does not, the APK does not come from them).
- **Check on the server**: `utubot app sync-github` also reads each APK's own manifest and refuses a package other than `dev.utubot.tv`
  or a version that differs from `release.json`.
- Secrets needed: `UTUBOT_KEYSTORE_B64` (`base64 -w0` of the keystore), `UTUBOT_KEYSTORE_PASSWORD`, `UTUBOT_KEY_ALIAS`,
  `UTUBOT_KEY_PASSWORD`. The automatic path is guarded to this repository (`github.repository` in the CI workflow); for a fork or a
  private repository change that guard and the `runs-on` label.
- Publish to your server with `utubot app sync-github` or by hand with `utubot app publish` ([server.md](server.md#updates));
  the phone build goes with `utubot app publish-phone`, which writes the feed the phone reads (`/app/phone.json`).

Everything in `main` that CI accepts is shipped, so protect `main` (pull requests, required `u-tubot CI` checks).

The workflows check out `SharedModules` and `MediaServiceCore` at the commits pinned in `.github/actions/android-env/action.yml`;
update them when you merge the base app.

### Fast dev install for the owner's devices

The app already updates itself after a release (development mode), but right after a release the fastest way to get the new APK on your own
devices is a small script that pushes it over wireless ADB. It is optional — off by default, never run in CI or by the release workflow —
and runs only when you ask for it:

```sh
scripts/dev_install.py                                  # universal APK of the latest release
scripts/dev_install.py --release utubot-v0.3.4          # a specific release
scripts/dev_install.py --apk <path to a debug APK>      # install a local build instead
```

The devices come from the gitignored file `adb-devices` in the repository root (one `host:port` per line, `#` for comments). The file is
never committed, so no personal host ever ends up in the tree:

```
# adb-devices
10.0.0.20:5555
10.0.0.21:5555
```

For every device the script runs `adb connect <host>:<port>` and then `adb -s <host>:<port> install -r` (the `-s` picks the device when
several are connected); a failing device does not stop the others, and the script exits non-zero when any of them fails. The release APK
is checked against the release's `SHA256SUMS` before it is installed, and the download goes to the gitignored `temp/`.

The tablet needs wireless debugging:

1. Settings, System, About the tablet: tap Build number seven times to enable developer options.
2. Settings, Developer options: enable Wireless debugging; the screen shows the pairing code and the port.
3. On the computer: `adb pair <host>:<port>` (enter the pairing code), then `adb connect <host>:<port>`.
4. The device shows up in `adb devices` as `host:port` — put it in `adb-devices` and the script installs to it.

Devices before Android 11 have no wireless debugging: connect over USB once, run `adb tcpip 5555`, unplug the cable and use
`host:5555` in `adb-devices` instead.

## Brand assets

The symbol (a play triangle holding a lowercase u, with the interpunct as a lime ball on its tip), the banner and the wordmark are SVGs in
`assets/brand/` with three flat colors (indigo `#4B3FE0`, white, lime `#C8F23A`; `#0F1124` behind the banner) and no fonts: the wordmark is
drawn with paths. `uv run assets/brand/render.py` renders them to the PNGs of the `stutubot` flavor (`smarttubetv/src/stutubot/res/mipmap-nodpi/`:
`app_icon`, `app_icon_alt`, `app_banner`, `app_logo`, `app_logo_semi_red`, `app_logo_semi_grey`) and to the previews in `assets/brand/png/`.
It also cuts the Settings tile icon `common/src/main/res/drawable-nodpi/settings_utubot.png` (white on transparent) from `utubot-symbol-mono.svg`
and fits it into the canvas and padding of `settings_about.png`.
It needs the cairo library (`apt install libcairo2`). Edit the SVGs, render, commit both.

## Merging upstream

`master` mirrors Electric Eel; `main` is the default branch and work lands on it through pull requests. The u·tubot layer lives in its
own packages with small hooks in upstream files ([../ai/APP_INTEGRATION.md](../ai/APP_INTEGRATION.md) lists every hook), so a sync is a
merge and a re-apply of those hooks, not a port.

### Weekly trial merge

`.github/workflows/utubot-upstream-sync.yml` runs every Monday, and on demand from the Actions tab. It fetches
`cygnusx-1-org/electriceel`, merges `electriceel/master` into a local `master`, cuts `sync/electriceel-trial` from `origin/main`, merges
`master` into it, and then runs `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug`. It never pushes, tags or
releases; `scripts/upstream_sync_check.py` does the trial merge (its unit tests are in `ai-backend/tests/test_upstream_sync.py`). A red run
means the base moved under the layer, and a conflict names the files to re-apply.

The job uses the hosted `ubuntu-24.04` runner like the other u·tubot workflows. Set the repository variable
`UTUBOT_UPSTREAM_SYNC_RUNNER` to a runner label (for example the private installation's `prx-ci`) to move it to a self-hosted runner; the
build still needs the JDK 25 and Android SDK that `.github/actions/android-env` installs.

### Doing a sync

```sh
git fetch electriceel smarttube --tags
git checkout master && git merge electriceel/master
git push origin master
git checkout -b feat/sync-electriceel origin/main && git merge master   # then open a PR
```

1. Re-apply the hooks in the files the merge conflicts on; they are one to a few lines each (grep `Utubot`/`utubot`). A conflict in a file
   missing from `ai/APP_INTEGRATION.md` is a new hook: keep it small, add the row, and do not move layer code into the upstream file.
2. Inherited workflows are guarded with `if: github.repository == 'cygnusx-1-org/electriceel'` so they stay inert here; keep new guards that
   way instead of editing inherited workflows.
3. Update the sibling checkouts and the pinned SHAs in `.github/actions/android-env/action.yml` when the base moved them.
4. Run `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug`, then build an Electric Eel flavor (`ststable`) to prove
   the hooks are inert outside `stutubot`. Note the sync and any new hook in `DEVLOG-utubot.md`.
5. Open the PR from the sync branch. The app tests must stay green; the release follows the merge as usual.

If Electric Eel stops merging upstream releases, move the layer to upstream SmartTube with the fallback plan in
[../ai/APP_INTEGRATION.md](../ai/APP_INTEGRATION.md) ("Fallback: move the layer onto upstream SmartTube") instead of carrying the base.
