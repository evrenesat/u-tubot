# Stremio cuts: the director's cut in the Stremio player (plan)

Status: draft 1, 2026-12-06, from the refine of #88 (big idea, plan route). Nothing is implemented for the Stremio delivery or the content filters; the data model, the film-cut pipeline and the research behind them are in place. Waits for the owner's review of the two open items in Part 1.
Scope: what #88 asks for — promptable per-movie cuts and content filters (violence, language, ...) applied when a film or episode is watched in Stremio, as seamless prefetched slices. Version 2 (generated transitions) is #89 and stays out.
Related: #88 (this plan's issue), #89 (transitions), [conduktor#142](https://github.com/evrenesat/conduktor/issues/142) (research, done), `ai/FILM_CUTS_PLAN.md` (story-aware cut method, draft), `ai/CUT_MODES_PLAN.md` §2.13 (the data model, implemented), `ai/STREMIO_PLAN.md` (library import), `ai/CONTRACT.md` ("Cuts of films and episodes").

---

# Part 1: owner plan

## What was asked, and what is already true

#88 asks for the TV's director's cut when the film is watched in **Stremio**: content filters
(the categories of the rating symbols), promptable per-movie cuts, and length cuts. The issue
leaves the how "to be planned" and makes the storage requirements binding ("Data model now").

