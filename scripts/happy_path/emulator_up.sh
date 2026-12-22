# shellcheck shell=bash
# Sourced by scripts/happy_path.sh, scripts/happy_path_release.sh and scripts/happy_path/test_emulator_up.sh: the
# two /tmp locks of this host (one emulator at a time, one suite or gate at a time) and the emulator that starts
# under them. The live lock paths are the defaults; every test and ad-hoc run sets HP_EMU_LOCK (and the gate's
# LOCK, EMU_LOCK, OUT, WT) to its own scratch dir, so none of them ever creates a stray /tmp/utubot-*.lock.
#
#   HP_EMU_LOCK           the emulator lock every start takes (default /tmp/utubot-emulator.lock); the same file
#                         the gate, a worker run and the manual commands of docs/development.md take. A test or an
#                         ad-hoc run points it at its own scratch dir (and HP_LOCKED/HP_EMU_LOCKED at 0) so it
#                         never creates or locks the live /tmp/utubot-*.lock files of this host
#   HP_EMU_PORT           the console port of the emulator (default 5554)
#   HP_EMU_BOOT_TIMEOUT_S how long one boot attempt may take (default 240)
#   HP_EMU_RETRIES        boot attempts after the first (default 0: the shared suite waits once, the gate asks
#                         for more), and only ever when this run holds the lock
#   HP_EMU_STOP_TIMEOUT_S how long a stopped emulator may take to die and leave its port (default 30)
#   HP_EMU_LAUNCH         the command that starts the emulator (an array, set by the caller)
#   HP_EMU_LOCKED         1 when the caller already holds the lock on an inherited fd (the release gate takes it
#                         before its build and hands it to the suite); hp_emu_lock then does nothing
HP_EMU_LOCK=${HP_EMU_LOCK:-/tmp/utubot-emulator.lock}
HP_EMU_PORT=${HP_EMU_PORT:-5554}
HP_EMU_BOOT_TIMEOUT_S=${HP_EMU_BOOT_TIMEOUT_S:-240}
HP_EMU_RETRIES=${HP_EMU_RETRIES:-0}
HP_EMU_STOP_TIMEOUT_S=${HP_EMU_STOP_TIMEOUT_S:-30}
HP_EMU_LOCKED=${HP_EMU_LOCKED:-0}
HP_EMU_PID=

# hp_lock FD PATH WAIT_S: hold PATH's flock on FD for as long as this shell lives; WAIT_S is how long to wait for
# the lock, and 0 refuses at once. Children inherit the fd, so a caller that hands it on (the release gate to the
# suite, with HP_LOCKED=1 or HP_EMU_LOCKED=1) keeps one lock and not two: a second open of the same file is a
# second lock description, which the first one already excludes.
#
# The file is created world read-write (0666) when it is missing and opened read-only otherwise, never for writing
# and never truncated. On a shared /tmp with fs.protected_regular=2 an open with O_CREAT or for writing of a regular
# file owned by another, non-root uid is refused, so `flock PATH ...` (it opens with O_CREAT) and `exec 9>PATH`
# answer "Permission denied" (flock exits 66) to whichever uid did not create the file: a worker suite that ran
# first, after a reboot or after the 30-day /tmp cleanup, locks the root gate out. flock(2) needs no write
# permission, so the read-only open takes the same lock for every uid (UTB-1302).
# Returns 0 when held, 3 when another run holds it (or it stayed held past WAIT_S), 4 when it cannot be opened.
hp_lock() {
  local fd=$1 path=$2 wait_s=$3 quoted
  [ -e "$path" ] || (umask 000; : >>"$path") 2>/dev/null
  printf -v quoted '%q' "$path"
  if ! eval "exec $fd< $quoted"; then
    echo "the lock $path cannot be opened by this run (see the error above); that is not a held lock" >&2
    return 4
  fi
  if [ "$wait_s" = 0 ]; then
    flock -n "$fd" && return 0
    echo "the lock $path is held by another run (holder: $(fuser "$path" 2>/dev/null | tr -s ' '))" >&2
    return 3
  fi
  flock -w "$wait_s" "$fd" && return 0
  echo "the lock $path stayed held past ${wait_s}s" >&2
  return 3
}

