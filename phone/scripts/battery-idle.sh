#!/usr/bin/env bash
# Phone battery idle measurement: one repeatable run of the app's idle cost on a real phone, so the numbers before and after the
# sleep mode (UTB-984) are comparable.
#
#   phone/scripts/battery-idle.sh <serial> <label> [minutes]   measure <minutes> (default 120) minutes of idle, write OUT_DIR
#   phone/scripts/battery-idle.sh --self-test                  no phone: a fake adb proves the math, the wake lock and the refusal
#
# The serial is always passed in; the script never touches another device. It refuses to run while the phone is on a charger
# (AC, USB or Wireless powered: true -> "plug out the charger first", exit 2), because a charging phone does not drain. ADB
# overrides the adb binary (the self-test uses a fake one) and SLEEP_CMD overrides sleep (the self-test sets it to `true` so the
# run does not wait). OUT_DIR overrides the output directory and defaults to ./temp/battery-<label>. The charge counter and the
# battery level are read from `dumpsys battery`; the charge counter is in microamp-hours.
#
# The run does: reset batterystats, read the charge counter and level, sleep <minutes>, read them again, then collect the app's
# battery stats, wake locks, jobs, deviceidle state, recording activity and the CPU share of the voice-capture thread (the capture
# thread name in FrameCapture.kt) into OUT_DIR. It prints one summary block and appends it to OUT_DIR/summary.txt. It is not run
# in CI and the self-test touches no device.
set -u

ADB="${ADB:-adb}"
SLEEP_CMD="${SLEEP_CMD:-sleep}"
OUT_DIR="${OUT_DIR:-}"
PKG="dev.utubot.phone"
CAPTURE_THREAD="voice-capture"
WORK="$(mktemp -d)"
SERIAL=""

log() { printf '%s\n' "$*"; }
fail() { log "  FAIL: $*"; }
ok() { log "  ok: $*"; }
adb_s() { "$ADB" -s "$SERIAL" "$@"; }

# shellcheck disable=SC2317  # called from the trap in main
finish() { rm -rf "$WORK"; }
trap finish EXIT

usage() {
  log "usage: $0 <serial> <label> [minutes]"
  exit 2
}

# Reads one field of a `dumpsys battery` dump: battery_field <dump> <name>. The name may hold a space (AC powered).
battery_field() {
  printf '%s\n' "$1" | sed -n "s/^[[:space:]]*$2: *//p" | head -1 | tr -d ' \r'
}

# True when the dump says the phone is on any charger (AC, USB or Wireless).
charger_on() {
  local dump="$1"
  [ "$(battery_field "$dump" 'AC powered')" = "true" ] && return 0
  [ "$(battery_field "$dump" 'USB powered')" = "true" ] && return 0
  [ "$(battery_field "$dump" 'Wireless powered')" = "true" ] && return 0
  return 1
}

# The average of the %CPU column of the voice-capture lines in threads.txt, one decimal; "n/a" when the thread is absent. The
# %CPU column is found from the top header so a variant that adds a TID column does not shift it (toybox top keeps it at 9).
capture_cpu() {
  awk -v pat="$CAPTURE_THREAD" '
    /%CPU/ { for (i = 1; i <= NF; i++) if ($i == "%CPU") { col = i } ; next }
    index($0, pat) { idx = (col ? col : 9); sum += $idx; n++ }
    END { if (n > 0) printf "%.1f", sum / n; else printf "n/a" }
  ' "$1" 2>/dev/null
}

