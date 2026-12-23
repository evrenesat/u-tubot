# The phone stand mode plan (UTB-1326: stand mode and handheld mode, code review first)

Status: plan, nothing implemented. The hold on UTB-1326 lifts with this plan; no app code changes before it does.
Sources: the owner's ask of 23 Dec and his answers of the same day; the code review of `phone/` at `main` `75763256e`
(`/root/code/temp/phone-review-20261223/report.md`); the two-tier draft in the same folder (`plan.md`, checkpoints c1 to c8
and s1 to s7 with their goals). Line cites below were re-checked in this checkout.

## What the owner asked

Two ways to use the phone app, each with its own look: handheld (the app as it is) and stand ("an always-on second phone
on the charger"). In stand the phone listens only while u·tubot is in the foreground and on screen; it shows what the TV
plays and at which minute, the clock, and the answer to a question in progress, with the spoilers hidden; and everything on
the screen moves every 5 to 10 seconds so nothing burns into the panel. A Stand button starts it, with an optional
automatic switch when the phone charges and u·tubot is open. The code review comes first, its findings shape the plan, and
the cleanup lands before stand mode.

## What the review found (checked in the code at this commit)

Nothing blocks handheld use. Two blockers stand for stand mode only, seven majors and nineteen minors are in the report.

- **B1. Listening is not tied to the screen.** `voice/VoiceService.kt:122` returns `START_STICKY`, `:125` restarts it from
  `onTaskRemoved`, and `releaseForCourtesy` keeps the microphone with the screen off while the
  wake word is on (`voice/MicStatus.kt:54`). The 23 Dec decision ("only while the app is on screen") is not true today.
- **B2. The native side has no live answer and no usable now-playing state.** The page owns the research stream and the
  now-playing strip (`ai-backend/src/utubot/web/ui/js/phone/main.js`, `logic.js`); the native model reads the old
  `/v1/me/screen/asks` (`state/PhoneModel.kt:158`, no writer since `PhoneViewModel.kt:295`), and `model/Models.kt:16`
  `ScreenState` has no season, episode, speed or sample age, so it cannot count a minute.
- **M1.** A leftover native model polls the server and downloads a frame every 5 s that no composable shows
  (`PhoneViewModel.kt:59`, `state/PhoneModel.kt:127`).
- **M2.** A voice question is lost when no page is attached: `voice/VoiceHub.kt:28` is a `SharedFlow` with no replay and
  the only collector lives in `shell/PhoneWebScreen.kt:148`.
- **M3.** A killed WebView renderer kills the app: `shell/PhoneWebScreen.kt:328` returns `false` from `onRenderProcessGone`.
- **M4.** The WebView is never paused and never destroyed (no `onPause`, `onResume`, `onRelease` anywhere in `phone/`).
- **M5.** A failed page load stays on a full-screen error until someone taps Retry (`shell/PhoneWebScreen.kt:224`).
- **M6.** `phone/app/build.gradle.kts:20` says `versionCode = 9`, `versionName = "0.3.6"` while the phones run a newer
  build made outside the repository, the release type has no signing config and CI builds `assembleDebug` only.
- **M7.** The glue has no tests: `MainActivity`, `PhoneViewModel`, `VoiceService`, `ShellHolder`, the update path. The 409
  JVM tests all sit below it (`VoiceLoop`, the wake word, the pause policy, the update feed, the reducers).

The review's verdict, kept here: the voice core (wake word, microphone ownership, pause reasons, the page's answer stream
and spoilers) is reusable as it is; stand mode is shell and lifecycle work on top, after the cleanup.

## The build order

One chain, four blocks, cleanup first. Each step is small enough for one local model and carries one test that proves it.

