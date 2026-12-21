#!/usr/bin/env bash
# Tests of the release gate's lock in scripts/happy_path_release.sh, with a stub flock (no build, no worktree, no network):
#     scripts/happy_path/test_release_gate.sh
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
GATE="$REPO/scripts/happy_path_release.sh"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

FAILS=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; FAILS=$((FAILS + 1)); fi
}

# The stub takes the place of the real flock: it records the command and the environment of the locked run and
# stops there, so nothing downstream of the lock (worktree, build, suite) runs.
mkdir -p "$T/bin"
cat >"$T/bin/flock" <<'SH'
#!/usr/bin/env bash
{ printf 'cmd %s\n' "$*"; printf 'env locked=%s retries=%s\n' "${HP_LOCKED:-}" "${HP_EMU_RETRIES:-}"; } >>"$STUB_GATE_LOG"
exit 0
SH
chmod +x "$T/bin/flock"
export PATH="$T/bin:$PATH"
export STUB_GATE_LOG="$T/gate.log"

HP_LOCK_WAIT_S=42 "$GATE" 9.9.9 --only 2 --keep >/dev/null 2>&1
check "the gate stops at the lock" 0 $?
check "the gate locks the android lock, bounded" "cmd -w 42 /tmp/utubot-android.lock $GATE 9.9.9 --only 2 --keep" \
  "$(sed -n 1p "$STUB_GATE_LOG")"
check "the locked run keeps every argument" 1 "$(sed -n 1p "$STUB_GATE_LOG" | grep -c -- '--only 2 --keep')"
check "the locked run is the gate's retry" "env locked=1 retries=1" "$(sed -n 2p "$STUB_GATE_LOG")"
check "the gate asks for one lock, not two" 1 "$(grep -c 'flock' "$GATE")"

lock_line=$(grep -n 'exec flock' "$GATE" | cut -d: -f1)
worktree_line=$(grep -n 'worktree add' "$GATE" | cut -d: -f1)
check "the worktree is created after the lock" 1 "$(( ${lock_line:-0} < ${worktree_line:-99999} ))"

[ "$FAILS" = 0 ] && echo "all passed" || { echo "$FAILS failed"; exit 1; }