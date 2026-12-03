# Refine: Voice control 8 — ask about what I am watching (evrenesat/u-tubot#187)

Task UTB-774, refine outcome (a): the draft is implementable but unstructured. It has a
clear goal and steps but no 'Expected'/'Acceptance' section and no tier label. The
voice-control plan (ai/VOICE_CONTROL_PLAN.md) already decomposed it into checkpoint 8, so
this file carries the issue text to add to #187 to make it agent-ready for intake. No PR;
intake takes it from here.

## Add to issue #187

Tier: heavy

### Expected

Goal: let the user ask questions about the video that is playing right now, at the moment
they ask ("who is this?", "what did he just say?", "explain this part"), and get an answer
that cites the time the words happened. The phone app or the TV speaks the question; the
answer shows on the TV and is spoken on the phone.

Scope (checkpoint 8 of the voice-control plan, ai/VOICE_CONTROL_PLAN.md §4, issue #187):

- Backend `POST /v1/videos/{id}/ask` gains `position_s` and `window_s` (plan 2.4) so the
  live server can ask for the transcript around the current position, the cut and the
  summary, and later the frames from watched mode / camera capture. The answer names the
  time it refers to. New tables `device_voice` and `voice_commands` already exist from
  checkpoint 1.
- Live server gets the `ask_video` tool (plan 2.8): question → backend `ask` with position;
  answer comes back as a `reply`. It is answered by `coder`, or the `[voice.ask]` fallback
  (empty by default) when `coder` is busy; the cloud alias is used only if the owner turns
  it on (plan 2.9). It needs the excerpt and reasoning.
- The answer is presented on the TV (plan 2.10) and spoken on the phone (plan 2.11).

Acceptance:

- 15 question lines (who / what / explain at a position) pass their scoring bar, in CI with
  scripted model answers and on the owner's server end to end (plan 2.15).
- An answer shows on the TV and is spoken on the phone.

Depends on: voice checkpoints 2, 3, 4, 5 and 7 (live server, TV as a screen, audio plus
stage 2, model choice, replies). Order in the plan: after 5 (and 7).

Invariants (AGENTS.md and the voice plan): tests never touch YouTube or a real model or a
real microphone — use `[youtube] offline`, fixtures, the mock backend and a no-route
emulator. No backend address in the tree. The reply is u·tubot's, never Electric Eel's.

## Note for the owner (not part of the issue text)

The screens effort (evrenesat/u-tubot#431) already stores the TV's screen, serves frames by
position and queues "durable asks" answered by a worker. Checkpoint 8 builds on that backend
scaffolding (position, frames, asks) and adds the live-server `ask_video` tool, the
`position_s` / `window_s` excerpt on `ask`, answers that name the time, and the TV/phone
presentation. This issue follows the voice-control plan; the owner will reconcile the two
tracks.
