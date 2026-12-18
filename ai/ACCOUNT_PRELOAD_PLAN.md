# Backend YouTube account access and preloading (plan)

Status: draft 1, 2026-12-18, from the refine of #11 (big idea, plan route). The backend half of
#11 is already delivered — the feed snapshot and the per-user batch preload landed with R3 (#8,
closed 30 Nov) and are contracted; the account-access half is parked by the owner (#208, "Not
needed now", 26 Nov); the captions half is deferred by the issue itself ("Later and on request
only"). Waits for the owner's review of the two open items in Part 1.
Scope: what #11 asks for — nothing here rebuilds the batch queue or the captions subsystem.
Related: #11 (this plan's issue), #8 (R3, closed: the backend feed snapshot), #208 (needs-owner:
signed-in backend YouTube, parked 26 Nov), #9 (R4, still open in backlog), `ai/CONTRACT.md`
("POST /v1/batch"), the `feed-snapshot` parity row in `ai/BROWSER_EXTENSION_PLAN.md`.

---

# Part 1: owner plan

## What was asked, and what is already true

#11 (R6) asks for three things and defers a fourth: the backend links the user's YouTube account
(device-code sign-in like SmartTube) and reads the home/subscriptions feeds itself; plus
TV-reported feed snapshots; scheduled per-user preload within budgets (summaries, answers to the
title/thumbnail question, thumbnail analysis by a vision model, ratings); and "later and on
request only", periodic HQ captions per video or channel.

What is already true, checked in the tree on 2026-12-18:

- **The feed snapshot and the batch preload are delivered on the backend.** `POST /v1/batch` and
  `GET /v1/batch` queue the visible rows' `summary`, `answer` and `assess` tasks per user at
  background priority, within the per-user daily budget
  (`ai-backend/src/utubot/app.py:1376,1391`, `batch.py:34`, `config.py:151`,
  `userproviders.py:43,216`, `ai/CONTRACT.md:159-190`), with 8 tests and the autouse YouTube
  guard (`tests/test_batch.py`). It landed with R3 (commit `9f1207192`, PR #413, 30 Nov;
  `ai-backend/DEVLOG.md:919-925`) and #8 is closed. The contract already calls it "the feed
  snapshot that drives preloading (R6)" (`ai/CONTRACT.md:161`).
- **"Ratings" reads as the `assess` verdict** (clickbait / low-quality scores, `assess.py:21-37`),
  already a batch task; the contract carries no other rating concept. Flagged, not built further.
- **No client sends a snapshot yet.** Neither the TV app nor the extension calls `/v1/batch`
  anywhere; the parity row `feed-snapshot` (`ai/BROWSER_EXTENSION_PLAN.md:392`) names
  `UtubotManager.feedSnapshot`, which does not exist. The working indicator exists but serves the
  panel/badge flow (`UtubotBadgeController.java:153-168`). So "TV-reported feed snapshots" is
  specified, backend-tested and unwired on both clients — it is also the TV half of #8's own
  Expected that never landed.
- **The backend has no YouTube account access, and the owner parked it.** Nothing in
  `ai-backend/src` signs into Google (no OAuth or device code; the only "account" hits are
  unrelated word lists, `researchmode/fetch.py:60`); every YouTube call is anonymous and gated
  (`youtube.py:397`, `run` `:733`, `run_started` `:760`). #208 (needs-owner, owner note
  2026-11-26): signed-in backend YouTube is "Not needed now", and if it is ever enabled — a
  throwaway account, never the owner's main one, server-side only, after the anonymous and TV
  paths fail, daily cap, low volume (ban risk).
- **"Scheduled" preload does not exist.** Preload is spawned only when a client submits a
  snapshot (`batch.py:49`); the only scheduling in the backend is per-video
  (`content.py:394`, `assess.py:445`). A backend-initiated schedule needs the account-access
  half to know what to preload, or the last snapshot.
- **Thumbnail vision is not built.** Triage is text-only (`assess.py:21`); the vision machinery
  exists for cuts — one request per 2x2 grid (`watch/describe.py:89-148`) — and has never been
  pointed at a feed thumbnail.
