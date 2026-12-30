#!/usr/bin/env bash
# Tests of scripts/happy_path/backend_up.sh with a fake uv (no network, no emulator): run as
#     scripts/happy_path/test_backend_up.sh
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$T"' EXIT
. "$HERE/backend_up.sh"

FAILS=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; FAILS=$((FAILS + 1)); fi
}

# a fake uv: `sync --offline` fails when FAKE_OFFLINE_FAIL=1; `sync` (online) fails when FAKE_ONLINE_FAIL=1
cat >"$T/uv" <<'EOF'
#!/usr/bin/env bash
echo "uv $*"
case " $* " in
  *" --offline "*) [ "${FAKE_OFFLINE_FAIL:-0}" = 1 ] && { echo "error: no matching distribution for mcp (offline)" >&2; exit 2; } ;;
  *) [ "${FAKE_ONLINE_FAIL:-0}" = 1 ] && { echo "error: cannot reach pypi" >&2; exit 3; } ;;
esac
exit 0
EOF
chmod +x "$T/uv"
HP_UV="$T/uv"
mkdir -p "$T/ai"

FAKE_OFFLINE_FAIL=0 hp_sync_backend "$T/ai" "$T/sync-ok.log" >/dev/null
check "offline sync succeeds" 0 $?

FAKE_OFFLINE_FAIL=1 hp_sync_backend "$T/ai" "$T/sync-retry.log" >"$T/out" 2>&1
check "offline failure falls back to online sync" 0 $?
check "the fallback is logged" 1 "$(grep -c 'retrying online' "$T/out")"
check "the offline error is kept in the log" 1 "$(grep -c 'no matching distribution' "$T/sync-retry.log")"

FAKE_OFFLINE_FAIL=1 FAKE_ONLINE_FAIL=1 hp_sync_backend "$T/ai" "$T/sync-fail.log" >"$T/out" 2>&1
check "offline and online failure is reported" 1 $?
check "the online error is kept in the log" 1 "$(grep -c 'cannot reach pypi' "$T/sync-fail.log")"

# a health endpoint that answers, and one that never does
python3 -m http.server 18999 --bind 127.0.0.1 --directory "$T" >/dev/null 2>&1 & UP=$!
mkdir -p "$T/v1" && echo '{"ok": true}' >"$T/v1/health"
sleep 1
hp_wait_backend 18999 $UP 5
check "a health endpoint that answers passes" 0 $?
kill $UP 2>/dev/null; wait $UP 2>/dev/null

sleep 300 & SLEEPER=$!
start=$(date +%s)
hp_wait_backend 18998 $SLEEPER 2
check "no answer within the timeout fails" 1 $?
check "the wait stops at the timeout" 1 "$(( $(date +%s) - start <= 4 ))"
kill $SLEEPER 2>/dev/null; wait $SLEEPER 2>/dev/null

# a stale server on the port while the process this run started is dead (0.3.261, UTB-3078): its health answer
# must not pass the wait — the run would judge the release on another run's stubs
python3 -m http.server 18997 --bind 127.0.0.1 --directory "$T" >/dev/null 2>&1 & STALE=$!
sleep 1
sleep 0 & DEAD=$!; wait $DEAD 2>/dev/null
start=$(date +%s)
hp_wait_backend 18997 $DEAD 5 >"$T/dead.out" 2>&1
check "a health answer from a dead start fails at once" 1 $?
check "the wait does not run to its timeout" 1 "$(( $(date +%s) - start <= 2 ))"
check "the failure says the started process exited" 1 "$(grep -c 'exited before the health endpoint answered' "$T/dead.out")"
kill $STALE 2>/dev/null; wait $STALE 2>/dev/null

# the model stub's own models endpoint: the mock lists "fast", so a foreign server that answers anything else or
# does not answer must not pass the wait (0.3.276, UTB-3434: step 4 timed out on "The model service is busy")
mkdir -p "$T/models/v1" && echo '{"data": [{"id": "fast"}]}' >"$T/models/v1/models"
python3 -m http.server 18996 --bind 127.0.0.1 --directory "$T/models" >/dev/null 2>&1 & MODEL_UP=$!
sleep 1
hp_wait_model 18996 $MODEL_UP 5
check "a models endpoint that lists the mock's models passes" 0 $?
kill $MODEL_UP 2>/dev/null; wait $MODEL_UP 2>/dev/null

mkdir -p "$T/other/v1" && echo '{"data": [{"id": "other"}]}' >"$T/other/v1/models"
python3 -m http.server 18995 --bind 127.0.0.1 --directory "$T/other" >/dev/null 2>&1 & OTHER=$!
sleep 1
start=$(date +%s)
hp_wait_model 18995 $OTHER 2 >"$T/other-model.out" 2>&1
check "a models endpoint that is not the mock's fails" 1 $?
check "the wrong model wait stops at the timeout" 1 "$(( $(date +%s) - start <= 4 ))"
check "the failure names the models endpoint timeout" 1 "$(grep -c 'did not answer its own models endpoint' "$T/other-model.out")"
kill $OTHER 2>/dev/null; wait $OTHER 2>/dev/null

python3 -m http.server 18994 --bind 127.0.0.1 --directory "$T/models" >/dev/null 2>&1 & STALE_MODEL=$!
sleep 1
sleep 0 & DEAD_MODEL=$!; wait $DEAD_MODEL 2>/dev/null
start=$(date +%s)
hp_wait_model 18994 $DEAD_MODEL 5 >"$T/dead-model.out" 2>&1
check "a model stub dead on a held port refuses the host (8)" 8 $?
check "the model wait does not run to its timeout on a dead start" 1 "$(( $(date +%s) - start <= 2 ))"
check "the model refusal names the held port" 1 "$(grep -c 'held by another run' "$T/dead-model.out")"
kill $STALE_MODEL 2>/dev/null; wait $STALE_MODEL 2>/dev/null

sleep 0 & DEAD_FREE=$!; wait $DEAD_FREE 2>/dev/null
hp_wait_model 18993 $DEAD_FREE 2 >"$T/dead-free-model.out" 2>&1
check "a model stub dead with its port free fails (1)" 1 $?
check "the failure says the model stub exited" 1 "$(grep -c 'exited before its models endpoint answered' "$T/dead-free-model.out")"

printf 'line %s\n' $(seq 45) >"$T/backend.log"
hp_fail_backend "$T/backend.log" "no answer" >"$T/fail.out"
check "the failure names the backend" 1 "$(grep -c '^backend did not start: no answer' "$T/fail.out")"
check "the failure keeps the last 30 lines" 30 "$(grep -c '^line ' "$T/fail.out")"
check "the failure keeps the newest line" 1 "$(grep -c '^line 45$' "$T/fail.out")"

[ "$FAILS" = 0 ] && echo "all passed" || { echo "$FAILS failed"; exit 1; }
