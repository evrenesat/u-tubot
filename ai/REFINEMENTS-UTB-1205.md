# UTB-1205 refine: #424 "Later: show only unfinished work; finished videos leave Later" (outcome a)

Refined 2026-12-18 per playbooks/refine.md, outcome (a): implementable but unstructured. One
issue, one goal, three clients of the same feature — not an epic.

Changes made on github.com/evrenesat/u-tubot issue #424:

- Body: kept the owner's problem and cause, and added an **Expected** acceptance list:
  - `GET /v1/shelf` answers two groups, `waiting` then `processing`; `ready` leaves the answer,
    `GROUP_ORDER` and the item's `state`, and `ai/CONTRACT.md` ("Later shelf (addendum,
    2026-11-30, issue 16)") is rewritten to match, including the group rule and the `limit` order;
  - a video leaves Later only when all of its work is done: one finished and one running job keeps
    it in Later, still `processing`, until the running one ends;
  - TV (`UtubotLaterSection`, `UtubotLaterOpen`, `UtubotModels.ShelfState`, the `utubot_later_*`
    strings) and the web UI page `ai-backend/src/utubot/web/ui/js/pages/later.js` show the two
    groups and one short "Nothing waiting" line when Later is empty; opening a finished result
    stays in Inbox / Processed;
  - the extension's Later page is not built, so its side is the `later-shelf` row of the parity
    matrix in `ai/BROWSER_EXTENSION_PLAN.md` (section 3), rewritten in the same pull request;
  - the tests that cover the move (waiting → processing → gone), the mixed finished/running case
    and the empty case: `ai-backend/tests/test_shelf.py`, `ai-backend/tests/js/later.test.mjs`,
    `UtubotShelfParserTest`, `UtubotLaterSectionTest`, `UtubotShelfClientTest`,
    `BrowsePresenterLaterTest`;
  - unchanged: no new storage, nothing reaches YouTube or a model, another user's rows are never
    combined, Inbox and Processed keep what they show.
  Plus **Out of scope** (redesigning Inbox / Processed, building the extension page) and the
  owner's **Done when**.
- Label: `tier:heavy` added.

Current status, checked on `main` (c1368e2e2): the work is not done. `ShelfService.groups` still
returns three groups with `ready` (`ai-backend/src/utubot/shelf.py`), `pages/later.js` still
renders three cards, and the TV side still names a ready tile with `utubot_later_message`,
`utubot_later_empty` and `utubot_later_ready` in `common/src/main/res/values/utubot_strings.xml`.

Assumption: the extension's Later page does not exist yet — `ai/BROWSER_EXTENSION_PLAN.md` row
`later-shelf` reads "Not built yet; this row is the extension side until checkpoint 18" — so the
issue's "browser extension: no ready group" is read as rewriting that parity row in the same pull
request (AGENTS.md, "Two clients, one feature set"). An owner rule settles it, so no owner card.

No code changed and no PR opened: the playbook leaves a refine per (a) for intake, which takes it
from ready. #424 stays open with `tier:heavy`.