- **The captions half is deferred by the issue itself** ("Later and on request only"); the
  captions subsystem exists (ASR engines, sync, translation) and nothing periodic per channel is
  built. #62 (ASR policy, needs-owner) sits nearby.

## What changes for you

- Once the client wiring lands: while you browse, the TV or extension sends the rows on screen to
  your backend; summaries, answers and verdicts are computed in the background and the panels and
  marks fill as they land, so a focused card is already answered. Nothing displaces what you are
  watching (background priority, daily budget).
- The rest — the backend reading your feeds itself and preloading while no TV is open — only
  happens if you reopen the account access #208 parked. Nothing in this plan is built on spec.

## What "done" looks like (version 1)

1. Both clients send the visible rows as one snapshot (at most 50, `wait_ms` 1200, per the
   parity row); the backend queues at background priority (already so) and each client fills its
   panels and marks as results land; a title with no question fails only its `answer` task
   (already so).
2. The account-access chain (sign-in, backend feed reads, scheduled preload) and the thumbnail
   vision task wait for your answers to the two open items below; when they are answered, each is
   a checkpoint of its own under the standing rules.
3. Tests, CI and emulator checks never contact YouTube, as today (fixtures and mocks); the
   captions half stays parked exactly as #11 says.

## Decided by owner rules (cite the rule)

- **Signed-in backend YouTube, if ever: throwaway account, never the owner's main one;
  server-side only; only after the anonymous and TV paths; daily cap; low volume.** Rule: #208
  (owner note, 2026-11-26). The issue's device-code sign-in for the owner's own account is not
  covered by that rule and is an open item, not a decision.
- **Tests and emulator checks never contact YouTube; recording is owner-only.** Rule: AGENTS.md;
  `tests/conftest.py` `block_youtube()`.
- **Every YouTube call runs through `YoutubeGate`** (shared pacing, per-class breakers). Rule:
  `ai-backend/AGENTS.md`.
- **Two clients, one feature set:** the snapshot wiring lands on TV and extension in the same
  pull request; the `feed-snapshot` parity row already specifies both sides. Rule: AGENTS.md.