| Step | What changes | Proof |
|---|---|---|
| c1 | delete the leftover native screen model and its dead code | `NoLegacyScreenClientTest` finds no `v1/me/screen` in `phone/app/src/main` |
| c2 | the page is paused in the background and destroyed on release; a server under a path prefix loads | `ShellLifecycleTest`, `ShellTest` |
| c6 | one route model (`Route`, `chromeVisible`), a smaller Activity, the native chrome as its own composables | `RouteTest` |
| c7a | app settings get their own class over the same stored keys; the theme flicker at a cold start goes | `AppSettingsStoreTest` |
| c7b | today's native screens are pinned by JVM screenshot tests (one new test tool) | `screenshotCheck` |
| c3 | the page repairs itself after a renderer kill, a load error or a network drop | `ShellRecoveryTest` |
| c4 | no recording when no page can answer; a transcript waits 10 s for the page | `VoiceLoopWakeTest`, `VoiceHubTranscriptTest` |
| c7c | every setting saves at once; the Save button goes | `SettingsEditsTest` |
| c5 | listening scope: Always, or only while u·tubot is on screen (B1) | `ListeningLauncherTest`, `VoiceSettingsStoreTest` |
| s1 | the stand policy as one pure function (button, charger, visible, idle, touch, back, battery) | `StandPolicyTest` |
| s2 | the charger and battery level behind an interface | `PowerWatchTest` |
| s3 | the window spec of stand: keep the screen on, dim, immersive; the error spot moves | `StandWindowTest` |
| s4 | the app-page bridge learns `setStand` / `standExit`, and the contract says stand is phone only | `ShellTest`, `stand-bridge.test.mjs` |
| s5a | the stand view's logic in the page: live minute, clock, now playing, next up, answer view, drift steps | `stand.test.mjs` |
| s6a | `next` in the screen state: the server derives the next episode for a series, the TV may report one | `test_screen_next.py`, `test_screens.py` |
| s5b | the stand view itself: its own design language, black, thin grey text, no spoiler body, drift | `stand-view.test.mjs`, pictures |
| s5c | the stand controller (idle timer), its two settings and the Settings rows | `StandControllerTest`, `AppSettingsStoreTest` |
| s5d | stand in the app: the Stand button, the window, the scope, the page; stand listens and leaves with the screen | `StandFlowTest`, `ListeningLauncherTest`, `RouteTest` |
| s6b | the TV reports the next YouTube video | `UtubotScreenStateTest`, `UtubotScreenPlayerTest` |
| s7 | the soak script and its two debug-only hooks (the coordinator runs the soak on the phones) | `stand-soak.sh --self-test`, `DebugExtraTest` |
| c8 | one version source and a signed, non-debuggable release build | `VersionSourceTest`, `assembleRelease` |

## Decisions taken

- **Handheld mode** is the app as it is after the cleanup; **stand mode** is the fourth route (`Route.Stand`) plus a view
  of the same page. Nothing else about handheld use changes.
- **The stand view lives in the page, not in a native screen** (B2): the page already has the answer stream, the spoiler
  rule and the now-playing logic with tests. The app adds a thin controller (route, screen on, brightness, charger, hiding
  the native chrome). A native stand screen would be about 1,000 lines of tested page logic written twice.
