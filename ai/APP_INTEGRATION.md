# u·tubot app integration

u·tubot is an AI layer on the Electric Eel fork of SmartTube. It ships as the product flavor `stutubot`
(`applicationId dev.utubot.tv`, label "u·tubot", installs beside Electric Eel). Wire contract: `ai/CONTRACT.md`.

All new code lives in `common/.../common/utubot/` and `smarttubetv/.../tv/utubot/`. Upstream files only carry small hooks,
listed below. Every hook is gated by `UtubotSettings.isBuiltIn()` (`BuildConfig.UTUBOT_ENABLED`, true only in `stutubot`),
so the other flavors behave as before.

## Touched upstream files

| File | Change | Why |
|---|---|---|
| `common/build.gradle` | `stutubot` flavor, `UTUBOT_ENABLED/URL/TOKEN` BuildConfig fields (empty by default), `utubot.properties` reader | optional build-time defaults |
| `leanbackassistant/build.gradle` | `stutubot` flavor with `matchingFallbacks` | module variant matching |
| `smarttubetv/build.gradle` | `stutubot` flavor, applicationId, version, release signing from `UTUBOT_KEYSTORE*` or `keystore.properties`, APK name `u-tubot_<ver>_<abi>.apk` (`_preview` for `-PappIdSuffix`), `buildFeatures.resValues` on for the flavor's `search_authority`/`search_suggest_intent_data` resValues | side-by-side install, signed releases |
| `common/src/stutubot/res/values/update_urls.xml` | empty `update_urls` array | no built-in update source: the stored `update_url` of the imported setup is used |
| `app/presenters/dialogs/AppUpdatePresenter.java` | `getUpdateUrls()`: stored setup URL (or the one derived from the backend) for the built-in flavor, none means no check; the update dialog opens for the built-in flavor (automatic and manual), with "Not now" and the dismissed version name and code stored so the automatic check stays silent for that build until a newer one; `startAutomatic()` asks the channel on every scheduled check regardless of the shared checker's short "recently checked" window; `UtubotUpdateChecker` instead of the shared checker; an update found while the player is open or the app is in the background is reported to `UtubotUpdates.onUpdateDeferred()` | self-update from the user's own backend, https-only downloads, no lost prompt |
| `app/presenters/dialogs/BootDialogPresenter.java` | `UtubotUpdates.start` instead of the one check at boot | check shortly after the start, then every 6 hours |
| `app/presenters/dialogs/BootDialogPresenter.java` (second line) | `UtubotSettingsSyncRunner.start` beside `UtubotUpdates.start` | the settings sync (`ai/WEB_SETTINGS_PLAN.md`): a round at start, then every 30 s while the app is in front, plus one open "anything new?" request (long poll, 20 s) so a web change arrives within seconds |
| `common/.../utubot/UtubotSecretOffer.java`, `UtubotSettingsSync` (secrets) | new: the one question before a token this TV holds is kept on the server; the server's Real-Debrid token and add-on address are written to the same `UtubotSettings` entries the films developer entry reads | decision D2 of `ai/WEB_SETTINGS_PLAN.md`: no silent upload, one set of storage |
| `common/.../proxy/ProxyManager.java` | after it installs the web proxy's `Authenticator`, hands it to `UtubotRdProxy.onWebProxyAuthenticator` (gated by `BuildConfig.UTUBOT_ENABLED`) | the Real-Debrid SOCKS login chains to the web proxy's login instead of replacing it; Android has no `Authenticator.getDefault()`, so the utubot side cannot read the previous default itself (UTB-1320, PR 717) |
| `tv/utubot/UtubotAppHooks.java` | `UtubotSettingsSyncRunner.requestNow` when a non-player screen resumes | the app came back to the front: look at the server now |
| `tv/utubot/UtubotAppHooks.java` | `UtubotUpdates.start` when a non-player screen resumes | the update schedule was started by the splash alone, so a TV opened as the home screen (no splash) never checked for an update (UTB-2802) |
| `tv/utubot/UtubotAppHooks.java` (screen at speech start) | `UtubotScreenShare.setAway` when the last resumed activity pauses, `setScreen(OTHER)` when a dialog resumes while away | the TV reports the `away` screen once, so an answer knows the app was not in front (F1a) |
| `tv/ui/main/MainApplication.java` | `UtubotAppHooks.install` | busy badge on every screen but the player, which screen is up (video menu), the screen state of the cut-ready pop-up, and the cut watcher started |
| `tv/utubot/UtubotAppHooks.java` (crash reports) | `UtubotPlayerLog.init`, `AnrWatchdog.start`, `ReportUploader.start`, lifecycle events and the screen name in the existing activity callbacks | crash reports and the player event log, sent to the backend while nothing plays (issue 301) |
| `tv/ui/main/MainApplication.java` (crash reports) | one `UtubotPlayerLog.error` line where an exception is swallowed | a swallowed exception is in the log |
| `tv/ui/main/MainApplication.java` (Rx errors), `app/presenters/SplashPresenter.java` | `UtubotRx.install` instead of a bare `RxHelper.setupGlobalErrorHandler()` | disposed in-flight requests no longer kill the app; other Rx errors go to SmartTube's handler |
| `exoplayer/controller/ExoPlayerController.java` (player log) | `UtubotPlayerLog.event`/`error` lines in `openMediaSource`, `onPlayerStateChanged`, `onPositionDiscontinuity`, `onTracksChanged`, `onPlayerError`, decoder callbacks, `selectFormat`, `release`; `openMediaSource` and `openProgressiveUrl` refuse a missing player or address; `releasePlayer` catches a `RuntimeException`; `onTracksChanged` skips a selection of no track | the player's events, and the crash risks of the direct stream path (issue 301) |
| `exoplayer/controller/ExoPlayerController.java` (audio state) | `UtubotAudioState.log` in `openMediaSource` (after the `player.open` event) and at the top of `release` (after the `player.release` event); the two mic moments (`mic.start`, `mic.end`) are logged from `UtubotSpeechInput`, a u·tubot class, not an upstream file | one `audio.state` line around every u·tubot playback, so a report shows the TV's audio system when the sound was lost (UTB-1324) |
| `app/models/playback/controllers/VideoLoaderController.java` (player log) | `loadFilm` refuses a film without a stream address and logs `film.load` | same |
| `tv/ui/playback/PlaybackActivity.java` (player log) | `key.back` event; `onKeyDown` skips the game pad keys while the fragment is missing, and routes the media next/previous and channel down/up keys to the Inbox navigation controller when a playing result is an Inbox result (the player's key chain does not carry them) | same |
| `diagnostics/AppExits.java` | `recordCrash` adds the screen and the last events, flushes the player log; `KIND_ANR` | same |
| `tv/ui/playback/PlaybackFragment.java` (clock) | corner clock and end-time visibility from `UtubotClockPolicy`, re-applied in `setVideo` and `updateEndingTime` | the film's own clock choice (issue 300) |
| `tv/ui/playback/PlaybackFragment.java` (player clock) | `updatePlayerClock` shows/hides `player_clock` and sets its text from `UtubotPlayerClockPolicy` on the controls show/hide, refreshes at each minute boundary while visible, cancels in `onDestroyView`; the view is looked up per call, never cached | the small digital clock while the player controls are up (UTB-1253) |
| `res/layout/lb_playback_fragment.xml` (player clock) | the `player_clock` TextView, bottom-left corner (the root is a FrameLayout), gone by default, the last child so the scrim and the controls dock do not cover it | the small digital clock while the player controls are up (UTB-1253) |
| `tv/ui/mod/leanback/playerglue/tweaks/PlaybackTransportRowPresenter.java` (clock) | `refreshEndingTime`, `onSetEndingTimeLabel` asks `UtubotClockPolicy.timeLine` | the Remaining line is off over a film until the clock is on |
| `tv/ui/playback/other/VideoPlayerGlue.java` (clock) | the `UtubotClockAction` in the second row, `refreshTimeLine` | the Clock button |
| `exoplayer/controller/ExoPlayerController.java` (film subtitles) | `openProgressiveUrl` keeps the film's source and merges the subtitles of the title it carries (`mFilmAttached`, the four most recent), `setFilmSubtitle` (always the plain file of the subtitle: one the source carries is only selected, one it does not carry is merged in with one open), `selectFilmSubtitle` (after the tracks changed), `setFilmSubtitleTiming` and `syncFilmSubtitleTiming` (the timing map — the offset of sync + delay and the scale — of the selected internet subtitle, sent to the text renderer as a player message; the identity for any other track, put back when the subtitle is selected again), `setTextRenderer` (the view passes the player's text renderer), `rememberedFilmSubtitleChoice` in `setVideo` (`UtubotFilmSubtitles.carriedChoice`: the title's own pick, or the subtitle the release ended up with in the language the account asks now, when its plain file is on the TV — the carried choice seeds the timing), `openMediaSource(…, textMerge)` so the merged-source rule stays away from a text merge, reset in `setVideo` and `release` | a subtitle from the internet side-loaded next to the file's tracks (issue 300); a switch that no longer opens the source again (UTB-1247); the carry follows the account's on or off (UTB-1319); a subtitle already on the TV is carried by the first source, so no ask and no second prepare at startup (UTB-1654); a synced subtitle plays back shifted without the picker (UTB-2467); a new delay, a sync and an undo are a message to the renderer, not a new file and no reopened source (plan run 15, b3) |
| `exoplayer/controller/ExoPlayerController.java` (film start and first-frame seeks) | `UtubotFilmStart.begin`/`carriedSubtitle` in `openProgressiveUrl`, the `prepare` phase in `openMediaSource`, the subtitle line in `setFilmSubtitle` (the language alone, never the picker's label of the file), the first frame in `onRenderedFirstFrame`, the gaps and `playing` in `onPlayerStateChanged` (`gapDetail`: the buffered share and the disk cache's), `summary` in `release`; a seek before the first frame is kept as a pending position (`setPositionMs`, `getPositionMs`) and applied once after the frame and the first play's listeners, so a film's resume and a cut's jump are one seek after output instead of a flush before it | where the first seconds of a film go, in logcat (`adb logcat -s UtubotFilmStart`): the loading pause a few seconds into every episode was the subtitle merge opening the source again (UTB-1654); a film resumed inside a cut-dropped range hung at BUFFERING because the resume seek and the cut jump flushed the decoder before its first frame (UTB-3237) |
| `app/models/playback/manager/PlayerEngine.java`, `tv/ui/playback/PlaybackFragment.java`, `tv/ui/widgets/embedplayer/EmbedPlayerView.java` | `setFilmSubtitle(file, id, lang)` (the plain file) and `setFilmSubtitleTiming(offsetMs, scale)`; the fragments also pass the factory's text renderer (`setTextRenderer`) | the controller's way to the player — the language only, so no line of the film-start trace holds a title (UTB-1654); the timing of a delayed or synced subtitle (plan run 15, b3) |
| `tv/ui/playback/other/VideoPlayerGlue.java` (subtitles) | the "Subtitles" action for a film in place of the CC button | one picker for the file's tracks and the internet's |
| `smarttubetv/src/stutubot/res/` | app label; icon, alternative icon, banner and the three header logos, rendered from `assets/brand/*.svg` by `assets/brand/render.py` | own identity, not Electric Eel's |
| `smarttubetv/src/stutubot/AndroidManifest.xml` | literal `android:label="u·tubot"` on `<application>` (merged over main's `@string/app_name`; keep both the same) | the system installer's "App installed" screen read the label without resources and showed the class name |
| `smarttubetv/src/main/AndroidManifest.xml` | `uses-feature` `leanback`, `usb.host` and `bluetooth` with `required="false"` and `tools:node="replace"` (a library's required feature wins the merge otherwise) | the package installs on a tablet; `UtubotTabletManifestTest` |
| `smarttubetv/src/main/AndroidManifest.xml` | one `activity` entry for `tv/utubot/UtubotBriefingActivity` (the briefing screen, next to the release notes) | the briefing WebView host; a new screen in the app's own manifest, no upstream code changed |
| `smarttubetv/src/stutubotDebug/AndroidManifest.xml` | one exported debug `activity` entry for `harness/BriefingHarnessActivity` | the happy-path step 8 starts the briefing with one `am start`; debug builds only |
| `common/src/stutubot/res/values/links.xml` | releases, sources, web site, feedback and About addresses of this repository, no donations, no Submit data server, the "Based on Electric Eel and SmartTube" credit | no upstream link is shown as ours |
| `common/src/stutubot/res/values/release_notes.xml` | release notes URL of this repository, tag prefix `utubot-v` | Settings, Updates, Release notes lists our releases only |
| `common/src/stutubot/res/values-da`, `values-fi` | the strings whose translation says "Electric Eel" | the app is called u·tubot |
| `leanbackassistant/src/stutubot/res/values/strings.xml`, `values-tr/strings.xml` | search label and description (main has a Turkish one that says Electric Eel), and the release-value `search_authority`/`search_suggest_intent_data` strings | Android TV search settings |
| `leanbackassistant/src/stutubot/AndroidManifest.xml`, `res/xml/searchable.xml` | the provider authority `${applicationId}` replacing the main manifest's literal, the searchable referencing the two strings above | a preview build installs beside the release app and the search assistant never queries another app's authority (UTB-2045) |
| `common/src/main/res/values/release_notes.xml` | `release_notes_tag_prefix`, empty | other flavors list every release |
| `common/src/main/res/values/about_links.xml` | addresses and credit of the short About, defaults are Electric Eel's | flavors override them |
| `misc/GitHubReleases.java` | `parse(json, tagPrefix)` keeps only the tags that start with the prefix; the changelog of the update channel (`update.json`) stands in when GitHub fails; `isInstalled` | one repository holds more than app releases; Settings, Updates, Release notes is the one place for them |
| `app/presenters/settings/AboutSimpleSettingsPresenter.java` | addresses from the resources above, no row without an address, Server row (built-in flavor), credit row | per-flavor About |
| `app/presenters/settings/UpdatesSettingsPresenter.java` | update check interval and development mode (moved from the u·tubot panel); a built-in switch "Check for u·tubot updates" (`update_checks`, synced as `updates.checks`; off stops the automatic check, the manual one stays); the release list marks the installed version; the update channel as fallback | release notes of the flavor only |
| `app/presenters/ReleaseNotesPresenter.java` | `openLink`: the What's new update link (`utubot-update:now`) starts the update; every other link stays a QR code | the What's new page opens the update from its link |
| `misc/AppDataSourceManager.java` | Settings, Debugging only with a Submit data server (`DataSubmitter.isConfigured`) | diagnostics must not go to Electric Eel's server |
| `misc/AppDataSourceManager.java` | Settings, Films with its own tile icon `R.drawable.settings_utubot` | the Films settings section (issue 373) |
| `app/presenters/settings/UpdatesSettingsPresenter.java` | the "Films developer entry" switch and the "Films (developer)" button (moved to Settings, Films; `UtubotFilmsSettingsPresenter`) | Films is a released feature (issue 373) |
| `common/.../utubot/UtubotSettings.java` | `isFilmsDeveloperEnabled()` returns `isBuiltIn()`; the `setFilmsDeveloperEnabled` setter and `KEY_FILMS_DEV` are gone | Films is on for the built-in flavor, off in the credits-only flavors (issue 373) |
| `app/presenters/settings/UtubotSettingsPresenter.java` | the "u·tubot web admin" entry, after "Pair with code", only in the built-in flavor: it asks the backend for a one-time sign-in link and opens it (`UtubotWebAdmin`); a QR sheet opens only when no browser is installed | open the web admin on the TV, signed in (issue #203) |
| `diagnostics/DataSubmitter.java` | `isConfigured`, `autoSubmit` does nothing without it | same |
| `.gitignore` | `utubot.properties`, `temp/` | local secrets and scratch |
| `app/models/data/Video.java` | `utubotMark` field (copied in `copy`) | label of the card mark |
| `app/models/data/Video.java` | `inboxKind`, `inboxId` and `inboxVideo` fields (copied in `copy`) | carries an Inbox result's kind and id with the tile (u-tubot#272) and the grouped Inbox tile's results, pending work and date (UTB-3550) |
| `app/models/data/VideoGroup.java` | `isHiddenByUtubot` in the add-filter chain | hides or marks a card from the cached verdict |
| `app/models/data/VideoGroup.java` | `ACTION_MERGE`, `mergeKey`, `mergeShown`, and `mMergedKeys` in `add` | a refreshed row merges new videos in front and keeps shown cards; next pages cannot repeat a merged video (UTB-3555) |
| `tv/adapter/VideoGroupObjectAdapter.java` | `merge` after `append` | adds new cards in front of the shown row with one insert notification and keeps the shown cards instead of replacing the row (UTB-3555) |
| `tv/ui/browse/video/GridFragmentHelper.java` | `mergeShown(adapter, group, grid, max)` after `findRelatedAdapter`: `selected = grid != null ? Math.max(0, grid.getSelectedPosition()) : 0`, `keepPlace = grid != null && (grid.hasFocus() || selected > 0)`, calls `adapter.merge(group, selected, max, keepPlace)` | a row the viewer is in or scrolled keeps its cards in place and gets new videos to the left; a row never touched shows new videos first (UTB-3600) |
| `tv/ui/browse/video/MultipleRowsFragment.java` | `ACTION_MERGE` in `isComputingLayout` (a merge during a layout pass is skipped, the row stays and the next refresh merges it); `update` branch before `group.isEmpty()`: with the adapter, finds the row holder and its `ListRowPresenter.ViewHolder.getGridView()` (else null), calls `GridFragmentHelper.mergeShown(..., UtubotRowMerge.MAX_ROW_VIDEOS)` and returns (no `restorePosition()`, no `freeze`); without the adapter sets `ACTION_APPEND` and adds the row as a new one | the classic skin merges a background refresh into the row on screen instead of removing and rebuilding it (UTB-3600) |
| `tv/ui/modern/browse/ShelfListModel.java` | `Listener.gridOfShelf(int position)` returning `@Nullable BaseGridView`; `apply` branch before `group.isEmpty()`: with the adapter, finds its shelf index, calls `GridFragmentHelper.mergeShown(..., mListener.gridOfShelf(index), UtubotRowMerge.MAX_ROW_VIDEOS)` and returns; without the adapter sets `ACTION_APPEND` and adds a new shelf | the modern and hybrid skins merge a background refresh into the shelf on screen instead of removing and rebuilding it (UTB-3600) |
| `tv/ui/modern/browse/ModernRowsView.java` | `gridOfShelf(position)` next to `onShelfInserted`: `findViewHolderForAdapterPosition(position)` and returns `((ShelfViewHolder) holder).mItems` when it is a `ShelfViewHolder`, else null | gives the shelf's grid to the merge so cards keep their place when the shelf is focused or scrolled (UTB-3600) |
| `tv/ui/common/LeanbackActivity.java` | `dispatchKeyEvent` first line records each key-down time through `UtubotMergeGate.onKeyDown(SystemClock.elapsedRealtime())` | the wait of a background merge after the last key (UTB-3601) |
| `tv/ui/browse/video/VideoGridFragment.java` | `ACTION_MERGE` in the `isComputingLayout` guard and a branch after `ACTION_SYNC` before `group.isEmpty()`: with a non-empty adapter, calls `GridFragmentHelper.mergeShown(mGridAdapter, group, getBrowseGrid(), UtubotRowMerge.MAX_GRID_VIDEOS)` and returns; an empty grid falls through to `mGridAdapter.add(group)` | the classic grid merges a background refresh into the cards on screen (UTB-3601) |
| `tv/ui/modern/browse/ModernGridView.java` | `ACTION_MERGE` branch after `ACTION_SYNC`: only when `!isEmpty() && !mStale`, calls `GridFragmentHelper.mergeShown(mAdapter, group, mGridView, UtubotRowMerge.MAX_GRID_VIDEOS)` and returns; else falls through | the modern and hybrid grids merge a background refresh into the cards on screen (UTB-3601) |
| `misc/HiddenVideoResolver.java` | `UtubotManager.resolve(...)` zipped into the existing resolve | one assess call per row emission, bounded by wait_ms and a hard timeout; failures show the videos unfiltered. It emits on the main thread: the rows are shown from what the resolver emits, so a background thread here changed the grids' adapters off the UI thread (empty Modern screen) |
| `app/presenters/SplashPresenter.java` | `UtubotPairing.promptIfNeeded` | first-launch pairing dialog when no token |
| `app/models/playback/controllers/VideoLoaderController.java` | `UtubotClientCaptions.onFormatInfo` after the censored-words hook | hands the original-language and the user-language caption tracks to the backend once per video per session, so it need not fetch them from YouTube, and reports a video with no caption track |
| `app/presenters/dialogs/menu/VideoMenuPresenter.java` | `UtubotMenu.append` (two places) | AI answer, Summary panel toggle, Prepare HQ captions, Director's cut, Describe by voice… |
| `app/presenters/BrowsePresenter.java` | `UtubotBrowseCache`, gated by `UtubotSettings.isBuiltIn()`: on focus replay the last groups from memory or disk, refresh in the background when the "Browse refresh" minutes have passed, reuse the row ids so rows update in place (grid focus restored), save and append emitted groups, no progress bar or error page while cached content is shown; account and locale changes invalidate it, `refresh()` stays a manual network load. A background refresh of rows and grids merges them (`ACTION_MERGE`: new videos in front, shown cards kept, rows the answer no longer has kept on screen, new rows below the shown ones, grid cards kept under focus), while the refresh button replaces them and the channel-uploads multi-grid keeps replacing; the merge waits 3 s after the last key, while no dialog is open and the screen is shown (`UtubotMergeGate`, `whenQuiet`), and leaving the section or pressing refresh drops a waiting merge; the cache gets the merged rows. A section's layout type is stored with its groups, so a style change (Playlists style, History shorts, Channels old look) drops its cache instead of replaying the groups into another fragment. The channel-uploads multi-grid replays both cached columns without an uploads request (also when "auto load" is off) and restores the cached uploads column when their refresh fails; removed/hidden cards leave the cache at once, including cards removed while the refresh is still loading, and a cache dropped during that refresh isn't written back by its completion. | stale-while-revalidate for every browse section (u-tubot#65); a background refresh keeps the card under focus (UTB-3600) |
| `app/presenters/BrowsePresenter.java` | `UtubotProcessedSection` mapping, gated by `UtubotSettings.isBuiltIn()`: the sidebar section past the other entries, its grid loaded from `UtubotManager.processedObserve(50)` (not YouTube), tiles in the backend's newest-first order, the processed line in the second title, the browse cache reused, the empty and failed states through `UtubotSectionError`; a tile click goes through `UtubotProcessedOpen` instead of `VideoActionPresenter`. A `UtubotSettings` connection listener drops that section's cache and cancels its in-flight cached refresh when the backend address or token changes, so another connection's user's tiles aren't replayed; without a backend it shows the setup hint. | the Processed section (u-tubot#66, steps 3-4) |
| `app/presenters/BrowsePresenter.java` | `UtubotInboxSection` mapping, gated by `UtubotSettings.isBuiltIn()`: the sidebar section as a `TYPE_LIST` dense list loaded from `UtubotManager.inboxVideosObserve(50)` (`GET /v1/inbox/videos`, not YouTube), one row per video, the rail's unread badge from the grouped unread count, read-all when the section opens (tracked apart from the section loads, which dispose their actions), and `UtubotInboxOpen` for a row click | the grouped Inbox section (UTB-3550), u-tubot#160, #223, #272 |
| `app/presenters/BrowsePresenter.java`, `app/models/data/Video.java` | `UtubotLaterSection` (id 29) mapping, gated by `UtubotSettings.isBuiltIn()`: one grid from `UtubotManager.shelfObserve(50)`, the three backend groups flattened waiting, processing, ready; the `shelf*` fields on a tile carry its state and ready results so `UtubotLaterOpen` can open the video, its Summary, an answer or the captions; the browse cache is reused, and the connection listener drops this section's cache too | the Later shelf (u-tubot#16), the same list as the backend's web Later page |
| `app/presenters/service/SidebarService.java` | the Processed default section, past the other entries and before Settings, only when `UtubotSettings.isBuiltIn()`; the saved sidebar keeps the ids of the default sections it knew, and a restore adds a current default missing from them once (a section the user turned off stays off), so existing installs get the section. The Later section is a current default added the same way, between Inbox and Films | the built-in flavor's sidebar, no change in the other flavors |
| `app/presenters/BrowsePresenter.java`, `app/presenters/service/SidebarService.java`, `app/models/data/Video.java` | the Films default section (`UtubotFilmsSection.ID` 28, past Inbox, before Settings), built-in flavor only: a `TYPE_ROW` section whose rows (Continue watching, the library by type, a search tile) `BrowsePresenter.updateFilmsRows` draws from `UtubotFilmsBrowse`, with no activity in between; `Video.filmCard` marks a poster, `onVideoItemClicked` opens the film details screen, a long press opens nothing. Not cached (`isCacheableSection`) | Films is a real section of the main browse screen (#328); the rail click no longer opens an app (`openSectionApp` and its hooks in `ModernBrowseFragment` and `BrowseFragment` are gone) |
| `app/models/data/Video.java` | `releaseFacts` field (copied in `from(Video)`, kept by `UtubotBrowseCache`) | the film release a Processed tile names, as `GET /v1/processed` states it (#393) |
| `common/.../utubot/UtubotProcessedOpen.java` | new: `isProcessed` (the card's group carries the section, also on a cached replay), `open` requests the video's HQ captions and starts the normal playback path (`PlaybackPresenter.openVideo`), except a film release (known, or with the server's facts, or found in the server's Processed list), which goes to `UtubotFilmCutOpen.route` and the film player; a film id never reaches the YouTube player (#393); nothing carries or applies a cut | a Processed tile opens with its HQ captions; the #64 cut controller opens it with the chosen or last-used cut, else offers the ready ones, as at any video start (u-tubot#66, step 4) |
| `common/.../utubot/UtubotCaptionsOpen.java` | new: one video's selection request, taken by the player (`take`) with a short expiry | the tile's caption request reaches the playback without changing the automatic setting |
| `app/presenters/PlaybackPresenter.java` | `UtubotCutController` registered after `SponsorBlockController`, gated by `UtubotSettings.isBuiltIn()`; `UtubotInboxNavigationController` registered after it, same gate; `UtubotScreenPlayer` registered in the same built-in branch (after the clock controller) | the director's cut of the video that plays and its double-press kept-part jump. The order is not changed: `VideoPlayerGlue` sends every key-down through the chain before the progress bar's seek handler, the sponsor watcher's `onVideoLoaded` starts the segment refresh the cut's skipper merges with, and the gesture is guarded (the controls overlay and a quick-skip direction keep their press). The navigation controller runs after the cut's, so the cut's jump gesture keeps its press first; it handles the media/channel step keys from a playing Inbox result (u-tubot#270). The screen player tells the screen share (`POST /v1/device/screen`) the player's facts and, on an engine release, clears the playback and stops the heartbeat |
| `common/.../utubot/UtubotInboxNavigationController.java` | new player controller: `onKeyDown` for the media next/previous and channel down/up keys, steps `UtubotManager.stepInboxNavigation` from the remembered position and opens the neighbour tile's primary result through `UtubotInboxOpen.open(context, tile, primaryResult)` | the player's next/previous between the Inbox tiles (u-tubot#270, grouped UTB-3550); it runs after the cut's controller in `PlaybackPresenter`, and `PlaybackActivity.onKeyDown` routes the keys to it |
| `common/.../utubot/UtubotManager.java` | `mInboxTiles`/`mInboxCurrent` plus `rememberInboxOpen`, `stepInboxNavigation`, `clearInboxNavigation` | the position the viewer navigates from, remembered when a cut or caption result opens (`UtubotInboxOpen`) so a next after a next keeps moving |
| `common/.../utubot/UtubotInboxOpen.java` | `open` records the position (a cut or a caption result) when it opens the video; the one-argument `open` posts `UtubotOpenRequests.Kind.INBOX` for a grouped tile's row click to open its side panel, while the three-argument `open` with the tile's primary result bypasses the panel for a navigation landing and carries that result's prompt key on the `SUMMARY` request, and an older flat result tile keeps its direct open | the player navigation knows where to step from (u-tubot#270), and opening an Inbox video lists its results first while a step key plays the landed tile's primary result, including its summary prompt (UTB-3550) |
| `app/models/data/BrowseSection.java`, `tv/ui/modern/browse/ModernBrowseFragment.java`, `tv/ui/browse/BrowseSectionFragmentFactory.java` | `TYPE_LIST` section (dense vertical list); modern skin builds `ModernInboxListView` and passes its section message to `setMessage`, classic skin builds `VideoListFragment`, both sharing `InboxRowPresenter` | the Inbox dense list on both skins, with its explanatory message (UTB-3550) |
| `smarttubetv/.../tv/ui/modern/browse/ModernInboxListView.java`, `tv/ui/browse/video/VideoListFragment.java`, `tv/presenter/InboxRowPresenter.java`, `res/layout/modern_inbox_row.xml`, `res/values/modern_dimens.xml`, `res/drawable/utubot_unread_dot.xml` | shared dense Inbox view: one row per video with a small picture, title, channel, length, when, ready and pending progress; deliberate rows first, summary-only rows under "Also looked at"; long press opens the video menu (Hide video); neither list requests continuation for the backend-only group | the Inbox dense list on modern, hybrid and classic skins, at least seven rows on a TV screen (UTB-3550) |
| `tv/utubot/UtubotSummaryOverlay.java`, `tv/utubot/UtubotPanelController.java`, `common/.../UtubotOpenRequests.java` | the side panel mode listing an Inbox video's results (`openInbox`, `onInboxPick`), the `INBOX` open request carrying the primary result for a `SUMMARY` request, and choosing a result marks it read and opens it as that result kind | opening an Inbox row lists every result of the video and choosing one opens it (UTB-3550) |
| `tv/utubot/UtubotSummaryOverlay.java` | `showInboxHint(boolean hasNeighbour)` sets the hint text and visibility | the Summary view tells the viewer the next/previous keys move between videos (u-tubot#270, grouped UTB-3550) |
| `tv/utubot/UtubotPanelController.java` | `openSummary`/`openAnswer` pass whether the shown result has a neighbour to `showInboxHint`; `stepInbox` opens the landed tile's primary result through the three-argument `UtubotInboxOpen.open` instead of its side panel, and a summary request or summary landing passes its primary result's prompt key to `openSummary` | the hint shows only for an Inbox tile with more than one tile, and a step key plays a cut/caption landed tile or shows its primary summary prompt (UTB-3550) |
| `tv/ui/playback/other/VideoPlayerGlue.java` | `UtubotCutAction`, `UtubotCutSkipAction` and `UtubotCutOnAction` put into the action map; `UtubotCutAction` added to the secondary row (`onCreateSecondaryActions`); `setButtonLabel` changes an action's label; `action_utubot_cut_skip` is in the map but only added to the secondary row on demand (`setCutSkipActive`: adds or removes it and `invalidateUi`s); `action_utubot_cut_on` is added or removed on demand (`setCutOnActive`: same pattern) | the Director's cut picker of the playing video from the player controls, its "Cut: Half · 41:20" label while a cut is on, the skip toggle and the one-press cut on/off button (UTB-1252) |
| `app/models/playback/manager/PlayerUI.java`, `tv/ui/playback/PlaybackFragment.java`, `tv/ui/widgets/embedplayer/EmbedPlayerView.java` | `setButtonLabel(buttonId, label)`, `setCutSkipActive(active)` and `setCutOnActive(active)` added to the player UI (the embed player has no controls and does nothing) | lets the cut controller show the applied cut on the player button, the cut's skip toggle only while a cut is applied, and the one-press cut on/off button while a cut is applied or was last turned off (UTB-1252) |
| `tv/ui/mod/leanback/misc/SeekBar.java` | a segment with `hatched` set is drawn with diagonal lines over its colour; a new segment list replaces the rectangles of the old one (a `null` or another list clears first) | the cut-out ranges of a director's cut are dimmed *and* hatched, not just another grey, and taking a cut off leaves no kept or cut-out rectangles underneath the sponsor colours |
| `app/models/playback/ui/SeekBarSegment.java` | `hatched` flag (additive, default false) | the seek bar gets the cut-out pattern without a second segment type |
| `smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/utubot/UtubotCutAction.java` | new: `Action` with the `action_utubot_cut` id, the u·tubot symbol and the label "Director's cut…"; `isAvailable` is the flavor and backend gate | the player's cut button |
| `smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/utubot/UtubotCutSkipAction.java` | new: `TwoStateAction` on the `action_utubot_cut_skip` id, the u·tubot symbol, `INDEX_ON`/`INDEX_OFF` labelled "Show cut-out parts" / "Skip cut-out parts" (the label is the action taken when clicked); `isAvailable` is the flavor and backend gate | the player's toggle of the applied cut's skipping: on while the cut skips its cut-out parts, off while they are watchable, the cut staying selected either way |
| `smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/utubot/UtubotCutOnAction.java` | new: `TwoStateAction` on the `action_utubot_cut_on` id, the u·tubot symbol, `INDEX_ON`/`INDEX_OFF` labelled "Cut off" / "Cut on" (the label is the action taken when clicked); shown while a cut is applied or was last turned off | the one-press cut on/off button: one press turns the cut off (position kept), pressing again turns the last cut back on (UTB-1252) |
| `common/src/main/res/values/ids.xml` | `action_utubot_cut`, `action_utubot_cut_skip` and `action_utubot_cut_on` ids, and `action_seek_boost` (UTB-716-3) | the player buttons, whose clicks reach `UtubotCutController.onButtonClicked` and `PlayerUIController.onButtonClicked` |
| `app/models/playback/controllers/SponsorBlockController.java` | `onNewVideo` wipes through `UtubotCutSeekBar.wipe` and its own seek-bar segments go through `UtubotCutSeekBar.setSponsor`; `getActiveSegments()` exposes the segments of the video that plays | the cut's bright kept parts and dark hatched cut-outs stay on the seek bar (its reset for a new video keeps a cut of the same video, its own markers are laid next to the cut's), and the cut's jump goes past the sponsor segments that would jump after it: one jump, not two. Without a cut both writes behave exactly as before. Known for the real-device pass (u-tubot#1): chapter markers still write straight to the seek bar, so their order against `onMetadata` can hide the cut's colours on a chaptered video (recorded in the DEVLOG) |
| `app/models/playback/controllers/SponsorBlockController.java` | `skipSegment` returns early while a director's cut is applied to the video that plays (`UtubotCutController.isCutActive`), so the sponsor block is fully off (no skip, no prompt) over the same section and the two do not clash; it comes back the moment the cut is taken off or the video has no active cut | SponsorBlock and a director's cut fight an overlapping sponsor segment (u·tubot#145) |
| `common/.../utubot/UtubotCutController.java` | `isCutActive()` is public: true while a cut is applied to the video that plays; `getPlayingCut()` is the applied cut while its skipping is on (`null` with skipping off); `updateEndingTime()` asks the player to refresh the hourglass after a cut, skip or position change; `mLastCut` remembers the cut that was turned off (cleared on a different video or a new apply); `toggleCut()` turns the cut off (position kept) or turns the last cut back on; `updateCutOnButton()` shows the one-press button while `mCut!=null` or `mLastCut!=null` | the sponsor block reads `isCutActive()` to stay off over the same section (u·tubot#145); the player's hourglass follows the cut that plays (u·tubot#209); the one-press cut on/off button (UTB-1252) |
| `common/.../utubot/UtubotCutController.java` | the "Cut: name" chip (`UtubotCutBadge.attachTopEnd`) shows only while the controls overlay is up and the `cut_indicator` setting is on; `onControlsShown(shown)` refreshes it from its own argument and `refreshCutChip()` re-reads the player's flag for the settings row's write | the cut indicator is part of the controls, not a permanent overlay (UTB-1254) |
| `tv/ui/widgets/time/EndingTimeView.java` | while a cut plays (`UtubotCutController.getPlayingCut`) the hourglass adds the cut's remaining kept time and appends `✂`; otherwise it keeps the full-video end | the player's end time follows the director's cut, and goes back to the full video when the cut is off or the playback is past its last kept part (u·tubot#209) |
| `misc/AppDataSourceManager.java` | Settings entries "AI features" and "Backend", with its own tile icon `R.drawable.settings_utubot` | settings screen; Content filtering keeps `settings_aislist` |
| `common/src/main/res/drawable-nodpi/settings_utubot.png` | new: the symbol, white on transparent, 302x302 with the canvas and padding of `settings_about.png`; `assets/brand/render.py` draws it from `utubot-symbol-mono.svg` | tile of the u·tubot Settings entry |
| `utils/SimpleEditDialog.java` | `showNumber` | numeric pairing code dialog |
| `exoplayer/controller/ExoPlayerController.java` | `followCaptions` in `setVideo` (stopped in `release`), `attachUtubotCaptions` on source change (keeps the source it merged into), `onUtubotCaptionsReady` (opens the source again with a track that came while playing, toast), `selectUtubotCaptions` (after the tracks changed), `isSelected` (an HQ track and a YouTube track in one language are two picks); `setVideo` takes a `UtubotCaptionsOpen` request for the video and keeps it for the playback, so `attachUtubotCaptions` and `onUtubotCaptionsReady` select the HQ track whatever the automatic setting says | HQ caption tracks, live add, auto-select, the Processed tile's open (u-tubot#66, step 4) |
| `exoplayer/controller/ExoPlayerController.java` (film cuts) | `onDecoderInputFormatChanged` hands a film's video frame rate to `UtubotFilmPlay.setStreamFps` (one guarded line) | the backend refuses subtitles timed for another frame rate (issue 295) |
| `common/.../utubot/UtubotFilmCaptions.java` (new) | reads a film's own subtitle track as it plays: a `TextOutput` added to the player, timed from the player position (the fork's `Cue` carries no timing), cues deduped by start, the batch end the next cue's start (or a default), `-->` rewritten to `->`; once enough is read it uploads as WebVTT and requests the cut again; a pending refusal (cut refused before playback) is handed to the reader when it starts | a film's cut is refused when the add-on subtitles do not fit the stream's timing (issue 298): the film's own track is what the cut builds from |
| `common/.../utubot/UtubotModels.java` | `ClientCaptionTrack.FORMAT_VTT = "vtt"` | the client upload's track format the backend reads |
| `common/.../utubot/UtubotMenu.java` (cuts) | `filmCutNeedsCaptions` marks a film when its cut is refused for its subtitles, in `cutsObserve` and the rebuild/adjust error paths | the refusal often comes before playback, so the flag is kept until the track is read (issue 298) |
| `tv/ui/playback/PlaybackFragment.java` (film captions) | `ensureFilmCaptions` adds the film's reader as a second text output per film (from `setVideo` and `showSubtitles`, added once the text component is available, switched when a different film plays) and times it from the player | issue 298 |
| `tv/ui/widgets/embedplayer/EmbedPlayerView.java` | `setUtubotCaptionsEnabled(false)` | the muted previews of the cards take no HQ captions and wait for no job |
| `exoplayer/selector/TrackSelectorUtil.java` | track name lookup | "u·tubot: label" in the subtitle picker |
| `exoplayer/selector/TrackSelectorManager.java` | `findUtubotCaptionTrack` first in `findBestMatch`, `invalidateSubtitles` | an HQ track is picked by its id, not by the language it shares with YouTube's track |
| `exoplayer/selector/TrackSelectorManager.java` (film audio) | `findExactAudioTrack` first in `selectTrack`, `keepProgrammeTracks` in `findBestMatch`, programme and channel order in the track comparator | a picked track is the track played; a saved format never lands on a commentary (`AudioTrackRoles`) |
| `exoplayer/selector/TrackSelectorManager.java` (embedded subtitles) | `needsUniqueCheck` in `isTrackUnique`: a merged source checks the video and audio renditions only, never a `SubtitleTrack` | defence in depth — a file's text track has no codecs and no bitrate, so the duplicate check would drop it; no path sets the flag for a film on main (`ExoPlayerController.isMergedLiveSource`, UTB-1247), so nothing changes on screen (UTB-2222) |
| `exoplayer/versions/selector/RestoreTrackSelector.java` (film audio) | the default audio pick runs with the commentary and description tracks marked unplayable (`AudioTrackRoles.mainOnlySupports`) | ExoPlayer ranks the default flag before the channel count, so a commentary flagged default won |
| `exoplayer/versions/renderer/CustomOverridesRenderersFactory.java` | `buildTextRenderers` keeps the `TextRenderer` it builds; `getTextRenderer()` | the controller sends the subtitle timing map to the renderer (plan run 15, b3) |
| `exoplayer/selector/TrackSelectorUtil.java` (film audio) | audio track names add the file's title and a Commentary or Description chip | the picker tells the tracks apart |
| `exoplayer/controller/ExoPlayerController.java` (film audio) | `handleFilmAudio` in `onTracksChanged`: one `player.audio.track` log event per audio track, and the title's remembered track put back once per source | the next report shows the track list; the pick is kept per title (`UtubotFilmAudioChoice`) |
| `app/models/playback/controllers/HQDialogController.java` (film audio) | `rememberFilmAudio` when a film's audio track is picked | per-title memory |
| `exoplayer-amzn-2.10.6` `MatroskaExtractor`, `Format` | the track name becomes the format label; FlagCommentary, FlagVisualImpaired, FlagTextDescriptions and FlagOriginal become role flags (`Format.copyWithRoleFlags`) | ExoPlayer 2.10 drops both, so a commentary cannot be told from the programme |
| `exoplayer-amzn-2.10.6` `TextRenderer` | a timing map (an offset in µs and a scale) set by a player message (`MSG_SET_TIMING_MAP`, payload `double[]{offsetUs, scale}`): `render` looks the events and the cues up at `(position - offset) / scale`; a change of the map recomputes the next event index and updates the output at once; the identity is the default | a film's subtitle delay or sync applies while the film plays, without a retimed file and without reopening the source (plan run 15, b3) |
| `app/models/playback/controllers/VideoStateController.java` | `restoreSubtitleFormat` leaves the HQ track of the video selected | the saved subtitle choice (usually none) is applied twice per video, the second time after the HQ track was picked (#31) |
| `app/models/playback/controllers/PlayerUIController.java` | `onTrackSelected` refreshes the CC button; a key it consumes calls `UtubotCutController.resetJumpGesture` | the button follows a track the app picked, and OK, Back, a menu or a number key breaks the cut's double press even though it never reaches the cut controller |
| `common/.../utubot/UtubotRealDebridClient.java` | new: `streams(imdbId)` does `GET {addon}/stream/movie/{imdbId}.json` on a Stremio addon (Torrentio/Comet/MediaFusion), keeps entries with a direct http(s) `url` (torrent-only entries are dropped); `{token}` in the addon address is replaced by the Real-Debrid token entered on the TV; errors never quote the address (it may hold a key) | the spike's film list: a title is turned into playable streams, the key stays on the TV |
| `app/models/playback/controllers/ExoPlayerController.java` | `openProgressiveUrl(url)` next to `openUrlList`, builds a single progressive source and plays it | the spike plays one Real-Debrid stream through the same path as `urlList` |
| `exoplayer/ExoMediaSourceFactory.java` | `fromProgressiveUrl(url)` next to `fromUrlList` | the single-source media source for one stream |
| `exoplayer/ExoMediaSourceFactory.java`, `exoplayer/controller/ExoPlayerController.java` | `fromProgressiveUrl(url, SourceWrapper)`; `openProgressiveUrl` hands the wrapper `FilmCache.open(film, upstream, new UtubotFilmLinkRefresh(film, UtubotSettings.instance(mContext)))` | the film disk cache (#349): the stream is read cache first, and a session downloads it ahead; when the link expires mid-download (`UtubotFilmLinkRefresh`, UTB-3354) the session asks the add-on for a fresh link of the same release; null from the cache means the stream is read as before |
| `exoplayer/ExoMediaSourceFactory.java`, `app/models/playback/controllers/VideoLoaderController.java`, `diagnostics/ReportUploader.java` | `fromProgressiveUrl` reads every film stream through its own OkHttp client behind the Real-Debrid proxy when `UtubotRdProxy` has one (`buildRealDebridDataSourceFactory`, which builds `UtubotSettings` first so the process default is never read as "no proxy"); `loadFilm` checks the proxy answers before it opens such a stream and shows "Real-Debrid proxy unreachable" if not, and refuses an address that is one of the add-on's clips of a refused request (`UtubotRdRefusal`, UTB-2763); the episode navigation ends its walk at a refusal of the account; the report's `device.rd_proxy` is `off`, `reachable` or `unreachable`, and the proxy address, its host and any login it carries are redacted (UTB-1228, UTB-2479) | Real-Debrid bans an account used from several IP addresses: all its traffic leaves through the owner's home proxy and never direct |
| `app/models/playback/controllers/VideoLoaderController.java` | `loadFilm` registers `UtubotRdProxy.addRouteChangeListener` while a film plays and reloads that film through `loadFilm` from where the viewer is (`UtubotFilmPlay.atPosition`) when the proxy config changes route; the listener is dropped with the other actions, and a config that reads like the open source's route changes nothing (UTB-2555) | a film that was open when the proxy arrived or changed no longer keeps reading on its old route until it ends: one address on the Real-Debrid account at a time |
| `tv/ui/playback/PlaybackFragment.java`, `tv/ui/playback/mod/surface/SurfacePlaybackFragment.java` | `getControlsBackgroundDrawable()` (null by default) and `setBackgroundDrawable` let the modern player build its controls scrim at run time; `getPlayingVideoFormat()` returns the playing format | the eased scrim and its HDR variant (UTB-1043) |
| `app/models/playback/manager/PlayerUI.java`, `tv/ui/playback/PlaybackFragment.java` | `setCacheStatus(CharSequence)` (default no-op, the embed player ignores it) | the cached share and speed after the subtitle line of a film |
| `app/models/playback/controllers/ErrorFixerController.java` | `onFilmStall` asks `UtubotFilmCacheNotice.onStall` first | the "wait about N min" notice with "Wait and play" instead of "pick a smaller stream" |
| `utubot/UtubotCutController.java` | `apply` and `turnOff` tell `FilmCache.onCut` the kept parts | the downloader fetches the kept parts first, in play order |
| `tv/ui/modern/search/ModernSearchFragment.java`, `tv/ui/search/tags/SearchTagsFragment.java` | `UtubotScreenShare.setQuery` when the search text changes | the screen share (`POST /v1/device/screen`) sends the search query the owner types or hears |
| `app/presenters/PlaybackPresenter.java` | `UtubotFilmCacheController` registered; the cache opens at start on a worker thread | the once-a-second tick of the cache session |
| `common/.../utubot/UtubotFilmsDeveloperPresenter.java`, `UtubotSettings.java`, `UpdatesSettingsPresenter.java`, `smarttubetv/src/stutubot/.../films/FilmDetailsActivity.java` | new: Settings, Updates, switch "Films developer entry" (off by default, built-in flavor only; its address, token and IMDb id live in the private `UtubotSettings` prefs, never logged) shows "Films (developer)": address, token, IMDb id, "List streams" which opens the details screen of that IMDb id (stutubot flavor, not exported, closes itself when the switch is off) | the hidden developer entry of the spike; the codec checklist is `docs/films-codec-checklist.md` |
| `smarttubetv/src/stutubot/.../films/FilmDetailsActivity.java`, `common/.../utubot/UtubotFilmsCatalog.java`, `common/.../utubot/UtubotFilmsProgress.java` | episode details on the series screens (UTB-1255, UTB-3562): the series header beside the poster leads with the selected episode — the series name as a small line, "S6 E18 · <episode name>" as the title, "air date | runtime", the description up to 8 lines (or "No description for this episode in the catalogue."), the https still, then Play, Cuts and the state chips; the separate "Episode details" block is gone. A "Series" block under the streams carries the year/runtime/scores line, score chips, series plot and the new "Cast: …" (first 8), "Genres: …" and "Director: …" lines when known; a "Series info" button after Cuts focuses it. `UtubotFilmsCatalog.Item` gains `genres`, `cast`, `director` and `writer` through a second constructor, read from `meta` as lists of names (strings or objects with `name`; `genres` or `genre`); `Episode` still carries `synopsis`, `imdbId`, `runtimeMin` and `still` from `meta.videos[]`; the episode list prefs stay `[season,number,title,releasedMs]`; films keep their page; no upstream file touched | the owner's "episode details for series" and "the screen should be about the episode" asks; contract `ai/CONTRACT.md` "Episode details on the TV" |
| `smarttubetv/src/stutubot/.../films/FilmDetailsActivity.java`, `common/.../utubot/UtubotClient.java` | episode score and guest stars on the series page (UTB-3566): the header asks `GET /v1/films/episodes/{title_id}/{season}/{episode}` through `UtubotClient.filmEpisodeDetails` off the main thread, shows the score with its source under the title line and `Guest stars: name (role), ...` (first 6) under the description, fills an empty catalogue description with the server synopsis; the text views update in place so the focus and Play and Cuts stay as they are, and a missing value or failed server shows nothing; no upstream file touched | the owner's "as rich as possible" episode ask and the server episode details of UTB-3565; contract `ai/CONTRACT.md` "Episode details on the TV" |
| `tv/presenter/VideoCardPresenter.java` | mark with own colour, `addMark` overload, the two card tags (`utubot_card_video` for the Summary panel, `utubot_screen_video` for the screen share) | mark rendering, panel reads the focused card, the screen share reads every card on screen |
| `app/presenters/BrowsePresenter.java`, `app/presenters/settings/UpdatesSettingsPresenter.java`, `utubot/UtubotFilmsLibrarySync.java` | the Films library states (#351): the Films rows come from `UtubotFilmsBrowse.libraryRows(.., UtubotFilmStates, ..)` (Want to watch, Watched, Liked), catalog rows drop disliked titles (`UtubotFilmStates.hides`), the long press menu carries the state toggles, the films sync round also runs `UtubotFilmStatesSync`, and the Films developer settings get a "Show disliked titles" switch | the server keeps the library states and the TV follows it |
| `app/presenters/BrowsePresenter.java` (Continue watching row) | `showFilmsRows` and `filmsTitleIds` hand this TV's copy of the server's Continue watching list (`UtubotFilmsContinue.load(appContext)`, fetched after each watch progress round) to `UtubotFilmsBrowse.libraryRows(.., server)`, so while the copy is fresh (`UtubotFilmsContinue.FRESH_MS`, six hours) the row draws its cards — films and series, each on the episode the card names, worded by `UtubotFilmsContinue.rows` — and Stremio's own resume rows are left out; a TV with no copy or a copy older than the span keeps the local rule and Stremio's resume rows, and a title with a change queued on this TV is drawn from the local rule. While the copy is fresh, the row uses the server answer's authoritative watched ids (`UtubotFilmsContinue.Parsed.watchedIds`) for its queued local titles instead of merging this TV's watched-state store, and the offline fallback reads the local progress watched marks and now also `UtubotFilmStates.watchedIds()`; `showFilmsRows` keeps a signature of the Continue watching cards it drew (title id, season, episode, the line under the poster); `onViewResumed`, when Films is the section shown, builds the library rows off the main thread and draws them again with `showFilmsRows` only when that signature differs, then runs `UtubotFilmsLibrarySync.outcomeInApp(.., OPEN_MIN_AGE_MS)` and draws again only when the store changed, without reloading the catalogue rows or the scores and without disposing the actions; `loadContinueEpisodes` skips the per-TV catalogue episode fetch while a fresh server Continue copy is available (the answer fills the episode cache; the fetch stays the offline fallback) | a series watched on another TV or in Stremio was missing from Continue watching on this TV: the server derives the list from every TV's progress and the TV drew only its own (UTB-1661, UTB-793-2, contract `ai/CONTRACT.md` "Continue watching on the server"); the row kept its old episode and "min left" after a play until the section was reopened (UTB-3563) |
| `tv/ui/modern/widgets/ModernVideoCard.java` | the two card tags (`utubot_card_video` for the Summary panel, `utubot_screen_video` for the screen share) | panel reads the focused card, the screen share reads every card on screen |
| `smarttubetv/src/main/res/layout/modern_video_card.xml` | `modern_card_utubot_summary` in the thumb frame, top-end, gone by default, own focus background and the `settings_utubot` symbol, clickable but not focusable | the card's visible touch entry to the Summary view on a tablet |
| `tv/ui/modern/widgets/ModernVideoCard.java` | `setupUtubotSummaryControl(Video)`: show the card's touch entry only while the screen is touch (`Helpers.isTouchSupported`), hide it otherwise; called at the end of `bind` | the entry is visible on a tablet, hidden on a D-pad screen |
| `tv/presenter/VideoCardPresenter.java` | `setupUtubotSummaryControl(ComplexImageCardView, Video, Context)`: show the classic card's touch entry only on a touch screen, programmatic, removed on unbind | the entry is visible on a tablet, hidden on a D-pad screen |
| `tv/presenter/VideoCardPresenter.java`, `tv/presenter/CardImageState.java` (new), `tv/ui/modern/widgets/ModernCardPresenter.java` | what a card view is bound to and the picture it shows, keyed by the card's own id and not by the recycled view: a view bound to another title cancels the load, drops the old picture (a card bound again in place keeps the one it shows) and is held till the new one is in; a Glide callback of a card the view is bound to no more is dropped and reported handled; the Summary control is removed before it is recreated | a recycled card kept the previous film's poster and the Summary control of the video it replaced (UTB-1261, UTB-1249) |
| `tv/presenter/VideoCardPresenter.java`, `tv/ui/modern/widgets/ModernVideoCard.java`, `tv/ui/modern/widgets/CardMetadata.java`, `tv/ui/modern/browse/ModernRowsView.java`, `app/presenters/BrowsePresenter.java` | a film poster (`Video.filmCard`): 54% of the card width, title on two lines, subtitle on its own line, focus ring instead of the white card, no `utubot_card_video` tag (no Glance or Summary), the long press opens `UtubotFilmMenu` | the Films section on the real TV (#340) |
| `app/presenters/SearchPresenter.java`, `app/presenters/BrowsePresenter.java`, `tv/ui/search/tags/SearchTagsFragment.java`, `tv/ui/modern/search/ModernSearchFragment.java`, `tv/ui/search/SearchShown.java` | one search screen for the whole app (#367): a search or mic press in Films opens the same search screen in films mode (`SearchPresenter.startFilmsSearch`), whose rows are the one search of #392 (see the next row); the films window `FilmsHomeActivity` is gone. A mic press records only once the search screen is resumed and has the window focus (`onViewShown`, called by both skins' fragments through `SearchShown`), never in the screen the press came from | the first voice search from Films failed: the recording started in a second activity and was cut off by the switch of screens |
| `app/presenters/SearchPresenter.java`, `app/views/SearchView.java`, `app/models/data/Video.java` (`setDurationMs`), `tv/ui/modern/search/ModernSearchFragment.java`, `res/layout/modern_search.xml` | the one search (#392): one query fans out at once to the Stremio add-ons (`GET /v1/films/search`, rows Series and Films) and to YouTube (`UtubotYouTubeSearch`: the media service's search, sorted into Videos, Short videos, Shorts, Playlists and Channels); each row fills when its own source answers and a failing source shows its error in its rows only (OK on it tries again). The rules (row order by where the search opened, chips, positions) are `UtubotGlobalSearch`; a chip row (All, Films, Series, YouTube, Shorts, Playlists, Channels) narrows the rows without a new request and pages YouTube's next page; All shows ten cards and a "More" card that opens the chip. The "Search YouTube instead" card is gone. The classic search screen shows the same rows without the chip row (`SearchView.showChips` is empty there). `UtubotSettings.getSearchFixtureUrl` (`search_fixture_url`, device-only, developer entry only) points YouTube's side at a stand-in for emulator checks | one search screen for films, series and YouTube with the category chips the owner asked for; the media service's search is unchanged |
| `tv/ui/common/LeanbackActivity.java`, `tv/ui/dialogs/AppDialogActivity.java`, `tv/presenter/base/LongClickPresenter.java`, `tv/utubot/UtubotPanelController.java` (`isSummaryViewOpen`) | `openContextMenuOfFocus`: the always-on keys (LIST, MENU, TV menu, INFO) and the toggled or learned keys (`ContextKeys`, Settings → u·tubot → Remote) call `performLongClick()` on the focused view once per press, outside the player, never in a text field, never while the Summary view is open, gated by `UtubotSettings.isBuiltIn()`; the card's own key listener (`LongClickPresenter`) uses the same `ContextKeys.resolve`; `UtubotRemoteTester.onKeyEvent` first in `dispatchKeyEvent` (both activities) feeds the remote key tester while it is open (UP, DOWN and OK go on to its dialog; LEFT and RIGHT are used by it, because the dialog closes on them; its keys are set in place by `AppDialogPresenter.updateLongText`, the dialog is never rebuilt per key, so "Use this key for the menu" stays reachable) | the card menu of a long OK for remotes that never send a long press; the key tester shows which keys reach the app |
| `common/app/views/AppDialogView.java`, `common/app/presenters/AppDialogPresenter.java`, `tv/ui/dialogs/AppDialogFragment.java`, `tv/ui/dialogs/AppPreferenceManager.java`, `tv/ui/modern/dialogs/ModernDialogPageView.java` | `updateLongText(OptionItem, CharSequence)`: the text of a long text row of the dialog shown is set in place - the classic skin sets the row's summary and its dialog message and rebinds the row (`AppPreferenceManager`, through the fragment on top), the modern skin remembers the text per item and rebinds its rows - the list is never rebuilt (no `show`, no back stack entry), so its focus stays; with no view on the presenter, or an item that is no long text row of the list shown, nothing happens | the remote key tester (UTB-685-5) shows the keys as they come and keeps its "Use this key for the menu" button reachable |
| `app/presenters/SearchPresenter.java` | the YouTube side of the one search that answers with no card at all ends in one "No results" note (`UtubotGlobalSearch.State.NOTHING`, the card type `UtubotFilmsBrowse.TYPE_SEARCH_NOTHING`) in the first YouTube row the chip keeps - its subtitle names the account when one is signed in (`utubot_search_no_results_signed_in`), else says YouTube returned nothing - and one `search.empty` line of the player log records whether an account was signed in (UTB-1250) | an account whose search YouTube refuses (a supervised or restricted one) answered with nothing, and the screen was left blank with no message and nothing in the app's log |
| `prefs/MainUIData.java` | the skin (which search screen an account opens) defaults to the one of new users for an account that never picked one: no settings at all, or settings saved before the skin slot existed (`SKIN_SLOT`; a skin picked in Settings is kept, saved at once so an update keeps it) (UTB-1323) | a second YouTube account opened the classic search screen, the one without the category chips, while the first account opened the modern one |
| `tv/ui/common/LeanbackActivity.java`, `tv/ui/browse/BrowseActivity.java`, `tv/ui/modern/browse/ModernBrowseActivity.java`, `common/misc/GlobalKeyTranslator.java`, `tv/launchers/SearchLauncherActivity.java` | `UtubotPanelController` (key dispatch, resume, pause); every way into search (`onSearchRequested`, the `@` and channel keys, a typed letter, the launcher) goes through `BrowsePresenter.startSearchFrom` / `SearchPresenter.startFromEntry` (`UtubotSearchRoute.Entry`), so the Films section's search is films mode wherever the focus is (#376) | passive Summary panel and the Summary view (not in the player activity); the remote's search key searched YouTube from Films |
| `common/app/views/BrowseView.java` | `hidesUnusedSections()`, default false: the hide-unused sidebar (UTB-859) runs only for a view that returns true (the modern rail) | the modern skin only |
| `app/presenters/BrowsePresenter.java` | the hide-unused sidebar (UTB-859; no flavor gate of its own; the modern skin only, through `BrowseView.hidesUnusedSections`; on by default at 14 days when the setting is on): `rebuildSections` hides the enabled sections not used for the setting's days (`findHiddenSectionIds`, `UtubotSidebarUsageStore`) and adds More or Less last; `findSectionIndex` counts the rail as shown; `onSectionFocused` shows the section and ignores More and Less; `onSidebarSectionEntered` (UTB-1035) counts a use on entry from the rail or OK, never on a rail focus; `toggleSidebarExpansion` (OK) and `collapseSidebar` (Back, leaving the rail); `selectSection` shows a hidden section opened from elsewhere; `rebuildSections(false)` adds the replacement More or Less before it removes the stale one | the rail hides unused sections behind More (UTB-859) |
| `tv/ui/modern/widgets/ModernNavRail.java` | `onFocusMoved` reports the leave with `Listener.onFocusLeft` (ignored while the rail rebuilds) and never reports More or Less as a focused section; `setModel` restores the focus on More or Less after a rebuild | the focus rules of the hide-unused sidebar (UTB-859) |
| `tv/ui/modern/browse/ModernBrowseFragment.java` | `hidesUnusedSections()` returns true (the presenter hides sections only for this view); `onFocusLeft` calls `BrowsePresenter.collapseSidebar`; `routeKey` (DPAD right from the rail) and `onSectionClicked` (OK) count a use through `onSidebarSectionEntered` (UTB-1035); `onSectionClicked` toggles More and Less on OK (`toggleSidebarExpansion`); `onBackPressed` collapses first | the hide-unused sidebar (UTB-859), modern skin only |
| `app/presenters/settings/MainUISettingsPresenter.java`, `prefs/MainUIData.java`, `prefs/SyncedSettings.java` | the setting `ui.sidebarHideAfterDays` (Off, 7, 14, 30, 60; 14 by default), its settings row, its reset action (`UtubotSidebarUsageStore.reset`) and its synced key | the hide-unused sidebar (UTB-859) |
| `app/presenters/BrowsePresenter.java`, `app/presenters/SearchPresenter.java` | the scores of a title (UTB-1256): the Films rows and the films search build their posters with the scores this TV knows (`UtubotFilmRatings.load`, on the card's `badge`, so both skins draw it) and ask the server for the rest off the main thread (`BrowsePresenter.loadFilmsRatings`, `SearchPresenter.loadFilmsScores`); the scores that changed go on the rows already drawn (`BrowsePresenter.restampFilmsScores`, an `ACTION_SYNC` per row on screen, and `UtubotFilmsCatalogRows.restamp` for the kept catalog rows), so a row drawn before the scores arrived carries them and the page of an add-on row a viewer scrolled to stays where it is | the owner asked for the IMDb and Rotten Tomatoes scores on every film and series |
| `prefs/PlayerData.java` | the temporary x10 seek jump (UTB-716-1): the constants `SEEK_BOOST_FACTOR` and `SEEK_BOOST_IDLE_MS`, the static rules `effectiveSeekJumpMs` and `isSeekBoostActive`, the transient `mSeekBoostEnabled`/`mSeekBoostTouchedMs` (never persisted, so a new launch starts with the boost off) and the instance methods `boostedJumpMs`, `isSeekBoostEnabled`, `setSeekBoostEnabled` and `clearSeekBoost` | the rule the fast seek builds on; the green key, the jumps and the player button call it (UTB-716-2, UTB-716-3) |
| `common/misc/PlayerKeyTranslator.java`, `app/models/playback/controllers/PlayerUIController.java` | the green key (`SEEK_BOOST_KEY`, `KEYCODE_PROG_GREEN`) in the player's key chain (`handleSeekBoostKey`, before `handleLeftRightSkip`): it flips `PlayerData.setSeekBoostEnabled` and shows one message (`seek_boost_on_msg` "Fast seek x10 on", `seek_boost_off_msg` "Fast seek off", no seconds, since the two callers have different bases); the key with no player is not used; cleared in `onNewVideo` when the video changes and in `onViewDestroyed`; the same toggle behind the "Fast seek x10" button (`onButtonClicked` on `R.id.action_seek_boost`, whose state is the one before the click) and `applySeekBoostButtonState`, which sets the button when the controls are shown, the view resumes, the metadata arrives and the button states reset (UTB-716-3); the bit `PLAYER_BUTTON_SEEK_BOOST` (1 << 29, on by default for a fresh install) in `prefs/PlayerTweaksData.java` and its row in `app/presenters/settings/PlayerSettingsPresenter.java` | the owner's "a player toggle that temporarily multiplies the jump by 10", by remote key (UTB-716-2) and by the button in the player controls (UTB-716-3); outside the player the key is a separate path (the card-menu dispatch never runs in the player activity, UTB-685-3) |
| `tv/ui/playback/other/VideoPlayerGlue.java`, `tv/ui/mod/leanback/playerglue/tweaks/PlaybackTransportRowPresenter.java` | the rewind and forward jumps (`rewind`, `fastForward`, base the fixed `TEN_SECONDS`) and the first step of a D-pad progress seek (`calculateSeekIncrement`, base the "Seek interval" setting) ask `PlayerData.boostedJumpMs(base)`; a press with the boost on refreshes its idle limit; the new `tv/ui/playback/actions/SeekBoostAction.java` (a `TwoStateAction` on the seek interval icon) is put and shown with the button bit (UTB-716-3) | every jump of the player is ten times as far while the fast seek is on, and exactly as before while it is off, for any Seek interval (UTB-716-2), and the button shows and sets the same toggle (UTB-716-3) |
| `exoplayer/other/SubtitleManager.java` (subtitle case) | the field `UtubotFilmSubtitleText.Reader mCase` and the package-private `toShow(cues)` (the reader of the track now selected, then `forceCenterAlignment` as before); `onCues` shows `toShow(cues)` | an all-caps track reads in sentence case on the screen, at the same time and place, and every other track is untouched (UTB-1109-4, contract `ai/CONTRACT.md` "Subtitles in capitals") |
| `app/models/playback/controllers/PlayerUIController.java` (subtitle case) | `UtubotFilmSubtitleText.selectTrack(UtubotSettings.instance(getContext()).isSubtitleCaseEnabled(), track.getLanguage())` in the `TYPE_SUBTITLE` branch of `onTrackSelected`, inside `UtubotSettings.isBuiltIn()` | the case reader learns which track (language) the player selected, so the film picker's and the app's own picks are both converted; the other flavors keep their behaviour (UTB-1109-4) |
| `exoplayer/controller/ExoPlayerController.java` (film buffer) | the package-private `filmBitsPerS` (a film's size in bytes times 8 over its running seconds — the 2 h default until the length is learned; 0 for any other video, no size, or no whole second); `FilmBufferPlan.setFilmBitsPerS` and `FilmBufferPlan.setLevel(UtubotSettings.instance(mContext).getFilmBuffer())` in `openMediaSource` (the one funnel every open goes through, so a subtitle switch keeps the plan and reads the Film buffer setting); the clear in `release` | the film reads ahead by its bitrate and starts when the buffer plan says so (UTB-1120-3); Auto targets 30 s…10 min with 20 s/15 s start thresholds, High 40/90 s, Highest 60/180 s, the byte cap bounding the start threshold and the 10-minute maximum bounding the target (UTB-1335-1); the viewer's "Video buffer" setting then applies to the other videos only |

## Behaviour

- Settings, two sections. "Backend" (`UtubotBackendSettingsPresenter`), in this order: Import setup, Pair with code (6 digits, `POST /v1/pair`, token stored,
  connection tested, then "Paired as <user>"), Test connection, u·tubot web admin, Advanced (backend URL and token by hand; a typed backend
  also sets `<backend>/app/update.json` when no update URL is stored). "AI features" (`UtubotSettingsPresenter.buildCategories`), in this order: assess switch,
  mark only, answer in menu, Summary panel, Summary delay, Reading pace (the self-scroll of the long answer and Summary text, 30, 45 or 60 px/s),
  auto-select HQ captions, apply ready cuts automatically, Cut indicator (the "Cut: name" chip over the video shows only with the
  controls; the switch hides it completely, on by default), Cut jump, Prompts (list, choose default, Import from URL, Refresh all), Caption storage
   (size, videos and tracks; a warning past 200 MiB; delete older than 30, 90 or 365 days, or all, after a confirmation), Remote (the
   keys that open the menu of the focused card outside the player: yellow and green by default, LIST, Menu, TV menu and INFO always, and
   the keys learned from the remote, and the key tester, which shows the keys as they come and learns one; in the player yellow opens the menu of the focused card in the suggestion row). "Films"
   (`UtubotFilmsSettingsPresenter.buildCategories`, built-in flavor only), in this order: show disliked titles, clock on films (the corner
   clock and the remaining-time line over a film; a YouTube video keeps its own clock), few-streams fallback (1, 2, 3, 5 or 10 cached
   streams), stream add-on note (opens the developer entry), Stremio sync status. Browse refresh is in System,
  General; update check interval and development mode are in Updates.
- Web admin on the TV (issue #203). In the "Backend" section the built-in flavor's "u·tubot web admin" (`UtubotWebAdmin`, only when
  `isBuiltIn()`): it asks the backend for a short-lived, single-use sign-in link (`POST /v1/web-login`, `UtubotClient.webLogin`, bearer
  token, rate-limited per IP), then opens it with an `ACTION_VIEW` intent (`https://<backend>/web-login/<token>`). The token is created for
  the device the backend knows (`client_of(request)`) and is single-use and ~60 s old; the backend redeems it, turns it into a session
  (`agent=device` — the TV is logged in) and redirects to `/#/home`. If no browser can handle the scheme, the entry falls back to a QR sheet
  (`UtubotCutQrView`) of the same link so a phone can open it. The entry is offered only while paired and connected (otherwise a "pair first"
  toast), and the link is requested once per open, so a re-open gets a fresh token.
- Import setup (`UtubotSetup`, `UtubotSetupFlow`): the user types a bare host or a URL, the app fetches `/setup.json`
  (`ai/CONTRACT.md`), stores backend URL, update URL and switch defaults, then opens the pairing dialog.
- Every launch without a backend offers Import setup (Not now / Don't ask again); pairing follows. With a backend but no
  token the pairing dialog is offered the same way. Import errors are mapped to a reason (`UtubotSetupFlow.describeError`);
  every step is logged with tag `Utubot`. `SimpleEditDialog` submits on OK and on the keyboard's Go/Done/Next/Send/Search
  action; Back with the keyboard up only hides it.
- Assess failures, timeouts and pending verdicts leave cards unfiltered. Marks use their own colour (`UtubotPolicy.MARK_COLOR`).
- A ready verdict or summary survives a restart of the app: `UtubotDiskCache` (`files/utubot_cache`) keeps only ready ones, scoped by the
  backend address, token and the backend's version (`GET /v1/health`), for 3 days, at most 2000 verdicts and 300 summaries; another
  backend, user or version starts empty and removes the old scope. Failures, pending jobs and transcript states are never stored. The
  user's Retry calls `POST /v1/videos/{id}/retry` first (the wait of a `delayed` answer does not), then asks again, even when that call
  fails; a prompt import, refresh or default change clears the stored summaries of every scope, even one not opened yet, and a
  request already in flight then is shown but not stored again.
- Summary panel (`UtubotPanelController`, `UtubotPanelView`, `PanelCoordinator`): a passive preview. One view added to the activity's
  content (no dialog, no window, no dimming); it never takes the focus and never handles a D-pad key. It is the bottom of the right
  strip (35% of the width), below the screen's top bar (`modern_browse_top_bar`, the classic title group), and nothing of the
  screen is detached, hidden or moved. A global focus listener finds the card (`R.id.utubot_card_video` tag set by
  `VideoCardPresenter` and `ModernVideoCard`); `PanelCoordinator` decides: focus on a card shows the title and "Waiting…" at once, the
  request starts after the card kept the focus for the delay of the settings (1, 1.8, 3 or 5 s) and any focus change or D-pad key
  starts the pause again (`FocusDebouncer`); focus on anything else, a card that is detached, the activity pausing (the player
  opens), the mode turned off or the Summary view opening hides the panel and drops its request (`RequestGeneration` ignores the
  late answers). The first Back with the panel up hides it and leaves the focus on the card (`UtubotKeys`); the next one is the app's.
  Header: the label of the panel prompt, the hint "Long-press OK or press Info for summary options" and the working indicator.
- The panel requests `prompt=panel`; on 400 or 404 (an older backend) it uses the first prompt of `GET /v1/prompts` and remembers it.
  The header label is the label of `panel_default`. The text is about three lines; a first line that starts with "→ " is bold.
- Summary view (`UtubotSummaryOverlay`): opened with the Info key on a card while the panel mode is on, or "u·tubot summary" in the
  video menu (`UtubotUiHost`: the menu closes its dialog, the screen underneath takes the request). A focused card over the
  screen, in the same window: prompts on the left (Up and Down reload after 400 ms, OK keeps the prompt for the session), the text
  on the right (Right enters, Up and Down page, Left goes back), the title, the source line, the indicator and Retry (or
  "Transcribe in background") on top. It uses the `default` prompt (or the kept one). Back closes it; the focus returns to the card.
   Menu keeps the video menu (Electric Eel's `KeyHelpers.isMenuKey`), so Info is the key.
   The long answer and Summary text (and the research results of the answer) crawl slowly and smoothly by themselves at the reading
   pace of the options page (30, 45 or 60 px/s, default 45) when they are taller than the view, and stop at the bottom: a page takes
   a few seconds to read. Any D-pad or keyboard key pauses it, and it resumes on its own a few seconds after the key; Up and Down still
   scroll one page at a time, and waiting long enough shows the whole text. The view turns it on when the state is Ready and off while
   it is opening or waiting (`UtubotSummaryOverlay`), which is the one view that renders both the Summary and the AI answer (`isAnswer`),
    so the answer scrolls the same way. A long press of the Back key closes the view and cancels the scroll (`UtubotPageScrollView`,
    `UtubotAutoScroll`).
- The cards' Summary entry on a touch screen (tablet): a tablet has no Info key, no Menu key and no D-pad, so the Summary view and the
  menu need a visible entry. Each card shows a small u·tubot symbol at the top-end of its thumb (`modern_card_utubot_summary`, the classic
  card gets the same control programmatic), visible only while the screen is touch (`Helpers.isTouchSupported`), hidden on a D-pad screen;
  it is clickable but not focusable, so it does not steal the D-pad. A tap on it opens the Summary view with `UtubotUiHost.request(UtubotOpenRequests.Kind.SUMMARY, video)` — the same call the Info key and the menu's "u·tubot summary" item make — the prompts on the left, the text
  on the right, Back closing it with the focus back on the card. The long press of a card still opens the u·tubot menu (`LongClickPresenter`), so the cut picker and the AI answer stay reachable by touch. `UtubotPanelControllerTest`.
- Transcript states (`UtubotPanelModel`, "Transcript status" of `ai/CONTRACT.md`): the words are the server's, the app's own strings are
  the fallback for an answer that has none (`UtubotStateText`, one place for the panel, the Summary view and the AI answer).
  - `needs_transcript`: the panel and the view show the server's `message` (the plain "No captions..." question, or "Captions are
    temporarily unavailable from YouTube; transcribe the audio instead (~N s)?" while YouTube limits the caption API); only without
    one the local "No captions — press Info to transcribe" / "This video has no captions..." is shown. The view offers
    `POST /v1/videos/{id}/transcribe` with the `estimate_s` in minutes on the button, then follows `GET /v1/videos/{id}/transcript`.
  - `pending` + `transcribing` (a job the server's auto policy started, or the user's): "Transcribing… N% (~M min)" (progress when known,
    `estimate_s` in whole minutes when given), nothing to press. It is followed every 4 s in the view and the answer and every 20 s in
    the panel (no faster than a pending summary's long poll) until the transcript is `ok`, then the summary or answer is asked for again.
  - `pending` + `delayed`: the server's `error` text and a "Retrying in 42 s" / "Retrying in 2:05" countdown from `retry_after_s`
    (1 s to 10 min), ticked once a second by `UtubotCountdown` while the card or view is shown; at zero the request is repeated.
  - `failed`: `error`; `reason` set means asking again changes nothing, otherwise Retry (and the transcribe action with `can_transcribe`).
  The manager keeps ready summaries only; these states are never cached. The AI answer (`UtubotAnswerModel`) waits like the view:
  it counts a delay down and follows a running transcription (its transcribe button still opens the Summary view of the video and
  starts there). Older backends simply never send any of this.
- Video metadata: every `insight`, `summary` and `transcribe` request carries `title`, `channel` and `duration_s` from the `Video`
  (`UtubotMeta`, `UtubotClient.addMeta`); the server's automatic transcription only starts for a video of known length. The length is the
  card's duration, else its media item's (a copy of a card keeps the item, not the field), else the clock in its badge.
- Working indicator: `UtubotWorkingIndicator` (three pulsing dots, redrawn about 12 times a second, only while active, attached and shown), in the panel, the
  view and the answer, and `UtubotBadgeController` (badge at the top right of every screen but the player, shown after 300 ms of work,
  kept for 700 ms) fed by `UtubotBusyTracker`, which counts every `UtubotClient` call in flight.
- Auto-update (`UtubotUpdates`, `UtubotUpdateSchedule`): 20 s after the app starts (the splash screen and the first screen that
  resumes both start it, so a TV opened as the home screen, which has no splash, checks too), then every interval of Settings, u·tubot, "Update check interval" (default 5 min; development mode, on by default, opens the dialog with Install selected when no video plays) (a check that can't happen now, e.g.
  the player is open, is tried again after 5 minutes), through `AppUpdatePresenter` (the checker of `SharedModules`, `appupdatechecker2`: version
  check, APK of the device's ABI, update dialog, installer). The scheduled check (`startAutomatic`) asks the channel on every run, whatever
  the shared checker's 60 second "recently checked" window says, and only while "Notify about updates" is on. On by default; Settings, Updates,
  "Notify about updates" is its switch. An automatic notification dismissed with Back or "Not now" stores that version name and
  code (`UtubotSettings.setDismissedUpdate`) and isn't offered again; a higher code, even under the same name, is.
  An update found while the player is open (or the app is in the background) is not dropped: `AppUpdatePresenter` tells
  `UtubotUpdates.onUpdateDeferred()`, the schedule checks again after 5 minutes, and `UtubotAppHooks` calls
  `UtubotUpdates.onScreenAvailable()` when a screen other than the player resumes, which brings that check forward to 5 seconds
  later. The dialog never opens during playback (`AppUpdatePresenter.canShowUpdateDialog`).
  `UtubotUpdateChecker` (a subclass of the shared `AppUpdateChecker`) decides whether the channel is newer by its `versionCode`
  (the backend publishes one per release; a version name can be shared while the code grew), falling back to the shared checker's
  version-name comparison when a manifest has no code, and filters the APK addresses of `update.json` before the shared
  downloader sees them: https, or http for a private host (`UtubotSetup.isPrivateHost`), judged as OkHttp reads the address; the
  shared checker only asks `URLUtil.isValidUrl`. With none left the check fails ("The update file offers no https download").
  A cached download whose version name matches but whose code does not is discarded, so the shared checker fetches the offered
  build instead of reusing the old file.
  Redirects are the downloader's own; the installer checks the package name and the signing key of whatever it gets.
  `UtubotSettings.getUpdateUrl()` returns the stored `update_url`, or `<backend>/app/update.json` when none was ever stored (a
  backend typed on 0.2.0); a setup that stored an empty address keeps none.
- HQ captions: fetched with the `Authorization` header (never `?token=`); the header is only sent to the backend: same scheme, host
  and port, path under the backend's (`UtubotClient.authorizationFor`).
- HQ captions, from start to storage (#31). `ExoPlayerController.setVideo` hands the video to `UtubotManager.followCaptions`
  (`UtubotCaptionsFollower`): one `GET /captions` at the start, then every 10 s while the answer is `queued` or `running` (at most 2 h,
  5 errors in a row). A ready answer is downloaded (`UtubotClient.captionFile`, header scoped to the backend) into
  `UtubotCaptionStore` (`files/utubot_captions/<video id>/<lang>.vtt`), then kept in memory and given to the player. The store is
  permanent: only WebVTT of at most 4 MiB, a track never replaced, and a track removed only when the user asks for it in Settings,
  u·tubot, Caption storage; not cleared by a change of backend or token (the memory caches are). That entry shows the size, videos and
  tracks, warns past 200 MiB, and deletes tracks older than 30, 90 or 365 days or all after a confirmation; it removes their labels and
  a video folder left without a track (`UtubotCaptionStore.usage`, `deleteOlderThan`, `deleteAll`). `UtubotCaptions.attach` merges the
  stored tracks (no backend needed) and, until a track is stored, the answer in memory (played from the backend). A video whose
  captions are stored makes no request.
  At the start the track is selected when "auto-select HQ captions" is on (default). Captions that come after the source was opened
  (a job finished while playing, or a late answer) open the source again with the track at the same position; the user-requested
  ones are selected whatever the setting says and announced ("u·tubot captions ready"). `VideoStateController.restoreSubtitleFormat`
  does not replace an HQ track of the playing video with the saved choice; the user's own pick in the subtitle menu always wins.
  Not for the merged live sources (`openMerged`).
- Processed section (u-tubot#66, step 4). A tile of the section opens through `UtubotProcessedOpen.open`: its card is recognized by
  the section of its group (`isProcessed`), the open requests the video's HQ captions (`UtubotCaptionsOpen.request`) and starts the
  normal playback path (`PlaybackPresenter.openVideo`). The player takes the request in `setVideo` and keeps it for that playback, so
  its stored or newly arrived HQ track is selected even with "auto-select HQ captions" off (`UtubotCaptions.shouldSelect` with the
  requested flag); the request expires if no player takes it, so it never carries to another open of the video. A ready cut is not
  carried by the tile: the open is the same playback path as #64, where `UtubotCutController` follows the video and applies the cut
  the viewer chose for it (or the preset used last when it has a ready cut here); with no such cut it offers every ready cut through
  its one-press Apply and applies none, also with "apply ready cuts automatically" on. A tile with no cut starts plainly.
- What the app keeps of the backend (`UtubotManager`: verdicts, summaries, captions, the prompt list, the session prompt) is dropped when
  `UtubotSettings.setUrl` or `setToken` changes a value (applySetup, Advanced, pairing all go through them), and the prompt list
  also when a prompt is made default, imported or refreshed. A request in flight during a switch is not stored
  (`UtubotManager.isCurrent`). Clearing the backend in Advanced also removes the stored update address.
- Director's cuts (checkpoint 2). The video menu gains "Director's cut…" (`UtubotMenu`): the picker lists the cut presets with their
  state for the video (`GET /v1/videos/{id}/cuts` — ready "12:40 of 18:05", building, waiting, needs transcript, failed, none), a ready
  row applies its cut (again = takes it off; in a picker opened from a list it starts the video through `PlaybackPresenter.openVideo`
  with the cut carried to the player, `UtubotCutController.applyOnOpen`), a `none` row asks for the build (`POST {preset}`, then the request is followed), and the
  last row "Describe on phone…" creates a waiting request (`POST {await_prompt:true}`) and shows `UtubotCutQrView`: a dimming sheet
  over the playing video with the request's short address (`<backend>/cuts/<id>`) as a QR code (made on the device, `QrCodeEncoder`)
  and in text. The video is not paused; Back (any key) takes the sheet away. Without a model on the backend the picker says so.
- Describe by voice (issue 176). The video menu gains "Describe by voice…" (`UtubotMenu`), which opens `UtubotCutSpeechView`: a dimming
  sheet over the playing video with a mic, the states IDLE → RECORDING → TRANSCRIPT → ERROR, an editable box for the transcript and "Use this"
  / "Record again". The video is not paused; Back (any key) takes the sheet away. The mic is driven by `UtubotSpeechInput`, which reports
  through a `Listener` (on a worker thread: the recording blocks and the upload is network; the view posts to the UI thread), asks for the
  RECORD_AUDIO permission through `MotherActivity.addOnPermissions` and forwards the speech recognizer result through `MotherActivity.OnResult`
  (an existing hook; the view re-registers it after each result, posted, since the activity is still iterating its callbacks). The capture is
  `AudioCapture`: `AudioRecord` on the voice-recognition source until the cap (50 s for search, 120 s for a described cut) or the Stop tap; it ends after 1.5 s of silence following speech (search) or 4 s (a described cut), and reports the level of every chunk for the meter; the describe sheet (`UtubotCutSpeechView`) is a dialog window of its own so the player underneath never takes the D-pad focus; a silent recording
  (`UtubotSpeechProbe.isUsable`) reports "no speech", and a recorder that cannot start (no microphone) falls back to the platform
  `SpeechRecognizer` (text only). The recorded 16 kHz mono 16-bit PCM is muxed to WAV on the device (`UtubotWav`) and uploaded
  (`UtubotClient.speech`, `POST /v1/speech`: multipart `audio` plus an optional `language` hint). The backend transcribes through the gateway
  and returns the text; an empty recording or an upload the backend rejects (`ai/CONTRACT.md`, Voice prompts) is reported back for a re-record.
  "Use this" builds the cut with the spoken text as the prompt (`POST {prompt}`), the same path as a typed description, and follows it like
  the others. Without a backend the menu row is not shown.
- Director's cuts, real length (issue 82): a ready preset's row in the picker is titled with the cut's real length
  ("Highlights in 5 min · 5:02", `UtubotCutController.presetTitle` from `kept_ms`). Only `UtubotMenu` changed, no upstream file.
- Director's cuts, no-filler strength (issue 102): the picker lists the server's order, so "No filler · Tight" comes first on a
  video the backend suggests it for, and its title ends with " (suggested)" (`UtubotMenu.presetTitle` from
  `presets[].suggested`; `UtubotParser` also keeps the top-level `suggested_preset`). A ready removal cut's summary now names the
  largest removed categories. Only `UtubotMenu`, `UtubotModels`, `UtubotParser` and `utubot_strings.xml` changed, no upstream file.
- Director's cuts (checkpoint 4): a ready preset also appends a read-only "Kept parts" category under the preset row: the cut's
  summary and one line per kept part ("2:10 - 3:05  The demo", `UtubotCutController.formatPart`), so the owner judges the cut on
  the TV before applying it (the phone sheet's parts list is the same information). Saved presets and the Android Share target are
  phone-only in v1 (the saved presets become rows of this same picker).
- Director's cuts, Quick and Watched (`UtubotMenu.showCuts`): the picker's first row is the mode
  ("Mode: Quick (default)" or `modes[].label`, with the server's reason when unavailable); its choice holds
  for this picker session. Presets show `by_mode[selected]`, a ready row's title appends `· Watched`, and a
  failed Watched preset shows its reason plus "Use Quick" (`POST {"preset","mode":"quick"}`). Asking for a
  Watched build passes `"mode":"watched"` and toasts the `modes[].eta_s` ("Watched cut is being prepared,
  about 12 min. Keep watching."). The follower long-polls the watched request through `video` and `grids`
  and its ready announcement is unchanged. The device's personal default is read-only here (shown as the
  default); it is changed in the web UI Settings ("Cut mode"), whose setter is `PUT settings.cuts.cut_mode`.
- Director's cuts, while playing (`UtubotCutController`, a playback controller next to `SponsorBlockController`). The player's
  "Director's cut…" button (`UtubotCutAction`, next to the video stats button while the flavor is built in and a backend is set)
  opens the picker of the video that plays and reaches the controller's `onButtonClicked`. When a video opens it checks once where
  its cuts stand (`UtubotCutFollower`, like the captions follower): the backend's `selection` picks the cut the viewer chose for
  this video, else the preset they used last when it has a ready cut here (`GET /v1/videos/{id}/cuts`, `PUT .../cut-choice` records
  a pick). That cut is applied; with no selection the follower offers every ready cut and applies none, so the first one is never
  silently picked (even with "apply ready cuts automatically" on). The player button then says "Cut: No filler · 12:40". A cut
  picked in the player or carried from a list is remembered for the video, and picking the applied cut again turns it off and
  keeps "off" for that video. A waiting or building request for the video is long-polled (`GET /v1/cuts/{id}?wait_ms=10000`, at most 30 min, 5
  errors in a row) and applied from the current position when it becomes ready. A cut applies only to a video of its own length (±2 s,
  `cut.duration_ms` against the player's). While a cut is applied, the sponsor block is fully off over the video that plays (no skip, no
  prompt, u·tubot#145): the cut's own skip is the only one over these ranges, so the two do not fight an overlapping sponsor segment. While
  a cut is on, its dropped ranges are skipped with the sponsor-skip machinery:
  `UtubotCutSkipper` skips a drop when the playback crosses into it by itself (any flowing tick that lands inside it, however deep;
  a seek of the user wins and plays, backwards moves too), the jump goes past every sponsor segment set to skip that overlaps or touches the destination (`SponsorBlockController.
  getActiveSegments`, the same 3 s grouping the sponsor block uses itself), so there is one jump, not two. Each skip shows a
  transparent dialog "Skipped 1:20" with a Back that returns to the skipped part for 5 s; nothing extra while another dialog is up.
  The skipped parts are dimmed on the seek bar (`UtubotCutSeekBar`, see the SponsorBlockController row above). Picking the applied cut
  in the picker again turns it off; a video change or a finish clears it. The "different length" message is only for a real mismatch of the video
  that plays: a picker with no player of that video answers false and carries the cut to the video it opens, and a cut that counted
  as pending for another video is dropped at its open (no stale length claim). A video counts as playing only with its engine initialized, so a
  destroyed view the presenter still returns or a released engine carries no toggle and no length claim (`isLivePlayer`); the Apply offer closes
  at the next video and its press re-checks the cut's video (`applyReadyCut`), and a pending cut of another video is not tried (`tryApplyPending`).
  An engine release keeps the follower and the cut (only a finish ends the follower), and an engine re-init re-applies the cut of the same video; a
  same-video reload re-arms a cut that was still waiting for the length, and an engine release keeps such a pending one for its re-init. The skip rules live in `UtubotCutSkipper` (unit-tested); the emulator check (`CutsHarnessActivity`) plays a local MP4
  against the mock backend (docs/development.md, "Checking the director's cuts").
- Director's cuts, ready wherever the viewer is (issue 96). A cut this TV orders while it is still waiting or building is kept in
  `UtubotCutWaitlist` (the app may be closed before it is ready). `UtubotCutWatcher` follows every such request through
  `GET /v1/cuts/{id}` from `UtubotAppHooks` on any screen, not only the player; `UtubotCutNotices` asks one at a time
  "Director's cut ready: <video title> (<real length>). Play?". Yes carries the cut through the #64 path
  (`UtubotCutController.applyOnOpen`) and opens the video; No, or Back, only closes the question, so the screen and the playback
  position stay as they were. A ready cut found on the first check after a start (the app was closed when it finished) is not
  announced; a failed build shows its reason as a short message (at the next screen when there was none). A cut of the video that
  plays is not asked again only when the player's follower follows that same request (or the cut is already applied or queued);
  a request the follower never learned, such as one ordered from the cut sheet with no preset id, still asks. Network errors do not
  lose an order: it is retried (1 s, 2 s, 5 s, 10 s, then every 30 s) until it is ready, failed or older than 30 minutes. Ready,
  failed and dismissed requests leave the list, and a backend or token change clears it.
- Director's cuts, kept-part navigation and the outside-the-cut badge (issue 104): double-press Right/Left (or Up/Down, Settings,
  u·tubot, "Jump between kept parts"; Off turns it off) jumps to the start of the next/previous kept part (`UtubotCutNavigator`).
  The first press keeps its normal seek and the pair remembers the position it started from, so the jump is counted from there even
  when that seek lands in another part (`mLastJumpPositionMs`). A held key is not a double press; any other key breaks the pair,
  including the keys `PlayerUIController` consumes before the cut controller (they call `resetJumpGesture`). The next jump goes
  past the sponsor segments the destination touches like every cut jump. The gesture is guarded: while the controls or suggestions
  overlay owns the D-pad it never takes a press, and neither does it in a direction the player's quick skip would consume (that
  press loads another video), so it coexists with the existing seek, SponsorBlock and Leanback controls. A direction with no part
  left moves nowhere and the second press is consumed there instead of falling through to a seek. The controller keeps its place
  after `SponsorBlockController`: `VideoPlayerGlue` already sends every key-down through the chain before the progress bar's seek
  handler, the sponsor watcher's `onVideoLoaded` still starts the segment refresh the cut's skipper merges with first, and no reorder is
  needed. While the playback is inside a cut-out range a small, unfocused badge at the top left says "Outside the cut · ▶▶ next
  part in 2:10" (or that no kept part follows) and goes away in a kept part (`UtubotCutBadge`, fed by the existing 1 s cut tick).
  The seek bar draws the kept parts bright cyan and the cut-outs dark with a diagonal hatch (`UtubotCutSeekBar.segmentsFor`), the
  knob stays on top, a new segment list replaces the old rectangles, and the colours are explained once when a cut first applies.
  Unit tests: `UtubotCutNavigatorTest` (next/previous: start, middle, last part, none left; badge state), `UtubotCutSeekBarTest`
  (kept bright, cut-out dark and hatched) and `UtubotCutControllerTest` (the gesture's state machine, the overlay and quick-skip
  guards, none left consumed, a jump from inside a cut-out counted from the first press, a key consumed by the player UI breaking
  the pair), plus the TV's `SeekBarSegmentsTest` (a list replaces the rectangles).
- Director's cut, seek and skip toggle (issue 142): while a cut is on, a forward/rewind seek moves in cut time and never lands in a
   cut-out part. The seek lands in `UtubotCutController.onSeekEnd` (the UI's `PlaybackPresenter` reports the seek there), where the
   direction is taken from the position the seek started from (`mSeekFromPos`, tracked by the watcher and refreshed on every seek) and
   `UtubotCutSkipper.snapToKept` snaps a landing inside a dropped range to the range's edge — the end for a forward seek, the start for a
   backward one — so a seek within a kept part stays put and a longer press jumps between part boundaries. The player's skip toggle
   (`UtubotCutSkipAction`, the `action_utubot_cut_skip` button next to the cut button) flips `mSkipActive`: off, the cut's skipping stops
   and the seek no longer snaps, so the cut-out parts can be watched, but the cut stays selected and its skips stay dimmed on the seek bar;
   on, it resumes and jumps out of any drop the playback sits in. The button is shown only while a cut is applied (`setCutSkipActive`), and
   turning the cut off, a video change or a finish hide it. The rule lives in `UtubotCutSkipper` and is unit-tested with the controller.
- With the Summary view open the focus never rests on the screen under it: the first D-pad key, OK or Enter after the grid took
  the focus back restores the view's focus and is used (`UtubotKeys.actsOnFocus`).

## Web admin on the TV: WebView vs. system browser

Issue #203 asked to evaluate an embedded `WebView` for opening the web admin on the TV and tablet. The app
defaults to the system browser (an `ACTION_VIEW` intent); a `WebView` is not used. The evaluation:

- **Focus / D-pad.** A browser tab already has D-pad focus when the TV firmware forwards navigation keys; the
  web admin relies on that (`:focus-visible` outline on every control, 44px+ targets, `app.css`). A `WebView`
  does not get focus for free: with `WebSettings.setFocusableInTouchMode(true)` and `setFocusable(true)`, the
  firmware still has to deliver the arrow keys to it, and `onKeyDown`/`onKeyUp` must be wired by hand, arrow by
  arrow, to move focus between the same controls the browser moves automatically. That is a lot of code to
  re-implement what the browser gets out of the box.
- **Keyboard.** Signing in by hand needs a keyboard; the one-time link exists precisely so nothing is typed on
  the remote. A `WebView` needs a custom IME or `android:windowSoftInputMode` tuning to feel right on a big TV
  screen, and a system browser already has one.
- **Login cookies.** The one-time link is a plain URL with an opaque token in the path (`/web-login/<token>`).
  The system browser stores the session cookie the backend sets on redeem and sends it back on `/#/home`, so the
  admin stays signed in. A `WebView` must opt into cookies (`CookieManager.setCookie`, `setAcceptCookie`, the
  `CookieManager` sync with `AccountManager`), keep it across the app's lifetime, and clear it on logout — all the
  session handling a browser already does. It also re-surfaces the same-origin risk the CSP + `frame-ancestors
  'none'` guards were added to avoid.
- **Tablet.** Same story, bigger surface; the browser handles it and installs as a WebAPK (the raster icons in
  the manifest make the install reliable).

**Verdict.** System browser is the default and the only path today. A `WebView` would cost a hand-rolled focus
and keyboard layer, cookie/session plumbing, and more attack surface, for no gain the browser does not already
give. It is the fallback to add only if a future requirement makes a link-unopenable browser unavoidable.

## Web admin on the TV: remote-friendliness

The pages the admin opens on the TV (home, TVs, captions, login, account, settings) are already usable with a
D-pad: `:focus-visible` gives every control a visible outline, and `.btn`, `.nav-link`, `.segmented` label and
form controls clear a 44px+ target (`test_web_ui_is_remote_friendly` checks the CSS carries both). The one real
gap is a password on a TV remote — which the one-time link removes, because the admin lands on `/#/home` signed
in. Remaining gaps, accepted as "as far as reasonable": the removable-chip delete buttons (`.chip-x`, 36px) live
on the phone-oriented prompt editor, not a page the admin opens by default, and a TV remote scrolls the page
rather than clicking individual small links.

The flavor has no update URL of its own: `AppUpdatePresenter` uses the `update_url` stored by Import setup
(`UtubotSettings.getUpdateUrl`), and checks nothing without one. The checker (`SharedModules` `appupdatechecker2`,
`AppVersionChecker`) reads the same shape as `updates/electriceel_stable.json`:

```json
{
  "package": {
    "downloadUrlList_arm64-v8a": ["https://utubot.example.com/app/u-tubot_0.2.0_arm64-v8a.apk"],
    "downloadUrlList_armeabi-v7a": ["https://utubot.example.com/app/u-tubot_0.2.0_armeabi-v7a.apk"],
    "downloadUrlList": ["https://utubot.example.com/app/u-tubot_0.2.0_universal.apk"]
  },
  "0.2.0": {"versionCode": 2, "changelog": ["First signed release"]}
}
```

`downloadUrlList_<abi>` (the device's primary ABI from `DeviceHelpers.getPrimaryAbi`) wins over `downloadUrlList`. The newest
key by version-name comparison is the latest; the shared checker compares it with the installed version name, and the flavor then
decides by the channel's `versionCode` against the installed one (the names are a fallback when a manifest has no code). The
downloaded APK must carry the package `dev.utubot.tv` and the same signing key, otherwise Android refuses it. The backend writes the file with
`utubot app publish APK... --version-name V --version-code N --changelog TEXT`, or pulls the newest GitHub Release with
`utubot app sync-github`. Versions are automatic (`utubot.version`, `docs/development.md`, "Versions").

## Merging upstream

1. Merge Electric Eel (`electriceel/master`) into `master`, push it, then merge `master` into a branch cut from `main` and open a PR.
   `docs/development.md` ("Merging upstream") has the full routine and the weekly trial merge that runs
   `.github/workflows/utubot-upstream-sync.yml` and `scripts/upstream_sync_check.py`.
2. Conflicts appear only in the files above. Re-apply the hooks, they are one to a few lines each (grep `Utubot`/`utubot`). A conflict in a
   file missing from this table is a new hook: keep it small and add the row here.
3. Run the unit tests and build both flavors: the layer must not change other flavors.

## Fallback: move the layer onto upstream SmartTube

The layer is built to leave the base if Electric Eel stops carrying upstream releases. Take this plan when Electric Eel has not merged an
upstream SmartTube release for about three months, or when a release the layer needs is only upstream, not for a one-off merge conflict in
the hooks above. `ai/FORK_SURVEY.md` has the base comparison.

1. Cut `feat/smarttube-base` from `yuliskov/SmartTube` `master` (or the tag the layer needs) in a fresh worktree. Keep `electriceel` as a
   remote for reference until the move is verified.
2. Bring only the layer and its tests: `common/.../common/utubot/` and `common/src/test/.../common/utubot/`,
   `smarttubetv/.../tv/utubot/` and its tests, the `stutubot` flavor trees (`common/src/stutubot`, `smarttubetv/src/stutubot`,
   `smarttubetv/src/stutubotDebug`, `leanbackassistant/src/stutubot`), `assets/brand/`, the build flavor blocks, and the scripts and
   workflows that build and release it.
3. Re-apply the rows of the table above, smallest first. The layer is gated by `UtubotSettings.isBuiltIn()` (`BuildConfig.UTUBOT_ENABLED`,
   true only in `stutubot`), so a hook with no counterpart on the new base compiles out and does not block the move.
4. The filtering hooks are Electric Eel code, not upstream SmartTube code: `VideoGroup`'s add-filter chain, `HiddenVideoResolver`'s
   pre-resolution, the coloured marks and per-account settings. Port the verdict lookup into upstream's own filtering chain, or leave those
   screens on an Electric Eel build until they are ported; every other screen only uses the hooks above.
5. Keep `ai/CONTRACT.md` unchanged. The backend, web admin and browser extension do not care which base the TV app uses, so their tests and
   the wire format stay as they are.
6. Build `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug`, run `scripts/happy_path.sh`, and update the pins in
   `.github/actions/android-env/action.yml` to the sibling commits the new base needs.
7. Point `master` at the new base and update `ai/FORK_SURVEY.md`, `AGENTS.md` and this file. The fallback is done when main builds, the
   happy path passes and every row above has a home on the new base.

## Build

```
export JAVA_HOME=/path/to/jdk-25
./gradlew :smarttubetv:assembleStutubotDebug                       # universal and per-ABI debug APKs
./gradlew :common:testStutubotDebugUnitTest --tests '*utubot*'     # u-tubot unit tests
./gradlew :smarttubetv:assembleStutubotRelease                     # signed release APKs, needs the signing variables
```

A private build can bake an address with `-PutubotUrl=https://host -PutubotToken=utb_...` or the gitignored
`utubot.properties` at the repo root (`utubotUrl=`, `utubotToken=`). Both default to empty.

## Checking the HQ captions without YouTube

No test or check of this layer may contact YouTube. Debug builds of the flavor carry `CaptionsHarnessActivity` (`smarttubetv/src/stutubotDebug`,
not in release builds): it plays a media file through the real `ExoPlayerController`, `TrackSelectorManager` and subtitle view, with the
video id of your choice, so the captions of the mock backend can be checked on an emulator. `docs/development.md` ("Checking the HQ
captions") has the recipe, including the network namespace that keeps the emulator away from the internet.

## Checking the director's cuts without YouTube

`CutsHarnessActivity` (same debug-only folder) plays a media file through the real engine AND the real playback controllers: the
`PlaybackPresenter`'s `UtubotCutController` (and `SponsorBlockController`) get the video events, a cut request is created the way the
menu does it (`--es request_preset`, or `--ez await_prompt true` for the QR sheet), and the mock backend's cuts routes stand in for the
server. The recipe, with the keyevents of a seek and the log lines a check reads: docs/development.md, "Checking the director's cuts".

## Checking the Real-Debrid streams spike without YouTube

The spike's entry is on the TV: Settings, Updates, "Films developer entry" (off by default; stutubot flavor only), then "Films (developer)". Enter
the stream addon address, the Real-Debrid token and an IMDb id, then "List streams" and choose one.
The address may contain `{token}`, which is replaced by the token (Torrentio: `https://host/realdebrid={token}`). Address and token stay in the app's
private preferences and are never logged or shown. Films play in the main player (issue 294): the details screen opens `PlaybackPresenter.openVideo(Video.fromFilm(UtubotFilmPlay))`.
`VideoLoaderController.loadFilm` opens the stream as one progressive source (no YouTube format fetch). The hand-written skip list is gone;
director's cuts replace it. Hooks in upstream files, all guarded by `Video.isFilm()`: `VideoLoaderController` (load, no queue, previous/next go to
the neighbour episode of a series and are hidden for a film, end closes the player), `VideoStateController` (position and watched mark go to
`UtubotFilmsProgress`, no YouTube history), `SuggestionsController`,
`SponsorBlockController`, `RemoteController`, `ErrorFixerController` (a stream error shows a message), `ExoPlayerController` (no HQ captions, format
log), `ViewManager.startParentView` (Back finishes the player, the details screen is under it), `VideoPlayerGlue.setFilmMode` (hides like,
subscribe, channel, chat, queue, segment blocker, search, share, add to playlist and info; adds "Streams", handled by
`UtubotFilmStreamsController`). The cuts button stays; `UtubotFilmPlay` carries `sourceKind()` "film", `sourceKey()` `imdb:tt…[:S1E2]`,
`releaseKey()` and `releaseDurationMs()` for the follow-up. Unit tests run against a local fake addon (`TinyHttpServer`), never a real service and never YouTube. What the owner
tests on the TCL: `docs/films-codec-checklist.md`.

## End-to-end test without a device

`UtubotBackendE2eTest` (skipped unless `UTUBOT_E2E_URL` and `UTUBOT_E2E_CODE` are set) pairs with a running backend and
exercises me, assess, verdict mapping, prompts, summary and captions through the Java client. Run the real backend
(`utubot serve`) with a config whose LLM `base_url` points at a mock OpenAI server, and create the code with `utubot user pair owner`.