- **No secrets in the tree; tokens stored as sha256 hashes, the one exception being a key that
  must be sent on every call (the user's own upstream api key).** Rule: `ai-backend/AGENTS.md`.
  A YouTube session token would have to be sent to YouTube on every call — the exception's logic
  fits, but the rule names only the upstream key, so a session store extends an owner rule and
  needs the owner's sign-off with open item 2. Noted here, not assumed.
- **Database changes are additive.** Rule: `ai-backend/AGENTS.md`.
- **Preload never displaces interactive work and stays within the per-user budget.** Rule:
  `ai/CONTRACT.md:173-174`; `userproviders.py:43-44` ("refused before it is sent").
- **The captions half stays "later and on request only".** Rule: #11's own scope.

## Still open (say why no rule covers it)

1. **When to build, and does the premise still hold.** The backend half of #11 is delivered
   (#8); the client wiring is useful today and has no open dependency; the account-access half is
   parked by #208 ("Not needed now") and #11 sits in the backlog ("owner decision, idea or
   later"). This plan is ready from checkpoint 0 whenever the owner says so; checkpoints 2-4 wait
   on his answer about account access.
   Why no rule covers this: the backlog label is the owner's own priority marker, and #208's
   "not needed now" was about signed-in downloads — no standing rule says when parked work
   resumes or whether "the backend reads the feeds itself" is still wanted now that TV snapshots
   exist.
2. **If account access returns: which account model.** (A) Per-user device-code sign-in — each
   viewer links his own Google account and the backend reads that viewer's feeds; personal data
   on the owner's server and a sign-in flow on both clients. (B) One server-side session in the
   #208 throwaway shape reading shared feeds — simpler, but every user's preload draws on one
   account's feed and one account's ban risk. (C) No account access — preload stays
   TV-triggered only, and checkpoints 0 and 5 are the whole of #11.
   Why no rule covers this: #208's throwaway rule was written for a service account for
   downloads, not for per-user feed reads; no rule picks between the models.

---

# Part 2: agent plan

## 1. Facts checked (read-only, 2026-12-18, `main` at `c1368e2e2`)

- **The endpoints exist and run.** `app.py:1376` (`POST /v1/batch`), `:1391` (`GET /v1/batch`);
  `batch.py:34` `BatchQueue` — background priority, per-user results, re-submission dedup,
  `[batch]` caps (50 videos, 150 tasks, 3000 ms wait cap, 7-day retention, 120 s failure
  cooldown, `config.py:151-161`); `UserBudgetError` honoured at `batch.py:216,274-277`.
- **The wire is contracted.** `ai/CONTRACT.md:159-190` (both endpoints, `BatchVideo`,
  `BatchTaskStatus`, the rules) and `:540-543` (Clients: "TV first; the extension sends the
  visible cards of a page as one snapshot, and its row `feed-snapshot` is in the plan's parity
  matrix").
- **It landed with R3.** Commit `9f1207192` "feat/flow: R3: batch processing for all visible
  thumbnails (#413)", 2026-11-30; `ai-backend/DEVLOG.md:919-925`; #8 closed. Tests:
  `tests/test_batch.py` (8 tests: queueing, background priority order, per-user progress, dedup,
  answer-without-question fails only that task, the 400s).
- **No client calls it.** `feedSnapshot` appears only in `ai/BROWSER_EXTENSION_PLAN.md:392`; no
  `v1/batch` string in `common/`, `smarttubetv/` or `extension/`. The working indicator
  (`UtubotWorkingIndicator.java:16`) is used by the badge/panel flow
  (`UtubotBadgeController.java:153-168`), not by a feed snapshot.
- **No account access.** No OAuth/device-code code in `ai-backend/src` (the "account" hits are
  word lists in `researchmode/fetch.py:60-61`); all YouTube traffic is anonymous through
  `YoutubeGate` (`youtube.py:397`, `:733`, `:760`). #208's owner note (2026-11-26) parks it.
- **No feed scheduler.** Preload is spawned per snapshot (`batch.py:49` `_spawn`); the only
  scheduling is per-video (`content.py:394` `schedule_long`, `assess.py:445`
  `_maybe_schedule_tier2`).
- **Vision precedent.** `watch/describe.py:89-148`: one vision request per 2x2 grid
  (`describe_message`, `describe_scenes`, `cfg.llm.cuts_vision`); triage itself is text-only
  (`assess.py:21-37`).
- **Budget.** `userproviders.py:43-44` `UserBudgetError` ("refused before it is sent"), `:216`
  `PerUserUsage` (per-user daily cost and calls, `[usage]`).
- **Captions subsystem.** `captions/` (engines, chunking), `subsync.py`, `transcribe.py`; nothing
  periodic per channel; #62 (ASR policy) is needs-owner.

## 2. Decisions (proposals; the owner reviews them with the open list)

1. **Checkpoint 0/1 is the only piece with no open dependency**: wire the snapshot on TV and
   extension in one pull request (AGENTS.md two-clients rule; the parity row already specifies
   both sides). TV: the focused page's visible rows as one snapshot (at most 50, `wait_ms` 1200,
   given up after `wait_ms` + 500 ms), poll `GET /v1/batch`, fill panels and marks; the
   extension: its page scan sends the visible cards the same way (row `feed-snapshot`).
2. **"Ratings" is the `assess` verdict** already in the batch; no new concept is built unless the
   owner means something else (flagged in Part 1, not an open item).
3. **The account-access chain (checkpoints 2-4) is gated on open item 1**, and its shape on open
   item 2; #208's throwaway rule and the token-storage exception extend as part of that
   checkpoint's review, never silently before it.
4. **Thumbnail vision (checkpoint 5) is independent of account access** — it reads the thumbnail
   the client already carries — and is additive to `BATCH_TASKS` (`batch.py:21`); it waits only
   on open item 1's "when".
5. **Periodic HQ captions stay parked** exactly as #11 says ("Later and on request only"); this
   plan lists them so the scope is complete and schedules nothing.
6. **Every checkpoint follows the standing rules**: `YoutubeGate` for any YouTube call, additive
   DB, per-user budget, background priority, tests without YouTube, contract and docs together.

## 3. Checkpoints

One pull request each; checkpoints 0 and 1 land together (two-clients rule).

| # | Scope | Done when | Tests | Tier |
|---|---|---|---|---|
| 0 | TV sends the feed snapshot: the focused page's visible rows to `POST /v1/batch`, the working indicator over the page, panels and marks filled from `GET /v1/batch` as results land | the emulator run against the mock backend shows a snapshot queued and the marks filling; a title with no question shows only its failed `answer`; the happy-path player/rail steps pass | TV unit tests, `scripts/emulator_mock_backend.py`, `scripts/happy_path.sh` | Fast |
| 1 | Extension sends the feed snapshot on its page scan, same pull request as 0 (row `feed-snapshot`) | the extension suite covers the scan, the caps (50/1200 ms) and the fill | the extension suite | Fast |
| 2 | (gated on open items 1 and 2) Account access: the sign-in flow of the chosen model, the session store with the owner-signed rule extension, unlink, per-user isolation | the owner's answer is implemented and tested without YouTube (fixtures); the storage rule extension is recorded in `ai-backend/AGENTS.md` | backend tests, contract test list | Heavy |
| 3 | (gated on 2) Backend feed reads: home/subscriptions of the linked account(s) through `YoutubeGate`, per user, cached, paced | feeds are read only through the gate; a feed read for one user never serves another; fixtures cover it | backend tests with `block_youtube` | Heavy |
| 4 | (gated on 3) Scheduled preload: a per-user schedule over the batch queue, background priority, daily budget, retention | no scheduled task ever runs at interactive priority or past the budget; the schedule is config-tunable (`[batch]` or a new section) | backend tests | Heavy |
| 5 | (gated on open item 1's "when") Thumbnail vision: a new additive batch task on the `describe.py` grid pattern, per-user cost | a thumbnail task runs at background priority within budget; the old three tasks are unchanged | `tests/test_batch.py` extensions | Fast |
| 6 | Periodic HQ captions — parked by #11 itself; listed for completeness, no work until the owner asks | — | — | — |

Order: 0 and 1 together, then 5 whenever the owner says build; 2, 3, 4 only after the open items
are answered.

## 4. Parity

| feature | TV app | extension |
|---|---|---|
| Feed snapshot (#11, R3 backend) | New: the focused page's visible rows as one snapshot, indicator, marks filled as results land | New in the same pull request: the page scan sends the visible cards (row `feed-snapshot`, `ai/BROWSER_EXTENSION_PLAN.md:392`) |
| Account access (if open item 2 says build) | The sign-in UI shows the device code on the TV | The same flow on its settings page, or the parity row says why not |
| Scheduled preload, thumbnail vision | Backend-only; both clients benefit through the per-user batch results they already read | same |

## 5. Risks

- **Ban risk on any signed-in account** (#208's note): the throwaway rule, the daily cap and the
  anonymous-first order are the mitigations; volume stays low.
- **Feed reads multiply YouTube traffic**: `YoutubeGate`'s pacing and breakers exist for exactly
  this, and #285 (403 handling) shows the gate's history matters; a feed read is a new endpoint
  class with its own breaker.
- **Privacy**: feeds, thumbnails and preload results are personal; results stay per user (the
  batch store already is), and one user's subscription state never changes another's verdict
  (`ai/CONTRACT.md:148-155` is the precedent).
- **Cost**: scheduled preload burns tokens; the per-user daily budget, background priority and
  `[batch]` retention cap it.
- **Rule extension**: a YouTube session store sends a secret on every call; the storage rule
  names only the upstream api key, so checkpoint 2 carries the rule change for review.
- **Scope creep**: #9 (R4 web UI) and #62 (ASR policy) are adjacent and untouched here; the
  captions half stays parked.

## 6. Verified, and not

- Verified above with file and line, on `main` at `c1368e2e2`.
- Not verified: whether the owner still wants the account-access half (#208 said "not needed
  now" on 26 Nov); what "ratings" meant beyond the `assess` verdict; the device-code flow's
  Google client setup (an owner credential decision); how cheaply the TV's modern browse UI can
  extract its visible rows (checkpoint 0 measures it).