- **Listening has two scopes**, `Always` (today's behaviour, the default) and `ForegroundOnly`. Stand always uses
  `ForegroundOnly` and always listens, whatever the settings say; leaving stand puts the owner's own settings back
  (owner, 23 Dec: stand listens). Listening stops at `ON_STOP`, not `ON_PAUSE`, so a dialog on top does not stop it.
- **With `Always` and the app swiped away, "hey Jarvis" does nothing and makes no sound** (c4): no page exists to answer.
- **A tap or Back leaves stand**; on the charger with the automatic switch on it comes back after 30 s without a touch.
  Off the charger stand ends at the battery level the owner picks in Settings (Never, 10, 15, 20, 30, 50 %; 20 % to start,
  owner, 23 Dec). No time limit.
- **The phone is not shown over the lock screen**; `FLAG_KEEP_SCREEN_ON` holds the screen only while the Activity is
  visible, which is the decision's own wording. One dim level in stand; a brightness setting is not in this plan.
- **App updates are not held back by stand** (owner, 23 Dec).
- **Every element moves in stand**, including the clock and the reconnect line, and the gear, the microphone chip and the
  update banner are hidden there: on the S24's OLED panel a fixed pixel is the burn-in risk, and drift alone is not enough.
- **The signed build is the last step** (c8) and is signed with the key that signs today's phone builds, so it installs over
  what the phones run and nobody pairs again. The key comes from the infra agent, never from this repository.
- **Parity (`AGENTS.md`, "Two clients, one feature set")**: stand mode is the phone app and its page only. The extension row
  `phone-stand` goes into the parity matrix of `ai/BROWSER_EXTENSION_PLAN.md` section 3 in the pull request that lands it
  ("Not applicable: the extension has no always-on screen"), and the exception is written into the "Clients" section of
  `ai/CONTRACT.md`. The TV app's only change is the `next` field of the screen state it reports (s6b).
- **Not in this plan**: the minors the review lists and this plan does not fix (m3 to m12, m14 to m19 and the debug switch
  for the trigger clips) are recorded as tasks by the coordinator; stand over the lock screen, a brightness setting, a
  second language, the Firefox extension.

## Files

App, deleted (`phone/app/src/main/java/dev/utubot/phone/`): `state/PhoneModel.kt`, `data/AskStore.kt`,
`markdown/Markdown.kt`, `ui/Markdown.kt`.

App, new: `shell/ShellLifecycle.kt`, `shell/ShellRecovery.kt`, `shell/ShellChrome.kt`, `ui/Route.kt`,
`ui/SettingsRows.kt`, `ui/SettingsEdits.kt`, `update/UpdateUi.kt`, `data/AppSettings.kt`,
`stand/StandPolicy.kt`, `stand/PowerWatch.kt`, `stand/StandWindow.kt`, `stand/StandController.kt`,
`net/NoLegacyScreenClientTest.kt` (test), `VersionSourceTest.kt` (test), `phone/scripts/stand-soak.sh`, `phone/phone.version`.

App, changed: `MainActivity.kt`, `PhoneViewModel.kt`, `shell/PhoneWebScreen.kt`, `shell/Shell.kt`,
`voice/VoiceService.kt`, `voice/VoiceHub.kt`, `voice/VoiceLoop.kt`, `voice/VoiceSettings.kt`,
`voice/ListeningLauncher.kt`, `ui/SettingsScreen.kt`, `ui/Screens.kt`, `net/UtubotApi.kt`, `net/PhoneApi.kt`,
`model/Models.kt`, `state/Reducers.kt`, `update/UpdateSettings.kt`, `update/UpdateWorker.kt`,
`update/UpdatePolicy.kt`.

Page and server (`ai-backend/`): new `src/utubot/web/ui/js/phone/stand.js`, new `.../standlogic.js`,
new `src/utubot/screen_next.py`; changed `src/utubot/web/ui/js/phone/main.js`, `.../bridge.js`, `src/utubot/screens.py`,
`src/utubot/web/phone.html`, `src/utubot/web/ui/phone.css`.

TV app (`common/src/{main,test}/java/com/liskovsoft/smartyoutubetv2/common/utubot/`): `UtubotScreenState.java`,
`UtubotScreenPlayer.java`, `UtubotScreenShare.java` and their tests.

Build and docs: `phone/app/build.gradle.kts`, `phone/gradle/libs.versions.toml`, `.gitignore`,
`ai/CONTRACT.md` (addendum "Phone stand mode", plus "Clients" and "Screen state, frame and asks"),
`ai/BROWSER_EXTENSION_PLAN.md` (parity row `phone-stand`), `docs/development.md` (phone screenshots, phone versions and
signing, the soak), `AGENTS.md` (the phone signing variables), `phone/THIRD_PARTY.md` (the screenshot tool),
`DEVLOG-utubot.md`, `docs/screenshots/phone-stand/capture.cjs` (new).

## Tests

All JVM unit tests, no emulator, no device, nothing that touches YouTube or any real service (`AGENTS.md`). Gradle runs
under the lock: `flock -w 1800 /tmp/utubot-android.lock`.

- Whole phone module, the command CI runs (`.github/workflows/utubot-ci.yml:179`, JDK 17):
  `cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug`.
- Per step, the named new or changed test: `... --tests dev.utubot.phone.<pkg>.<Test>` for `NoLegacyScreenClientTest`,
  `ShellLifecycleTest`, `ShellRecoveryTest`, `ShellTest`, `RouteTest`, `SettingsEditsTest`, `AppSettingsStoreTest`,
  `VoiceSettingsStoreTest`, `ListeningLauncherTest`, `VoiceLoopWakeTest`, `VoiceHubTranscriptTest`, `StandPolicyTest`,
  `PowerWatchTest`, `StandWindowTest`, `StandControllerTest`, `StandFlowTest`, `DebugExtraTest`, `VersionSourceTest`.
- Screen pictures (c7b on, so no native screen changes unpinned):
  `cd phone && ./gradlew --no-daemon screenshotCheck`, references written with `screenshotUpdate`; the stand view's
  pictures come from `node docs/screenshots/phone-stand/capture.cjs` (Playwright, as `docs/screenshots/webui` does).
- Page: `cd ai-backend && node --test tests/js/*.test.mjs` (new `stand.test.mjs`, `stand-view.test.mjs`,
  `stand-bridge.test.mjs`; the existing `phone.test.mjs`, `spoiler.test.mjs` must stay green).
- Server: `cd ai-backend && uv run pytest -q tests/test_screen_next.py tests/test_screens.py tests/test_webui.py` and
  `uv run ruff check src/utubot/screen_next.py src/utubot/screens.py tests/test_screen_next.py`.
- TV: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotScreenState*' --tests '*UtubotScreenPlayer*'`
  (JDK 25 and the sibling checkouts; `docs/development.md`).
- Soak script, self test only in a checkpoint: `bash phone/scripts/stand-soak.sh --self-test` (a fake adb, no device).
- The two-hour soak itself is the coordinator's step on the XCover7 and the S24, on the charger:
  `bash phone/scripts/stand-soak.sh <serial> --minutes 120`.

## Acceptance

On the owner's phone, on the charger with u·tubot open, a Stand button turns the screen into a black, dim stand that shows
the clock, what the TV plays with the minute ("47 min of 112"), the next episode and the live answer with the spoiler
hidden, everything moving every 10 s; "hey Jarvis" is answered while it is on screen, the microphone indicator goes off
within two seconds when he leaves the app, a tap brings the normal app back, and the two-hour soak on both phones ends
with no crash, no error screen left after a Wi-Fi drop or a killed renderer, and no element in the same pixel for two
steps in a row.