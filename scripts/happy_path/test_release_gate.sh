#!/usr/bin/env bash
# Tests of the release gate's two locks in scripts/happy_path_release.sh, with a stub flock and git (no build, no
# worktree, no network):
#     scripts/happy_path/test_release_gate.sh
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
GATE="$REPO/scripts/happy_path_release.sh"
T=$(mktemp -d)
trap 'rm -rf "$T"; rmdir -p --ignore-fail-on-non-empty "/tmp/utubot-happy-path/release-9.9.9" 2>/dev/null' EXIT

FAILS=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; FAILS=$((FAILS + 1)); fi
}

# The stub takes the place of the real flock. The file form ("flock ... FILE CMD ...") is the gate's Android lock:
# it records the command and the environment of the locked run and runs it, so the locked part of the gate goes on.
# The fd form ("flock -w N 9") is the gate's emulator lock: it records and answers STUB_EMU_RC, so with 1 the run
# stops there and with 0 it goes on to the tag fetch, which the stub git refuses (no network, no worktree).
mkdir -p "$T/bin"
cat >"$T/bin/flock" <<'SH'
#!/usr/bin/env bash
{ printf 'cmd %s\n' "$*"; printf 'env locked=%s retries=%s\n' "${HP_LOCKED:-}" "${HP_EMU_RETRIES:-}"; } >>"$STUB_GATE_LOG"
[[ ${!#} =~ ^[0-9]+$ ]] && exit "${STUB_EMU_RC:-0}"   # the fd form: the gate's emulator lock
args=("$@"); i=0                                    # the file form: run the command behind flock's own options
while [ "$i" -lt "${#args[@]}" ]; do
  case "${args[$i]}" in
    -E|-w) i=$((i + 2)) ;;
    -*) i=$((i + 1)) ;;
    *) break ;;
  esac
done
exec "${args[@]:$((i + 1))}"                        # +1: the lock file itself
SH
cat >"$T/bin/git" <<'SH'
#!/usr/bin/env bash
case " $* " in *" --show-toplevel "*) echo "$STUB_REPO"; exit 0 ;; esac
printf 'git %s\n' "$*" >>"$STUB_GATE_LOG"
exit 1
SH
chmod +x "$T/bin/flock" "$T/bin/git"
export PATH="$T/bin:$PATH" STUB_GATE_LOG="$T/gate.log" STUB_REPO="$REPO"

# --- the emulator lock is held: the gate waits for it, then stops before the worktree and the build
HP_LOCK_WAIT_S=42 STUB_EMU_RC=1 "$GATE" 9.9.9 --only 2 --keep >"$T/held.out" 2>&1
check "the gate stops at the held emulator lock" 5 $?
check "the gate locks the android lock, bounded, with its own timeout code" \
  "cmd -E 7 -w 42 /tmp/utubot-android.lock $GATE 9.9.9 --only 2 --keep" "$(sed -n 1p "$STUB_GATE_LOG")"
check "the locked run keeps every argument" 1 "$(sed -n 1p "$STUB_GATE_LOG" | grep -c -- '--only 2 --keep')"
check "the locked run is the gate's retry" "env locked=1 retries=1" "$(sed -n 2p "$STUB_GATE_LOG")"
check "the gate waits for the emulator lock on the inherited fd" "cmd -w 42 9" "$(sed -n 3p "$STUB_GATE_LOG")"
check "the gate takes two locks and no more" 2 "$(grep -c '^cmd' "$STUB_GATE_LOG")"
check "neither lock is taken with -n" 0 "$(grep -c -- ' -n ' "$STUB_GATE_LOG")"
check "the run stops at the emulator lock" 0 "$(grep -c '^git' "$STUB_GATE_LOG")"
check "the failure names the emulator lock" 1 "$(grep -c 'emulator lock /tmp/utubot-emulator.lock stayed held' "$T/held.out")"

# --- the emulator lock is free: the gate keeps it and goes on (this host may not be able to write the build
# directory, so what is checked is that the lock did not stop the run, and the order below in the script)
rc=0
HP_LOCK_WAIT_S=42 STUB_EMU_RC=0 "$GATE" 9.9.9 --only 2 --keep >"$T/free.out" 2>&1 || rc=$?
check "a free emulator lock lets the gate on" 1 "$([ "$rc" != 5 ] && echo 1)"
check "the run does not report a held emulator lock" 0 "$(grep -c 'stayed held' "$T/free.out")"
check "the emulator lock is still waited for, not refused" "cmd -w 42 9" "$(sed -n 3p "$STUB_GATE_LOG")"

# --- the same order in the script itself: the emulator lock, then the handover, then the worktree, build and suite
line() { grep -n "$1" "$GATE" | head -1 | cut -d: -f1; }
emu=$(line 'flock -w "$WAIT" 9'); hand=$(line 'export HP_EMU_LOCKED=1')
wt=$(line 'worktree add'); build=$(line 'gradlew'); suite=$(line 'happy_path.sh" "$APK"')
check "the emulator lock is taken before the worktree, the build and the suite" 1 \
  "$(( ${emu:-0} < ${wt:-99999} && ${emu:-0} < ${build:-99999} && ${emu:-0} < ${suite:-99999} && ${emu:-0} > 0 ))"
check "the handover to the suite follows the emulator lock and precedes the suite" 1 \
  "$(( ${emu:-0} < ${hand:-99999} && ${hand:-0} < ${suite:-99999} && ${hand:-0} > 0 ))"
check "the build does not inherit the emulator lock fd" 1 "$(grep -c 'gradlew.*9>&-' "$GATE")"

[ "$FAILS" = 0 ] && echo "all passed" || { echo "$FAILS failed"; exit 1; }