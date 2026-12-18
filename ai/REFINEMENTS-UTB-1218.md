# UTB-1218 refine: #185 "Voice control 6: talk to the TV itself (TV or remote microphone), with audio mixing handled" (outcome a)

Refined 2026-12-18 per `playbooks/refine.md`, outcome (a): implementable but unstructured. One
goal (the TV as its own microphone and controller), not an epic — the voice epic #189 was already
split into these child issues by UTB-1203, and #185 is one checkpoint (9) of that plan, not a
bundle — not done, and no owner decision missing: all twelve decisions of
`ai/VOICE_CONTROL_PLAN.md` Part 1 were taken as recommended on 2026-11-26, so no card.

The earlier pass (the epic split, comment of 07:18Z) left the **Expected** section in a comment.
The scheduler reads the issue **body**: `auto_intake.EXPECTED_RE` and `refine._eligible` both
match `thread.body`, and `backlog` is in `DEFAULT_FLOW_AUTO_INTAKE_EXCLUDE`, so the issue could
neither be seen as refined nor promoted. Same defect as #182 and #183, fixed the same way.

Changes made on github.com/evrenesat/u-tubot issue #185:

- Body: the owner's two vision paragraphs kept unchanged, and an **Expected** section added,
  checked against the code and the plan:
  - what already exists: `AudioCapture` (`AudioRecord` on `VOICE_RECOGNITION`, `ERROR_NO_MIC`),
    `UtubotSpeechProbe.isUsable` (the RMS floor) and `UtubotSpeechInput` from #176 (merged);
    `hello`'s `mic` and `speaker` (`realtime/internal/proto/proto.go`), `listen`, the byte and
    second limits and the `heard` states from checkpoint 2 (merged); and
    `DeviceCapabilities.getMediaOutput`, the output route the headset rule needs (package-private,
    so a small accessor is part of the work);
  - what is missing: `realtime/internal/session/listen.go` counts audio frames and drops them, the
    TV has no `UtubotLive`, focus reporter, executor, overlay or voice settings, no `voice.duck`,
    no mic button and no `mic:true` in `hello`;
  - scope from plan 2.6, 2.7, 2.10 and 2.13: the capture streams as the binary frames of an open
    `listen` tied to its id instead of posting a WAV to `POST /v1/speech`; the client decides the
    end of speech; the mic button only on a device whose microphone gives usable sound;
    `voice.duck` = `auto`/`duck`/`pause`/`off` with the pause, 20 % and headset rules; the mic
    symbol while any `listen` of the user is open; graceful with no microphone;
  - **Done when** per checkpoint 9 of the plan's table, plus the unit tests of 2.16 (the duck table,
    the mic gating, the utterance id) and the emulator run against the mock backend and the live
    server in fake-engine mode, and no audio on disk or in the logs;
  - **Needs**: #183 and #182 merged first, and the owner's TCL TV for the probe and the on-device
    check. The wording avoids the `BLOCKED_RE` triggers so the issue is not read as blocked.
- Labels: `backlog` removed (an auto-intake exclude label), `tier:heavy` kept.
- A comment records the change and why.

Two points the title left open were decided from the plan, not asked:

- "with audio mixing handled" means the TV goes quiet while it listens (the `voice.duck` policy of
  2.7). Plan 2.7 is explicit: **no echo cancellation and no mixing are attempted** (owner: an edge
  case). The Expected section says so, so a build does not read the title as a mixing request.
- "TV or remote microphone": decision 10 (taken as recommended) puts an on-screen mic button on the
  TV and does not rely on the remote's mic key, which belongs to the Google assistant on most TVs.
  A held remote key stays the alternative the owner may pick on his TCL after the probe; it is not
  built here. An always-listening TV and a wake word on the TV are out of scope (decision 8, 2.13).

Assumption: taking the `backlog` label off is part of "so it becomes agent-ready" — the playbook
adds the tier label and leaves the intake label to the normal intake, and intake cannot promote an
issue that carries an exclude label. Reversible by the owner with one label.

Verified eligible after the change: the live body matches `EXPECTED_RE`, matches no `BLOCKED_RE`
number, and the issue is open with `tier:heavy` only.

Current status, checked on `main` (c1368e2e2): the work is not done. There is no `UtubotLive`,
`UtubotVoiceOverlay` or `voice.duck` in the tree, and `realtime/internal/session/listen.go` still
counts and drops audio frames ("this checkpoint has no speech engine").

For the conductor: #185 needs #183 (the TV side of the voice channel) and #182 (the server's speech
forwarding) merged first, and both are open. It is the newest issue of the voice family, so the
lane's age ordering already puts #182 and #183 ahead of it. #186 carries the same defect as #185
did and needs its own refine pass.

No code changed and no PR opened: the playbook leaves a refine per (a) for intake, which takes it
from ready. #185 stays open with `tier:heavy`.
