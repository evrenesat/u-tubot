#!/usr/bin/env bash
# Tests of the two locks the release gate takes in scripts/happy_path_release.sh, with a stub flock and git (no
# build, no worktree, no network):
#     scripts/happy_path/test_release_gate.sh
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
GATE="$REPO/scripts/happy_path_release.sh"
SUITE="$REPO/scripts/happy_path.sh"
T=$(mktemp -d)
trap 'rm -rf "$T"; rmdir -p --ignore-fail-on-non-empty "/tmp/utubot-happy-path/release-9.9.9" 2>/dev/null' EXIT

FAILS=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; FAILS=$((FAILS + 1)); fi
}

# The stub takes the place of the real flock. Both locks are taken on an fd ("flock -w N FD", hp_lock): the stub
# records the command and the environment of the run and answers the STUB_*_RC of that fd, so with 1 the gate stops
# at that lock and with 0 it goes on. A lock taken over a path is refused here: with fs.protected_regular=2 the
# kernel answers "Permission denied" to an O_CREAT or write open of a regular file another, non-root uid owns (UTB-1302).
mkdir -p "$T/bin"
cat >"$T/bin/flock" <<'SH'
#!/usr/bin/env bash
{ printf 'cmd %s\n' "$*"; printf 'env locked=%s retries=%s emu_locked=%s\n' "${HP_LOCKED:-}" "${HP_EMU_RETRIES:-}" "${HP_EMU_LOCKED:-}"; } >>"$STUB_GATE_LOG"
case ${!#} in
  8) exit "${STUB_ANDROID_RC:-0}" ;;
  9) exit "${STUB_EMU_RC:-0}" ;;
  *) echo "the gate took an unexpected lock fd: $*" >&2; exit 98 ;;
esac
SH
cat >"$T/bin/git" <<'SH'
#!/usr/bin/env bash
case " $* " in *" --show-toplevel "*) echo "$STUB_REPO"; exit 0 ;; esac
printf 'git %s\n' "$*" >>"$STUB_GATE_LOG"
exit 1
SH
chmod +x "$T/bin/flock" "$T/bin/git"
export PATH="$T/bin:$PATH" STUB_GATE_LOG="$T/gate.log" STUB_REPO="$REPO"
run_gate() { # OUTFILE [ANDROID_RC] [EMU_RC]
  STUB_ANDROID_RC=${2:-0} STUB_EMU_RC=${3:-0} HP_LOCK_WAIT_S=42 "$GATE" 9.9.9 --only 2 --keep >"$1" 2>&1
}
first_line() { sed -n "${1:-1}p" "$STUB_GATE_LOG"; }

# --- the emulator lock is held: the gate waits for it, then stops before the worktree and the build
rm -f "$STUB_GATE_LOG"
run_gate "$T/held.out" 0 1; check "the gate stops at the held emulator lock" 5 $?
check "the gate takes the android lock on an fd, bounded" "cmd -w 42 8" "$(first_line)"
check "the gate takes the emulator lock on an fd, bounded" "cmd -w 42 9" "$(first_line 3)"
check "the android lock is handed over with the retry the suite asks for" "env locked=1 retries=1 emu_locked=" "$(first_line 4)"
check "the gate takes two locks and no more" 2 "$(grep -c '^cmd' "$STUB_GATE_LOG")"
check "neither lock is taken with -n or over a path" 0 "$(grep -cE ' -n | /tmp/' "$STUB_GATE_LOG")"
check "the run stops at the emulator lock" 0 "$(grep -c '^git' "$STUB_GATE_LOG")"
check "the failure names the held emulator lock" 1 "$(grep -c '/tmp/utubot-emulator.lock stayed held' "$T/held.out")"
check "the failure is not a build failure" 0 "$(grep -c 'build of' "$T/held.out")"

# --- the android lock is held: the gate waits for it, then stops before the emulator lock and the work
rm -f "$STUB_GATE_LOG"
run_gate "$T/android.out" 1 0; check "the gate stops at the held android lock" 7 $?
check "the android lock is the first one taken" "cmd -w 42 8" "$(first_line)"
check "the gate takes one lock and no more" 1 "$(grep -c '^cmd' "$STUB_GATE_LOG")"
check "the failure names the held android lock" 1 "$(grep -c '/tmp/utubot-android.lock stayed held' "$T/android.out")"
check "the run stops before the worktree" 0 "$(grep -c '^git' "$STUB_GATE_LOG")"

# --- both locks are free: the gate keeps them and goes on (this host may not be able to write the build
# directory, so what is checked is that the locks did not stop the run, and the order below in the script)
rm -f "$STUB_GATE_LOG"
rc=0
run_gate "$T/free.out" || rc=$?
check "free locks let the gate on" 1 "$([ "$rc" != 5 ] && [ "$rc" != 7 ] && echo 1)"
check "the run does not report a held lock" 0 "$(grep -cE 'stayed held|cannot be opened' "$T/free.out")"
check "both locks are waited for, not refused" "cmd -w 42 9" "$(first_line 3)"
check "the suite would get both locks handed over" "env locked=1 retries=1 emu_locked=" "$(first_line 4)"

# --- the same order in the gate itself: the android lock, the emulator lock, the handover, the worktree, the build,
# the suite (which the gate runs with every argument it was given)
line() { grep -n "$1" "$GATE" | head -1 | cut -d: -f1; }
android=$(line 'hp_lock 8 "$LOCK"'); emu=$(line 'hp_lock 9 "$EMU_LOCK"')
hand=$(line 'export HP_EMU_LOCKED=1')
wt=$(line 'worktree add'); build=$(line 'gradlew'); suite=$(line 'happy_path.sh" "$APK"')
check "the android lock precedes the emulator lock, the worktree, the build and the suite" 1 \
  "$(( ${android:-0} > 0 && ${android:-0} < ${emu:-99999} && ${android:-0} < ${wt:-99999} && ${android:-0} < ${build:-99999} && ${android:-0} < ${suite:-99999} ))"
check "the emulator lock precedes the worktree, the build and the suite" 1 \
  "$(( ${emu:-0} > 0 && ${emu:-0} < ${wt:-99999} && ${emu:-0} < ${build:-99999} && ${emu:-0} < ${suite:-99999} ))"
check "the handover to the suite follows both locks and precedes the suite" 1 \
  "$(( ${emu:-0} < ${hand:-99999} && ${hand:-0} < ${suite:-99999} && ${hand:-0} > 0 ))"
check "the gate does not re-exec itself under a flock over a path" 0 "$(grep -c 'exec flock' "$GATE")"
check "the build inherits neither lock fd" 1 "$(grep -c 'gradlew.*8>&- 9>&-' "$GATE")"
check "the suite is run with every argument the gate was given" 1 "$(grep -c 'happy_path.sh" "$APK" "$@"' "$GATE")"

# --- the suite takes the android lock the same way: the same helper, on an fd, and no flock over a path
check "the suite takes the android lock with the shared helper" 1 "$(grep -c 'hp_lock 8 "$LOCK"' "$SUITE")"
check "the suite does not re-exec itself under a flock over a path" 0 "$(grep -c 'exec flock' "$SUITE")"
check "the suite keeps the android lock the gate handed over" 1 "$(grep -c 'HP_LOCKED:-' "$SUITE")"
check "the suite closes both lock fds on the adb server" 1 "$(grep -c 'adb start-server.*8>&- 9>&-' "$SUITE")"

[ "$FAILS" = 0 ] && echo "all passed" || { echo "$FAILS failed"; exit 1; }