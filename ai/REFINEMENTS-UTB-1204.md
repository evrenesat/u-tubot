# UTB-1204 refine: #193 "Find better takes" (outcome a)

Refined 2026-12-18 per playbooks/refine.md, outcome (a): implementable but unstructured.

Changes made on github.com/evrenesat/u-tubot issue #193:

- Body: added a **Current status** section (still open, nothing built; it is checkpoint 3b
  of ai/RESEARCH_MODE_PLAN.md section 2.13, tracked as #572; RESEARCH_MODE_PLAN checkpoints 3 to 7
  are superseded by the research-agent-tools plan, Part 4, while 2.13 is not superseded but names
  that plan's pipeline and its contract is still to be written) and an **Expected** section:
  - the 2.13 contract (ranking inputs, reason wording, app-side search route, how its results
    reach the backend) recorded in the plan before code, on the surviving pipeline;
  - the owner's example video (the long Turkish clickbait-marked one) returns takes that pass
    his check on his server, recorded in the devlog;
  - the TV shows a row of search results with the "why this" line per video; a ready result
    lands in the Inbox;
  - offline tests pass: the invented set's fake web gains video results, the app-side search is
    a fake, no real model and no network in tests;
  - cost and time measured like every research run.
- Label: `tier:heavy` added.

No code changed and no PR opened: the playbook says a refine per (a) is left for intake,
which takes it from ready. #193 stays open for intake.