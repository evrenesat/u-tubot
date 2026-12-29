#!/usr/bin/env bash
# Tests of scripts/happy_path/emulator_up.sh with a stub emulator and adb (no emulator, no network). Runs as any uid:
# the checks that need a file this uid may not open are skipped as root, which opens every file.
#     scripts/happy_path/test_emulator_up.sh
# shellcheck disable=SC2034 # the HP_EMU_* variables belong to the sourced helper
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$T"' EXIT
. "$HERE/emulator_up.sh"

FAILS=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; FAILS=$((FAILS + 1)); fi
}
starts() { local n; n=$(grep -c '^start ' "$STUB_LOG" 2>/dev/null); echo "${n:-0}"; }
second_start() { grep '^start ' "$STUB_LOG" 2>/dev/null | sed -n 2p; }

# A stub emulator: records that it started and whether the emulator before it was still alive, holds the console
# port when asked to, and dies on the signal the suite sends. A stub adb answers the boot property only for a
# live emulator, and on `emu kill` it stops the recorded one (and, when asked, lets the next one boot).
mkdir -p "$T/bin"
cat >"$T/bin/fake-emulator" <<'PY'
#!/usr/bin/env python3
import os, socket, sys, time
log, pidfile, port = sys.argv[1], sys.argv[2], sys.argv[3]
prev = open(pidfile).read().strip() if os.path.exists(pidfile) else ""
alive = 0
if prev:
    try:
        os.kill(int(prev), 0)
        alive = 1
    except OSError:
        pass
with open(log, "a") as f:
    f.write("start pid=%d prev=%s prev_alive=%d\n" % (os.getpid(), prev or "-", alive))
with open(pidfile, "w") as f:
    f.write(str(os.getpid()))
print("fake emulator %d started" % os.getpid(), flush=True)
if port:
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", int(port)))
    s.listen(1)
time.sleep(300)
PY
cat >"$T/bin/adb" <<'SH'
#!/usr/bin/env bash
case " $* " in
  *" getprop sys.boot_completed "*)
    boot=$(cat "$STUB_BOOT_FILE" 2>/dev/null || echo 0)
    kill -0 "$(cat "$STUB_PIDFILE" 2>/dev/null)" 2>/dev/null || boot=0
    echo "$boot"; exit 0 ;;
  *" emu kill "*)
    echo "emu kill" >>"$STUB_KILLS"; [ "${STUB_BOOT_AFTER_KILL:-0}" = 1 ] && echo 1 >"$STUB_BOOT_FILE"
    [ "${STUB_EMU_KILL_FAILS:-0}" = 1 ] && exit 1
    kill "$(cat "$STUB_PIDFILE" 2>/dev/null)" 2>/dev/null; exit 0 ;;
esac
exit 0
SH
chmod +x "$T/bin/fake-emulator" "$T/bin/adb"
export PATH="$T/bin:$PATH"
export STUB_LOG="$T/starts.log" STUB_PIDFILE="$T/emu.pid" STUB_BOOT_FILE="$T/boot" STUB_KILLS="$T/kills.log"
export STUB_BOOT_AFTER_KILL=0
restart() { rm -f "$STUB_LOG" "$STUB_PIDFILE" "$STUB_KILLS"; echo 0 >"$STUB_BOOT_FILE"; }
HP_EMU_STOP_TIMEOUT_S=2
HP_EMU_BOOT_TIMEOUT_S=1
HP_EMU_LAUNCH=("$T/bin/fake-emulator" "$STUB_LOG" "$STUB_PIDFILE" "")

# --- the lock: one emulator at a time on this host, refused at once rather than waited out
HP_EMU_LOCK="$T/taken.lock"
hp_emu_lock
check "a free emulator lock is taken" 0 $?
check "the run knows it holds the lock" 1 "$HP_EMU_LOCKED"
HP_EMU_LOCK="$T/free.lock" HP_EMU_LOCKED=0
( HP_EMU_LOCK="$T/free.lock"; hp_emu_lock && sleep 3 ) & HOLDER=$!
sleep 0.5
start=$(date +%s)
hp_emu_lock 2>"$T/refused.err"
check "a held emulator lock is refused" 1 $?
check "the refusal does not wait it out" 1 "$(( $(date +%s) - start <= 2 ))"
check "the refusal names the lock" 1 "$(grep -c "$T/free.lock" "$T/refused.err")"
check "the run does not claim the lock" 0 "$HP_EMU_LOCKED"
out=$( HP_EMU_LOCK="$T/free.lock"; HP_EMU_LOCKED=1; hp_emu_lock; echo "rc=$?" )
check "a lock handed over by the gate is kept, not taken again" "rc=0" "$out"
kill $HOLDER 2>/dev/null; wait $HOLDER 2>/dev/null

