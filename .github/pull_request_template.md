## Changelog line

Every pull request body carries exactly one line that starts with `Changelog: `. After it comes `New: `, `Fixed: ` or
`Changed: ` and one plain sentence of what the owner can now do or no longer suffers, at most 140 characters, no task
key, no file or function name, no word from the internal list ("refactor", "test", "contract", "devlog", "parity",
"CI"). Or the line is `Changelog: none` for a change the owner cannot notice (docs, tests, CI, refactor).

Example: `Changelog: Fixed: The TV no longer loses the film position after a pause.`
Check the body with `python3 scripts/utubot_changelog_line.py --body-file <file>` (or pipe it to the script): it
exits 1 when the line is missing, duplicated or malformed.

- [ ] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
- [ ] `ai/CONTRACT.md` changed together with the code that changes the wire.
- [ ] No test or check contacts YouTube; no host, token or key in the tree.
- [ ] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
