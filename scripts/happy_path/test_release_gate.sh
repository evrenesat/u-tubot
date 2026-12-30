#!/usr/bin/env bash
# Tests of the release gate (scripts/happy_path_release.sh) with a stub flock and git: no build, no worktree, no
# network. Hermetic: the gate's LOCK, EMU_LOCK and OUT point at this test's scratch directory, so no run of this
# test touches a live /tmp/utubot-*.lock. The stub --show-toplevel answers a tree without scripts/happy_path/ (the
# watchdog runs the gate extracted from the tag in a clone that may sit on an old detached HEAD) and the stub git
# serves the lock helper the way the fetched tag would ($STUB_HELPER), so the gate reads nothing from the checkout.
#     scripts/happy_path/test_release_gate.sh
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
GATE="$REPO/scripts/happy_path_release.sh"
SUITE="$REPO/scripts/happy_path.sh"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

FAILS=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; FAILS=$((FAILS + 1)); fi
}

# The stub takes the place of the real flock. Both locks are taken on an fd ("flock -w N FD", hp_lock): the stub
# records the command and the environment of the run and answers the STUB_*_RC of that fd, so with 1 the gate stops
# at that lock and with 0 it goes on. A lock taken over a path is refused here: with fs.protected_regular=2 the
# kernel answers "Permission denied" to an O_CREAT or write open of a regular file another, non-root uid owns (UTB-1302).
mkdir -p "$T/bin" "$T/empty"
cat >"$T/bin/flock" <<'SH'
#!/usr/bin/env bash
{ printf 'cmd %s\n' "$*"; printf 'env locked=%s retries=%s emu_locked=%s\n' "${HP_LOCKED:-}" "${HP_EMU_RETRIES:-}" "${HP_EMU_LOCKED:-}"; } >>"$STUB_GATE_LOG"
case ${!#} in
  8) exit "${STUB_ANDROID_RC:-0}" ;;
  9) exit "${STUB_EMU_RC:-0}" ;;
  *) echo "the gate took an unexpected lock fd: $*" >&2; exit 98 ;;
esac
SH
# The stub git: --show-toplevel answers $STUB_REPO, a tree without the helper; the tag fetch succeeds; the tag's
# helper exists and is served only when $STUB_HELPER is a file (the fetched tag, not the checkout). Every other
# command is logged and fails, as an old detached HEAD would fail a worktree add.
cat >"$T/bin/git" <<'SH'
#!/usr/bin/env bash
case " $* " in
  *" --show-toplevel "*) echo "$STUB_REPO"; exit 0 ;;
  *" fetch "*) exit 0 ;;
  *" cat-file -e "*) [ -f "${STUB_HELPER:-}" ] && exit 0; exit 1 ;;
  *" show "*) [ -f "${STUB_HELPER:-}" ] && cat "$STUB_HELPER" && exit 0; exit 1 ;;
esac
printf 'git %s\n' "$*" >>"$STUB_GATE_LOG"
exit 1
SH
chmod +x "$T/bin/flock" "$T/bin/git"
export PATH="$T/bin:$PATH" STUB_GATE_LOG="$T/gate.log" STUB_REPO="$T/empty"
export STUB_HELPER="$REPO/scripts/happy_path/emulator_up.sh"
export LOCK="$T/android.lock" EMU_LOCK="$T/emulator.lock" OUT="$T/out"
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
check "the failure names the held emulator lock" 1 "$(grep -c "$EMU_LOCK stayed held" "$T/held.out")"
check "the failure is not a build failure" 0 "$(grep -c 'build of' "$T/held.out")"

# --- the android lock is held: the gate waits for it, then stops before the emulator lock and the work
rm -f "$STUB_GATE_LOG"
run_gate "$T/android.out" 1 0; check "the gate stops at the held android lock" 7 $?
check "the android lock is the first one taken" "cmd -w 42 8" "$(first_line)"
check "the gate takes one lock and no more" 1 "$(grep -c '^cmd' "$STUB_GATE_LOG")"
check "the failure names the held android lock" 1 "$(grep -c "$LOCK stayed held" "$T/android.out")"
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

# --- the tag has no lock helper either: the gate stops before any lock and names the tag (the stub serves no
# helper, like a tag from before scripts/happy_path/ existed)
rm -f "$STUB_GATE_LOG"; : >"$STUB_GATE_LOG"
STUB_HELPER="$T/missing.sh" run_gate "$T/nohelper.out"; check "the gate stops when the tag has no lock helper" 2 $?
check "the failure names the tag and the missing helper" 1 "$(grep -c "no scripts/happy_path/emulator_up.sh in utubot-v9.9.9" "$T/nohelper.out")"
check "no lock is taken before the helper is sourced" 0 "$(grep -c '^cmd' "$STUB_GATE_LOG")"
check "the run stops before the worktree" 0 "$(grep -c '^git' "$STUB_GATE_LOG")"

