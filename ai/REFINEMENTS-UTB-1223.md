# UTB-1223 refine: #570 "Research mode checkpoint 6: clients — TV, web UI, extension parity (ai/RESEARCH_MODE_PLAN.md)" (outcome c)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (c): the plan that owns this checkpoint strikes it,
and the research clients that shipped are different ones — the `/phone/` web page and the Android phone
app, with no TV UI, no web UI research page and the extension's side as the `phone-research` parity row.
The issue was closed with its evidence at 11:58Z
(<https://github.com/evrenesat/u-tubot/issues/570#issuecomment-7839679285>).
No PR and no owner card: the plan already answers the point, and the playbook forbids a card for a closure.

## What the issue asks

Owner approved the plan (Q70, 2026-11-26) and the issue says to implement exactly checkpoint 6 of
`ai/RESEARCH_MODE_PLAN.md` (Part 2 section 4; design 2.7 and 2.8): the clients — the TV menu entry and
preset dialog, `UtubotResearchFollower`, the ready announcement over browse and player without pausing,
the result view (Summary overlay fed by `UtubotResearchModel`, sources as numbered site names, Phone QR),
the Processed line, the web UI result and progress pages and the home list entry, and
`scripts/emulator_mock_backend.py` research routes with `--research-delay`; the extension side is its
parity row. Expected: `UtubotResearchParserTest`, `UtubotResearchFollowerTest` and
`UtubotResearchModelTest` pass, `UtubotProcessedTilesTest` extended, an emulator run recorded in
`docs/development.md`, `test_webui.py` passing with the research page rules, old clients unchanged,
`ai/APP_INTEGRATION.md` listing every touched file. Depends on checkpoint 1 (#170). Refs epic #161.

## What the plan says

Row 6 of Part 2 section 4 is struck: `ai/RESEARCH_MODE_PLAN.md:590` reads `**SUPERSEDED** by
research-agent-tools-plan (Part 4): Clients: TV menu, dialog, follower, announcement, result view, QR,
Processed line; web UI result and progress pages; extension side per 2.8`. The same marker is on rows
3 to 5 and 7 (`:587-591`), and `:569-575` explain it: the research-agent-tools plan (Part 4, "Challenge
this video", checkpoints E0 to E12) replaces checkpoints 3 to 7 of this plan — "the pipeline with its
prompt sets and its `research_requests` and `research_results` tables, the old routes, the old TV client
design (`UtubotResearch*`, the menu entry and dialog, the Processed line) and the old 2.11 evaluation" —
and what is kept is checkpoint 0 and checkpoint 2. The marker came in with PR #573 (commit `0011861b4`,
2026-12-06). The issue asks an agent to implement a row the plan no longer owns.

The plan's own TV contingency already happened: `:407-408` says "If #160 lands before checkpoint 6, the
TV opens research results through the Inbox's text view and its next/previous." #160 (the Inbox) is
closed and shipped, so that is the TV's route to a research result.

## What the code says (checked on `main`, c1368e2e2)

None of the named deliverables exists, and the shipped design says they should not.

- No TV client: no `UtubotResearch*` file in `common/src` (the struck design's classes), and no
  `features.research` in the features map (`ai-backend/src/utubot/app.py:1049-1061`). The TV reaches
  research results through the Inbox (#160, closed): `common/.../utubot/UtubotInboxSection.java:87`
  (`R.string.utubot_research`), `UtubotModels.java:774` (`RESEARCH = "research"`), and the Processed
  shelf already flags a video with a ready research answer from the Inbox item
  (`ai-backend/src/utubot/shelf.py:70`, `:140`), which is what `UtubotProcessedTilesTest` tests.
- No web UI research page: `ai-backend/src/utubot/web/ui/js/pages/` holds 20 pages (account to
  updates), none of them `research.js`, and `ai-backend/tests/test_webui.py` has no research page to
  test. The shipped research client is the `/phone/` page (`web/ui/js/phone/`, driving
  `POST /v1/me/research`), not a page of the struck 2.7 routes.
- No mock routes: `scripts/emulator_mock_backend.py` has no research route and no `--research-delay`.
- The dependency never landed: checkpoint 1 (#170) is open with no merged pull request, and its
  tables, routes and flags (`research_requests`, `GET /v1/videos/{id}/research`, `features.research`,
  the Processed field of 2.7) are exactly what `:569-575` strikes and the shipped contract replaced.
  The plan's own order says "6 may start once 1 has landed"; it has not.
- The shipped research is a phone feature with its own clients: `ai/CONTRACT.md:1808-1809` (Phone
  research addendum, UTB-646, 2026-12-01): "Clients: the phone page `/phone/` ... the TV app has no UI
  for it (it is a phone feature); the extension row is `phone-research` in the parity matrix."
  `:1821`: "Clients: phone only (the TV does not ask questions). Browser extension: n/a; the
  `phone-research` row of the parity matrix covers it." Built by PR #434 (merged, `1a3d46566`) and the
  phone app work around it.
- The extension side is covered: `ai/BROWSER_EXTENSION_PLAN.md:429` is the `phone-research` row —
  "Phone web page `/phone/` first (it is a web page, so the extension can open it in a tab from the
  panel). A panel tab that asks about the watch page is planned, not built yet; until then this row is
  the extension side of the parity box | Same". The issue's own extension side ("its parity row")
  exists under this name, per the transition rule of `AGENTS.md`.

## What the Expected asked for that is no longer work

- The TV menu, dialog, follower, announcement, result view and QR: the struck `UtubotResearch*` design;
  the shipped feature is phone-only by contract, and the TV's exposure to research results is the Inbox
  (#160) with its text view and next/previous, which the plan already preferred when it landed first.
- The Processed line change: the shipped Processed shelf carries the research flag from the Inbox item
  (`shelf.py:140`); no checkpoint 6 change to it is planned anywhere.
- The web UI result and progress pages: the research client is the `/phone/` page itself, and the
  struck 2.7 routes they would render do not exist.
- The mock's research routes with `--research-delay`: they would mock struck routes that no client will
  call; the emulator suite has no research step to keep working.

## What stays open, and where

- The plan that replaces these checkpoints was never committed: `research-agent-tools-plan.md` is named
  by `ai/RESEARCH_MODE_PLAN.md:569` and `ai-backend/tests/test_research_tools.py:1`, but no file of that
  name is in the tree. Until it is committed, no issue of this repository owns the successor's client
  checkpoints (E0 to E12).
- If the owner still wants a TV or extension research UI for the shipped pipeline, it is a new plan
  against `research.py` and `POST /v1/me/research` (or a committed Part 4). The extension's side of the
  parity box is already answered by the `phone-research` row.
- The sibling issues inside the retired range — #569 (checkpoint 5) and #571 (checkpoint 7) — carry the
  same fate; #567 and #568 were closed the same way by UTB-1220 and UTB-1221. This pass acted only on
  #570.

## Why not (a), (b) or (d)

Not (a): the issue already carries its Expected section, and labelling it `tier:heavy` would queue a
heavy task to build TV, web UI and mock clients for routes and tables the plan struck and the shipped
contract excludes ("the TV app has no UI for it"). Not (b): it is one client deliverable for one struck
design, not an epic. Not (d): no owner decision is missing; the plan settles the point at `:590` and
`:569-575`, the contract settles the clients at `:1808-1809` and `:1821`, and the playbook forbids a
card for a closure.

Not re-run here: no tests and no build. The evidence above is read from the tree, the merged pull
requests and the issue timeline; the closure comment carries the same facts.