## 2026-11-29 (Films freeze: the library states are parsed once, rows built off the main thread)

- Cause (owner's TV logcat, 0.3.104): every "Update section Films" stalled the main thread for about 9 s ("Skipped ~552 frames", ~28 MB of garbage). `BrowsePresenter.filmsCatalogGroup` called `UtubotFilmStates.hides` for every catalog card; each call built a new `UtubotFilmStates` and `isOn` parsed the whole stored JSON again. Since the library sync (#353/#354) that JSON holds the whole library (300+ entries with names and posters). `SearchPresenter` did the same per result.
- Now: `UtubotFilmStates` keeps one static parsed copy per stored key, read-only and shared, valid while the stored text is the one it came from (same reference, else equal). `set`, `settle` and `applyFeed` work on a copy under the lock and store the new copy with the new text. Callers check against one disliked-id set per refresh (`hiddenIds`), not per card.
- The Films row build (library rows, catalog row filtering) and the films search rows run on one worker thread; the main thread only draws finished rows, in the order they were asked for. Next pages of a catalog row are filtered there too. Continue watching and the library rows read other stores once per build and were not parsing per card.
- Tests: `UtubotFilmStatesTest` (400 cards parse at most once, a fresh instance over the same text does not parse, writes, feed and settle show at once, a changed text is parsed again). Not asserted: that no parse runs on the main thread (the build is not reachable from a unit test without the presenter).
## 2026-11-29 (every way into search follows the section, the mic keeps the focus, #376)

- Owner report (TV 0.3.104): in Films, search still searched YouTube, and after the mic press the focus sat on the keyboard. His logcat (`temp/utubot-search-films/logcat.txt`) starts at 23:19:58 with the keyboard already up in `ModernSearchActivity` (the modern skin, not the classic one), an app recording (`VOICE_RECOGNITION`) from 23:19:59, `OK` at 23:20:03 and `BACK` at 23:20:05. It has no app log lines and no key before 23:19:58, so it does not name the entry. Also: `getSearchTags` is asked in films mode too (typing asks for YouTube suggestions), so that line alone does not prove YouTube mode.
- Found by test on the emulator, on the build of main (`origin/main` 2c43abff), modern skin, focus inside a Films row: the remote's search key (`KEYCODE_SEARCH`, `Activity.onSearchRequested`) opened a YouTube search (spinner, no `GET /v1/films/search`). The top bar mic and orb, the tile and the rail were already routed. Other entries that never asked for the section: the `@` and channel up and down keys (`GlobalKeyTranslator`), the player's search button and the launcher/intent search. Typed letters did nothing.
- Now: `BrowsePresenter.startSearchFrom(entry, voice)` is the one place that picks the mode: on the browse screen the current section decides (Films opens films mode, any focus), off it (player, launcher, intent) it is YouTube. `LeanbackActivity.onSearchRequested`, `GlobalKeyTranslator`, the top bar, the Films tile and a typed letter (Films only; a keyboard) all go through it. `SearchPresenter.startFromEntry` logs one line (`search.start entry=SEARCH_KEY mode=FILMS section=28 voice=false`) to the app log and to the player log (`search.start`), so the next report shows the entry and the mode.
- Mic focus (modern search): a mic press opened screen keeps the focus on the mic button, the keyboard is not shown (the auto-show is cancelled and the keyboard hidden when the recording starts), OK on the mic ends the recording. The field and the keyboard come back when the recording ends with nothing heard (`ModernVoiceSearch.Callback.onNoResult`). The classic search screen already kept the focus on its speech orb.
- Films mode no longer asks YouTube for search suggestions (`MediaServiceSearchTagProvider` with a films-mode check).
- Tests: `BrowsePresenterFilmsEntryTest` (every entry in Films opens films mode, every entry in another section or off the browse screen is YouTube, the search key with the focus inside a Films row, the tile, a letter only in Films), `UtubotSearchRouteTest` (the route per entry, the log line, the mic focus plan, no suggestions in films mode). Not covered by a unit test: the fragment's own focus calls (the emulator run below).
- Emulator (x86 TV image 1920x1080 at 320 dpi, uid nobody, loopback-only firewall rules for IPv4 and IPv6 removed afterwards, real local ai-backend with Stremio and the speech call stubbed; the emulator has no microphone signal, so a recording ends as "no speech"): classic skin with the focus inside a Films row: `KEYCODE_SEARCH`, a letter, the orb (instant voice: films mode, focus on the speech orb, no keyboard, one `VOICE_RECOGNITION` client) and the Films tile all logged `mode=FILMS`. Modern skin: `KEYCODE_SEARCH`, a letter, the top bar search and the top bar mic (focus on the mic, `mInputShown=false`, then the field and keyboard after the "no speech" notice) all `mode=FILMS`. Screenshots: `/tmp/utubot-films/shots16/`. Not shown: a recording that heard speech.
## 2026-11-29 (one search screen, and the first voice press from Films works, #367)

- Cause (owner, real TV): a mic or search press in Films opened `FilmsHomeActivity`, a second activity with its own search field, results and mic (#343). It started the recording in `onCreate` (`mVoice.start()`), before the window was resumed or focused, in a new task (`FLAG_ACTIVITY_NEW_TASK`) while the browse screen was still going to the background; the screens of the app release the mic on pause (#339), so the recording of a screen that is still being switched is thrown away and only a press made inside the settled screen works. The main search had the same shape: `SearchPresenter.onViewInitialized` asked the view for the recording from `onActivityCreated` / `onViewCreated`, before `onResume`.
- Now: there is one search screen. `SearchPresenter.startFilmsSearch(voice)` opens the usual search screen (classic `SearchTagsActivity` or the modern one) in films mode: same layout and keyboard, the results are the Movies and Series rows of `GET /v1/films/search` as poster cards, a card "Search YouTube instead" under them runs the same words as a YouTube search in the same screen, and the titles the owner hid stay out. The films search tile, the classic orb and the modern mic go through it (`BrowsePresenter.onTopBarSearch`). `FilmsHomeActivity`, its manifest entry, `UtubotFilmsSection.open` and the "Browse films" line of the Films developer dialog are removed: Films is a browse section and has nothing else left in that window.
- First press: a mic press sets a pending recording; `SearchPresenter.onViewShown()` starts it, once, when the search screen is resumed and has the window focus (`SearchShown`, called by `SearchTagsFragment` and `ModernSearchFragment`); `onViewHidden()` on pause. Nothing records in the screen the press came from, and a later resume does not record again.
- Tests: `SearchPresenterFilmsTest` (films mode rows and the YouTube card, the YouTube card leaves films mode, no recording before the screen is shown, one recording after, a switch of screens in between cancels nothing, a press on a shown screen records at once), `BrowsePresenterFilmsEntryTest` (the tile, the mic and the search of the top bar open films mode, never outside Films), `UtubotSearchRouteTest`.
- Emulator (x86 TV image, classic skin, 1920x1080 at 320 dpi, uid nobody, loopback-only firewall rules for IPv4 and IPv6 removed afterwards; real local ai-backend with only Stremio's HTTP and the speech model call stubbed): from the Films section the orb press opened `SearchTagsActivity` (the only resumed activity), `dumpsys audio` shows one `VOICE_RECOGNITION` client of `dev.utubot.tv` (rec start 21:02:34.98, stop 21:02:42.02, the silence gate; the emulator has no mic signal), no second one. The transcript "harbour" typed into that screen gave the rows Series "Harbour Lights" and Movies "Night Harbour" and the "Search YouTube instead" card; the card started the YouTube search in the same screen (YouTube itself cannot answer here, by rule). Screenshots: `/tmp/utubot-films/shots15/` (`04-orb-focused`, `05-search-screen-listening`, `06-after-silence`, `07-results-harbour`, `08-youtube-card`, `09-youtube-instead`).
- Seen, not part of this change: moving fast up the classic rail from Films killed the app once with an `UndeliverableException` (an `InterruptedIOException` in `UtubotClient.execute` on an Rx thread whose flow had been disposed, no `onError`); recorded as an issue.
## 2026-11-29 (UndeliverableException crash on fast rail moves, #368)

- Cause: SmartTube sets an RxJava error handler (`RxHelper.setupGlobalErrorHandler`), but only in the splash screen's once-per-process tasks, so a process that did not go through the splash had none. Flows that run a blocking request in `Observable.fromCallable` get the thread interrupted on dispose; the request then throws `InterruptedIOException` with no subscriber left, and RxJava hands it to the global handler as an `UndeliverableException`, which killed the app when moving fast up the classic rail from Films (the Films library sync and catalog loads are started and disposed on every focus change).
- Now: `UtubotRx.install` runs in `MainApplication.onCreate`. It sets SmartTube's handler first and wraps it: `UndeliverableException`s of an `IOException` (interrupted, socket, cancelled), `InterruptedException` are dropped and logged to the player log (`rx.undeliverable.ignored`); every other error, bugs included (NullPointerException, IllegalArgumentException, IllegalStateException), goes to SmartTube's handler, which rethrows them. The splash call goes through the same install (a no-op the second time), so SmartTube's call no longer replaces ours.
- `UtubotRx.fromCallable` replaces `Observable.fromCallable` in the `utubot` package and for the Films library sync: nothing is emitted or thrown after the dispose. The Films catalog loader no longer raises into a disposed emitter.
- Tests: `UtubotRxTest` (classification, the installed handler, a disposed in-flight call ends quietly). Not run: the emulator reproduction of the fast rail moves.

## 2026-11-29 (file size on every stream row, reports check, #357 part 1)

- Reports: the claim "uploads stopped after v0.3.83" does not hold. The server holds reports 12 to 39 from v0.3.82 to v0.3.96, the newest at 20:28 (`utubot reports list`), and its journal shows `POST /v1/device/reports` answered 200 for each. `ReportUploader` needs no change. What looked like silence: the 4K stalls are not crashes (`crashes=0 errors=0`); they sit in the events and in the `failures` of report 34 and 35 (stall watchdog, `reload_video`). The one real crash in them is a NullPointerException in `SubtitleManager.forceCenterAlignment` on a PGS cue (report 35, 19:18:35), which returns the viewer to the film details.
- Sizes: a stream row showed a size only when the add-on gave `behaviorHints.videoSize`. `Stream.shownSizeBytes()` now falls back to the size the description states (`\uD83D\uDCBE 61.4 GB`, also MB and TB), used by the details list, the player Streams dialog, the cut stream question and `display()`. `sizeBytes` itself is unchanged because cut release keys are made from it. A stream whose add-on says no size at all still shows none.
- Tests: `UtubotRealDebridClientTest.everyStreamRowShowsASizeWhenOneIsKnown`.
## 2026-11-29 (big 4K film streams: memory cap, no reload on a stall, retry on a source error, PGS crash, #357 part 2)

- Evidence (reports 34 and 35 of the server, TCL 55C805, 3840x2160 HEVC): buffering of 5 to 10 s every 10 to 20 s (`stalls=3 stallMs=12601 bufferedMs=1414`), then `STATE_IDLE` at position 0 and the same film opened again at the old place (actions `disable_subtitles`, `reload_video`), over and over; once a `NullPointerException` in `SubtitleManager.forceCenterAlignment` (a PGS cue has no text) that closed the player.
- Causes: (1) `BufferingDetector` fires after 20 s of buffering within a minute. `ErrorFixerController.onLongBuffering` knew only YouTube fixes, so a film that stalled on a slow link was reloaded: the buffer was thrown away and the file opened again, which stalled again (the "restarts the player"). (2) The buffer is by time (30 s default). At 60 to 100 Mbit/s that is 225 to 375 MB of `byte[]` on the Java heap (heap limit 192 MB on the emulator image, 512 MB with `largeHeap`), and the back buffer of the "highest" setting keeps 50 s more. (3) A PGS subtitle (picture cue, no text) threw in `forceCenterAlignment`. (4) A film source error (HTTP 4xx/5xx, dropped connection) was only shown as a message, with no second try.
- Now: `LoadBudget` caps the buffer in bytes (RAM/18 and heap/3, between 48 and 160 MB) inside `TimedLoadControl`: no loading at the cap unless under 4 s is buffered ahead, and the back buffer is dropped over half of the cap; the time target still applies below it. `player.memory` events (buffered ms, buffer MB, cap, heap) go to the player log every 30 s. A film stall is kept (`film_stall_kept`, with heap and throughput details) and the viewer is told once to pick a smaller stream; a film source error reloads the stream at the same place twice (`film_retry n/2`), then shows the message and stays in the player. Picture cues pass through `forceCenterAlignment`.
- Tests: `LoadBudgetTest`, `SubtitleManagerTest`, `ErrorFixerControllerTest` (film stall kept, film source error retried twice then told), `TimedLoadControlTest` (a 20 Mbit/s stream with a faster link: the time target alone holds more than 70 MB, with a 20 MB cap at most 21 MB; at 100 Mbit/s the uncapped case ran the test JVM out of memory).
- Emulator (x86 TV image, 2 GB, heap limit 192 MB / 512 MB with `largeHeap`, uid nobody, in a network namespace with only a loopback; local server with ranges and a 120 Mbit/s throttle; a 5 minute 1920x1080 HEVC MKV at 60 Mbit/s, 2.2 GB, deleted afterwards; the debug cuts harness plays it through the real `ExoPlayerInitializer`): 10-bit HEVC cannot be decoded by the emulator's decoder (`c2.goldfish.hevc.decoder` fails), so the file is 8-bit. The emulator's link and its software decoder cap the data at about 35 to 40 Mbit/s, below the stream, so the buffer never gets ahead (1 to 8 s, 6 to 57 MB) and the heap is the same before and after: Java heap 70 to 90 MB, PSS 150 to 170 MB, no out-of-memory. The emulator cannot show the cap; the stall seen there (buffering every few seconds, the position at 0.6x) is the owner's case, and the unit tests cover the cap and the stall handling. Not run: the film route end to end (add-on stub and backend) on the emulator.

## 2026-11-29 (cut picker: Watch the full version, the active cut marked, a Cut chip, #348)

- While a cut is on, the first row of the picker is "Watch the full version": one press takes the cut off (`UtubotCutController.watchFullVersion`) and the playback stays where it is. The row of the active cut has a check, a bold title and "Playing now" under it (the "(on)" suffix is gone) and is the focused row when the picker opens (`AppDialogPresenter.setFocusedItem`). Films and YouTube videos alike.
- OSD: a small "Cut: <name>" chip (`UtubotCutBadge.attachTopEnd`) sits in the top right corner while the cut skips; it hides when the cut is taken off or its skipping is paused.
- The player's skip toggle already pauses the skipping; a long press on the cuts button is not added.
- Tests: `UtubotCutControllerTest` (full version takes the cut off and keeps the position; applied cut is of the playing video only), `UtubotMenuRebuildTest` (check, bold, no "(on)", chip text). Emulator: `/tmp/utubot-films/shots13/` `23-osd-with-chip`, `22-chip`, `27-picker-active`, `28-full-version`.
## 2026-11-29 (carry a film cut to another release, #345 item 3)

- A film preset with no cut for the stream in hand, while another release of the same title has one, shows "Use the cut from <release> (adjusted)" in the picker (`CutPreset.adjustFromVideoId`, `UtubotMenu.requestAdjusted`). Pressing it sends `adjust_from` with the cut request; the server moves the cut by subtitle alignment, with no model call, and falls back to building the cut with the model when the fit is not good (details in `ai-backend/DEVLOG.md`).
- Tests: `UtubotCutsParserTest` (the offer), `UtubotCutsClientTest` (`adjust_from` in the body), `UtubotMenuRebuildTest` (the row text).
- Emulator (x86 TV image, classic skin, uid nobody, loopback-only rules removed afterwards, real local backend with only the cut model and the films add-on stubbed; `scripts/emulator_mock_films.py` now gives every subtitle line its own text): `/tmp/utubot-films/shots13/` `33-adjust-offer` (the offer row), `35-adjusted-ready` (the carried cut ready for the other release). The first release's stored subtitles and cut were scaled by 25/23.976 and shifted by 3 s to stand for a 25 fps release; the server found scale 0.95904, offset -2877 ms from 127 matching lines with 0 ms error, and the mapped parts equal the original ones; the model was not called.

## 2026-11-29 (film cuts: the right stream, Rebuild, and playing a cut opens the film, #345)

- Causes: (1) The details-page Cuts button took the first cached stream; Play takes the first stream that does not resolve to Real-Debrid's placeholder, or the row the viewer pressed, so the cut could be for another stream than the one played. (2) A cut asked before the film played was built for the length the player saw last for the title (another release's length) or the catalogue's rounded runtime; the TV applies a film cut only within 30 s of its built length, so it said "another length", and nothing could rebuild it (a film's `force`/`refetch` were dropped by the server). (3) Playing a film cut from a list, the ready-cut notice or the inbox opened `Video.from(<release id>)`, a bare id the YouTube player cannot load; `UtubotMenu.refresh` also rebuilt the picker from a bare id.
- Now: `UtubotFilmStreamPick` is the one stream rule of Play and Cuts. A stream pressed in the list or chosen in the new "Cuts for which stream?" question (default: the stream Play uses) is the viewer's choice and Play uses it too. The cut is built for the release's length: the length the player saw for that release (`UtubotStreamLength.Known`), else the file header (`MediaMetadataRetriever`, 15 s cap), else the catalogue.
- Rebuild: every ready or failed film preset in the picker has "Rebuild for this stream"; a cut made for another length says so. `POST /v1/videos/{id}/cuts` takes `rebuild` (films): the stored cut of this release is ignored, the subtitles are checked again for the stated length, the new cut replaces it, other releases keep theirs. A prompt cut is not listed in the picker, so it cannot be rebuilt from there yet.
- Playing a film cut: `UtubotFilmCutOpen` is the one path (picker of a list, ready-cut notice, inbox tile, picker refreshed by id). `UtubotFilmReleases` keeps the release facts (title, episode, stream file name and size, never the address); the stream is looked up again by its release key and opens in the film player with the cut applied. A release that is no longer offered is said, with "Rebuild for the current stream".
- Tests: `UtubotFilmStreamPickTest`, `UtubotStreamLengthTest`, `UtubotFilmCutOpenTest` (one test per entry point), `UtubotMenuRebuildTest`, `UtubotCutsClientTest` (rebuild body), `test_cuts_film.py` (rebuild replaces, other releases stay, plain request reuses).
## 2026-11-29 (Films library states: Stremio sync, #351 part 2)

- Two-way sync of Want to watch (library membership, `removed`) and Watched (`timesWatched`, episode bitfield) with the owner's Stremio library, per-user switch `film_prefs.stremio_sync`, off by default. Liked and disliked stay in u·tubot (Stremio has no field for them).
- `stremio_sync.py`: `reconcile` compares each state with Stremio (`decide`: equal needs nothing, else the newer change wins; Stremio is dated by the item's `_mtime`), pulls into `film_states` with origin `stremio`, and builds the library items to push; `StremioClient.put_library` sends `datastorePut`. Pushes send back the item as read with only the fields above changed, so progress and unknown fields stay. Episodes: bits are placed only relative to the anchor inside its season (or in a new field); others stay here and are counted `skipped`.
- Triggers: daily refresh, web import, Films open (`open_sync_min_age_s`), and a debounced push (`push_delay_s`) after a TV or web change. API `GET|PUT|POST /v1/films/stremio/sync`; the web Stremio card has the switch and a Sync now button.
- stremio-core sources (Stremio/stremio-core, branch development): `src/types/api/request.rs` (`DatastoreRequest`, `DatastoreCommand::Put { changes }`, path `datastorePut`), `src/models/ctx/update_library.rs` (`push_items_to_api`, `AddToLibrary`, `RemoveFromLibrary`, `LibraryItemMarkAsWatched`), `src/types/library/library_item.rs` (`LibraryItem`, `LibraryItemState`, `mark_as_watched`), `stremio-watched-bitfield/src/watched_bitfield.rs` and `bitfield8.rs` (`WatchedField`, `BitField8`).
- Tests: `tests/test_stremio_sync.py` (fixtures only, no real account): payloads, conflict rule, episode placement, routes, debounce, Films-open rule.
- Not done: the real-account proof (add then remove one test title, read back) waits for the coordinator's go; a series episode outside the anchor's season is not written to Stremio; the item `_mtime` is coarse (a playback in Stremio can outdate a newer removal here).

## 2026-11-29 (Films library states, server as the source of truth, #351 part 1)

- Why: the owner wants Want to watch, Watched, Liked and Disliked on titles, with the u·tubot server as the truth (Stremio sync is part 2).
- Server: tables `film_titles` and `film_states` (additive) behind `film_states.py`; rows keep on/off, time, origin and a per-user `seq` (the change feed). Rules: liked and disliked exclude each other, watched combines with either and is per episode for a series, newest change wins (`stale`), client time clamped to 5 minutes ahead. API in `film_state_routes.py`: `GET/PUT /v1/films/states`, `DELETE /v1/films/states/{id}`, `GET /v1/films/states/titles`. Contract: `ai/CONTRACT.md`.
- Web: a Films page under More lists titles with the same four toggles and a remove button; it says Stremio has no like or dislike.
- TV: `UtubotFilmStates` (copy, optimistic, queue) and `UtubotFilmStatesSync` (send queue, take feed; a 400 drops the change); the poster menu and the details screen carry the toggles; the Films section has the rows Want to watch, Watched, Liked; disliked titles are hidden from catalog and search rows unless `films_show_disliked` is on (device setting, in the Films developer settings).
- Tests: `tests/test_film_states.py`, `UtubotFilmStatesTest`, `UtubotFilmMenuTest`; `test_settings_schema.py` lists the new device-only key.
- Not done: nothing marks a film watched by itself when playback ends (the toggle is manual); Stremio sync is part 2.

## 2026-11-29 (voice search: one press, and Films searches films, #342)

- Causes: (1) the mic button of the modern top bar and the search orb of the classic top bar both called `SearchPresenter.startSearch(null)`: they opened the search screen with the text field focused, so the mic had to be pressed a second time. (2) The classic search screen skipped its own recording when the platform speech service was missing (`SpeechRecognizer.isRecognitionAvailable`), a check that does not apply to our own engine. (3) Nothing looked at the section the press came from, so Films also searched YouTube.
- Now `BrowsePresenter.onTopBarSearch(voice)` is the one entry of the top bars (both skins). `UtubotSearchRoute.forSection` sends Films (when the films entry is on) to the films search screen (`UtubotFilmsBrowse.openSearch`, extra `voice`), every other section to the YouTube search (`SearchPresenter.startVoice` for the mic). The mic press starts one recording on either path, with the same rules as #339 (explicit press, 15 s cap, released on every exit); the classic orb is a search press, and starts listening only when "Instant voice search" is on.
- Films search screen (`FilmsHomeActivity`): started for voice it focuses the field and records at once; results are poster cards that open the film details; under the results a "Search YouTube instead" button runs the same words on YouTube.
- Emulator (x86 TV image, classic skin, uid nobody, `-dns-server 127.0.0.1`, loopback-only firewall rules removed afterwards; real local ai-backend with Stremio's HTTP and the speech model call stubbed; films catalog from the local mock): from the Films section, the classic search orb with "Instant voice search" on opened the films search screen and `dumpsys audio` shows one `VOICE_RECOGNITION` client of `dev.utubot.tv` (16:22:14.8 to 16:22:21.9, ended by the silence gate after 7 s; the emulator has no mic signal). From Home, the same press opened the YouTube search screen listening (16:23:25.1 to 16:23:32.2). The stubbed `/v1/speech` returned the transcript for a real WAV; the transcript was then typed into the films field: results "Night Harbour" and "Harbour Lights" as poster cards with "Search YouTube instead" under them. YouTube results themselves cannot show here (no route out, by rule). Screenshots: `/tmp/utubot-films/shots11/` (`02`, `05`, `07`, `08`, `10`).
- Follow-up: Instant voice search now defaults to on (new installs, and profiles that never saved search settings), so the classic orb listens at once. A profile that saved any search setting before holds an explicit false that cannot be told from a choice, so it stays off. The first films search result keeps the focus (no row loading later takes it).
- Tests: `UtubotSearchRouteTest` (routing by section, the own engine needs no platform service, one recording per mic press), `BrowsePresenterFilmsEntryTest` (mic and search from Films open the films search, with and without listening; nothing of Films outside Films).
## 2026-11-29 (Films search like Stremio, #344)

- Cause: the films search read the plain Cinemeta address for movies, then series, and showed both in one row (20 movies before any series), under Continue watching and My list. See `ai-backend/DEVLOG.md` for the server side.
- Now `FilmsHomeActivity.search` calls `UtubotStremioClient.search` (`GET /v1/films/search`): one row per result group (Series then Movies for "dexter", then other add-ons'), in the add-on's order, placed above every other row, with the first poster focused and the screen scrolled to the top. The old direct `UtubotFilmsCatalog.search` is removed. Not connected: "Connect your Stremio account in the web settings."
- A title without a poster shows a plain title tile (`FilmsUi.posterCard`) instead of an empty card.
- Tests: `UtubotStremioClientTest` (search rows, not connected); `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug` pass.
- Emulator (x86, 1920x1080, 320 dpi, classic skin, real ai-backend with Stremio's HTTP replaced by the recorded Cinemeta 'dexter' answers; uid nobody, loopback only): `/tmp/utubot-films/shots12/02-dexter-results-no-keyboard.png` (Series first: Dexter, Dexter: Resurrection, Original Sin, New Blood; then Movies), `01-dexter-results.png` (with the keyboard).

## 2026-11-29 (Films poster cards on the real TV, #340)

- Owner photo (TCL, classic skin, real Stremio library): 12 posters in a row, titles broken into fragments, the focused card white with white text, a YouTube Glance popup ("HTTP 400: invalid video id") on a film.
- Size: a poster is now 54% of the card width (`POSTER_WIDTH_SHARE`, was 28%): 7 per row at 1920x1080 / 320 dpi. The poster keeps its size in the focused shelf of the modern skins; a film shelf's row height is the poster's (`ModernVideoCard.posterHeight`).
- Text: classic cards (`VideoCardPresenter.applyPosterText`) show the title on two lines at 14 sp, ellipsized at the end, the subtitle ("Next: S01E05", "40 min left") on its own line at 12 sp; recycled cards of videos get their own sizes back. Modern and hybrid cards (`ModernVideoCard`) show the title on two lines, no scrolling, the subtitle as one line (`CardMetadata.single`).
- Focus: a poster keeps its dark text area and light text; the focus is a 3 dp white ring (classic, `utubot_film_poster` tag) or the ring plus a 1.06 zoom (modern and hybrid), no white card.
- No YouTube features on a film: the cards no longer carry the `utubot_card_video` tag (no Glance, no Summary on Info or long press), `UtubotPanelController.findVideo` ignores film cards, `UtubotFilmCard.hasYouTubeFeatures` is the one rule, the YouTube marks are not drawn on a poster.
- Long-press OK on a poster opens a small menu (`UtubotFilmMenu`): Details, Remove from Continue watching, Mark watched (films only; `UtubotFilmsProgress.markWatched`); the rows are drawn again afterwards.
- Tests: `UtubotFilmMenuTest`, `UtubotPanelControllerTest.aFilmPosterNeverGetsTheGlanceOrSummaryTrigger`; `:common:testStutubotDebugUnitTest`, `:smarttubetv:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug` pass.
- Emulator (x86, 1920x1080, 320 dpi, real ai-backend with Stremio's HTTP replaced by fixtures, 2:3 posters drawn locally, titles such as "Dexter: Resurrection" and "Star Trek: Strange New Worlds"; uid nobody, loopback only): `/tmp/utubot-films/shots10/01-section-long-titles.png`, `02-focused-card-after-8s-no-glance.png` (no Glance after 8 s), `03-long-press-film-menu.png`. Checked on the classic skin only; the modern and hybrid card changes are covered by compilation, not by a screenshot.

## 2026-11-29 (the Stremio add-on catalog rows in Films, #328 part c)

- Source of the categories: the owner's own Stremio add-on collection. The server reads it with the stored auth key (`addonCollectionGet`, stremio-core `APIRequest::AddonCollectionGet`) and serves each add-on's catalog rows (`/v1/films/catalogs`, pages at `/v1/films/catalog`); details in `ai-backend/DEVLOG.md`. Cinemeta's Popular, New and Featured arrive by type, in Stremio's order, followed by any other add-on's catalogs.
- TV: `UtubotFilmsCatalogRows` loads the first page of each row in order, each row drawn as it arrives after the library rows; scrolling to the end of a row asks for the next page by how many posters the TV has (`BrowsePresenter.continueFilmsCatalog`); the search tile closes the section. Rows are kept for five minutes. A failed list says so in one plain line; a row whose add-on does not answer is left out. Details and streams still use the configured stream add-on.
- Tests: `UtubotFilmsCatalogRowsTest`, `UtubotStremioClientTest` (the token on the catalog calls), `BrowsePresenterFilmsEntryTest` (order, paging into the same row).
- Genre filters: the server returns each row's genres and accepts `genre`; the TV shows each catalog's default (a required genre starts on its first option). A genre picker is not built.
## 2026-11-29 (voice search no longer locks the TV microphone, #338)

- Cause (code): every voice entry point started the platform speech service (the Google app / Android System Intelligence) and several never told it to let go. `ModernVoiceSearch` only called `destroy()` (no `cancel()`), had no timeout and was stopped on pause only; `KeywordFilterSettingsPresenter` kept a static `SpeechRecognizer` for good unless a result came; `ChannelHeaderPresenter` created a default `SpeechRecognizer` on every header and never destroyed it; the Films search opened the mic by itself (Instant voice search) and had no stop on destroy. The microphone is then held by the speech service, not by our process, which is why a force stop and an update did not free it. Not reproducible on the emulator (it has no Google speech service); the proof there is that nothing of ours stays a recording client.
- New default for every voice entry point: our own `AudioRecord` (`AudioCapture`, released in a `finally`), a silence gate (`UtubotSilenceGate`: 1.5 s after speech, 7 s of nothing), a hard cap of 15 s for a search phrase, and the server's `POST /v1/speech`. The platform speech service is not started at all. One recording at a time in the process (`UtubotSpeechInput` cancels the earlier one). The mic opens only on a press of a mic button (Instant voice search no longer opens it; the Films search no longer auto-starts). Press again to stop and search.
- The system recognizer (`UtubotSystemRecognizer`, the only place that uses `SpeechRecognizer`) is opt-in: Search settings, Voice engine. It does `cancel()` then `destroy()` on result, error, a 20 s hard timeout and release, and keeps no object between uses. The Describe-by-voice sheet no longer falls back to the system recogniser; it releases the mic when it leaves the window or its window hides.
- Lifecycle stops: modern search (pause, stop, destroy view), Films home (pause, stop, destroy), classic search tags (pause, stop, destroy view), channel header (screen stop), Describe sheet (detach, hidden).
- Setting: the engine moved to a new slot, so every profile starts on the own engine (`SPEECH_RECOGNIZER_UTUBOT`).
- Emulator (x86 TV image, real ai-backend routes, only the speech model call stubbed; no route out): `dumpsys audio` shows a `VOICE_RECOGNITION` client of `dev.utubot.tv` only while listening; recordings ended by the silence gate after 7 s of nothing (14:49:22 to 14:49:29, 14:49:31 to 14:49:38) and by Back within about 2.5 s of the press (14:49:47 to 14:49:49); 0 active recorders before, between and after. The emulator has no microphone signal, so the app answers "no speech" and nothing is uploaded; the server route was proven separately with a real WAV through the real `/v1/speech` (the stub answered, 64 KB received, text returned). The image has no Google speech service, so the original hold cannot be reproduced there.
- Tests: `UtubotSystemRecognizerTest`, `AudioCaptureTest` (release at max, stop, cancel, error, throw, failed open, silence), `UtubotSilenceGateTest`, `UtubotSpeechInputTest` (cancel, one at a time, no platform fallback), `SearchDataTest`.

## 2026-11-29 (Films is a real section of the main browse screen, #328 part b)

- Cause of the second press: the rail item was an "app" (`openSectionApp`) that started `FilmsHomeActivity`; the section page behind it had nothing to show. Now Films is a `TYPE_ROW` section like the YouTube ones: focusing the rail item draws its rows at once (`BrowsePresenter.updateFilmsRows`): Continue watching first, then the library by type (Movies, Series), then a Search tile that opens the films search screen. The rows come from this TV's copy of the server's library (`UtubotFilmsBrowse`), and are drawn again when the no-button sync round changed it; a failed round shows its one plain line.
- A poster (`Video.filmCard`) opens the film details screen; a long press opens no YouTube menu. The section is not cached like the YouTube ones (it is local data). `openSectionApp` and its hooks in both fragments are removed; `UtubotFilmsSection.open` stays for the settings entry.
- Add-on catalog rows are part c.
- Tests: `BrowsePresenterFilmsEntryTest` (rows at once with no activity, their order, a poster opens the details, the search tile, a long press), `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug` pass.
- Emulator (real ai-backend, paired TV, Stremio HTTP fixtures): `/tmp/utubot-films/shots9/b-1-films-focused-rows.png` (one focus on Films shows Continue watching and the library), `b-3b.png` (the search tile). One OK on a poster started `FilmDetailsActivity`.
- Posters are portrait 2:3 cards (`ModernVideoCard.setThumbSize`, `VideoCardPresenter`), without the u·tubot Summary symbol; the rail item has the movie icon (`ModernIcons`). A library card says Film or Series under the title (the stored library has no year).
## 2026-11-29 (uncached Real-Debrid streams as a marked fallback, #330 follow-up)

- The films list asks the add-on for cached streams first (the address still carries `debridoptions=nodownloadlinks`). When fewer than `films_few_streams` (this TV's preference, default 3) come back, a second request without that option adds only the entries Real-Debrid has not cached; when none of the cached streams plays, the same extra request is made then. `UtubotRealDebridClient.streamsWithUncachedFallback`, `uncachedStreamsOrEmpty`, `merge`, `withoutNoDownloadOption`. A failed second request keeps the cached list.
- They come last, marked "Not on Real-Debrid yet: starts a download" (`Stream.isUncached`, the chip in the list and the prefix of `chipsLine`), never "Best" and never chosen by Play, by next/previous episode or by the cuts picker (`firstPlayable` skips them). `sortedFor` ranks cached and uncached separately.
- Choosing one asks first: "Real-Debrid has to download this one first. It plays when the download is ready ... Start the download now, then press it again later." Yes asks the add-on's link once (`startDownload`), which makes Real-Debrid add the torrent; the answer is the downloading video, so nothing plays.
- Progress, checked: Real-Debrid's REST API `GET /rest/1.0/torrents` lists the account's torrents with `status`, `progress` (0-100) and `hash`; the hash is in the add-on's resolve link (`.../resolve/realdebrid/<key>/<hash>/...`), so a progress line is possible with the user's RD token. Not built here: it needs a poll loop and a screen to show it, and nothing in this change could be proved against the real service.
- Tests: `UtubotRealDebridClientTest` (merge, order, marking, threshold, second request, failed second request, option removal, never auto-chosen).
- Known gap: posters are portrait but the browse cards are the 16:9 YouTube cards, so they are cropped.

## 2026-11-29 (Stremio sync with no button, What's new loads, no uncached Real-Debrid streams, #328 part a, #330)

- Sync: the "Sync Stremio" button is gone from the films home. The library is copied from the server when the films home opens and on the settings-sync cycle (unchanged). A failed round now shows one plain line (`UtubotFilmsLibrarySync.Outcome.notice`: not signed in, server not reachable, or try again), never a status code or the address; a round that was not due or an account that is not connected stays silent. The "connect your account" hint only comes from a successful status call that says "not connected".
- What's new, cause: `UpdatesSettingsPresenter.loadChangelogs` subscribed `Observable.fromCallable(...)` with `RxHelper.execute`, which sets no scheduler, so the two `/v1/changelog` requests ran on the main thread and failed with `NetworkOnMainThreadException` before anything left the device (hence no failing request in the backend log). Reproduced on the emulator against the real backend (toast "Couldn't load the version history: NetworkOnMainThreadException"); now `UtubotChangelog.observeBoth` goes through `RxHelper.fromCallable` (io thread, main-thread delivery) and the list loads. Test: `UtubotChangelogTest.observeBoth_readsBothKindsOffTheMainThread`.
- `/v1/me/services/raw` (item 5): nothing in the tree calls it (the #316 client is gone); the 404s come only from TV 0.3.84.
- Uncached Real-Debrid streams (#330): Torrentio marks a link Real-Debrid has not cached `[RD download]`. The suggested add-on address (TV hint, web settings description) is now `https://torrentio.strem.fun/debridoptions=nodownloadlinks|realdebrid={token}`. As a guard `UtubotRealDebridClient.parseStreams` drops such entries and `sortedFor` never ranks one; a "downloading" placeholder address is dropped too. At play time the details screen (and next/previous episode) asks the link where it redirects (`resolvesToPlaceholder`, no redirect followed) and passes a placeholder over to the next stream with "Not cached on Real-Debrid yet, trying the next stream". Tests in `UtubotRealDebridClientTest`.
- Proof: real ai-backend (`create_app`, real auth and routes, paired device token) with only Stremio's HTTP replaced by recorded-shape fixtures; emulator as uid nobody, loopback-only. Screenshots in `/tmp/utubot-films/shots9/`.
## 2026-11-29 (update notice: true notices only, always with Update now, found through the settings long poll, #329)

- Server: every `GET /v1/device/settings` answer (document and `unchanged`) carries `app_channel`, the newest versionCode of `update.json` (`appchannel.channel_code`); a held long poll ends with the document when it changes. `[settings_sync]` is unchanged. Tests in `tests/test_device_settings.py`.
- TV: `UtubotSettingsSync.setChannelListener` hears the number on every answer; `UtubotUpdates.onChannelAnnounced` runs the existing update check at once when it is above the installed versionCode and not the one already checked for (no new loop; deferred while a video plays or a dialog is up).
- No false notice: the offered version must be above the installed versionCode (`AppUpdatePresenter.onUpdateFound` re-checks it; a forced check then says "no update"), and a downloaded file whose own versionCode is not above the installed one is dropped (`UtubotUpdateChecker.onApkDownloaded`: the channel may name a newer release while the file behind the link is the installed build). The "What's new in X" dialog shown once after an update was the notice without an update or a button; it now has a Close button.
- Always actionable: the notice has "Update now" and "Later" (was "Install update" and "Not now"). The Updates menu starts with the same state: "Update available: X. Update now" (starts the install) or "Up to date (version)", from `UtubotUpdateState` compared with the installed versionCode.
- Tests: `UtubotUpdateNoticeTest` (code beats name, file code, announcement rule, menu rule), `UtubotSettingsSyncTest.theAppChannelCodeOnAnyAnswerIsPassedOn`.

## 2026-11-29 (Stremio library sync to the TV, Continue watching as Stremio shows it, one-press Films, #324)

- Cause: the web import only returned the mapped items; nothing was stored on the server and only the TV's own Import button filled the TV. The Continue watching row also used a stricter rule than Stremio's (positions of 30 s or more, nothing for a queued next episode).
- Server keeps the library: table `films_library` (one row per user), written by every web import and by a daily refresh (`[films.stremio] refresh_interval_s`, checked every `refresh_check_s`; a failed refresh keeps the stored copy), served by `GET /v1/films/library` (`connected`, `synced_at`, mapped `items`, `continue`, counts). A connected account that was never read is read on the first GET. Signing in again forgets the stored copy.
- Continue watching rule, copied from stremio-core (`src/types/library/library_item.rs`, `is_in_continue_watching`, and `src/models/continue_watching_preview.rs`): type not `other`, not removed (a removed item that is `temp` counts), `state.timeOffset` above 0; live items out; newest `_mtime` first; cut at `CATALOG_PREVIEW_SIZE` (100). Finishing an episode makes stremio-core call `advance_to_video`: `video_id` becomes the next episode and `timeOffset` is 1 ms, so that series stays with the next episode. `ai-backend/src/utubot/stremio.py` `continue_watching`.
- TV: `UtubotFilmsLibrarySync` copies the server library when the films home opens (a copy younger than a minute is kept) and on the settings-sync cycle (younger than 15 minutes is kept); `UtubotFilmsWatchlist` stores Stremio's list and `resume()` returns it; the cards show a progress bar where Stremio knows the length, the episode label for a series, and nothing for a queued next episode. The Import button is now "Sync Stremio" and forces a server read.
- Films from the main sidebar: one press of OK on the Films rail item already opened the films home in this build (checked on the modern rail on the emulator). The Films page behind the rail item no longer holds an "Open Films" tile (`BrowsePresenter` settings grid mapping is empty), so there is nothing to press a second time. `BrowsePresenterFilmsEntryTest`.
- Real data (owner's account, read-only on the server): 392 library items (115 series, 275 movies, 2 channels), 268 removed, 266 temp, 174 mapped titles. The old rule gave 42 Continue watching titles; Stremio's rule matches 263 items, shown 100 (the cap); the first 10 and the full list are identical to an independent reading of the Rust rule over the raw JSON; 45 of the matches are queued next episodes (1 ms marker).
- Tests: `ai-backend/tests/test_stremio.py` (rule from stremio-shaped fixtures), `test_stremio_routes.py` (persistence, the TV read without Stremio, daily refresh due or not, failed refresh keeps the copy, re-login forgets); `UtubotStremioClientTest`, `UtubotFilmsWatchlistTest`, `UtubotFilmsLibrarySyncTest`, `BrowsePresenterFilmsEntryTest`. Emulator (1920x1080, no route out, mock catalogue and a library server built with the real `build_payload`): `/tmp/utubot-films/shots8/`.
- Not done: the notification part of Stremio's ordering (new-episode notifications re-order and add items; the server does not read the notifications feed); a classic-sidebar emulator run on this build (the classic header click calls the same `openSectionApp`; it opened Films with one OK on the build before this change).

## 2026-11-29 (films player polish: Streams icon, readable stream list, previous/next, #297)

- The Streams button has its own stack icon (`settings_streams`) and the label "Streams", no longer sharing the u·tubot cuts icon.
- The Streams list shows each stream as the detail page's chips line (resolution, codec, bit depth, HDR, audio, channels, source, size) plus the amber note, best first, with the current stream marked, instead of the add-on's raw text.
- Previous/next go to the neighbour episode of a series (`UtubotFilmsCatalog.neighborEpisode`, played from its first sorted stream) and are hidden for a film, which has no neighbour.
- The dead hand-written skip list is gone: `UtubotRealDebridSkips`, its test and settings entry, the developer-presenter row, the strings and `SponsorBlockController.applyHandWrittenSkips`; director's cuts replace it (#295).
- Tests: `UtubotFilmsCatalogTest`, `UtubotRealDebridClientTest` (the chips line), `VideoLoaderControllerTest`; `:common:testStutubotDebugUnitTest` and the `stutubot` debug APK green.

## 2026-11-28 (Stremio import on the TV, #308, checkpoint 1)

- The TV now triggers the import: an **Import Stremio** button on the films home calls the backend's `POST /v1/films/stremio/import`, applies the mapped items to this TV, and shows the counts (watchlist, continue watching, watched, unmapped) in the status line.
- `UtubotStremioClient` (common): the backend's `status` and `import` endpoints, its own OkHttp client with the bearer token and a clean "could not be reached" error that never quotes the backend address.
- `UtubotFilmsWatchlist` (common): the imported titles, resume positions and watched marks on this TV, replacing the whole store on each import. `titles()` gives the distinct IMDb titles for the **My list** row; `resume()` gives the unfinished ones for the **Continue watching** row.
- Films home: a **My list** row (distinct titles, movie or series), the imported resume positions merged into the **Continue watching** row (deduplicated by title), and, when the account is not yet connected, a hint to connect it in the web settings.
- Tests: `UtubotStremioClientTest` against a local fake backend (status flag, the POST import, counts, clean errors); `UtubotFilmsWatchlistTest` with Robolectric (round-trip, distinct titles, resume order, watched marks). `:common:testStutubotDebugUnitTest` green; the `stutubot` debug APK builds.
- Not done: a two-way sync (checkpoint 2).

## 2026-11-28 (Stremio library import, #308, r0)

- The owner's Stremio watch state goes into the u·tubot films store: the watchlist becomes **My list**, where you stopped becomes **Continue watching**, plus watched marks. Import only for now; a two-way sync is a later investigation (`ai/STREMIO_PLAN.md`).
- The server signs in to Stremio (`POST https://api.strem.io/api/login`, corrected from an invented endpoint, see ai-backend/DEVLOG.md), keeps only the returned auth key encrypted in the secret store as `films_stremio_auth`, and never stores, shows or logs the password. The key stays server-side: it is not delivered to the TV and not in the settings schema (D4). The TV reads the store and (checkpoint 1) triggers import through the endpoint.
- Backend: `stremio.py` (login, library read via `datastoreGet`, and the mapping), `stremio_routes.py` (`POST /v1/films/stremio/login`, `POST /v1/films/stremio/import`, `GET /v1/films/stremio/status`), `urlguard.py` (`guarded_request` with a size cap and query merge for the two Stremio hosts), `config.py`/`config.example.toml` (`[films.stremio]`), wired in `app.py`.
- Mapping: a movie becomes one films entry (id = IMDb id, position from `timeOffset`, not watched); a series episode becomes an entry (id = `imdb:season:episode`, watched at ≥ 0.9 or in `watchedAnyway`), and the series also gets a resume entry from its `timeOffset`. A key that is not an IMDb movie or episode is counted as unmapped and shown as a number (D6, D7).
- Web UI: a **Stremio** card on the Settings "Accounts and services" page (its own form, not the generic secret row): sign in with email + password, then an Import button and the counts (watchlist, continue watching, watched, unmapped). The password field is cleared after a successful sign in.
- Tests: `ai-backend/tests/test_stremio.py` (login success/failure, the library read, the mapping of a movie, a series with watched episodes and a resume offset, unmapped keys); `ai-backend/tests/js/settings.test.mjs` (the card signs in, imports and shows the counts; a connected account shows the Import button; a login failure keeps the form and shows the server message). JS suite 27 pass; backend `ruff check`/`ruff format --check` clean.
- Parity: TV + web UI + backend. The browser extension shows no films section (IMDb films, not a YouTube video), so its row is "Not applicable" in the parity matrix, per the contract's "Clients" section.
- Not done: a two-way sync (checkpoint 2).

## 2026-11-28 (films polish: voice search, film settings, titles, subtitles, episodes, #309 items 2-5, 7-9)

- Voice search (2): the films home has a Speak button and opens the mic at once when "Instant voice search" is on (the same `SearchData` setting and `ModernVoiceSearch` as the YouTube search); typing still works.
- Playback settings in film mode (3): `UtubotFilmPlaybackSettings` decides what the "Advanced playback settings" dialog shows over a film. Keep: audio formats (the file's tracks), video zoom, video buffer, audio delay, pitch/speed, sleep timer, auto frame rate, subtitle style/scale/position (new, 9). Hide: video formats list (itags, VP9/AV1 preference), quality presets, the global audio language list, network engine. SponsorBlock, suggestions and remote control were already off for films. `HQDialogController` asks the policy.
- Real languages only (4): the audio language list is hidden over a film; the subtitle picker lists Off, the file's tracks and the internet subtitles that were found, nothing else.
- Titles (5): the player shows the catalogue title ("The Long Voyage (2021)", "Farscape - S01E02 - Episode title") and a second line of chips ("1080p - DTS-HD 5.1 - 11 GB"). `UtubotFilmTitle` parses the file name only as the fallback (SxxEyy, 1x02, year, quality, audio, size); `UtubotFilmTitleTest` has real-world names.
- Subtitles remember (7): `Store.setLast` keeps the last choice globally (off, or on with language and kind; no delay). A film or episode without a choice of its own gets it: off, the file's track of that language, or the best internet subtitle of that language (falls back to the file's track). A title's own choice from #305 still wins.
- Episodes (8): the details screen opens on the current or next unwatched aired episode (`UtubotFilmsCatalog.firstUnwatched`), its season selected, the card focused and scrolled into view.
- Subtitle style (9): the subtitle picker and the playback settings list YouTube's subtitle style, scale and bottom shift (`AppDialogUtil` categories, `PlayerData`), applied by `SubtitleManager` to every track, kept per TV.
- Tests: `UtubotFilmsCatalogTest`, `UtubotSubtitlePickerTest`, `UtubotFilmSubtitlesTest`, `UtubotFilmPlaybackSettingsTest`, `UtubotFilmTitleTest`, `UtubotFilmPlayTest`. Emulator (1920x1080, temporary exported-activity build, not committed): `/tmp/utubot-films/shots7/item2..item9-*.png`.
- Not done: the emulator run did not exercise a remembered choice across two files (the mock file has no subtitle tracks and no backend ran), so item 7 is covered by unit tests only; the player menu offers the style in the playback settings, not as a separate "Subtitle style..." entry.

## 2026-11-28 (Back from the film player left the app, #309 item 6)

- Cause: since #300 the film branch of `ViewManager.startParentView` only popped the player from the stack of screens and returned. The player is a `singleInstance` activity (a task of its own) and the films screens are not in the stack, so nothing brought the details screen back: the player's task closed over the TV home screen.
- Fix: the details screen tells the view manager it started the film (`setFilmParent`); when the film player finishes, `returnToFilmScreen` starts that screen with `NEW_TASK | REORDER_TO_FRONT` (the existing instance, nothing recreated) and the app is not marked as leaving.
- Tests: `ViewManagerFilmReplayTest.backFromAFilmReturnsToItsDetailsScreenAfterOneFilmAndAfterTwo`. Emulator (1920x1080, temporary exported-activity build, not committed): play, Back lands on details; play again, Back, Back lands on the films home (`shots7/item6-back-to-details.png`, `item6-back-to-films-home.png`).

## 2026-11-28 (Continue watching keeps a series after an episode, #309 item 1)

- Cause: `UtubotFilmsProgress.continueWatching()` kept only entries that were not watched (under 90% of the length). Finishing an episode marked its entry watched, and the series had no other entry, so it dropped out of the row. Nothing knew which episode came next.
- Fix: the row is now `continueRow(now)`. A film stays while unfinished and leaves when finished. A series stays after a finished episode and its card is the next aired episode ("Next: S01E02 Title", no progress bar); an unfinished episode is resumed as before. It leaves when its last aired episode is finished, or on long-press (the card removes itself, toast). Watching the title again brings it back (`removeFromContinue` keeps a time stamp, the row ignores it once the title has newer progress).
- The store cannot know the episodes, so the details screen saves the series' episode list (`rememberEpisodes`, prefs `utubot_films_episodes`) when it loads. Episodes now carry the catalogue's `released` date; an episode with no date counts as aired, a future one is skipped. A series finished before this change has no list until its details screen is opened once.
- The details screen opens the row's episode (the next one after a finished episode), with Play set to it.
- Tests: `UtubotFilmsProgressTest` (next episode after finished, season crossing, last aired episode leaves, unfinished episode resumed, remove and come back, finished film leaves, no list leaves). Emulator (1920x1080, mock catalogue with 3 seasons of 6 episodes): `/tmp/utubot-films/shots7/item1-*.png`.
- Not done: the row cannot show a next episode for a series whose details screen was never opened after this change.

## 2026-11-28 (working badge over films, #306)

- Cause: the badge was skipped for `PlaybackActivity` only. `AppDialogActivity` (streams, subtitles, cuts pickers) is another activity, so it got its own badge while a film was behind it. And the count included requests nobody waits for. On the emulator, during one film the backend saw `GET /v1/videos/<film id>/cuts` six times (the cut follower and `refreshCuts` on every player start, counted), plus `GET /v1/films/subtitles` and the subtitle file (already `quiet`). Other counted background calls: the cut request poll (`UtubotCutFollower`, `UtubotCutNotices`), caption fetch and upload, remote caption bytes, inbox read/dismiss. Also `UtubotClient` ended a request it never began when the client was quiet (caption bytes, `executeResponse`), which could take a count from a real request.
- Fix: `UtubotClient.background()` (not counted, failures still reported) used by the cut follower and notices, `refreshCuts`, caption follower fetch, caption upload and remote tracks, and inbox marks. begin and end now go through one pair of helpers so they always match. `UtubotBadgePolicy` hides the badge while `UtubotUiHost.isPlayerScreen()` (the player and dialogs over it, the flag is not changed by dialogs). The show delay is 600 ms (was 300).
- Tests: `UtubotBadgePolicyTest`, `UtubotClientTest.onlyAForegroundRequestIsCountedAsBusy`. Emulator (1920x1080): `/tmp/utubot-films/shots6/stream-picker-no-badge.png` (film playing, Streams picker open, nothing top right).
- Not done: foreground requests during a film (a cut the user asked for) show nothing now; their result arrives as the existing cut notice.

## 2026-11-28 (second film play stuck, #300)

- Cause: `ViewManager.startParentView` returned early for the film player (PR #296) and so never popped the player from the stack of screens. After the first film the stack still ended with `PlaybackActivity`, so `startView(PlaybackView)` for the next film took the player for the screen on top (`getTopView() == viewClass` while the app is in the foreground) and returned without starting anything. The details screen's Play did nothing until the app was quit. Evidence on the emulator (1920x1080): the second Play logged only `UtubotFilmDetails: Chosen stream` and no `ViewManager: Launching activity: PlaybackActivity`, and the top activity stayed the details screen.
- Fix: the film branch pops the player (`removeTopActivity`) before it returns; the skip in `startView` now logs `View ... is on top already`.
- Tests: `ViewManagerFilmReplayTest` (two films in a row: the player is off the stack after each). Emulator: first play, Back, another episode plays (`shots5/second-play.png`).

## 2026-11-28 (crash reports and player logs, #301)

- The TV records the player's events in a bounded ring in memory (`UtubotPlayerLog`: 512 events, a small object each, nothing formatted or written on the player's threads). A background thread appends them, redacted, to `files/utubot_player_log/events.log` (256 KB, 3 files, rotated) on a crash, on an error, when playback pauses, stops or ends, and every 5 minutes if something is new. Events: stream open and the film's chosen format, video format and decoder, player state (buffering, ready, ended), seek, track and subtitle changes, errors, Back, activity lifecycle.
- Crashes were already written by `AppExits.recordCrash` (stack, device, settings) and the system's ANR and kill records are read at the next start; a crash now also carries the screen and the last 60 events and flushes the log. New: `AnrWatchdog` (a daemon thread posts a flag to the main thread every 5 s and sleeps; a flag not set a period later records the main thread's stack once as an `anr` failure, never while the app is in the background).
- `ReportUploader` sends the new failures and the event files to `POST /v1/device/reports` (gzip), redacted on the TV first (`ReportRedaction`: URL query, user info and opaque path segments, token/key/secret values, bearer and device tokens, the TV's own Real-Debrid token, device token and add-on address, then `Scrubber`). Only while nothing plays: a minute after start, 30 s after the player closes, every 6 hours; doubling wait after a failure; confirmed files are deleted. Backend: `devicereports.py`, table `device_reports`, retention `[reports]`, `utubot reports list|show`, `reports` counts in `GET /v1/status` and a card on the web home. Contract: `ai/CONTRACT.md`.
- Crash risks fixed in the direct-stream path: `openMediaSource` on a released player (NPE), `openProgressiveUrl` and `loadFilm` with no address (`Uri.parse(null)`), `releasePlayer` only caught one exception type, `onTracksChanged` read the format of an empty selection, `PlaybackActivity.onKeyDown` used the fragment before it existed; swallowed exceptions in `MainApplication` are logged.
- Tests: `ReportRedactionTest`, `UtubotPlayerLogTest` (ring bounds, rotation caps, redaction, delete after upload), `ReportUploaderTest`, `AppExitsTest` (crash carries events and flushes), `ai-backend/tests/test_device_reports.py` (upload, limits, retention by age and size, counts, status, CLI).
- Not done: the stream-address redaction is by pattern, so a secret in an unusual shape (a short opaque path segment) is not caught unless it is the TV's own token or add-on address; the log level is on or off in code (no setting yet, so no new settings key); the browser extension has no player log.
## 2026-11-28 (clock and remaining time toggle for films, #300)

- The corner clock with the hourglass end time and the "Remaining" line under the seek bar are off by default over a film. A new Clock button in the player's second row (built-in flavor, film and YouTube) turns them on and off and says so in a toast. `UtubotClockPolicy` holds the rule: over a film the choice is `UtubotSettings.isFilmClockEnabled` (`films_clock`, default off, per TV, in `DEVICE_ONLY` of `test_settings_schema.py`); over a YouTube video the button flips the player's own global clock and end-time settings, so the two choices never touch each other. The line under the seek bar of a film shows only with the film's clock on, then as the player's Remaining / End time setting says.
- Hooks: `PlaybackFragment` (corner visibility follows the policy, re-applied on a new video and from `updateEndingTime`), `PlaybackTransportRowPresenter` (`refreshEndingTime`, the label check), `VideoPlayerGlue` (the action, `refreshTimeLine`), `UtubotClockController` registered after the streams controller.
- Tests: `UtubotClockPolicyTest` (a film starts off whatever YouTube is set to; one choice per kind; a video follows the player). Emulator (1920x1080): `shots5/clock-menu-off.png` (film, default), `shots5/clock-menu-on.png` (after the button).
- Not done: a distinct icon per state (the clock icon is the same on and off; the toast says which).
## 2026-11-28 (film subtitles: one picker, subtitles from the internet, delay, #300)

- Over a film the CC button is replaced by a "Subtitles" button (`UtubotFilmSubtitlesController`). Its picker lists Off, the file's own tracks (the viewer's language first, then English) and the subtitles from the internet (the viewer's language, then English; best release match first, marked "best match"). The TV asks the backend (`GET /v1/films/subtitles`), which holds the one add-on client and cache (see `ai-backend/DEVLOG.md`); the TV never talks to OpenSubtitles.
- A subtitle from the internet is downloaded (WebVTT, `cache/utubot_film_subtitles/<release id>/`) and side-loaded: `ExoPlayerController.setFilmSubtitle` merges a `SingleSampleMediaSource` with the film's source and opens it again at the same position (`prepare(source, false, false)`, the way the HQ captions of a video are added), then selects the track. Its track id starts with `utubot:film:` so `TrackSelectorManager` picks it by id: by language it matched the file's English track.
- Delay: the picker's second list (-5 s to +5 s). It shifts the cues of the TV's copy (`UtubotFilmSubtitles.shiftVtt`, a file per delay) and reopens the source at the same position.
- The choice (off, a file track, or an internet subtitle with its delay) is kept per title (`UtubotFilmSubtitles.Store`, prefs `utubot_film_subtitles`) and applied when the tracks are there (`onVideoLoaded`). Checked on the emulator: leaving and playing again put the same subtitle back.
- Tests: `UtubotSubtitlePickerTest` (order, best match, language codes, the entry in use), `UtubotFilmSubtitlesTest` (list parsing, shift, choice storage), backend tests (see `ai-backend/DEVLOG.md`). Screenshots at 1920x1080 in `/tmp/utubot-films/shots5/` (`picker-list2.png`, `picker-after-select.png`, `picker-delay-applied.png`).
- Not done: the delay applies to subtitles from the internet only (ExoPlayer 2.10 has no offset for the file's own text tracks); no automatic pick of an internet subtitle when the file has none in the viewer's language; PGS and other picture subtitles of the file show as the player renders them (not checked); the cut's use of the file's embedded text (#298) is unchanged.

## 2026-11-28 (director's cuts for films and episodes, #295)

- A film or an episode in the main player now has the cut actions of a YouTube video: the player's "Director's cut..." button (the picker with the presets, "Skim the film" (#207), "Describe the cut..." for a typed description or the phone, by voice), and a new "Cuts" button next to Play on the details screen, which opens the same picker for the best stream (a ready cut starts the film with it). Finished cuts skip their ranges in the player through the existing cut playback (seek bar dims, skip toast, scissors on the clock). Resume and watched marks are unchanged.
- The film's backend id is no longer `utubot-film:<progress id>`: `UtubotFilmPlay.videoId()` is `f` plus ten hex digits of the SHA-256 of `sourceKey|releaseKey`, the same id the backend derives (`film_video_id`). A cut, the cut choice and the subtitles are therefore per release (stream file); the resume position stays per title. All cut code keeps working on `Video.videoId` unchanged.
- The TV states the release with the video facts (`VideoMeta.film`, query parameters of `UtubotClient.cutUrl`): source key, release key, release length (the player's, else the last length this title was seen at, else the catalogue runtime on the details screen), file name, size, frame rate (`ExoPlayerController.onDecoderInputFormatChanged`), the viewer's subtitle language (`PlayerData`) and the poster. The stream address is never sent. `UtubotManager.followCuts` keeps a film's meta so the follower's fetches carry it.
- A film cut applies within 30 s of the length it was built for (`UtubotCutSkipper.FILM_TOLERANCE_MS`, the backend's `[films] apply_tolerance_ms`), not 2 s: the release is already in the id, and subtitle sync is not frame exact. The "No cut for this film yet" message is gone.
- Backend, phone page: see `ai-backend/DEVLOG.md` and `ai/CONTRACT.md` ("Cuts of films and episodes"). The queue card and the cut sheet show the film's title and poster and no YouTube link.
- Tests: `UtubotFilmPlayTest` (the id vector shared with the backend test, the meta), `UtubotCutsClientTest` (a film cut request names its release and nothing about the viewer; the list carries it; a YouTube video sends none), `UtubotCutSkipperTest` (film tolerance), `UtubotFilmsCatalogTest` (runtime), `VideoLoaderControllerTest`. Emulator (1920x1080, uid nobody, DNS to 127.0.0.1, loopback-only iptables owner rule removed afterwards, the real backend with a mock cut model and `scripts/emulator_mock_films.py` as the subtitles add-on, a temporary exported-activity build that is not committed): screenshots in `/tmp/utubot-films/shots4/`.
- Review fixes: on a film the picker lists only film-fitting presets (the server drops "No filler", "Just the answer", "Only the demo" for a film id, so phone and web match; a hidden preset is refused), hides "Transcribe with u·tubot" (nothing to transcribe: the subtitles are the transcript; `force` is ignored for films), and a failed film preset says "Pick another stream" instead of "Retry" (the subtitle timing is the stream's).
- Not done: the fallback from the file's embedded subtitle tracks. The server accepts them (`POST /v1/videos/{id}/captions/client` for a film id, tested) and uses them before the add-on, but ExoPlayer 2.10 hands the TV only the cues it renders, not the track's text, so the TV does not upload them yet (issue #298). Watched mode and scene labels for films (#88 later stages) and generated transitions (#89) are out of scope.

## 2026-11-28 (films in the main player, #294, #293)

- Films and episodes now play in the main player (PlaybackFragment, VideoLoaderController, ExoPlayerController) with all its controls: seek bar, speed, audio tracks (HQ button, "Audio formats"), subtitle tracks (CC button, the file's embedded tracks), the OSD look. `RealDebridFilmsActivity` is gone; Play on the details screen calls `PlaybackPresenter.openVideo(Video.fromFilm(UtubotFilmPlay))`.
- `Video.film` (`UtubotFilmPlay`) marks a direct-stream video; its id is `utubot-film:<progress id>`, never a YouTube id. `VideoLoaderController.loadFilm` skips the format fetch and opens the file with `openProgressiveUrl`; the #291 format log is kept (`Chosen stream`, `Film video format`).
- OSD: like, dislike, subscribe, channel, comments/chat, queue, segment blocker, search, share, add to playlist and info are hidden; a "Streams" button lists the title's other streams and switches at the same position. The cuts button stays (it says "No cut for this film yet").
- Resume and watched marks: `VideoStateController` writes `UtubotFilmsProgress` (never the YouTube history); the end of the film closes the player and the details screen shows Resume or the watched mark. Back from the player lands on the details screen.
- For the director's cuts follow-up the film carries `sourceKind` film, `sourceKey` `imdb:tt…` (`imdb:tt…:S1E2` for an episode), `releaseKey` (stream name and size) and `releaseDurationMs` (set when the player knows the length); names match `ai-backend/src/utubot/cuts.py` `source_ref`.
- #293: a click on the Films item of the legacy sidebar (`BrowseFragment`) opens Films at once, like the modern rail already did. The overlay Retry went away with the old player.
- The developer entry's "List streams" now opens the details screen of the IMDb id; the hand-written skip list is no longer applied (dead setting, removed in the #297 polish).
- Tests: `UtubotFilmPlayTest`, `VideoLoaderControllerTest.aFilmOpensItsStreamDirectly`, `UtubotFilmsDeveloperPresenterTest`. Emulator (1920x1080, mock add-on, MKV with two audio and two subtitle tracks): screenshots in `/tmp/utubot-films/shots3/`.
- Not done: the cut picker for films (follow-up), skip list for films, a distinct icon for the Streams button (shares the u·tubot icon), chips in the Streams list (plain text rows).

## 2026-11-27 (films UI review fixes, #290)

- Home: only the poster frame zooms (the title and year stay on the row baseline), clipped to the ring's rounded corners; the card keeps its padding unclipped so the zoom is not cut at the left and top. Cards are 96x144 dp with 16 sp titles (one line) and 14 sp year and chips. The header and search sit on one line, so two full rows fit at 1920x1080. While a row loads it shows grey placeholder cards; a failed row shows a plain sentence and a focusable Retry button (the exception stays in the log). With "Continue watching" the first focus is its first card; its film cards say how much is left ("1 h 12 min left"). Search results say "Film" or "Series" under the title.
- Details: stream rows are the same full width, no zoom (ring only), chips wrap onto a second line when the width runs out (`FilmsUi.ChipFlow`). A film lists its streams beside the poster, under Play; a series keeps them under the episodes. Season buttons say "Season N"; an episode card drops a repeated "Episode N:" (`Episode.shortTitle`), the selected card has white text and its progress bar sits on the card's bottom edge. Watched ticks and progress bars are white or the accent colour; amber is for warnings only. Loading shows placeholder bars; a failure shows a sentence and Retry.
- Player: the stream overlay uses the same chip rows (Best chip, amber notes) on an 85% black panel that also holds the hint ("6 streams. Up and down to choose, OK to play"); the list scrolls.
- `UtubotFilmFormat`: a Dolby Vision profile 5 stream never gets an HDR10 chip or layer, even when the name says "DV | HDR" (test `dolbyVisionProfile5NeverGetsAnHdr10Chip`).
- Main sidebar: a Films entry (id 28, past Inbox, before Settings; `UtubotFilmsSection`). Its grid has one "Open Films" tile; with the developer entry off it says where to turn it on. The stream-addon message now names the web settings (Accounts and services) as well as Settings, Updates, Films developer entry.
- Tests: `UtubotFilmFormatTest`, `UtubotFilmsProgressTest` (time left), `UtubotFilmsCatalogTest` (episode title). Screenshots at 1920x1080 from the emulator (DNS pointed at 127.0.0.1, mock `scripts/emulator_mock_films.py`, a temporary exported-activity build that is not committed).
- Not done: the rail's OK key moves the focus to the "Open Films" tile instead of opening Films at once (the tile opens it); the player overlay shows a plain failure message without a Retry button.

## 2026-11-27 (films browse UI, #290)

- Films home (`FilmsHomeActivity`): search field and rows of posters (Continue watching, Popular films, Trending films, Popular series), D-pad focus with the white ring and slight zoom of the YouTube home, title and year under each poster. Details (`FilmDetailsActivity`): backdrop, poster, year, runtime, rating, plot, a big Play / Resume button, the season and episode pickers of a series, and the stream picker with quality, codec, bit depth, HDR / Dolby Vision, audio, source and size as chips, best stream first, with an amber note for streams this TV shows reduced or not in colour (#289). Back goes player, details, home, then to where the films were opened from; it never quits the app.
- Data: `UtubotFilmsCatalog` reads a Stremio catalogue (default Cinemeta, the `films_catalog_url` pref overrides it) for lists, search and details; `UtubotRealDebridClient.streams(type, id)` also asks for one episode (`tt0000000:season:episode`). `UtubotFilmsProgress` keeps resume positions per film or episode on the TV (a title past 90% is watched, under 30 s is not resumed); the player saves every 15 s and on pause.
- Entry: Settings, Updates, Films (developer), "Browse films" (the old "List streams" stays for the skip-list test).
- Emulator check: `scripts/emulator_mock_films.py` stands in for the catalogue and the add-on (posters generated, one local test video); the emulator ran with `-dns-server 127.0.0.1` so nothing left the host.
- Tests: `UtubotFilmsCatalogTest`, `UtubotFilmsProgressTest`.
- Not done: a Films entry on the main home (only the developer entry opens it), no Fable UI review yet, the player keeps its plain stream list overlay.

## 2026-11-27 (films player: Back and colour, #289)

- Back on the film screen (`UtubotFilmsKeys`): with the stream list up while a stream plays, Back closes the list and playback goes on; the next Back leaves the screen, like the YouTube player. OK, the D-pad and Menu bring the list back. Starting a stream hides the list. The Back release is consumed so the activity default never runs a second time.
- Format (`UtubotFilmFormat`): codec, bit depth, HDR10 / HDR10+ / HLG / Dolby Vision, Dolby Vision profile (5, 7, 8), audio, channels and source are read from the stream name. The list shows them as chips with a note ("Dolby Vision 5: wrong colours on this TV", "Plays as HDR10 on this TV"). `UtubotFilmDevice` asks MediaCodecList for the HEVC, AVC, AV1 and Dolby Vision decoders and the display for HDR. Streams are sorted full colour, then reduced, then not in colour (Dolby Vision 5 without a Dolby Vision decoder, a codec the TV cannot decode), then by height and size.
- Logging: the TV capabilities, the chosen stream's parsed format and verdict, and from the player the video format (mime, codecs, size, colour space/transfer/range) and the decoder name (tag `UtubotRealDebridFilms`, never an address).
- Black and white picture: not reproduced (no TV). Findings: ExoPlayer 2.10.6 has no Dolby Vision to HEVC fallback and the Matroska extractor plays a Dolby Vision file as plain HEVC, so a profile 5 file (no HDR10 layer, IPT colour) on a TV without a Dolby Vision decoder shows wrong or grey colours; the film screen did not log or show the format. Profiles 7/8 are fine as HDR10. Sorting these last is the fix in this PR; the owner's log line will name the stream's format if it happens again.
- Tests: `UtubotFilmsKeysTest`, `UtubotFilmFormatTest` (parsing, verdicts, sort order).
- Not done: a Dolby Vision to HEVC decoder fallback for MP4 `dvh1` streams (needs a Dolby Vision test TV).

## 2026-11-27 (secrets in the web settings, plan checkpoint 6, #276)

- The Settings page has "Accounts and services": Real-Debrid token and stream add-on address, write-only (set, last 4 characters or host, which TVs got it). The server keeps them AES-256-GCM encrypted; the TV fetches them (`GET /v1/device/secrets`) into the same entries the films developer entry already reads (`getFilmsRealDebridToken`, `getFilmsAddonUrl`), so nothing is typed. A removal on the web removes only what the server gave that TV.
- D2: a TV that holds a token the server does not have asks once ("Keep this Real-Debrid token on your server so your other TVs get it?", `UtubotSecretOffer`); "Not now" is remembered, "Keep it on my server" sends it once (`PUT /v1/device/secrets/{name}`, the server's value wins on a clash). Nothing is sent without the answer.
- Not done: the TV keeps the values in its private preferences, not wrapped with an Android Keystore key; the IMDb part of #276 (decision D4).
- Tests: `UtubotSettingsSyncTest` (fetch once per revision, removal, offer, decline, accept sends once, 503 and old server leave the TV alone), `settings.test.mjs` (write-only section), `ai-backend/tests/test_secrets.py`.

## 2026-11-27 (per-TV settings, speed and the update switch, web settings plan checkpoint 5)

- Schema 2 (`ai/settings/schema.json`): six keys join the sync: `updates.checks` (user value, a TV may override), and the per-TV `ai.auto_scroll_speed`, `ai.cut_jump`, `updates.interval_minutes`, `updates.development_mode`, `browse.refresh_minutes`. They are `since: 2`, so an app on schema 1 never sees them and the web page says "update the app". The numeric choices are enums with the exact values the app accepts, so the web cannot save a value the TV would refuse.
- `UtubotSettingsSync` syncs the 14 keys. A TV that synced before this app (state without a schema number) sends one `initial` post with `from_schema: 1` and only the six new keys: values it chose win, the old keys stay base-checked; the copy `utubot_settings_pre_sync` gains the new keys first. Nothing the TV had is lost (test `aTvThatSyncedBeforeTheNewKeysKeepsItsOwnValuesForThem`).
- Long poll: `UtubotSettingsSyncRunner` keeps one `GET /v1/device/settings?have=&wait_ms=20000` open on its own thread while the app is in front; a change on the web answers it, the runner runs a normal round at once (a local change is never queued behind it). A server that answers at once (older, or the switch off) is noticed by the time the request took and the 30 s timer stays.
- `updates.checks`: new pref `update_checks` (default on). `UtubotUpdateSchedule` takes a gate; while it is closed no automatic check is made (it only looks at the gate every 5 minutes) and "Check for updates" by hand always works. Settings, Updates gets the switch "Check for u·tubot updates"; the shared checker's own "Notify about updates" still applies on top.
- Web: the TV tab has the per-TV group ("This TV only"), "Copy from another TV" (stages only the keys a TV may own that differ; review, then Save) and a note for a TV whose app is older. My settings no longer lists a key that belongs to one TV.
- Tests: `UtubotSettingsSyncTest` (new keys, outbox, schema upgrade, long poll results), `UtubotSettingsSchemaTest` (kinds, `since`, every numeric choice equals the setter's set), `UtubotUpdateScheduleTest` (gate), `settings.test.mjs`. Screenshots `25` to `28` in `docs/screenshots/webui/` (390 px).
- Not done: voice and caption-storage rows of the plan (voice has its own page; no TV report yet), the mock backend's settings routes and the emulator run, the live frame (checkpoint 7), the measured "web to TV under 3 s" on the owner's TV.

## 2026-11-27 (TV settings sync, web settings plan checkpoint 3)

- `UtubotSettingsSync` keeps the eight AI switches of the AI features screen (assess, mark only, answer in menu, summary panel, summary delay, auto captions, apply ready cuts, assess wait) in step with `GET/POST /v1/device/settings`. Features still read `UtubotSettings`; the sync pulls values in and sends the user's own changes. No network on the main thread; `UtubotSettingsSyncRunner` schedules it (start, app back in front, a settings screen opens, 0.5 s after a local change, every 30 s while in front, backoff 30 s to 10 min on errors) through a quiet `UtubotClient` (no working indicator, no ledger reports).
- First sync: a copy of the eight values goes to `utubot_settings_pre_sync` (`restorePreSyncValues`, no menu entry yet), then the TV sends all its values with `initial: true`; the server keeps each differing one as this TV's own value, so nothing on the screen changes. A local change is applied at once and kept in an outbox (newest value per key, revision of the first unsent change) that survives a restart; a `superseded` answer applies the server value and shows one message.
- Server down, 404 (feature off: the sync stops until the connection changes), 401, timeout or bad JSON leave every value as it was. The AI features screen gets a first row: "Synced with <host>, 2 min ago" or "Not synced: the server does not answer. Changes are kept on this TV." (nothing when the server has no web settings).
- The summary delay accepts any value from 0 to 10000 ms (the web page can set one that is not among the four choices; the screen shows "Custom (700 ms)").
- Tests: `UtubotSettingsSyncTest` (T3, fake server: first sync N of N values, copy and restore, pull to getter and panel listener, local change before any network call, 50 offline changes make one upload, outbox after restart, superseded, down/404/401/500/bad JSON, wrong type and range ignored), `UtubotSettingsSchemaTest` (T1: every `KEY_*` is a schema `tv_pref` or on the device-only list; the synced table equals the schema), `UtubotPanelSettingsTest` (any delay in range).
- Not done: the emulator run against the mock backend (the mock has no settings route yet), the schema as an app asset (a table in code, checked against the file by a test), phase 2 keys.

## 2026-11-27 (web settings: the Settings page, plan checkpoint 4)

- New page `#/settings` (`web/ui/js/pages/settings.js`), drawn from `GET /v1/settings/schema`: groups, search by title, description or key, a control per type, "Default: ..." with Reset, staged changes with a "Review N changes" bar (old -> new, Save, Discard, a spoken confirmation for keys with `confirm`), a tab per TV (own values marked, "Use my default", "Use for all my TVs", app version, last sync) and a History tab. A 409 reloads and keeps the staged changes that still differ. Chips per TV ("Applied on ..., 12 s ago", "Waiting for ...", "... has its own value", "cannot sync yet (update the app)") move without a reload (status poll every 5 s while the page is shown). Rows have stable links (`#/settings/ai.summary_panel`).
- Shown only when the server has `features.settings_sync`; the old "TV settings" card on TVs becomes a link to the page (it stays when the switch is off, and on the admin user page). Models and prompts link to their own pages.
- Fix found while building it: a TV's own value keeps its own revision, so a later web change of the default no longer shows as waiting on that TV or supersedes its change.
- Tests: `tests/js/settings.test.mjs` (search, staging, review, discard, 409, chips, History, tabs); `webui_demo.py` seeds two TVs (one in step, one off for 3 days with an own value and waiting changes) and about 13 history rows; `capture.cjs` gains the two pages.
- Not done: the per-TV "Copy all settings from another TV", the long poll (checkpoint 5), the MVP acceptance on the owner's TV.
## 2026-11-27 (web settings review fixes)

- Status, history, a TV's document and its `PUT` answer 403 to a paired TV's token (they are browser routes; a TV could read and change its siblings).
- First sync: only a value flagged `user_set` skips the `base_rev` check; an untouched default is base-checked, so it cannot replace a newer web value (D1). Tests for both.
- A TV's `report` is reduced to at most 20 short scalar entries before it is stored (it was cut at 2000 characters and then failed to parse, which broke `/v1/me/settings/status`); the POST body is read with a size cap (413).
- A change for a key without `device_override` is `not_remote`.
- `summary_delay_ms` default 1800: only the old "TV settings" card of the web UI showed the value (as a default); the TV, the extension and the API never acted on it. No change needed when sync is off.

## 2026-11-27 (web settings plan checkpoints 1 and 2: schema, device channel)

- `ai/settings/schema.json` (38 keys, `schema_version` 1) is the one list of settings; `settingsschema.py` loads and validates it, `GET /v1/settings/schema` serves it, the wheel packs it as `utubot/settings_schema.json`.
- `devicesettings.py`: per-key revisions (`settings_rev`), a TV's own values (`settings_values`), `device_settings_state`, `settings_audit` (180 days, 5,000 rows per user), and the routes `GET/POST /v1/device/settings`, `GET /v1/me/settings/status`, `GET /v1/me/settings/history`, `GET/PUT /v1/me/devices/{id}/settings`. The document `PUT` takes dotted keys and now records every changed key in the audit; the document gains `values`.
- Off by default (`[settings_sync] enabled`): routes 404, `/v1/me` and the document unchanged. All tables are new (`CREATE TABLE IF NOT EXISTS`); `test_a_database_from_before_opens_with_its_data` opens an old file.
- First sync keeps the TV's values: every differing key becomes that TV's own value (`via: migration`); test `test_first_sync_keeps_what_the_tv_has`.
- `tv.summary_delay_ms` now defaults to 1800 (the TV's value); it never had an effect before. The `mark_only` finding is in the contract: only the TV acts on it.
- Not covered: changes through `PUT /v1/me/policy` and the old prompt-default calls do not write the audit or the per-key revision (the version still rises). The Settings page uses the document `PUT`.
- Tests: `test_settings_schema.py` (T1, including a check that every `KEY_*` of `UtubotSettings` is classified), `test_device_settings.py` (T2).

## 2026-11-27 (cut-ready question shows its text over a playing video, issue #274)

- The "Director's cut ready" question is the first row of the dialog: a disabled button carrying the whole question, then "Play the cut now" and "Not now".
  It is also passed as the dialog title for skins that show one. Focus lands on "Play the cut now". (The title alone is hidden over a playing video, and the old
  long-text row only showed its text after opening it.)
- While a video plays, the question is a long toast ("Open the video menu to play it.") instead of a modal; the cut stays in the picker and Processed.
  The modal stays for browsing. Strings in `utubot_strings.xml` (only the values/ locale has these keys, so no translation update).
- Tests: `UtubotCutNoticesTest` checks the question is the first, disabled row, the Yes/No order, the toast while playing and the Yes path while browsing.
  `UtubotCutQuestionRowTest` (smarttubetv) runs the real `AppPreferenceManager.createButtonPreference` on a disabled question row. TV-only; the
  extension's cut notice (`cut-ready-elsewhere` in `ai/BROWSER_EXTENSION_PLAN.md`) already shows its own text.

## 2026-11-27 (TV Inbox next and previous, issue #223)

- From an opened Inbox result on the TV, media next/previous or channel down/up opens the neighbouring result in the Inbox's order (newest
  first) and marks it read. A summary or an answer replaces the view; a cut or a caption result closes it and opens the video. At the ends
  the key does nothing. No on-screen hint yet, and the player itself has no next/previous for Inbox results (the view is the browse screen's).
- `UtubotInboxNavigation` (pure: key to step, neighbour in the group's order, ids to mark read) and `UtubotPanelController.stepInbox`.
  The Inbox tiles are copied when the result opens (a refresh that drops the group keeps the order), and the key is used only when a
  neighbour exists. Tests: `UtubotInboxNavigationTest`, `UtubotPanelControllerTest` (key routing, ends, dropped group). The extension has no next/previous yet: row `inbox-next-prev` in `ai/BROWSER_EXTENSION_PLAN.md`.

## 2026-11-27 (caption storage in Settings, issue #39)

- Settings, u·tubot gains "Caption storage": size, videos and tracks, a warning past 200 MiB, and Delete old captions (30 days, 90 days,
  1 year, all) behind a confirmation. This is the only place captions are removed; the store still never evicts or replaces a track by itself.
- `UtubotCaptionStore` gains `usage()`, `deleteOlderThan(cutoff)` and `deleteAll()`: they count only valid non-empty `.vtt` files, drop the
  deleted languages from `index.json`, and remove a video folder once it has no track. Tests cover the counts, the age cutoff, the index
  update and the empty folder.
## 2026-11-27 (no-filler strength and removed-time breakdown, issue #102)

- "No filler · Tight" is a second removal preset: it also cuts tangents, repeated points, examples that only illustrate something
  already said, Q&A answers that repeat the question, and long thank-yous. On a video longer than `[cuts] tight_suggest_after_s`
  (30 min by default) the backend lists it first and marks it (`presets[].suggested`, `suggested_preset`); the TV picker appends
  " (suggested)" and the web cut sheet marks its chip. The suggestion never builds or applies a cut by itself.
- A ready no-filler cut's summary now names the largest removed categories ("Removed 9:40: tangents 5:10, repetition 3:00, plugs
  1:30"), scaled to the time actually removed; without a model breakdown it keeps the old line. `ai/CONTRACT.md`, the extension
  parity matrix and `ai/APP_INTEGRATION.md` are updated.
- Tests: backend cuts API/service/summary, the cut bench fixture with light and tight requests, the TV parser suggestion fields;
  the full common suite is green (1969 tests). No test contacts YouTube.

## 2026-11-27 (live server without models, voice plan checkpoint 2, issue #181)

- New `realtime/` (Go, `utubot-rt`): the control channel of `ai/VOICE_CONTROL_PLAN.md` 2.3 with the backend check, focus store, target choice, typed
  `say` through the phrase matcher, `command` / `ack` / expiry / confirmation, several devices, offline answers, limits, statistics. No model, no
  microphone, nothing deployed (evrenesat/evreniops#250). Details and numbers in `realtime/DEVLOG.md`: 56 socket tests, server's own time p50
  0.008 ms and p99 0.08 ms on loopback against a 20 ms budget.
- `ai/CONTRACT.md` gains "Live server"; CI gains the `realtime` job (Go 1.27.4, race tests, the benchmark as a gate) and `scripts/utubot_ci_changes.py`
  classifies `realtime/` (it no longer counts as an app change); the plan's status line and the live-server row of 2.5 are updated.

## 2026-11-27 (tablet on-device flow, takeover of #237, issue #218)

- Rebase onto main was already clean (#225 web admin and #196 voice are in the base). The tablet menu entry now reads "Describe the cut…" (the TV keeps "Describe on phone…"); "Describe by voice…" is the same on both.
- The touch sheet puts the cursor in the description field and raises the keyboard; the two browser opens share `UtubotWebAdmin.openInBrowser` instead of two copies; the pairing dialog's "Open in browser" shows on touch devices only (the TV keeps the code flow). `temp/pr-body-r2.md` removed from the tree.

## 2026-11-27 (describe by voice on the TV, issue #176, takeover fixes)

- The capture asked the recorder for 50 milliseconds (seconds passed as milliseconds), ran on the main thread (UI freeze, network on the main
  thread) and could not be stopped early. `UtubotSpeechInput` now runs the capture and the upload on a worker thread, passes milliseconds, and the
  sheet has a Stop tap that keeps what was heard; a silent recording says "no speech" instead of falling back to the system recogniser.
- The RECORD_AUDIO result comes through `MotherActivity.addOnPermissions` (it never reached `onActivityResult`); the view re-registers its
  activity-result hook posted, since re-adding inside the activity's loop threw a ConcurrentModificationException.
- Dropped the per-device 3 s probe (the owner had to speak through a dozen silent probes before the real recording).
- `ai/CONTRACT.md` keeps the phone's `recording.webm` / `.m4a` wording and adds the TV's `.wav` and the `language` field; whitespace damage in
  the docs and `config.example.toml` reverted. Tests: `UtubotSpeechInputTest` (fake capture, loopback backend), `UtubotSpeechProbeTest`.

## 2026-11-26 (cut description on the tablet, issue #218)

- The cut-request sheet (`UtubotCutQrView`) is on-device on touch devices: `Helpers.isTouchSupported` routes tablets to a text field for the description, an "Open cut sheet" button that opens the request's page (`cutRequestUrl`, `<base>/cuts/<id>`) in the browser and a "Build" button that sends the typed description (`UtubotClient.fillCutRequest` / `UtubotManager.fillCutRequestObserve`, `PUT /v1/cut-requests/{id}`, prompt plus the mode when chosen) and starts the build. The QR code and address stay on the non-touch TV.
- `UtubotPairing.showDialog` adds an "Open in browser" option (`<base>/#/tvs`) when the backend URL is known, via new `SimpleEditDialog` overloads that take an action label and callback. `UtubotCutsClientTest` gains tests for the fill request (prompt and optional mode in the body).

## 2026-11-26 (error ledger: the TV reports its own failures, issue #206)

- `UtubotClient.send` reports a transport or 5xx failure of the app's own call to `POST /v1/ledger`, fire and forget, through
  `UtubotFailureThrottle` (one per operation and message a minute, ten a minute). Details in `ai-backend/DEVLOG.md`.

## 2026-11-26 (web admin on the TV, signed in, issue #203)

- The TV's Settings gains "u·tubot web admin" (after "Pair with code", only in the built-in flavor). It asks the backend
  for a short-lived, single-use sign-in link (`POST /v1/web-login`, bearer token, rate-limited per IP) and opens it with an
  `ACTION_VIEW` intent (`UtubotWebAdmin`); the backend redeems it, turns it into a session (`agent=device`, the TV is logged in)
  and redirects to `/#/home`. If no browser can handle the scheme, it falls back to a QR sheet of the same link.
- Backend: `web_logins` table, `create_web_login`/`redeem_web_login` (`wtl_` tokens, ~60 s TTL, single use via an atomic claim),
  the two routes, and `SecurityConfig.web_login_ttl_s`/`web_login_attempts_per_ip_per_min`. Tests: `test_web_login.py` (requires auth,
  short-lived single-use link, signs the browser in and logs the device, refused when expired/unknown, rate-limited).
- Review pass after the rebase onto main (the entry now lives in Settings, "Backend", `UtubotBackendSettingsPresenter`; a non built-in flavor keeps opening
  the plain backend URL): duplicate string ids removed (the build failed on them); `GET /web-login/<token>` is rate limited per address and answers
  `Cache-Control: no-store` and `Referrer-Policy: no-referrer`; a browser session cannot mint a link; issuing and redeeming are logged (user and
  device, never the token). Tests added for each, plus an old-database open.
- WebView evaluated: a `WebView` would cost a hand-rolled focus/keyboard layer, cookie/session plumbing and more attack surface for
  nothing the browser does not already give, so the system browser is the default and the only path (documented in APP_INTEGRATION.md).
- The web admin pages already expose `:focus-visible` and 44px+ targets; `test_web_ui_is_remote_friendly` checks the CSS. Backend tests
  green (1443, the one `test_cuts_api` failure is the pre-existing missing `watched` extra, not this change); ruff clean.

## 2026-11-26 (clickbait triage uses channel/video context, issue #178)

- The clickbait verdict is a backend decision, so this checkpoint lands the context-aware triage on the server: the assess prompt now
  weighs subscription, subscriber count, channel description and usual format (recent titles), plus views/likes/upload date, and no
  longer calls a comedic/satirical headline on a subscribed channel clickbait. The `VideoMeta` fields are additive and optional, so the
  change is live for every client at once and degrades gracefully when a card sends less.
- Takeover fixes: the TV sends `is_subscribed` (only when true: the card is from the Subscriptions feed or the channel is subscribed); the
  other new fields are not sent by either client yet (the extension follow-up is #243). The backend fills `channel_titles` itself
  from the titles of the channel's other videos it has stored, and the triage cache key carries `TRIAGE_VERSION`, so verdicts the old prompt
  gave are re-judged when the video next appears (`utubot assess-fixup` covers the rest). Tests: `UtubotMetaTest`, `test_assess_context.py`.

## 2026-11-26 (refused server download falls back to TV captions, issue #205)

- Backend retries a 403 with another yt-dlp player client, then a cut waits for the TV's own captions; `UtubotMenu.stateText` shows the
  server's message for a cut in `needs_transcript` instead of "Needs a transcript". Details in `ai-backend/DEVLOG.md`.

## 2026-11-26 (fast dev install for the owner's devices, issue #219)

- `scripts/dev_install.py`: after a release fetches the universal APK of the GitHub release (checked against the release's SHA256SUMS), or takes a local debug build with `--apk`, and for every device in the gitignored `adb-devices` list (one `host:port` per line) runs `adb connect <host>:<port>` and `adb -s <host>:<port> install -r`; a failed device does not stop the others, and the exit code is non-zero when any fails. Off by default, never run in CI or by the release workflow; the device list is gitignored, so no personal host ever ends up in the tree.
- `docs/development.md`: "Fast dev install for the owner's devices" section (tablet wireless debugging and pairing, pre-Android 11 `adb tcpip 5555` fallback).
- Tests: `ai-backend/tests/test_dev_install.py` (15 tests, no network).

## 2026-11-26 (the player's hourglass follows the director's cut, issue #209)

- `UtubotCutTime.remainingKeptMs`: the kept time after a position, the rest of the kept part it is in plus every later part. A position in a
  cut-out leaves the later parts, before the first part leaves the whole cut, and past the last part or with no cut leaves nothing.
- `EndingTimeView`: while a cut plays, the hourglass adds that kept time to the wall clock and appends `✂`; with no cut, its skipping off, or
  after the last kept part it falls back to the full video as before. `UtubotCutController.getPlayingCut()` is the signal, and seeks, part
  jumps, the skip toggle, applying or taking off the cut and every tick ask the player to refresh it after the position changed.
- Tests: `UtubotCutTimeTest` (inside a part, in a cut-out, before the first part, past the last, no parts or no cut) and
  `UtubotCutControllerTest` (no cut, cut on, skipping off). Parity row `cut-end-time`.

## 2026-11-26 (settings: AI features and Backend, issue #202)

- The Settings section "u·tubot" is now "AI features" (switches, summary delay, reading pace, auto captions, auto cuts, cut jump, prompts) and a new "Backend" section (`UtubotBackendSettingsPresenter`: Import setup, Pair with code, Test connection, u·tubot web admin, Advanced with the address and token). Browse refresh moved to System, General; update check interval and development mode moved to Updates. Every option has a one-line description. Docs and string references follow the new names.

## 2026-11-27 (Real-Debrid films spike, issue #211, takeover)

- Spike to play Real-Debrid film streams in the u·tubot player: `ExoMediaSourceFactory.fromProgressiveUrl` and `ExoPlayerController.openProgressiveUrl` next
  to the `urlList` path, `UtubotRealDebridSkips` + `SponsorBlockController.applyHandWrittenSkips` for a hand-written skip list.
- Takeover fixes: the client spoke a made-up protocol (`POST /Streams/{id}`, a `?token=` suffix); it is now the Stremio one (`GET /stream/movie/{id}.json`,
  direct http(s) `url` only, `{token}` placeholder in the addon address) and its errors never quote the address. The entry was an exported debug
  activity driven by adb extras (token on the command line, the stream address shown and logged); it is now `RealDebridFilmsActivity` (stutubot flavor,
  not exported) behind Settings, Updates, "Films developer entry" (off by default), with the address, token, IMDb id and skips entered on the TV and kept
  in `UtubotSettings`. Stray `temp/pr-body-*.md` files removed. The on-TV codec matrix is the owner's: `docs/films-codec-checklist.md`.
- Tests: `UtubotRealDebridClientTest` (fake addon, no real network), `UtubotRealDebridSkipsTest`, `UtubotFilmsDeveloperPresenterTest`.

## 2026-11-26 (Tablet touch entry points for the Summary view and menu, UTB-243)

- A tablet has no Info key, no Menu key and no D-pad, so the Summary view and the u·tubot menu needed a visible entry on the card. Each
  card now shows a small u·tubot symbol at the top-end of its thumb (`modern_card_utubot_summary`, the classic card gets the same control
  programmatic in `VideoCardPresenter.setupUtubotSummaryControl`), visible only while the screen is touch (`Helpers.isTouchSupported`),
  hidden on a D-pad screen. The control is clickable but not focusable, so it does not steal the D-pad. A tap opens the Summary view with
  `UtubotUiHost.request(SUMMARY, video)` — the same call the Info key and the menu's "u·tubot summary" item make — prompts on the left, the
  text on the right, Back closing it with the focus back on the card. The long press of a card still opens the u·tubot menu (`LongClickPresenter`), so the cut picker and the AI answer stay reachable by touch. `UtubotPanelControllerTest`.
- Parity box (UTB-260 r1): the commit touches `common/utubot/` and `smarttubetv/utubot/` without an extension file or the plan, so `parity-box` failed. The touch entry is TV-tablet only — the browser has no keyboard, so its card chip is already the touch entry for the Summary view (row `summary-view`) and there is no D-pad/tablet split. Added the row `card-summary-touch` to `ai/BROWSER_EXTENSION_PLAN.md` as the extension's side of the parity box; `UtubotPanelControllerTest` passes.
- Takeover fix: the classic card is a leanback `BaseCardView` that stacks children by view type and ignores gravity, so the symbol added to the card itself
  would have become a stacked row under the thumb; it is now added to the thumb's own layout (`main_image_wrapper`, top-end). Unused id removed.

## 2026-11-26 (Tablet: touch-friendly browse/player layout, issue #217)

- The leanback screens are built for a D-pad. On a 10-inch tablet the browse rows and the headers already scroll by touch: they are
  `VerticalGridView`/`HorizontalGridView`, which are `RecyclerView` subclasses, and the classic rows and the headers go through the same
  widgets via `RowsSupportFragment`/`HeadersSupportFragment`. The player double-tap seek (`PlaybackFragment.initializeDoubleTapHandler`,
  gated on `Helpers.isTouchSupported`) and the 48 dp control bar are touch already, and `SplashActivity` already handles
  `orientation|screenSize`, so a rotation restarts nothing. The gap left is the tap target size: a leanback row, a dialog option or a menu
  item can be shorter than a finger.
- `TabletTouch` decides whether the device is a large touch screen (touch and a screen diagonal at or above 7 inches), so the touch layout
  is applied only on a tablet; the other flavours and the D-pad are unchanged. `TouchTargets` is the 48 dp minimum tap target, in dp or px.
- The settings/dialog list rows grow to the minimum target on a tablet (`LeanbackListPreferenceDialogFragment`, the list picker of both the
  classic and the modern dialog activities). Same native screens, no embedded web UI, the TV code paths are shared.
- Tests: `TabletTouchTest`, `TouchTargetsTest`. Lint and the unit tests pass.
- Emulator check not done: the p100 emulator (37.2.13) segfaults at start for every AVD, as at the install step (#201); the screenshots of
  browse, settings, the u·tubot menu and the player in both orientations still need a working tablet emulator.

## 2026-11-26 (voice plan checkpoint 0: gates, issue #180)

- `ai/VOICE_CONTROL_PLAN.md`: owner decisions recorded (all as recommended; R2T4 is MIT, evrenesat/r2t4#22). Measured on the owner's server, from the backend's container with its own gateway key, no config changed: speech-to-text `stt` 50th 0.34 s / 90th 0.43 s; intent `fast` 12.2 / 25.4 s and `coder` 3.0 / 5.4 s (both aliases think despite `reasoning_effort: none`, 3 of 20 calls hit the 120-token cap); no speech-out route on the gateway; backend loop on `/v1/health` 1.9 / 2.2 ms, worst 57 to 111 ms; WebSocket through the proxy chain not provable without a config change. Sections 2.5 and 5.2 carry the numbers and who must act; the infra task is evrenesat/evreniops#250.

## 2026-11-26 (cut ordered from the thumbnail screen opens when ready, issue #197)

- `UtubotCutNotices.onCutReady`: the open cut picker of that video re-renders (`UtubotMenu.refresh`, mode kept) so it stops saying "Building..."; otherwise, with no video playing (`UtubotCutController.hasLivePlayer`) and a browse card focused (`UtubotCutFocus`, fed by `UtubotPanelController`, cleared on pause), the cut opens by itself; anything else asks "Your cut is ready, play it?" through the #113 prompt queue. A playing video is never interrupted. Parity row `cut-ready-on-page`.

## 2026-11-26 (refresh the browse screens on demand, issue #198)

- `BrowsePresenter.refreshCurrentSection` (cache-backed, keeps cards and focus; full reload when nothing is cached) is called by a refresh button in the modern top bar (next to search/mic, "Refreshing..." while it runs, `BrowseView.showRefreshing`) and by re-selecting the active sidebar category. The automatic timer is unchanged and focus is not moved.

## 2026-11-26 (Android tablet: installs, step 1 of #201)

- The merged manifest required `android.software.leanback`, `android.hardware.usb.host` (MediaServiceCore) and, through the leanbackassistant module, leanback again, so the Play-style feature filter and `pm install` refused the package on a tablet (`INSTALL_FAILED_MISSING_FEATURE`). `smarttubetv/src/main/AndroidManifest.xml` now declares leanback, USB host and Bluetooth as `required="false"` with `tools:node="replace"`. The LAUNCHER intent filter was already on `SplashActivity` (with LEANBACK_LAUNCHER), no orientation is locked (`unspecified`). `UtubotTabletManifestTest` guards both.
- Emulator check not done: the p100 emulator (37.2.13) segfaults at start for every AVD, the TV one included, in and out of a network namespace; the tablet AVD (default android-34 image, 1920x1200 at 240 dpi) was created and removed again. Larger gaps are separate issues, linked from #201.

## 2026-11-26 (SponsorBlock off while a cut is applied, issue #145)

- `SponsorBlockController.skipSegment` returns early while `UtubotCutController.isCutActive()` (a cut is applied to the video that plays), so the sponsor skip and prompt are off and cannot clash with the cut's own jump (`seekToKeptPart`, the cut's skips, the skip toggle). The cut's jump still goes past sponsor segments (one jump). Back on when the cut is taken off or the video has none. Tests: `SponsorBlockControllerTest` (inside, at the start of, straddling a cut-out part).

## 2026-11-26 (parity matrix row ids, issue #132)

- `ai/BROWSER_EXTENSION_PLAN.md` section 3: the matrix's first column is a stable `id` (`cut-picker`, `whats-new`) instead of a running
  number, so a row added by one pull request no longer collides with another on rebase. References in the plan, `ai/CONTRACT.md`,
  `ai/CUT_MODES_PLAN.md` and `ai/RESEARCH_MODE_PLAN.md` name rows by id. The parity check reads no table, so it is unchanged.
  `test_parity_matrix_rows_have_unique_stable_ids` guards uniqueness and rejects numeric ids.

## 2026-11-26 (What's new, issue #175)

- Settings, Updates, "What's new": the app's versions and the backend's deploys (`GET /v1/changelog`) as rows, an entry opens its text in the
  scrolling long-text view. After an update, "What's new in X" is offered once (`UtubotWhatsNew`, from the 6 hour update check; a fresh
  install shows nothing). The release notes fall back to their text, not a QR code, when the device has no WebView. QR codes remain only
  where the purpose is opening an address on a phone (release page, About links, the cut request sheet). Not built here: Gradle runs in CI.

## 2026-11-26 (UTB-146 r2: parity box for the no-target map/reduce cut cap)

- The long-video cut cap fix changes `ai/CONTRACT.md` and `common/utubot/` but no `extension/` file or the browser-extension plan,
  so the `parity-box` check failed. The no-target map/reduce cap is a backend cut-build behaviour only: the wire contract is
  unchanged and the extension reads `kept_ms` as before, so no extension change is needed (the TV keeps the real per-preset length
  on screen). Added the extension's side of the parity box to `ai/BROWSER_EXTENSION_PLAN.md` so the check passes; backend tests
  green (1298), ruff clean.

## 2026-11-24 (director's cuts: Quick/Watched backend)

- Backend now serves two cut modes: Quick stays transcript-only and the default; Watched is an opt-in picture path that stores a
  small video copy, describes 2x2 frame grids with `[llm.cuts_vision]`, joins them to transcript units and asks the same
  `[llm.cuts]` editor. The request/cut documents, stage list, picker state, `progress`/`eta_s`, failure `fallback` to Quick, and
  per-user `cut_mode` are additive; the contract and server docs carry them. Watch modules are adapted from the owner's r2t4
  scene-analyser under MIT (`ai-backend/THIRD_PARTY.md`, `watch/LICENSE`). Tests never use YouTube or a real model, and the CI
  backend installs the `watched` extra.
- The TV/phone/extension mode UI and `scripts/emulator_mock_backend.py` are still to do; no bake-off/labelled-set gate was run in
  this environment (owner-only work on the owner's model endpoint).

# u·tubot devlog

## 2026-11-26 (cuts: seek stays in the kept parts, and a toggle to watch them, issue 142)

- While a cut is on, a forward/rewind seek moves in cut time and never lands in a cut-out part. The seek lands in
  `UtubotCutController.onSeekEnd`, where the direction is taken from the position the seek started from (`mSeekFromPos`, tracked by
  the watcher and refreshed on every seek) and `UtubotCutSkipper.snapToKept` snaps a landing inside a dropped range to the range's
  edge — the end for a forward seek, the start for a backward one — so a seek within a kept part stays put and a longer press jumps
  between part boundaries.
- A new player toggle (`UtubotCutSkipAction`, the `action_utubot_cut_skip` button next to the cut button) flips `mSkipActive`. Off,
  the cut's skipping stops and the seek no longer snaps, so the cut-out parts can be watched, but the cut stays selected and its skips
  stay dimmed on the seek bar; on, it resumes and jumps out of any drop the playback sits in. The button shows only while a cut is
  applied (`PlayerUI.setCutSkipActive`), and turning the cut off, a video change or a finish hide it.
- Tests: the snap edges and the kept-part stay in `UtubotCutSkipperTest`, the forward/backward snap, the seek with skipping off and the
  toggle resume in `UtubotCutControllerTest`.

## 2026-11-26 (AI answers and the Summary view scroll by themselves at a reading pace, issue 167)

- The long answer and Summary text of the Summary view crawl slowly and smoothly by themselves at the reading pace of the options
  page (30, 45 or 60 px/s, default 45) when they are taller than the view, and stop at the bottom; any key pauses it and it resumes
  after a few seconds, Up and Down still scroll one page at a time, and waiting long enough shows the whole text. The answer is
  rendered by the same view (`UtubotSummaryOverlay.isAnswer`), so it scrolls the same way.
- `UtubotAutoScroll` (`common/.../utubot`) is a pure pacing/pause state machine: a `LongSupplier` for the speed, a `LongSupplier` for
  the resume delay and a `ScrollTarget` (current/max/next scroll) — it advances a tick every 40 ms while enabled and paused less than
  the resume delay, and never touches a view. `UtubotPageScrollView` owns one, enabled only when the request is on and the view has
  more to scroll, and pauses on any `ACTION_DOWN` key. `UtubotSummaryOverlay` turns it on when the state is Ready and off while opening
  or waiting.
- Tests: `UtubotAutoScrollTest` (pacing, pause/resume, disabled, no content) and `UtubotPageScrollViewTest` (Robolectric: tall text
  crawls and stops at the bottom, short text does not, a key pauses then resumes, Up and Down page). The settings list gained a
  "Reading pace" row, so `UtubotPanelSettingsTest` and `UtubotSetupFlowTest` were updated for the new index and category count.
- Extension parity: the parity matrix rows `answer-in-label` (AI answer) and `summary-view` (Summary view) now say the answer and
  the Summary text crawl by themselves at the reading pace on the extension too; the extension UI for the Summary view is a later
  checkpoint.

## 2026-11-26 (frequent update checks, issue #200)

- The update schedule now reads its interval from the settings after every check: "Update check interval" (5, 15, 60 or 360 min;
  default 5 min, was a fixed 6 hours). Settings, u·tubot: new "Development mode" switch, on by default in the built-in flavor: an
  update found while no video plays opens the dialog at once with Install selected (the APK is already downloaded by then). A playing
  video is never interrupted; the existing deferral offers the update when the player closes.
- Tests: schedule re-reads the interval, settings defaults, development-mode flag. Gradle ran only the update/settings tests and the
  app compile.

## 2026-11-26 (UTB-163 r1: the kept-part seek stays on its own video, parity row)

- A part of another video's cut (a list card's picker open while another video plays) must not move the video that plays:
  `jumpToPart` now takes the cut and checks `isPlayingVideo`, with a test for that case; the start is also clamped at 0.
- The parity box failed because the fix touches `common/utubot/` without an extension file or the plan: row 22 of
  `ai/BROWSER_EXTENSION_PLAN.md` now records the TV kept-part seek (the extension's clickable kept-part list is the same), so it passes.
- Common unit tests green, app compile green.

## 2026-11-26 (rebase on #116: part jumps use seekToKeptPart)

- `jumpToPart` now lands through `UtubotCutController.seekToKeptPart` (the one place for kept-part jumps, with the sponsor merge and the end clamp). `seekToKeptPart` also seeks when no cut is applied (no skipper), so a part picked before applying still jumps.

## 2026-11-26 (clicking a kept part jumps the playing video to it, issue 140)

- Pressing a kept part in the cut's parts list now seeks the playing video to that part's start (clamped to the video length) and
  leaves the cut applied, so playback continues from there until the next dropped range. The picker closes first, like the other
  rows. Before, the parts were read-only and a press did nothing.
- `UtubotCutController.jumpToPart` does the seek and keeps the cut (it neither applies nor turns it off); a seek of the user wins and
  is where the skipper starts again, like any other seek. `UtubotMenu` gives each part a callback that closes the picker and calls
  it; no live player of the video (a list card) takes the seek.

## 2026-11-26 (director's cuts quality, port of #106)

- Units: caption fragments close a unit after a quote or bracket that ends the sentence; rolling auto-caption repeats (the tail of
  the previous fragment at the start of the next) are dropped only for YouTube's automatic captions, an authored caption or ASR
  text keeps a genuine repeat (`build_units(..., rolling=)`). A repeat after a pause is kept.
- Finalize: kept parts are merged and short parts dropped on the model's boundaries clamped to the video, then padded, so padding
  cannot pull a dropped gap into a merge or keep a part the model made too short.
- Target length: `select_for_target` charges the merged, padded, clamped length and skips parts under `min_part_s`, so the cut it
  counts is the cut `finalize_parts` returns and a bridged gap cannot push it past the band.
- Highlights prompt names the payoff moments and the filler to skip, next to main's many-short-moments wording.
- `keep_guards(cfg, preset_id, target_s)` is the one place that decides the guards (main's rules: `short_presets`, highlights and
  length targets skip the lower guard, only a typed prompt keeps the upper one); the quick build, the watched build and the bench
  use it, so the watched build now honours `short_presets` too.
- Cut bench: scores the production message, its repair round and the one-pass target retry, reads chapters, 16 requests.
- TV: a tick landing anywhere inside a drop skips it (a seek is a backwards move or one over a tick of the speed), a seek the user
  ends inside a drop plays, and the trailing drop says "End of cut" with "Watch the rest".
- Not ported from the closed PR: its `keep_guards`/`keep_guards_for` rework (lower guard for the no-filler preset only, none for a
   typed prompt) contradicts main's `short_presets` rule, and its `min_guard` parameter of `finalize_parts`.

## 2026-11-26 (Inbox: one tile per ready result, issue 169)

- The Inbox is a new section (sidebar id 27) with one tile per ready result — a director's cut, a summary, a research answer,
  the HQ captions — newest first. Each tile shows what the result is (and its language for research and captions); opening it
  plays the cut, opens the video and fetches the captions, shows the research in a dialog, or opens the video with the captions
  on. A "N unread" badge marks the results the user hasn't opened yet. Read state is per user and global: any client (TV, phone,
  extension) marks a result read, so the badge clears everywhere. A result is hidden ("Hide result") on long-press: it leaves
  the Inbox and the grid but stays in the user's results and can be added again.
- Backend: `GET /v1/inbox?limit` returns the caller's items (`KIND_CUT/SUMMARY/RESEARCH/CAPTIONS`), and `POST /v1/inbox/read`,
  `/read-all` and `/dismiss` update the per-user state. The contract (`ai/CONTRACT.md`) carries the addendum and the endpoints.
  This commit wires the TV side: opening the Inbox marks the caller's results read (`UtubotManager.readAllInbox`, best-effort)
  and clears the badge locally while the section is open; long-press shows a "Hide result" entry (`UtubotInboxDismissProvider`,
  gated to Inbox tiles) that hides the item on the server and removes it from the grid.
- The Inbox item id is carried on the tile (`Video.inboxId`), so the tile can be marked read and dismissed. Tests: `UtubotInboxParserTest`
  (parse, empty, failed), `UtubotInboxSectionTest` (tile details, detail/label, unread count, newest first, only Inbox tiles are
  cards, the tile carries its id), `UtubotInboxOpenTest` (cut/summary/research/captions open, not-Inbox, failed, summary detail
  from the result id), `UtubotInboxClientTest` (list, read, read-all, dismiss) and `UtubotInboxDismissProviderTest` (offered only
  on Inbox tiles). The extension side is the parity matrix row `inbox` in `ai/BROWSER_EXTENSION_PLAN.md`.

## 2026-11-26 (cuts: the player shows cut time and part number, flow-80)

- While a director's cut is applied, the player's cut button shows the cut's name and the position and length in cut time
  ("3:10 / 5:00 of Highlights"), plus the current part when the playback is in one (" · part 2 of 7"). The full-video time
  stays on the player's own clock. The label updates every playback tick as the playback moves and shows the same snapshot
  while paused; the menu still switches the cut or turns it off.
- `UtubotCutTime.of` maps a video position to the cut time and the kept part it is in: the cut time is the kept parts before
  the position plus how far into the current part it is, and the part number is 1-based, 0 in a drop or before the first / past
  the last part. The kept length is the cut's own (`kept_ms`), the sum of the parts only when the cut reports none. The label
  is rewritten only when it changes, so a tick that computes the same string leaves the button alone.
- Tests: `UtubotCutTimeTest` (inside a part, first and last part, past the last, between parts, before the first, no parts,
  null cut) and `UtubotCutControllerTest` (the button shows the cut time and part number, the label follows the playback, a
  same position does not rewrite it). Harness `CutsHarnessActivity` shows the cut time and part number.

## 2026-11-26 (cuts: seek stays in the kept parts, and a toggle to watch them, issue 142)

- While a cut is on, a forward/rewind seek moves in cut time and never lands in a cut-out part. The seek lands in
  `UtubotCutController.onSeekEnd`, where the direction is taken from the position the seek started from (`mSeekFromPos`, tracked by
  the watcher and refreshed on every seek) and `UtubotCutSkipper.snapToKept` snaps a landing inside a dropped range to the range's
  edge — the end for a forward seek, the start for a backward one — so a seek within a kept part stays put and a longer press jumps
  between part boundaries.
- A new player toggle (`UtubotCutSkipAction`, the `action_utubot_cut_skip` button next to the cut button) flips `mSkipActive`. Off,
  the cut's skipping stops and the seek no longer snaps, so the cut-out parts can be watched, but the cut stays selected and its skips
  stay dimmed on the seek bar; on, it resumes and jumps out of any drop the playback sits in. The button shows only while a cut is
  applied (`PlayerUI.setCutSkipActive`), and turning the cut off, a video change or a finish hide it.
- Tests: the snap edges and the kept-part stay in `UtubotCutSkipperTest`, the forward/backward snap, the seek with skipping off and the
  toggle resume in `UtubotCutControllerTest`.

## 2026-11-26 (cuts: the menu is served from cache when the backend is slow, issue 146)

- The TV now caches the cuts list per video and opens the menu instantly when the backend is slow or down: it serves the cached
  list straight away, refreshes in the background, and keeps the cached copy when the backend answers 304 (If-None-Match). The
  backend returns a strong ETag and `Cache-Control: max-age` on `GET /v1/videos/{id}/cuts` and answers 304 while nothing changed
  (already in the backend checkpoint). The list is immutable once built, so the ETag is computed internally from the ready cuts and
  is not put on the wire for individual cuts (backward with old rows).
- Storage lives in `UtubotDiskCache` (one file per video, capped at `MAX_CUTS`, refreshed on expiry, deleted on a bad read); the
  network layer is `UtubotClient.cutsCache`, which returns the cached copy on 304 instead of touching the body; the flow is in
  `UtubotManager.cutsObserve`, which emits the cached list immediately (render), only a fresh list on first successful load (not when
  a cache already existed), nothing on 304, and a stale notice on failure if a cache exists. The menu shows the cached cuts at once and,
  when the backend has not answered, a "Refreshing…" category.
- The emulator mock backend serves the same ETag/304 on the cuts list, so the offline path is exercisable without a real server.
- Tests: disk cache (load/put/clear, expiry, cap, bad read), the client's 200-with-ETag and 304 paths, and the manager's full offline
  flow (instant cache, no re-render of an existing cache, 304, stale on failure, cache survives a restart). All green.
- Parity: the extension serves the cut menu from its own storage the same way and shows the cache under a notice on a failed refresh
  (parity matrix row 33). The ETag/304 on the cuts list is in `ai/CONTRACT.md`.

## 2026-11-26 (TV uploads its caption tracks to the backend, issue 149)

- `VideoLoaderController` calls `UtubotClientCaptions.onFormatInfo`: in the background, once per video per app session, the TV
  fetches the timed text (json3) of at most the original-language and the user-language track (no other YouTube request) and posts
  them to `POST /v1/videos/{id}/captions/client`. Only with a configured, paired backend; failures are logged, never shown, and the
  next play tries again. Extension: no caption track read yet, noted in `ai/CONTRACT.md`.

## 2026-11-25 (cuts: the explicit pick wins over stale answers, issue 103)

- The TV keeps the viewer's own pick or off per video until the backend carries it: a cuts answer or a followed request that was
  built before that write landed can no longer replace the cut the viewer just picked or bring one back after an off. The pick
  guards its open and is dropped on finish; an off stays until the viewer picks a cut on this TV again.
- A chosen preset with no ready cut (its request failed or no longer matches the video) offers the other ready cuts instead of
  opening the video uncut with no offer. A chosen request that is still building is followed, not offered around.
- Tests: stale last/off/ready answers and a late followed request in `UtubotCutControllerTest`, a chosen preset without a ready
  cut in `UtubotCutFollowerTest`.

## 2026-11-25 (a video opens with the chosen cut, issue 103)

- The cut follower no longer takes the first ready preset: `GET /v1/videos/{id}/cuts` now carries a `selection`, and only that cut
  is applied when the video opens. The selection is the viewer's choice for the video, else the preset they used last when it has a
  ready cut here; with neither, the video plays uncut and every ready cut is offered with one Apply each (never the first silently,
  also with "apply ready cuts automatically" on).
- The backend keeps the choice per `(user, video)` and the last-used preset per user (`cut_choices`, `cut_last_presets`); creating
  or filling a cut request records it, and the TV records a pick or an off with `PUT /v1/videos/{id}/cut-choice` (`UtubotClient.chooseCut`,
  `UtubotManager.rememberCutChoice`/`forgetCutChoice`).
- The player button shows the applied cut ("Cut: No filler · 12:40") through the new `PlayerUI.setButtonLabel` hook, and the video
  menu still switches it or turns it off.
- Tests: backend `TestCutChoice` (chosen wins, last used, no ready for the last preset, several ready in any order, typed choice, off),
  TV follower/controller/parser/client cases. Extension parity row `cut-mode-watched`.

## 2026-11-25 (long-video cuts keep almost everything, issue 125)

- A long video cut by map/reduce no longer keeps nearly all of itself when the preset has no target length: each
  excerpt applies the task locally, a no-target build is capped at `[cuts] map_max_keep_frac` (default 0.90) and the
  highest-ranked parts are kept, and the TV picker still shows each cut's own length.
- Old bad cuts are repaired once on server start (or `utubot cuts repair`): the affected request and cut row are
  superseded and the same user, video and preset are queued again with the current algorithm version. The map and
  reduce job events now log what each excerpt kept and removed.

## 2026-11-25 (a failed cut retries; no-filler keeps nearly all, issue 99)

- A failed cut request no longer sticks in the picker: the TV starts a fresh request when a failed preset is picked
  (its state shows the reason and Retry), the web UI keeps its Retry, and the backend never reuses a failed row.
  A fresh request also rebuilds after a server limit changes.
- `cut-no-filler` and the other removal presets have no upper keep guard: a 96-99 % keep is a valid cut. Their cut
  summary says the result plainly ("Removed 1:12 of filler, 2 % of the video"); when nothing is removed the request
  is ready with "No filler found". Detailed guard messages name what was found and what to try.

## 2026-11-24 (frozen engine claim contract, issue 93)

- `ai/ENGINE_CLAIM_CONTRACT.md`: phase 2 checkpoint P0, the frozen wire contract of P.3.3. Requests (ask, renew, `DELETE`,
  lookup by `client_ref`, read by id), the claim object and states, every `409`/failed reason with its sentence, the times
  and renewal rules, release and retry life cycle, and the D-P11 semantics.
- `ai/CUT_MODES_PLAN.md`: P.3.3 and the P0 checkpoint link to the contract; P.1, P.6, P.7 (H3, N1) and P.9 now state the
  owner's take-it-at-once decision instead of the earlier wait-for-runs text.
- `ai-backend/tests/test_engine_claim_contract.py`: the contract keeps every config key, endpoint, state and reason, a
  sentence per reason, the plan's reason set and the D-P11 wording; it fails on drift.

## 2026-11-25 (a cut that becomes ready while the viewer is elsewhere, issue 96)

- A director's cut ordered on the TV while it is still waiting or building is kept in `UtubotCutWaitlist` (one row per request,
  surviving a restart). `UtubotCutWatcher` follows each through `GET /v1/cuts/{id}` from the app-wide `UtubotAppHooks`, so the
  follow no longer depends on the video being in the player. `UtubotCutNotices` asks "Director's cut ready: <title> (<real
  length>). Play?" wherever the app is, one cut at a time: Yes carries the cut through the #64 path and opens the video, No (or
  Back) only closes the question and leaves the screen and the playback position alone.
- The first check after a start does not wait: a cut that became ready while the app was closed is left to the cut picker and the
  Processed section, while a failed build reports its reason (at the next screen if there was none). Dismissed, ready and failed
  requests leave the list, anything over 30 minutes is old, and a backend or token change clears it. A cut of the video that is
  playing stays with the player's own follower once it has taken the cut over — applied, waiting for the length, or offered with
  Apply — so the app-wide notice does not ask a second time after the follower's own ready-cut offer (the follower clears its
  request the moment the cut is ready, so the offer itself is now read as the player handling it). A kept question the player
  takes over before it is shown is dropped instead of reopening the same video. A request the follower never learned, like one
  ordered from the cut sheet with no preset, still asks.
- A network error no longer loses an order: the watcher retries (1 s, 2 s, 5 s, 10 s, then every 30 s) until the cut is ready,
  failed or older than 30 minutes.
- Tests: `UtubotCutWaitlistTest` (persistence, one row per request, cap, clear, bad stored rows), `UtubotCutWatcherTest` (ordered
  or startup check, closed-app ready, failure reason, dismissed, old, errors kept until ready), `UtubotCutNoticesTest` (playing
  video and follower ownership, a follower's ready-cut offer and a cut taken over after the question was kept are not asked twice,
  the Yes path through the real open, popup text, Yes/No/Back, failure at the next screen), `UtubotScreenTest` (any
  screen, dialog over player) and `UtubotCutPromptQueueTest` (Yes opens, No stays, several cuts one at a time, a blocked question
  retried, no double answer). Browser extension: parity matrix row `inbox`.
- Verified with JDK 25: the new tests and `:common:testStutubotDebugUnitTest` (all u·tubot tests), plus the TV module build.

## 2026-11-25 (kept-part jump, outside-the-cut badge, clear seek bar, issue 104)

- Double-press Right/Left (or Up/Down; Off) jumps to the next or previous kept part of an applied cut (`UtubotCutNavigator`,
  Settings, u·tubot, "Jump between kept parts"). The first press keeps its normal seek, a held key stays fast seek, any other key
  breaks the pair, and the next jump goes past the sponsor segments at its destination like the cut's own skips. A direction
  with no part left moves nowhere, and the second press is consumed there rather than falling through to a seek. The gesture is
  guarded while the controls/suggestions overlay owns the D-pad and while a quick-skip direction would consume the press (that
  direction loads another video), so it does not take Leanback or quick-skip presses. The controller keeps its place after
  `SponsorBlockController`; `VideoPlayerGlue` already sends every key-down through the chain before the progress bar seek, and
  the sponsor watcher's `onVideoLoaded` still starts the segment refresh the cut's skipper merges with before the cut applies.
- Inside a cut-out range a small unfocused badge at the top left says "Outside the cut · ▶▶ next part in 2:10" (or that no kept
  part follows) and goes away in a kept part (`UtubotCutBadge`).
- The seek bar draws kept parts bright cyan and cut-out ranges dark with a diagonal hatch, the knob stays on top, and a new
  segment list replaces the rectangles of the old one, so taking a cut off leaves only the sponsor colours (`SeekBar`). The
  colours and gesture are explained once (`UtubotCutSeekBar.segmentsFor`). Unit tests: `UtubotCutNavigatorTest`,
  `UtubotCutSeekBarTest`, `UtubotCutControllerTest` (state machine and guards) and the TV's `SeekBarSegmentsTest` (replacement).
- Browser extension: parity matrix row `cut-jump-badge` (keyboard shortcut, touch button, badge), row `cut-seekbar` unchanged. The jump lands in
  `UtubotCutController.seekToKeptPart` so a part picked from a list can reuse it. No extension
  code yet.

## 2026-11-24 (director's cuts for long videos, issue 95)

- Cuts no longer refuse long videos: a transcript over `[cuts] max_input_tokens` is read in excerpts (chapter boundaries, small overlap),
  each excerpt proposes ranked candidate parts, and one final call (rounds when there are too many candidates) picks the cut with the
  same length selection as a one-pass cut. The default `max_input_tokens` is now 80000; set it to about 80% of the cut alias's context.
  Progress stages `map` (i of n) and `reduce` ride on the request (`progress`, additive). Details in `ai-backend/DEVLOG.md`.

## 2026-11-24 (director's cut modes plan)

- `ai/CUT_MODES_PLAN.md`: the two-part plan for two director's-cut modes. Quick is today's transcript-based cut and stays the
  default; Watched adds what is on screen (a small video copy in the media archive, shot boundaries, sampled frames described
  by a local vision model, scene lines joined with the transcript units, the same editor model and the #82 length selection).
  Mode is a server default, a per-user default and a per-request field, shown in the TV picker, the phone cut sheet and the
  extension's Cut tab. Checkpoints 0 to 7, six owner decisions, a list of what could not be verified. Nothing is implemented.
- Revision 2 of the plan: the watched mode reuses the owner's earlier scene-analysis code (`evrenesat/r2t4`, `scene-analyser`)
  as its analysis engine, copied into `ai-backend/src/utubot/watch/` with attribution once the owner allows it (that repository
  has no licence; new owner decision 7). Timestamped 2x2 grids replace single frames, one vision request per grid with a bounded
  running context, the result stored as a slim Timed Descriptive Transcript that maps onto the cut units. The time estimates are
  replaced by that project's measured figures, and the vision model recommendation is now Qwen3.6-35B-A3B first.
- Revision 3 answers the plan review (approve with changes, eight mediums, ten lows; the plan's section 6): the #82 gate has
  an owner and a fallback, checkpoint 3 starts with an image-input probe of three named candidate aliases and adds a run of at
  least 100 grids at full context, the grid cap always fits a video within the 90-minute limit, the grid stage runs in a worker
  thread with its own `ffmpeg` module, an owner command `utubot media import` feeds offline runs, the waiting stage is
  `in_line`, and the cloud switch is no longer built.
- Revision 4: decision 2 now follows the owner's model research (three installed vision models, Qwen3.6-35B-A3B as the default,
  settled by a 45-minute bake-off that is the first step of checkpoint 3). A new last part, "Phase 2: priority classes and engine
  claims", not yet reviewed: prime and normal users, class-ordered queues, a model route per class, a claim on the big local
  engine through a small HTTP contract, an effort notch for Watched (Keyframes, Standard, Dense), per-account pairing on the TV,
  checkpoints P1 to P9 across four repositories.
- Revision 5 answers the phase 2 review (five high, eight medium findings; the plan's P.7): a claim is waited for at most three
  minutes and then ends in the Quick offer, the server refuses to start if a local or claimed route could reach the cloud, the
  claimed route never falls through, the claim contract is frozen first as its own file (checkpoint P0), renewal runs on a timer
  against the service's clock, TV account pairing fails closed, and the decisions are renumbered D-P1 to D-P11.
- Revision 6 answers the phase 2 re-check: nothing on the big engine is paused or switched for a claim any more. The claim
  service waits a bounded time for running work and tells the backend its deadline (`ready_by`); the backend shows the minutes
  left, gives up with the Quick offer and always deletes a claim it stops waiting for. The claimed route gets its own key.
- Revision 7 adds section 2.13, the data model for two later features (issues 88 and 89): cuts keyed by a source (a YouTube id
  or a title id with a release fingerprint and a duration tolerance), per-scene content labels in a queryable table, and an
  optional transition slot per boundary in the cut document. The columns land in checkpoint 1 with a test that old rows read.

## 2026-11-24 (director's cuts respect the target length, issue 82)

- The cut picker titles a ready preset with the cut's real length, "Highlights in 5 min · 5:02" (`UtubotCutController.presetTitle`,
  from `kept_ms`); unit test in `UtubotCutControllerTest`. The ready toast already showed the length. No upstream file touched.
- Backend: the highlights preset now has a target length with a tolerance and the server enforces it (`ai-backend/DEVLOG.md`).
  Browser extension: its cut checkpoints show the same real length (plan parity; no extension code yet).

## 2026-11-24 (browser extension plan, issue 72)

- `ai/BROWSER_EXTENSION_PLAN.md` (first written as `FIREFOX_EXTENSION_PLAN.md`): the two-part plan for a browser extension with
  parity for the u·tubot features. Firefox on desktop and Android is the main target, Chromium browsers on desktop follow from
  the same code. Owner decisions, the parity matrix against the TV code, architecture, the no-YouTube test approach, signing
  and distribution, checkpoints 0 to 21 plus the web UI companion checkpoints C1 to C4. No backend or app change is needed for
  parity; nothing is implemented yet.
- Three plan review rounds are answered in the plan's section 14 (extension builds stay off GitHub Releases, explicit
  permission buttons, every mock-backend control specified, requests without cookies, a fully specified offline test guard,
  the parity check as its own workflow).
- Owner additions of the same day: an MVP first (checkpoints 0 to 9: setup, pairing, the playing video's summary, HQ captions,
  cut skipping, a signed unlisted desktop Firefox build); a Chromium track after it; a "Lessons from existing extensions"
  section from reading SponsorBlock, its shared library, DeArrow, Return YouTube Dislike and ImprovedTube (navigation events,
  main video lookup, ad state, timer-driven skipping, recycled cards, hermetic tests), with the site, captions and cuts
  checkpoints changed to match; the licence rule (MIT stays, GPL code is read for technique and never copied); the mid-term
  role as companion of the web UI.
- Re-check of those additions: two owner smoke runs on real YouTube during the MVP (unsigned build, popup diagnostics), a
  whole-MVP review before the first signed release, the owner's use as its own checkpoint 9b, stale-answer tests in the
  summary, captions and cuts checkpoints.
- `AGENTS.md`: the standing rule that every AI feature is specified, built and tested for the TV app and the browser extension,
  with a transition, and the extension's licence rule. `ai/CONTRACT.md`: the "Clients" section, and the cut paragraph no longer
  says the TV compares `transcript_hash` (it never did). `.github/pull_request_template.md`: the parity, contract and
  no-YouTube boxes.

## 2026-11-24 (Processed section review round 1)

- A backend or token change drops the Processed section's browse cache and cancels a cached refresh still in flight: `BrowsePresenter`
  registers a `UtubotSettings` connection listener (as `UtubotManager` does), so the tiles of the old connection's user can't be
  replayed under the new one. Test: user A's tiles cached, backend and token changed, focus Processed shows only the new answer.
- A saved sidebar keeps the ids of the default sections it knew; a restore adds any current default missing from them once, and
  a section the user turned off stays off. A sidebar saved before the set existed knew every default but
  `SECTIONS_ADDED_SINCE_KNOWN` (Processed now), so existing installs gain the section. Tests: an old saved sidebar gains Processed
  once, and a saved sidebar with it turned off keeps it off.
- Without a configured backend the section shows "Set the u·tubot backend address in the settings first" instead of
  "Bad backend address: ".
- Tests: `tests/test_processed.py` covers a dismissed cut staying out (a video with only dismissed requests is absent) and `limit`
  0/201 being 400; `BrowsePresenterProcessedTest` covers the cached replay after a connection change and the setup hint. Removed an
  edit artifact from BrowsePresenter's upstream comment.
- Verified with JDK 25: `:common:testStutubotDebugUnitTest` (1632 tests, 0 failures, 0 errors, 7 skipped), and in `ai-backend`
  `uv run pytest -q` (1050 passed) and `uv run ruff check` (clean).

## 2026-11-24 (Processed section, issue 66 steps 1-4)

- Backend (step 1): `GET /v1/processed?limit=N` (default 50, at most 200, auth) answers `{"videos":[...]}`, one item per video from
  the caller's caption jobs and non-dismissed cut requests, newest `updated_at` first; `summary` says whether a stored summary exists.
  A read-only `ProcessedService` combines rows already there (no new storage); `ai-backend/DEVLOG.md` and `docs/server.md` carry it.
- TV data layer (step 2): `UtubotModels` gained `ProcessedItem`/`ProcessedList` and their caption and cut entries,
  `UtubotParser.parseProcessed` and `UtubotClient.processed(limit)` read the endpoint with the bearer token, and
  `UtubotManager.processedObserve` is cancellable like the cuts one.
- Sidebar section (step 3): `UtubotProcessedSection` maps the answer to newest-first grid tiles with the processed line under the
  title ("HQ captions: ready • Cut ready: Only the demo • Summary ready", or the newest state for unfinished work); `BrowsePresenter`
  and `SidebarService` register it only in the built-in flavor, the browse cache of #65 is reused and empty/failed answers show
  `UtubotSectionError`.
- Opening a tile (step 4): `BrowsePresenter.onVideoItemClicked` recognizes the section's cards through their group (`UtubotProcessedOpen.isProcessed`)
  and opens them with `UtubotProcessedOpen.open`, which asks `UtubotCaptionsOpen` for the video's HQ captions and then starts the
  normal playback path (`PlaybackPresenter.openVideo`). The player takes that request when it sets the video, and selects the HQ track
  even with "Select HQ captions automatically" off; the request is for that playback only and expires if no player takes it.
- A ready cut is not carried again: the Processed open goes through the same playback path as #64, whose `UtubotCutController`
  follows the video (`GET /v1/videos/{id}/cuts`) and announces a ready cut with its one-press Apply dialog (or applies it by itself
  when "apply ready cuts automatically" is on). A tile with no cut starts plainly.
- Tests: `UtubotProcessedOpenTest` (4: the tile's captions selected with the automatic setting off, a ready cut offered by the player
  path, no cut and plain play, only the section's cards are Processed). The steps 1-3 tests (parser, client, tiles, presenter) stay.
- Docs: README Features and docs/install.md "Using it" list the section; docs/server.md and docs/captions.md say what its tiles show
  and that opening one selects the HQ captions.
- Verified with JDK 25: `:common:testStutubotDebugUnitTest` (1628 tests, 0 failures, 0 errors, 7 skipped),
  `:smarttubetv:assembleStutubotDebug`, and in `ai-backend` `uv run pytest -q` (1048 passed) and `uv run ruff check` (clean).

## 2026-11-24 (Processed sidebar section, issue 66 step 3)

- The built-in flavor has a sidebar section `Processed` past the other entries and before Settings (`UtubotProcessedSection.ID`,
  a reserved id 26 since `MediaGroup.TYPE_...` lives in the pinned sibling repo), registered in `BrowsePresenter` and
  `SidebarService` only with `UtubotSettings.isBuiltIn()`; the other flavors keep their sidebar.
- Its grid loads `GET /v1/processed` through `UtubotManager.processedObserve(50)`, a backend call, not YouTube; the answer is
  mapped to video tiles in its newest-first order (`UtubotProcessedSection.toGroup`). A tile has its video id, title, thumbnail
  and the processed line in the second title: "HQ captions: ready" (else the newest caption state), "Cut ready: …" with every
  ready preset's label or prompt (else the newest cut state), "Summary ready" when one is stored. The endpoint sends no channel,
  so the tile has none.
- The section keeps the browse cache of #65 (replay, background refresh, in-place id reuse); an empty answer shows
  "No processed videos yet" and a failed one "Can't load the processed videos: …" through `UtubotSectionError`, and a cached
  section keeps its cards when its refresh fails. Opening a tile is unchanged (step 4 is later).
- Tests: `UtubotProcessedTilesTest` (5: field mapping, each part and its state, ready preset labels, order, empty answer) and
  `BrowsePresenterProcessedTest` (5: registration, injected answer loaded into the grid, empty and failed states, a failed load
  with the view gone), following
  `BrowsePresenterCacheTest`'s style. `:common:testStutubotDebugUnitTest` and `:smarttubetv:compileStutubotDebugJavaWithJavac`
  are green with JDK 25.

## 2026-11-24 (update notification, u-tubot#80)

- The scheduled check (`AppUpdatePresenter.startAutomatic`) asks `/app/update.json` on every run (20 s after the start, then every 6 h)
  while "Notify about updates" is on, instead of being gated by the shared checker's 60 second "recently checked" window. The update
  dialog opens over the main menu as before; Back or "Not now" stores the offered version (`UtubotSettings`, dismissed update) so an
  automatic check doesn't offer it again until a newer one, while the manual "Check for updates" shows it. Tests: `AppUpdatePresenterTest`.
- The flavor decides "newer" by the channel's `versionCode` against the installed one (`UtubotUpdateChecker.isNewer`), as the backend
  publishes one per release and a version name can be shared (a build's `-dev` suffix); a manifest without codes falls back to the shared
  checker's version-name comparison. Test: `UtubotUpdateCheckerTest`.
- Review round 2: the dismissal stores the version name and code, so a higher code under the same name is offered again; changing the
  backend or update address clears it. A manifest with no download address is an error instead of "no update", and a cached APK whose
  name matches but whose code does not is discarded so the offered build is fetched. Tests: `AppUpdatePresenterTest`,
  `UtubotUpdateCheckerTest`.
- Parity: the browser extension has no update UI of its own (the browser updates it), so there is no extension row for this feature.
- Verified with JDK 25: `:common:testStutubotDebugUnitTest` (1646 tests, 0 failures, 0 errors, 7 skipped), `:smarttubetv:assembleStutubotDebug`.

## 2026-11-24 (browse cache review round 4)

- Channels multi-grid on a cached replay: only the view's first auto-selection keeps the cached uploads; every later channel the
  user selects loads its uploads (before, a FRESH cache blocked all selections for the whole window). A failed refresh clears the
  skip too. Tests: second channel on a fresh cache, after a failed channels refresh and after a failed uploads refresh.
- A cached rows refresh restores the focused card of a replaced row, as grids do (`BrowsePresenterCacheTest`).
- The cache keeps the added-Home-row metadata (type and channel id, `VideoGroup.setAddedHomeRow`); a replayed row's menus and
  hide section use it (`findAddedHomeRowChannelId` falls back to the group). Entries carry `format_version` (now 2): an entry of
  another version is dropped on read, so old entries aren't misread. Tests: round trip, hidden section, old-version entry.
- PR body: the entry cap is 512 KiB, not 8 MB.

## 2026-11-24 (browse cache review round 3)

- A cache entry now carries the section type that made its groups: a section whose layout changed (Playlists style, History shorts
  history, Channels old look after a restart) doesn't replay the old groups into another fragment. The entry is dropped on the read
  (memory or disk), and a style change drops the cache of the section it changes when the entry is for another layout, so a settings
  change while the presenter runs doesn't replay or save the old layout's groups under the new type. A cache already made for the
  new layout stays (e.g. at the next start the sections are made as rows first). Tests: `UtubotBrowseCacheTest` for a layout change
  in memory and on disk after a restart, `BrowsePresenterCacheTest` for Playlists style (and its cache at the next start), History
  shorts and Channels old look.
- A card removed, hidden or taken from a playlist while a cached refresh is still loading is kept out of that refresh's completion
  save (the load's groups still carry it), and a cache dropped by a removed author during that refresh isn't written back by the
  completion either. `BrowsePresenterCacheTest` drives a two-part refresh with the card removed after its first part, and an author
  removal before the completion.
- On a fresh cache replay of Channels with "auto load" off, the view's auto-selection no longer clears the cached uploads column:
  the replay keeps both columns there too (`BrowsePresenterCacheTest`).
- Docs: `docs/development.md` ("Checking the browse cache") and `ai/APP_INTEGRATION.md` state the layout check and the refresh-save
  filtering.

## 2026-11-24 (browse cache review round 2)

- A cached refresh that completes after the view is gone, or after the cached rows are dropped (an account change), no longer
  removes stale rows through a null view or list: the removal is skipped, so completion keeps the cards (or the cache) instead of
  crashing. An account or locale change also disposes an in-flight cached refresh, so it can't save the old account's or locale's
  rows after the cache is cleared. Tests complete a refresh with null cached rows, with the view gone, and after an account change.
- The channel-uploads multi-grid honours a fresh cache: its replayed channels auto-select a channel (see `ModernChannelsView`), but
  the presenter keeps the replayed uploads and makes no uploads request; only a stale background refresh loads the uploads after
  its channels. A failed uploads refresh shows the cached uploads column again (the channels' arrival had cleared the view's
  column), and the failed attempt isn't retried within the refresh window. Tests drive both columns with a fake uploads presenter.
- A card removed with Hide, Not interested or a playlist removal is taken out of the section's cache at once, so the next focus in
  the window doesn't replay it; removing an author's cards drops the section's cache because it can't patch every row. Test: the
  hidden card is gone from the replayed group and from the cache.
- `BrowsePresenterCacheTest` grew from 6 to 12 tests for these paths; docs: `docs/development.md` ("Checking the browse cache").

## 2026-11-24 (browse cache review round 1)

- A section that emits its rows in parts (Music: `Liked music`, then the music rows; Playlists: one per playlist) now keeps every
  part in one cache write at `onComplete`: the cache of the whole section is built from all the emission's rows, not replaced per
  part. Stale cached rows are taken out only after every part arrived, so a part that hasn't come yet keeps its replayed rows. A
  failed later part leaves the last whole cache and keeps `mCachedContentShown` set, so the cached cards stay on screen with no
  error page; the flag is cleared only once the whole load completes (not on a multi-grid's first column, which would turn off the
  cached uploads column). `BrowsePresenterCacheTest` drives two-emission sections through these cases with a fake view.
- The cache entry cap is 512 KiB (was 8 MiB): the JSON is parsed and written on the thread that shows or saves the section, so the
  cap bounds that stall. A larger entry is discarded (`UtubotBrowseCacheTest`). Cached rows have no page key (they come from cards
  alone): scrolling past replayed cards waits for the background refresh; a loaded row continues as before (stated in
  `docs/development.md` and asserted in `UtubotBrowseCacheTest`).

## 2026-11-23 (browse sections: stale-while-revalidate, issue 65)

- Every browse section now shows its last loaded content at once: `UtubotBrowseCache` keeps the emitted rows in memory and as
  per-section JSON under `files/utubot_browse`, keyed by the locale and the selected account. On focus `BrowsePresenter` replays
  them without a progress bar, then refreshes in the background only when the named setting "Browse refresh" (5, 10, 20, 30 or
  60 minutes, 10 by default) has passed. "Refresh section" and `refresh()` stay manual network loads.
- A cached-content refresh updates in place: rows reuse the old ids (matched by title and position) so a shelf replaces itself,
  rows that are gone are removed, a grid restores the card that had the focus, and a failed refresh keeps the cached cards and
  shows no error page. A row's next page replaces its stored copy (`append`), so scrolling also extends the cache.
- Account changes clear the cache (`onAccountChanged`), locale changes clear it in `onViewInitialized`, and the stored identity
  makes a cache from another locale or account unreadable. The channel-uploads multi-grid keeps its two columns by merging
  groups by position; local grids (queue, blocked channels) stay out because they are already instant and never load YouTube.
  The cache is kept out entirely in flavors without it (`UtubotSettings.isBuiltIn()`): the multi-grid column save checks
  `mBrowseCache == null` too, so the channel-uploads load in Electric Eel/SmartTube has no null dereference.
  Unit tests: `UtubotBrowseCacheTest` (policy boundary, disk restart, identity/invalidation, next page, card fields),
  `BrowseCachePolicyTest`, and the settings test for `Browse refresh`.
- Emulator walk on this host: AVD `tv` in a network namespace with only loopback, `0.json` seeded as the fake last Home content in
  `files/utubot_browse` (identity `en_US|`, `loaded_at_ms` of the run). Home, opened through `HomeLauncherActivity`, logged
  `Show cached section Home` at 19:45:38.678 and the `uiautomator` dump showed the four cached cards (`Cached card one` to
  `four`); the BrowsePresenter log had no `loadRowsHeader`/`updateRowsHeader` for Home. Music, opened next through
  `MusicLauncherActivity`, loaded YouTube and failed with `UnknownHostException` in `getLikedMusicTV` at 19:46:08.733 (its stack
  printed after the next focus). Home focused again at 19:46:07.830: `Show cached section Home`, again no Home load, and the dump
  had the four cards. The fake thumbnail URLs failed in Glide too, so this check covers the rows' replay, not images or a live
  YouTube run.
## 2026-11-24 (R2: disk cache of verdicts and summaries, Retry clears the backend's failure; issue 7)

- Retry (Summary panel, Summary view, AI answer) calls `POST /v1/videos/{id}/retry` first, then asks again; the call failing does not
  stop the request. The countdown of a `delayed` answer does not call it (the backend's own wait is respected). Docs: `ai/CONTRACT.md`.
- `UtubotDiskCache`: ready verdicts and ready summaries survive a restart. Scope = hash of backend address, token and the backend's
  version (`GET /v1/health`); another scope starts empty and the old scope's directory is removed. Entries expire after 3 days (a
  change of the backend's settings does not change its version), at most 2000 verdicts and 300 summaries. Failures, pending jobs
  and transcript states are never stored. Importing or refreshing prompts and setting the default prompt clear the summaries. Known
  limit: a default prompt changed from another device is only noticed after the 3 days or a new backend version.
- Review round 1: `clearSummaries` clears every scope's summaries, including a scope that has not been opened yet or is just the
  previous connection, so a prompt change before any summary request cannot serve a stored text of an earlier run. The backend's
  artifact inventory counts UTF-8 bytes (`LENGTH(CAST(... AS BLOB))`) instead of characters for text, json and vtt rows.
- Review round 4: a summary request that was already in flight when a prompt import, refresh or default change cleared the summaries
  is shown but not stored again; the manager's summary generation moves under the same lock as the clear, so neither the memory nor
  the disk gets the old prompt's text back. `UtubotSummaryCacheTest` waits a blocked request through a refresh and checks both caches,
  then a new request on the same backend version.
- Review r1: a connection switch while the disk cache is being opened no longer publishes the old scope over the new one (the opening
  captures the connection generation under the disk lock and drops what it loaded when the generation moved); `UtubotDiskScopeRaceTest`
  blocks the read through a token switch. The extension parity matrix and `ai/CONTRACT.md` ("Clients") record that the 3-day disk cache
  is TV only, and the archive docs and `store` log match the opt-in LRU eviction (a just stored file is never evicted right after).

## 2026-11-24 (CI app job: Robolectric no longer downloads at test time)

- Every Robolectric test class failed in CI since 23 Nov at `MavenArtifactFetcher` (an `IOException` while Robolectric fetched its
  android-all jars from Maven Central during the test run). `gradle/robolectric-offline.gradle` (applied in `common` and
  `smarttubetv`) now resolves the instrumented jars for sdk 28, 30, 33 and 34 as Gradle dependencies, copies them to
  `build/robolectric-deps` (`copyRobolectricDependencies`) and sets `robolectric.offline=true` plus `robolectric.dependency.dir`
  for every test task. Cause of the red CI: Maven Central answers 429 (Too Many Requests) to the GitHub runners, for poms and for the 150 MB jars; the CI action now installs a Gradle init script that sends every Central repository to Google's mirror
  The workflow also caches the jars. Add the artifact to that list when a test uses a new `@Config(sdk = ...)`.

## 2026-11-23 (director's cuts playable from lists and the player; u-tubot#64)

- Picking a ready preset in a picker opened from a list no longer asks a player for its length (and no longer claims a different
  length): `UtubotCutController.toggle` answers false without a player of that video, the menu carries the cut with `applyOnOpen`,
  and `PlaybackPresenter.openVideo` starts the video through the normal playback path with the cut applied as it opens.
- The player has the picker: `UtubotCutAction` puts "Director's cut…" next to the video stats button (`VideoPlayerGlue`), only in
  the built-in flavor with a backend, and `UtubotCutController.onButtonClicked` opens the same picker for the playing video.
- A ready cut announced at the video start offers a one-press Apply dialog; Settings, u·tubot gained "Apply ready cuts
  automatically" (default off), which applies such a cut by itself instead of offering it.
- A cut picked before the length is known waits for it instead of saying the lengths differ; the message now only appears for a
  real mismatch of the video that plays (`toggle` and `tryApplyPending`). A finish clears the applied cut, so a list picker for that
  video carries the cut to the reopened video instead of turning off a cut that is no longer playing.
- A cut that counted as pending for another video is dropped at the open, so no stale pending cut can claim a different length for
  the video that plays.
- Review round 1: a destroyed view the presenter still returns and a released engine no longer count as "the video that plays"
  (`isLivePlayer` requires `isEngineInitialized`), so the list picker of a just-played video always starts it with its cut instead of
  toggling/queueing against a dead player. The Apply offer closes at the next video and its press compares the cut's `videoId` to the
  current video; `tryApplyPending` drops a pending cut of another video instead of comparing only lengths.
- Unit tests cover the list picker (no player, another video, unknown length, real mismatch), the carried cut on open, the stale
  pending cut, the automatic apply, the ready-Apply dialog and its press after a playback change, a released player for the same
  video, and `UtubotCutAction.isAvailable`. Docs: `ai/APP_INTEGRATION.md` (player button, ids row, behaviour), `docs/development.md` ("Checking the director's cuts").
- Emulator walk (mock backend, 2026-11-23): the harness requested cut skipped 60 -> 108 s (`2 skips, keeps 2:36`); a ready cut at the open
  showed the Apply offer, which applied on one press; with "apply ready cuts automatically" on it applied without a dialog; a cut built for
  200 s on the 240 s video showed the different-length toast and stayed off. The app's list picker and the player button cannot be driven
  there: the mock has no browse content and the app's screens play YouTube videos only (docs/development.md notes the device pass).

## 2026-11-21 (director's cuts checkpoint 4 review round 1; live modelgate STT limit)

- EVR-520 blocking item fixed: a failed service-worker registration no longer strands the Cuts
  queue. `serviceWorker.ready` never settles when registration fails, so `takeSharedItem()` now
  races it with a timeout that starts first (1.5 s), and the tab starts `load()` and its 3 s
  poller before taking the shared link. Chrome with site data blocked, Firefox private windows
  and a proxy that does not pass `/sw.js` therefore keep the queue; the old code left the tab
  blank. The browser check is 69 checks (was 67): a `/sw.js`-404 context asserts the queue
  still lists its cards; the code at c5b6b44b fails both new checks with 0 cards.
- The Share target needs HTTPS and an installed app (Chrome builds a WebAPK only from an
  installed PWA); docs/server.md says so. The manifest now carries 192 px and 512 px PNG icons
  rendered from `icon.svg` beside the SVG one (Chrome's install is unreliable with an SVG-only
  manifest and no real WebAPK means no Share sheet entry).
- The mic's `dataavailable` handler now checks the attempt: an abandoned recorder's last chunk
  cannot join the new recording's upload when the owner taps Speak again after a cancel.
- `save_set` refuses the reserved `cut-presets` id unless the cut store writes it, so an import
  or `PUT /v1/prompts/sets/cut-presets` cannot silently drop the owner's saved presets.
- `tests/webui_demo.py` honours the optional `PORT` argument (`APP_PORT`, LLM port = port + 1)
  instead of always binding 8791, so a reviewer can run it beside another demo.
- Live modelgate STT (EVR-464) refuses a chunk over about 55 s (upstream 500 "Engine not
  started"; EVR-524). `[speech] max_record_s` defaults to 50 now (also the sheet's fallback), so
  one recording stays under it; a longer description is spoken in several taps and the answers
  append to the box. docs/server.md, config.example.toml and the CONTRACT say the limit and why.

## 2026-11-21 (director's cuts: saved presets, TV parts, Share target, checkpoint 4)

- The cut sheet saves a description as the owner's own preset: a name field and "Save as preset"
  write the user's `cut-presets` prompt set (`POST /v1/cut-presets`), so it becomes a chip on
  later sheets and a row of the TV picker. The Cuts tab lists saved presets with Delete
  (`GET`/`DELETE /v1/cut-presets`); the same name and description replace the earlier copy, and
  the set never shows in the summary prompt pickers. A built cut carries the saved label.
- A ready cut now shows its kept parts on the TV too: under each ready preset the picker lists a
  read-only "Kept parts" category (one line per part, "2:10 - 3:05  The demo", with the summary
  above them), so the owner can judge a cut before applying it (`UtubotMenu.partsCategory`,
  `UtubotCutController.formatPart`).
- The phone web UI is a PWA and takes Android's YouTube Share button: `/manifest.webmanifest`
  declares `/shared`, `/sw.js` keeps the newest shared link in the Cache API and redirects to the
  Cuts tab, and the page takes it once and starts a waiting request for that video's sheet. The
  manifest and the worker are public static files; CSP gained `manifest-src 'self'`.
- EVR-514's follow-ups are closed: the check's nonce is five base36 digits (every millisecond
  differs) instead of ten values; the mic keeps an `uploading` gate and a per-attempt counter, so
  a cancel during an upload cannot re-enable Speak for a second stream and a late `stop` event
  from the abandoned recording cannot upload or wipe the new one.
- The site's `Permissions-Policy` now allows the microphone for its own origin
  (`microphone=(self)`); camera and geolocation stay off. The old `microphone=()` would have
  refused a real phone's Speak tap (the browser check's fake stream hides that on a desktop).

## 2026-11-21 (director's cuts on the TV, second review round)

- An engine release no longer ends the follower of the video that stays: the HQ dialog's format change, the fixer's restart and the
  Home round trip release and initialize the engine and load the same video with no `onNewVideo`. `UtubotCutController.onEngineReleased`
  now only stops the skipper and the poll; the follower stays (`onFinish` ends it), so a request waiting or building through the
  restart is still followed, and the menu's next request is followed too (the follower keeps its video id). A new controller test
  covers both (the follower is injected into `UtubotManager`; the release path fetches a request that the old code dropped).
- A reload of the same video re-arms a cut that was still waiting for the video length: `onNewVideo` remembers `mCut` or `mPendingCut`
  before `stopSkipping` clears them, and only then wipes or re-arms.
- Known for the real-device pass (u-tubot#1): chapter markers still write straight to the seek bar
  (`SuggestionsController.addChapterMarkersIfNeeded`), so on a chaptered video the order of the `onMetadata` calls may hide the cut's
  dims (or replace the chapters); the sponsor colours race with chapters upstream too. Route them through `UtubotCutSeekBar` or check
  the order on the device.

## 2026-11-21 (director's cuts voice, checkpoint 3)

- The phone cut sheet gains a Speak/Stop mic (`MediaRecorder`, opus/webm first, mp4/aac fallback)
  and its recording goes to `POST /v1/speech`. The backend posts the audio to modelgate
  `/v1/audio/transcriptions` with `[speech] alias` (EVR-464) and returns only the text; nothing is
  stored, and the log has client, alias, bytes and duration, never the content. The text lands in
  the description box and stays editable: it is not sent automatically, and Build is still a tap.
- The upload has its own cap (`[speech] max_upload_bytes`, 4 MiB) through a per-path body-limit
  override, while the global `security.max_body_bytes` (256 KiB) stays for every other route. A
  per-user rate limit (`[speech] per_user_per_min`) stops retry loops; busy/timeouts answer plain
  "Speech service is busy, try again or type it." The sheet reads the recording limit
  (`[speech] max_record_s`) from `GET /v1/me`; the mic stops itself at that length.
- The webui check stubs `getUserMedia`/`MediaRecorder` with a fake webm blob and walks Speak → Stop
  through the real route; it asserts the text is in the box, focused, editable and not sent
  (the request is still waiting).
- Opus's merge note from EVR-509 is folded in: `onEngineReleased` keeps a ready `mPendingCut` that
  is still waiting for the video length, and `onEngineInitialized` restarts its poll (the same
  rearm as `onNewVideo`).

## 2026-11-20 (director's cuts on the TV, checkpoint 2)

- The video menu gains "Director's cut…": the picker of the cut presets with their state (ready shows "kept of total", again = off),
  a build request for a `none` preset, and "Describe on phone…" — a waiting request whose short address (`<backend>/cuts/<id>`) shows
  as a QR sheet (`UtubotCutQrView`) over the playing video, made on the device; Back takes it away, the video is not paused. The
  modern video-menu dialog cannot render QR categories (only the settings dialogs can), which is why the sheet is its own view.
- While playing (`UtubotCutController`, next to `SponsorBlockController` in `PlaybackPresenter`, gated by `isBuiltIn()`): when a video
  opens, `UtubotCutFollower` checks its cuts once (a ready cut is announced) and long-polls a waiting or building request (10 s polls,
  30 min cap, 5 errors) until it is ready, then the cut applies from the current position. A cut of another video length (±2 s) is not
  applied. Skips run through `UtubotCutSkipper`: only a crossing the playback made by itself skips (a seek of the user wins and
  plays), and the jump extends past sponsor segments set to skip that overlap or touch the destination (`SponsorBlockController.
  getActiveSegments()`), so the sponsor block's watcher finds nothing to jump at where the cut lands — one jump, not two. Every skip
  shows a transparent "Skipped 1:20" dialog with a Back for 5 s. The skipped parts are dimmed on the seek bar: the sponsor block's
  writes go through `UtubotCutSeekBar` now (its reset keeps a cut of the same video, its own markers are laid next to the cut's;
  without a cut it behaves exactly as before).
- The emulator check runs the real controllers against the mock backend's new cuts routes (`CutsHarnessActivity`; the mock's builds are
  ready after `--cuts-delay`, `/__mock/cuts` sets a ready cut, the cut document skips 25–45 % and 70–85 % of the video).
  Unit tests: `UtubotCutSkipperTest`, `UtubotCutFollowerTest`, `UtubotCutSeekBarTest`, `UtubotCutsParserTest`, `UtubotCutsClientTest`.

## 2026-11-13 (tests and agents never hit YouTube, issue 35)

- Owner rule made enforceable end to end (backend work, see `ai-backend/DEVLOG.md`): recorded/replayed YouTube fixtures
  (`ai-backend/fixtures/youtube/`, sanitized cassettes; `utubot youtube-record` records, owner only), an offline dev-proxy mode for the
  real backend (`[youtube] offline = true` — emulator and `UtubotBackendE2eTest` runs against it touch no YouTube server), and a
  DNS-level network guard in the pytest suite (yt-dlp, httpx and resolver refusal, autouse). Docs: `docs/development.md` ("Offline mode"),
  root and backend `AGENTS.md` (real YouTube access only through production), `ai/CONTRACT.md` (`reason: "offline"`), `config.example.toml`.

## 2026-11-13 (HQ captions did not show, issue 31)

- Report from a real TV (Android TV 14, Modern skin): the job finished, the TV fetched `/captions` and `/captions/tr.vtt` (200, 48 KB)
  and nothing appeared. Root cause (found in the player's log, track selection and the order of events): `ExoPlayerController` selected
  the HQ track when the tracks appeared, which also starts the download of the file, and about 1.5 s later `VideoStateController.onMetadata`
  ran `restoreSubtitleFormat()`: the subtitle choice saved in the settings ("no subtitles" by default) was applied again, which cleared
  the selection override ("Something went wrong. Selected track not found for renderer=2") and every later selection pass found no match.
  Not the cause: the MIME type, the numbered cues (the file parses), the language, the renderer, the style.
- Fix: `UtubotCaptions.mayRestoreSavedChoice` (what is selected is the HQ track of this video: the saved choice is not applied;
  the track of another video or any other track gives way as before). `UtubotCaptionsRestoreTest` runs the real `VideoStateController`
  and fails without the guard. Also: the HQ track is picked by id (`TrackSelectorManager.findBestMatch`; YouTube's track in the same
  language comes first in the list and won the match by language, and `selectFormat` took the two for the same pick), the CC button
  follows a track the app picked (`PlayerUIController.onTrackSelected`), and the subtitle tracks are read again after the tracks changed.
- Live: `UtubotCaptionsFollower` (on `UtubotScheduler`) asks for the captions of the playing video, polls a queued or running job every
  10 s (at most 2 h, 5 errors) and tells the player when they are ready; the player opens the source again with the track (`prepare(source,
  false, false)`, the position is kept, about 1-4 s of rebuffering), selects it (asked-for captions always, late ones by the setting)
  and toasts "u·tubot captions ready" only for a job that finished while playing. `Prepare HQ captions` tells the follower for the video
  that plays.
- Persistence: `UtubotCaptionStore` keeps the downloaded VTT under `files/utubot_captions/<video id>/<lang>.vtt` (+ `index.json` with the
  labels; the files are the truth, a lost index costs the labels). Only WebVTT of at most 4 MiB is stored, written beside the file and
  renamed, never replaced, never deleted, and a change of backend does not touch it. `UtubotCaptions.attach` merges stored tracks even
  without a backend; the backend's own answer is only used for tracks not stored yet. Unit tests: `UtubotCaptionStoreTest`,
  `UtubotCaptionsOfflineTest` (a restart, the backend gone, a change of backend, a failed download retried).
- Verification never touches YouTube (owner rule): the first runs on the emulator did play a real video (before the rule reached
  this work; their screenshots were dropped); everything kept was redone with a debug-only harness, `CaptionsHarnessActivity`, that
  plays a generated local MP4 through the real `ExoPlayerController` and `TrackSelectorManager`, with the mock backend serving the real
  `tr.vtt`, in a network namespace with no route out (`docs/development.md`, "Checking the HQ captions"). Checked: a job that finishes
  while playing (toast, track listed and selected, cues, position kept), the captions from the store with the backend off after a
  restart, auto-select off (offered, not selected), picking "Subtitles disabled" and the track again. Screenshots: `docs/screenshots/captions/`.
  The harness does not run the app's screens, so the saved-choice clash itself is covered by the unit test, not by the emulator.

## 2026-11-12 (server messages in the app, issue 25)

- The server's words win: `UtubotStateText.noCaptionsShort` (the passive panel) used the local "press Info to transcribe" whenever
  `can_transcribe` was true and ignored `message`, so the "Captions are temporarily unavailable..." text of the caption-limited
  answer never showed. Panel, Summary view and AI answer now show `message` and use the local strings only without one.
- Transcribing shows the estimate next to the percentage ("Transcribing… 40% (~4 min)"); a delayed answer shows the server's `error`
  and a one-second countdown to the next request (`UtubotCountdown` on the existing `UtubotScheduler`, `State.retryInSec`; the old
  single timer is the countdown's last tick). The Summary view's focus is not pulled to Retry on every tick (it moves only when the
  phase changes).
- `UtubotAnswerModel` (the AI answer) now waits like the Summary view: retries a delayed request after its time and follows a running
  transcription with `GET /transcript` (4 s) until the answer can be asked for. Before, an auto-started job left it on a stale
  "Transcribing…" until Retry.
- `duration_s`, `title` and `channel`: `insight`, `summary` and `transcribe` all send them (`UtubotClient.addMeta`, tested for each).
  The gap found: `Video.from(Video)` copies the media item and the badge but not the duration field, so a copied card could send no
  length; `UtubotMeta.durationSec` now falls back to the media item. `GET /transcript` takes the same optional fields only as a hint
  for its estimate and the app re-asks the summary (with metadata) after it, so it sends none. The app has no `ask` call.
- Settings tile icon: `settings_utubot.png` (302x302 RGBA, white on transparent) replaces `settings_aislist` for the u·tubot entry
  (Content filtering keeps the crossed-out "AI"). `assets/brand/render.py` renders it from `utubot-symbol-mono.svg`: the tile is
  dropped, white and the light dot stay, the grey u and ring become holes (read from the render's luminance, so antialiased edges are
  exact), then it is fitted into the canvas and padding measured from `settings_about.png`. `UtubotBrandingTest` checks the tile, the
  canvas, the padding and that every visible pixel is white.
- Checked on the emulator (Modern skin, mock backend, real cards): the panel with the server's caption-limited message, with an auto-started
  "Transcribing… 40% (~4 min)", with the server's delayed error and a live "Retrying in 39 s"; the u·tubot tile in Settings; the panel
  requests carry `title`, `channel` and `duration_s` (`/summary?wait_ms=20000&prompt=panel&title=Gabriela&channel=KATSEYE&duration_s=198`).
  `scripts/emulator_mock_backend.py` got `message`, `estimate`, `retry_after`, `progress` and the mode `auto_transcribe` for this.
  Screenshots: `docs/screenshots/r2/`.

## 2026-11-12 (own identity)

- New symbol: a play triangle holding a lowercase u, the interpunct a lime ball on its tip (an indigo ring cuts it off the white tip), on an
  indigo rounded square: three flat colors, no fonts, nothing near YouTube's red. Refined from the first draft with a larger, bolder u (the
  margin to the triangle's edges is measured, not guessed) and checked at 48 to 160 px on dark and light backgrounds. SVG sources, wordmark
  and banner in `assets/brand/`; `uv run assets/brand/render.py` (cairosvg pinned) renders the `stutubot` PNGs (icon, alternative icon,
  banner, the grey/red/default header logos) and the previews, and stops when the banner no longer repeats the symbol and wordmark markup.
  The `-v30` icon variant is gone: the same PNG serves every API level.
- Release notes (Settings, Updates) read this repository's releases (`api.github.com/repos/evrenesat/u-tubot/releases`) and list only the
  tags starting `utubot-v` (`release_notes_tag_prefix`, `GitHubReleases.parse(json, tagPrefix)`), newest first, the installed version bold
  with "(installed)". When GitHub can't be reached the changelog of the backend's `update.json` stands in (`fallbackToUpdateChannel`, not
  cached). It is the only release-notes view: the short About has none. Tests: `GitHubReleasesTest` (filter, order, drafts, installed),
  `GitHubReleasesLoadTest` (the tag filter over HTTP, GitHub's errors, the fallback and its own failure).
- About (short, the flavor's): Server (the backend address and a QR code of it, or "Not set up" which opens the setup), Feedback (issues),
  Releases, Git repository, all of this repository; no Donation; one credit "Based on Electric Eel and SmartTube" that opens QR codes of both
  repositories. `UtubotAboutTest` drives the dialog (rows, the address each QR code holds); `UtubotBrandingTest` checks every address and
  array of the flavor and the name.
- Settings, Debugging (Submit data to Electric Eel's server) is hidden in the flavor and `DataSubmitter.autoSubmit` does nothing without a server;
  the Danish and Finnish strings that said "Electric Eel" and the Android TV search label (default and Turkish) say u·tubot.
- README header with the symbol and a permanent disclaimer; `AGENTS.md` and `docs/development.md` say `main` is the default branch and
  work lands by pull request (`master` mirrors Electric Eel).
- Still upstream-named, on purpose or out of scope: the credit row and README credits; the "electriceel-storage" server protocol of
  Settings, System, Storage sync; the `SmartTubeBackup` backup folder name; internal package names and the `org.smarttube` search authority.
- Screenshots (Modern skin, emulator): `docs/screenshots/branding/`.

## 2026-11-12 (audio when captions are limited)

- Backend only: when YouTube limits the caption API the audio is transcribed instead of answering "delayed" (policy permitting), the
  caption class is probed by one background request after a cooldown, plus review follow-ups of the engine chain and the yt-dlp runtime
  option. Details in `ai-backend/DEVLOG.md`, `docs/server.md`, `docs/captions.md`, `ai/CONTRACT.md`.

## 2026-11-12 (app review follow-ups)

Findings of the review of PR 20 (app round 1), each with a unit test.

- Caches: `UtubotManager` kept the prompt list for the session (`mPrompts`) and the summaries, verdicts and captions of the backend it
  was loaded from. `UtubotSettings` now notifies a connection listener when `setUrl` or `setToken` really changes a value, which
  covers `applySetup`, `setUrlManually` and the pairing at one place; the manager drops everything, the session prompt included
  (a key of another backend's list). Choose default, Import and Refresh drop the prompt list themselves (also when they fail: the
  backend may have changed before the error), which covers the pending prompt sets of `UtubotSetupFlow.importPendingPromptSets` too.
  A summary, verdict, prompt list or caption list that arrives after a switch is not stored (`isCurrent` compares the client's
  backend and token with the settings'): `UtubotConnectionCacheTest` holds a request open across a token change.
- Security: `authorizationFor` compared `startsWith(baseUrl)`; `https://u.example.com.evil.net/x` got the token. It parses both with
  OkHttp `HttpUrl` and compares scheme, host and port, and requires the path to be under the backend's path by whole segments (a dot
  segment can't climb out).
- Updates: an update found while the player was open was dropped by `showUpdateDialog` and the schedule had counted the check as
  done (6 hours). `AppUpdatePresenter` now reports it (`UtubotUpdates.onUpdateDeferred`), the schedule retries in 5 minutes and
  `UtubotAppHooks` brings the retry forward to 5 seconds after a non-player screen resumes. `check()` still refuses to start
  during playback or over a dialog, so nothing is prompted while playing and a long film causes no repeated downloads.
- `SharedModules` `appupdatechecker2` (read at the pinned checkout): `AppVersionChecker` reads `downloadUrl*` as plain `Uri`s,
  `AppDownloader` only tests `URLUtil.isValidUrl` (accepts http, file, content, ...) and fetches with OkHttp; neither looks at the
  scheme or host. `UtubotUpdateChecker` overrides `onChangelogReceived` and passes on only https or private-host http addresses
  (judged by OkHttp's own parse of the string, so a parser difference can't let a different host through).
- Settings: `setUrlManually("")` removed the token but left `update_url`, so the old server kept being checked.
- Panel: with the Summary view open, `UtubotPanelController.handleKey` restored the view's focus only for the D-pad; OK/Enter went
  to the card under the view whenever the grid had the focus (the restore is posted, so a key can land first). Select keys
  (`UtubotKeys.isSelectKey`) are used there as well, and the rest of that press is swallowed.
- Installer label (owner's TV: "App installed" showed `com.liskovsoft.smartyoutubetv2.tv.ui.main.MainAp…` and the generic icon during a
  self-update). The manifest was not missing anything: `<application>` has `label`, `icon`, `banner` and `logo` in main and `aapt2 dump
  badging` of every published APK (0.2.0 to 0.3.0) and of this branch's debug APK shows `application-label:'u·tubot'` and
  `application-icon-*`. That class name is `ApplicationInfo.loadLabel`'s last fallback, taken when the label resource can't be resolved,
  i.e. an installer reading the package file without its resources. The label is now a literal in `src/stutubot/AndroidManifest.xml`
  (the first thing `loadLabel` returns, no resources needed). The icon is always a resource, so the generic icon in such an
  installer is not something the app can change. Not verified on the TV (no device here); to check it: update from a build
  without the literal and look at `adb shell dumpsys package dev.utubot.tv | grep -iE "labelRes|nonLocalizedLabel|icon="` and the
  installer's log for "Failure retrieving text".
- `UtubotBadgeController` (the value of a `WeakHashMap<Activity, ...>` in `UtubotAppHooks`) held its activity and its badge view
  (which holds the activity as its context) strongly; both are weak references now. `mReturnFocus` was already a weak reference and
  is cleared in `closeOverlay`.

## 2026-11-12 (fast transcripts)

- Backend only (no app change): videos without captions are transcribed automatically under the per-user policy (`auto_transcribe`),
  by an engine chain with chunked parallel ASR, the original-language audio track and per-class YouTube breakers (issue #19). Details in
  `ai-backend/DEVLOG.md`, `docs/captions.md`, `docs/server.md`, `ai/CONTRACT.md`.

## 2026-11-12 (R4: phone web UI)

- Backend only (no app change, so no automatic release): the web UI at `/` was rebuilt as a phone-first control page with
  password sign-in, per-user settings (`/v1/me/settings`), a live model list, status, jobs control and user admin. Details in
  `ai-backend/DEVLOG.md`, usage in `docs/server.md` (Web UI, Per-user settings), wire in `ai/CONTRACT.md`. Screenshots under
  `docs/screenshots/webui/`. The TV will read the pushed settings in a later release; R5 adds the enrollment link and QR.

## 2026-11-12 (app round 1: passive panel, Summary view, transcripts, auto-update)

- Real-TV report (0.2.0, Modern skin): the screen dimmed, no grid, the panel over the top bar. Reproduced on an Android TV 14 emulator
  with the 0.2.2 release and then with this branch; evidence in `docs/screenshots/r1/` (`before-*`).
  - Dim: Electric Eel's own screensaver (`ScreensaverManager`: 60 s without a key press dims to 80%). The old panel consumed keys
    before `MotherActivity` could end the dimming (a Back that went back to the grid left the screen dark), and the focus inside its
    Spinner's popup window never reached the activity at all. Used keys now end the dimming (`UtubotPanelController.dispatchKeyEvent`).
  - Panel: a full-height strip over the top bar with a focusable Spinner and ScrollView, never hidden when the focus left the cards, so
    it stayed up over other sections and empty pages. Replaced by a passive corner card below the top bar that follows the focus.
  - Empty grid (the dump with `modern_browse_content` without children): not the panel. `UtubotManager.resolve`, zipped into
    `HiddenVideoResolver`, finished on the io thread of its last assess call, and `BrowsePresenter` showed the rows from there: the
    adapters of the grids were changed off the UI thread. With the main thread inside a layout this throws ("Cannot call this
    method while RecyclerView is computing a layout or scrolling", logged as `updateRowsHeader error`, with the stack of the io thread
    captured on the emulator) and cancels the load. The grid then has no visible rows: `ModernBrowseFragment` fades the first rows in
    (`setAlpha(0f)` and an animation) from that same thread, and `uiautomator` leaves out what isn't visible, which is how the dump
    showed `modern_browse_content` without children (the alpha itself was not measured). 3 of 12 cold starts of the Modern skin showed an
    empty screen and logged the error without the fix, 0 of 12 with it. The resolver now emits on the main thread
    (`UtubotAssessFlowTest` fails on the io thread).
- Panel timing: `FocusDebouncer` (every focus change or D-pad key starts the pause again, default 1.8 s, Settings 1/1.8/3/5 s),
  `PanelCoordinator` (when it is up: only for a card of the list, hidden for anything else, a card that goes away, pause, the view),
  `RequestGeneration` (answers for a card or prompt that was left are dropped). First Back hides the panel and keeps the focus.
- A bug found on the emulator: after Back closed the Summary view the focus went back to the card but the panel never returned:
  the framework refocused the card while the view closed, and the later `requestFocus` of the same card gave no focus event. The
  controller looks at the focus once the view is gone.
- Summary view (Info, or "u·tubot summary" in the menu; Menu stays the video menu): prompts left (400 ms rest, OK keeps the prompt),
  text right (page scrolling), title, source, indicator and Retry on top; the AI answer uses it too.
- Transcript states, coded against the backend branch `fix/youtube-pacing` and tolerant of its absence: `needs_transcript`,
  `delayed` (retry after `retry_after_s`, bounded 1 s to 10 min, only while the card or view is shown), `transcribing` (progress polls
  every 4 s). The manager caches only `ready` summaries (a test fails if a transient state is kept).
- Auto-update: `UtubotUpdateSchedule` (20 s after the start, then 6 h, 5 min retry when a check can't happen), the stored `update_url`
  or `<backend>/app/update.json` derived at read time for installs that typed their backend on 0.2.0. `UtubotUpdateManifestTest`
  parses the real manifest shape (`downloadUrlList_<abi>` wins over `downloadUrlList`). On the emulator the automatic check
  (30 s after the start) and "Check for updates" both opened the update dialog from the mock's `/app/update.json`; Install update
  reached the system installer.
- Verified on the emulator in the Classic and Modern skins: cold start, panel waiting/loading/ready, no panel on the sidebar,
  after a section switch and during the player, Back, Info view, transcript and delayed states, Settings. The mock backend is
  `scripts/emulator_mock_backend.py` (`docs/development.md`).

## 2026-11-12 (continuous delivery)

- CI: `utubot-ci.yml` (named apart from the inherited `CI.yml`, which differs only by case) tests the backend (ruff, pytest) and the
  app (`:common:testStutubotDebugUnitTest`, TV module compile) only when their files changed; one run with a conclusion per commit.
- Releases: a merge to `main` that touches the app (compared with the newest `utubot-v*` tag) starts `utubot-release.yml` after the
  app tests pass. Version `<utubot.version>.<next patch>`, `versionCode = major * 1000000 + minor * 1000 + patch` derived in
  `smarttubetv/build.gradle` (a run counter would differ between the automatic and the tag path). The release carries APKs,
  `SHA256SUMS`, `release.json` and notes from `## Unreleased` (new lines only) or the commit log. Manual `utubot-vX.Y.Z` tags still work.
- Backend: `utubot app sync-github` publishes the newest release into the update channel after SHA-256 and signing-certificate
  checks (`apksigner`, or a built-in v2/v3 reader when `apksigner_path` is unset) against `[app] signing_cert_sha256`; idempotent; optional `keep_versions`. Releases without `release.json` (0.2.x) are read
  from file names and `SHA256SUMS`. Scripts: `scripts/utubot_release.py`, tests in `ai-backend/tests`.

## 2026-11-12 (0.2.2: review fixes)

- Manual backend URLs go through `UtubotSetup.requireUrl`; the update URL is derived by URI resolution (origin + path + `/app/update.json`).
- `setUrlManually` clears the token and pairing flag when the origin changes. The import log omits the query. `applySetup` returns
  whether pairing is needed; re-importing on a paired device no longer opens the dialog. Version 0.2.2 (code 4).

## 2026-11-12 (0.2.1: setup import and pairing UI)

- Real-device report on 0.2.0: Import setup did nothing, Settings showed no Import setup / Pair with code. Reproduced on an
  Android TV 14 (x86) emulator. Root cause of the silent import: `UtubotClient.fetchSetup` used `BufferedSource.readUtf8(64 KiB)`,
  which throws `EOFException` (null message) unless the body is at least that long, so every import failed and the toast read
  "failed: null". Now a bounded stream read; errors are mapped to a reason (DNS, TLS, timeout, connect, HTTP status, bad file).
- The 0.2.0 list did contain Import setup, but Pair with code sat below the switches (off-screen on a TV); the list is now built
  by `UtubotSettingsPresenter.buildCategories` in the fixed order and covered by a test.
- `SimpleEditDialog`: the URI field makes keyboards send Go (not Done), which was ignored; every submit action is handled, the
  field declares Done, Back with the keyboard up is consumed, an empty value says so.
- First-launch prompt is a choice (Import / Not now / Don't ask again) shown on every launch until configured; pairing ends with
  an automatic connection test and "Paired as <user>". A typed backend derives `<backend>/app/update.json`. Version 0.2.1 (code 3).

## 2026-11-12 (release preparation)

- Setup import: the backend serves `/setup.json`; the app's Settings, u·tubot, Import setup fetches it (bare host to
  `https://host/setup.json`, full URL as typed, http only for private addresses), stores backend and update URLs and the
  switch defaults, then opens the pairing dialog. First launch without a backend offers it.
- No baked backend: `UTUBOT_URL` defaults to empty and the `stutubot` flavor has no update URL of its own. The update checker
  reads the stored `update_url`; without one nothing is checked.
- Release signing: `stutubot` release APKs are signed from `UTUBOT_KEYSTORE*` environment variables or `keystore.properties`; the
  build fails with a message when they are missing. Version 0.2.0 (code 2). 0.1.0 was a debug build signed with a debug key: it has
  to be uninstalled once before 0.2.0 installs.
- APK names `u-tubot_<version>_<abi>.apk` (arm64-v8a, armeabi-v7a, x86, universal). `utubot app publish` takes several APKs, writes
  `downloadUrlList_<abi>` keys, `latest.json` and stable `/app/latest/<abi>.apk` redirects; the landing page shows the downloads.
- CI: `utubot-release.yml` builds and publishes release APKs on `utubot-v*` tags; inherited Electric Eel workflows are guarded to
  run only in their own repository.
- Removed deployment-specific hosts, paths and gateway scripts from the tree; user documentation added under `docs/`.

## 2026-11-12 (integration and first deployment)

- Merged the app and backend branches into `feat/ai-layer`.
- Backend deployed behind a hardened systemd unit; verified health, auth, prompt sets and a real HQ caption job (yt-dlp,
  faster-whisper small int8, VTT served). Published APK 0.1.0 (debug-signed) with `/app/update.json` in Electric Eel's format.

## 2026-11-12 (completion pass)

- Verified the flavor, settings, pairing, assess hook, menu, panel and captions against the requirements.
- Captions are fetched with the `Authorization` header (host-scoped) instead of `?token=`; `UtubotClient.captionUrl` is token-free,
  new `authorizationFor`.
- Added `UtubotBackendE2eTest` and ran it against the real backend with a mock LLM; unit tests green.
- `ai/CONTRACT.md` now carries the pairing, `/app` and admin addendum; wrote `ai/APP_INTEGRATION.md`.

## 2026-11-12 (first implementation)

- Wire contract v1, the `stutubot` product flavor with BuildConfig defaults, client, settings, assess hook (HiddenVideoResolver and
  VideoGroup), context menu items.
- Renamed the layer to u-tubot, added pairing (6-digit dialog, first-launch prompt).
- Summary side panel and HQ captions in the player.
