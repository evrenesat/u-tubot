# Refine: Voice control epic #189 (UTB-1203)

**Task**: Refine draft evrenesat/u-tubot#189 (Epic: voice-driven TV companion)

**Action taken**: (b) It is an epic: split it into child issues, each with its own 'Expected' section.

## Summary

Epic #189 tracks voice control from phone and TV. The detailed plan is in `ai/VOICE_CONTROL_PLAN.md` (revision 2, owner decisions taken 26 November 2026). Four checkpoints are complete (0, 1, 2, 11); the remaining six have agent-ready issues after this refinement.

## Completed checkpoints

- **Checkpoint 0**: gates measured (decisions recorded, engines probed, event-loop lag measured) - #180 closed
- **Checkpoint 1**: backend and contract (consent, history, routes, mock routes) - #188 closed, PR #234 merged
- **Checkpoint 2**: live server without models (Go, WebSocket, focus store, target choice, benchmarks) - #181 closed, PR #249 merged
- **Checkpoint 11**: privacy finish (retention job, all-off switch, docs) - PR #565 merged

## Refined issues

### #183 (checkpoint 3, tier:heavy): TV as a screen

**Added**: Expected section with scope (UtubotLive, focus reporter, executor, overlay, settings), done-when criteria (unit tests, emulator recording: typed say commands pause/seek/change part/start cut), dependencies (checkpoint 2 ✅ done).

### #182 (checkpoints 4&5, tier:heavy): first usable step + measurement

**Added**: Expected section covering checkpoint 4 (audio frames, speech-to-text, stage 2 intent, confirmation, Talk page, text set) and checkpoint 5 (text and sound sets against real engines, CHOICE document, model pick), done-when criteria, dependencies (checkpoint 2 ✅ done, checkpoint 3 #183, owner's recordings).

### #184 (checkpoints 6&10, tier:heavy): phone app classic + robot mode

**Added**: Expected section with checkpoint 6 (phone/ from R2T4, identity, classic mode, CI and release leg) and checkpoint 10 (robot mode: foreground service, wake word bar, endpoint tuning), done-when criteria, dependencies (checkpoints 2 and 4, owner's go for public release).

### #186 (checkpoint 7, tier:fast): replies

**Added**: Expected section (reply card, speech out, summary/captions/research tools, auto-scroll), done-when criteria, **blocker**: gateway has no speech-out route (POST /v1/audio/speech answers 404), owner decides between adding the route or staying text-only.

### #187 (checkpoint 8, tier:heavy): questions about the video

**Added**: Expected section (position_s/window_s on ask endpoint, answers that name the time, ask_video tool, 15 scored lines), done-when criteria, dependencies (checkpoints 5 and 7).

### #185 (checkpoint 9, tier:heavy): TV microphone

**Added**: Expected section (mic button, streaming, duck/pause policy, headset detection), done-when criteria, dependencies (#176's probe and capture component, owner's TCL TV).

## Epic #189 summary added

**Added**: Comment on epic showing completed checkpoints, remaining agent-ready issues, dependencies and order, known blockers (gateway speech-out, TV microphone, phone release approval), time estimates from history (about 90 h median, 150 h with long ones).

## Remaining checkpoints without issues

- **Checkpoint 12**: extension (background-socket check, screen and Talk button) - tracked in epic
- **Checkpoint 13**: owner's real-device pass and switch-on - tracked in epic

## Labels added

- tier:heavy to #182, #183, #184, #185, #187
- tier:fast to #186

## Status

All open child issues now have Expected sections and are agent-ready. #181 closed (work complete in PR #249). Dependencies and blockers documented.