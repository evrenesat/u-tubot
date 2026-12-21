# PR review automation (UTB-1286)

This document describes the scripts and setup needed for the watchdog's PR review automation.

## Required scripts on p100

The watchdog calls these scripts from `/root/code/temp/` (or wherever configured). They must exist
on the p100 host:

### `/root/code/temp/reviews-final.sh`

Runs the final review chain on a worker PR. Arguments: `PR_NUMBER HEAD_REF`

This script should:
1. Add the `utubot-final-review` label to the PR
2. Trigger the final review (e.g., run the review script from `/root/code/temp/reviews-20261221/chain.sh`)
3. The review should check the PR against the plan, invariants, and behavior section

Example implementation:
```bash
#!/bin/bash
set -euo pipefail

PR_NUM="$1"
HEAD_REF="$2"

# Strip WIP label if present
gh pr edit "$PR_NUM" -R evrenesat/u-tubot --remove-label "WIP"

# Run the final review chain
/root/code/temp/reviews-20261221/chain.sh "$PR_NUM"
```

### `/root/code/temp/forge_merge.py`

Merges an approved PR. Arguments: `PR_NUMBER`

This script should:
1. Check that the PR is approved and all checks pass
2. Merge the PR (squash merge to keep history clean)
3. Return 0 on success, non-zero on failure

This can be a simple wrapper around `gh pr merge`:
```python
#!/usr/bin/env python3
import subprocess
import sys

def main():
    if len(sys.argv) != 2:
        print("Usage: forge_merge.py PR_NUMBER", file=sys.stderr)
        sys.exit(1)
    
    pr_num = sys.argv[1]
    result = subprocess.run(
        ["gh", "pr", "merge", pr_num, "-R", "evrenesat/u-tubot", "--squash"],
        capture_output=True, text=True
    )
    
    if result.returncode != 0:
        print(f"Failed to merge PR {pr_num}: {result.stderr}", file=sys.stderr)
        sys.exit(1)
    
    print(f"Successfully merged PR {pr_num}")
    print(result.stdout)

if __name__ == "__main__":
    main()
```

### `/root/code/temp/queue-fix-round.sh`

Queues a fix round on the same branch for a PR that needs changes. Arguments: `PR_NUMBER HEAD_REF`

This script should:
1. Read the review comments from the PR
2. Notify the worker (e.g., create a Conduktor task or comment on the existing task)
3. The worker should push fixes to the same branch (not create a new PR)

Example:
```bash
#!/bin/bash
set -euo pipefail

PR_NUM="$1"
HEAD_REF="$2"

# Get the PR title and branch
PR_TITLE=$(gh pr view "$PR_NUM" -R evrenesat/u-tubot --json title --jq .title)

# Extract the UTB record from the branch name
UTB_RECORD=$(echo "$HEAD_REF" | grep -oE 'UTB-[0-9]+')

# Comment on the task to notify the worker
conduktor comment "$UTB_RECORD" \
  "Fix round requested for PR #$PR_NUM. Review found issues that need to be fixed. Push fixes to the same branch: $HEAD_REF"

echo "Queued fix round for PR #$PR_NUM on branch $HEAD_REF"
```

## Configuration

The watchdog's `act()` function references these paths:
- `review_script = "/root/code/temp/reviews-final.sh"`
- `merge_script = "/root/code/temp/forge_merge.py"`
- `fix_script = "/root/code/temp/queue-fix-round.sh"`

If these scripts live elsewhere, update the paths in `scripts/watchdog/watchdog.py` in the
`pr_final_review`, `merge_pr`, and `queue_fix_round` action handlers.

## GitHub CLI setup

The scripts need GitHub CLI (`gh`) authenticated with a token that can:
- Read PRs and reviews
- Add/remove labels
- Merge PRs
- Read/write comments

The watchdog already uses `gh` for read-only operations (see `probe.py`). The merge action needs
write permissions.

## State tracking

The watchdog tracks PR fix rounds in `state.json` under `pr_changes_requested`:
```json
{
  "pr_changes_requested": {
    "123": 1,
    "456": 2
  }
}
```

This prevents infinite fix loops: after 2 rounds, the watchdog escalates to the coordinator.

## Testing

To test the automation without running it:

```bash
# Dry run (no actions, just shows what would happen)
python3 scripts/watchdog/watchdog.py --dry-run
```

To test with real PRs:
1. Create a test PR on a `conduktor/UTB-TEST` branch
2. Run the watchdog (or wait for the next timer)
3. Check that it proposes the right actions
4. Let it run and verify the scripts execute correctly

## Logs

The actions log to:
- `/root/code/temp/utubot-watchdog/pr-reviews.log` — final review runs
- `/root/code/temp/utubot-watchdog/pr-merges.log` — merge runs
- `/root/code/temp/utubot-watchdog/pr-fixes.log` — fix round queues

Check these logs if an action fails or doesn't work as expected.