The research answered the how (conduktor#142, done): no Stremio client honours skip data from an
add-on (the upstream proposal, Stremio/stremio-features#1756, was closed 2026-04-14), so
AniSkip-style skip times cannot be applied by the player. The shape that works: a u·tubot
**Stremio add-on** served from the owner's own backend, offering **one extra stream per cut
profile**, and the backend **serving that stream** — a stitched playlist of the kept parts, built
from the owner's own source with `-c copy` (nothing re-encoded), the next part prefetched so a
skip never stalls (the owner's 24 Nov direction on #88).

Already built, and this plan does not rebuild it:

- The data model #88 demands is in place: cuts keyed by `source_kind`/`source_key`
  (`imdb:tt0111161`, `imdb:tt0944947:S1E2`) + `release_key` + `release_duration_ms`
  (`db.py:161-201`); `scene_labels(category, intensity, confidence, vocab_version)` indexed by
  (source, release, category) (`db.py:224-229`); the cut document carries `skip_ranges_ms` and an
  optional `transitions` field (`cuts.py`, CONTRACT.md).
- Film and episode cuts ship for the TV player (CONTRACT.md "Cuts of films and episodes", issue
  295): subtitles from a Stremio subtitles add-on, release fingerprinting, Quick and Watch it
  modes, the guarded Watch it download with cache caps (`watch/film.py`), other-release offers
  within a duration tolerance, and subtitle alignment across releases (`cutalign.py`).
- The owner's Stremio library is known server-side (import and sync, `ai/STREMIO_PLAN.md` r0).
- Guarded stream access exists: `FilmSeekProxy` (`screens.py:650-730`) — loopback, per-run token
  path, guarded range GETs with host rules, playlists refused, only 206 answers trusted.

What is missing is exactly what #88 asks for: no add-on is served, no cut stream is served, no
scene labels are generated (the Watched describe prompt asks only for the visual summary, kind,
on-screen text and continuity — `watch/describe.py:39`; `scene_labels` rows are written only when
a transcript already carries content labels, `watch/service.py:383`, and nothing reads them), and
nothing turns a filter into skip ranges.

## What changes for you

- You install one add-on URL in your Stremio (your own server, like the subtitles add-on you
  already use).
- A film or episode with a ready cut shows one extra stream per cut profile, named with the
  cut's label ("u·tubot — keep the plot, drop gore"); picking it plays the film with the cut
  applied.
- A content filter becomes a cut profile like any other: pick the categories (violence, gore,
  sex, nudity, language, drugs, frightening, flashing) and an intensity; the server turns the
  labelled scenes into skip ranges — a query over stored labels, no new model call, exactly the
  issue's "filters are a query, not a new model call".
- The stream is stitched server-side from your own source, nothing re-encoded, the next part
  prefetched so a skip does not stall.
- One consequence to know: **the backend sits in the video path.** The player fetches the cut
  stream from your server, so your server's upload (and a little CPU for the segment copy)
  carries the playback; a remote viewing session streams through wherever your Stremio reaches
  the server.

## What "done" looks like (version 1)

1. Your Stremio lists the u·tubot add-on; a film in your library with a ready cut offers the cut
   as an extra stream.
2. Playing it: a skip lands within one keyframe of the cut's mark (the honest cost of "nothing is
   re-encoded": boundaries snap to the source's keyframe grid, at most a few seconds), the next
   part is already fetched, and no cut visibly stalls.
3. A prompt or a filter asked for on the TV or the phone page appears in Stremio as its own named
   stream once the cut is ready.
4. Films you have Watched carry scene labels, so a filter is instant; a film never Watched says
   so plainly ("Watch it first: filters read the labelled scenes").
5. Episodes work the same as films (`imdb:tt…:SxEY`).
6. The TV app and the extension are unchanged; every test and the happy-path suite stay offline.

## Decided by owner rules (cite the rule)

- **Only the owner's own sources; the add-on and the streams are served from the owner's own
  backend, never made public.** Rule: #88's "the owner's own sources only"; the repo rule that the
  app ships no backend address and no personal host is baked into the tree (AGENTS.md).
- **Nothing is re-encoded; the cut stays a list of skip ranges, realised as a stitched
  playlist.** Rule: #88's "nothing is re-encoded, the cut is a list of skip ranges".
- **Seamless, prefetched slices; neither a skip nor a transition stalls playback.** Rule: the
  owner's direction comment on #88 (24 Nov).
- **Version 1 is normal cuts; generated transitions are #89 and stay out of this plan.** Rule: the
  owner's direction comment (24 Nov) and #88's "future generated transitions (separate issue)".
- **Cuts are keyed by external id + release fingerprint; filters are queries over stored
  labels.** Rule: #88's "Data model now" paragraph — implemented (`db.py:161-229`,
  `ai/CUT_MODES_PLAN.md` §2.13); no database change may break it.
- **Subtitles come from the owner's Stremio subtitles add-on; only the IMDb id, the file name and
  the size leave the server.** Rule: CONTRACT.md "Cuts of films and episodes".
- **Watched analysis is local-only (`[llm.cuts_vision]`); content labels are generated by the
  same local pass.** Rule: `ai/CUT_MODES_PLAN.md` §2.13 and the repo's model rules.
- **The TV app and the extension keep their behaviour; Stremio is the new client the issue
  names.** Rule: #88's parity paragraph and AGENTS.md "Two clients, one feature set" (the
  exception is recorded in Part 2 §5 and in CONTRACT.md when the plan lands).
- **Tests, CI and emulator checks never contact Stremio, YouTube or any real service.** Rule:
  AGENTS.md.

## Still open (say why no rule covers it)

1. **When to build.** The issue sits in the owner's backlog and the research ended "done; PoC
   parked for later"; the plan is ready to build from checkpoint 0 whenever the owner says so.
   Why no rule covers this: backlog is the owner's own priority marker, and no standing rule says
   when parked work resumes.
2. **Whether the version-1 cut stream must carry synchronised subtitles.** Stremio's subtitles
   come from a subtitles add-on matched to the stream; a stitched stream shifts every cue after
   the first cut. Option A: v1 serves video only and the stream name says so; option B: the proxy
   rewrites the subtitle file's timings by the removed duration (the server already fetches the
   same subtitles for Quick cuts) — better in the player, more surface to build and test.
   Why no rule covers this: CONTRACT.md's subtitle rules govern the cut the TV builds and applies,
   not what a served Stremio stream carries.

---

# Part 2: agent plan

## 1. Facts checked (read-only, 2026-12-06)

- **Data model (implemented).** `source_kind`/`source_key`/`release_key`/`release_duration_ms` on
  `cut_requests`, `cuts`, `video_scenes`, `scene_descriptions`
  (`ai-backend/src/utubot/db.py:161,188,194,201`); `scene_labels(descriptions_key, source_key,
  release_key, segment_id, start_ms, end_ms, category, intensity, confidence, vocab_version)` with
  index `scene_labels_source` (`db.py:224-229`).
- **Label vocabulary.** `CATEGORIES` = violence, gore, sex, nudity, language, drugs, frightening,
  flashing; `LABEL_VOCAB_VERSION = 1`; `validate_content` checks the shape
  (`watch/tdt.py:30-40,254`).
