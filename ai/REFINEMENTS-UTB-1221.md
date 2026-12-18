# UTB-1221 refine: #568 "Research mode checkpoint 4: measurement and model choice (ai/RESEARCH_MODE_PLAN.md)" (outcome c)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (c): the checkpoint is retired by the plan that
owns it and the pipeline it was to measure was never built. The issue was closed with its evidence at
11:35Z (<https://github.com/evrenesat/u-tubot/issues/568#issuecomment-7839177471>). No PR and no owner
card: the plan already answers the point, and the playbook forbids a card for a closure.

## What the issue asks

Owner approved the plan (Q70, 2026-11-26) and the issue says to implement exactly checkpoint 4 of
`ai/RESEARCH_MODE_PLAN.md` (Part 2 section 4, design 2.2 and 2.11): `scripts/research_bench.py` runs
the invented set against the real models for four alias combinations (all `fast`; `fast`/`fast`/`coder`;
`fast`/`fast`/cloud; `coder` everywhere) with searches and pages frozen, `utubot research-record` plus
the real set once decision 6 is answered, the 20-statement support sample, and the pick by the rule of
2.2. Expected: `ai-backend/fixtures/research/CHOICE-<date>.md` with the table and the pick, the defaults
of 2.2 and Part 1's time and cost table corrected to the measured numbers, or a stop and report if no
combination passes the bar of 2.11, and `test_research_bench.py` passing. Depends on checkpoint 3 (#567).

## What the plan says

Row 4 of Part 2 section 4 is struck: `ai/RESEARCH_MODE_PLAN.md:588` reads `**SUPERSEDED** by
research-agent-tools-plan (Part 4): Measurement and model choice ...`. The same marker is on rows 3, 5,
6 and 7 (`:587`, `:589-591`) and on the pipeline steps of 2.2 (`:159-164`), and `:553` with `:569-575`
explain it: the research-agent-tools plan (Part 4, "Challenge this video", checkpoints E0 to E12)
replaces checkpoints 3 to 7 of this plan, and checkpoint 5 (the research browser) is re-scoped rather
than dropped. The marker was added by PR #573 (2026-12-06), the checkpoint 2 pull request.

## What the code says (checked on `main`, c1368e2e2)

Nothing for a bench to drive exists, and the model choice the checkpoint was to settle is made
elsewhere.

- The package is checkpoint 2 only: `ai-backend/src/utubot/researchmode/` holds `search.py`, `fetch.py`,
  `extract.py`, `store.py`, `urls.py`, `body.py` and `probe.py`. There is no pipeline, no plan step, no
  per-point reading step and no writing step, so the four alias combinations of 2.2 have nothing to
  configure. `[researchmode]` is off by default (`ai-backend/config.example.toml:412-413`) and the
  package is unused until a pipeline lands (`ai-backend/DEVLOG.md:141`, 2026-12-06).
- None of the named deliverables exists: no `ai-backend/scripts/research_bench.py` (the scripts are
  `cut_bench.py`, `eval_intent.py`, `probe_tools.py`, `try_subtitles.py`), no
  `ai-backend/fixtures/research/` (the fixtures are `cuts/`, `youtube/` and
  `cuts-scores-2026-11-20.json`), no `ai-backend/tests/test_research_bench.py`, and no
  `utubot research-record` — `ai-backend/src/utubot/cli.py:359` is `cmd_research_probe`, the only
  research command.
- The dependency is retired too: #567 (checkpoint 3, "the pipeline with mock models") is superseded and
  was never landed, so the invented set and the runner it names have no producer.
- The shipped research is a different feature with a different model choice: `ai-backend/src/utubot/research.py`
  runs a fixed pipeline (screen context and nearby transcript lines, one vision call, one query-planning
  call, SearXNG, page reads, one JSON writer) and takes its aliases from configuration —
  `[research] quick_model`, `accurate_model`, `plan_model`, `vision_model`
  (`ai-backend/config.example.toml:350-353`, `docs/server.md:869`). Choosing the alias per feature with
  measured cost and time is #148, closed. No research `CHOICE-<date>.md` exists anywhere in the tree.

## What the Expected asked for that is no longer work

- `CHOICE-<date>.md` for research, and the pick by the rule of 2.2: the rule measures rating accuracy,
  citation validity and support, coverage and injection resistance of a per-point plan/read/write
  pipeline that the plan retired. There is no such pipeline to bench.
- Correcting the defaults of 2.2 and Part 1's time and cost table to measured numbers: 2.2 is struck in
  the plan, and the tables it feeds describe a request that is not what shipped.
- `test_research_bench.py`: the runner it would test does not exist, and writing one now would test a
  bench of a retired design.

## What stays open, and where

- Measuring research on the owner's engines, if the owner still wants it, is a new plan against the
  shipped pipeline in `research.py` (its steps, its four aliases, its per-request cost and time). The
  Part 4 plan that was meant to replace these checkpoints was never committed to the tree, so no issue
  of this repository owns that measurement today.
- The sibling issues that name the same superseded checkpoints — #567, #569, #570, #571, #572 and #170 —
  carry the same fate. This pass acted only on #568; closing or re-scoping the rest is other work.

## Why not (a), (b) or (d)

Not (a): the issue already carries its Expected section, and adding `tier:heavy` would queue a heavy
task to build a bench for a design the plan struck. Not (b): it is one measurement, not an epic, and
its halves (the bench and the pick) are one goal with no producer. Not (d): no owner decision is
missing — `ai/RESEARCH_MODE_PLAN.md:588` settles the point, and decision 6 (the six evaluation videos)
only ever fed this checkpoint.

Not re-run here: no tests and no build. The evidence above is read from the tree, the merged pull
requests and the issue timeline; the closure comment carries the same facts.