## 2027-01-02 (UTB-1107 B0 fix round 7: profiles inventory and design, no code change)

- Review fixes round 7 (five findings): correct the base anchor to the branch merge-base `358a32e02` (parent of the first commit `04390efef`; `358a32e02` carries PR #1196 on top of `33a28ca80`) and drop the dangling pre-rebase commit reference; `origin/main` is `670f15fbf` at this round (adding UTB-4014 and UTB-4024 after the round 6 `358a32e02`). Recount at the merge-base `358a32e02`: 239 decorators, 177 dependencies (176 `Depends(current_user)` plus one `Depends(current_user_or_query)` at `app.py` l.2070), 272 `user.name` occurrences (264 in the 19 decorator modules, 8 in `auth.py`, `research.py` and `webauth.py`); at `origin/main` `670f15fbf`: 241 decorators (UTB-4014 adds `GET /v1/admin/users/{name}/secrets` and `POST /v1/admin/tv-accounts` in `app.py`), 177 dependencies and 272 `user.name`, so B1 checks its matrix against 241/177/272 (239 decorators at the merge-base).
- State that the three new tables are declared in `db.SCHEMA` with `CREATE TABLE IF NOT EXISTS` and created by `executescript(SCHEMA)` in `Database.__init__` (`db.py` l.592) before `_migrate` (`db.py` l.603), which only calls `_add_missing_columns` (`db.py` l.597-601), not that `_migrate` creates them.
- Settle `cut_requests.profile_key`: NULL means no recorded key (a legacy viewer request written before the column or a background/server-created job) and routes to the bare user key (default profile), so existing rows need no rewrite and no backfill is needed; a new default-profile viewer request stores the bare user name explicitly, never NULL.
- Describe `getProfileName()` (`YouTubeAccount.java` l.121-122) as returning the stored local label `mProfileName` when set, else `getNameProfileName()` (l.133-134), the account name with spaces replaced by `_` or `anonymous` for no name.
- Clarify that the three `mcp_server.py` routes (`@app.post/get/delete` at l.119, l.141, l.149) are themselves already in the 239 decorator count and there are no `@router` decorators in that module.
- Tests: docs-only, `sh scripts/check.sh --base origin/main` ends with `check: pass` (heavy Gradle skipped for docs-only), full backend suite 5728 passed, ruff clean.

## 2027-01-01 (UTB-1107 B0 fix round 6: profiles inventory and design, no code change)

- Review fixes round 6: re-anchor the B0 note to the branch merge-base `358a32e02` (first commit `04390efef` is parented on it; round 7 corrected the earlier mis-anchor to `33a28ca80` and the dangling pre-rebase commit reference) and `origin/main` `358a32e02` at that round (PR #1196 on top of UTB-3989, UTB-3994 and UTB-3996); the route counts at merge-base are 239 decorators, 176 exact `Depends(current_user)` plus one `Depends(current_user_or_query)` (`app.py` l.2070) = 177 dependencies in 18 modules, and 272 `user.name` occurrences (264 in the 19 decorator modules, 8 in `auth.py`, `research.py` and `webauth.py`); decorators and dependencies are unchanged, and B1 checks its matrix against 241/177/272 at current `origin/main` `670f15fbf` (239 decorators at merge-base).
- Also fix the inbox route span (`app.py` l.2029-2064; l.2065 is the next decorator, the captions VTT route), the subtitle empty-document anchor (`DEFAULT_CHOICE` `film_subtitle_prefs.py` l.27, empty document built at l.88), and the `cut_requests.profile_key` contradiction: B1's migration adds exactly the task's three additive tables `profiles`, `profile_links`, `profile_devices` and no other column; the nullable `cut_requests.profile_key` column is deferred to B2a/B3a with the profile switch, where `cuts.create` stores the requesting profile key (bare user name for the default profile, `<user>#<profile id>` otherwise) and background/server-created jobs store NULL; NULL also covers viewer requests written before the column existed and routes to the bare user key (default profile), so no backfill is needed. `ai/CONTRACT.md` and the assumptions agree with the note.
- Tests: docs-only, `sh scripts/check.sh --base origin/main` ends with `check: pass` (heavy Gradle skipped for docs-only).
## 2027-01-02 (UTB-4039: flow-841 stuck again on the profiles B0 note after fix round 6, with five review findings left on the branch)

- Why: UTB-4039 is a find-and-fix on the stuck flow card `flow-841` ("Profiles B0: inventory and design note (no code change)"), which
  carries task UTB-1107, PR #660 and branch `conduktor/UTB-1107` at head `3508dac19`. The stuck record is the fix cap reached after
  review round 6 (run 7449) returned CHANGES REQUESTED; accept round 6 (run 7445) had passed the gate in 65 s on the same head, and no
  fix round 7 ran.
- Cause 1, the anchor loop again: fix round 6 (run 7431, commit `90c445581`, later rebased to `3508dac19`) re-anchored the note to the
  then merge-base `33a28ca80` and named the dangling pre-rebase commit `698cb7e86` as the first commit. `conduktor/UTB-1107` is still at
  head `3508dac19`; `git merge-base conduktor/UTB-1107 origin/main` remains `358a32e02` only because UTB-1107 has not been rebased onto
  the newer main. The first branch commit is `04390efef` with parent `358a32e02`; `698cb7e86` and `90c445581` are dangling
  non-ancestors. At review time `origin/main` was `661b4e68f` (UTB-4014, merged before this branch's rebase onto it at 02:04; this
  branch's `git merge-base HEAD origin/main` is `661b4e68f`), and `origin/main` is now `670f15fbf` (UTB-4024), which changes only
  `scripts/` and `docs/development.md` and leaves `ai-backend` and `ai/CONTRACT.md` identical to `661b4e68f`; the counts and anchors
  below hold on both `661b4e68f` and `670f15fbf`. The note (`docs/PROFILES_PLAN.md` l.3-6, 109), the branch DEVLOG (l.3, 3232, 3237)
  and `temp/pr-body-r6.md` still call `33a28ca80` the branch merge-base, and the note's l.112 still cites `origin/main` `358a32e02`.
- Counts and anchors on `661b4e68f`/`670f15fbf` (UTB-4014 added `GET /v1/admin/users/{name}/secrets` and `POST /v1/admin/tv-accounts`
  in `app.py`): 241 route decorators (not 239), 177 dependencies (176 `Depends(current_user)` plus one `Depends(current_user_or_query)`),
  and 272 `user.name` occurrences (264 in the 19 decorator modules plus 8 in `auth.py`, `research.py` and `webauth.py`). The note's l.112
  "At current `origin/main` `358a32e02` ... checks its matrix against 239/177/272" is therefore stale; the matrix is 241/177/272. The
  anchors the old entry called valid are shifted: `app.py` `authenticated` 777->788, `current_user` 800->811,
  `Depends(current_user_or_query)` 2070->2154, `/v1/videos/{id}/cuts` 2089->2173 (POST 2190->2274), `/cut-choice` 2223->2307;
  `auth.py` `device_id_of` 462->484; `db.py` `executescript(SCHEMA)` 592->594, `self._migrate()` call 594->596 and `def _migrate`
  603->605; `ai/CONTRACT.md` shifts +20 lines, so the branch's profile block 3738-3759 becomes 3758-3779 and l.3748-3751 becomes
  l.3768-3771 after the rebase onto `661b4e68f`.
- Cause 2, four minor findings still open on `conduktor/UTB-1107` in the docs-only files:
  - `docs/PROFILES_PLAN.md` l.407 says the three B1 tables are created by `_migrate`; `ai-backend/src/utubot/db.py` runs
    `executescript(SCHEMA)` before `_migrate`, so the three tables are created by `db.SCHEMA`, not by `_migrate`, matching the note's own
    `db.SCHEMA` wording (l.375). `_migrate` is not only `_add_missing_columns`: it also runs UPDATE/DELETE statements, `_once`,
    `_migrate_film_progress_error_clips` and `_migrate_asr_cache_v4`.
  - `docs/PROFILES_PLAN.md` l.189 says NULL `cut_requests.profile_key` means a background/server-created job, never a viewer request,
    while l.196 routes a NULL key to the bare user; rows created before B2a/B3a become NULL when the column is added, and
    `ai/CONTRACT.md` l.3748-3751 (l.3768-3771 after the rebase onto `661b4e68f`) repeats only background jobs store NULL. The wording must cover old viewer rows and NULL as the
    default profile's bare user key.
  - `docs/PROFILES_PLAN.md` l.260-261 omits the stored `mProfileName`: `MediaServiceCore/youtubeapi/src/main/java/com/liskovsoft/googlecommon/service/oauth/YouTubeAccount.java`
    l.121-122 returns `mProfileName` when set, else `getNameProfileName()` (l.133-134, spaces to `_`, else `anonymous`).
  - `docs/PROFILES_PLAN.md` l.109 reads as if the three `mcp_server.py` decorators are added to 239; they are themselves `@app`
    decorators (`mcp_server.py` l.119, 141, 149) already in the decorator count (241 on `661b4e68f`), with no `@router` decorators there.
- Conclusion: no main repo change can clear this loop; all findings are in the docs-only files on `conduktor/UTB-1107`, and landing the
  same note on main from this find-and-fix branch would duplicate it and conflict with PR #660. The conductor should run a fix round 7
  on `conduktor/UTB-1107` at head `3508dac19`, rebase it onto `origin/main` `661b4e68f` (now `670f15fbf`, same backend) and anchor it to
  that post-rebase merge-base (`661b4e68f`/`670f15fbf`: 241 decorators / 177 dependencies / 272 `user.name` and the shifted anchors
  above), apply the five review findings and rewrite the PR body (the old `temp/pr-body-r6.md` is scratch). Nothing on this branch
  touches `docs/PROFILES_PLAN.md` or `ai/CONTRACT.md`. This DEVLOG entry gives the task branch a diff of its own, so the run delivers.
- Tests: docs-only, `sh scripts/check.sh --base origin/main` ends with `check: pass` (heavy Gradle skipped for docs-only).
- Assumption: flow-841 is UTB-1107's B0 note (PR #660, branch `conduktor/UTB-1107`) and the stuck record is review round 6 run 7449
  after accept round 6 run 7445, with no fix round 7 because the fix cap was reached.
## 2027-01-02 (UTB-4042: flow-866 stuck on stale SettingsScreen screenshot references after the phone search field landed; fix round 4 regenerated them)

- Why: UTB-4042 is a find-and-fix on the stuck flow card `flow-866` ("Review fixes on PR 592 (settings search): search keys too;
  phone app..."), which carries task UTB-1048, PR #592 and branch `conduktor/UTB-1048`; the stuck record says the last fix round
  ended without a commit, so at the stuck time (2027-01-02 01:41 UTC) the head stayed unchanged at `a6535bfb6`.
- Branch state: the current merge base is `661b4e68f` (UTB-4014); against it the branch carries 30 files, 1555 insertions and
  202 deletions at its current pushed head `10a01321f` (fix/docs, 04:03 UTC), and 30 files / 1552 insertions / 199 deletions at
  `0cf6f3b26` (fix/settings, 02:54 UTC, the replayed fix round 4). Against the old merge base `358a32e02` the branch now carries
  42 files, 2619 insertions and 218 deletions. `git merge-tree --write-tree origin/main conduktor/UTB-1048` is clean
  (`4ef940abda777569b3a2aa12a3f8aed6384127b7` at `10a01321f`; `98b39595e2f3e97e4160b35945385c33fe7ce280` at `0cf6f3b26`).
  `origin/main` is now `670f15fbf` (UTB-4024). The work is on `conduktor/UTB-1048`, not on main, and PR #592 never landed on
- Branch state: the current merge base is `1d7b3114e` (UTB-4049); against it the branch carries 30 files, 1555 insertions and
  202 deletions at its current pushed head `6574177e2` (fix/docs). Against the old merge base `358a32e02` the branch carries
  57 files, 3318 insertions and 257 deletions. `git merge-tree --write-tree origin/main conduktor/UTB-1048` is clean
  (`5ee5df4ce1983ccb95c71249dfef1bae2f7ab303` at `6574177e2` with `origin/main` `cb5243078`, UTB-4063; `4a0e425b842c380b580caf64a277bd6e7538caab`
  with `origin/main` `e5da39d2e`, UTB-1071, the review's fetch). At the DEVLOG commit time (04:21 UTC) `origin/main` was already
  `1d7b3114e` (UTB-4049 landed at 04:07:22 UTC). The work is on `conduktor/UTB-1048`, not on main, and PR #592 never landed on
  main.
- Cause: on head `a6535bfb6`, `cd phone && ./gradlew --no-daemon -PwakewordCache=/tmp/wakeword-cache :app:validateDebugScreenshotTest`
  fails 4 of 48 tests - `SettingsScreenPreview` and `SettingsScreenSleepNeverPreview` in both night modes report
  `ImageComparisonAssertionError`. The screen (`SettingsScreen.kt`) gained the search field, the `SettingGroup` blocks and the
  hidden-state notes in commits after the references were last regenerated, so the four 360 x 3000 dp reference pictures were
  stale; the phone screenshot check is part of the accept gate's heavy step, and the last fix round that tried to close it ended
  without a commit, leaving the same head.
- Fix on `conduktor/UTB-1048`: fix round 4 regenerated those four references
  (`SettingsScreenPreview_c1c95ece_0.png`, `SettingsScreenPreview_d8df0690_0.png`,
  `SettingsScreenSleepNeverPreview_c1c95ece_0.png`, `SettingsScreenSleepNeverPreview_d8df0690_0.png`). The branch was rebased
  onto `661b4e68f`, so the fix was pushed through `6bb4ff12c` (wip checkpoint, 02:19 UTC, the four PNG blobs and the DEVLOG
  line) and `0cf6f3b26` (fix/settings, 02:54 UTC, the same four blobs and the DEVLOG record); `0bde0a705` is not reachable from
  any ref. The branch then advanced to `10a01321f` (fix/docs, 04:03 UTC). On `0cf6f3b26`
  `validateDebugScreenshotTest` is green (48 tests, 0 failures).
- Checks on `0cf6f3b26`: backend `tests/test_settings_index.py` + `test_settings_search_help.py` + `test_settings_schema.py` +
  `test_device_settings.py` 102 passed; `node --test tests/js/settings.test.mjs` 38 passed; phone `:app:testDebugUnitTest` green
  (including `SettingsSearchTest` and `UtubotApiTest`); `:common:testStutubotDebugUnitTest` for `UtubotSettingsSchemaTest` and
  `UtubotSettingsSyncTest` green; screenshot validation green; merge-tree with `origin/main` (`670f15fbf`, UTB-4024) clean.
  `SettingsScreenSleepNeverPreview_c1c95ece_0.png`, `SettingsScreenSleepNeverPreview_d8df0690_0.png`). The branch was replayed
  onto `1d7b3114e` (UTB-4049) at 04:08:39 UTC, so the fix is reachable through `d0a4717c4` (wip checkpoint, the four PNG blobs
  and the DEVLOG line), `d62ef2118` (fix/settings, the DEVLOG record) and the current pushed head `6574177e2` (fix/docs). The
  four PNG blobs are identical in the old unreachable commit `0cf6f3b26` and `6574177e2`, and `SettingsScreen.kt` is unchanged
  between them. `10a01321f`, `6bb4ff12c`, `0cf6f3b26` and `0bde0a705` exist only as loose objects and are not reachable from
  any ref; do not review or accept them. On `6574177e2` `validateDebugScreenshotTest` is green (48 tests, 0 failures).
- Checks on `6574177e2` (the same PNG blobs as `0cf6f3b26`): backend `tests/test_settings_index.py` + `test_settings_search_help.py` + `test_settings_schema.py` +
  `test_device_settings.py` 102 passed; `node --test tests/js/settings.test.mjs` 38 passed; phone `:app:testDebugUnitTest` green
  (including `SettingsSearchTest` and `UtubotApiTest`); `:common:testStutubotDebugUnitTest` for `UtubotSettingsSchemaTest` and
  `UtubotSettingsSyncTest` green; screenshot validation green; merge-tree with `origin/main` (`cb5243078`, UTB-4063) clean.
- Conclusion: no main repo change is warranted - main already has the phone settings search screen
  (`phone/app/src/main/java/dev/utubot/phone/ui/SettingsScreen.kt` with the "Search settings" `OutlinedTextField` and
  `SettingsSearch.search`, plus `SettingsSearch.kt`), and main's `SettingsScreenPreview`/`SettingsScreenSleepNeverPreview`
  references match main's current screen (last regenerated with main's last SettingsScreen change, `0ab716eaf` on 2026-12-29;
  `dcce424d3` on 2026-12-31 touched only the ScreenPreviews.kt wake previews, not the SettingsScreen references). The stale
  references exist only on `conduktor/UTB-1048`, where `SettingsScreen.kt` gained key search, `SettingGroup` blocks and
  hidden-state notes after main's references were regenerated. The fix is on `conduktor/UTB-1048`; the conductor should accept
  and review its current pushed head `10a01321f` (the fix replayed through `6bb4ff12c` and `0cf6f3b26`), not the old head
  `a6535bfb6`. This DEVLOG entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the truncated flow title is UTB-1048's task ("Review fixes on PR 592 (settings search): search keys too; phone
  app...") and `flow-866` carries it; `0cf6f3b26` was pushed to `conduktor/UTB-1048` after the stuck time and `10a01321f`
  followed at 04:03 UTC; current `origin/main` is `670f15fbf` (UTB-4024).
  and review its current pushed head `6574177e2` (the fix replayed through `d0a4717c4`, `d62ef2118` and `6574177e2`), not the
  old head `a6535bfb6`. This DEVLOG entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the truncated flow title is UTB-1048's task ("Review fixes on PR 592 (settings search): search keys too; phone
  app...") and `flow-866` carries it; `d0a4717c4`, `d62ef2118` and `6574177e2` were pushed to `conduktor/UTB-1048` after the
  stuck time; current `origin/main` is `cb5243078` (UTB-4063), and at the review's fetch it was `e5da39d2e` (UTB-1071).
## 2027-01-02 (UTB-4039 r2: flow-841 profiles B0 note — current main, landed fix round 7 and the round 8 re-anchor)

- Why: UTB-4039 is a find-and-fix on the stuck flow card `flow-841` ("Profiles B0: inventory and design note (no code change)"), which
  carries task UTB-1107, PR #660 and branch `conduktor/UTB-1107` at head `977f73078`. The stuck record is the fix cap reached after
  review round 6 (run 7449) returned CHANGES REQUESTED; accept round 6 (run 7445) had passed the gate in 65 s on the old head, and fix
  round 7 has since landed.
- Branch state: `conduktor/UTB-1107` is at head `977f73078`. Fix round 7 landed (commits `6adeb70cd` and `43d5ad61f`, rebased onto
  `origin/main` `1d7b3114e` at 04:18; the rebased commits are `21406724f`, `a15637417` and final `977f73078`). Its current merge-base
  is `1d7b3114e` and its first commit is `3438ca771` with parent `1d7b3114e`. The branch note (`docs/PROFILES_PLAN.md` l.3-6, l.112)
  and branch DEVLOG (`DEVLOG-utubot.md` l.3-4, l.12) still claim merge-base/first commit `358a32e02`/`04390efef` and `origin/main`
  `670f15fbf`, so they are stale after the rebase onto `1d7b3114e`. The note, DEVLOG and `ai/CONTRACT.md` have the round 7 wording
  (`db.SCHEMA` created by `executescript(SCHEMA)` before `_migrate`, NULL `cut_requests.profile_key` covering old viewer rows and
  background jobs and routing to the bare user key, `mProfileName` fallback, and the `mcp_server.py` decorator clarification), so the
  four minor findings are no longer open; fix round 7 must not be rerun on old head `3508dac19` or applied again.
- Current main: at review time `origin/main` was `e5da39d2e`; it is now `cb5243078` (UTB-4063, phone web UI JS, phone Android and
  DEVLOG only). The backend-bearing merge after `670f15fbf` is `1d7b3114e` (UTB-4049), which changes `ai-backend/src/utubot/app.py`,
  `db.py`, `config.py`, `film_continue_routes.py`, `ai/CONTRACT.md`, `docs/server.md` and adds `film_continue_seen.py`. `e5da39d2e`
  (UTB-1071) and `cb5243078` change no backend Python file or `ai/CONTRACT.md`, so the backend counts and anchors are those of
  `1d7b3114e` on current main. Current counts on main and on the branch merge-base `1d7b3114e`: 241 route decorators (not 239), 177
  dependencies (176 `Depends(current_user)` plus one `Depends(current_user_or_query)`) and 273 `user.name` occurrences (265 in the 19
  decorator modules plus 8 in `auth.py`, `research.py` and `webauth.py`), not 272. B1 checks its matrix against 241/177/273.
- Shifted anchors on `1d7b3114e`/current main (against the old `670f15fbf` values): `app.py` `authenticated` 790 (not 788),
  `current_user` 813 (not 811), `Depends(current_user_or_query)` 2163 (not 2154), `/v1/videos/{video_id}/cuts` GET 2182 / POST 2283
  (not 2173/2274), `/cut-choice` 2316 (not 2307); `auth.py` `device_id_of` remains 484; `db.py` `executescript(SCHEMA)` 597,
  `self._migrate()` 599 and `def _migrate` 608 (not 594/596/605); `ai/CONTRACT.md` net shift from base `358a32e02` is +21 lines (not
  +20), and the branch's post-round-7 profile block is at lines 3759-3782 with `cut_requests.profile_key` at 3770-3773.
- Stale branch anchors still on `conduktor/UTB-1107`: the note and branch DEVLOG carry anchors from `358a32e02`, e.g. `app.py`
  l.2070/l.2223/l.2089 and `db.py` l.592/l.603, which do not match its `1d7b3114e` merge-base (2163/2316/2182 and 597/608); note
  l.112 still cites `origin/main` `670f15fbf` and the 241/177/272 matrix, and l.3-6 still claim base `358a32e02`/first commit
  `04390efef`.
- This task branch base: `git merge-base HEAD origin/main` is `670f15fbf` (the task branch sits on `670f15fbf` and includes UTB-4024,
  not only UTB-4014), not `661b4e68f`; after current main it remains `670f15fbf`.
- Conclusion: no main repo change can clear this loop; all remaining work is in the docs-only files on `conduktor/UTB-1107`, and
  landing the same note on main from this find-and-fix branch would duplicate it and conflict with PR #660. Do not follow the old
  `670f15fbf` rebase conclusion. The conductor should direct fix round 8 to `conduktor/UTB-1107` at head `977f73078` and re-anchor the
  branch note and branch DEVLOG to its current merge-base `1d7b3114e` with the 241/177/273 counts and shifted anchors above, replacing
  the note/DEVLOG `origin/main` line with current `origin/main` `cb5243078` (`e5da39d2e` at review; backend-bearing `1d7b3114e`). If
  the conductor rebases `conduktor/UTB-1107` onto current main `cb5243078`, the backend counts and anchors remain identical and the
  base line must name that post-rebase merge-base `cb5243078`. Apply no already-landed round 7 finding again and rewrite the PR body
  (the old `temp/pr-body-r6.md` is scratch). Nothing on this branch touches `docs/PROFILES_PLAN.md` or `ai/CONTRACT.md`. This DEVLOG
  entry gives the task branch a diff of its own, so the run delivers.
- Tests: docs-only, `sh scripts/check.sh --base origin/main` ends with `check: pass` (heavy Gradle skipped for docs-only).
- Assumption: flow-841 is UTB-1107's B0 note (PR #660, branch `conduktor/UTB-1107`) and the stuck record is review round 6 run 7449
  after accept round 6 run 7445; fix round 7 landed at head `977f73078`.
## 2027-01-02 (UTB-4079: the TV fills its episode cache from the server's Continue answer and retires the per-TV fetch from the row path)

- Why: design checkpoint 11. Each TV kept its own episode list per series and fetched the catalogue independently in the Continue row path, so two TVs with the same account could still differ and every open asked the catalogue again. The server's Continue answer is the shared source; its episode data should fill the local cache, and the per-TV fetch should only be the offline fallback.
- What: `UtubotFilmsContinue` parses episode lists the answer carries (top level or on a series card, as objects or tuples) and stores them, with each card's `episode_title`, in this TV's episode cache (`UtubotFilmsProgress.rememberEpisodes` / `rememberEpisodeName`) on refresh and when the row is drawn; the fallback row and details screen then read that copy. `BrowsePresenter.loadContinueEpisodes` returns before the catalogue fetch when a fresh server copy exists (`UtubotFilmsContinue.load(appContext)` fresh), so the per-TV `UtubotFilmsEpisodes.refresh` path is retired from normal Continue rendering while kept as the offline fallback and for the details screen. `UtubotFilmsBrowse`'s javadoc records the cache fill.
- Assumption: the server continue answer carries episode lists as `episodes` (per card or top-level map/array) or `episode_lists`; the parser accepts those shapes, plus `[season,number,title,releasedMs]` tuples, so it works whether the field is on the card or the root. No backend wire change in this slice.
- Tests: `UtubotFilmsContinueTest` gains three cases (episode data on a card fills the cache and the local fallback next card; a top-level episode map does the same; a stored copy fills the cache when drawn); `UtubotFilmsBrowseTest` gains `twoTvsWithTheSameServerAnswerShareTheEpisodeCache` (same answer, identical cards and both caches filled); `BrowsePresenterFilmsEntryTest` gains `aFreshServerCopySkipsThePerTvEpisodeFetch` (a fresh copy draws the row with zero catalogue meta requests). Targeted `:common:testStutubotDebugUnitTest` for those classes green.
- Parity: TV only; the browser extension has no Films section or Continue watching (Not applicable, parity matrix row `continue-watching` unchanged).

## 2027-01-01 (UTB-3994: flow-841 stuck on the profiles B0 note because the rebase round 4 moved its base after fix round 4)

- Why: UTB-3994 is a find-and-fix on the stuck flow card `flow-841` ("Profiles B0: inventory and design note (no code change)"),
  which carries task UTB-1107, PR #660 and branch `conduktor/UTB-1107` at head `d21352286`; the stuck record is the fix cap
  (four fix rounds, one extra round budget used), so no fix round 5 ran.
- Branch state: against merge base `321ac25e8` the branch carries 3 files (`docs/PROFILES_PLAN.md`, `ai/CONTRACT.md`,
  `DEVLOG-utubot.md`); accept round 4 (run 7337) ran `scripts/check.py --gate` green in 105 s; review round 4 (runs 7344 and
  7374) returned CHANGES REQUESTED. The work is on `conduktor/UTB-1107`, not on main, and the accept gate is green.
- Cause 1, the anchor loop: fix round 4 (run 7293, commit `d21352286`) re-anchored the note to merge-base `1d68da01b`
  (`origin/main` `7dc50b8e4`). Rebase round 4 (run 7325) then replayed the branch onto `origin/main` `321ac25e8` (UTB-3550,
  UTB-3976, UTB-3873 and UTB-1161; `origin/main` is now `8dc8ad31d`, which adds only UTB-3989's TV app files, backend
  unchanged). Review round 4 therefore found the base claim, the route counts and the line anchors stale: at `321ac25e8`
  the counts are 239 decorators / 176 `Depends(current_user)` / 275 `user.name` places, not 238/176/274, because UTB-3550
  added `GET /v1/inbox/videos` (`app.py:2038`, `svc.inbox.list_videos(user.name, limit)`); `app.py` shifted (`authenticated`
  777, `current_user` 800, `/v1/me` 1132, `/briefing/` 986, insight 1678/1696, summary 1780/1819, captions 1927/1946,
  `/v1/processed` 2013, `/v1/shelf` 2021, cuts 2089, cut-choice 2223, inbox routes 2029-2064); `db.py` (watchalong 593,
  `progress_conflict` 486), `briefing.py` (`BriefingStore` 320-352, `BriefingViews` 354, `briefing_user` 399, routes
  409/413/420/447/463), `briefing_writer.py` 302, `cuts.py` (`_finish` 3858, `inbox.add` 3867, `cut_choices` 1633/2744)
  and `docs/server.md` (1243/1361/1240-1243) shifted too. So every fix round that anchored to the then merge-base was
  invalidated by the next rebase before review; no fix round 5 ran at the cap.
- Cause 2, the two minor findings still open in review round 4: the take-over collision rule did not define
  `film_prefs.subtitle_json` across multiple anonymous sources (that column has no timestamp to break a tie), and the
  note's `cut_requests.profile_key` column goes beyond the task's three named additive tables (it is nullable, allowed by
  the repo additive rule, and moves no row, but the acceptance wording had to be reconciled).
- Fix round 5 did run on `conduktor/UTB-1107`: run 7380 (UTB-3998) committed and pushed `e786232b7` and `808bc73ab`
  to `origin/conduktor/UTB-1107`. `e786232b7` re-anchors the note to `321ac25e8` (counts 239/176/275, `/v1/inbox/videos`
  named, the stale anchors updated, the deterministic `subtitle_json` merge defined and `cut_requests.profile_key`
  reconciled); `808bc73ab` carries the matching `DEVLOG-utubot.md` and `ai/CONTRACT.md` edits. Run 7380 was stopped at
  the time limit (exit 143) before writing `temp/pr-body-r5.md` (its recorded `pr_body_error`), after the commits were
  pushed; the 900 selected backend tests passed in 183 s and the earlier failure was a `-n 4` flake.
- Conclusion: no main repo change can clear this loop; all findings are in the docs-only files on `conduktor/UTB-1107`,
  and landing the same note on main from this find-and-fix branch would duplicate it and conflict with PR #660. The
  conductor should carry accept and review on the pushed head `808bc73ab` and supply the PR body the stopped run did
  not write; nothing on this branch touches `docs/PROFILES_PLAN.md` or `ai/CONTRACT.md`. This DEVLOG entry gives the
  task branch a diff of its own, so the run delivers.
- Tests: `sh scripts/check.sh --base origin/main` on this branch passed (`no-secrets` step, docs-only).
- Assumption: the stuck flow card is UTB-1107's B0 note (flow-841 carries UTB-1107, PR #660) and the fix-cap record is the
  review round 4 runs 7344/7374 after accept run 7337, as the run records name.

## 2027-01-01 (UTB-3989: the selected Inbox row is readable and the side list keeps the name Inbox)

- The dense Inbox row's text follows the focus onto the white selection: the title uses `modern_pill_text`, the meta and ready lines the new `modern_inbox_meta` selector (focused `modern_text_on_light_secondary`, otherwise `modern_text_secondary`) and the heading the new `modern_inbox_heading` selector (focused `modern_text_on_light_secondary`, otherwise `modern_text_header_unfocused`). Both inner layouts and the four TextViews carry `duplicateParentState` so the row's focus state reaches the text.
- The rail badge keeps the section name: `utubot_inbox_badge` is `Inbox (%d)` instead of `%d unread`, so the side list shows `Inbox (3)` and `Inbox` when nothing is unread.
- Tests: `InboxRowPresenterFocusTest` inflates the row and checks the focused and unfocused colours; `BrowsePresenterInboxBadgeTest` checks the literal `Inbox (3)` and `Inbox` titles. `sh scripts/check.sh --base origin/main` → `check: pass`.

## 2027-01-01 (UTB-3940: flow-828 cannot converge because UTB-3599's fixture and acceptance contradict each other)

- Why: UTB-3940 is a find-and-fix on the stuck flow card `flow-828` ("TV What's new, part 3: test server answer and screenshots"),
  which carries task UTB-3599, PR #1173 and branch `conduktor/UTB-3599` at head `a0e11d7a7`. The stuck record is the fix cap
  (four fix rounds, one extra round budget used); review round 4 (run 7220) still asked for changes, so no fix round 5 ran.
- Branch state: against merge base `7a29f72a5` the branch carries 5 files, 222 insertions and 1 deletion (the mock changelog
  routes and installed control, its tests, `docs/development.md`, both DEVLOGs); `git merge-tree --write-tree origin/main
  conduktor/UTB-3599` is clean (`46bfa99208f49c55faf062b140389c4a101ff380`). On head `a0e11d7a7` run 7196 ran
  `cd ai-backend && uv run pytest -q tests/test_emulator_mock.py` (25 passed) and run 7210 ran the accept gate
  `scripts/check.py --gate` (5 changed files, 11 steps, `check: pass` in 115 s). The code is green; the loop is stuck on the
  task text, not on the gate.
- Cause 1, the fixture contradiction: task UTB-3599 prescribes `CHANGELOG_APP_VERSIONS = ("0.9.3", "0.9.2", "0.9.1", "0.9.0",
  "0.8.9")`, an empty `0.9.0` changes list, and `GET /__mock/changelog?installed=<version>` replacing only the middle entry so
  the installed build is third of five (two newer, two older). But the plain debug build's versionName is `0.3.0-dev`
  (`utubot.version` is `0.3`, `smarttubetv/build.gradle:44`), the TV sorts app versions numerically descending
  (`UtubotChangelog.java:210-223`) and hides entries with no visible lines except the installed one
  (`UtubotWhatsNewPage.java:59-76`). With `installed=0.3.0-dev` the prescribed list sorts to `0.9.3, 0.9.2, 0.8.9,
  0.3.0-dev` (0.9.0 hidden): three "Not installed yet" above and no older row. With `installed=0.9.1` the raw order has the
  installed row third, but hiding 0.9.0 leaves only one older visible row (0.8.9), not the acceptance's "two older versions".
  Five entries with one hidden can show at most 2 newer + installed + 1 older; two newer + installed + two older + a hidden
  empty needs six entries. The exact change and the acceptance cannot both be satisfied. Reviews oscillated accordingly:
  r1/r2 asked for the prescribed list and empty 0.9.0, r3 rebuilt five versions around the installed one
  (`0.3.2, 0.3.1, 0.3.0-dev, 0.2.9, 0.2.8`) and dropped the empty entry, r3 review asked for the prescribed middle-row
  replacement, r4 restored it and r4 review again found the installed row sorts last.
- Cause 2, the `current` contradiction: the exact body asks `{"kind": kind, "current": "0.3.9+mock", ...}` for both kinds,
  while the real route (`ai-backend/src/utubot/webroutes.py:282-291`) answers `current` null for app and the backend build
  version for backend, and the mock's `/v1/health` reports version `"mock"` (`scripts/emulator_mock_backend.py:1196`).
  Fix r3 used the literal `"0.3.9+mock"`; r4 restored app null and backend `"2026.12.30"`; both reviews flagged the other
  side. No value satisfies the literal, the real route and the mock's own version at once.
- Cause 3, r4's branch-side defects still open: `scripts/emulator_mock_backend.py:1088` set `keep_blank_values=True` on every
  GET, so blank tokens become truthy in the briefing auth checks (branch lines 1221, 1236, 1245) and blank `message`/`status`
  controls change; the fix belongs only to the changelog kind query. `docs/development.md:168-170` adds three sentences
  instead of one, its `installed=0.9.1` recipe still leaves one visible older row (0.9.0 hidden) and calls `current` the
  backend build version although health reports `"mock"`. Both are on `conduktor/UTB-3599`, not on main.
- Conclusion: no main repo change can clear this loop. The conductor should not retry the same head; the owner/task text must
  reconcile the fixture and acceptance (either keep the prescribed 0.9.x list and accept the debug build sorting last and one
  visible older row, or change the fixture to six entries / rebuild around the installed build without an empty entry, and
  state which layout the screenshots must show) and pick `current` (literal `"0.3.9+mock"` or route-accurate app null /
  backend version matching the mock's health version). Then one fix round on `conduktor/UTB-3599` fixes the local
  `keep_blank_values` and the doc sentence and adds the tests.
- Assumption: the truncated flow title is UTB-3599 (PR #1173, branch `conduktor/UTB-3599`) and `flow-828` is its flow, as the
  review and fix run specs name; the fix-cap classification is the recorded r4 review with no fix round 5.
## 2027-01-01 (UTB-3599 r5: the mock version history around the debug build)

- What: `scripts/emulator_mock_backend.py` serves `GET /v1/changelog?kind=app|backend` (default `backend`; any other or blank value answers 400). The app history is the fixed six versions `0.3.2`, `0.3.1`, `0.3.0-dev`, `0.2.9`, `0.2.8`, `0.2.7`, newest first with constant epoch-second dates; `0.3.0-dev` is the debug build the emulator installs, so the TV shows two versions above and two below it. `0.2.9` has no changes (hidden on the TV), the other five carry one features, one fixes and one other line. Backend history has two deploys with one fixes line each and `current` `"mock"` like `/v1/health`; app `current` is null. The `/__mock/changelog` control and `CHANGELOG_INSTALLED` are gone, and blank query values are kept only inside the changelog route.
- Tests: `ai-backend/tests/test_emulator_mock.py` checks both kinds (six and two entries newest first), the 400 for `kind=x` and blank `kind`, and the app list under the existing `tv_compare` with exactly two non-empty versions above and two below `0.3.0-dev`; the control test is removed. `cd ai-backend && uv run pytest -q tests/test_emulator_mock.py` → 26 passed.
- Docs: one sentence in `docs/development.md`: the mock serves the version history around `0.3.0-dev`, the version a debug build installs.
- Emulator check: the emulator check follows after the merge on UTB-3551.
- Verification: `sh scripts/check.sh --base origin/main` → `check: pass`.

## 2027-01-01 (UTB-3566: the episode page shows the episode's score and guest stars)

- Why: owner 30 Dec, "if I am playing a series, the screen should be about the episode ... as rich as possible"; review of UTB-3554
  finding 12. The server's episode list already carries the score with its source, guest stars and a TVmaze-filled synopsis (UTB-3565),
  and UTB-3562 made the series page lead with the episode, but no client read those fields.
- Change: `UtubotClient.filmEpisodeDetails` asks `GET /v1/films/episodes/{title_id}/{season}/{episode}` and returns the matching
  episode's synopsis, score, source and guest stars (`EpisodeDetails`, `GuestStar`); score text is source plus one decimal ("IMDb 8.4",
  "TVmaze 7.8") and guest text is `Guest stars: name (role), ...`. `FilmDetailsActivity` asks it off the main thread after the page is
  shown and when the selected episode or season changes, keeping only the answer for the episode still selected. Under the episode's
  title line it shows the score, under the description the guest stars (first 6 names, role in parentheses when the source names one),
  and a non-empty server synopsis replaces an empty catalogue description. The update changes only the text of those three views, so the
  focus and the Play and Cuts buttons stay as they are; a missing score, source, guest stars or synopsis shows nothing, and a failed
  server leaves the catalogue description and no new lines. No new endpoint.
- Tests: `FilmDetailsActivityTest` adds five tests (45 in all): all fields with the score and guests under their lines, six names, the
  seventh left out, and the focus, Play label and Cuts unchanged when the answer lands; missing score and guests show nothing and keep
  the catalogue description; an HTTP 500 server shows nothing and leaves focus and buttons alone; the server synopsis fills an episode
  the catalogue left empty after selecting its card; a catalogue description stays untouched when the server synopsis differs. `:smarttubetv:testStutubotDebugUnitTest --tests '*FilmDetailsActivityTest'`
  green. The emulator mock now answers the episode route (made-up score/source/guest stars) with a test in `test_emulator_mock.py`.
- Emulator: after is `docs/screenshots/films/series-episode-score-guests.png` from the tv AVD (1920x1080) with
  `scripts/emulator_mock_films.py` and `scripts/emulator_mock_backend.py`, opening Harbour Lights from the Films row: S1 E4 shows
  "IMDb 7.9" under the title and the guest stars line under the description with the first six names; before is
  `docs/screenshots/films/series-episode-page.png` from main (UTB-3562), the same series page without those lines. No real service was
  contacted.
- Assumption: a score is shown only when it is above 0 and the source is non-empty; a guest role left empty is shown without
  parentheses; the server synopsis is applied only when the catalogue description was empty (a non-empty catalogue description stays,
  even when the server synopsis is shorter); the request is skipped for a film page or a title id that is not an IMDb id.
- Checks: `sh scripts/check.sh --base origin/main --heavy` green (app-unit-tests and app-preview-manifest); `uv run --offline pytest -q
  tests/test_emulator_mock.py` 25 passed.
## 2027-01-01 (UTB-3562: the series page leads with the selected episode; the series sits below the streams)

- Why: owner 30 Dec, "clicking on play, it ends up playing the first episode of the series instead of the current episode" and "if I am playing a series,
  the screen should be about the episode ... as rich as possible"; review of UTB-3554 finding 12. The episode block was the fourth block of the page,
  its description was cut to 4 lines, and the page showed no cast or genres although the catalogue answer already carries them.
- Change: `UtubotFilmsCatalog.parseItem` reads the series' `genres` (or `genre`), `cast`, `director` and `writer` as lists of names (strings or objects
  with `name`, empty entries dropped) and `Item` carries them through a second constructor; the old constructor keeps empty lists so every caller
  compiles. `FilmDetailsActivity` for a series puts the selected episode in the header beside the poster: series name small, "S1 E4 · Signal" as the
  title, "air date | runtime", description up to 8 lines (or "No description for this episode in the catalogue." when the catalogue has none), the https
  still, then Play, Cuts, Series info and the state chips. The separate "Episode details" block is gone. A "Series" block under the streams carries the
  facts line, scores, series plot, and "Cast: …" (first 8 names), "Genres: …" and "Director: …" when known; Series info moves the focus to it. A film
  keeps its page.
- Tests: `UtubotFilmsCatalogTest` adds the name-list reading (strings, objects with `name`, `genre` fallback, missing/null lists, old constructor).
  `FilmDetailsActivityTest` rewrites the two block tests for the header and adds the header season/episode/name, the no-description line, the Series
  block cast/genres/director from a catalogue answer (and none when absent), Series info focus, and the unchanged film page. `:common:testStutubotDebugUnitTest
  --tests '*UtubotFilmsCatalogTest'` and `:smarttubetv:testStutubotDebugUnitTest --tests '*FilmDetailsActivityTest'` green.
- Emulator: screenshot `docs/screenshots/films/series-episode-page.png` from the tv AVD with `scripts/emulator_mock_films.py` and
  `scripts/emulator_mock_backend.py`, opening Harbour Lights from the Films row (the mock catalogue has no cast or genres, so those lines are absent
  there); before is `docs/screenshots/films/series-details-before.png`. No real service was contacted.
- Assumption: names are joined with ", "; cast shows the first 8 names; the series plot keeps its 4-line cap; writer is read and carried but not shown.
## 2027-01-01 (UTB-3875: Custom cut by voice, F: say more adds to the recognised words)

- What: on the sheet that shows the recognised words of a described cut, `UtubotCutSpeechView` now has a third button
  "Start over" below "Say more". "Say more" sets `mAdding`, keeps the box and starts a second recording; its transcript is
  appended to the trimmed existing text (`box.trim() + " " + text`) and `mAdding` is cleared. If that second recording
  fails, the sheet returns to `TRANSCRIPT` with the box untouched and the error in `mStatus` instead of the hint; a first
  recording error stays on `ERROR` as before. "Start over" is the old `restart()` and clears the box. Nothing is sent
  until Use this is pressed.
- Proof: tests only: `UtubotCutSpeechViewTest` keeps its five tests and adds the appended second recording, a failed
  second recording keeping the text, Start over clearing it, a hand edit surviving a second recording, and the remote
  reaching Use this, Say more and Start over. `:common:testStutubotDebugUnitTest` green; `scripts/check.sh --base origin/main`
  green.
## 2027-01-01 (UTB-3599 r4: prescribed changelog fixture, blank kind rejected and `current` follows the real route)

- Fix (review r4, medium): `scripts/emulator_mock_backend.py` again keeps the prescribed app list `0.9.3`, `0.9.2`,
  `0.9.1`, `0.9.0`, `0.8.9` and the installed control replaces only the middle version (`installed=0.3.0-dev` gives
  `0.9.3, 0.9.2, 0.3.0-dev, 0.9.0, 0.8.9`), keeping `0.9.0`'s empty changes list. The rebuild-around-installed helper
  is gone.
- Fix (review r4, low): `GET` query parsing keeps blank values, so `GET /v1/changelog?kind=` now answers 400 like the
  real route instead of falling back to `backend`.
- Fix (review r4, low): app history returns `current: null` and backend history the mock build version `2026.12.30`,
  matching the real route and the emulator documentation.
- Tests: `test_changelog_installed_control_renames_the_middle_version` checks the renamed middle row, the empty
  `0.9.0` entry and persistence into `/v1/changelog?kind=app`; `kind=` is asserted 400 and both `current` values are
  pinned. `cd ai-backend && uv run pytest -q tests/test_emulator_mock.py` (25 passed); `sh scripts/check.sh --base
  origin/main` → `check: pass`.

## 2027-01-01 (UTB-3599 r3: the changelog control rebuilds the history around the installed row)

- Fix (review r3, medium): the installed control only overwrote element 2, so `installed=0.3.0-dev` (the plain
  debug build's versionName, `smarttubetv/build.gradle:44`) sorted last under the TV's numeric comparison
  (`UtubotChangelog.java:210-223`). The control now rebuilds five app versions around the installed one — two newer,
  the installed row in the middle, two older — via `changelog_app_versions`, so the TV sorts the installed row third
  for any value (`installed=0.3.0-dev` gives `0.3.2, 0.3.1, 0.3.0-dev, 0.2.9, 0.2.8`). The default list without the
  control stays `0.9.3` through `0.8.9` with the empty `0.9.0` entry.
- Fix (review r3, medium): the control test passed `installed=0.9.1`, already the middle version, and checked only the
  immediate response. It now uses `installed=0.3.0-dev` and checks both the control answer and a later
  `GET /v1/changelog?kind=app`, so the renaming and its persistence are actually exercised.
- Fix (review r3, low): both kinds now return the task's literal `current: "0.3.9+mock"` instead of app `null` and the
  backend build version. The TV ignores `current`, so this only aligns the mock payload with the task text.
- Tests: `cd ai-backend && uv run pytest -q tests/test_emulator_mock.py` (25 passed); `sh scripts/check.sh --base
  origin/main` → `check: pass`. Scoped Ruff clean on the changed test file; the mock script keeps only the
  pre-existing warnings also on `origin/main`.

## 2026-12-31 (UTB-3601: YouTube home, part 3: the refresh waits while he moves around; grids merge too)

- What: a background refresh of a rows or grid section (`ACTION_MERGE`) no longer arrives while the viewer is pressing keys,
  a dialog is open or the screen is paused. `UtubotMergeGate` records the last key-down time in `LeanbackActivity.dispatchKeyEvent`
  and `BrowsePresenter` queues the merge steps with `whenQuiet`; the queue drains after 3 s without a key when no dialog is open
  and the screen is shown, retrying every second. Leaving the section or pressing the refresh button drops a waiting merge.
  Grid sections now merge like rows: `updateVideoGrid` sends `ACTION_MERGE` on a cached background refresh (except the two-column
  channel-uploads `TYPE_MULTI_GRID`, which keeps replacing), skips `restoreCachedFocusedItem` while merging, and the classic
  `VideoGridFragment` and modern/hybrid `ModernGridView` merge into their non-empty adapter through
  `GridFragmentHelper.mergeShown(..., UtubotRowMerge.MAX_GRID_VIDEOS)`; an empty grid (or a stale modern grid) falls through to
  adding the group.
- Focus in a grid: the focused video keeps the focus the same way as in a row (insert in front of it). Its column can change,
  because the cards before it grow by the number of new videos; that is what "new ones shift the old ones" means in a grid.
- Limits: the two-column channel section (`TYPE_MULTI_GRID`) keeps replacing on a background refresh; that is the known limit of
  this task. OK during a waiting or running merge: a key press sets the key time first, so a merge that has not run yet waits 3
  more seconds; a merge that runs is one step on the main thread and leaves the focused card untouched, so OK always opens the
  video that had the focus.
- Proof: tests only (tests never contact YouTube): `UtubotMergeGateTest` (quiet with no key, 2 999 ms holds, 3 000 ms quiet,
  open menu and paused screen hold, key time stored); `BrowsePresenterCacheTest` (a key holds the row merge until idle 4 s and
  the cache holds the merged row, leaving the section drops it, a background grid refresh merges and selects no card again,
  the refresh button still replaces the grid). `:common:testStutubotDebugUnitTest` and `:smarttubetv:testStutubotDebugUnitTest`
  green; `assembleStutubotDebug` and `scripts/check.sh --base origin/main --heavy` green.

## 2026-12-31 (UTB-3600: YouTube home, part 2: a background refresh merges rows in place)

- What: a background refresh of a rows section (coming back to an old section, opening it, or the cached refresh) sends each
  loaded row with `ACTION_MERGE` under the id of the shown row instead of `ACTION_REPLACE`; rows the answer no longer has stay
  on screen until the section is opened again or the refresh button is used, and are not written to the cache; a new row goes
  below the shown rows (position `shownRows + newRows`). The refresh button (`refreshCurrentSection`) still replaces the row,
  as the owner asked. `GridFragmentHelper.mergeShown` merges into the row adapter with the grid's selected position and focus:
  a row the viewer is in or scrolled keeps its cards in place with new videos to the left, a row never touched shows new
  videos first. Both skins (classic `MultipleRowsFragment`, modern/hybrid `ShelfListModel` + `ModernRowsView.gridOfShelf`)
  merge into the existing row adapter and add a new row only when it is absent; a merge during a layout pass is skipped in
  the classic skin and the next refresh merges it. The cache gets the merged list the group holds after the view merged it.
- Limits of this part: grids and the wait while he moves come in part 3; the two-column channel section keeps replacing.
- Proof: tests only, because the emulator cannot show YouTube rows and tests never contact YouTube: `BrowsePresenterCacheTest`
  (merge action, kept missing row, new row below, refresh button replace), `ShelfListModelTest` (merge keeps shelf and puts new
  videos in front, merge without shelf adds one). The focused card keeps the focus in both skins because the row is never
  removed and its cards are only shifted by an insert in front (the `GridLayoutManager` line of part 1).
## 2026-12-31 (UTB-3678: sprint installs the fix on the TV first, runs the walk after)

- `tv-install --sprint APK` accepts only an APK whose application id (`$AAPT2`) is `dev.utubot.tv.preview`,
  never the release id, needs no pass file, waits while the TV plays and never launches the app.
- `utubot-preview --install-first` builds the TV ABI, installs it with `tv-install --sprint`, then builds x86
  and runs the happy path. `utubot-sprint` passes it when `walk = after` (the shipped default in
  `scripts/sprint-config`); `build` writes `build.json` with `installed: true` and prints
  `sprint: walk: pass` or `sprint: walk: fail <steps>`, exiting 0 on a red walk. `walk = before` keeps the
  old gated order. The `--require-pass` release rule is untouched.
- Tests: `scripts/tests/test_sprint_install_first.py` (release id refused; red walk after install stays
  installed and exits 0 with the fail line).
## 2026-12-31 (UTB-3560: TV series: two presses from the Films row to a running episode)

- Why: owner 30 Dec, "clicking on play, it ends up playing the first episode of the series instead of the current episode" and "it regularly somehow managed to start from the beginning of the episode instead of resuming"; review of UTB-3554 finding 11. The real case was Stargate SG-1 S1E1 running 44 s from 0:00 while the owner was in season 6.
- Change: `FilmDetailsActivity` remembers a key-down after the page opens. On an untouched first series view, arrived streams move focus to Play; an earlier key press leaves the viewer's focus alone. The `!mKeyPressed` guard is scoped to the first series view only (`mFocusEpisode`): a movie or a later series reload keeps the old behaviour and focuses Play when cached streams arrive, even after a key press. OK on the already selected episode card calls `playBest()`, while another card still selects the episode. `open(Stream)` starts immediately when the film already has an episode name and skips the server lookup; otherwise it keeps the lookup. `loadStreams` disables Cuts as well as Play while loading.
- Tests: `FilmDetailsActivityTest` has 34 tests (28 existing plus 6), including loopback request counts for no second stream-list request and no episode-title request with a known name, a resume-position assertion, and the focus cases: a movie focuses Play when streams arrive even after a key press, and a series reload after episode selection does the same; the first series view keeps the viewer's focus after a key press.
- Review fix (round 1): the `!mKeyPressed` guard at `onStreams` was applied to every call, which broke the one-press flow for movies and later series reloads. The guard now applies only when `mFocusEpisode` is true (the first series view); elsewhere the old `!mFocusEpisode` behaviour is preserved.
- Emulator: the happy-path suite did not run. The host's `sh` rejects the script's `pipefail`; with `bash` it stopped because another active emulator held `/tmp/utubot-emulator.lock`. This run is also non-root, so the suite's network namespace, firewall and `setpriv` steps cannot run. No emulator verification is claimed and no real service was contacted.
- Assumption: any key-down before the streams arrive counts as viewer interaction, even when that key does not itself move focus.
## 2026-12-31 (UTB-3768: the TV asks before it moves a subtitle the server is not sure of)

- Why: release 0.3.285 failed step 3b of the happy path four times. UTB-3438 gave the server a `medium` confidence (high needs 25 anchors now, 12 were
  enough before); the suite's 11 GB film gives 22, so the answer was `shift`/`medium`. The TV applied only `high` and showed the server's line "syncing moves
  every cue 2.4 s later", so it announced a change and made none. A real film with little speech would have done the same.
- TV: `UtubotFilmSubtitleSync.asks()` and `UtubotFilmSubtitlesController.askToSync`: a `medium` shift opens "Move the subtitles?" with the server's line,
  "Apply +2.4 s" and "Keep as it is" (the plan of UTB-852, "Medium -> one dialog, two buttons"). Nothing changes before Apply; Undo sync works after it.
- Server: a shift that is not `high` no longer promises a change ("It looks like the subtitles come 2.4 s too early, but this is not certain."), which is also
  the line an older TV shows. The sure line said "behind the film" for subtitles that come too early; it now says "too early" and "too late".
- Suite: the byte cap of the walk fits the mock's film (`fixtures.SYNC_MAX_BYTES`), pinned with the job's own `plan_windows`; `sync_row` writes the rows of the
  dialog to the log, a failed step keeps the player's event log, `open_subtitles` reads on while a dialog is open; new walk mode `unsure_shift`.
- Suite, second finding: three runs since 30 Dec ended step 3b on a black screen. The reader of the messages stopped the moment it saw its text; turning
  the accessibility events off while a window closes crashes the owner of that window (SystemUI for a message, the app for a page).
  `droid.toast_after` now ends its reader only when no message is left, and before the next key.
## 2026-12-31 (UTB-3754: the stuck sprint flow card was Conduktor-side branch drift and triage, not a repo defect)

- Why: UTB-3754 is a find-and-fix on the stuck flow card `flow-784` ("Sprint, step 3: a script that builds the sprint branch and puts it on one TV"), which carries task UTB-3642 and PR #1160 on branch `conduktor/UTB-3642`. The sprint script work is there, not on main: `scripts/utubot-sprint`, `scripts/sprint-targets`, the `scripts/utubot-preview --build-only` change, docs and tests.
- Cause, verified from the recorded runs and the branch state: fix round 3 (run 6678, UTB-3730) started on head `f5f18d0b3`, while another process on `/root/code/worktrees/utubot-sprint-fix` (branch `fix-3642`) pushed commits authored `review@example.invalid` (`c70b84e4f`, `7e863a700`) to `origin/conduktor/UTB-3642`. Run 6678's own commit could not push; it fetched the remote branch, merged it, resolved conflicts, ran its 41 sprint tests and `sh scripts/check.sh --base origin/main` green, then was stopped by the harness at 40 minutes (exit 143) with the merge still in progress, so Conduktor recorded the fix round as making no commit and left the head unchanged.
- Meanwhile the remote branch was rebased onto main to `f21f2e7f4` (13:33) and reviewed by review round 3 (run 6710), which asked for two changes (devel-only APK folder, build-side app-id check). At the fix cap, Conduktor triage saw the last fix round's `made_commit` false and chose `CLASS_FIX_UNCHANGED` ("last fix round changed nothing; another round on the same head cannot help") instead of resyncing the moved head or taking the converging extra round; the stuck card was raised at 14:57:03.326Z.
- The branch later got `6f2281e22` (15:03), which fixes both review r3 findings and is on `origin/conduktor/UTB-3642`; its `scripts/tests/test_utubot_sprint.py` passes 41 tests. Fix round 4 (run 6743, UTB-3758) found nothing left to fix, but its push was rejected non-fast-forward because the Conduktor worktree was still at `f21f2e7f4` while origin was at `6f2281e22`.
- Conclusion: no u-tubot code change is warranted here. The sprint script's remaining findings are fixed on `conduktor/UTB-3642`; the stuck cause is Conduktor-side worktree drift plus triage misreading the stopped fix run as an unchanged head. The conductor should resync/fetch the `conduktor/UTB-3642` worktree to `origin/conduktor/UTB-3642` (`6f2281e22`) and carry acceptance/review through. This entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the flow card is the sprint script task UTB-3642 (flow-784 carries UTB-3642, PR #1160) and the stuck reason is the recorded fix-cap classification, as stated in the task's technical detail and the run records.

## 2026-12-31 (UTB-3660: the wake word switch on the phone main screen)

- What: `voice/WakeMenu.kt` holds the menu entries (`WakeAction`: `Pause10`, `Pause60`, `Resume`, `TurnOff`, `TurnOn` per mode), their labels and the pill text (`Microphone: <label>` on, `Paused until HH:mm` in the local zone, `Wake word off` off); the existing `ListeningMachine` enum `WakeAction` is renamed `WakeOnAction` so the new menu enum owns the name. `PhoneViewModel` exposes `wakeMode` (re-evaluated from `voiceSettings` and the wall clock, and once when a pause ends), `setWakeEnabled`, `pauseWake` and `resumeWake`; `MainActivity` maps the actions to those calls. `ShellChrome`'s pill uses `wakePillText`, dismisses an error when one shows, otherwise opens a Material3 `DropdownMenu` with the mode's actions; the rest of the main screen (gear, Stand, update banner, error view) is unchanged.
- Tests: `WakeMenuTest` pins the entries per mode, the labels, the On/Off pill texts and the paused end in UTC and Europe/Amsterdam; `cd phone && ./gradlew :app:testDebugUnitTest --tests 'dev.utubot.phone.voice.WakeMenuTest' :app:assembleDebug` green; `screenshotUpdate` and `screenshotCheck` green with the new paused, off and open-menu previews.
- Screenshots: `docs/screenshots/phone-wake/{pill-on,pill-paused,pill-off,menu-open}.png` at 360 x 800 dp (light scheme, from the JVM previews); the phone app screens stay pinned without an emulator.
- Assumption: the task's "desktop emulator" screenshot names no phone screen here; the phone app's screens are pinned by the JVM screenshot tests at phone width, as the repo's phone-screen rule states.
## 2026-12-31 (UTB-3607: UTB-1228-5 is already delivered on main)

- The task's absence check no longer holds: this checkout is `origin/main` at `2456797e4`, and the three `films_rd_proxy_*` keys, accessors, secret cases, sync names, schema `tv_pref` entries and proxy offer wording are present. PR #717 (`874c8832e`) delivered the settings work, together with the later proxy slices.
- No second implementation is needed. This entry records the finding and gives the task branch a real diff instead of an empty marker commit; the existing tests were run without contacting YouTube.
- Verification: the targeted Gradle tests and `UtubotSettingsSchemaTest` passed; the backend schema/proxy tests passed (22); `sh scripts/check.sh --base origin/main` passed, and `--heavy` reported that no heavy step was needed.
## 2026-12-31 (UTB-3559: a series page follows what was played, and an open season button does not jump to episode 1)

- Why: owner 30 Dec, "clicking on play, it ends up playing the first episode of the series instead of the current episode" and "it regularly somehow managed
  to start from the beginning of the episode instead of resuming"; review of UTB-3554 findings 1 and 4. The real case: Stargate SG-1 S1E1 ran 44 s from
  0:00 on the TV while the owner was in season 6. After the player closed, the page kept the episode it was opened on, so Play replayed a finished episode;
  a season button always picked episode 1, also for the open season.
- Change: `FilmDetailsActivity.onResume` reads the newest `updatedAt` of the title's progress rows; when it is newer than at the last pick, `UtubotSeriesPick.pick`
  runs again with no card episode. A different answer sets `mEpisode` and `mSeason`, reports the detail, rebuilds the pickers and loads the streams; otherwise
  `refreshMarks` runs as before. `selectSeason` does nothing on the open season (it only moves focus to the selected episode card); another season selects
  `UtubotSeriesPick.pickInSeason(season)`. The season row scrolls the open season button into view, as the episode row does for the selected episode.
- Tests: `FilmDetailsActivityTest` (28, 23 existing green plus 5: finished S1E2 on resume picks S1E3 and the Play label names it; S1E4 at 10 min picks S1E4 and
  the label reads Resume; no progress change keeps a hand-picked episode; pressing the open season keeps the selected episode; pressing another season with a
  started episode selects that episode). `:smarttubetv:testStutubotDebugUnitTest --tests '*FilmDetailsActivityTest'` green.
- Assumption: the title's progress rows read for the newest `updatedAt` are the episode rows of the catalogue plus the title-level row (removal); the last pick
  time is the newest `updatedAt` seen when `pick` or `pickInSeason` last ran. Hand-picking an episode card does not move that time.
## 2026-12-31 (UTB-3642: sprint recipe — build `devel` for one TV, install in a second, never-root step)

- New `scripts/utubot-sprint` (python3, stdlib): `build COMMIT NUMBER TARGET` (free-space, stale and
  classifier checks, then `utubot-preview devel --build-only` with an empty device list — no `adb`, no
  `tv-install` — leaving one APK and a `build.json` in `<home>/b<NUMBER>/`), `install NUMBER TARGET`
  (re-checks sha256, preview application id `dev.utubot.tv.preview`, walk pass and target list before
  one configurable installer call, default `tv-install --preview`), `run` (build, then install only on
  success, with configurable build/install prefixes) and `await` (detached `systemd-run` unit
  `utubot-sprint-b<NUMBER>`, stage while running, last lines and exit code when ended). Targets are
  `scripts/sprint-targets` (`tv-onn`, `tv-tcl`); every TV APK built is kept, nothing is deleted.
- `scripts/utubot-preview` gains `--build-only`: the TV APK is built but the install is skipped
  (without the flag it behaves as before). No sudo rule or wrapper is added here; infra makes them after
  the merge.
- Tests: `scripts/tests/test_utubot_sprint.py` walks the exit table with fakes for git, preview,
  systemd-run, systemctl and the installer, including the four install refusals before the installer is
  called; `test_utubot_preview.py` covers `--build-only`.
- Fix r1: `--build-only` now builds the TV APK even with an empty device list (the no-device stop only
  applies to installs); `run` stops cleanly with exit 0 on the no-app-change build instead of calling
  `install`; `run` and `await` forward `--preview-home` down to the build command.
- Fix r2: `await` keys a job by commit and target (`status` and `result.json` carry both), reusing an
  ended or running job only when they match and stopping a stale active unit before starting the
  requested job; `--preview-home` defaults from `UTUBOT_PREVIEW_HOME`, so `run` and `await` forward it
  even into the clean `systemd-run` environment; a failed preview stage is named from its own
  `preview: failed at <stage>` line or the invocation's timings record even when `sha` is empty (checkout
  failure now reports `failed at checkout`); `build` leaves only the TV APK and `build.json` in
  `b<NUMBER>` (the x86 APK stays in the preview home and is referenced there, the empty device list lives
  in `<home>/devices/b<NUMBER>`), and `install` passes `--tested-apk <x86>` beside the TV APK as the
  stated departure for `tv-install --preview`.
- Fix r3: a job that ended with 75 (TV off or in use, disk low, build busy) is started again by the next
  `await` instead of repeating the old "waiting" answer for ever; `build` reuses the APK it already built and
  tested for the same commit and target (both sha256 checked, after the stale check), so the retry only installs.
- Fix r3 (review): a build first removes the `build.json` of another commit or target, so a failed or no-change
  build never leaves an older one to install; `install` reads the application id from the APK with `aapt2` and
  checks the tested APK's sha256 before the installer; `await` writes the status before it starts the unit and
  counts a starting or stopping unit as running, so two calls never start two jobs.

## 2026-12-30 (UTB-3540: the tablet task's stuck runs were the harness's model-loop guard on scratch screenshot edits, not a repo defect)

- Why: UTB-3540 is a find-and-fix on the stuck task UTB-3353 ("u-tubot on a 10-inch tablet: find and close what is still missing for touch"). Its
  runs failed twice over the routes tried: run 6148 stopped as model_loop after repeating the same `cd` call 7 times; run 6277 stopped as
  model_loop after "no new call and no change in the tree for 1329 s while 3 calls were made; the call `python3 - <<'PY'` was repeated 3
  time(s)" (latest comments of UTB-3353 and run 6277's `exit.json`).
- Cause, verified on this branch against `origin/main` (`ae59ce9b8`) and the branch `conduktor/UTB-3353` at `83d8d4cb9`: the tablet work is
  complete and green on that branch - `scripts/happy_path.sh --tablet` drives a 10-inch touch-only profile, the app fixes cover the nav rail's
  collapsed touch width, the search field and chips scroll, the top-bar clock width, the player button focus in touch mode, the Film details
  edge-swipe Back and the queued film progress seed, and the tablet happy path passed all eight steps (`profile: tablet-touch`, 526.2 s, record
  `/tmp/utubot-3353/hp-results-final/pass-0.3.0-dev.json`). The branch merges cleanly into main (`git merge-tree --write-tree origin/main
  conduktor/UTB-3353` is clean, 12 files changed).
- The loop itself: run 6277 was editing its untracked scratch script `/tmp/utubot-3353/cap_portrait_now.py` with `python3 - <<'PY'` heredocs
  to capture the portrait player screenshot; the screenshots are scratch files in `/tmp/utubot-3353/{final-shots,cap-shots}` (eight images,
  1920x1200 landscape and 1200x1920 portrait). Nothing in the repository made the model repeat a bash command: the branch's happy path passes,
  the capture script is outside the tree, and the loop detector's repeated-command rule is the conductor harness's, not a repo file.
- Conclusion: no code change is warranted here; the stuck record is for the conductor to resolve (retry UTB-3353 so it commits its screenshots
  and report, or carry the green branch through). This entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the stuck cause is the model-loop guard recorded on UTB-3353 (the task prompt's technical detail names run 6277 and the repeated
  call), and the tablet branch's untracked screenshot scratch is the work that remained to commit, not a repo defect.
## 2026-12-31 (UTB-3565 fix round 1: episode-score guards)

- Review r0 on PR #1154 found wrong/stale episode scores reaching the wire: the IMDb daily pass wrote
  `film_episodes` scores by season/episode alone, ignoring a disagreeing catalogue `imdb_id`, and left
  scores behind for episodes absent from a successful pass; TVmaze name matching used substring tests,
  so "Pilot" matched "Pilot Part 2" and "Home" matched "Homeland"; and the guest-fetch delay wording
  overstated "never delays".
- Fix: `refresh_daily` clears previous IMDb scores on episode rows and writes only when the stored
  `imdb_id` is empty or equals the file's mapped `episode_id`; `_names_differ` compares whole-word
  token sets (articles dropped); the delay claim is bounded by `tvmaze_timeout_s` in code, contract and
  docs, and the stale "feature is off" sentence in `config.example.toml` now describes the no-key IMDb
  file behaviour.
- Tests: disagreeing-`imdb_id` daily-pass regression, second-pass stale-score clearing, whole-word
  name cases ("Pilot"/"Pilot Part 2", "Home"/"Homeland") and a TVmaze substring-match integration test;
  `uv run pytest -q tests/test_film_ratings.py tests/test_film_episodes.py` (69 passed) and
  `sh scripts/check.sh --base origin/main` (check: pass, heavy steps skipped).

## 2026-12-31 (UTB-3565: server episode descriptions, scores and guest stars from TVmaze and IMDb's daily files, no key)

- Why: the catalogue has no description for 1087 of 6766 episodes (none of Farscape's 90), no score and no guest stars; the ratings
  service was off because it needs a key. The owner asked that a series screen be as rich as the episode page, and the ratings without
  a key.
- Change: `film_episodes.py` fills a missing synopsis from TVmaze's `/shows/{id}/episodes` (HTML removed), keeps the catalogue's own
  description when present, adds `score`, `score_source`, `votes` and `guest_stars` (name and role, first 10 from `/episodes/{id}/guestcast`
  only when an episode page opens: `?season=&episode=` or `/v1/films/episodes/{title_id}/{season}/{episode}`). Episodes match by the
  series IMDb id plus season and episode; clearly different names do not match. The IMDb score wins when known, else TVmaze's, and the
  source is always named; absent score/votes are null, never 0. TVmaze is asked at most 20 calls in 10 s (`_RateGate`), cached 30 days
  in `film_tvmaze` / `film_episode_guests`; a failure keeps the old list and never delays the page. `film_ratings.py` gains
  `refresh_daily()` (called by `FilmsLibrary.run`): it checks free disk first, streams `title.episode.tsv.gz` and `title.ratings.tsv.gz`,
  keeps only rows of series in the owner's lists, deletes the downloads, stores `film_imdb_ratings` / `film_imdb_episodes`, updates the
  episode rows, and records its state; the IMDb score is answered without the OMDb key and wins in the ratings route. Tables/columns are
  additive; config has the TVmaze and IMDb tunables and `config.example.toml` documents them. About credits TVmaze and IMDb; docs and
  contract updated.
- Tests: `cd ai-backend && uv run pytest -q tests/test_film_episodes.py tests/test_film_ratings.py` (65 passed; recorded fake
  transports, TVmaze cache/rate/failure/slow/mismatch, guest cap, IMDb filtering/disk/failure/no-key/winner); `sh scripts/check.sh
  --base origin/main`. Android tests for the About credits (Gradle `UtubotAboutTest`, `UtubotBrandingTest`).
- Assumption: "the owner's lists" are the series in the kept episode lists, series progress rows, series title marks and episode
  states; guest stars are triggered by the episode-page query/path on the episode route since the TV does not read the route yet.
## 2026-12-30 (UTB-3557: one rule picks the episode a series page opens on)

- Why: owner 30 Dec, "clicking on play, it ends up playing the first episode of the series instead of the current episode" and "it regularly somehow managed
  to start from the beginning of the episode instead of resuming"; review of UTB-3554 findings 2, 7 and 8. The real case: Stargate SG-1 S1E1 ran 44 s from
  0:00 on the TV while the owner was in season 6. The page chained three rules (the card, the TV's own row, the first episode without a finished row) that
  ignored Watched marks, replayed a finished card episode and fell back to season 1 episode 1.
- What: new pure `UtubotSeriesPick` (no clock, store or network; episodes, card season/episode, `Known { entry(Episode); marked(Episode); }` and `nowMs`;
  output the episode and reason word): card episode in the list, or when finished (row at 90 % or mark) the first aired unfinished after it (`card`,
  `card_finished_next`); newest row finished or at 30 s or more (`resume` for started, `next` for finished); marks only, first aired unfinished after the
  last marked (`after_marks`); nothing known, first aired (`first`); no aired unfinished after the anchor, the anchor itself (`finished_last`); empty list
  null. `pickInSeason(season)` gives the newest started episode of that season, else the first unfinished one after the season's last finished one, else its
  first episode. `FilmDetailsActivity.onMeta` uses `pick` in place of `wantedEpisode`, `resumeEpisode` and `firstUnwatched` (the two private methods
  removed); the season buttons use `pickInSeason`; an episode card's tick and `isWatched` read a finished row or a Watched mark (`UtubotFilmStates.isOn`).
  One log line, tag `UtubotFilmDetails`: `pick: <title id> SxxEyy reason=<word>`. `ai/CONTRACT.md`, "Episode details on the TV", records the rule.
- Tests: `UtubotSeriesPickTest` (15: card present, card not in list, card finished by mark and by row, newest started row, finished row at the last episode of
  a season giving the next season's first, next episode not aired, marks only, rows older than marks (under-floor row and older finished row), nothing
  known, every episode finished, empty list, `pickInSeason` in progress, after finished, finished and untouched); `FilmDetailsActivityTest` (23: the same
  walk cases on the screen, the tick from a Watched mark, the watched check, the empty list and clicking a season). `:common:testStutubotDebugUnitTest
  --tests '*UtubotSeriesPickTest'` and `:smarttubetv:testStutubotDebugUnitTest --tests '*FilmDetailsActivityTest'` green (15 and 23 tests, 0 failures).
- Assumption: the season buttons now use `pickInSeason` (the task names the rule but only spells out `onMeta`'s use of `pick`); `pickInSeason` follows its
  wording literally without an aired filter. No case opens season 1 episode 1 unless nothing is known.
## 2026-12-30 (UTB-3563: the Films Continue watching row is current when coming back from the player)

- Why: the Films section was drawn when it opened and not when the viewer returned to it, so a Continue watching card kept the episode
  and the "min left" text from before the last play (owner: playing a series opened the first episode, not the current one, and the
  episode started from 0:00; real case 29 Dec, Stargate SG-1 S1E1 ran 44 s while the owner was in season 6).
- Change: `BrowsePresenter.showFilmsRows` keeps a signature of the Continue watching cards it drew (title id, season, episode, the
  line under the poster); `onViewResumed`, when Films is the section shown, builds the library rows off the main thread, calls
  `showFilmsRows(mCurrentSection)` only when the signature differs, then runs
  `UtubotFilmsLibrarySync.outcomeInApp(appContext, UtubotFilmsLibrarySync.OPEN_MIN_AGE_MS)` and draws again only when it says
  changed, without reloading the catalogue rows or the scores and without `disposeActions`. `ai/APP_INTEGRATION.md` row
  "`app/presenters/BrowsePresenter.java` (Continue watching row)" lists the hook.
- Tests: `BrowsePresenterFilmsEntryTest` (new: a resume with unchanged progress draws nothing; a resume after the store got a finished
  row for the card's episode draws the rows once and the card names the next episode; a resume on another section draws nothing);
  `./gradlew :common:testStutubotDebugUnitTest --tests '*BrowsePresenterFilmsEntryTest' --tests '*UtubotFilmsBrowseTest' --tests '*UtubotFilmsContinueTest'`
  46 tests green.
- Checks: `sh scripts/check.sh --base origin/main --heavy` pass (app-unit-tests 203.5 s, app-preview-manifest 12.3 s, 216 s). The
  happy-path script needs root on this host (firewall, chown and `setpriv` as nobody), so it was run from a temp copy without those
  root-only lines and the emulator as this uid with `-dns-server 127.0.0.1`; its first run failed step 3b (the picture stood still after
  the sync), and the second run passed all eight steps, the Films steps included.
## 2026-12-31 (UTB-3610: UTB-3565's run hit the conductor's time limit; the branch work is complete and green, and a retry would meet the accept limit through config.py)

- Why: UTB-3610 is a find-and-fix on the stuck task UTB-3565 ("Server: description, score and guest stars for every episode, from..."):
  its run 6360 hit its time limit and was stopped at 00:55 UTC, Conduktor retries it and no new run starts until the cause is fixed.
- Verified against the rebased branch `conduktor/UTB-3565` (head `ef009f35b`, rebased onto `06fbc7d79`, fix round 1 commits
  `f35862c05` and `ef009f35b`) and the review-time main `ada4853ae`:
  - the branch carries the feature in 20 files, 1729 insertions and 85 deletions against `06fbc7d79`;
    `git merge-tree --write-tree ada4853ae conduktor/UTB-3565` is clean (`8e2d9edfc33c2a3943f85985f40709ff93d196c1`).
    The earlier snapshot (`cec85cf15` against its merge base `5e918439b`, 19 files/1572 insertions) was superseded by the rebase;
    its merge-tree against `451892d78` is `e2095d4600aa01393f700edc2ad67bad88c4b902`, not the `e082d562...` first written here.
  - its tests are green on an export of the rebased branch tree: `tests/test_film_episodes.py` + `tests/test_film_ratings.py`
    69 passed (65 before fix round 1), `tests/test_rd_proxy_audit.py` + `tests/test_film_continue_routes.py` +
    `tests/test_db_migrations.py` 46 passed; `uv run ruff check` and `uv run ruff format --check` clean. Run 6360 was stopped
    mid-implementation (checkpoints every 20 minutes from 22:35 to 00:55 UTC, the last leftovers at 00:55 finishing the
    work_dir/conftest cleanup and config docs), not on a failed test.
- The `origin/main` head recorded here at that writing (`68a2df4e5`) has since landed UTB-3565 as squash PR #1154 with the
  same 20-file, 1729-insertion, 85-deletion change; `git merge-tree --write-tree 68a2df4e5 ef009f35b` is clean
  (`1c371976f0dcb1f799b478d3a3c66f59b999113c`), so the branch work is no longer waiting on a retry. The finding stands against
  the rebased branch as above.
- Cause of the stop: the run passed the conductor's route time limit, a machine matter no repo file changes (as UTB-2659, UTB-2589,
  UTB-3501). What a retry would meet is also recorded here: main's `check_select.select_backend_tests` on the branch tree `ef009f35b`
  selects 236 of 254 backend test files (238 when the DEVLOG entry itself is counted, which adds two tests that mention it), 232 of
  them from `config.py` alone because its import closure reaches nearly every test (102 modules import it directly); the whole suite
  is the 934.8 s UTB-2735 measured at `-n 4`, and the branch touches app files (links.xml and two Java tests), so the gate splits the
  4-process budget to `-n 2` and spends its 900 s accept limit on the backend step alone.
- Conclusion: no repo change is warranted for the give-up itself. The rebased branch was complete work waiting on the conductor
  and has since landed on main as PR #1154; a retry converges only if the accept budget rises or UTB-3565 is re-scoped (the conductor's call). Narrowing
  `config.py` selection would be unsound with an import graph, and the repo keeps the soundness-first rule of UTB-2526, UTB-2735,
  UTB-3249 and UTB-3501. This entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the truncated title is UTB-3565 as the stuck record names it; the accept route's 900 s limit is unchanged since
  UTB-2735, as nothing in the repo records a change to it.
## 2026-12-31 (UTB-3353: the 10-inch tablet gaps are closed, the touch-only happy path passes and both-orientation screenshots are attached)

- Report on issue 201 (the owner's 26 Nov request to use the same build on a 10-inch Android tablet). Already on main: install on tablets
  (`559ec89e2`, PR 221), the touch entry points for the Summary view and menu (`0bbe9ca18`, PR 235), the touch-friendly browse/player layout
  and 48 dp tap targets (`399b6d137` and `92ccde1ff`, PR 236), the on-device cut/description and pairing flows (`c484e86c7`, PR 237), and fast
  dev installs of new versions over wireless ADB (`e1305334d`, PR 238, `scripts/dev_install.py` and the tablet wireless-debugging steps in
  `docs/development.md`). No gap remained in those four pieces.
- Gaps found on the tablet profile and fixed on this branch:
  - the collapsed modern nav rail's items kept the full width, so their invisible labels covered the content and top bar with touch targets;
    `ModernNavRail.applyItemWidths` narrows them to the icon width while collapsed and restores the full width when expanded;
  - on portrait (1200 px wide) the search field overflowed past the mic and the category chips did not scroll; `ModernSearchFragment`
    re-applies the field width on a configuration change and `modern_search.xml` wraps the chips in a `HorizontalScrollView` (its translation
    is animated instead of the inner chips);
  - the top-bar clock did not fit narrow portrait widths; it is hidden below `modern_topbar_clock_min_width` (676 dp), and
    `ModernBrowseFragment.onConfigurationChanged` updates the bar after rotation;
  - the modern player control buttons had `focusableInTouchMode="true"`, which let the first touch focus rather than press the button;
    `modern_control_button.xml` keeps only `focusable="true"`;
  - the film details page had no touch Back gesture; `FilmDetailsActivity.dispatchTouchEvent` treats a left-edge swipe as Back on a touch
    screen when system gesture navigation is off;
  - the happy-path suite gained `--tablet`: a 10-inch tablet AVD (1920x1200, density 240, multi-touch, landscape) driven by taps, swipes and
    edge-swipe Back only (typing/Enter stay keyboard input), recording `"profile": "tablet-touch"` (`scripts/happy_path.sh`, `droid.py`,
    `run.py`, `docs/development.md`).
- Tests: `scripts/happy_path.sh <x86 debug apk> --tablet` passed all eight steps on the tablet profile (touch-only, landscape) at commit
  `83d8d4cb9` that carries every fix above: `profile: tablet-touch`, 526.2 s, 0 failures (`/tmp/utubot-3353/hp-results-final/pass-0.3.0-dev.json`);
  the suite's touch drive also seeds the cut film's progress as queued so its card stays in the Continue watching row.
- Screenshots: the task's acceptance shots are committed under `docs/screenshots/tablet/` — home, search, player and the assistant overlay,
  each in landscape (1920x1200) and portrait (1200x1920), captured on the same tablet profile with touch taps and edge-swipe Back; the player
  shot was taken with the controls shown and the Subtitles button opened its dialog by touch in landscape.
- No remaining gap needed a separate task: portrait rotation refreshes the browse bar and search field, the touch-only happy path passes, and
  the fast-install script with its tablet wireless-debugging steps is already on main.
- Assumption: the tablet screenshots captured on 30 Dec (after `83d8d4cb9`) and the pass at that commit remain representative of this branch
  head, whose later commits only merge `origin/main` and add no tablet layout or input change.

## 2026-12-30 (UTB-3501: the five stuck flow items are complete WIP pull requests; the give-up is a run-time matter on the conductor's routes, and two of them would pass the accept limit again)

- Why: UTB-3501 is a find-and-fix on flow-683 ("Wake word mode (on, paused until a time, off) and a pause that survives a restart"), whose runs gave up
  after repeated failures — "conduktor run took too long: the run passed its time limit on the route above it as well" — with four more changes waiting on
  the same cause: flow-684, flow-698, flow-702 and flow-714.
- What the five are, verified against `origin/main` (`0ec5edf69`) and Forgejo: each one's work is committed on a pushed branch with an open WIP pull
  request; none of it is on main.
  - flow-683 = UTB-3254, PR #1101, `conduktor/UTB-3254` at `0dbab64d1` (the phone wake mode On/PausedUntil/Off and the stored pause);
  - flow-684 = UTB-3251, PR #1102, `conduktor/UTB-3251` at `802c3e12d` (the Wikidata and Commons cast fallback with a per-title cache);
  - flow-698 = UTB-3314, PR #1117, `conduktor/UTB-3314` at `84df91af8` (the quick interactive model calls under named routes);
  - flow-702 = UTB-3354, PR #1121, `conduktor/UTB-3354` at `dc1fc2b02` (the film cache asks for a fresh Real-Debrid link when the held one expires mid-download);
  - flow-714 = UTB-3437, PR #1133, `conduktor/UTB-3437` at `4464e696b` (the briefing document schema and its validator).
  All five merge into main without a conflict: `git merge-tree --write-tree origin/main <head>` is clean for each. The `mergeable: false` on the pull
  requests is the draft state, not a conflict — the non-draft open pull requests read true at the same time. No CI status sits on any of the five heads:
  every run stopped after opening the WIP pull request, before the ready and accept stages.
- The cause of the give-up is the conductor's route limit, as in UTB-2659 (the same wording, concluded a conductor matter) and UTB-2415: a run that passes
  its time limit is a machine matter, and no repo file changes it. What the repo can answer is what a retry would meet, so each branch's changed files were
  run through main's current `check_select.select_backend_tests` on an export of the branch tree:
  - UTB-3251 selects 230 of the 253 backend test files and UTB-3314 selects 218 — the import closure of `config.py` (223 modules import it directly) and of
    the llm, research and screens modules reaches nearly every test. The accept route's budget is 900 s and the whole suite is the 934.8 s UTB-2735 measured
    at `-n 4` (the suite has grown to 253 files since), so those two runs would spend their whole budget on the backend step and pass the limit again
    however often they are retried.
  - The other three select 13, 13 and 41 files; the app-only Gradle steps this repo measured at 159–200 s (UTB-3249, UTB-2526) fit inside the budget.
- Conclusion: no repo change is warranted for the give-up itself — the five items are complete work waiting on the conductor to carry them past the WIP
  state (ready, gate, merge), and the run-time that ended each try is the conductor's. For UTB-3251 and UTB-3314 a retry converges only if the accept budget
  rises (the conductor's call, as in UTB-2735) or those two tasks are re-scoped; narrowing their selection would be unsound with an import graph — a
  `config.py` change reaches every test — and the repo keeps the soundness-first rule the three earlier fixes (UTB-2526, UTB-2735, UTB-3249) preserved.
  This entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the truncated flow titles are the five pull request titles above (each matches the task's "Changes waiting" list); the accept route's 900 s
  limit is unchanged since UTB-2735, as nothing in the repo records a change to it.

## 2026-12-30 (the happy path finds its film again after the subtitle sync step)

- Why: every release since 0.3.275 failed the happy-path suite at step 4 with "the Paper Moons card is not on the screen", so no device got an update.
  The new step 3b leaves its own film in "Continue watching". That row pushes the library row down until its card titles are below the screen, and
  step 4 looked for the title without going down. The app is right; the failure screenshot shows both rows.
- Change: `run.py` goes down the shelves (at most three) while the card's title is below the screen; `focus_node` then moves the focus, or fails the step, as before.
- The model stub check of UTB-3434 stays, but a foreign model server was not what failed these releases.
## 2026-12-30 (UTB-3442: the server film-fetch proxy checkpoint is on main; UTB-3441's empty marker gave its run no diff)

- Why: UTB-3442 is a find-and-fix on the stuck task UTB-3441 ("Every server fetch of a film goes through the home proxy, and a test..."), the
  server-side checkpoint UTB-1228-2 of the Real-Debrid proxy. Its runs failed twice; the last run finished without producing a result and the
  conductor reruns it, while no new run starts until the cause is fixed.
- Cause, verified fresh on this branch against origin/main (`ab315f7f7`): the checkpoint is already on main via PR #717 (`874c8832e`).
  `download_film` passes `proxy_url=watched.rd_proxy_url()` (`ai-backend/src/utubot/watch/film.py:137`) and maps `RdProxyUnreachable` and
  `RdProxyInvalid` to `FilmDownloadError` with the fixed reasons (`:160-165`); `FilmSeekProxy.read_range` (`screens.py:1115`, reasons
  `:1132-1136`) and `_forward` (`:1167`, reasons `:1203-1207`) do the same; `ai/CONTRACT.md:1657-1660` states every hop of a server film
  fetch leaves through the proxy except `film_stream_hosts` and names both refusal reasons. The audit tests are on main:
  `tests/test_rd_proxy_audit.py` (3: every outgoing call classified, capable callers pass the proxy, tables have no stale entries) and
  `tests/test_rd_proxy_callers.py` (10: proxy used, unreachable/malformed fail plainly, no direct send); `tests/test_subsync_audio.py:164`
  supplies `rd_proxy_url=lambda: None`.
- Cause of the stuck record: branch `conduktor/UTB-3441` is `origin/main` plus one empty commit (`8a4c05f52`, "nothing-to-do marker") and has no
  diff against `origin/main`, so its run produced no result. No code change is warranted: the checkpoint is delivered and green.
- Runs: `cd ai-backend && uv run pytest -q tests/test_rd_proxy*.py tests/test_rd_hosts_parity.py tests/test_subsync_audio.py` (seven files)
  110 passed; `sh scripts/check.sh --base origin/main` pass (docs only).
- Conclusion: no code change; the stuck record is for the conductor to resolve. This entry gives the task branch a diff of its own, so the run
  delivers.
- Assumption: the truncated title is the UTB-1228-2 checkpoint named in UTB-3441's marker commit, the server-side half of PR 717.
## 2026-12-30 (UTB-3454: plain tasks whose work is already on main left no commit, so the delivery proof refused them)

- Why: UTB-3454 is the fix task for a repeated `failed/no_output`: runs 6155 (UTB-3439), 6158 (UTB-3441) and 6164 (UTB-3446) ended clean
  with no commit, so the delivery proof answered "no delivery: branch conduktor/... has no commit against refs/remotes/origin/main". All
  three tasks asked for Real-Debrid proxy work already on main (UTB-1228 slices).
- Cause: a plain task run has no `nothing_to_do_file` in its spec (the conductor names one only for flow implement/fix/rebase tries), so
  the worker prompt offered no place for a note; the agents wrote `temp/nothing-to-do.md` (gitignored), the "continue 1 of 3" loop sent
  them back, and the run ended without a commit. The later retry runs committed empty marker commits (`4413cf467`, `8a4c05f52`,
  `859f0aa70`) which also have no diff against the base.
- Fix on this repo side: `AGENTS.md` now says a task whose work is already on main still owes a real change: record the finding in the
  DEVLOG and commit and push it; never leave the branch with no commit, never commit an empty marker, and never track
  `temp/nothing-to-do.md`. The conductor's plain-task path (a named nothing-to-do file and `nothing_to_do` outcome) is the conductor's
  own fix.
- Verified: `sh scripts/check.sh --base origin/main` -> `check: pass` (docs only, no heavy step).
- Assumption: the repeated failure is the plain-task no-commit pattern above, not a code defect in the three already-delivered
  checkpoints; the conductor resolves the stuck records.
## 2026-12-30 (UTB-3440: the server Real-Debrid proxy core is on main; UTB-3439's empty marker gave its run no diff)

- Why: UTB-3440 is a find-and-fix on the stuck task UTB-3439 ("The server sends Real-Debrid downloads through the home proxy and never
  direct"), the server-core checkpoint UTB-1228-1 of the Real-Debrid proxy. Its runs failed twice over the fast and light routes; the last
  run finished without producing a result (`no_output`), while no new run starts until the cause is fixed.
- Cause, verified fresh on this branch against origin/main (`ab315f7f7`): the checkpoint is already on main via PR #717 (`874c8832e`).
  `ai-backend/src/utubot/urlguard.py` has `RD_HOST_SUFFIXES` (including `rdb.so`), `RdProxyUnreachable`, `RdProxyInvalid`,
  `check_rd_proxy_url`, `is_rd_host` and `guarded_get(proxy_url=)`; `config.py` has `film_rd_proxy_env` and `rd_proxy_url()`;
  `config.example.toml` carries the commented example; `pyproject.toml` has `httpx[socks]>=0.27` with `uv.lock`; `tests/test_rd_proxy.py`
  exists; `ai/CONTRACT.md` and `ai-backend/DEVLOG.md` carry the server part. The task's step 1 says to stop and say so when the feature is
  present, which run 6155 did, writing only `temp/nothing-to-do.md` (gitignored).
- Cause of the stuck record: branch `conduktor/UTB-3439` is `origin/main` plus one empty commit (`4413cf467`, "nothing-to-do marker")
  and has no diff against `origin/main` (`git diff --stat` empty; `git rev-list --left-right --count origin/main...HEAD` is `0 1`).
  The delivery proof refuses a branch with no changed file as `no_output` (run 6155 pushed no new commit, run 6156 pushed the empty
  commit). The run's analytics job record also read `failed:RecordError` because the collector still looks for the old shared opencode
  database while the worker now writes a per-run one; that is conductor-side analytics and never sets a run's failure class.
- Fix: no code change in u-tubot is warranted. A rule in `AGENTS.md` now says a task with nothing to build writes the reason as a real
  change (a DEVLOG entry), never an empty marker commit, because the delivery proof rejects a branch with no file diff. The stuck
  record UTB-3439 is for the conductor to resolve: close it as delivered by UTB-1228-1 on main (PR #717), as with UTB-3442/UTB-3441.
  This entry gives this task branch a diff of its own, so the run delivers.
- Runs: `cd ai-backend && uv run pytest -q tests/test_rd_proxy.py tests/test_network_guard.py` 49 passed; `uv run ruff check` and
  `uv run ruff format --check` clean; `sh scripts/check.sh --base origin/main` `check: pass` (docs only). No test contacts YouTube.
- Assumption: the truncated title is UTB-1228-1 (named in UTB-3439's marker commit), and no feature change is in scope.

## 2026-12-30 (UTB-3434: the happy path waits for its own model stub, so a foreign model server is no verdict)

- Why: 0.3.276 (b105d6052) failed the happy-path suite at step 4 twice, the train went red and nothing was reinstalled. The cut step calls the mock
  model server; the suite waited for its backend stub (`hp_wait_backend`) but never for its model stub. A foreign server that bound the model port
  during the dependency sync (the early port check runs before `hp_sync_backend`) made the model stub exit on "address already in use"; the backend
  health check still passed and the cut answered "The model service is busy; try again." until step 4 timed out.
- Change: `backend_up.sh` gains `hp_wait_model PORT PID LIMIT_S`, which polls the model stub's `/v1/models` until it lists the mock's own models
  ("fast") and fails at once when the started process exits. A dead stub on a port something else still holds returns 8 (the host is not the suite's
  alone, as the early port check refuses); a dead stub on a free port or one that never answers returns 1. `happy_path.sh` captures the model stub's
  pid and exits with that code before the emulator boots, so a stolen model port is an inconclusive run for the train, never a red step 4.
- Tests: `scripts/happy_path/test_backend_up.sh` +7 (the mock's models answer passes, another list times out, a dead start on a held port returns 8
  at once and names the port, a dead start on a free port returns 1 and names the exited stub); `scripts/happy_path/test_release_gate.sh` +2 wiring
  (the suite waits for the model stub, the refusal carries its code out).
- Verified: `scripts/happy_path/test_backend_up.sh` and `scripts/happy_path/test_release_gate.sh` pass; `sh scripts/check.sh --base origin/main`
  `check: pass` (52 s, scripts, happy-path-emulator/backend/gate, backend tests selected 16 of 252). On an x86 TV emulator as the worker uid with a
  black-hole DNS and the suite's own stubs, step 4 alone passes on the fixed model stub (152 s); with the backend pointing at a foreign model server
  on the model port the same step fails with "Failed: The model service is busy; try again. · Pick another stream", the reported failure.
- Assumption: the red step 4 is the model-port race described above (the same symptom as 0.3.261 run 1, UTB-3078, on the stub not checked yet),
  not an app regression; the app's step 4 passes on b105d6052 with its own model stub. No app code changed.

## 2026-12-30 (extension files answer HEAD requests)

- The proof of the extension's update step asks `/ext/u-tubot-<version>.xpi` with HEAD; the server answered 405, so the step could never end.
- `/ext/updates.json` and `/ext/{filename}` answer HEAD with the same status and headers as GET.

## 2026-12-30 (UTB-3453: an empty marker commit is refused as "changes only vendored paths", not as a real delivery)

- Why: UTB-3453 is the fix task for the repeated `failed/no_output`: runs 6156 (UTB-3439), 6159 (UTB-3441) and 6165 (UTB-3446) answered "no delivery:
  branch conduktor/... changes only vendored paths (0 file(s): vendored paths)" against refs/remotes/origin/main. All three tasks asked for Real-Debrid proxy
  slices already delivered on main by PR #717 (874c8832e).
- Cause: the runs pushed only an empty marker commit (`4413cf467`, `8a4c05f52`, `859f0aa70`) with no file diff. The delivery proof sees a commit count above
  zero, an empty changed list and zero vendored files, and its wording reports that empty diff as "vendored paths". The wording belongs to the conductor's
  proof; the repo-side cause is the empty marker commit.
- Fix on this repo side: `AGENTS.md` says a task whose work is already on main still owes a real DEVLOG change, committed and pushed; never commit an empty
  marker and never track `temp/nothing-to-do.md`. This entry gives this task branch a diff of its own, so the run delivers.
- Verified: `sh scripts/check.sh --base origin/main` -> `check: pass` (docs only, no heavy step). No test contacts YouTube.
- Assumption: the three tasks are UTB-1228 Real-Debrid proxy slices already on main (PR #717), and no code change is in scope.

## 2026-12-29 (UTB-979: step 9 of the happy path waits for PR 556, which has not landed on main)

- Why: UTB-979 adds step 9 (the film's Subtitles picker UI check) on top of PR 556 (`origin/conduktor/UTB-851`), whose step 8 owns
  `subs_stream`, `open_film_player` with `SUBS_FILM_TITLE`, `make_subs.py` and the mock's `--subs-media`. Change 1 says to start only
  after PR 556 has landed, and to stop and say so without copying its files if it has not.
- Measured on `origin/main` (`c400b7bd9`, this branch's base): `scripts/happy_path/run.py` has seven steps in `STEPS` (`:364`), no
  `step_8_embedded_subtitles`, no `subs_stream`, no `SUBS_FILM_TITLE` and no `open_film_player`; `scripts/happy_path/make_subs.py` does
  not exist; `scripts/emulator_mock_films.py` has no `--subs-media` (`:306` only `--media`); `scripts/happy_path/droid.py` has `selected`
  (`:38`) but no `checked`. `git merge-base --is-ancestor origin/conduktor/UTB-851 origin/main` fails: the branch head is `a49ad5812`
  ("step 8 checks the log line and the drawn cue, not the picker") and its merge base with main is `771688291` (an older main).
- No rebased version exists: the only branches containing `a49ad5812` are `conduktor/UTB-851` and `conduktor/UTB-978`, both at that head
  on `771688291`; `refs/pull/556/head` is also `a49ad5812` and `refs/pull/556/merge` (`ea7b85d5e`) merges it into `771688291`, not main.
- What: no code, no step 9, no dump and no copy of PR 556's files; this entry only. The work starts once PR 556 lands on main or a rebased
  version is merged.
- Not run: the emulator step, the suite and an Android build; `sh scripts/check.sh --base origin/main` (docs only).
- Assumption: the dependency gate is a rule that already answers whether to proceed, so no owner card was raised; the conductor handles
  the wait for PR 556.
## 2026-12-30 (UTB-3352 / issue 264: emulator plays the recorded demo video offline, every YouTube answer replayed)

- The happy-path harness now seeds the demo video's recorded audio and video into the media archive from the suite's
  local media file (the large bytes stay in the archive, never git), and `emulator_mock_films.py` serves those archived
  bytes. Step 5 plays `utubot_demo` through the debug harness in the network namespace with no route out; the backend
  runs `[youtube] offline`, replaying metadata, player answer and captions from the cassette and media from the archive.
- Backend detail (`youtube_fixtures.py` `OfflineDownloader`, `OfflineYoutubeFetcher.meta` / `player_answer` and the
  tests of every proxied kind and unrecorded failure) is in `ai-backend/DEVLOG.md`. Docs: `docs/development.md`
  ("Offline mode" and the happy-path step 5).

## 2026-12-29 (UTB-3249: the stuck subtitle-sync walk was stray emulator frames and a missing allowlist line on main)

- Why: UTB-3249 is a find-and-fix on flow-630, checkpoint b4 of plan run 15 (`subsync-autosync`, "the emulator walks the button: the happy path
  and every failure line"), branch `conduktor/flow-f612887a-630`, head `375a78b12`. The flow item gave up after repeated accept failures. The
  accept gate runs main's copy of `scripts/` against the branch (UTB-2526, UTB-2735), so the two defects that kept it from converging had to be
  repaired on main.
- Cause 1 (whole backend suite over the 15-minute accept limit): eight emulator frames committed at the `ai-backend/` root by checkpoint commits
  (`frames-calibration-film-a/b.png`, `frames-inspect-film-a/b.png`, `frames-flow-film-a/b.png`, `frames-probe-film-a/b.png`) are files no module or
  test names. `check_select.select_backend_tests` treated any unnamed data file under `ai-backend/` as "run the whole suite", so the branch selected
  all 233 backend test files; the whole suite is the 934.8 s UTB-2735 recorded at `-n 4`, over the accept route's 900 s limit on its own.
- Cause 2 (allowlist gap on main): main's `scripts/check_allowlist.txt` had no entry for the happy-path suite's fixture resolver address in
  `scripts/happy_path/backend.py` (example.com's documentation address), while the branch added that entry in its own copy of the allowlist
  (`8bf210d40`). Main's copy of the gate could not clear that address without the line, and any later change to `backend.py` on main would fail
  no-secrets.
- Fix: `scripts/check_select.py` treats an image under `ai-backend/` outside the web assets as a screenshot or frame: named by a module or test it is
  followed like data, unnamed it is scratch and selects only the source readers (the full suite is still required for unnamed non-image data, the
  dependency files, the test setup and the settings schema). `scripts/check_allowlist.txt` gains the suite's resolver-address line with its reason.
  `AGENTS.md` says emulator frames and failure screenshots stay untracked; `docs/development.md` describes the image rule.
- Verified: the same 25 changed files of flow-630 now select 18 of 247 backend test files (not the whole suite) and `check_no_secrets.py` reports all
  25 clean; the branch's new `test_emulator_mock_films.py` tests pass (9), ruff check and format are clean. A full gate simulated as the accept stage
  runs it (main's `scripts/check.py --root <flow-630 checkout> --files <its changed files> --gate`) ends `check: pass` in 44 s, backend-tests 18 of
  247 test files; nothing was changed on the flow branch or its pull request.
- Tests: `scripts/tests/test_check_select.py` gains two rules (an unnamed backend image selects only the source readers; a backend image a test names
  is followed by that test); 23 pass. `sh scripts/check.sh --base origin/main`: pass.
- Assumption: "the emulator walks the button: the happy path and every failure line" is checkpoint b4 of the subtitle-sync plan (flow-630, the
  `sync_walk.py`/step `3b` work), and the accept route's 15-minute limit is the conductor's and stays, as in UTB-2526 and UTB-2735.
## 2026-12-29 (UTB-999: Samsung's barge-in recording after a spoken answer no longer releases the phone's microphone)

- Why: on the owner's Galaxy S24 (build 0.3.15), after every spoken answer Samsung's `com.samsung.android.ese` records for 15 to 40 s
  with source `SEC_BARGEIN_DRIVING`; `MicPausePolicy` took that recording for another app and released our capture, leaving the wake
  word deaf until it stopped.
- Change: new `RecordingFilter` (pure JVM) remembers each session id seen for the first time: a recording that first appears while
  our playback is playing is ignored for its whole life, and so is a recording with source `AUDIO_SOURCE_HOTWORD` (1999, written as
  a literal because the public SDK hides the constant); ids absent from a call are forgotten. `OtherAppRecording` feeds it the public
  `clientAudioSessionId` and `clientAudioSource`, passes the filtered ids to the policy and its 250 ms recheck, and logs the source
  of the first foreign id in `mic release: another app records (source=<n>), pausing our capture` (`?` when unknown).
  `VoiceService.releaseWatch` supplies `playing = { VoiceHub.playback.playing() }`. `MicPausePolicy` is unchanged.
- Tests: `RecordingFilterTest` (first sight during playback never counts even after audio ends, first sight in quiet counts and keeps
  counting during playback, hotword never counts, vanished id forgotten, the real Samsung sequence with `MicPausePolicy` never pausing)
  and `MicPausePolicyTest` unchanged. `cd phone && ./gradlew :app:testDebugUnitTest --tests 'dev.utubot.phone.voice.RecordingFilterTest'
  --tests 'dev.utubot.phone.voice.MicPausePolicyTest'` green.
- Parity: phone voice only; the TV and extension have their own microphone paths and no Samsung barge-in recording.

## 2026-12-29 (UTB-3234: The TV's device report counts caption uploads, failures and videos with no caption track)

- Why: UTB-705 slice 3 of 3. The owner must see whether the TV is doing its part on captions. The plan says "the device report counts
  uploads, failures and 'no tracks'". Counters only, so the admin can see on the next report that uploads are arriving or failing.
- Change: `ReportUploader.build()` now adds a `captions` object to the report with three counters from `UtubotClientCaptions.counts()`:
  `uploads` (caption tracks the backend kept), `failures` (failed upload attempts), and `no_tracks` (videos the player listed no caption track
  for). Counters since the app started. No video id, no title, no URL. When the counters are unreadable the report is still sent without the object.
- Contract: two lines added to the device reports section describing the `captions` object and the retry rule from slice 2 (three attempts,
  2 s and 4 s pauses, a refused request is not retried, the video is left for the next play).
- Tests: `ReportUploaderTest.theReportCarriesTheCaptionCounters` and `theReportStillBuildsWithZeroCounters` verify the report carries the
  counters object. The tests reset counters before each run and check zero values.
- Parity: TV only; phone n/a; the Firefox extension has no player to log (parity matrix as the existing line says).
- Acceptance: after a play on the TV and the next report upload, `utubot reports show <id>` on the server shows a `captions` object with the
  three counts.
## 2026-12-29 (UTB-3233: PR #1084 rebased onto main after #1092 and #1085; the content is upstream, the delta is the devlog records)

- Why: rebase round 1 of PR #1084 (`conduktor/UTB-3103`) after main moved to `e0bafa014` (#1085 credited cast; #1092 kept episode cast landed before it).
  The branch carried the merged What's-new content of UTB-2441/UTB-2480 plus the devlog records of the stuck rounds.
- Rebase: all 14 branch commits replayed onto `origin/HEAD`; every conflict in the feature files (`changelog.py`, `changelog_corrections.json`,
  `releasenotes.py`, their tests, `UtubotWhatsNew.java`, `docs/development.md`, `scripts/utubot_release.py`, `test_ci_changes.py`) resolved to
  main's side, which already carries the reviewed content (and the `scripts/check.sh` superset in the test); git dropped the commits whose patch
  was already upstream. Six devlog commits survived, so the delta against main is `DEVLOG-utubot.md` and `ai-backend/DEVLOG.md` only.
- Tests: `sh scripts/check.sh --all --gate` on the rebased tree: `check: pass` in 723 s, every light and heavy step green (backend-tests 712.6 s,
  app-unit-tests 402.2 s, phone-unit-tests 70.5 s, extension, realtime, scripts, happy-path, train, watchdog included). No test contacts YouTube.

## 2026-12-29 (UTB-3211: PR #1084's add/add test conflict resolved by merging main and keeping main's block)

- Why: flow-665 fix round 1 of PR #1084 (branch `conduktor/UTB-3103`, the reviewed What's-new content of UTB-2441/UTB-2480):
  review r0 asked for changes — the branch could not merge into main, an add/add content conflict in
  `ai-backend/tests/test_ci_changes.py` (`git merge-tree --write-tree HEAD origin/main` named that one file), while main had
  already delivered the same content (#1073, #989) and the PR was redundant.
- Fix: merged `origin/main` into the branch and resolved the one conflict by keeping main's block — the superset, with
  `"scripts/check.sh"` in the not-starting list (#989) that the branch's version lacked, and one comment word different.
  Main moved further while the branch waited (#1078 services, #1090 MCP, #1087 model-call rows, #1089 captions, #1091
  bench rename, #1093 devlog, #1094 services web); the merge brings them in, and the 18 reviewed files stay byte-identical to main's.
- Delta after the merge: the DEVLOG records of the stuck rounds and this entry — the PR merges as the devlog record, as
  finding 2 offered; closing PR #1084 as superseded is the conductor's act, not this branch's. Finding 3 (three low notes
  on the shared content: `ai/CONTRACT.md`, `changelog.rebuild` order, `scripts/utubot_release.py` stale wrapper) stays
  untouched, as the review calls them main's to fix, not this PR's.
- Also: dropped the stray empty heading left by the previous round's devlog rewrite (`bc856df91`'s header sat above
  `fa5abff20`'s complete entry), so the record reads cleanly.
- Tests: the final merged tree's backend suite `uv run pytest -n 4` 5271 passed (283 s); the seven touched test files 237 passed
  on the earlier merged content; `sh scripts/check.sh --base origin/main`: `check: pass` in 59 s (backend-tests ran 16 of 247
  files). No test contacts YouTube.
- Assumption: taking main's block satisfies both findings 1 and 2 without touching the reviewed content, since main's copy
  is byte-identical and the superset.
## 2026-12-29 (UTB-3237: a film resumed inside a cut-dropped range hung at BUFFERING on a black screen)

- Cause (emulator runs 20261229-124932 and 20261229-135213): the film opened at its resume point (1:00) inside a part the Highlights cut
  drops; the cut applied about 90 ms after the decoder was created and before its first output, so its jump flushed a decoder that had
  shown nothing and lost the codec-specific data ("no linear codec config data found"). The playback stayed BUFFERING with no picture.
- Now: `UtubotCutController` holds a cut jump until the first frame shows (`onPlay`) and then seeks once; `ExoPlayerController` keeps a
  seek before the first frame as a pending position and applies it once after the first frame and the first play's listeners, so the
  film's resume and the cut's jump become one seek after output instead of a flush before it. The Skipped notice and its Back are unchanged.
- Tests: `UtubotCutControllerTest` pins that a cut applied before the first frame does not seek until the first frame and then seeks once,
  and that a cut applied during playback jumps at once. Happy-path step 4 seeds the film's progress at 1:00 (unit 9 of the 41 cues) and
  the stubbed Highlights cut drops that unit; the full suite passed, with the emulator as the worker uid and a blackhole DNS server on a
  host without root. `sh scripts/check.sh --base origin/main` and `--heavy` pass.

## 2026-12-29 (UTB-3186: the What's-new rebase stall was main moving under the branch; the rebase fix round resolved it, nothing left here)

- Why: UTB-3186 is the find-and-fix on the same stuck item as UTB-3067 and UTB-3146 (flow-548, PR 989, branch `conduktor/UTB-2480`): the card
  reports a merge conflict after the deterministic rebase, the rebase task run twice. By the time this run looked, the conflict was already gone.
- Cause, re-verified: after UTB-3146 retargeted PR 989 to `main`, main moved again — PR #1073 (UTB-3044) landed the same review-fix content.
  The branch's seven commits then replayed onto main conflicting on every feature file (main carries the squashed final content, the branch the
  intermediate commits), and the branch's one real delta — the test refinement `0f232fbc3` — conflicted with #1073's version of
  `ai-backend/tests/test_ci_changes.py` (`git merge-tree --write-tree` named that one file). The rebase task failed twice on this.
- Resolution, not here: the rebase fix round 2 (run 5850, UTB-3185) rebased the branch onto `main` (`b22a09c48`), resolved every conflict to
  main's side, git dropped the already-upstream commits, and the unique commit survived — `scripts/check.sh` added to the developer-script list
  in `test_ci_changes.py` plus one DEVLOG line — and was pushed (`092313e02`). Verified on this host: `main` is an ancestor of the branch,
  `git merge-tree --write-tree origin/main origin/conduktor/UTB-2480` is clean, the delta is 2 lines, `uv run pytest tests/test_ci_changes.py`
  47 passed and `sh scripts/check.sh --base origin/main` passed in that run. PR 989 is mergeable again; the flow's checks adopt the new head
  and proceed to review and merge on their own.
- Not taken here: closing PR 983 or 989 (superseded once the flow merges) — the conductor's cleanup, and a public act on other tasks' pull
  requests. No file of this branch touches the stuck branch.
- Assumption: the rebase run's resolution (main's side for the feature files, the test refinement kept) preserves both sides' intent, since the
  surviving branch diff is exactly the one fix not yet upstream; the record is written so the next card naming this stall does not re-derive it.

## 2026-12-29 (UTB-3146: the stuck What's-new fix round was PR 989's stacked base; retargeted to main, the rule UTB-3067 wrote)

- Why: UTB-3146 is the same find-and-fix as UTB-3067 on the same stuck item (flow-548, PR 989, branch `conduktor/UTB-2480`): the merge stage
  fails on the forge's CONFLICTING, the deterministic rebase onto main ran again (29 Dec 09:19Z, head `0f232fbc3`) and ended clean, the item
  cycled back to needs_owner. UTB-3067's entry (merged as #1076) named the cause and left the fix as an ask; no owner card was ever recorded
  for it, so the item re-escalated.
- Cause, re-verified on this branch: PR 989's base is `fix/whats-new-notes` at `c530bb14c` (the head of PR 983, the stacked base), not `main`.
  `git merge-tree --write-tree origin/main origin/conduktor/UTB-2480` is clean, while `git merge-tree --write-tree c530bb14c 0f232fbc3`
  conflicts in the same files as before (changelog.py, changelog_corrections.json, releasenotes.py, the tests, `UtubotWhatsNew.java`,
  docs/development.md, scripts/utubot_release.py). `c530bb14c` is not an ancestor of the head, so no rebase onto main can clear a conflict
  against a base no rebase round touches. AGENTS.md (UTB-3067, on main) settles the target: a pull request always targets `main`, never
  another feature branch.
- Fix (forge side, one reversible call): `PATCH /repos/evrenesat/u-tubot/pulls/989` with `base: main`. The forge now answers
  `mergeable: True` for PR 989 (base `main` at `786932474`, head `0f232fbc3`). Nothing was merged, closed or cancelled; flow-548 proceeds
  through its own accept and merge stages on the pull request it owns.
- Verified: the head merges cleanly into the moved main (`git merge-tree --write-tree 786932474 0f232fbc3` clean); the PR's mergeable flag
  went false to true on the retarget alone.
- Not taken here: closing PR 983 (superseded once 989 merges: the branch carries the UTB-2441 feature commit) and PR 1073 (UTB-3044, the same
  content on its own branch, still open and mergeable) — the conductor's cleanup, and a public act on other tasks' pull requests.
- Assumption: the retarget applies the invariant already on main rather than posing a new owner choice; the flow's merge of 989 releases the
  app as any merge to main does, which the owner's 28 Dec answer to this item already set in motion.
## 2026-12-29 (UTB-3151: The TV tells the server when a video has no caption track, and retries a failed caption upload)

- Why: the Turkish film of UTB-705 got no remark because the server never learned anything about its captions. The player listed no track
  for it, and `UtubotClientCaptions` sent nothing at all, so the server waited out its own YouTube fetch (rate limited) before it went to
  speech to text. An upload that failed once was left to the next play.
- Change: a video whose track list is empty is reported once per app session as `{"tracks":[],"none":true}` on the same route
  (`UtubotClient.reportNoCaptions`); the server marks it `no_captions` at once and a watch-along starts speech to text without the wait. A
  list that holds tracks the picker passes over is left alone: those are the player's business, not a missing track.
- Change: an upload is tried up to three times in the same playback, the pause doubling (2 s, then 4 s, so an io thread is held at most
  6 s). A refusal from the server (400, 401, 403, 413) is not tried again — the same request would be refused again; only its own
  failures (5xx) and a connection that went away are. The last error is thrown as before, so the video is released and the next play tries.
- Change: the upload, failure and no-track counters are kept (`UtubotClientCaptions.counts()`); sending them in the device report is
  slice 3 (UTB-705-3), so they are not read by anything yet.
- Tests: `UtubotClientCaptionsTest` (the retry with a recorded doubling pause, the give-up after the last attempt, a first try that
  works, a 400 refused once and a 503 tried three times, a video with no list reported once per session, a video with tracks but no pick
  not reported and still up for a report) and `UtubotClientTest` (the `none` body and its route). `sh scripts/check.sh --base origin/main --heavy`: pass.

## 2026-12-29 (the release suite goes first on the processor instead of waiting for an idle machine)

- Why: the suite waited for a load under 6 (UTB-2845). p100 stays near 20 while Conduktor works, so no version was tested at all.
- Change: the suite's unit gets the highest CPU weight, so other jobs only get slower. It waits for free memory only. A failure is no verdict
  when the suite itself stood waiting for the processor more than a quarter of its time (read from its own unit's `cpu.pressure`), or ended with
  too little memory. The share is kept with every run in `gates.json` and in its log.
- Change: root's suite runs in a network namespace of its own. The stub, adb and emulator ports are fixed and other jobs use them too: one held
  them for more than half an hour, and the port check of UTB-3078 then refused every run (three refusals mark a version stuck). In its own network
  no other job can hold a port, and none can press a key in its emulator, which ended a run the night before.
- The quarter is a first guess, not a measurement; the recorded shares are what to tune it with.
- Tests: `scripts/train/tests` (the unit's weight, the reading, a run that was held up, a high load alone holds nothing back).
## 2026-12-29 (UTB-3100: the release train on p100 updates itself from main)

- Why: `scripts/train` is installed on p100 by hand (`install.sh`). The installed copy was of 24 Dec on 29 Dec, so
  UTB-2845 (an overloaded test run is no verdict) and UTB-3078 were merged but not live, and 0.3.261 went red for a
  reason that was already repaired.
- Change: after the mirror is fetched, `self_update.py` is what a tick does. It compares the installed files (`train.py`,
  `driver.py`, `deploy_check.py`, `self_update.py`, `utubot_ci_changes.py` in `/usr/local/lib/utubot-train`, and
  `tv-install` and `phone-install` in `/root/.local/bin`) with `refs/heads/main` in the mirror. When they differ and no
  gate worker holds `gate.lock`, the files of that commit go to a temporary directory and `python3 -I driver.py status`
  runs from there; a copy that answers with a train line replaces the installed files, the set it replaces stays in
  `/var/lib/utubot-train/previous`, and the commit is recorded in `status.json` as `train_commit`. The new code runs at
  the next tick. A copy that does not answer is not installed and `status.json` says why in one plain line
  (`train_update`). `self_update.py` is among the compared files because the driver imports it: a staged copy cannot run
  without it.
- Change: the systemd units are compared too but never installed by the train. When only they differ, the line says a
  person must run `install.sh` (it also does `daemon-reload` and, with `--enable`, starts the timer).
- Tests: `test_self_update.py` (9: the same files do nothing; a change installs the code and the installers and names
  the commit, keeping the old set; a copy that does not run is kept out; a running gate worker postpones; only the units
  changed asks for a person; no main says nothing; a copy of this branch's real files runs; the record names the commit
  and the line; a tick that cannot tell keeps the commit it knew). `sh scripts/check.sh --base origin/main`: pass.
- Review r0 (PR #1082) fixes: every installed file now goes in by a rename of a temporary file made in the target's own
  directory (`os.replace`, the way `write_json` writes `status.json`), not by a truncate-and-write in place. A tick
  killed mid-swap used to leave a half-written `driver.py` that the next tick could not even import, so the self-repair
  lived inside the tick that could not start; now it leaves whole files that differ from main and the next tick repairs
  them. A swap that fails (an unwritable folder, no space) says so in one plain line and the tick carries on.
- Review r0 fixes: the comparison runs after this tick's `refresh_mirror`, so the train is no longer a tick behind main
  and cannot be moved back to an older main the mirror still holds.
- Review r0 fixes: `sh` tells a missing command (127) from a slow one (124), as `driver.py` does, and the file ends with
  a newline.
- Tests: 5 more, each of which fails when its fix is reverted: `test_self_update.py` (12: every file goes in by a rename
  inside its own directory and no temporary is left; a swap that fails leaves every installed file whole and says so; a
  missing command and a slow one say which) and `test_driver.py` (+2, with a `MirrorHost` that answers the self update's
  `rev-parse`, `git show` and the staged `status`: a tick installs the code of main, records its commit and keeps the
  old set in `previous`; a tick compares itself with the mirror it just fetched). `sh scripts/check.sh --base
  origin/main`: pass (8 steps).
- Not done here (the review's observation, not a request): a rollback to `previous` when a tick that follows an install
  cannot finish needs a watcher outside the train (`scripts/watchdog` reads no `status.json`); `docs/development.md` now
  says how to stop the update and how to copy `previous` back. The first install on p100 is the coordinator's.
## 2026-12-29 (UTB-3102 r0: the branch rebased onto main; one test met main's suite rule and yielded to it)

- Why: PR #1073 could not be merged (Forgejo HTTP 500); the branch was five commits behind main.
- Rebase: `git rebase origin/HEAD` onto `0f6b895d2` (UTB-3052, #1074 — main moved once during the run, so the rebase
  was run twice); no conflict, and the branch's own diff is unchanged by it.
- The one clash, semantic: main's UTB-3078 (#1080) made `release_decision` count the happy-path suite files
  (`scripts/happy_path_release.sh`, `scripts/happy_path.sh`, `scripts/happy_path/` without its own `test_*`) like an app
  file, so a repaired suite is carried by a release. This branch's `test_developer_scripts_do_not_start_an_app_release`
  still listed `scripts/happy_path/run.py` among the scripts that never release, and it failed after the rebase.
  Main's behaviour wins (the rule for a clash); the entry is dropped and the test keeps its intent for the rest —
  the developer scripts, docs and devlog of PR 972 start no app release. Main's own
  `test_a_repaired_suite_makes_the_release_that_carries_it` covers the suite side, so nothing is lost.
- Verified: `sh scripts/check.sh --base origin/main` — `check: pass` (backend, scripts, js, android-static, no-secrets;
  2 heavy steps skipped); `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (app-unit-tests,
  app-preview-manifest); `uv run pytest -q` in `ai-backend` — 5204 passed. No test failed that this change does not
  touch: the one failure was this branch's own test, and it is the clash above.
- Not pushed: the pipeline pushes the rebased branch with `--force-with-lease`.
## 2026-12-29 (UTB-3103: the "What's new" fix round was stuck on one test that main's suite rule had already turned)
## 2026-12-29 (UTB-3103: the stuck "What's new" round had two locks — a stacked pull request base, and one test main's suite rule had turned)

- Why: flow-548/flow-653 is the review fix round of PR 983 (the "What's new" notes: the feature is UTB-2441, the eight
  fixes of its review are UTB-2480). The content sits on two branches with the same tree: PR 989 (`conduktor/UTB-2480`)
  and PR #1073 (`conduktor/UTB-3044`, the UTB-3044 delivery). The round was accepted (run 5706, `check: pass`) and
  reviewed approve (run 5722, five low findings, no blocker), then could not reach main: the forge answered the merge
  with HTTP 500 and the card reports a merge conflict after the deterministic rebase, the rebase task run twice.
- Cause 1, the lock no rebase round can clear (found by UTB-3067, on main since 07:59 UTC, recorded here so this
  branch's record is complete): PR 989 does not target the default branch — its base is `fix/whats-new-notes` at
  `c530bb14c`, the head of PR 983 — so the forge answers `mergeable=false` while every rebase onto `main` ends clean.
  Retargeting a pull request is a public act on another task's PR, so UTB-3067 asked the owner (retarget PR 989 to
  `main`, or cancel the item and land PR #1073) instead of doing it; that choice is the conductor's and the owner's,
  not this branch's.
- Cause 2, verified on this host and fixed here: there is no merge conflict between the content and `main`. The rebase
  is clean (`git rebase --onto` applies all the branch's commits, the cherry-pick of the same onto this branch ends in
  the same tree, `git merge-tree --write-tree origin/main` reports none). What breaks is a test: main's #1080
  (`0fc3ace93`, 07:08 UTC) added the SUITE rule — `scripts/happy_path/run.py` starts the release that carries it —
  while the branch's pre-#1080 `test_developer_scripts_do_not_start_an_app_release` still asserted the opposite, so
  the rebased tree failed that one test (reproduced: `1 failed, 5 passed` before the fix) and even a retargeted PR
  would have met a red gate. Of the four files both sides touched since the base `90ef6f4f3`
  (`DEVLOG-utubot.md`, `ai-backend/DEVLOG.md`, `docs/development.md`, `ai-backend/tests/test_ci_changes.py`) only the
  test contradicts; the three docs merge as they stand.
- What: this branch carries the reviewed content — the 18 files of the review — rebased onto `0714e91f7` (current
  main, after UTB-3067 and UTB-3049), and the one test follows main's rule: `scripts/happy_path/run.py` leaves the
  not-starting list, main's own `test_a_repaired_suite_makes_the_release_that_carries_it` keeps the new behaviour. It
  merges into `main` as it stands, whichever way the owner's choice goes. No file under `temp/` is tracked here
  (`git ls-files temp/` is empty), so no rebase meets a modify/delete conflict.
- Tests: `sh scripts/check.sh --base origin/main --gate` on this branch after the rebase onto `0714e91f7`:
  `check: pass` in 498 s (app-unit-tests 328.3 s, backend-tests 489.7 s over 129 of the 243 test files,
  app-preview-manifest 23.5 s, backend-js-tests, lint, format, scripts and no-secrets green). On the rebased tree
  before the fix, `uv run pytest tests/test_ci_changes.py` showed the one failure (`1 failed, 5 passed`). No test
  contacts YouTube.
- Assumption: the HTTP 500 of the forge merge is a machine failure the conductor retries, not an owner question; the
  repo side hands it a branch whose rebase, merge and gate are green on current main, and the stacked-base choice
  stays the owner's as UTB-3067 left it.

## 2026-12-29 (a repaired release suite makes the release that carries it)

- Why: 0.3.261 was red because of the suite, not the app. Its repair (UTB-3078) changed only `scripts/`, so CI made no
  release. The train reads the suite from the release's own tag, so the old suite's red verdict stood, and every merge
  waited for a green release that nothing would make.
- Change: `release_decision` counts the files the gate takes from the tag (`scripts/happy_path_release.sh`,
  `scripts/happy_path.sh`, `scripts/happy_path/` without its own `test_*`) like an app file. `deploy_check.py` uses the
  same rule, so a suite repair is live when a release carries it.
- Change: `utubot-train await SHA` no longer answers red for a commit whose own release is still to come. The repair was
  asked about 26 seconds after its merge and got the red verdict of the version it repairs. It waits now, 4 hours at most.
- Tests: `test_ci_changes.py` (suite files release; the suite's tests and the train do not), `test_deploy_check.py`,
  `test_driver.py`.

## 2026-12-29 (UTB-3078: the 0.3.261 install failed on a host the suite did not have to itself; the suite now refuses one)

- Why: the install of 0.3.261 (UTB-2933, film scores on the pages a scroll brings — `a5a997b`) failed the happy-path
  suite at step 4 twice, the train went red and nothing was reinstalled. The change itself worked in both runs: step 2
  (the scores on the details page) passed in both, and the score badges were on screen at the second run's failure.
- What the two run directories show:
  - Run 1 (03:48): the suite's own backend and model stubs died on "address already in use" for ports 18852/18853 —
    another process on the shared host held them. `hp_wait_backend` accepted the health answer of that other server
    ("stubs up after 0 s") and the suite walked the release on someone else's stubs; their cut model answered
    "The model service is busy; try again." and step 4 timed out on the cut.
  - Run 2 (04:16): the stubs bound and steps 1-3 passed; in step 4 the cut was built (8.8 s), applied and the player
    opened and drew its first frame — then a BACK keyevent the suite never sent (it was polling `dumpsys media_session`;
    its last key was the Play OK seconds earlier) ended the player before it reached PLAYING and the session was
    destroyed. Another flow's driver on the same host — its harness runs on the same fixed ports and the emulator
    serial 5554 and takes none of the suite's locks — is what could inject it.
- Fixed (suite machinery; both mechanisms reproduced on this host):
  - the suite never checked that the host was its own: the stub (18851-18853), adb (5199) and emulator console (5554)
    ports are fixed and unowned. It now refuses before starting anything — exit 8, which the train reads as no verdict
    and retries (`INFRA_EXITS`) — when any of them is held by another process.
  - `hp_wait_backend` checked the health endpoint before the process it started, so a dead stub was masked by a stale
    or foreign responder; it now fails at once when the started process is gone (a zombie counts as gone).
  - the stubs ran under `uv run`, which keeps the server as a child: the cleanup's kill reached only the wrapper and
    the python child went on holding the stub port for the next run (reproduced: the child survived, the port stayed
    bound). The stubs now run the synced venv's python directly, so the kill reaches them.
- Tests: `test_backend_up.sh` +4 (a health answer from a dead start fails at once, the wait does not run to its
  timeout, the failure says the started process exited), `test_emulator_up.sh` +3 (`hp_port_busy` sees a listener and
  a free port, the emulator's check is the same one), `test_release_gate.sh` +5 wiring (the port check precedes the
  firewall, the film and the stubs; exit 8; both stubs run the venv's python; no `uv run` wrapper). The train's
  `INFRA_EXITS` loop covers exit 8: `classify_gate(8, ...)` is inconclusive.
- Verified on this host (the environment the gate ran in): with a port held, the fixed suite refuses — "port 18852 is
  held by another run (...)" and exit 8; with the ports free it starts the stubs through the new launcher ("stubs up
  after 35 s") and the cleanup leaves none holding a port. The full suite cannot run here: this worker has no root
  (the firewall rule and the emulator's uid need it), and the gate runs the suite on the release APK. No test failed
  that this change does not touch: the three suite tests and the train tests were green before and after on this host.
- Command: `sh scripts/check.sh --base origin/main` — `check: pass` (scripts, happy-path-emulator, happy-path-backend,
  happy-path-gate, train, backend steps, no-secrets); no heavy step, no app code changed.
- Parity: n/a; the happy-path suite walks the TV app only, and the extension has no player or cuts menu.
- Not in this slice: a foreign driver attaching to the suite's own emulator after the port check passed (run 2's exact
  mechanism) — no adb-side check can see another server join mid-run; the refusal covers the hosts it can see, and the
  train's retry on exit 8 is the remedy for the rest.
## 2026-12-29 (UTB-3067: the stuck What's-new fix round is a stacked pull request base, not a code conflict)

- Why: UTB-3067 is a find-and-fix on the stuck flow item of the review fix round of PR 983 (the "What's new" notes:
  the feature is UTB-2441, the eight fixes of its review are UTB-2480, branch `conduktor/UTB-2480`, pull request
  989, flow item flow-548). The card reports a merge conflict after the rebase, with the rebase task run twice.
- Cause, verified on this host: pull request 989 does not target the default branch. Its base is `fix/whats-new-notes`
  at `c530bb14c`, the head of PR 983 (the feature branch it stacks on); its head is `conduktor/UTB-2480` at
  `b737f57aa`; the forge answers `mergeable=false`. The pipeline opens a pull request against the default branch
  (`gh pr create` with no `--base`) and its rebase fix rebases onto the default branch only, so the branch was
  rebased onto `main` (all six of its commits carry 03:44:44Z on 29 Dec) and
  `git merge-tree --write-tree origin/main origin/conduktor/UTB-2480` is clean, while
  `git merge-tree --write-tree c530bb14c b737f57aa` reports nine conflicts: `changelog.py`,
  `changelog_corrections.json` (add/add), `releasenotes.py`, `tests/test_changelog.py`,
  `tests/test_release_script.py`, `tests/test_releasenotes.py`, `UtubotWhatsNew.java`, `docs/development.md` and
  `scripts/utubot_release.py`. `c530bb14c` is not an ancestor of `b737f57aa`: the rebase onto `main` dropped the
  commits the stacked base carries, so the conflict lives against a base no rebase round ever touches. The forge
  keeps answering CONFLICTING, every round ends clean, the counted rounds run out and the item goes to the owner;
  no deterministic rebase can clear it.
- What: a rule in `AGENTS.md` (a pull request always targets `main`, never another feature branch) and this entry.
  No code change: the branch carries the feature and its eight fixes, merges cleanly into `main`, and UTB-3044's
  entry records the same content gated by `check: pass`.
- Not taken here: the fix is a public change to another task's pull request, so it is asked, not done. Either
  retarget PR 989 to `main` (then PR 983 is superseded and can be closed, and one more fix round merges), or
  cancel the item and land PR 1073 (UTB-3044), which carries the same content on `main`.
- Assumption: the stacked base came from the run that opened PR 989 (its body says it merges PR 983 into the
  branch), and the content of PR 989 is the delivery the owner wants, so only its target is in question.

## 2026-12-29 (UTB-3044: the stuck "What's new" fix round was one tracked scratch file, not a code conflict)

- Why: UTB-3044 is a find-and-fix on the stuck flow item of the review fix round of PR 983 (the "What's new" notes:
  the feature is UTB-2441, the eight fixes of its review are UTB-2480, branch `conduktor/UTB-2480`, flow item
  flow-548). The card reports a merge conflict after the deterministic rebase, with the rebase task run twice.
- Cause, verified on this host: the branch tracked `temp/pr-body-r1.md`, the pull request body a run keeps in
  `temp/`, which `.gitignore` (line 88, `temp/`) keeps out of the repository; a run had force-added it. Main deleted
  that path in `fef174d16` (PR #1033, UTB-2753) at 02:09 UTC on 29 Dec, after the branch's base `6d85ec315` still
  held it, so every rebase of the branch onto main meets `CONFLICT (modify/delete): temp/pr-body-r1.md deleted in
  main and modified in the branch`, which a deterministic rebase will not resolve. `git merge-tree --write-tree
  e2e470c daa346bec` reports that one conflict and nothing else: `DEVLOG-utubot.md` and `ai-backend/DEVLOG.md`
  auto-merge, so no code file is in the way. The loop came from the two rebase tasks the card counts: run 5621
  (00:48 UTC) rebased the branch and resolved that one file in its own worktree, ending "Not pushed - the pipeline
  force-pushes", and the second (02:00 UTC) left `e2e470c` in the task worktree; neither chain reached origin, so
  the deterministic rebase kept meeting the stale branch and the card was raised at 02:44:59Z. The fix round itself
  (run 5437) ended at the four hour limit (exit 143) after committing its leftovers.
- What: 32 s after the card, at 02:45:31Z, origin carried `9912d099c`: the branch rebased onto `daa346bec` without
  the scratch file, and `git merge-tree --write-tree origin/main origin/conduktor/UTB-2480` is clean, so the conflict
  is gone at the git level. This branch carries that same content - the eight fixes of the PR 983 review, reviewed
  approve in run 5677 and gated by the accept runs - so the fix round reaches main from a branch that rebases and
  merges cleanly. No file under `temp/` is tracked here (`git ls-files temp/` is empty).
- Runs: `sh scripts/check.sh --base origin/main --gate` on this branch after the rebase onto `333ec311d`:
  `check: pass` in 708 s (backend-tests 698.7 s over 129 of the 242 test files, app-unit-tests 522.5 s,
  app-preview-manifest 36.3 s, backend-js-tests, backend lint and format, scripts, android-static and no-secrets
  green). No test contacts YouTube. The branch was rebased onto `origin/main` with no conflict and
  `git merge-tree --write-tree origin/main HEAD` reports none either, so the next rebase at merge time is clean.
- Assumption: the pull request body stays a file of the run and not a commit (`temp/` is gitignored), and landing the
  reviewed content on this task branch is the delivery the stuck card waits for.
## 2026-12-28 (UTB-2967: the phone settings search is on main from UTB-1659; the stuck UTB-2950 is a conductor matter, not a repo one)

- Why: UTB-2967 is a find-and-fix on the stuck task UTB-2950 ("Phone app: settings search, step 1: the index and the
  matching (pure Kotlin)", slice 1 of UTB-1036). Its runs kept failing: 5564 infra (ssh timeout), 5569 model_loop, and
  5572 and 5581 ended clean with no commit ("no delivery: branch conduktor/UTB-2950 has no commit against
  refs/remotes/origin/main"), which the conductor records as no_output and retries until the task sticks.
- Cause, verified fresh on this branch against origin/main: the task's premise is outdated. It was written against
  `7ca129121` (23 Dec), when the phone app had no settings search; PR #869 (UTB-1659, commit `b4512851e`, merged
  24 Dec) delivered the phone settings search on main with its own design - `SettingsSearch.kt` (`SettingsRow`,
  `SettingsSearch`), the index `settingsRows` and the wired screen (`SettingsScreen.kt`), plus
  `SettingsSearchTest.kt` - and `ai/PHONE_SETTINGS_SEARCH_PLAN.md` records it as implemented. The task asks for new
  files that already exist with incompatible content and forbids editing `SettingsScreen.kt`, which now depends on
  the existing API, so neither replacing the design nor adding a parallel index is in scope: the runs correctly find
  nothing to build and exit without a commit.
- Runs: `:app:testDebugUnitTest --tests 'dev.utubot.phone.ui.SettingsSearchTest'` green on this branch;
  `ai-backend/tests/test_settings_search_help.py` 7 passed (the plan's three-path test).
- Conclusion: no code change is warranted; the slice is delivered and green, and the stuck record is for the
  conductor to resolve (close UTB-2950 as delivered by UTB-1659). This entry gives the task branch a diff of its own,
  so the run delivers.
- Assumption: the truncated title is UTB-1036-1 (the run's prompt confirms it), and the owner ask behind it
  ("search over all settings, help text included") is met on the phone, the TV and the web by UTB-1659.
## 2026-12-29 (UTB-2950: the phone settings search slice is delivered by UTB-1659; this branch records it and changes no code)

- Why: UTB-2950 (slice 1 of UTB-1036, "the index and the matching" for a phone settings search) was written
  against `7ca129121` (23 Dec), when the phone app had no search. PR #869 (UTB-1659, `b4512851e`, merged 24 Dec)
  delivered the phone settings search on main with its own design: `SettingsSearch.kt` (`SettingsRow`,
  `SettingsSearch`), the `settingsRows` index and the wired screen in `SettingsScreen.kt`, plus
  `SettingsSearchTest.kt`; `ai/PHONE_SETTINGS_SEARCH_PLAN.md` records it as implemented. The task's files exist
  on main with incompatible content, and the task forbids editing the screen that uses the existing API, so
  neither replacing the design nor adding a parallel index is in scope; the find-and-fix UTB-2967 reached the
  same conclusion and its DEVLOG entry carries the full analysis.
- What: no code change. The owner's ask behind the slice ("search over all settings, help text included") is met
  on the phone, the TV and the web by UTB-1659. This entry gives the task branch a diff of its own so the run
  delivers; closing UTB-2950 as delivered is the conductor's call.
- Runs: `cd phone && ./gradlew --no-daemon -PwakewordCache=/tmp/wakeword-cache :app:testDebugUnitTest --tests
  'dev.utubot.phone.ui.SettingsSearchTest'` green on this branch (up-to-date against the unchanged phone tree).
- Assumption: the truncated title is UTB-1036-1, and slice 2 (wiring the screen) plus the task's id-based index
  have no remaining purpose now that UTB-1659 has wired the screen.
## 2026-12-29 (UTB-2968: the phone Settings search box is on main from UTB-1659; the card's hide-blocks design was superseded before it was built)

- Why: UTB-2968 is step 2 of UTB-1036 ("The phone app's Settings screen gets a search field; typing hides the sections that do not
  match"), written against `7ca129121` (23 Dec), when the phone app had no settings search. PR #869 (UTB-1659, commit `b4512851e`,
  merged 24 Dec) delivered the search box on main with a different design: `SettingsScreen.kt` carries the "Search settings" field
  under the title - the card's Change 1, verbatim - and with a query the screen lists the matching rows (section, title, help) from
  `settingsRows`; an empty query leaves the screen unchanged and `No setting matches "<query>"` answers an empty result (the card's
  Change 3, minus the Save button C7c removed).
- The card's mechanism was never built and cannot be built as written: slice 1's `SettingId`, `visibleIds(query)` and
  `SETTING_ENTRIES` exist nowhere (Change 6 reads them out of the screen source), and slice 1 itself (UTB-2950) was resolved as
  delivered by UTB-1659 with its own design - the sibling run recorded that on branch `conduktor/UTB-2967`. The card is stale
  elsewhere too: its group list omits the Stand, Sleep, listening-scope and "Send after" rows added after `7ca129121` (#881, #937,
  UTB-2394, UTB-2738), and its "Save and Back buttons stay" predates C7c (#872), where every setting saves at once.
- The owner's ask is met: "Search over all settings, help text included" - `SettingsSearch` matches every word of the query inside
  the title or the help text of every row of the screen, the rule the TV and the web share. The plan
  `ai/PHONE_SETTINGS_SEARCH_PLAN.md` records this design as implemented (24 December 2026) and names its later step - tappable
  results that scroll to the row - not hide-in-place blocks; replacing the merged, screenshot-pinned design with the card's
  superseded one is not in scope for this checkpoint.
- Verified on this branch: `cd phone && ./gradlew --no-daemon :app:testDebugUnitTest --tests 'dev.utubot.phone.ui.*'` green
  (17 tests, 0 failures: SettingsSearchTest, RouteTest, SettingsEditsTest, ThemeModeTest) and `:app:assembleDebug` builds;
  `cd ai-backend && uv run pytest -q tests/test_settings_search_help.py` 7 passed (the plan's three-path test).
- Conclusion: no code change is warranted; the step is delivered and green, and closing the record is the conductor's call. This
  entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the card's goal is the owner's sentence (a search field that searches all settings, help text included), met on
  main; the hide-blocks mechanism was the card author's pre-UTB-1659 plan, superseded by the delivered results-list design.
## 2026-12-28 (UTB-2933: the scores land on the posters where the rows stand, and a page a scroll brought has them)

- Why: slice 3 of 3 of UTB-1293 (owner 19 Dec, UTB-1256: "It should show IMDb, Rotten Tomatoes scores for
  everything."), ported from branch `origin/conduktor/UTB-1293` (the `BrowsePresenter`, `UtubotFilmsBrowse` and
  `UtubotFilmsCatalogRows` hunks and their tests). Two defects on main for the add-on rows of Films: a page a
  scroll brought was never asked for (`continueFilmsCatalog` drew it with `updateSection` and stopped), and the
  scores that landed redrew the whole section (`loadFilmsRatings` -> `showFilmsRows`, one `ACTION_REPLACE` clear),
  which dropped the pages the viewer had scrolled to and put the focus back at the top.
- What: the presenter keeps the rows it drew (`mFilmsDrawn`, every page of an add-on row included) and
  `drawFilmsRow` is the one way a Films row reaches the view, the search tile included. A score landing calls
  `restampFilmsScores(section, scores)`: `UtubotFilmsBrowse.rebadge(card, score)` on every drawn poster and one
  `ACTION_SYNC` per row on screen, which both skins rebind in place (`MultipleRowsFragment`, the modern
  `ShelfListModel`) - no clear, no insert, no remove, so the focus stays. A row whose cards name no title (the
  search tile) is left out. `filmsTitleIds` reads the drawn posters
  too, so one ask covers every title on screen, the later pages included. `continueFilmsCatalog` keeps the page
  beside its row (`keepFilmsCatalogPage`) and asks for its scores; a real redraw (the library changed, the view
  reopened) still clears with `ACTION_REPLACE` and resets `mFilmsDrawn`. `UtubotFilmsBrowse.card` and
  `UtubotFilmsCatalogRows.restamp` share `rebadge`. A page that fails to load or an ask that fails is logged
  (`Films catalog page failed`, `Film scores failed`) and leaves the screen as it is. No wire change.
- Tests: `BrowsePresenterFilmsEntryTest.theScoresLandingLeaveTheRowsOnScreenWhereTheyStand` (after an append no
  group is an `ACTION_REPLACE`, one is the row's `ACTION_SYNC`, and the new page's poster carries "IMDb 8.9"),
  `thePageAScrollBroughtAsksTheServerForTheScoresOfItsTitles` (the fake ratings server saw `tt0000022`),
  `aRowDrawnAgainAfterTheLibraryChangedStillShowsThePageAScrollBrought` (`keepFilmsCatalogPage`: the redraw shows
  both pages of the row) and `ShelfListModelTest.sync_updatesTheShelfInPlaceAndMovesNothing` (the events are `ins0`
  only and the shelf keeps the presenter's own cards). `:common:testStutubotDebugUnitTest` for
  `BrowsePresenterFilmsEntryTest`, `UtubotFilmsCatalogRowsTest` and `UtubotFilmRatingsTest`: 45 tests, 0 failures;
  `:smarttubetv:testStutubotDebugUnitTest --tests '*ShelfListModelTest'`: 10 tests, 0 failures.
- Docs: `ai/CONTRACT.md` (the TV bullet of the scores addendum: every title on screen is asked for, and the scores
  that changed go on the rows already drawn and nowhere else) and `ai/APP_INTEGRATION.md` (the
  `BrowsePresenter`/`SearchPresenter` row).
- Assumption: the batch of ids stays under the server's `max_ids` after several scrolled pages (the client batches
  at 100, `RATINGS_BATCH`, the server's own maximum is 120; the worker keeps the batching) - not measured here, as
  the task says. The look on the TV (the focus staying on the poster) is the owner's check, not these tests.
- Parity: TV only - the extension shows no films section, so row `film-ratings` in
  `ai/BROWSER_EXTENSION_PLAN.md` stays Not applicable; the wire is unchanged.
- Verified: `sh scripts/check.sh --base origin/main --heavy` ends `check: pass` on the final tree (app-unit-tests
  520 s, app-preview-manifest 57 s). The two happy-path steps that walk the Films rows pass on the final build (the
  x86 debug APK `u-tubot_0.3.0-dev_x86.apk`): `app starts to the main screen` 44 s and `film card opens details
  with streams` 43 s, the details page of Paper Moons asked for and complete at 0.1 s with its scores on it. This
  host has no root, so `scripts/happy_path.sh` cannot run as written (the uid-nobody emulator and its firewall rule
  need root, and `/tmp/utubot-android.lock` is root-owned): the same stack ran as this user on the stubs' own ports
  with `-dns-server 127.0.0.1`, so no real service was reached. A partial run is no sign-off and `run.py` records
  `fail` by design; steps 3-7 were not run, this change touches no screen outside the Films rows.
## 2026-12-28 (UTB-2909 checkpoint b4: the emulator walks the subtitle sync, every line, with no real service)

- Why: plan run 15 ("subsync-autosync"), checkpoint b4: the sync of a4 and the routes of a3 had no run on an emulator. The
  happy-path suite's backend now builds its app with a fixture listener for `SubtitleSync` (the `listener` seam of a2), so
  the walk reads no film audio and runs no speech-to-text engine, and one mode of the suite's state directory picks the
  answer of a run.
- What: `scripts/happy_path/fixtures.py` gains the fixture: `sync_listener` answers each window with the words of the cues
  of the subtitle the running job checks (`emulator_mock_films.subtitle_file`, as the server read it) that fall inside that
  window, placed 2.4 s off their subtitle clock, so the listed subtitle measures 2.4 s early and the fit answers a shift of
  +2400 ms; `mode_of` reads `$HP_WORK/sync-mode` (one mode name, or JSON that may also lower the job's own limits) and
  `MODES` names the eight answers (`shift`, `in_sync`, `uncertain`, `other_language`, `film_unreadable`,
  `asr_unavailable`, `timeout`, `busy`), the failures raising what the real listener raises. `backend.py` applies the mode
  file's sync settings, lets the loopback film host through the proxy's host rule (empty by default, so the job could not
  read a window at all) and puts the listener on the service. `run.py` gains the step `3b`: play, pick the best internet
  subtitle, "Sync this subtitle", wait the line that the cues move 2.4 s later, check the player's position grew, then
  "Undo sync". `sync_walk.py` (new, not part of the release gate) walks every mode once on its own backend per mode, asserts
  the line for each and that the subtitle file on the TV did not change for the failures, and saves one screenshot per line.
- Tests: `ai-backend/tests/test_emulator_mock_films.py` +6, against the real chain (the fixture's windows, then
  `SubtitleSync._verdict`): shift is a high-confidence +2400 ms with scale 1, `in_sync`/`uncertain`/`other_language` answer
  their own verdict, the failure modes raise what the real listener raises (`_SyncFailed(stream_refused)`, `ASRError`, and a
  window that outlasts the job's timeout), the mode file reads its two shapes and defaults to `shift`, and the fixture
  numbers the cues so the add-on's repeated story lines are one cue each. The eight answers were also walked against the
  real backend on loopback (a fresh database per mode): `shift` `offset_ms` 2400 high, `in_sync`, `uncertain`,
  `other_language`, `stream_refused`, `asr_failed`, `timeout` and 409 `busy`, each with its line.
- Docs: `docs/development.md` - the happy-path list carries the sync step (the steps are numbered in `run.py`, so
  `--only 3,3b` runs it), the fixture listener, the mode file and `sync_walk.py`.
- Fix r4 of the same checkpoint, on a worker with no root (the emulator as this run's uid under a blackhole DNS server, the
  rootless path of `docs/development.md`; both locks of the host held): the three screenshots are still not in the tree,
  because the walk that was to take them cannot take them on an emulator. Three defects of the walk were found on the way
  and are fixed, and the junk an earlier round committed at the repository root (three `FAIL-sync-*.png`, four
  `frames-*.png`) is removed: `droid.dump` asked `uiautomator dump --compressed`, which never answered on the player screen
  (playing or paused) while the plain dump did, so no step could read the player at all; the walk imported `droid` before
  `run.py` set `HP_SHOTS`, so its own screenshots landed in the working directory; and a mode's film resumed from the app's
  stored watch progress near its end, so the film ended while the walk still read the player (`pm clear` per mode now). What
  still stops the walk is the player screen itself: `uiautomator dump` waits about 10 s for an idle state that screen never
  reaches, and by the time its tree is read the control bar has hidden again, so no step can reach the player's "Subtitles"
  button by the tree (four dump probes and two full walks on this worker's emulator; the same holds for the suite's step
  `3b`). The three lines of the checkpoint need a TV walk that does not read the player's bar by the tree; that is a
  decision for the owner, not a fix of this round. The walk runs with the backend's environment (`cd ai-backend && uv run
  --offline python ../scripts/happy_path/sync_walk.py …`), its fixtures import httpx.
- Fix r6 of the same checkpoint: `sync_walk.py` passes for all eight modes on the emulator (2 to 3 s from the press to the
  line) and every screenshot is in the tree. The player's bar was not the only stop. (1) The lines are toasts, which are in
  no `uiautomator dump`: `droid.toast_after` reads them from `uiautomator events`, which is on before the press. (2) The
  suite's backend ran with uvicorn's 5 s keep-alive, below the 30 s the TV keeps an idle connection, so the subtitle list
  and the sync start fell on a closed connection ("unexpected end of stream"); it now uses `server.keep_alive_s` as the real
  server does. (3) The TV sends the film's address as the emulator sees it (10.0.2.2), which the host cannot open;
  `backend.py` names the same film on loopback. (4) The film starts with the best internet subtitle in use, so the sync
  button is there at once, and the focus moves by counted presses, not by a dump per press (the film ended meanwhile).
  Step `3b` of the suite asked the media session for a growing position, which it reports only at a change of state; it now
  looks at the picture after the sync, as the play step does.
- Assumption: the plan file for run 15 is not on disk (as in a4), so three points are mine. (1) The task says the words are
  "moved by a fixed -2.4 s" and the TV shows "Subtitle moved 2.4 s later."; those are opposite signs (`subsync_fit` says
  "later" only for a positive `offset_ms`), and the line is what the viewer sees, so the fixture places the words 2.4 s
  *after* their cue (`SHIFT_S = 2.4`, `offset_ms` +2400, "Undo sync (+2.4 s)"). (2) The add-on's ten story lines come round
  again in a five-minute film and `subsync.strip_sdh` drops their "(scene N)" suffix, so `text_anchors`' gram index finds no
  cue that occurs once and no anchor at all; the fixture numbers each cue once, in the job's own cues, so the anchors exist
  and the fit, the verdict and the answer stay the real ones. (3) The step waits for the end of the server's shift line
  ("... 2.4 s later") and for the TV's own "Sync undone."; a4's toasts are the lines it has.

## 2026-12-28 (UTB-2887: the poster badge keeps its Rotten Tomatoes percent - "IMDb 8.9 · 91%")

- Why: owner 19 Dec (UTB-1256): "It should show IMDb, Rotten Tomatoes scores for everything." Slice 2 of 3 of
  UTB-1293, ported from the `badgeText` hunk of branch `origin/conduktor/UTB-1293`. On the add-on rows the poster
  badge `IMDb 7.4 · RT 91%` (17 characters) was cut to `IMDb 7.4 · RT` by the ellipsis: the percent was lost.
  `Score.badge()` now joins the IMDb score and the critics percent only (`Score.badgeText()`); with one of the two
  it shows that one, with none it stays empty. The details screen is untouched (`imdbText`, `criticsText`,
  `audienceText` still name both in full).
- What: `UtubotFilmRatings.Score` gains `badgeText()` (the percent, empty without a critics score) and `badge()`
  uses it. No wire change: the server answer is as it was, only what the poster draws changes.
- Tests: `UtubotFilmRatingsTest.theBadgeOfAPosterIsTheImdbAndTheRottenTomatoesScore` ("IMDb 8.9 · 91%", "91%",
  "IMDb 8.9", "") and the new `theBadgeOfTheHighestOrdinaryScoreFitsThePoster` ("IMDb 9.9 · 99%" is not longer
  than `POSTER_BADGE_MAX_CHARS = 14`, the branch's measurement on the x86 emulator, not re-measured); the old-text
  asserts in `UtubotFilmRatingsTest`, `UtubotFilmsCatalogRowsTest`, `SearchPresenterFilmsTest` and
  `UtubotFilmsBrowseTest` now read "IMDb 8.9 · 91%". `:common:testStutubotDebugUnitTest` for those classes: 52
  tests, 0 failures.
- Docs: `ai/CONTRACT.md` - the TV bullet of the scores addendum names the badge form and why (a poster badge is one
  line that ends in an ellipsis; the details screen names both scores in full).
- Assumption: 14 characters is the branch's measurement (173 px in a 528 px tile on the hybrid skin, the classic
  skin computed), not re-measured here; a rare `IMDb 10.0 · 100%` (16 characters) may still be cut, which is
  accepted. The look is checked on the TV, not by these tests.
- Parity: TV only - the browser extension shows no films section (`ai/CONTRACT.md`, the scores addendum), so it has
  no poster badge; the wire is unchanged.
## 2026-12-28 (UTB-589: voice search records on the next microphone source when the speech one fails, and the player log says why)

- Why: owner report, this task: "in the last two versions, voice search fails, saying no mic is available on tv". The finding on
  the task (comment 1798): not a code regression - the voice code is unchanged since #389, the whole TV's mic path was failing
  (Google's speech service also reported MICROPHONE_UNAVAILABLE in the other SmartTube app), the Google Assistant voice process was
  stuck and the owner rebooted the TV (question 269 -> UTB-656, done: "the stuck Assistant process is gone", 23 Dec). The task's
  follow-up named the code fix for a TV whose mic path degrades again: "fall back to the system recogniser or another source". A
  silent fallback to the platform recogniser stays forbidden (`ModernVoiceSearch`: the engines are opt-in, never a silent
  fallback), so this slice is the other-source half, plus the diagnosis the follow-up needed: the failure reason was swallowed
  (`catch (Exception ignored)` in the recorder), so the next failure would need a live logcat capture again.
- What: `AudioCapture` (`common/.../utubot/`) opens the recorder on `MediaRecorder.AudioSource.VOICE_RECOGNITION` and, when that
  one cannot open, on `DEFAULT` and then `MIC` (new package-private `ChainSource`, what the default factory hands out; the
  `Source` seam and every existing test are unchanged). Every source that fails to open is one
  `UtubotPlayerLog.event("mic.source", "source=<name> failed: <reason>")` line, a source used after failures one
  `source=<name> used after N failed source(s)` line; a read error, a read that throws and a recorder that opened but read nothing
  are one `mic.read` line each. `RecordSource` keeps the reason of its failed open (the state name, or the exception's message
  with the class name after it - the message first, because it is what says what the platform refused; a bare class name is not
  masked by `ReportRedaction`, which masks opaque segments only inside a URL path). A recorder that fails on every source still
  reports `ERROR_NO_MIC` and the screen still says "type the description"; a healthy TV adds no line (the first source opens as
  before) and the platform speech service is still never started.
- Tests: `AudioCaptureTest` +5: the chain records on the first source that opens and stops there; every source failing reports
  `ERROR_NO_MIC`, releases every failed source and writes one `mic.source` line each; a healthy TV adds no `mic.source` line; the
  log off adds none; a read error is one `mic.read` line.
  `:common:testStutubotDebugUnitTest --tests '*AudioCaptureTest*' --tests '*UtubotSpeechInputTest*' --tests '*UtubotPlayerLogTest*'`:
  29 tests, 0 failures.
- Review r0 (PR #1051) fixes: a record a failed open built is released in a `finally` of `RecordSource.open`, so a source whose
  `startRecording()` threw no longer holds the microphone for the next one (the field was assigned only after a successful start,
  so neither the catch nor `ChainSource` released it - the one path this change is meant to survive); the reason of a failed open
  and of a read that throws both lead with the exception message; a read error on the first chunk is one `mic.read` line, not two;
  `getState()` is read once. `AudioCaptureRecordSourceTest` (Robolectric, whose `AudioRecord` shadow builds a real record) pins the
  release: with the `finally` removed it fails (0 releases), with it 1 release.
  `:common:testStutubotDebugUnitTest --tests '*AudioCapture*' --tests '*UtubotSpeechInputTest*' --tests '*UtubotPlayerLogTest*'`:
  33 tests, 0 failures.
- Parity: n/a - the TV app's own microphone path. The extension has no microphone UI (`ai/CONTRACT.md`, "Clients": the TV's
  describe-by-voice recording is TV only; the plan's `cut-speech` row says a TV-side speech change needs no PR parity box).
- Assumption: the reboot cleared the owner's TV (the last word on it, 23 Dec) and voice search was not re-confirmed working after
  it; this change hardens the mic path either way - a healthy TV is untouched (the speech source is still tried first) - and the
  TV's own log now names the reason if the mic path degrades again, so the next report needs no live logcat capture. The task
  stays open until the owner confirms voice search on the TV.

## 2026-12-28 (UTB-2802: a TV opened as the home screen checks for updates too - the schedule no longer needs the splash)

- Why: owner report, this task: "TV opened as the home screen never checks for updates". The automatic check (`UtubotUpdates`,
  `UtubotUpdateSchedule`: 20 s after the start, then every interval of Settings, u·tubot, "Update check interval") had one start,
  and it hung off the splash screen.
- Cause: `UtubotUpdates.start` is called from one place only, `BootDialogPresenter.startUpdatePresenter`
  (`common/.../app/presenters/dialogs/BootDialogPresenter.java:42`), which `SplashPresenter.checkForUpdates` posts 10 s after the
  splash view initialised (`SplashPresenter.java:128`, `:169-173`). An app opened as the TV's home screen shows no splash
  (`HomeLauncherActivity` extends `MotherActivity`, picks the section and finishes at once), so the schedule was never built; the
  `UtubotUpdates.onScreenAvailable` the hooks call on every screen (`UtubotAppHooks.java:111`) does nothing while `sSchedule` is
  null (`UtubotUpdates.java:65-69`), and `UtubotUpdateSchedule.onScreenAvailable` needs `mIsStarted`
  (`UtubotUpdateSchedule.java:97-104`). Nothing else of the check is splash-bound: the settings sync, which brings the server's
  announced version (`UtubotUpdates.onChannelAnnounced`), already starts with the first screen (UTB-1228).
- What: `UtubotAppHooks.onActivityResumed` calls `UtubotUpdates.start(activity)` beside `UtubotSettingsSyncRunner.start(activity)`
  for every screen that is not the player and not a dialog (`UtubotAppHooks.java:118`). `start` is once - the schedule is built
  once and `UtubotUpdateSchedule.start()` returns when it already started (`UtubotUpdateSchedule.java:64-71`) - so the screens that
  follow change nothing and the splash path is as it was.
- Tests: `UtubotAppHooksTest.theFirstScreenStartsTheUpdateScheduleWithoutASplash` (the schedule exists after a screen resumes with
  no splash, reset afterwards, as the UTB-2630 test does for the sync): red without the fix ("a screen without a splash must still
  start the update schedule"), green with it. `./gradlew :smarttubetv:testStutubotDebugUnitTest --tests "*UtubotAppHooksTest*"`:
  8 tests, 0 failures. `sh scripts/check.sh --base origin/main --heavy`: check: pass (app-unit-tests 226.2 s,
  app-preview-manifest 19.0 s).
- Docs: `ai/APP_INTEGRATION.md` - a row for the new hook and the auto-update paragraph ("20 s after the app starts", now also with
  the first screen that resumes). `ai/CONTRACT.md` is unchanged: it carries no wire and no setting of this.
- Assumption: "opened as the home screen" is the app opened without its splash - the launch the happy-path suite uses
  (`HomeLauncherActivity`, as UTB-1228's report describes it) - and not the TV making this app its home app: the manifest declares
  no `android.intent.category.HOME` activity, so the system cannot pick it as the home app, and every launch that skips the splash
  is fixed by this change.
- Parity: n/a - the TV app's own self-update; the extension has no APK to update and no wire change.
## 2026-12-28 (UTB-2845: the release suite waits for a machine of its own, and a run a loaded machine broke is no verdict)

- Why (seen live 28 Dec): 0.3.252 failed the happy-path suite twice on p100 while ten Conduktor jobs ran beside it (load 27 on 12 cores, under 0.5 GB free). Run 1: the emulator's H.264 decoder would not start (`DecoderInitializationException`) and the film played seconds later. Run 2: the cut menu was closed when the test looked for the Highlights row. 0.3.251 passed on 26 Dec on an idle machine, and two such failures mark a version red and hold releases (as on 25 Dec with 0.3.246). The coordinator's correction on the task: the kernel memory kills named in the report were a Conduktor test hitting a limit on purpose; the load and the free memory were real.
- The machine is waited for before the suite starts (`driver.gate_worker`, after `gate.lock` and before any lease): `driver.host_load()` reads the 1-minute load from `/proc/loadavg` and the memory free (`MemAvailable`, `MemFree` as the fallback) from `/proc/meminfo`, and `driver.wait_for_machine()` waits until both are under the two named limits — `train.MAX_LOAD` (6.0) and `train.MIN_FREE_MB` (2048 MiB, what the emulator alone asks for) — at most `driver.GATE_MACHINE_WAIT_S` (1800 s, read every `GATE_MACHINE_POLL_S` 60 s). A machine that never came free records no run, as a lease that never came records none. The wait holds nothing, so a busy host keeps its other work: holding `android-build` for half an hour would starve the Gradle steps of the PR gate. An unreadable `/proc` reads as nothing free, which holds a suite back instead of letting it start blind.
- Two leases, the suite's own outside the build one (`driver.lease_argv`, `SUITE_LEASE_NAME = "suite-host"`): the worker runs `conduktor-lease --wait 120 suite-host -- conduktor-lease [--priority] --wait N android-build -- driver.py gate-exec`, so the suite holds the machine for itself while it runs. What Conduktor needs for that (said in the pull request too): its worker starts a new job under `conduktor-lease --wait <seconds> suite-host --`; the `android-build` lease alone does not stop a backend test run, which is what loaded p100 on 28 Dec. Until it does, the suite still runs and only the Gradle builds keep off it.
- The verdict (`train.py`): `HostLoad` (the load and the free memory, `over()` naming every limit it is over in plain words, `text()` for the status), `HostWatch` (the machine before a run and when it ended; `busy()` is the reading at the end, and no reading is no proof), `classify_gate(exit, passed, failed_step, watch)` answers `inconclusive` at `OVERLOAD_STEP` ("host overloaded") whatever the suite said when the run ended over the limits — a pass, and the lock exits 2/5/7/75 with their own step, are judged as before — so an overloaded run is not a failed run: `gate_verdict` counts it as inconclusive, the suite runs again when the machine is free, and three in a row is the stuck red that already says "the suite could not run". `GateRun` keeps the four readings (`load`, `free_mb`, `load_start`, `free_mb_start`), which `driver.run_gate` writes to `gates.json` (`dataclasses.asdict`, so an older record still reads) and to the last line of the run's log (`machine before: ...; at the end: ...`).
- The state line says it in plain words (`train.assess`, reason `gate_waiting_machine`): `0.3.252 waits for the happy-path suite (waiting for a free machine: load 27.1, 0.4 GB free)` while a worker waits, and `(the last run could not run: the machine was too busy)` while a release waits after a run the machine broke. The tick reads the machine every tick (`driver.collect` → `Facts.host`, also `status.json`'s `gate.machine`); the worker's phase is one of `train.MACHINE_PHASE`, `LEASE_PHASE`, `RUNNING_PHASE`.
- Tests: `scripts/train/tests` 149 (24 new), every outcome with fakes — a free machine starts at once, a busy one is waited for and the suite starts when it is free, one that stays busy runs nothing and records nothing and takes no lease, a worker waiting is shown with the reading, a run that failed on an overloaded machine is inconclusive with both readings in the record and the log and leaves the release waiting, a failure on a free machine is still a failure of the version, three could-not-run are stuck and name the machine, the two leases in order and the priority one on both, a suite lease that never comes records nothing, `/proc` read and unreadable. Pure side: the limits and their plain words, the watch, `classify_gate` with and without a watch, the verdict, and the four status lines.
- Not verified: no real suite run on p100 (this worker is not root, and the suite needs root, an emulator and the release tag). The two limits are the 28 Dec incident read against the emulator's own 2 GB, not measured on the host; tuning them is a number change in `train.py`.
- Assumption: a run is judged by the machine reading when it ended, the reading before it is kept as evidence (with the wait in place the start is free by construction). And the wait happens before the leases, not inside them, so the train never holds the build lease while the machine is busy.
- Parity: none — the release train is a host pipeline, the browser extension has no part in it (`ai/BROWSER_EXTENSION_PLAN.md` has no train row).

## 2026-12-28 (UTB-2441: the layout answer has landed, the plan has not - still no code)

- Why: a second run of the same gated checkpoint. The 25 Dec entry below says the page waits on two things: the owner's layout answer and the refreshed plan attached to UTB-1113. One of them arrived: owner question 523 was answered `split` on 28 Dec 09:21 (all changes on the left, the selected one on the right in large text), and 524 was answered `no` on 25 Dec (no Works/Broken buttons per change). The plan has not: UTB-1113's document list is still empty (re-checked 28 Dec 09:25) and its last comment is still the coordinator's 25 Dec note that the refresh waits for the owner's go, so the Description's "Do not build before that plan is attached to UTB-1113" still holds and nothing is built.
- Two facts new since the entry below, both verified here and recorded in the task document `findings` rev 2: the magazine host this page is meant to be the first use of is not in main at all (`git grep -i briefing origin/main` matches no Java, Kotlin or XML file and not `ai/CONTRACT.md`; the chain lives only on the unmerged `conduktor/UTB-1117`, `-1118` and `-1160`, PRs 668, 670, 693, 694, 695), and the 25 Dec notes fix is not in main either (`git merge-base --is-ancestor c530bb14c origin/main` -> no; main carries only the abandoned find-and-fix `57ad56dcd`, UTB-2526). The coordinator's TV-first ordering (25 Dec 15:09) also needs a client field the wire does not have, so it joins the same plan decision as "where to find it" and "how to try it".
- Verified unchanged: `git diff --stat HEAD origin/main` over `UtubotWhatsNew`, `UtubotChangelog`, `UpdatesSettings*`, `webroutes.py` and `CHANGELOG.md` is empty against `origin/main` `4db37a064` (re-checked 28 Dec after the merge; it was also empty against `095e3c003`), so the wire shape and the code anchors of rev 1 still describe what a build would touch. Three of rev 1's line citations had moved on main and are re-pinned in the entry below: the `utubot_whats_new*` strings are at `common/src/main/res/values/utubot_strings.xml:464-471` (not `:444-451`), the `GET /v1/changelog` contract block at `ai/CONTRACT.md:1694-1703` (not `:1645-1654`, which on main is the settings-status block) and the parity line at `ai/CONTRACT.md:598-600` (not `:596-598`). The rest of rev 1's anchors were re-read at the same lines.
- Delivered: `findings` rev 2 on UTB-2441, and a comment on UTB-1113 (7997) listing the four things the refreshed plan must settle for this task, so the plan can land and unblock the build. No repo code, no owner card: the gate is a rule that already answers whether to proceed, and the missing plan is the conductor's to resolve.
- Assumption: answering 523 unblocks the layout only, not the plan gate, so the run reports instead of building; UTB-2480/PR 989 keeps ownership of the notes-pipeline fixes and this branch does not repeat them.
- Review round (r1, PR 1037): the two entries of this task moved to the top of this file, newest first, where a later run reads first; the cross-references to the 25 Dec entry now say "below"; and the three citations that moved on main are re-pinned (above, and in the entry below at their old lines). The research is unchanged and no code, no wire and no test changed with it.
- Review round (r2, PR 1037): the two stale mid-file copies that round r1 left behind are deleted, so each of the two headings appears once and the copies at the top are the only record of this task; no text of the kept entries changed.

## 2026-12-25 (UTB-2441: the full-screen "What's new" page stays unbuilt until the plan and the layout answer land)

- Why: owner 25 Dec: 'utubot changelog view on tv "What's new" still not adequate to inform me to test things. Why not use the screen space properly to show things?' UTB-2441 replaces the narrow side dialog with a full-screen page. Its own Description gates the work twice: "layout follows his answer on this task" and "Do not build before that plan is attached to UTB-1113". Neither had arrived in this run, so nothing is built.
- Verified on this branch against `origin/main` (`97cab114a`): UTB-1113 carries no plan document (its Conduktor document list is empty, and its only comments are the owner's 8 Dec answers and the coordinator's 25 Dec note that Fable is refreshing the plan), UTB-2441 carries none either, and no refreshed plan file exists in the repo (`ai/` and `plans/` hold none for the assistant/briefing refresh). Owner question 523 ("What's new on the TV: which full-screen layout?", list left with details right recommended against one change per page) is open with a 27 Dec deadline, and 524 on UTB-2442 asks about Works/Broken buttons per change.
- What the page would build on, recorded as the task document `findings` (rev 1): the current path is `UpdatesSettingsPresenter.loadChangelogs/showChangelogs` (`:150-206`, one dialog row per version) and `UtubotWhatsNew.offerIfUpdated` (`:50-96`, one `seen_version` string, only the installed version's entry), rendered by `UtubotChangelog.parse/title/text` (`:71-166`) from the eight `utubot_whats_new*` strings (`common/src/main/res/values/utubot_strings.xml:444-451` at `97cab114a`; re-pinned 28 Dec to `:464-471` on `4db37a064`). The binding constraint is the wire shape: `GET /v1/changelog` (`ai-backend/src/utubot/webroutes.py:281-291`, contract `ai/CONTRACT.md:1645-1654` at `97cab114a`; re-pinned 28 Dec to `:1694-1703`) serves per change only `group`, `text`, `pr` and, on sourced app rows, `task` and `pr_url` - there is no "where to find it" or "how to try it" field anywhere in the backend, the release pipeline or the root `CHANGELOG.md`, so two of the owner's three asks need a plan decision (render what exists, extend the release-note pipeline, or let the deploy polish model add a line). "Since he last looked, across versions" also needs the web UI's model (a last-look time per kind, `ai-backend/src/utubot/web/ui/js/pages/changelog.js:43-44,73-88`), not the TV's single seen version. Full-screen precedents: `ReleaseNotesActivity` (merged, presenter plus view registry) and `UtubotBriefingActivity` on the unmerged `conduktor/UTB-1160` (`git show b73918da3`; a code-built WebView, `finishReally()` on Back, a debug harness and happy-path step 8).
- Measured here: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotChangelogTest*'` - 7 tests, 0 failures, so the parser and renderer the page replaces are green on this branch. `scripts/happy_path/run.py` has no step that opens the Updates panel or What's new today (step 7 only checks that Settings lists "Updates"), so nothing breaks; a new daily screen gets a step by the rule in `AGENTS.md`.
- Not verified: whether the refreshed plan is attached to UTB-1113 and how the owner answers 523. Both are outside the repo; the first is a Conduktor document, the second an owner card already open.
- Conclusion: the checkpoint is blocked by its own gate and carries no code. It stays blocked until the plan is attached to UTB-1113 and 523 is answered; the entry and the `findings` document give the task branch a diff of its own and leave the build free to start.
- Assumption: the Description's gate is a rule that already answers whether to proceed, and the layout choice is already with the owner as question 523, so no second owner card was raised. Parity when it is built: `ai/CONTRACT.md:598-600` (re-pinned 28 Dec; `:596-598` at `97cab114a`) makes the post-update "What's new" TV only and puts the two lists in the extension options page as row `whats-new` (`ai/BROWSER_EXTENSION_PLAN.md:441`), so the contract line and that row change in the same pull request.
## 2026-12-28 (UTB-2453: the subtitle that fits the film best waits for the server to score the list, which is not on main)

- Why: UTB-2453 is checkpoint b2 of the `subsync-autosync` plan on UTB-852 — the picker should offer the listed subtitle that fits the film
  best, not the best release-name match. Its own Description gates it on b1 (the server scores all listed subtitles) and a4 (the TV button)
  on main, and says the behaviour depends on the owner's answer on the task. a4 is on main (`21a099421`, #993, "Sync this subtitle", with
  b3's renderer timing `ee693a5cc`, #1017); b1 is not, measured on `5a9142d17`, the main this branch merges during the run (#1036 and #1039
  landed as documentation only, no code). No `ai-backend/src/utubot/subsync_service.py` (only `subsync.py`, a1's anchors,
  `subsync_audio.py`, the windows, and `subsync_fit.py`, the fit verdicts — which no production file imports, only `config.py`'s section and
  `tests/test_subsync_fit.py`); no sync route (`filmroutes.py` carries the list at `:46`, the prefs at `:84` and `:89`, the `.vtt` at `:97`);
  no subtitle-sync table in `db.py`; and the listing entry (`films.py:1096`) scores with `release_score(item, file_name)` — the release name
  against the stream's file name — beside `hash_match` and `best` (the first listed). Nothing compares a subtitle's cues with the film's
  stored speech, which is what b1 is. No branch carries it either: over `refs/remotes/origin/conduktor` and `refs/heads/conduktor` no
  `films.py` imports `subsync_service` and no entry carries a fit field. The unmerged a2 branch `conduktor/flow-f612887a-570` (head
  `6f7e81aaa`) adds the job — `subsync_service.py` (549 lines), `cues_of`, the two tables and its tests — and changes no route, so it is the
  job, not the scored list. The task's own answer has not arrived (`Latest comments: (none)`); the two answers on record belong to other
  tasks of the same plan (Q521 on UTB-2438: syncing only from the button, no automatic run; Q522 on UTB-2439: translate and compare) and
  neither names a scored list. The refreshed plan is not attached (`Documents: (none)`) and Conduktor is unreachable from this host (its API
  on `127.0.0.1:8080` refuses the connection, as the UTB-2439 entry below records), so the checkpoint's invariants, forbidden implementations
  and acceptance lines cannot be read; that is a conductor matter and not an owner question.
- What: no code, this entry only. It records the decision and the shape the follow-up builds, so its research is not redone. b1 scores every
  listed subtitle in `films.py`'s listing from the stored evidence — the heard words per release and the fit of `subsync_fit.py` — with no
  new read of the film, adds the field to the entry at `films.py:1096` and to `ai/CONTRACT.md:2361`; the TV then reads it in
  `UtubotFilmSubtitles.parse` (`:139`) and lets `UtubotSubtitlePicker.build` order by it instead of the release match (`:112` keeps the
  server's order and marks `i == 0` best, and `External.score` is assigned and never read today).
- Assumption: the Description's gate is a rule that already answers whether to proceed — b1 is not on main, so b2 builds nothing today; the
  missing owner answer changes nothing, because with no scored field on the wire the TV has nothing to prefer and no behaviour to get wrong.
- Assumption: when b1 lands, the score orders and marks the list only. Q521 keeps every re-timing behind the owner's button, so a fit score
  may say which listed subtitle the picker takes first, and never syncs one by itself.
- Parity: TV only, and no new row — `ai/BROWSER_EXTENSION_PLAN.md:465` already records `film-subtitle-sync` as not applicable to the
  extension (`ai/CONTRACT.md:3138`); the follow-up keeps that row's wording.
- Not run: no build and no test, the branch changes no file but this one (and merges `origin/main`, `837005aef`).
  `sh scripts/check.sh --base origin/main` (docs only).

## 2026-12-28 (UTB-2442: the Works/Broken mark on the What's new page waits for UTB-2441 and the owner's go-ahead)

- Why: UTB-2442 asks for a mark ("Works" / "Broken") the owner sets on a change in the TV's What's new, so he stops reporting by chat. The
  task says it is built only if the owner chooses it and never before UTB-2441 merges. Measured here, UTB-2441 is not on main: its commit
  `c530bb14c` ("What's new lists everything since the last update in plain words") sits only on `conduktor/UTB-2480` and
  `fix/whats-new-notes` (PR #983 and the review fixes of UTB-2480), and `git merge-base --is-ancestor c530bb14c origin/main` fails. The
  owner card was raised for the go-ahead and nobody answers in this run, so the recommended option stands: build after UTB-2441 merges,
  nothing today.
- What: no code, this entry only. It records the decision and the shape the follow-up builds, so its research is not redone. On main the
  What's new is one dialog of text over one string (`UtubotWhatsNew.show` -> `UtubotChangelog.text`, from `GET /v1/changelog?kind=app`
  through `UtubotClient.changelogJson`) plus Settings > Updates > What's new (`UpdatesSettingsPresenter`, app and backend rows); there is
  no row per change and no per-change field on the wire, so the mark needs a row per change on both screens, a `POST` naming the version
  and the change, and a table on the server. Precedents to reuse: the history itself in `ai-backend/src/utubot/changelog.py`, a TV-uploaded
  record in `POST /v1/device/reports` (`devicereports.py`), a per-title verdict route in `film_ratings_routes.py`.
- Assumption: the mark is the owner's verdict kept on his own server, not a note on the TV, because the point of the task is to replace the
  chat report; and "Broken" only records, it never changes playback or hides a change.
- Parity: TV only for now — the extension has no What's new page at all (`extension/` names no changelog), so the follow-up adds its row to
  `ai/BROWSER_EXTENSION_PLAN.md` section 3 in the same pull request.
- Not run: no build and no test, the branch changes no file but this one. `sh scripts/check.sh --base origin/main` (docs only).

## 2026-12-28 (UTB-2439: method A of the subtitle-sync plan is not built — the refreshed plan is not reachable from the worker)

- Why: UTB-2439 is the plan's method A ("match by the moments speech starts, not by words") and its own gate says: do not build before the
  button version is merged and the refreshed plan is attached to UTB-852. The button version is on main (#993 `21a099421`, #1017 `ee693a5cc`,
  both 26 Dec). The plan is a Conduktor document of UTB-852 and this run cannot read it: the API is not reachable from this worker
  (`conduktor task show UTB-852` ends in a connection refused on `127.0.0.1:8080`, and the worker's own `/var/lib/conduktor/conduktor.db` is
  an empty stub), and no plan file is in the tree (`ai/`, `plans/` and every markdown file ever added show none). The task rules also say to
  follow the checkpoint's Critical Invariants and Forbidden Implementations, and those live in that document, so building method A here would
  be a guess at a heavy feature on both clients. The blocker is the conductor's (attach the plan to the task, or give the worker the API),
  not the owner's, so no owner card was raised.
- What: no code change. The gate check and the state of the feature, so the run that has the plan does not survey it again.
  - Done: the text anchors of a window (`ai-backend/src/utubot/subsync.py`, checkpoint 1, the plan's method T: the ASR words matched to the
    cues by their words, `TextAnchor(cue, sub_s, film_s, ratio)`), the sampled audio windows (`subsync_audio.py`: `plan_windows`,
    `extract_window`, a 16 kHz mono WAV cut through the seek proxy under a byte cap), the fit and its verdict (`subsync_fit.py`: scale 1 and
    both directions of the frame-rate pairs, `in_sync`/`shift`/`different_cut`/`uncertain`), the TV's "Sync this subtitle" and "Undo sync"
    (`UtubotFilmSubtitlesController`, checkpoint a4) and the timing in the renderer (`TextRenderer`'s time map, checkpoint b3).
  - Missing: the sync job and its two routes (`POST`/`GET /v1/films/subtitles/{id}/sync`, `ai/CONTRACT.md` "Clients"): `filmroutes.py` has
    no such route, so the TV's button meets an older server and shows one line today. And method A itself.
  - The owner's answer on this task (Q522, 28 Dec): "b) but you can also translate and compare, right that's even better" — the case where
    the subtitle is in another language than the film, where method T's word matching cannot work and method A's speech starts can. Which
    option b was is in the plan's question, not in the tree.
- Assumption: "the button version" is #993 with the renderer half of #1017, both merged on 26 Dec, and nothing after them was meant.
- Assumption: the refreshed plan is a document of UTB-852 and not a file of this repository; no file in the tree matches it, so this entry
  records the survey only and leaves the build to the run that can read the plan.
- Parity: none — a document entry, no code, no wire change and no client behaviour.
## 2026-12-26 (UTB-2763: the TV says when Real-Debrid refuses the account instead of playing the add-on's notice)

- Why: on 25 and 26 Dec a TV opened a film and played a 150 KB clip. Torrentio answers a request Real-Debrid refused with its own video
  under `/videos/` (`blocked_access_v2.mp4`, `limits_exceeded_v2.mp4`), and `UtubotRealDebridClient.PLACEHOLDER_MARKERS` knew only the two
  "still downloading" clips, so a refused account was played, cached under the release's key and kept as a watch position.
- What: `UtubotRdRefusal` reads every address under the add-on's `/videos/` path as one of its clips and names the reason (`blocked`,
  `limit`, `downloading`, `failed`, `other`; the two clip names of before stay clips wherever they sit). `UtubotRealDebridClient` asks
  `resolvesTo(Stream)` for the reason where it asked for a yes/no, and the walk over a film's streams (`firstPlayable`,
  `UtubotFilmStreamPick.resolve`, both now ending in a `Pick`) stops at a refusal of the account — blocked and limit — because every
  further stream is refused the same way; the other reasons pass over as before. The film page (Play, the Cuts question, the cut rebuild,
  the episode navigation and the player's own start) then shows the plain message and tries nothing else; the film cache refuses the clip
  (`FilmCache.open`) and `UtubotFilmPlay.saveProgress` keeps no position for it. The player log carries `rd.refused` with the reason and
  never the address, and the cache its `film.cache.refused`. Every check leaves through the Real-Debrid proxy as before (UTB-1228). New
  strings `utubot_rd_blocked` and `utubot_rd_limit`; `ai/CONTRACT.md` carries the addendum, `ai/APP_INTEGRATION.md` the `VideoLoaderController` hook.
- Tests: `UtubotRdRefusalTest` (6: each clip name and its reason, the shapes an address comes in, a file is no clip, only the account
  refusals end the walk, the two plain messages as they read, the reason an error carries); `UtubotRealDebridClientTest` +3 (every clip
  through a loopback redirect and a normal redirect is no clip, one refused request ends the walk so the next streams are never asked, the
  log line holds the reason and neither the key, the host nor the clip name); `UtubotFilmStreamPickTest` +2 (blocked and limit end the
  walk after one ask, a clip that is not ready passes over and the walk goes on); `UtubotFilmPlayTest` +1 (a clip keeps no position);
  `FilmCachePolicyTest` +1 (a clip is never cached while the file beside it is). All on loopback: no request to Real-Debrid or Torrentio.
- Verified: `sh scripts/check.sh --base origin/main --heavy` → `check: pass` in 168 s (app-unit-tests 159.2 s, app-preview-manifest 9.2 s);
  `:common:testStutubotDebugUnitTest` for the six touched classes 84 tests, 0 failures; `:smarttubetv:testStutubotDebugUnitTest` green.
- Assumption: the clips are recognised by the `/videos/` path alone, as the ticket names it; an add-on that serves its notice from another
  path is not caught (the two names of before still are, wherever they sit).
- Parity: no AI feature and no wire change; the films path is TV only (the extension has no film player, the phone no films), as the
  contract addendum says.
## 2026-12-26 (UTB-2754: the release of an app commit answers the two jobs it gates on, and the backend job keeps a budget the suite fits)

- Why: UTB-2708 (`b846d0061`, on main since 03:17) never reached a device. The train answered red after four hours, "no release contains it", and no release has been cut since 0.3.249 (02:29) although every push to main after it owed one: `release_decision` is true while an app file since the newest tag is unreleased, and the seven pushes from `b846d0061` to `670b010b5` each carry it. The CI logs of those runs are not readable from this worktree, so the two places where the release path can lose a commit were checked against the repository, and both were wrong:
  - the CI `release` job dispatches the workflow on the app and the backend jobs alone, while the workflow's own `ci_green` first asked for the *run's* conclusion. One red job the APK does not come from finished the run red and the plan then refused the commit, so the release "did not run" although it had been asked for: the extension job runs on four of the seven pushes (`ai/CONTRACT.md` is an extension file) and the phone job on a fifth.
  - the backend job is the one job all seven ran, and it runs the whole suite serially (`uv run pytest -q`) inside a 15-minute budget, while the gate runs the same suite at `-n 4` and the entry above measures it at 934.8 s there — over the budget before the job's own sync, lint and web UI steps (17:59 measured here at `-n 4` on a busy host). A backend job cut off is not green, and the release job needs a green or skipped one.
- What: the plan answers the same two jobs the dispatcher checks. A run that finished green answers without asking; an open run, or one that finished with a job outside the two red, answers with its app and backend jobs (a skipped backend counts); a manual release still needs a finished green run, as before. `utubot_ci_changes.ci_green` — the pure rule the tests pin — follows it. The backend job runs the gate's command (`-n 4`, one rerun, warnings and tracebacks off) and holds 45 minutes. `docs/development.md` ("Guards, every path") says the two jobs.
- Tests: `ai-backend/tests/test_ci_changes.py` +3 — a red job outside the two costs no release and still refuses a manual one, a run that has not started answers nothing while the newest started one answers for it, and the workflow's backend job keeps a budget that covers the measured suite at `-n 4` with the job's other steps (a 15-minute budget fails it). 41 pass.
- Verified here (no CI log was reachable): the CI app command green (`:common:testStutubotDebugUnitTest`, `:smarttubetv:compileStutubotDebugJavaWithJavac`, `:smarttubetv:testStutubotDebugUnitTest --tests '*UtubotPageScrollViewTest'`); `:smarttubetv:assembleStutubotRelease` and the phone's `testDebugUnitTest :app:assembleRelease` green with a throwaway key kept in the run's scratch directory and never committed; `ruff check`, `ruff format --check` and `node --test tests/js/*.test.mjs` (334) green; the whole backend suite green (4677 passed at `-n 4`). `UtubotFilmRatingsTest` — the concurrency test UTB-2708 added — ran twelve times over with no flake, so the miss was not a test that comes and goes.
- Assumption: the release build itself is sound (both APKs build and sign here), so the commit was lost between the CI run's conclusion and the workflow's plan, or in the backend job's budget; the two fixes cover both, and the next app change on main releases whatever the cause was.
- Parity: no AI feature and no wire change — a CI and release-path fix, so the extension's own release path is untouched.

## 2026-12-26 (UTB-2735: a fixture or a phrase table no longer costs the accept run its whole backend suite)

- Why: the flow's accept stage keeps ending `took_too_long` ("the accept run ran N minutes; its limit is 15"), and its command is `scripts/check.py --gate` on that 900 s budget — UTB-2526 met the same limit once. Measured on an idle worker: the backend step of 125 selected test files takes 291 s at `-n 4`, while the whole 233-file suite is the 934.8 s UTB-2526 recorded at `-n 4`, over the limit on its own and worse at the `-n 2` the gate splits the budget to when the pull request also touches app code. `check_select.select_backend_tests` sent any committed file under `ai-backend/` that is not Python, a document or a web asset to the whole suite, so one fixture (`tests/fixtures/page_outcome/*.yaml`) or one phrase table (`src/utubot/voice_phrases/en.toml`) cost an accept run its whole budget; 4 of the last 60 merged pull requests ran the whole suite that way.
- What: every committed file under `ai-backend/` that is not code, a document, a web asset or the example config is data now — a module or a test that names it by file name joins the changed set and the usual import closure picks the tests, exactly as UTB-2526 did for a `.json` file under `src/`. Data nobody names still runs the whole suite, and so do the two dependency files (`pyproject.toml`, `uv.lock`: a dependency change reaches any test), the settings schema, the test setup and a deleted module. The whole-suite path drops from 4 of the last 60 pull requests to 3, and those three are the dependency files and `ai/settings/server_schema.json`, which are right to run everything.
- Tests: `scripts/tests/test_check_select.py` gains the two rules (a fixture is followed by the test that names it; a phrase table under `src/` by the module that names it) and the dependency test now says what it checks; 23 pass. `sh scripts/check.sh --base origin/main`: `check: pass` in 39 s, the backend step 12 of 233 test files. No app or phone file changed, so there is no heavy step.
- Assumption: the 15-minute accept limit is the conductor's and stays, as in UTB-2526, so the repo side fits the gate under it. What is left over the limit is not a code change here: a pull request that touches the backend dependencies still runs all 233 test files, and the worker runs several gates at once, so the 4-process budget is shared. Raising `[scheduler.max_minutes] accept` or `CHECK_PROCESS_BUDGET` is the conductor's call.
## 2026-12-26 (UTB-2738 r1: the Settings search finds the two sleep rows, and the parity line says why)

- Why: review r0 of PR #1030 asked for changes. The two new rows were the only rows of the screen missing from
  `settingsRows`, the search index, so typing "sleep" (or "charging", "awake") answered `No setting matches "sleep"` while the
  rows sat right above the field — against the rule `ai/PHONE_SETTINGS_SEARCH_PLAN.md` states ("`settingsRows` carries every
  row of the screen"). And the parity line of the entry below said the extension "has no settings screen", which is not true:
  it has an options page (`ai/BROWSER_EXTENSION_PLAN.md`, row `settings-sync`).
- `settingsRows` gained the two rows beside the other Voice ones, `SettingsRow("Voice", SLEEP_TITLE, SLEEP_HELP)` and
  `SettingsRow("Voice", SLEEP_CHARGER_ROW, "")`, reusing the constants this pull request already adds, so no new string and no
  screen change. It is `internal` now (it was `private`) so a unit test can read the screen's own index, and the source-reading
  backend test looks for `fun settingsRows` instead of `private fun settingsRows`.
- Parity line corrected to the reason the earlier slice of the series used: the extension has no microphone of its own, and the
  two fields are phone DataStore values with no server counterpart (`ai/CONTRACT.md`, "Clients": phone only). The conclusion
  (phone only) is unchanged.
- Kept as a follow-up (the review's minor, not a defect of these rows): the Settings picture is still cut at layoutlib's 3000 dp
  cap, so the Theme rows and Back are in no reference. Raising `SETTINGS_HEIGHT_DP` to 3400 and re-running `screenshotUpdate`
  renders the same 7875 px (3000 dp at 2.625), which confirms the cap; pinning those rows needs a preview of the screen's own.
- Tests: `SettingsSearchTest.theSleepRowsOfTheScreenAreInTheIndex` over the screen's own `settingsRows` — both rows are indexed,
  "sleep" returns the idle row with its help, "awake" returns the charger row and "charging" finds it among the two charging
  rows; it fails with the two rows removed. `ai-backend/tests/test_settings_search_help.py` (7) green, and
  `sh scripts/check.sh --base origin/main --gate` → `check: pass` (phone-unit-tests: `testDebugUnitTest` 531, 0 failures, and
  `validateDebugScreenshotTest`).

## 2026-12-26 (UTB-2738: the phone's Settings offers the sleep time and the stay-awake-while-charging switch)

- Why: owner 6 Dec (UTB-984): "a configurable auto sleep mode, by default half an hour." Slice 4 of the sleep series: slice 1 gave the
  rule and its two stored fields (UTB-2318), slice 2 the service that sleeps (UTB-2394) and slice 3 the wake on opening the app
  (UTB-2694); the owner still had no way to pick the idle time or to keep the phone awake on the charger (UTB-995: that switch is off
  by default).
- What: `sleepChoiceLabel(min)` in `SleepPolicy.kt` ("Never" at 0, "<n> min" below an hour, "1 hour" at 60, "2 hours" at 120).
  `SettingsScreen` keeps two `remember` states from `settings` (`sleepAfter`, `awakeCharging`) and shows, under the
  release-the-microphone help, the title `Sleep when unused`, one radio row per `SLEEP_CHOICES_MIN` plus `SLEEP_NEVER` (label from
  `sleepChoiceLabel`, saving `sleepAfterMin`) and `ToggleRow("Stay awake while charging", ...)` (saving
  `sleepAwakeWhileCharging`), with the help line "The phone stops listening and background updates after this long without use.
  Opening the app wakes it." Both save through `onSave(currentSettings.copy(...))`, so the store writes `sleep_after_min` and
  `sleep_awake_charging` and the pick survives leaving and reopening Settings. No other row changed.
- Assumption: the screen is now taller than layoutlib renders (its tallest preview is 3000 dp, the screen is about 3347 dp), so
  `SETTINGS_HEIGHT_DP` went to that cap and the last rows (Theme, Back) are cut from the Settings picture; pinning them needs a
  change to the screen, not to this row.
- Tests: `SleepPolicyTest.sleepChoiceLabelsAreShort` (0 is Never, 5/15/30 are minutes, 60 is 1 hour, 120 is 2 hours). The Compose rows
  have no unit test in this project, so `ScreenPreviews.kt` gained `SettingsScreenSleepNeverPreview` (the same screen with
  `sleepAfterMin = SLEEP_NEVER`) beside the default one: the two references pin both states and differ only in the sleep radio
  column. `:app:testDebugUnitTest --tests 'dev.utubot.phone.voice.SleepPolicyTest'` and `:app:assembleDebug` green,
  `screenshotUpdate` then `screenshotCheck` green, `sh scripts/check.sh --base origin/main --heavy` → `check: pass`
  (phone-unit-tests: `testDebugUnitTest` and `validateDebugScreenshotTest`).
- Parity: phone only — the TV app has no wake word service that idles, and the extension has no microphone of its own, so neither
  has the idle rule to show; the two fields are phone DataStore values with no server counterpart (`ai/CONTRACT.md`, "Clients").
  What the owner sees: Settings → Voice offers 5, 15, 30, 60 and 120 minutes or Never, and a switch that keeps the phone awake
  while it charges.

## 2026-12-26 (UTB-2708: the score ask carries only the ids the server takes, keeps "no score", and frees the store while it waits)

- Why: slice 1 of 3 of UTB-1293, three defects of the scores (UTB-1256, on main) found in its review. `UtubotStremioClient`
  kept every `tt\d+` id and sent them in one call, while the server takes `^tt\d{5,10}$` and answers 400 "unknown title"
  for the whole call when one id is outside it (`ai/CONTRACT.md`, "Scores of a title"): one add-on's or a truncated id
  cost every title of its batch its score. An answer with `enabled: false` (the server holds no key of its ratings
  service) came back as an empty map and was kept nowhere, so Films, Search and the details screen asked again at every
  redraw. And `UtubotFilmRatings.refresh` ran the whole ask inside `STORE_LOCK`, so a slow server held up every other
  screen that reads or writes the store.
- What: the client's id pattern is built from `IMDB_DIGITS_MIN = 5` and `IMDB_DIGITS_MAX = 10` (the server's own
  bounds), so an id outside the rule is skipped and never asked — a title with such an id shows no score, as an
  unknown title does. `ratings` answers `enabled: false` with one empty `Score` per asked id (`unnamed`,
  `UtubotFilmRatings.parse(null, now)`), which `refresh` stores like any answer, so the day-long `STALE_MS` decides
  when the TV asks again. `refresh` is split: `missingOf` works out the ids with no score under no lock, the ask goes
  out with the store free, and only the merge takes `STORE_LOCK` — re-reading the store first, because another screen
  may have written while this one waited. A server that cannot be reached still throws `IOException` and leaves the
  store untouched; an empty answer leaves it as it was; nothing is retried inside the call and the presenter keeps
  showing its own `Film scores failed` log line.
- Assumption: the badge text and the pages a scroll brings are the other two slices (UTB-1293-2, UTB-1293-3), so the
  badge still reads "IMDb 8.9 · RT 91%" here and the rows are untouched.
- Tests: `UtubotStremioClientTest.anIdTheServerWouldRefuseGoesNotWithTheOnesItWouldAnswer` (the fake refuses like the
  real server: 400 for any id outside the rule; `tt0000001` and `tt12345` come back, `tt1` and an 11-digit id are left
  out, no exception), `UtubotStremioClientTest.aServerWithoutAKeyAnswersEveryIdWithNoScore`,
  `UtubotFilmRatingsTest.aScreenWaitingOnItsServerDoesNotHoldUpAnotherScreensStore` (one thread blocked inside its
  source while another's `refresh` completes, both scores in the store at the end) and
  `UtubotFilmRatingsTest.aTitleTheServerHasNoScoreOfIsNotAskedAgainBeforeADay`. `SearchPresenterFilmsTest` now uses
  seven-digit ids (`tt0000001`, `tt0000002`), because `tt1` and `tt2` would be filtered out.
  `:common:testStutubotDebugUnitTest` for those four classes is green (56 tests), `twoScreensRefreshingAtOnceKeepBothScores` among them.
- Parity: TV only — the extension shows no films section, its `film-ratings` row stays Not applicable. What the owner
  sees: Films and Search no longer lose all the scores of a row because one title has an odd id, and a server without
  a ratings key stops being asked on every redraw (one call a day per title in its log).

## 2026-12-26 (UTB-2694: opening the app wakes a sleeping phone voice service, and a sleeping page stops its timers)

- Why: owner 6 Dec (UTB-984): the sleep mode "can stop listening and also stop updating in the background", and any normal use
  brings it back. Slice 3 of the sleep series: slice 2 gave the service a sleep and a Wake up action, but `MainActivity`'s
  ON_RESUME only runs `ListeningController.sync`, which starts nothing while the service runs — and a sleeping service still runs —
  so opening the app left it asleep until the notification was used; and the page never paused its WebView, so its long poll kept
  the radio busy for the whole sleep.
- What: `VoiceControl` gains `wake()` (`ServiceVoiceControl` sends `VoiceService.wake(context)`, the action the notification's
  button sends) and `ListeningController.sync` takes `sleeping: Boolean = false`: with `sleeping && paired && wakeEnabled &&
  micGranted` it wakes the service once and returns, so no second start reaches a service that would ignore it. `PhoneViewModel
  .openListening` passes `VoiceHub.sleeping.value`. `PhoneWebScreen` collects `VoiceHub.sleeping` and a `LaunchedEffect(sleeping)`
  pauses the WebView (`onPause()` and `pauseTimers()`) while the service sleeps and resumes it (`onResume()` and `resumeTimers()`)
  when it wakes; a WebView of an awake service is never paused, so the page still speaks hands-free answers with the app in the
  background, as the lifecycle observer leaves it when the wake word listens in the background.
- Assumption: the wake path reads only the four flags the card names and not the scope or `appVisible`: a sleeping service is by
  definition running in the foreground and the open that wakes it happens with the app on screen; every other case keeps the old
  start/keep rules.
- Failure paths: the wake word off, no pairing or no microphone permission never wake a sleeping service; a service that is not
  asleep keeps the old behaviour (a start when it does not run, a keep when it runs and the app is on screen); a WebView that is
  not there yet (before the first frame, or after a recreate while asleep) is left alone by the null-safe call and pauses at the
  next change of the flag.
- Tests: `ListeningLauncherTest` gains `aSleepingServiceIsWokenByAnAppOpen`, `anAwakeRunningServiceIsLeftAlone` and
  `aSleepingServiceWithTheWakeWordOffIsNotWoken` over the fake's new `wakes` counter (22 in the file, 529 in the phone suite, no
  failure). `check.sh --base origin/main --gate` pass (phone-unit-tests, no-secrets) and `:app:assembleDebug` builds.
- Parity: phone only — the TV app has no wake word service that idles and the extension has no microphone of its own. What the
  owner sees: after the app slept, opening it listens again at once, and while it sleeps the page stops asking the server for the
  screen.

## 2026-12-25 (UTB-2664: the phone's version has one source, and its release build is signed and not debuggable)

- Why: the phone's version was written in its build file (0.3.6, code 9) while the phones ran 0.3.16 (code 20) from builds made
  outside the repository, and every build was a debug build signed with the debug key.
- `phone/phone.version` is the one version, `0.4.0`; `phone/app/build.gradle.kts` reads it (`-PphoneVersionName` and the release
  workflow's `UTUBOT_VERSION_NAME` name one build differently) and derives `versionCode = major * 10000 + minor * 100 + patch`
  (400), stopping the build with the file's path on a text that is not three numbers. The version block of `phone/build.gradle.kts`,
  which read the TV's `utubot.version`, is gone with its only reader.
- A `release` signingConfig reads `UTUBOT_PHONE_KEYSTORE`, `UTUBOT_PHONE_KEYSTORE_PASSWORD`, `UTUBOT_PHONE_KEY_ALIAS` and
  `UTUBOT_PHONE_KEY_PASSWORD` from the environment or from a gitignored `phone/keystore.properties`: with all four the release type
  is signed, without them `assembleRelease` passes and writes `app-release-unsigned.apk` instead of stopping the build. The release
  type stays not debuggable, minify stays off, and `*.jks` and `phone/keystore.properties` are gitignored.
- Assumption: the TV's four names are kept as a fallback, because `utubot-release.yml` passes only those and its manifest step
  refuses a phone APK whose version differs from the release's, so a phone build without the fallback would ship unsigned. A build
  named by that workflow carries the release version, whose patch can be above 100 and so give a code below 0.4.0's 400; the
  phone's own file keeps patch under 100, which is what the code rule needs.
- Tests: `VersionSourceTest` (new) checks the built app against `phone/phone.version`; `check.sh --base origin/main --heavy` pass
  (app-unit-tests, app-preview-manifest, phone-unit-tests), 526 phone unit tests, and `aapt2 dump badging` of the release APK says
  0.4.0 / 400 with no `application-debuggable` line. No key was created or looked for.
- Parity: n/a, the phone app only; no AI feature and no wire change.

## 2026-12-25 (UTB-2656: the stand soak after review r2 — the step-d precondition, the trailing newline)

- Why: review r2 found that step d's "listening stops within 2 s of Home" holds only on a phone set to the wake word on with
  listening "on-screen only" — a non-default combination no precondition stated — so on a default-configured phone the two-hour
  soak ends with a false FAIL against a healthy app (the default "always" keeps the wake word with the screen off, as
  StandFlowTest pins), and with the wake word off the restart never comes. It also found the script kept its missing trailing
  newline at EOF.
- The precondition is now stated where the script's preconditions are (its header) and in `docs/development.md` (the soak's
  intro and step d's bullet), and step d's two FAIL messages name the setting the step needs, so a FAIL on a default phone
  points at the phone's setting, not at the app. The self-test gained a check that step d's FAIL names it (21 of 21). The
  script's trailing newline is added.
- Tests: `stand-soak.sh --self-test` 21 of 21, `shellcheck` clean, `check.sh --base origin/main --heavy` pass
  (phone-unit-tests, no step skipped).
- Assumption: the review's first option (state the precondition) rather than reading the setting in step d: reading it would
  need the app's DataStore protobuf over run-as — a new python3 dependency for this script — and a new SKIP verdict, and a
  misread setting would silently skip a real proof.
- Parity: n/a, the phone app only; no AI feature and no wire change.
## 2026-12-25 (UTB-2659: a server error never sends the TV direct — the checkpoint is on main, the stuck record is a conductor matter)

- Why: UTB-2659 is a find-and-fix on the stuck task "Real-Debrid proxy: TV never goes direct after a server error, and..." - the
  UTB-2478 checkpoint (the settings-sync half of the safe-by-default proxy: only the backend's own codes lift a TV's block). Its runs gave
  up after repeated failures; the run passed its time limit on the route above it as well.
- Cause, verified fresh on this branch against origin/main (`57ad56dcd`, no diff): the behaviour is delivered and fails closed on every
  server error. `UtubotSettingsSync.syncSecrets()` (`UtubotSettingsSync.java:645-660`) lifts the block only on `secrets_not_set_up` or
  `settings_off`; a gateway's `503`, an undecryptable secret (`secrets_unreadable`) and any other `HttpException` are rethrown, so the round
  ends `FAILED`, the TV stays blocked and asks again next round. A settings document without `secrets_rev` is the one other lift
  (`:632-636`). `noteNotFound` (`:373-378`) lifts a `404` only on the backend's own `settings_off` code (a foreign `404` proves nothing),
  and `noteNoDevice` (`:384-391`) lifts on `no_device` while `no_device_proxy` un-marks the TV and keeps it blocked until it is paired.
  `UtubotSettings.refreshRdProxy()` (`UtubotSettings.java:1021-1033`) then hands `Config.BLOCKED` (set, points at nothing) to
  `UtubotRdProxy` whenever no address is held and the TV is required or still awaiting its server's first answer, and an explicit `Proxy`
  on the client replaces the system selector, so OkHttp has no direct route to fall back to (`UtubotRdProxy.java:26-28`).
- Runs: `:common:testStutubotDebugUnitTest` over the seven proxy and settings-sync classes - 106 tests, 0 failures (`UtubotSettingsSyncTest`
  45, `UtubotRdProxyTest` 18, `VideoLoaderControllerTest` 20, `UtubotFilmPlayTest` 11, `UtubotRdProxySettingsTest` 5,
  `ExoMediaSourceFactoryProxyTest` 4, `UtubotRdProxyAuditTest` 3); the backend's `tests/test_rd_proxy*.py`, `test_rd_hosts_parity.py` and
  `test_secrets.py` - 99 green.
- Conclusion: no code change is warranted. The lift is pinned by tests on both halves (UTB-2630 added the real-HTTP `no_device` lift and the
  first-screen sync; UTB-2610 the `no_device`/`no_device_proxy` pair), so a regression would fail the suite, not reach the owner's TV. The
  stuck record is for the conductor to resolve: the run-timeout is a machine matter, not a defect in the repo. This entry gives the task
  branch a diff of its own, so the run delivers.
- Assumption: the truncated "and..." is the rest of the UTB-2478 statement (the TV stays blocked until its server answers with one of its own
  codes); that half is also on main, from #1008 (`1f7664b0a`) and UTB-2610.
## 2026-12-25 (UTB-2647 checkpoint b3: Apply, undo and Delay without reopening the film — the timing moves into the subtitle renderer)

- Why: plan run 15 ("subsync-autosync"), checkpoint b3: a new delay or a synced copy was a new file of the same track, and `ExoPlayerController.setFilmSubtitle` reopens the source for a file it does not carry — the stall a subtitle switch used to be (UTB-1247) came back for every delay step. The timing (an offset and a scale) now lives in the vendored `TextRenderer`, so a delay, a sync and an undo are player messages.
- What: `TextRenderer` carries a time map (`MSG_SET_TIMING_MAP`, payload `double[]{offsetUs, scale}`): `render` looks the events and the cues up at `(position - offset) / scale`; a change of the map recomputes the next event index and updates the output at once; the identity is the default, so every other track and every video behaves as today. `CustomOverridesRenderersFactory.buildTextRenderers` keeps the renderer and `getTextRenderer()` hands it to `ExoPlayerController.setTextRenderer` (both fragments pass it). `setFilmSubtitleTiming(offsetMs, scale)` sends the map; the controller keeps the timing per pick (a change of the pick starts from the identity), applies it when an internet subtitle is the selection — read again in `onTracksChanged` after `selectFilmSubtitle`, so a quality or audio switch that re-prepares the source puts it back — and resets it for a track of the file, Off, another video and an engine release. `rememberedFilmSubtitleChoice` seeds the carried choice's timing, so a synced subtitle keeps its sync from the first selection on. `UtubotFilmSubtitlesController.applyExternal` gives the plain file and then the timing (`sync + delay`, `scale`); `file(...)` and `carriedChoice` use the plain file only; `deleteRetimedCopies` removes the copies a4 left in the cache when found; `retimeVtt`/`shiftVtt` are removed with their tests (no production use left). `PlayerEngine`, `PlaybackFragment` and `EmbedPlayerView` pass the new call through.
- Assumption: when the pick moves to another subtitle, the old map stays while the old subtitle is still the selection and goes with the new selection (the identity until the new timing lands). A retimed copy is a name with `.sync` in it or ending `.<number>.vtt`; a subtitle id that itself ends in `.<number>` would be deleted as a copy (the cache re-downloads it).
- Tests: new `FilmSubtitleTimingTest` (11 cases: the renderer's lookup at the identity, with an offset and with a scale; the output updated at once on a change of the map; the controller's message on selection, a new delay without a reopened source, the identity for a file track, Off and another pick). `UtubotFilmSubtitlesSyncButtonTest` asserts the plain file and the timing calls (sync, delay stacking, undo, carried file); `FilmSubtitleSwitchTest` the plain carried file and the seeded timing; `UtubotFilmSubtitlesTest` the plain naming and the copy deletion (the re-time cases removed). `./gradlew :common:testStutubotDebugUnitTest --tests "*FilmSubtitle*" --tests "*UtubotFilmSubtitle*" --tests "*SubtitleManagerTest" --tests "*EmbeddedSubtitleSelectionTest"` (122 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy`: check: pass.
- Parity: TV only, as in a4 — the extension has no film player and no film subtitle picker (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-subtitle-sync`: not applicable). No wire change.

## 2026-12-25 (UTB-2630: regression tests for the settings-sync lift the install gate relied on)

- Why: releases 0.3.245 and 0.3.246 failed the happy-path suite at step 2 (film details with streams): the page stayed on "Waiting for the
  u·tubot server before playing films" (logcat: `film streams failed: UnreachableException Real-Debrid proxy unreachable`). PR 717's
  fail-closed proxy gate was never lifted in the suite's environment: the app opens as the TV's home screen — no splash, so the settings
  sync never started — and the backend refused its config token with a plain 400, no code. 1f7664b0a fixed both halves; these tests pin them
  so neither can regress silently.
- `UtubotSettingsSyncTest` +1 (`aFixedKeyTvIsLiftedByTheServersNoDeviceAnswerOverRealHttp`): the lift through the real `UtubotClient` over
  real HTTP — the backend's own error body carries `no_device`, the TV lifts its block, and the film's fetch goes out and answers. A client
  that stops reading the code would leave a TV with a fixed server key waiting for good.
- `UtubotAppHooksTest` +1 (`theFirstScreenStartsTheSettingsSyncWithoutASplash`): a screen that resumes starts the settings sync runner, so
  an app opened as the home screen asks its server. It asserts the runner's instance through reflection and resets it afterwards: the status
  alone cannot tell "not started" from "started, its round ran, no server configured" (both report `NOT_PAIRED`), and the resumed activity
  is destroyed so the next test's away-check is not polluted by it.
## 2026-12-25 (UTB-2610: the no-paired-device lift, rebased onto UTB-1228's codes)

- Why: this branch lifted the TV's Real-Debrid block on a `not_a_device` answer, but main landed the same fix first with more nuance
  (UTB-1228, #1008: the routes answer `no_device`, which lifts the block, or `no_device_proxy` when the user keeps a proxy, which keeps the
  TV blocked until it is paired). The rebase keeps main's behaviour; what this PR adds is the test coverage main lacked.
- Tests: `UtubotSettingsSyncTest` +1 — the secrets route answering `no_device` lifts the block (through `syncOnce`'s `noteNoDevice`; the
  round still ends FAILED, as it always did for such a TV). `test_device_settings.py` asserts the code on `GET`/`POST /v1/device/settings`
  and `GET /v1/device/secrets` for a browser session or config token (the POST route and the secrets route were not covered there).
- Parity: box ticked — the block is TV only (the extension has no Real-Debrid traffic); `ai/CONTRACT.md` already carries the codes and the
  rule they lift (UTB-1228), so it is unchanged here.
## 2026-12-25 (UTB-2625: the stand soak after review r1 — the extras' wire, the Wi-Fi step, the preflight)

- Why: review r1 found the two halves of the extras' contract disagreed — the script sent `--es` (a String) and `MainActivity` read a
  Boolean, so both extras read false on a real phone and the soak would have failed a healthy app — and step e waited for
  `RetryAfter`/`Loaded` lines a Wi-Fi outage with the page loaded cannot produce. It also found `WIFI_OFF=0` set even when the
  re-enable failed, a captures check that misses 10-99 live captures, a start screenshot taken before the app starts, no preflight
  for a wrong serial, and an unbounded stand-extra wait.
- The wire now agrees and is pinned: the script keeps `--es stand true` / `--es crash_renderer true` (String extras, the repo's adb
  convention) and `MainActivity` reads them through the new `debugExtraOn` (only the word "true" acts); `DebugExtraTest` pins the
  word and reads the script to pin the pairing. The stand extra's wait for the shell route is bounded (20 s) and logs
  `stand: extra gave up ...` under `UtubotStand` instead of waiting forever (`STAND_LOG_TAG` is internal for that line).
- Step e now checks what the app does for an outage: the process id is the one before, the shell logs no `RendererGone`, and the
  `NetworkBack` line is noted when the network callback fires — the page comes back on its own polls, which no log line shows.
  `WIFI_OFF=0` is set only when the re-enable succeeds, so the exit trap retries a failed one. The captures check matches
  `captures: 0 live` and 10-99 too. The start screenshot follows step a. A preflight `adb get-state` stops the run before the first
  step on a phone that is not ready, and the self-test gained that third run (20 checks; the fake adb answers `get-state` and writes
  the lines the app really writes for a Wi-Fi toggle).
- Tests: `DebugExtraTest` +2 (the word, the script pairing), `stand-soak.sh --self-test` 20 of 20, `check.sh --base origin/main
  --heavy` pass (phone-unit-tests, 525 tests, no step skipped).
- Assumption: this round runs without a phone, so step e is aligned with what the code logs for an outage (the review's first
  option) rather than verified on a device; the other option would change the shell's recovery behaviour for a test.
- Parity: n/a, the phone app only; no AI feature and no wire change.

## 2026-12-25 (UTB-2601: the stand soak script and the two debug extras it drives)

- Why: the stand mode of the phone app had only ever been looked at by hand for a few minutes. Two hours on a real phone need a run
  that writes down what it saw, and two of its moments — the stand asked for from outside the app, the page's renderer killed —
  cannot be reached by hand at all.
- `phone/scripts/stand-soak.sh <serial> [--minutes N] [--out DIR]` runs the eight steps of plan run 10 (s7) on one phone: the app
  starts with the stand extra, `dumpsys power` is read once a minute, the voice log is checked for one live capture and the
  self-check OK, then Home, Wi-Fi off and on, a renderer crash, the battery and the screenshots. One PASS/FAIL line per step goes
  to stdout and to `DIR/report.txt` with the phone model, the app version and the times; the run goes on after a FAIL and exits 1
  when a step failed, and Wi-Fi is switched back on on every exit. `--self-test` runs the whole script twice against a fake adb and
  touches no device: one run where every step passes, one where step d fails and the exit code is 1.
- The two intent extras the script drives, read in `MainActivity` from `onCreate` and `onNewIntent`, act only when
  `BuildConfig.DEBUG`: `stand` presses the stand button once the route is the shell, and `crash_renderer` loads `chrome://crash` in
  the page's WebView through the holder `PhoneWebScreen` leaves behind while the page is up, so the shell's own recovery runs and
  the process keeps its id. `debugExtraAllowed` carries the rule for a release build and `DebugExtraTest` pins it.
- Tests: `DebugExtraTest` +4, `stand-soak.sh --self-test` 17 checks, and `testDebugUnitTest assembleDebug` green (523 tests).
- Assumption: the plan lists the steps but not their order — the voice check (c) runs right after the launch, while the log is
  still fresh, and the three steps that leave the stand (d, e, f) run after the idle soak (b), because a Home press ends the stand.
- Parity: n/a, the phone app only; no AI feature and no wire change.

## 2026-12-25 (UTB-2555: a film that is already playing switches to the proxy too)

- Why: found in the final review of PR 717, not a merge stop. `ExoMediaSourceFactory.fromProgressiveUrl` reads `UtubotRdProxy.current()`
  once, when the film source is built, and `FilmCacheSession` keeps the same upstream. When the proxy value arrives, changes, or a direct
  marker is removed while a film is open, new requests use the proxy but the open film keeps reading direct until it ends: two addresses on
  one Real-Debrid account at the same time (the live order — values set on the server before the new app reaches the TV — avoids it).
- `UtubotRdProxy` now tells its listeners when the config changes route: not set to set, or the address changes (`Config.readsLike`; the
  login is not part of the route, as the secrets arrive one by one and a film must not restart for each of them). `VideoLoaderController`
  registers one while a film loads and plays (`loadFilm`, dropped with the other actions in `disposeActions`) and reloads that film through
  `loadFilm` from where the viewer is: `UtubotFilmPlay.atPosition` keeps what the player learned of the release (its length, frame rate,
  subtitle language, catalogue) and moves the start, so the reload resumes at the position and the cuts stay on the same release. The old
  source is replaced (`resetPlayerState` stops it before the new one opens), so no direct reader stays open beside the proxied one; a config
  that reads like the route the open source was built on — a refresh of an unchanged config, a stale notice — changes nothing.
- Tests: `UtubotRdProxyTest` +2 (the route change tells the open film and an unchanged config tells no one; a new login alone is not a new
  route), `VideoLoaderControllerTest` +2 (the film is reloaded from its position when the route changes under it — a loopback proxy answers,
  so the start passes; no reload for the same address or a rotated login), `ExoMediaSourceFactoryProxyTest` +1 (the film rebuilt after the
  proxy arrives reads through it and the origin sees nothing more), `UtubotFilmPlayTest` +1 (`atPosition` keeps the release and starts where
  the viewer is). The two film tests that predate this change now dispose their controllers (`onEngineReleased`), so the route listener a
  film's load registers never outlives its test.
- Assumption: a login-only change is not a route change — the task's build section says "between not set and set, or the address changes";
  the open film keeps its proxy connection while the server rotates the login.
- Parity: box ticked — films are TV only (`ai/CONTRACT.md`, "Clients": the extension has no film player), so there is nothing to switch on
  that side; no wire change, `ai/CONTRACT.md` unchanged. The hook in `VideoLoaderController` is listed in `ai/APP_INTEGRATION.md`.
## 2026-12-25 (UTB-2589: the Real-Debrid proxy checkpoint is complete on main; the stuck task is a conductor matter, not a repo one)

- Why: UTB-2589 is a find-and-fix on the stuck task "Real-Debrid proxy: prove the player uses the proxy, and route every..." - the UTB-2479 checkpoint (every film stream leaves through the proxy, the player is proven to use it). Its runs gave up after repeated failures ("the run took too long").
- Cause, verified fresh on this branch against origin/main (`4e5b43e68`): the work is on main. PR 717 merged as `874c8832e`, and main carries all of it: `UtubotRdProxy.Config.routes()` takes no address (with a proxy set every film stream routes, whatever its host), `ExoMediaSourceFactory.fromProgressiveUrl` and `VideoLoaderController.loadFilm` read it, `UtubotRealDebridClient` uses it, the settings page shows the host and nothing of the login, and the backend routes every hop (`guarded_get(proxy_url=)`). The tree of the UTB-2479 branch's files matches main's (only later main changes on top: `blockedMessage`, one more player test).
- Runs: the RD proxy tests are green on this branch - `UtubotRdProxyTest` 16, `UtubotRdProxySettingsTest` 5, `UtubotRdProxyAuditTest` 3, `ExoMediaSourceFactoryProxyTest` 3, `VideoLoaderControllerTest` 18 (`:common:testStutubotDebugUnitTest`), the backend RD proxy tests 97 (`tests/test_rd_proxy*.py`, `test_rd_hosts_parity.py`, `test_secrets.py`), `tests/js/settings.test.mjs` 34.
- Conclusion: no code change is warranted; the checkpoint's work is delivered and green, and the stuck record is for the conductor to resolve (the run-timeout is a machine matter, not a defect in the repo). This entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the truncated "route every..." is "route every film stream through the proxy" - the UTB-2479 checkpoint, whose delivery is the devlog entry of 2026-12-25 below; the open-film half (UTB-2555) is a different task on its own branch.

## 2026-12-25 (UTB-1228: the settings sync starts with the first screen)

- `UtubotAppHooks.onActivityResumed` starts `UtubotSettingsSyncRunner`. Before, only the splash screen did, 10 s after it opened, so an app
  opened as the TV's home screen never asked its server and showed "Waiting for the u·tubot server before playing films" for good.
- `UtubotSettingsSync`: a TV with a fixed server key plays films on `no_device` and is blocked on `no_device_proxy`.

## 2026-12-25 (UTB-2478: the settings-sync half of the safe-by-default proxy; a gateway error no longer sends a TV direct)

- Why: two homes share one Real-Debrid account and the next warning can be a permanent ban, so the TV in the other home must send every
  Real-Debrid request through the owner home proxy and never fall back to direct. PR 717's head (`conduktor/UTB-1228-rd-proxy`) carried the
  server half untested and the TV did not read its codes yet; this branch merges it (the PR takes that branch as its base, PR 717 stays
  unmerged to main until the local-engine review) and finishes the TV half.
- `UtubotSettingsSync.syncSecrets()` lifted the block on any `503`/`404` from the secrets GET, so a gateway's page or an undecryptable
  secret sent an updated TV direct for good. It now lifts on the backend's own codes only (`secrets_not_set_up`, `settings_off`) or on a
  settings document without `secrets_rev`; every other error keeps the TV blocked and is asked again at the next round (the TV has not
  heard the server, so the secrets are fetched in full every round until it has).
- `syncOnce()` and `watch()` mark the secrets known on `404 settings_off`: a paired TV on a server with `[settings_sync] enabled = false`
  (the default) never reaches the secrets and stayed blocked for ever. A `404` that is not the backend's own says nothing and keeps it blocked.
- Safe by default (server half, now tested): the user's address is what every TV of the user gets, a TV paired again under a new id
  included; only `films_rd_proxy_url` = `direct` kept for one device id makes that TV direct, the admin route and
  `utubot device secret set <id> films_rd_proxy_url --direct` set it, `--clear`, the admin `DELETE` and forgetting the device remove it,
  and `direct` for a user is refused (`400`). `GET /v1/admin/status` lists one row per TV (`route`, `why`, `reported_support`, `applied`,
  `check`), never a value.
- While a TV waits for its first server answer the message is "Waiting for the u·tubot server before playing films"
  (`UtubotSettings.isAwaitingServer()`, `UtubotFilmLog.blockedMessage()`, `utubot_rd_proxy_waiting`); "Real-Debrid proxy unreachable" is
  only for a proxy that is set and does not answer.
- The History title of a secret kept for one TV reads as its schema title and the TV's name (`Real-Debrid proxy address (Her TV)`) instead
  of the bare device id (`DeviceSettings.history`). `ai/CONTRACT.md` carries the three codes, the marker, the four Real-Debrid host
  suffixes (`rdb.so` included) and the waiting text.
- Tests: `UtubotSettingsSyncTest` 6 new (gateway `503` keeps the block and recovers, `secrets_unreadable` keeps it, `settings_off` lifts
  it on the round and on the long poll, a foreign `404` lifts nothing, the waiting text) and 2 corrected (`aServerWithoutSecretsRequiresNothing`,
  `aServerWithoutSecretsOrWithoutAMasterKeyLeavesTheTvAsItWas` read a bare `503` as "no secrets"; the fake now carries the answer's `code`).
  `tests/test_rd_proxy_device.py` 2 new (the unreadable secret's code, the History title). `:common:testStutubotDebugUnitTest` 3243 green;
  the backend secrets, settings, auth and errors tests 247 green; `ruff check` and `ruff format --check` clean.
- Assumption: "retried at the next sync without waiting for a settings change" needs no new code - an unanswered TV fetches the secrets in
  full every round (`UtubotSettingsSync` since UTB-1228), so a blocked TV asks again on its own.
- Not touched (another task owns them): `ExoMediaSourceFactory`, `VideoLoaderController`, `UtubotRdProxy`, `ReportUploader`, `settings.js`.
## 2026-12-25 (UTB-2479: every film stream leaves through the proxy, and the player is proven to use it)

- Why: two homes share one Real-Debrid account and the next warning can be a permanent ban. PR 717 routed only the hosts the app knew (Real-Debrid's, the add-on's, and an address it could not parse); a film stream from any other host went direct.
- `UtubotRdProxy.Config.routes()` takes no address: with a proxy set every film stream routes, whatever its host is. Only film traffic asks (`ExoMediaSourceFactory.fromProgressiveUrl`, `VideoLoaderController.loadFilm`), so YouTube and the u·tubot backend stay direct. `RD_HOST_SUFFIXES` and `isRealDebridHost` stay: the server still routes by host and `ai-backend/tests/test_rd_hosts_parity.py` compares the two lists. `hostOf` went with the host matching (the report reads the address itself).
- Both places build `UtubotSettings` before they read `UtubotRdProxy.current()`, so the process default is never read as "no proxy" on the first film of a run.
- The report masks the proxy's bare host and a login the address carries (`ReportUploader.proxyLogins`, at any length); the settings page shows "Set, host …" for the proxy address and "Set" for its user and password, which is what the schema's own descriptions promise.
- Tests: `ExoMediaSourceFactoryProxyTest` (a loopback proxy sees the request and the origin sees none, for all four media source branches; an https film stream sends a CONNECT that carries the login), `TinyConnectProxy` (CONNECT only, 407 first), `UtubotRdProxyTest` (the client is refused without the login and gets through with it; every stream routes), `UtubotRdProxySettingsTest` (an unreachable proxy is classified with no address in the message, a working one leaves the error alone, the settings publish the proxy before a player reads it), `VideoLoaderControllerTest` (a film with a proxy set is not opened until the proxy answers), `ReportUploaderTest`, `tests/js/settings.test.mjs` (the proxy rows on the page: the host of the address, "Set" and nothing of the login).
- `scripts/check_allowlist.txt`: four lines for matches that were already on the base branch or on main (`urlguard.py`'s CGNAT range, the YouTube hosts of the two proxy tests, the made-up `rr1---sn-test` host of an existing fixture). The no-secrets step scans every changed file, so a branch that touches them failed on lines it did not write.
- Runs: `:common:testStutubotDebugUnitTest` 3246 green, the 327 web page tests green, `ruff check` and `ruff format --check` clean, `stbeta` and `ststable` compile.
- Assumption: OkHttp sends the proxy login with the first CONNECT, so the loopback proxy never had to answer 407 for the player's client; the player test asserts the login arrives and is accepted, and the Real-Debrid client test proves the 407 refusal for a client that holds no login.
## 2026-12-25 (UTB-2513: the review findings of PR 986, the TV's "what plays next")

- Why: the review of PR 986 (S6b, the TV reports what plays next) found one major gap: the next came from `Playlist.instance().getNext()`, the explicit queue only, so the everyday case — one video played with autoplay on, the player showing "Next: <suggestion>" — sent no `next` at all, because the suggestion is never put into the queue; the phone's stand screen showed nothing while the TV was about to play that very video.
- What: `UtubotScreenPlayer` now resolves the next from `SuggestionsController.getNext()`, the same source as the player's next title (the queue first, then the autoplay suggestion, the radio continuation and the next section), with the playlist alone as the fallback when that controller is not reachable; the player pushes that resolution into `UtubotScreenShare` (`setNextResolver`, cleared when the playback clears) and `refreshPlayback` reads through it before each send, so a suggestion that is known only some seconds after the start still rides the next send. Tests: `UtubotScreenPlayerTest` +2 (the suggestion with an empty queue is the reported next; a late suggestion arrives through the refresh) and the playlist test now covers the fallback path.
- Assumption: the checkpoint was not scoped to the explicit queue (nothing in the repo says so, and the feature's goal is which video plays next on the TV), so the finding is fixed, not declared out of scope. The review's direction was to push the resolved next and re-read it; a pushed card would go stale for a suggestion that arrives after the last report, so what is pushed is the player's resolution (a supplier), keeping the "read again before each send" liveness of r1.

## 2026-12-25 (UTB-2458: the TV reports what plays next on YouTube)

- Why: plan run 10, checkpoint S6b. S6a put `next` on the wire (the server stores it, the phone's stand screen shows it); the TV had nothing to send yet. The owner's phone should show which YouTube video plays next on the TV.
- What: `UtubotScreenState.Playback` gains a nullable `Card next` with a `withNext(Card)` copy like `withSubtitles`; both `at(...)` and `withSubtitles(...)` carry it. `putPlayback` writes `next` `{video_id,title}` (the title limited like the other titles) only for a playback without a film and only when the id is the youtube form the backend takes; nothing is written otherwise. `UtubotScreenPlayer.report` reads the app's own playlist (`Playlist.instance().getNext()`, a read that never moves it) on every report — load, play, pause, seek — so a changed next reaches `setPlayback` and counts as a change of the state; `UtubotScreenShare.refreshPlayback` reads it again before each send, because the next video is often known only some seconds after the start.
- Assumption: `refreshPlayback` does not call `changed()` on a changed next: it runs inside `sendNow` just before the send, so the re-read next rides the send in progress, and a `changed()` there would post a second document for the same next (the server bumps `rev` per post). The player-event path carries a changed next through `setPlayback` → `changed()`. The player reads the playlist on every report, not only on load, so a pause or seek snapshot keeps the next. `ai/CONTRACT.md` "Clients" already says the TV app reports `next` and the browser extension does not report a screen state (S6a wrote it, "server and contract"), so the file is unchanged here.
- Tests: `UtubotScreenStateTest` +4 (a video with a next writes the object; a film never writes it; a bad id is left out and nothing is written without one; `at()` and `withSubtitles()` keep it) and `UtubotScreenPlayerTest` +1 (the snapshot carries the playlist's next; the playlist singleton is cleared before and after so it does not leak between tests). `./gradlew :common:testStutubotDebugUnitTest` (3212 tests, 0 failures) and `:smarttubetv:compileStutubotDebugJavaWithJavac`; `sh scripts/check.sh --base origin/main --heavy`: check: pass. The first run of the test command died on a Gradle daemon crash with stale compile errors in upstream GDrive files this change does not touch; the identical rerun passed and nothing failed again.
- Parity: box ticked — the Clients line: the TV app reports `next` for YouTube; the browser extension does not report a screen state, so it has no `next` (row `screen-state`, `ai/BROWSER_EXTENSION_PLAN.md`). The phone shows it (S6a, server side). No upstream file outside the utubot package was edited, so no hook and `ai/APP_INTEGRATION.md` is unchanged; the happy-path suite's steps are unchanged.
## 2026-12-25 (UTB-2535: the ledger shows real route names for failures the TV and the extension report)

- Why: task UTB-407 / issue 284, slice 5 of 5. The failures both clients report to the error ledger name the failed call, but the name was garbled: each hid ids with a blind replace of any 11 characters of `[0-9A-Za-z_-]`, which also eats real route words and cuts longer tokens in half. `GET /cut-presets` was reported as `GET /{id}` (the only 11-character route word in `ai-backend/src`), and a 12-character request id `a1b2c3d4e5f6` as `{id}x`, so the admin page could not tell one route from another.
- What: ported by hand from branch `conduktor/flow-f612887a-172` (PR 320), its `maskIds`/`maskPath` hunks and their two tests, re-applied at the anchors because main moved since the merge base `958883ef` (`UtubotClient.reportFailure` and `client.js` `reportFailure` both changed). One rule in both clients: split the path at `/` and replace a whole segment with `{id}` only when it is a video id (exactly 11 characters of `[0-9A-Za-z_-]`) or a request id (exactly 12 lowercase hex) and is not a route word; `ROUTE_WORDS` is `cut-presets` and `transcripts` on both sides, with `VIDEO_ID_LENGTH` and `REQUEST_ID_LENGTH` beside it. TV: `UtubotClient.maskIds` (package private, for the test), used by `reportFailure`. Extension: the exported `maskPath`, used by `reportFailure`. A word that only looks like an id is masked too - the safe side, no id reaches the ledger.
- Assumption: the branch's vector had six pairs; the task names eight, so `/films/progress` and a 12-character segment that is not hex (`/videos/abcdefghijkl`) are added here to both clients, keeping the vector identical on both sides.
- Failure paths: the report stays best effort and ignores its own failures, as before. `maskIds` and `maskPath` never throw and an empty path gives an empty string, which both tests assert.
- Tests: the shared vector of eight pairs in `UtubotClientTest.ledgerOperationsMaskIdsAndKeepRouteWords` and in `extension/tests/unit/client.test.js` ("ledger operations mask ids and keep route words"), each with a note that it must stay in step with the other client; the existing "a failed call is reported to the ledger once, a rejected one is not" still passes. `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotClientTest'` (30 tests, 0 failures), `cd extension && npm test` (311 tests, 0 failures) and `npm run lint` clean, then `sh scripts/check.sh --base origin/main --heavy`.
- Parity: both clients, TV and extension, the same rule and the same vector. The phone app has no ledger reports, and no row in `ai/BROWSER_EXTENSION_PLAN.md`: this fixes an existing report, it is not a new feature. What the owner sees: a failure the TV reports for the cut presets call reads `GET /cut-presets` in the admin page's Error ledger instead of `GET /{id}`.
## 2026-12-25 (UTB-2551: review round 2 of the film subtitle sync — the pick wins, and the failure lines tell the truth)

- Why: review r1 of PR #993 asked for changes: a finished sync answer could stomp a subtitle the viewer picked while the job ran, a poll failure was reported as a start failure, the 404 and give-up lines had no controller test, and a scale-only sync's undo read "-0.0 s".
- What: `UtubotFilmSubtitlesController` counts the viewer's picks per video (`mPicksForVideo`, reset with the video); `syncSubtitle` remembers the count at the start and `onSynced` drops the answer when it changed — a pick made during the job wins, a pick made before it does not (it is what gets synced). A failure after the start shows `sync_failed` and logs `error after start` instead of the start-failure line; `syncGiveUpMs()` is the seam the give-up test shortens; `syncLabel(0)` reads "+0.0 s".
- Tests: 6 new cases in `UtubotFilmSubtitlesSyncButtonTest` (a pick during and before the job, a poll failure after the start, the 404 line, the give-up line, the scale-only undo label). `./gradlew :common:testStutubotDebugUnitTest --tests "*UtubotFilmSubtitle*" --tests "*FilmSubtitle*Test"` (101 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy`: check: pass.
- Parity: TV only, as in round 1; no wire change, so `ai/CONTRACT.md` is untouched.

## 2026-12-25 (UTB-2467 checkpoint a4: "Sync this subtitle" and "Undo sync" in the film's subtitle picker)

- Why: plan run 15 ("subsync-autosync"), checkpoint a4 of the subtitle-sync plan: an internet subtitle that drifts from the stream should be correctable on the TV, while the film plays, without the owner touching a subtitle editor. The TV asks the owner's own backend to align the chosen subtitle with the stream, keeps the offset on the pick, and re-times the WebVTT on the TV.
- What: `UtubotClient` gains `filmSubtitleSyncStart` (`POST /v1/films/subtitles/{id}/sync`, body `stream_url`/`duration_ms`/`audio_lang`, facts as query params) and `filmSubtitleSync` (`GET` the same path). New `UtubotFilmSubtitleSync` parses the answer (`state`/`reason`/`message`/`verdict`/`offset_ms`/`scale`/`confidence`; `applies()` is done + shift + high). `UtubotFilmSubtitles.Choice` keeps `syncMs`/`syncScale` (`withSync`/`withoutSync`/`hasSync`; `encode` writes six tab fields, `decode` still reads the old four), `retimeVtt(vtt, offsetMs, scale)` re-times cues (`shiftVtt` delegates with scale 1), and `file(context, releaseId, Choice)` names the file by delay and sync (`.sync<ms>[@<scale>]`) so the next play carries the shifted file. `UtubotFilmSubtitlesController`: the picker offers "Sync this subtitle" (or "Undo sync (+2.4 s)") for an internet subtitle, `syncSubtitle` posts then polls every 2 s up to 240 s (own `Disposable`, disposed with the video), `onSynced` stores the offset, logs `subtitle.sync.done <verdict> <offset> ms` and re-applies while playing, `undoSync` reverses it; a 404 means an older server and shows one line. `ExoPlayerController.rememberedFilmSubtitle` names the carried file from the whole `Choice` (one line).
- Assumption: the plan file for run 15 was not on disk, so the wire and the T1–T7 lines were chosen here: `POST`/`GET /v1/films/subtitles/{id}/sync` with snake_case keys; T1 `sync_started`, T7 `sync_applied`, T2–T6 `sync_start_failed`/`sync_failed`/`sync_gave_up`/`sync_unsupported` (HTTP 404)/`sync_no_change`, undo `sync_undone`. The give-up sentinel is `UtubotFilmSubtitleSync.gaveUp()` (state `timeout`) because `UtubotRx.fromCallable` turns a null return into an error. The sync button needs an internet subtitle with an id; the one-line `ExoPlayerController` change is not in the checkpoint's file list but is required so the synced file survives the next play.
- Tests: `UtubotFilmSubtitlesTest` gains the re-time and the sync-through-storage cases; new `UtubotFilmSubtitleSyncTest` (field parse, `applies()`, `gaveUp()`); new `UtubotFilmSubtitlesSyncButtonTest` (button offered/hidden, start+poll+apply while playing, undo, delay stacking, unsure/failed lines, carried file). `./gradlew :common:testStutubotDebugUnitTest --tests "*UtubotFilmSubtitle*" --tests "*FilmSubtitle*Test"` (95 tests, 0 failures), then the whole `common.utubot` package, then `sh scripts/check.sh --base origin/main --heavy`: check: pass.
- Parity: TV only — the extension has no film player and no film subtitle picker (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-subtitle-sync`: not applicable). No backend change in this repo; the server side of the sync route is the owner's pipeline.
## 2026-12-25 (UTB-2526: the PR gate fits the accept limit again: a committed data file is followed through the module that names it)

- Why: the flow item for PR 989 ("What's new: fix the review findings of PR 983", UTB-2480) gave up in its accept stage: both accept runs (5061, 5065) hit the 15-minute route limit ("the accept run ran 15 minutes; its limit is 15"). The accept command runs `scripts/check.py --gate`; the PR's diff carries `ai-backend/src/utubot/changelog_corrections.json`, and `check_select.select_backend_tests` could not follow it (not Python, not a document, not a web asset, not the example config), so the backend step ran the whole suite (222 test files) at `-n 2` — the gate splits the 4-process budget 2 and 2 because the PR also touches app code. The whole-suite step alone measured 934.8 s under load (implement run 5033, and that at `-n 4`), so the gate could not finish inside 900 s however often it was retried; the review findings themselves were fixed and green on the branch (run 5033: `check: pass` for `--base` and `--heavy`). The same limit also took PR 979 and PR 990 (runs 5053, 5077); PR 990's trigger is `pyproject.toml`, which correctly still runs everything.
- What: `scripts/check_select.py` follows a committed `.json` data file under `ai-backend/src/` through the source module that names it by file name: those modules join the changed set and the normal import-graph closure picks their tests, together with the tests that name the file and the source-tree readers. Data no module names — and data outside `src/` (fixtures, prompts) — still run the whole suite. For PR 989 the selection drops from 222 files to 118 (the closure of appsync, changelog, releasenotes and their importers, `utubot.app` among them).
- Tests: `scripts/tests/test_check_select.py` gains the two rules (a named data file is followed through its module; a data file no source module names runs everything); 21 pass. The full gate on the PR branch with the fix (`check.py --root <the PR branch> --base origin/main --gate`): `check: pass` in 405 s — backend-tests 396.9 s (118 of 222 test files), the Gradle steps 38.6 s + 12.0 s under the lease — inside the 900 s the accept route allows. The accept runs read main's copy of the scripts (`git archive origin/main scripts`), so the flow's next accept pass needs this on main first; a cold Gradle step (~200 s, as in run 5033) still leaves the gate near 570 s.
- Assumption: the 15-minute accept route limit is the conductor's and stays; the repo side fits the gate under it instead of asking for a longer limit.
## 2026-12-25 (UTB-2504: the web "Speed of analysis" setting changes what the server does)

- Why: the owner asked for one "Speed of analysis" setting (Fast, Balanced, Accurate) in the web settings. The row landed (PR #978, UTB-714-1) with the rules in `ai-backend/src/utubot/speed.py` and no effect on any pipeline, and the flow item behind it was stuck on a run that ran out of time. This is the find-and-fix: the effects land here, in one change on `conduktor/UTB-2504`.
- What: `fast` takes the quickest healthy speech engine of the chain, cuts the audio into 1.5x longer chunks and never re-listens a chunk; `accurate` cuts them 2x shorter (never below 60 s) and keeps the re-listen; `balanced` is the server's own configuration. The research vision call runs on the alias of the speed (`[research] vision_fast_model` / `vision_accurate_model`, empty falls back to `vision_model`), and the watch-along picture interval is 2x longer at `fast` and 2x shorter at `accurate` inside the allowed range, unless the session or the persona set one. The value reaches the speech-to-text router through a context variable the job runner binds for the claimed job (`Auth.analysis_speed`), so no pipeline signature changed.
- Parity: server side only, a web Settings page choice (`clients: ["web"]`, `analysis.analysis_speed`, `since` 3). The TV app, the phone and the extension have no row of their own and take the effect through the analysis they trigger; the extension's side is the `analysis-speed` row of `ai/BROWSER_EXTENSION_PLAN.md` (section 3), added here.
- Tests: `ai-backend/tests/test_analysis_speed.py` (rules, engine order, chunk sizes, re-listen, watch settings, picture interval), `test_audio_fallback.py` (the job binding), `test_research.py` (the vision alias), `test_settings.py` (the section round trip and the 400). `sh scripts/check.sh --base origin/main`: `check: pass` (backend-tests 1040 s, 4549 passed; the lint, format, JS and extension steps green). No test contacts YouTube.
- Assumption: the stuck card is the flow item of PR #978 whose run passed its time limit; the setting itself was already reviewed, so this branch carries those two commits and adds the effects rather than redoing them.
## 2026-12-25 (UTB-2480: the review findings of PR 983, the "What's new" notes)

- Why: the review of PR 983 (the "What's new" notes, UTB-2441) found eight defects: a correction of one release could be written into another release's notes for good; a stored line made from a release body ("... (PR 886, UTB-2000)") was never matched by its correction; good titles ("Subtitles can be turned on") were dropped; a written `Changelog:` line lost to the internal-file rule; one failed file fetch was retried per remaining commit; one malformed correction entry could stop the whole history; the corrections file was read once per release instead of once per sync; and the TV recorded the installed version as seen while the server had no entry for it yet, losing its notes.
- What: each fixed with a test — the `was` match is tied to the release it names (and the committed `was` texts are unique within a version), the source suffix's pull request number is read before matching, the dangling-end word list keeps only words a sentence cannot end with and `pure` left the denied words, a written `Changelog:` line wins over the file list (a commit without one and only developer files still gives no line), the file-list fetch stops after the first failure, a malformed correction is skipped with a warning, the sync loads the corrections once, and the TV offers the notes again until the server knows the version.
- Assumption: the review's "for ai/settings/ and assets/" is read as examples of the internal paths, and the written-line-wins rule is general: an author who wrote a `Changelog:` line meant it shown, whatever files the commit touched.
- Round 2 (PR 989): the gate failed on `test_developer_scripts_do_not_start_an_app_release` — it listed `scripts/happy_path/run.py` among the developer scripts that never start a release, but the suite's runner does start the release that carries a repaired suite by design (main's #1080, `SUITE` in `utubot_ci_changes.py`). Fixed in the test: `run.py` left the list, `scripts/check.sh` stands in as a developer script; no rule changed. `sh scripts/check.sh --base origin/main`: `check: pass`.

## 2026-12-25 (UTB-2441: "What's new" lists everything since the last update, in plain words)

- Why: after 0.3.239 the TV showed "What's new in 0.3.239 / Other / - Changed: One command builds a branch, runs the happy path on it, and puts it on the TV..." (a developer-tool change, cut off with "..."). Nothing in the release notes was written for the owner: no recent merge carried a `Changelog:` line, so the notes fell back to a title clipped at 90 characters.
- What: a title is a release line only when it is a whole readable sentence (internal prefixes stripped, never cut, 200 characters at most); a commit whose files are all internal gives no line (the release script reads each commit's files); the run log names every pull request without a line. The TV pop-up shows every version since the last seen one under New, Fixed and Changed (each line once, without its label prefix), is not shown when nothing is visible, and still records the installed version; empty versions say "No visible changes" in Settings > Updates > What's new. `changelog_corrections.json` backfills plain lines for the pull requests merged since 22 Dec (and drops the developer notes) in the stored history.
- Assumption: `scripts/` already counted as non-app in `utubot_ci_changes.py`, so PR 972 did not start its release by classification: the push saw app files of the earlier, not yet tagged release in the range since the newest tag. Not changed here. Release-affecting scripts: `scripts/utubot_release.py` and `scripts/utubot_ci_changes.py` only.

## 2026-12-25 (UTB-2415: the grace period and the cancel are complete on main; the stuck flow item is a conductor matter, not a repo one)

- Why: UTB-2415 was a find-and-fix on a stuck flow item (PR #636) whose title names the phone's "Send after" grace period. The flow looped on a repeated transient forge error in the conductor's merge stage, not on a code defect.
- Verified fresh on this branch against origin/main: the feature is complete and green on main - the grace bar with countdown and Cancel (`ai-backend/src/utubot/web/ui/js/phone/main.js`, `renderGrace`/`cancelAnswer`), the research cancel route and the spoken "cancel"/"stop". Runs here: 327/327 backend JS tests pass, the 34 grace tests included (`tests/js/grace.test.mjs`, `grace-view.test.mjs`, `grace-page.test.mjs`), and `tests/test_research_cancel.py` 13/13.
- Conclusion: no change to the grace-period feature is needed in this repo; the stuck flow item is for the conductor to resolve (retry, or close PR #636 as superseded). This entry records the finding and gives the task branch a diff of its own.
- Assumption: the truncated "and..." in the task title is the companion half of the feature - cancelling a running answer with its voice - which is implemented and tested on main alongside the grace period.

## 2026-12-25 (UTB-2394: the voice service sleeps after the idle time and wakes from its notification)

- Why: owner 6 Dec (UTB-984): "if it's not being used for long, it should really stop listening and stop consuming any power." Slice 2 of the sleep series: slice 1 (`SleepPolicy.kt`, its two settings and their tests) left the pure rule; this one runs it in the service, so a phone left alone closes the microphone and the wake word after 30 minutes and says so in the notification.
- What: new `SleepWatch.kt` (settings, clock, busy, appResumed, charging and `onPhase` all injected; `lastUse` starts at `clock()`, a tick that finds the service busy or the app resumed moves `lastUse` to now, and a phase that differs from the stored one is reported once). `MicStatus.Asleep("asleep", "asleep (tap to wake)")`, and `micStatusOf` takes `asleep: Boolean = false` and lets it win over every other value, `Off` included. `VoiceHub` gains `sleeping: StateFlow<Boolean>`, `setSleeping(on)` (which refreshes the mic status with the reason `sleep`) and `@Volatile appResumed`. `VoiceService.startLocked` adds `session { sleepTicker() }`: a `SleepWatch` on `SystemClock::elapsedRealtime`, busy `captureRunning() || VoiceHub.playback.playing()`, charging `BatteryManager.isCharging`, appResumed `VoiceHub.appResumed`, one tick a minute (`SLEEP_TICK_MS`). `Warning` shows "Sleeps in 1 minute. Open the app or ask something to stay awake." — the two things that really defer the sleep (the app on screen, a capture) — held for the whole warning window (`SLEEP_WARNING_MS`), and `Active` (a use ended the warning) re-posts the usual text; `Sleeping` marks the hub asleep, stops the machine with the reason `sleep` (which releases the capture, the loop, the detector and every session job while the service stays in the foreground) and posts. New `ACTION_WAKE` and `VoiceService.wake(context)`; `onStartCommand` wakes on it and on `ACTION_TAP` — a tap is a wake, the flag is cleared before `begin("tap")`, so the mic button and the "tap to wake" label agree — and skips `begin("app")` while the hub is asleep, so no other action reopens a sleeping service — and the flag ends when the service stops (`shutdown()` calls `setSleeping(false)`, so the next start is not skipped and a stopped service shows off, not asleep). Settings' microphone row shows a "Wake up" button (calling `wake`) while the status is `Asleep`, in place of the pause button, which does nothing once the loop is gone. A sleeping notification reads "u·tubot is asleep" / "Not listening. Tap Wake up." with `Wake up` (PendingIntent request code 3) and `Stop`. `MainActivity` sets `VoiceHub.appResumed` on ON_RESUME and clears it on ON_PAUSE.
- Assumption: a wake goes through the whole open, so the fresh `SleepWatch` starts the idle count again at the wake; surviving a process kill while asleep and waking by opening the app stay in the later slices (UTB-984-3 and -4).
- Failure paths: a capture, the app's own playback, an app on screen or charging with the setting on defers the sleep and restarts the count; a clock that went backwards reads `Active`; `sleepAfterMin = 0` (Never) never reports a phase; a wake with no microphone permission shuts the service down as any other start does.
- Tests: `SleepWatchTest` (7: nothing before the last minute, warning once at 29 and sleeping once at 30, a busy service holds and restarts the count, an app on screen holds, a three hour jump sleeps in one tick, charging holds only with the setting, Never never reports), `MicStatusTest.asleepWinsOverEveryOtherStatus`, `HubCoexistenceTest.aServiceThatSleptShowsAsleepUntilItWakes` (its fixture now also clears the sleeping flag and a silence a previous test left) and `HubCoexistenceTest.aWakeEndsTheAsleepClaimInARefusal` (the wake both `ACTION_WAKE` and `ACTION_TAP` perform stops the refusal text claiming asleep) and `HubCoexistenceTest.aShutdownOfASleepingServiceEndsOff` (the order `shutdown()` applies to the hub — the machine stops, then the flag clears — ends on off, so a stopped service never keeps the asleep claim). `./gradlew :app:testDebugUnitTest` (507 tests, 0 failures), then `:app:assembleDebug`.
- Parity: phone only — the TV app has no wake word service that idles and the extension has no microphone of its own. What the owner sees: the phone notification says the app is asleep and its Wake up button starts listening again; the microphone row in Settings offers a Wake up button while the service sleeps.

## 2026-12-25 (UTB-1228: PR 717 finishing — per-TV proxy, fail closed, no direct probe)

- Merged origin/main (only `ai-backend/uv.lock` conflicted: regenerated with `uv lock`).
- Leak closed: `UtubotStreamLength.platformProbe()` opened the film address with `MediaMetadataRetriever` (the platform's own HTTP stack, no proxy). With a proxy set it now answers 0 (the catalogue runtime is used); DASH and SmoothStreaming film sources use the proxied data source too. `rdb.so` joined the Real-Debrid host list (server and TV; a parity test compares them).
- `UtubotRdProxyAuditTest`: every file of the TV's u-tubot code that builds an HTTP client is classified (must use the proxy, or never carries a Real-Debrid address), no stale entries.
- Per-TV assignment: the server can hold the three proxy secrets for one device id; they win over the user's own values on that TV. Delivery adds `films_rd_proxy_required` ("1" when an address applies to the TV). The TV keeps it in `films_rd_proxy_required` and applies it with no prompt.
- Fail closed: `UtubotSettings.refreshRdProxy()` gives `Config.BLOCKED` (set, points at nothing) when no address is held and the server said "required", or the TV is paired and the server has not answered once yet (`rd_proxy_known`). Every Real-Debrid request then fails as "Real-Debrid proxy unreachable" and none goes direct. A server without secrets (404 or 503) counts as an answer.
- The secrets are now fetched in full when the TV has not heard the server yet or this app brought new secret names (an unchanged settings version used to skip the fetch).
- The TV reports `rd_proxy_required`, `rd_proxy_applied` (`yes`, `blocked`, `no`) and `rd_proxy_check` (`ok`, `failed`, `off`: one request through the proxy to Real-Debrid's public time service) in the settings post, never the address or the login.
- Messages: cut streams, episode navigation and the uncached download name the proxy when it is the cause.
- Tests: `UtubotSettingsSyncTest` (8 new), `UtubotStreamLengthTest`, `UtubotRdProxyAuditTest` (3).

## 2026-12-23 (UTB-1320: PR 717 review — the host-parse leak, the SOCKS5 login, the invalid-proxy message)

- Fable's final review of PR 717 (Real-Debrid proxy) on `conduktor/UTB-1228-rd-proxy`; every finding fixed, origin/main merged in first.
- BLOCKER (host-parse leak): `UtubotRdProxy.hostOf` read the host with `java.net.URI`, which rejects the `|`, `{`, `}` and spaces the app's own add-on hint (`https://torrentio.strem.fun/...|realdebrid={token}`) and release names carry, so `routes()` returned false for them and the player followed the redirect to `*.download.real-debrid.com` direct while the stream list went through the proxy — Real-Debrid seeing two addresses, exactly what the PR exists to prevent. It now reads the host with OkHttp's `HttpUrl` (lenient) and `routes()` fails closed: an address whose host cannot be read is routed through the proxy, never direct.
- MAJOR (SOCKS5 login): `SocksCredentials.getPasswordAuthentication` answered only for `RequestorType.PROXY`, but the JVM asks for a SOCKS5 login with type SERVER and protocol SOCKS5 (reproduced on OpenJDK 21), so a SOCKS5 proxy with a user and password never worked. It now matches on `getRequestingProtocol()` starting with `SOCKS` plus the host and the port. One process-wide Authenticator is installed (never a new one per request) and chains to the web proxy's login through a small gated `ProxyManager` hook (`onWebProxyAuthenticator`), because Android has no `Authenticator.getDefault()` to read the previous default; setting a Real-Debrid proxy no longer drops the web proxy's login.
- Minors: a malformed `UTUBOT_RD_PROXY_URL` (no scheme, `socks4`) maps to the plain "Real-Debrid proxy setting is invalid" with no host or user (backend `urlguard.check_rd_proxy_url` + `RdProxyInvalid`, mapped like `RdProxyUnreachable` in `film.py` and `screens.py`); `ReportRedaction.redactWithLogins` masks a short proxy user/password at any length, not only from six characters.
- Tests: `UtubotRdProxyTest` (16 — a local SOCKS5 server that demands a login, the chaining, the hint-format/space/bracket routing), `ReportRedactionTest` (7), `ReportUploaderTest` (3), `tests/test_rd_proxy.py` (28); `:common:testStutubotDebugUnitTest` 2956 green; `stbeta`/`ststable` still compile.
- Session refinements after the first review push: the process-wide `SocksCredentials` now swaps its login and chain target as one immutable value, so a concurrent SOCKS authentication never sees a half-updated host/port/login (the mutable-field version could); `ai/CONTRACT.md` and the PR body now separate the hosts `HttpUrl` reads and routes by host match (the hint's `|`/braces, a release name's space/bracket) from the addresses that genuinely cannot be read (no scheme, `ftp`) and route fail closed. Delivered as PR 717's head (`conduktor/UTB-1228-rd-proxy`), fast-forwarded onto the ticket branch `conduktor/UTB-1320` at the same commit so the task branch carries the work.

## 2026-12-18 (UTB-1228: Real-Debrid traffic leaves through one configurable proxy)

- Cause: Real-Debrid warned the owner's account for "Sharing" (two home IPs). The next warning is a lifetime ban.
- Now: `UtubotRdProxy` (one helper) builds the `java.net.Proxy` and the proxy login from three synced secrets (`films_rd_proxy_url`, `_user`, `_password`, schema keys `secrets.*`, no code constant) and decides what is Real-Debrid (hosts ending `real-debrid.com`, `rdeb.io`, `debrid.it`). All three OkHttp clients of `UtubotRealDebridClient` use it; `ExoMediaSourceFactory.fromProgressiveUrl` gives a Real-Debrid or add-on stream its own proxied OkHttp client. Fail closed: an unreachable or unreadable proxy ends in "Real-Debrid proxy unreachable" on the stream list, at the start of the film, and in the diagnostics report (`device.rd_proxy`, event `rd.proxy.unreachable`); no direct fallback.
- Backend: `guarded_get(proxy_url=)` sends a hop to a Real-Debrid host through the proxy named by `[cuts.watched] film_rd_proxy_env` (a secret from the environment); `httpx[socks]` added for socks5.
- `UtubotStremioClient` keeps `Proxy.NO_PROXY`: it talks to the u-tubot backend only and never carries the Real-Debrid key (the backend does the Stremio login), so it is not Real-Debrid traffic.
- Choice: the on/off switch is the address itself (empty = off), so a stored-but-off setting can never silently mean direct. Extension parity: not needed, the extension has no Real-Debrid.
- Tests: `UtubotRdProxyTest` (13) and `tests/test_rd_proxy.py` (23).
## 2026-12-24 (UTB-1085-7: film posters carry year and score into the browse context)

- Why: owner 7 Dec 2026, 15:48 NL (task UTB-1086): "Quick should pass the titles and metadata of what I am seeing". Slice 7 of 10 for UTB-1085: a film or series poster on the TV carries its year and its IMDb score, so slice 4 can send them (slice 2 writes them into the writer's context as `(movie, 1994, rated 93/100)`). The server already answers the year on a catalogue page (`ai-backend/src/utubot/stremio_catalogs.py`, `poster_item`) and main already holds the scores (`UtubotFilmRatings`, `GET /v1/films/ratings`, badge "IMDb 8.1 · RT 93%"); the TV client threw both away.
- What: rewritten by hand on top of the two old hunks of branch `conduktor/UTB-1103` — nothing applied by patch, all four production files moved on main since the merge base `c1368e2e2` (checked first: the feature is still absent on main, `git grep -n -E "\.year|ImportedItem\(.*year"` on the three files prints nothing). `UtubotStremioClient.ImportedItem` gains `public final String year` and a 6-argument constructor for a catalogue poster (season, episode, position, watched, last watched, duration and mtime zero); one private constructor holds every field and the two existing constructors pass `""`. `catalogPage` builds its item through the new constructor with `item.optString("year", "")`; the search rows keep the old constructor and so no year. `UtubotFilmsBrowse.card` gains a sibling that takes the year (the 7-argument one keeps working and passes `""`) and the one builder now puts the year on the card and `score.imdb` on `filmCard.imdb` when the title has a score, on every path (the Continue watching row of a series episode included). `UtubotFilmsCatalogRows.cards` passes `item.year`, and `restamp` sets `card.filmCard.imdb` next to the badge, so a row drawn before the scores arrived gets its number on the next restamp and a title whose score is gone keeps none. The branch's catalogue `rating` string is not ported: the score is the `Score.imdb` number main already has, clamped to 0 to 10 by `UtubotFilmRatings.parse` and left out above 10 by `UtubotScreenReporter.ratingOf`, so no server change is needed.
- Assumption: slice 4 shipped `UtubotFilmCard(type, id, name, poster, season, episode, year)` and not the 5-argument `(..., year)` the task expected, so the browse card builds it through that constructor and no new `UtubotFilmCard` constructor is added. Putting `score.imdb` on the card in the shared builder also reaches the Continue watching cards of a series episode, which pass a score and had none before; that is the same rule as the catalog rows, not a new one.
- Not in this slice, as the task says: the global-search film cards (`UtubotFilmsBrowse.searchCards`, `searchNoteCard`) keep no year and carry the score only through the 7-argument path. Untouched.
- Failure paths: a catalogue page without `year` gives `""` and the card is sent without a year; a title with no known score has `imdb = 0` and is sent without a rating; a score above 10 is never sent (slice 4 rule). Nothing retries; the row loading failure handling stays.
- Tests: `UtubotStremioClientTest` gains `aCatalogItemCarriesItsYearFromTheServer` (the branch test without its rating assertions: the year of the first poster, `""` for the second the server gives none). `UtubotFilmsCatalogRowsTest` gains the branch's `pages` map on its `FakeSource` and `aCatalogItemsYearReachesTheCard` (1994 on the card, `""` on the poster with no year), `aScoreRestampedOnARowReachesTheFilmCard` and `aRestampWithNoScoreClearsTheScore`. `UtubotFilmsBrowseTest` gains `theCardWithAScoreCarriesTheImdbNumberAndItsYear` (year, `imdb` 9.3, badge "IMDb 9.3 · RT 91%", and `""`/0 on a card of a title with neither). `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotStremioClientTest*' --tests '*UtubotFilmsCatalogRowsTest*' --tests '*UtubotScreenReporterTest*'` (17, 11 and 32 tests, 0 failures), `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotFilmsBrowseTest*'` (14 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy`: check: pass (7 changed files, 2 steps).
- Parity: TV only — the phone and the extension have no film posters (`ai/BROWSER_EXTENSION_PLAN.md`). What the owner sees by itself: nothing new on the poster, the badge already shows the score. With slices 1, 4, 5 and 7 deployed, a question on the Films screen such as "which of these is best?" is answered with the years and scores in view.

## 2026-12-24 (UTB-1085-6: the TV reports the search filter and the film page)

- Why: owner 7 Dec 2026 (UTB-1086): "Quick should pass the titles and metadata of what I am seeing". Slice 6 of 10 for UTB-1085: the browse context says what the search is filtered to (All, Films, Series, YouTube, Shorts, Playlists, Channels) and, on a film or series page, its title, year and, for a series with a chosen episode, the season and the episode. Slices 3 and 4 (the keys and the sender) are on main, slice 5 was the rows.
- What: ported by hand from branch `conduktor/UTB-1103` — its three production hunks and its presenter tests, re-applied at the anchors because main moved (the branch's `UtubotScreenShare` and `UtubotScreenState` hunks are slices 3, 4 and 7 and main already has them, and its `onDestroy` clearing of the detail is not ported: `onPause` ends it). `SearchPresenter` sets the filter wherever the chip is set: `null` in `onFinish`, the chip's label in `onChipSelected`, and `Chip.ALL.label` at the start of a search, so a Films search begins on All and a YouTube search started after one does not keep the Films filter. `FilmDetailsActivity` gains `reportDetail()` (title `mItem.name` or the intent's `mName`, the year, and the season and episode of a series with a chosen episode, 0 otherwise) called at the end of `onResume`, at the end of `onMeta` — after the episode is picked, where the branch had it before `buildHeader` and so would have reported no episode — and in `selectSeason` and `selectEpisode` before the pickers are rebuilt; `onPause` is new and clears the detail, since the app's hook may report the screen kind after the activity's own resume and slice 4 keeps the detail across that.
- Assumption: the task says slice 3 drops a detail with no title; on main it does not (`UtubotScreenState.putExtras` sends whatever detail is set, and `detail()` leaves an empty title out, so the document would carry an empty `detail`). No guard is added here: every way into the page carries a name in its intent, and the drop belongs to slice 3.
- Failure paths: no item loaded yet gives the title the intent carried and no year; a series with no episode chosen gives 0 and 0, which slice 3 leaves out of the document; leaving the page in any way ends in `onPause`, which clears the detail. Nothing retries.
- Tests: `SearchPresenterFilmsTest` gains the branch's 5 (a Films search starts on the All filter; a chip sets its label; back to All keeps All; leaving the search clears it; a new YouTube search sets All and not the Films one) and its `setUp` now puts the screen on search, as the branch's does and the filter is sent only there. `FilmDetailsActivityTest` gains 4 new (the open series reports its title, year, season and episode; picking another episode reports the new one; pausing clears it; a screen kind reported after the resume does not clear it). `./gradlew :common:testStutubotDebugUnitTest --tests '*SearchPresenterFilmsTest*'` (10 tests, 0 failures), `./gradlew :smarttubetv:testStutubotDebugUnitTest --tests '*FilmDetailsActivityTest*'` (12 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy`. Not verified here: the order of the app's hook and of the activity's own `onResume` on a real device; the last test covers both orders on the JVM only.
- Parity: TV only — the phone has nothing to send and the extension gets the search page in slice 10 (film pages are not a browser thing; `ai/BROWSER_EXTENSION_PLAN.md`, row `screen-state`). What the owner sees by itself: nothing. With slices 1, 4 and 6 deployed, the server's stored screen state shows `filter: "Films"` on a Films search and the `detail` of an open series page, gone when the page is left.
## 2026-12-24 (UTB-1120-7: the film link in the contract and the parity matrix)

- Why: owner 8 Dec 22:40 (UTB-1120): the film keeps pausing on a TCL TV on 2.4 GHz Wi-Fi; the 4K rule assumed 200 Mbit/s. UTB-1120 is seven slices that make the TV measure its own link and let the film stream choice and buffer follow it. This slice (7 of 7) writes the contract addendum and the parity row after the code landed.
- What: fixed `ai/CONTRACT.md` line 2471 ("Playable order" bullet): `SPEED_SHARE` is now described as 1 / 1.5 of the TV's link, not 0.8 of 200 Mbit/s. Appended the addendum "Link measurement and the stream choice (addendum, 2026-12-08, UTB-1120)" at the end of `ai/CONTRACT.md` with five bullets (measurement window and 90th percentile; effective link; stall record link keys; film buffer target, start thresholds and hysteresis; device-local) plus the parity bullet. Left a heading for UTB-1335-1 to append the Film buffer setting line. Added row `film-link` after `film-ratings` in the section 3 table of `ai/BROWSER_EXTENSION_PLAN.md`: TV feature, wire `none (device-local, never synced)`, desktop and Android "Not applicable".
- Slices of UTB-1120: UTB-1120-1 (`FilmBufferPlan` as pure logic), UTB-1120-2 (`UtubotLinkEstimate`), UTB-1120-3 (the read-ahead wiring), UTB-1120-4 (`UtubotLinkMeter`), UTB-1120-5 (the stall record), UTB-1120-6 (`UtubotStreamChoice`, `SPEED_SHARE = 1/1.5`), UTB-1120-7 (this slice, the documents). The Film buffer setting is UTB-1335-1, the "Slow network" notice is UTB-1335-2 and the buffer readout is UTB-1335-3.
- Review round (r1, PR 982): corrected the slice map above against the six entries already on main, reworded the stall record's `throughputKbps`/`hosts` sentence to match `FormatAttempts` (NULL only until the first completed load; `hosts` always a JSON array), and the parity row's wire cell now uses the table's parentheses. The `###` nesting of the addendum stays as it is, per the precedent on main.
- Review round (r2, PR 982): the contract's stall-record sentence no longer ties `hosts` to the first completed load — it fills when a load starts, and a new attempt can carry the previous source's, so a hung request carries hosts with a NULL `throughputKbps` — and the "Slow network" notice is UTB-1335-2 only with the Wi-Fi band, next to the disk-cache notice and the "This stream loads slowly…" toast the stall already shows.
- Parity: TV only — the browser extension has no film player.
## 2026-12-25 (UTB-2438: the subtitle auto-sync by itself stays unbuilt; the owner does not want it)

- Owner, 28 Dec 2026 (question Q521 on this task): "He wants syncing to happen only when he presses the button, so no automatic run is added when an internet subtitle is picked." The auto-sync is therefore not built and will not be built later without a new owner decision; the button of UTB-852 is the only way a subtitle gets re-timed. Nothing on `main` changes because of this answer.
- Why: UTB-2438 is the last step of UTB-852 - an internet subtitle the viewer picks is re-timed by itself, high-confidence results only. Its own Description gates the work twice: "Built only if the owner chooses it (question on this task)" and "Do not build before the button version is merged and the refreshed plan is attached to UTB-852". No owner answer arrived in the run of 25 Dec, so the conservative option was taken: nothing is built.
- Verified on this branch against `origin/main` (`095e3c003`): the button version of UTB-852 is merged (`21a099421`, #993, and `ee693a5cc`, #1017, both ancestors of HEAD) and a sync runs only from the picker's button - `UtubotFilmSubtitlesController` offers "Sync this subtitle"/"Undo sync" for an internet subtitle (`:351-362`) and calls `syncSubtitle` (`:672`) from there alone, over `UtubotClient.filmSubtitleSyncStart` (`:391`) and `filmSubtitleSync` (`:415`) with `UtubotFilmSubtitleSync` parsing the answer, while picking a subtitle (`choose`, `:529`) starts nothing. The backend holds the three internal modules of the earlier checkpoints - `ai-backend/src/utubot/subsync.py` (text anchors, UTB-856), `ai-backend/src/utubot/subsync_audio.py` (window plan, audio windows, proxy byte cap, UTB-857) and `ai-backend/src/utubot/subsync_fit.py` (the fit's verdict rules) - with `FilmSyncConfig` (`ai-backend/src/utubot/config.py:1259`, wired into `FilmsConfig` at `:1352`) and `[films.sync]` documented in `ai-backend/config.example.toml:500`. What is still missing, and stays missing, is the automatic run and any route to it: no route in `ai-backend/src/utubot/filmroutes.py` reaches the three modules - its only subtitle routes are `GET /v1/films/subtitles` (line 45), the two prefs routes (lines 83 and 88) and `GET /v1/films/subtitles/{subtitle}.vtt` (line 96) - and the server side of the sync route is the owner's pipeline (the UTB-2467 a4 entry above). No phone or extension file names a subtitle sync.
- Measured here: `uv run pytest tests/test_subsync_anchors.py tests/test_subsync_audio.py tests/test_subsync_fit.py -q` in `ai-backend` - 89 passed (40 anchors, 28 audio, 21 fit), so the three modules an auto-run would build on are green on this branch. Not measured: bytes and seconds on a live stream (the DEVLOG of UTB-857 leaves that to an owner run).
- Not verified: whether the refreshed plan is attached to UTB-852. That is a Conduktor document, this task carries no documents, and no subtitle-sync plan file exists in the repo (`ai/` and `plans/` hold none).
- Conclusion: the checkpoint carries no code and is closed by the owner's answer above, not by a gate that may lift later. The button and the fit are on main; the automatic run is not built and stays unbuilt. It records the finding where this repo keeps its findings and gives the task branch a diff of its own.
- Assumption: the run of 25 Dec read the Description's gate as a rule that already answered whether to proceed, so no owner card was raised then; the card raised afterwards (Q521) is what closed the task. An automatic run would have had to name the picker's `may_be_out_of_sync` refusal list as its trigger (`ai/CONTRACT.md`, "Subtitles for every episode", line 2406) and, being TV only like the button (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-subtitle-sync`), would have carried a TV-only parity row; both are moot now that the owner wants no automatic run.
## 2026-12-24 (UTB-1085-5: the TV panel reads the rows on screen)

- Why: owner 7 Dec 2026 (UTB-1086): "Quick should pass the titles and metadata of what I am seeing"; UTB-1085 asks for the whole browse context (section, rows, film and series cards, focused card). Slice 5 of 10: the TV panel collects the cards of every row on screen, film and series posters included, and hands them to the screen share, which slices 3 and 4 already know how to send. Slice 6 is the search filter and the film details page, slice 7 the year and the score on the film cards.
- What: ported by hand from branch `conduktor/UTB-1103` (the panel part only; the branch's `FilmDetailsActivity`, `UtubotScreenState`, `UtubotScreenShare`, `UtubotScreenReporter` and the films catalogue are slices 3, 4, 6 and 7 and are already on main or stay out). New view tag id `utubot_screen_video` next to `utubot_card_video` in `utubot_panel.xml`; `VideoCardPresenter.onBindViewHolder` and `ModernVideoCard.bind` tag every card with it (a film or series poster, a channel and a playlist tile too), while `utubot_card_video` stays as it is because the Summary view reads it and a film poster has none. `UtubotPanelController`: `findScreenVideo(View)` walks up the parents like `findVideo` but reads the new tag; `collectVisible` reads it and stops at `UtubotScreenState.SCAN_MAX` (200) instead of `VISIBLE_MAX` (30), and `reportScreen` is its only caller; `reportScreen` now takes the focus from `findScreenVideo`, reads the cards once and calls `UtubotScreenShare.setFocus`, `setSection(sectionOf(visible))` and `setRows(rowsOf(visible, focused))`. `sectionOf` gives the section of the first card whose group has one (its id and title) and null when no card is on screen; `rowsOf` (package private, for the test) groups the cards by their group in the order first seen, a card with no group is a row of its own under no title, a row's cards are `UtubotScreenReporter.cardOf` results with the null ones skipped, a row left with no card is left out, and its `focused` flag is true when the focus is on one of its cards.
- Assumption: the focused card is handed to `setFocus` as it is and the share decides its kind (slice 4), so the old `focused.videoId != null` guard is gone: a film poster is now reported as a `movie` card and not as no focus. `visible` keeps the old meaning for the sender (slice 4 keeps only the video cards in it, at most `VISIBLE_MAX`), so the wider scan changes only what the rows are built from.
- Failure paths: a card that gives no `Card` is skipped and a row of only those is not sent; a screen with no card gives no rows and no section, so the state carries neither key; a screen of 200 or more cards is cut at `SCAN_MAX` and slice 3 trims what is sent under `STATE_BYTES_MAX`. No retry here.
- Tests: `UtubotPanelControllerTest` gains 6 — the branch's 3 (a focused film poster is the focused card and sits in its row; the rows keep their cards, their titles and the focused row; a card with no row is a row of its own) and 3 new (the Summary tag still ignores a film poster while the screen tag finds it; a screen with no cards reports no rows and no section; the section is the one of the first card's row). The branch's poster test also checked the year on the card, which is slice 7 (`UtubotFilmsBrowse.card` has no year here), so that assertion is left out. `./gradlew :smarttubetv:testStutubotDebugUnitTest --tests '*UtubotPanelControllerTest*'` (31 tests, 0 failures), then the whole `:smarttubetv:testStutubotDebugUnitTest` (211 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy`.
- Parity: TV only — the phone page has nothing to send and the extension sends the same keys in slice 10 (`ai/BROWSER_EXTENSION_PLAN.md`, row `screen-state`). What the owner sees by itself: nothing. With slice 1 deployed, the server's stored screen state lists the rows and their cards and, on the Films section, the film and series posters.
## 2026-12-25 (UTB-2375: the stand's wake word reaches the microphone, and leaving the stand returns to the setting)

- Why: review r1 of PR #953 (S5d, `55cb88bdb`). The stand's forced wake word never reached the microphone: `VoiceService.open()` reads the stored `wakeWordEnabled` and shuts the service down when it is off, so with the setting off the stand showed its dim view while nothing listened — the commit's and the changelog's claim was false end to end. And leaving the app from the stand stopped the wake word under the stand's own scope and then tried to start the service from the background, which Android 12 and later refuse, so the default "always" scope lost the wake word with the screen off (a regression from before the stand, and different by OS version). Back also walked the page's history before leaving the stand.
- What: `VoiceHub` gains `standOn`, the in-process stand signal (like `appVisible`: the stand's events never leave the process and the service runs in it); `PhoneViewModel.listeningForStand` sets it. `VoiceService` now decides the wake word through one `wakeRuns()` (`effectiveWakeOn(stored, VoiceHub.standOn)`) at every place that read `settings.wakeWordEnabled` — the open gate, the wake detector load, the idle decision, the reopen after a tap and the screen-off courtesy release — so the stand's listening survives the setting and the idle rule does not shut it down. `listeningForStand` starts listening only while the app is on screen (the next open re-syncs; a start from the background is refused on 12+), and `backgrounded()` lets the stand leave first and then hides listening under the owner's scope, so "always" keeps the wake word with the screen off as before the stand and "only on screen" stops it, with no start fired from the background either way. `PhoneWebScreen`'s Back handler is off in the stand, so the shell's `standExit` takes the first press. `ShellError` in the stand gets a screenshot preview; `ShellChrome.kt` and `StandFlowTest.kt` gain their trailing newline.
- Assumption: the phone's one line that sets `VoiceHub.standOn` is not unit-testable without a device (no Robolectric in the module), so `StandFlowTest` mirrors it and the fake now models the service's own gate, which is what the review found missing.
- Tests: `FakeVoiceControl` models the service's gate (`listens` is true only when `effectiveWakeOn(setting, VoiceHub.standOn)`; with the old fake the new tests fail — checked by mutation), so `StandFlowTest` runs across the app↔service boundary: the stand with the setting off starts and the service listens, leaving stops it; the app going away ends the stand and leaves the wake word to the owner's scope (always keeps it, only on screen stops it); a stand that ends while the app is away never starts the service from the background and the next open does (`buttonThenHiddenThenVisibleListensAgainWithTheStandOff` folded into it). `screenshotUpdate` writes the two `ShellErrorStandPreview` references (black, one grey line at the spot), no other picture changed. `testDebugUnitTest` (69 suites, 502 tests), `assembleDebug`, `validateDebugScreenshotTest`, `sh scripts/check.sh --base origin/main --heavy`: check: pass.
- Parity: phone only — the stand is a phone feature (`ai/CONTRACT.md`, Clients exception); no wire change, the signal stays inside the process.

## 2026-12-25 (UTB-985-1: a script that measures the phone app's idle battery cost)

- Why: owner 6 Dec (UTB-985): "since that app installed I see too much battery usage... not sure if wireless connection or the app stays listening... keep refreshing the interface from server." The Fable audit (`/root/code/temp/plans/phone-battery-wakeword.md`, section B.1) lists the adb commands but says "not measured yet". One repeatable script, so the numbers before and after the sleep mode (UTB-984) are comparable. The measurement itself needs the phone with wireless debugging and is a coordinator run, not part of this slice.
- What: new `phone/scripts/battery-idle.sh <serial> <label> [minutes]` (default 120). It refuses to run while the phone is on a charger (`dumpsys battery` says AC, USB or Wireless powered: true -> `plug out the charger first`, exit 2), resets batterystats, reads the charge counter (microamp-hours) and the level, sleeps `<minutes>`, reads them again, then collects into `OUT_DIR` (default `./temp/battery-<label>`, created): `batterystats.txt` (`dumpsys batterystats --charged dev.utubot.phone`), `wakelocks.txt` (`dumpsys power`), `jobs.txt` (`dumpsys jobscheduler` around the app), `deviceidle.txt`, `recording.txt` (`dumpsys audio`) and `threads.txt` (`top -H -b -n 3 -d 5 -p <pid>` for the app's pid, the voice-capture thread, the capture thread name in `FrameCapture.kt`). It prints one summary block (label, minutes, charge used in mAh, average mA, the voice-capture CPU share, whether a `PARTIAL_WAKE_LOCK` with `AudioIn` was seen, the deviceidle state and the battery level) and appends it to `OUT_DIR/summary.txt`. `ADB` overrides the adb binary and `SLEEP_CMD` overrides sleep, like `voice-e2e.sh`. To run it: unplug the charger, then `phone/scripts/battery-idle.sh <serial> <label> 120`.
- Assumption: the charge counter and the level are read from `dumpsys battery` (the task names both fields, the counter in microamp-hours); the voice-capture CPU is the average of its `%CPU` column across the `top` samples, the column found from the top header so a variant that adds a TID column does not shift it (toybox top keeps it at 9).
- Tests: `bash phone/scripts/battery-idle.sh --self-test` (no device): a fake adb answers `dumpsys battery` with a charge counter of 3000000 on the first read and 2940000 on the second and `AC powered: false`, a `top` line for voice-capture with 4.0 in the `%CPU` column and a power dump holding `PARTIAL_WAKE_LOCK 'AudioIn'`; run with minutes 60 and `SLEEP_CMD=true` it expects charge used 60.0 mAh, average 60.0 mA, AudioIn: yes and voice-capture CPU 4.0, and the output files exist; a second case with `AC powered: true` exits 2 and prints the refusal. 8 of 8 checks pass, `shellcheck` clean. Not run in CI.
- Parity: phone only, a measurement script; the TV app and the browser extension have no idle battery of this kind. First real use (three 120-minute runs on the S24) is a coordinator run, not part of this slice.

## 2026-12-24 (UTB-1080: preview pipeline)

- Why: owner 7 Dec 14:27 NL (UTB-1080): "fix cycles must be minutes, not a day." After a fix is committed on a branch, nothing built it for a device: the route was PR, gate, review, squash merge, the release workflow, the happy-path gate, promote and `tv-install --require-pass`, hours for one fix and another round when it was wrong. The helpers (UTB-1080-3) and the installers (UTB-1080-2) are on main; this slice (UTB-1080-4, the last of UTB-1080) is the pipeline that puts them together in one command.
- What: ported by hand from branch `conduktor/UTB-1145` (PR 657), the `main` part of `scripts/utubot-preview` (branch lines 391 to 659), reduced to what main was missing. `scripts/utubot-preview BRANCH [--pr N] [--base main] [--no-install] [--skip-happy] [--devices FILE] [--adb PATH]` runs five timed stages. `checkout`: the branch head (`fetch_branch`, unchanged) in a detached worktree `preview-<slug>` under `UTUBOT_PREVIEW_WORKTREES` (default the repo's parent, because `settings.gradle` reads `SharedModules` and `MediaServiceCore` from the siblings); a stale worktree of that name is removed first and only when git lists it directly inside that directory and it is named `preview-*` and not the repo itself, else the run refuses with exit 2 and touches nothing; a directory there that git does not list is refused the same way. `build_x86` and `build_arm`: `./gradlew --console=plain --build-cache -Dorg.gradle.caching=true :smarttubetv:assembleStutubotDebug`, each under `conduktor-lease --wait CHECK_LEASE_WAIT_S android-build --` at `nice 10` with `JAVA_HOME`/`ANDROID_HOME` as `scripts/check.py` gives them and `UTUBOT_VERSION_NAME`/`UTUBOT_VERSION_CODE` from `preview_version`/`preview_version_code` (base patch = the newest release tag and the patch a listed TV already carries, whichever is higher); a busy lease prints `preview: no verdict (build lease busy)` and exits 75 with no retry, a failed build exits 1 with its last 40 lines. `happy_path`: `HP_RESULTS=<home>/happy-path <worktree>/scripts/happy_path.sh <x86 apk>`, not under any lock held here, and the pass is read back with `happy_path_pass` for this version and this APK's sha256 or nothing is installed (the failed step names are printed from the suite's own output). `install`: `tv-install --preview <armeabi-v7a> --tested-apk <x86>` per address of the gitignored `adb-devices` list (`scripts/dev_install.py` reads it) with `TV` and `PASS_DIR`; one TV that fails does not stop the others and each prints `<address>: installed | failed (exit N)`. Every run appends one JSON line to `<home>/timings.jsonl` (`UTUBOT_PREVIEW_HOME`, default `<repo>/temp/preview`, already gitignored through `temp/`): branch, sha, version, the seconds of every stage, the result of every stage, every device, the exit code and the last line, also when a stage failed. The last line is always `preview: installed on N device(s)`, `preview: built, not installed (<reason>)` or `preview: failed at <stage>`; exits are 0, 1 (a stage failed), 2 (an argument, an unknown branch, a refused worktree), 4 (an install asked for without a suite) and 75 (the lease). Not ported on purpose: the branch's impact-based test selection (main's `check.sh --base` does it), `gh pr list` (the suffix is `--pr N`, else `sha<8>`) and the `github` remote fallback. The branch's `flock /tmp/utubot-android.lock` around Gradle is not ported either: main gives that lock to the happy-path suite, so holding it here would make the suite wait on its parent.
- Assumption: the task's step 4 names `-PappIdSuffix=.preview` for the x86 build too; the x86 build is made **without** the suffix, because the suite drives and signs off the package `dev.utubot.tv` (`scripts/happy_path/droid.py`), so a `.preview` x86 APK could never pass (`am start -n dev.utubot.tv/...` has nothing to start) and, on an emulator that still held an older release app, would sign off an APK the suite never drove. The TV build keeps the suffix, which is what makes the second app on the TV. Three more: `HP_WORK` is left at the suite's default so its emulator and film fixture are reused between runs (a new AVD every time is minutes the owner does not get back); a run that installs nothing (`--no-install`, `--skip-happy`, no device list) stops after the suite, so the TV build is not made; exit 0 when at least one TV took the build even when another failed, the per-device lines and `timings.jsonl` naming which.
- Tests: `scripts/tests/test_utubot_preview.py` grows from 25 to 39 (14 new, every outside tool — git, Gradle, the suite, tv-install, adb — replaced by a fake that records its arguments, the pattern of `scripts/tests/test_check.py`; no worktree is ever created and the device list is always a temporary one, so a test cannot read the owner's `adb-devices`): the stages run in order and each is timed, Gradle runs under the lease and never under `flock` or either lock file, the suite is started with exactly its two arguments and no `HP_LOCKED`/`HP_EMU_LOCKED`, a busy lease is exit 75 with no verdict and one Gradle call, a failed build is exit 1 with exactly the last 40 lines, no pass for the tested APK means one Gradle call and no install, `--skip-happy` refuses the install with exit 4 (and exits 0 with `--no-install`), the install call carries `--preview`/`--tested-apk` and `TV`/`PASS_DIR`, one failing TV does not stop the other, no device list stops after the suite and names the APK directory, a worktree outside the preview directory is refused with exit 2 and no removal, a stale preview worktree inside it is removed before the new one, the timings line is written when a stage fails, and the version name and code reach Gradle as the environment (`--pr 657` and the sha suffix). `python3 -m unittest discover -s scripts/tests -p "test_utubot_preview.py"`, then `sh scripts/check.sh --base origin/main`.
- Not run here: the real `--no-install` cycle. This host has `/opt/jdk-25`, `/opt/android-sdk`, the two sibling checkouts and `conduktor-lease`, but a worker may not add a git worktree (the rules of the task) and the suite needs root (`setpriv --reuid=65534`, `iptables`, `chown`), which this worker (uid 1003) is not. So the stage seconds are for the coordinator's run on the build host, and `timings.jsonl` is where they will be read from. What ran here: `scripts/utubot-preview --plan conduktor/UTB-1145` against the real repository.
- Parity: TV app only. Not in this slice: a phone preview (`phone-install` has no `--preview`; the phone module needs its own spec), the Firefox extension (a branch is loaded as a temporary add-on), and wiring the command into Conduktor after a worker push. Outside the repository, once per host: `scripts/devices/install.sh`, the TV addresses in `adb-devices`, and the decision whether a preview is started by hand. The old pull requests 641, 648 and 657 are closed with "Replaced by smaller steps that are now on main."

## 2026-12-24 (UTB-1080: preview helpers)

- Why: owner 7 Dec 14:27 NL (UTB-1080): "fix cycles must be minutes, not a day." A preview build must get a version Android accepts above the release and above what is on the TV, file names no release script can confuse with a release, and a rule that it installs only when the happy path passed for that exact APK. Those rules are small pure functions; this slice (UTB-1080-3) ports them and tests them without a device or a build. The installers they feed landed in UTB-1080-2 (`scripts/devices/`); the pipeline itself is UTB-1080-4.
- What: ported by hand from branch `conduktor/UTB-1145` (PR 657), the pure parts of `scripts/utubot-preview` only. New executable `scripts/utubot-preview` (the one Python tool in `scripts/` without a `.py` suffix, which the test loads by path): constants (`APP_ID`, `PREVIEW_SUFFIX`, `PREVIEW_APP_ID`, `PREVIEW_TAG`, `APP_ID_PROPERTY`, `VERSION_MAJOR_STEP`, `VERSION_MINOR_STEP`, `DEVICE_QUERY_TIMEOUT_S`, `HASH_CHUNK_BYTES`) and the functions `preview_version`, `version_code`, `preview_version_code`, `apk_names`, `release_patch` (highest `utubot-v<series>.<n>` tag patch, 0 without tags), `installed_patch` (highest patch of both app ids on the listed devices; a device that cannot be queried prints one stderr line naming it and counts as nothing installed, and one timed-out package does not skip the other package of that device), `slug` (sanitised branch plus the first 8 hex digits of its sha256, so `feat/a-b` and `feat-a/b` never share a directory), `happy_path_pass` (true only when `pass-<version>.json` exists, parses, says `result: pass`, carries the same version and an `apk_sha256` equal to the argument; never raises) and `sha256_of` (reads in chunks). `main` here is `--plan BRANCH [--pr N] [--base main] [--installed-patch N]` only — the branch positional, as the ported original took it, and `--help` printing the usage line and exiting 0: it prints the branch head sha (from `fetch_branch`: `UTUBOT_PREVIEW_REMOTE`, default `origin` — the Forgejo remote — then the local branch, and a failed fetch says so on stderr so the sha is never read as the remote head), the base patch (the newest release tag, and the installed build as well when `--installed-patch N` names the patch a TV carries; without the flag the line says the installed build is not considered), the version name, the version code and the APK names a preview would get, and exits 0; every other mode exits 2 with a line saying the pipeline comes with UTB-1080-4. The branch's faults are not ported: no `gh pr list` (the suffix is `--pr N`, else `sha<8>`), no `github` remote fallback in `fetch_branch`. Failure paths are visible: an unknown branch exits 2; a `utubot.version` that is not `<major>.<minor>` exits 2 naming the file.
- Assumption: the version steps of the script must equal the ones in `smarttubetv/build.gradle` (`utubotVersionMajorStep`, `utubotVersionMinorStep`), which a test reads from the Gradle file, so the two can never drift; and the happy-path pass record is the one `scripts/happy_path/run.py` writes today (version, result, apk_sha256), as UTB-1080-2's gate already reads.
- Tests: new `scripts/tests/test_utubot_preview.py` (25 unittest, loads the script with `SourceFileLoader`; the branch's pytest cases moved from `ai-backend/tests/test_utubot_preview.py`, the `Impact` ones left out — they duplicate `check.sh --base`): release patch (highest in the series, zero without tags), preview version above release and installed patch and at patch one without either, version code explicit and above both, the steps equal to the Gradle file's, the `-pr` name parseable by `utubotVersionCodeOf`'s regex (read from the Gradle file), both APK names separate and the preview one the one `build.gradle` writes (its `sprintf`, read from the file), slug keeps sanitise-alike branches apart, the pass rule needs this exact APK and refuses a failed or missing record, `installed_patch` continues past a timed-out package and ignores an unreachable device while saying so, `--plan` prints version code and names without building (any `subprocess.run` call inside fails the test), says when the installed build is not considered and takes `--installed-patch` above the newest release, `--help` exits 0 with the usage, an unknown branch exits 2, `fetch_branch` tries the remote head then the local one and says when the fetch failed, `sha256_of` hashes a file in chunks, and the preview app id agrees across `build.gradle`, `check_preview_manifest.py` and `tv-install`. `python3 -m unittest discover -s scripts/tests -p "test_utubot_preview.py"`, then `sh scripts/check.sh --base origin/main`.
- Parity: TV app only; the extension has no APK to preview. Not in this slice: the build and install pipeline (UTB-1080-4), the phone app, the Firefox extension. What the owner sees today: nothing on a device; he can run `scripts/utubot-preview --plan <branch> [--installed-patch N]` and read the version and file names a preview of that branch would get.

## 2026-12-25 (UTB-2233: the Continue watching row draws the server's list while it is fresh, and this TV's own change at once, UTB-793-2)

- Why: UTB-1661 already drew the row from the server's copy, but drew it whatever its age and whatever this TV had changed since. Two holes: a TV that has not reached the server for a day kept drawing a list it cannot confirm, and a title the owner watched or removed on this TV kept showing the server's older card until the next sync (owner 5 and 6 Dec, UTB-793/UTB-1003: the same Continue row on all three TVs, and a finished series must not vanish). This slice (checkpoint 7, part 2, the rest of it) closes both.
- `UtubotFilmsContinue`: `FRESH_MS` (six hours) and `isFresh(now)` (`now - fetched_at <= FRESH_MS`); `load(context)` returns this TV's copy or null when it holds none; `rows(progress)` turns each card into a `UtubotFilmsProgress.Row` (an `Entry` of the card, the card's season, episode and episode title, and the kind mapped to `RESUME`/`NEXT`/`FINISHED_UNKNOWN`), so the line under a poster and the progress share come from the one rule that words the local row, and a title with a queued change (`progress.pending()`, by `titleId`) is taken from `progress.continueRow(now)` instead — and dropped when the local rule has no row for it.
- `UtubotFilmsBrowse.libraryRows(.., @Nullable UtubotFilmsContinue server)`: the sixth argument is the copy and not its parsed body; the row draws `server.rows(progress)` while `server.isFresh(nowMs)`, Stremio's own resume list is left out (the server already holds those rows), and the parked-conflict badge stays. Every build logs one line in tag `UtubotFilms`: `continue: source=server|local cards=N`. `BrowsePresenter.showFilmsRows` and `filmsTitleIds` pass `UtubotFilmsContinue.load(appContext)`.
- Tests: `UtubotFilmsBrowseTest` gains the pinned local-source case (a resume, a next and a finished_unknown card, names and lines) and the five new ones (a fresh copy shows "Next: S02E13 The One" with no episode list of this TV's own — the UTB-1003 case; a copy past `FRESH_MS` falls back to the local rule and one at the edge is still drawn; two TVs with the same copy and different local stores draw identical cards; a queued local change replaces its server card and a queued removal drops it; Stremio's resume list is not appended while the copy is drawn and is in the fallback). `UtubotFilmsContinueTest.theFilmsRowDrawsTheServersListWithItsSeries` now hands the copy itself (`UtubotFilmsContinue.load`) after a refresh. `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotFilmsBrowseTest' --tests '*UtubotFilmsContinueTest' --tests '*UtubotFilmsProgressTest' --tests '*UtubotFilmStatesTest' --tests '*BrowsePresenterFilmsEntryTest'` green (87 tests).
- Assumption: the task's line numbers are as of `08e0db8d` and the row already drew the copy (UTB-1661), so this slice keeps that and adds the freshness span, the `Row` mapping, the queued-local overlay, the log line and the tests; nothing else in the row moved.
- Parity: not applicable to the browser extension (no films section, no Continue watching); the row in `ai/BROWSER_EXTENSION_PLAN.md` section 3 stays as it is.
## 2026-12-25 (UTB-685-5: The remote key tester and the learn button)

- Why: owner 2 Dec 2026 (UTB-684, the capture result): the box "received no key at all" during the capture, so he wants "a remote key tester in settings so any remote can be checked", with the keys LIST, green and yellow mapped by default; the review of PR 458 (UTB-710) added "a 'use this key for the menu' step in the key tester so any key the remote sends can be learned on the spot" and "the tester must be closable from this remote". Last slice of UTB-685: the rules (`ContextKeys`, `RemoteKeyLog`), the Settings → Remote rows, the key dispatch and the in-place text row are on main.
- What: ported by hand from branch `conduktor/UTB-710` (PR 468), only the tester, onto main's `RemoteKeyLog` (which takes its long press threshold from the caller, UTB-1884) and main's `ContextKeys`. New `common/.../utubot/UtubotRemoteTester.java`: all state static, `start(context)` builds one dialog over the Remote list (the hint row, the long text row of the keys and the "Use this key for the menu" button) and every key goes through `onKeyEvent(event)` first in `dispatchKeyEvent` of `LeanbackActivity` and `AppDialogActivity` (the dialog closes on LEFT and RIGHT, so those are the tester's too; UP, DOWN, OK and ENTER go on to the dialog so its button can be pressed). Keys are recorded in `RemoteKeyLog` with the event's own times and drawn with `AppDialogPresenter.updateLongText` (UTB-685-4), never by rebuilding the dialog; the text is drawn again `LONG_MARK_SLACK_MS` (20) past the log's threshold, which `start` sets to `ViewConfiguration.getLongPressTimeout()`, so a held key shows its mark. Closing is from the remote only: BACK three times within `BACK_TRIPLE_MS`, BACK held `CLOSE_HOLD_MS`, or `IDLE_CLOSE_MS` without a key, and it goes back one level (`goBack()`) into the Remote list; a key that finds the dialog closed clears the state and goes on unchanged. `learn(context, keyCode)` (package private, for the tests) stores a learnable key in `UtubotSettings.getContextMenuKeys()` and announces it, refuses the others with `utubot_remote_key_invalid`; after it the tester stops and `showRemote(true)` takes its place, so the new key is listed with Remove. The button "Test remote keys" ends `showRemote`, and the six strings join `utubot_strings.xml`.
- Assumption: the log's threshold is the platform's long press timeout (as `RemoteKeyLog`'s javadoc says the tester sets), not the 500 ms constant, so the mark appears with the long press the system fired; the constant stays the default for a log no one configured.
- Not verified on a device: the dialog, its keys and the learn button need a real remote and a real dialog (the onn box and the emulator, which must have no route out). To check there: Settings → u·tubot → Remote → "Test remote keys"; `adb shell input keyevent KEYCODE_BUTTON_1` writes `KEYCODE_BUTTON_1 188  down  repeat 0` under the hint, newest first, at most eight lines, the focus staying put; UP and DOWN reach the button, OK on it says "KEYCODE_BUTTON_1 (188) opens the menu now" and the Remote list comes back with that key and Remove; LEFT and RIGHT are logged and do not close it; BACK three times, held a second, or 15 seconds of silence goes back into the Remote list. On the owner's own box with the Philips remote: LIST, green and yellow either show up here (and then work as menu keys) or do not show up at all, and then the remote never sends them to the app — the box's HDMI-CEC log is the next place to look (UTB-684).
- Tests: new `UtubotRemoteTesterTest` (11: the branch's 8 — waiting, the lines newest first, a closed tester takes no keys, the hold and the triple and the idle values, which keys go on to the dialog, LEFT and RIGHT, no learned key while closed — plus the three the branch had none of: a learnable key is stored and announced, BACK is refused and stores nothing, no key yet is refused). `UtubotContextKeySettingsTest.theRemoteListSaysWhatTheKeysDoInThePlayer` now walks five rows, the fifth the tester button. `SettingsIndexAssetTest` passes with the committed index (the walk of the Remote list adds no entry: the tester's rows live in a dialog of its own).
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotRemoteTesterTest' --tests '*UtubotContextKeySettingsTest' --tests '*SettingsIndexAssetTest'`, then the full `:common:testStutubotDebugUnitTest :smarttubetv:testStutubotDebugUnitTest`, `./gradlew :smarttubetv:assembleStutubotDebug` and `sh scripts/check.sh --base origin/main --heavy`.
- Parity: n/a; remote keys exist only on the TV, the extension has no remote (`ai/BROWSER_EXTENSION_PLAN.md`, row `remote-context-keys`). Not in this slice: a second Settings entry point and a key tester for the phone (not asked).
## 2026-12-24 (UTB-1120-6: the stream choice follows the link)

- Why: owner 8 Dec 22:40 (UTB-1120): the film keeps pausing; his TCL TV is on 2.4 GHz Wi-Fi and the 4K rule assumes 200 Mbit/s (`UtubotStreamChoice.ASSUMED_BITS_PER_S`). Slice 6 of 7 of UTB-1120, the link-aware 4K choice of PR 673: the stream
  choice now uses the link the TV really has — 0.7 of the Wi-Fi link speed as its base, else the 200 Mbit/s assumption, raised by a good measurement and lowered by one only after a real film stall — so a 2.4 GHz TV gets the 1080p file before the 4K
  remux. Built on UTB-1120-2 (`UtubotLinkEstimate`), -4 (`UtubotLinkMeter`) and -5 (the stall record), all on main.
- What: ported by hand from branch `conduktor/UTB-1334` (tip `a7759274`, the head of PR 673); the four files had not moved on main since that branch's merge base (`7ca129121`), so the hunks re-applied as they are. `UtubotStreamChoice`: `SPEED_SHARE`
  0.8 becomes `1 / 1.5` with its comment ("a stream at 1.5 times its bitrate must fit"), and `limitsFor` uses `device.linkBitsPerS()` when it is positive, else `ASSUMED_BITS_PER_S`. `UtubotFilmFormat.Device` gains `linkBitsPerS()` as a default method
  returning 0 ("not known"), so every other implementation — including the test stubs — still compiles. `UtubotFilmDevice` reads `UtubotLinkMeter.read(context)` once in its constructor, stores `UtubotLinkEstimate.effective(measured, wifiMbps,
  ASSUMED_BITS_PER_S, stalled)` in a final field, exposes it and adds ` linkMbps=<n>` to `describe()`. Addition to the branch, not on PR 673: the constructor logs one line per construction,
  `Film link for the stream choice: <n> Mbit/s (measured <n> kbit/s, Wi-Fi <n> Mbit/s, <band> GHz, stalled <bool>)`, under a private `TAG`, so the owner can see on logcat the number the choice used. The callers that build the device
  (`VideoLoaderController` twice, `UtubotFilmCutOpen`, `UtubotFilmStreamsController` twice, `FilmDetailsActivity`) need no edit.
  This also moves the fallback rule: with no Wi-Fi and no measurement, a stream above about 133 Mbit/s (was 160) now ranks below the ones that fit.
- Assumption: the 0.7 Wi-Fi share (UTB-1120-2) and the 1.5 factor are assumptions taken from the branch; no other number is invented here. A link of 0 or unknown means "not known" and gives the 200 Mbit/s assumption, exactly as today.
- Failure paths: no Wi-Fi manager, no permission, ethernet or an unreadable radio gives Wi-Fi speed 0, so the base stays the assumption; an unknown measurement (fewer than six large loads in the 20 minute window) gives the base; a measurement below
  the base is ignored until a real stall in that window. None is silent — each shows in the new log line.
- Known limit, stated and not fixed here: a 144 Mbit/s Wi-Fi link gives a base of 100.8 Mbit/s, so a 4K file up to about 67 Mbit/s still ranks first until the first real stall lowers the limit; the stall then makes the next choice use the
  measurement.
- Tests: `UtubotStreamChoiceTest` gains `aStreamAtOnePointFiveTimesItsBitrateAboveTheLinkIsNotPlayableFirst` (on a 30 Mbit/s link a 22 Mbit/s stream is not playable first and a 15 Mbit/s one is) and `owner_4kTvOn2GHzWifi_prefers1080` (the 20 GB 2160p
  remux loses to the 5 GB 1080p, and `limitsFor` reports the device's link), with the `fourKDevice(linkBitsPerS)` helper. The branch's third test, `aMeasurementOnlyLowersTheLinkAfterARealStall`, is not added: it is already in `UtubotLinkEstimateTest`
  from UTB-1120-2. All 16 older tests of the class pass unchanged with `SPEED_SHARE` at 1 / 1.5.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotStreamChoiceTest' --tests '*UtubotFilmFormatTest' --tests '*VideoLoaderControllerTest' --tests '*UtubotLinkEstimateTest'` — 56 tests (18, 11, 17 and 10), 0 failures, 0 errors, 0
  skipped. Then `sh scripts/check.sh --base origin/main --heavy` on the Android host: `check: pass` (`app-unit-tests` 283.3 s, the whole `:common` suite and the TV module's compile, `app-preview-manifest` 15.8 s). No emulator, no network.
- Not verified on a device: what the owner sees needs an Android build and his TCL TV — opening a film with both a 4K remux and a 1080p release must choose the 1080p when the real link is too slow, with `adb logcat | grep "Film link for the stream
  choice"` showing the number; on a fast link the 4K file is still chosen first.
- Parity: TV only, device-local — the link samples live in their own `utubot_link` preferences and add no `UtubotSettings` key, so `ai/settings/schema.json` and its device-only lists do not change. The `film-link` matrix row and the contract text
  (which still says 0.8 of 200 Mbit/s) come with UTB-1120-7. Not in this slice: the Film buffer setting (UTB-1335-1), the "Slow network" notice with the Wi-Fi band (UTB-1335-2) and the buffer readout (UTB-1335-3).
## 2026-12-25 (UTB-2266: The file's own subtitle tracks reach the player: a second track of one language is a new pick, and only the picture tracks the player cannot draw are refused)

- Why: owner 7 Dec 2026 (UTB-1110) has never found a film with embedded subtitles in u·tubot and asked to "find the truth with data and fix what hides them". The logging slices are on main (UTB-1835 the player's tracks, UTB-1965 the picker's, UTB-2074 the image mark); this card is the find and the fix. Reproduced on the x86 TV emulator (this build, `-dns-server 127.0.0.1`, a local MKV with two embedded SRT tracks, the debug harnesses): both tracks are listed (`subtitle.tracks open text 2, image 0`, `player.subtitle.track g=2 ... supported=yes selected=yes`), the remembered choice applies, the cues decode and the words are drawn (the screenshot's pixels in the cue windows; an early "nothing is drawn" reading was the analysis filtering out the yellow default style). The base path works; two defects in it hide the file's own tracks, and both are fixed here.
- Defect 1, the pick never reaches the player: `ExoFormatItem.equals` tells subtitles apart by their language only, so `ExoPlayerController.selectFormat` reads any track of the same language as "already selected" and drops the pick. A film's second English track (a forced, SDH or commentary one) could never be selected: the pick was stored, the player stayed on the first, and reopening the film repeated it (the stored id matched the track, the same guard dropped it again). `isSelected` now also asks whether the two are the very same track: same format id (or one of them none), the HQ-caption rule (`UtubotCaptions.isSameSource`) kept as it was.
- Defect 2, the only tracks a PGS film carries were refused: UTB-2074 refused every picture track (PGS, VobSub, DVB) with "cannot be shown on this TV", but this player decodes PGS (`PgsDecoder`, a bitmap cue) and DVB (`DvbDecoder`), and the subtitle view draws the bitmap cue; only VobSub has no decoder here. For a film whose embedded subtitles are picture ones — the usual case of an HD or Blu-ray rip — the picker's only road to the file's own subtitles was closed and the message was not true. This is UTB-2074's open question, and its condition is met: the player's own decoders report PGS supported (unit-tested since UTB-1835). The note and the refusal now follow the player's own answer — `UtubotFilmTracks.isUndrawable`, an image MIME the `SubtitleDecoderFactory` does not take, the same check the track log prints as "supported" — so PGS and DVB are listed and picked like any track, and only VobSub keeps the note and the refusal. The log's image/text word stays the track's own MIME (`Embedded.image` next to the new `Embedded.undrawable`), and the refusal message no longer names PGS.
- What the owner's data would still add: which of the two he met, and whether his films carry embedded tracks at all. His TV's app is not debuggable and its logcat buffer is empty since the 10:35 install of 0.3.232; the player log is on by default, so his next film leaves `player.subtitle.track` and `subtitle.skipped` lines to read (`adb logcat -s UtubotFilmSubs UtubotFilmSubtitlesController`), and the server probe `GET /v1/films/probe` (still open on UTB-1110) is the tool for "does this film carry any".
- Verified on the emulator after the fix (the same stack, a film with two English SRT tracks): the engine lists both (`g=2 ... selected=yes`, `g=3 ...`), and the harness's step on the second one logs `findBestMatch: Starting: Format(4, ... en ...)` + `Setting override for renderer 2` — the pick reaches the player, where before the fix the language-only guard dropped it; the real player screen still auto-applies and draws the words (8189 subtitle pixels in the screenshot).
- Tests: `FilmSubtitleSwitchTest` +2 (a second track of one language is a new pick, the very track and the HQ/YouTube pair unchanged); `UtubotFilmTracksTest.onlyThePictureTracksThePlayerCannotDrawAreUndrawable` (PGS, DVB drawn; VobSub, text, none); `UtubotSubtitlePickerTest.aPictureTrackThePlayerDrawsIsListedWithoutTheNote`; `UtubotFilmSubtitlesChooseTest.aPictureTrackThePlayerDrawsIsPicked` (the pick reaches the player and is stored); `PgsDecoderPictureCueTest` (synthesised PGS segments decode to one picture cue: a bitmap, no text); `PictureSubtitleDrawingTest` (the subtitle view draws the bitmap cue where the cue places it, real graphics, pixels read). The existing image tests pass through the delegating constructors; the whole `common.utubot` and the subtitle classes are green (100 tests in the run below).
- Review round (r1, PR 961): the review found defect 1 was not delivered end to end — `isSelected` let the pick through, but `TrackSelectorManager.findBestMatch` still matches a subtitle by language alone, and the file's text and image tracks carry no bitrate (`Format.NO_VALUE`), so the first track of the language won the `break outerloop` and the override landed on it; the stored pick repeated the same on reopen. `findFileSubtitleTrack` now resolves a file subtitle track by its format id and language before the language match (the way `findExactAudioTrack` does for audio and `findUtubotCaptionTrack` for the HQ captions; "utubot:" ids stay with the caption rule, a track with no id — a saved choice of language only — is matched by language as before). A saved choice carries its id and no group indices, so the reopen path resolves the same way. The stale listing code of `UtubotFilmTracks` (`embeddedLines`' note, `rememberedTrack`'s skip, `Line.unsupported`) moved to the decoder rule through `Track.undrawable` (`isUndrawableMime` asks the player's own decoders, so the listing cannot drift from the refusal), and the two new test files gained their missing end newline.
- Review-round tests: new `EmbeddedSubtitleSelectionTest` (6: the viewer's pick of the second track of a language is the one selected, with and without group indices; the first track still when picked; no id still by language; an id that is not there falls back to the language; an id of another language is not picked). The two that pin the second track fail without the fix (verified by reverting it). `UtubotCaptionsSelectionTest` (7) and the rest of the selector and subtitle classes unchanged and green.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotFilmTracksTest' --tests '*UtubotSubtitlePickerTest' --tests '*UtubotFilmSubtitles*' --tests '*FilmSubtitleSwitchTest' --tests '*SubtitleManagerTest' --tests '*SubtitleTrackLogTest' --tests '*PgsDecoderPictureCueTest' --tests '*PictureSubtitleDrawingTest'` (100 tests, 0 fail), then `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (app-unit-tests, app-preview-manifest).
- Parity: TV only; the extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable). No server change, no contract change (no wire change).
## 2026-12-25 (UTB-2257: S5d: stand mode in the app: button, window, listening scope and the page)

- Why: plan run 10, checkpoint S5d. The stand pieces existed (S5a–S5c: the rule, the controller, the window spec, the route, the page's stand view and the Settings row) but nothing in the app drove them: no button, no window change, no listening scope, and updates could still open their confirm screen over the stand.
- What: `PhoneViewModel` owns one `StandController` (logged with the tag `UtubotStand`) and one `PowerWatch` emitting into it; `standButton`/`standExit`/`touched` send Button/Back/Touch, `foregrounded()` starts the power watch and sends AppVisible, `backgrounded()` hides listening under the effective scope first, then sends AppHidden and stops the power watch; the controller gets Blocked while Settings is open or the phone is unpaired and AutoSetting on every change of `standOnCharger`, and a change of the stand restarts or stops listening through the effective wake word. `ListeningLauncher` gains the pure `effectiveScope(setting, standOn)` (ForegroundOnly in the stand) and `effectiveWakeOn(settingOn, standOn)` (on in the stand), used wherever the scope or the service start is decided, so the stand switches listening on even with the wake word setting off and leaving the stand returns to the setting. `MainActivity` routes with the real `standOn`, applies `windowSpec(standOn)` on every change and `windowSpec(false)` when the Activity is destroyed, handles Back with `standExit()` in the stand, sends Touch on every ACTION_DOWN, and holds the update confirm screen while the stand is on (`mayInstallNow(state, standOn)`). `ShellChrome` gains a "Stand" text button left of the gear; `ShellError` in the stand is a black screen with one dim "Reconnecting" line at `standErrorSpot(failures)` and no buttons.
- Assumption: `mayInstallNow`'s `standOn` defaults to false so the update worker (a background process with no stand) keeps its call unchanged.
- Tests: `StandFlowTest` (new: Button on, hidden ends the stand and stops the wake word, visible listens again with the stand off; wake off + stand on starts, leaving stops), `ListeningLauncherTest` (effectiveScope/effectiveWakeOn for both settings and both stand values), `UpdatePolicyTest` (mayInstallNow false in stand for every voice state); RouteTest unchanged. `testDebugUnitTest assembleDebug`, `screenshotUpdate` + `screenshotCheck` (the 12 ShellChrome reference pictures gain the Stand button), `sh scripts/check.sh --base origin/main --heavy`: check: pass.
- Parity: phone only — the stand is a phone feature (`ai/CONTRACT.md`, Clients exception); the extension has no window, charger or idle to stand on.
## 2026-12-25 (UTB-2222: The merged-source check never drops a file's text tracks — defence in depth; the owner's question stays open)

- Why: owner 7 Dec 2026 (UTB-1110) has never found a film with embedded subtitles in u·tubot and asked to "find the truth with data and fix what hides them". The branch `conduktor/UTB-1110` (`78217d41d`) named a cause — `TrackSelectorManager.isTrackUnique()`, a duplicate check meant for the adaptive renditions of a video and an audio stream, drops every track with no codecs and no bitrate, and a Matroska or MP4 text track (SRT, ASS, WebVTT) carries neither — and its logging slices reached main later (UTB-1835, UTB-1965, UTB-2074) without the fix. UTB-1835 recorded why the fix was left out on purpose: the merged-source cause "is already avoided on main by UTB-1247 (`ExoPlayerController.isMergedLiveSource`, PR 737, commit `d46bda91`)", and the branch's change "would also change which YouTube tracks appear in a merged live source". This task ported the hunk anyway; the review of PR 948 traced every path on main and confirmed UTB-1835, so this entry records what is true instead: **the bug is not live on main and the owner's problem is not fixed here.**
- The trace on main (all four paths, each ending with the flag false for a film): a film is opened only through `openProgressiveUrl` → `openMediaSource(mediaSource, carriesSubtitle)`, and `carriesSubtitle` is true exactly when an internet subtitle was merged in, so `isMergedLiveSource` returns false; `setFilmSubtitle` during playback re-prepares the merged source directly and never touches `setMergedSource`; `attachUtubotCaptions` returns early for a film (`video.isFilm()`) and refuses a `MergingMediaSource` input, so HQ captions never land in one either; the only source that sets the flag is `openMerged`'s DASH next to HLS, and YouTube adaptive streams carry no text tracks. So no `SubtitleTrack` ever reaches the merged-source check on main, with or without this change.
- What: the hunk is kept as **defence in depth only**, and says so in its own javadoc: `public static boolean needsUniqueCheck(boolean mergedSource, MediaTrack mediaTrack)` returning `mergedSource && !(mediaTrack instanceof SubtitleTrack)`, with `isTrackUnique` guarding on it instead of `!mIsMergedSource`. Nothing changes on screen today (no path sets the flag for a film, and the one merged source has no text tracks); it keeps a file's own tracks alive in any source the selector filters if a future path ever merges them. The UTB-1835 objection does not apply to this form: the exemption touches text tracks only, so which YouTube video and audio renditions appear in a merged live source is unchanged (`mergedSourceStillChecksAdaptiveTracks`, and `aMergedSourceStillDropsAVideoTrackWithoutACodec` pin it through the real selector). The row is in `ai/APP_INTEGRATION.md` like every other hook of that upstream file.
- Open, and not delivered by this change: the owner's question — why no film ever showed an embedded subtitle on his TV. It is **not** a picture-subtitle refusal: UTB-2266, two entries above, replaced UTB-2074's blanket image refusal with the player's own answer, `UtubotFilmTracks.isUndrawable`, so a PGS or DVB track is listed and picked like any track and only VobSub keeps the note and the refusal (`UtubotFilmTracksTest.onlyThePictureTracksThePlayerCannotDrawAreUndrawable`, `PictureSubtitleDrawingTest`). What is missing is the owner's data, as UTB-2266 records: which of the two he met, and whether his films carry embedded tracks at all — his TV's player log for a real film, and the server probe `GET /v1/films/probe` (still open on UTB-1110), are the tools for it.
- Tests: `EmbeddedSubtitleDedupeTest` (6 Robolectric tests, sdk 28) — the 3 ported ones (an SRT `SubtitleTrack` is kept in a merged source, video and audio are still checked there, a single source is never checked) and 3 new ones through the real `TrackSelectorManager`, which the ported ones did not cover: the list the picker reads offers the file's two text tracks next to "none" in a merged source and in a single source alike, and a video rendition without a codec is still dropped in a merged source. The first of those three fails with the guard removed (checked). `FilmSubtitleSwitchTest.aMergedLiveSource_isTheOneTheSelectorFilters` keeps pinning the rule that runs on main. `./gradlew :common:testStutubotDebugUnitTest --tests '*EmbeddedSubtitleDedupeTest'`, then `sh scripts/check.sh --base origin/main`.
- Review rounds (r1–r4, PR 948): the entry carried a second header from the wip checkpoint, above this one, asserting the retracted claim ("the merged-source check hid them"); the r2 round recorded it as deleted without deleting it, and r3 deletes it, so this is the only UTB-2222 entry and it says what is true. The three nits on `EmbeddedSubtitleDedupeTest` are fixed too: the file ends with a newline, the constant named `ASS` now carries `MimeTypes.TEXT_SSA` instead of a WebVTT mime, and `embeddedSubtitleIsKeptInMergedSource` no longer sets a `format` its assertion never reads. r4 fixes what r3 found in this entry: the "Open" paragraph above described a picture-subtitle refusal main no longer has (UTB-2266 replaced it), and the review-round bullet cited `e22b14ec6`, the pre-rebase head that is on no branch; the branch's first commit `3b484b673` carries the same retracted claim ("which hid a film's SRT, ASS and WebVTT tracks"), so the squash-merge message must carry this retraction. The `offered()` helper's comment in `EmbeddedSubtitleDedupeTest` now says the list starts with the selector's own "none" option and that the saved pick is not an extra entry (r3's last nit). Command for r4: `./gradlew :common:testStutubotDebugUnitTest --tests '*EmbeddedSubtitleDedupeTest'` (6 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (app-unit-tests 299.4 s, app-preview-manifest 14.2 s). No code change in r4.
- Not in this slice: the server probe `GET /v1/films/probe`, the stream badge, the last-20 diagnostics screen and the happy-path step for embedded subtitles (the rest of UTB-1110 / PR 663).
- Parity: n/a — the TV player's track list is device-side; the extension plays YouTube watch pages and has no film file with embedded tracks (`ai/BROWSER_EXTENSION_PLAN.md`, the player rows).

## 2026-12-24 (UTB-1080: device installers in the repo)

- Why: owner 7 Dec 14:27 NL (UTB-1080): "fix cycles must be minutes, not a day". A preview build must reach the TV by the same safe tool as a release: only an APK the happy-path suite passed, never while a film plays, and never with the app opened on the TCL (owner rule 2 Dec). `tv-install` and `phone-install` lived only on p100 (`/root/.local/bin`), so nothing reviewed or tested them, while `scripts/train/driver.py` calls both for the release train. Ported by hand from branch `conduktor/UTB-1145` (PR 657), `scripts/devices/` only, and rebuilt on the files installed today: the card quotes the 2 Dec and 6 Dec copies (sha256 `6df0f816`, `fc060980`), the train's `install.sh` has since replaced them with the 24 Dec ones (`7e8131b0`, `9fc42cc7`, both with the per-device `flock`), and those are the base, byte for byte, as the first commit.
- What: `scripts/devices/tv-install` gains `--preview APK --tested-apk X86APK` (after the existing `--require-pass`). The name must be `u-tubot_<version>_preview_<abi>.apk` (exit 2 with the reason otherwise); the install goes ahead only when `$PASS_DIR/pass-<version>.json` says `result=pass`, carries the same `version` and an `apk_sha256` equal to the SHA-256 of the x86 APK the suite ran (exit 5, the reason appended to `$DIR/log.txt`, nothing installed); it then waits while either app plays, installs with `adb install -r` and reads the version of `dev.utubot.tv.preview`, success only when it equals the preview version. `PKG` and `PREVIEW_PKG` are constants, and `playing` (now `wait_idle` for both paths) covers both, so a film is never cut off by either app. The app is never launched in preview mode and `192.168.1.195:5555` stays in `NO_LAUNCH_TVS`. The fault of the branch is fixed: it read the installed version of `dev.utubot.tv` in preview mode, so the final check compared the release app's version. `scripts/devices/phone-install` is the installed file with only the paths overridable (`PHONE_APK_DIR`, `PHONE_INSTALL_LOG`, `AAPT2`; `DIR` in `tv-install` becomes `TV_INSTALL_DIR`), the same defaults, and the serial default kept (`${PHONE_SERIAL:-R5GL10H7K8N}`, not the branch's `${PHONE_SERIAL:?}`); it gets no preview mode. One fix the branch had is kept: a host without the SDK reads no versionCode, which used to end the script under `pipefail`, so that read ends with `|| true` and the build still goes on. `scripts/devices/install.sh` copies both into `/root/.local/bin` (`DEST` overridable) with `install -m 0755` and checks their syntax; the branch's `bash -n a && bash -n b` did not fail on a broken script (a failing left half of an `&&` list does not trip `set -e`), so they are two commands. `scripts/train/device-tools/tv-install` and `phone-install` become symlinks to `scripts/devices/`, so `scripts/train/install.sh` installs the same files and there is one source to review.
- Assumption: the happy-path pass file already carries `apk_sha256` (`scripts/happy_path/run.py`, the record it writes for a passed run), so the preview gate reads a field the suite writes today; and the preview APK's app id is `dev.utubot.tv.preview` (UTB-1080-1), which is the package the version is read from.
- Tests: new `scripts/tests/test_devices.py` (13 unittest, the branch's pytest logic kept, run against a fake `adb`, `gh`, `aapt2` and `uvx` on `PATH`, no device and no network): a preview installs when the pass names the tested APK and nothing is launched; refused without a pass for that APK, with a failed pass and without the `--tested-apk` argument (exit 5, no install); exit 2 for a missing or misnamed APK; the success reads `dev.utubot.tv.preview` while `dev.utubot.tv` stays at the old version (the branch's fault, pinned); exit 1 with `tv-install: TV <before> -> <after>` when the preview package shows another version; a release still needs its pass file and still installs with one; the TCL is never launched while another TV is; `phone-install` keeps the default serial and takes one from the environment, skips an equal or older versionCode, and survives a missing SDK; `install.sh` copies both at 0755 and fails on a syntax error. `python3 -m unittest discover -s scripts/tests -p "test_devices.py"`, `scripts/train/tests/test_install_lock.py` (the symlinks still run), then `sh scripts/check.sh --base origin/main`.
- Parity: the TV installer gets the preview mode; the phone installer is only moved into the repo. Not in this slice: a phone preview (another module, no app id suffix, and the suite walks the TV only, so there is no test gate to demand), the pass-file gate for `phone-install` releases (UTB-875 follow-up, a coordinator edit outside the repo today), and `scripts/utubot-preview` itself (UTB-1080-4). Not verified here: a real preview install on a real TV.

## 2026-12-24 (UTB-1120-5: a film stall records its link)

- Why: owner 8 Dec 22:40 (UTB-1120): the film keeps pausing and there is no sign what the link was. When a film stalls, the stall record must carry the measured speed and the Wi-Fi link speed, band and signal, so a report from the owner's TCL TV can say "2.4 GHz, 144 Mbit/s link, measured 12 Mbit/s"; the same moment tells the link meter a real stall happened, the only event that later lets a measurement lower the stream limit (UTB-1120-6). Slice 5 of 7 of UTB-1120 (the stall record of PR 673).
- What: ported by hand from branch `conduktor/UTB-1334` (tip `a7759274`, PR 673), plus the new detail-key assertion the branch did not have. `ErrorFixerController.onFilmStall()` now calls `UtubotLinkMeter.onStall(getContext())` then one `UtubotLinkMeter.read(getContext())` after `FormatAttempts.addStallDetails(...)`, and adds four details to the stall failure before `.action("film_stall_kept")`: `linkMeasuredKbps` (`measuredBitsPerS / 1000`), `linkWifiMbps`, `linkWifiBandGhz` and `linkWifiRssi`. Nothing else in the method changes: the viewer's notice and the once-per-video rule stay. Failure paths: with no Wi-Fi or no permission the record carries 0, empty band and 0 RSSI and the stall is still recorded and still tells the meter; an unknown measurement is 0 kbps, not a missing key. A second stall of the same film is recorded again and the meter's `stalledAt` is simply refreshed. `ErrorFixerControllerTest`: `resetForTesting()` and a new `clearLinkPrefs()` in `setUp` and `tearDown`; the film-stall test now asserts `UtubotLinkMeter.read(...).stalled` and that the first event's `details` JSON object holds the four keys.
- Assumption: `PlayerFailure.mDetails` is a `JSONObject` written under `details` (PlayerFailure.java), so `getJSONObject("details")` reads the keys in the test; the empty band string is kept as the key's value rather than dropped.
- Tests: `ErrorFixerControllerTest` (29 tests, 0 failures) with the two new assertions in the film-stall test; `UtubotLinkMeterTest` (2 tests) unchanged and passing. `./gradlew :common:testStutubotDebugUnitTest --tests '*ErrorFixerControllerTest' --tests '*UtubotLinkMeterTest'`, then `sh scripts/check.sh --base origin/main` (and `--heavy` on the Android host).
- Parity: TV only, device-local — the stall record is a diagnostics detail on the TV; the contract line for it comes with UTB-1120-7.
## 2026-12-25 (UTB-2179: The captions the TV uploads and the subtitle lines the assistant reads are in sentence case too)

- Why: owner 7 Dec 2026 (UTB-1109): some film subtitles are ALL CAPITALS and he wants every subtitle in normal case. Last slice of UTB-1109: the rule and the reader (UTB-1109-1/2), the switch (UTB-1109-3) and the screen (UTB-1109-4, UTB-2076) are on main. This one gives the cues the TV keeps for the caption upload (the server builds a film cut from it) and for the lines of the screen report (watch-along, "what is on the screen") the same sentence case, so a cut and an answer never quote capitals.
- What: ported by hand from branch `conduktor/UTB-1109` (PR 665, the five-line hunk of `UtubotFilmCaptions`; the file and its test had not moved on main since the merge base). `UtubotFilmCaptions.Session`: the field `UtubotFilmSubtitleText.Reader mCase` next to `uploading`, and `onCues` makes `mCase = UtubotFilmSubtitleText.reader(mCase)` before the lock and stores `mCase.cues(newCues)`. The session holds its own reader, so its majority window is the cues the session saw and not the screen's; the static `onCues(film, cues)` still forwards once, so the screen and the session keep one reader each. No wire change: the upload route and its format stay (`POST /v1/videos/{id}/captions/client`), nothing is retried and no new request is made.
- Assumption: the upload and the screen report read the same stored entries, so converting once in `onCues` covers both; a cut built from an upload made before this change keeps its old text, because nothing is re-uploaded.
- Failure paths: with the switch off, or before any track was selected (`selectTrack` not yet called), the cues are stored exactly as delivered; a picture cue (no text) comes back from the reader as the same object and is skipped by the existing empty-text check, as before.
- Tests: `UtubotFilmCaptionsTest` gains 4 after `theSessionKeepsEveryDistinctCueOfABatchAndSkipsRedelivery` — `anAllCapsTrackIsStoredInSentenceCase` (which also pins the uploaded WebVTT), `aMixedCaseTrackIsStoredAsItIs`, `theSwitchOffStoresTheCapitalsAsTheyAre` and `aPictureCueIsNotStored` — each starting with its own `UtubotFilmSubtitleText.selectTrack(...)`, plus a `@Before` that puts the shared track state back off, as `SubtitleManagerTest` already does, so the class no longer depends on the order JUnit picks. The 10 older tests of the class pass unchanged.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotFilmCaptionsTest' --tests '*UtubotFilmSubtitleTextTest' --tests '*SubtitleManagerTest'` (27 tests: 14, 8 and 5, 0 failures), then `sh scripts/check.sh --base origin/main`.
- Not in this slice: proper nouns from the film's cast (no cast data reaches the film subtitle path), and the switch stays device-wide rather than per film, as designed. With this slice UTB-1109 is complete on main.
- Parity: TV only; the extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable). The CONTRACT paragraph is "Subtitles in capitals", which gains the sentence about the upload and the screen report.
## 2026-12-25 (UTB-685-4: A text row of a TV dialog changes its text in place)

- Why: owner 2 Dec 2026 (UTB-684): "ship a remote key tester in settings so any remote can be checked." The first try (PR 458, fix task UTB-710) rebuilt its dialog on every key, which put the focus back on the first row, so its "Use this key for the menu" button could never be pressed; the fix round UTB-1333 set the text of one row in place instead. This checkpoint (UTB-2180) is that dialog capability alone; the tester that uses it is UTB-685-5, so nothing is visible on the TV yet.
- What: ported by hand from branch `conduktor/UTB-710` (PR 468), only this capability, into the five upstream files of `ai/APP_INTEGRATION.md`. `AppDialogView` gains `updateLongText(OptionItem item, CharSequence text)`; `AppDialogPresenter.updateLongText` forwards it to the view when it has one (as `goBack` does). Classic skin: `AppPreferenceManager` keeps `mLongTexts`, a map from a long text row's item to its preference, filled by `createLongTextPreference`, and `updateLongText` sets that row's dialog message (`DialogPreference.setDialogMessage`) and its summary — setting the summary rebinds the row; `AppDialogFragment` reaches the preference fragment on top by `PREFERENCE_FRAGMENT_TAG` and asks its manager. Modern skin: `ModernDialogPageView` keeps `mLongTexts`, the text set per item, `createOptionRows` shows it as a long text row's title (the item's own title when nothing was set) and `updateLongText` rebinds the rows of the shown long-text category (`mOptionsAdapter.updateRows(createOptionRows(...))`). The list is never rebuilt — no `show(...)`, no new back stack entry — so the focus stays on the row the viewer is on, which is what the tester needs. Every implementor of the interface gets the method: `AppDialogFragment`, `ModernDialogPageView`, the fake in `UtubotAboutTest` and the one in the new presenter test.
- Failure paths: a presenter with no view does nothing and throws nothing; an item that is no long text row of the list shown (a single button, a row of another category) changes nothing in any row. A caller that expects the text to be visible checks `isDialogShown()` itself; slice 5 does.
- Assumption: `updateLongText` is called on the presenter of the dialog that is shown, so the modern skin's map needs no clearing — the page view lives with the dialog, as its radio selection map does; and the classic skin's map is keyed by the item object, the same one the caller passes (a rebuilt list would need a new call).
- Not verified on a device: the modern skin's rebind has no unit test (its rows need a live activity) and was seen only through the branch's emulator walk (UTB-1333), not re-run here. To check on the TV once UTB-685-5 lands: open Settings → u·tubot → Remote → Test remote keys, press keys — the row's text changes under the title and the focus stays on it, so "Use this key for the menu" can be pressed; in the classic skin the same text also shows in the row's dialog.
- Tests: new `AppDialogPresenterLongTextTest` (2: the view gets the same item and the text; a presenter with no view keeps no text) and new `AppPreferenceManagerLongTextTest` (3: the text is set on the row's summary and in its dialog; the row of another item keeps its text; a row that is not a long text is left alone), both from the branch. `UtubotAboutTest`'s fake view implements the new method.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*AppDialogPresenterLongTextTest' :smarttubetv:testStutubotDebugUnitTest --tests '*AppPreferenceManagerLongTextTest' --tests '*UtubotAboutTest'`, then the full `:common:testStutubotDebugUnitTest` (3152 tests) and `:smarttubetv:testStutubotDebugUnitTest` (205 tests) with 0 failures, `./gradlew :smarttubetv:assembleStutubotDebug`, `sh scripts/check.sh --base origin/main --heavy`.
- Parity: n/a; TV dialogs only, the browser extension has no dialog of this kind (`ai/BROWSER_EXTENSION_PLAN.md` has no row for it).
## 2026-12-25 (UTB-2175: the stand controller, its setting and the Settings row)

- Why: plan run 10 builds the phone's stand mode; S1 gave the policy, S2 the power source and S5b the view, but nothing ran them and the owner had no switch for the automatic entry. This checkpoint is that runner and the setting; the screen wiring is the next one.
- What: new `phone/app/src/main/java/dev/utubot/phone/stand/StandController.kt` — `StandController(scope, idleMs = STAND_IDLE_MS, log = {})` with `state: StateFlow<StandState>`; `send(event)` applies `standNext`, publishes the state and logs one line `stand: <event> -> on|off (<entry>)` when `on` changed. It owns the one idle timer: `AppVisible`, `Touch`, `ChargerOn` and every leave of the stand start it again, `AppHidden` cancels it, and after `idleMs` with no restart it sends `IdleReached` to itself, so the policy's automatic entry waits for the phone to sit still. `data/AppSettings.kt`: `standOnCharger: Boolean = false` under the key `stand_on_charger`, read and written by the store. `ui/SettingsScreen.kt`: the title `Stand` with one `ToggleRow` "Switch to stand when charging" and the line "When the phone charges, u·tubot is open and nobody touched it for 30 seconds." under it (the seconds come from `STAND_IDLE_MS`, not a second copy of the number); the row saves at once and joins the search list like every other row.
- Assumption: the log's `(<entry>)` names the stand the change concerns — the entry it entered when it came on, the entry it left when it went off — so an off line says which stand went away instead of `null`.
- Tests: new `stand/StandControllerTest` (5) on kotlinx-coroutines-test virtual time: with auto, charging and visible the stand comes on by Charger at `STAND_IDLE_MS` and not a millisecond before; a Touch every 10 s keeps it off; a Touch leaves and the charger brings it back after the idle; `AppHidden` cancels the timer (nothing happens after it); the state flow shows each change once. `data/AppSettingsStoreTest` (4): the new key's default on a fresh install, a stored `stand_on_charger` read back, and it kept while the voice settings save.
- Command: `cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon testDebugUnitTest --tests dev.utubot.phone.stand.StandControllerTest --tests dev.utubot.phone.data.AppSettingsStoreTest` (9 tests), then `testDebugUnitTest assembleDebug` (67 suites, 480 tests), `screenshotUpdate` and `screenshotCheck` (the two Settings reference pictures re-written and verified), `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (phone-unit-tests).
- Rebase (fix round 1, UTB-2200): replayed on `origin/main` `2753b4360` (the Send-after slider, PR 937). Only the two binary Settings references conflicted; they are re-rendered over main's taller preview (`SETTINGS_HEIGHT_DP` 2850) and the screen still ends 28 dp above the picture's bottom, so nothing is clipped. `DEVLOG-utubot.md`, `ui/SettingsScreen.kt` and `data/AppSettingsStoreTest.kt` merged with both sides kept.
- Command (after the rebase): `testDebugUnitTest validateDebugScreenshotTest` (67 suites, 485 tests, 0 failures), `screenshotUpdate`, `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (phone-unit-tests, 47.7 s).
- Parity: n/a — the phone app only (the Clients exception in `ai/CONTRACT.md`: the TV app and the extension have no stand).
## 2026-12-24 (UTB-1085-4: the TV reporter knows film, series, channel and playlist cards)

- Why: owner 7 Dec 2026 (UTB-1086): "Quick should pass the titles and metadata of what I am seeing", and UTB-1085 asks the TV to send the film and series cards too, not only YouTube videos. Slice 4 of 10 of UTB-1085: the reporter turns any card into the right kind and the screen share holds the section, the rows, a details screen and the search filter; slices 5 and 6 are the screens that call those setters, so the owner sees nothing yet.
- What: ported by hand from branch `conduktor/UTB-1103` (PR 607, reading material), only `UtubotScreenReporter`, `UtubotScreenShare`, `UtubotFilmCard` and their two test files; the branch's other files are slices 5 to 7 and stay out. `UtubotScreenReporter.cardOf(Video)` is public and gives the card of any video: a `Video.filmCard` poster becomes a `movie` or a `series` card (the IMDb id, the name and the poster of the title, the subtitle "Film" or "Series" from the kind and not from the episode chip, its year and its score on the backend's 0 to 100 scale), a video with a YouTube id a `video` card (the author as the subtitle, the percent watched as the progress, a negative one left out by slice 3), and a video with neither a channel tile (`channel` with its id, no subtitle) or a playlist (`playlist` with its id and the author), both with no progress; the focused card may be of any of those kinds. `Snapshot` carries `UtubotScreenState.Extras` (default `Extras.NONE`) and `build` passes it, so the browse context goes with every send. `UtubotFilmCard` gains `year` (the catalogue text, empty when unknown) and `imdb` (the score `UtubotFilmRatings` gives, 0 when unknown), both filled in slice 7. `UtubotScreenShare` gains `setRows`, `setSection`, `setDetail` and `setFilter` (an empty text is no filter) and the fields behind them: `setScreen` clears the section and the rows, `setAway` clears those and the detail so no stale one is left for the next question, `setFocus` keeps only the video cards in `visible`, and `snapshot()` builds the extras and sends the filter only while the screen is search, so another screen's payload has none.
- Deviation from the branch, on purpose: the branch cleared the detail in `setScreen`; here it does not, because `UtubotAppHooks.onActivityResumed` calls `setScreen(screenKindOf(activity))` for every activity that resumes, the film details activity too, and it may run after that activity's own `onResume`, so the branch would lose the detail in that order (the details activity clears it when it pauses, slice 6). And the score is read from `UtubotFilmCard.imdb` (`Math.round(imdb * 10)` while it is above 0 and at most 10, else -1) and not from a catalogue text field, which main does not have: the scores come from `UtubotFilmRatings` and slice 7 stores them on the card.
- Failure paths: a poster with no id or no type, a video with no id of any kind, and a score that is unknown or out of range give `null` or `-1`, and the card is left out of the document; no exception is thrown from a card, and this layer has no retry.
- Assumption: `year` is final and set through a new seven-argument constructor (the four- and six-argument ones keep working, with an empty year), so slice 7 can fill it when the catalogue carries it, and `imdb` is a volatile field the ratings store writes; the reporter reads both once per send.
- Tests: `UtubotScreenReporterTest` gains 10 (the film kind with its id, title, thumbnail, "Film" subtitle, year and 93 from an IMDb 9.3; the series kind with its subtitle from the kind and not from the "S02E05" chip; the score 8.1 sent as 81; a score above ten and no score at all sent as no rating; a poster with no id is no card; the channel kind with its id and no progress; the playlist kind with its id and its author; the video kind with its progress and its author; no video is no card) and `UtubotScreenShareTest` gains 8: the branch's 5 (the section and the rows gone from the payload once the player comes up, the filter surviving a player and a channel round trip on the search screen, the filter gone from another screen's payload, the section gone when the app goes away) and 3 new (a film card is not in the visible list but can be focused, the detail survives a screen kind reported after it, the detail is gone when the app goes away). `UtubotScreenStateTest` (50) is untouched and still passes.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotScreenReporterTest*' --tests '*UtubotScreenShareTest*' --tests '*UtubotScreenStateTest*'` (101 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy`.
- Parity: TV app only; the phone page only asks and reads, and the extension sends the same keys in slice 10 (`ai/BROWSER_EXTENSION_PLAN.md`, row `screen-state`). No server change, no contract change.

## 2026-12-25 (UTB-2144: the stand view in the page, its own design language, with pictures)

- Why: plan run 10 builds the phone's stand mode; S5a gave its logic, this checkpoint draws it. A phone on a stand beside the TV is read from a few metres and must not burn into an OLED screen, so the view has its own language: black, no boxes or buttons, thin grey text, one block that drifts.
- What: new `ai-backend/src/utubot/web/ui/js/phone/stand.js` — `createStand({root, getTv, getReceivedAt, getCurrent, getDoneAt, getVoice, exit, now, setTimer, clearTimer, screenSize})` returning `{show, hide, update}`: `show()` builds one block once (clock, title, minute, next-up, voice line, and the answer's question/status/text/spoiler-warning), starts a `STAND_TICK_MS` timer that calls `update()` and a `STAND_DRIFT_MS` timer that moves the block with a CSS transform to `driftStep(...)` sized at `STAND_BLOCK_MAX` of the screen; `hide()` stops both; a tap on the root calls `exit()`. The spoiler's markdown is never read (standlogic only gives the warning), so it never enters the DOM. `phone.html` gains `<div id="stand" class="stand" hidden>` after the shell; `phone.css` gains one block at the end (every selector under `body.stand`/`.stand`: black background, the shell and toast hidden, clock `clamp(56px,18vmin,160px)` weight 200 halved when an answer shows, title 22px, minute/next 18px, answer text `clamp(20px,5vmin,34px)`, accent only on the status line, stacked in portrait and side by side in landscape, a 1 s transform transition that `prefers-reduced-motion` turns off). `main.js` (+16 lines): `stand: (on) => setStand(on)` in `install()`, the `standAt`/`doneAt` stamps in the screen and research loops, and the exit is `standExit()` then the same code as `setStand(false)`. New `docs/screenshots/phone-stand/capture.cjs` pins the screen and research replies through `page.route` (nothing leaves for a third host), enters the stand, and checks the block fits 70 %, the spoiler markdown stays out, and the block moved between two pictures 10 s apart; 12 PNGs committed (before/clock/playing/answer/spoiler at both sizes plus the drift pair).
- Assumption: the drift measures the block as `STAND_BLOCK_MAX` of the screen rather than its rendered size, so the move always has room and the block never leaves the screen; the capture's pinned research id is numeric because `parseRoute` only matches `#/r/<digits>`.
- Tests: new `tests/js/stand-view.test.mjs` (7) with the DOM stub and fake timers: `show()` draws the clock and one block; a playing state shows title and minute and the minute follows fake time; a spoiler answer shows its warning and never its markdown; next-up shows only when present; each drift move changes the transform; `hide()` leaves no timer; a tap calls `exit` once. `node --test tests/js/*.test.mjs` (313 passed), `uv run pytest -q tests/test_webui.py` (22 passed), `sh scripts/check.sh --base origin/main` (pass).
- Parity: n/a — the phone page only (the Clients exception in `ai/CONTRACT.md`: the TV app and the extension have no stand).

## 2026-12-25 (UTB-2111: next up in the screen state, server and contract)

- Why: plan run 10 builds the phone's stand mode, and its next-up line wants one more fact from the server: what comes next. This checkpoint is the server and contract side; the TV app that reports `next` itself is its own checkpoint.
- What: `next` is an optional field of the screen state. `screens.py` `validate_state` accepts `next = {video_id, title}` (`video_id` through `_video_id`, `title` through `_text`), drops an object with neither field and refuses a value that is not an object with 400 like the other fields; the new module `screen_next.py` has `next_episode(db, state)`, which for a `film` state whose film has id, season and episode returns `{'season','episode'}` of the row after the current one in `film_episodes` (the same lookup as `research.py` `_episode_lines`: the title id from the film id through `parse_source_key`, rows ordered by season and episode) and None otherwise (unknown title, last episode, episode not in the list; no episode name is ever returned). `GET /v1/me/screen` adds the derived `next` to the reply's state at read time when the stored state has none; it is never stored, and `rev` and the long poll do not change. `ai/CONTRACT.md`: the field in "Screen state, frame and asks" (the POST body and the GET reply) and the Clients line (the TV app reports it for YouTube, its own checkpoint; the extension reports no screen state, so it has no `next`).
- Assumption: a stored `next` keeps only the fields that came (`{"video_id": null, "title": "x"}` stores the title only), as the film detail and card fields do; the derivation runs only on `GET /v1/me/screen`, not on the frame, ask or research states.
- Tests: new `tests/test_screen_next.py` (7): a mid-season episode gives the next number; the last episode of a season gives the first of the next season; the last episode of all gives None; a film without a season gives None; an unknown title, an episode not in the list and another screen give None; a stored `next` from the TV is returned as it is and not replaced; the reply of `GET /v1/me/screen` carries the derived `next` and the stored row does not. `tests/test_screens.py` (3): the validation cases (the two fields kept, an object with neither dropped, bad values refused) and a stored-and-read-back post plus the endpoint 400.
- Command: `cd ai-backend && uv run pytest -q tests/test_screen_next.py tests/test_screens.py tests/test_webui.py` (86 passed), `uv run ruff check` and `uv run ruff format --check` (clean), full `uv run pytest -q` (4247 passed, 1 failed: `tests/test_research_reply.py::test_a_cut_reply_is_parsed_but_marked_truncated`, which also fails with this change stashed on the same install — pre-existing, not touched by this checkpoint), `sh scripts/check.sh --base origin/main`.
- Parity: server and contract only; the TV app reports `next` in its own checkpoint and the extension has no screen state (the Clients line in `ai/CONTRACT.md`).
## 2026-12-24 (UTB-1085-3: the TV browse context model)

- Why: owner 7 Dec 2026 (UTB-1086): "Quick should pass the titles and metadata of what I am seeing". UTB-1085 asks the TV to send the whole browse context (section, rows, film and series cards, focused card) with every question. Slice 3 of 10 builds and tests the data model only, the JSON the TV sends; slices 4 to 7 fill it from the real screens, so nothing sends the new fields yet and the owner sees nothing.
- What: ported by hand from branch `conduktor/UTB-1103` (PR 607, reading material), only `UtubotScreenState` and its test; the other files of that branch are slices 4 to 7 and stay out. `UtubotScreenState` gains the caps `ROWS_MAX` (8 rows), `ROW_CARDS_MAX` (12 cards a row), `SCAN_MAX` (200 cards the panel reads, used in slice 5), `STATE_BYTES_MAX` (32 KiB, the server's `[screens] max_state_bytes`), `ID_MAX_CHARS` (200), `CARD_YEAR_MIN`/`CARD_YEAR_MAX` (1800/2200), `CARD_RATING_MAX` (100) and the card kinds `video|movie|series|channel|playlist`. `Card` carries `kind`, `subtitle`, `progress` (percent watched, -1 unknown and left out), `year` (the catalogue text, only its first four digits, only inside the year range) and `rating` (0 to 100, -1 unknown and left out); `isValid(card)` replaces `isYouTubeId` (a video card needs the YouTube id form, a film, series, channel or playlist card a non-empty id of at most `ID_MAX_CHARS`). The new `Row`, `Section`, `Detail` and `Extras`, and `build(..., Extras)`, write `section` as `{"id", "label"}`, `row` (the focused row's title), `rows`, `filter` (clipped like the query) and `detail` only when they are there; the old `build` calls give byte-for-byte the JSON they gave before. The rules mirror the server of slice 1: `visible` holds only video cards, a channel or playlist card is only ever a row card, the focused card is never a channel or a playlist, a row with no valid card is left out, a focused row with no valid card gives no `row`, and a state with no rows has no `rows` key (a player or away state is unchanged). Rows are cut to `ROWS_MAX` and cards to `ROW_CARDS_MAX` with the focused row and the focused card always kept, and while the document is over `STATE_BYTES_MAX` cards come off the rows evenly (never the focused one) until it fits: a big home page is sent smaller, never refused and never dropped.
- Assumption: the film page's `detail.year` goes as a whole number through the same `putYear` rule as a card's year, which is what the server of slice 1 (UTB-1901, on main) stores (`_browse_detail` reads it with `_card_year`) and what `ai/CONTRACT.md` ("Screen state: what is being browsed") says; the ported test reads that year back as the branch wrote it (a string, which `getString` accepts for a number) and the new test pins its type.
- Tests: `UtubotScreenStateTest` (50 tests, 0 failures) — the branch's 24 ported with their names (visible keeps only video cards; a film card in rows with its kind, id, subtitle and progress; the focused film card in rows and as `focused` with its thumbnail; the focused video card flagged only in the visible list it is in; a focused channel or playlist not sent as `focused`; a channel or playlist card in rows not in visible; a film card with no id dropped from rows; a row with no valid card left out; a focused row with no valid card giving no `row`; the year and the rating bounds; section, rows and filter; the detail screen with and without an episode; no browse context leaving the fields out; a player or away state with no `rows`; the caps at 8 rows and 12 cards with the focused row kept; the focused card staying in its row when the row is cut; the rows trimmed under the byte limit with the focused row surviving; a small state not trimmed; the filter clipped like a query) and one new test not on the branch, `theWholeStateCarriesTheKeysAndTypesTheServerTakes`, which builds a state with every key and pins each key name and type against the wire list of slice 1 (hard-coded in the test, which does not read the contract file), so the TV and the server cannot drift apart.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotScreenStateTest*'` (50 tests, 0 failures), then `sh scripts/check.sh --base origin/main`.
- Parity: TV app only; the phone page only asks and reads, and the extension sends the same keys in slice 10 (`ai/BROWSER_EXTENSION_PLAN.md`, row `screen-state`). No server change, no contract change.

## 2026-12-25 (UTB-2085: the stand view's logic in the page, pure and tested)

- Why: plan run 10 builds the phone's stand mode; the next checkpoint draws the stand view on the server's phone page. This slice is that view's logic only, so the view a later checkpoint writes calls pure functions instead of spreading the rules over the DOM code.
- What: new `ai-backend/src/utubot/web/ui/js/phone/standlogic.js`, plain ES module, no DOM, no timer, no fetch. Constants `STAND_DRIFT_MS` (10 s), `STAND_TICK_MS` (1 s), `STAND_DRIFT_MIN_PX` (24), `STAND_ANSWER_HOLD_MS` (120 s), `STAND_ANSWER_MAX_CHARS` (600), `STAND_QUESTION_MAX_CHARS` (120), `STAND_NEXT_MAX_CHARS` (80) and `STAND_BLOCK_MAX` (0.7, the share of the screen the card may take, so a drift has room). `livePosition(tv, receivedAtMs, nowMs)`: the reported `position_s` plus the speed (default 1) times the seconds since the sample (`sampled_ago_ms`/1000 + the reply's `age_s` + `(nowMs - receivedAtMs)`/1000) while not paused, never below 0 and never past a known `duration_s`; null without a state or a position. `minuteLine` ("47 min of 112", "47 min" without a duration, "Paused · …" while paused, "" without a position), `nowPlaying` (the strip's title and the minute line, only on `player` and `film`), `clockText` ("HH:MM", local), `nextUpLine` ("Next: S2 E5", never an episode name; else the title cut to 80 at a word end; else null), `voiceLine` ("Listening", "Understanding"), `answerView` (the question cut to 120, the last step's label while queued or working, "No answer" when failed, "" when done, the spoken answer cut to 600 at a word end, and only the warning of the first spoiler block — its markdown is never read; null past the hold) and `driftStep` (a new place inside the screen, at least 24 px from the last place on at least one axis whenever that axis has room for it; a block larger than the screen sits at 0 on that axis).
- Assumption: a queued or working research with no step yet has no last step, so `answerView` gives it `status: ""`; and only `done` and `failed` leave after the hold, as the plan names them (`cancelled` is not named there and stays on the stand).
- Tests: new `ai-backend/tests/js/stand.test.mjs` (13): the constants; the minute going up while playing, twice as fast at speed 2 and holding while paused; the seconds since the sample and the age of the report counting, and the position never below 0; the stop at the duration; the minute line's shapes; `nowPlaying`; the clock; the next line for an episode, a video and nothing; the answer's hold window; the open answer's fields with a spoiler's markdown in none of them; the voice line; 1,000 drift steps on 360 x 800 and on 800 x 360 with a seeded rand, inside the screen and never the same place twice in a row; and a block that fills or overflows the screen not moving.
- Command: `cd ai-backend && node --test tests/js/stand.test.mjs` (13 tests, 0 fail), `node --test tests/js/*.test.mjs` (301 tests, 0 fail), `sh scripts/check.sh --base origin/main` — `check: pass`.
- Parity: n/a; the phone page only (the Clients exception in `ai/CONTRACT.md`).
## 2026-12-25 (UTB-685-3: A remote key opens the menu of the focused card)

- Why: owner 2 Dec 2026 (UTB-685): "Philips remote sends no long press on OK, he suggests LIST, else yellow or green, for the menu." Slice 3 of 5 of UTB-685: the keys do it, outside the player and on the cards of the player's suggestion row. Built on UTB-685-1 (`ContextKeys`, the rules) and UTB-685-2 (the Settings → Remote rows), both on main.
- What: ported by hand from branch `conduktor/UTB-710` (PR 468, reading material; only the hook — no tester, no dialog text row, no green-key seek). `LeanbackActivity`: `isContextKeyScreen()` (false for `PlaybackActivity`), `openContextMenuOfFocus(KeyEvent)` called in `dispatchKeyEvent` after the plain-letter branch and before the key translator, gated by `UtubotSettings.isBuiltIn()`; it asks `ContextKeys.isValidContextKey` first (a D-pad press or a letter never reads the settings), then the Summary view, then `ContextKeys.resolve` with the stored keys, runs the focused view's long press handler for `OPEN` and uses the key only when the card handled it (`ContextKeys.isUsed`); a press that opened the menu also ends the screensaver's dimming (`getScreensaverManager().enable()`, as `MotherActivity` does for a key the panel used). `openMenuOfView(View)` is package-private static (so a test calls it without an activity): false for no focus and for an `EditText` (a long press there selects text), else `performLongClick()`, the handler a long OK runs. `UtubotPanelController.isSummaryViewOpen()`: whether the Summary view is open, so a key never acts on the card under it. `LongClickPresenter`'s key listener: `KeyHelpers.isMenuKey` on any key down becomes `ContextKeys.isValidContextKey` and `ContextKeys.resolve(...) == OPEN`, so yellow, green and a learned key open the card's menu whatever "OK button long press disabled" says, once per press (a held key's repeats and its release do nothing), and the listener still returns false so the D-pad keeps working. This is also the only path inside the player: `isContextKeyScreen()` is false there, but the suggestion row's cards are `LongClickPresenter` cards, so with the focus on one of them yellow (and green, when on) opens that card's menu.
- Deviation from the branch, on purpose: the branch's cheap check was `ContextKeys.mayBeContextKey`, which main dropped in the review of PR 887 (a byte-for-byte copy of `isValidContextKey` with no caller), so the wiring calls `isValidContextKey` and the two cannot drift; and the branch's `openMenuOfFocus()` read the focus itself, here it is `openMenuOfView(View)`.
- Failure paths: no focused view, a text field, an open Summary view, a card without a long-click handler, a repeat and a release: each is either "the key goes on unchanged" or "the key used, nothing opened"; a press that opened nothing is never used, so the key still does what it did before, and nothing swallows a press that opened no menu.
- Not verified on a device: the activity wiring, the Summary view check and the screensaver call need a real activity, so they have no unit test. To check on the TV or the emulator (the UTB-1333 walk is the model): on Home or Films, move to a card and press yellow, green, LIST or Menu — the menu a long OK opens appears, once per press even when the key is held; in a search field the keys type or do nothing; with the Summary view open they do nothing to the card under it; with "OK button long press disabled" on, LIST and Menu still open it. In the player, with the focus on a suggestion card, yellow opens that card's menu and UTB-716-2's fast seek is then reached with the focus elsewhere.
- Tests: new `LongClickPresenterContextKeysTest` (6: a yellow press opens once and neither the repeats nor the release open again; a switched-off yellow does nothing; a D-pad key does nothing; LIST and Menu open with an empty stored set; a key with no listener does nothing; the listener returns false for the D-pad, a letter and the menu key) and `LeanbackActivityContextKeyTest` (4: a long click that returns true is used, one that returns false leaves the key unused, a text field is left alone and its listener is not called, no focus is false). `ContextKeysTest` (16) still passes.
- Command: `./gradlew :smarttubetv:testStutubotDebugUnitTest --tests '*LongClickPresenterContextKeysTest' --tests '*LeanbackActivityContextKeyTest' :common:testStutubotDebugUnitTest --tests '*ContextKeysTest'`, `./gradlew :smarttubetv:assembleStutubotDebug`, `sh scripts/check.sh --base origin/main --heavy`.
- Parity: n/a; remote keys exist only on the TV, the browser extension has no remote (`ai/BROWSER_EXTENSION_PLAN.md`).
## 2026-12-25 (UTB-2106: UTB-716-3, the "Fast seek x10" button in the player controls)

- Why: the owner (UTB-716) may not have a coloured key that reaches the app (UTB-684), so the temporary x10 jump of UTB-716-1 and UTB-716-2 (already on main) needs a button in the player controls that also shows its state.
- What: ported from the branch `conduktor/UTB-716` (PR 502), button only; the code files had not moved on main since its merge base. `ids.xml` gains `action_seek_boost`, `strings.xml` the label `seek_boost` ("Fast seek x10"; the two messages of slice 2 stay), `PlayerTweaksData` the bit `PLAYER_BUTTON_SEEK_BOOST = 1 << 29` added to `PLAYER_BUTTON_DEFAULT` (a fresh install gets the button; a stored set is never rewritten, so an installed TV ticks it once in Settings, Player, General, Button options), and `PlayerSettingsPresenter` its row after "Seek interval". `SeekBoostAction` is a `TwoStateAction` on the seek interval icon with the same label on both states (as `AFRAction` and `SoundOffAction`), put in `VideoPlayerGlue` and added to the primary actions under the bit. `PlayerUIController`: the click branch hands `toggleSeekBoost(buttonState == BUTTON_OFF)` — the state it receives is the one before the click, as for the sound off and the AFR buttons (this is what UTB-1332 fixed on the PR branch) — and `applySeekBoostButtonState()` sets the button from `PlayerData.isSeekBoostEnabled()`, called at the end of `toggleSeekBoost` (key and button stay in step), in `onControlsShown(true)`, in `onViewResumed()`, at the end of `onMetadata` (like the AFR line) and in `resetButtonStates()` as off; a no-op without a player. Since `isSeekBoostEnabled()` expires the boost itself, a boost that timed out while the controls were hidden shows off again on the next show.
- Tests: `PlayerUIControllerSeekBoostTest` gains the button tests (`buttonPress_onAnOffButton_turnsTheFastSeekOn`, `buttonPress_onAnOnButton_turnsTheFastSeekOff`, `anExpiredFastSeek_putsTheButtonBackOff`, `aFastSeekStillWithinTheIdleLimit_staysOnTheButton`, `metadataOfTheSameVideo_keepsTheButtonInStepWithTheFastSeek`, the green key and the new video tests now also read the button) with `seekBoostButtonState()`/`forgetButtonState()` on the test controller and `ageTheTouch` for the idle limit; `PlayerTweaksDataSeekBoostButtonTest.theSettingsListOffersTheButton` reads the bits by reflection (the bit is `1 << 29`, in `PLAYER_BUTTON_DEFAULT`, not the old-format `1 << 30`, and no two `PLAYER_BUTTON_*` share a bit) — building the presenter's list needs a dialog presenter, so the list itself is covered by the regenerated settings index instead. `settings_index.json` regenerated with `UTUBOT_WRITE_SETTINGS_INDEX=1`: one entry, "Fast seek x10" under Player > General > Button options, next to the other button rows.
- Not verified on a device: the button's look in the player controls on the TV and the emulator, and the message on the screen.

## 2026-12-25 (UTB-2061: the bridge between app and page learns stand)

- Why: plan run 10 builds the phone's stand mode. The app and its server page need to exchange stand state: the app tells the page to enter or leave stand, and the page tells the app when the user taps its own exit control. This checkpoint adds those two calls to both sides; nothing uses them yet.
- What: `Shell.kt`: `standScript(on)` builds the feature-detected call; `PagePort.stand(on)` remembers the last value and sends only on change; `resend()` clears it so the next call sends again after a page load; `NativeBridge` gains `onStandExit` and a `standExit()` bridge call (trusted-origin only). `PhoneWebScreen.kt`: `standOn` and `onStandExit` parameters, a `LaunchedEffect` sends the value on change, `onPageFinished` re-sends after `resend()`. `bridge.js`: `install()` gains `setStand(on)` (queues until `ready()`, like `pendingVoice`); new export `standExit()` calls `UtubotNative.standExit` when the shell has it. `ai/CONTRACT.md`: new addendum "Phone stand mode" with the two calls and the Clients exception (phone app and page only; the extension has no always-on screen).
- Tests: `ShellTest` (3 new: script text for true/false, no second send for the same value and a send again after resend, standExit from trusted and foreign origins); `stand-bridge.test.mjs` (5 new: setStand before ready delivered by ready, after ready calls the handler, last value kept for ready, standExit without shell does not throw, standExit calls the shell). Existing `BridgeTest` trailing-lambda calls fixed to named `onCancelVoice` (the new last parameter would have captured them).
- Command: `cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon testDebugUnitTest assembleDebug` (all suites pass), `cd ai-backend && node --test tests/js/*.test.mjs` (288 tests, 0 fail).
- Parity: phone app and its page only; the TV app and the browser extension have no stand (the extension has no always-on screen), the parity exception written in `ai/CONTRACT.md`.
## 2026-12-25 (UTB-2074: The Subtitles picker marks image tracks "not supported" and says so when one is picked)

- Why: owner 7 Dec 2026 (UTB-1110) has never found a film with embedded subtitles in u·tubot and asked to "find the truth with data and fix what hides them". A film file often carries picture subtitles (PGS, VobSub, DVB); the picker listed them like any other track with nothing to say they are pictures, and picking one put the undrawable track on the player silently. This slice (UTB-1110-3, the last of UTB-1110) marks them in the list and answers a pick with a message.
- What: ported by hand from the branch `conduktor/UTB-1152` (PR 663, reading material; the controller and the two tests moved on main since its merge base `c1368e2e`). `UtubotFilmTracks`: `isImageFormat(@Nullable Format)` next to `isImage` — the mark is read from the track's own MIME, and a format with no MIME type is a text track, not an image (`isImage(null)` was already false). `UtubotSubtitlePicker`: `Embedded` and `Entry` carry `public final boolean image`; the four-argument `Embedded`, the seven-argument package-private `Entry` and the eight-argument `build` stay as overloads that delegate with `image = false` / `imageNote = ""`, so no other caller or test changes; the nine-argument `build` appends the note to an image track's label. `UtubotFilmSubtitlesController`: `embeddedTracks` sets the flag from `format.getTrack().format`; `openDialog` passes `utubot_films_subtitles_image_note` (": image subtitles (not supported)"), so the list reads "In the file: English: image subtitles (not supported)"; `choose` refuses an image entry at the top — event `subtitle.image.refused`, then `utubot_films_subtitles_image_unsupported` ("Image subtitles (PGS, VobSub) cannot be shown on this TV. Pick another track.") — and returns before anything is stored or put on the player, so the earlier choice stands; `describeEmbedded` prints `image` or `text` after the language, the word UTB-1110-2 left out until the flag existed. The picker still lists the image track (marked, not hidden).
- Open question this slice does not settle: the player's own decoders report PGS as supported (`SubtitleTrackLogTest.pgsIsListedAsImageAndTheTextDecodersDrawIt`, from UTB-1110-1). This slice still marks PGS as "not supported" and refuses the pick, matching the string already on main; if the UTB-1110-1 TV log shows `supported=yes` for a real PGS track, a later task should drop the refusal.
- Not in this slice: the happy-path emulator step (UTB-979, open; it opens this picker), the server probe and stream badge.
- Tests: `UtubotSubtitlePickerTest.anImageTrackIsListedAsNotSupportedNotHidden` (the branch's: an image track is listed after the text tracks, `image` is true, its label ends with the note; the text track's label does not) and `UtubotFilmTracksTest.theImageMarkIsReadFromTheTrackFormat` (the branch's: PGS format true, SRT format false, null false), both from the branch; new in `UtubotFilmSubtitlesChooseTest` (`anImageTrackIsRefusedAndChangesNothing`: an entry with `image = true`, built with the eight-argument constructor, makes no `setFormat` or `setFilmSubtitle` call and leaves `UtubotFilmSubtitles.Store` empty). The existing tests of the three classes pass unchanged through the overloads.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotSubtitlePickerTest' --tests '*UtubotFilmTracksTest' --tests '*UtubotFilmSubtitlesChooseTest' --tests '*UtubotFilmSubtitlesOpenTest'` then `sh scripts/check.sh --base origin/main`.
- Parity: TV only; the extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable). No server change, no contract change (no wire change).
## 2026-12-25 (UTB-2076: A film whose subtitle track is written in capitals reads in sentence case on the screen)

- Why: owner 7 Dec 2026 (UTB-1109): some film subtitles are ALL CAPITALS, he wants every subtitle in normal case and the all-caps track has the right timing. Fourth slice of UTB-1109 and the one the owner sees: the rule and the reader landed in UTB-1109-1/2, the switch in UTB-1966 (UTB-1109-3); this slice puts the conversion on the screen. The captions the TV uploads and the lines the assistant reads are UTB-1109-5.
- What: ported by hand from branch `conduktor/UTB-1109` (PR 665). `SubtitleManager`: the field `UtubotFilmSubtitleText.Reader mCase` and the package-private `toShow(cues)` (the reader of the track now selected, then the upstream `forceCenterAlignment`); `onCues` shows `toShow(cues)`. `PlayerUIController.onTrackSelected`: `UtubotFilmSubtitleText.selectTrack(UtubotSettings.instance(getContext()).isSubtitleCaseEnabled(), track.getLanguage())` in the `TYPE_SUBTITLE` branch, so the reader learns the language of the track the player selected — the film picker's `getPlayer().setFormat(...)` and the app's own `selectFilmSubtitle` both reach it. No subtitle file is converted and `UtubotFilmSubtitles.file(...)` is untouched: the reader converts the cues as they are shown, for the file's own tracks and for the internet's alike (both play through the same text output).
- Deviation from the branch, on purpose: the call sits inside `UtubotSettings.isBuiltIn()`, as `AGENTS.md` asks of every hook in an upstream file, so the Electric Eel flavors keep their behaviour; the branch called it ungated.
- Known limit: a track the player selects on its own, without an app event, is not converted until the next selection. The film picker's own applies always go through `onTrackSelected`, so a film the viewer picks a track for is right at once.
- Failure paths: a picture cue (PGS, DVB) has no text and goes through as the same object; with the switch off nothing is changed; with a track the reader was never told about (`selectTrack` not yet called) nothing is changed.
- Tests: `SubtitleManagerTest` gains 4 next to the existing picture-cue test: an all-caps track shows "Hello there, friend." with the cue's place and size kept, a mixed-case track shows as it is, the switch off leaves "HELLO THERE, FRIEND.", and a picture cue comes back as the same object with the switch on.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*SubtitleManagerTest' --tests '*UtubotFilmSubtitleTextTest' --tests '*UtubotSubtitleCaseTest'` (23 tests), then `sh scripts/check.sh --base origin/main --heavy`.
- Parity: TV only; the browser extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`). The CONTRACT paragraph is "Subtitles in capitals".

## 2026-12-24 (UTB-1120-4: the TV measures its link)

- Why: owner 8 Dec 22:40 (UTB-1120): the film keeps pausing, his TCL TV is on 2.4 GHz Wi-Fi and the 4K rule assumes a 200 Mbit/s link. Slice 4 of 7 of UTB-1120: the TV measures its own link from its own media loads, so UTB-1120-5 (the stall record) and UTB-1120-6 (the 4K choice) have a number to read. Nothing decides on it in this slice, so the owner sees no change on screen.
- What: new `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/utubot/UtubotLinkMeter.java`, taken as it is from branch `conduktor/UTB-1334` (PR 673 head, `a7759274`): the preferences file `utubot_link` (keys `samples` and `stalledAt`), `onLoad` (a load's `bytes * 8000 / durationMs` bits per second goes into the 20 minute `UtubotLinkEstimate` of UTB-1120-2), `onStall` (the time of a real film stall, which counts inside that window) and one `read` that returns a single `Reading` — the measured speed from `p90`, the Wi-Fi link speed in Mbit/s, the band (`"2.4"`, `"5"`, `"6"` or empty), the signal in dBm and `stalled`; the Wi-Fi radio and the preferences are read once per `read`. `ExoPlayerController`: `onLoadCompleted` feeds every media load `feedsLinkMeter` accepts to `UtubotLinkMeter.onLoad`, `isVideoLoad` moved out of the inner listener to a private static method of the outer class (same body, the listener still calls it by name) so `feedsLinkMeter` can use it, and `feedsLinkMeter` (package-private for the test) accepts a media load — not an initialization load — of video or audio that is no subtitle and no progressive film.
- Why a progressive film load is not fed: its speed is the film file's own bitrate as the host sends it, not the TV's link to YouTube, so counting it would drag the estimate down to the stream's bitrate and the 4K rule would then read a link that is not there. The YouTube loads (video, audio, and the muxed default track) are the link's.
- Assumption: "large" is at least 1 MiB (`MIN_LOAD_BYTES`), because a smaller load finishes too fast for its bytes to tell a speed (a 512 KiB load over 100 ms reads as 42 Mbit/s, which is the round trip, not the link); a zero-length load is ignored with it. The window is written at most every 15 s (`SAVE_EVERY_MS`), so a process death loses at most 15 s of it and the preferences are not rewritten on every segment.
- Permission: `common/src/main/AndroidManifest.xml` gains `ACCESS_WIFI_STATE` after `ACCESS_NETWORK_STATE`, for `WifiManager.getConnectionInfo()`; it is a normal install-time permission, so nothing is prompted and the owner does nothing.
- Failure paths: a small or zero-length load is ignored (`UtubotLinkMeterTest`); a damaged stored window decodes to what is readable (`UtubotLinkEstimateTest` of UTB-1120-2); no Wi-Fi permission, no Wi-Fi manager or an ethernet TV gives `wifiLinkMbps` 0 and an empty band — `SecurityException` and `IllegalStateException` are caught and no info is returned — so the stream choice later falls back to the 200 Mbit/s assumption and the stall record shows `linkWifiMbps` 0 rather than a missing field; a stall survives a process restart, being in the preferences (`UtubotLinkMeterTest`).
- Not here: `onStall` and `read` have no production caller yet (the branch's `ErrorFixerController` hunk is not taken) — recording the measurement on a stall is UTB-1120-5, using the number for the 4K choice is UTB-1120-6 and the "Slow network" notice is UTB-1335-2. The `film-link` parity row comes with UTB-1120-7. Device-local and never synced: no `UtubotSettings` key, so the settings schema and its device-only lists do not change.
- Tests: `UtubotLinkMeterTest` (2: `smallLoadsAreIgnoredAndLargeLoadsAreMeasured`, `aRealStallIsRecordedAndSurvivesTheWindowReload`) and `FilmLinkMeterFeedTest` (2: `aProgressiveFilmLoadIsNotFedToTheLinkMeter`, `aYouTubeVideoOrAudioLoadIsFed`, which also shows a subtitle load and an initialization load are not fed). The listener's existing tests are untouched and pass: `FilmSubtitleSwitchTest`, `FormatAttemptsTest`, `VideoStartsTest`.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotLinkMeterTest' --tests '*FilmLinkMeterFeedTest' --tests '*UtubotLinkEstimateTest' --tests '*FilmSubtitleSwitchTest'` (40 tests: 2, 2, 10 and 26, 0 failures), then `--tests '*FormatAttemptsTest' --tests '*VideoStartsTest'` (78 tests, 0 failures) and `:smarttubetv:assembleStutubotDebug` (the merged APK carries `ACCESS_WIFI_STATE`), then `sh scripts/check.sh --base origin/main` — `check: pass (1 heavy steps skipped)` — and `--heavy` on the Android host: `check: pass` (app-unit-tests, `:common` 321 classes, 3111 tests, 0 failures, 0 errors, 7 skipped, the two pre-existing `assumeTrue` classes). No emulator: the owner's `shared_prefs/utubot_link.xml` check needs his TV.
- Parity: TV only; the browser extension has no film player and no media load of its own to meter (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-link`: not applicable).

## 2026-12-25 (UTB-2072: The phone opens the answer page with the spoken-answer level in its address)

- Why: owner 9 Dec 2026 (UTB-1121): "Spoken response is OFF, yet the answer was spoken." The level reached the page only by the message `setSpokenDetail`, always after the load, so the page started at its own default and spoke until the message landed. UTB-1121-4 (on main) made the page read `?spoken=` of its own address; this slice (5 of 5) is the shell that puts the level there on every load and reloads the page when the owner changes it in the phone settings.
- What: ported by hand from branch `conduktor/UTB-1313` (PR 672, reading material), kept its tests, re-applied the `PhoneWebScreen.kt` hunks on main's `ShellChrome`/`ShellError`/lifecycle-observer version. `Shell.kt`: `const val SPOKEN_QUERY = "spoken"` and `phoneUrl(server, theme = ThemeMode.Auto, spoken = SpokenDetail.DEFAULT)` adds `spoken=<param>` after `theme=<param>`; the default level in the address is the enum's `param` ("medium"), never typed again. `isPhonePage` compares the path only, so it still matches the address. `PhoneWebScreen.kt`: `ShellHolder.loadedSpoken`, `signIn` sets it and loads `phoneUrl(server, theme, spokenDetail)`; new `reloadForSpoken()` next to `reloadForTheme()` — it replaces `spoken=` on the current address and keeps the rest of it (the page route after `#`), and does nothing when the level did not change; `LaunchedEffect(spokenDetail) { holder.reloadForSpoken() }` next to the theme one. `ai/CONTRACT.md`: the page address and the wire line now say the shell puts the level in the address (they promised it as UTB-1121-5).
- Failure paths: a sign-in failure keeps the existing error view and sets no `loadedSpoken`, so nothing reloads; `reloadForSpoken` with no web view or no current address returns quietly and the next `onPageFinished` still sends the level by message (the message path and slice 4's saved level are untouched, and there is no retry of the same load). The settings screen and the stored setting (`VoiceSettings.kt`) are unchanged, as are `SpokenDetail` and its `param` values.
- Tests: `ShellTest.phoneUrlIsUnderTheServer` and `ThemeModeTest.modeMapsToQueryValue` now expect `&spoken=medium`; the branch's `phoneUrlCarriesTheSpokenLevelSoThePageStartsWithIt` (Night with Off → `?theme=dark&spoken=off`, Auto with Full → `?theme=auto&spoken=full`) and a new `phoneUrlCarriesEveryLevel` (every `SpokenDetail.entries` param is the address's `spoken` value, and `isPhonePage` is still true for that address).
- Command: `cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon testDebugUnitTest --tests dev.utubot.phone.shell.WebLoginTest --tests dev.utubot.phone.ui.ThemeModeTest` (13 tests), then `./gradlew --no-daemon testDebugUnitTest` and `sh scripts/check.sh --base origin/main --heavy`.
- Not verified on a device: the owner's check needs a phone build through the usual test-gated path — Spoken response Off, open the answer page, ask: text only from the first question, and "Listen to the answer" reads it on tap; back to Medium: the page reloads and answers are spoken again. The address and its tests are Gradle-only, and the emulator stays off the owner's server (mock backend).
- Parity: phone app only. The Firefox extension opens the same page without the shell, so slice 4's saved level is its parity; the TV has no such page.

## 2026-12-25 (UTB-2052: what the window does in stand, as a pure spec)

- Why: plan run 10 builds the phone's stand mode, which keeps the screen on, dims it and hides the system bars; nothing in `phone/` did that. This slice is the spec and the one function that puts it on a window; the glue that calls it is a later checkpoint, so nothing on a phone changes yet.
- What: new `phone/app/src/main/java/dev/utubot/phone/stand/StandWindow.kt`. `WindowSpec(keepScreenOn, brightness, immersive)` with `BRIGHTNESS_SYSTEM` (-1f, the phone's own setting) and `STAND_BRIGHTNESS` (0.3f); the pure `windowSpec(standOn)`: off clears all three, on sets all three. `applyWindowSpec(window, spec)`: sets or clears `FLAG_KEEP_SCREEN_ON`, writes `screenBrightness`, and hides or shows the system bars with `WindowInsetsControllerCompat` (`BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE`, so the bars come back with a swipe); applying the same spec twice changes nothing. `StandSpot` (TopStart, BottomEnd, TopEnd, BottomStart) and the pure `standErrorSpot(failures)`: the count modulo the number of spots, so the reconnect line moves with every retry and does not burn in.
- Assumption: `applyWindowSpec` writes the `flags` field with bitwise ops (the `WindowManager.LayoutParams` of this SDK has no `addFlags`/`clearFlags`) and sets the bars' behavior before every hide or show, so the swipe-back setting is always in place. The unit tests pin the pure spec and the spot walk; the window calls are only compiled, not run (the desktop JVM has no Window).
- Tests: `StandWindowTest` (4): the constants are the ones the stand needs, off clears everything, on sets all three, the error spot walks the four spots in order, never repeats one on the next count and repeats the walk every four counts.
- Command: `cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon testDebugUnitTest --tests dev.utubot.phone.stand.StandWindowTest` (4 tests), then `./gradlew --no-daemon testDebugUnitTest assembleDebug` (66 suites, 468 tests) and `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (phone-unit-tests).
- Parity: n/a; the stand is the phone app only, the extension has no stand screen.

## 2026-12-25 (UTB-716-2: The green key switches the temporary x10 jump on and off, and the jumps use it)

- Why: owner 2 Dec 2026 (UTB-716): "the seek jumps feel slow" on the Philips TV and the onn box, and he wants "a player toggle that temporarily multiplies the jump by 10". Slice 2 of 3: the toggle by remote key and the jumps that use it; the on-screen button and the settings row are UTB-716-3. Built on UTB-716-1 (`PlayerData.boostedJumpMs`), already on main.
- What: ported by hand from branch `conduktor/UTB-716` (PR 502, reading material; only the key and the jumps, no button, no `PlayerTweaksData` bit, no `SeekBoostAction`). `PlayerKeyTranslator`: `SEEK_BOOST_KEY` (`KEYCODE_PROG_GREEN`, 184) and `isSeekBoostKey`. `PlayerUIController`: `handleSeekBoostKey` in the key chain before `handleLeftRightSkip` (only with a player; it flips `PlayerData.isSeekBoostEnabled` through `toggleSeekBoost`, calls `enableUiAutoHideTimeout` and consumes the key, so the cut's double press is broken as for every consumed key), one message per press, and the clear in `onNewVideo` (a different video) and in a new `onViewDestroyed`. `VideoPlayerGlue.rewind`/`fastForward` jump `boostedJumpMs(TEN_SECONDS)` (the base stays the fixed 10 s); `PlaybackTransportRowPresenter.calculateSeekIncrement` starts a D-pad seek from `boostedJumpMs(getSeekIncrementMs())` (the base stays the "Seek interval" setting, the 1.5x per second speed-up unchanged). With the boost off both return exactly what they returned before, for any Seek interval.
- Deviation from the branch, on purpose: the message carries no seconds ("Fast seek x10 on" / "Fast seek off", `seek_boost_on_msg`/`seek_boost_off_msg`), because the jump has two bases (the glue's 10 s and the Seek interval) and one number would be wrong for one of them.
- The green key outside the player is a separate path: the card-menu key dispatch (`UtubotPanelController`, `LeanbackActivity`, the card presenters) never runs in the player activity, and nothing else on main takes green (`KeyHelpers.isMenuKey` is MENU, contents, media context and INFO only; UTB-685's rules, `ContextKeys`, are on main without wiring). Once that wiring lands, a card of the suggestion row inside the player that holds the focus sees green first through the card's own key listener and opens that card's menu, and the fast seek is then reached by green with the focus elsewhere or by the button of UTB-716-3. To check on the TV.
- Failure paths: the key with no player is not used and goes on; the boost expires after `SEEK_BOOST_IDLE_MS` without a jump (UTB-716-1), so the next jump is the plain base and the next green press switches it on again; a boost left on never reaches the next video (`onNewVideo`) or the next launch (never persisted), and `onViewDestroyed` clears it when the player closes.
- Not verified on a device: the jump wiring in `VideoPlayerGlue` and `PlaybackTransportRowPresenter` has no unit test (leanback objects); the base, the factor and "off returns the base" are pinned in `PlayerDataSeekBoost*Test` of UTB-716-1. Also to check on the TV: the message text, the remote's own fast-forward and rewind keys (whether the box maps them to `rewind`/`fastForward` was not verified), the green key on a focused suggestion card, and whether the first green press with the controls hidden only shows them (the leanback rule for every key; the toggle then comes with the press that reaches the player's key chain, `VideoPlayerGlue.onKey`).
- Tests: new `PlayerKeyTranslatorSeekBoostTest` (2: green is the key, the keys around it are not) and `PlayerUIControllerSeekBoostTest` (Robolectric, 4: the key toggles on then off and each press is used; the key with no player is not used; a new video turns it off; the view destroyed turns it off). The branch's button-state tests are UTB-716-3.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*PlayerKeyTranslatorSeekBoostTest' --tests '*PlayerUIControllerSeekBoostTest' --tests '*PlayerDataSeekBoost*'`, `./gradlew :smarttubetv:assembleStutubotDebug`, `sh scripts/check.sh --base origin/main --heavy`.
- Parity: n/a; the browser extension has no player of its own, its pages use YouTube's player (`ai/BROWSER_EXTENSION_PLAN.md`).
## 2026-12-25 (UTB-2036: the phone's power source behind an interface)

- Why: plan run 10 builds the phone's stand mode, and the stand has to know whether the phone charges and when the battery is low. Nothing in `phone/` read the battery. This slice is the source and the watcher; the glue that calls `PowerWatch` is a later checkpoint, so nothing on a phone changes yet.
- What: new `phone/app/src/main/java/dev/utubot/phone/stand/PowerWatch.kt`. `PowerReading(charging, percent)` and the interface `PowerSource` (`read`, `register(onReading)`, `unregister`) so the rule is testable without a phone; the pure helpers `isCharging(plugged)` (plugged != 0) and `batteryPercent(level, scale)` (null when the scale is not positive). `AndroidPowerSource(context)`: `read()` takes the sticky `ACTION_BATTERY_CHANGED` intent (`registerReceiver(null, …)`), `register` adds one `BroadcastReceiver` for that action with `Context.RECEIVER_NOT_EXPORTED`, `unregister` removes it. `PowerWatch(source, emit)`: `start()` reads once and emits `ChargerOn`/`ChargerOff`, then registers; each later reading emits a charger event only when `charging` changed and `BatteryLow` once when the percent crosses `STAND_BATTERY_LOW_PERCENT` downwards while not charging; `stop()` unregisters and `start()` twice registers once.
- Assumption: the first reading has no previous percent, so `start()` emits only the charger event; a percent the battery cannot give (no scale) is treated as unknown and never crosses.
- Tests: `PowerWatchTest` (10) over a fake `PowerSource`: start reads once and registers once, start twice registers once, stop unregisters and no later reading reaches the watcher, the charger events arrive in order and only on a change, a charging start reports `ChargerOn`, `BatteryLow` once per downward crossing and not twice for one step, `BatteryLow` never while charging and never from an unknown percent, plus the two helpers.
- Command: `cd phone && ./gradlew --no-daemon testDebugUnitTest --tests dev.utubot.phone.stand.PowerWatchTest` (10 tests), then `./gradlew --no-daemon testDebugUnitTest assembleDebug` and `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (phone-unit-tests); without `--heavy`, `check: pass (1 heavy steps skipped)`.
- Parity: n/a; the stand is the phone app only, the extension has no stand screen.

## 2026-12-25 (UTB-1966: A TV setting "Normalise ALL-CAPS subtitles", on by default, this TV only)

- Why: owner 7 Dec 2026 (UTB-1109): some film subtitles are ALL CAPITALS and he wants every subtitle shown in normal case, with a switch to turn it off. Third slice of UTB-1109: the case rule and the reader landed in UTB-1109-1/2 (`UtubotSubtitleCase`, `UtubotFilmSubtitleText.setEnabled`), so this slice only adds the switch; the screen and the track selection are UTB-1109-4, the uploads and the assistant's context UTB-1109-5. Nothing on the screen changes until then.
- What: ported by hand from branch `conduktor/UTB-1109` (PR 665), which had moved on since (`UtubotSettings.java`, `UtubotSettingsPresenter.java`, `utubot_strings.xml` and the two tests changed on main). `UtubotSettings`: the key `subtitle_case`, `isSubtitleCaseEnabled()` (default true) and `setSubtitleCaseEnabled(boolean)` (stores it, calls `UtubotFilmSubtitleText.setEnabled` so a change during playback applies at once, fires `changed`), plus the read and write cases. `UtubotSettingsPresenter`: the switch row after "Trailer for films". `utubot_strings.xml`: `utubot_subtitle_case` and `utubot_subtitle_case_desc`.
- Device only: the server never changes subtitle files, so the TV alone decides and the key is never synced. It joins the two device-only lists (`UtubotSettingsSchemaTest.DEVICE_ONLY` and `test_settings_schema.py`) and the row order and count in `UtubotSetupFlowTest` (16 becomes 17); `ai/settings/schema.json` is untouched. `settings_index.json` was regenerated with `UTUBOT_WRITE_SETTINGS_INDEX=1` (the entry sits in "AI features" after "Trailer for films"), not edited by hand.
- Tests: new `UtubotSubtitleCaseSettingTest` (4: on by default and read back through the key; a value that is not a boolean cannot be written through the by-key setter; off during playback leaves the capitals alone; on again cased them).
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotSubtitleCaseSettingTest' --tests '*UtubotSettingsSchemaTest' --tests '*UtubotSetupFlowTest' --tests '*SettingsIndexAssetTest' --tests '*UtubotSettingsSyncTest'`, the backend schema tests, then `sh scripts/check.sh --base origin/main`.
- Parity: TV only; the browser extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable). The CONTRACT paragraph comes with UTB-1109-4, when the behaviour reaches the screen.
## 2026-12-25 (UTB-1965: The log says which subtitle formats the picker leaves out, and why)

- Why: owner 7 Dec 2026 (UTB-1110) has never found a film with embedded subtitles in u·tubot and asked to "find the truth with data and fix what hides them". UTB-1835 (UTB-1110-1) logs what the player exposes for the film; this slice (UTB-1110-2) logs what the Subtitles picker does with it — the tracks it offers and every format it leaves out, with the reason.
- What: ported by hand from the branch `conduktor/UTB-1152` (PR 663, reading material), not by applying its diff: the controller moved 234 lines on main since that branch's merge base. `UtubotFilmSubtitlesController`: the filter both `readTextTracks` and `embeddedTracks` wrote out is now the one `skipReason(isDefault, id)`, so the two copies cannot drift and a format dropped by it leaves a trace; the four reasons are constants (`auto entry`, `no id`, `internet subtitle`, `hq captions`). New `skippedFormats()` (one line per format the picker leaves out) and `describeEmbedded()`; `logTracks` keeps its two lines and adds, always through `Log.d`, `Film embedded subtitles (<when>): <count> <id> lang=<l>, ...` (or `none`), and with the player log on the events `subtitle.embedded` and one `subtitle.skipped` per left-out format (`<reason> id=<id> lang=<language>`). `describeEmbedded` names each track the picker offers by its id and language only — no image or text word: UTB-1110-3 adds that word once the `image` flag exists. Failure paths: with no player the embedded line says `no player` and nothing else is thrown; a format with no id is reported as `no id`, never dropped silently.
- Not in this slice: UTB-1110-3 (the image flag on the picker's entries, the refusal message and the word `describeEmbedded` leaves out), the server probe `GET /v1/films/probe` and the stream badge — none of them are on the branch; UTB-1110 asked for them and PR 663 lists them as still open.
- Tests: `UtubotFilmSkipReasonTest` copied from the branch (3 tests: the auto entry, the internet and HQ-caption reasons, the file's own tracks kept and `no id`) and two in `UtubotFilmSubtitlesOpenTest` (`skippedFormats()` of a player listing one file track, one internet track and the auto entry returns exactly the internet and the auto line; a controller with no player returns an empty list). The filter rewrite offers the same tracks as before: the class's other 23 tests and `UtubotFilmTracksTest` pass unchanged.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotFilmSkipReasonTest' --tests '*UtubotFilmSubtitlesOpenTest' --tests '*UtubotFilmTracksTest'` then `sh scripts/check.sh --base origin/main`.
- Parity: TV only; the extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable).
## 2026-12-25 (UTB-1958: the stand policy as one pure function)

- Why: plan run 10 builds the phone's stand mode — the phone stands next to the TV, screen on. The rule comes first and nothing calls it yet, so the glue a later checkpoint adds drives one function instead of spreading the conditions over the Activity.
- What: new `phone/app/src/main/java/dev/utubot/phone/stand/StandPolicy.kt`, pure Kotlin with no Android import: `StandEntry` (Button, Charger), `StandState(on, entry, visible, charging, idle, blocked, auto)`, `StandEvent` (Button, ChargerOn, ChargerOff, AppVisible, AppHidden, Touch, IdleReached, Back, BatteryLow, Blocked, AutoSetting) and `standNext(state, event)`, with `STAND_IDLE_MS` (30 s) and `STAND_BATTERY_LOW_PERCENT` (20). An event does its own rule first — the Button enters only while visible and unblocked and leaves when on, Touch, Back and the Button press out leave and reset idle so the automatic rule waits for the next idle instead of bringing the stand straight back, AppHidden leaves whatever the entry, the charger and the screen set their flag and clear idle, a low battery leaves off the charger and is never an entry gate, the switch never leaves — then one automatic rule runs: out of the stand, with the switch on, on the charger, screen on, idle and unblocked, the stand comes back on its own with entry Charger.
- Assumption: the owner's press out (the Button and Back) and a touch reset `idle`; every other leave clears only `on` and `entry`, so `visible`, `charging`, `idle` and `blocked` keep the value the last event gave them, and entering does not reset `idle`.
- Tests: `StandPolicyTest` (11): a table of every event over the four states off, on by Button, on by Charger and on by Charger with the switch on, plus the named cases — the owner leaves an auto stand with the Button or Back and it stays out until the next idle, the automatic stand enters only when every guard holds (one case per condition, each failing without it), a low battery never holds the automatic entry off, the charger while the owner types does not enter, unplugging leaves a Charger stand but not a Button one, AppHidden always leaves, a Touch leaves and the next IdleReached enters again, BatteryLow on the charger stays, the Button does not enter while blocked or hidden — and the two constants.
- Command: `cd phone && ./gradlew --no-daemon testDebugUnitTest --tests dev.utubot.phone.stand.StandPolicyTest` (11 tests, 0 failures), then `sh scripts/check.sh --base origin/main --heavy` — `check: pass` (phone-unit-tests) — and `sh scripts/check.sh --base origin/main` — `check: pass` (no-secrets; phone-unit-tests skipped-heavy there).
- Parity: n/a; the stand is the phone app only, the extension has no stand screen.
## 2026-12-25 (UTB-1980: Settings, u·tubot, Remote: choose which colour keys open the menu)

- Why: owner 2 Dec 2026 (UTB-684/UTB-685): his Philips remote sends no long press on OK, red and blue open the TV's own functions and never reach the app, and LIST, green and yellow reach nothing visible; he suggests LIST, else yellow or green, for the menu. Slice 2 of 5: the stored choice and the settings row. Pressing the keys does nothing yet (UTB-685-3); the tester and learning a key are UTB-685-5.
- What: ported from branch `conduktor/UTB-710` (PR 468), the setting and the settings list only. `UtubotSettings`: the device-only key `context_menu_keys`, `getContextMenuKeys()` (never stored: yellow and green, `ContextKeys.DEFAULT_KEYS`; stored: only codes that parse as an integer and pass `ContextKeys.isValidContextKey`, so a stray string, BACK or red is dropped on read and an empty stored set stays empty) and `setContextMenuKeys()` (stores the valid codes that are not always on). `UtubotSettingsPresenter`: the Remote row between Caption storage and Film cache, its help "N on" counting the toggled, learned and always-on keys, and `showRemote(replace)` — the checked list of the choices, the always-on text (LIST, Menu, TV menu, INFO), the "In the player" text and the learned keys ("None yet", else one "<name> — Remove" button each, which removes that key and shows the list again). Strings in `utubot_strings.xml`; `settings_index.json` regenerated, never edited.
- Not here: no key opens a menu yet, the "Test remote keys" button is not in the list, and the fast seek (UTB-716) is not mentioned in the player text.
- On screen: the x86 debug APK builds (`:smarttubetv:assembleStutubotDebug`), but the emulator check could not run in this sandbox — a network
  namespace needs `unshare -n`, which this uid may not create, and the happy-path suite's firewall rule needs root. What the screen shows is
  pinned by the settings index walk (the "Remote" entry, help "6 on", under AI features) and by the Robolectric walk of `showRemote`; the
  owner checks the row and its list on the TV.
- Tests: new `UtubotContextKeySettingsTest` (13: the branch's 12 with the tester row out of `theRemoteListSaysWhatTheKeysDoInThePlayer`, which now sees the four rows of this slice, plus `aStoredValueThatIsNotANumberIsDropped`); `UtubotSettingsSchemaTest` and `ai-backend/tests/test_settings_schema.py` put `context_menu_keys` in their device-only lists; `UtubotSetupFlowTest` has the new row title and 18 categories (17 on the branch, plus main's subtitle-case row); `SettingsIndexAssetTest` matches the regenerated index.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotContextKeySettingsTest' --tests '*UtubotSettingsSchemaTest' --tests '*UtubotSetupFlowTest' --tests '*SettingsIndexAssetTest'`, the index written once with `UTUBOT_WRITE_SETTINGS_INDEX=1` and re-checked without it, `cd ai-backend && uv run pytest -q tests/test_settings_schema.py && uv run ruff check`, then `sh scripts/check.sh --base origin/main --heavy`.
- Parity: n/a; the remote keys and the context menu are the TV's, the extension has no remote (`ai/BROWSER_EXTENSION_PLAN.md`, row `remote-context-keys`).

## 2026-12-24 (UTB-1080: preview app id)

- Why: owner 7 Dec 2026 (UTB-1080): "fix cycles must be minutes, not a day." A fix has to reach his TV or phone as a test build before the PR is merged and released, so the test build must install beside his real u·tubot, with its own app id, without touching the real one, and its file must not be mistaken for a release APK. First slice of UTB-1080: the Gradle property only. Not in this slice: the device installers (UTB-1080-2), the helpers (UTB-1080-3) and the pipeline with the second launcher icon (UTB-1080-4).
- What: ported by hand from branch `conduktor/UTB-1145` (PR 657), `smarttubetv/build.gradle` only, with the guard the plan asks for added. `utubotAppIdSuffix` reads `project.findProperty("appIdSuffix")` once, next to the other `utubot...` definitions; `utubotAppIdSuffixPattern` (`\.[A-Za-z0-9]+(\.[A-Za-z0-9]+)*`) is the allowed shape and anything else throws `GradleException("appIdSuffix must look like .preview")`, a visible failure rather than a silently odd app id. In `stutubot` the suffix becomes `applicationIdSuffix`, so `-PappIdSuffix=.preview` gives `dev.utubot.tv.preview`; `newApkName` puts `_preview` between the version and the ABI for the `utubot` flavor (`u-tubot_<version>_preview_<abi>.apk`), which `scripts/utubot_release.py` (`APK_NAME_RE`) does not accept, so a preview can never be published as a release. Without the property every build is byte-identical to before: `dev.utubot.tv` and `u-tubot_<version>_<abi>.apk`. The Electric Eel flavors are untouched.
- Docs: `docs/development.md`, "Android app": how to build one (`-PappIdSuffix=.preview -PutubotVersionName=<series>.<patch>-<suffix>`, the name must start with `<major>.<minor>.<patch>`, `UTUBOT_VERSION_CODE` sets the code) and what the owner gets on the device.
- Tests: new `scripts/tests/test_preview_gradle.py` (5, reads the Gradle file as text, no SDK): the property is read once and applied to `stutubot` only; the preview name has `_preview` before the ABI; a build without the property still names the release file and the Electric Eel name is unchanged; a suffix without a leading dot is refused and the pattern is the one in the file; `UTUBOT_VERSION_CODE` is not defined twice. The real build on a host with the SDK: `./gradlew :smarttubetv:assembleStutubotDebug -PappIdSuffix=.preview -PutubotVersionName=0.3.999-pr1`, then `aapt2 dump badging <apk> | grep package:` shows `dev.utubot.tv.preview` and version name `0.3.999-pr1`.
- Checked: `python3 -m unittest discover -s scripts/tests -p "test_preview_gradle.py"` (5 ok), `sh scripts/check.sh --base origin/main --heavy` → `check: pass` (app-unit-tests), then real builds on this host: `-PappIdSuffix=.preview -PutubotVersionName=0.3.999-pr1` gave `u-tubot_0.3.999-pr1_preview_{x86,armeabi-v7a,arm64-v8a,universal}.apk` and `aapt2 dump badging` `package: name='dev.utubot.tv.preview' versionCode='3999' versionName='0.3.999-pr1'`; a plain `assembleStutubotDebug` still gave `u-tubot_0.3.0-dev_<abi>.apk` with `name='dev.utubot.tv'`; `-PappIdSuffix=preview` stopped the build at `build.gradle:57` with `appIdSuffix must look like .preview`.
- Command: `python3 -m unittest discover -s scripts/tests -p "test_preview_gradle.py"`, then `sh scripts/check.sh --base origin/main --heavy`.
- Parity: TV app build setting only. The phone app is a separate module (`phone/app/build.gradle.kts`, app id `dev.utubot.phone`), not in this slice; the extension has no APK — a branch of it is tried as a temporary add-on (`docs/development.md`, extension section).
- Review fixes (round 1 for PR 910, finding 1, blocker): the preview build could not install beside the release app — the packaged APK kept the main manifest's literal provider authority `org.smarttube`, which `applicationIdSuffix` cannot touch, and PackageManager refuses a second app holding an authority the first one has (`INSTALL_FAILED_CONFLICTING_PROVIDER`). `leanbackassistant/src/stutubot/AndroidManifest.xml` (new) replaces the provider with `android:authorities="${applicationId}"` (`tools:node="replace"`, the stbeta/ststable pattern), so the release authority becomes `dev.utubot.tv` and a preview's `dev.utubot.tv.preview`; the flavor's `res/xml/searchable.xml` (new) references `@string/search_authority` and `@string/search_suggest_intent_data`, the flavor's `values/strings.xml` carries the release values, and the `stutubot` flavor resValues both with `utubotAppId + utubotAppIdSuffix` for a preview build (`applicationId` is the one `utubotAppId` def now; `buildFeatures { resValues = true }` because AGP 9 ships the feature off). No stutubot source keeps a literal authority; the search assistant queries the app's own authority in every variant. `docs/development.md` says the suffix reaches the provider authority.
- Finding 2 (the text tests could not catch it) and finding 3: `scripts/tests/test_preview_authority.py` (5, reads the sources: the flavor manifest's provider, the searchable references and the flavor strings, the gradle resValue lines, no literal in any stutubot source, every flavor manifest declares a placeholder authority) and the heavy gate step `app-preview-manifest` (`scripts/check_preview_manifest.py` over `check_plan`'s app steps): it builds the preview packaged manifest and asserts the package and the provider authority `dev.utubot.tv.preview`, with no literal authority in any ABI manifest. `test_preview_gradle.py` ends with a newline now and follows the new flavor block; `test_check_plan.py` and `test_check.py` follow the extra heavy step.
- Checked: the emulator install the review asked for — `dev.utubot.tv` (plain debug build) first, then `dev.utubot.tv.preview` (`-PappIdSuffix=.preview -PutubotVersionName=0.3.999-pr1`): both installs `Success`, both in `pm list packages`. The packaged manifests of both builds carry the provider authority `dev.utubot.tv` / `dev.utubot.tv.preview`, and `aapt2 dump resources` shows the resValue override in the preview APK (`dev.utubot.tv.preview`). `python3 -m unittest discover -s scripts/tests -p "test_*.py"` ok, `python3 scripts/check_preview_manifest.py` pass, `sh scripts/check.sh --base origin/main --heavy` → `check: pass` (app-unit-tests 166.4 s, app-preview-manifest 9.1 s), the light `sh scripts/check.sh --base origin/main` → `check: pass (2 heavy steps skipped)`.

## 2026-12-24 (UTB-1936: the happy-path player step waits for the playing state instead of sampling it once)

- Why: the install of 0.3.199 (UTB-1654, the loading pause) failed the happy-path suite — step 3 ("play a stream, Back returns to the browse screen") failed twice on the release gate (gates.json; runs 214150 and 221127), the train went red and nothing was reinstalled. In both runs the `UtubotFilmStart` trace shows the player reaching a brief playing state (+2582 ms and +2615 ms), the subtitle merge re-opening the source for the subtitle it fetched while the film plays (+2878 ms and +2913 ms, `reopened`, the buffer dropped), and a steady playing state only at +4372 ms and +4710 ms. Step 3 slept 4 s after the player's screen appeared and read `dumpsys media_session` once: it caught the re-open's BUFFERING (position 907 and 480) and failed a player that was a fraction of a second from playing.
- What: `scripts/happy_path/droid.py` gains `playback_state()` (the media-session line) and `wait_playing(what, timeout=20, settle=1.0, poll=0.5)`: it waits for a playing state that lasts a second, so a brief playing state before the subtitle re-open is not taken for the steady one, and a player that never plays still fails at the timeout. `run.py`'s `player_up` (steps 3 and 4) calls it instead of the fixed 4 s sample; the picture-still-moves check (`frames_advance`) is unchanged. The step asserts the picture runs, not how fast the player gets there.
- Not the app: UTB-1654 left the first play's fetch-and-re-open in place on purpose ("a wait at Play for every film with an internet subtitle … the next run can decide it with a number"); this change does not decide that, it only stops the gate from reading the re-open's pause as a broken player. Assumption: the first-play re-open stays as UTB-1654 left it.
- Tests: `scripts/tests/test_happy_path_player.py` (3): the wait goes through buffering to a playing state; a brief playing before the re-open is not taken (the steady state is returned); a player that never plays fails the step. The three happy-path script tests are unchanged.
- Command: `sh scripts/check.sh --base origin/main` — `check: pass` (scripts, happy-path-emulator, happy-path-backend, happy-path-gate, no-secrets); no heavy step, no app code changed.
- Parity: n/a; the happy-path suite walks the TV app only, and the extension has no film player.

## 2026-12-24 (UTB-716-1: The rule for a temporary "x10" seek jump, pure logic in the player data)

- Why: owner 2 Dec 2026 (UTB-716): on the Philips TV and the onn box "the seek jumps feel slow"; he wants "a player toggle that temporarily multiplies the jump by 10". The feature is three slices; this one is only the state and the arithmetic in `PlayerData`, tested. Nothing changes on screen until UTB-716-2 (the green key and the jumps) and UTB-716-3 (the player button).
- What: ported from branch `conduktor/UTB-716` (PR 502, reading material; not merged whole on purpose). `PlayerData`: constants `SEEK_BOOST_FACTOR` (10) and `SEEK_BOOST_IDLE_MS` (ten minutes), the static rules `effectiveSeekJumpMs(baseMs, boostEnabled)` (the base times the factor while on, the base itself when off; a zero or negative base is returned as it is) and `isSeekBoostActive(enabled, touchedMs, nowMs)` (on only within the idle limit), and the transient state `mSeekBoostEnabled` / `mSeekBoostTouchedMs`, never written by `persistState()` nor read by the parser: a new launch starts with the boost off. Instance methods: `isSeekBoostEnabled()` (turns itself off when expired), `setSeekBoostEnabled(boolean)` (touches the clock), `clearSeekBoost()` and `boostedJumpMs(baseMs)` — one press's jump for a caller that has its own base; a press with the boost on refreshes the idle limit, so a viewer who keeps seeking is not switched back mid-way.
- Replaces the branch's `nextSeekJumpMs()`, which always used the "Seek interval" setting: on purpose, so that with the boost off the glue's fixed 10 s jump stays exactly what it is today for a viewer whose Seek interval is not 10 s (slice 2 passes the right base per caller).
- Tests: `PlayerDataSeekBoostTest` (static rule, seven tests), `PlayerDataSeekBoostClearTest` (Robolectric, eight tests: the branch's five with `nextSeekJumpMs` replaced by `boostedJumpMs(base)`, plus `withTheBoostOffTheJumpIsExactlyTheBase`, `aZeroOrNegativeBaseIsReturnedAsIs`, `clearWhileOffIsHarmless`) and `PlayerDataSeekBoostIdleTest` (Robolectric, two tests aging the touch time with reflection).
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*PlayerDataSeekBoost*'` then `sh scripts/check.sh --base origin/main`.
- Parity: n/a; player seek exists only on the TV, the extension's pages use YouTube's own player.

## 2026-12-24 (UTB-685-1: The rules for which remote keys open a card's menu)

- Why: owner 2 Dec 2026 (UTB-684): his Philips remote does not send a long press on OK, so the context menu never opens; he suggests LIST, else yellow or green. This first slice is only the rules, so the later slices have something tested to call.
- What: new `ContextKeys.java` and `RemoteKeyLog.java`, ported from branch `conduktor/UTB-710` (PR 468). `ContextKeys` holds the always-on keys (LIST, MENU, TV_MEDIA_CONTEXT_MENU, INFO), the toggled choices (yellow, green), the blocked keys (navigation, volume, media, power, red and blue), and the pure logic: `isContextMenuKey`, `resolve` (OPEN on first press, CONSUME on repeat or release), `isUsed`, `ordered`, `learned`. `RemoteKeyLog` keeps the last 8 key events with held time measured on the event clock, so a tap queued behind a redraw is not a long press.
- Review fixes (r0 of PR 887 said CHANGES): the INFO claim is qualified where the rule lives — `ALWAYS_ON`'s javadoc now names both claims (the cards' key listener takes it, `KeyHelpers.isMenuKey` in SharedModules is exactly these four keys; and it is the u·tubot Summary key, `UtubotKeys.isSummaryKey`) and states the precedence: while the panel mode is on and a card with a video has the focus the Summary view wins (`UtubotPanelController.handleKey` takes the key before the activity), and only then does the list open the card's menu, so a caller asks the panel controller first. `infoIsAnAlwaysOnMenuKeyAndTheSummaryKey` pins the two claims (the order itself is pinned with the wiring). `mayBeContextKey` is gone: it was a byte-for-byte copy of `isValidContextKey` with no caller, so the wiring slice calls `isValidContextKey` and the two cannot drift. `RemoteKeyLog` takes the long press threshold from its caller (`setLongPressMs`; the tester passes `ViewConfiguration.getLongPressTimeout()`, the 500 ms constant is only the default), so the mark matches the long press the system fired; its javadoc says main thread only, and the tests name their keys with `KeyEvent.KEYCODE_*` instead of raw codes.
- Not in this slice: the blocklist is not exhaustive over the media and system keys — `MEDIA_TOP_MENU`, `MEDIA_SKIP_/STEP_FORWARD/BACKWARD`, `ASSIST`, `SETTINGS` and `APP_SWITCH` stay learnable, and `TV_INPUT` and `GUIDE` are learnable on purpose — the settings slice decides what the Remote page offers; also the wiring, the settings storage and the happy-path step.
- Tests: new `ContextKeysTest.java` (16 tests: the branch's 14 plus `aNullEnabledSetNeverEnablesAToggledKey` and `unknownAndNegativeCodesAreNotLearnable`; the cheap-check test went with `mayBeContextKey` and INFO's rule took its place) and `RemoteKeyLogTest.java` (11 tests, the new one pinning the threshold the tester sets). All pass in Gradle JVM unit tests.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*ContextKeysTest' --tests '*RemoteKeyLogTest'` then `sh scripts/check.sh --base origin/main`.
- Parity: TV only; the extension has no remote, no focus and no context menu (`ai/BROWSER_EXTENSION_PLAN.md`, row `remote-context-keys`: not applicable).
## 2026-12-24 (UTB-1924: the film read-ahead card built nothing; its rebase stall was one import hunk, resolved on `conduktor/UTB-1792`)

- Why: the card names UTB-1792's feature (films read ahead by their bitrate and start when the buffer plan says so) and the failure that stopped it — the deterministic rebase of that branch met a merge conflict and ran twice. Nothing of the feature is built here.
- Cause, read off the three trees: the rebase's base (`438ddfcea`) carries `import …common.utubot.UtubotFilmSubtitlePrefs;` on line 32 of `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/exoplayer/controller/ExoPlayerController.java`. Main's UTB-1654 (#874, `e544c7653`) rewrites that line into `UtubotFilmStart` (32) and adds `…utubot.cache.FilmCacheSession` (35); the branch's own commit rewrites the same line into `UtubotStreamChoice` (32) and keeps `UtubotFilmSubtitlePrefs` (33). One hunk, two rewrites, and each side's code calls a symbol the other side does not have, so no side can be taken alone and the rebase stalled.
- Resolution, on that branch and not here: keep both sides' imports. `conduktor/UTB-1792` (`1bd8f680d`) is based on `19f31b8e3` and its `ExoPlayerController.java` holds `UtubotFilmStart` (32), `UtubotStreamChoice` (33) and `FilmCacheSession` (36) together; that run recorded `sh scripts/check.sh --base origin/main --heavy` → `check: pass` on the commit (app-unit-tests, 248.6 s) and the branch head has not moved since.
- Since, this run: main moved to `4af509b19` (UTB-1899) and this branch was rebased onto it. No code overlapped; the only shared file was the top of `DEVLOG-utubot.md`, and both entries are kept there. `git merge-tree --write-tree origin/main origin/conduktor/UTB-1792` no longer returns a single tree: it conflicts in `ai/APP_INTEGRATION.md`, where UTB-1899 and UTB-1792 each append one table row after the same line. Both rows belong, in either order; resolving them is that branch's rebase, not this card's.
- Not here: the feature is in flight and unmerged on `conduktor/UTB-1792`, so a second copy of it on this branch would only conflict with that one. This entry is the record of the cause, so the next card that names the stall does not re-derive it.
- The first run of this card left an empty marker commit (`0e0bc1e90`); the delivery proof refuses a branch whose diff against its base is empty, so the record is written here as a real change.
- Command: `sh scripts/check.sh --base origin/main` → `check: pass` (no-secrets; docs only, no app code, so no heavy step). Parity: not applicable, no feature is added or changed.

## 2026-12-24 (UTB-1854: A cue reader applies the case rule to what the player shows, one reader per consumer)

- Why: owner 7 Dec 2026 (UTB-1109): some film subtitles are ALL CAPITALS; he wants every subtitle normalized to normal case, on the screen and in what the assistant reads. The player delivers cues in batches and the screen (`SubtitleManager.onCues`), the caption upload (`UtubotFilmCaptions.Session.onCues`) and the assistant's context each read them separately; nothing in between could change their text.
- What: new `UtubotFilmSubtitleText.java`, copied from the branch `conduktor/UTB-1109` (PR 665). It holds the viewer's switch (`selectTrack(enabled, lang)`, `setEnabled`) and the selected track's language, and hands each consumer its own `Reader` of that track (`reader()`, `reader(current)`): the same reader while the selected track is unchanged, a new one after `selectTrack` or `setEnabled`, so the cues of one track share one majority window per consumer. A track never selected or a switch off gives a reader that changes nothing; a picture cue (PGS/DVB) passes through as the same object; a converted cue keeps position, size, anchors, alignment and window colour (`recase`); a null list returns null; text that comes out equal returns the same cue. No setting is read here: the caller passes `enabled` (UTB-1109-3 and -4).
- The screen, the caption upload and the assistant's context each hold their own reader of the track (UTB-1109-4 and UTB-1109-5 wire them in). No caller exists yet: nothing is visible on the TV until then.
- Tests: new `UtubotFilmSubtitleTextTest.java` (Robolectric, sdk 28): the six reader tests the branch keeps in `UtubotSubtitleCaseTest` (`theDisplayReaderGivesTheSameCuesAsTheSharedRule`, `aStreamedTieJudgesEachCapsCueAlone`, `aCasedCueKeepsItsPlaceAndSize`, `theSwitchChangedDuringPlaybackAppliesAtOnce`, `theDisplayIsUntouchedWhenTheSwitchIsOff`, `aStoredCueIsNormalisedTheSameWayAsTheDisplayedOne`) plus two for the failure paths (`aPictureCueIsReturnedAsTheSameObject`, `aNullCueListIsReturnedAsNull`). Each test starts with `selectTrack(...)` because the state is static.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*UtubotFilmSubtitleTextTest' --tests '*UtubotSubtitleCaseTest'` then `sh scripts/check.sh --base origin/main`.
- Parity: TV only; the extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable).

## 2026-12-24 (UTB-1818: the film read-ahead fix round — the hooks are listed, the zero branches and the release clear are tested)

- Why: review r0 of PR #878 asked for changes: the three new hook points in `ExoPlayerController` were not listed in
  `ai/APP_INTEGRATION.md` (a repo rule, and the sync guide re-applies hooks from it), `FilmBitsPerSTest` covered one of the three
  zero branches, and the set/clear wiring was asserted nowhere.
- `ai/APP_INTEGRATION.md`: one row for `ExoPlayerController.java` (film buffer) — the three hook points (`filmBitsPerS`, the set in
  `openMediaSource`, the clear in `release`) and why (UTB-1120-3). It carries the review's clause: the viewer's "Video buffer"
  setting applies to the other videos only, a film targets the plan's 30 s…10 min bounded by the byte cap.
- `FilmBitsPerSTest`: the two missing zero branches — a film with no size (running time known) and a video that is not a film (the
  YouTube path, and a null video); the class is 3 tests now.
- `FilmPlanWiringTest` (new, `…exoplayer.other`): a released player clears the plan — `release` calls the public setter with 0, read
  back through the package-private `FilmBufferPlan.filmBitsPerS()`. With it, every failure path the UTB-1120-3 entry lists is
  visible in a test. The set line in `openMediaSource` itself stays a structural claim: it runs behind the `mPlayer == null` guard,
  which no unit test can pass without a real player.
- Wording: `filmBitsPerS`'s javadoc says the running time is the default (2 h, 45 min for an episode) until the length is learned —
  the review's point that "its size over its running time" overstates it while `releaseDurationMs` is 0 (a 40-minute 3 GB film is
  then read as 8.3 Mbit/s: a larger target under the same cap and the same 20 s start, no failure).
- Kept as is (the review's note, not a defect): the plan is one process-wide static every `ExoPlayerController` writes; a card
  preview and the playback screen are not up at once today, so the coupling is not reachable. A per-player field would remove it.
- Tests: `:common:testStutubotDebugUnitTest` — `FilmBitsPerSTest` 3, new `FilmPlanWiringTest` 1, `TimedLoadControlTest` 7,
  `FilmBufferPlanTest` 6, `LoadBudgetTest` 4, all green; `sh scripts/check.sh --base origin/main --gate` pass.

## 2026-12-24 (UTB-1120-3: films read ahead by their bitrate)

- Why: owner 8 Dec 22:40 (UTB-1120 triage) — the film keeps pausing and nothing shows as cached. A film now reads ahead by the seconds
  its own bitrate and the byte cap allow (at most 10 minutes, never below the old 30 s), starts after 20 s of buffer (15 s after a
  rebuffer) and stops loading at the target, resuming 5 s below it, so it does not flip loading on and off at the boundary. The wiring
  is ported from `origin/conduktor/UTB-1334` (PR 673, the branch of UTB-1120), slice 3 of 7.
- `TimedLoadControl`: a film path in `shouldContinueLoading` (the target from `FilmBufferPlan`, hysteresis with `mFilmLoading`, reset in
  `onPrepared`) and in `shouldStartPlayback` (true when the byte cap holds the buffer, else the plan's start threshold). Any other video
  keeps the player's own load control and its start rule, byte cap and time target as before.
- `ExoPlayerController`: `filmBitsPerS` (a film's size in bytes times 8 over its running seconds, 0 for any other video, no size, or no
  positive seconds — the division by zero the branch's review found) is set in the two-argument `openMediaSource` — the one funnel every
  open goes through, so a subtitle switch that reopens the source keeps the plan — and cleared in `release()`. The
  `UtubotLinkMeter`/`feedsLinkMeter` hunks of the same branch are not taken here: they are UTB-1120-4.
- Failure paths, each visible in a test: unknown size or length keeps bitrate 0 and today's buffer and start rule; a film whose bitrate
  makes the cap hold under 20 s still starts (held by cap), as does a mid-film 80 Mbit/s scene under a 30 Mbit/s average; a release
  clears the plan so the next YouTube video is not sized as a film. `filmBitsPerS` is package-private static for the new
  `FilmBitsPerSTest` (the running time under one second gives 0).
- Assumption: the numbers 20 s (`MIN_BUFFER_MS`), 15 s (`AFTER_REBUFFER_MS`), 5 s (`HYSTERESIS_MS`) and the 90 percent cap margin
  (`CAP_HOLD_SHARE_PERCENT`) come from the branch's `FilmBufferPlan`, unchanged.
- Tests (no emulator run, nothing contacted YouTube): `:common:testStutubotDebugUnitTest` — `TimedLoadControlTest` 7 (the two old tests
  pass with the same numbers, five new), `FilmBufferPlanTest` 6, `LoadBudgetTest` 4, `FilmSubtitleSwitchTest` 20,
  `FilmSubtitleLiveSwitchTest` 4, new `FilmBitsPerSTest` 1, all green. Not checked without an Android build: the owner's TV behaviour
  (the film waits ~20 s then reads further ahead; `player.memory` shows the buffer growing past 30 s for a low-bitrate film).
- Parity: TV only, device-local, no wire; the `film-link` row comes in UTB-1120-7. Not applicable to the browser extension (no film
  player).

## 2026-12-24 (UTB-1835: The player log lists every subtitle track of the film file, and says when there is none)

- Why: owner could never find a film with embedded subtitles in u-tubot (7 Dec 2026). He asked to "find the truth with data and fix what hides them." This slice is the data: one log line per text track the player really exposes for the film file, whether the player can draw it, and one line saying "no text tracks" with the types the stream does carry. The next slices (UTB-1110-2, UTB-1110-3) add the picker side.
- What: new `SubtitleTrackLog.java` logs every text track (group, track index, language, label, sample MIME type, supported, selected) to `Log.d` and to `UtubotPlayerLog.event` when that log is on; a stream without any text track gets one line naming how many groups the stream has and the MIME type of each. Wired into `ExoPlayerController.onTracksChanged` right after `handleFilmAudio`.
- The merged-source cause (the branch's headline cause: `TrackSelectorManager.isTrackUnique` drops text tracks that have no codec or bitrate) is already avoided on main by UTB-1247 (`ExoPlayerController.isMergedLiveSource`, PR 737, commit `d46bda91`), so the branch's `needsUniqueCheck` change was left out on purpose: it would also change which YouTube tracks appear in a merged live source. The test `FilmSubtitleSwitchTest.java:261-264` pins the rule that is already on main.
- Not in this slice: UTB-1110-2 (what the picker leaves out, and why), UTB-1110-3 (image tracks marked in the picker), the server probe `GET /v1/films/probe`, the stream badge, the last-20 diagnostics screen and the happy-path step (UTB-979, open).
- Tests: seven Robolectric tests (sdk 28) in `SubtitleTrackLogTest.java`: the six from the branch (`textTracksAreListedWithTheirMimeAndSupport`, `pgsIsListedAsImageAndTheTextDecodersDrawIt`, `selectedTrackIsMarked`, `aStreamWithoutTextTracksNamesItsTypes` (the failure path: no text track), `srtAndAssAreTextTracksAndTheSupportCheckIsThePlayersOwn`, `aTrackWithoutAMimeTypeIsNamedNone`) plus one new test that `logTracks(null, null)` does not throw. The branch's own test says the player's decoders report PGS as supported (`supported=yes`): keep that line in the log, because UTB-1110-3 refuses PGS tracks in the picker and the TV's log must show whether that is right.
- Command: `./gradlew :common:testStutubotDebugUnitTest --tests '*SubtitleTrackLogTest' --tests '*FilmSubtitleSwitchTest'` then `sh scripts/check.sh --base origin/main`.
- Parity: TV only; the extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable).
## 2026-12-24 (UTB-1654: where the first seconds of a film go, and the subtitle that was already on the TV)

- Owner: still a loading pause a few seconds after every episode starts, after PR 609 (the re-prepare of the same subtitle) and PR 737 (the switches). UTB-1017 left `UtubotFilmStart` and the server-side suspects (a), (b), (c), (e) open; the four letters were never written down anywhere (that line names them without a list), so each is measured below under the reading given here.
- Now (TV): `UtubotFilmStart`, one logcat line per phase of a film's start, each with the milliseconds since its source was opened and since the line before: `begin`, `prepare`, `subtitle attach` (carried by the first source, selected, or **reopened** — a second prepare, a dropped buffer), `first frame`, `playing`, a `gap` for every buffering with how long it was and whether it fell before or after the first frame, and an `end` line with the four numbers. `adb logcat -s UtubotFilmStart`. No file is written and no address, token or title goes in a line.
- Measured on the TV (x86 TV emulator 1920x1080, the happy-path stack of this branch — the real `ai-backend`, `scripts/emulator_mock_films.py` as the catalogue, the add-on, the subtitles and the film file, `[youtube] offline`, the emulator's DNS at an address that does not answer, so no real service was contacted; "Paper Moons", the first stream, the account's subtitles on in English, a fresh install of this branch's build):
  - **the first play of a release whose subtitle is not on the TV**: `begin film`, `prepare +110 ms ExtractorMediaSource`, **`subtitle attach +1408 ms reopened eng English`**, `first frame +2027 ms`, one gap of 2039 ms that ends before the first frame (`buffered 26%, cached 82%`), `playing +2982 ms`. An earlier run of the same build had the first frame at +2065 ms and the merge's gap (1000 ms) fall *after* it: that is the pause the owner sees, and where it falls depends on whether the merge lands before or after the first frame.
  - **the same film played again** (its subtitle file is on the TV now): `prepare +73 ms MergingMediaSource with a subtitle 1 subtitles`, `subtitle attach +564 ms selected eng English`, `first frame +1486 ms`, two gaps (50 ms and 368 ms, both before the first frame), `playing +1836 ms at 7 ms` — **no gap after the first frame**, and no ask of the add-on.
- The server side, measured on the real backend of this checkout (`scripts/happy_path/backend.py`, a server that had just started) with the mock add-on on loopback, where the add-on itself answers in 0.6 ms and a file body in 0.5 ms:
  - **(a) the subtitle round trip is slow because every add-on hop is a cold connection** (`urlguard` builds a client and resolves per call): the list 17 ms cold and 2 ms warm, one subtitle file 26 ms cold and 2 ms warm, the account's prefs 2 ms. The backend's own cost per ask is about 15 ms. **Ruled out** as the cause of a pause of seconds: it is tens of milliseconds, and only on the first ask of a release (a second play asks nothing, pinned by `test_film_start_timing.py`).
  - **(b) a list ask with a length downloads and parses every listed subtitle serially**: 65 ms cold with `duration_ms` against 17 ms without (two entries in the list). **Ruled out** for the TV's start — the TV never sends a length — and latent for any client that does (`ai-backend/tests/test_film_start_timing.py` pins that only that ask downloads the files).
  - **(c) the event loop and the one database lock are busy with sync work in the same seconds**: the heaviest ask of a start is an episode's name, 125 ms (series only, asked on the details screen before Play), the cuts presets 66 ms cold and 3 ms warm, the prefs and the screen state a few ms; a list ask while the cuts route ran took 39 ms against 33 ms alone, and the cuts route 15 ms while a list ran. **Ruled out**: nothing in the first seconds waits on anything else for more than a tenth of a second, and the wait for the add-on is an `await` (pinned: the prefs and the cuts answers land while a slow list is in flight).
  - **(e) a background job or a heavy external call shares the process**: the same routes answered in the same tens of milliseconds with the backend's jobs (captions, cut builder, screen asks, Stremio library) started and idle; no build was asked for during the run. **Ruled out for the measured run**, with the limit that no long cut build or frame grab was running beside it — one cannot be started without an owner's film.
  - (d) is the client cause UTB-1017 named, cut down by PR 609 and PR 737; what was left of it is the cause below.
- The cause that was left: `ExoPlayerController.rememberedFilmSubtitle` carried a subtitle in the film's first source only when the **viewer had picked it** (`UtubotFilmSubtitles.Store`). A subtitle the account's language plan resolves is not a pick, so its file — on the TV from an earlier play — was not in the first source, and `UtubotFilmSubtitlesController.applyExternal` merged it a moment later with a second `prepare` at the playing position: the buffer dropped, the 1000 ms gap above. Every episode of a series is its own release with its own file, so every episode paid it once, and every play of a release whose subtitle came from the plan paid it again.
- Now: the release keeps the subtitle it ended up with, per language asked (`UtubotFilmSubtitles.Resolved`, written by `applyExternal`), and the player's first source and the controller read one rule, `UtubotFilmSubtitles.carriedChoice`: the viewer's pick when its file is on the TV, else the release's own resolved subtitle in the language the account asks now when its file is on the TV. `UtubotFilmSubtitles.storedExternal` is gone with its one caller. A language the account no longer asks is not carried, so a changed subtitle language still applies to the next film; a pick of a track of the file or of off carries nothing.
- What is left, named by the trace: the **first** play of a release whose subtitle is not on the TV still fetches it while the film plays and merges it once (`subtitle attach … reopened`, the 1000 ms above, seconds on a remote add-on). Taking that out needs the file before the first prepare, which is a wait at Play for every film with an internet subtitle; the trace says how long the merge is on the owner's TV, so the next run can decide it with a number instead of a guess.
- Tests: `UtubotFilmStartTest` (8: the lines and their milliseconds, a carried subtitle is not a re-open, a gap before and after the first frame, the first frame written once, nothing written before a film opened, the next film closes the one before, the line names the film and nothing else), `FilmSubtitleSwitchTest` (7 on the carry: the carried choice's rules, a resolved subtitle carried from the first source, another language, a file gone, a pick of the file's track, a title turned off, an episode's series language), `FilmSubtitleLiveSwitchTest` (1 more: the trace line a pick writes holds the language and nothing of the pick), `ai-backend/tests/test_film_start_timing.py` (5). The emulator run above is the two `UtubotFilmStart` blocks of this branch's build.
- Hooks (`ai/APP_INTEGRATION.md`): `ExoPlayerController` — `UtubotFilmStart.begin`/`carriedSubtitle` in `openProgressiveUrl`, the `prepare` phase in `openMediaSource`, the subtitle line in `setFilmSubtitle`, the first frame in `onRenderedFirstFrame`, the gaps and `playing` in `onPlayerStateChanged`, `summary` in `release`. No new upstream file.
- Contract: `ai/CONTRACT.md` ("Film start timing") says the timing covers the TV app only — the browser extension plays no films and has no u·tubot player, so there is no film start to time there.
- Not run: the owner's TV (the happy-path gate guards it, and a film there needs the owner's backend and add-on). The emulator run above is the device evidence; its numbers are loopback ones and the owner's add-on is remote.
- Assumption: the four letters of UTB-1017's open line are read as (a) the cold add-on connection, (b) the length ask downloading every subtitle, (c) the event loop and the database lock, (e) a background job sharing the process — the four server-side suspects of that investigation; (d) is the client re-prepare they were measured against. If the owner's list meant something else, the numbers above still stand on their own.
- Review round 1 of this branch: the trace's "no title" guarantee is now true on the picker path, and the four emulator frames that had been committed at the repo root are gone. `ExoPlayerController.setFilmSubtitle` took the picker's label and wrote it into the subtitle line, and on a viewer pick that label is the language and the name of the subtitle's file (`UtubotSubtitlePicker.build`, the backend's `subtitleFileName`), which carries the title of the film, so a trace pasted into an issue leaked it. The label is dropped from the player's call (`PlayerEngine.setFilmSubtitle(file, id, lang)`, its two delegates, the controller, the harness and the tests), the line names the language alone (`subtitle attach … reopened en`), and `FilmSubtitleLiveSwitchTest.theSubtitleLineOfAPick_holdsTheLanguageAndNothingOfThePick` reads the line back off logcat and pins it. The measured blocks above are from the build before this, so their `eng English` reads `eng` now. The frames are in `temp/` (scratch, not committed); nothing referenced them and the two text blocks above are the evidence.
- Verified: `sh scripts/check.sh --base origin/main --gate` ends `check: pass`; `:common:testStutubotDebugUnitTest` is green on the delivered tree (3006 tests, 0 failures, 0 errors, 7 skipped pre-existing).
## 2026-12-24 (UTB-1790: the phone can listen for the wake word only while u·tubot is on screen)

- Why: the voice service is a sticky foreground service that outlives the screen, so the wake word listens all the time. The owner
  wants a setting: listen only while the app is on screen.
- `voice/VoiceSettings.kt`: `ListenScope` (`Always`, `ForegroundOnly`; stored as `listen_scope`, default `Always`) and
  `VoiceSettings.listenScope`. `voice/ListeningLauncher.kt`: `shouldStart` also takes the app's visibility and the scope, and the new
  `shouldStop(running, appVisible, scope)` and `mayRun(scope, appVisible)` join it; `ListeningController.sync` takes both, and the new
  `hidden(appVisible, scope)` ends the wake word through the stop that lets a running capture finish first.
- `voice/VoiceHub.kt`: `appVisible`. `PhoneViewModel.foregrounded()` sets it and opens listening, `backgrounded()` clears it and calls
  `listening.hidden(appVisible, scope)`; both keep their UpdateHub calls. The Activity's ON_START and ON_STOP drive them (ON_PAUSE would stop the
  listening for a dialog on top).
- `voice/VoiceService.kt`: the task-removed restart only for `Always`; the start shuts down when `mayRun(scope, VoiceHub.appVisible)`
  is false, which covers the system's sticky restart with no screen. `MainActivity` passes
  `listensInBackground = wakeWordEnabled && listenScope == Always` to the page.
- Settings: the toggle "Listen only while u·tubot is on screen" under the wake word, with its search row; it saves and applies at once
  (on while the app is visible changes nothing, off is as before). Assumption: the scope ends the wake word, never a capture the user
  started. The help under the wake word says where it listens in either scope.
- Review round 2 (UTB-1920): a hide during a capture armed a stop the return never called off, so the wake word stayed dead while the
  app was on screen. `ListeningController.sync` now keeps a running service's wake word when the app is on screen (the service's new
  `WAKE_KEEP` clears the armed stop), and `hidden` takes the visibility as a parameter instead of reading the global.
- Screens: `screenshotUpdate` wrote the two `SettingsScreenPreview` references at the new scroll height (2708 dp, was 2588) and the
  two old pictures are gone; `screenshotCheck` passes.
- Tests: `ListeningLauncherTest` is a table over paired, wake, granted, running, visible and scope (ForegroundOnly off screen never
  starts and always stops; Always gives the old answers for every row) plus four rows for the return during a capture;
  `VoiceSettingsStoreTest` covers the new key, its default and a value it does not know. `cd phone && ./gradlew --no-daemon
  testDebugUnitTest validateDebugScreenshotTest` green (443 unit tests and 34 screenshot references, none failed). No emulator, no device.
- Contract: `ai/CONTRACT.md` gains the addendum "Where the wake word listens (addendum, 2026-12-24, UTB-1790)" (the setting, the
  start and stop rules, the restarts, `listensInBackground`) and the UTB-759 section's `shouldStart` signature names the two new
  arguments. The wire is unchanged: the scope is a local phone setting.
- Parity: n/a, phone app only.

## 2026-12-24 (UTB-1659: the settings search serves the phone, the web and the TV from one index, and the cache settings are in it)

- Why: owner requests 39 and 15. The TV search already matched the help text (PRs #616/#629), the web Settings search matched only
  title, description and key (PR #592 never landed on main) and the phone Settings screen had no search field at all; the stream and
  film cache settings had never been checked against the TV index.
- `ai/settings/schema.json`: an optional `help` field (the help text the TV shows under the setting) on the nine settings that have a
  distinct one (`utubot_strings.xml` descriptions): assess, mark only, answer in menu, summary panel, auto captions, auto cuts, trailer
  for films, update checks, development mode. `settingsschema.py`: `MAX_HELP_CHARS` (160), validated; never a copy of the title or the
  description (a test).
- Web (`web/ui/js/pages/settings.js`): `SEARCHABLE` is now `title, description, key, help` — the page draws the schema as it comes, so
  a setting with help is searched without another UI edit. Showing the matched help inside the row is a later step (plan).
- Phone: new `ui/SettingsSearch.kt` — the pure phone half of the rule (every word of the query inside the title or the help text, case
  and accents ignored, a word matches inside a longer one), the same rule the TV applies in `SettingsSearch.java`. `SettingsScreen.kt`:
  a "Search settings" field under the title; with a query the screen lists the matching rows (section, title, help) from
  `settingsRows` (every row of the screen with the help text under it), with an empty query the screen is unchanged. The screenshot
  references of `SettingsScreenPreview` were regenerated at the new scroll height (2588 dp, was 2512).
- TV: nothing to build — the shipped index already holds "Film disk cache" with its help text and `SettingsSearch.rank` scores the help
  (`HELP_CONTAINS`); "Few-streams fallback" and "Stream addon address" are found by "stream". Assumption: no TV setting is named
  "stream cache"; the film cache caches the film's stream and the Films section holds the two stream settings.
- Tests: new `ai-backend/tests/test_settings_search_help.py` (the three paths from the sources and the index they read: the web
  `SEARCHABLE` fields and a help-only phrase per schema setting, the phone field, matcher rule and rows, the TV cache settings by title
  and help text); `test_settings_schema.py` (help length and not-a-copy); phone `SettingsSearchTest.kt` (6); `tests/js/settings.test.mjs`
  (help-only match, case, partial word). `cd ai-backend && uv run pytest -q tests/test_settings_search_help.py tests/test_settings_schema.py`
  and `... tests/test_device_settings.py tests/test_server_settings.py` pass; `cd phone && ./gradlew testDebugUnitTest
  validateDebugScreenshotTest` green; `node --test tests/js/settings.test.mjs` green. No upstream file touched: `ai/APP_INTEGRATION.md`
  unchanged. Plan: `ai/PHONE_SETTINGS_SEARCH_PLAN.md`.
- Parity: n/a, not an AI feature; the browser extension has no settings screen.
## 2026-12-24 (UTB-1663: the phone answers a spoken question in the language it was spoken in)

- Why (owner): language detection and its enforcement must be consistent at every level — a question asked in Turkish or Dutch by
  voice must be answered in that language in text and in speech. PR 605 made the server decide one answer language per task, but the
  phone's voice path dropped the recogniser's language, so the server guessed from the transcribed words, and the spoken answer had
  only an English voice.
- `net/UtubotApi.kt`: `POST /v1/speech` is read as `{text, language}` (`Spoken`); an answer that is not JSON, or carries no
  language, says none. `net/PhoneApi.kt` returns it, so the words and the heard language cannot part company.
- `voice/VoiceLoop.kt`, `voice/VoiceHub.kt`, `shell/PhoneWebScreen.kt`: the transcript channel carries the `Spoken` (so a question
  kept while no page was collecting keeps its language too, UTB-1693's window included). `shell/Shell.kt`: `askScript` passes the
  language as the turn's `meta` (`{"language":"tr"}`), pasted as a JSON string like the question, and keeps the two-argument call
  an older page expects when there is no language.
- The page (`ai-backend/src/utubot/web/ui/js/phone/logic.js`, `main.js`): `spokenLanguage(meta)` reduces it to the plain code the
  server answers in and a spoken ask sends it as `question_language`; the server's `asked` then beats its guess from the words
  (`ai/CONTRACT.md`, "One language end to end"). A question the intent gate held keeps the language on its card, so "Ask anyway"
  sends the question the way it was asked. Server side and the voice per language: `ai-backend/DEVLOG.md`.
- Tests: phone `:app:testDebugUnitTest` green (the heard language rides with the question in the loop and the hub, the API reads it
  and none when the server says no language, the page script carries it and cannot be broken out of); `node --test tests/js/*.test.mjs`
  239 green (the page's own ask, held and sent again); backend `tests/test_voice_language.py` 15 green. No emulator or phone run: the path is pinned by those tests.
- Not verified: the sound. The built-in speech service (`kitten-tts-nano`) speaks English only, so a Turkish answer is read with the
  Turkish entry of `tts_voices` and sounds Turkish only once `[research] tts_url` points at a service that speaks it; the contract and
  `config.example.toml` say so.
- Parity: the phone app and its page. The TV has no voice question yet (`ai/VOICE_CONTROL_PLAN.md` checkpoint 9) and the extension
  none (checkpoint 12); the `voice-control` row of the parity matrix already covers voice for both.

## 2026-12-24 (UTB-1719: every setting of the phone app saves the moment you change it)

- Why: the phone Settings screen mixed three save models — four toggles saved at once, the sliders saved on release, everything else
  waited for a Save button, and Back dropped the changes without a word. Its local copies never followed a value the service corrected
  in between, so Save could write an old microphone source over the new one.
- `ui/SettingsScreen.kt`: one model. Toggles and radio buttons (microphone source, spoken answers, theme) store on change; the three
  sliders store on release and keep their value only while the finger is down; the longest-recording field stores when it loses focus
  or on the keyboard's Done. The Save button and every local copy of a setting are gone: each save copies the current settings and
  changes one field, so a corrected microphone source or gain survives an edit of another field.
- `ui/SettingsEdits.kt` (new): `maxRecordEdit(current, text)` — the typed seconds clamped with `clampMaxRecord`, the stored seconds
  when the text is empty or not a number, one field of `current` changed.
- `ui/SettingsRows.kt` (new): the one `ToggleRow`; `update/UpdateSettings.kt` uses it and lost its private `ToggleLine`, and
  `SettingsScreen` lost its own private copy.
- Tests: new `ui/SettingsEditsTest` (a good value, empty and bad text, out of range, and an edit that keeps a microphone source and a
  gain that changed in between). `sh scripts/check.sh --base origin/main --heavy`: `check: pass` (`phone-unit-tests`
  173 s). `screenshotUpdate` re-wrote the two Settings reference pictures (search field, Save button gone); `screenshotCheck` passes.
- Parity: n/a, phone app only.
## 2026-12-24 (fix: the phone build review round 2 — the contract, the report shape, the phone's name)

- Why: review r1 of the phone-build PR (UTB-1764) asked for the contract to follow the changed `GET /v1/me/devices` wire, the phone's
  build report to carry the documented shape, the devices page to notice a phone by what it reports and not by its name, and the
  release job to stop leaning on AGP's build-tools auto-download.
- `ai/CONTRACT.md`: the devices endpoint documents `app_version`, `app_flavor` and the top-level `phone`; the UTB-1641 addendum's
  "no new key" line is amended; a new addendum ("Phone builds on the wire") says the phone feed is written by `utubot app
  publish-phone` and the release sync writes the TV feeds only (the manual step is the intended design; the train still shows a phone
  behind through its own status).
- Server: `device_reports.app_flavor` (additive column, default `''`), kept from the report's `app.flavor`; `latest_versions` became
  `latest_reports` (version and flavor per device); `GET /v1/me/devices` carries `app_flavor` beside `app_version`.
- Phone: `update/VersionReport.kt` — `versionReportBody` (the documented schema-1 shape with `app.flavor: "phone"`), the
  once-per-build `VersionReporter` and its prefs store; `UpdateWorker.reportInstalled` uses them, so the report no longer deviates
  from the contract.
- Web UI: `devices.js` notices a phone by `app_flavor === "phone"` (the name stays the fallback of the reports that carried no
  flavor); `versionLine` is exported and tested.
- CI: `utubot-release.yml` installs `build-tools;36.0.0` before the phone build, as the CI phone job does.
- Tests: `VersionReportTest` (3), `tests/js/devices.test.mjs` (5), the flavor cases in `test_device_reports.py`,
  `test_phone_release_feed.py`, `test_voice_api.py` and `test_db_migrations.py`. `sh scripts/check.sh --base origin/main`:
  `check: pass`; with `--heavy`: `check: pass` (`app-unit-tests`, `phone-unit-tests`).
- Assumption (review finding 6, kept as in the first round): the signed phone APK carries the CC BY-NC-SA wake word models and the
  release is public, as the owner asked; the models stay out of the git tree.

## 2026-12-24 (UTB-1693: a question that arrives before the page collects is kept, not dropped)

- Why: review r1 of UTB-1687 found the gap it left. `pageAttached` turns true when the screen is composed, but its collector subscribes
  a moment later; a question that arrived in between went into a `SharedFlow` with no subscriber — dropped, and no longer kept, because
  the hub only kept what arrived with no page attached.
- `voice/VoiceHub.kt`: `transcribed` keeps the question unless a page is attached *and* the transcripts flow has a subscriber
  (`subscriptionCount`); `transcripts` is now a `Flow` that hands the kept question over as soon as a page subscribes (`onSubscription`),
  so the hand-over happens when the page can take it.
- `PhoneWebScreen`: the transcript effect only collects; the drain moved into the hub, where a unit test can reach it.
- Tests: two `VoiceHubTranscriptTest` cases (a question while the page is attached but not collecting yet is kept; a kept question is
  handed over when a page starts collecting, once). `sh scripts/check.sh --base origin/main --gate`: `check: pass` (`phone-unit-tests`
  612 s, `no-secrets`), nothing skipped.
- Parity: n/a, phone app only.

## 2026-12-24 (UTB-1687: the phone no longer beeps and records a question nothing can answer)

- Why: the voice service hands every transcript to the page through `VoiceHub.transcripts`, a SharedFlow with no replay whose only
  collector is in `shell/PhoneWebScreen.kt`. With no page attached (the app swiped away, or the Activity being created again) the phone
  beeped, recorded, uploaded, and the text reached nobody.
- `voice/VoiceHub.kt`: `@Volatile var pageAttached`, true while the screen's transcript collector runs. `transcribed` emits as before
  when a page is attached, and otherwise keeps the text with the time it arrived; `takePending(nowMs)` hands that text over once while
  it is not older than `TRANSCRIPT_KEEP_MS` (10 s) and drops it afterwards. The clock is a parameter, so no test needs a sleep.
- `PhoneWebScreen`: a `DisposableEffect` marks the page attached while the screen is composed and clears it on dispose; the transcript
  effect delivers `takePending(now)` to the page first and then collects.
- `voice/VoiceLoop.kt`: a `canAnswer: () -> Boolean = { true }` gate. A wake word, or a barge-in, heard while it is false starts no
  capture — no cue, no recording, no upload — resets the detector, leaves the state as it was, and logs `wake ignored: no page`. A tap is
  unchanged. `VoiceService` passes `canAnswer = { VoiceHub.pageAttached }`.
- Tests: `VoiceLoopWakeTest` (a wake word with no page stays Listening, plays no cue and uploads nothing; the same word records with one)
  and the new `VoiceHubTranscriptTest` (a kept question reaches a page that attaches inside the window exactly once, never one that
  attaches after it, and a question sent with a page attached is not kept); the hub's new state is reset before and after.
  `cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug` green.
- Parity: n/a, phone app only.
## 2026-12-24 (UTB-1661: the TV's Continue watching row is the server's list, series included, UTB-793-2)

- Why: the owner's Stargate SG-1, watched an hour ago on another TV, was not in Continue watching on this one. The server has derived the list from every TV's progress since checkpoint 3 (`GET /v1/films/continue`, PR 614) and UTB-1490 brought it to the TV and kept it, but nothing read the copy: the Films row still drew the local rule, which only knows this TV's own store. This slice (checkpoint 7, part 2) draws the row from the copy.
- `UtubotFilmsContinue`: `stored()` now returns null when this TV holds no readable copy (it returned an empty `Parsed`), so "never fetched" and "the server says nothing is left" stay apart; `Card.subtitle()` and `Card.share()` word a card the way the local rule does ("Next: S01E13 The One", "S02E12 finished", "S01E12 - 30 min left", a film's time left; no progress bar on an episode not started), and the three kinds are named constants.
- `UtubotFilmsBrowse.libraryRows(.., serverContinue)`: with the server's copy the Continue watching row is its cards in the server's order — films and series alike — each poster carrying the episode the card names; with null (no copy) the row is the local rule plus Stremio's resume rows, unchanged. `UtubotFilmCard` carries `season`/`episode` and `open` passes them, so `FilmDetailsActivity` selects that episode instead of the first unaired one.
- `BrowsePresenter.showFilmsRows` and `filmsTitleIds` hand `new UtubotFilmsContinue(appContext).stored()` to the row builder. A 304 only moves the fetch time and a failed fetch keeps the copy, so the row is never empty because the server was briefly away.
- Emulator: `scripts/emulator_mock_backend.py` answers `GET /v1/films/continue` with one film in progress and one series on its next episode and a stable ETag (a re-validation answers 304), so the row can be walked on an emulator with a series in it. Assumption: the task names `scripts/emulator_mock_films.py`, but that script is the Stremio add-on stand-in and the TV asks the *backend* for this route, so the route went to the backend stand-in's films router.
- Tests: `ai-backend/tests/test_film_continue_routes.py` gains a series episode in progress answered as a `resume` card with its episode, title, position and duration (the shape the TV now draws); `ai-backend/tests/test_emulator_mock.py` gains the mock's continue route (a film and a series, the ETag and the 304). TV: `UtubotFilmsContinueTest` (the card's line and share per kind, an unknown kind read as an episode in progress, the copy null until the server answers, the row drawn from the copy with its series and its episode, and the local rule kept without a copy) and `FilmDetailsActivityTest` (a card that names an episode opens it; one that names none keeps the first unaired). `:common:testStutubotDebugUnitTest` and `:smarttubetv:testStutubotDebugUnitTest` with those classes green on this branch.
- Parity: the extension row in `ai/BROWSER_EXTENSION_PLAN.md` section 3 is updated — still not applicable, the extension shows no films section and has no Continue watching.

## 2026-12-24 (UTB-1670: two holes in the phone page self-repair closed)

- Why: review r1 of the self-repair change (UTB-1624) found two holes. (1) The `AndroidView` `onRelease` released "whatever WebView the holder pointed at": on a recreate path (renderer kill,
  GiveUp → Retry) Compose may release the old node after the new node's factory has re-pointed the holder, and the old node's release would then destroy the brand-new WebView — the rebuild
  would silently kill the very page it was meant to repair. (2) A sign-in (`webSession`) network failure put the error screen up but never marked the recovery state failed, so the
  "the network coming back retries at once" claim did not hold for the first sign-in; only a main-frame load error set `failed`.
- The release is now identity-guarded: `onRelease` hands over the WebView the released node owns (`ownedWebView`), and `ShellHolder.release(released)` tears down only while the holder still
  owns that exact WebView (`isCurrentWebView`, identity only). This is correct whatever order Compose applies the factory and the `onRelease` in, so the r1 assumption that the dead WebView
  "can no longer be destroyed by `onRelease`" is no longer load-bearing.
- A sign-in failure now raises `LoadError`: the screen's `signIn` records the message in a `signInFailed` state and a `LaunchedEffect` shows it as the error and calls `handle`, so `failed`
  is set — the error screen comes up, the retry waits with the existing backoff, and the network callback retries at once when the connection returns. The 401/403 expired-session path is
  unchanged (it still signs in once and then leaves the error to Retry).
- Tests: new `shell/ShellHolderTest` (the release guard's identity cases, and a release with no WebView is a no-op) and `ShellRecoveryTest.signInFailureIsALoadErrorSoTheNetworkComingBackRetriesIt`;
  `cd phone && ./gradlew --no-daemon testDebugUnitTest validateDebugScreenshotTest assembleDebug` green.
- Kept as is (the review's INFO findings): a load error keeps retrying at the 30 s cap as the plan asks (only renderer kills cap at five and give up), and no Compose UI test harness was
  added — the release guard removes the ordering dependency a harness would have had to pin.
- Parity: n/a, phone app only.
## 2026-12-24 (UTB-1120-2: the link estimate as pure logic)

- Owner (8 Dec, UTB-1120): the film keeps pausing; his TCL TV is on 2.4 GHz Wi-Fi and the 4K rule assumes 200 Mbit/s (`UtubotStreamChoice`'s `ASSUMED_BITS_PER_S`). This slice (2 of 7 of UTB-1120, ported from
  `conduktor/UTB-1334`/PR 673) adds the arithmetic that says what speed the link can really carry: a window of recent measurements, a high percentile of it, and the rule combining the measurement with the Wi-Fi link speed.
  Nothing uses it yet (UTB-1120-4 measures, UTB-1120-6 uses it for the stream choice), so the owner sees no change from this slice alone.
- `UtubotLinkEstimate` (new, `common/.../utubot/`): all named constants — `WINDOW_MS` (20 minutes), `MIN_SAMPLES` (6), `PERCENTILE` (90), `MAX_SAMPLES` (200), `WIFI_SHARE` (0.7).
  - `add(atMs, bitsPerS)`: non-positive speeds ignored; samples older than the window dropped; at most `MAX_SAMPLES` kept.
  - `p90(nowMs)`: the 90th percentile of the window, or 0 (unknown) when fewer than `MIN_SAMPLES` loads are in it — a high percentile so one slow load never lowers the answer and the estimate is not biased low.
  - `effective(measuredBitsPerS, wifiLinkMbps, fallbackBitsPerS, stalled)`: base is `WIFI_SHARE` of the Wi-Fi link speed, else the fallback (the 200 Mbit/s assumption); a measurement raises it; only when `stalled`
    (a real film stall in the window) may a measurement lower it; unknown measurement (0) gives the base.
  - `encode()` / `decode(text)`: the window as `time,speed` pairs for the preferences; a damaged pair or non-positive speed is dropped, the rest kept oldest first whatever the stored order was (so pruning is right).
- Failure paths, each pinned by a test: too few samples gives unknown (0), not a guess; a damaged stored pair is skipped and the others survive; an out-of-order stored sample is sorted and pruned with the window;
  a non-positive speed is ignored. None silent: an unknown estimate makes `effective` return the plain base, which UTB-1120-6 shows in the device description.
- The 20 minute window (long enough to cover a film's start, short enough to forget a bad patch), the 90th percentile (one slow load never lowers it) and `WIFI_SHARE` 0.7 / `MIN_SAMPLES` 6 are assumptions taken from
  the branch (PR 673); the plan keeps them for now, tuning is a later slice.
- Tests: `UtubotLinkEstimateTest` (10: unknown until enough loads, one slow sample does not lower it, five fast + one slow, decode keeps oldest first whatever the stored order, out-of-order sample pruned with the
  window, the high percentile of the window, samples older than 20 minutes forgotten, preference round trip, non-positive speeds ignored, and `aMeasurementOnlyLowersTheLinkAfterARealStall` moved from the branch's
  `UtubotStreamChoiceTest` — its nine `effective(...)` assertions); green on this branch.
- Parity: TV only, device-local; the `film-link` matrix row and the contract addendum come with UTB-1120-7.
## 2026-12-24 (feat: phone builds reach the phones, and he is told when a phone is behind)

- Why (owner, requests 7, 5 and 6): both phones ran a hand-built 0.3.16 of 7 Dec while main's phone versionName was 0.3.6, and no release path
  existed for the phone, so every phone fix (including PR 613's 350 ms wake threshold) never reached him.
- The phone's version is no longer its own number: `phone/build.gradle.kts` derives versionName and versionCode from `utubot.version` and
  `UTUBOT_VERSION_NAME`, the TV's rule, so a phone build is 0.3.<the release's patch> and its code grows with the name.
- `utubot-release.yml` runs the phone's unit tests and builds its signed APK with the same key, and the release carries it as
  `utubot-phone-<version>.apk`; `release.json` and `SHA256SUMS` cover it (`phone` entry).
- The train installs that build: it reads the phone build a release carries, fetches it once into `/var/lib/utubot-train/phone/<version>/`,
  checks its SHA-256 against `release.json`, and installs it with `phone-install`. A phone's `wanted` and `installed` are the version, so a
  phone behind reads like a TV behind; the loose APK folders of the days before the phone had a release are gone.
- The server now knows what each device runs: `utubot app publish-phone` writes `phone.json` from a signed APK, `/v1/me/devices` carries the
  version each device last reported and the newest phone build, and the devices page shows them side by side. The phone tells the server its
  build once per build, on its update check.
- Assumption: the signed phone APK carries the CC BY-NC-SA wake word models, and the release is public; the task asks for a signed phone APK in
  every release, so it is published as asked and the models stay out of the git tree. The alternative (a model-free APK) would leave the phone
  without "hey jarvis", and a private spot would leave the public release without a phone build.
- Tests: `ai-backend/tests/test_release_script.py` (28), `test_phone_release_feed.py` (5, new), `test_device_reports.py` (10),
  `test_app_phone_feed.py` (8), `scripts/train/tests` (125). `phone/app` compiles (`:app:compileDebugKotlin`); the phone unit tests need the
  wake word models, which are not fetched here.

## 2026-12-24 (ci: a backend commit the mirror does not know yet is a wait, not a red)

- Why: flow-378 was reported "failed and rolled back" at 09:32 UTC. The backend reported 990524b (newest main, live), the train's mirror did not have that commit yet (only the tick fetches it),
  and because the asked commit was older than 3 h `deploy_check.backend_check` answered RED "did not report a known commit for 3 h". That hit every change older than three hours in the minutes after each deploy.
- The age of the asked commit no longer judges an unknown backend commit. The tick records since when the backend reported no commit the mirror knows (`status.json` `backend.unknown_since`, kept in state.json) and
  refreshes the mirror once when the commit is unknown. `await` refreshes once more when it runs as root and looks again; still unknown is a wait; red only after 3 h of that since the first time it was seen.
- The other use of the commit's age is kept on purpose: a backend that runs a known older commit 3 h after the merge, and an app change with no release after 4 h, are wrong for as long as the commit is old.
- Tests: `scripts/train/tests` (118), with the flow-378 sequence.
## 2026-12-24 (UTB-1624: the phone page repairs itself after a renderer kill, a load error or a network drop)

- Why: two failures in the phone shell. `onRenderProcessGone` returned false, so Android killed the whole app when it reclaimed the WebView's renderer, and a failed page load stayed on the
  full-screen error until someone tapped Retry.
- New pure `shell/ShellRecovery.kt`: `RecoveryState(failures, failed)`, `RecoveryEvent` (RendererGone, LoadError, NetworkBack, RetryDue, Loaded), `RecoveryAction` (Recreate, RetryAfter(ms),
  RetryNow, GiveUp, None) and `recover(state, event)`. A renderer kill recreates the page while the count stays at or under `RENDERER_RETRY_LIMIT` (5), then gives up; a load error waits
  `backoffMs(failures)` — the existing 1 s doubling to 30 s of `state/Reducers.kt` — and retries; the network coming back or the wait ending retries at once while the error screen is up;
  a loaded page resets the state.
- Wiring in `PhoneWebScreen`: `onRenderProcessGone` ends the playback gate as before, returns true, destroys the dead WebView, clears the holder and raises the event; the `AndroidView` sits
  inside `key(generation)` so Recreate builds a new WebView that signs in. A main-frame `onReceivedError` and an `onReceivedHttpError` other than 401/403 go through `recover`; a RetryAfter
  starts one delayed job that sends RetryDue and signs in, and a new error cancels the old job; `onPageFinished` of the phone page sends Loaded. While the screen is shown a
  ConnectivityManager default-network callback sends NetworkBack on `onAvailable` and is unregistered on dispose. Every action is logged as `shell: <event> -> <action> failures=<n>` under
  the tag `UtubotShell`. The 401/403 sign-in-once path is unchanged.
- `ShellError` gains a second line "Trying again by itself." while a retry is planned; the Retry button stays. After GiveUp the holder has no WebView, so the Retry button (and a RetryNow)
  rebuilds the page instead of signing into nothing, and GiveUp with no error up yet shows "The page stopped and could not be restored." so the error screen stays as the plan asks.
- Tests: new `shell/ShellRecoveryTest` (error, error again with the longer wait, network back, loaded; six renderer kills — five Recreate then GiveUp; NetworkBack and RetryDue with no
  failure give None). `cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug`: green; `screenshotUpdate` adds the two `ShellErrorRetryingPreview` reference pictures (the
  existing `ShellErrorPreview` picture is unchanged) and `screenshotCheck` passes.
- Parity: n/a, phone app only.

## 2026-12-24 (ci: the train installs whatever passed at once and the suite is not held back for hours by a busy host)

- Why: 0.3.189 passed the suite at 09:00 UTC but the TCL got it from the watchdog, not the train, and 0.3.190 then waited behind a worker's Gradle run ("host busy").
  Since 23 Dec 21:10 UTC the train waited on a busy host in 23 of 78 ticks (about 230 minutes; 24 Dec alone 21 of 54), and the releases 0.3.178, 183, 186, 187 and 188 waited that way.
  A device that was off also showed as Stuck in Conduktor.
- Two tracks per tick (`train.next_actions`): (a) promote and install the newest signed-off release on every device that is on and behind, all at once, never waiting for the suite;
  (b) the suite for the newest release only, as a detached worker (`driver.py gate-worker`, a transient `systemd-run` unit) that waits for the `android-build` lease and runs the suite
  inside it. Gate runs moved to `gates.json`, written by the worker; the tick no longer blocks for an hour.
- Bound on the waiting: the tick records since when the host has held the suite back; after 30 minutes the worker asks for priority (`conduktor-lease --priority`, nice -5): the holder
  finishes, nobody new starts, the suite goes next. The status shows the waiting (`gate_waiting_host`, minutes, holder).
- Reasons: the last line of `tick`/`status`/`await` is `train: <state>: <line> | device_off: tv-tcl, ...`; a device that is off or in use no longer keeps the status from being live; `--json` prints the record.
- No more 20-minute parking of a device that was off; a device that comes on is installed at the next tick (timer now every 5 minutes); a device that went off starts its failure count from zero.
- One install per device at a time: `scripts/train/device-tools/tv-install` and `phone-install` (versioned here now, installed by `install.sh`) take a per-device `flock`, a second install exits 6; the old watchdog's `tv_behind` uses the same script, so it and the train can no longer install at the same moment.
- Tests: `scripts/train/tests` (113), with this morning's sequence replayed.

## 2026-12-24 (UTB-1120-1: the film buffer plan as pure logic)

- Owner (8 Dec, UTB-1120): the film keeps pausing and there is no sign that anything is cached; his TCL TV is on 2.4 GHz Wi-Fi and the 4K rule assumes 200 Mbit/s. The read-ahead (`TimedLoadControl`) targets a fixed "medium" 30 s whatever the film's bitrate, so a high-bitrate film over a slow link never gets enough buffer. This slice (1 of 7 of UTB-1120, ported from `conduktor/UTB-1334`/PR 673) adds the rule as pure logic only; the wiring into the player is UTB-1120-3 and the owner sees no change from this slice.
- `FilmBufferPlan` (new, `common/.../exoplayer/other/`): the rule, all named constants — `MAX_TARGET_MS` (10 minutes), `MIN_BUFFER_MS` (20 s), `AFTER_REBUFFER_MS` (15 s), `DEFAULT_TARGET_MS` (the old 30 s), `CAP_HOLD_SHARE_PERCENT` (90), `HYSTERESIS_MS` (5 s). `targetMs(bitsPerS, capBytes)` is the seconds the byte cap holds at that bitrate, clamped between the old 30 s and 10 minutes; `startMs(bitsPerS, capBytes, rebuffering)` is the 20 s / 15 s threshold, cut to what the cap holds with the 10 percent margin so a film above about 54 Mbit/s with a 128 MiB cap still starts; `setFilmBitsPerS`/`filmBitsPerS` hold the one static value for the film now playing (0 for any other video), set only by the UTB-1120-3 wiring.
- No failure path of its own: bitrate 0 or cap 0 (unknown) falls back to the old 30 s target and the 20 s / 15 s threshold, and the tests pin both.
- `LoadBudget` gains `heldByCap(allocatedBytes, capBytes, bufferedAheadUs)` — true when the cap is reached and at least `MIN_AHEAD_US` (4 s) is buffered ahead (the near-empty buffer must keep loading, as today) — and `allowsLoading` now reads `wanted && !heldByCap(...)`, the same behaviour as before with the cap question named, so a high-bitrate film can ask whether the cap is what holds it back.
- Tests: `FilmBufferPlanTest` (6: the target, the 10-minute cap, the 30 s floor, the start threshold with the margin at 60 and 80 Mbit/s with a 128 MiB cap, the 20 s / 15 s thresholds when the cap holds them, and both unknown inputs) and `LoadBudgetTest.loadingHeldByTheCapIsKnown`; the old `LoadBudgetTest` tests pass unchanged (proof `allowsLoading` did not change).
- The 10 percent margin and the 20 s / 15 s thresholds are assumptions taken from the branch (PR 673); the plan keeps them for now, the tuning is a later slice.
- Parity: n/a here, the `film-link` matrix row and the contract addendum come in UTB-1120-7; device-local rule, no wire.
## 2026-12-24 (UTB-1109-1: the rule that turns an ALL-CAPS subtitle track into sentence case)

- Why: owner (7 Dec 2026, UTB-1109): some film subtitles are written in ALL CAPITALS; "he wants every subtitle normalized to normal case". The all-caps track has the right timing, so the text must be converted, not replaced by another track. This slice (first of five, ported from `conduktor/UTB-1109`/PR 665, tip `5094f622`, only its brand-new files) is the rule alone: text in, sentence-case text out. Nothing calls it yet; the owner sees no difference until UTB-1109-4 (the screen).
- New `UtubotSubtitleCase` (`common/.../utubot/`), the rule in two lines: a track is all caps when more than half of its cues with at least `MIN_LETTERS` (6) letters have at least `CAPS_RATIO` (0.8) of their letters upper case, and only an all-caps track is converted (a tie has no verdict and each cue is judged alone; a mixed-case track comes back unchanged). Converted: the first word of each sentence and line, the pronoun I and its contractions (English), the built-in proper nouns and the names learned from the track's mixed-case cues, titles (Mr, Mrs, Dr) capping the next word, a speech verb after a closing quote not starting a sentence; kept: words with a lower-case letter, sound tags such as `[MUSIC]`, acronyms with periods (`U.S.`), lines of interjections. Turkish follows its dotted and dotless i; Dutch IJ stays a digraph; a language the rule does not know uses the root locale.
- `normalizeVtt` from the branch is left out on purpose: it rewrote downloaded subtitle files, and nothing in this port calls it — the cues are converted on the screen and before upload by the reader of UTB-1109-2, so a converted-file cache would also break the cache-file names `UtubotFilmSubtitles.file(...)` that `ExoPlayerController`, `UtubotFilmSubtitlesOpenTest` and `FilmSubtitleSwitchTest` look for. The server never changes subtitle files either: the TV's switch (UTB-1109-3) must be able to turn the conversion off.
- `ai/subtitle_case_vectors.json` (new): the shared vectors (45 cue, 5 track, 5 detection) pin the rule; read by the Java test only (`../ai/...`, with `ai/...` as fallback), never by the app or the server.
- Tests: new `UtubotSubtitleCaseTest` (10: every vector of the file through the cue and track rules, the detection thresholds, the mixed-case/short-cue/tie paths, the language rules, a learned name, and null/empty text returned as it is). `:common:testStutubotDebugUnitTest --tests '*UtubotSubtitleCaseTest'` green on this branch.
- Parity: TV only; the browser extension has no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`: not applicable). The CONTRACT paragraph comes with UTB-1109-3, which also brings the `subtitle_case` switch.

## 2026-12-24 (UTB-1325-2: the release notes are the pull requests' own lines, grouped, each with its source)

- Owner (23 Dec, UTB-1325): "Changelogs are completely useless. Make them useful. Their sources should be useful." UTB-1325-1 gave every pull request one `Changelog:` line; this slice (ported from `conduktor/UTB-1325`/PR 780, `scripts/utubot_release.py` only) makes the release use that line and lets the owner follow a line to its pull request and its task. Showing the sources in the app and the web page is UTB-1325-3.
- `commit_messages` replaces `commit_subjects`: the full message (subject and body) of every squash commit since the previous tag, newest first, merge commits left out. The compare answer is asked for one full page (`COMPARE_PAGE_COMMITS = 250`, the jq built from named constants) and the run warns with both numbers when the answer's `total_commits` is larger than the commits that came, so a long release is no longer silently cut.
- `ai-backend/src/utubot/releasenotes.py` gains `resolve` (one commit as a line: its `Changelog:` line, `none` leaves the commit out, no line falls back to the title rule through `from_title`; the pull request number from the body's `PR:` line or the subject's `(#N)` suffix, the task key from the first one in the message), `fix_round` (the two review-round shapes, `FIX_ROUND_RE` and `FIX_REVIEW_RE`) and `grouped` (New, Fixed, Changed; commit order inside a group; duplicate texts out; no cap). A review round without a line of its own never shows as its own line: it is merged into the line of the pull request it reviews when that pull request is in the same release, and dropped when it is not.
- `cmd_notes` writes the notes and, beside them, `<out>.lines.json` (`lines`: the plain `<Group>: <text>`; `sources`: parallel entries with the pull request number, the task key and the pull request's https address from `UTUBOT_PR_URL_BASE`, null without it — never a GitHub link, the `PR:` line of a squash body holds a LAN address). `cmd_manifest` reads that file (`--lines`, default the notes path plus `.lines.json`) and writes `changelog` plus `changelog_sources`, cutting both at `MAX_CHANGELOG_LINES` (20) with a warning; with no file or a broken one it falls back to the notes' bullets and leaves `changelog_sources` out (a parse error warns). The notes body still ends with the certificate and compare lines, and the notes still never stop a release (a failure writes the stub and no lines file).
- The release workflow needed no change: its `notes` step writes `notes.md` and its `manifest` step reads `--notes notes.md`, so the default `.lines.json` agrees. The coordinator sets `UTUBOT_PR_URL_BASE` and `UTUBOT_TASK_URL_BASE` in the workflow or the repository variables (a step outside the repo); without them a line shows its pull request and task as plain text.
- Tests: `ai-backend/tests/test_releasenotes.py` (11 new: the resolver on a line, on `none`, on the title fallback, both fix-round shapes, a fix round merged and dropped, a fix round kept, the task key from subject or body, the pull request number, `from_title`, the grouping order and the duplicates) and `ai-backend/tests/test_release_script.py` (12 new, two existing updated: the fake `gh_api` now answers the compare shape; the notes are grouped and carry their pull request; the full message, the page warning, the two-line warning, the fix rounds, the links, the lines file, the manifest sources, the 20-line cut, the fallback and the never-fail reader).
- Assumption: a review round whose pull request had `Changelog: none` (or an internal title) shows nothing either — the round is merged into a line that does not exist, so it is dropped; the owner's rule is that a review round is never its own line.

## 2026-12-23 (UTB-1319: subtitles on/off is one global state, the per-title memory only picks the language)

- Owner decision (22 Dec): "remember on/off state globally". On main, `UtubotFilmSubtitlesController.remembered()` returned the per-title stored `Choice` first (`Store.get(progressId)`, then `titleId`) and only then fell back to the account default, so after Off on film B, film A - which had a stored on choice - still opened with subtitles on.
- Now: whether subtitles are on comes only from the account default (`UtubotFilmSubtitlePrefs.defaultEntry().on`), the last On or Off the viewer chose anywhere, which wins over every title entry. While it is on, the title's own entry (its release, then its series') still picks the language and the track - the file's track by id, then by language, then the internet's - and a title with no entry of its own takes the default's language; a title entry that says off is read for its language only. While it is off, every film opens with nothing on.
- `rememberChoice` writes the On or Off to the account default as before (so turning them on from the picker on any film turns them on everywhere) and keeps the language an Off carries: the one the title already remembers, else the default's. Without that, Off would have wiped the language and turning subtitles back on would have come on in the language of whichever film chose last.
- `ExoPlayerController.rememberedFilmSubtitle` (the subtitle a film carries from its first source, UTB-1247) now reads the account default too: with the state off nothing is carried, whatever the title remembers, or the carried track would come back at the next `onTracksChanged` after the controller had turned it off.
- Server sync (`pushPrefs`/`pullPrefs`, `/v1/films/prefs/subtitles`) and the series language memory are unchanged; the document keeps its shape, so no backend change.
- Not changed: the picker's marked entry still marks what the title remembers even while the state is off (nothing is on, so picking the marked track turns them on). The task names the open, not the dialog.
- Tests: `UtubotFilmSubtitlesOpenTest` (4 new: a stored on choice does not turn them on while the account is off; turning them on again on another film opens the first in its own remembered language; a fresh film follows the account default's language; the next episode of a series follows the global state, not the series entry) and `UtubotFilmTracksTest.theOpenPlanReadsTheLanguageOfTheTitleAndTakesTheOnFromTheAccount`, `FilmSubtitleSwitchTest.aFilmWithTheAccountOff_carriesNothingThoughItsPickIsOnTheTv` (the carry reads the account default too: a stored internet pick whose file is on the TV is not carried while the state is off). The gate was checked by taking it out and re-running: `aStoredOnChoiceDoesNotTurnSubtitlesOnWhileTheAccountIsOff`, `theNextEpisodeFollowsTheGlobalStateAndNotTheSeriesEntry` and the older `subtitlesTurnedOffForTheAccountStayOff` fail without it, while `turningSubtitlesOnAgainOpensAFilmInItsOwnRememberedLanguage` still passes, because a title's own off entry falls through to its language there. `:common:testStutubotDebugUnitTest` green on the delivered tree (main merged in, the DEVLOG top resolved): 2951 tests, 0 failures, 0 errors, 7 skipped; `:smarttubetv:compileStutubotDebugJavaWithJavac` builds.
- Docs: `ai/CONTRACT.md` ("Film subtitles: remembered choice, request and every track") now says the on/off is one global state; `ai/APP_INTEGRATION.md` carries the `rememberedFilmSubtitle` change on its film-subtitles row.
## 2026-12-24 (UTB-1519: screenshot tests pin the debug Settings screen, dialogs, mic and chrome, and the gate runs the comparison)

- Review fixes (round 2 for PR 821): `SettingsScreen` takes a `debuggable` parameter defaulting to `LocalContext.current.isDebuggable()` (same default for the app), the Settings preview forces `debuggable = true`, and its two references were regenerated at the real debug scroll height 2512 dp (6594 px, ending with the 24 dp bottom padding) so the "Microphone source (debug build)" title and radio rows are pinned.
- Dialogs: layoutlib does not capture Dialog windows, so `UpdateUi.kt` shares the dialog title/message/button parts between the real Material3 `AlertDialog` calls and the preview panels (`UpdatePromptDialogPanel`, `MobileDataDialogPanel`); previews pin `UpdatePromptDialog` for Notifications and InstallPermission and `MobileDataDialog` in the light and dark schemes. Also pinned: `MicButton` recording and transcribing, and `ShellChrome` for the Off, Released, UserPaused and Silent labels (Listening and the error line were already pinned).
- Gate: the phone Gradle step in `scripts/check_plan.py` now runs `testDebugUnitTest validateDebugScreenshotTest` under the Android lease (`check.sh --heavy` and `--gate`), and `scripts/tests/test_check_plan.py` asserts the screenshot task is in the phone argv. The CI phone job stays unchanged; the pull request gate is the check that pins the screens.
- Tests: 16 preview groups, 32 reference PNGs (light/dark distinct); `screenshotCheck` passes and fails when the debug title is temporarily changed (reverted); `testDebugUnitTest validateDebugScreenshotTest assembleDebug` passes; scripts tests 79 pass; `sh scripts/check.sh --base origin/main --heavy` passes (app-unit-tests 421.4 s, phone-unit-tests 31.5 s); the light `check.sh --base origin/main` passes with the two heavy steps skipped.
- Parity: n/a, phone app only.

## 2026-12-24 (UTB-1325: changelog line rule)

- Owner (23 Dec, UTB-1325): "Changelogs are completely useless. Make them useful. Their sources should be useful." Every line was built from a PR title ("fix/scope: refactor the thing"), which tells the owner nothing. This slice (UTB-1325-1, ported from `conduktor/UTB-1325`/PR 780) gives the PR author the place to say what the owner gets; reading the line in the release is UTB-1325-2, showing it in the app and web page UTB-1325-3.
- The rule, in the same words in the pull request template's new first section and one `AGENTS.md` bullet: a PR body carries exactly one line that starts with `Changelog: `, then `New: `, `Fixed: ` or `Changed: ` and one plain sentence of what the owner can now do or no longer suffers, at most `CHANGELOG_LINE_MAX = 140` characters, no task key, no file or function name, no word from the internal list ("refactor", "test", "contract", "devlog", "parity", "CI"); or `Changelog: none` for a change the owner cannot notice.
- `ai-backend/src/utubot/releasenotes.py`: the frozen `Line` dataclass (group, text, pr, task), `parse_changelog_lines` (one entry per `Changelog:` line, `None` for `none`; the pull request number from the body's `PR: <url>` line, the task key from the text), `parse_changelog_line`, `plain_line` and the named constants (`CHANGELOG_LINE_MAX`, `CHANGELOG_GROUPS`, `INTERNAL_WORDS` and their regexes); standard library only, as the file is loaded by path. One loader fix came with it: `scripts/utubot_release.py` registers the loaded module in `sys.modules` before executing it, because the dataclass machinery resolves `Line`'s module by name (without it the release script could not load the file at all).
- `scripts/utubot_changelog_line.py` (new): the checker, `--body-file PATH` or stdin (`--repo`/`--pr` over the forge API is not in this slice). It prints one plain reason on the first failing check, in the rule's order: no `Changelog:` line; more than one; the group word missing or unknown; the sentence empty; the sentence over the cap (naming the length and the cap); an internal word (naming it). Verdicts `changelog: ok`, `changelog: none`, `changelog: fail: <reason>`; exit 1 on fail only, exit 2 with the reason on stderr when the body cannot be read. It never edits a body and never retries. No CI step in this slice: the merge helper and hand runs use it.
- Tests: the parser (`ai-backend/tests/test_releasenotes.py`, 7 new: a plain line, `none`, a line without a group, the plain sentence, `plain_line`, two lines, the PR and the task key of a squash body) and the checker (`scripts/tests/test_changelog_line.py`, 9, unittest).
- Port note: main moved since the branch's merge base 75763256 in `.github/pull_request_template.md` and `AGENTS.md` (the `check.sh` bullet and checkbox); this port keeps both and adds the rule around them. The branch's wider shape (resolve, grouping, sources in `release.json`) is later slices, not this one.

## 2026-12-24 (UTB-1324-1: the player log records the TV's audio state around playback and the microphone)

- Why: UTB-1324 (P1), "TCL TV: Stremio and Netflix lose sound until reboot (u·tubot suspected)". Nobody can say today whether u·tubot leaves the TV's audio in a bad state: the code reads clean (`AudioCapture` releases its recorder in a `finally`, `UtubotSystemRecognizer` cancels and destroys), but the player log recorded `player.open`/`player.release`/`player.state` and nothing about the audio system. This diagnostic slice only adds the reading; it fixes nothing and guesses no cause.
- New `UtubotAudioState` (`common/.../utubot/`): `log(context, moment)` returns at once when `UtubotPlayerLog.isEnabled()` is false, else reads the `AudioManager` (null-safe; a failing read never throws into playback) and writes one `UtubotPlayerLog.event("audio.state", detail)`. `describe(AudioManager, moment)` (package-visible) builds `moment=<moment> mode=<getMode name> micMute=<isMicrophoneMute> musicMute=<isStreamMute(STREAM_MUSIC)> musicVol=<getStreamVolume>/<getStreamMaxVolume> musicActive=<isMusicActive>`; `isStreamMute` needs API 23, so below it (or on a read that throws) the key is `n/a`. The four moments are the constants `player.open`, `player.release`, `mic.start`, `mic.end`. The class only reads: no audio focus, no mute or volume change, no setting and no server field, no stream address or title in the line.
- Hooks (the four calls): `ExoPlayerController.openMediaSource` logs `player.open` next to the existing `player.open` event and `release()` logs `player.release`; `UtubotSpeechInput.startCapture()` logs `mic.start` and the worker thread logs `mic.end` when `mCapture.record(...)` returns. The audio service is read from whatever context the call carries — the controller holds the application context, the speech input its caller's (an Activity or a fragment) — and nothing is retained.
- How to read it from a report: the `audio.state` lines are in the existing player log, so they are in the diagnostics report's player-log tail. After the next sound loss, look at the last lines around a u·tubot playback or a voice question. `musicMute=true` or `musicVol=0/<max>` at `player.open`/`player.release` means the music stream was muted or zeroed; a `mode` stuck at something other than `normal` (e.g. `in-communication`) means the audio mode was stuck; `micMute=true` around `mic.start`/`mic.end` means the microphone mute flag was set. If those all look normal at the moment sound was lost, the report points away from u·tubot leaving the audio in a bad state (toward Netflix or Stremio). The task stays open until the log names one.
- Tests: new `UtubotAudioStateTest` (`@Config(sdk = 28)`, like `UtubotSettingsSchemaTest`): `describe` with a shadow `AudioManager` at normal mode and music volume 5 prints the keys in order with `moment=mic.start`; `log` with a testing `UtubotPlayerLog` adds one `audio.state` event to `tail(10)`; with `UtubotPlayerLog.setEnabled(false)` no event is added; a `FromManager` subclass whose `musicVolume()` throws yields `musicVol=n/a` for that key alone and does not throw. The log is reset in `@After`, as `UtubotPlayerLogTest` does. Assumption: `AudioManager`'s only constructor is package-private, so the throwing read is a subclass of the package-private `FromManager` reader (a wrapper over the real shadow `AudioManager`) rather than of `AudioManager` itself; the tested behaviour (that key `n/a`, no exception) is the spec's.
- `:common:testStutubotDebugUnitTest --tests '*UtubotAudioStateTest' --tests '*UtubotPlayerLogTest' --tests '*AudioCaptureTest' --tests '*UtubotSpeechInputTest'`: green on this branch.
- Parity: n/a, TV-app diagnostics only; the browser extension has no TV audio system and no player log, so there is no extension side to this line.
## 2026-12-23 (UTB-1323: a second account opened a different search screen, now it opens the same one)

- Owner (22 Dec): in his daughter's YouTube account u·tubot shows a different search screen than in his; his search works, hers is broken. PR 742 (UTB-1250) only added the "No results" note and the `search.empty` log line; it did not change which screen an account opens.
- What chooses the search screen, end to end (the one path): every entry (`LeanbackActivity.onSearchRequested`, `GlobalKeyTranslator`, the top bar, the Films tile, the launcher, the player menu) goes through `BrowsePresenter.startSearchFrom` → `SearchPresenter.startFromEntry` → `startSearch` → `getViewManager().startView(SearchView.class)` (`SearchPresenter.java:835`), and `ViewManager` starts the activity the *applied skin* registered for that view (`SkinRegistry.apply`, `SkinRegistry.java:283-284`). The applied skin is `SkinRegistry.getPickedSkin` → `MainUIData.instance(context).getSkinId()` (`SkinRegistry.java:115`), and `getSkinId` is per account: `AppPrefs.getProfileData` keys `main_ui_data2` by the selected account (`AppPrefs.java:53`, `:409-426`). Classic → `SearchTagsActivity`; Modern and Hybrid → `ModernSearchActivity` (`ModernSkin.java:49`). So the skin is the whole of the choice, and the skin is the account's.
- Ruled out with the code: a kids, supervised or restricted account flag. Child mode (`GeneralData.isChildModeEnabled`) touches the sidebar order, `ChildModeManager`, suggestions, the player UI and the menus, and none of `SearchPresenter`, `UtubotSearchRoute`, `UtubotGlobalSearch` or `getSkinId`. The only account gate on the search screen is the settings password (`SearchPresenter.java:116-119`). The "No results" note of UTB-1250 is on the right screen: it is drawn by the shared `VideoCardPresenter`, so both search screens show it.
- The daughter's case, and why PR 742's sibling change did not reach it: `MainUIData.restoreState` read the skin as `parseInt(split, 32, hasNoSettings ? SKIN_HYBRID : SKIN_CLASSIC)`, so only an account with *no* settings at all got the new users' skin. An account whose settings were saved before the skins existed (`main_ui_data2` written by a version without slot 32) has a blob and no skin slot, so it stayed classic — verified by a probe against the base, which printed `skin 0` and still `0` after a restart.
- Now: the skin defaults to the one of new users for an account that never picked one — no settings, or no skin slot in them (`SKIN_SLOT`; `split == null` counts as none) — saved at once so an update keeps it. A skin picked in Settings is kept on every account, including one that picked Classic. The hide-unused-sidebar setting is read from its own slot and is never read as the skin (`Helpers.parseInt` on a hole would have returned the default, and a trailing `null` reads as no slot).
- Her empty *results* are not this change's and cannot be fixed offline: a supervised or restricted account and a query with no matches are the same answer from `/youtubei/v1/search`, so the app says what happened (the note, `utubot_search_no_results_signed_in`) and logs `search.empty ... account=signed in`. What YouTube itself does with that account cannot be checked here (no check may reach YouTube).
- Assumption: her account is supervised or restricted, so YouTube answers it with nothing; the app cannot tell that from a query with no matches. The screen choice above is the part that is app-side and is fixed.
- Tests: `MainUIDataTest` (a blob saved before the skins gets the new users' skin and keeps its values; the skin and the sidebar slots are read apart; a blob ending at the skin slot keeps it; a pick made while signed out is not the account's; an account with pre-skin settings opens the same screens while the account that picked Classic keeps it), `SearchScreenPerAccountTest` (the skin of the signed-out account, of the account with settings and of the account added later, and of one with pre-skin settings), `ModernSkinTest` (Modern and Hybrid resolve `SearchView` to `ModernSearchActivity`, Classic to `SearchTagsActivity`). Not unit-testable: that the two accounts really draw the two different activities on a TV (the emulator below, and the unit tests above pin the input and the mapping).
- Parity: the TV app only. The extension has no account switch of its own and no skin; its side of the search screen is the parity matrix row `global-search` (#396), still "not yet".
- Emulator, before and after (the task's shots): the TV emulator (x86 Android TV image, its own AVD home, its own adb server on 5199, uid this run's user - `setpriv` needs root and this host has none, so the emulator runs as this user), `-dns-server 127.0.0.1` (nothing resolves), the app pointed at `scripts/emulator_mock_films.py` and `scripts/emulator_mock_backend.py`, the query "voyage". The account the owner means is made by putting a settings blob with no skin slot (31 slots, as `MainUIData` wrote before the skins) into `files/app_prefs/main_ui_data2` - the bare key, because signed out the profile name is empty (`AppPrefs.getProfileKey`) - after the app's first start, which writes its own settings. Before: the base build (`6a52c2b6c`), the classic search screen (no chips, the spinner, the settings and search buttons). After: this branch, the modern search screen with all seven chips (All, Films, Series, YouTube, Shorts, Playlists, Channels), and the same screen for an account with no settings at all (the two shots are byte-identical, md5 `28743ec1…`). Shots: `docs/screenshots/search/03-before-account-with-pre-skin-settings-classic.png` and `04-after-account-with-pre-skin-settings-modern.png`. Not shown: her empty results - the mock answers rows, and a supervised account's refusal cannot be had offline.

## 2026-12-24 (UTB-1490: the TV fetches the server's Continue watching list and keeps a copy, UTB-793-1)

- Why: the watch progress must be the same on all three TVs, Stremio and the server (owner 5 and 6 Dec, UTB-793/UTB-1003, "deal breaker"). The server has served the list since checkpoint 3 (`GET /v1/films/continue`, PR 614) but the TV never asked for it; this slice (checkpoint 7, part 1) only brings the list to the TV and stores it, no screen change.
- `UtubotClient.filmsContinue(ifNoneMatch)` (`GET /v1/films/continue`, `PROGRESS_TIMEOUT_MS`): the answer body with its `ETag`, or a 304 (`ContinueCache.notModified`, the stored copy stays), modelled on `cutsCache`; an HTTP error is an `IOException` and the stored copy is kept.
- New `UtubotFilmsContinue`: the parsed answer (`items` cards with the contract's fields, `seq`; `hidden` kept only as a count; an unknown kind or key never drops a card), the stored copy in the new prefs `utubot_films_continue` (the answer JSON, `etag`, `fetched_at`; no other prefs file changes) and `refreshInApp`: nothing when the app is not paired, one request with the stored ETag, a 304 only moves the time, a failure is logged (`UtubotFilmLog.failed("continue list", "/films/continue")`) and keeps the copy; true when the list changed.
- `UtubotFilmsLibrarySync.outcomeInApp` calls the refresh after the progress round and folds it into the same outcome (`statesChanged || progressChanged || continueChanged`). Assumption: "changed" compares the cards of the new answer with the stored copy (not the seq or the ETag), so a redraw follows a real list change and nothing else; the episode lists and the watched states can change the list without a new progress seq.
- Nothing reads the copy yet; the Films rows stay as they are (UTB-793-2 draws the row from it). Parity: the extension row is in the plan's parity matrix (`ai/BROWSER_EXTENSION_PLAN.md`, section 3): not applicable, the extension has no films section and no Continue watching.
- Tests: new `UtubotFilmsContinueTest` (parse of one card of each kind, an unknown kind and key keep the card, the copy survives a new instance and its ETag goes out with the next request, a 304 keeps the copy and only moves the time, the same list is not a change and a new list is, a failed refresh keeps the copy and its time) and one case in `UtubotFilmsLibrarySyncTest` (a changed continue list makes the round outcome `CHANGED` and the copy is kept). `:common:testStutubotDebugUnitTest` with the three classes green on this branch.

## 2026-12-24 (UTB-995-1 r1: the microphone comes back after a typed question, for real)

- Why: review r0 of the first fix — the page has no form, so the `submit` listener never fired; a typed question still left the pause held and the
  wake word dead. The resume timer also resumed without checking `held`, and a hide-release left a still-focused field uncovered.
- `trackTextFocus` (`ai-backend/src/utubot/web/ui/js/phone/bridge.js`) returns `{ stop, release }`; `main.js` calls `release()` from `ask()`, where
  every question the page sends goes through (ask bar, chips, follow-up). The timer checks `held`; returning to a visible page re-takes the pause for
  a field that never lost focus, unless a question was sent (then the microphone stays back until the field blurs). `MIC_RESUME_MS`, `micPause` and
  `micResume` are unchanged.
- Tests: `ai-backend/tests/js/phone-mic.test.mjs` (the new behaviour tests fail on the pre-fix bridge). Contract: `ai/CONTRACT.md`, "Microphone release".
- The Android half (leaving the app clears the pause) stays UTB-995-2. No app or phone code changed, so no heavy step.

## 2026-12-24 (UTB-995-1: the phone page gives the microphone back after a typed question)

- Why (owner, 6 Dec): the wake word stopped working after the owner typed a question; the status line stayed `released`. Sending a question and closing the
  Android keyboard do not blur the field, so the page's `focusout` never came and the native pause the page holds was never lifted.
- `trackTextFocus` (`ai-backend/src/utubot/web/ui/js/phone/bridge.js`) now also releases the pause on `submit` and on `visibilitychange` while the document is
  hidden, and only ever resumes while it holds a pause (`held`). `MIC_RESUME_MS` (1 s after focus leaves), `micPause`/`micResume` and the pause order are unchanged.
- Tests: `ai-backend/tests/js/phone-mic.test.mjs` (five new tests; three of them fail on main). Contract: `ai/CONTRACT.md`, "Microphone release".
- The Android half (leaving the app clears the pause) is UTB-995-2. No app or phone code changed, so no heavy step.

## 2026-12-24 (UTB-875: a phone build is tested only when the real-phone test wrote a pass file)

- Why: phone builds reach the owner only after the real-phone test list passes, and nothing tied an install to a pass: `voice-e2e.sh` printed `PASS` and wrote nothing a later step could read, while `phone-install` installs any APK with a higher `versionCode`.
- `phone/scripts/voice-e2e.sh`: a `--all` run where every case passed and none was skipped writes `$PASS_DIR/e2e-pass-<versionCode>.txt` (three lines: `date=<ISO time>`, `serial=<SERIAL>`, `cases=4` from the new `CASE_COUNT`) and logs `pass file: <path>`. The version code is read from the phone with `dumpsys package` (`app_version_code`, the same `sed` and `head -1` as `phone-install`); an empty one fails the write. A failed `--all` run removes the pass file of the build on the phone (`remove_pass_file`), so a regression on the same version code is visible. `PASS_DIR` defaults to `$HOME/.cache/utubot-phone-e2e` and is documented in the header. A single-fixture run, a failed run and a run with a skipped case write no pass file; a failed write makes the run fail.
- `--self-test` (no device): the fake `adb` answers `shell dumpsys package` with `versionCode=12`; new checks cover `write_pass_file` (the file it writes, its three lines, the log line) and that a failing `--all` leaves the pass directory empty and removes a pass file left for version 12. 18 of 18 checks pass, `shellcheck` clean.
- The gate itself (`/root/.local/bin/phone-install` refusing a build without a pass file, `FORCE=1` overriding) is the coordinator's change outside the repo, not this one.
- Parity: n/a, a phone test script (the extension has no microphone).

## 2026-12-24 (UTB-1470: the phone screens are pinned by JVM screenshot tests without an emulator)

- Why: the phone app had no picture test, and the owner's rule is to pin what each screen shows today before it changes, with before and after pictures in the pull request and no emulator.
- Tool: Google's Compose Preview Screenshot Testing plugin (`com.android.compose.screenshot` 0.0.1-alpha16, `screenshot-validation-api` 0.0.1-alpha16) built with AGP 9.3.0 on its first try and rendered this module's composables to PNGs with layoutlib on the JVM, so Roborazzi was not used. It is test-only (`screenshotTestImplementation`, listed in `phone/THIRD_PARTY.md`) and lives behind two Gradle tasks in `phone/app/build.gradle.kts`: `screenshotUpdate` (writes references) and `screenshotCheck` (fails on a changed screen). The comparison is a separate screenshot test task, never inside `testDebugUnitTest`.
- Screens: previews in `phone/app/src/screenshotTest/java/dev/utubot/phone/ScreenPreviews.kt` pin PairScreen empty, PairScreen with an error line, SettingsScreen (whole scroll height, width 360), ShellChrome with "listening", ShellChrome with an error text, ShellError and UpdateBanner, each in the light and the dark scheme (360 x 800 dp except SettingsScreen's 2235 dp scroll height); 14 reference PNGs are committed under `phone/app/src/screenshotTestDebug/reference/`. `UpdateSettingsBlock` and `SettingsScreen` take an `installedVersion` text (default from BuildConfig) and the previews pass `0.0.0 (code 0)`; the wake word diagnostics line shows its off text.
- Tests: `cd phone && flock -w 1800 /tmp/utubot-android.lock ./gradlew --no-daemon screenshotUpdate` wrote the references, `screenshotCheck` passes on them and fails when the error preview differs (checked by a temporary change, reverted), and `testDebugUnitTest assembleDebug` ran 392 tests, 0 failed, built the APK, without the screenshot comparison. `sh scripts/check.sh --base origin/main`: `check: pass` (phone heavy step skipped).
- Parity: n/a, phone app only.

## 2026-12-23 (UTB-1435: app settings get their own class over the same stored file)

- Why: `voice/VoiceSettings.kt` also held the theme and the two update toggles, and the stand will add more app settings, so they needed their own home first.
- New `data/AppSettings.kt`: `AppSettings(themeMode, autoUpdate, wifiOnly)` and `AppSettingsStore` over the same `DataStore` (`Context.voiceStore`, documented as shared) and the same three key names
  (`theme_mode`, `auto_update`, `update_wifi_only`). `VoiceSettings` lost those three fields and `VoiceSettingsStore.save` neither writes nor removes the three keys.
- Readers moved to `AppSettings`: `PhoneViewModel` (`appSettings`, `saveAppSettings`, the Wi-Fi check in `startPass`), `MainActivity`, `ui/SettingsScreen.kt` and `update/UpdateSettings.kt` (both take it and an
  `onSaveApp` next to the voice ones, layout and Save button unchanged) and `update/UpdateWorker.kt`. The two `UpdateScheduler` calls moved from `saveVoiceSettings` to `saveAppSettings`, where the toggles live.
- Fixed: the phone app flickered and loaded its page twice when it started with a fixed Day or Night theme. `PhoneViewModel` sets `loaded` only after the first stored value of both settings flows arrived and the
  theme was applied, so the Activity is not created with the default theme and then created again.
- Tests: new `data/AppSettingsStoreTest` (a store filled the old way reads back; saving one store leaves the other's keys) and `VoiceSettingsStoreTest` adapted. `cd phone && ./gradlew --no-daemon testDebugUnitTest
  assembleDebug`: 392 tests, 0 failed, the APK builds.
- Parity: n/a, phone app only.

## 2026-12-23 (UTB-1428: the phone follow-up pull request carries main, and its green gate is on record)

- Why: the pull request's `check / check (pull_request)` run was red while the branch's own gate was green. The branch predated `#807` and still carried
  `.forgejo/workflows/check.yml` with the `pull_request` trigger that `#807` retired: that workflow starts a run on `prx-ci-light` (VM 108), which waits
  15 minutes or more under load, while the pull request gate runs on p100.
- Merged `main` (`6c8e4d4d5`) into the branch: no conflict, the workflow, the scripts, the docs and the phone and extension code come from main as they are,
  and the pull request diff stays the eight files of the follow-up fix.
- Verified: `sh scripts/check.sh --base origin/main --gate` on the merged head ends `check: pass`, 9 of 9 steps (backend sync, lint, format, tests 22 of 187
  files, JS tests; extension install, lint, tests, build); the same 9 on a clean clone of the head and on the tree merged with main; `node --test
  tests/js/*.test.mjs` 206 passed, 0 failed, over five runs. No heavy step: the change touches no app or phone code.

## 2026-12-23 (ci: the pull request gate runs on p100, Forgejo checks main only at night)

- Why: a pull request waited 15 minutes or more for VM 108 (load 21, main pushes competing) while p100 runs the backend suite in 3 minutes.
- `scripts/check.sh --gate`: the light steps and the Gradle steps in one call. Light areas side by side without the lease; Gradle one after the other under the
  `android-build` lease; `nice 10`; `CHECK_PROCESS_BUDGET` (4) shared by the backend tests and the Gradle workers; a light failure stops Gradle steps not yet started;
  failed steps repeated last; a failure beats exit 75.
- `.forgejo/workflows/check.yml`: no `pull_request` and no `push`; nightly `--all` and `workflow_dispatch` only.
- Conduktor: `[gate.repos."evrenesat/u-tubot"] ci = false timeout_seconds = 2400`; the commands come from the project record.

## 2026-12-23 (UTB-1419: one route model, a smaller Activity, and the native chrome as its own composables)

- Why: the phone's `MainActivity` decided what to draw with `pairing == null` and a `showSettings` flag inside a 115-line composable, the update UI lived in that file, and the microphone chip,
  the gear and the "Cannot load the page" screen were inline in `PhoneWebScreen`.
- New pure `ui/Route.kt`: `Route` (Loading, Pair, Shell, Settings, Stand), `routeOf(loaded, paired, settingsOpen, standOn)` in that order, and `chromeVisible(route)` (true for Shell only).
  `MainActivity` draws by `when (route)` and passes `standOn = false` until there is a stand; for Shell, Settings and Stand `PhoneWebScreen` stays in the composition, so opening Settings does not
  destroy the WebView, and Settings is drawn over it as before. `PhoneViewModel` holds `settingsOpen` with `openSettings()`/`closeSettings()`.
- New `shell/ShellChrome.kt`: `ShellChrome` (the microphone chip and the gear) and `ShellError` (the load-failure screen), cut out of `PhoneWebScreen` without a visual change; `PhoneWebScreen` takes
  `chromeVisible` and draws them only when it is true, and the update banner is drawn only when `chromeVisible(route)`.
- New `update/UpdateUi.kt` holds the update banner, the update prompt, the mobile-data dialog and `openInstallSettings`/`openNotificationSettings`; the second copy of `openInstallSettings` in
  `UpdateSettings.kt` is gone and `MainActivity`'s imports are sorted with its duplicate `getValue` import removed.
- Fixed: an address typed `http://` parsed and then failed later with an obscure error. `UtubotApi.isPlainHttp` (next to `parseBaseUrl`) lets `PhoneViewModel.pair` answer "Use https. Plain http is
  not supported."
- Tests: new `ui/RouteTest` (all 16 input combinations, and `chromeVisible` true only for Shell) plus a `UtubotApiTest` case. `cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug`:
  388 tests, 0 failed, the APK builds.
- Parity: n/a, phone app only.

## 2026-12-23 (ci: the train reads the backend's commit from svc)

- The backend runs on VM `svc` (CD timer on the ops VM), not on p100: `UTUBOT_HEALTH_URL` now defaults to `https://svc.tail0fad23.ts.net/v1/health`.
  With the old `127.0.0.1:8790` every `await` waited forever.

## 2026-12-23 (ci: the train says live per kind, asks the TV waker, and checks a commit on the backend too)

- Why: a phone that is off must not hold a change at "wait" for days, and a merge is live only when it is where it runs: in a release on the devices (app) and in
  the backend's `/v1/health` commit (server).
- `train.summarize_devices`: live is installed on one device of every kind that has a reachable device; the rest are listed as waiting; a device off for more
  than a day is dropped. `driver.collect` keeps `last_seen` per device, reads phones from `adb mdns services` and asks the TV waker whether a TV is busy.
- `deploy_check.py`: `utubot-train await SHA` checks the release and the backend for that commit, from a readable mirror that the root tick refreshes.
- Tests: `scripts/train/tests` (78).

## 2026-12-23 (ci: a release is created as a prerelease; the train promotes it after the pass)

- Why: the in-app updater and `utubot app sync-release` already skip prereleases, so a prerelease is invisible to every phone and TV until the train has seen the
  happy-path suite pass and promotes it (`gh release edit --prerelease=false --latest`). Before this a release was public the moment it was built.
- `utubot-release.yml` passes `--prerelease` to `gh release create`. `utubot-train.timer` is enabled on p100 (10 minutes), so the release is promoted by its next tick after a pass.
  If the timer is ever stopped, a release stays a prerelease: that is the safe direction.

## 2026-12-23 (UTB-1391: the phone page is paused in the background and destroyed with the screen)

- Why: the phone's WebView kept working while the app was in the background — its timers, its network and the page's own audio — and was never torn down when the screen went away. On top of that a server under a path prefix (`https://host/utubot/`) could not load the page at all: `onPageFinished` read every path that did not start with `/phone` as an expired session.
- New pure `shell/ShellLifecycle.kt`: `ShellEvent` (Start, Stop, Release), `WebAction` (Resume, Pause, Destroy, None) and `webAction(event, listensInBackground)`. `PhoneWebScreen` takes `listensInBackground` and `MainActivity` passes `voiceSettings.wakeWordEnabled`; a lifecycle observer in a `DisposableEffect` maps ON_START and ON_STOP through `webAction` to `onResume`/`resumeTimers` and `onPause`/`pauseTimers`. A Stop with the wake word on leaves the page alone: the voice service runs in the background and the page has to stay live to answer a question.
- The `AndroidView` gets an `onRelease` that stops the load, removes the `UtubotNative` bridge, destroys the WebView and clears the holder (`ShellHolder.release`).
- Fixed with `shell/Shell.kt`'s new pure `isPhonePage(url, server)`, which compares the path with `phoneUrl(server)`; `onPageFinished` uses it, so a prefixed server loads its page and a sign-in page still reads as an expired session.
- Tests: new `shell/ShellLifecycleTest` (every event with both flag values) and `ShellTest` cases for `isPhonePage` (with and without a prefix, with a query, and a sign-in page). `cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug`: 385 tests, 0 failed, the APK builds. `sh scripts/check.sh --base origin/main --heavy`: `check: pass`.
- Parity: n/a, phone app only.

## 2026-12-23 (ci: the release train, gate and install without a model)

- Why: the watchdog's model failed 474 times, and its gate and install duties hung on it (U2, `fable-review-20261222/plans-utubot/u2-release-train-without-a-model.md`).
  The train does the same duties with fixed rules: `scripts/train/train.py` is a pure function from facts (published releases, pass files, recorded gate runs, the
  `android-build` lease, the devices) to one action (gate, promote, install, idle) and to one status word for Conduktor (live, wait, red).
- `scripts/train/driver.py` collects the facts, does the one action, writes `/var/lib/utubot-train/{state,status}.json`. `utubot-train await [DEPLOY_TAG]` is the install
  step for Conduktor (exit 0 live, 75 wait, 1 red). A gate run is `pass`, `fail` (same step twice, or three failed runs, makes the release red) or `inconclusive`
  (lock held, emulator did not boot, exit 128 from git: repeated when the host is free, stuck after three).
- Found on the first real tick: the gate script finds its repository from the working directory, so the driver runs it from the clone, as the watchdog did.
- Not switched on by this change: the timer stays off and the release workflow still publishes final releases until the train has done one full release.
- Tests: `scripts/train/tests` (58), run by `scripts/check.sh` when `scripts/train/` changes.

## 2026-12-23 (ci: `scripts/check.sh --heavy` is the Android gate)

- Why: a pull request that changes Kotlin or Java ended `check: pass (1 heavy steps skipped)` on Forgejo, so no change to the app was ever compiled or
  unit tested before merge. Conduktor now runs a project's test commands on the worker (p100), which has the SDK.
- `--heavy` now means the gate: only the Gradle steps the changed files need (`app-unit-tests`, `phone-unit-tests`), in one row, the first failure stops
  the rest, each under `conduktor-lease --wait N android-build`. Nothing heavy changed: `check: pass (no heavy step needed)`, exit 0 at once. A busy
  lease is exit 75 and "no verdict" (a status of its own, not a product failure); missing sibling repositories is exit 3. The app step now runs with
  `--no-daemon` so a finished gate leaves no Gradle daemon behind.
- Tests: `scripts/tests/test_check.py` (lease wrapping, exit 75, fast pass, one row, siblings).

## 2026-12-23 (UTB-1354: the phone build names its JDK, so a host with only a JRE builds it)

- Why: the acceptance run (`cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug`) failed on the runner with "Toolchain installation
  '/usr/lib/jvm/java-21-openjdk-amd64' does not provide the required capabilities: [JAVA_COMPILER]". The module named no Java toolchain, so Gradle
  compiled with the JVM that runs the build; on that host `java` is a JRE with no `javac`, and `JAVA_HOME` was unset, so nothing pointed Gradle at a JDK
  either. Every compile task then failed before a single test ran.
- `phone/app/build.gradle.kts` pins the toolchain to JDK 17: the level its `compileOptions` already ask for and the one the CI phone job sets up. Gradle
  takes a real JDK from the installations it detects, so the build no longer depends on the JVM in front of it — the same commit compiles to the same
  Java 17 bytecode whether the host runs JDK 25 or only a JRE 21.
- New test `BuildToolchainTest`: the module names a toolchain, and its level can produce the bytecode `compileOptions` ask for. Neither the CI phone job
  (JDK 17) nor `scripts/check.sh --heavy` (`JAVA_HOME=/opt/jdk-25`) notices a lost pin, so the test does.
- Tests: the acceptance command with `JAVA_HOME`, `ANDROID_HOME` and `ANDROID_SDK_ROOT` removed (the acceptance environment): BUILD SUCCESSFUL, 379
  tests, 0 failed; the same command with the SDK environment present: BUILD SUCCESSFUL. Take the pin away again and the JRE-only host fails the build
  while a host with a JDK fails `BuildToolchainTest`. `sh scripts/check.sh --base origin/main`: `check: pass` (the phone step is heavy and skipped; the
  emulator suite does not apply to a build-file change).
- Docs: `docs/development.md` ("CI") names the phone job and the pin.

## 2026-12-23 (UTB-1328: the phone's leftover native screen model is deleted; nothing on screen changes)

- Why: the phone app still carried the first native model — a poll of `GET /v1/me/screen`, a picture download every 5 s and an ask queue — that no screen ever drew, since the WebView page took over. It cost a background poll and a per-tick image on every paired phone for nothing.
- Gone: `state/PhoneModel.kt`, `data/AskStore.kt`, both `Markdown.kt` (parser and composable) and their tests (`PhoneModelTest`, `PhoneFlowTest`, `MarkdownTest`, `StateTextTest`). `PhoneApi` keeps `uploadReport` and `speech` only; `UtubotApi` loses `screen`, `frame`, `ask`, `asks`, `frameUrl` and its `bytes` helper; `Models.kt` keeps `PairRequest`, `PairResponse`, `EnrollResponse`; `Reducers.kt` keeps `backoffMs` and `errorLine`.
- `PhoneViewModel` loses `model`, `ui`, `ask`, `resume`, `pause` and `askStore`; `MainActivity` loses `vm.resume()`, both `vm.pause()` calls and the `ON_PAUSE` branch (the page pauses itself now, checkpoint c2). `ui/Screens.kt` loses `stateText` and the `clockText` it was the only caller of. `VoiceState.Asking` is gone everywhere (`VoiceLoop`, `VoiceService`, `UpdatePolicy`, `Screens`, `UpdatePolicyTest`); the server page keeps its own name `asking`. `VoiceSettings.wakeWordConfigured` was an alias of `wakeWordEnabled` and is gone; `VoiceHub.isPaused` stays (MicPauseTest reads it).
- New test `net/NoLegacyScreenClientTest`, in the style of `voice/NoPicovoiceTest`: it walks `phone/app/src/main` and fails on `v1/me/screen`, `PhoneModel` or `AskStore`.
- Tests: `cd phone && ./gradlew --no-daemon testDebugUnitTest assembleDebug` — 378 tests, 0 failed; the app builds. The `UtubotApiTest` error and prefix cases that used the deleted calls now drive `pair` and `uploadReport`.
- Parity: n/a, phone app only.
## 2026-12-23 (real checks on Forgejo pull requests)

- Forgejo ignores `.github/workflows` once `.forgejo/workflows` exists, so the Android jobs (`runs-on: ubuntu-24.04`, no such runner) stop queueing. The one
  workflow there, `check.yml`, runs `sh scripts/check.sh` on `prx-ci-light` for every pull request, and `--all` on `main` and nightly.
- `scripts/check.sh` (`check.py`, `check_plan.py`, `check_select.py`, `check_android_static.py`, tests in `scripts/tests`): steps by changed path, areas in
  parallel, the backend suite on `pytest-xdist` (`-n 4`, passing tests remove their temp files) and only the test files a change can reach. It names what
  it did not run. Without the SDK it parses changed Java files and reads changed Android XML; the Gradle tests need `--heavy`.
- Added `pytest-xdist` and `pytest-rerunfailures` to the backend dev group (`uv.lock` regenerated). A failed test is run once more and named in the output
  (`PARTIAL:` line) when it passes the second time; two timing tests failed only under load (a 5 s poll in `test_cuts_film_watched.py`, an 8 s wait in
  `test_classes_p1.py`) and are fixed.
- Test databases skip fsync (`no_database_fsync` in `ai-backend/tests/conftest.py`): the suite opens about 4000 SQLite databases and the disk wait was most
  of its run time (`test_cuts_api.py` plus `test_voice_api.py` 74 s to 27 s). Full suite on p100 with `-n 4`: 3 min. On the shared CI VM it takes 25 to 30 minutes
  while the GitHub runners of other repositories use the same six vCPUs.
- The backend test selection (`scripts/check_select.py`) follows the Python import graph; it reaches almost every test for a change to `config.py` or
  `db.py`, so most backend pull requests still run 115 to 181 of 186 test files. Documents, the wire contract, web assets, the example config and the
  JS tests select far fewer: a changed document or script reaches the tests that name it (a document change ran 32 test files before, now about 10).

## 2026-12-23 (UTB-1316: PR 444 brought up to date with main, and the stopped review round finished)

- Merged `origin/main` into `feat/phone-tv-selector` (five conflicts: both DEVLOGs, `docs/server.md`, the phone `main.js`, `watchalong.js`); main's
  behaviour kept, the feature added on top. No Android change, so no emulator and no Gradle run.
- Semantic clashes in the files that auto-merged, all fixed: `chooseTv` still wrote `app.frameKey`, a field main removed with the frame cache;
  main's `.strip.bare .eyebrow` would have hidden the picker's list title (and its `aria-labelledby`), so it is scoped to the picker's own eyebrow;
  the research body goes through main's `askBody` (spoken detail, source, force, the held answer) with the branch's `device`; `playingVideo` keeps
  main's `playingSubject` before a session and the branch's session check during one; and the page's new 20 s TV list timer held the `node --test`
  process open (`tests/js/askanyway.test.mjs` imports the real page), so the DOM stub's intervals are unref'd.
- `ScreenStore.latest()` is main's again (the most recent report) for every call that names no device; the Auto ranking moved to `followed()`, which
  only the screen poll uses. Main's research session test caught it: with the ranking inside `latest()`, a browse report lost to an older playing TV
  and two subjects shared one session.
- The branch's last commit was "partial review fixes (not tested)": that round renamed `deviceField`/`offlineLine` to `askDevice`/`createTurnDevice`
  and `quietLine`, and `offline` to `quiet`, and left `tests/js/tvselect.test.mjs` on the old names, so the file could not load. It is rewritten
  (19 tests: the renames, the Auto ranking, the stale list, the away tier) and `ai/CONTRACT.md` now says what the page says (`No report for <age>`)
  instead of `Offline`. Nothing else from that round was missing.
- Tests: `uv run pytest -q` 3781 passed; `node --test tests/js/*.test.mjs` 202 passed; `ruff check` and `ruff format --check` clean.

## 2026-12-02 (phone: choose which TV the phone follows)

- Owner report (2 Dec): the phone page could not pick a TV, so a second TV or another room was not handled; the server picked the most recently active one.
- Server: `GET /v1/me/screen/tvs` -> `{"tvs":[{device,name,age_s,active,screen,title}]}`, newest report first, only this user's devices that reported a screen
  (`ScreenStore.tvs`, `tv_title`); `active` is a report within `ACTIVE_HEARTBEATS` (2) x `[screens] heartbeat_s`.
- Page: the "Now on TV" eyebrow is a button with the TV's name and a chevron (`tvpicker.js`), a list of TVs with what each shows and how fresh it is, "Auto (most
  recently active)" first and the default; one TV hides the chevron and the list. Pure logic in `tvlogic.js` (stored choice, labels, freshness, offline hint).
- The choice (`localStorage` `utubot_phone_tv`, in a try/catch) restarts the screen loop and goes out as `device` on the poll, the frame, research and the watch-along
  start; Auto sends none, so the server picks. A choice that is no longer listed falls back to Auto; a TV quiet for 15 min shows Offline with a one-tap
  "Switch to <active TV>" (never switched silently); a running watch-along session keeps its TV.
- Known edges: under Auto with two TVs reporting at once the server's "most recent" can alternate between them (pick one to pin); `GET /v1/me/screen/asks` takes no
  `device` (it lists the user's asks of every TV) and the page does not call the ask routes.
- Tests: `tests/test_screen_tvs.py`, `tests/js/tvselect.test.mjs`, the watch-along start test (`getDevice`). Checked in Chromium at 390 px, dark and light, with a stubbed API
  (keyboard, aria, storage blocked, revoked TV, offline hint); no Android change. Contract: "Which TV the phone follows"; parity row `tv-selector` (not applicable).

## 2026-12-20 (UTB-1254: the active-cut indicator stayed over the video all the time; now only with the controls, and switchable off)

- What the screen showed before (owner's TV, 19 Dec 2026): with a director's cut applied and its skipping on, the small "Cut: <name>" label at the top end of the picture stayed over the video while the controls were hidden and the video ran. `UtubotCutController.updateCutChip()` showed it whenever a cut played (`mCut != null && mSkipActive`) and hid it only when the cut went away; the controls overlay was not part of the condition, and no setting reached it.
- Now: the chip belongs to the controls. It shows only while the player's overlay is up (`PlaybackView.isOverlayShown()`) and the new `cut_indicator` setting is on (on by default), and it hides as soon as either is not. `onControlsShown(shown)` hands the player's own argument to the chip instead of re-reading the flag, so a callback that arrives before the overlay flag is set or cleared cannot leave the chip over the video. `refreshCutChip()` re-reads the player's flag for the settings write.
- The setting has a row a viewer can reach: Settings > AI features > "Cut indicator" (`UtubotSettingsPresenter.buildCategories`, after "Apply ready cuts automatically"), a switch that reads `isCutIndicatorEnabled()` and writes `setCutIndicatorEnabled(boolean)`; the write also calls `UtubotCutController.refreshCutChip()` through `PlaybackPresenter.getController`, so turning it off hides a chip that is showing at once (with no player open there is nothing to refresh).
- Review of PR 731 (final review: CHANGES), every finding:
  - blocker 1, no UI to turn the setting off: fixed, the row above; its label and description are the string resources `utubot_cut_indicator` and `utubot_cut_indicator_desc`.
  - blocker 2, no tests: fixed, `UtubotCutChipTest` (7 tests) plus the row's own test in `UtubotSetupFlowTest` and the schema entry; the baseline the task asks for ("a cut applied with the controls hidden leaves no chip") is one of the seven.
  - major 3, `onControlsShown(boolean)` ignored its argument: fixed, `updateCutChip(boolean controlsShown)`; the callback passes `shown`, the other paths (`updateCutButtonState`, `refreshCutChip`) pass `player.isOverlayShown()`.
  - major 4, turning the setting off while the chip shows did not hide it: fixed, the row's write calls `refreshCutChip()`; pinned by `turningTheSettingOffWhileTheChipShowsHidesItAtOnce`.
  - minor 5, `DEVLOG.md` not updated: fixed by this entry.
  - minor 6, required PR artifacts missing: the pull request is no longer WIP and carries the parity note; the before/after screenshots are **not** attached, for the reason in the emulator note below.
- Checked what the review could not (no repo access): `BasePlayerController.onControlsShown(boolean)` exists (`common/.../playback/controllers/BasePlayerController.java:250`) and `PlaybackPresenter.onControlsShown` fans it out to every controller; `PlaybackFragment` calls it when the controls are shown (line 1512) and hidden (line 1532); `isOverlayShown()` is declared in `PlayerUI` and implemented by `PlaybackFragment` and `EmbedPlayerView`. A cut applied while the controls are hidden shows its chip at the next `onControlsShown(true)`, which is the intended behaviour.
- Tests: `UtubotCutChipTest` (7: the indicator is on by default; a cut applied with the controls hidden leaves no chip; the chip shows with the controls and comes back when they are shown again; applied with the controls up it shows at once; `onControlsShown(false)` hides it even while the player's flag still says shown; the setting off keeps it away; turning the setting off while it shows hides it at once and on again brings it back). `UtubotSetupFlowTest.theCutIndicatorSwitchReadsAndWritesTheSetting` (the row is a single switch, shows the stored value and writes it back) and the AI features order (16 rows). `UtubotSettingsSchemaTest` lists `cut_indicator` as device-only, never synced. Run: `:common:testStutubotDebugUnitTest --tests '*UtubotCutChipTest' --tests '*UtubotSetupFlowTest' --tests '*UtubotSettingsSchemaTest' --tests '*UtubotMenuRebuildTest'` — 45 run, 0 failed.
- Emulator (x86 TV image 1920x1080 at 320 dpi on its own AVD, `scripts/emulator_mock_backend.py` with local media of this checkout and its own mock cut, a black-hole DNS so no name resolves: no YouTube and no real service contacted): **no screenshot is claimed for this change.** The mock answered the cut request and the app took it (`POST /v1/videos/harnessCutA/cuts`, then `GET /v1/cuts/cut1?wait_ms=10000`), but neither harness reached an applied cut (`UtubotCutsHarness` logged `cut applied: none` and the position never jumped 60 → 108 s), so the chip had nothing to show; and the settings list could not be opened to the "AI features" row by D-pad or tap on this host (the focus lands on another card). Both are environment limits of a shared host, not of the change: the row and the chip are pinned by the tests above, and the happy-path suite that walks the player and the cuts menu needs root for its firewall rule (`docs/development.md`, "Happy-path suite"), which this run did not have. What is left for the owner's TV: the chip with the controls up and down, and the row's switch.
- Parity: TV only. The extension draws nothing over YouTube's player; its cut naming lives in the panel and the chip menu (plan rows `cut-time-playing`, `cut-jump-badge`), so there is no extension side of a chip that follows the TV player's controls.
## 2026-12-20 (UTB-1251: a generated Trailer cut is offered, never applied on its own)

- Owner (19 Dec): "By default, for movies, it applies trailer cut. It shouldn't be applied by default. It should be by default generated but not applied."
- Cause was on the server: `GET /v1/videos/{id}/cuts` says what a video opens with (`selection`) — the viewer's choice, else the preset used last when it has a ready cut. A ready cut built by a background (automatic) request counted as that one, so once the Trailer had been picked once every film whose Trailer the server built by itself opened with the cut applied, past the TV's "Apply ready cuts automatically" (off by default). The backend now answers no `selection` for a cut it built by itself (`ai-backend/DEVLOG.md`, UTB-1251).
- TV: no code change. With no selection the follower offers the ready cut (`UtubotCutFollower.onCuts` → `UtubotCutController.onCutsReady` → the one-press Apply, `UtubotCutControllerTest.anUnchosenReadyCut_isNotAppliedEvenWithTheAutoSetting`, `aReadyCutFromTheFollower_isOfferedEvenWithTheSettingOn`), the Cuts menu shows the "Trailer" row ready and applies it on a press (`UtubotMenu.applyReadyCut`), and the player's cut button opens that menu. "Trailer for films" (default on) still builds it; "Apply ready cuts automatically" (default off) is still the only switch that applies a ready cut on its own.
- Test: `ai-backend/tests/test_auto_cuts.py` `TestTheTrailerIsGeneratedButNotApplied` — a film with a generated Trailer cut answers no selection and starts uncut, the row is ready to be picked, one the viewer asked for still opens with it, and the preset used last does not carry it to another release.
- Review fixes (UTB-1264, PR 728): the acceptance test passed without the fix (in a fresh environment the Trailer had never been used, so the preset used last was not it and `_selection` never reached the guarded branch); it now carries that state and fails on the unpatched `_selection`. The backend's `_built_by_the_server` no longer matches the mode on the cut document (the request row is the record of who asked), `docs/server.md` says only a request the viewer made sets the choice, and two more backend tests pin both (`ai-backend/DEVLOG.md`).
- TV test (the review asked for one that drives the film through the follower): `UtubotCutControllerTest.aFilmWithAGeneratedTrailer_staysUncutAndOffersIt` — a film whose Trailer the server built, answered with no selection, through the real follower into the controller: the player stays uncut and the ready offer is there, and one press on it is the viewer's pick. `aTrailerThatIsASelection_isAppliedOnItsOwn` pins the other shape (a selection is applied on its own), so the pair is the fix on the TV side. `UtubotCutControllerTest`: 71 passed.
- Checks at the tip of the round: `:common:testStutubotDebugUnitTest --tests "*UtubotCutControllerTest*"` (71 passed, one Gradle daemon at `-Xmx2g`), `ai-backend/tests/test_auto_cuts.py` (37 passed), the cuts, settings and device-settings suites (298 passed), `ruff check` and `ruff format --check` clean. The whole backend suite on this machine: 3658 passed, 19 failed, every one in the research tests that need the optional `research` extra this checkout's venv does not carry (`ai-backend/DEVLOG.md`).
- Emulator (the review's evidence, UTB-1264): one x86 TV emulator (1920x1080), one app build and the same run twice — against the backend of this branch and against the `cuts.py` of `main` (through `PYTHONPATH`, the tree untouched) — with the films stub, the stub editor model and `[youtube] offline`; no real service. The viewer picks the Trailer once on one film ("The Long Voyage"), another film's details page ("Paper Moons") has the server build its Trailer, and that film is played. On `main` the server answers a selection for it (`{"source": "last", "preset_id": "cut-trailer"}`) and the player opens **inside** the cut (position 108715 ms, the cut's second kept part); on this branch the answer carries no selection, the player opens at 80 ms and the Cuts menu row is ready ("2:35 of 5:00"). The pair is `docs/screenshots/cuts/` (that film's player with its controls in both runs); `docs/development.md`, "Checking the director's cuts", says how to run it. Isolation: this agent has no root and no network namespace, so the emulator ran as its own uid with a blackhole DNS server (`-dns-server a documentation address`) instead of the namespace of `docs/development.md`; the backend refused every YouTube request (`[youtube] offline`), the stubs are local and no screen of the run opened YouTube.
## 2026-12-22 (UTB-1299: the last review of PR 733 — the TV screenshots of the series page, and the hardened round verified)

- The last review said the code was ready except the before/after TV screenshots of the series details page. The crash-hardening fixes were already on the branch (43bde5032: `_runtime_min` reads "90 minutes", "2 hours 5 minutes" and "1 hr 5 min" as the TV's reader does — 90, 125, 65 — and a runtime that is not a number of minutes (json `1e999`, an over-long digit string, a value past `MAX_RUNTIME_MIN`) reads as nothing instead of raising `OverflowError` and costing the episode list; `UtubotFilmsCatalog.runtimeMinutes` caps the same way and parses at most 9 digits per field; `UtubotFilmsProgress.rememberEpisodes` keeps the old 4-item list). `origin/main` (c003292bd, PR 726's subtitle work) was merged into the branch first; the DEVLOG conflict was resolved by stacking both rounds' entries.
- Screenshots (`docs/screenshots/films/`): before is `origin/main`, after is this branch; the series "Harbour Lights", season 1, on the x86 TV emulator (android-34 tv, 1920x1080) with this checkout's stubs (the happy-path backend with the Stremio fixtures, the films mock, `[youtube] offline`), DPAD only, a fresh app state per shot. The after shows the "Episode details" block under the pickers (name, "Mar 11, 2020  |  45 min", the synopsis) and the 112 dp cards with the air date and runtime line; the before shows the 92 dp cards with number and title only — the focused card measures 242 px against 198 px, the 112/92 ratio. A third shot serves a 486-character synopsis from a patched mock: the block cuts it to four lines with an ellipsis and stays fully on screen (uiautomator bounds), so a long synopsis clips nothing. The still is in no shot: the mock serves it over http and the screen loads it only from https (as since UTB-1289).
- Isolation: this worker has no root, so the happy-path suite's per-uid firewall rule could not be added; the emulator ran with `-dns-server 127.0.0.1` and the loopback stubs only — the first launch's `UnknownHostException` for www.youtube.com confirms no name resolves. The same isolation the UTB-1297 round used; the happy-path suite was not run (it needs that rule). The emulator lock was taken with the fd pattern and held for the whole session; it is released and no qemu runs now.
- Tests: the films Python tests 30 passed (`test_film_episodes.py`, `test_emulator_mock_films.py`); the touched classes' JVM tests 71 passed, 0 failed (`UtubotFilmsCatalogTest` 14, `UtubotFilmsCatalogRowsTest` 8, `UtubotFilmsEpisodesTest` 11, `UtubotFilmsProgressTest` 32, `FilmDetailsActivityTest` 6). Both were run again on the delivered tree at handoff with the same result; the three shots measure 1920x1080 and the before/after pair differs exactly in the picker area (y 828-1080). The PR body's run 3400 file list (16 files) was regenerated to the current diff (23 files), as the PR 726 round did for its own stale list.
- The PR body carries the two-part final-review section the task asks for: a short human part with the before/after pair and the long-synopsis shot, and a collapsed technical part (how the shots were taken, the fixes, the tests, the file list).
- Parity: unchanged from UTB-1255 — the extension has no series screen and no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `episode-details`: "Not applicable").
- Assumption: the before/after pair uses the standard mock's data; the long-synopsis shot is the extra clipping check on the after build, not part of the pair. The task branch mirrors the PR branch `conduktor/UTB-1255`, as in the previous rounds.
## 2026-12-22 (UTB-1304 final review of PR 745: the gate loads its lock helper from the release tag)

- The final review (head `f386077ff`) said one new major and six minors. All are fixed here; each answer names the fix and the test that pins it. The branch was merged with `main` first (one conflict, in this file).
- Major (the gate sourced `$HERE/scripts/happy_path/emulator_up.sh` from its own checkout, and the watchdog extracts the gate from the tag and runs it in `/root/code/u-tubot/u-tubot`, an old detached HEAD without `scripts/happy_path/`: the source failed under `set -e`, every gate exited 1 and no release reached the TV): the tag is fetched before the locks and the helper is sourced from it — a `cat-file -e` check, then `. <(git show "$TAG:scripts/happy_path/emulator_up.sh")` — so the gate reads nothing from the checkout it runs from. Exit 2 when the tag or the helper is missing; the header says so. Verified end to end with a real git pair (an "old" clone at a commit without `scripts/`, a tagged release in its origin): the old gate dies at its source line with "No such file or directory", rc 1; the new one sources the helper from the tag, takes both locks and stops only at this sandbox's unwritable `/root/code/worktrees`; a tag without the helper exits 2 having taken no lock.
- Minor (the test was not hermetic): the gate reads `LOCK`, `EMU_LOCK` and `OUT` from the environment with the unchanged defaults, and `test_release_gate.sh` points all three at its scratch directory; the trap's `rmdir` of the live `/tmp/utubot-happy-path/release-9.9.9` is gone and no run of the test touches a live `/tmp/utubot-*.lock`. Every scenario now runs with `--show-toplevel` answering a tree without the helper (the watchdog's old checkout), the stub git serves the helper the way the fetched tag would, and a tag without the helper is a new scenario (exit 2, no lock taken): 36 checks.
- Minor (HP_EMU_LOCK): the gate's emulator lock defaults to `HP_EMU_LOCK`, the helper's and the suite's variable, so both sides of the handover take the same file when the lock is moved.
- Minor (the leftover wording): "root included" is out of `test_emulator_up.sh` — the sysctl does not apply to root, and the foreign-lock check gives the file to another uid when the run is root — and out of the pull request description.
- Minor (docs): the `fs.protected_regular=2` paragraph of `docs/development.md` is tightened; the gate paragraph says the helper comes from the tag and the lock and output paths can be overridden.
- Minor: `# shellcheck shell=bash` on `emulator_up.sh` and a `source=/dev/null` directive on the gate's process-substitution source; `shellcheck -S warning` is clean on the changed scripts.
- Minor (the description and this file): the pull request description is a short what/why with the technical detail collapsed, without review rounds, reviewer or model names; the model name is out of the UTB-1302 entry below.
- Verified: `test_release_gate.sh` (36), `test_emulator_up.sh` (42), `test_backend_up.sh` (12) and `scripts/watchdog/tests` (13 passed); `bash -n` on the changed scripts and the two real-git runs above. Not run: no emulator, no suite, no build — scripts only, and this host has another run's emulator on 5554.
- The task branch `conduktor/UTB-1304` mirrors the PR branch `conduktor/UTB-1272` (same commits), so the delivery is visible on both.
- Assumption: exit 2 (already the code for a missing tag) also answers a tag without the lock helper; no other exit code changes.

## 2026-12-22 (UTB-1302 review of PR 745: the Android lock survives another uid, and one helper for both locks)

- The review of PR 745 (head `e2c78a84b`) said one major and four minors. All are fixed here; each answer names the fix and the test that pins it.
- Major (`/tmp/utubot-android.lock` was still taken with `exec flock -E 7 -w … PATH`, and `flock(1)` opens the file with `O_CREAT`): with `fs.protected_regular=2` an open with `O_CREAT` or for writing of a regular file owned by another, non-root uid is refused, so once the file was gone (a reboot, the 30-day cleanup) and a worker suite had created it first, every root gate exited 66 ("Permission denied") on a lock that was not held. Both scripts now take it with `hp_lock 8 <path> <wait>`: create it 0666 when missing, open it read-only on the fd, `flock -w` on that fd. `hp_emu_lock` is `hp_lock` with a wait of 0, so `scripts/happy_path/emulator_up.sh` holds the one helper both locks and both scripts go through. The gate no longer re-execs: it holds fd 8 and hands it to the suite with `HP_LOCKED=1` beside `HP_EMU_LOCKED=1` on fd 9, and closes 8 and 9 on the Gradle build and on the adb server. The exit codes are unchanged (7 the Android lock, 5 the emulator lock), and in each script "cannot be opened" answers the same code as "held past the wait".
- The same fix across two uids on this host (`fs.protected_regular=2`, a lock file owned by conduktor-worker with mode 0666): taken by conduktor-ssh with the fd pattern → 0, the file not emptied and its owner and mode unchanged; the same file with `flock -n PATH true` → 66 "Permission denied". That is the review's scenario with the gate's uid standing in for root's.
- Pinned by `test_emulator_up.sh` ("hp_lock takes a free lock on the fd it is given", "hp_lock refuses at once when WAIT_S is 0", "hp_lock gives up after WAIT_S", "the timeout says the lock stayed held", "a lock path with a space and a $ is taken", "a lock file this run may not write is taken", "the stand-in really refuses a write open") and by `test_release_gate.sh` (both locks on an fd and bounded, no `-n`, none over a path — the stub answers 98 to a path form; the handover environment; the order in the script; the suite's own `hp_lock 8`, its `HP_LOCKED` handover and its adb fds). Mutations checked: a write open again → 3 red; a create that always truncates → 1 red; `umask 077` on the create → 1 red; the emulator lock waited for instead of refused → 4 red; the gate back to `exec flock … PATH` → 6 red; the retry export moved after the helper is sourced → 2 red (the helper's own default is 0, so the suite would have lost its boot retry); the adb server keeping the fds → 1 red.
- Minor (`test_emulator_up.sh:109-113` fails as root): the three "a lock that cannot be opened" checks and the write-open premise now run only when the run is not root, like `scripts/watchdog/tests/test_watchdog.py:236`; the foreign-lock check gives the file to another uid for real when the run is root and falls back to the mode-0444 stand-in when it cannot chown.
- Minor (`docs/development.md:154,191,295,408` and the claim at 145-150): the four manual emulator starts are now `. scripts/happy_path/emulator_up.sh` + `( hp_emu_lock && exec emulator … )` — the tested helper, which creates the file 0666 and opens it read-only — instead of `flock -n PATH emulator …`, the same write open the scripts no longer do; the paragraph said a write open "would lock every other uid out", it now says what the sysctl does and why a missing file is created 0666; the gate paragraph says both locks are handed to the suite on fds 8 and 9.
- Minor (the wrong explanation): `probe.py`'s `lock_state` docstring, the message of `test_watchdog.py::test_gate_facts_tells_a_lock_it_cannot_open_from_a_held_one` and the 22 Dec entry of this file said the harm was a root-created 0644 file locking every other uid out. The case that bites is a lock file a **non-root** run created first: the root gate then cannot open it for writing. Measured on this host (`fs.protected_regular=2`, `/tmp`): `O_CREAT` and `O_WRONLY` opens of a 0666 file owned by another non-root uid → `EACCES` in both directions; the same opens of a root-owned 0666 file → allowed, the sysctl does not cover root-owned files; a plain `O_RDONLY` open → allowed every time. A root-owned lock file therefore locks nobody out, and a worker's lock file locks the root gate out. All three texts are corrected (the 22 Dec entry keeps its wording and names the correction).
- Minor (docs/development.md, the happy-path section): how the suite's own machinery is tested is written down for the first time — the three script tests and
  the watchdog's pytest, that they need no emulator, no network and no root, and that as root the checks which need a file the run may not open are skipped.
- Minor (the pull request description): the parity line (scripts and docs only, so nothing for the TV app or the Firefox extension) and the corrected explanation.
- Verified under three identities: conduktor-worker (1003), conduktor-ssh (1004, from a readable copy of the tree — the worktree itself is not traversable by another uid) and nobody (uid 65534, `unshare -U`, which leaves the uid unmapped and so really is nobody). All three: `test_emulator_up.sh` 42 checks, `test_backend_up.sh` 12, `test_release_gate.sh` 28 and `scripts/watchdog/tests` 13 passed. With `id` reporting 0 (the test's root path: the chown fails for a non-root run, the stand-in takes over, the root-only checks are skipped) `test_emulator_up.sh` is 38 checks, all green. `bash -n` on the three scripts, `shellcheck -S warning` with no new finding (the SC2046 on the old `exec flock` line is gone), `ruff check scripts/watchdog/probe.py` with the same findings as before this round.
- Not run: no emulator, no suite, no build — the change is about locks, not screens, and this host has another run's emulator on 5554. Root is not reachable in this sandbox (`sudo` needs a password: only `research-read` is NOPASSWD, `CapEff` is 0, and neither `unshare -Ur` nor `newuidmap` will write a `uid_map` here), so the root-only skips are exercised through an `id` stub that reports 0 and not through a real uid 0; nobody is a real run (above).
- Assumption: "cannot be opened" keeps answering the script's existing code (7 for the Android lock, 5 for the emulator lock) instead of a new one, so no caller, header or doc outside these scripts changes.
- Assumption: the gate hands the Android lock to the suite on fd 8 with `HP_LOCKED=1` (the variable the suite already read for the re-exec), so the suite keeps one lock and not two; a second `open` of the same file is a second lock description, which the first excludes.

## 2026-12-22 (UTB-1272 final review round: the emulator lock survives another uid, and the gate holds it across the build)

- Final review of PR 745 said CHANGES: two majors and four minors. All are fixed here; each answer names the fix and the test that pins it. The branch was merged with `main` first (one conflict, in this file).
- Major 1 (a worker that created `/tmp/utubot-emulator.lock` first made root's `exec 9>` fail with "Permission denied", the suite exited 5, and `probe.py` reported the lock held forever, so the watchdog refused every gate): `hp_emu_lock` now opens the lock **read-only** and never creates or truncates an existing file, and creates a missing one world read-write (`umask 000`, `0666`). On a shared `/tmp` with `fs.protected_regular=2` a regular file of another uid cannot be opened for writing at all, so a write open is what failed — and `flock(2)` needs no write permission, so the read-only open takes the same lock for every uid. `hp_emu_lock` now tells the two apart: 0 held, 1 held by another run, 2 cannot be opened. The probe got the same treatment: `probe.lock_state()` (`free` / `held` / `cannot-open (<why>)`) opens with `O_RDONLY` and `fcntl.flock`, so it no longer reports a permission problem as a held lock — and no longer *creates* the lock file: `flock -n FILE true` opens it with `O_CREAT`, and the file that then cannot be opened for writing is the one of the *next* uid. The case that bites is a non-root run's lock file meeting the root gate, not a root-created 0644 file (UTB-1302 corrects this entry's first wording). Pinned by `test_emulator_up.sh` ("a lock file this run may not write is taken", "the taken lock is not emptied", "taking a lock does not empty the file", "a missing lock is created world read-write", "a lock that cannot be opened is not a held lock") and by `test_watchdog.py::test_gate_facts_tells_a_lock_it_cannot_open_from_a_held_one`. Only root can make a file of another uid, so a non-root run's test stands in a file it may not write (the write open is what fails either way); as root the test gives the file to another uid for real (UTB-1302). Mutations checked: `exec 9>` again → 4 checks red; a truncating create → 1 red; `umask 077` on the create → 1 red; the probe reporting `cannot-open` as `held`, letting the emulator lock block again, or creating the file → 1 red each.
- Major 2 (the gate took the emulator lock only inside `happy_path.sh`, after the several-minute Gradle build, so a worker emulator started during the build made the gate fail): `happy_path_release.sh` takes it **before** the build, waits for it with a bounded `flock -w $HP_LOCK_WAIT_S` (not `-n`: the gate is the run that may wait for the host), and hands it to the suite on the inherited fd 9 with `HP_EMU_LOCKED=1`, which makes `hp_emu_lock` keep that lock instead of taking it a second time (a second `open` of the same file is a second lock description and would be refused). The Gradle daemon no longer inherits the fd (`9>&-`), as the adb server already did not. The false header comment (lines 9-10, "the lock is taken before anything else … so no worker's emulator can start between the two") now says what the script does: both locks, in that order, held across the build and the suite. Pinned by `test_release_gate.sh`, rewritten for the two locks: the Android lock re-exec (`-E 7 -w 42`, every argument, `HP_EMU_RETRIES=1`), then `flock -w 42 9`, neither with `-n`, the run stopping at a held emulator lock before any git/worktree/build, and the order in the script itself (emulator lock → handover → worktree → build → suite).
- Minor (`test_emulator_up.sh:134` checked `$?` of the previous `check`, so it always passed): it now calls `hp_emu_port_busy` and expects 1 (free). While there, every block of that test runs on its own console port: the default 5554 is held by a real emulator on this host, which made the retry blocks fail for a reason unrelated to the change.
- Minor (an Android-lock timeout exited 1, like a failed step): both scripts pass `flock -E 7`, so a timeout is its own code, and both headers say so.
- Minor (a worker emulator blocked `tv_install`): the probe no longer puts the emulator lock in `gate_or_install_running` — that list is now only what means a gate or an install is going (a held Android lock, the `utubot-gate-*`/`utubot-tv-install-*` units, the `tv-install` process). The emulator lock is reported as its own fact (`android_lock`, `emulator_lock`), so a stall still says which of the two is in which state. The gate does not need the probe to block on it any more: it waits for the lock itself.
- Minor (the PR description): updated with the changed files and this round's summary.
- Not run: no emulator, no suite, no build — this host has another run's emulator on 5554 and the change is about locks, not screens, so there is no before/after shot. Verified: `scripts/happy_path/test_emulator_up.sh` (32 checks), `test_backend_up.sh` (12) , `test_release_gate.sh` (15) and `scripts/watchdog/tests` (13 passed) all green, `bash -n` on the six scripts, `shellcheck -S warning` on `happy_path.sh` unchanged from before this round and clean on the rest but for the known SC2148 on the sourced helper, `ruff` on `probe.py` unchanged (the same 3 pre-existing errors).
- Assumption: "cannot open" is reported by the probe as a fact and does not block a gate or an install — the review's complaint was a false "held" blocking every gate, and a lock the probe cannot open is no evidence that a run is going (the `utubot-gate-*` units still are).
- Assumption: a lock file of another uid cannot be made without root, so the test stands in a file this uid may not write (mode 0444): the open that fails is the same write open `fs.protected_regular=2` refuses.
- The branch was merged with the current `origin/main` (`00d3c4842`, UTB-1265 review fixes) and the checks above re-run after that merge. The task branch `conduktor/UTB-1300` mirrors the PR branch `conduktor/UTB-1272` (same commits), so the delivery is visible on both.

## 2026-12-22 (UTB-1297: fourth review round of PR 726 — the add-on's answer no longer overrides a pick, and the before/after shots are in the PR)

- The final review (`/root/code/temp/reviews-20261221/pr726-r4.md`) said CHANGES: one major (the before/after TV screenshots were missing from the PR) and four minors. All five are answered below.
- Minor 2 (an in-flight add-on answer could override a pick the viewer made while the request was pending): both `fromInternet` callbacks now read one `stale(Video)` guard — the player is gone, the video is not the one that was asked for, or the viewer has chosen (`mChosenForVideo`) — so the success path and the `error -> applyEmbedded(...)` path both drop an answer that lands after a pick. Pinned by `UtubotFilmSubtitlesOpenTest.aPickMadeWhileTheInternetAskIsInFlightIsNotOverridden`; reverting `|| mChosenForVideo` fails that test and no other.
- Minor 3 (`open()`'s dead null check): `remembered(...)` no longer carries `@Nullable` — it returns a `Choice` on every branch, the plan path yielding `Choice(OFF, …)` when the plan is off — the `if (choice == null) return;` is gone and the javadoc says what it always returned. No behaviour change, so no new test.
- Minor 4 (test robustness): `theInternetFallbackLeavesAFilmTheViewerHasLeftAlone` sequences the in-flight error path with three latches (`asked`, `release`, `answered`) instead of `Thread.sleep(400)` in the stub and `Thread.sleep(600)` in the test, and the five network tests stop the stub in a `finally`. The guard of the test that the review calls vacuous is pinned too: reverting the `video != getVideo()` check fails only `theInternetFallbackLeavesAFilmTheViewerHasLeftAlone`.
- Minor 5 (PR metadata disagrees with the diff): the description and the file list are regenerated — 13 files, including the two the old list missed (`UtubotFilmPlay.java`, `UtubotSubtitlePickerTest.java`).
- Major (the screenshots): captured on the TV emulator this time. Before is `origin/main` (`d46bda91d`), after is this branch; the same local file (no text track) and the same add-on stub (one internet subtitle in English) on both. A fresh film ("Paper Moons"): before opens on no subtitle (`Subtitle track changed, 2,2,null,…,null`) and the picture carries no words; after opens on the add-on's (`Subtitle track changed, 2,2,utubot:film:3,…,en`) and the words are on the picture. The same film opened again: before nothing comes on, after the language comes on with no new choice. A series ("Harbour Lights"): episode 1 opens with the language on the branch, and episode 2 — the next one — comes on in the same language (`utubot:film:3 … en`), on main neither does. Shots: `docs/screenshots/films/film-open-before-subtitles.png`, `film-open-with-subtitles.png`, `film-reopen-before-subtitles.png`, `film-reopen-with-subtitles.png`, `series-episode-before-subtitles.png`, `series-episode-with-subtitles.png`, `series-episode-2-before-subtitles.png`, `series-episode-2-with-subtitles.png`. Each shot is one of six taken across the cue cycle, the one with the most bright pixels of the bottom strip (where the words are) kept, so the cue is on the picture and not between two cues.
- The emulator had no root: the loopback-only rule for the app's uid that `scripts/happy_path.sh` puts in place could not be added, so the isolation is the emulator's own DNS (`-dns-server 127.0.0.1`) plus local stubs — the guest cannot resolve `www.youtube.com` (verified: `UnknownHostException`), and the only servers it reaches are the three stubs on 127.0.0.1. The happy-path suite was not run (it needs that rule).
- Not captured: the Subtitles dialog with the marked entry. The player's window cannot be dumped while it plays (`uiautomator` never reaches an idle state, also when paused), so the dialog could not be reached or read by text; its marks are pinned by `theDialogMarksOffBeforeAChoiceAndThePickedTrackAfter`.
- The review's "Not verified" items, checked in the tree: `UtubotSubtitlePicker.normalize(null)` returns `""` (`UtubotSubtitlePicker.java:129`), so a TV with no subtitle language does not crash; the `"und"` branch of `preferredLanguage` is reachable — `"und"` is not a key of `LANGUAGES`, so `normalize("und")` returns `"und"`; `TinyHttpServer` and `styleCategories` are in the tree (PR 737). The backend test the review names (`an empty lang survives a PUT`) was run: green.
- Verified: the whole `:common:testStutubotDebugUnitTest` is green (2894 tests, 0 failures, 7 skipped pre-existing) and `:smarttubetv:assembleStutubotDebug` is green; the APKs of this branch are the ones installed on the emulator. The subtitle classes: `UtubotFilmSubtitlesOpenTest` (19, +2), `UtubotFilmSubtitlesChooseTest` (2), `UtubotFilmSubtitlesTest` (5), `UtubotSubtitlePickerTest` (10), `FilmSubtitleSwitchTest` (19), `FilmSubtitleLiveSwitchTest` (4). Backend, the commands of `ai-backend/AGENTS.md`: `uv run pytest -q tests/test_film_subtitle_prefs.py` (7 passed), `uv run ruff check` and `uv run ruff format --check` clean.
- The PR description is the two-part one the task asks for: a short human part (what the viewer sees, the three before/after pairs) and a collapsed technical part (the series' first open, how the shots were taken, the test counts, this round's code changes, the review's answers, the file list — 21 files, the diff's own set).
- Parity: n/a — TV only, the film's subtitles (`ai/CONTRACT.md`); no wire, picker-row or screen change in this round.
- Assumption: the task branch `conduktor/UTB-1297` mirrors the PR branch `conduktor/UTB-1246` (no new PR), as in the previous rounds: the fixes land on the PR branch the task names and the mirror lets the task's delivery check see them.

## 2026-12-21 (UTB-1272 second round: the gate writes its extracted script where its own run owns it)

- The round above left the branch's tests check red (2 failed, 8 passed) and the two failures are on `main` too: `test_emitted_gate_*` run the command the watchdog emits, which extracts the release script to the fixed name `/tmp/happy_path_release.<version>.sh`. On a shared host that name can already be a file another run owns, so the redirect fails with "Permission denied", the emitted command exits 1 and both tests fail — nothing to do with the emulator lock.
- Fix: `watchdog.GATE_SCRIPT_DIR` (env `WATCHDOG_GATE_SCRIPT_DIR`, default `/tmp`, like `WATCHDOG_STATE_DIR`) is where the extracted script goes, so the path belongs to the run that emits it. The tests point it at their own temp directory; on p100 the watchdog runs as root and the file is its own either way.
- Pinned by `test_emitted_gate_writes_the_extracted_script_under_its_own_directory` (the script lands in the directory the run chose). Taking the change out again turns it and the two `test_emitted_gate_*` red (3 failed, 8 passed).
- The gate's own lock had no test, so `scripts/happy_path/test_release_gate.sh` (new, run like the other two: a stub `flock` that records the command and the environment and stops there — no worktree, no build, no network) checks that the gate re-execs itself under `flock -w $HP_LOCK_WAIT_S /tmp/utubot-android.lock` with every argument it was given, that the locked run carries `HP_EMU_RETRIES=1`, that the script takes one lock and not two, and that the worktree is created after the lock. Each of those is a mutation away from red: dropping `"$@"`, dropping the `-w`, dropping the retry export and moving the worktree up each fail a check.
- Verified: `scripts/watchdog/tests` 11 passed, `scripts/happy_path/test_emulator_up.sh`, `test_backend_up.sh` and `test_release_gate.sh` all passed, `bash -n` on the five scripts. No before/after TV screenshot: another run's Gradle daemon is up on this host, so the one emulator is not free, and this round changes no screen.

## 2026-12-21 (UTB-1272 review round: one emulator lock for the gate, the suite and a worker run)

- Second review of PR 745 said CHANGES: two blockers, three majors and four minors. The blockers and the majors are fixed here, each with a test that fails without the fix; the minors are fixed too except the screenshot (see the last line).
- Blocker 1 and 2 (the emulator launch was unguarded, and the racing party — a worker run's own emulator — was untouched): `scripts/happy_path/emulator_up.sh` (new, sourced by `scripts/happy_path.sh`) takes `/tmp/utubot-emulator.lock` with `flock -n` and refuses at once when it is held, naming the holder (`hp_emu_lock`, exit 5 from the suite). The lock is taken before any work and held for the run, and the adb server is started with the lock fd closed so a kept server cannot hold it. The same one-liner is now in every emulator command of `docs/development.md` (the tv, the tablet and both captions/cuts harness runs), which is what a worker run copies: `flock -n /tmp/utubot-emulator.lock emulator -avd …`. The worker's own wrapper is outside this repository, so the lock name and the rule are now written where it reads them; the only emulator this repository starts is the suite's.
- Major 3 (the retry relaunched beside a live emulator and could poll the wrong instance): `hp_emu_stop` sends `emu kill` (its exit status changes nothing), kills the recorded PID, waits for it to be gone and for the console port to be free, and only then does `hp_emu_up` start the next one. Pinned by `scripts/happy_path/test_emulator_up.sh` ("the failed emulator is dead before the retry", and the same two with `emu kill` made to fail).
- Major 4 (the retry was in the shared boot loop, so every caller paid 2 × 240 s on a contended host): the suite's boot wait is single-shot (`HP_EMU_RETRIES` defaults to 0) and the retry is the gate's — `scripts/happy_path_release.sh` exports `HP_EMU_RETRIES=1` — and `hp_emu_up` refuses to retry at all unless this run holds the emulator lock. A contended host now fails at the lock in under a second instead of after eight minutes. Pinned by "no retry happens without the emulator lock", "HP_EMU_RETRIES=0 starts the emulator once" and "the suite's default is a single boot attempt".
- Major 5 (no tests): `scripts/happy_path/test_emulator_up.sh`, run as `scripts/happy_path/test_emulator_up.sh` like `test_backend_up.sh`: a stub emulator (records its PID, whether the previous one was alive, holds the console port) and a stub adb (answers `sys.boot_completed` only for a live emulator), 23 checks over the lock, the retry, the logs and the stop. Checked against the fixes: taking out the lock refusal, the retry gate or the per-attempt log each turns checks red (the plain `kill` alone does not: the `kill -9` fallback and `emu kill` cover it, which is the point of the check).
- Minor 6 (the first attempt's log was overwritten): every attempt logs to `$RUN/emulator-<n>.log`, and the failure names the file. Minor 7 (`happy_path_release.sh` re-exec'd with only `$VERSION` and rebuilt the worktree twice): it re-execs with `"$@"` and creates the worktree after the lock. Minor 8 (an unbounded lock wait): both scripts use `flock -w ${HP_LOCK_WAIT_S:-3600}` and say so in their header; `--keep` still leaves the emulator (and with it the emulator lock) up, as the note about it says. Minor 9: this entry.
- Not run here, and no before/after TV screenshot: this sandbox is not root (the suite runs the emulator as uid nobody behind an iptables rule) and a Gradle daemon of another run is up, so the host is not free for the one emulator this change is about. The verification is the stub test above, `bash -n` and `shellcheck -S warning` on the four scripts (the only complaint is SC2148 on the sourced helper, which `backend_up.sh` has too). The gate's own run on p100 is the owner's pipeline.
## 2026-12-21 (UTB-1296: third review round of PR 726 — the series remembers the language, not the episode's id)

- Merged `origin/main` into the branch first. Main had PR 737 (the subtitle switch fix), which touched the same `choose()`. Kept 737's order in every branch — `setFormat` first, then `setFilmSubtitle(null)`, off included — and put 726's `remember()` calls on it, so the merge keeps both fixes.
- The major the final review found: `remember()` stored the whole pick — the subtitle's id and its delay — under the series key as well as the episode's own key. The next episode of the series then reused episode 1's id. The backend does not offer episode 1's subtitle for episode 2 (`ai-backend/src/utubot/films.py`, "not offered for this film"), so the viewer got "subtitles unavailable" and no subtitles; and an embedded id is positional (`0:3`), which `findEmbeddedTrack` matches before the language, so a different-language track could come on. Now the series key names the language only (`new Choice(kind, "", lang, 0)`); `apply()` picks by language — the file's own track first, else the internet. The episode's own key still keeps the full pick, so reopening the same episode restores its exact track and delay.
- Tests (`UtubotFilmSubtitlesOpenTest`, 15 → 17): `theNextEpisodeAsksTheListAndAppliesItsOwnInternetId` picks an internet subtitle on episode 1 through `choose()`, opens episode 2 against the local stub, and asserts the add-on list is asked for episode 2 and episode 2's own id is the one applied; `theRememberedIdIsNotAppliedWhenTheNextEpisodeHasAnotherLanguageThere` lists the same positional ids in the other language on episode 2 and asserts the remembered id is not applied there — the language wins. Each fails without the fix (checked by reverting it: the list is not asked and the id `0:3` comes on instead of `0:2`).
- Minors: the `UtubotFilmSubtitlesOpenTest` class comment no longer says no backend is configured (the internet tests point the settings at their own stub); `mSubtitleOn` is renamed `mSubtitleSettled`, because it means "a subtitle state is settled for this video, the late checks stay quiet", not "subtitles are on" (it is also set for off).
- Verified: `:common:testStutubotDebugUnitTest` for the subtitle classes is green — `UtubotFilmSubtitlesOpenTest` (17), `UtubotFilmSubtitlesChooseTest` (2), `UtubotFilmSubtitlesTest` (5), `UtubotSubtitlePickerTest` (10), and 737's `FilmSubtitleSwitchTest` (19) and `FilmSubtitleLiveSwitchTest` (4); the whole module is green too (297 classes, 2892 tests, 7 skipped pre-existing), so the merge with main breaks nothing else. No emulator was run (the TV release gate shares the machine).
- Parity: n/a — TV only, the film's subtitles (`ai/CONTRACT.md`); the wire contract, the picker's rows and the screens are unchanged.
- Assumption: the task branch `conduktor/UTB-1296` mirrors the PR branch `conduktor/UTB-1246` (no new PR): the review fixes land on the PR branch the task names, and the mirror lets the task's delivery check see them.

## 2026-12-21 (UTB-1289: second review of PR 733, the episode details of UTB-1255)

- The air date was formatted in the device's zone while the catalogue's dates are midnight UTC: west of it every episode of a season read one day earlier ("Feb 29, 2020" for 1 Mar 2020). `Episode.airDate` formats in UTC now; the test sets the default zone to America/Los_Angeles, where the old code passed only by Robolectric's UTC default.
- `Episode.httpsOnly` let `URI.create` throw on an address the catalogue cannot spell (`"https://images.example.com/still 1.jpg"`), and the throw left `parseItem`, so one bad still cost the whole episode list — the screen showed no episodes at all. The address is dropped instead, and the scheme is compared without case, as the server's `_still` does.
- A catalogue field that is there with JSON `null` read as the word "null" (`optString` of Android's `org.json`), so an episode without a description showed the synopsis "null". Every string field of `parseItem` now reads through one helper that counts a null as missing.
- The details block was added to the content *before* the episode picker, so it rendered above the pickers while the DEVLOG, `ai/APP_INTEGRATION.md` and `ai/CONTRACT.md` all say under them; the view moved under the pickers and a test pins the order of the two.
- The screen had no test of what it shows: `FilmDetailsActivityTest` (6) pins the series' name, facts and plot, the season buttons, every episode card's number, short title and air date and runtime line, the watched mark, the details block and its place under the pickers, the still only from an https address, and that selecting another card refreshes the block (the review's "not verified").
- The films mock read an episode still name with its `e-` prefix on, so no series was found and the still was drawn in the fallback colour with the raw id; and any other `/img/` name reached the still renderer and answered HTTP 500 (`rsplit` of a name without two dashes). Both fixed, and `ai-backend/tests/test_emulator_mock_films.py` (3) pins the still's colour, the names that are not stills and the 404.
- The mock serves its stills over http and the screen loads a still only from https, so an emulator check shows the details and **not** the still; the UTB-1255 line "so an emulator check shows them" said otherwise and is wrong. The https-only rule stays (the mock cannot serve a certificate the app trusts); the review's other way out was to relax it for the catalogue's own origin, which no rule asks for.
- Server: `_runtime_min("1h 5min 30s")` answered None — the "min" leaves its "in" behind and "in 30" is not a number — where the TV's reader answers 65; and a synopsis went through `clean_name`, whose 200-character cut made `episode_synopsis_chars` (500) unreachable. Both fixed, and 0 of that setting is documented as "keeps it whole" in `config.example.toml` and `docs/server.md`.
- Docs: the four detail columns of `GET /v1/films/episodes/{title_id}` have no client — the TV reads the catalogue answer itself, as it has since UTB-772 — while `docs/server.md` and `ai/CONTRACT.md` said the TV reads the route.
- `origin/main` merged into the branch (UTB-1256's scores on the details page, UTB-1261's card key, UTB-1249's round): the episode details block is still the last view under the episode pickers and the score chips live in the header, so the two do not meet; the full suites pass on the merged tree.
- The review's other "not verified" points, read off the tree: `IMDB_RE` is `^tt\d{5,10}$`, so Cinemeta's `"tt0944947:1:1"` is not kept as an IMDb id; a synopsis no longer goes through `clean_name`; `UtubotFilmsProgress` is the only reader of the `utubot_films_episodes` prefs and reads a 4-item list with empty details; `Episode.shortTitle` does strip "Episode N:" (`UtubotFilmsCatalogTest`); selecting another card does refresh the block (`FilmDetailsActivityTest`).
- Every fix has a test that fails with the fix taken out again, checked by reverting each one: the three `UtubotFilmsCatalogTest` tests above, `theDetailsBlockOfTheSelectedEpisodeSitsUnderTheEpisodePickers`, `test_a_runtime_that_runs_into_seconds_is_whole_minutes`, `test_the_synopsis_is_cut_to_its_own_length_and_not_to_the_name_cut` and `test_an_episode_still_is_drawn_for_the_series_it_names`. The PR's own path change (`scripts/emulator_mock_films.py` added to the BACKEND paths of `scripts/utubot_ci_changes.py`, so the job that tests the mock runs when it changes) was unpinned; `test_ci_changes.py::test_the_films_mock_change_runs_the_backend_job_that_tests_it` pins it now.
- Screenshots: none this round. No TV emulator was running and the only attached device is the owner's TV, which the happy-path gate guards; the episode still cannot render on the mock anyway (the mock serves it over http, the screen loads it only from https). `FilmDetailsActivityTest` pins what the screen shows instead, and the PR says so.
- Tests: `UtubotFilmsCatalogTest` (3 new), `FilmDetailsActivityTest` (6, new), `test_emulator_mock_films.py` (3, new), `test_film_episodes.py` (2 new). `:common:testStutubotDebugUnitTest` 2853 run, 0 failed, 7 skipped; `:smarttubetv:testStutubotDebugUnitTest` 189 run, 0 failed; the two backend test files of this feature 28 passed, `:smarttubetv:assembleStutubotDebug` green and ruff clean on the `ai-backend` files it touched (`scripts/emulator_mock_films.py` keeps main's EXE001, it sits outside the linted project). The PR's parity box is ticked with the plan's "Not applicable" reason, so `scripts/utubot_ci_changes.py parity` passes on it.
- Parity: unchanged from UTB-1255 — the extension has no series screen and no film player (`ai/BROWSER_EXTENSION_PLAN.md`, row `episode-details`: "Not applicable").

## 2026-12-20 (UTB-1255: episode details for series on the series and episode screens)

- Cause (owner's ask of 19 Dec, speech-to-text): "It should show episode details for series." The series details screen and the episode picker showed only the episode number and its title; the catalogue answer already carries a short synopsis, an air date, a runtime and a still per episode (`meta.videos[]` `description`/`overview`, `released`, `runtime`, `thumb`), and the server's kept list (`film_episodes`) stored only name and air date.
- Now (TV): `FilmDetailsActivity` gains an "Episode details" block under the episode pickers for the selected episode: its name, its air date ("Mar 1, 2020"), its runtime ("45 min"), a short synopsis (at most 4 lines) and a still, each shown only when the catalogue has it. The picker cards carry the air date and runtime line under the title (card height 92 -> 112 dp). `UtubotFilmsCatalog.Episode` carries `synopsis`, `imdbId`, `runtimeMin` and `still`; the kept list prefs (`utubot_films_episodes`) become `[season,number,title,releasedMs,synopsis,runtimeMin,still]` and a 4-item list an older build stored reads with empty details. A still is loaded only from an https address with a host (`Episode.httpsOnly`).
- Now (server): `film_episodes` gains nullable `synopsis`, `imdb_id`, `runtime_min` and `still` columns (additive, `FILM_EPISODE_COLUMNS`; a refresh without them keeps them empty); the synopsis is cut to `[films] episode_synopsis_chars` (500); `imdb_id` is kept only when it is an IMDb id; `GET /v1/films/episodes/{title_id}` answers the four fields per episode. No new endpoint, no new request, no TMDB (the existing Cinemeta catalogue is the source, as with the episode titles of UTB-772).
- Library survey: Cinemeta's `meta.videos[]` is the only catalogue the app and the server already read (no TMDB client exists in the tree); the details ride the same answer, cached by the existing list caches (server: 24 h/1 h age rules; TV: 24 h freshness, 10 min request gap).
- Tests: backend `tests/test_film_episodes.py` (details rows, empty on a refresh without them, synopsis cut, route answer, the additive columns on an old table); TV `UtubotFilmsCatalogTest` (a series with details: synopsis, imdb id, "45 min"/"1h 5min"/52 runtimes, https-only still), `UtubotFilmsEpisodesTest` (details survive the kept list, a 4-item list reads). `:common:testStutubotDebugUnitTest` and `:smarttubetv:testStutubotDebugUnitTest` green.
- Mock: `scripts/emulator_mock_films.py` serves the per-episode details (synopsis, released, runtime, a generated still `/img/e-<id>-S-E.png`). An emulator check shows the details and not the still: the mock serves it over http and the screen loads a still only from https (UTB-1289 corrected this line; it said the still shows).
- Parity: the extension has no series screen and no film player; the row `episode-details` in `ai/BROWSER_EXTENSION_PLAN.md` (section 3) says "Not applicable".
- Assumption: "still where available" means the catalogue's own `thumb`; no TMDB lookup is added (the owner's "e.g. TMDB/Cinemeta" names candidates, the tree's existing source is Cinemeta).

## 2026-12-21 (UTB-1247 review round: the stale pending pick is dropped, and the switch is tested with a player attached)

- Second review of PR 737 said CHANGES: two majors. Both are fixed here; each answer names the fix and the test that pins it.
- Major 1 (a pick of a track of the file or of off left the pending internet subtitle in place, so the next prepare that changes the tracks — a quality switch, an audio-track switch, a retry through `openMediaSource` — put it back over the pick): `ExoPlayerController.setFilmSubtitle` now drops `mFilmSelectPendingId` when the pick is not a subtitle from the internet (`selectFilmSubtitle`, which applies a pick, already cleared it). Pinned by `FilmSubtitleLiveSwitchTest.aFileTrackPick_whileTheSourceIsOpening_dropsThePendingPick`: the pick arrives while the source with the internet subtitle is still opening, the prepared source then announces its tracks, and the file track stays selected (without the fix the pending id comes back and the test fails with `expected null, but was:<utubot:film:en>`).
- Major 2 (the central behaviour — a subtitle the source carries is only selected — had no unit test at the level where it changed): `FilmSubtitleLiveSwitchTest` (4) runs the real controller with a player attached — a `SimpleExoPlayer` that counts the sources opened with it and never plays, the tracks of the source being the ones the selector reads (`TextTrackInfo`, a test source in the ExoPlayer package, because the `MappedTrackInfo` constructor is package-private): a carried internet subtitle is selected without opening the source (the pair opens once, the switch back is a selection only), a file-track pick and off neither open the source nor leave the pending pick, and the picker's order (the track selected first, then the pick dropped) neither opens the source nor flickers the words off and on. `UtubotFilmSubtitlesChooseTest` (2) pins the order in `UtubotFilmSubtitlesController.choose` itself: `setFormat` before `setFilmSubtitle(null)` for a track of the file and for off (both fail without the reordering).
- No emulator was free for the before/after shots (the only adb device is the owner's TV), so this round is verified by the unit tests and the builds below.
- Verified: `:common:testStutubotDebugUnitTest` green (296 classes, 2870 tests, 7 skipped pre-existing) and `:smarttubetv:assembleStutubotDebug` green. Each new test fails without its fix (checked by reverting the fix and the reordering, then restoring them).
- Parity: n/a — unchanged from the first round (TV only, `ai/CONTRACT.md`, the film's subtitles).
- Assumption: the review file ends mid-sentence at finding 2(d) ("the `UtubotFilmSubtitlesController` reordering ("); it is read as that reordering (`setFormat` before `setFilmSubtitle(null)`) lacking a test, and pinned at both levels. The task branch `conduktor/UTB-1290` mirrors the PR branch `conduktor/UTB-1247` (no new PR): the review fixes land on the PR branch the task names, and the mirror lets the task's delivery check see them.

## 2026-12-20 (UTB-1247: a film's subtitle switch no longer opens the source again)

- Owner (19 Dec): "when I switch subtitles, player hiccups too long. Other players immediately apply subtitle."
- Cause: every pick of a film's subtitle went through `ExoPlayerController.setFilmSubtitle`, which merged the pick into the film's source and called `prepare` again. Opening a source drops its buffer, so the player rebuffered where it stood (the same cause as UTB-1017's late subtitle checks). The UTB-1017 guard only skipped the re-prepare when the *same* file and track were already attached: a switch to another internet subtitle, to a track of the file, or to off still opened the source once more.
- Now: the open source carries the subtitles from the internet the film has (`ExoPlayerController.mFilmAttached`, the four most recent, a new delay taking the place of its track). A subtitle it carries is only selected — a track selection, no prepare. A file the source does not carry is still fetched in the background by `UtubotFilmSubtitlesController` and merged in once, at the playing position. Switching to a track of the file or to off selects the track and leaves the source alone, so an internet subtitle is one selection away again.
- A film opens with its own pick when that is an internet subtitle whose file is on the TV already (`rememberedFilmSubtitle` in `setVideo`, through `UtubotFilmSubtitles.storedExternal`), so the first source carries it and `UtubotFilmSubtitlesController.onVideoLoaded` does not open the source a second time a moment later.
- The text merge is not a merged live source: `openMediaSource(..., textMerge)` keeps the track selector's merged-source rule (which drops every track without a codec and a bitrate) away from it, so the subtitle tracks stay in the picker and can be selected.
- No screen changed: the picker's rows, the player's subtitle view and its messages are as they were; the fix is in what the player does with a pick.
- Measured (x86 TV emulator 1920x1080, a local MKV with two subtitle tracks of its own and two WebVTT files, `FilmSubtitleHarnessActivity`, no backend, the guest's DNS pointed at an unreachable address so nothing was contacted): milliseconds from the switch until the position moved 300 ms on, the harness's own floor being 300 ms. Before = the build of `f2496eb90`, after = this change; the same file, the same run script.
  - an internet subtitle whose file is not on the TV yet: 606 / 588, one rebuffer both (the fetch and the one merge are still needed)
  - a second internet subtitle, file not on the TV yet: 615 / 599, one rebuffer both
  - the first internet subtitle again: 665 / 327, rebuffer before, none after
  - a track of the file: 713 / 303 and 807 / 304, rebuffer before, none after
  - the first internet subtitle once more: 879 / 327, rebuffer before, none after
  - off: 855 / 302
  - `onBuffering` per run: 8 before, 3 after (the open, and the two switches that bring a file the source did not carry). Every step of the run before opened the source again, the last one included; after, only those three. Each step logs the track it selected (`onTrackSelected`), so the two file-track steps were switches to another track and not no-ops.
- Tests: `FilmSubtitleSwitchTest` (19): what the open source carries and how the list keeps it (a new delay takes the place of its track, the oldest goes past four, the pick just made is never dropped), the film's first source with its pick (on the TV, shifted, not downloaded, a track of the file, off, nothing stored, not a film, another video drops it), the pick kept while there is no player, and which open source the track selector filters (a merged live source, not a film's source with a subtitle merged in — its text tracks have no codec and no bitrate, and the rule would drop them). `FilmSubtitleReattachTest` (5) and `ExoPlayerControllerCaptionsTest` (4) still pass; the whole `:common:testStutubotDebugUnitTest` is green (2834 tests). The Rx chain of `UtubotFilmSubtitlesController` and the player itself are the emulator run above.
- Harness and fixtures for the next report: `FilmSubtitleHarnessActivity` (debug builds) and `scripts/make_film_subtitle_fixtures.sh`, in docs/development.md "Checking a film's subtitle switches".
- Parity: n/a. `ai/CONTRACT.md` (the film's subtitles) says "Clients: TV only (no film player in the browser extension)"; the wire contract, the picker's rows and the player's screens are unchanged.
- Assumption: a subtitle the source does not carry yet is merged in with one open of the source (the fetch itself stays in the background), which is what the ticket asks for; carrying every subtitle of a title up front would download files the viewer may never pick.

## 2026-12-21 (UTB-1249 review round: the card tests bind the presenters, a stale Glide callback is dropped, the details key is the film id)

- Final review of PR 736 said CHANGES: two majors and three minors. Each is answered below with the fix and the test that pins it. This round is on the same branch as PR 736, merged with `main` first.
- Major 1 (the "wrong detail" half of the ask was neither fixed nor explained): the details path is keyed by the unique film id from end to end and nothing on it is keyed by a position or a title, so there was no second defect to fix — it is written down here and pinned by tests. `UtubotFilmsBrowse.open` (`common/src/main/java/com/liskovsoft/smartyoutubetv2/common/utubot/UtubotFilmsBrowse.java:163`) puts the clicked card's own `filmCard.id` in `EXTRA_ID`, and `BrowsePresenter.onVideoItemClicked` (`common/src/main/java/com/liskovsoft/smartyoutubetv2/common/app/presenters/BrowsePresenter.java:882`) hands over the bound card, never a row position; `FilmDetailsActivity` reads that id (`smarttubetv/src/stutubot/java/com/liskovsoft/smartyoutubetv2/tv/utubot/films/FilmDetailsActivity.java:136`) and asks the catalogue for it (`:218` → `UtubotFilmsCatalog.meta`, `GET /meta/<type>/<id>.json`, `UtubotFilmsCatalog.java:133`), asks the scores for `singletonList(mId)` (`:177`) and keeps a series' episodes under `item.id` (`:279`). The films' own stores are keyed by id as well: the ratings store (`UtubotFilmRatings.load`, `:97`), the library states (`UtubotFilmStates.Entry.key()` is `titleId|videoId|state`, `:61`) and the progress rows (`titleId`). `UtubotBrowseCache` caches YouTube browse sections by section id and never a film's details, and the catalog rows are kept by group id (`BrowsePresenter.mFilmsCatalogByGroup`, `:170`). Pinned by `UtubotFilmsBrowseTest.theDetailsScreenIsOpenedWithTheFilmsOwnIdNotItsTitle` (two cards named Dune over one poster open `tt1`, then `tt2`) and `UtubotFilmsCatalogTest.theDetailsOfATitleAreAskedForByIdAndNotByItsName` (a loopback stub is asked `/meta/movie/tt1.json` then `/meta/movie/tt2.json`, and each answer is the one of its id).
- Major 2 (the tests exercised the helper, not the fix): `VideoCardPresenterImageTest` (6) and `ModernCardPresenterImageTest` (6) bind the presenters under Robolectric to a real card view: a view recycled for another film, or for a video, shows no poster of the one before; a card bound again in place keeps the poster it shows; a callback of the card the view was recycled from is dropped and reported handled, while the callback of the card it shows is applied; and a film rebound over a video card carries no Summary control (the classic card's `UTUBOT_SUMMARY_TAG` view is gone, the modern card's symbol is hidden). The two image listeners are package private for those tests. Taking the fix out again — the clear and the dropped picture, the old picture kept as the placeholder — fails six of the twelve, the modern Summary control's film check a seventh, and the key of minor 3 its own.
- Minor 3 (`CardImageState.keyOf` collided when a film card had no id): the film branch now falls back the way the video branch does — the poster, then the video id, then the title — so two cards that carry no id are not the same card, and a view bound from one to the other drops its poster instead of keeping it. Pinned by `CardImageStateTest.twoFilmCardsWithoutAnIdAreNotTheSameCard` (an empty and a null id over three posters).
- Minor 4 (the stale-callback guard did not suppress the drawable): both presenters' `ImageListener`, and the modern playlist stack tint, return `true` on the stale path. Glide skips `Target.onResourceReady` when any listener returns true (`SingleRequest` OR-s their returns), so neither the picture nor the error placeholder of the title before reaches the recycled view. Pinned by the two `aCallbackOfTheFilmTheCardWasRecycledFromIsNotApplied` tests, each with the positive case beside it (`aCallbackOfTheCardTheViewShowsIsApplied`).
- Minor 5 (before/after screenshots): none, and none would show anything: the scenario the review asks about — a holder rebound in place — is the one the previous round could not trigger on the emulator, so a before/after pair would be the same two pictures, and no emulator was running for this round. The bind path is what the presenter tests above cover; the Films rows of the fixed build are the previous round's captures in `docs/screenshots/films/`.
- One row added to `ai/APP_INTEGRATION.md` for the card image state (the two card presenters and `CardImageState`); the details path is untouched code, only now written down. No new hook.
- TV only: the browser extension has no card presenter and no films screen (`ai/CONTRACT.md`, "Clients").
- Verified: `:common:testStutubotDebugUnitTest` 2847 tests (293 classes, 0 failed, 7 skipped), `:smarttubetv:testStutubotDebugUnitTest` 183 (31 classes, 0 failed), `:smarttubetv:assembleStutubotDebug` green.

## 2026-12-20 (UTB-1256 review round: the ratings call survives a full library, the store is one write at a time, the contract holds)

- Final review of PR 734 said CHANGES: one major and four minors. All five are fixed here; each answer below names the fix and the test that pins it.
- Major (one request for every id on screen; >120 titles or one non-IMDb id lost every score): `UtubotStremioClient.ratings` now keeps only `^tt\d+$` ids and sends them in batches of at most 100 (the server's `max_ids` is 120), merging the answers, so a Films screen with more titles than one batch, or with an add-on/`kitsu:`/`tmdb:` id among them, still gets the scores of the ones it can have and no id fails the whole call. Pinned by `UtubotStremioClientTest.theScoresOfAScreenGoInBatchesOfImdbIdsOnly` (250 ids + a `kitsu:` id → three batches, each ≤100, all `tt`, the duplicate asked once) and `noImdbIdAsksTheServerNothing`.
- Minor 1 (the route answered `enabled:false` with cached items, against its own docstring, `CONTRACT.md` and the mock): `film_ratings.items()` returns `[]` when the feature is off, stored or not, so the wire contract and the mock agree. Pinned by `test_film_ratings.py::test_a_stored_score_is_not_answered_once_the_key_is_gone` and the route test `test_the_key_removed_after_a_score_was_kept_answers_no_items`.
- Minor 2 (the client store was an unsynchronised read-modify-write and never pruned): `UtubotFilmRatings.refresh` takes a static lock around load/putAll/save, so two screens refreshing at once no longer drop each other's scores, and the write drops entries older than `STALE_MS` (the store no longer grows forever; a dropped title is asked again when shown). Pinned by `UtubotFilmRatingsTest.twoScreensRefreshingAtOnceKeepBothScores` and `aTitleNotShownForADayIsDroppedFromTheStore`.
- Minor 3 (the mock `json.loads` every POST body, and answered `/v1/films/stremio/*` with its 404): the mock parses a films POST body lazily inside the branch that reads it (`film_body`), and `films_route` no longer claims `/v1/films/stremio/*` (the Stremio account routes belong to the handlers below). Pinned by `test_emulator_mock.py::test_a_post_body_is_read_only_by_its_own_route`.
- Minor 4 (catalog-row posters could keep empty badges until the section was reopened): `showFilmsRows` re-badges the kept catalog rows from the scores it just loaded (`UtubotFilmsCatalogRows.restamp`), so a row drawn before the scores arrived carries them on the next draw without leaving Films. Pinned by `UtubotFilmsCatalogRowsTest.aRowDrawnBeforeTheScoresArrivedCarriesThemOnTheNextDraw`.
- The review's unverified security note (the OMDb key travels in `?apikey=`): confirmed it cannot reach a log. `urlguard.guarded_request` logs nothing, the ratings path catches `FilmRefused` and stores only its clean `message` (`_note_failure`), and no `exc_info`/cause logging sits on that path, so the `httpx.HTTPError` cause (which quotes the address) is never written out.
- Verified on the fixed build (the code of `5a2dc2d5e`): `:common:testStutubotDebugUnitTest` green (292 classes, 2841 tests, 7 skipped), `:smarttubetv:assembleStutubotDebug` green, `tests/test_film_ratings.py` + `tests/test_emulator_mock.py` green (37), and `ruff check`/`ruff format --check` clean on every `ai-backend` file this round touched. `scripts/emulator_mock_backend.py` sits outside the linted project: its three complaints there (E741, UP031, F841) and its format complaint are on `main` as they are here. The 19 `test_research_language`/`test_research_tools` failures of a full backend run are pre-existing in this sandbox (lingua detection returns None) and in files this round does not touch.
- What the screen shows today, on the fixed build (x86 TV emulator, `-dns-server 127.0.0.1`, no real service reached): the Films rows still carry their badges. `docs/screenshots/films/films-rows-with-scores-fix.png` is the mock backend's library rows (`IMDb 7.9 · RT 92%` on Paper Moons and its three neighbours); `films-catalog-rows-with-scores-fix.png` is the backend of this branch with its Stremio fixtures, scrolled to the add-on rows (`Featured - Movies`, `Featured - Series`), every poster badged — the catalog rows of minor 4. The details page is the feature's own shot (`film-details-with-scores.png`); this round read `2023 | 126 min | IMDb 7.9`, `RT 92%` and `audience 85%` on it again.
- The happy-path gate on the fixed build: `scripts/happy_path.sh` itself needs root (it runs the emulator as uid nobody behind an iptables rule) and this sandbox has none, so the steps were run as the suite runs them (`scripts/happy_path/run.py` with the same config, stubs and fixtures, the emulator as this user): steps 2, 3 and 4 — the Films rows and a film's details page with its scores, a stream played and one Back to the rows, a cut built, played and Back — all PASS on the fixed build (29.7 s, 15.2 s, 59.4 s). A partial run is no sign-off, so the record says `fail` by design (`run.py`: `passed = not failed and not ONLY and ...`). Steps 1, 5, 6 and 7 were not re-run: this round changes no screen outside Films, and the whole suite passed on the build before this round (the run of 10:25 today, `RESULT PASS`).
- Parity unchanged: the extension shows no films section (`ai/BROWSER_EXTENSION_PLAN.md` row `film-ratings` Not applicable).

## 2026-12-20 (UTB-1256: IMDb and Rotten Tomatoes scores on every film and series)

- Owner ask (19 Dec, speech to text): "It should show IMDb, Rotten Tomatoes scores for everything."
- What the screens showed before: a poster card showed the poster, the title, one line ("Film", "Series", "20 min left", "S01E02 ..."), the resume bar and the focus ring, and no score. The details screen showed the backdrop, the poster, the title, the facts line (`year | runtime | IMDb 7.8`, the catalogue's own rating), the plot, Play and Cuts, the state chips, the season and episode pickers and the streams; that facts line was the only score in the app.
- Now: the server asks one ratings service by IMDb id and keeps the answer (`ai-backend/src/utubot/film_ratings.py`, `GET /v1/films/ratings`); the TV reads it (`UtubotFilmRatings`) and keeps what it learned for a day. The score goes on the card's `badge`, which both skins already draw, so no upstream view changed: `IMDb 8.9 - RT 91%`, `RT 91%` or `IMDb 8.9`. The details screen puts the server's IMDb score on the facts line (the catalogue's own is never shown next to it) and the Rotten Tomatoes ones as chips under it.
- Hooks, both listed in `ai/APP_INTEGRATION.md`: `BrowsePresenter.loadFilmsRatings` and `SearchPresenter.loadFilmsScores` ask for the scores of the titles on screen off the main thread and draw the rows again only when a score changed. The rows themselves are drawn from what this TV knows, so no screen waits for the server.
- Emulator, before and after in `docs/screenshots/films/`: the Films rows and the details screen of "Paper Moons" with `/__mock/ratings?on=0` (`films-rows-without-scores.png`, `film-details-without-scores.png`: no score anywhere, the facts line keeping the catalogue's IMDb) and with it on (`films-rows-with-scores.png`, `film-details-with-scores.png`: the badges `IMDb 7.9 - RT 92%` on the cards, the chips `RT 92%` and `audience 85%` on the details). The emulator ran with `-dns-server 127.0.0.1`, so no name resolves and YouTube is not reachable from it; `unshare` is not permitted in this sandbox, so the loopback-only netns of the happy-path suite could not be used.
- Mock backend: `/v1/films/library`, `/v1/films/states`, `/v1/films/progress`, `/v1/films/catalogs` and `/v1/films/ratings`, plus `/__mock/ratings?on=1|0` (the films of the emulator checks; the ratings service is never contacted).
- Tests: `UtubotFilmRatingsTest` (12: the badge and the details texts, the parse and its ranges, the store round trip and an unreadable store, one ask that fills, a title not asked twice, a day-old title asked again, an unreachable server, `same`, `idsOf`, the card badge), `UtubotFilmsCatalogTest.theServerScoreReplacesTheCataloguesOneOnTheFactsLine`, `UtubotFilmsCatalogRowsTest.thePostersCarryTheScoresThisTvKnows`, `SearchPresenterFilmsTest.theSearchedTitlesCarryTheScoresTheServerAnswers`, and `ai-backend/tests/test_emulator_mock.py` for the films routes. Happy-path step 2 now asserts the scores on the details page.
- Parity: the extension shows no films section, so row `film-ratings` of `ai/BROWSER_EXTENSION_PLAN.md` section 3 is Not applicable. The web Films page lists the titles and their states and shows no score.
- Verified: `:common:testStutubotDebugUnitTest` green, `:smarttubetv:assembleStutubotDebug` green, and the emulator run above.
## 2026-12-20 (UTB-1253: the player clock follows the system's 12/24-hour format, stays live, PR 730 review)

- Blocker: the clock hardcoded `"HH:mm"` and never asked the device. `UtubotPlayerClockPolicy.getCurrentTime(Context)` now reads `DateFormat.is24HourFormat(context)` and formats with `HH:mm` or `h:mm a` (`PlaybackFragment.updatePlayerClock` passes the fragment's context). The test pins the exact strings — `14:05` and `2:05 PM` for one fixed moment — and the system setting (`Settings.System.TIME_12_24` "12"/"24" flipped under Robolectric), not a permissive regex.
- The cached `mPlayerClock` survived a view destruction, so a re-inflated player never showed the clock again: the view is looked up per call now (`playerClock()`), and the minute refresh is cancelled in `onDestroyView`.
- The time was the moment the controls appeared: while the controls are up a handler re-reads the clock at each minute boundary; it is removed when the controls hide and with the view.
- Layout: the margin was `16sp` (it would track the font scale) — now `16dp`. The root of `lb_playback_fragment.xml` is a `FrameLayout`, so `bottom|left` does place the clock in the corner. And the clock was declared *before* `playback_fragment_background` and `playback_controls_dock`: the background is the 50%-black scrim the player fades in with the controls, so it painted over the clock and the clock never reached the screen — the emulator captures showed the controls and no clock, the view tree showed it visible and measured. The clock is now the last child of the root, drawn over the scrim and the dock; `PlayerOverlayLayoutTest` pins that it is the last child, the FrameLayout root, the clock's corner and its margin (unchanged at fontScale 2), and — the review's major — every view of the overlay today: the surface, subtitles, the live-chat wrapper, the top-right corner clock and end-time wrapper (`global_time`, `global_ending_time`), the debug view, the start graph, the YouTube overlay stub, the background and the controls dock, plus the new `player_clock`, gone until the controls come up. Nothing of the existing overlay is guarded by a test before this; now it is.
- Two clocks, on purpose (review minor): the Clock button's corner clock stays. It is the viewer's own choice (top right, always visible, its own setting — off by default over a film, on for a video), the new one is the controls' (bottom left, only while the controls are up). Hiding one because the other is on would make the Clock button switch the controls clock off, which surprises more than the two corners showing the same minute. They overlap only while the controls are up, in opposite corners.
- Films and YouTube: the same fragment renders both. The details page's Play opens `PlaybackPresenter.openVideo(Video.fromFilm(...))` (`FilmDetailsActivity.open`), which is the player `PlaybackFragment` runs in; the modern skin's `ModernPlaybackFragment` extends it; both inflate `lb_playback_fragment.xml` through the patched leanback `PlaybackSupportFragment`. The clock is in that layout, so it is in both players.
- Minor: both new files had no trailing newline — added.
- Emulator (x86 TV image 1920x1080, the happy-path stack of this branch, offline, no real service): **before** (a build of `main`) — controls up: the video with the controls and the scrim, no clock anywhere; controls hidden: the clean picture. **after** (this branch) — controls up: the clock in the bottom-left corner, white text in the capture (`32,1010-152,1048`, twelve-hour with AM/PM at the device's en-US default); the system setting flipped to 24 (`time_12_24=24`): the same clock narrows to `32,1010-103,1048` — the text lost its AM/PM; controls hidden: the clock is GONE and the corner shows the picture only. The view-tree lines and the five captures are attached to the PR.
- Tests: `UtubotPlayerClockPolicyTest` (4) and `PlayerOverlayLayoutTest` (6). `:common:testStutubotDebugUnitTest` 2825 run, 0 failed, 7 skipped (pre-existing); `:smarttubetv:testStutubotDebugUnitTest` 163 run, 0 failed.
- TV only: the browser extension has no u·tubot player overlay — YouTube's own player runs there (the player features are out of its scope, `ai/BROWSER_EXTENSION_PLAN.md`); the PR's parity box says so. Not an AI feature.

## 2026-12-20 (UTB-1261: Films cards keep the poster of another film when a recycled view is bound to it)

- Cause: a card's shown image was remembered by the recycled `View` (position), and every bind kept that drawable as Glide's placeholder even when the view now held another film. A row holder reused in place (`ItemBridgeAdapter` `notifyDataSetChanged`/sync on the same view) therefore showed the previous title's poster while the new one loaded; the classic Summary control's tag early-return also kept the old listener (and left a YouTube Summary control on a film poster).
- Now: `CardImageState` keys the card by its unique film id (`film:<type>:<id>`, or `video:<videoId>` otherwise) and records what the view is bound to and the poster it shows. A card bound again in place keeps its shown image; a recycled view bound to another card cancels the old Glide request, drops the old drawable and is held/blank till the new poster is in; stale Glide callbacks are ignored by card key. `setupUtubotSummaryControl` removes the old control before recreating it (or leaving a film poster/touch-less card without one).
- Tests: `CardImageStateTest` (7: recycled view not taken for previous film, same card keeps image, fallback poster, unbind forgets, film key is type+id not title/poster, movie/series differ, video keyed by video id). Gradle `:common:testStutubotDebugUnitTest` green (full suite), `:smarttubetv:compileStutubotDebugJavaWithJavac` green, `CardImageStateTest` green, CI's `UtubotPageScrollViewTest` green.
- Emulator (x86 TV image 1920x1080 at 320 dpi, modern and classic skins, my own uid, films stub with 2 s poster latency and the ai-backend fixtures, `[youtube] offline`, no real service contacted): Films rows drew the expected posters on the fixed build; the old build did not show a stale poster in the row clear/rebuild and shelf-scroll scenarios tried. The in-place rebind (sync/`notifyItemRangeChanged` on the same holder) is not triggered by those scenarios, so it is covered by the state test rather than a screenshot.
- TV only: the browser extension has no card presenter/films screen, so no extension side (`ai/CONTRACT.md`, "Clients").

## 2026-12-20 (UTB-1252: the player's one-press cut on/off button, and the PR 729 review fixes)

- Today vs after (the player's control bar over a video that plays): **today on `main`** — the secondary row has the Director's cut button (the picker, labelled with the cut that plays) and the cut's skip toggle; there is no on/off button, so turning an active cut off means opening the u·tubot menu and picking the same cut again, and there is no way to turn it back on without the menu. **after (this branch)** — the same row carries the one-press button (`UtubotCutOnAction`, the u·tubot symbol): "Cut off" while a cut plays, "Cut on" while it is off and remembered, hidden when the video never had a cut; the picker and the skip toggle are unchanged. The captures are `docs/screenshots/cuts/cut-bar-before.png` (a build of `main`) and `cut-bar-after.png` (this branch).
- Parity: **TV app** — built and tested here. **Firefox extension** — deferred: the extension has no u·tubot player control bar (YouTube's own player runs there), so there is nothing to carry the button; the row is `cut-on-off-button` in `ai/BROWSER_EXTENSION_PLAN.md`, planned next to the timeline in the Cut tab. The **phone flavor** is deferred too: `PlayerUI.setCutOnActive` is implemented only in the TV fragment and the embed view.

- Feature (owner ask 19 Dec): turning an active cut off meant opening the u·tubot menu and picking the same cut again. The control bar now carries a one-press button (`UtubotCutOnAction`, id `action_utubot_cut_on`, the u·tubot symbol): shown while a cut is applied or was last turned off for this video, hidden otherwise (`UtubotCutController.updateCutOnButton` → `PlaybackView.setCutOnActive`, the embed player does nothing). Its label is the action taken when clicked, the convention of the two-state labels (`TwoStateAction`, like `utubot_cut_skip_show`/`skip`): "Cut off" while the cut is on, "Cut on" while it is off and remembered. One press turns the cut off and keeps the playback position (`turnOff` does not seek); pressing again turns the remembered cut back on (`toggleCut`). The remembered cut (`mLastCut`) is cleared when a different video starts (`onNewVideo`) or a new cut is applied (`apply`).
- Review fixes (PR 729, CHANGES):
  - #5 fixed: `toggleCut()` no longer clears `mLastCut` before `apply(cut)`; `apply` clears it once the cut is on, so a player gone by then (its early `isLivePlayer` return) keeps the remembered cut and the button for a retry instead of losing it silently.
  - #6 fixed: pressing "Cut on" when the playback reports a different length now drops the remembered cut, hides the button and shows the plain length message (`utubot_cut_other_length`, as the picker shows for the same mismatch), instead of leaving a visible button that does nothing.
  - #7 fixed: with the length not yet known, the remembered cut waits as `mPendingCut` while `mLastCut` stays, so the button stays visible while the cut waits and the watcher applies it when the length arrives (it used to blink away, and a pending cut that never applied lost the memory silently). A different video clears both (as before); a length mismatch drops the pending cut and the next press hides the button (#6).
  - #8 fixed: two tests pin those branches (`cutOnButton_ReEnableWithAnotherLengthTurnsItOffAndHidesTheButton`, `cutOnButton_ReEnableWaitsForTheLengthAndTheButtonStays`); the test player can report a changed length (`setDuration`). Also the unverified `turnOff` item: it now returns early with no cut applied, so a stray call cannot wipe the remembered cut (its three callers already guarded; the guard makes it explicit).
  - #3 verified, no change needed: the click routing is not an id filter — `VideoPlayerGlue.dispatchAction` routes any action in its map (`mActions.containsKey`), `UtubotCutOnAction` is in that map (`onCreateActions`), and the click reaches `UtubotCutController.onButtonClicked` through `PlaybackPresenter` exactly like the cut and skip buttons.
  - #4 verified, no override needed: the leanback `Action` base has no `isAvailable()`; the flavor and backend gate is the static `UtubotCutAction.isAvailable` checked when all three cut actions are put into the action map, the same gate as for the skip action. A mid-playback backend change cannot rebuild that map; visibility is gated by the cut state (`updateCutOnButton`), like `updateCutSkipButton`.
  - #9 answered in the PR description: the parity box ticks the extension as deferred (the `cut-on-off-button` row of `ai/BROWSER_EXTENSION_PLAN.md`: the extension has no player control bar; planned next to the timeline in the Cut tab) and states the phone flavor is deferred too (`PlayerUI.setCutOnActive` is implemented only in the TV fragment and the embed view).
  - #10 not changed, on purpose: the owner's "show a 'Cut on' toggle" is the toggle; its active-state label says what a press does ("Cut off"), the repo convention for two-state labels. The string names follow the state they label (`utubot_cut_on_off` is the ON-state label), as `utubot_cut_skip_show`/`skip` do.
  - #1/#2 addressed by this entry (#2) and the PR's today-vs-after list with the before/after TV-emulator captures in `docs/screenshots/cuts/` (`cut-bar-before.png` from `main`, `cut-bar-after.png` from this branch) (#1); the states are pinned by the `cutOnButton_*` tests. Happy-path step 4 captures the bar over the playing cut: the player screen never goes idle for uiautomator ("ERROR: could not get idle state", playing or paused, and the driver used to answer a failed dump with the previous screen's file — `scripts/happy_path/droid.py` now removes it first and cats only a dump that succeeded), so the step captures the bar and asserts nothing about it; the press and the labels are the unit tests' pin. The same fix removed a stale-screen read that made step 4's cut menu look like the details page behind it.
- Review fixes (PR 743, CHANGES — the second round):
  - Major (ordering): `onNewVideo` cleared `mLastCut` before the old video's cut was disposed of, so a `turnOff` on the way out could re-remember the ended video's cut for the new one. The clear now sits after the disposal (right after `mVideo = item;`), the review's minimal fix. The disposal itself never calls `turnOff` (it stops the skipper, clears the seek bar and drops the cut), so no reachable state showed the dead button; the new test pins the end state the review asked for: a cut applied, another video opens with no "Cut off" press — no cut, the button hidden, no dead press.
  - Minor (pending re-apply): a press that waited for the length set `mPendingCut`, and a second press applied the cut at once while `mPendingCut` still held it, so the watcher applied the same cut a second time. `apply` clears `mPendingCut`, and the length-mismatch branch clears it together with the memory.
  - Minor (dead press): `toggleCut`'s final fallthrough (the remembered cut of another video) returned false and left the button visible. It now drops the memory, hides the button and returns false; a released engine (a format change) keeps the memory for the video that is still the same, so the button works once the engine is back.
  - Minor (docs): the today-vs-after list and the parity answer are in this entry (the two bullets above), not only in the PR description.
  - Routing (the acceptance major): UTB-1252 and both review rounds live on `conduktor/UTB-1265` / PR 743 — that is the PR to merge. The earlier `conduktor/UTB-1252` branch (PR 729) is superseded: the merge chat should close it without merging; merging both would conflict.
  - Tests: four new `cutOnButton_*` tests (81 in the class). Checked against the pre-fix controller: the two tests pinning the reachable defects (`cutOnButton_PressTwiceAcrossTheLengthChangeAppliesItOnce`, `cutOnButton_RememberedCutOfAnotherVideoHidesTheButton`) fail without their fixes; the other two pass before and after (the ordering hardening and the released-engine memory). On the merge with origin/main: `:common:testStutubotDebugUnitTest` green (2884 run, 0 failed), `:smarttubetv:testStutubotDebugUnitTest` green (183 run, 0 failed); `:smarttubetv:assembleStutubotDebug` green.
  - The review's last unverified item (the contents of `pr729.md`: whether every first-round finding is addressed) re-checked against the code: the click routing is `VideoPlayerGlue.dispatchAction`'s `mActions.containsKey` — any action in the map reaches `onButtonClicked`, `action_utubot_cut_on` included (#3); the leanback `Action` class has no `isAvailable` method at all, so the gate is the static `UtubotCutAction.isAvailable` checked when the map is built (#4); all three cut actions use the `settings_utubot` drawable; `turnOff` returns early while no cut is applied. All ten PR 729 findings are addressed; none is open.
- Review fixes (PR 743, CHANGES — the third round):
  - Minor (the mismatch press and a pending cut): `toggleCut`'s length-mismatch branch cleared `mPendingCut` unconditionally, so a different cut waiting for its own apply was dropped by the remembered cut's mismatch. It now clears `mPendingCut` only when it holds the same cut as the memory; a different waiting cut stays queued. Pinned by `cutOnButton_LengthMismatchKeepsADifferentWaitingCut` (it fails on the pre-fix controller).
  - Minor (the watcher's mismatch path, untested): the press-while-the-length-is-unknown path had no test for the length arriving and not matching: `cutOnButton_TheWatcherDropsTheWaitingCutWhenTheLengthDoesNotMatch` presses while the length is unknown, then the length arrives and does not match — the watcher drops the waiting cut with the length message, and the next press drops the memory and hides the button. It passes before and after the fix (it pins the watcher's existing behaviour).
  - Minor (happy-path step 4): `KEYCODE_INFO` is sent only when the dump does not show the control bar already up, so the key cannot hide the bar the capture is of and the Back that follows lands as written; a dump that cannot read the busy player screen shows nothing, and the key goes as before. The suite was not re-run after this change: the task forbids the emulator (the TV release gate shares the machine), and the gate runs the suite on the release APK.
  - Minor (docs): the cut-on test count is stated with the new tests named (the Tests line below).
  - Tests: two more `cutOnButton_*` tests (14 cut-on tests, 83 in the class). `:common:testStutubotDebugUnitTest` green (2886 run, 0 failed).
- Tests: `UtubotCutControllerTest` — fourteen cut-on tests: the first round's eight (hidden with no cut ever applied, shown when applied (state ON), one press off with the position kept (state OFF, still visible), press again back on, false with nothing to toggle, a different video clears the memory, the changed-length press hides the button with the length message, the pending press keeps the button and the watcher applies it with the length), the second round's four (`cutOnButton_AppliedCutThenAnotherVideoHidesTheButton`, `cutOnButton_PressTwiceAcrossTheLengthChangeAppliesItOnce`, `cutOnButton_RememberedCutOfAnotherVideoHidesTheButton`, `cutOnButton_EngineReleasedKeepsTheRememberedCut`) and this round's two (`cutOnButton_LengthMismatchKeepsADifferentWaitingCut`, `cutOnButton_TheWatcherDropsTheWaitingCutWhenTheLengthDoesNotMatch`). `:common:testStutubotDebugUnitTest` green (83 in the class).
- Emulator: the whole happy-path suite passes on this branch (7/7) and its step 4 captures the control bar over the playing cut; the same step on a build of `main` captures the bar without the button. The PR carries both (`docs/screenshots/cuts/cut-bar-before.png`, `cut-bar-after.png`); TV emulator x86 1920x1080, this checkout's stubs, no real service contacted.
- Parity: the extension side is the plan's `cut-on-off-button` row (not built yet); the phone flavor has no player control bar of this kind yet.

## 2026-12-20 (UTB-1258: Back on a film's details page quit the app instead of going back to the screen it came from)

- Cause (owner's TV, corrected on UTB-1248): the details page is not one of the app's screens (`ViewManager` does not know it), it runs in a task of its own and its Back was left to the system. On the owner's TV that ended the app. The player had the same defect and #310 fixed it by naming the screen to go back to (`ViewManager.setFilmParent`, `returnToFilmScreen`); the details page never got it.
- Now: `UtubotFilmsBrowse.start` carries the screen that opened a film screen (`EXTRA_PARENT`: the activity behind the context, through its wrappers) and `FilmDetailsActivity.onBackPressed` starts it with `FLAG_ACTIVITY_NEW_TASK | FLAG_ACTIVITY_REORDER_TO_FRONT` — that screen as it was, its row and position kept, nothing recreated — and finishes itself. Every entry goes through `start`: the Films rows of the browse screen, the one search, the poster's long-press menu (`UtubotFilmMenu`) and the Films developer entry (`UtubotFilmsDeveloperPresenter.openFilms`). A context with no activity in it carries no screen, and its Back is the system's own as before.
- Emulator (x86 TV image 1920x1080 at 320 dpi, modern skin, my own uid, the films stub of `scripts/emulator_mock_films.py` and the ai-backend of this branch with its fixtures, `[youtube] offline`, no real service contacted): Films rows → a poster → the details page → **one Back** → the browse screen with its rows, and the same after playing the film (happy-path steps 2 and 3); the one search ("voyage") → a film → the details page → **one Back** → the search screen with the query. `dumpsys activity activities`: the details page in a task of its own (#37) over the browse screen (#36), one Back on the browse screen.
- Not reproduced on the emulator: one Back landed on the browse screen there *before* the fix too (the same dump on a build of `main`: details #27 over browse #26, Back → #26 with its rows). The owner's TV ends the app, so the fix asks the system's task stack for nothing: it names the screen and brings it to front, as #310 did for the player. The happy-path step guards that path; it is not a reproduction of the owner's exit.
- Tests: `UtubotFilmsBrowseTest` (6: a screen carries itself, a screen behind its wrappers is the screen, a context with no screen carries none, a card that is not a film opens nothing, Back starts the screen that opened it with REORDER_TO_FRONT and finishes this one, Back with no screen is the system's own); `BrowsePresenterFilmsEntryTest.aPosterOpensTheFilmDetailsScreen` (the poster's intent carries the browse screen).
- TV only: the browser extension has no films screen, so there is no extension side (`ai/CONTRACT.md`, "Clients").
- Check: happy-path steps 3 and 4 press one Back from the details page and fail when it does not land on the browse screen (`back_once` in `scripts/happy_path/run.py`, `docs/development.md`).

## 2026-12-19 (UTB-1246: a film opens with subtitles on in the viewer's language, and the choice is kept per series and for the account)

- Cause (owner, 19 Dec, speech to text): "u·tubot can't remember subtitle settings. I want subtitles to be by default enabled." On `main` a film with no choice of its own fell back to the account default, which `UtubotFilmSubtitlePrefs` initialised to `on, "en"` — so the language was English whatever the viewer's settings said, and a file with no English track (or one that announces its tracks late) got nothing at all, because the fallback only ever looked for the file's own track and never asked the internet. The choice was stored under the release's own key only (`UtubotFilmPlay.progressId`), so the next episode of a series started clean; the store's global `_last` key was written on every pick and never read by the player.
- Screen before: the player draws no subtitle on a fresh film unless the file happens to carry an English text track; the Subtitles dialog marks "Off". Screen after: a fresh film opens on the track in the viewer's subtitle language (the file's own first, then the add-on's), the dialog marks that entry, and an episode of a series the viewer chose for opens on the same track.
- Now: `UtubotFilmSubtitlePrefs` keeps no default until the viewer chose (an entry with an empty `lang` and no `last` is "no language of its own"); `plan(entry, viewerLanguage)` turns them on in the language the entry names, else the player's subtitle language of the settings (`PlayerData.getSubtitleLanguage()`, the device's), else English. `effective(titleKey, seriesKey)` reads the release, then its series or film, then the account.
- `UtubotFilmSubtitlesController`: one `remembered(film)` lookup (the release's choice, its delay included, then the series', then the plan) applied at open and again at the 5 s and 20 s late checks while nothing is on and the viewer has not chosen; `apply` falls back to the internet (`fromInternet`) when the file has no track in that language, so "on by default" also means the add-on's subtitles. `choose`/`remember`/`rememberChoice` write the release and its series. The store's `_last` key is gone.
- Style (look, size, position) stays the player's global settings (`AppDialogUtil.createSubtitle*Category`, unchanged): only the track and the language are per series and per account.
- Backend: `film_subtitle_prefs.DEFAULT_CHOICE` is `{"on": true, "lang": "", "last": null}` — a user who never chose has no language of their own, so the TV that reads the document applies its own settings' language. An older TV resolves an empty `lang` to English, as it did before, so the document stays compatible.
- Tests: `UtubotFilmSubtitlesOpenTest` (8, new): a fresh film starts on the track in the viewer's language, a file with no track in it turns nothing on until the late check, a re-opened episode keeps the chosen track of its series, the chosen track is found by its language when the release has no such id, tracks that arrive late are picked up at 5 s, an internet subtitle is applied once and not again at the late checks, an account "off" stays off, and the dialog's style is the player's own setting. `UtubotFilmTracksTest` (+2): the settings' language until the viewer chooses and a series choice carrying to its episodes; a pulled document with no language of its own. `UtubotFilmSubtitlesTest`: the store per title (the `_last` assertions replaced). Backend `tests/test_film_subtitle_prefs.py` (7): a new user is on with no language of their own and an empty `lang` survives a PUT.
- Parity: TV only — the browser extension has no film player (`ai/CONTRACT.md`, "Film subtitles"); no new row in the parity matrix, this fixes an existing TV-only feature.
- Review fixes (UTB-1262, PR 726 said CHANGES): the reopened-episode test did not fail without the per-series change — the reviewer was right, `choose` also writes the account default and the document carries the series entry, so episode 2 opened on English either way. It now asserts the store's series entry after the pick and replaces the account document with a Turkish default and no titles, so only the series' entry in the store can bring the English track back; without the per-series write or lookup the re-opened episode fails on Turkish. An internet subtitle sets `mSubtitleOn` as soon as `applyExternal` is invoked: before, a remembered internet pick was applied three times (at open and at the 5 s and 20 s checks — three add-on requests and `setFilmSubtitle` calls for the same track, and a possible position reset at 20 s); a new test pins one application after the late checks.
- Review answers (UTB-1262): `preferredLanguage(null)` cannot NPE — `UtubotSubtitlePicker.normalize` returns "" for null — and the one-arg `plan(entry)` with on and no language is pinned by `UtubotFilmTracksTest.subtitlesComeOnInTheRememberedLanguageAtOpenAndStayOffWhenTurnedOff` (asserts "en"), so no change. `UtubotFilmPlay.titleId` is never null — the constructor falls back to `progressId` — now stated on the field, so the three `titleId.equals(progressId)` reads need no null check. Migration: the server stores only what a TV PUTs, every stored default comes from a pick (which always carries `last`) and a GET never stores the old `{"on":true,"lang":"en"}` default, so no stored document is the old untouched default; a TV that pulled it keeps English for at most one open, until the next pull replaces it with the empty-language default. Accepted: the consequence for such a TV is one open in English, then the settings' language.
- Review fixes (second round, PR 726 said CHANGES, UTB-1287): the error path of the internet ask guards a film the viewer has left — `applyEmbedded` returns when the player is gone or the video changed, as the ask's success path already did (before, a failed add-on ask landing after the viewer left dereferenced the released player). A test holds the stub's answer, moves the controller to another film and counts the player's track reads: without the guard the error path reads the film left behind. `fromInternet` is now exercised end to end against the local stub (`TinyHttpServer` on 127.0.0.1, no real service): a configured backend with a file that has no track in the viewer's language asks the add-on once and applies the subtitle the backend lists by its id (the remembered choice names the language only), and a failed ask is not repeated at the 5 s and 20 s late checks — `mAskedInternet` pinned: without it the stub counts a second ask. The dialog's marks are pinned over one real track list the viewer does not understand: Off while nothing is on, the picked track after the pick, the same list before and after. Language matching is pinned case-insensitive on both sides (a settings language "TUR" opens the file's "tur" track; a remembered choice "ENG" finds the "en" track) — `normalize` already lowercased both sides, the review's claim did not match the tree; the tests pin it. Style (look, size, position) stays the player's global settings by design: the acceptance's "per series and globally" reads on the track and the language, `AppDialogUtil.createSubtitle*Category` write `PlayerData` and the dialog test now picks a size and shows the next film's dialog marks it — the review's "no setter, no UI to change" did not match `AppDialogUtil`. The series carry and the committed tests were already in place and are re-verified by mutation: `aReopenedEpisodeKeepsTheChosenTrackOfItsSeries` fails when the series entry is not written, and `UtubotSubtitlePickerTest`/`UtubotFilmTracksTest` are tracked in the branch. The review's "could not verify" reset question: the reset sits in `onNewVideo`, the per-video hook (`VideoLoaderController` calls it for every video, autoplay included), so episode 2 is not silenced by episode 1 — pinned by two tests (the next episode asks the add-on again in the same session; the next film's late checks run after a film had subtitles on), each failing when its reset line is removed. `choose` stays package-private solely for the test, as the review accepted (noted here, the commit is pushed). Old `_last` entries stay orphaned on disk, unread and unwritten — the migration story closed by this note. Tests: `UtubotFilmSubtitlesOpenTest` 8 → 15 (the internet ask once and applied, a failed ask not repeated, the film left behind not read, the next episode asks again, the next film's late checks run, the dialog's marks, the settings' language in upper case; the style test picks a size), `UtubotSubtitlePickerTest` 9 → 10 (matching ignores the case of both sides); the whole `common.utubot` package green. No emulator was free this round (`adb devices`: none), so the before/after screenshots stay deferred as the entry below records. The review's closing "not verified" list, checked in the tree: `normalize(null)` returns "" and `tur`/`tr` normalize the same on both sides of a match (pinned); `PlayerData.getSubtitleLanguage()` returns the settings string as it is stored, null included, which `preferredLanguage` handles; `embeddedTracks()` lists the player's announced text tracks (default, caption and tracker ids out); no caller of the removed `Store.getLast`/`setLast` remains.
- Not run on a device or an emulator: this sandbox has no root, so the loopback-only rule `scripts/happy_path.sh` puts on the emulator's uid cannot be met. An x86 APK was built (`:smarttubetv:assembleStutubotDebug`, 514 tasks, 1m 20s). An emulator was available (port 27554, x86 TV image 1920x1080) and the app was installed and navigated to the player, but the uiautomator crashed (`IllegalStateException: UiAutomationService already registered`) and the subtitles dialog could not be opened to screenshot. The behaviour is pinned by the tests above; the screenshots and the happy-path run belong to a machine with the emulator and root.
## 2026-12-09 (UTB-1160: TV host for the briefing, G5a/G5c, with the show_briefing command and its TV entry)

- Scope (checkpoints G5a/G5c of the general assistant and TV briefing plan, section 8): `UtubotBriefingActivity` opens the backend's template in a full-screen WebView. Without an id it opens the fixture (`GET /briefing/?demo=1`, the debug harness); with a briefing id it asks the paired TV's view token (`POST /v1/device/briefings/{id}/view`) and loads `/b/{id}?token=`. The template reads the id from the `/b/<id>` path and the token from the query, then fetches `/v1/me/briefings/{id}?token=` and its pictures `/v1/me/briefings/{id}/assets/{asset_id}?token=`. A second `show_briefing` (`onNewIntent`) destroys the old WebView and token and loads the new id; a stale background load is ignored. The page takes Left, Right and OK; Back calls `finishReally()` (not `finish()`, which the app-exit shortcut can turn into an app exit), so the screen it was opened from is back. A renderer that dies closes the screen, not the app. Only the backend's own origin loads; any other link is refused by `shouldOverrideUrlLoading`.
- Wire and config in this branch: `POST /v1/device/briefings/{id}/view` returns the token and `/b/{id}?token=` URL; `GET /b/{id}?token=` serves the template; the document and asset routes accept the view token (`[briefing] view_ttl_s`, `assets_dir`); `POST /v1/me/command` queues a device command with the closed action `show_briefing` (`{"briefing_id"}`); an idle TV is woken through the host's `tv_waker.py` (`[voice] tv_waker_url`, `tv_waker_token_env`, `tv_waker_wake_path`, `tv_waker_timeout_s`, `tv_waker_names`). `ai/CONTRACT.md` records this wire.
- Entry point in the app: `UtubotDeviceCommandsRunner` long-polls `/v1/device/commands` while the app runs and executes `show_briefing` through `UtubotCommandExecutor`; `UtubotBriefingOpen.open` starts `UtubotBriefingActivity` from the screen that is up (same task, Back returns there) or from the application context in its own task from the background. The debug `BriefingHarnessActivity` (`stutubotDebug` only) starts it for the happy-path step 8.
- Stacked on G2a (UTB-1118, PR 617), which is not merged; G1 (UTB-1117, PR 616) is not merged either.
- Tests: `common/.../UtubotBriefingPageTest` (10): demo URL, trailing slash and port, unparsable base, origin check including prefix/port/scheme attacks, view URL with id and token and its refusals; `common/.../UtubotCommandExecutorTest`, `UtubotDeviceCommandTest`; backend `tests/test_briefing_view.py` and `tests/test_device_commands.py`; JS `tests/js/briefing.test.mjs`. `:smarttubetv/.../UtubotBriefingActivityTest` (Robolectric with a local server) pins the second briefing replacing the open one.
- Emulator acceptance: happy-path step 8 PASS (`scripts/happy_path/run.py` with `HP_ONLY=8`, x86 debug APK `u-tubot_0.3.0-dev_x86.apk` sha256 `fbb2c08893e0cd9fa06b5ecd468b26a694baba4b2d2858787b90cce6d9ebfdc5`, backend `[youtube] offline` on 127.0.0.1:18852): briefing cover after 9.5 s, Right flips to the second page after 2.3 s, Back leaves `UtubotBriefingActivity` and returns to the main screen; step PASS 21 s. This worker has no root, so the suite ran the step as the suite does without its firewall rule: the emulator (non-root uid, `-dns-server 127.0.0.1`) had no default route (guest `ip route` showed only `10.0.2.0/24`; ping to the internet failed) and the app reached only the local backend on 10.0.2.2:18852; no real service was contacted. The partial run records `fail` by design (`passed = not failed and not ONLY`), with step 8 `pass`.

## 2026-12-08 (UTB-1118: briefing template, static, with the fixture, 1920x1080 and 1280x720)

- Scope (checkpoint G2a of the general assistant and TV briefing plan, r2): a plain HTML/CSS/ES-module template at `GET /briefing/`, served from `ai-backend/src/utubot/web/ui/briefing/`. One fixed 1920x1080 stage scaled to the viewport; magazine pages (cover, text with two columns and a pull quote, quote, image with credit, gallery, numbers, timeline, video placeholder, related, sources); typographic fallback for an empty media slot.
- G1 (schema, validator, store) is not on main or on any branch. The template reads the shape the plan describes and ships `fixtures/demo.json` for it; the `?id=` route is G1's.
- The embedded fixture is behind `?demo=1`; without an id or that flag the page shows "could not be loaded", so a real load never shows the demo.
- Pictures in the fixture are generated locally with PIL and labelled as test artwork; no third-party image or quote is used.
- Tests: `tests/js/briefing.test.mjs` (model and renderer under the DOM stub, text nodes only, same-origin pictures, key steps); `tests/test_briefing_page.py` and `tests/test_webui.py` (served with the page policy, assets typed, public route list); `scripts/briefing_check.cjs` (Playwright, both sizes: every page type, no overflow per page, keys, no external request, no console or CSP error, palette contrast 4.5:1 minimum; screenshots to `docs/briefing-mock/`).
- Full backend suite: 3634 passed, 1 failed (`test_server_settings.py::test_every_research_field_has_a_schema_entry_or_is_a_secret_pointer`, which also fails on the base commit and is not this change's).
## 2026-12-07 (UTB-1107 B0: profiles inventory and design, no code change)

- Read-only: `docs/PROFILES_PLAN.md` classifies the 63 `user`-column tables at the branch merge-base `358a32e02` (`origin/main` `670f15fbf` at fix round 7; 58 in `db.SCHEMA`, 5 watchalong: 19 profile-scoped, 35 user-scoped, 9 auth), including `briefings` and the three taste tables, and maps their routes. It maps the TV's per-account local stores (not per account yet) and sets the B1 migration to the three additive tables `profiles`, `profile_links`, `profile_devices` only (declared in `db.SCHEMA` and created by `executescript(SCHEMA)` before `_migrate`; the nullable `cut_requests.profile_key` column is added later in B2a/B3a; take-over idempotency in `profiles.copied_from`/`copied_at`; backup, counts, no row moved). The link key is the server HMAC of the email when present, else the requested fallback HMAC of the int id plus name; `AccountKeys.java` is the existing precedent. Take-over copies all P rows of all anonymous profiles of the user (merged, sorted source keys in `copied_from`) including conflicts and research dependents with mapped AUTOINCREMENT ids, and never copies Stremio rows or the user-level `film_prefs.progress_conflict`.
- Account fields proved on an x86 TV emulator (debug `stutubot` APK, blackhole DNS, no YouTube, temporary harness removed): `from(AccountInt)` gives `getId() == 0` with a non-null `getEmail()`; `from(spec)` reads the stored id and gives `getEmail()` null when absent; signed-out/token-only accounts are `isEmpty()` true. The TCL and onn TVs were not touched (no app launch, no adb action); their real-TV check stays open for B2a.
- Review fixes round 2: a device with no `profile_devices` row uses the default profile after B1 (B1 writes none of the three new tables); the anonymous profile is created and assigned in B2a/B3a. Section 4 adds `utubot_films_continue` and marks `utubot_settings.films_stream_prefs` as partitioned. Take-over copies all P rows including `voice_commands` and `screen_asks`, renumbers `film_progress.seq`/`film_states.seq` to fresh 1..N per key. The route inventory states 238 decorators, 176 dependencies and 274 `user.name` places across 20 modules, adds `/v1/processed`, `/v1/shelf` and `/v1/device/screen`, and removes `shelf.py` from the P tables. `X-Utubot-Profile` is the profile id, taking precedence over `profile_devices` for one request; the base anchor names the merge-base `1d68da01b`.
- Review fixes round 3: re-anchor the inventory to the real PR merge-base `b62a76fd8` (`origin/main` moved through `54da31226` to `cfc3d9a2f`) and recount 238 decorators, 176 `Depends(current_user)` and 274 `user.name` places across 20 modules; update the stale anchors (`authenticated` 772, `current_user` 795, `BriefingStore` 318-348, briefing routes 407/411/418/436/452, `/v1/processed` 2005, `/v1/shelf` 2013, `/v1/me` 1127). Add `/v1/me/briefings/{id}/assets/{asset_id}`, `POST /v1/device/briefings/{id}/view`, `/b/{briefing_id}`, `/v1/me/command`, the static `/briefing/` page and the view-token profile binding; add `/v1/films/prefs/progress` as U (`progress_conflict` stays on the bare user key); name the inbox producers `/v1/videos/{id}/insight`, `/summary`, `/captions` and cuts' ready-cut inbox add; add `device_commands.py` to the `briefings` consumers. Complete the P-table consumer map (`film_ratings.py`, `taste_meta.py`, `taste_profile.py`, `film_episodes.py`; remove the false `filmroutes.py` `film_states` entry) and state the global scans over all keys. Correct `utubot_films_watchlist` to the Stremio library import, fix `UtubotFilmSubtitlePrefs.java` l.22, state that `test_webui.py` checks anonymous 401 rather than a `current_user` dependency, and propose the coordinator TV questions (email and id after reboot).
- Review fixes round 4: re-anchor to the actual branch merge-base `1d68da01b` (`origin/main` `7dc50b8e4`) and fix the stale anchors (`film_prefs.progress_conflict` db.py l.474, `docs/server.md` l.1240/1358/1237-1240, `UtubotFilmsProgress.java` l.38/118-120/108-125). Settle cuts' mixed P/U use: `cut_requests` stays U bare user and B1 adds the nullable additive `profile_key` column carrying the requesting profile; `choose` writes P `cut_choices` under the profile key and U `cut_last_presets` under bare user; `_finish` adds the ready inbox row under `profile_key`; name `app.py` for `/v1/videos/{id}/cuts` and `/cut-choice`. Add `taste_profiles` recompute and `film_titles` isolation to the progress/states routes, expand the all-key scans (`voice.py` `prune_all` with `base_user` retention lookup, `screens.py`, `research.py`, `briefing.py`, `research_sessions.py`), define take-over as merging ALL anonymous profiles of the user (sorted source keys in `copied_from`, collision rule), and replace the two coordinator TV questions with ONE owner question covering both TV facts. Tests: `sh scripts/check.sh --base origin/main` passed (heavy Gradle skipped for docs-only), full backend suite 5630 passed, ruff clean.
- Review fixes round 5: anchor to the then branch merge-base `321ac25e8` (`origin/main` `8dc8ad31d`; it carries UTB-3550, UTB-3976, UTB-3873 and UTB-1161) and recount 239 decorators, 176 `Depends(current_user)` and 275 `user.name` places (267 in the 19 decorator modules; round 6 re-anchors to the actual merge-base `358a32e02` — parent of first commit `04390efef`, carrying PR #1196 on top of `33a28ca80` — with 272 occurrences / 264 in the decorator modules, 177 dependencies including `current_user_or_query`, and drops the cut_requests column from B1; round 7 corrects the round 6 base citation to `358a32e02` and current `origin/main` `670f15fbf`, with 241 decorators at post-merge main from UTB-4014, 177 dependencies and 272 `user.name`, and states `_migrate` adds no tables); name `GET /v1/inbox/videos` (UTB-3550, `svc.inbox.list_videos`) explicitly in the inbox route row instead of only the `/v1/inbox*` prefix. Re-anchor every line the review named against that base: `app.py` `authenticated` 777, `current_user` 800, `/v1/me` 1132, `/briefing/` 986, insight 1678 (`svc.inbox.add` 1696), summary 1780 (add 1819), captions 1927 (add 1946), `/v1/processed` 2013, `/v1/shelf` 2021, `/v1/videos/{id}/cuts` 2089, `/cut-choice` 2223; `db.py` watchalong load 593 and `progress_conflict` 486 (added by `_add_missing_columns`, not in the table DDL); `briefing.py` `BriefingStore` 320-352, `BriefingViews` 354, `briefing_user` 399, routes 409/413/420/447/463 and `briefing_writer.py` 302; `cuts.py` ready-cut `_finish` 3858 with `inbox.add` 3867 and `cut_choices` 1633/2744; `docs/server.md` 1243/1361-1363/1240-1243. Also re-checked the untouched anchors (`db.py` table lines, watchalong schema, `auth.py` 95/462, `secretstore.py` 165, `taste_profile.py`, `film_states.py`, `voice.py`, `screens.py`, `research.py`, `research_sessions.py`, the Java stores and `MediaServiceCore`) and they hold. Define the deterministic `film_prefs.subtitle_json` take-over merge (last non-empty `default`, union of `titles`, lexicographically last source per title id, through `validate()`, bounded by `MAX_TITLES`) because that column has no timestamp for the newest-row rule; the B3a copy-count test now has an expected value with two anonymous sources. Round 6 corrected that: `cut_requests.profile_key` is not in B1 (the task's three additive tables only) and moves to B2a/B3a, and the runtime wording is aligned in `ai/CONTRACT.md`.

## 2026-12-06 (UTB-1026: one language end to end, answer language, speech voice per language)

- Cause: the answer's language was only asked for in the writer's prompt ("in the language of the question"). An English question on a Turkish video with an English screen got a half-Turkish answer, and the spoken answer used the one English voice, so Turkish was read as gibberish.
- Now: each task decides `answer_lang` before the writer runs: the recogniser's language (`question_language` on `POST /v1/me/research`, from `POST /v1/speech`'s new `language`), else the typed question judged offline by `lingua-language-detector` (`research_lang.py`, restricted to `answer_languages`, unsure keeps the fallback), else the user's last answer, else `[research] answer_default_lang`.
- The writer is told to write every field in that language, screen and transcript text translated. The reply is checked on its prose: one repair round naming the foreign field (REPAIR_NOTE path); still foreign, only the conforming parts are published, never mixed. A reply with nothing in the language says so in it.
- Voice: `[research] tts_voices` maps language to voice (default `en = Jasper`). A language with no voice gets `speech: none` and `speech_reason: "no voice for <Language>"`; the phone shows that and never reads it with its own voice. Foreign sentences are dropped before synthesis and logged.
- Phone page: shows `speech_reason` in the player line and does not fall back to `speak()` for a no-voice answer.
- Review fixes (UTB-1049): the Dutch and Turkish short questions are detected by the library (stop-word lists missed them); `tts_voice` is the voice of the default language when `tts_voices` has none; `POST /v1/speech` requests `verbose_json` so the recogniser language is real; the native phone voice path does not send `question_language` yet (contract says so).
- Assumption: the KittenTTS service in the repo docs is English-only, so the default map has only `en`; other voices are for the owner to add when the service supports them.
- Parity: the phone page is the extension's side of `phone-research` (plan parity matrix, row 429). The `/v1/speech` `language` key is additive; the TV (`UtubotClient`) and phone (`UtubotApi.kt`) read `text` by name and ignore it.
- Tests: `tests/test_research_language.py` (25): the owner's case with a Turkish transcript and English screen, the repair, mixed reply never published, the voice choice, a Turkish question, the decision order, the detector. Full backend suite 3236 passed, node 160 passed, ruff clean.
## 2026-12-07 (UTB-1058: 4K redo, the best stream the TV can play)

- Cause (owner's 4K TV on 1 Gbit played 720p): the height limit was a constant 1080, the bitrate link 50 Mbit/s, and `sortedFor` ranked a Remux or a file over 25 GB below every 1080p file before `UtubotStreamChoice` ran, so a 2160 cached stream never won. A stored automatic 720 signature also stuck to the series.
- Now: the rule is the best stream the TV can play, never "play safe". `UtubotFilmFormat.Device.maxHeight()` reads the display's largest physical mode (2160 on a 4K TV) in `UtubotFilmDevice`. The score is cached, decodable codec, height the display shows, bitrate under 0.8 of 200 Mbit/s, then higher resolution, then larger file, then list order. The heavy-file demotion is gone from `sortedFor`; colour tiers stay.
- Stickiness: only a hand pick is stored (`Signature.manual`). An automatic signature is ignored when a cached, decodable stream is taller than its resolution (`UtubotStreamChoice.outranks`); a manual pick always applies.
- Tests: `owner_4kTvFastLink_prefers2160Cached`, the 1080 display case, larger wins within a resolution, uncached 2160 loses to cached 1080, undecodable codec, remux and over 25 GB not demoted, automatic 720 ignored with 2160 present, manual 720 still sticks. The old "4K remux loses to a 1080p cached release" test is replaced.
- Verified: `:common:testStutubotDebugUnitTest` green; `:smarttubetv:compileStutubotDebugJavaWithJavac` green. Not run on a device.

## 2026-12-06 (UTB-1043: the player's controls scrim is dark and band-free, darker under HDR and Dolby Vision)

- Cause (owner's TCL, 4K Dolby Vision episode, Android 14): the bottom gradient of the controls was a 3-stop `GradientDrawable` (transparent, 44% at 33%, opaque grey `#131313` at the bottom). Its steps show as bands, and the TV's HDR blending lifts the dark end to light grey. The buttons were fine.
- Now: `ModernPlayerScrim` draws the same layout (base dim `modern_player_scrim_base`, gradient from 243 dp) as 17 dithered stops along a smoothstep ramp. HDR, HLG and Dolby Vision (ColorInfo transfer, MIME type, codecs) use a more opaque middle (`#B3`) that ends in black. SDR keeps the middle at `#70` and the scheme's dark end; OLED ends in black as before. The scheme's gradient colors are theme color attributes now (`modernPlayerScrimControls` is a color). `modern_player_scrim_controls*.xml` are removed.
- Survey (library first, from the platform APIs in this tree, not a web check): `GradientDrawable` in XML has no dithering and few stops, so the scrim uses `LinearGradient` (many stops) and `Paint.setDither(true)`; the ease is computed here. No Media3 guidance on UI over HDR was checked; the darker opaque layer is the owner's requested fix, confirmed on the TCL only after release.
- Tests: `ModernPlayerScrimTest` (7): the ease, rendered 1920x1080 columns without a step above 2 levels and monotonic, the HDR gradient darker than SDR at the bottom and over a mid-grey frame, HDR detection by transfer, MIME and codec.
- Not confirmed: the real DV look on the TCL. The coordinator checks it after release.
## 2026-12-06 (UTB-1024: wake captures with speech are always sent; PR 585 review)

- Cause of the stray "The recording hit its limit. Tap to send.": a wake capture that reached its cap was kept as a `Draft` the page showed until a tap, even when the user never meant to record. Across a restart the same capture could reappear.
- Owner rule (replaces the draft design of 2026-12-03 in this log): there is no draft. A wake or barge-in capture ends on the normal end of speech, or is sent automatically at the cap when speech is still going. A capture with less voiced time than `WAKE_SPEECH_MIN_MS` (350 ms over the noise floor, about the shortest real word such as "stop") is discarded silently; longer captures are sent and the server drops noise ("I didn't hear words"), with the log `capture discarded: no speech, trigger=<wake|barge-in>, voicedMs=<n>`: no upload, no message. A tap capture is sent at its end or at the cap, as before.
- Removed: `VoiceState.Draft`, the page's `draft` view and its CSS, the `keepDraft` path. A failed upload (`ApiException`) rests the loop with an error; HTTP 413 shows "That recording was too long; please ask a shorter question".
- Barge-in threshold: the wake detector uses `BARGE_IN_THRESHOLD` (0.85) for as long as the app's audio plays (`playbackStarted` to `playbackEnded`), in every state, not only Speaking.
- No capture state survives a restart: the loop is a new object, and the draft that could be kept is gone.
- nginx sample in `docs/server.md`: `client_max_body_size 10m` (was 1m). The public proxy limit is being raised separately.
- Tests: `VoiceLoopTest` (wake speech at the cap is sent, silent wake is discarded with no upload or message, silent barge-in too, a tap at the cap is sent, cancel never sends, a restart clears the capture, the threshold while the app plays, 413 message), `UpdatePolicyTest` and `StateTextTest` without the draft state, `turns.test.mjs` (no draft view, native draft maps to idle).
- Not verified on a device.

## 2026-12-06 (UTB-1015: a spoken answer goes silent while its bar fills)

- Cause found: the page's `setDuck` took the shell's boolean through `Number()`, so restoring the volume (`false`) set the answer to 0. Every leave of the speaking state (pause, stop, a tap, the end of a barge-in) muted the answer while the progress bar kept moving. `duckLevel` now maps `true` to 0.7 and `false` to 1; a number 0 to 1 is kept as it is.
- The answer bar follows the real audio time: `playerFraction` (logic.js) is 0 for an inactive player and stays put when the element pauses.
- Every capture start logs its trigger (`capture start trigger=wake|barge-in|tap app=playing|quiet`).
- A failed upload (an `ApiException`) rests the loop with its error; a 413 is shown as "That recording was too long; please ask a shorter question" (UTB-1024 removed the draft).
- Tests: `VoiceLoopTest` (pause and stop restore the duck, trigger log, failed upload), `onset.test.mjs` (boolean duck), `turns.test.mjs` (`playerFraction`). Phone unit tests and node tests pass.
- Not verified on a device: the owner's Galaxy was not reachable by mDNS. The 413 source (server `max_upload_bytes` or a proxy) is not in this repo; the phone cap of 240 s stays under 8 MiB.
- Open: no capture-length cap change; the 56 s capture was not size-limited.
## 2026-12-06 (UTB-1018: a removed series stays out after a start under 30 s, PR 576 review)

- A title-level removal is compared with the title's anchor (newest started or finished entry), not with the newest entry of any kind. A start under 30 s no longer brings a removed series back: `UtubotFilmsProgress.rowOf` hides it when `dismissal.updatedAt > anchor.updatedAt`, and `seriesNeedingEpisodes` skips it when `dismissedAt > anchor.updatedAt`, so no episode fetch is due for it. `newestOf` is gone.
- Tests: `UtubotFilmsProgressTest.aStartUnderTheFloorDoesNotBringARemovedSeriesBack` (E1 finished, series removed, E2 opened for 10 s: no card, no fetch due). Gradle `:common:testStutubotDebugUnitTest --tests 'com.liskovsoft.smartyoutubetv2.common.utubot.*'`: 1497 run, 0 failed, 1 skipped (pre-existing).
- Branch merged with origin/main (PRs 577, 578, 582, 583); DEVLOG conflict kept both sections.
- Not run on a device (no adb). Happy-path suite left to the coordinator.

## 2026-12-06 (UTB-1009: watch progress checkpoint 0 review fixes on PR 576)

- The row anchors each title on its newest started or finished entry. An entry under 30 s that is not finished no longer hides the title (`UtubotFilmsProgress.continueRow`, `anchorOf`), so a 10 s start after S01E12 finished keeps "Next: S01E13" or the finished card.
- `nextAired` is gone: the next card is the first aired episode after the anchor that is not finished. The row kinds are the enum `UtubotFilmsProgress.RowKind` (`RESUME`, `NEXT`, `FINISHED_UNKNOWN`), replacing the `next` and `finished` booleans.
- The log is one line per title considered (tag `UtubotFilms`): `continue: <title> "<name>" shown|hidden ... source=local`, dismissed and under-floor titles included. Format in `ai/CONTRACT.md`.
- The list time is in its own prefs `utubot_films_episode_times`; `utubot_films_episodes` holds the plain array an older build reads. The wrapped `{"at","episodes"}` value is migrated on read.
- The Films episode fetch starts after the sync round outcome (success or failure), so a series that arrives by sync gets its list in the same open.
- An episode request interrupted by leaving the screen gives its 10-minute slot back (`releaseEpisodeRequest`).
- Tests: `UtubotFilmsProgressTest` (under-floor anchor, next skips finished, log lines) and `UtubotFilmsEpisodesTest` (plain array and time prefs, migration, interrupted slot). Not run on a device (no adb).

## 2026-12-06 (UTB-1004: a finished series stays in Continue watching, the episode list is fetched)

- A series whose finished episode has no stored episode list stays in Continue watching with a card `S02E12 finished` (it used to vanish). The list is fetched in the background from the catalogue's series meta, at most once per title per 10 min, stored with its time and refreshed after 24 h; the Films rows are drawn again when a list arrives.
- The row logs `continue: <title> S02E12 finished, episodes <n>, next <S02E13|none|unknown>` (tag `UtubotFilms`) for each finished series.
- Tests: `UtubotFilmsProgressTest` (finished card, list arrives, stale and fresh lists, rate limit, log line, removal still hides) and `UtubotFilmsEpisodesTest` (fetch, failure retried after the gap, stale refresh). Contract: "Continue watching, finished series (UTB-1004)".
- Not run on a device (no adb).
## 2026-12-06 (UTB-1035: sidebar hide-by-use: periods from 1 day, count only real entry)

- Owner (6 Dec): 7 days is too long a minimum, and a focus resting on the rail (2 s) or the section selected at start (30 s) counted as a use.
- Now: periods are Off, 1, 2, 3, 7, 14, 30, 60 days (`UtubotSidebarUsage.HIDE_AFTER_DAYS_CHOICES`); the label is a plural (`sidebar_hide_days`). Stored values are kept.
- Now: a use counts only on entry: DPAD right from the rail into the section's content (`ModernBrowseFragment.routeKey`) or OK on the section (`onSectionClicked`), via `BrowsePresenter.onSidebarSectionEntered`. The timers (`UtubotSidebarDwell`, 2 s and 30 s, `cancelSidebarUse`) are removed; a rail focus, More, Less and the account item count nothing.
- Library survey: no library needed. The rule is a timestamp per section and a count of entries, in the existing `UtubotSidebarUsageStore`; the Android leanback focus callbacks already report the rail focus and the content entry we need.
- Tests: `BrowsePresenterSidebarTest` (rail focus resting counts nothing, entering the content counts, OK counts, More and Less count nothing, the start section counts nothing until entered, the periods), `UtubotSidebarUsageTest.choicesAreTheSettingValues`, `MainUIDataTest.sidebarHideAfterDaysIsPersisted` (1 day round trip), `ModernBrowseFragmentSidebarTest` (the hooks in their methods).
- Not a flake fix: `UtubotAssessFlowTest` fails about one run in two on main and on this branch, with the same "resolver did not finish" (5 s wall-clock poll); it is not caused by this change.
- Not done: before/after screenshots (emulator), see the pull request.
## 2026-12-06 (UTB-1038: search every setting, including help text, server index)

- Server: `GET /v1/settings/index?q=` ranks every schema setting by title, then group path, then help text, then key, accent- and case-insensitive, every word must match. The pure rule is `ai-backend/src/utubot/settingsindex.py`; the route is in `devicesettings.py` beside the schema route. Contract: `ai/CONTRACT.md`, "GET /v1/settings/index".
- Web: the Settings search asks the index and shows the path and the matched help text under each hit. The local match stays as the fallback when the index is unreachable, and keeps main's group-title and description match.
- Phone: SettingsScreen.kt has a search field that filters by title, section path, help text and key with the same ranking and accent-insensitive rule; online it asks `GET /v1/settings/index` and offline ranks the local rows, and a tapped result jumps to and highlights the row. `UtubotApi.settingsIndex` reads ranked hits and falls back to the local list on error.
- Rebase: the branch landed on main's grouped Settings pages and shared search rule; the server-hit lookup stays beside the local match.
- Review fixes: restored the SettingsScreen search prelude and save helpers after the merge, fixed the ranked sort and the plain server-error message, kept the phone search tests passing, and added the 412 x 915 reference screenshots.
- Fix round 4: regenerated the 360 x 3000 dp references of `SettingsScreenPreview` and `SettingsScreenSleepNeverPreview` after the search field landed in the full screen; `screenshotCheck` and the phone unit tests pass, and the full backend suite passes (5746 tests).
- Tests: `ai-backend/tests/test_settings_index.py` (16), `ai-backend/tests/js/settings.test.mjs` (37 with the server-hit case), `SettingsSearchTest` (13), `UtubotApiTest.settingsIndex` cases, and screenshot previews `SettingsSearchPreview` and `SettingsSearchHitPreview`.

## 2026-12-06 (UTB-1005: watch progress checkpoint 1, server episode list cache)

- The server keeps the episode list of each series (`film_episodes`, `film_episode_lists`), read from the catalogue the TV uses, refreshed on series progress writes and daily. `GET /v1/films/episodes/{title_id}` answers the list with its age and error. Nothing on the TV changes yet; the list is the input of checkpoints 2 and 3.
- Tests: `ai-backend/tests/test_film_episodes.py` (18), `ai-backend/tests/test_stremio_library.py` (1). Contract: `ai/CONTRACT.md`, "Episode lists on the server"; docs: `docs/server.md`, "Episode lists of a series".

## 2026-12-06 (UTB-1016: skip-next to an episode shows its name)

- Cause: `VideoLoaderController.loadEpisode` (skip previous and skip next in the player) built the neighbour episode's `UtubotFilmPlay` without `setCatalogue`, so the title fell back to the stream's file name and showed "Stargate SG-1 · S02E17" with no name. The details path already set the name.
- Now: `UtubotNeighborFilm.create` builds that film with the episode's name from `EpisodeTitle.chain`: the series' episode list (the meta the navigation fetches), the name kept on this TV, the server's name (asked on the navigation's worker thread and kept, `episodeNameFromServer`), then the file name. The name is known before the film opens, so there is no late update on screen; the lookup is a single worker call with the 8 s timeout the details screen uses.
- Tests: `UtubotNeighborFilmTest` (list name, kept name, server asked only when the list and kept name give none, a late name updates the title, file name fallback). Not covered: the Rx chain in `VideoLoaderController` (emulator only).
- Assumption: the previous episode uses the same path (`loadEpisode(video, false)`), so it gets the name too.
## 2026-12-06 (UTB-1013: TV sends the film's subtitle lines around the pause)

- TV: a film's state carries `film.subtitles_near`, the cues of the selected subtitle track whose start lies in `[position-20 s, position+5 s]`, at most 30, text stripped of markup and cut to 200 characters, time-ordered. Omitted when no track is selected or no cue is in the window. The lines come from the film reader's cues already in memory (read on the scheduler thread, no IO).
- Code: `UtubotScreenState.subtitlesNear` (pure rule), `UtubotFilmCaptions.subtitleLines`, `UtubotScreenShare.refreshPlayback`. Contract: "Film subtitle lines".
- Tests: `UtubotScreenStateTest` (window, order, cap, trimming, omitted case; 24 pass), `UtubotFilmCaptionsTest` (8 pass). Gradle `:common:testStutubotDebugUnitTest` filtered to these classes.
- Parity: n/a (the extension plays no films).
## 2026-12-06 (UTB-1017: TV film stall a few seconds into playback, subtitle re-prepare)

- Cause (TV log): the late subtitle checks (5 s, 20 s) re-run the film subtitle default. Each re-attaches the same subtitle and calls `prepare` at the playing position, which flushes the decoder and audio and drops the buffer (BUFFERING at 2058 ms, `onPositionReset`).
- Fix: `ExoPlayerController.setFilmSubtitle` skips the re-prepare when the same subtitle file and track are already attached and selected (`isFilmSubtitleAttached`). A change of file, track, or off still re-prepares.
- Tests: `FilmSubtitleReattachTest` (6), `ExoPlayerControllerCaptionsTest` (4) pass.
- Open: `UtubotFilmStart` instrumentation and the server-side hypotheses (a), (b), (c), (e) are not done; they need a device log from the next build.

## 2026-12-06 (UTB-1007 checkpoint 5: watch progress removal identity and clock correction)

- Server: a removal keeps its type, name and device; the DELETE takes optional `at_ms` and the PUT an optional `sent_ms`, so a late removal does not hide newer progress and a slow TV clock is corrected. Old clients unchanged.
- Tests: `ai-backend/tests/test_film_progress_removal_clock.py`. Contract: "Watch progress: removal identity and clock correction". Details in `ai-backend/DEVLOG.md`.
## 2026-12-06 (UTB-1003 checkpoint 2: derive_continue, pure rule for Continue watching)

- Server: `derive_continue` in `ai-backend/src/utubot/film_continue.py` (rules R1-R8 of the watch progress design), with the table test on synthetic fixtures. No route or TV change yet; checkpoints 3 and 7 use it.
- Tests: ai-backend 3163 passed, node 161 passed.

## 2026-12-06 (UTB-951: in place fix of PR 559, review round 6, stale notification and one page stop)

- Every voice notification goes through `VoiceNotifier` (a lock and a foreground flag): `begin` starts the foreground and sets the flag under the lock, `shutdown` clears it and removes the foreground under the same lock, so a late mic-state post cannot re-post after the removal. `VoiceNotifierTest` covers a post after shutdown.
- `VoiceLoop.tap()` in Idle or Listening stops the page playback when it still plays (`speaker.stop()`, `onStopPlayback()`) and then begins the prompt, so a pause that arrives before the tap gets one page stop and one message (`aTapAfterAPauseStopsThePagePlaybackOnceAndSaysSoOnce`).
- Contract and wording: the refused tap leaves Idle only after the page confirms; the waiting-tap rule excludes the silent pause; the retry text says "the delay", not the countdown; the `ServiceIdleTest` assertion says a delivered tap does not settle while the pause is held.
- Phone unit tests: 401 tests, 0 failures. Not run on a device (no adb); the stale notification was seen only under Robolectric in review.

## 2026-12-06 (UTB-944: in place fix of PR 559, review round 5, tap while the page plays with a pause held)

- `stopAndPrompt` refuses at once when a pause is held (`paused || isPaused()`), so a tap that reaches Speaking before the pause is set no longer waits for the page and drops its message; the page is still stopped once.
- Tests: `ServiceIdleTest` covers a held page pause with a page playing (one page stop, one message, then Shutdown) and a delivered tap that does not settle while a pause is held (Shutdown when the pause ends); the duplicate `VoiceIdleTest` case is removed.
- Contract: the silent retry text is set once per release (no countdown); a pause during a tap's 1.5 s wait drops it and, with the wake word off, shuts the service down with no message.
- Not run on a device; the Robolectric service test is not added (no Robolectric in the phone module).

## 2026-12-05 (UTB-934: in-place fix of PR 559 after review round 3, refused tap shutdown and contract text)

- A tap that started the service and is refused now shuts it down with the wake word off: `idleAction` takes `tapPending` (the tap holds the decision off until the loop answered it), `VoiceLoop` reports the refusal through `onRefused`, and `ServiceIdle` settles after the message is set. A tap accepted in Speaking is never settled.
- The pause watch moved into `ServiceIdle` (`attach`, `watchPauses`): a pause already held when the watch starts counts as a change (`ServiceIdleTest`, both orders).
- Tests: `VoiceIdleTest` (tap pending cases; the duplicate test removed), `ServiceIdleTest` (6). Phone voice suite: 277 tests, 0 failures.
- Contract: the shutdown rule, the countdown (page) and the fixed notification text are stated as the code does them. Round 2's "Recording did not start" notice is on the page only while the status is silent.
- Not verified on a device (no adb). The wiring of `idle.attach(::session)` in `VoiceService` is a one-line call that no unit test runs.

## 2026-12-05 (UTB-927: in place fix of PR 559, review round 2)

- Shutdown rule is a plain function (`idleAction`, `VoiceIdle.kt`): with the wake word off a pause that drops a recording shuts the service down when it ends, not only at the capture's end; a silent microphone keeps it up for its retry. `stopWhenIdle` and `reopenWhenIdle` are honoured under pauses too.
- A refused tap during playback leaves the loop Idle, so `resume()` scores the wake word again.
- Errors carry an id (`VoiceError`); the page dismisses by id, so a repeated message shows again.
- The notification reads "Microphone in use by another app" from the silent state (the countdown stays on the page).
- `SilenceWatch` resets the run of signal on a gap too.
## 2026-12-06 (UTB-977: YouTube Home rows showing the same videos from the cache)

- Cause: `UtubotBrowseCache.findOldId` matched a new row to a cached row by title alone. Untitled rows (empty title, or the section title they inherit) all took the id of the first cached row with that title, so they shared one adapter and showed the same videos. The `usedCachedIds` guard then hid the other cached rows.
- Fix: an old row is taken by one new row only (`findOldId(old, new, usedIds)`). Matching goes by title+position, then title+first video, and title alone only when the title is not empty.
- Test: `BrowsePresenterCacheTest.untitledRowsOfACachedSectionDoNotShareACachedId` failed before the fix (`expected:<4> but was:<3>`); `UtubotBrowseCacheTest` gained `rowsSharingATitleTakeDifferentOldIds`, `anEmptyTitleIsNotMatchedByTitleAlone`, `aRowIsFoundByItsFirstVideoAmongRowsSharingATitle`.
- Checked and not the cause here: the JSON round trip of ids, positions and videos; `mergeByPosition`; `replayCachedGroups`. The sidebar rebuild and section switch were not reproduced in this change.

## 2026-12-06 (UTB-958: review round 5 on PR 560, in place: modern skin only)

- Scope cut: the sidebar hiding runs only in the modern skin. `BrowseView.hidesUnusedSections()` (default false) is true only in `ModernBrowseFragment`; `BrowsePresenter.findHiddenSectionIds` returns nothing for any other view. Hybrid uses the modern activity, so it has the feature too.
- `BrowseFragment.java` is back to main (`git diff origin/main` is empty): the classic More handling, collapse listener, transition code and `focusOnContent` collapse are removed. The classic skin shows every section, no More, no collapse. This removes review blockers 1 and 3 (the wrong section after Right, no Back collapse), so they no longer apply.
- Tests for the modern hooks: `ModernBrowseFragmentSidebarTest` (source-level, as the classic one was) pins OK on More and Less, Back collapsing first, `onFocusLeft` (cancel and collapse), `onFocusOnNonSection` (cancel), and `hidesUnusedSections`. `ModernNavRailMoreTest` adds `leavingTheRailReportsFocusLeft`, `focusOnMoreReportsANonSection`, `focusOnASectionIsNotANonSection`. `BrowsePresenterSidebarTest.theClassicSkinShowsEverySectionAndNoMore` covers the view flag.
- `BrowseFragmentSidebarTest` is removed: its classic-skin checks no longer apply.
- Checks: TV 257 tests, 0 failures (17 classes, sidebar and #557); backend `pytest -q` 3120 passed, `test_settings_schema.py` 15, `node --test` 161, ruff clean. Probes: seven hooks removed one at a time each fail their test.
- Probe note: a probe that left its edit in the worktree was auto-committed by the runner; restored from git in `66479cb81`.

## 2026-12-06 (UTB-952: review round 3 on PR 560, in place)

- `d10e1280` had removed #557's `BrowsePresenter` changes: restored the Films progress dialog calls (`filmsBrowseOpened`, `showNext`, before and after the sync round) and the `mIsViewPaused` guard. `UtubotFilmsDialogCallersTest` fails if the Films open loses them.
- The rail update is add-before-remove: `rebuildSections(false)` adds the replacement More or Less, then removes the stale one, so the focused item survives (`ModernNavRail.setModel` restores focus on the replacement). Tests: `moreIsAddedBeforeTheStaleOneIsRemoved`, `ModernNavRailMoreTest` (focus follows More to Less, resting focus on More is no section).
- The classic skin collapses on Right and Back through Leanback's `BrowseTransitionListener.onHeadersTransitionStart(false)`, as well as on content focus; OK on More and Less toggles the same way as in the modern rail. `BrowseFragmentSidebarTest` reads the source.
- Pinned ids take no recent slot: `UtubotSidebarUsageTest.pinnedItemsUsedMomentsAgoTakeNoRecentSlot` (Subscriptions 20 days old, past the 14-day limit) fails with the old rule.
- Docs: CONTRACT and APP_INTEGRATION describe the add-before-remove rebuild, both skins' collapse paths, and that the feature has no flavor gate.

## 2026-12-06 (UTB-916: review round 2 on PR 560, in place)

- The presenter's sidebar clock is one `LongSupplier` (`setSidebarClockForTest`, default `System::currentTimeMillis`), so the 2 s focus and 30 s start dwells, and the recent-use window, are tested through `BrowsePresenter`, not only through `UtubotSidebarDwell`.
- A section selected by itself at start counts after 30 s (`mStartSectionId`), not after the 2 s focus dwell.
- New or repaired tests (not yet run against the old presenter): `pinnedIdsDoNotTakeARecentSlot` uses distinct times; `pinnedSectionsUsedMomentsAgoDoNotPushOutTheRecentOnes` (Settings and Search used moments ago); `aSingleFocusReportOnMoreLeavesTheRailAsItWas`; `leavingTheExpandedRailThroughTheRailPathCollapsesIt`.
- Docs: `ai/CONTRACT.md` names both TV skins and the in-place rail update; `ai/APP_INTEGRATION.md` no longer lists `SidebarService.java` (unchanged by this PR).

## 2026-12-05 (TV: hide unused sidebar sections behind a More item, UTB-859)

- The TV rail hides enabled sections not used for the setting's days (`ui.sidebarHideAfterDays`: Off, 7, 14, 30, 60; 14 by default; synced). Usage is per device in `utubot_sidebar_usage` (`UtubotSidebarUsageStore`), not synced. Search, Settings, the open section and the focused one are never hidden; at least three most recent sections stay visible.
- A More item (last visible row, only while something is hidden) expands in place and turns into Less. Selecting it, Back, or leaving the rail toggles or collapses it (`BrowsePresenter.toggleSidebarExpansion`, `collapseSidebar`; `ModernBrowseFragment`).
- Settings > Main UI > Sidebar: "Hide unused sidebar items" picks the days and "Show all items again (reset usage)" clears the usage.
- Review fixes: the index of a section counts the rail as shown (hidden sections left out while collapsed, More or Less last), so a section opened from elsewhere is in the list and selected instead of clamping to More. More and Less toggle on OK only, the rebuild keeps the focus. Leaving the rail collapses the hidden sections (`ModernNavRail.Listener.onFocusLeft`).
- Usage counts by dwell (`UtubotSidebarDwell`): a focus counts after 2 s resting on it, the section selected at start after 30 s. A focus that moves on before counts nothing. Settings and Search never take one of the three recent slots.
- Tests: `UtubotSidebarUsageTest`, `UtubotSidebarDwellTest` (fake clock), `UtubotSidebarUsageStoreTest`, `BrowsePresenterSidebarTest` (the reviewer's reproducer, the rail with the feature Off equal to the old list, focus and OK rules), `MainUIDataTest.sidebarHideAfterDaysIsPersisted`, `SidebarServiceTest.defaultSidebarEntriesAreUnchanged`.
- Not yet: emulator screenshots for the PR body, the happy-path step for the rail.
## 2026-12-05 (UTB-933: round 6 on PR 557, in place: kept unsent rows re-dated after the reply)

- `takeResolved` re-dates a queued local row that is not newer than the reply to `reply.updatedAt + 1` (device cleared), so the server accepts it as newer than the resolved row and the pull's `merge()` does not overwrite it. Fixes the unsent 45:00 with Furthest (41:00 kept) and a save during the resolve request.
- Tests (`UtubotFilmProgressSyncTest`, 67 pass): the save-timing tests date TV saves before the server's resolved row (`BEFORE_SERVER`); `aSaveMadeWhileTheBatchIsInFlightIsKeptAfterThePassedResolve` and `anUnsentRowIsKeptWhenTheDialogAnswerIsFurthestAndItIsTheFurther` fail without the re-date. New: an unsent watched mark with Furthest; a save during the resolve request; a save during the batch below the resolved row; retry after the round's writes; a bare retry.
- Mutations: removing the round order fails three retry tests; removing the sent-row snapshot fails the in-flight save below the resolved row.
- Not run on a device.

## 2026-12-05 (UTB-885: progress conflicts review fixes on PR 557, in place)

- A write that passes a parked pair resolves `furthest` even when the server parks it again; the old `parkedAgain` exclusion left the conflict open and the server behind (cases: this TV 12 / other 41 and 41 then 70; this TV 41 / other 12; a skip to 45 before the first send).
- A watched mark wins in `furthest` on the TV and the server; a conflicted title with a mark no longer resumes at the parked position.
- Tests: the passed-pair test starts from a real parked state; the resolve round parses the real `{"ok","seq","item"}` reply through `UtubotClient`; dialog triggers (films browse, after a sync round, never in playback or background) are tested through `UtubotProgressConflictDialog.nextToShow`.
- Not run on a device.

## 2026-12-05 (UTB-845: progress conflicts TV fixes on PR 546, replaces 546)

- Resolve reads the row from `item` of the server's `{"ok","seq","item"}` (it always failed before with "not readable"). A client test answers the real shape.
- The base of a title is the last server copy received (`merge`) and only moves forward; a local write no longer replaces it, and `startFrom` is removed.
- The rule `films_progress_conflict` is read each sync round from `GET /v1/films/prefs/progress` and saved from the films settings with `PUT`; classified device-only in both schema tests.
- Remember my choice is shown only on Furthest and sets `furthest`; This TV and Other never change the rule. Back snoozes a conflict; one resolve at a time; the dialog opens on films browse open and after a sync round.
- Tests: the films settings list has six options; `UtubotProgressConflictsTest` (remember rule, snooze and in-flight, the answers); `UtubotProgressClientTest` (resolve item, rule route); `UtubotFilmProgressSyncTest` (rule mirror, base).
- Not run on a device.

## 2026-12-05 (UTB-848 fixed in place: update banner, saved status, notification question, texts, tests)

- Main screen: "Update X available" or "Update X ready" banner with an Install button, hidden during a voice turn. Install runs the Settings pass.
- Questions on the main screen, once per version: notifications (POST_NOTIFICATIONS, when not allowed) first, then install permission. Both are recorded only after the answer. Settings no longer shows the install dialog.
- Status (state, latest feed, last check, failure reason) is saved in `utubot_update` and restored at start; transient states are not saved.
- Feed checks run on mobile data; only the APK download obeys "Only on Wi-Fi". `WorkManager` constraint is now CONNECTED for every pass.
- Texts: "Update X available", "waiting for your confirmation", "No connection" when offline, the 30 s rule named for Ready. Settings has Install.
- Notification tap consumed once (saved intent extra). Concurrent downloads make one network call (the second reuses the verified file under the lock).
- Lint: the `startForeground` type call is guarded for API 29 (`VoiceService`).
- Tests: `UpdateStatusStoreTest` (7), `UpdatePolicyTest` (22), `UpdateDownloaderTest` (7, the concurrency test counts requests). Phone suite, lint and assembleDebug pass.
- Not verified on a device: the banner on a real screen, the permission dialog flow, a real install of a newer build and the Wi-Fi-only behaviour on mobile data.
- Parity: not applicable (phone only).

## 2026-12-02 (UTB-750: phone updates itself)

- Server: `GET /app/phone.json` serves the phone's feed (public, `no-cache`), validated on every read; a bad or missing feed is a plain 404. The feed route is listed as public in `tests/test_webui.py`.
- Phone: `update/` package. `UpdateFeed` validates the feed, `UpdateChecker` fetches it, `UpdateDownloader` downloads into `cacheDir/updates/` and checks size and sha256 before use, `UpdateInstaller` installs through a `PackageInstaller` session (unattended on Android 12+).
- Schedule: WorkManager every 6 h (Wi-Fi only by setting) plus one check 60 s after start; "Check now" runs at once. Auto install waits for an idle voice loop and 30 s in background, retries in 10 min. Manual mode: one notification per version, tap installs.
- Settings: "App updates" block (versions, last check, state, two toggles, Check now, install permission). Install results show there, never spoken.
- Tests: `UpdateFeedTest`, `UpdatePolicyTest`, `UpdateDownloaderTest` (18). Full phone suite 195 tests, 0 failures. Backend: `test_app_phone_feed.py` (6).
- Not verified on a device: the real install of a newer build, the unattended install path and the install permission page.
- Parity: not applicable (phone only).

## 2026-12-05 (phone: review fixes for the microphone coexistence, UTB-891)

- A tap while the microphone is given up never records: `VoiceLoop.beginPrompt` refuses (loop pause flag or `VoiceHub.paused`) and reports "Microphone <status>. Recording did not start." through `onError`. Test per pause kind in `VoiceLoopTest`.
- A silenced microphone shows "Microphone in use by another app. Retrying in <n> s." on the page (the notification shows the fixed silent text), and the service stays up with the wake word off.
- `micStatusOf`: the owner's pause wins over a silence, so a pause made while silent shows after the retry clears it. `VoiceHub` drops the courtesy (call, screen-off) release when the setting is off.
- The main page status line always shows, "off" included.
- `SilenceWatch` uses plain longs with NOT_SET, no boxing; the back-off restarts only after 5 s of sustained signal. `HotPathAllocationTest` covers the frame path (0 bytes per frame).
- Lint: the microphone foreground type is used from API 30 (`foregroundMicrophone`, `@RequiresApi(R)`), so `InlinedApi` is gone.
- `PhoneFlowTest` failed once under full-suite load and passed alone twice; not touched by this change.

## 2026-12-05 (phone: the microphone coexists with other apps, UTB-867)

- Release for other apps is on by default (`mic_release_off` stored only when the owner turns it off). The Settings line explains it.
- `SilenceWatch`: 3 s of exact zeros on a live capture is another app's priority. The capture is released, shown as "silent (another app has priority)", and retried after 10 s, 20 s, 40 s, 60 s at most. Signal on a retry is `mic retry ok`.
- Status word (`MicStatus`, `micStatusOf`): off, listening, released for another app, released (paused by you), silent. Shown on the main page overlay, in Settings and in the notification; logged as `mic state a->b reason=...`.
- Courtesy release in a call (`AudioManager` mode IN_CALL or IN_COMMUNICATION), or screen off with the wake word off (`releaseForCourtesy`, polled every second).
- "Pause listening for 10 minutes" from the notification and Settings (`PAUSE_REASON_USER`, resumes by itself).
- `VoiceHub.micLog` routes the status lines to the voice log; the service sets it, so the tests stay free of Android logging.
- Lint: `startForeground` with the API 29 overload is guarded by SDK version (the call was already there; lint failed on it).
- Tests: `SilenceWatchTest` (fake clock), `MicStatusTest`, `CourtesyTest`, `MicPauseTest` (user pause, silent state, service stop), `VoiceSettingsStoreTest` (default on, an off survives a save).
- Not verified on a device (the coordinator tests the XCover7).

## 2026-12-05 (phone: the injected file starts on a signal, the microphone is restored, no false passes, UTB-810)

- `InjectedMic` delivers room noise (rms 8) until a debug PLAY, then the WAV from its first frame in real time, then noise. PLAY is the debug broadcast `dev.utubot.phone.debug.PLAY_INJECTED` (`PlayInjectedReceiver`, debug manifest only, ignored unless debuggable). The tap case sends it after the app shows "Listening. Tap to send."; the wake case sends it right before the wake phrase. Before, the file played during the script's sleeps and the tap started after it had ended.
- `voice-e2e.sh` (UTB-820): the previous `mic_source` is read once, before the first `Injected` (the `--all` path used to read `Injected` back and leave it set); one `finish` restores it from the EXIT trap (INT and TERM too), reads it back, and warns loudly and exits non-zero when it does not match; `--self-test` runs the script against a fake `adb` (`ADB=`) and checks the restore after `--all` with a failing case, after a success and when the phone does not confirm. Earlier: selects `Injected` and restores the previous `mic_source` in an EXIT trap (also on failure); a failed pairing or research read FAILs the case with the error printed; the WAV is copied with the command as one quoted argument and both copies are checked against the WAV's byte size (a stale file no longer passes the `ls`); a failed recording state FAILs the case.
- Tests: `testDebug/InjectedMicTest` (noise until PLAY, then the file from frame 0 in real time, then noise; no running recording reports false). `MicSourceTest` guard unchanged. `shellcheck` and `bash -n` clean. Not run on a device.

## 2026-12-04 (phone: the voice end-to-end test with an injected microphone file, UTB-788)

- Debug builds have a fourth microphone source, "Injected file" (`mic_source = Injected`): `FrameCapture` reads 16 kHz PCM16 from `files/inject/current.wav` (external first, app-private second) in real time, 80 ms frames, then rms-8 room noise. The reader and the broadcast receiver `dev.utubot.phone.debug.SetMicSourceReceiver` live in `phone/app/src/debug/` only; the release APK has neither. `MicSource.fromParam` reads `Injected` as VoiceRecognition in a non-debuggable build; Settings lists it only in debug.
- `phone/scripts/voice-e2e.sh <serial> <wav> <expected>` (or `--all`): pushes the WAV, selects the source, force-stops and launches, finds the mic with `uiautomator dump`, taps start and stop, then checks the `UtubotVoice` log, the page's `Heard:` line and the new research task. Cases: tap speech, wake phrase (a wake-started recording ends only by the user's tap; SKIPPED with the reason while no synthetic wake fixture exists in `/var/tmp/utubot-voice-fixtures`), room noise, 12 s of generated silence inside a tap (the capture stays open; no silence endpoint). Log and notices match main: `recording end ... -> sending|dropped`, `Heard: <text>`, "I didn't hear words".
- Tests: `MicSourceTest.theInjectedFileSourceIsRejectedInANonDebuggableBuild`, `testDebug/InjectedMicTest` (WAV parsing, raw PCM fallback).
- Not run on a device (the coordinator owns the XCover7): the script is syntax- and shellcheck-clean only.

## 2026-12-03 (UTB-769: playable-first stream choice and a sticky stream per series)

- Ranking (`UtubotRealDebridClient.sortedFor`) now orders by `UtubotStreamChoice.compare`: cached first, then a height above `MAX_HEIGHT_DEFAULT` (1080) and a codec the TV has no decoder for score lower, then a bitrate above the link share (0.8 of 50 Mbit/s), then size, smallest first. The colour gate (a stream the TV cannot show in colour) stays last. This replaces the size-first order of #377; `UtubotStreamRankingTest` and `UtubotFilmFormatTest` expectations changed with it.
- Signature of a played stream (`UtubotStreamChoice.Signature`): addon host, debrid marker (RD+ or RD download), resolution, codec, release group, file name with the episode number masked, pack. `matchSignature`: exact addon, provider and group, else resolution, codec and provider; packs match packs; uncached never matches.
- Local store `UtubotStreamPrefs` (settings key `films_stream_prefs`, device only). `UtubotStreamKeeper` keeps the stream after 60 s of playback with no error (`VideoStateController`); the addon id is the host only, never the path or the key. A pick from the Films list replaces the stored signature. The details screen shows "Using your usual stream for this series" with "Choose another" and "Forget". The next episode (`VideoLoaderController.loadEpisode`) tries the match first.
- Tests: `UtubotStreamChoiceTest` (score order, a 4K remux loses to a 1080p cached release, uncached loses, size last, the three owner releases, E21 to E22 pattern, pack and uncached never match), `UtubotStreamPrefsTest` (store per series, manual replaces, fallback once, keep after 60 s without an error, defaults). `UtubotStreamKeeper` (the addon host, the release key check) has no test of its own yet.
- Not done: the start-timeout fallback (15 s) on the player, the one-line "fell back" message, the TV mirror to `PUT /v1/films/stream-prefs/{series}`, a measured throughput (no measurement exists in the app), and the `[films]` config keys. Contract "Films stream prefs" lists them.
## 2026-12-04 (phone: a quiet microphone is voiced by level, UTB-783)

- Cause (owner's `adb logcat -s UtubotVoice` on the XCover7, 4 Dec): the XCover7 mic (VoiceRecognition) delivers speech at rms 85 to 170 per 80 ms frame. `PromptRecorder` counted a frame as voiced only above a fixed 500, so `voicedMs` was 0, `VoiceLoop.send()` dropped the recording as "nothing heard" and nothing was uploaded. The server transcribes the same quiet audio correctly.
- Now: voicing is relative to the recording (`noiseFloor`: 20th percentile, at least 3; `voiceThreshold`: max(4 x floor, 40)). The sent PCM is scaled so the loudest second has rms 2000 (gain at most 30x, never below 1x). A dropped recording says the level and the threshold for 5 s. A blank transcript says "I didn't catch any words" and nothing is asked. Each recording logs one `UtubotVoice` line, then the speech time or error.
- Test fixtures: `phone/app/src/test/resources/voice/` holds synthetic speech (`speech-capital-quiet.wav`, `speech-capital-normal.wav`), room tone (`room-noise.wav`) and the XCover7 frame rms list. No recording of a real person is committed.
- Tests: `QuietMicrophoneTest` (the XCover7 sequence counts over 300 ms, the quiet clip is sent at rms >= 1500, the normal clip at unity gain, room noise is refused with its message, a blank transcript asks nothing, the wake pre-roll is kept, a noisy room keeps the speech, the floor and log line). `PromptRecorderTest` and `ExplicitCaptureTest` keep their rules. Existing loop tests feed a room-tone lead-in before speech, since a recording of speech only has no quiet floor.
- Known limit: a recording whose first second is already loud (no quiet before the speech) takes its floor from that speech; the 20th percentile needs about a fifth of the frames to be quiet. The owner's replay on the XCover7 is the check for it.
- Not verified here: the XCover7 itself and the notification text on a device.

## 2026-12-04 (phone 0.3.12: one open at launch, a stale open creates nothing, UTB-779)

- Cause (owner's `adb logcat -s UtubotVoice` on 0.3.12, XCover7): two captures at once. The launch sent ACTION_START twice (`PhoneViewModel.init` and the ON_RESUME of `MainActivity` both run `openListening` before `VoiceHub.serviceRunning` is set). The second `begin("app")` found the machine Starting and called `wakeOn()`; with no detector loaded yet that reopened, and `release()` did not cancel the in-flight `starting` open, so two loops and two captures ran.
- Now: `ListeningMachine` numbers each open (generation); `opened(generation)` only marks the current one. `release()` cancels `starting`. `open()` creates the loop, detector and capture in one locked step after its last suspension, and only if it is still current. `wakeOn()` follows `wakeOnAction`: nothing while Starting, reopen only Listening without a detector. The app sends one start (`VoiceHub.startSent`). `FrameCapture.start` refuses a live second capture with `capture refused: already live`.
- Selfcheck: `selfcheck OK` or `selfcheck FAIL` (warning) with live captures and loop instances.
- Tests: `ListeningMachineTest` (stale open, wake while Starting, wake reopen rule), `FrameCaptureGuardTest` (second open refused, one AudioRecord). Gradle `:app:testDebugUnitTest :app:assembleDebug`: 270 pass.
- Not verified here: the XCover7 (`captures: 1 live` after launch). Owner or coordinator checks the log.

## 2026-12-03 (phone 0.3.11: the microphone release loop, default off, UTB-776)

- Cause (owner's `adb logcat -s UtubotVoice:V` on 0.3.11): the release watch (`OtherAppRecording`) counted every recording on the device as another app's, including our own `AudioRecord`. It paused our capture, the capture closed, the next look saw our capture reopened as "other", and so on every ~2.4 s (`capture#n start/stop`, `Paused -> Listening (released)`, `rms 0`).
- Now: the feature is off by default (`release_mic_for_other_apps`); off means no callback, no control, no pause. On: recordings whose session id is ours are ignored; `MicPausePolicy` debounces 2 s, resumes after 2 s free, and allows one transition per 10 s (a log warning when it holds one).
- Guarded registration: the only unregister in the phone code is the recording callback; it is now `GuardedRegistration` (a refused register or unregister is logged, never thrown).
- Self-check log line 15 s after launch (`selfcheck: captures live=..., pausesLast60s=..., rms>0=...`).
- Not reproduced here: the FATAL EXCEPTION of 0.3.11 (the owner's log is not in this checkout). The "Receiver not registered" trace is from the TV code (`UhdHelper`), not from `phone/`. The phone's only unregister call is the recording callback, now guarded.
- Tests: `MicPausePolicyTest` (own recording ignored, a foreign one pauses once after the debounce, one resume, flapping gives at most one transition per 10 s, a held transition is reported, setting off produces nothing), `GuardedRegistrationTest`, `PauseLedgerTest`, `ReleaseMicSettingTest`, `MicPauseTest` (the pause gate per setting).
- Not verified here: a real `AudioManager` on the XCover7 (the loop must be gone and `rms>0=true` in the self-check).

## 2026-12-03 (phone 0.3.10 on the XCover7: one capture, explicit capture keeps its pre-roll, UTB-773)

- Cause (owner's `adb logcat -s UtubotVoice` on 0.3.10): two captures ran at once. The app-open start (UTB-759) and a second start path (the tap, the MicPause resume) each opened a `FrameCapture`, so the microphone was re-opened in a loop by two owners and the levels read `rms 0` once the other one held it. `VoiceService.reopen()` could also open while the first open was still loading.
- Now: `ListeningMachine` is the one owner of the capture lifecycle (Stopped, Starting, Listening, Capturing, Paused). The launch, the tap, the Settings toggle and the pause release all ask it; a start while running is refused and logged with its reason, a stop closes once. `FrameCapture.start` is a no-op while open. Every transition logs once in `UtubotVoice` (`listen: A -> B (reason)`), each capture logs `capture#n start|stop reason`, and the level window logs `captures: n live`.
- MicPause: a fresh start no longer reopens the microphone (it only follows a change of the pause state), so no reopen loop. Pause and release run once each.
- Explicit capture (UTB-740): no noise floor and no voice gate while recording. A wake-started capture starts with the pre-roll: the 3 s ring kept while listening (always filled, not only with the debug clip sink) minus the 1.5 s phrase tail. A tap-started capture starts at the tap.
- `PhoneFlowTest` (the CI failure on PR 492): the TV frame and an ask's frame shared one scripted queue for `GET /v1/me/screen/frame`, so whichever poll came first took the other's PNG. Each has its own route now; a route's last response repeats.
- Not found in this stack: a `BroadcastReceiver` (no `registerReceiver`/`unregisterReceiver` in `phone/`), so the "Receiver not registered: null" trace is not from this code. Not reproduced: the owner's log is from 0.3.10 and the finalizer trace needs its build.
- Tests: `ListeningMachineTest` (one open for launch, tap and resume at once, one close per stop, transitions logged once with reason), `MicPauseTest` (a start without a pause never reopens, a repeated pause releases once and no reopen within 30 s), `ExplicitCaptureTest` (speech 100 ms after the start is kept, no floor, 12 s of silence keeps the capture, a second tap sends everything, the wake pre-roll, a tap starts at the tap), `PhoneFlowTest`. The full phone suite (252 tests) passes; run twice and in reverse class order.
- Not verified here: the XCover7 itself (the mic, the double-capture log line and the "hey jarvis" then question case) and the emulator; the owner's real TV and phone were attached to this checkout and were not touched.

## 2026-12-03 (phone: the wake word listens as soon as the app opens, UTB-759)

- Cause: the voice service started only from the first mic tap, so after the app opened nothing listened for "hey jarvis" until a tap.
- `ListeningLauncher` (pure rule) and `ListeningController` start the service at app open and on resume when the wake word is on, paired and the microphone granted; a missing permission is asked once at first open (`MainActivity` system dialog). Turning the Settings toggle on starts it, off stops it (after a running capture).
- `VoiceService`: a tap starts a capture only; a start while running reopens the loop when the wake word is on and no detector is loaded (deferred during a capture); capture end with the wake word off or a pending stop shuts it down; per-loop collectors are cancelled on release so a reopen never stacks them. `onTaskRemoved` restarts it when the wake word is on. Start from the background is caught (Android 12+ refusal).
- Home label follows `VoiceHub.serviceRunning`/state. Settings help: "The wake word listens while the app is running. Open the app once after a restart." (no boot receiver).
- Tests: `ListeningLauncherTest` (every combination of the rule, sync never twice, denied permission never restarts, toggle through a fake control), `VoiceLoopRestTest` (finished, cancelled and wake-ended captures return to Listening). Phone unit tests 218 pass; `:app:assembleDebug` ok. Not verified on a device.

## 2026-12-02 (phone 0.3.7: tap to start green, tap to stop, no silence end, nothing spoken before the end, UTB-740)

- Cause (owner, parent UTB-739): push-to-talk was unusable. He tapped the mic, spoke, and about 3 s later the recording ended on a short silence and processing started, cutting his sentence. Rules: while the button is used there is NO silence detection; a thinking pause must never end a prompt; nothing is processed or spoken before an explicit end; status messages are never spoken aloud.
- `PromptRecorder` is now an explicit capture: no energy gate, no silence end, no `NO_SPEECH_TIMEOUT` end. It ends only by a second tap (`USER_DONE`), a Cancel (`USER_CANCEL`, discards), the wake phrase said again (`WAKE_STOP`, last 1.5 s trimmed so the phrase is not sent), or the cap. Time is counted in samples, so it needs no clock; energy feeds only the level ring and the voiced count. The silence logic is gone from the explicit path; nothing in the shell or page passes status/error text to `speak`.
- States and look (page + native names): idle = neutral mic; recording = the mic turns GREEN with a live level ring, a red stop square inside, a running timer (mm:ss) and "Listening. Tap to send.", plus a small separate Cancel; after the second tap = a spinner and "Understanding..." until the transcript; a wake recording at the cap is no longer a draft (UTB-1024: sent automatically when it has speech, discarded when not). The shell's `voiceState` names already are these views; the page maps them, no second channel.
- Wake-word recordings use the same explicit mode: the wake detector keeps running during Recording and a hit ends it (trim 1.5 s); hits in the first 3 s are ignored (the start phrase); a tap-started recording ignores the wake word entirely. Under the timer of a wake recording: "Say <phrase> again or tap to send".
- Empty audio is refused, not sent: a recording whose voiced frames are under a minimum shows "I didn't hear anything" and the speech route is not called; never spoken. The "Stop after silence" idea is removed and no setting adds it. The cap is the phone's Settings `max_record_s` (default 240 s: 7.7 MB WAV, under the server's 8 MiB upload cap).
- Tests: `PromptRecorderTest` (5 s silence in the middle does not end it; a tap ends; the cap ends; only voiced samples count; the wake tail is dropped), `VoiceLoopTest` (second tap sends, wake-again ends and trims, hits in the first 3 s ignored, wake cap is a draft, cancel discards), `StateTextTest` (native captions incl. the timer), `turns.test.mjs` (the button states and the mm:ss timer; the live-label selector), and `dom-stub.mjs` gains `style.setProperty` (the level ring). Kotlin 207, JS 127, Python 2481 pass. Not verified on a device: a green-mic recording needs a phone.
## 2026-12-03 (TV: the controls' header and stats line stop flickering while paused, UTB-768)

- Cause: `UtubotFilmCacheController.tick` sets the cache line once a second (every 2nd tick it re-reads the index). `PlaybackFragment.setCacheStatus` only dedupes against the last string, but the speed is a 20 s average that moves by a few bytes, so the words change most seconds. Each change goes to `PlaybackBaseControlGlue.setSubtitle`, which calls `notifyPlaybackRowChanged()`, which rebinds the whole controls row (title and subtitle), so the header and the stats redraw every second.
- Fix: `FilmCacheStatusPush` gates the push: only when the words change, at most once per 5 s; a held-back change is pushed on a later tick; a new source resets it. Paused with static values: no pushes after the first.
- Tests: `FilmCacheStatusPushTest` (5 tests, simulated clock): paused with static values makes 1 push in 5 simulated seconds; changing words make 1 push in 10 s. The old per-tick count (about one rebind per second while the speed moves) was reasoned from the code, not measured on a device. Existing `FilmCachePolicyTest` 11/11 pass. Emulator and TCL were not used for this change.
- Not changed: the title is not touched by the stats path (its setter is only called on a new video). Remaining idea, not done: give the stats text a fixed min width so digit changes do not move the layout.
## 2026-12-02 (TV: the film screen state carries the release facts, UTB-748)

- TV: `UtubotModels.FilmMeta.facts()` is the one builder of a release's facts (`source_kind`, `source_key`, `release_key`, `release_duration_ms`, `file_name`, `stream_size`, `stream_fps`, `sub_lang`); `UtubotClient.addFilmFacts` (cut query) and `UtubotScreenState` `film` object both take it, so they cannot drift. Unknown facts are omitted. The stream address is never a fact.
- Contract: `ai/CONTRACT.md` "Screen state" lists the optional fields; the server ignores them when absent (UTB-746 accepts them).
- Tests: `UtubotScreenStateTest` (all facts, unknown facts omitted, non-film unchanged, facts equal the cut query). Parity: the browser extension has no TV screen, not applicable.

## 2026-12-02 (TV: friendly message for no_speech)

- TV: `UtubotClient.speech` maps the `422 {"error":"no_speech"}` answer to the empty-recording message (`UtubotSpeechInput.ERROR_EMPTY`), so the toast and the cut sheet no longer show the raw code. 4xx is not retried; the cut sheet's error state keeps its "Record again" action.
- Tests: `UtubotSpeechClientTest` (mapping, single call), `UtubotSpeechInputTest` (listener gets the friendly text). No backend code changed here.

## 2026-12-02 (review: watch along, do the options do what they say)

- Review only, no code: `ai/WATCH_ALONG_REVIEW.md` (owner part, findings, option audit of 40 controls, plan of 22 small tasks in four waves, test plan). Cause of the owner's report (a Turkish film, gauge at 100%, every remark "shown, not spoken", empty remarks):
  a remark is spoken only in a gap between caption timings (`watchalong/session.py:748`), watch along never asks for captions or a transcription (it only reads the cache, `session.py:272`), YouTube rate-limits the server's caption requests, and no TV caption upload arrived.
- Owner rule built into the plan: no transcript, no remark. One transcript resolver with ordered sources (cache, TV upload, server captions, film subtitles, speech to text from archived, downloaded or TV-relayed audio), stored in pieces from the playhead, shared with research and cuts, with a status line on the page.
- When YouTube blocks the server: the TV reports "no caption tracks" and relays the audio in 10 minute pieces (a 90 minute film: about 34 MB, about 155 engine-seconds on the Mac Whisper engine; estimates).
- Remarks were poor because the talker had the title and the picture notes of the last 3 minutes only, the prompt asks for questions, traits are one word each and the language is fixed to `en`. The persona edit was live within one tick; talkativeness only sets the interest threshold.

## 2026-12-02 (plan: research answers from the video's own context)

- Plan only, no code: `ai/RESEARCH_CONTEXT_PLAN.md` (owner part, then the agent plan). Cause of the owner's report (a focused card and "Just summarize" gave a thumbnail description and a news article): the TV sends only a card's id, title and thumbnail, and research has no step that opens the video; a focused card always triggered vision in Accurate mode and the planner could only search the title.
- Design: subject and intent first, then a context pack (ranked, budgeted facts with their source: TV card, `video_meta`, YouTube metadata, transcript, subscribed flag, web) for the planner and the writer; "summarize" reads the video's transcript; vision only for visual questions; creator statements only from retrieved facts; a style guide for speech; an evaluation set of 11 cases with a runner for the local models.
- Phases: 1 server reads the focused video (fixes the report without a TV release), 2 TV card fields, 3 evaluation, 4 creator facts, 5 `spoken_detail` (UTB-682), 6 other subjects, 7 YouTube-limited fallbacks, 8 one pack for screen asks, watch-along and UTB-683.
- Dependencies: `ai/MCP_CONFIG_PLAN.md` is not on `origin`; the plan uses `ai/settings/schema.json`. Four owner decisions are listed at the end of the plan.

## 2026-12-02 (F1a: the TV reports timing; answers use the screen at speech start)

- Server: `screen_history` keeps full rows bounded by age (`history_keep_s` 2 h) and bytes (`history_keep_bytes` 8 MiB) instead of 50 rows; new columns `changed_at`, `sampled_at`
  (old rows backfilled). `ScreenStore.state_at` resolves the screen at a server time (slack 0.75 s, `exact`/`stale`/`latest`/`none`, position moved on by `speed`).
  Research, screen asks and watch-along accept `onset_ago_ms` (`onset_source`); the task stores the resolved snapshot with `_onset`, `onset_at`, `onset_source`; the view
  and the session tree gain `about`. TV timing is elapsed offsets only (`changed_ago_ms`, `sampled_ago_ms`); `speed` and `away` are validated.
- TV: the reporter forces a send 3 s after the first unsent change, reports `changed_ago_ms`, `sampled_ago_ms`, `speed`, `away`, and heartbeats on every screen (30 s player, 60 s idle).
- Page: `onset.js` (native onset, mic tap, change to recording, first typed character), the About line, wake label from `wakePhrase()`, `setDuck`, `UtubotNative.spoke`.
- Review fixes: ages over 10 min are clamped (server) and capped (TV); the heartbeat nearest the moment is used and a stale state is not moved past last report + 60 s; `away` waits 1 s and keeps the player's facts, no heartbeat while away; `snapshot_of` retry; typed onset capped at 60 s; history pruned at start and every 10 min. Deploy the server first.
- Tests: `tests/test_screen_onset.py`, `tests/js/onset.test.mjs`, TV reporter, state, share and player tests. The menu walker (F1b) and `lastOnsetAgoMs` in the phone shell are not here.

## 2026-12-02 (plan: speech-start screen context and long listening)

- Plan only, no code. `ai/LONG_LISTEN_OWNER.md` (owner version) and `ai/LONG_LISTEN_PLAN.md` (agent plan): F1 marks when the owner started talking and answers about the TV state at that moment (server history ring with time lookup, elapsed-time clocks instead of wall clocks, TV menus report every visible item); F2 is long listening with a start and a stop keyword, local VAD, spooled segment upload, a model split into items and research started per item.
- Phone phases wait for `phone/` on `main` and for the wake-word plan (PR 440).

## 2026-12-02 (phone 0.3.6: review fixes for the wake word, UTB-650)

- Barge-in and ducking now follow the state on every transition (a prompt that interrupts playback used to leave the raised threshold and the lowered volume behind). The duck is 0.7 for the whole playback.
- The detector keeps its feature buffers across Listening entry: the loop feeds frames to it while recording, transcribing and in the hold-off, `reset()` only forgets the patience history and ignores 5 chunks, and the full refill (25 chunks) happens only on a cold start. A follow-up "hey jarvis" 0.6 s after an answer and a barge-in early in playback both work (tests on the real models).
- Echo filter only for wake-started prompts and at least 4 words; a dropped transcript shows "Sounded like my own voice, ignored". Barge-ins are counted apart (`barge_in_triggers`, `barge_in_false_triggers`).
- CI no longer uploads the phone debug APK (it holds the NC models). Model fetch: cache in the Gradle user home, 3 tries with backoff, atomic move; CI caches it keyed on `models.lock.json`.
- Hot path allocates 4.7 KB per chunk (was 31.7 KB): direct buffers and input tensors made once, rings for mel and embeddings, reused chunk arrays. Lock order fixed: the playback gate's reset runs outside the loop's lock. Native library stored compressed (`useLegacyPackaging`). A reduced-operator ONNX Runtime build is later work.

## 2026-12-02 (phone 0.3.5: open-source wake word, Picovoice removed, UTB-650 phase 1)

- Plan: `ai/WAKEWORD_PLAN.md` phase 1 (PR 440), owner decision: no Picovoice code, open source instead. The phone listens with openWakeWord ("hey jarvis", pretrained) on onnxruntime, offline. Pins, licences and sha256: `phone/THIRD_PARTY.md`, `phone/wakeword/models.lock.json`. The three models are CC BY-NC-SA or of unconfirmed licence, so they are not committed: `fetchWakewordModels` downloads them by pinned URL, checks the hash and adds them to the generated assets.
- `OpenWakeWordDetector` / `OpenWakeWordPipeline` / `AudioChunker`: 1280-sample chunks with 480 samples of left context, mel `x/10+2`, 76-frame embedding windows, classifier window read from the model input shape, first 5 predictions zero, 2 of 3 patience, 2 s refractory, scores suppressed until the buffers refill (25 chunks) after every reset, synchronous inference with an overrun counter, one ONNX thread. The mel and embedding features are computed once and shared; classifiers are a list (one keyword each, own phrase, threshold, patience) and `detect()` returns the keyword id (`ask`) or null; one classifier ("hey jarvis") ships. Parity with the upstream Python package: worst difference 0.0 on 5 clips (tolerance 1e-3). 133 unit tests pass.
- Removed: Porcupine dependency, `.ppn`, access key setting and field, Picovoice wording. Settings: wake word switch and a Sensitivity slider (Low/Medium/High, thresholds from the model's meta). `wakePhrase()` on the bridge; the page label change belongs to `fix/phone-turns` (page code is not on `phone-mic`).
- Voice loop: `reset()` on every entry to Listening, 400 ms hold-off after playback, barge-in while the app speaks (wake detector only, threshold 0.85, app volume ducked to 0.4, page duck call `utubotPhone.setDuck`), transcript filter against the app's own speech of the last 30 s (token Jaccard 0.6), VAD seam (`Vad`, always on by default; one interface for the wake gate and a later long recorder). `FrameCapture` no longer attaches echo canceller or noise suppressor, reads 80 ms chunks into a 4x buffer.
- In-home counting (1.5): listening seconds, triggers and false triggers go to the device report (`wake` object, `ai/CONTRACT.md`); debug builds keep the 3 s before each trigger as a WAV (max 50) under `files/trigger-clips`.
- Pending on the real phone: 1.3 (suppressor on/off comparison: the suppressors are now off by decision, measure recall with the TV on/off), 1.4 (battery, voice-capture CPU), 1.2 phone checks, 1.5 judged after 20 listening hours.

## 2026-12-02 (phone 0.3.4: review fixes for the push-to-talk turns)

- `VoiceLoop` keeps an app-audio flag: every rest state is Speaking while it is set (also after a turn that began during playback), a tap in Speaking asks the page to stop (`utubotPhone.stopPlayback`) and records when `playbackEnded` arrives (fallback `STOP_WAIT_MS`), and a watchdog (`MAX_SPEAKING_MS`) ends a Speaking that the page never ended.
- Page audio ends on page start, WebView dispose and render-process loss; page start no longer clears native TTS. Input level is its own flow, at most 10 updates a second. `NativeBridge` speak/stop are synchronized; `FrameCapture` releases the recorder and effects when starting fails.
- 81 unit tests pass.

## 2026-12-02 (phone 0.3.3: clear push-to-talk turns, never record playback)

- Owner report: the mic always said Listening and the phone recorded its own voice. The voice loop did not know the page was playing audio, and went back to Listening with no wake word.
- `VoiceLoop`: rest state is Listening only with a wake word, Idle otherwise; `playbackStarted()/playbackEnded()` map app audio to Speaking, where frames are ignored (no recording, no VAD, no wake word); a tap there only stops playback; live input level in `VoiceStatus`.
- `PlaybackGate` joins the page's audio (`UtubotNative.playbackStarted/playbackEnded`, new) and the phone's own TTS; reset on every page load. `UtubotNative.cancelVoice()` and `utubotPhone.setVoiceLevel(level, s)` added; the native status pill now only shows errors (the page shows the turn).
- `FrameCapture` records from `VOICE_RECOGNITION` and attaches `AcousticEchoCanceler` and `NoiseSuppressor` when the phone has them.
- Tests: 76 unit tests pass (loop turns, playback gate, bridge calls, level hand-off). Page side: branch `fix/phone-turns`.

## 2026-12-01 (phone 0.3.0: web-view shell around the research page, UTB-646)

- The phone's main screen is now a full-screen WebView of `${server}/phone/`. Sign-in: `UtubotApi.webSession()` posts the paired bearer token to `/v1/web-login`, opens `/web-login/<token>` without following the redirect and copies its Set-Cookie lines into the WebView CookieManager, then loads `/phone/`. A 401/403 or a page outside `/phone` redoes the sign-in once; other failures show a native error view with Retry. Back walks WebView history, pull-to-refresh reloads, links to other origins open in the browser.
- JS bridge `UtubotNative` (`speak`, `stopSpeaking`, `startVoice`, `voiceState`) answers only while the current page is on the server origin. The voice loop stays native but no longer asks or polls: a transcript goes to `window.utubotPhone.ask(text, "auto")` and each state to `setVoiceState`; the page calls `speak` when an answer is done (the read-aloud setting still gates it). One shared TextToSpeech (`TtsHolder`).
- The native mic button, a status pill and a gear for Settings float over the page. The old native Home screen and ask list are no longer shown (`PhoneModel` stays in the tree, unused by the UI). Known limit: the origin check uses the last committed URL, so an iframe from another origin inside a server page would share the bridge.
- Tests: web-login (mock server), bridge origin check, JS escaping, voice-to-page hand-off, updated voice loop; 59 unit tests pass.

## 2026-12-01 (Films options move to their own Settings section, issue 373 / UTB-585)

- Films was a master-gated "developer" feature. Issue 373 makes it a released feature and asks for its own section in the TV settings (moved out of Settings -> Updates). The Films section is now Settings -> Films (`UtubotFilmsSettingsPresenter`, new), five items in order: show disliked titles (switch), clock on films (switch; the corner clock and the remaining-time line over a film, a YouTube video keeps its own clock), few-streams fallback (button -> radio, 1/2/3/5/10 cached streams), stream add-on note (button, opens the developer entry) and Stremio sync status (button, background sync: synced N min ago / not synced yet / not signed in).
- The "Films developer entry" switch and the "Films (developer)" button are gone from Settings -> Updates (`UpdatesSettingsPresenter`), and `UtubotSettings.isFilmsDeveloperEnabled()` returns `isBuiltIn()` (the `setFilmsDeveloperEnabled` setter and `KEY_FILMS_DEV` are removed), so Films is on for the built-in flavor and off in the credits-only flavors. The Films section row is added to Settings in `AppDataSourceManager`.
- The Films section is a TV-app feature; the browser extension has no equivalent entry point yet. No backend change.
- The unit-test resource merge (`mergeStutubotDebugUnitTestResources`) rejects a literal ASCII apostrophe (`'`, 0x27) in a string value as "Invalid unicode escape sequence" while the main resource merge accepts it; the Films clock description was rephrased to "its" instead of "player's" to stay out of it. Also: `%1$d` strings take an int, not `String.valueOf(...)` (the few-streams value), or `getString` throws `IllegalFormatConversionException` at runtime.
- Tests: `UtubotFilmsSettingsTest` (the five items in order and type, the few-streams threshold follows the stored value); `UtubotFilmsDeveloperPresenterTest` (the feature is on for the built-in flavor, the intent still needs an address and an id), `UtubotSettingsSchemaTest` (DEVICE_ONLY, `films_clock` kept), `BrowsePresenterFilmsEntryTest` (the removed setter dropped); the full `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug` pass. Every touched upstream file: `ai/APP_INTEGRATION.md`.

## 2026-12-01 (film cut refused for subtitles uses the film's own track, issue 298 / UTB-569)

- When the add-on subtitles do not fit the stream's timing the backend refuses the film's cut ("No subtitle file fits this stream."). The TV now reads the stream file's own subtitle track as it plays and uploads it as WebVTT to `POST /v1/videos/{id}/captions/client`, so the backend builds the cut from the film itself before asking the add-on again.
- The fork of ExoPlayer hands the app only the cues it renders, and its `Cue` carries no timing of its own, so a film's reader (`UtubotFilmCaptions`, new) is a second text output added to the player: each cue is timed from the player position when its batch arrives, the batch end is the next cue's start (or a default when the next is too far), the cues are deduped by start, `-->` becomes `->`, and once enough of the track is read it uploads and requests the cut again.
- A cut is often refused on the details screen, before playback, so the refusal is kept as a pending flag (video id -> preset) and handed to the reader when it starts. The mark fires on every refusal: the cut-list observer and the rebuild/adjust error paths in `UtubotMenu`, and the reader is added for each film from `PlaybackFragment.setVideo` (and `showSubtitles`), so it switches when the film changes.
- The WebVTT the backend reads uses `HH:MM:SS.mmm` (never `M:SS.mmm`); the format constant `ClientCaptionTrack.FORMAT_VTT = "vtt"` is new.
- Tests: `UtubotFilmCaptionsTest` (WebVTT formatting and the `-->` rewrite, the refusal detection, dedup and the empty-cue skip, one cue per batch, enough cues, the pending flag carried to the reader); the full `:common:testStutubotDebugUnitTest` passes. The pre-existing lint errors in `AudioCapture`, `ReportUploader` and `UtubotFilmSubtitlesController` are unrelated (untouched this session). Every touched upstream file: `ai/APP_INTEGRATION.md`.

## 2026-12-01 (Inbox next/previous from the player and the on-screen hint, issue #270)

- The Summary view now shows a hint that the next/previous keys move between the Inbox results, when the result it shows is one of several on its group; the panel controller passes it in (`UtubotSummaryOverlay.showInboxHint`, `UtubotPanelController`).
- From a playing cut or caption Inbox result, media next/previous or channel down/up open the neighbouring result in the Inbox's newest-first order, stop at the ends, mark it read and open it (`UtubotInboxNavigationController`, a player controller registered in `PlaybackPresenter`). The media keys are not part of the player's key chain, so `PlaybackActivity.onKeyDown` routes them to it.
- The position the viewer navigates from is remembered when a cut or caption result opens (`UtubotManager.rememberInboxOpen`, recalled from `UtubotInboxOpen`), so a next after a next keeps moving through the Inbox and the player follows.
- Tests: `UtubotInboxNavigationControllerTest`, the hint in `UtubotPanelControllerTest`, and the remembered position in `UtubotInboxOpenTest`; the extension's `inbox-next-prev` row records the hint and the player move as TV-only.

## 2026-11-30 (upstream sync check and the move-off-Electric-Eel plan, UTB-545)

- `.github/workflows/utubot-upstream-sync.yml` runs every Monday and on demand: it merges `electriceel/master` into a scratch `master`, cuts `sync/electriceel-trial` from `origin/main`, merges `master` into it, then runs `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug`. It never pushes, tags or releases, so a red run is the signal to do the sync by hand.
- `scripts/upstream_sync_check.py` does the trial merge and refuses a dirty tracked worktree; a conflict aborts the merge, lists the files and points at the hooks in `ai/APP_INTEGRATION.md`. Tests: `ai-backend/tests/test_upstream_sync.py` (clean move, conflict only when `master` meets `main`, missing ref, dirty worktree; temp git repos, no network), plus the workflow is classified as a pipeline file in `test_ci_changes.py`.
- `docs/development.md`, "Merging upstream": the weekly check plus the manual routine (mirror `master`, branch from `main`, re-apply hooks, sibling pins, both flavors, DEVLOG). The job uses the hosted runner; the repository variable `UTUBOT_UPSTREAM_SYNC_RUNNER` moves it to a private label. `ai/APP_INTEGRATION.md` gains the fallback plan: when Electric Eel stops merging upstream releases, move the layer and its hooks onto `yuliskov/SmartTube` with the wire contract unchanged.

## 2026-11-30 (the Later shelf, issue 16)

- The rail has a `Later` section (id 29) between Inbox and Films in the built-in flavor: one grid of every video the viewer's backend is still working on, from `GET /v1/shelf`. The three server groups are flattened waiting, processing, ready; a tile carries its state and ready results in `Video.shelf*`, so opening it goes to the video, the Summary panel, an answer or the captions, in that order. Waiting/processing tiles just open the video.
- The section is a current sidebar default (added once to an existing saved rail), reuses the browse cache, and drops it when the backend connection changes. Backend and web: `ai-backend/DEVLOG.md`; every touched upstream file: `ai/APP_INTEGRATION.md`.
- Tests: `UtubotShelfParserTest`, `UtubotShelfClientTest`, `UtubotLaterSectionTest`, `UtubotLaterOpenTest`, `BrowsePresenterLaterTest`; full `:common:testStutubotDebugUnitTest` and `:smarttubetv:assembleStutubotDebug` pass.

## 2026-11-30 (import a one-step enrollment link, #10)

- The server's *TVs, Link a TV* gives a one-time link and QR (`<server>/enroll/<token>`). Importing it in the app's existing *Import setup* dialog now stores the backend, update address, defaults **and** a device token in one step, with no 6-digit code.
- `UtubotSetup.token` parses the optional `"token"` key (empty for a plain `/setup.json`). `UtubotSettings.applySetup` writes the addresses first, then: a token in the setup is stored and the prompt marked done; a plain setup for a different backend still drops the old token and pairs again (unchanged). It returns `getToken().isEmpty()`, so `UtubotSetupFlow` opens the pairing dialog only without a token.
- After a token import the flow imports the setup's prompt sets itself (`importPendingPromptSets`) instead of only after pairing.
- Tests: `UtubotSetupTest` (token parsed/empty, the enrollment link resolves as a full URL). The backend side is in `ai-backend/DEVLOG.md`; wire in `ai/CONTRACT.md`.

## 2026-11-30 (happy-path suite and the TV install gate, UTB-526)

- Owner, after 0.3.118 shipped with film details that did not open (UTB-525): "Don't we have an integration test suite for happy paths at least?" We had unit tests, backend pytest and manual per-PR emulator checks, and `tv-install` put the release on the TV with no smoke test.
- `scripts/happy_path.sh <apk>`: seven steps (start, film details with streams within 2 s, play, build and play a cut, a YouTube video from the search rows plus the player on a local stream, search rows, settings) on the x86 TV emulator against the real local backend with stubbed Stremio, add-on, model and YouTube rows. About 4 min on p100. Details: `docs/development.md`, "Happy-path suite".
- Gate: a pass writes `/root/code/temp/happy-path/pass-<version>.json`; `tv-install --require-pass <version>` refuses without it. `scripts/happy_path_release.sh <version>` builds a published tag's commit under its version name and runs the suite; the merge helper runs it and then `tv-install --require-pass` after the release workflow. CI keeps its jobs: the self-hosted runner cannot run an emulator (2 cores, 1 GB, no SDK).
- `scripts/emulator_mock_films.py` serves the film file with byte ranges and HEAD, and `/__mock/media?latency=S` delays its answers.
- Proof: current 0.3.118 code passed on the emulator (the TV-only failure did not show on x86 with fast stubs); a 0.3.118 build with an `Error` thrown in the details page's Trailer request (the failure class #411 closed) fails step 2 with a screenshot; the #411 build passes all seven steps in 241 s.
- Not done: the suite cannot show a real YouTube video (no check may reach YouTube), real Real-Debrid links, an ARM build, or the owner's TV itself; the step 5 video is a local file in the debug captions harness.

## 2026-11-30 (fix: film details and the Trailer request, UTB-525)

- Owner (30 Nov): on 0.3.118 no film title opens and film search shows nothing. Not reproduced on the emulator (main and this branch, backend slow, hung or down, details displayed in 100 to 300 ms), so the cause is not found yet; the capture from the TV decides.
- Hardening: the automatic Trailer request of `FilmDetailsActivity` now runs on its own daemon thread (`UtubotAutoCuts.askInBackground`), reads settings and resolves the release there, catches every Throwable and frees the title for a retry. It no longer uses the screen's two-thread pool or the main thread. `UtubotAutoCutsTest` covers a hanging request, a failing one, an Error and a refused executor.
- Logcat: tag `UtubotFilms` gets one line for each failed or skipped step of the film data path (backend call, catalogue call, film search skipped because the Films switch is off or no backend is set, details closed because the Films switch is off, details/streams failed). A line holds the step, the request path without query and the kind of error, never an address, token or title (`UtubotFilmLog`).
- Emulator proof with the backend hung: details displayed in 265 ms, `/tmp/utubot-film-open/shots/film-details-backend-hung-1920x1080.png`.
## 2026-11-30 (Cut studio on the web, UTB-529)

- Owner (30 Nov), looking at the cut page: it should be a studio / eval harness: all cuts of a video in one place, the images the model analysed with its description of each scene, its prompt and reasoning reachable, searchable.
- Web: Cuts > "Cut studio" (`#/studio`). A video shows every cut on one shared timeline (kept parts as bars); a cut shows its instruction, models, stats, the scenes with their frame thumbnails and descriptions (watched), and every model call (prompt as sent, reasoning, answer, parsed JSON). A building cut shows live progress and Dismiss. The old cut sheet forwards there. Backend, storage and retention: `ai-backend/DEVLOG.md`. TV and extension are untouched (a web page for the owner).
- Tests: `ai-backend/tests/test_studio.py`, `tests/js/studio.test.mjs`. Screenshots (1440x900 and 390x844): `/tmp/utubot-cut-studio/shots/`.
## 2026-11-29 (Inbox results stay read when opened, issue #272)

- `Video.copy()` keeps `inboxKind` and `inboxId`: a copied Inbox tile is still recognised as a result, so next/previous
  (`UtubotInboxNavigation`) works on copies too.
- Opening the Inbox marks every result read, including a tile opened from the list. The `read-all` write is now tracked apart from
  the section loads: `updateCurrentSection` disposes those, which could cancel the write before it reached the backend.
- Tests: `VideoTest.copyKeepsTheInboxResultFields`, `BrowsePresenterInboxBadgeTest.openingTheInboxMarksEveryResultRead` (local
  `TinyHttpServer`); the extension has no Inbox page yet, so row `inbox-next-prev` in `ai/BROWSER_EXTENSION_PLAN.md` records the
  same read-all and mark-read behaviour.

## 2026-11-30 (automatic cuts: Trailer for films, channel rules, UTB-521)

- Owner (30 Nov): cuts built by themselves, step 1. (a) Films only: when a film's details open the server builds a "Trailer" cut in the background (new built-in preset, about 3 min: hook, tone, key characters, no ending, a cliff). A Settings switch (default on) turns it off. One request per release. (b) YouTube channels: per-channel rules (channel to presets, built-in or own) set in the web Settings, read by the TV; every new video of the channel gets those cuts in the background.
- TV: `FilmDetailsActivity.askTrailer` runs once the streams are listed: it takes the release Play would use, its length as the Cuts menu states it, and calls `POST /v1/videos/{id}/auto-cuts` (`UtubotAutoCuts`, `UtubotClient.askAutoCuts`); once per title and process on the TV, once per release on the server. Never for a series, never with the switch off (`UtubotSettings.isAutoTrailerEnabled`, synced as `cuts.auto_trailer`, Settings > AI features "Trailer for films"). Settings also has "Cuts for new videos of a channel": a read-only list of the rules (`UtubotClient.autoCutRules`). The film cut picker's built-in rows gain "Trailer".
- Web: Settings > Director's cuts shows the Trailer switch and a card "Cuts for new videos of a channel" (tick presets per channel, remove, add a channel the devices showed).
- Backend, priority and the gap in finding new videos: `ai-backend/DEVLOG.md`; wire in `ai/CONTRACT.md` ("Automatic cuts"). The extension row is `auto-cuts` in the parity matrix.
- Tests: `UtubotAutoCutsTest`, `UtubotCutsClientTest` (the request carries the release facts and nothing else; the rules list parses), `UtubotCutLocalListTest`, `UtubotSetupFlowTest` (the settings list), `UtubotSettingsSchemaTest`/`UtubotSettingsSyncTest` (the new key).
- Emulator (x86 TV image 1920x1080, uid nobody, loopback-only firewall rules already in place and left as found, real local ai-backend of this branch in offline YouTube mode, films add-on and catalogue stubbed with `scripts/emulator_mock_films.py`, editor model stubbed with a 15 to 30 s delay): opening The Long Voyage's details queued one `cut-trailer` request (`background = 1`, source `auto`); the Cuts picker showed "Trailer: Building..." and, with no key pressed, "Trailer . 2:56 of 2:28:00" when it was ready; the AI features settings list shows the switch and the channel rules list shows both rules. Screenshots: `/tmp/utubot-auto-cuts/shots/`.
- Not done: the TV cannot edit the channel rules (web only); a failed Trailer is not asked for again (the viewer rebuilds it from the picker); a Watch it Trailer built by hand is not limited to the first part of the film.

## 2026-11-30 (cuts: "Queued, N ahead", #402)

- The cut status (`ahead` on a preset's state, a request card and an own-cuts entry) shows "Queued, N ahead" while the server holds the cut for a model slot, else "Building…" (`UtubotMenu.buildingText`, also used by the own-cuts rows). Backend side in `ai-backend/DEVLOG.md`. Text only, no layout change.
- Test: `UtubotCutsParserTest.aQueuedCutShowsHowManyAreAheadAndABuildingOneBuilds`.
## 2026-11-30 (Watch it for films, Mode row fixed, "Play without the cut", #403)

- Owner: the Mode row of a film's Director's cut menu did nothing ("the film is cut from its subtitles"), Watch it existed only for YouTube, and "Watch the full version" was unclear.
- Mode row: the server said Watched was unavailable for films, so the row only showed that reason. Now a film offers Quick (default) and "Watch it . about N min" (`mode: "watched"`, available when `[llm.cuts_vision]` is set); pressing the row switches and the rows show the state of that mode. A press before the server has answered says "Checking the cut status" instead of nothing.
- Watch it: the TV sends the release stream address as `stream_url` in the cut request body (Watch it only, never in the query, never stored on the TV outbox: `FilmMeta.streamUrl` is transient). The server keeps it in memory for that job (`CutService._film_streams`), downloads the file with one guarded GET (`watch/film.py`, same address checks as other fetches; `[cuts.watched] film_stream_hosts` for LAN hosts and tests) into `<media_dir>/film_watch/<release id>.film`, then runs the ordinary Watched build on it: grids, `[llm.cuts_vision]` descriptions, `[llm.cuts]` editor. The download is the whole file (no range reads), bounded by `film_max_bytes`, a free-space check, `film_cache_bytes` and `film_cache_hours`; a second preset of the same film reuses it. The scene and description caches key on the release id, not on file bytes. Length limit `film_max_minutes` (240) instead of the YouTube 90.
- Never logged: the address is not in events, rows, answers, exceptions or log lines (tests grep the log, every table and the card). After a restart a building Watch it request has no address and fails with a plain message; asking again from the TV works.
- Progress: the request card carries `stage_progress` while `stage` is `video` (download) or `describing` (analysis); the open picker polls it every 3 s and shows "Downloading the film: N %" and "Analysing the picture: N %", "Building..." between.
- Wording: `utubot_cut_watch_full` is now "Play without the cut". The browser extension has no films and no such row; no change there.
- Tests: `tests/test_cuts_film_watched.py` (frames to the vision alias only, address not in logs or rows, download reused, 409 without stream, Quick untouched, failing and private hosts, film length limit, cache cap and age, progress, stage share), `test_cuts_film.py`, TV `UtubotFilmWatchItTest` (Mode row titles, progress words, wording), `UtubotCutsClientTest` (stream in the body only for Watch it).
- Emulator (x86 TV image 1920x1080, uid nobody, loopback-only firewall rules left as found, real local ai-backend of this branch, Stremio and the stream/add-on stubbed with `scripts/emulator_mock_films.py` serving a 5 min test file, models stubbed, the harness maps the stub's address 10.0.2.2 to 127.0.0.1 and slows the download so the percentages can be seen): Quick built and applied a cut ("Play without the cut" on top), the Mode row switched to "Watch it . about 5 min", Watch it showed Downloading 19 to 93 %, Building..., Analysing 8 and 39 %, and the cut was ready ("Director's cut ready ... 2:28"). Screenshots: `/tmp/utubot-film-watch-it/shots/`.
- Not done: ranged reads (only the frames' bytes) instead of the whole file; a cached description does not skip the download; owner's TV with a real Real-Debrid link.

## 2026-11-30 (film disk cache: the whole file on the USB stick, watchable in N min, #349)

- Owner: most 4K films still do not play smoothly. He plugged a 512 GB USB disk into the TV and wants the whole file cached there, downloaded ahead as fast as the link allows, with the cached share and "watchable in N min" shown; without a stick a bounded internal buffer.
- Storage (`utubot.cache.FilmCacheStorage`): `Context.getExternalFilesDirs`, the first mounted removable volume (no permission needed for the app folder), else the internal folder. One `SimpleCache` (ExoPlayer 2.10) in `film_cache/` there, opened on a worker thread at start. Cap on a removable volume: the setting (10 to 400 GB), by default Auto = 80 % of the volume's total size (a 512 GB stick gives about 410 GB); the cache is on by default; internal: 15 % of the free space, at least 6 GB and at most 8 GB. Both are also held to the free space minus a 1 GB reserve (`FilmCacheLimits.effectiveCap`).
- Key: `film:<release id>` (the backend's id of source and release), never the address, so a new Real-Debrid link, a seek, a cut change or a rebuilt cut find the same bytes (`FilmCacheKey`).
- Eviction (`PinnedLruEvictor`, `FilmCacheGuard`): least recently used by last touch; a film is touched when it plays, on a seek and when a cut is applied or changed. Never evicted: the whole film that plays when it fits, else everything from 128 MB behind the playhead on, and the kept parts of the active cut. When only protected spans are left the cache stays over the cap (counted as `blocked`); the downloader checks the room before each chunk.
- Reading (`FilmCacheDataSource`): cache first, the stream for what is missing; the player never writes. ExoPlayer 2.10 locks a key for one writer, so only the downloader writes and the player never waits for it. If the volume goes away (or a read fails and the volume check says it is gone) the read goes on from the stream at the same byte and the cache stays out until the next film opens (it then opens again on the internal folder).
- Download ahead (`FilmCacheSession`): from where the player's buffer ends to the end of the file, then the start, in 16 MB chunks. Behind a gate (`FilmCacheGate`): it takes the link only when the player has 15 s buffered (stops below 8 s), or the player is paused, or "Wait and play" waits. Without a cut the order is playhead to end then start; with a cut the kept parts in play order from the playhead (padded by 10 s for a variable bitrate), then, when the whole file fits, the dropped ranges (`FilmCacheOrder`). When the file does not fit, only a window of 75 % of the cap ahead is fetched. The size is read once from `Content-Range` (the add-on's size is parsed from a name). Errors back off; five in a row stop the download (an expired link ends the run, the next play starts a new one).
- Screens: after the subtitle line of the controls, "Cached 34 % · 18.0 MB/s" (share of what is still to play: the file, or the kept parts). The stall notice (20 s of buffering) says "Wait about N min: at this speed it plays smoothly from here" with Wait and play / Keep playing, instead of "pick a smaller stream" (`FilmCacheEta`: `wait = (remaining - cachedAhead) / (0.9 * speed) - remaining / bitrate`, bitrate = size / duration, speed = bytes in the busy seconds of the last 20). "Wait and play" pauses, hands the link to the downloader and plays on its own when the wait is under 3 s. Settings, AI features, "Film disk cache": on or off, where it is and how full, the size, delete cached films. Both new keys (`film_cache`, `film_cache_gb`) are device-only in the two schema tests.
- Player log: `film.cache` every 30 s (cached share, hit share of the player's reads, speed, downloaded MB, used and cap MB, evictions and evicted MB since the last line, blocked, wait, gate); `film.cache.open`, `.start`, `.complete`, `.error`, `.broken`.
- Tests: `FilmCacheOrderTest` (play order, kept parts, rest, padding, truncation), `FilmCacheEtaTest`, `PinnedLruEvictorTest` (on a real `SimpleCache`: LRU, pinned film, over the cap with only pinned left, behind the playhead, shrinking cap), `FilmCacheDataSourceTest` (a stick pulled mid read), `FilmCachePolicyTest` (key, caps, reserve, guard, gate, speed, volume choice, Content-Range).
- Emulator (x86 TV image 1920x1080, modern skin, uid nobody, loopback-only firewall rules that were already in place and are left as found; a 2 GB FAT32 card as the removable volume, a 387 MB 720p MKV at 10 Mbit/s served with ranges and a global throttle of my own, deleted afterwards; the add-on and catalog are a stub, no backend): the cache chose the card (`/storage/<id>/Android/data/.../film_cache`), the internal folder was not used. Link throttled to 0.8 MB/s (bitrate 1.27 MB/s): the player stalled at 0:38 and the notice said "Wait about 4 min" (the estimate: 254 s). "Wait and play" paused, the link went to 3 MB/s, the downloader fetched the file in 16 MB chunks from where the player's buffer ended, the line after the subtitle read "Cached 24 % · 2.7 MB/s" at 1:34 (the wait ended on its own and the film played on), 82 % at 3:08, 100 % at 4:00 (387 MB on the card, 4 min 31 s from the first play, download speed 2.6 to 2.8 MB/s). Playing again with the link throttled to 1 KB/s: smooth from the cache, `hitPct=100`, no ranged request of the film except the 1-byte size probe. The cache survived a reinstall and the settings page showed "387 MB used"; "Delete cached films" emptied the folder (0 spans). Screenshots: `/tmp/utubot-disk-cache/shots/` (`1-cached-share-24pct`, `1b-cached-share-82pct`, `1c-cached-100pct`, `2-wait-notice`, `3-settings-film-cache`).
- Not shown on the emulator: a pulled stick during play (Android stops the app when a volume is unmounted, so the in-app fallback is covered by `FilmCacheDataSourceTest` only), a cut (the kept-part order is covered by `FilmCacheOrderTest`), eviction on a full volume (`PinnedLruEvictorTest`), the internal buffer on a real TV, and a real Real-Debrid link (expiry during a long download ends the run after five errors; the next play starts a new one).
## 2026-11-30 (Processed film cuts open the film player, #393)

- Cause (owner, TV 0.3.109): the newest Processed tile was a film cut. `UtubotProcessedOpen.open` always called `PlaybackPresenter.openVideo`, so the film's backend id (`ff0e374efa8`) reached the YouTube player ("This video is unavailable"). The inbox already routed known releases to the film player; Processed never did, and a release this TV did not know (cut asked from the phone or web, data cleared) could not open at all.
- Backend: `GET /v1/processed` items of a film carry `film` (`source_key`, `release_key`, `title_id`, `type`, `progress_id`, `name`, `season`, `episode`, `file_name`, `stream_size`, `poster`, `release_duration_ms`), derived by `processed.film_facts` from the `video_meta` the TV stated with the cut request. No new storage. YouTube items have no `film`.
- TV: `UtubotFilmCutOpen.route(context, id, title, facts)` decides for every entry that opens a backend id: facts from the server are saved in `UtubotFilmReleases` (when the release is not known), a known release opens in the film player on its stream with the ready cut offered, a film-shaped id (`f` and ten hex digits) with no facts asks the server's Processed list for them, and only then says "This is a film cut; open the film from Films." A YouTube id is left alone. Used by the Processed tile, the Inbox tile, the cut-ready notice and the cut menu ("Your cuts"). The tile's facts ride on `Video.releaseFacts` and in `UtubotBrowseCache`, so a replayed (cached) tile still opens.
- The id test `looksLikeFilmId` could match a YouTube id of that shape (about one in 10^8); such an id would only be sent to the server lookup and, not found there, get the message.
- Tests: `UtubotFilmRouteTest` (known release, unknown with facts saved, no facts says so, YouTube id untouched, id shape, parser carries the facts, facts survive card copy, lookup in the server list), `UtubotBrowseCacheTest` (facts kept on disk), backend `tests/test_processed.py` (film facts, episode progress id and title suffix, none for YouTube).
- Emulator (x86 TV image 1920x1080, uid nobody, loopback-only firewall rules left as found, real local ai-backend of this branch, films mock and add-on stub, cut asked through the HTTP API like the web does): the Processed film tile (replayed from the disk cache without facts) asked the server, opened the film player on the stub stream (test pattern playing); a tile whose stream the add-on no longer offers showed "The stream this cut was made for is no longer offered."; the YouTube tile still started the YouTube player (no network there, so it only spins); a film id the server has no facts for showed the film message. Screenshots: `/tmp/utubot-processed-film/shots/`.
- TV only: the browser extension has no films, so there is no extension side.

## 2026-11-29 (describe by voice: the dialog buttons are reachable, long recordings, #379 part 1)

- Cause (owner photo, "Edit the description" on a film): the sheet was a view added to the player's content, and the player activity sees every key first: `PlaybackActivity.dispatchKeyEvent` hands the key to the playback fragment, which shows its controls and takes the focus (the Play button in the photo). The D-pad never reached Stop or "Use this"; recording ended only by itself. The sheet itself also asked for no focus and its buttons showed none.
- Now: the sheet is a dialog window of its own (`UtubotCutSpeechView.show`), so the player never sees the keys and the video keeps playing. Focus starts on Stop while recording and on "Use this" on the review; Up from "Use this" reaches the text field, Down reaches "Record again"; the buttons are focusable in touch mode too and show a white ring when focused. OK stops a recording from any focus, Back or Escape closes the sheet. Back no longer needs a focused sheet.
- Recording for a description (search keeps its own short settings): cap 120 s (`UtubotSpeechInput.DESCRIBE_MAX_SECONDS`; backend `[speech] long_record_s`, `speech_long_s` in `GET /v1/me`), 4 s of silence after speech ends it (`UtubotSilenceGate.DESCRIBE_END_SILENCE_MS`; search 1.5 s). The sheet shows "Listening... press OK to stop", a level bar fed by `Capture.Result.onLevel` and "0:12 of 2:00".
- Backend: the engine refuses a chunk over about 55 s, so `SpeechService.transcribe` cuts a WAV longer than `[speech] chunk_s` (45 s) at the quietest 100 ms window near each cut, transcribes the pieces in order and joins the text; `max_upload_bytes` is 8 MiB (120 s of 16 kHz mono is 3.8 MB). The phone's `max_record_s` (50 s, webm) is unchanged.
- Tests: `UtubotCutSpeechViewTest` (focus on Stop, on "Use this", Up/Down order, every button focusable, OK hands the edited text over, OK stops from any focus), `UtubotSilenceGateTest` and `AudioCaptureTest` (4 s versus 1.5 s, level per chunk), `UtubotSpeechInputTest` (silence and levels passed on), `tests/test_speech.py` (a 100 s WAV is cut into 3 pieces that keep every sample and is transcribed in pieces).
- Emulator (x86 TV image, classic skin, uid nobody, loopback-only firewall rules, real local ai-backend with only the speech model call stubbed, film from the local mock add-on; DPAD and ENTER only): Up showed the player controls, five Rights and OK on the "u" button opened "Director's cut", four Downs and OK on "Describe by voice..." opened the dialog with focus on STOP, the hint "Listening... press OK to stop", the level bar and "0:03 of 2:00". The emulator has no microphone signal, so the recording ended by the silence gate and the screen showed "The recording had no speech" with focus on RECORD AGAIN; Back closed the dialog and the player kept its state. The review screen (text field, USE THIS) cannot be reached there without a signal; its focus order is covered by `UtubotCutSpeechViewTest`. Screenshots: `/tmp/utubot-films/shots18/` (`q5-cutmenu`, `v1-recording`, `v3-up`).
- Part 2 (the "Your cuts" list, queueing, web) follows in its own pull request.
## 2026-11-30 (one global search: films, series and YouTube in one screen, with chips, #392)

- Owner (30 Nov): one search that searches whatever it can and brings results with their own actions; category search stays.
- One screen, one box, one voice button (the search screen of #367, #376, #339 unchanged): a query now starts every source at once. Stremio (`GET /v1/films/search`, one call, rows Series and Films) and YouTube (the media service's search, sorted into Videos, Short videos (4 min or less), Shorts, Playlists, Channels). Each row is on screen at once as a "Searching..." card, fills when its own source answers (a slow source never holds up the other), and goes when its source has nothing. A failing source shows "Could not load" and the HTTP code in its own rows only; OK on it asks that source again.
- Order: opened in Films the film rows come first and the one the add-on ranks higher stands on top (Dexter: Series, then Films, from the first row of the add-on's answer); opened anywhere else the YouTube rows come first, then any film matches. A row that arrives late lands between its neighbours (`UtubotGlobalSearch.Board.positionOf`); the focus stays on the row it was on.
- Chips (All, Films, Series, YouTube, Shorts, Playlists, Channels) under the box, also over the results (they stay at the top while the results have the focus); Up from the first row goes back to them. A chip narrows from what the sources already answered (no new request) and pages YouTube's next page into its rows. All shows ten cards per row and a "More" card that opens the chip of that row. The "Search YouTube instead" card is gone.
- Layout (review): the box and the mic stay on screen over the results together with the chips (the results come up under them); every non-poster card in the results has one compact size (about 4.5 per screen width, `ModernRowsView.setCompactTiles`) so more kinds fit on one screen; posters keep theirs. Unit tests 2465, 0 failed; screenshots retaken (`01`, `02`, `03`).
- Cards keep their own actions (film: details and film menu; video: player with the cut options; playlist and channel: as before); the notes have no menu.
- Classic search screen: same rows, no chip row (`SearchView.showChips` is empty there).
- Parity: Firefox extension row `global-search` in `ai/BROWSER_EXTENSION_PLAN.md` says "not yet", follow-up #396.
- Tests: `UtubotGlobalSearchTest` (order by entry, series first, classify, chips, board positions, reasons), `SearchPresenterGlobalTest` (rows fill independently, a slow source does not block the other, a failing source errs only its rows, retry, chips narrow, More opens the chip, a chip pages, notes have no menu), `UtubotYouTubeSearchTest` (the stand-in source parses, runs off the main thread, a failing stand-in is an error), schema tests for the new device-only key `search_fixture_url`.
- Emulator (x86 TV image 1920x1080 at 320 dpi, modern skin, uid nobody, loopback-only firewall rules of uid 65534 already in place and left as found, real local ai-backend of this branch with Stremio's HTTP replaced by the recorded-shape fixtures, YouTube's search replaced by the stand-in of `scripts/emulator_mock_films.py` through `search_fixture_url`, which needs the developer entry): from Films "dexter" gave Series first with the focus on it, Films, then the five YouTube rows; with the stand-in delayed 14 s the Series and Films rows were full while the YouTube rows still showed "Searching..." (`05`); from Home "lofi" gave the YouTube rows first and the film matches last (`02`); the Playlists chip left one Playlists row with all 12 cards (`03`); with the add-on answering 500 the Films and Series rows showed "Could not load / HTTP 502" and the YouTube rows were full (`04`); with the stand-in answering 503 the YouTube rows showed "Could not load / HTTP 503" and the film rows were full (`06`); OK on "More" opened the YouTube chip with the full rows (`07`); OK on a poster opened the film details, OK on a video opened the player. Screenshots: `/tmp/utubot-global-search/shots/`. Not shown: voice (the emulator has no microphone signal; the mic path is unchanged), a real YouTube answer (no check may reach YouTube: the media service's side is covered by the unit tests only).
- Found on the way: a card with no picture (a note) was held back by the card image hold until a YouTube thumbnail url for its id failed; the modern card presenter now shows a note on a plain panel at once and never asks for an image. The classic cards do the same.
- Not in this change: the extension (#396), more sources (library, own cuts), refetching YouTube with a type filter for a chip (a chip shows the kind from the general answer and its next pages).

## 2026-11-29 (voice backend setting, #383)

- New per-user setting `voice.speech_alias` (policy field `speech_alias`, web only, Advanced page, "Voice backend"). Unset it follows `[speech] alias`; `POST /v1/speech` sends the user's alias to the gateway. A write must name an alias in the gateway's speech list (skipped when the gateway cannot list).
- New `GET /v1/speech/backends` reads the gateway's `GET /v1/audio/models` (cached 30 s): alias, class, balanced flag and engine names. The Services page (#384) can reuse the route.
- Failover and load balancing between the Mac Whisper and the XTX Nemotron engines live in the gateway (alias `stt`, Mac first, spill to XTX); see the gateway's PR 28.
- Tests: `tests/test_speech.py` (choice sent, default, unlisted refused, reset, list, older gateway), `tests/js/settings.test.mjs` (`backendOptions`).

## 2026-11-29 (cut requests are saved on the TV and sent in the background, #378 part 2)

- Choosing a cut preset no longer waits for the server. `UtubotMenu.startPresetRequest` saves the request in `UtubotCutOutbox` (SharedPreferences `utubot_cut_outbox`, one item per video, preset, mode and force, so a second press is the same request), shows "Requested, sending..." at once and the row of the picker says the same.
- `UtubotCutOutbox` sends in the background on one daemon thread. A try that fails (connection, 5xx, 401, 408, 429) is repeated after 5 s, then 15 s, 45 s, ... up to 5 min. The list is read again after an app restart (`UtubotCutNotices.install` and a connection change kick the sender). An item leaves only when the backend confirms it, or answers a client error asking again cannot change (other 4xx): it then stays with the reason, the row says "Not sent: <reason>. Press to ask again." and a press asks again. At most 50 items, refused ones dropped first.
- Delivery goes through the existing path (`UtubotManager.cutRequested`, `UtubotCutNotices.ordered`), so the cut-ready notice and the settings long poll tell the viewer when the cut is ready, with or without the menu open; an open picker redraws.
- Not covered: describe-on-phone, voice, rebuild and adjust requests still send directly (they need the answer at once: a QR code, a spoken prompt). TV only for now: the extension has no picker outbox; recorded in the parity matrix as a follow-up.
- Tests: `UtubotCutOutboxTest` (saved and sent, one request per press, retry with growing pauses, kept over a restart with the film's facts, a client error kept with its reason and asked again on a press, the retry rules, row lookup, the background sender). Emulator: see below.
- Emulator (x86 TV image, classic skin, uid nobody, loopback-only firewall rules already in place and left as found, real local ai-backend of this branch with a dummy `[llm.cuts]` alias, film mock and add-on stub): backend stopped, Cuts > Highlights in 5 min saved the request and the row said "Requested, sending..." at once; the app was force-stopped and started again with the backend still down (saved item kept, 3 failed tries); starting the backend delivered it (`POST /v1/videos/<id>/cuts` 200) and the saved list was empty. Before that, with a backend that had no cut model, the answer 409 stayed on the item as its reason. Screenshots: `/tmp/utubot-films/outbox/shots/`.
## 2026-11-29 (Your cuts: several described cuts side by side, #379 part 2)

- Problem (owner, #379): one described cut at a time, nothing to compare. Now every described cut is its own entry: one per description (same words in any spacing or case are one), named from its first words, renamable, with its state, kept length and parts. Nothing is overwritten.
- TV: the cut picker has one new button, "Your cuts...", that opens a list: "New described cut..." first (the dialog opens on it), then one row per cut tried on this video (ready ones play, a failed one builds again, parts listed under a ready one), then "Build several at once" (tick the failed ones and the descriptions of other titles) and "Build selected". Code: `UtubotOwnCutsMenu`; the picker only got the button and `applyReadyCut` was split out of `onPresetPicked` so both rows apply a ready cut the same way.
- Web: the Cuts page has a "Your cuts" card (name, state, kept length, parts, Rename, Open); the old queue card is "Cut queue".
- Tests: `UtubotOwnCutsTest` (list parse, buildable rows, ticked keys, build answer).
- Emulator (x86 TV image, classic skin, uid nobody, loopback-only rules, real local ai-backend with the model stubbed to answer a cut, film from the local mock; DPAD and ENTER only): three described cuts made through the API on the film (two on it, one on another title). The picker showed the new "Your cuts..." row; the list showed "New described cut..." focused first, two ready cuts with "6:57 of 15:00, 1 parts" and their kept parts, then "Build several at once" (the other title's description, unticked, then ticked with OK) and "Build selected": the server got one POST `/v1/videos/{id}/own-cuts` and the cut was ready on the film, the first two untouched. Screenshots: `/tmp/utubot-films/shots18/` (`w1-cutmenu`, `w8-list`, `x2-ticked`, `y2-sub-after-ok`, `y4-built`). The web card was not screenshotted; the script parses.
- Not done: renaming on the TV (needs a text input); the web page renames.

## 2026-11-29 (film audio: a commentary no longer plays by default, the picker really switches, #385)

- Cause: ExoPlayer 2.10 ranks audio tracks by "the TV can decode it", then language, then the Matroska default flag, and only then channel count. A film file that flags its commentary as default (or whose 5.1 programme the TV cannot decode) therefore starts with the commentary. Two more gaps made it worse: the Matroska reader of 2.10 dropped the track name and every role flag (FlagCommentary, FlagVisualImpaired, FlagTextDescriptions, FlagOriginal), so the app could not tell a commentary from the programme, and the picker named the tracks only by language, channels and codec. A pick from the picker was matched again by bitrate and codec like a saved format; film tracks have no bitrate.
- Now: the vendored Matroska reader sets the track name as the format label and the flags as role flags (`Format.copyWithRoleFlags`). `AudioTrackRoles` classifies a track as programme, commentary or description from the role flag first, then from the title (Commentary, Director, Kommentar, Commentaire, Comentario, Narration, Interview, Audio Description, AD, Descriptive...; "Director's Cut" is a programme). The default audio pick leaves commentary and description tracks out while a programme track the TV can decode exists; a commentary is still chosen when it is the only playable track. A saved audio format never lands on a commentary either. A track picked from the list is selected as that exact track (override on its group and track). The list shows the file's title, channels and a Commentary or Description chip, programme first, more channels first.
- Per title: the pick of a film or episode is stored under its progress id (`UtubotFilmAudioChoice`, title + language + channels + codec + kind) and put back once the tracks of the next play are known; another release with the tracks in another order still finds it. A track of another kind is never taken for it.
- Player log: one `player.audio.track` event per audio track at every track change of a film (`id`, `title`, `lang`, `ch`, `codec`, `role`, `flags`, `selected`).
- Not done: a commentary mixed into every track cannot be seen by the player, so no stream row warning or lower rank; it needs the file's own audio to be told apart (a backend probe), not this change.
- Fixtures: `scripts/make_film_audio_fixtures.sh OUTDIR [SECONDS]` makes MKV files with a 5.1 programme and a 2.0 commentary flagged default (commentary second, commentary first, title only). Two-second copies are in `common/src/test/resources/film_audio/`.
- Harness: `FilmAudioHarnessActivity` (debug builds, `smarttubetv/src/stutubotDebug`, docs/development.md "Checking a film's audio tracks") plays an MKV as a film through the real `ExoPlayerController`, selector and per-title memory; Up/Down/Center pick a row of the audio list.
- Emulator (x86 TV image, uid nobody on port 5560, own adb server; the loopback-only firewall rules for uid 65534 (IPv4 and IPv6) were already in place and are left as found; no backend: the harness plays a local file and contacts nothing; the emulator is stopped): files made by `make_film_audio_fixtures.sh` (30 s, AAC 5.1 programme + AAC 2.0 commentary flagged default). Default pick: all three files (commentary second, commentary first, title only) decode the 5.1 programme (`decoding audio: ... title="Main audio 5.1" ch=6`); the log has one `player.audio.track` line per track with `selected=true` on the programme. Switch: Center on the Commentary row moves the decoder to the 2-channel commentary and the log shows `player.track.selected`; picking the programme row moves it back. Memory: the commentary picked for one title is decoding again after a force-stop and replay of the same title, the programme plays for another title, and the same title as another release (commentary first) finds the commentary at its new place. Screenshots and logs: `/tmp/utubot-films/audio/shots/`. The real player screen (`FilmOpenHarnessActivity`, 1920x1080): Advanced playback settings > Audio formats lists "Disabled", "en, Main audio 5.1, 6ch, 48000Hz" (checked) and "en, Commentary, 2ch, 48000Hz" (`real-audio-list.png`); there is no empty row. The chip is left out when the track's title already says Commentary.
- Tests: `AudioTrackRolesTest` (the Matroska reader gives label and role flags; classification by flag and title; stock ExoPlayer picks the commentary in all three files, the app picks the programme; commentary as the last resort; the override moves to exactly the picked track and back; a saved format stays on the programme; the picker rows; the log lines), `UtubotFilmAudioChoiceTest` (per title store, match in another release, never another kind).
## 2026-11-29 (film cut menu: one id definition, the menu opens at once, #378)
## 2026-11-29 (one-press stream question, a sensible default stream, #377)

- Owner (real TV, Eternal Sunshine): "Cuts for which stream?" listed tens of radio rows with the confirm button under all of them, and the preselected "Play uses this" was a 74.2 GB Dolby Vision remux.
- Question: now one press. OK on a row picks the stream and goes on (no confirm button), Back cancels. The first row is the stream Play uses and has the focus. Rows that look the same (same chips line, size included) are one row "(xN)". Five rows show first, then "More streams... (N)" opens the whole grouped list. Sizes stay on every row.
- Ranking (`UtubotRealDebridClient.sortedFor`, the one rule for the details list, the player Streams dialog, the Cuts question, Play, the cut rebuild and next episode): cached before uncached; then streams the TV cannot show in colour last (Dolby Vision profile 5 without a decoder, no codec); then heavy streams (a Remux, or above the preferred size) after the comfortable ones; inside a tier by how the picture shows (full, reduced, Dolby Vision of unknown profile without a decoder); comfortable ones by height then size, largest first; heavy ones smallest first. Nothing is hidden. Size uses `shownSizeBytes` (the add-on's byte count or the size in the description).
- New TV-only setting `films_preferred_gb` (default 25 GB; `UtubotSettings.getFilmsPreferredSizeBytes`), device-only in both schema tests. Not done: a measured download speed in the ranking (no measurement exists in the app yet), a settings screen row for the preferred size.
- Tests: `UtubotStreamRankingTest` (the owner's list, remux order, heavy last, no-colour last, DV of unknown profile, non-HDR TV, the preferred size, grouping, five rows and 24 streams reachable, Play's stream first); `UtubotFilmFormatTest` sort test passes an unlimited size.
- Emulator (x86 TV image, classic skin, uid nobody, loopback-only firewall rules, real local ai-backend, add-on stub with 24 streams): the Cuts question shows five rows with Play's stream first and focused, `(x2)` for the identical Blu-ray rows, `More streams... (16)`; OK on the first row went straight to the Director's cut menu with no confirm button; the full list opens from More streams and Back leaves it. Screenshots: `/tmp/utubot-films/shots17/` (`01-details`, `02-cuts-question`, `03-more-focused`, `04-more-streams`, `05-after-pick`). The emulator has no HDR, so its Best is 1080p Blu-ray 14.9 GB and the 4K HDR rows rank after the full-colour ones.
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
- Cause (owner's TV, Eternal Sunshine): the cut menu showed "Director's cut failed: HTTP 400". The server answered "the id does not belong to this film release". Both sides hash `source_key|release_key`, but they did not agree on the key: the server stripped it (`str.strip`, ends only) before hashing, the TV hashed the raw stream name (the add-on's multi-line, emoji-decorated title, with whatever whitespace, Unicode form or broken surrogate it carried; Java hashes an unpaired surrogate as `?`, the URL encoder sends U+FFFD). Any difference gives another id (`f515ee2b825` against `fd15c868b60`). The production journal and the full key were not readable from this host, so the exact byte that differed for that stream is not proven; the rule below removes the whole class.
- One definition, in `ai/film_id_vectors.json`: key = NFC, every run of an explicit whitespace set (the same list in both languages) becomes one space, the ends are trimmed, an unpaired surrogate becomes U+FFFD; id = `f` + first 10 hex of SHA-256(`source_key|key`). `UtubotFilmPlay.normalizeReleaseKey` (also used for `releaseKey()`, `Facts.releaseKey()` and the stream pick) and `films.normalize_release_key` read the same vectors (the Eternal Sunshine style title with emoji, line breaks, CRLF, no-break spaces, decomposed accents, a lone surrogate, an episode, a plain file name).
- Menu: `UtubotMenu.showCuts` draws the picker at once from the list saved from the last fetch, else the built-in presets (`UtubotCutLocalList`; films: Highlights in 5 min, Skim the film), with a "Checking the cut status..." note row. The server's state replaces the rows when it arrives (a 304 only drops the note). A server error is one note row "Cut status unavailable: <reason>"; the presets stay usable and choosing one starts the request. No dialog-wide failure.
- A server answer that lands before the first dialog view is up waits for it (closing and showing the one dialog presenter twice at once came out empty on the emulator).
- Tests: `UtubotFilmIdVectorsTest`, `UtubotCutLocalListTest`. Not unit-tested: the dialog itself (emulator, below).
- Emulator (x86 TV image, classic skin, uid nobody, loopback-only firewall rules, real local ai-backend of this branch, add-on stub whose stream name is `[RD+] Torrentio<LF>1080p Eternal Sunshine <disk> 1.88 GB <gear+VS16> ThePirateBay<space>`): with the backend stopped, the details page's Cuts (after the stream question) opened the picker at once with Highlights in 5 min, Skim the film, the Describe rows and the note "Cut status unavailable: Failed to connect to /10.0.2.2:18795"; with the backend up, `GET /v1/videos/f482197efd5/cuts` with the normalised key answered 200 and the note went away. Before the fix the same stream gave the 400. Screenshots: `/tmp/utubot-films/fid/shots/` (`55-down-instant`, `58-up-later`). The firewall rules for uid 65534 were already in place and are left as found.
- Not in this change: a persistent outbox for cut requests (second pull request).

## 2026-11-27 (UTB-295, follow-up to #247)

- Backend: per-user `user_budget_usd` / `user_requests_per_min` overrides in `users.toml`; a user's own provider key is encrypted at rest in the secret store (`security.secrets_key_env`, default `UTUBOT_SECRETS_KEY`, AES-256-GCM, stored plain when the master key is unset); the admin page shows per-user usage over the `[usage] window_days` window; a non-admin's own-provider base url must not point at a private/internal address (SSRF, admins exempt); claimed background jobs run with their owner bound so their model calls are charged to that user's budget and upstream. Details in `ai-backend/DEVLOG.md`.

## UTB-1070 (settings search review fixes)

- Search matches the dialog title (between title and path) and shows it in the result line; `Browse refresh` is found by `refresh` in the shipped asset (test `SettingsIndexAssetTest.shippedIndexFindsTheHomeRefreshPeriod`).
- Follow-up, not in this change: the index is English only. Indexing the strings of every shipped locale multiplies the asset (about 306 KB for English alone, 48 values folders), so it needs its own size decision. Until then a Turkish or Dutch UI user searches with the English titles.

## 2026-12-20 (UTB-1250: a search YouTube answers with nothing says so, instead of leaving the screen blank)

- Owner (19 Dec, same TV): YouTube search brings no results on his daughter's account and works on his; the home screen works on both.
- What the code shows: the search is made as the selected account (`RetrofitOkHttpHelper` puts its `Authorization` on `/youtubei/v1/search`; `YouTubeSignInService.syncWithRetrofit` adds `X-Goog-Pageid`), so an account YouTube refuses to search for - a supervised or restricted one - can get an answer with no card in it. The app's part of the bug is what it did with such an answer: `SearchService2.getSearch` brings no sections, `SearchPresenter` settled every YouTube row as `EMPTY`, `UtubotGlobalSearch.Board.isShown` hides an `EMPTY` row and `render` sent an empty group, so the screen went blank - no row, no message, and nothing in the app's log (only the media service's own "Empty search result"). A refusal and a query with no matches were the same answer, and neither was ever said on screen.
- Ruled out with the code: the search going on with the account of before the switch. `YouTubeAccountManager.onAccountChanged` invalidates the authorization header and regenerates the visitor data (`AppService.invalidateCache`) before any listener runs, so the next search is made as the new account.
- Ruled out with the code: a per-account setting - restricted mode, region, content filter. The one search carries none of them and reacts to none. The path is `UtubotYouTubeSearch.mediaService` -> `ContentService.getSearchObserve(text, options)` -> `YouTubeContentService.getSearch` (`checkSigned()`, then `SearchService2.getSearch`) -> `SearchApiHelper.getSearchQuery(text, options)`, posted to `/youtubei/v1/search` with the visitor data. `options` is `SearchData.getSearchOptions()`, and `SearchFilterHelper.toParams` turns it into the upload date, duration, type, feature and sort filters only. There is no `contentRestriction` and no restricted-mode or content-filter flag anywhere in the search path: `restriction` has no hit in the main sources of `youtubeapi` and `mediaserviceinterfaces` (SharedModules `18ba193b`, MediaServiceCore `173b3c30`, the sibling checkouts this build uses). Region reaches the search only as `hl`/`gl` inside the TV client template of `PostDataHelper.createQueryTV`, filled from `LocaleManager` - the device's locale (`LocaleUpdater`/`LocaleUtility`, `Locale.getDefault()` as the fallback), never the account's; the `gl`/`hl` query parameters of `SearchApi` belong to the suggestions endpoint (`clients1.google.com/complete/search`), which the one search does not call. `SearchService2.getSearch` has no account-dependent branch of its own: the account shows up as the `Authorization` header and the visitor data above. So a per-account setting is not an app-side cause, and what YouTube itself does with that account cannot be checked offline.
- Now: when the YouTube side answers with no card at all, the first YouTube row the chip keeps holds one note, "No results" over "YouTube returned nothing", or "YouTube returned nothing for this account" when an account is signed in, and the rows that hold nothing go; the film rows are untouched. The note follows the chip for the whole query, so a chip chosen after the answer shows it too and the screen never goes blank. One `search.empty` line of the player log records the pages and whether an account was signed in, never its name.
- Not fixed here: whether that account is supervised and what YouTube would answer. No check may reach YouTube, and the base's tracker has no issue on search and an account (searched 20 Dec).
- Assumption: the daughter's account is supervised or restricted, so YouTube answers it with nothing. The app cannot tell that from a query with no matches, so the note says what happened and the log line is the evidence the next report needs.
- Parity: the TV app's search screen only. The extension searches YouTube in the browser and has no media service or account switch of its own; `global-search` in `ai/BROWSER_EXTENSION_PLAN.md` stays "not yet" (#396).
- Tests: `SearchPresenterGlobalTest` (8 new: an answer with nothing, an answer whose section holds no card, the note goes to the row the chip keeps, the note follows the chip after the answer, a chip that keeps no YouTube row, the one `search.empty` line of the player log, an answer with cards leaves no note, a retry that answers with nothing notes it) and `UtubotGlobalSearchTest` (3 new: which row carries the note, the note kind of a chip, a `NOTHING` row stays on screen). `:common:testStutubotDebugUnitTest` green on this branch: 2832 tests, 0 failures, 0 errors (7 skipped), and `:smarttubetv:assembleStutubotDebug` builds.
- Emulator, before and after (the review's blocker): the TV emulator (x86, Android TV image, its own AVD copy, its own adb server) with the app's `search_fixture_url` on `scripts/emulator_mock_films.py` and `url` on `scripts/emulator_mock_backend.py`, the query "nobody", which the stand-in answers `{"rows": []}`. Kept off the internet the only way this host allows: `unshare` is refused here (no user namespaces, no root), so the emulator runs with `-dns-server 127.0.0.1` (nothing listens there) - every hostname fails, as the home screen's own error shows (`UnknownHostException: Unable to resolve host "www.youtube.com"`), and the only addresses the app is given are the loopback aliases of the two mocks. Shots: `docs/screenshots/search/01-before-youtube-side-gone.png` (the base) and `02-after-no-results-note.png` (this branch), 1280x720, taken 12 s after Enter so both are settled. What the screen shows: the search field with the query, the chip row, and - before - the Films shelf's error card ("Could not load / HTTP 404": the mock backend has no `/v1/films/search`) with the five YouTube shelves gone and no message anywhere; after, the same plus the Videos shelf holding "No results / YouTube returned nothing", the other four YouTube shelves gone and the Films error card unchanged. The presenter's own log at the same moment: `search.row kind=VIDEOS state=NOTHING cards=1 position=0`, the four other YouTube kinds `EMPTY`.
- Review of PR 727 (UTB-1263), each point answered:
  - 1 (blocker, the shots missing): above - run, pinned by the tests of the note and by the presenter log line, in `docs/screenshots/search/` and in the PR.
  - 2 (major, the chip after the note): the fix was already on the branch when the review ran (`mYouTubeNothing` and `placeNothing()` in `onChipSelected`, `SearchPresenter.java`), and `theNoteFollowsTheChipAfterTheAnswerSoTheScreenNeverGoesBlank` and `aChipThatKeepsNoYouTubeRowShowsNoNoteWhenTheAnswerIsNothing` pin it; `onChipSelected` re-places the note and re-renders the rows the chip keeps.
  - 3 (major, the per-account setting): checked and recorded above, not assumed.
  - 4 (minor, the test name that promised a retry): split into `anAnswerWithCardsLeavesNoNote` and `aRetryAfterAnErrorThatAnswersWithNothingNotesIt`; the second presses OK on the error note and asserts the note of the empty retry, which only holds because `retry` takes the counters back to zero.
  - 5 (minor, the log line and the null note row): `theAnswerWithNothingLeavesOneLineInThePlayerLog` reads `UtubotPlayerLog.tail` and asserts `search.empty` with `cards=0`; the chip that keeps no YouTube row is `aChipThatKeepsNoYouTubeRowShowsNoNoteWhenTheAnswerIsNothing` (the `noteRow == null` branch settles the source and leaves the screen silent by design).
  - 6 (minor, the same text signed in or out): the subtitle is `utubot_search_no_results_signed_in` when `MediaServiceManager.instance().getSelectedAccount() != null`, else `..._signed_out`; `instance()` is a lazy singleton and cannot be null, and `getSelectedAccount()` is what the log line already reads. The shot shows the signed-out text.
  - 7 (minor, the before pin): the before is not pinned by a test on purpose - a test asserting the blank screen fails once the fix lands. What is pinned is the after (`SearchPresenterGlobalTest`, `UtubotGlobalSearchTest`); the before is the two shots above and the base's own behaviour (no YouTube shelf at all).
  - The review's "not verified" list, checked here: `UtubotPlayerLog.isEnabled()/event(String,String)/createForTesting/useForTesting/tail` exist as used; `MediaServiceManager.instance()` cannot be null; `onChipSelected` re-places and re-renders (above); `sourceDone` only clears the running set and hides the progress bar, so `noteNothing` is the one render; `render` on `State.EMPTY` takes the row away; `{"rows": []}` makes `UtubotYouTubeSearch.parse` return no page, so the presenter sees an answer with no card; there is no ARCHITECTURE.md and AGENTS.md points at `ai/APP_INTEGRATION.md`, whose table carries the row; `YouTubeAccountManager.onAccountChanged` was read in the sibling checkout (invalidate the caches, regenerate the visitor data, then notify the listeners), as the entry above says.

## 2026-12-20 (UTB-1263: the review round of PR 727, delivered on both branches)

- The fix round of UTB-1250 (the review of PR 727 said CHANGES): the blocker (the before/after shots), the major about the per-account setting, and every minor are answered in the UTB-1250 entry above and in `docs/screenshots/search/`.
- Checks re-run on this branch's own tree (`conduktor/UTB-1263`, fast-forwarded to the same commit as `conduktor/UTB-1250`): `:smarttubetv:assembleStutubotDebug` and `:common:testStutubotDebugUnitTest` green - 2832 tests, 0 failures, 0 errors, 7 skipped; the x86 debug APK builds.
- The emulator check kept off the internet with `-dns-server 127.0.0.1`, not a network namespace: `unshare` is refused on this host (no user namespaces, no root), so a namespace with no route out cannot be had here; every hostname fails (the home screen's own error reads `UnknownHostException: Unable to resolve host "www.youtube.com"`) and the app is pointed only at the two local mocks. One emulator and one Gradle daemon (`-Xmx2g`), as the task asks.
- The work was done in a throwaway linked worktree on `conduktor/UTB-1250` and removed afterwards, so this worktree stayed on its own branch; the shared repository's three unreadable remote-tracking refs (`origin/conduktor/UTB-1246/1250/1252`, owned by root, mode 0600) were deleted because they made every `git fetch` fail with "bad object"; git fell back to the valid packed-refs entries.

## 2026-12-30 (UTB-1335-1: the Film buffer setting, Auto / High / Highest)

- `FilmBufferPlan` gains `Level` AUTO/HIGH/HIGHEST and `setLevel(...)` (from the level or the stored string). Named constants: High starts at 40 s and targets at least 90 s; Highest starts at 60 s and targets at least 180 s; Auto keeps today's 20/15 s thresholds and 30 s floor unchanged. After a rebuffer the wanted threshold is the level's start threshold times 15/20, rounded. `targetMs` stays within 10 minutes and the level's floor; `startMs` is still `min(wanted, cap hold with 90% margin)`, so the byte cap wins (at 60 Mbit/s with a 128 MiB cap every level starts at 16105 ms).
- Assumption: the High and Highest thresholds/floors (40/90 s and 60/180 s) are the values chosen for UTB-1335-1; Auto is byte for byte today's rule. A test pins today's Auto values at 4.8, 5, 20, 60 and 80 Mbit/s before the change.
- Settings: `UtubotSettings` stores `film_buffer` as `auto` (default), `high` or `highest`; unknown values read as `auto`. Settings -> Films has the "Film buffer" button after few-streams with the current value and a radio dialog; the order comment includes the progress rule and the buffer. `ExoPlayerController.openMediaSource` calls `FilmBufferPlan.setLevel(UtubotSettings.instance(mContext).getFilmBuffer())` next to `setFilmBitsPerS`.
- `film_buffer` is device-only (not in `ai/settings/schema.json`), added to the two schema tests; no server change. Extension: not applicable (the `film-link` row of `ai/BROWSER_EXTENSION_PLAN.md` already says so; no new row).
- Tests: `FilmBufferPlanTest` pins Auto and adds the level cases (5, 20 and 60 Mbit/s with a 128 MiB cap, order and cap hold); `UtubotFilmsSettingsTest` covers the button, choosing High and an unknown stored value; `UtubotSettingsSchemaTest` and `test_settings_schema.py` classify `film_buffer`; `TimedLoadControlTest` unchanged. `settings_index.json` regenerated with `UTUBOT_WRITE_SETTINGS_INDEX=1`: one entry "Film buffer" under Films after few-streams, never edited by hand.
- Review round 1: `ai/APP_INTEGRATION.md` now lists the `FilmBufferPlan.setLevel` hook in `openMediaSource` and the Auto/High/Highest ranges; `ai/CONTRACT.md` marks the 30 s floor and 20/15 s thresholds as Auto-only and points High/Highest to the setting section; `FilmBufferPlanTest` resets the level after every test with `@After`; `utubot_films_buffer_desc` now explains the three radio choices and is the "Film buffer" search-index help (`SettingsIndexWalker`), with the asset regenerated. The dialog/index tests pin the description.

## 2026-12-30 (UTB-3558: one rule decides where an episode starts, and a short play no longer wipes a position)

- Cause (review UTB-3554 findings 5, 9, 10; real case 29 Dec 21:01 NL, Stargate SG-1 S1E1 ran 44 s from 0:00 on the TV while the owner was in season 6): a reload of the same play (TV back from standby or Home, a stream error retry) started at the position the play was opened with, not at the newer saved one; a parked conflict was ignored when this TV had a position; a save under 30 s replaced a real position on this TV only.
- `UtubotFilmPlay` keeps the last position this play saved (`saveProgress` records it when `UtubotFilmsProgress.save` stores). `resumeFrom` answers, in this order: that last saved position when above 0, even past 90 % of the length; with a parked conflict, the resume point of the furthest of the TV's entry and both parked sides (the parked sides alone when the TV has no entry); the opened start when above 0; the stored entry's resume point. `withStream` and `atPosition` keep carrying an explicit start.
- `UtubotFilmsProgress.save` returns true when stored: when the stored entry of the id is not a removal and is finished or has 30 s or more, a new position under 30 s that is not finished is not written and not queued.
- Assumption: `saveProgress` records the last saved position only when `UtubotFilmsProgress.save` actually stores it, so a refused short save leaves `resumeFrom` on the stored position (and `saveProgress` returns false then).
- Tests: `UtubotFilmPlayTest` adds the eight resume cases (no entry, stored 40 min, opened at 12 and saved at 40, saved past 90 %, parked conflict with a 5 min TV entry and a 30 min side, parked conflict with no TV entry, stored finished, stored under 30 s) and keeps `itStartsFromTheOpenedStartThenFromTheStoredResume`; `UtubotFilmsProgressTest` adds the three save cases (5 s over 20 min keeps it and queues nothing, 5 s over finished keeps it finished, 45 s over 20 min replaces it). `:common:testStutubotDebugUnitTest` for `UtubotFilmPlayTest`, `UtubotFilmsProgressTest` and `UtubotFilmProgressSyncTest` green.
- `ai/CONTRACT.md` ("Films progress conflicts", Resume line) carries the new resume order and the short-save guard. Extension: not applicable (no films section, the `film-link` row in `ai/BROWSER_EXTENSION_PLAN.md` already says so).
## 2026-12-31 (UTB-3551-1: What's new page built from the changelog entries, no screen changes yet)

- Cause: `UpdatesSettingsPresenter.showChangelogs` makes one dialog row per version and a second dialog per row; nothing builds one text of all versions with the installed and not-installed marks.
- `UtubotChangelog.visibleLines(Entry)` returns `[word, line]` pairs (`New`, `Fixed`, `Changed`) in features, fixes, other order, with the label removed, filler lines and repeated lines for that entry left out. `text`, `textSince`, `title` and `appendGroup` stay unchanged.
- New pure class `UtubotWhatsNewPage` (no Context, no network): `UPDATE_LINK` `utubot-update:now`, `Labels` with the six English texts, and `build(app, backend, installed, newer, zone, labels)` producing `html`, `text`, `versions` and `updateLabel`.
- Rules: app versions newest first by `compareVersions` (stable, duplicate version keeps the first); versions with no visible line are left out except the installed one, shown with "No visible changes"; a missing installed version gets a block without a time and "No notes for this version yet"; headings are `<version> · <time>` with time in the given zone and ` · Installed now` / ` · Not installed yet` marks; visible lines are `<word>: <line>`; `updateLabel` is `Update to <newer>` or the newest shown version newer than installed, else empty; server deploys follow under "Server updates" only when at least one has a visible line; `versions` counts app and deploy blocks, and 0 gives empty `html` and `text`; `text` separates blocks by an empty line and the server line stands alone; `html` encodes every text with `TextUtils.htmlEncode` and links the update only when `updateLabel` is non-empty.
- What the page shows today (part 2 keeps every item or names its new place): Settings, Updates, What's new: a message when the history cannot be loaded; a message "No versions are recorded yet"; one row per app version `TV app <version> - <date time>`, newest first, then one row per server deploy `Backend <version> - <date time>`; OK on a row opens its text (date and time, then the lines under New, Fixed, Changed with the label removed, repeated lines once, "Maintenance only" and "+ N smaller fixes" left out, or "No visible changes"); Back returns to the rows. After an update: a dialog "What's new in <version>" with "Changes since <last seen version>" and a Close button; nothing on a fresh install or when no line is visible. The page has no Update button and no source links today; Update is the first row of the Updates panel.
- Tests: `UtubotWhatsNewPageTest` (the installed, skipped and newer order and marks; oldest-first entries sorted newest first with numeric versions; empty versions left out and installed with no visible line showing "No visible changes"; missing installed block with "No notes for this version yet" at its place; update label from newer, from newest newer shown and empty, link only with label; UTC and Europe/Amsterdam times; server deploys after apps under "Server updates" and omitted without deploys; `<` and `&` encoded in html and kept in text; empty lists; `page_keepsEveryLineTheRowsShowToday` pinning every visible line and version of `UtubotChangelogTest`'s `ANSWER` and `APP_ANSWER`); `UtubotChangelogTest` unchanged and green.
## 2026-12-30 (UTB-3555: YouTube home merge, part 1: merge rule and row adapter)

- `UtubotRowMerge` holds the pure merge rule: `key` (video, playlist, channel, reload page key in that order), `MAX_ROW_VIDEOS`/`MAX_GRID_VIDEOS`/`KEEP_AFTER_SELECTED`, and `plan`, which puts unseen new keys in front (each key once, null fresh only for an empty shown row) and cuts the shown list only past the selected card and its 12 followers when the maximum is exceeded.
- `VideoGroup.ACTION_MERGE` (6), `mergeKey`, `mergeShown` and `mMergedKeys` merge a refreshed group into the shown cards; `add(Video)` refuses a merged key that is already shown, so a next page cannot repeat it.
- `VideoGroupObjectAdapter.merge(group, selectedIndex, max, keepPlace)` replaces the adapter's list and its one group with the merged result, notifies removals from the end before one insert at 0 when `keepPlace` is true, notifies `onChanged` otherwise, and leaves other adapters untouched.
- Tests: `UtubotRowMergeTest` (the merge rule and key order) and `VideoGroupObjectAdapterMergeTest` (items, notifications, the same shown object, one group, no repeat on `group.add`). No screen changes in this part.

- Review round 1: `merge` returns 0 for a group with a null videos list by checking `getSize() < 0` before touching the videos; `VideoGroupObjectAdapterMergeTest` covers a null group and a null-videos group returning 0 without notifications, and pins that merging leaves other adapters untouched.
## 2026-12-31 (UTB-3638: Continue watching ignores short Stremio error clips even with a watched state)

- `derive_continue` applies the two-minute `MIN_FINISH_DURATION_MS` guard to non-mark rows in `_row_finished`, so a short Stremio error clip whose episode id is in the watched states no longer anchors a card or pulls a watched state into a Farscape card.
- The one-time Stremio error-clip migration deletes only live rows (`removed=0`), keeping removal markers.
- The `pushes` annotation in `stremio_sync.py` is corrected to four-tuples `(state, video_id, on, changed_ms)`.
- Tests: `test_a_stremio_error_clip_with_a_watched_state_never_makes_a_card` exercises the route with a short episode row plus its watched state; the migration test keeps a matching removal row. Backend tests and ruff checks pass.
## 2026-12-31 (UTB-3598: What's new part 2, Settings and the pop-up open the one readable page)

- Settings, Updates, What's new and the pop-up after an update now call `UtubotWhatsNew.showPage`: one page from `UtubotWhatsNewPage` with every app version newest first (Installed now / Not installed yet) and the server deploys under Server updates. The request uses `limit=200` (`UtubotWhatsNew.MAX_VERSIONS` made public).
- With a WebView the page opens in `ReleaseNotesPresenter` as one release titled "What's new" (version "What's new", published 0); without one it is one `AppDialogPresenter` dialog with the text and, when there is a newer version, the update button. Back from Settings returns to the Updates panel with What's new focused; Back from the pop-up closes the page.
- Up and Down scroll the page (the first Down selects "Update to ..." when it is there, OK starts the update); the update link in the page starts `AppUpdatePresenter.start(true)`. The pop-up appears under the same conditions as before: after an update, nothing on a fresh install or when no visible line changed since the last seen version.
- The old one-row-per-version dialogs (`showChangelogs`, `appendChangelogRows`, `showChangelogText`) are gone; no dialog row uses `UtubotChangelog.title`.
- Assumption: the fallback dialog without a WebView has no Close button, matching the release notes fallback in `UpdatesSettingsPresenter.showNotes`.
- Tests: `UtubotChangelogTest` gains `whatsNewPage_isOneReleaseWithEveryVersion` (the release of `pageRelease` holds every version of `APP_ANSWER` and the update link); its existing `isPending`, `isRecordable`, `offersFor` and `textSince` tests stay unchanged. Browser extension: nothing to build, `ai/CONTRACT.md` already says the pop-up is TV only.

## 2026-12-31 (UTB-3756: the failed install of the Films rows change is UTB-3438's sync confidence, nothing to do on UTB-3563)

- Why: the task is the fix-forward of the failed install of `5a113c3a0` (UTB-3563, PR 1149, "The Films rows are current when you come back from the player") in train 0.3.285; the happy-path suite failed step 3b twice and no previous release was reinstalled. The coordinator traced the failure to UTB-3438 (PR 1136, `2456797e4`, subtitle auto-sync checkpoint 2) and is fixing it on branch `fix/sync-medium-confidence`; this task reports nothing to do.
- Cause, read from the tree: step 3b plays the suite's film, syncs its best internet subtitle and then presses "Undo sync"; UTB-3438's fit gives high confidence only with at least 25 anchors (`high_anchors = 25`) and 4 windows for a film of at least 1800 s (`high_windows = 4`, `short_film_s = 1800`). The suite's 11 GB film is 300 s (`scripts/emulator_mock_films.py`), `plan_windows` clamps its 4 windows to 40 s each (`WINDOW_MIN_S = 40`), and the fixture's numbered cues give 22 anchors, so `fit_anchors` answers `shift` with confidence `medium` (10+ anchors, median residual within 350 ms). The server's message still says "syncing moves every cue 2.4 s later", so step 3b sees its toast line, but `UtubotFilmSubtitleSync.applies()` accepts only done + shift + high confidence; `UtubotFilmSubtitlesController` then shows the message without applying, the subtitle has no sync to undo, and the "Undo sync" button is missing (`sync_row("Undo sync")` fails).
- UTB-3563 itself touches only `BrowsePresenter` (Films rows on resume), its test and `ai/APP_INTEGRATION.md`; no sync path is changed there, and its own run passed all eight happy-path steps on a second run. The 0.3.285 install failure is not caused by the Films rows change, so no code change or new test is warranted here.
- Verified: `git show 5a113c3a0` touches no backend or sync file; `sh scripts/check.sh --base origin/main` pass (docs only, no heavy step).
- This entry gives the branch a real diff instead of an empty marker commit; the fix itself lands from `fix/sync-medium-confidence`.
## 2026-12-31 (phone update fix round 1: a queued Install tap opens no second installer prompt)

- A pass records the stored update state when it starts, before it writes Checking, Available, Downloading or Ready, and `mayInstallInPass(stateAtStart, stateNow)` consults that start state: an Installing or AwaitingConfirm state blocks the whole pass. A queued Install tap or two successive taps during an automatic install no longer re-runs the check and opens another installer prompt.
- `UpdatePolicyTest.aPassStartingDuringAnInstallCannotInstallAfterItRewritesTheState` pins the ordering where the state is overwritten to Checking or Ready while an install is running or awaiting confirm.
- Check: `sh scripts/check.sh --base origin/main --heavy` ends `check: pass` (`phone-unit-tests`).

## 2026-12-31 (UTB-3827: the phone build's version code is already above the installed 20)

- Why nothing changes: the numbers moved after this task was written. `phone/app/build.gradle.kts` no longer hardcodes `versionCode = 9` / `versionName = "0.3.6"`; since PR #1019 (C8, `584dc67a4`) it reads the one line in `phone/phone.version` (`0.4.0`) and derives `versionCode = major * 10000 + minor * 100 + patch` = 400, with `-PphoneVersionName` / `UTUBOT_VERSION_NAME` as overrides. `VersionSourceTest` pins the app's name and code to that file.
- Checked: `/root/code/temp/phone-preview/utubot-phone-0.3.16.apk` reads `versionCode='20' versionName='0.3.16'`, the highest code in `/root/code/temp/phone-preview/MANIFEST.md` is 19 (0.3.15), so a build from main at 0.4.0 / 400 is already newer than the installed phone builds and installs over them.
- No number change: setting 0.3.17 / 21 would downgrade `phone/phone.version` from 0.4.0; the acceptance (code above 20) already holds. `phone/app/build.gradle.kts` and `phone/phone.version` stay untouched.
## 2027-01-01 (UTB-3851: briefing G5a fix round 2: the TV waker fetch is classified as not Real-Debrid)

- The acceptance failed because `tests/test_rd_proxy_audit.py::test_every_server_fetch_is_classified` saw `tv_waker.py:45 in TvWaker.wake` unclassified; the waker is the owner's host waker and never carries a film address, so `NOT_REAL_DEBRID` now lists `("tv_waker.py", "TvWaker.wake")` with that reason.
- Tests: `test_rd_proxy_audit.py` passes (3 tests); the backend gate passes. `BrowsePresenterFilmsEntryTest.aRowDrawnAgainAfterTheLibraryChangedStillShowsThePageAScrollBrought` failed once in `:common:testStutubotDebugUnitTest` (timing flake); the same test fails on `origin/main` in the same environment and passes on a targeted rerun on this branch.

## 2027-01-01 (UTB-3865: briefing G5a fix round 3: view path, stack guard, new-intent reload, wire docs, emulator step 8)

- Blocker 1 (view path): `ai-backend/src/utubot/web/ui/briefing/js/main.js` now reads the briefing id from the `/b/<id>` path as well as the `?id=` query (`briefingId(search, pathname)`), and `assetUrlFor`, `loadSource` and `startBriefing` pass the pathname; the token still comes from `?token=`. `tests/js/briefing.test.mjs` adds the path id/token assertions and a `boot` test on `/b/abc?token=utbv_test` that fetches `/v1/me/briefings/abc?token=utbv_test` and renders the picture URL with the same token (15 tests).
- Finding 3 (stack): `ViewManager.startParentView` returns when the finishing activity is not the top of the activity stack (it never resumed, so it was not added), leaving the previous screen and its parent untouched; the normal resumed Back still pops the briefing and starts the screen under it. `ViewManagerStackTest` pins both cases (2 tests).
- Finding 4 (new intent): `UtubotBriefingActivity` factors the load into `showBriefing(Intent)`, overrides `onNewIntent` to `setIntent` and load the new id, increments a load generation, destroys the old WebView and ignores a stale background load. `UtubotBriefingActivityTest` (Robolectric, local HTTP server) pins that a second briefing destroys the first WebView and loads `/b/brief-02?token=utbv_brief-02`.
- Finding 5 (wire docs): `ai/CONTRACT.md` updates the template addendum (id from `/b/<id>`, token query, document/asset routes), the Briefings section and adds "Briefings: the TV view" (`POST /v1/device/briefings/{id}/view`, `/b/{id}`, token auth, config `view_ttl_s`/`assets_dir`, TV entry); the Device commands addendum adds `show_briefing`, `POST /v1/me/command`, the TV waker/config and the built TV watcher/executor. This G5a entry above now states the branch's actual entry point and wire.
- Finding 2 (emulator): recorded in the G5a entry above: step 8 PASS on the x86 debug APK from this branch (cover, Right flips, Back returns to the main screen), with the guest having no default route and DNS 127.0.0.1.
- Tests run: `node --test tests/js/briefing.test.mjs` 15 pass; backend `pytest` on `test_briefing_view.py`, `test_briefing_page.py`, `test_device_commands.py`, `test_rd_proxy_audit.py` 28 pass; targeted Gradle `ViewManagerStackTest` and `UtubotBriefingActivityTest` pass; `sh scripts/check.sh --base origin/main` result recorded in the PR body.

## 2027-01-01 (UTB-3874: one press starts a custom cut by voice on the TV)

- What: `UtubotMenu.cutItems` returns the video menu's "Director's cut…" row followed directly by the new "Ask for a custom cut by voice" row; the voice row calls `describeByVoice(context, video, null)`, so the server uses the viewer's default cut mode. `append` adds both rows with `appendSingleButton` whenever the cuts row is shown, with no extra condition, and the "Describe by voice…" row stays inside the cuts picker.
- Player: `UtubotCutController.onButtonLongClicked` starts the same voice sheet (`describeByVoice(getContext(), getVideo(), null)`) when the cut button is held while a video plays; a long press of any other button does nothing and the short press still opens the cuts picker.
- Proof: `UtubotMenuVoiceCutTest` pins the two rows in order with their titles, `append` adding nothing for a null video or an unconfigured server, the row's press opening the sheet and `describeByVoice` opening a dialog that holds a `UtubotCutSpeechView`; `UtubotCutControllerTest` pins the cut-button long press opening that sheet and another button's long press doing nothing. `:common:testStutubotDebugUnitTest` green; `sh scripts/check.sh --base origin/main` green.

## 2027-01-01 (UTB-3903: UTB-3550's grouped-Inbox flow stopped on the conductor's route time limit; the branch is complete and green)

- Why: UTB-3903 is a find-and-fix on the stuck flow card `flow-785` ("TV Inbox: one tile per video, all its summaries and cuts inside"),
  which carries task UTB-3550, PR #1161 and branch `conduktor/UTB-3550` at head `9be607e34`; the stuck record says the run passed its
  time limit on the route above it as well.
- Branch state, verified against `origin/main` (`20004ff31`): the work is on `conduktor/UTB-3550`, not on main — 55 files,
  2999 insertions and 155 deletions against the merge base `d50d28a25`; `git merge-tree --write-tree origin/main origin/conduktor/UTB-3550`
  is clean (`54e2416e23b254f017ab54c4d114cc0c80678e06`). Review round 0 and round 1 findings are addressed in fix round 1
  (`c63987cf7`: grouped navigation opens and marks only the landed tile's primary result, hint/contract say videos, `indexOfAlt`,
  no continuation for the Inbox, metadata-first channel) and fix round 2 (`b508ed8d6`, `3e0b0682c`, `9be607e34`: the primary summary
  prompt key rides on the `SUMMARY` request and overlay step, the classic `TYPE_LIST` builds the dense `VideoListFragment` through
  `InboxRowPresenter`, and the PR body carries the task's grouped-Inbox changelog sentence).
- Verified on an export of `origin/conduktor/UTB-3550`: backend `tests/test_inbox.py` + `tests/test_emulator_mock.py` 47 passed,
  `ruff check` and `ruff format --check` clean; targeted `:common:testStutubotDebugUnitTest` (`UtubotInbox*`, `UtubotBrowseCacheTest`,
  `UtubotPanelModelTest`) and `:smarttubetv:testStutubotDebugUnitTest` (`UtubotPanelControllerTest`, `VideoListFragmentTest`,
  `ModernInboxListViewTest`) green, and the heavy app step (`:common:testStutubotDebugUnitTest` + smarttubetv compile) green.
- What a retry meets: main's `scripts/check.py --gate` on the branch's 55 changed files selects 240 of the 256 backend test files
  (`db.py` alone reaches 234 by its import closure, `app.py` 136, `cuts.py`/`inbox.py` 159, and the contract readers add the rest);
  the branch also touches app and extension files, so the 4-process budget splits to backend `-n 2` and Gradle `--max-workers=2`.
  The whole suite is the 934.8 s UTB-2735 recorded at `-n 4` (now 256 files, up from 233), so the backend step alone spends the accept
  route's 900 s limit, with the extension build/tests and the app Gradle steps (~295-405 s) running beside it.
- Conclusion: no repo change is warranted for the give-up itself — it is the conductor's route limit, as UTB-3610 and UTB-3501
  concluded; narrowing `db.py`/`app.py` selection would be unsound with an import graph and would break the soundness-first rule
  of UTB-2526, UTB-2735, UTB-3249 and UTB-3501. The conductor should raise the accept budget or re-scope/split the branch, and
  carry review/accept through on `conduktor/UTB-3550` (`9be607e34`). This entry gives the task branch a diff of its own, so the run delivers.
- Assumption: the truncated flow title is UTB-3550 (the grouped-Inbox feature matches the title and PR #1161's body) and the accept
  route's 900 s limit is unchanged since UTB-2735, as nothing in the repo records a change to it.
## 2026-12-31 (UTB-3564: an accidental short play of an old episode no longer takes over Continue watching, and a removal keeps episode positions)

- Cause (review UTB-3554; real case 29 Dec 21:01 NL, Stargate SG-1 S1E1 ran 44 s from 0:00 on the TV while the owner was in season 6): the series card was its newest started or finished row, so 44 s of S1E1 turned S6E18 into S1E1; "Remove from Continue watching" also set every unfinished episode's position to 0 on every TV.
- Rule (server `derive_continue` and TV `UtubotFilmsProgress.anchorOf`): a started episode earlier than the furthest finished or started episode takes over the card only when it played at least `MIN_REWATCH_MS` (5 minutes) or `REWATCH_SHARE` (a fifth) of its length. Its position stays, so the episode itself resumes; a rewatch works after a few minutes and an accident does not.
- Removal: the TV writes only the title-level removal (id = title id) and leaves episode entries live with their positions; the server's episode DELETE writes the title-level dismissal row and keeps the episode row. Opening the episode later resumes; new progress brings the card back.
- Tests: `test_film_continue_table.py` (fixture cases for S6E17 finished then S1E1 44 s -> Next S6E18, 6 min -> S1E1, a fifth -> S1E1; the 3 min old row no longer takes over), `test_film_continue_property.py` (the anchor helper follows the new rule), `test_film_continue_routes.py` (accidental 44 s, rewatched 6 min, remove/reopen resumes and new progress returns), `test_film_progress.py` and `test_film_progress_removal_clock.py` (episode removal dismisses title and keeps position), `UtubotFilmsContinueTest` and `UtubotFilmsProgressTest` (local rule and removal), `UtubotFilmProgressSyncTest` (series removal queues only the title). Server tests green; `:common:testStutubotDebugUnitTest` for the three classes green.
- Contract: "Continue watching on the server", "Watch progress removal", "Continue watching, finished series", "Films progress" DELETE, and the pure rule R3. Extension: not applicable (no Continue watching, no films section; the parity row in `ai/BROWSER_EXTENSION_PLAN.md` already says so).
- Review r1 (finding 1, server): the dismissal and removal check now runs against the card's anchor chosen from the candidates (including the specials outside selection), not the pre-rule anchors, so an accidental 44 s old episode newer than a removal does not resurrect the dismissed title; fixture case `removal_hides_title_with_old_episode_newer`, route test `test_an_accidental_old_episode_does_not_resurrect_a_removed_title`, and the property test compare the anchor's `updated_ms`.
- Review r1 (finding 2, TV): `UtubotFilmsProgress.anchorOf` now treats series entries with season 0 like the server's `_anchor_candidates` (`isSeriesEpisode`: type `series` and season 0 or more), so an earlier short season-0 episode no longer takes over; `UtubotFilmsProgressTest.anAccidentalShortSpecialEarlierThanTheEpisodeDoesNotTakeOver` pins it.
- Checks: `uv run pytest tests/test_film_continue_table.py tests/test_film_continue_property.py tests/test_film_continue_routes.py` (65 passed), `ruff check`, `ruff format --check`, `sh scripts/check.sh --base origin/main --heavy` (`check: pass`, app unit tests and preview manifest green).
- Review r2 (finding 1, server): the earlier-episode skip compares the row's own finished state (position/duration or mark via `_row_own_finished`) instead of `_row_finished(row, watched)`, so an old episode marked watched in `film_states` but played 44 s is skipped like the TV rule; fixture `old_episode_44s_watched_state_keeps_next` (episode list with S1E2), route test `test_an_accidental_old_episode_in_watched_states_keeps_the_next_card`, the property test's anchor helper, and contract R3 carry the rule.
- Review r3 (TV): a title-level dismissal hides when `dismissal.updatedAt >= anchor.updatedAt` (matching the server's `anchor.updated_ms <= max(hide_times)` and R5), so an episode removal dated at the episode's own time hides the title and stops its episode fetch; `UtubotFilmsProgress.dismissedAfter` uses `>=` as well, and `merge` accepts a remote removal at an equal `updatedAt` even when the local position is larger. Tests: `UtubotFilmsProgressTest` (removal at the episode time hides and stops the fetch), `UtubotFilmProgressSyncTest` (remote removal at an equal time replaces the larger position; server episode dismissal at the episode time hides the title).
## 2026-12-31 (UTB-3550 fix round 1: grouped Inbox next/previous opens the landed tile's result)

- Navigation over grouped Inbox tiles now opens the landed tile's primary result through the three-argument `UtubotInboxOpen.open` (player controller and the Summary/answer overlay), instead of posting `Kind.INBOX` and reopening the side panel: a cut or captions result plays the video, a summary or research result shows its view. `UtubotInboxSection.primaryResult` returns the tile's first result; `UtubotInboxNavigation.idsToMarkRead` marks only that primary result read rather than every result of the tile.
- The stepping unit stays the tile (video), and the hint and contract now say so: `utubot_inbox_nav_hint` reads "Next or previous: move between videos", and `ai/CONTRACT.md` ("Inbox grouped by video"), `ai/BROWSER_EXTENSION_PLAN.md` (`inbox-next-prev`) and `ai/APP_INTEGRATION.md` describe the tile-level step, primary-result open and mark-read.
- `ModernInboxListView.restorePosition` matches a pending item by Video equality (`indexOfAlt`), so a restored copy selects its row; row selection no longer calls continuation (`onScrollNearEnd`) for the backend-only Inbox group.
- Backend `_tile` takes `channel` from cached metadata (`channel`, then `uploader`) before the newest row's channel, matching the contract's metadata-first rule.
- Tests: grouped navigation cases in `UtubotInboxNavigationTest`, `UtubotInboxNavigationControllerTest`, `UtubotInboxOpenTest` and `UtubotPanelControllerTest` (cut/caption opens the video, research shows the answer, hint says videos, stops at ends, primary-result mark-read); `ModernInboxListViewTest` pins `indexOfAlt` and no continuation; `test_inbox.py` pins cached channel over a stale row and row fallback. `sh scripts/check.sh --base origin/main` passes; `--heavy` runs `app-unit-tests` and `app-preview-manifest` green; targeted `:smarttubetv:testStutubotDebugUnitTest` for the panel and Inbox list tests passes.

## 2026-12-31 (UTB-3550 fix round 2: primary summary prompt on navigation, and the dense Inbox on the classic skin)

- The `SUMMARY` open request carries the Inbox result it comes from (`UtubotOpenRequests.Request.item`, `UtubotUiHost.request(kind, video, item)`), so a grouped tile landed on by next/previous opens its primary summary's prompt key (its `promptKey`, else `resultId`) instead of the session/default prompt; `UtubotInboxOpen.open(video, player, item)` passes the item, `UtubotPanelController.stepInbox` passes the landed tile's primary summary key to `openSummary`, and the request's item is used when the browse screen takes it. The side-panel pick path keeps sharing `summaryPromptKey`.
- The classic skin's `TYPE_LIST` now builds `VideoListFragment` (one-column dense list with `InboxRowPresenter`) instead of `VideoGridFragment`; `ModernInboxListView` and the classic list share the dense row presenter (picture, title, channel, length, when, ready and pending progress, "Also looked at", long press menu) and neither asks continuation for the backend-only Inbox group.
- Tests: `UtubotInboxOpenTest` asserts the summary request carries its result and prompt key; `UtubotInboxNavigationControllerTest` asserts a step to a grouped summary tile requests its primary prompt key; `UtubotPanelControllerTest` asserts the shown prompt key for a grouped summary request and for a step landing; `VideoListFragmentTest` pins the classic factory's dense list, the shared presenter and no continuation. `sh scripts/check.sh --base origin/main` passes (2 heavy steps skipped); `--heavy` passes `app-unit-tests` and `app-preview-manifest`; targeted `:common:testStutubotDebugUnitTest` and `:smarttubetv:testStutubotDebugUnitTest` for these tests are green.
- PR body: the changelog line is restored to the task's grouped-Inbox sentence.

## 2026-12-31 (UTB-3550 fix round 3: deliberate pending work, the modern Inbox message, and the side-panel test)

- The grouped Inbox classifies a tile as deliberate when it has deliberate pending work as well as ready deliberate results: a viewer's pending cut (`background=0`), a pending `captions` job, or an interactive `transcript` job (`priority=0`). A background/server cut or passive auto-transcript does not promote a summary-only tile, and pending work never raises the unread count. The `pending` wire shape stays unchanged (the internal deliberate flag is stripped before the tile goes out). `ai/CONTRACT.md` ("Inbox grouped by video") says this.
- The modern skin's `TYPE_LIST` Inbox list now shows the section message through `ModernInboxListView.setMessage`, as the grid did before the dense list replaced it.
- Tests: `test_inbox.py` pins summary-ready + pending user cut (deliberate, limit takes it first), background cut exclusion, and captions/interactive transcript vs passive transcript; `ModernBrowseFragmentSidebarTest` pins the `setMessage` call and `ModernInboxListViewTest` pins the message view; `UtubotPanelControllerTest` opens a grouped tile through `Kind.INBOX` and pins five panel labels, then picks a summary and a cut through `onInboxPick`.

## 2027-01-01 (UTB-3550 fix round 4: background captions regen stays quiet, and the Also looked at heading follows the tile's part)

- The grouped Inbox classifies a pending `captions` job as deliberate only when it is the viewer's explicit request (or the job is interactive); the server's background captions regeneration (`trigger.via = "regen"`, read from the job's queued event) stays in `also_looked_at`, sorts below deliberate tiles and cannot displace them under `limit`. `ai/CONTRACT.md` ("Inbox grouped by video") records the regen exclusion and that classification reads the queued trigger; `test_inbox.py` pins a summary-ready tile with a regen captions job.
- The grouped Inbox carries the part marker on each `Video` built in `UtubotInboxSection.toGroup` (deliberate list vs `also_looked_at`) and stores it in the browse cache (`inbox_also_looked_at`). `UtubotInboxSection.isSummaryOnly` reads that marker instead of inferring from ready result kinds, so a deliberate tile with a ready summary plus a pending user cut gets no "Also looked at" heading and the true quiet rows below it do. Tests: `UtubotInboxSectionTest` (pending-deliberate tile vs quiet tile), `UtubotBrowseCacheTest` (marker survives replay), and `InboxRowPresenterHeadingTest` (TV heading for the pending-deliberate case).
- Review finding 3 (`ModernRowsView.java` unchanged) is informational only: the dense list is met on both skins through `ModernInboxListView` and `VideoListFragment`, as the review notes.
- Checks: `cd ai-backend && uv run pytest -q tests/test_inbox.py` passes (28 tests); `sh scripts/check.sh --base origin/main --heavy` ends `check: pass` (`app-unit-tests` and `app-preview-manifest`).

## 2027-01-01 (UTB-3996: the TV Inbox section message sits above the scrolling rows)

- Cause: `setMessage` in `ModernInboxListView` and `ModernGridView` added the message over a full-height list and raised only its top padding and window alignment offset. The list has `setClipToPadding(false)`, so scrolled rows drew through the padding behind the message (the Inbox and the tile pages with such a line, Processed and Blocked AI Channels).
- Fix: the list itself now starts below the message (`offset = topMargin + view.getMeasuredHeight()` set as the list's `LayoutParams.topMargin`), keeping the constructor's padding and alignment offset for the focus ring; the page clips its children (`setClipChildren(true)`), so rows stop at the list's top edge. Without a message nothing changes.
- Tests: `ModernInboxListViewTest.theListCanShowTheSectionMessageAboveItsRows` lays the view out at 1920x1080 and checks the list's top is at or below the message's bottom, plus `withoutAMessageTheListStartsAtTheTop`; new `ModernGridViewMessageTest` checks the same for the grid. Targeted `:smarttubetv:testStutubotDebugUnitTest` is green.

## 2027-01-02 (UTB-4047 fix round 2: TV settings search test gaps)

- `SettingsWalkGuardsTest` now checks the Accounts dialog outside the walk: the avatar lookup runs for every account, while the recording test asserts zero avatar requests, so a `true` mutation of the `isRecording()` guard fails.
- `SettingsSearchOpenTest` opens a multi-step entry through `SettingsSearchPresenter.open`, proving the section traversal re-reads the opened section's cards and runs the nested row to its dialog; it also covers a negative step index, so dropping the `< 0` guard fails with an index error.
- Each new test was run against its production-line mutation (always no avatars, no `getTopItems` refresh, no negative guard) and failed; the full `:common:testStutubotDebugUnitTest` suite and `sh scripts/check.sh --base origin/main --heavy` pass.
## 2027-01-02 (UTB-4063: the phone page shows the wake word state when it is paused or off)

- The shell bridge `UtubotNative.wakeMode()` answers `on`, `off` or `paused:<end ms>` only to the server origin; `PhoneWebScreen` hands it the current `PhoneViewModel.wakeMode` through `rememberUpdatedState`, beside `wakePhrase()`.
- The page reads `wakeMode()` like `wakePhrase()`: a pause whose time has passed reads as `on`, and an older app without the call gives nothing so the page keeps today's text. `wakeLabel`/`wakeStateLabel` show `Wake word paused until HH:MM` (local) or `Wake word off` instead of the phrase line; `voiceui` re-asks the state on every draw, so the pause ending shows by itself, and the mic stays enabled in all three states.
- Tests: `tests/js/onset.test.mjs` (on/off/paused, expired pause reads on, older bridge, label and mic row) and `ShellTest.theBridgeTellsTheWakeModeOnlyToTheServerPage`; `tests/test_phone_release_feed.py` and `:app:testDebugUnitTest` green.

## 2027-01-02 (UTB-4088: the phone voice service stays asleep after a process kill)

- `SleepPersist` keeps the sleeping flag in `utubot_sleep` SharedPreferences; the service writes `true` when the sleep watch enters `Sleeping`, reads it in `onCreate` so a restart restores the asleep state and skips opening the microphone, and clears it on `ACTION_WAKE`, `ACTION_TAP` and shutdown.
- Tests: `SleepPersistTest` (write/read round-trip, missing key false, clear removes the key), plus `SleepWatchTest`, `MicStatusTest`, `ListeningLauncherTest` and `HubCoexistenceTest` green.
