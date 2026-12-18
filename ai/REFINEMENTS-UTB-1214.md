# UTB-1214 refine: #181 "Voice control 2: TV control channel" (outcome c, already closed)

Refined 2026-12-18 per playbooks/refine.md, outcome (c): already done. The issue is
closed with its evidence, so there was nothing to refine. This task's snapshot
("Latest comments: (none)") predates the closure: #181 was closed at 07:17Z the same
morning by UTB-1203, the refine of the voice epic #189 (commit aef4e00e9 on
`conduktor/UTB-1203`). No tracker change was needed and none was made: no Expected
section, no label, no new comment on an issue that already carries one.

## What the issue asks

Owner vision of 2026-11-26: a paired TV and phone/app share a session through the
u·tubot backend — the TV reports its current focus (screen, video id, position,
active cut, menu) and receives commands pushed by the backend, acknowledging each
with a result, reusing the existing pairing and auth; tests for the command round
trip, an offline TV and two clients.

## What the plan says

ai/VOICE_CONTROL_PLAN.md section 4 names #181 in exactly two rows: checkpoint 1
("Backend and contract", with #188) and checkpoint 2 ("Live server without models":
sockets, `hello` with the backend check, focus store, target choice, `command`,
`ack`, expiry, several clients, offline, limits, stats, the loopback benchmark, the
CI job). The device half of the title is a different issue: checkpoint 3, "TV as a
screen: live client, focus reporter, executor" (plan section 2.10) is #183.

## What the code says (checked on `main`, c1368e2e2)

- Checkpoint 1 landed: PR #234 (merged 2026-11-26) — the consent and history routes
  in ai-backend/src/utubot/voice.py (`/v1/me/voice`, `/v1/voice/commands` and its
  deletes), ai-backend/tests/test_voice_api.py.
- Checkpoint 2 landed: PR #249 (merged 2026-11-27) — the Go module `realtime/`
  (`cmd/utubot-rt`, `internal/{ws,session,intent,backend,config,bench,stats,proto}`),
  the contract section "Live server (addendum, 2026-11-27)" in ai/CONTRACT.md, and
  the `realtime` job of .github/workflows/utubot-ci.yml (Go 1.27.4, gofmt, vet,
  tests).
- The tests the issue names exist: round trip
  `TestScriptedControllerPausesScriptedScreen`, offline screen `TestOfflineScreen`,
  two controllers and two screens `TestEveryDeviceOfTheUserSeesHeardOutcomeAndReply`
  and `TestTwoPlayingScreensAskAndAnAnswerPicksOne`, reconnect
  `TestReconnectNeverReplaysACommand`, limits `TestConnectionLimitPerUser` and
  `TestUtteranceRateLimit`, focus store `TestFocusStoreKeepsTheLatestAndTellsPeers`
  (realtime/internal/ws/server_test.go), and the latency budget
  `TestServerTimeIsUnderTheBudget` (realtime/internal/bench/bench_test.go).
- realtime/DEVLOG.md records checkpoint 2 (2026-11-27) and the later privacy finish
  of checkpoint 11 / #188 (2026-12-06).
- Nothing is lost by the closure: #183 ("Voice control 4: the TV carries out
  commands and shows feedback") is open with `tier:heavy`, as are #182, #184, #185,
  #186, #187 under the epic #189.

Not re-run here: the Go tests need the toolchain of `realtime/go.mod` (Go 1.27; the
development host has 1.22.2, and realtime/DEVLOG.md records the same gap and that
CI pins 1.27.4). The evidence above is read from the tree, the merged pull requests
and the issue timeline.

## Why not (a)

An Expected section and a `tier:heavy` label are what an open, unstructured issue
needs. #181 is closed, already carries its Expected and evidence comment, and its
remaining work lives in #183 and the other open children of #189.

## Status

#181 stays closed; no code changed and no pull request opened (playbooks/refine.md:
a refine per (c) closes with evidence and leaves the queue).