# utubot-rt, the live server

The real-time half of u·tubot's voice control ([plan](../ai/VOICE_CONTROL_PLAN.md), [wire contract](../ai/CONTRACT.md#live-server-addendum-2026-11-27)).
One WebSocket per device carries the focus a TV reports, the commands a phone or the TV itself sends, and the answers. The Python backend
stays the owner of accounts, consent and history; this service asks it who a token belongs to and files each finished command there.

State of this checkpoint (2 of 13): sockets, `hello` with the backend check, the focus store, target choice, typed commands (`say`) understood by
a phrase matcher with no model, the voice remote's `next_episode` and `search` to the screen that is playing, `command` / `ack`, expiry,
confirmation, several devices, offline answers, limits, statistics, a loopback benchmark. Not yet: audio, speech-to-text, the intent model,
speech out, any client.

```
sh run_go_tests.sh                          # vet + the race suite, from the repository root
cd realtime
go test -race -count=1 ./...
go run ./cmd/utubot-rt bench                      # server's own time on loopback, fails over 20 ms at p99
UTUBOT_RT_BACKEND_URL=http://127.0.0.1:8790 go run ./cmd/utubot-rt serve -config config.example.toml
```

`run_go_tests.sh` is the same suite, and runs it with a toolchain already in the module cache when the go on PATH is older than
`go.mod` asks and `GOTOOLCHAIN=auto` cannot fetch one.

`GET /rt/v1/health` answers without a token; `GET /rt/v1/stats` needs `UTUBOT_RT_ADMIN_TOKEN` as a bearer token.
`UTUBOT_RT_BACKEND_SECRET` is sent to the backend with its sign-in checks so they count in the backend's realtime bucket (the same
value as the backend's `UTUBOT_REALTIME_SECRET`; unset means the users' bucket). Generate it with `openssl rand -hex 32`. It is
sent in clear text, so an `http://` `UTUBOT_RT_BACKEND_URL` to a non-loopback host exposes it: use loopback, a private network or https.
Configuration:
[config.example.toml](config.example.toml). Third-party code: [THIRD_PARTY.md](THIRD_PARTY.md).

## Privacy (plan section 2.13)

- **No audio anywhere.** The server keeps no file and no database: an utterance lives in memory until the engine answered (no
  engine yet: the audio is counted and dropped), and nothing is written to the data directory or the log — not sound, not a
  recording. The history record it files holds the command's text, tool, arguments, outcome and timing marks only. A test asserts
  the working directory stays empty after an utterance (`TestBinaryFramesNeverReachTheDisk`).
- **Consent is the backend's.** A device is off until the user switches voice on for it after reading the consent text; the server
  asks `GET /v1/me` per token and caches for `auth_cache` (60 s), so a switch-off, an all-off on the Devices page or a revoked
  token closes that device's sockets within the window (`voice_off`, `revoked`). The close removes the device at once: an open
  utterance ends and the user's other devices are told (`heard failed`), no audio frame of it is accepted, and its next `hello`
  is refused.
- **The off switches.** Per device and for all devices: the backend's `PUT /v1/me/devices/{id}/voice` and
  `PUT /v1/me/voice {"all_off":true}` (the Devices page); the whole server: `[voice] enabled = false` on the backend, which
  removes `realtime_url` so no client connects here at all.
- **What is kept, where.** The command text and outcome live in the backend's database for the user's `retention_days` (0 keeps
  nothing; a job drops the expired rows daily) and are readable and deletable on the History page. Speech runs on the gateway's
  own engines; the platform recogniser is a per-device choice labelled as Google's (checkpoint 9). No audio is sent to any cloud
  service.
