# realtime/ devlog

## 2026-12-24 (UTB-1657: the voice remote's commands reach the TV that is playing)

- Two tools join the table of plan 2.8: `next_episode` (no arguments, family `player`, needs the video in focus) and `search`
  (`query` of at most 200 characters and an optional `source` of `youtube`, `films` or `series`; family `navigate`, needs no
  video). Stage 1 reads "next episode", "play the next episode", "go to the next episode" and "search [for] …", "find …",
  "look up …", with the row named right after the verb ("search youtube for dexter"); a term with no row carries no `source`,
  and a search with no term is not a command (stage 2 decides, no screen is touched).
- Dispatch needed no new rule: the target choice already prefers the screen that is playing, so "next episode" lands on the TV
  that plays, and a screen that did not list the tool is refused ("… cannot do that") before anything is sent to it. Consent and
  the history record are the checkpoint 2 paths, unchanged: a device that has not switched voice on never joins, and every
  command that ends is filed with `POST /v1/voice/commands`.
- Socket tests (`internal/ws/commands_test.go`): the next episode to the playing screen and its history record; a spoken search
  carrying the term and the row, and one with no row and nothing in focus; an unclear phrase refused with no command sent; a
  screen that cannot do the tool refused; consent first in both directions (a phone without consent cannot join, a TV switched
  off stops receiving).
- `run_go_tests.sh` runs vet and the race suite from the repository root and picks a toolchain already in the module cache when
  the go on PATH is older than `go.mod` asks and `GOTOOLCHAIN=auto` cannot fetch one. `go.mod` now names `go 1.27.0`: no release
  is called `go1.27`, so `go 1.27` could not be fetched by `auto` on a host with an older go at all; `1.27.0` is the same
  language version and in step with the CI's `go-version`.
- Not done, by design: no client sends these commands yet (checkpoint 3 for the TV, 6 for the phone), so nothing here is proven
  end to end on a device; the TV's own next-episode action and its search chips are the executor's business (checkpoint 3).

## 2026-12-06 (checkpoint 11 of the voice plan: privacy finish, issue #188)

- `Hub.Kick` now removes the session the moment it closes it (revoked, voice off, not verified): an open utterance ends at
  once, the user's other devices are told `heard failed` (no microphone indicator stays on) and no audio frame of the kicked
  device is accepted while its socket is still closing.
- New socket test `TestSwitchingVoiceOffEndsTheOpenUtteranceAndRefusesNewListens` (the harness's fake backend stands in for
  the Devices page all-off, which flips every device of the user the same way): switching a device off closes its socket with
  `voice_off` within the cache window, ends its open utterance, refuses a new `listen` (the device's next `hello` answers
  `voice_off`), and the last device off leaves no session in the hub.