# --- the shared helper both scripts take their locks with: hp_lock FD PATH WAIT_S, and WAIT_S 0 refuses at once
hp_lock 7 "$T/hp-free.lock" 0
check "hp_lock takes a free lock on the fd it is given" 0 $?
exec 7>&-
( hp_lock 7 "$T/hp-taken.lock" 0 >/dev/null 2>&1 && sleep 3 ) & HP_HOLDER=$!
sleep 0.5
start=$(date +%s)
hp_lock 7 "$T/hp-taken.lock" 0 2>"$T/hp-refused.err"
check "hp_lock refuses at once when WAIT_S is 0" 3 $?
check "the refusal does not wait it out" 1 "$(( $(date +%s) - start <= 2 ))"
check "the refusal names the lock" 1 "$(grep -c "$T/hp-taken.lock" "$T/hp-refused.err")"
start=$(date +%s)
hp_lock 7 "$T/hp-taken.lock" 1 2>"$T/hp-wait.err"
check "hp_lock gives up after WAIT_S" 3 $?
check "hp_lock waited for the lock, up to WAIT_S" 1 "$(( $(date +%s) - start >= 1 ))"
check "the timeout says the lock stayed held" 1 "$(grep -c 'stayed held' "$T/hp-wait.err")"
kill $HP_HOLDER 2>/dev/null; wait $HP_HOLDER 2>/dev/null

# --- the lock file of another uid. fs.protected_regular=2 refuses a write open (and any O_CREAT open) of a regular
# file in a sticky world-writable directory that this uid does not own, so the lock has to be taken with a read-only
# open. As root the file is given to another uid for real; otherwise a file this uid may not write
# stands in, and the open that fails is the same one.
foreign_lock() { # PATH: a lock file this run may not write
  local path=$1 uid
  echo keep >"$path"
  if [ "$(id -u)" = 0 ]; then
    uid=$(awk -F: '$3 != 0 { print $3; exit }' /etc/passwd)
    chown "$uid" "$path" 2>/dev/null && return 0
  fi
  chmod 0444 "$path"
}
HP_EMU_LOCK="$T/foreign.lock" HP_EMU_LOCKED=0
foreign_lock "$T/foreign.lock"
hp_emu_lock 2>"$T/foreign.err"
check "a lock file this run may not write is taken" 0 $?
check "the taken lock is not emptied" 1 "$(grep -c keep "$T/foreign.lock")"
check "the run knows it holds it" 1 "$HP_EMU_LOCKED"
if [ "$(id -u)" != 0 ]; then
  ( : >>"$T/foreign.lock" ) 2>/dev/null
  check "the stand-in really refuses a write open" 1 $?
fi
chmod 0644 "$T/foreign.lock" 2>/dev/null
HP_EMU_LOCK="$T/existing.lock" HP_EMU_LOCKED=0
echo keep >"$T/existing.lock"
hp_emu_lock
check "taking a lock does not empty the file" 1 "$(grep -c keep "$T/existing.lock")"

# --- a missing lock is created world read-write, so no uid is locked out of the one emulator of the host
rm -f "$T/fresh.lock"
( umask 077; HP_EMU_LOCK="$T/fresh.lock"; HP_EMU_LOCKED=0; hp_emu_lock )
check "a missing lock is created world read-write" 666 "$(stat -c %a "$T/fresh.lock")"

# --- the path is quoted and not expanded twice: a lock file whose name holds a space and a $ is the file it names
mkdir -p "$T/lock dir"
HP_EMU_LOCK="$T/lock dir/a\$b.lock" HP_EMU_LOCKED=0
hp_emu_lock
check 'a lock path with a space and a $ is taken' 0 $?
check 'the lock it took is the file it named' 666 "$(stat -c %a "$T/lock dir/a\$b.lock")"

# --- a lock that cannot be opened at all is not reported as held (the probe tells the two apart too). Root opens
# every file, so a mode that refuses it cannot be set up as root (as scripts/watchdog/tests/test_watchdog.py does).
if [ "$(id -u)" != 0 ]; then
  HP_EMU_LOCK="$T/closed.lock" HP_EMU_LOCKED=0
  : >"$T/closed.lock"; chmod 000 "$T/closed.lock"
  hp_emu_lock 2>"$T/closed.err"
  check "a lock that cannot be opened is not a held lock" 2 $?
  check "the failure says it cannot be opened" 1 "$(grep -c 'cannot be opened' "$T/closed.err")"
  check "the failure does not call it held" 0 "$(grep -c 'held by another run' "$T/closed.err")"
  chmod 0644 "$T/closed.lock"
fi

