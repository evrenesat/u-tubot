# UTB-1215 refine: #182 "Voice control 3: understand spoken commands and map them to u·tubot actions for the focused video" (outcome a)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (a): implementable but unstructured. One
goal (the command understanding of the voice epic), not an epic, not done, and no owner decision
missing — all twelve decisions of `ai/VOICE_CONTROL_PLAN.md` Part 1 were taken as recommended on
2026-11-26, so no card.

The issue had been refined earlier the same day (comment of 07:18Z), but the **Expected** section
was posted as a comment. The scheduler reads the issue **body**: `auto_intake.EXPECTED_RE` and
`refine._eligible` both match `thread.body`, and `backlog` is in
`DEFAULT_FLOW_AUTO_INTAKE_EXCLUDE`, so the issue could neither be seen as refined nor promoted.
It came back as a draft for a second refine pass.

Changes made on github.com/evrenesat/u-tubot issue #182:

- Body: the owner's vision and endpoint paragraphs kept unchanged, and the **Expected** section
  moved into the body and checked against the code and the plan:
  - checkpoints 4 ("first usable step") and 5 ("measurement and model choice") of plan section 4;
  - what checkpoint 2 already provides in `realtime/` (socket server with `hello`/`welcome`, focus
    store and target choice, `say`, `command`/`ack` with expiry and replay protection, the stage 1
    matcher, the tool table of 2.8 with validation against the focus and the server-side
    confirmation text, the clarify and confirm state machine, audio budgets and limits, `bench`,
    `stats`);
  - checkpoint 4 scope: audio frames forwarded to the gateway's speech-to-text and never written
    to disk, a `realtime/internal/engines` package with fake and real engines behind `httptest`,
    stage 2 intent (`fast`, fallback `coder`) answering one JSON object validated against the tool
    table with one repair round then `none`, confirmation decided by the server and never by the
    model, one clarifying question per command kept 30 s, the Talk page of the web UI (`talk.js`),
    and the 120-line text set with its runner (`realtime/fixtures/voice/commands.jsonl`,
    `utubot-rt eval`);
  - checkpoint 5 scope: the text and sound sets against the real engines starting with
    `fast-instruct`, a larger `max_tokens` and thinking off (the checkpoint 0 probe of 2.5 put
    `fast` 20 to 40 times and `coder` 5 times over the intent budget),
    `realtime/fixtures/voice/CHOICE-<date>.md`, and a pick by the rule of 2.9 or a stop and report
    with the cloud alias as a third column;
  - **Done when** per checkpoint, as the plan's table states it;
  - **Needs**: checkpoint 2 landed; #183 (TV side) and #184 (phone app) are siblings, and the
    wording avoids the `BLOCKED_RE` triggers so the issue is not read as blocked; checkpoint 5
    also needs the owner's 10 minutes of recordings and the owner's server.
- Labels: `backlog` removed (an auto-intake exclude label), `tier:heavy` kept.
- A comment records the change and why.

Current status, checked on `main` (c1368e2e2): the work is not done. `realtime/internal/session/listen.go`
still counts and drops audio frames ("Checkpoint 2 has no speech engine"), there is no
`realtime/internal/engines`, no `realtime/fixtures/`, `utubot-rt` offers only `serve`, `bench` and
`version`, and the web UI has no `talk.js` page.

Assumption: taking the `backlog` label off is part of "so it becomes agent-ready" — the playbook
adds the tier label and leaves the intake label to the normal intake, and intake cannot promote an
issue that carries an exclude label. Reversible by the owner with one label.

Verified eligible after the change: the live body matches `EXPECTED_RE` and matches no `BLOCKED_RE`
number, and the issue is open with `tier:heavy` only.

No code changed and no PR opened: the playbook leaves a refine per (a) for intake, which takes it
from ready. #182 stays open with `tier:heavy`.

For the conductor: #183, #184, #185, #186 and #187 carry the same defect (Expected only in a
comment, `backlog` label) and will loop the same way unless their own refine runs make the same two
changes.
