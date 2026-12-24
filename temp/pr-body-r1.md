Changelog: none

- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".) — n/a: this is a backend-only fix to the context pack builder; no client-facing change yet.
- [x] `ai/CONTRACT.md` changed together with the code that changes the wire. — no wire change; internal module fix only.
- [x] No test or check contacts YouTube; no host, token or key in the tree. — all tests use fixtures and local data only.
- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped). — check: pass on this branch; the Android heavy step was skipped: no app or phone code changed, only the backend module and its tests.

## Summary

Fixes three findings from review r0 of the context pack builder:

1. **VISUAL_RE pattern expanded** to match research.VISUAL_RE fully: adds contractions (who's, what's, where's), past tense (where was), additional patterns (which film/movie/show/place/car/brand, identify, what am I seeing, what is happening), and Turkish visual questions (kim bu, bu kim, bu ne, nerede).

2. **Intent check order fixed**: VISUAL_RE now runs before CREATOR_RE so Turkish "kim bu?" on a playing subject correctly classifies as INTENT_VISUAL instead of INTENT_CREATOR.

3. **_reach() rounding corrected**: 999,999 subscribers now shows as "1 million subscribers" instead of "1000 thousand subscribers". The fix checks which unit the rounded value belongs to after scaling.

All 29 contextpack tests pass (5 new tests added for these fixes).