- **Labels are never generated and never read.** `scene_labels` rows are written only from a TDT
  that already carries content labels (`watch/service.py:361,383-405`); the Watched describe
  prompt asks only `visual_summary`, `kind`, `on_screen_text`, `same_as_previous`
  (`watch/describe.py:39-51`); no route or query reads `scene_labels` outside tests.
- **Film/episode cuts for the TV ship.** CONTRACT.md "Cuts of films and episodes (addendum,
  2026-11-28, issue 295)": derived id `f` + SHA-256(`{source_key}|{release_key}`)[:10], facts as
  query params, subtitles via `[films] subtitles_url`, Quick/Watch it, the guarded Watch it
  download (`watch/film.py`, `film_cache_bytes` 48 GiB / `film_cache_hours` 24 h, `config.py:340`),
  other-release offers within `[cuts] release_duration_tolerance_ms`, apply within
  `[films] apply_tolerance_ms`.
- **Cut document.** kept parts + `skip_ranges_ms` + optional `transitions`
  (`cuts.py:1360-1413`).
- **Stream guards reusable for the proxy.** `FilmSeekProxy` (`screens.py:650-730`): loopback,
  per-run token path, `guarded_get` with host rules and redirect checks, playlists refused
  (`.m3u8`/`.mpd`, `screens.py:68`), only 206 trusted, byte caps, nothing stored or logged.
- **Stremio server code is client-side only.** login/import/sync/status/catalog routes
  (`stremio_routes.py:68-211`), catalog consumer (`stremio_catalogs.py`), library
  (`stremio_library.py`). No add-on manifest is served and no HLS/playlist builder exists in
  `ai-backend` (the only playlist mentions are the refusal paths above).
- **Release alignment.** `cutalign.py` (subtitle scale+offset fit across releases,
  `AlignRefused`).
- **Research.** conduktor#142 done: no official Stremio skip support; AniSkip v2 reviewed; MVP =
  u·tubot add-on + cut-stream proxy keyed by IMDb id + release fingerprint; the PoC was parked.
- **Companion plan.** `ai/FILM_CUTS_PLAN.md` (draft, waits for owner decisions) is the cut-quality
  method for long films; this plan consumes its story map and parts and adds the Stremio delivery
  and the filters on top. The two plans share the cut document and the label vocabulary.

## 2. Decisions (proposals; the owner reviews them with the open list)

1. **The add-on is served from the owner's backend** under `/stremio/` (manifest + stream
   resource). The install URL carries a per-install secret (the `FilmSeekProxy` token pattern):
   stream and manifest answers require the token or a valid device session, streams are not
   guessable, and re-issuing revokes an install.
2. **One extra stream per ready cut of the title**, named "u·tubot — <label>" (the cut document's
   label, already ≤ 80 chars); a filter cut carries its filter in the label. The selected cut
   (`cut-choice`) is offered first.
3. **The cut stream is an HLS playlist of server-built segments.** For each kept part, ffmpeg cuts
   the byte range at the part's keyframe boundary and remuxes with `-c copy` into a cached segment
   file (under `media_dir`, inside the `film_cache` caps); the playlist lists the segments in
   order; the proxy serves them with the next one prefetched. Boundaries snap to keyframes: the
   served skip ranges are re-derived on the keyframe grid for this stream only — the stored cut
   document is never modified.
4. **Filters are cut requests with label constraints.** Categories + minimum intensity +
   confidence floor → a `scene_labels` query → merged label ranges → the complement becomes skip
   ranges → the ordinary cut pipeline produces the document (same routes, same cards, same queue).
   A filter combines with a prompt cut by intersecting the kept parts.
5. **Content labels are generated by the Watched pass for films.** The describe prompt gains the
   eight categories with intensity 0-3 and confidence per scene; `validate_content` already checks
   the shape; rows land in `scene_labels` keyed by source and release. A backfill command
   re-describes an analysed film once (labels only, reusing the stored frames). Quick mode has no
   labels; a filter on a never-Watched film is refused with plain words.
6. **Subtitles: per open item 2.** If option B is chosen, the proxy rewrites cue times by the
   cumulative removed duration before each cue, drops cues inside removed ranges, and serves the
   rewritten file from the same token path.
