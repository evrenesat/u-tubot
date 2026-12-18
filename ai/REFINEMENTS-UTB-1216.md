# UTB-1216 refine: #183 "Voice control 4: the TV carries out commands and shows feedback" (outcome a)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (a): implementable but unstructured. One
goal (the TV side of the voice epic: carry out the commands and show the feedback), not an epic
(it is a child of #189), not done, and no owner decision missing — all twelve decisions of
`ai/VOICE_CONTROL_PLAN.md` Part 1 were taken as recommended on 2026-11-26, and checkpoint 3's
"Needs owner" column is empty, so no card.

The issue had been refined earlier the same day (comment of 07:18Z), but the **Expected** section
was posted as a comment. The scheduler reads the issue **body** (`auto_intake.EXPECTED_RE` and
`refine._eligible` both match `thread.body`, and `backlog` is in
`DEFAULT_FLOW_AUTO_INTAKE_EXCLUDE`, as recorded by the UTB-1215 pass on #182), so the issue could
neither be seen as refined nor promoted. It came back as a draft for a second refine pass.

Changes made on github.com/evrenesat/u-tubot issue #183:

- Body: the owner's vision and endpoint paragraphs kept unchanged, and the **Expected** section
  moved into the body and checked against the code and the plan:
  - checkpoint 3 of plan section 4 ("TV as a screen");
  - the five classes of 2.10 (`UtubotLive` with the OkHttp-version check of 5.2 first,
    `UtubotFocusReporter`, `UtubotCommandExecutor`, `UtubotVoiceOverlay`, `UtubotVoiceSettings`);
  - the tools per the table of 2.8: player (play, pause, seek), cut (next/previous part, cut
    on/off, preset, custom cut) and starting requests (captions, summary, research); long results
    reach the user through the paths that exist and the command's own outcome is "started";
  - **Done when** per 2.16 and the plan's table: unit tests for the focus reporter, the executor's
    table (every tool to its action, unknown tool refused), the overlay model and the duck policy;
    an emulator recording against the mock backend and the live server in fake mode where typed
    `say` commands pause, seek, change part and start a custom cut on the focused video while it
    plays; a playing video is not stopped unless the tool is `pause` or the duck policy says so;
  - **Needs**: checkpoint 2 (the live server in `realtime/`, merged) and the contract's Live
    server section (merged in #234); per the plan's order this checkpoint runs against the live
    server in fake mode, and the deployment (evreniops#250) is a later operations task; the
    wording avoids the `BLOCKED_RE` triggers (no "block" wording near a number), as the UTB-1215
    pass did; siblings #182 and #184 are independent of this issue;
  - **Plan reference**: `ai/VOICE_CONTROL_PLAN.md` sections 2.3, 2.7, 2.8, 2.10, 2.16.
- Labels: `backlog` removed (an auto-intake exclude label), `tier:heavy` kept.
- A comment records the change and why.

Current status, checked on `main` (c1368e2e2): the work is not done. None of the five TV classes
of 2.10 exists (no match in any Java/Kotlin file, and no live client or WebSocket in
`common/.../utubot`). The dependencies are there: `realtime/` carries the checkpoint 2 server
(`ws`, `session` with `command.go`/`hub.go`/`listen.go`, `intent` with the stage 1 matcher and
the tool table, `bench`, `stats`), `ai/CONTRACT.md` has the "Live server" section, and
`scripts/emulator_mock_backend.py` already serves the voice routes.

Assumption: taking the `backlog` label off is part of "so it becomes agent-ready" — the playbook
adds the tier label and leaves the intake label to the normal intake, and intake cannot promote an
issue that carries an exclude label. Same assumption as the UTB-1215 pass on #182. Reversible by
the owner with one label.

Verified eligible after the change: the live body carries the `## Expected` section and matches no
`BLOCKED_RE` trigger, and the issue is open with `tier:heavy` only.

No code changed and no PR opened: the playbook leaves a refine per (a) for intake, which takes it
from ready. #183 stays open with `tier:heavy`.

For the conductor: #184, #185, #186 and #187 carry the same defect as #183 had (Expected only in
the 07:18Z comment, `backlog` label) and will loop the same way unless their own refine runs make
the same two changes.