# --- a boot timeout: one retry, and the failed emulator is gone before the next one starts
# (every block runs on its own port: the host may have a real emulator on the default 5554)
HP_EMU_LOCK="$T/retry.lock" HP_EMU_RETRIES=1 HP_EMU_PORT=25833
HP_EMU_LAUNCH=("$T/bin/fake-emulator" "$STUB_LOG" "$STUB_PIDFILE" "$HP_EMU_PORT")
restart
hp_emu_lock
hp_emu_up emulator-5554 "$T/run-retry"
check "a boot that never completes fails" 1 $?
check "the boot is tried twice" 2 "$(starts)"
check "the failed emulator is dead before the retry" 1 "$(second_start | grep -c 'prev_alive=0')"
check "each failed attempt is killed through adb" 2 "$(grep -c '^emu kill' "$STUB_KILLS")"
check "the first attempt keeps its own log" 1 "$(test -s "$T/run-retry/emulator-1.log" && echo 1 || echo 0)"
check "the retry logs to its own file" 1 "$(test -s "$T/run-retry/emulator-2.log" && echo 1 || echo 0)"

# --- without the lock there is no retry: a contended host fails once, not twice as long
HP_EMU_LOCK="$T/nolock.lock" HP_EMU_LOCKED=0 HP_EMU_RETRIES=1 HP_EMU_PORT=25834
restart
hp_emu_up emulator-5554 "$T/run-nolock"
check "a boot that never completes fails without the lock" 1 $?
check "no retry happens without the emulator lock" 1 "$(starts)"

# --- the shared suite waits once by default; only the gate asks for the retry
check "the suite's default is a single boot attempt" 0 "$(env -u HP_EMU_RETRIES bash -c ". '$HERE/emulator_up.sh'; echo \$HP_EMU_RETRIES")"
HP_EMU_LOCKED=1 HP_EMU_RETRIES=0 HP_EMU_PORT=25835
HP_EMU_LAUNCH=("$T/bin/fake-emulator" "$STUB_LOG" "$STUB_PIDFILE" "$HP_EMU_PORT")
restart
hp_emu_up emulator-5554 "$T/run-once"
check "HP_EMU_RETRIES=0 starts the emulator once" 1 "$(starts)"

# --- a boot that succeeds on the retry, on a port the previous instance still held
HP_EMU_LOCK="$T/second.lock" HP_EMU_RETRIES=1 HP_EMU_PORT=25831 HP_EMU_BOOT_TIMEOUT_S=3
export STUB_BOOT_AFTER_KILL=1
HP_EMU_LAUNCH=("$T/bin/fake-emulator" "$STUB_LOG" "$STUB_PIDFILE" "$HP_EMU_PORT")
restart
hp_emu_lock
hp_emu_up emulator-5554 "$T/run-second"
check "a boot that completes on the retry passes" 0 $?
check "the emulator was started twice" 2 "$(starts)"
check "the second instance found the port free" 1 "$(second_start | grep -c 'prev_alive=0')"
hp_emu_stop "$HP_EMU_PID" emulator-5554
check "the stopped emulator leaves its port" 0 $?

# --- `emu kill` that fails changes nothing: the suite kills the emulator it started and waits for it
HP_EMU_LOCK="$T/unkillable.lock" HP_EMU_RETRIES=1 HP_EMU_PORT=25832 HP_EMU_BOOT_TIMEOUT_S=1
export STUB_EMU_KILL_FAILS=1 STUB_BOOT_AFTER_KILL=0
HP_EMU_LAUNCH=("$T/bin/fake-emulator" "$STUB_LOG" "$STUB_PIDFILE" "$HP_EMU_PORT")
restart
hp_emu_lock
hp_emu_up emulator-5554 "$T/run-unkillable"
check "a boot that never completes fails" 1 $?
check "the emulator is dead although emu kill failed" 1 "$(second_start | grep -c 'prev_alive=0')"
hp_emu_port_busy "$HP_EMU_PORT"   # 0 when something still listens, 1 when the port is free
check "the port is free although emu kill failed" 1 $?

# --- hp_port_busy: the suite's refusal of a host another run holds (UTB-3078) sees a listener and a free port alike
python3 -m http.server 25836 --bind 127.0.0.1 --directory "$T" >/dev/null 2>&1 & LISTENER=$!
sleep 1
hp_port_busy 25836
check "a port with a listener is busy" 0 $?
hp_emu_port_busy 25836
check "the emulator's port check is the same one" 0 $?
hp_port_busy 25837
check "a free port is not busy" 1 $?
kill $LISTENER 2>/dev/null; wait $LISTENER 2>/dev/null

[ "$FAILS" = 0 ] && echo "all passed" || { echo "$FAILS failed"; exit 1; }