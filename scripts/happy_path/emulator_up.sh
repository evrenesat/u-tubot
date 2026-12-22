# Sourced by scripts/happy_path.sh and scripts/happy_path/test_emulator_up.sh: one emulator at a time on this host.
#
#   HP_EMU_LOCK           the emulator lock every start takes (default /tmp/utubot-emulator.lock); the same file
#                         the gate, a worker run and the manual commands of docs/development.md take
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

# hp_emu_lock: take the emulator lock for as long as this shell lives, so no second emulator starts beside ours.
# Refuses at once when another run holds it: waiting would only race the other run for memory.
#
# The lock file is opened read-only and never created or truncated by an existing file: on a shared /tmp with
# fs.protected_regular=2 a regular file of another uid cannot be opened for writing at all, so `exec 9>` fails
# with "Permission denied" for whichever uid did not create it (and it would empty the file besides). A missing
# lock is created world read-write (0666), so no uid is locked out of the one emulator of the host (UTB-1300).
# Returns 0 when held, 1 when another run holds it, 2 when the file cannot be opened at all.
hp_emu_lock() {
  [ "$HP_EMU_LOCKED" = 1 ] && return 0
  HP_EMU_LOCKED=0
  [ -e "$HP_EMU_LOCK" ] || (umask 000; : >>"$HP_EMU_LOCK") 2>/dev/null
  if ! exec 9<"$HP_EMU_LOCK"; then
    echo "the emulator lock $HP_EMU_LOCK cannot be opened by this run (see the error above); that is not a held lock" >&2
    return 2
  fi
  flock -n 9 && { HP_EMU_LOCKED=1; return 0; }
  echo "the emulator lock $HP_EMU_LOCK is held by another run; no second emulator starts (holder: $(fuser "$HP_EMU_LOCK" 2>/dev/null | tr -s ' '))" >&2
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