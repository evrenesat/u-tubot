# Generated transitions between kept scenes (plan)

Status: draft 1, 2026-12-18, from the refine of #89 (big idea, plan route). Nothing is implemented:
the cut document already carries an optional `transitions` field and every client ignores it; there
is no generator, no asset store, no route that serves a clip and no player path that could play one.
Waits for the owner's review of the three open items in Part 1.
Scope: what #89 asks for — a short asset that bridges the jump between two kept scenes of a
director's cut and plays seamlessly. Quick and Watched cuts, the film path and the cut data model
are in place and are not rebuilt here.
Related: #89 (this plan's issue), #88 and `ai/STREMIO_CUTS_PLAN.md` (branch `conduktor/UTB-962`,
unmerged: the Stremio delivery, where a rendered seam is a stitched stream), #91 (seamless playback
PoC, parked by the owner on 24 Nov), `ai/CUT_MODES_PLAN.md` §2.13 (the data model, implemented),
`ai/FILM_CUTS_PLAN.md` §2.7 (seams and skip notes, draft), `ai/ENGINE_CLAIM_CONTRACT.md` (the
owner's engine claim, frozen and unimplemented), `ai/CONTRACT.md` ("Director's cuts").

---

# Part 1: owner plan

## What was asked, and what is already true

#89 says "coming later, plan for it now": when a cut removes material the jump between two kept
scenes can feel abrupt, and the owner's video generator engine (ComfyUI on the Mac Studio) should
make short bridges — effects, or simple generated clips. The binding part of the issue is the data
model, and that part is done:

- The cut document carries an optional `transitions` array, at most one entry per boundary, with
  `after_part`, `type`, `duration_ms`, `asset{ref, sha256?}`, `engine`, `engine_version` and
  `status` (`none|pending|ready|failed`) — `ai-backend/src/utubot/cuts.py:1386,1412-1413`, frozen
  in `ai/CONTRACT.md:747-750` and specified in `ai/CUT_MODES_PLAN.md:586-593`. It lives in the
  stored JSON, so no column is needed and `CUT_DOC_VERSION` stays 1 (`cuts.py:127`); the TV parser
  ignores it, and a test proves it (`UtubotCutsParserTest.java:57-79`).
- Cuts ship: Quick and Watched modes, films and episodes, the dimmed seek bar, "Skipped 1:20" with
  Back, and a film disk cache that downloads the kept parts first (`FilmCache.java:153-167`).

What does not exist, and is the whole of the remaining work:

- **No generator.** Nothing in this tree mentions ComfyUI or any video model. The owner's engines
  serve text, vision, speech-to-text and speech-out (`ai-backend/scripts/cut_bench.py:57-61`:
  `xtx-strata`, `mac-omlx`, `mac-ds4`). The only trace of a video engine is the claim contract's
  refusal reason `other_mode` — "The engine is in another mode, such as video mode; only the owner
  leaves it by hand" (`ai/ENGINE_CLAIM_CONTRACT.md:141`) — and the claim client itself is not
  implemented (`engine_claim` appears nowhere in `ai-backend/src`).
- **No asset store and no route that serves one.** The media archive is keyed by `(video_id,
  sha256)` and returns one entry per video and kind (`media_archive.py:39-40,106-133`); nothing
  serves a generated file to a player today (the precedents are a studio JPEG,
  `studioroutes.py:158-166`, and research speech, `research_routes.py:138-145`).
- **No way to play one.** A cut is applied as seeks on the single ExoPlayer source
  (`UtubotCutController.java:798-827` → `skipTo` `:1002-1016` → `setPositionMs` `:1013`). Nothing
  in the app prepares a second video item inside playback: `ConcatenatingMediaSource` is commented
  out (`ExoMediaSourceFactory.java:115`) and `MergingMediaSource` merges parallel tracks, used for
  captions and film subtitles (`ExoPlayerController.java:554,609-618`). The backend can probe,
  extract and cut frames with ffmpeg (`watch/ffmpeg.py:67-95,231-255`) but never encodes,
  concatenates or cross-fades.
- **#91 already describes the one cheap shape**: a server-built stitched stream whose "short edge
  pieces [are] re-encoded, short audio fades" — the film and Stremio path, parked by the owner.

## What changes for you

- A cut that removes a long stretch can carry a short bridge at each boundary: first a dip or a
  dissolve between the two scenes, later a few seconds of generated picture. When a bridge is ready
  the player shows it instead of a hard jump; when it is not, the cut skips exactly as today.
- Bridges are made in the background on your own machine, one at a time, and a failed render leaves
  the cut usable. You can ask for one from the cut sheet, or let the cuts you watch get them.
- Nothing changes for a cut without bridges, and nothing changes on a client that cannot show one.

## What "done" looks like (version 1)

1. A ready cut lists at most one bridge per boundary, with its state visible in the cut sheet and
   on the TV (pending, ready, failed).
2. With the player's switch on, a boundary whose bridge is ready plays it and the two scenes read as
   one; with the switch off, or no asset, the jump is today's, unchanged.
3. The asset is rendered on your own engine or by ffmpeg on the server, stored behind an opaque
   reference (never a URL with a token), bounded in size and age, and removed with the cut.
4. Every current test stays green: a cut without `transitions`, and the parser that ignores it, are
   pinned by tests today (`UtubotCutsParserTest.java:57-79`, `tests/test_cuts.py:334-360`).
5. The TV app and the extension agree, or the parity row below says why one side cannot.

## Decided by owner rules (cite the rule)

- **Your own engines; a paid or cloud render is never the default.** Rule: #355 (director's cuts
  "must run on his own inference engines", "not pay for them with Lithos cloud credits") and the
  owner rule of `ai-backend/fixtures/cuts/CHOICE-2026-11-29.md:3-5` ("Cloud stays available only as
  an explicit choice for one request … Nothing falls back to the cloud silently"); the same rule
  keeps pictures local (`ai/CUT_MODES_PLAN.md:35`). So the issue's "paid/cloud generation possibly
  at first for speed" is an explicit per-request choice, recorded like a cloud cut is today.
- **The asset is an opaque server-side reference, never a URL with a token; a client that cannot
  show transitions skips as today.** Rule: #89's own "Implication today" paragraph and
  `ai/CUT_MODES_PLAN.md:590`; implemented (`ai/CONTRACT.md:747-750`).
- **No database change may break the slot, and the cut document version stays 1.** Rule: #89's
  "Every database change to cuts keeps this field in mind".
- **The TV app and the extension get it together, or the parity matrix row says why one cannot.**
  Rule: AGENTS.md "Two clients, one feature set".
- **Tests, CI and emulator checks never contact YouTube, the engine or any paid service.** Rule:
  AGENTS.md; a render is exercised with `utubot media import` and local fixtures, the player with
  `scripts/emulator_mock_backend.py`.
- **No host, token or key is baked into the tree.** Rule: AGENTS.md.

## Still open (say why no rule covers it)

1. **When to build.** The issue sits in the owner's backlog and says "coming later"; this plan is
   ready from checkpoint 0 whenever he says so.
   Why no rule covers this: backlog is the owner's own priority marker, and no standing rule says
   when parked work resumes.
2. **What "seamless" means in version 1.** Three shapes, with very different costs.
   (A) A still dissolve over the seek: the server grabs the two boundary frames and the client
   cross-fades them while the video is paused — no engine, works on both clients, and it is the
   "effects" the issue already allows.
   (B) A generated clip played as an interstitial: a second player surface, a visible switch, new
   plumbing on both clients, and only worth it once (A) is measured.
   (C) A stitched stream on the film path only: #91's shape, where a rendered seam is cheap, and
   nothing at all for the YouTube player.
   Recommended: (A) now; (B) as checkpoint 5, gated on open item 3; (C) belongs to #88 and #91 and
   is not built here.
   Why no rule covers this: no rule picks the shape, and it decides what the owner sees and what
   his engine is asked to render.
3. **May a render claim the engine while it is in video mode, and who switches it.** The claim
   contract says that mode is left only by hand by the owner, and the claim client is not built.
   Why no rule covers this: no rule says whether the backend may ask for the engine's video mode or
   must wait for the owner to switch it.

---

# Part 2: agent plan

## 1. Facts checked (read-only, 2026-12-18, `main` at `c1368e2e2`)

- **The slot exists and nothing fills it.** `cut_document(..., transitions=None)`
  (`ai-backend/src/utubot/cuts.py:1373-1414`) writes the field only when a caller passes it
  (`:1412-1413`); no caller does — quick `cuts.py:3593`, film carry-over `cuts.py:2983`, watched
  `watch/service.py:535`. The only writer is the test `tests/test_cuts.py:334-360`. Nothing
  validates the list and no code reads it.
- **The clients ignore it on purpose.** `UtubotParser.parseCut` (`UtubotParser.java:552-580`) reads
  `parts` and `skip_ranges_ms` only; `UtubotModels.Cut` (`UtubotModels.java:536-552`) has no
  transitions field; `UtubotCutsParserTest.java:57-79` feeds one and asserts the cut parses as
  today. The web UI reads parts only (`web/ui/js/pages/cuts.js:176-189`, `studio.js:230-242`).
- **A cut is seeks on one source.** `UtubotCutController.tick` (`:798-827`) asks
  `UtubotCutSkipper.onPosition` (`UtubotCutSkipper.java:120-140`) and calls `skipTo`
  (`UtubotCutController.java:1002-1016`), which is `getPlayer().setPositionMs(toMs)` (`:1013`).
  The sponsor block is off while a cut is applied (`SponsorBlockController.java:252-268`).
- **No sequential media source.** `ExoMediaSourceFactory.java:115` has
  `//return … new ConcatenatingMediaSource(mediaSources)` commented out; `SourceWrapper`
  (`:127-132`) is the film disk cache hook. `MergingMediaSource` is used for parallel tracks only:
  film subtitles (`ExoPlayerController.java:554`) and DASH+HLS (`:609-618`), and the caption
  re-prepare pattern is `attachUtubotCaptions` (`:658-674`) with `onUtubotCaptionsReady`
  (`:681-707`). A second ExoPlayer instance exists only for card previews
  (`EmbedPlayerView.java:37-49`). The vendored IMA extension is excluded from the build
  (`exoplayer-amzn-2.10.6/core_settings.gradle`).
- **Backend plumbing a clip would reuse.** `UtubotClient.authorizationFor` / `isUnder`
  (`UtubotClient.java:1317-1337`) sends the bearer token only to the backend's exact scheme, host
  and port, so an opaque `asset.ref` resolved against the base URL is already guarded. The kept
  ranges steer the film cache (`FilmCache.onCut`, `FilmCache.java:153-167`, wired at
  `UtubotCutController.java:712`).
- **Engines.** `LOCAL_ENGINES = {xtx-strata, mac-omlx, mac-ds4}` (`scripts/cut_bench.py:57-61`);
  a case-insensitive search for ComfyUI and video models over `ai/`, `ai-backend/`, `docs/`,
  `scripts/`, `common/`, `smarttubetv/`, `extension/`, `phone/` finds nothing. `[engine_claim]` is
  specified only (`ai/ENGINE_CLAIM_CONTRACT.md:25-36`), its per-class `routes` config is dead
  (`config.py:1114-1116,1134`), and `other_mode` already names video mode as owner-hand
  (`ENGINE_CLAIM_CONTRACT.md:141`).
- **ffmpeg.** One wrapper, `watch/ffmpeg.py`: `run` (`:67-95`) with cancel and timeout (`:38-58`),
  `capture` (`:98-120`), `stream_raw` (`:123-155`), `scene_cuts` (`:231-255`). `src/` never encodes:
  `xfade`, `concat` and `-c:v` appear only in test fixtures (`tests/synth_video.py:39-43`). One
  exact JPEG of a source at a position already works (`screens.py:600-639`, a film through
  `FilmSeekProxy`).
- **Store and serve precedents.** `studio.py:256-307` writes and prunes binary artifacts with an
  ownership re-check and a retention sweep, served at `studioroutes.py:158-166`; research speech is
  generated server-side and served as bytes with a private cache header (`research.py:1653-1725`,
  `research_routes.py:138-145`). The media archive does not fit generated clips (keyed by video id,
  one entry per video and kind, `media_archive.py:106-133`, `db.py:81-85`).
- **Long-job pattern to copy.** One slot server-wide with an `in_line` state
  (`cuts.py:3188-3208`), blocking work in `asyncio.to_thread` with a `threading.Event` cancel
  (`watch/service.py:197-213`), progress weights and ETA (`cuts.py:2483-2508`, `config.py:327-335`),
  stages through `events.stage` (`captions/events.py:389-392`) and a documented stage list
  (`docs/server.md:393-430`).
- **Cost unit.** `feature_calls.cost` is token-priced (`feature.py:28-33`, `db.py:248-252`); the
  feature keys are a fixed tuple (`config.py:1476-1485`).
- **A seam trigger already exists in a draft plan.** `ai/FILM_CUTS_PLAN.md:244-252` names an
  `abrupt` critic problem at a seam and extends the seam by up to 30 s before any bridge; that plan
  is a draft and its critic is not built.
- **Overlap.** #91 (parked) and `ai/STREMIO_CUTS_PLAN.md` own the stitched-stream shape; #88's plan
  says version 1 cuts stay out of it and #89 stays out of it.

## 2. Decisions (proposals; the owner reviews them with the open list)

1. **One bridge per boundary, only where a cut is long.** The picker takes the boundaries whose
   skipped span is at least `[cuts.transitions] min_skip_ms`, at most
   `[cuts.transitions] max_per_cut` per cut, longest first. A quick cut has no critic, so the skip
   length is the trigger; when the story-cut critic lands it may also mark `abrupt` seams
   (`ai/FILM_CUTS_PLAN.md:244-252`).
2. **Version 1 is shape (A): a still dissolve, no engine.** The server grabs the last frame of the
   kept part before the boundary and the first frame of the part after it, stores the pair, and the
   client cross-fades them over the seek while the player is paused, then seeks and resumes. No
   encode, no engine, no new codec, and it works on the YouTube path where a clip cannot be
   inserted. The stored asset is the pair plus a `type` (`dip` or `dissolve`) and a `duration_ms`.
3. **Shape (B) is checkpoint 5, and only if checkpoint 0 says it is playable.** A generated clip is
   played by pausing the main source and playing the asset on a second surface (the
   `EmbedPlayerView` pattern), wrapped in a dip so the surface switch reads as part of the effect.
   If checkpoint 0 shows the switch, (B) is dropped and only (A) ships.
4. **The asset store is its own table and directory, not the media archive.**
   `cut_assets(ref, cut_key, after_part, kind, sha256, bytes, width, height, duration_ms, engine,
   engine_version, status, created_at, last_used_at)` under `<data_dir>/cut-assets/<ref[:2]>/<sha>.<ext>`,
   written, re-checked for ownership and pruned the way `studio.py:256-349` does grids and frames.
5. **Serving is a guarded route on the backend's own host.** `GET /v1/cut-assets/{ref}` for a
   signed-in user, `Cache-Control: private`, a byte cap and an age cap, and the route listed in the
   web-UI test that asserts every unlisted route answers 401 (`tests/test_webui.py:205-219`). The
   client resolves `asset.ref` against the base URL and sends the token only through
   `UtubotClient.authorizationFor` (`:1317-1337`).
6. **A render never blocks a cut and never runs during playback.** A stage runner beside
   `watch/service.py`: one slot server-wide copied from `_acquire_watched` (`cuts.py:3188-3208`),
   blocking work in `asyncio.to_thread` with a cancel event, progress and ETA through the existing
   weights, every step an `events.stage` and a new stage name written up in `docs/server.md`. The
   cut is served `ready` while its bridges are `pending`; a failed bridge leaves `failed` and the
   cut usable, the same shape as a failed Watched build offering Quick (`cuts.py:2510-2548`).
7. **The encode goes through the existing ffmpeg wrapper.** `render_still_dissolve(...)` (two
   stills → a short mp4) joins `watch/ffmpeg.py:67-95` with the same cancel, timeout and trimmed
   stderr rules, and is tested on the synthetic clip of `tests/synth_video.py`.
8. **Usage is recorded as time, not tokens.** A new feature key `cuts_transition` in `FEATURE_KEYS`
   (`config.py:1476-1485`) records elapsed; a paid engine, which is never the default, records its
   cost in the same row only when the owner picked it for that request.
9. **Privacy.** The two frames and any generated clip are the owner's own source material and stay
   on his server; a cloud engine receives them only as an explicit per-request choice, and neither
   the address nor the token reaches a log, an event or an exception (`events.clean`,
   `ENGINE_CLAIM_CONTRACT.md:21`).
10. **The document stays version 1.** `transitions` gains no required field, old cuts read
    unchanged, and `parts` and `skip_ranges_ms` never depend on it (`ai/CONTRACT.md:749-750`).

## 3. New and changed files

- Backend: `ai-backend/src/utubot/transitions.py` (new: the boundary picker, the store, the render
  queue); `cuts.py` (fill `transitions` in the quick, carry-over and watched documents —
  `cuts.py:3593`, `:2983`, `watch/service.py:535`); `watch/ffmpeg.py` (the encode); `db.py` (the
  table, additive); `app.py` (the asset route, mounted like `studioroutes`); `config.py` and
  `config.example.toml` (`[cuts.transitions]`: enabled, `min_skip_ms`, `max_per_cut`,
  `duration_ms`, `max_bytes`, `retention_days`, `engine`); `FEATURE_KEYS`; `docs/server.md`
  ("Director's cuts", "Job details"); `docs/privacy.md`; `ai/CONTRACT.md`.
- TV: `UtubotParser.java:552-580` and `UtubotModels.Cut` (parse `transitions`),
  `UtubotCutController.java` (the seam at `skipTo`, `:1002-1016`), `ExoPlayerController.java`
  (the pause, dissolve and resume, beside `attachUtubotCaptions`, `:658-674`), one settings switch.
- Extension: the parity row below, in the same pull request as the TV side.
- Tests: `ai-backend/tests/test_cut_assets.py`, `test_cuts_transitions.py`, `test_db_migrations.py`,
  `test_webui.py`; TV `UtubotCutsParserTest`, a seam test beside `UtubotCutSkipperTest`;
  `scripts/emulator_mock_backend.py` (a ready transition on a mock cut).

## 4. Checkpoints

One pull request each; every checkpoint ends with a clean-context review before the next starts.

| # | Scope | Done when | Tests | Tier |
|---|---|---|---|---|
| 0 | The seam probe on the owner's TV, offline: how a paused cross-fade of two stills over a seek reads, how long a re-prepare takes, whether a second surface is visible; the answer to open item 2 recorded | the numbers and one recorded clip; the shape of version 1 fixed in this plan | emulator recipe in `docs/development.md` | Heavy |
| 1 | The store and the route: `cut_assets`, the guarded route, the caps, removal with the cut; no renderer yet | a stored asset is served to its owner and 401s for another user; the route is in the web-UI test; a cut with no `transitions` reads unchanged | `test_cut_assets.py`, `test_webui.py`, `test_db_migrations.py` | Fast |
| 2 | The picker and the renderer: the still dissolve through `watch/ffmpeg.py`, one slot, progress, cancel; the quick and watched documents carry `transitions` | on the synthetic clip a boundary over `min_skip_ms` gets one entry with `status: ready` and the right duration; a failed render leaves `failed` and the cut `ready`; a render never runs inside a playback | `test_cuts_transitions.py`, `test_watch_ffmpeg.py` | Heavy |
| 3 | The TV side: parse, the switch, the seam at `skipTo`, "skip as today" when the asset is absent | the emulator run against the mock shows the dissolve at a ready boundary and a plain jump elsewhere; the happy-path player step passes | `UtubotCutsParserTest`, the seam test, `scripts/happy_path.sh` | Fast |
| 4 | The extension side, or its parity row | the row is added in the same pull request as checkpoint 3 (AGENTS.md) | the extension suite | Fast |
| 5 | The generated clip, only if the owner answers open item 3 and checkpoint 0 shows an interstitial is playable: the engine behind the claim service, `type: generated`, the interstitial on both clients | one generated asset plays at one boundary on the TV and the extension, and the render is recorded on the owner's engine | `test_cut_assets.py`, `test_cuts_transitions.py` | Heavy |

Order: 0, then 1 and 2 in sequence; 3 after 2; 4 with 3; 5 gated on both.

## 5. Parity

| feature | TV app | extension |
|---|---|---|
| Generated transitions (#89) | New: parse `transitions`, one switch, the seam at a skip; without it, today's jump | New in the same pull request: the watch page's cut timer (`ai/BROWSER_EXTENSION_PLAN.md:256,411`) gains the same dissolve over its seek. A clip interstitial is not planned for the browser: it would need the same second surface, and the browser has no ad-insertion path to reuse either |

AGENTS.md "Two clients, one feature set": both sides land together, and checkpoint 5 is the only
part that may be TV-only, recorded here.

## 6. Risks

- **The player cannot insert a clip.** The central risk, and the reason checkpoint 0 exists. If a
  second surface is visible, shape (B) is out and only the still dissolve ships.
- **A dissolve can still read as a jump** when the two frames are far apart in content; the picker
  prefers a boundary where the scene changes anyway and the duration is capped.
- **Render time on the owner's machine is unmeasured.** One slot, and a cut never waits for a
  bridge.
- **The engine's video mode is the owner's by hand** (`ENGINE_CLAIM_CONTRACT.md:141`): checkpoint 5
  cannot start until open item 3 is answered, and the claim client is not built.
- **Disk**: bounded by `max_bytes` and `retention_days`, pruned like studio artifacts
  (`studio.py:311-349`).
- **Overlap**: the stitched-stream shape belongs to #88 and #91; this plan must not build a second
  one, and the Stremio proxy reads parts and skip ranges only until it learns the field.
- **Legal**: the owner's own sources only; a generated clip of someone else's film is never stored
  or served beyond the owner's server.

## 7. Verified, and not

- Verified above with file and line, on `main` at `c1368e2e2`.
- Not verified: anything about the owner's ComfyUI install (no address, model or mode is known from
  this tree); how a paused cross-fade reads on the owner's TV (checkpoint 0); render time; whether
  the extension's seek can carry a dissolve without a visible stutter.