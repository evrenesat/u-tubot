# Refine: Voice control 7, spoken and on-screen replies (UTB-1219)

**Task**: Refine draft evrenesat/u-tubot#186 (Voice control 7: spoken and on-screen replies)

**Action taken**: (a) implementable but unstructured — the issue already carried the
Expected section and the `tier:fast` label (added by UTB-1203, epic #189 split, earlier
the same day); this pass corrected the one stale line and left it for intake. No PR.

## What was already in place

- Expected section (comment 7833346442, 2026-12-18): scope (reply card, `show_more`,
  speech out via `[voice.tts]`, `summary`/`captions_hq`/`research` tools, Inbox #160 and
  auto-scroll #158 when present, 500/1,000 ms speech-out budget), done-when, tier Fast,
  plan references 2.3, 2.5, 2.9. Checked against `ai/VOICE_CONTROL_PLAN.md` checkpoint 7:
  accurate, tool names match `realtime/internal/intent/tools.go`.
- Labels: `tier:fast` (matches the plan's checkpoint table) and `backlog`; left as they
  are, the intake label is added by intake.

## What this pass changed

The Expected section's Needs and Blocker lines said "Owner decides between adding a
speech-out route to modelgate or staying text-only" (copied from plan section 5.2,
written 2026-11-26). That decision is no longer open:

- evrenesat/modelgate#23 ("Speech-out route: /v1/audio/speech alias for u·tubot
  (KittenTTS on XTX)") carries the full acceptance list, is open with `tier:heavy`, and
  was refined by MGT-45 the same day (outcome (a), "No owner decision": the engine key
  follows the documented MG_KEY_XTX_MISKAL pattern; the probe is a step, not a choice).
- Read-only probe 2026-12-18 (MGT-45): KittenTTS on the XTX answers 401 without a
  bearer key, so the service is up and tailnet-reachable.
- The modelgate mirror (last commit 2026-11-22) serves only `POST
  /v1/audio/transcriptions` and `GET /v1/audio/models` (`internal/proxy/proxy.go`): no
  speech-out route yet, so the blocker fact stands, only the "owner decides" claim does
  not.

The two lines now point at modelgate#23 and state that the text half of the work does
not wait for it, the spoken half does. No owner card: the direction (add the route) is
queued work, the interim (text only) is plan 2.9's recorded fallback, and asking again
would re-ask a settled point.

## Evidence it is not done or obsolete (c)

- No TV voice classes yet (`UtubotLive`, `UtubotVoiceOverlay` absent from
  `common/.../utubot`), no reply card, no `speak` handling on the TV.
- Checkpoint 5 (#182) is still open; the plan orders 7 after 5.
- #158 and #160 are closed, so "when present" holds: both are present.

## Status

Issue #186 left open for intake with an accurate Expected section and `tier:fast`.