# u·tubot watchdog

Keeps u·tubot development moving between coordinator turns. Every 30 minutes it collects the
state of the pipeline, runs the actions the findings ask for as fixed rules (the release gate, the
TV install, the disk cleanup), lets Claude Haiku decide on the one action left to it (a comment),
logs every action that props up the workflow as an automation candidate in Conduktor, and wakes the
Utubot chat for anything it cannot fix. Owner request: 1 Dec 2026, Conduktor record UTB-572;
rules not model choice: UTB-2384.

## How one run works

1. `probe.py` collects facts (read only), each source on its own:
   - Conduktor (CT 310, actor `utubot-watchdog`): open UTB records, u-tubot flows with their last
     events, open owner questions on UTB records.
   - Forge: releases, open PRs, latest main CI runs. Forgejo first (vault item `forgejo-ci-read`);
     while u-tubot is not on Forgejo yet (EVR-7), GitHub read-only through `gh` is the fallback.
   - Release gate: happy-path pass files (`/root/code/temp/happy-path`), the tv-install log tail,
     running gate or install processes, and the state of the two locks the suite and the gate take
     (`/tmp/utubot-android.lock`, `/tmp/utubot-emulator.lock`): `free`, `held` or `cannot-open`, read
     only, so a missing lock file is never created by the probe. Both scripts take them through one helper
     (`hp_lock`, `scripts/happy_path/emulator_up.sh`): a read-only open of the lock file on an fd, created
     world read-write when missing, because `fs.protected_regular=2` refuses an `O_CREAT` or write open of a
     regular file another, non-root uid owns (UTB-1302). Only a held Android lock means a gate
     or an install is running; a worker's emulator holding the emulator lock is normal and blocks
     neither (UTB-1272, UTB-1300).
   - TV (adb): installed u-tubot version. Backend: the health URL in `BACKEND_HEALTH_URL`
     (Configuration below).
   - p100: free disk, load, heavy processes (emulator, Gradle).
