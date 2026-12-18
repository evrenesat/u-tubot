# UTB-1225 refine: #572 "Research mode checkpoint 3b: better takes (ai/RESEARCH_MODE_PLAN.md)" (outcome a)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (a): implementable but unstructured. One
goal (research finds other videos on the same subject and the TV shows them as search results),
not an epic — the plan makes it one checkpoint with one pull request, and the feature issue #193
already carries the owner's scope — not done, and no owner decision missing, so no card.

Why not outcome (c), the fate of the siblings #567 to #570: those rows are struck **SUPERSEDED**
on `main`. Row `3b` is not struck, it is absent — `main`'s `ai/RESEARCH_MODE_PLAN.md` has no
section 2.13 at all, because revision 2 of the plan was never merged. And the feature is wanted:
#193 is open and its refine of the same day records that 3b and 2.13 are not superseded.

Changes made on github.com/evrenesat/u-tubot issue #572:

- Body: the owner's text and the **Expected** section unchanged; a **Current status** section added
  with what an implementer needs, checked on `main` at `c1368e2e2`:
  - section 2.13 and the `3b` row exist only on the unmerged branch `conduktor/UTB-963`
    (`fc60d3487`, "research mode plan revision 2"); `gh pr list --search UTB-963` finds no pull
    request and `git branch --contains` finds no merge, so the contract has to be written onto
    `main` first, on the pipeline that survives, as #193's Expected says;
  - the named dependency is retired: #567 (checkpoint 3) is closed as superseded, and #568, #569
    and #570 were closed the same way;
  - nothing is built: `TOOLS` in `ai-backend/src/utubot/research_tools.py:541` is captions,
    search_web, read_page, screen, transcribe, frames, and `TASKS` in
    `ai-backend/src/utubot/prompts.py:26` is summary, glance, cuts; no `takes` anywhere;
  - the pipeline that survives is the shipped one: `ai-backend/src/utubot/research.py` (context,
    vision, plan, search, read, write; `STEP_*` at `:66`) with those tools, behind
    `POST /v1/me/research` (`ai/CONTRACT.md:1766`). 2.13's "stages 1 and 2" and its new `takes`
    stage must be re-expressed on it, and the backend still never calls YouTube;
  - the TV half is new surface: research is phone-only today
    (`ai/CONTRACT.md:1808-1809`, "the TV app has no UI for it"), so the row of search results and
    the Inbox landing are new TV work and the extension needs its parity row (AGENTS.md, "Two
    clients, one feature set");
  - tests stay offline: no real model, no network, no YouTube (plan 2.12, AGENTS.md).
- Labels: `tier:heavy` added; `backlog` removed (an auto-intake exclude label, so the issue could
  never be promoted). A comment records the change and why.

Two points settled from the rules, not asked:

- Which pipeline the `takes` stage attaches to. #193's Expected answers it: "on the pipeline that
  survives (the research-agent-tools plan's tools), not on the superseded stages". The shipped
  `research_tools.py` registry is that plan's shape (`ai-backend/tests/test_research_tools.py:1`
  names itself checkpoint C1 of it), so the work builds there and no card is needed.
- Whether the TV renders takes at all, given research is phone-only. #193 and #572 both ask for
  the TV row, and the plan's own TV contingency (Inbox text view) already landed, so the surface
  is in scope; the extension parity row follows from AGENTS.md.

Assumption: taking the `backlog` label off is part of "so it becomes agent-ready" — the playbook
adds the tier label and leaves the intake label to the normal intake, and intake cannot promote an
issue that carries an exclude label (the same reasoning as UTB-1218 on #185). Reversible by the
owner with one label.

For the conductor: the first step of this checkpoint is a plan change, not code — record the 2.13
contract on `main` against the shipped pipeline (either by merging revision 2 of
`ai/RESEARCH_MODE_PLAN.md` from `conduktor/UTB-963` and re-basing it, or by writing the section
fresh). Until that lands, an implementer told to "follow section 2.13" finds nothing on `main`.
The sibling #193 is the feature issue and stays open beside it.

No code changed and no pull request opened: the playbook leaves a refine per (a) for intake, which
takes it from ready. #572 stays open with `tier:heavy` only.