# --- the same order in the gate itself: the tag fetched, the helper sourced from it, the android lock, the
# emulator lock, the handover, the worktree, the build, the suite (which the gate runs with every argument)
line() { grep -nF "$1" "$GATE" | head -1 | cut -d: -f1; }
fetch=$(line 'fetch -q github'); src=$(line 'show "$TAG:scripts/happy_path/emulator_up.sh"')
android=$(line 'hp_lock 8 "$LOCK"'); emu=$(line 'hp_lock 9 "$EMU_LOCK"')
hand=$(line 'export HP_EMU_LOCKED=1')
wt=$(line 'worktree add'); build=$(line 'gradlew'); suite=$(line 'happy_path.sh" "$APK"')
check "the tag is fetched before the locks" 1 "$(( ${fetch:-0} > 0 && ${fetch:-99999} < ${android:-0} ))"
check "the helper is sourced from the tag before the locks" 1 "$(( ${src:-0} > 0 && ${src:-99999} < ${android:-0} ))"
check "the android lock precedes the emulator lock, the worktree, the build and the suite" 1 \
  "$(( ${android:-0} > 0 && ${android:-0} < ${emu:-99999} && ${android:-0} < ${wt:-99999} && ${android:-0} < ${build:-99999} && ${android:-0} < ${suite:-99999} ))"
check "the emulator lock precedes the worktree, the build and the suite" 1 \
  "$(( ${emu:-0} > 0 && ${emu:-0} < ${wt:-99999} && ${emu:-0} < ${build:-99999} && ${emu:-0} < ${suite:-99999} ))"
check "the handover to the suite follows both locks and precedes the suite" 1 \
  "$(( ${emu:-0} < ${hand:-99999} && ${hand:-0} < ${suite:-99999} && ${hand:-0} > 0 ))"
check "the gate does not source the helper from the checkout" 0 "$(grep -cF '. "$HERE/scripts/happy_path/emulator_up.sh"' "$GATE")"
check "the gate does not re-exec itself under a flock over a path" 0 "$(grep -c 'exec flock' "$GATE")"
check "the build inherits neither lock fd" 1 "$(grep -c 'gradlew.*8>&- 9>&-' "$GATE")"
check "the suite is run with every argument the gate was given" 1 "$(grep -c 'happy_path.sh" "$APK" "$@"' "$GATE")"
check "the lock paths and the output directory keep their live defaults" 3 \
  "$(( $(grep -cF 'LOCK=${LOCK:-/tmp/utubot-android.lock}' "$GATE") + $(grep -cF 'EMU_LOCK=${EMU_LOCK:-$HP_EMU_LOCK}' "$GATE") + $(grep -cF 'OUT=${OUT:-/tmp/utubot-happy-path/release-$VERSION}' "$GATE") ))"

# --- the suite takes the android lock the same way: the same helper, on an fd, and no flock over a path
check "the suite takes the android lock with the shared helper" 1 "$(grep -c 'hp_lock 8 "$LOCK"' "$SUITE")"
check "the suite does not re-exec itself under a flock over a path" 0 "$(grep -c 'exec flock' "$SUITE")"
check "the suite keeps the android lock the gate handed over" 1 "$(grep -c 'HP_LOCKED:-' "$SUITE")"
check "the suite closes both lock fds on the adb server" 1 "$(grep -c 'adb start-server.*8>&- 9>&-' "$SUITE")"

# --- the suite refuses a host another run holds (UTB-3078): the ports are checked before any work, the refusal is
# exit 8 (the train reads it as no verdict), and the stubs run the venv's python directly so the cleanup's kill
# reaches the servers and no run leaves one holding a port
check "the suite checks its stub, adb and emulator ports before any work" 1 "$(grep -c 'hp_port_busy' "$SUITE")"
check "the suite refuses a held port with exit 8" 1 "$(grep -c 'exit 8' "$SUITE")"
check "the port check precedes the firewall, the film and the stubs" 1 \
  "$(( $(grep -nF 'hp_port_busy' "$SUITE" | head -1 | cut -d: -f1) < $(grep -nF 'iptables -C OUTPUT' "$SUITE" | head -1 | cut -d: -f1) ))"
check "both backend stubs run the venv's python directly" 2 "$(grep -c 'exec .venv/bin/python3' "$SUITE")"
check "no stub is started through the uv wrapper" 0 "$(grep -c 'exec uv run' "$SUITE")"
check "the suite waits for its model stub to answer its own models" 1 "$(grep -c 'hp_wait_model' "$SUITE")"
check "the model stub refusal carries its code out (8 for a held port)" 1 "$(grep -c 'exit "$rc"' "$SUITE")"

# --- root's suite runs in a network of its own: after the locks and the one step that may need the network, before
# the port check and every server; both lock handovers and every argument pass through the restart
at() { grep -nF "$1" "$SUITE" | head -1 | cut -d: -f1; }
own=$(at 'exec unshare --net')
check "the suite restarts in its own network after the locks and the dependency sync" 1 \
  "$(( $(at 'hp_emu_lock ||') < ${own:-0} && $(at 'hp_sync_backend') < ${own:-0} ))"
check "the restart precedes the port check and the servers" 1 \
  "$(( ${own:-99999} < $(at 'hp_port_busy') && ${own:-99999} < $(at 'emulator_mock_films.py" --port') ))"
check "the restart hands over both locks" 1 "$(grep -c 'export HP_NETNS=1 HP_LOCKED=1 HP_EMU_LOCKED=1' "$SUITE")"
check "the restart passes every argument on" 1 "$(grep -c 'exec unshare --net.*"${ARGS\[@\]}"' "$SUITE")"
check "only root makes a network, once" 1 "$(grep -c 'id -u.*= 0.*HP_NETNS:-' "$SUITE")"

[ "$FAILS" = 0 ] && echo "all passed" || { echo "$FAILS failed"; exit 1; }