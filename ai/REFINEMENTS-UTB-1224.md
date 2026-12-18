# UTB-1224 refine: #571 "Research mode checkpoint 7: hook-up and switch-on (ai/RESEARCH_MODE_PLAN.md)" (outcome c)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (c): the plan that owns this checkpoint strikes it, and the
hook-up it wanted already exists through the work that landed instead — the Inbox (#160, closed), auto-scroll
(#158, closed) and the shipped research pipeline, whose ready answer is one Inbox item that opens as a text
answer and crawls by itself. The issue was closed with its evidence at 12:37Z
(<https://github.com/evrenesat/u-tubot/issues/571#issuecomment-7840578141>). No PR and no owner card: the plan
already answers the point, and the playbook forbids a card for a closure.

## What the issue asks

Owner approved the plan (Q70, 2026-11-26) and the issue says to implement exactly checkpoint 7 of
`ai/RESEARCH_MODE_PLAN.md` (Part 2 section 4; design 2.7): the hook-up and the switch-on — the Inbox entry end
to end (`inbox.py`) and the auto-scroll check (`UtubotAutoScroll`), the docs complete (`ai/CONTRACT.md` "Research"
and "Clients", `docs/server.md`, `ai/APP_INTEGRATION.md`, both devlogs), and the owner's server enables research.
Expected: a ready research result is one Inbox item, opens as a text answer, is marked read on any client and its
text scrolls by themselves, and the request's `seen` state and the announcement still work; the docs list every
route, stage, config key and owner command and `ai-backend/AGENTS.md` carries the safety rules of 2.9 in three
lines; the owner (not the agent) ran each built-in request on three videos from the TV and one from the phone.
Rollback named: `[research] enabled = false`. Last in the order, depends on checkpoints 4 (#568) and 6 (#570).
Refs epic #161.

## What the plan says

Row 7 of Part 2 section 4 is struck: `ai/RESEARCH_MODE_PLAN.md:591` reads `**SUPERSEDED** by
research-agent-tools-plan (Part 4): Hook-up and switch-on: the Inbox entry and auto-scroll check once #160 and
#158 have landed (2.7); docs complete; the owner's server enables research`. The same marker is on rows 3 to 6
(`:587-590`), and `:569-575` explain it: the research-agent-tools plan (Part 4, "Challenge this video",
checkpoints E0 to E12) replaces checkpoints 3 to 7 — "the pipeline with its prompt sets and its `research_requests`
and `research_results` tables, the old routes, the old TV client design (`UtubotResearch*`, the menu entry and
dialog, the Processed line) and the old 2.11 evaluation" — and what is kept is checkpoint 0 and checkpoint 2. The
marker came in with PR #573 (commit `0011861b4`, 2026-12-06). The issue asks an agent to implement a row the plan
no longer owns.

The plan's own contingency for this row already happened: `:404-410` says "If #160 lands before checkpoint 6, the
TV opens research results through the Inbox's text view and its next/previous", and for #158 "the result view is
the Summary overlay's text area, so auto-scroll reaches research with no extra work once #158 lands there". Both
landed: #160 and #158 are closed and shipped.

## What the code says (checked on `main`, c1368e2e2)

The hook-up the checkpoint wanted is already in place, built by the Inbox, auto-scroll and the shipped research:

- A ready research answer is one Inbox item: `ai-backend/src/utubot/app.py:1417-1428` (`GET /v1/videos/{id}/insight`
  ready → `svc.inbox.add(..., KIND_RESEARCH, ...)`), kind at `ai-backend/src/utubot/inbox.py:22-26`; tested by
  `ai-backend/tests/test_inbox.py:248-256` (`test_a_requested_insight_becomes_an_inbox_item`).
- It opens as a text answer on the TV, not as a video: `common/.../utubot/UtubotInboxOpen.java:61-63`
  (`InboxKind.RESEARCH` → `UtubotOpenRequests.Kind.ANSWER`), the tile is labelled "Research"
  (`UtubotInboxSection.java:86-88`, `UtubotModels.java:774`), and the next/previous keys walk to it
  (`UtubotInboxNavigationControllerTest.java:51-57`); tested by `UtubotInboxOpenTest.java:57-64`.
- It is marked read on any client: `app.py:1759-1769` (`POST /v1/inbox/read`, `/v1/inbox/read-all`),
  `common/.../utubot/UtubotClient.java:1169-1183`, `UtubotManager.java:1256-1262`; the contract says the state is
  per user and global, so any client sets it (`ai/CONTRACT.md:1099-1101`).
- Its text scrolls by themselves: `smarttubetv/.../utubot/UtubotSummaryOverlay.java:285`
  (`mScroll.setAutoScroll(state.phase == Phase.READY)`), `UtubotPageScrollView.java:36-37`,
  `common/.../utubot/UtubotAutoScroll.java:6-13`; described in `ai/APP_INTEGRATION.md:187-192` ("the research
  results of the answer crawl slowly and smoothly by themselves").
- The Processed shelf already flags a video with a ready research answer: `ai-backend/src/utubot/shelf.py:21`,
  `:70`, `:139-140`; `ai/CONTRACT.md:1149`; tested by `ai-backend/tests/test_shelf.py:227-231`.

The struck design's deliverables do not exist, and the shipped design says they should not:

- No `research_requests` / `research_results` tables: `ai-backend/src/utubot/db.py:346-378` holds the phone
  research's `research_tasks`, `research_sessions`, `research_steps`, `research_urls` and checkpoint 2's three
  caches (`research_searches`, `research_pages`, `research_robots`). No `seen` column and no announcement exist
  for a research answer, so there is no `seen` state to keep working.
- No `features.research` in the features map (`app.py:1049-1062`) and no `UtubotResearch*` file in `common/src`
  or `smarttubetv/src` — the TV's route to a research result is the Inbox, as `:407-408` preferred.
- No research prompt task: `ai-backend/src/utubot/prompts.py:23-26` is `TASKS = (TASK_SUMMARY, TASK_GLANCE,
  TASK_CUTS)`, and the only "worth watching" prompt is the summary's `worth-it` (`prompts.py:367-379`). The
  checkpoint's "each built-in request" (fact-check, worth watching, other points of view) are the struck design's
  prompts; nothing of that kind ships, so there is nothing for the owner to run from the TV.
- The rollback the issue names does not exist either: `ResearchConfig` (`config.py:676-682`) has no `enabled`
  field, and the research-mode switch is `[researchmode] enabled` (`config.py:858-864`, off by default), read by
  the search and fetch entry points the agent tools use (`research_tools.py:28-30`, `:259`). The plan's own
  rollback line (`:578-580`, "`[research] enabled` (default `false`)") is stale for the same reason: the
  `[research]` section is the landed phone research's.
- The shipped research is a phone feature by contract: `ai/CONTRACT.md:1808-1809` ("Clients: the phone page
  `/phone/` ... the TV app has no UI for it (it is a phone feature)") and `:1821` ("Clients: phone only (the TV
  does not ask questions). Browser extension: n/a; the `phone-research` row of the parity matrix covers it").
  The extension's side is that row: `ai/BROWSER_EXTENSION_PLAN.md:429`.
- Its dependency never landed: checkpoint 1 (#170) is open with no merged pull request, and the plan's order
  (`:593-595`) puts 7 last.

## What the docs already carry

The shipped research is documented where the issue asked for docs: `ai/CONTRACT.md` "Phone research" and its
addenda (`:1760`, `:1814`, `:1823`, `:1840`, `:1853`, `:1926`, `:2483`) with a "Clients" line each,
`docs/server.md:857-889` ("Phone research": the routes, the pipeline stages, the `[research]` keys) and
`docs/server.md:163-174` (`[researchmode]`, the owner command `utubot research-probe`), `docs/server.md:1160`
(the server settings route for `[research]`), and both devlogs (`ai-backend/DEVLOG.md:141-186` for checkpoint 2,
`DEVLOG-utubot.md` for the Inbox, auto-scroll and the phone research). `ai-backend/AGENTS.md` carries no
research-specific line (its 70 lines have none); the 2.9 safety rules it was to carry in three lines belong to
the struck pipeline, and the shipped research's safety rules live in `ai/CONTRACT.md` and the general rules of
`ai-backend/AGENTS.md:31-34` (never a URL in a log line) and `:51-58` (tests never reach YouTube).

## What stays open, and where

- The plan that replaces these checkpoints was never committed: `research-agent-tools-plan.md` is named by
  `ai/RESEARCH_MODE_PLAN.md:569` and `ai-backend/tests/test_research_tools.py:1`, but no file of that name is in
  the tree. Until it is committed, no issue of this repository owns the successor's hook-up and switch-on
  (E0 to E12).
- The owner's own steps are outside this repository and were never the agent's: enabling research on his server
  (`[researchmode] enabled`, `[research] search_url` and the rest, `docs/server.md:163-174`, `:857-889`) and
  running the answers he wants on his videos. If the owner still wants the struck TV research menu, announcement
  or Processed line for the shipped pipeline, it is a new plan against `research.py` and
  `POST /v1/me/research` (or a committed Part 4).
- The sibling issues inside the retired range carry the same fate: #567 and #568 were closed by UTB-1220 and
  UTB-1221, #569 by UTB-1222, #570 by UTB-1223. This pass acted only on #571.

Not re-run here: no tests, no build. The evidence above is read from the tree, the merged pull requests and the
issue timeline.