- Recorded checks, line by line, of plan section 2.13 against what has landed (this checkpoint records; it builds no new
  switch):
  - Per-device off-by-default consent, its meaning shown before it is stored: landed (checkpoint 1).
    `ai-backend/tests/test_voice_api.py` (the consent lifecycle; switching on again asks for consent again) and here
    `TestHelloRefusals` (the server refuses a device without consent) plus the `listen` refusal in `internal/session`.
  - Listening indicator: the phone app shows it in the app and in its microphone foreground notification (landed); the TV's
    mic symbol is checkpoint 3 (#183), not landed on this branch. What an indicator is driven by is checked here: `heard
    listening` on start and `heard failed` on every exit of an utterance, including a kick.
  - Text-only history readable and deletable on the History page: landed (checkpoint 1). `test_voice_api.py` (the history
    lifecycle; a record carries no audio) and `web/ui/js/pages/history.js`.
  - Retention: each user's `retention_days` (default 30, 0 keeps nothing) is now enforced by a periodic job
    (`VoiceService.prune_loop`, wired in `app.py` next to the screen and frame prunes, `[voice] prune_interval_s`, a day by
    default). Backend tests: expired rows go by each user's own days, a user who chose 0 keeps no row beyond the request that
    filed it and no stray row survives the job's walk, and the loop runs the job on its interval.
  - Processing on own infra: the TV's "Describe by voice…" and the phone app post their recording to `POST /v1/speech` (the
    gateway's `[speech] alias`); the live server never decodes, stores or logs audio. The cloud alias never receives audio
    (the `[voice.ask] fallback` is empty by default and would take text only, an owner choice of decision 6). The platform
    recogniser (labelled as Google's) is a per-device choice owned by checkpoint 9 (#185); the inherited TV search and
    keyword filter use it when the user starts them, which is not the voice-control path.
  - Per-device and all-devices off switches: landed (checkpoint 1 backend, checkpoint 2 recheck); the end-to-end check above;
    the Devices page switches are on the TVs page (checkpoint 1, `web/ui/js/pages/devices.js`).
  - No audio file anywhere: `TestBinaryFramesNeverReachTheDisk` (the working directory stays empty after an utterance) and no
    log line carries frame data — the server logs only startup, shutdown and failures. The voice log of the plan (device,
    bytes, duration, marks) arrives with the engines of checkpoint 4 and must hold exactly those fields.
  - "Record for evaluation" switch: not built; owned by checkpoint 4 (#182, the recording flow). Until then nothing records
    audio for evaluation.
- The deployed-server pass (the data directory and the logs on the owner's server, the off switches exercised there) needs the
  deployment (evrenesat/evreniops#250); the live server is not deployed yet, so the harness checks above stand in for it and
  the deployed-server record is made when the service lands.

## 2026-11-27 (backend sign-in checks carry a shared secret, issue #252)

- The backend counts the live server's `/v1/me` checks in its own realtime bucket only when they carry `X-Utubot-Realtime-Secret`
  (the header alone grants nothing). `backend.Client.WithSecret` sets it on every backend call; `UTUBOT_RT_BACKEND_SECRET` (environment
  only, same value as the backend's `UTUBOT_REALTIME_SECRET`) fills it in `cmd/utubot-rt`.
- Tests: `internal/backend/backend_test.go` (header names the service, secret sent only when set), `internal/config` (secret from the
  environment only).
- Toolchain note: `go.mod` says 1.27, not installed on p100 (`go test` cannot fetch it). This checkout was tested with Go 1.25 from a
  scratch copy whose `go` directive was lowered; the committed `go.mod` is unchanged.

## 2026-11-27 (checkpoint 2 of the voice plan, issue #181)

- New Go module `realtime/` (`utubot-rt`), Go 1.27 and `github.com/coder/websocket` v1.8.15 (first written for 1.22 and 1.8.12; bumped in review), grown from the shape of R2T4's server
  (`THIRD_PARTY.md`). The development host's Go is 1.22.2 (system package, untouched); a Go 1.27.4 under /tmp is used locally and CI pins 1.27.4 through `actions/setup-go`.
- What it does: `GET /rt/v1/ws` with a `hello` check against `GET /v1/me` (60 s window, split so a revocation or a voice switch-off closes the
  socket within it), focus store with sequence numbers and position extrapolation, target choice (pin, only screen, playing, most recent
  focus, otherwise an `ask`), `say` with the stage 1 matcher (play, pause, seek by seconds/minutes/clock, parts, cut on/off, view and cancel
  phrases, yes/no), validation against the focus, confirmation decided from the tool table, `command` / `ack` with the 2 s `received` rule,
  10 s expiry, one command at a time per screen with 3 waiting, `revoke`, offline answers, per-user limits (8 sockets, 20 utterances a minute,
  30 minutes of audio a day, frame, utterance and text sizes), a history record per finished command with the speaker's token, statistics
  per hop and tool family, `/rt/v1/health`.
- `listen` is accepted and its limits enforced, but with no speech engine the audio is counted and dropped (never stored) and the user is told
  "Speech is not available on this server".
- Tests: 56 socket tests over a fake Python backend plus unit tests for the matcher, validation, config, statistics and the position
  extrapolation, all under `-race`; the loopback benchmark is a test and a CI step.
- Benchmark (3,000 commands, 4 controllers and 4 screens, 200 idle sockets): the server's own time, frame read to command written, is
  p50 0.008 ms, p90 0.033 ms, p99 0.08 ms; the budget is 20 ms.
- Found on the way: a read deadline on `coder/websocket` closes the socket before an error frame can be written, so the hello and idle limits are
  watchdog timers; a close handshake with a vanished peer waits 5 s, so a peer that is gone is closed at once.
- Decisions not in the plan: `outcome`, `peers` and `revoke` frames (the plan said the outcome and the peers reach every device without naming a frame),
  `say` takes the same optional `target` as `listen`, `expires_ms` is a time on the server's clock. The understanding stage runs under the hub's lock
  and must answer in microseconds; the model stage of checkpoint 4 has to run before the lock is taken.
- Not done here: deployment and the proxy rule (evrenesat/evreniops#250), the TV, any client.

## 2026-11-27 (review of the checkpoint 2 pull request)

- Backend sign-in budget: tokens are shape-checked (`utb_`, length) before any `/v1/me` call; upgrade attempts are limited per client address (last
  `X-Forwarded-For` entry); sockets waiting for a hello are capped; every call carries `X-Utubot-Client: realtime`; a device that cannot be re-checked
  for 10 minutes is closed (`not_verified`), and an old good answer is no longer served while the backend is down. The backend still needs its own
  bucket for that header (follow-up: #252).
- Limits live in a per-user limiter that survives reconnecting (evicted after a quiet day). Audio is charged on every exit of an utterance and a
  per-utterance timer ends one at 30 s; every exit sends `heard failed`, also when the controller disconnects or is replaced.
- Rate-limited frames are neither filed nor counted; history records go through a bounded queue with two workers and are dropped when it is full.
- A screen silent for 15 s is not playing; the understanding stage gets the focus aged and extrapolated. A resent `say` id is ignored (2 minutes).
- Smaller: clarifying questions are kept and answered, a spoken cancel of a confirmation goes through the same path as a no, unknown ack states are
  not receipts, only controllers answer confirmations, `slow_consumer` has its own code, focus relay is capped at 8 KiB, health shows no counts,
  a hello during shutdown is refused. Contract text corrected (cache numbers, error codes, `replaced` is terminal).