2. `watchdog.py` turns the facts into findings with fixed rules (gate missing for the newest
   release, TV behind a vetted release, flow idle for 120 min or waiting on a question as `info`
   only (Conduktor's Stuck list and Repairs cover flows), main CI red under the one key `ci_red`,
   backend down twice, disk under 25 GiB, a source failing twice).
3. Haiku is called only when there are findings and they changed, or 2 h after the last call with
   findings, or every 6 h as a heartbeat. It gets `prompt.md`, the findings, its recent actions,
   what is already escalated and the snapshot, and answers with JSON.
4. Before the model is called, the fixed rules run the actions the `act` findings ask for
   (`run_rules`, at most `MAX_ACTIONS_PER_RUN` = 3 per run), so a release is gated and the TV
   installed even when the model is unreachable; a rule action that raises is escalated as
   `action_failed:ACTION`. The model may only propose `comment`. The executor checks each action
   again against the caller it came from and runs only these:

   | action | what it does | started by | guard |
   |---|---|---|---|
   | `run_release_gate` | happy-path suite for the newest release, then `tv-install --require-pass` (same steps as the merge helper) | rule (`gate_missing:VERSION`) | newest release, no pass, nothing running, disk above reserve |
   | `tv_install` | `tv-install --require-pass VERSION` | rule (`tv_behind:VERSION`) | version passed, newer than the TV, nothing running |
   | `storage_cleanup` | `storage-apt-autoclean` + `storage-docker-cache` services | rule (`disk_low`) | disk under 25 GiB |
   | `comment` | a short note on an open UTB record | model | open UTB record, max once per 6 h per record |

   Long actions start as transient systemd units (`utubot-gate-*`, `utubot-tv-install-*`), so a
   run never blocks. After it starts one, the next run calls the model again, so a failed action
   is seen within 30 minutes. The gate runs at most twice per release within 12 hours; after that the finding
   becomes `gate_failing:VERSION` and is escalated. Old attempts expire so one busy night does not block a release for ever.
5. Every executed action other than `comment` adds a comment to the held record
   "Automation candidate (watchdog): ACTION" (created on first use). These records list what the
   pipeline should do by itself; fix the pipeline, then close the record.
6. Escalation: a UTB task "Watchdog escalation: TITLE" with why and evidence, plus one line in
   `escalations.jsonl` (which wakes the chat). A fault of the repository is filed without `--hold`
   and with `--description`: the finding, the evidence, and the headings Files, Tests and
   Acceptance (Files says the worker finds the cause first and names the files it changes; Tests
   names `sh scripts/check.sh --base origin/main`; Acceptance is "the fault of this report is gone
   and the watchdog does not report it again"). Machine faults (`source_down:*`, `backend_down`,
   `disk_low`) are filed as a record (`--record`) and wake the chat as before. The same key is not
   escalated again within 6 h. A cause whose record is still open gets a comment on that record
   instead of a new one; main CI always has the key `ci_red`, so a check that stays red keeps one
   task and a later red night comments on it. Flow findings (`flow_question:*`, `flow_stalled:*`)
   are never escalated: they are `info` only, and an escalation naming a flow (a `flow_` key,
   a flow finding name or a Conduktor flow id) is refused. If the model fails two runs in a row,
   the findings that only a human can fix (`escalate`) are escalated directly; the ones the rules
   own were already run in step 4. When
   the deterministic finding of an open escalation is observed absent in two runs in a row and
   every source it needs succeeded, the watchdog comments `over since <time>` on its record and
   closes it with `ck task cancel`, only while the record is still open and nobody works on it;
   the absent count is kept in `state.json`. Escalations with no deterministic finding (model
   keys, `action_failed:*`, `model_unreachable`) are never closed as over. If the run itself
   crashes twice, a `watchdog_crash` line is written.

## Waking the Utubot chat

The Utubot chat runs `utubot-watchdog-wait` (`wait.sh`) as a background command. It exits as soon
as a new line appears in `escalations.jsonl`, which wakes the chat with the escalation. The chat
handles it and starts the waiter again. If the chat is not running, nothing is lost: the
escalation stays as an open UTB record (shown in the chat's record brief on the next turn), and
the waiter replays unseen lines from its offset file on the next start.

## Cost and model

- Model: the alias in `WATCHDOG_MODEL` (default `utubot-watchdog`), served by the gateway in
  `GATEWAY_URL`; the client token is read from the vault item in `GATEWAY_ITEM`, field
  `GATEWAY_FIELD`.
- One call is about 5,000 input and 1,000 output tokens, about 1 US cent. With the call rules
  above that is a few cents a day.

## Files and state

| path | what |
|---|---|
| `scripts/watchdog/` in the u-tubot repo | source (this directory) |
| `/root/.local/lib/utubot-watchdog/` | installed copy (`install.sh`) |
| `/etc/systemd/system/utubot-watchdog.{service,timer}` | runs at :07 and :37 every hour |
| `/root/.local/bin/utubot-watchdog-wait` | the waiter |
| `/root/code/temp/utubot-watchdog/state.json` | counters, cooldowns, candidate record keys, absent counts of open escalations |
| `/root/code/temp/utubot-watchdog/runs.jsonl` | one line per run (findings, assessment, results, token use); last 2,000 kept |
| `/root/code/temp/utubot-watchdog/escalations.jsonl` | escalations, read by the waiter |
| `/tmp/happy_path_release.<version>.sh` | the release script a `run_release_gate` extracts from its tag and runs (`GATE_SCRIPT_DIR`, env `WATCHDOG_GATE_SCRIPT_DIR`, default `/tmp`) |
| CT 310 `/var/lib/conduktor/tokens/utubot-watchdog` | Conduktor actor token (also vault item `conduktor-actor-utubot-watchdog`) |

## Configuration

`/root/.config/utubot-watchdog/env` (no secrets; sourced by `run.sh`). There are no defaults for
the addresses or the vault items: `run.sh` stops at startup, naming the variable, when `GATEWAY_URL`,
`BACKEND_HEALTH_URL`, `GATEWAY_ITEM` or `GATEWAY_FIELD` is missing, and it exports the two addresses
so the probe and the model call see them.

| variable | what | example |
|---|---|---|
| `GATEWAY_URL` | base URL of the model gateway (OpenAI-compatible) | `https://<gateway url>/v1` |
| `GATEWAY_ITEM` | vault item holding the gateway client token | `<vault item>` |
| `GATEWAY_FIELD` | field in that item with the token | `GATEWAY_TOKEN` |
| `BACKEND_HEALTH_URL` | backend health endpoint the probe checks | `https://<backend host>/v1/health` |
| `WATCHDOG_MODEL` | model alias to ask (kept, plain alias name) | `utubot-watchdog` |
| `FORGE_ITEM` | vault item with the Forgejo read token (default `forgejo-ci-read`) | `<vault item>` |

## Operation

```sh
scripts/watchdog/install.sh                       # install or update from a checkout
systemctl list-timers utubot-watchdog.timer       # next run
systemctl start utubot-watchdog.service           # run now
journalctl -u utubot-watchdog.service -n 50       # last runs
tail -n 5 /root/code/temp/utubot-watchdog/runs.jsonl
systemctl disable --now utubot-watchdog.timer     # stop it
```

Dry run (no actions, no escalations, no state change), for example after changing the prompt. The env
file is sourced and its addresses exported first, as `run.sh` does, so the probe and the model call see them:

```sh
. /root/.config/utubot-watchdog/env                     # the env file run.sh reads (no secrets in it)
export GATEWAY_URL BACKEND_HEALTH_URL WATCHDOG_MODEL   # the addresses the pass reads from the environment
vault-run "$FORGE_ITEM" -- vault-run "$GATEWAY_ITEM" -- \
  bash -c 'GATEWAY_TOKEN="${!1}" python3 -I scripts/watchdog/watchdog.py --dry-run' _ "$GATEWAY_FIELD"
```

## Why it runs on p100

The house rule is that timers and agent runtimes live on hosting VMs, not on p100. This one is an
exception on purpose: it watches p100's own development state (happy-path results, the release
gate, the adb key for the TV, emulator load), which no other host can read. If p100 is down, no
u·tubot work moves anyway. Move it if those inputs move off p100.