# One idle run on the phone: refuse on a charger, reset, read the charge counter and level, sleep, read them again, collect the
# app's dumps into OUT_DIR, then print the summary block and append it to OUT_DIR/summary.txt.
measure() {
  local label="$1" minutes="$2"
  local dump start_charge start_level end_charge end_level
  local mah avg cpu audiolin deviceidle pid
  SERIAL="$3"
  OUT_DIR="${OUT_DIR:-./temp/battery-$label}"
  mkdir -p "$OUT_DIR" || { log "cannot create $OUT_DIR"; exit 1; }

  dump="$(adb_s shell dumpsys battery 2>/dev/null)"
  if charger_on "$dump"; then
    log "plug out the charger first"
    exit 2
  fi

  adb_s shell dumpsys batterystats --reset >/dev/null 2>&1
  start_charge="$(battery_field "$dump" 'Charge counter')"
  start_level="$(battery_field "$dump" 'level')"

  "$SLEEP_CMD" $(( minutes * 60 ))

  dump="$(adb_s shell dumpsys battery 2>/dev/null)"
  end_charge="$(battery_field "$dump" 'Charge counter')"
  end_level="$(battery_field "$dump" 'level')"

  adb_s shell dumpsys batterystats --charged "$PKG" >"$OUT_DIR/batterystats.txt" 2>&1
  adb_s shell dumpsys power 2>&1 | grep -E 'Wake Locks|PARTIAL_WAKE_LOCK|mWakefulness' >"$OUT_DIR/wakelocks.txt"
  adb_s shell dumpsys jobscheduler 2>&1 | grep -C3 "$PKG" >"$OUT_DIR/jobs.txt"
  adb_s shell dumpsys deviceidle 2>&1 | grep -E 'mState|mLightState' >"$OUT_DIR/deviceidle.txt"
  adb_s shell dumpsys audio 2>&1 | grep -A20 'Recording activity' >"$OUT_DIR/recording.txt"
  pid="$(adb_s shell pidof "$PKG" 2>/dev/null | tr -d ' \r')"
  if [ -n "$pid" ]; then
    adb_s shell top -H -b -n 3 -d 5 -p "$pid" 2>&1 | grep -E '%CPU|'"$CAPTURE_THREAD" >"$OUT_DIR/threads.txt"
  else
    : >"$OUT_DIR/threads.txt"
  fi

  mah="$(awk "BEGIN {printf \"%.1f\", (${start_charge:-0} - ${end_charge:-0}) / 1000}")"
  avg="$(awk "BEGIN {printf \"%.1f\", (${start_charge:-0} - ${end_charge:-0}) / 1000 / ($minutes / 60)}")"
  cpu="$(capture_cpu "$OUT_DIR/threads.txt")"
  if grep -Eq 'PARTIAL_WAKE_LOCK.*AudioIn' "$OUT_DIR/wakelocks.txt" 2>/dev/null; then audiolin="yes"; else audiolin="no"; fi
  deviceidle="$(tr '\n' ' ' <"$OUT_DIR/deviceidle.txt" 2>/dev/null)"

  {
    log "label: $label"
    log "minutes: $minutes"
    log "charge used $mah mAh"
    log "average $avg mA"
    log "voice-capture CPU $cpu"
    log "AudioIn: $audiolin"
    log "deviceidle: $deviceidle"
    log "battery level: ${start_level:-?}% -> ${end_level:-?}%"
  } | tee -a "$OUT_DIR/summary.txt"
}

