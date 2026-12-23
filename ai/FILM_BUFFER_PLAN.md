# The film buffer plan (UTB-1335: Film buffer Auto/High/Highest, the Slow network notice, the buffer readout)

Status: plan, nothing implemented. The hold on UTB-1335 lifts with this plan; no app code changes before it does.

Precondition: this is built on PR 673's head, not on `main` as it stands. In this checkout `origin/main` is `7ca129121` and
`FilmBufferPlan`, `UtubotLinkMeter`, `UtubotLinkEstimate` and `LoadBudget.heldByCap` are **not** in it (`53d4af38b` is not an
ancestor of `origin/main`); they live on `conduktor/UTB-1127` at `a77592746`, which carries `origin/main`. So: cut the build
branch from `main` once PR 673 is merged, or from `a77592746` when it lands last. Every cite below was read at `a77592746`.

Sources: the held task's text; the addendum "Link measurement and the stream choice (addendum, 2026-12-08, UTB-1120)" in
`ai/CONTRACT.md`, whose last lines name these three as "Not yet (follow-up)"; the DEVLOG entries of 22 and 23 Dec
(UTB-1314, UTB-1334), which record the final review's major 3 ("incomplete scope"); and the code at that head.

## What is asked

The rest of UTB-1127 that PR 673's final review split off, three items, all in the film player:

1. A `Film buffer: Auto / High / Highest` setting.
2. A `Slow network` notice that names the Wi-Fi band.
3. An on-screen readout of how far ahead the film is buffered and of the download speed against the stream's bitrate.

## What the tree already has (checked at `a77592746`, not assumed)

- `FilmBufferPlan` sizes a film's buffer from its bitrate and the byte cap: `targetMs` (floor `DEFAULT_TARGET_MS` 30 s,
  ceiling `MAX_TARGET_MS` 10 min), `startMs` (20 s, 15 s after a rebuffer, or what the cap holds with a 10 % margin) and the
  5 s hysteresis. One static bitrate (`setFilmBitsPerS`) set at every open (`ExoPlayerController.openMediaSource`, the
  two-argument funnel) and cleared in `release()`.
- `TimedLoadControl.shouldContinueLoading` / `shouldStartPlayback` bypass the wrapped load control entirely for a film
  (`filmBitsPerS > 0`), and `LoadBudget.heldByCap` lets a film start when the cap is holding the loading. **Consequence:**
  the YouTube buffer sizes do nothing over a film today, yet `HQDialogController:160` still shows that category over a film
  (`UtubotFilmPlaybackSettings.Option.VIDEO_BUFFER(true)`), built by `AppDialogUtil.createVideoBufferCategory:381` from
  `PlayerData.videoBufferType` (`ExoPlayerInitializer.createLoadControl:118` reads it for the YouTube path only).
- `UtubotLinkMeter.read()` already returns one `Reading`: the p90 of large loads, the Wi-Fi link speed, the **band**
  (`band()`, `:110`: "2.4" / "5" / "6", empty on no Wi-Fi), the RSSI and whether a film stalled in the window.
  `ErrorFixerController.onFilmStall:177` already records all four on the stall failure.
- The stall notice today (`ErrorFixerController.onFilmStall`): the disk-cache notice when a cache session exists
  (`UtubotFilmCacheNotice.onStall`, "wait about N min" with "Wait and play"), else `utubot_films_stream_slow`
  (`utubot_strings.xml:104`, "This stream loads slowly. … pick another stream under Streams."), once per film
  (`mFilmStallVideoId`). No band, no numbers, no dialog.
- The player's status line exists and is used by the disk cache only: `PlayerUI.setCacheStatus` → `PlaybackFragment:1082`
  (appended after the subtitle, and only when the video has a second title), pushed by `UtubotFilmCacheController` through
  `FilmCacheStatusPush` (words must change, at most once per 5 s) with `FilmCacheText.osd` → "Cached 34 % · 18.0 MB/s".
  It ticks only while `FilmCache.instance(...).session() != null`.
- Nothing measures a film's own download speed: `ExoPlayerController.feedsLinkMeter:257` deliberately keeps film loads out of
  the link meter (their speed is the stream's, not the TV's link). The film's average bitrate is already computed at open
  (`filmBitsPerS:754` = `sizeBytes * 8 / runningSeconds`).
- The settings schema has two device-only lists that must agree: `UtubotSettingsSchemaTest.DEVICE_ONLY` (Java, Robolectric) and
  `ai-backend/tests/test_settings_schema.py:20` `DEVICE_ONLY`; `UtubotSettings` `KEY_*` must be in one of them or in
  `ai/settings/schema.json`.
- The CI parity gate (`scripts/utubot_ci_changes.py:90`) fails a pull request that touches TV `utubot` code or
  `ai/CONTRACT.md` without the extension and without the "AI feature parity" box ticked in its body.

## Decisions taken

- **The setting is a row of the player's own "Playback settings" dialog, and over a film it replaces the YouTube buffer
  category** (`HQDialogController:160`, gated on `UtubotFilmPlaybackSettings.Option.VIDEO_BUFFER`): three radio items
  Auto / High / Highest. Over a YouTube video the category stays exactly as today. Hiding the YouTube sizes over a film is not
  a loss — `TimedLoadControl` ignores them there (above), so today's row is a no-op that misleads.
- **What the three values do** (`FilmBufferPlan.targetMs` gains the choice; nothing else moves):
  - `AUTO` — today's rule, the bitrate-derived target (floor 30 s, ceiling 10 min). The default.
  - `HIGH` — `max(AUTO × 2, 90 s)`, ceiling 10 min.
  - `HIGHEST` — the ceiling, 10 min: the byte cap (`LoadBudget`, 48–160 MiB from the device's RAM and heap) is the only bound.
  - The start threshold does **not** change with the setting (20 s, 15 s after a rebuffer, the cap-aware margin), so a film
    starts as fast as today at every setting, and the byte cap does not change either, so memory use cannot grow past today's.
    A test pins "High and Highest never start later than Auto" through `LoadBudget.heldByCap`.
- **The choice is stored device-local**, as `films_buffer` in `UtubotSettings` (an int 0/1/2, next to `films_clock`,
  `film_cache`, `cut_indicator`), and added to **both** device-only lists. It is never synced and never shown on the web
  settings page: the buffer it sizes depends on this TV's RAM and heap, so another device's choice would be wrong here. No
  new preferences file, no schema entry.
- **The Slow network notice is the stall notice, extended — not a second notice.** Same trigger (`onFilmStall`), same
  once-per-film guard, same long toast, after the disk-cache notice declines (which keeps its "Wait and play" action). When
  the Wi-Fi reading is known it says the band, the link and what the stream needs, all in Mbit/s:
  `Slow network: 2.4 GHz Wi-Fi at 72 Mbit/s. This stream needs 64 Mbit/s. Playback waits for it. For a smaller file pick
  another stream under Streams.` When the band or the link is not known (ethernet, no reading, nothing measured yet) today's
  `utubot_films_stream_slow` text is shown unchanged — no invented numbers. The stall failure keeps its link details.
- **The readout is the same status line, for a film with no disk-cache session** (the cache line wins when there is one, so
  the viewer never sees two speed numbers): `Buffered 1:24 · 12.4/8.0 MB/s` — buffer ahead (`getBufferedPositionMs() −
  getPositionMs()`, `m:ss`, `h:mm:ss` past an hour as `UtubotMenu:188` does), then the film's measured download speed over
  the stream's average bitrate, both in MiB/s with one decimal as `FilmCacheText.speed` does. Pushed through the existing
  `FilmCacheStatusPush` (5 s) and `PlayerUI.setCacheStatus`, so no TV-module change and no new view. The stream's average
  bitrate is the number `ExoPlayerController.filmBitsPerS:754` already computes at open and hands to `FilmBufferPlan`; the
  readout reads it from there (one number, not a second computation), and shows the speed alone while it is 0.
- **The readout is always on for a film**, with no new toggle: it is the diagnostic the owner asked for, it sits in the place
  and at the cadence of the cache line already shipped, and a toggle would be a second setting for one line. It is cleared on
  a new video and on release, like the cache line.
- **The film's download speed is its own window**, not the link meter's: `UtubotFilmSpeed` keeps the film's media loads of the
  last 20 s and returns their mean (`ExoPlayerController`'s load event feeds it for a film, the same event that keeps film
  loads out of `UtubotLinkMeter`). The link meter and the stream choice are untouched.
- **Parity:** the extension has no film player, so all three are TV-only, exactly as `film-link` already says. The `film-link`
  row of `ai/BROWSER_EXTENSION_PLAN.md` section 3 is extended in words (no new row, so
  `test_parity_matrix_rows_have_unique_stable_ids` stays green) and the `ai/CONTRACT.md` addendum's "Not yet (follow-up)" line
  is replaced by what is built. The pull request ticks the CI parity box.
- **Not in this plan:** the stall record's `throughputKbps` and `hosts` (they stay NULL until a film's source is a timed load,
  per the contract); a per-title buffer choice; a buffer setting for YouTube videos; a second language for the new strings
  (Crowdin); any change to the disk cache, the stream choice or the link estimate.

## The build order

One chain; each step is small and carries the test that proves it. s1 to s4 are `:common`, s5 is the docs and the run.

| Step | What changes | Proof |
|---|---|---|
| s1 | `FilmBufferPlan.Choice` (AUTO/HIGH/HIGHEST) and the target rule; the choice set and cleared with the bitrate at every open; `UtubotSettings.filmsBuffer()` / `setFilmBuffer()` (`films_buffer`) and both device-only lists | `FilmBufferPlanTest` (Auto as today, High = 2× with the 90 s floor, Highest = the ceiling, all three never start later than Auto, an unknown bitrate keeps the floor), `UtubotSettingsSchemaTest`, `test_settings_schema.py` |
| s2 | the dialog: over a film the buffer category is "Film buffer" Auto/High/Highest and picking one writes the setting and re-opens nothing; over a video today's category is unchanged | `FilmBufferCategoryTest` (Robolectric: three items, the stored one marked, the video path untouched; `UtubotFilmPlaybackSettingsTest` stays green as it is) |
| s3 | `UtubotSlowNetworkNotice` and its string; `onFilmStall` asks it after the cache notice declines | `UtubotSlowNetworkNoticeTest` (2.4/5/6 GHz named, the two speeds in Mbit/s, the fallback text when the band or the link is unknown), `ErrorFixerControllerTest` (one notice per film, the cache notice still first) |
| s4 | `UtubotFilmSpeed`, `UtubotFilmBufferOsd`, `UtubotFilmBufferController`, the film feed in `ExoPlayerController`, the controller registered in `PlaybackPresenter`'s `isBuiltIn()` block | `UtubotFilmSpeedTest` (the window, the mean, an empty window reads 0), `UtubotFilmBufferOsdTest` (the line, `m:ss`/`h:mm:ss`, one decimal), `UtubotFilmBufferControllerTest` (a film only, no session, cleared on a new video), `FilmLinkMeterFeedTest` (a film load feeds the speed and still not the meter) |
| s5 | `ai/CONTRACT.md`, `ai/BROWSER_EXTENSION_PLAN.md`, `ai/APP_INTEGRATION.md` (this change's rows, and PR 673's two missing ones: the link-meter feed and the stall's link details), `DEVLOG-utubot.md`; the full suite, the emulator run and the happy path | the commands under Tests |

## Files

Common, new (`common/src/main/java/com/liskovsoft/smartyoutubetv2/common/`): `utubot/UtubotFilmSpeed.java`,
`utubot/UtubotFilmBufferOsd.java`, `utubot/UtubotFilmBufferController.java`, `utubot/UtubotSlowNetworkNotice.java`.

Common, changed: `exoplayer/other/FilmBufferPlan.java`, `exoplayer/other/TimedLoadControl.java`,
`exoplayer/controller/ExoPlayerController.java`, `app/models/playback/controllers/HQDialogController.java`,
`app/models/playback/controllers/ErrorFixerController.java`, `app/presenters/PlaybackPresenter.java`,
`utils/AppDialogUtil.java`, `utubot/UtubotSettings.java`, `src/main/res/values/utubot_strings.xml` (six strings: the setting's
title and its three items, the slow network text, the readout line). `UtubotFilmPlaybackSettings.java` is not touched: its
`VIDEO_BUFFER` gate is the row's switch as it is.

TV module: none. The readout goes through `PlayerUI.setCacheStatus`, which `PlaybackFragment:1082` already implements, and the
embed player's no-op stays a no-op.

Tests, new (`common/src/test/java/com/liskovsoft/smartyoutubetv2/common/`): `utubot/FilmBufferCategoryTest.java`,
`utubot/UtubotSlowNetworkNoticeTest.java`, `utubot/UtubotFilmSpeedTest.java`, `utubot/UtubotFilmBufferOsdTest.java`,
`utubot/UtubotFilmBufferControllerTest.java`. Tests, changed: `exoplayer/other/FilmBufferPlanTest.java`,
`exoplayer/other/TimedLoadControlTest.java`, `exoplayer/controller/FilmLinkMeterFeedTest.java`,
`app/models/playback/controllers/ErrorFixerControllerTest.java`, `utubot/UtubotSettingsSchemaTest.java`.

Backend and docs: `ai-backend/tests/test_settings_schema.py` (the device-only set), `ai/CONTRACT.md` (the addendum's follow-up
line), `ai/BROWSER_EXTENSION_PLAN.md` (the `film-link` row), `ai/APP_INTEGRATION.md` (the hook rows), `DEVLOG-utubot.md`.

## Tests

All JVM unit tests, no emulator, nothing that touches YouTube or any real service (`AGENTS.md`). Gradle under the lock:
`flock -w 1800 /tmp/utubot-android.lock` (`docs/development.md:334`), JDK 25 and the SDK with the two sibling checkouts
(`docs/development.md:125-126`).

- Whole module, the command CI runs: `./gradlew :common:testStutubotDebugUnitTest` (the last recorded run at that head, the
  DEVLOG of UTB-1334: 302 classes, 2966 tests, 0 failures, 7 skipped — the skips pre-existing `assumeTrue` classes).
- Per step, the named classes: `./gradlew :common:testStutubotDebugUnitTest --tests '*FilmBufferPlan*' --tests
  '*TimedLoadControl*' --tests '*FilmBufferCategory*' --tests '*UtubotSlowNetworkNotice*' --tests '*UtubotFilmSpeed*' --tests
  '*UtubotFilmBufferOsd*' --tests '*UtubotFilmBufferController*' --tests '*FilmLinkMeterFeed*' --tests '*ErrorFixerController*'`.
- The TV module still builds and its player classes stay green: `./gradlew :smarttubetv:assembleStutubotDebug
  :smarttubetv:testStutubotDebugUnitTest --tests '*PlayerOverlayLayout*' --tests '*FilmDetailsActivity*'`.
- Settings and parity: `cd ai-backend && uv run pytest -q tests/test_settings_schema.py tests/test_ci_changes.py` and
  `uv run ruff check tests/test_settings_schema.py`.
- On an emulator, in a network namespace with no route out, against `scripts/emulator_mock_backend.py` and
  `scripts/emulator_mock_films.py` (`docs/development.md`): play a film and read the line under the title ("Buffered m:ss ·
  x.y/z.w MB/s"), switch Film buffer to Highest and watch the buffer ahead grow, then run the happy path over the debug APK:
  `scripts/happy_path.sh smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_<version>_<abi>.apk` — its film and player steps
  must pass unchanged (AGENTS.md: a change to a screen the suite walks keeps its step working in the same pull request).
- The slow-network text and the band are checked in the unit tests, not on the emulator: the mock backend gives no Wi-Fi
  reading, so `UtubotLinkMeter.band` is empty there and the fallback text is what an emulator run would show.

## Acceptance

On a film played over Wi-Fi: the player's Playback settings show **Film buffer** with Auto / High / Highest (and a YouTube
video still shows the old buffer sizes), Highest keeps visibly more of the film ahead than Auto on the line under the title
(`Buffered 1:24 · 12.4/8.0 MB/s`, the measured download speed over the stream's own bitrate), the film still starts as fast as
before at every setting, and a stall on 2.4 GHz Wi-Fi shows one message naming the band and the two speeds instead of today's
"pick another stream" — while a film with the disk cache on keeps its "wait about N min" notice with "Wait and play".