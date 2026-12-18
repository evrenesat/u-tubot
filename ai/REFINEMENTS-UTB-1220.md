# UTB-1220 refine: #567 "Research mode checkpoint 3: the pipeline with mock models (ai/RESEARCH_MODE_PLAN.md)" (outcome c)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (c): the plan that owns this checkpoint strikes it,
and the pipeline it asked for was never built in that shape — the research that shipped is a different
pipeline, already built and already exercised with mock models. The issue was closed with its evidence at
11:38Z (<https://github.com/evrenesat/u-tubot/issues/567#issuecomment-7839233884>). No PR and no owner
card: the plan already answers the point, and the playbook forbids a card for a closure.

## What the issue asks

Owner approved the plan (Q70, 2026-11-26) and the issue says to implement exactly checkpoint 3 of
`ai/RESEARCH_MODE_PLAN.md` (Part 2 section 4, design 2.1, 2.2, 2.3, 2.9, 2.10, 2.11): the research
pipeline with mock models — per-point plan, two search rounds, read, write, checker, renderer, budgets,
round 2, events, stats, the job tag and the cost read, resume, the result cache and `refresh` — plus the
invented evaluation set (`ai-backend/fixtures/research/synthetic/`) and its runner, and the final texts of
the three built-in research prompts. Expected: the invented set passes end to end in CI with scripted
answers (injection, refused, oversize and deny-list pages), every row of the failure table 2.10 produces
its documented result, the gateway's job-usage route recorded in 2.2, and
`test_research_pipeline.py`, `test_job_report.py` and `test_config.py` passing. Depends on checkpoint 2
(#566). Refs epic #161.

## What the plan says

Row 3 of Part 2 section 4 is struck: `ai/RESEARCH_MODE_PLAN.md:587` reads `**SUPERSEDED** by
research-agent-tools-plan (Part 4): The pipeline with mock models ...`. The same marker is on rows 4 to 7
(`:588-591`) and on the pipeline stages of 2.1 (`:159-164`), and `:553` with `:569-575` explain it: the
research-agent-tools plan (Part 4, "Challenge this video", checkpoints E0 to E12) replaces checkpoints 3
to 7 of this plan — "the pipeline with its prompt sets and its `research_requests` and `research_results`
tables, the old routes, the old TV client design ... and the old 2.11 evaluation" — and what is kept is
checkpoint 0 and checkpoint 2. The marker was added by PR #573 (commit `0011861b4`, 2026-12-06), the
checkpoint 2 pull request. The issue asks an agent to implement a row the plan no longer owns.

## What the code says (checked on `main`, c1368e2e2)

None of the named deliverables exists, and none can be written as specified.

- No request or result table: `ai-backend/src/utubot/db.py:367-376` creates only checkpoint 2's
  `research_searches`, `research_pages` and `research_robots`. No `research_requests`, no
  `research_results`, no `stage_cache` plan or notes rows of 2.6.
- No prompt task: `ai-backend/src/utubot/prompts.py:26` is `TASKS = (TASK_SUMMARY, TASK_GLANCE,
  TASK_CUTS)`; the word `research` does not appear in that file, so there is no `research-fact-check`,
  `research-worth-it` or `research-viewpoints` to give a final text, and no `prompts/example-set.json`
  research prompt.
- No routes and no feature flag: `ai-backend/src/utubot/research_routes.py` serves `/v1/me/research*`
  only (`:41`, `:87`, `:95`, `:106`, `:113`, `:129`, `:138`, `:147`); there is no
  `GET /v1/videos/{id}/research` and `GET /v1/me` lists no `features.research`
  (`ai-backend/src/utubot/app.py:1049-1061`).
- No model aliases: `[llm.research_plan]`, `[llm.research_read]` and `[llm.research_write]` of 2.2 are
  nowhere in `src/` or `config.example.toml`. `[research]` in the code is not this plan's section — it is
  the phone research config (`ai-backend/src/utubot/config.py:676-682`).
- No evaluation set and no runner: `ai-backend/fixtures/` holds `cuts/`, `youtube/` and
  `cuts-scores-2026-11-20.json`; `ai-backend/scripts/` holds `cut_bench.py`, `eval_intent.py`,
  `probe_tools.py` and `try_subtitles.py`; there is no `tests/test_research_pipeline.py` and no
  `utubot research-record` (`ai-backend/src/utubot/cli.py:359` is `cmd_research_probe`, the only research
  command).
- What landed instead is a shipped pipeline with the same shape of work: `ai-backend/src/utubot/research.py`
  is a fixed pipeline (screen context, vision, query plan, SearXNG, page reads, one JSON writer; steps at
  `:66`) with a validated block schema, one repair, a text fallback, an answer cache, a requeue after a
  restart and a long poll, behind `POST /v1/me/research` (contract "Phone research",
  `ai/CONTRACT.md:1760-1763`). The agent tools of the same successor plan are in
  `ai-backend/src/utubot/research_tools.py:1-10` (one `TOOLS` registry for the agent loop).
- "With mock models" is already how it is tested, offline: `ai-backend/tests/test_research.py` (79 tests)
  drives that pipeline with a scripted model and a fake world; `ai-backend/tests/researchmode_world.py:1-6`
  stands in for SearXNG and for pages through one `MockTransport`, never the network;
  `ai-backend/tests/test_research_tools.py:1` names itself "checkpoint C1 of
  `research-agent-tools-plan.md`" and uses a `FakeLLM` (`:49`). Budget and search outage, invalid-reply
  repair, restart resume and the answer cache each have their row there.

## What the Expected asked for that is no longer work

- The invented set and its runner: they exist to prove a per-point plan/read/write pipeline rates claims
  from fetched pages. That pipeline is struck; the shipped one answers a question about the screen and is
  tested by `tests/test_research*.py` already.
- "Every row of 2.10 produces its document": 2.10 describes the struck request and result document, and
  the tables it names do not exist.
- The job-usage route recorded in 2.2: 2.2 is struck, and the `job_tag`/`cost_usd` fields it feeds belong
  to a result row that was never created.
- Final texts for the three built-in prompts: the `research` prompt task they would belong to is not in
  `prompts.py`, and adding it would add a task no route reads.

## What stays open, and where

- The plan that replaces these checkpoints was never committed: `research-agent-tools-plan.md` is named by
  `ai-backend/tests/test_research_tools.py:1` and `ai/RESEARCH_MODE_PLAN.md:569`, but it is in no ref of
  this clone and not on the default branch (a code search finds only those two references). Until it is
  committed, no issue of this repository owns the fact-check, worth-watching and viewpoints requests of
  the old plan.
- If the owner still wants them, the work is a new plan against the shipped pipeline in `research.py` (or
  a committed Part 4). A fact-checking voice already exists in the watch-along personas
  (`ai-backend/src/utubot/watchalong/prompts.py:72`).
- The sibling issues inside the retired range — #569 (checkpoint 5), #570 (checkpoint 6) and #571
  (checkpoint 7) — carry the same fate; #568 (checkpoint 4) was closed the same way at 11:35Z by UTB-1221,
  and #566 (checkpoint 2) is closed as landed in PR #573. This pass acted only on #567.

## Why not (a), (b) or (d)

Not (a): the issue already carries its Expected section, and labelling it `tier:heavy` would queue a heavy
task to build a pipeline the plan struck, on tables and routes that do not exist. Not (b): it is one
pipeline with one goal, not an epic — its pieces (plan, read, write, checker, renderer, budgets, the
invented set) are one deliverable with no producer left. Not (d): no owner decision is missing; the plan
settles the point at `:587` and `:569-575`, and the decisions of Part 1 (the fixed pipeline, the three
aliases, the limits) describe the struck design, so nothing is left for the owner to choose here.

Not re-run here: no tests and no build. The evidence above is read from the tree, the merged pull requests
and the issue timeline; the closure comment carries the same facts.