# hp_emu_lock: take the emulator lock for as long as this shell lives, so no second emulator starts beside ours.
# Refuses at once when another run holds it: waiting would only race the other run for memory.
# Returns 0 when held, 1 when another run holds it, 2 when the file cannot be opened at all.
hp_emu_lock() {
  local rc
  [ "$HP_EMU_LOCKED" = 1 ] && return 0
  HP_EMU_LOCKED=0
  hp_lock 9 "$HP_EMU_LOCK" 0
  rc=$?
  [ "$rc" = 0 ] && { HP_EMU_LOCKED=1; return 0; }
  [ "$rc" = 4 ] && return 2
  return 1
}

# hp_emu_start LOG: start the emulator in the background with its output to LOG; sets HP_EMU_PID.
hp_emu_start() {
  "${HP_EMU_LAUNCH[@]}" >"$1" 2>&1 &
  HP_EMU_PID=$!
}

# hp_emu_booted SERIAL: 0 when the emulator reports sys.boot_completed=1.
hp_emu_booted() {
  [ "$(adb -s "$1" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ]
}

# hp_emu_wait_boot SERIAL LIMIT_S: poll the boot property until it is 1 or the limit is reached.
hp_emu_wait_boot() {
  local serial=$1 limit=$2 i
  for ((i = 0; i < limit; i++)); do
    hp_emu_booted "$serial" && return 0
    sleep 1
  done
  return 1
}

# hp_emu_gone PID: 0 when the process is gone (a zombie counts: it holds no port and no memory).
hp_emu_gone() {
  local pid=$1 state
  kill -0 "$pid" 2>/dev/null || return 0
  state=$(sed -n 's/^State:[[:space:]]*\([A-Za-z]\).*/\1/p' "/proc/$pid/status" 2>/dev/null)
  [ "$state" != Z ] && [ "$state" != X ] && return 1
  return 0
}

# hp_emu_port_busy PORT: 0 when something listens on the emulator's console port.
hp_emu_port_busy() {
  (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

# hp_emu_stop PID SERIAL: stop the emulator this run started, wait for it to die and for its port to be free,
# so the next start cannot meet the previous instance. The exit status of `emu kill` changes nothing here.
hp_emu_stop() {
  local pid=$1 serial=$2 i
  adb -s "$serial" emu kill >/dev/null 2>&1 || true
  if [ -n "$pid" ]; then
    kill "$pid" 2>/dev/null || true
    for ((i = 0; i < HP_EMU_STOP_TIMEOUT_S; i++)); do
      hp_emu_gone "$pid" && break
      sleep 1
    done
    hp_emu_gone "$pid" || { kill -9 "$pid" 2>/dev/null || true; sleep 1; }
    wait "$pid" 2>/dev/null || true
  fi
  for ((i = 0; i < HP_EMU_STOP_TIMEOUT_S; i++)); do
    hp_emu_port_busy "$HP_EMU_PORT" || return 0
    sleep 1
  done
  echo "the stopped emulator still holds port $HP_EMU_PORT" >&2
  return 1
}

# hp_emu_up SERIAL RUN: start the emulator and wait for its boot; on a timeout stop it and start once more.
# The second attempt only happens when this run holds the emulator lock: without it another emulator may be
# booting beside ours, and a retry would only double the wait (UTB-1272). Every attempt logs to its own file.
hp_emu_up() {
  local serial=$1 run=$2 attempt booted=0
  mkdir -p "$run"
  for ((attempt = 1; attempt <= HP_EMU_RETRIES + 1; attempt++)); do
    [ "$attempt" = 1 ] || echo "emulator retry $attempt of $((HP_EMU_RETRIES + 1)) after a boot timeout"
    hp_emu_start "$run/emulator-$attempt.log" || return 1
    if hp_emu_wait_boot "$serial" "$HP_EMU_BOOT_TIMEOUT_S"; then
      booted=1
      break
    fi
    echo "emulator did not boot within ${HP_EMU_BOOT_TIMEOUT_S} s (attempt $attempt, log $run/emulator-$attempt.log)"
    [ "$HP_EMU_LOCKED" = 1 ] || { echo "no retry: this run does not hold the emulator lock $HP_EMU_LOCK"; return 1; }
    hp_emu_stop "$HP_EMU_PID" "$serial" || return 1
  done
  [ "$booted" = 1 ]
}