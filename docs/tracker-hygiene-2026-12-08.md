# Tracker hygiene, 8 December 2026 audit (UTB-1112)

Run 2746, branch `conduktor/UTB-1112`. Data: `/root/code/temp/audit/` (issues.jsonl,
prs.jsonl, open_issue_evidence.txt) cross-checked live against the Forgejo API
(`forge.tail0fad23.ts.net`, repo `evrenesat/u-tubot`) and the conduktor API.

## Pull requests closed as replaced (13)

Each was closed with a review comment naming the merged PR that carries the work.
All were verified: the replacing PR is merged and its diff (or branch containment
in `main`) covers the closed PR's feature. None belonged to a running task
(`ck run list` equivalent at run time: UTB-1112, UTB-1115, UTB-1116, UTB-1117,
FAC-860; all their tasks are `done` in conduktor).

| closed | replaced by | evidence |
| --- | --- | --- |
| #40 | #418 (merged) | same feature "R7: default model from discovered local models" |
| #70 | #78 (merged) | same R2 artifact-cache/non-sticky-errors work, closes #7 |
| #433 | #445 (merged) | phone app (QR pairing, Now on TV, Ask, screen poll) reached main through #445 |
| #453 | #474 (merged) | wake word diagnostics feature merged as #474 (commit 09e8c7986) |
| #459 | #475 (merged) | #475 body says "Replaces #459" |
| #464 | #474 (merged) | UTB-723 redid UTB-709's review-fix pass and merged |
| #503 | #509 (merged) | #509's squash contains both #503 commits (candidates, resolver) |
| #611 | #593, #620 (merged) | branch `conduktor/UTB-1052` has no commits missing from main |
| #633 | #639 (merged) | scene brief (UTB-1073) merged in #639 |
| #634 | #639 (merged) | quick mode (UTB-1072) merged in #639 |
| #637 | #646 (merged) | agent tools C1 (UTB-1075) merged in #646 |
| #638 | #646 (merged) | agent tool C3 transcribe (UTB-1079) merged in #646 |
| #640 | #647 (merged) | server settings route (UTB-1081) merged in #647 |

Open PR count went 103 → 90. The 58 closed-unmerged PRs in the audit data needed
no action (already closed).

## Issues: closes prepared, not posted (token scope blocker)

The worker's Forgejo token (`~/.config/forgejo/worker.token`, user `worker-bot`)
has no `read:issue`/`write:issue` scope: every `/issues` endpoint answers 403/401
("token does not have at least one of required scope(s)"). Issues could be
verified only through the audit data and the merged PRs that name them. The
prescribed path `vault-run forgejo-conduktor-bot -- forgejo-api` is not usable
from this worker either: `/root/.config/vault/agent.env` is root-only (mode 0700
`/root`, no sudo beyond `research-read`) and `forgejo-api` is not installed.

Prepared one-line comments (post and close when a token with issue scope exists):

- #300: shipped: #302 (second play works), #304 (clock/remaining-time toggle),
  #305 (one subtitle picker with internet subtitles and a delay), merged 2026-11-28.
- #345: shipped: #347 (cut the stream that plays, rebuild a film cut) and #352
  (carry a film cut to another release by subtitle alignment), merged 2026-11-29.
- #348: shipped: #350 (Watch the full version, the active cut marked, a Cut chip),
  merged 2026-11-29.
- #351: shipped: #353 (library states on the server) and #354 (two-way Stremio
  sync of want to watch and watched), merged 2026-11-29.
- #355: shipped: #363 (local-only cuts, per-request model, watched mode fixes),
  merged 2026-11-29.
- #357: shipped: #360 (file size on every stream row) and #365 (big 4K film
  streams stay in the player), merged 2026-11-29.
- #379: shipped: #389 (describe-by-voice buttons reachable with the D-pad, long
  recordings) and #394 (Your cuts, several described cuts side by side), merged
  2026-11-30; conduktor task UTB-496 done. (FAC-559 "Live chat on Claude Opus"
  also references #379 but is a separate conduit feature task.)
- #201: partially verifiable — #221 (install on tablets), #235 (touch entry
  points), #236 (touch-friendly 10-inch layout), #237 (on-device flow instead of
  QR/second device) and #225 (web admin on the device) are merged, but the issue
  body could not be read and flow-99 ended at "needs the owner" (UTB-242): the
  "quick dev installs" part is unconfirmed. Confirm before closing.
- #1: no merged PR names it and it is a device-verification task, not code; the
  issue body and comments could not be read. Leave open or verify manually.

## Open PRs left alone (90), grouped

- WIP batch #642, #643, #644, #645, #648, #649, #650, #651, #652, #654–#665
  (tasks UTB-1085…UTB-1110): their conduit tasks read `done`, but the PRs are
  unmerged and their content is not in main, and no merged PR replaces them
  (#650 and #648 are the open review-fix PRs of #636 and #641). Nothing to close
  here; the conductor should reconcile the done tasks with the open PRs.
- Chains whose newest member is still open (nothing merged yet, so nothing to
  point a close at): #446→#450→#462→#473 (research moment), #444→#447→#463 (TV
  selector), #448→#456 (push-to-talk), #449→#460→#477 (silence rejection),
  #458→#468 (context menu), #466→#483 (mic release), #543→#548→#555 (spoken
  answer levels), #636→#650 (cancel/grace), #641→#648 (preview pipeline).
- Duplicate or same-head pairs, both unmerged: #592 and #607 point at the same
  head SHA (968ca574); #608 repeats the already-closed #606. #596 is the PR they
  review. Left open; the conductor may want to drop #607 and #608.
- Older flow/WIP branches with unmerged work, no match found: #119, #259, #265,
  #271, #273, #315, #317, #320, #437.
- Research context 1.x steps and watch-along steps, tasks done but PRs unmerged
  and their content not in main: #454, #457, #461, #467, #470, #471, #478, #482,
  #487, #496; #469, #472, #486, #488, #490, #497, #498.
- Plans and standalone features, unmerged: #356 (cut-eval plan; #412 says the
  harness is "not started"), #407 (companion v2 plan), #480 (MCP registry plan),
  #485, #491 (UTB-749 tests: the frames feature merged via #484 but the stall/
  legacy-cache tests and cache removal are not in main), #500, #501, #502, #504,
  #524, #556, #561, #575, #597, #598, #610, #617, #630.

## Method notes

- Replaced-by-merged matching used: explicit "replaces #N" in PR bodies (#475),
  identical titles (#40, #70), squash-commit content in main (#503, #633, #634,
  #637, #638, #640 via `git compare` and `git log`), and branch containment in
  main (#611, compare `main...branch` = 0 commits).
- Closes went through `PATCH /pulls/{n}` with `state=closed` plus a review
  comment (`POST /pulls/{n}/reviews`), because the issue-comment endpoint needs
  the missing issue scope.
- GitHub was not touched.