7. **Series work through the same id derivation** (`imdb:tt…:SxEY`); the stream resource answers
   for both `movie` and `series` types.

## 3. Files (backend; clients only where named)

- `ai-backend/src/utubot/watch/describe.py` — the label ask in the prompt (additive; the
  describe-system mark stays).
- `ai-backend/src/utubot/watch/service.py` — film wiring of the existing `_store_labels` path.
- `ai-backend/src/utubot/cuts.py` — filter constraints → parts and skip ranges.
- `ai-backend/src/utubot/db.py` — read queries for `scene_labels` (no schema change).
- `ai-backend/src/utubot/stremio_addon.py` (new) — manifest, stream resource, per-install token.
- `ai-backend/src/utubot/cutstream.py` (new) — segment builder (`-c copy`, keyframe snap), cache
  inside the film caps, playlist, prefetch; served under the same guards as `FilmSeekProxy`
  (host rules, playlist refusal for sources, byte caps, no secrets in logs).
- `ai-backend/src/utubot/app.py`, `config.py` — route mounts and `[stremio addon]` settings
  (enabled, token TTL, segment cache).
- `ai/CONTRACT.md` — a new addendum for the add-on and the cut stream, when the plan lands.
- Tests: unit tests with mock engines and local fixtures only — no real Stremio, no real sources
  (AGENTS.md); the segment builder gets a local-fixture harness like the captions harness.

## 4. Checkpoints

- **0. The parked PoC, made cheap.** One film, one profile: a static add-on manifest and a
  hand-built HLS playlist from two kept ranges (`-c copy`), served locally; checked with the
  owner's own Stremio clients against a local address (no external service): the stream appears,
  plays, seeks; a skip lands within one keyframe. Note how each platform (Web, Android, TV) plays
  a server-built playlist and matches subtitles for an HTTP stream — this feeds open item 2.
  Output: the findings the rest of the plan assumes.
- **1. Content labels.** The describe prompt ask, film wiring, the backfill command, the db
  query; unit tests.
- **2. Filter profiles.** Constraints → cut document; routes; the refusal words for a
  never-Watched film; tests.
- **3. Add-on server.** Manifest, streams, per-install token; tests.
- **4. Cut-stream proxy.** Segment builder, cache, playlist, prefetch; guard tests (host rules,
  caps, playlist refusal); the keyframe re-derivation.
- **5. Subtitles** per the owner's answer; the CONTRACT.md addendum; the parity row. The
  happy-path suite walks the TV app and is untouched; the Stremio path is checked by the owner's
  clients at checkpoints 0 and 5, offline.

## 5. Parity

| feature | TV app | extension | Stremio add-on |
|---|---|---|---|
| Stremio cuts (this plan) | Unchanged: cuts and filters are asked for on the TV as today (the prompt path gains the filter constraints) | Unchanged; the extension has no films surface today (films search is tracked in #396) | New: one extra stream per ready cut; filters appear as named streams |

AGENTS.md "Two clients, one feature set": the Stremio add-on is the third surface #88 names
("Stremio is a new client"); the exception is recorded here and in CONTRACT.md when the plan lands.

## 6. Risks

- **Keyframe snapping:** a cut lands within one GOP of its mark (a few seconds on typical
  releases); inherent to "nothing is re-encoded". Checkpoint 0 measures it on real films.
- **The backend in the video path:** upload bandwidth and CPU per concurrent stream; the segment
  cache bounds disk (the film caps) but not bandwidth; a public VPS relay would carry the stream —
  noted, not solved here.
- **Stremio platform quirks:** HLS support and subtitle matching differ per platform; checkpoint 0
  exists for exactly this.
- **Label quality:** filters are only as good as the local vision pass; intensity and confidence
  thresholds are tunable, and `vocab_version` future-proofs a re-run.
- **#89 later:** the cut document already carries `transitions`; the served playlist must ignore
  unknown fields until v2 (the proxy reads parts and skip ranges only).
- **Legal:** the owner's own sources only; the add-on never redistributes a stream; nothing is
  served to a host that is not the owner's.

## 7. Verified, and not

- Verified above with file and line.
- Not verified: how each Stremio platform plays a server-built HLS playlist and matches subtitles
  for an HTTP stream (checkpoint 0, with the owner's clients, offline); the owner's network path
  to the backend; the build timing (open item 1).