# Proves the math, the wake lock, the thread CPU and the charger refusal with a fake adb (ADB): a fake phone whose battery charge
# counter falls by 60000 microamp-hours between two reads. Runs the script itself with minutes 60 and SLEEP_CMD=true, so the run
# does not wait. Checks: the idle run exits zero and its summary holds charge used 60.0 mAh, average 60.0 mA, AudioIn: yes and
# voice-capture CPU 4.0, and the output files exist; a run with AC powered: true exits 2 and prints the refusal message. No device
# is touched.
self_test() {
  local dir fake out rc outdir out2 rc2 pass=0 total=0
  dir="$WORK/selftest"
  mkdir -p "$dir" || return 1
  fake="$dir/fake-adb.sh"
  cat >"$fake" <<'FAKE'
#!/usr/bin/env bash
# Fake adb for the self-test. The battery charge counter falls between reads (3000000 then 2940000); FAKE_CHARGER=true makes the
# phone report AC powered: true. The read count is kept in $FAKE_STATE/battery_count so the second read differs from the first.
state="$FAKE_STATE"
mkdir -p "$state"
[ "$1" = "-s" ] && shift 2
cmd="$1"
shift
[ "$cmd" = "shell" ] || exit 0
sub="$*"
case "$sub" in
  "dumpsys battery"*)
    n="$(cat "$state/battery_count" 2>/dev/null || echo 0)"
    n=$((n + 1))
    echo "$n" >"$state/battery_count"
    if [ "$n" -eq 1 ]; then cc=3000000; else cc=2940000; fi
    printf 'Current Battery Service state:\n  AC powered: %s\n  USB powered: false\n  Wireless powered: false\n  level: 87\n  Charge counter: %s\n' "${FAKE_CHARGER:-false}" "$cc"
    ;;
  "dumpsys batterystats --reset"*) ;;
  "dumpsys batterystats --charged"*) echo "charged stats for the app" ;;
  "dumpsys power"*)
    printf 'Wake Locks: size=1\nPARTIAL_WAKE_LOCK %sAudioIn%s\nmWakefulness=Awake\n' "'" "'"
    ;;
  "dumpsys jobscheduler"*) echo "jobs bound to dev.utubot.phone: none" ;;
  "dumpsys deviceidle"*) echo "mState=IDLE mLightState=LIGHT" ;;
  "dumpsys audio"*) printf 'Recording activity:\n  (none)\n' ;;
  "pidof"*) echo "4321" ;;
  "top"*)
    printf '  PID USER      PR  NI    VIRT    RES    SHR S  %%CPU %%MEM     TIME+ COMMAND\n'
    printf ' 4321 u0_a123   20   0  123456  23456  12345 S   4.0  1.2   0:10.00 voice-capture\n'
    printf ' 4322 u0_a123   20   0  123456  23456  12345 S   0.0  0.5   0:01.00 other-thread\n'
    ;;
esac
exit 0
FAKE
  chmod +x "$fake"

  check() {
    total=$((total + 1))
    if [ "$2" -eq 0 ]; then pass=$((pass + 1)); ok "$1"; else fail "$1"; fi
  }

  outdir="$dir/out-idle"
  out="$(ADB="$fake" FAKE_STATE="$dir/state-idle" SLEEP_CMD=true OUT_DIR="$outdir" bash "$0" selftest-serial idle-label 60 2>&1)"
  rc=$?
  [ "$rc" -eq 0 ]; check "the idle run exits zero (rc $rc)" $?
  printf '%s' "$out" | grep -q "charge used 60.0 mAh"; check "charge used 60.0 mAh" $?
  printf '%s' "$out" | grep -q "average 60.0 mA"; check "average 60.0 mA" $?
  printf '%s' "$out" | grep -q "AudioIn: yes"; check "the AudioIn wake lock is seen" $?
  printf '%s' "$out" | grep -q "voice-capture CPU 4.0"; check "voice-capture CPU 4.0" $?
  [ -f "$outdir/batterystats.txt" ] && [ -f "$outdir/wakelocks.txt" ] && [ -f "$outdir/jobs.txt" ] &&
    [ -f "$outdir/deviceidle.txt" ] && [ -f "$outdir/recording.txt" ] && [ -f "$outdir/threads.txt" ] &&
    [ -f "$outdir/summary.txt" ]; check "the output files exist" $?

  out2="$(ADB="$fake" FAKE_CHARGER=true FAKE_STATE="$dir/state-charger" SLEEP_CMD=true OUT_DIR="$dir/out-charger" bash "$0" selftest-serial charger-label 60 2>&1)"
  rc2=$?
  [ "$rc2" -eq 2 ]; check "the charger refusal exits 2 (rc $rc2)" $?
  printf '%s' "$out2" | grep -q "plug out the charger first"; check "the charger refusal prints the message" $?

  log "self-test: $pass of $total checks passed"
  [ "$pass" -eq "$total" ]
}

main() {
  if [ "${1:-}" = "--self-test" ]; then
    self_test
    exit $?
  fi
  [ $# -ge 2 ] || usage
  local label="$2" minutes="${3:-120}"
  measure "$label" "$minutes" "$1"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi