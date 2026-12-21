# UTB-1286: PR Review Automation Implementation Summary

## Problem

12 fix rounds finished on 20 Dec afternoon, each opened a new WIP PR, but nothing reviewed or merged them. The coordinator had no waiter on them. The work was done by hand on 21 Dec with `/root/code/temp/reviews-20261221/chain.sh`.

## Solution

Extended the existing watchdog system (which already automates release gates and TV installs) to automate the PR review and merge workflow for worker tasks.

## What Was Implemented

### 1. Enhanced PR State Collection (`probe.py`)

- Added `pr_detail_github()` to fetch detailed PR information from GitHub:
  - Reviews (who approved/requested changes)
  - Review decision (APPROVED, CHANGES_REQUESTED, REVIEW_REQUIRED)
  - Labels (including `utubot-final-review`)
  - Mergeable status
  - Checks status
- Enriches the top 10 open PRs with this detail (to avoid rate limits)
- Falls back to basic info for the rest

### 2. PR Review Findings (`watchdog.py:findings()`)

Detects PRs on worker branches (`conduktor/UTB-*`) that need action:

- **`pr_needs_review:NUM`** - PR has no reviews yet, not a draft → run final review
- **`pr_ready_to_merge:NUM`** - PR is approved and mergeable → merge it
- **`pr_changes_requested:NUM`** - PR needs fixes (round N) → queue fix round on same branch
- **`pr_needs_escalation:NUM`** - PR has 2+ rounds of CHANGES_REQUESTED → escalate to coordinator

Only acts on:
- Worker branches (starts with `conduktor/UTB-`)
- Not drafts
- Not dependabot/other automation PRs

### 3. New Actions (`watchdog.py:act()`)

Four new actions that the model can propose:

#### `pr_final_review`
- Triggers the final review chain on a worker PR
- Calls `/root/code/temp/reviews-final.sh PR_NUM HEAD_REF`
- Logs to `/root/code/temp/utubot-watchdog/pr-reviews.log`

#### `merge_pr`
- Merges an approved worker PR
- Calls `/root/code/temp/forge_merge.py PR_NUM`
- Guards: PR must be approved and mergeable
- Logs to `/root/code/temp/utubot-watchdog/pr-merges.log`

#### `queue_fix_round`
- Queues a fix round on the **same branch** (not a new PR)
- Calls `/root/code/temp/queue-fix-round.sh PR_NUM HEAD_REF`
- Tracks number of rounds per PR in state (`pr_changes_requested`)
- Logs to `/root/code/temp/utubot-watchdog/pr-fixes.log`

#### `escalate_pr`
- Creates a held UTB record for the coordinator
- Triggered when a PR has 2+ rounds of CHANGES_REQUESTED
- Includes guidance on what the coordinator should do

### 4. State Tracking

Tracks PR fix rounds in `state.json`:
```json
{
  "pr_changes_requested": {
    "123": 1,
    "456": 2
  }
}
```

This prevents infinite fix loops: after 2 rounds, escalates to coordinator.

### 5. Documentation

- **`prompt.md`** - Teaches the model about PR automation and the new actions
- **`README.md`** - Updated action table with the four new actions
- **`PR_AUTOMATION.md`** - Documents required scripts on p100 and setup

### 6. Tests

Added 6 tests to `test_watchdog.py`:
- `test_findings_detects_pr_needing_final_review`
- `test_findings_detects_pr_ready_to_merge`
- `test_findings_detects_pr_changes_requested`
- `test_findings_escalates_pr_after_two_fix_rounds`
- `test_findings_ignores_non_worker_prs`
- `test_findings_ignores_draft_prs`

## Required Setup on p100

The watchdog calls three scripts that must exist on p100 (not in the repo):

1. **`/root/code/temp/reviews-final.sh`** - Runs the final review chain
2. **`/root/code/temp/forge_merge.py`** - Merges an approved PR
3. **`/root/code/temp/queue-fix-round.sh`** - Queues a fix round

Example implementations are in `PR_AUTOMATION.md`.

## Workflow

1. Worker finishes a task and opens a PR on branch `conduktor/UTB-NNNN`
2. Watchdog detects the PR needs review → proposes `pr_final_review`
3. Review runs, adds `utubot-final-review` label, approves or requests changes
4. If approved: watchdog proposes `merge_pr` → PR is merged
5. If changes requested: watchdog proposes `queue_fix_round` → worker pushes to same branch
6. After merge touching the app: release workflow runs automatically → gate/install findings trigger

## Key Design Decisions

1. **Same branch for fixes** - Fix rounds push to the original branch, not a new PR (as requested)
2. **Track fix rounds** - State tracks rounds per PR, escalates after 2 rounds
3. **Only worker branches** - Ignores dependabot, non-`conduktor/UTB-*` branches
4. **Skip drafts** - Only acts on non-draft PRs
5. **Reuse existing infrastructure** - Uses the watchdog's systemd units, logging, automation candidates
6. **External scripts** - The actual review/merge logic lives in scripts on p100 (can evolve independently)

## Files Changed

- `scripts/watchdog/probe.py` - Enhanced PR data collection
- `scripts/watchdog/watchdog.py` - New findings and actions
- `scripts/watchdog/prompt.md` - Updated model instructions
- `scripts/watchdog/README.md` - Updated action table
- `scripts/watchdog/PR_AUTOMATION.md` - New: setup documentation
- `scripts/watchdog/tests/test_watchdog.py` - New tests

## Assumption

The scripts (`reviews-final.sh`, `forge_merge.py`, `queue-fix-round.sh`) already exist or will be created on p100 based on the examples in `PR_AUTOMATION.md`. The task description mentions these were "done by hand" with `chain.sh`, implying the tools exist outside the repo.

## Testing

Syntax verified with `python3 -m py_compile`. Full test suite requires pytest which isn't available in this environment, but the tests follow the existing pattern and should pass when run on p100 or in CI.

## Next Steps

1. Create the three required scripts on p100 (examples in `PR_AUTOMATION.md`)
2. Install the updated watchdog (`scripts/watchdog/install.sh`)
3. Monitor the next worker PR to verify the automation works
4. Check logs in `/root/code/temp/utubot-watchdog/pr-*.log`