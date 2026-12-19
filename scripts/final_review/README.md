# u·tubot final reviewer

One independent review of a finished pull request, by DeepSeek V4.1 Flash on Lithos through the
modelgate alias `utubot`, before merge. It is the second pass of the `checkpoint-review` skill: the
worker self-reviews, this reviews the same checklist on the finished PR and advises the merging chat.
It posts nothing on the PR.

```
vault-run forgejo-conduktor-bot -- utubot-final-review 723 [--repo evrenesat/u-tubot]
```

The report goes to stdout, its first line `VERDICT: APPROVE` or `VERDICT: CHANGES`; per attempt a
line goes to stderr with the files shown, the token usage, the `finish_reason` and the answer length.
Exit 1 means no verdict: the message carries the `finish_reason` and the usage of the last attempt and
the first 1500 characters of its answer.

## What it sends

The system prompt is `/root/.claude/skills/checkpoint-review/SKILL.md` (front matter stripped) plus a
note that the review is text only. The user prompt is the PR title, branch pair, description and diff.
A diff over `DIFF_MAX_CHARS` is cut at a file boundary (`diff --git `) so no file is shown half, or
straight at the limit when one file is larger than the window and a boundary would leave most of it
unused; the prompt then says the diff is partial.

## 19 Dec 2026: no verdict on a large PR (UTB-1242)

PR 723 (~40k prompt tokens) came back twice with exit 1 `the reviewer gave no verdict; raw answer:`
and an empty answer, while modelgate reported 200 and `completion_tokens` 16000 — the whole answer
budget spent on reasoning, so no content was left. Fable reviewed that PR by hand instead.

What changed:

- `reasoning_effort` is `none`. modelgate maps a reasoning level to a per-model patch and ignores a
  reasoning budget (`reasoning_budget_tokens`, `thinking_budget`), so a level is the only bound; `low`
  was not one on this engine.
- `MAX_ANSWER_TOKENS` is 24000 (was 16000) and `DIFF_MAX_CHARS` is 180000 (was 240000): the alias
  window is 100k tokens, a diff runs at about 3 characters per token, and 180000 characters is about
  60k tokens, so the skill, the PR text and the larger answer still fit inside the window.
- An answer with no verdict is retried once on a smaller diff (`RETRY_DIFF_MAX_CHARS`, 60000
  characters, cut as above) with a note that the previous answer carried no verdict, so a large PR
  still gets a report on the part that fits.
- Every attempt logs the `finish_reason` and the usage, and the no-verdict message repeats them.

Reasoning off makes the review shallower than a reasoned one; a review with no verdict is worse, and
the retry keeps a large PR reviewable.

Verified against the alias on 19 Dec 2026 with two real diffs of this repository: 164562 characters
(26 files, no cut, 55314 prompt tokens, 2945 completion tokens) answered `VERDICT: CHANGES` with
`finish_reason=stop` in 11 s; 391417 characters, whose second file alone is 326988, was cut to 2 files
and answered `VERDICT: CHANGES` in 4 s, naming the missing coverage as a blocker.

## Tests

`tests/test_final_review.py` (8), offline: the request (alias, reasoning off, answer cap, prompt),
one request when the first answer carries a verdict, the retry on a smaller diff, the file-boundary
cut, the straight cut of one oversized file, the header count inside a file, the partial note, and the
no-verdict report.

```
python3 -m pytest -q scripts/final_review/tests
```

## Install

`install.sh` copies the script to `/root/.local/lib/utubot-final-review/` and links
`/root/.local/bin/utubot-final-review` (needs root on p100). It reads the Forgejo token from the
vault item `forgejo-conduktor-bot` and the modelgate key from
`/home/conduktor-worker/.config/modelgate/utubot-dev.key`; neither is in this repository.