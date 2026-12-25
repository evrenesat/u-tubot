#!/usr/bin/env bash
# Phone stand soak: the stand mode of the debug build of the phone app on a real phone, two hours by default.
#
#   phone/scripts/stand-soak.sh <serial> [--minutes N] [--out DIR]   N defaults to 120, DIR to ./temp/stand-soak
#   phone/scripts/stand-soak.sh --self-test                          no phone: a fake adb runs the whole script three times
#
# The serial is always passed in; the script never touches another device and never taps the screen. It needs a debug build (the
# stand and the crash_renderer extras act only there), adb, a phone paired to a server, Wi-Fi it may switch for a minute, and the
# phone set to the wake word on with listening "on-screen only": step d's stop after Home happens only with that setting — with the
# default "always" the app keeps listening after Home, as it should (StandFlowTest), so the step would fail a healthy phone. Every
# step is one line of the report, PASS or FAIL; the run goes on after a FAIL and exits 1 when a step failed. The report goes to
# stdout and to DIR/report.txt, with the phone model, the app version and the times, and it lists the screenshots of the run.
#
# The steps run in the order of the plan with two deviations the run needs: the voice check (c) follows the launch, while the log
# is still fresh, and the three steps that leave the stand (d Home, e Wi-Fi, f the renderer crash) come after the idle soak (b), so
# the hours are proven with the stand on and nothing touching the phone.
#
# ADB overrides the adb binary, SLEEP_CMD overrides sleep, SOAK_POLL_S the gap of the log polls and OUT_DIR the output directory
# (the self-test sets all of them, so no run waits). Wi-Fi is switched back on on every exit: success, failure and Ctrl-C.
set -u

ADB="${ADB:-adb}"
SLEEP_CMD="${SLEEP_CMD:-sleep}"
POLL_S="${SOAK_POLL_S:-1}"

PKG="dev.utubot.phone"
ACTIVITY="$PKG/.MainActivity"
STAND_TAG="UtubotStand"
VOICE_TAG="UtubotVoice"
SHELL_TAG="UtubotShell"
WAKEFULNESS_AWAKE="mWakefulness=Awake"

DEFAULT_MINUTES=120
DEFAULT_OUT_DIR="./temp/stand-soak"
CHECK_INTERVAL_S=60
SCREENSHOT_EVERY_MINUTES=10
STAND_ON_S=30
SELF_CHECK_S=30
HOME_STOP_S=2
HOME_BACK_S=5
WIFI_OFF_S=60
SHELL_BACK_S=30
CRASH_S=30

SERIAL=""
MINUTES="$DEFAULT_MINUTES"
OUT_DIR="${OUT_DIR:-}"
REPORT_FILE=""
FAILED=0
DETAIL=""
WIFI_OFF=0
START_LEVEL=""
SCREENSHOTS=()
WORK="$(mktemp -d)"

log() { printf '%s\n' "$*"; }
ok() { log "  ok: $*"; }
fail() { FAILED=1; log "  FAIL: $*"; }
note() { DETAIL="${DETAIL:+$DETAIL; }$*"; }
adb_s() { "$ADB" -s "$SERIAL" "$@"; }
one() { printf '%s\n' "$1" | head -1 | tr -d '\r'; }

# Switches Wi-Fi back on once, when the run switched it off, and warns loudly when the phone does not take it.
# shellcheck disable=SC2317  # called from the trap in finish
restore_wifi() {
  [ "$WIFI_OFF" -eq 1 ] || return 0
  WIFI_OFF=0
  if adb_s shell svc wifi enable >"$WORK/wifi.txt" 2>&1; then
    log "Wi-Fi switched back on"
    return 0
  fi
  log "WARNING: WI-FI IS STILL OFF: switch it back on by hand ($(tail -1 "$WORK/wifi.txt"))" >&2
  return 1
}

# The one EXIT path: Wi-Fi back on, the work dir removed, and the status the run ended with (non-zero when a step failed).
# shellcheck disable=SC2317  # called from the trap
finish() {
  local rc="$1"
  restore_wifi || rc=1
  rm -rf "$WORK"
  exit "$rc"
}
trap 'finish $?' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

usage() {
  log "usage: $0 <serial> [--minutes N] [--out DIR]"
  log "       $0 --self-test"
  exit 2
}

clear_log() { adb_s logcat -c >/dev/null 2>&1; }

# The log of one tag as it is now.
tag_log() { adb_s logcat -d -s "$1:I" 2>/dev/null; }

# Waits until the epoch $3 for a line of tag $1 matching $2; prints the lines it found.
wait_until() {
  local tag="$1" pattern="$2" end="$3" found
  while :; do
    found="$(tag_log "$tag" | grep -E "$pattern")"
    if [ -n "$found" ]; then printf '%s\n' "$found"; return 0; fi
    [ "$(date +%s)" -lt "$end" ] || return 1
    "$SLEEP_CMD" "$POLL_S"
  done
}

# Waits up to $3 seconds for a line of tag $1 matching $2; prints the lines it found.
wait_line() { wait_until "$1" "$2" "$(( $(date +%s) + $3 ))"; }

# Writes one screenshot to OUT_DIR and remembers its name; the report lists them, and they show that the block moves.
screencap() {
  local label="$1" path
  path="$OUT_DIR/screen-$(date +%H%M%S)-$label.png"
  adb_s exec-out screencap -p >"$path" 2>/dev/null
  if [ -s "$path" ]; then
    SCREENSHOTS+=("$(basename "$path")")
    log "  screenshot: $(basename "$path")"
  else
    rm -f "$path"
    log "  no screenshot for $label"
  fi
}

phone_model() { adb_s shell getprop ro.product.model 2>/dev/null | tr -d '\r'; }

app_version() {
  local dump
  dump="$(adb_s shell dumpsys package "$PKG" 2>/dev/null)"
  printf '%s (code %s)' \
    "$(printf '%s\n' "$dump" | sed -n 's/.*versionName=\([^ ]*\).*/\1/p' | head -1)" \
    "$(printf '%s\n' "$dump" | sed -n 's/.*versionCode=\([0-9]*\).*/\1/p' | head -1)"
}

battery_level() { adb_s shell dumpsys battery 2>/dev/null | sed -n 's/^[[:space:]]*level: *//p' | head -1 | tr -d ' \r'; }

app_pid() { adb_s shell pidof "$PKG" 2>/dev/null | tr -d ' \r' | awk '{print $1}'; }

wakefulness() { adb_s shell dumpsys power 2>/dev/null | grep -E 'mWakefulness' | head -1 | tr -d ' \r'; }

# The run starts the app: the screen awake, the keyguard gone, the log empty and the app with the stand extra. The extras go as
# String extras (--es <name> true), the word MainActivity reads with debugExtraOn; DebugExtraTest pins both halves of that wire.
launch_stand() {
  adb_s shell am force-stop "$PKG" >/dev/null 2>&1
  adb_s shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1
  adb_s shell wm dismiss-keyguard >/dev/null 2>&1
  clear_log
  adb_s shell am start -n "$ACTIVITY" --es stand true >/dev/null 2>&1
}

# a. The app starts with the stand extra and the stand log says the stand came on.
step_stand_on() {
  launch_stand
  local on
  if on="$(wait_line "$STAND_TAG" 'stand: .* -> on' "$STAND_ON_S")"; then
    note "log: $(one "$on")"
  else
    note "no 'stand: ... -> on' in $STAND_ON_S s"; return 1
  fi
}

# c. The voice log shows one live capture and the self-check line OK, and never two captures.
step_one_capture() {
  local selfcheck twice
  if ! selfcheck="$(wait_line "$VOICE_TAG" 'selfcheck OK' "$SELF_CHECK_S")"; then
    note "no 'selfcheck OK' in $SELF_CHECK_S s"; return 1
  fi
  note "log: $(one "$selfcheck")"
  twice="$(tag_log "$VOICE_TAG" | grep -E 'selfcheck FAIL|captures: (0|[2-9]|[1-9][0-9]+) live')"
  if [ -n "$twice" ]; then
    note "more than one capture: $(one "$twice")"; return 1
  fi
  note "one live capture, never two"
}

# b. The screen stays on for the whole run: dumpsys power says Awake at every check, once a minute, with a screenshot every ten.
step_screen_on() {
  local minute=1 asleep=0 seen first_bad=""
  while :; do
    seen="$(wakefulness)"
    case "$seen" in
      *"$WAKEFULNESS_AWAKE"*) ;;
      *) asleep=$((asleep + 1)); [ -n "$first_bad" ] || first_bad="minute $minute: ${seen:-no wakefulness line}" ;;
    esac
    if [ $((minute % SCREENSHOT_EVERY_MINUTES)) -eq 0 ]; then screencap "minute-$minute"; fi
    [ "$minute" -ge "$MINUTES" ] && break
    minute=$((minute + 1))
    "$SLEEP_CMD" "$CHECK_INTERVAL_S"
  done
  if [ "$asleep" -eq 0 ]; then
    note "all $MINUTES once-a-minute checks Awake"
  else
    note "$asleep of $MINUTES once-a-minute checks not Awake ($first_bad)"; return 1
  fi
}

# d. Home: within 2 s the voice log shows listening stopped and the stand log shows the stand off; the app started again listens within 5 s.
# The stop and the restart need the phone set to the wake word on with listening "on-screen only": with the default "always" the
# app keeps listening after Home (as it should), and with the wake word off nothing listens again when the app comes back.
step_home() {
  local end stopped off back
  clear_log
  adb_s shell input keyevent KEYCODE_HOME >/dev/null 2>&1
  end=$(( $(date +%s) + HOME_STOP_S ))
  if ! stopped="$(wait_until "$VOICE_TAG" 'listen: .* -> Stopped' "$end")"; then
    note "listening is not stopped $HOME_STOP_S s after Home; the step needs the wake word on and listening 'on-screen only' (with the default 'always' the app keeps listening after Home)"; return 1
  fi
  if ! off="$(wait_until "$STAND_TAG" 'stand: .* -> off' "$end")"; then
    note "the stand is still on $HOME_STOP_S s after Home"; return 1
  fi
  note "Home: $(one "$stopped") and $(one "$off")"
  adb_s shell am start -n "$ACTIVITY" >/dev/null 2>&1
  if ! back="$(wait_line "$VOICE_TAG" 'listen: .* -> (Starting|Listening)' "$HOME_BACK_S")"; then
    note "listening is not back $HOME_BACK_S s after the app came back; the step needs the wake word on (with it off nothing listens again)"; return 1
  fi
  note "listening back: $(one "$back")"
}

# e. Wi-Fi off for 60 s and on again: the app keeps its process id and the shell tears nothing down; the page comes back on its own
# polls, which no log line shows, and the shell's NetworkBack line is noted when the phone's network callback fires. No tap.
step_wifi() {
  local pid_before pid_after gone back
  pid_before="$(app_pid)"
  clear_log
  adb_s shell svc wifi disable >/dev/null 2>&1
  WIFI_OFF=1
  "$SLEEP_CMD" "$WIFI_OFF_S"
  if adb_s shell svc wifi enable >/dev/null 2>&1; then
    WIFI_OFF=0
  fi
  back="$(wait_line "$SHELL_TAG" 'shell: NetworkBack' "$SHELL_BACK_S" || true)"
  gone="$(tag_log "$SHELL_TAG" | grep -E 'shell: RendererGone' || true)"
  pid_after="$(app_pid)"
  if [ -n "$gone" ]; then
    note "the outage tore the page down: $(one "$gone")"; return 1
  fi
  if [ -z "$pid_before" ] || [ "$pid_before" != "$pid_after" ]; then
    note "the app did not keep its process through the outage ($pid_before -> ${pid_after:-none})"; return 1
  fi
  if [ -n "$back" ]; then
    note "the app kept its process through the outage; the shell met the network again: $(one "$back")"
  else
    note "the app kept its process through the outage; the shell logged no network line"
  fi
}

# f. The crash_renderer extra: the shell log shows RendererGone and Recreate, the process id is the one before, and the stand is on.
step_crash() {
  local on gone loaded pid_before pid_after
  clear_log
  adb_s shell am start -n "$ACTIVITY" --es stand true >/dev/null 2>&1
  if ! on="$(wait_line "$STAND_TAG" 'stand: .* -> on' "$STAND_ON_S")"; then
    note "the stand did not come on before the crash"; return 1
  fi
  pid_before="$(app_pid)"
  adb_s shell am start -n "$ACTIVITY" --es crash_renderer true >/dev/null 2>&1
  if ! gone="$(wait_line "$SHELL_TAG" 'shell: RendererGone -> Recreate' "$CRASH_S")"; then
    note "no 'RendererGone -> Recreate' in $CRASH_S s"; return 1
  fi
  if ! loaded="$(wait_line "$SHELL_TAG" 'shell: Loaded' "$CRASH_S")"; then
    note "the page did not load after the crash in $CRASH_S s"; return 1
  fi
  pid_after="$(app_pid)"
  if [ -z "$pid_before" ] || [ "$pid_before" != "$pid_after" ]; then
    note "the process id is not the one before ($pid_before -> ${pid_after:-none})"; return 1
  fi
  if tag_log "$STAND_TAG" | grep -qE 'stand: .* -> off'; then
    note "the stand went off with the crash"; return 1
  fi
  note "$(one "$gone") then $(one "$loaded"), pid $pid_after, the stand on: $(one "$on")"
}

# g. The battery level at the start and the end, and the app's batterystats, reset at the start.
battery_start() {
  adb_s shell dumpsys batterystats --reset >/dev/null 2>&1
  START_LEVEL="$(battery_level)"
}

step_battery() {
  local end_level
  end_level="$(battery_level)"
  adb_s shell dumpsys batterystats --charged "$PKG" >"$OUT_DIR/batterystats.txt" 2>&1
  if [ ! -s "$OUT_DIR/batterystats.txt" ]; then
    adb_s shell dumpsys batterystats 2>/dev/null | grep -i -C2 "$PKG" >"$OUT_DIR/batterystats.txt"
  fi
  if [ -z "$START_LEVEL" ]; then note "no battery level at the start"; return 1; fi
  if [ -z "$end_level" ]; then note "no battery level at the end"; return 1; fi
  if [ ! -s "$OUT_DIR/batterystats.txt" ]; then note "no batterystats for $PKG"; return 1; fi
  note "level ${START_LEVEL}% -> ${end_level}%, batterystats.txt $(wc -l <"$OUT_DIR/batterystats.txt" | tr -d ' ') lines"
}

# h. The screenshots of the run: one at the start, one every ten minutes and one at the end, listed by name.
step_screenshots() {
  if [ "${#SCREENSHOTS[@]}" -eq 0 ]; then note "no screenshot"; return 1; fi
  note "${#SCREENSHOTS[@]} files: ${SCREENSHOTS[*]+"${SCREENSHOTS[*]}"}"
}

# One step, one line of the report: its letter and name, PASS or FAIL, and what it saw.
run_step() {
  local label="$1" verdict rc=0 line
  DETAIL=""
  "$2" || rc=1
  verdict=PASS
  if [ "$rc" -ne 0 ]; then verdict=FAIL; FAILED=1; fi
  line="$(printf '%s: %s (%s)' "$label" "$verdict" "$DETAIL")"
  printf '%s\n' "$line" | tee -a "$REPORT_FILE"
}

report_lines() {
  printf '%s\n' "$@" | tee -a "$REPORT_FILE"
}

# Proves the whole script with a fake adb (ADB): one run where every step passes, one where step d fails and the run goes on and
# exits 1, and one where the phone is not ready and the run stops before the first step. The fake phone writes the log lines the
# app writes for the actions the script takes, so no device is touched.
self_test() {
  local dir fake out rc outdir total=0 pass=0
  dir="$WORK/selftest"
  mkdir -p "$dir" || return 1
  fake="$dir/fake-adb.sh"
  cat >"$fake" <<'FAKE'
#!/usr/bin/env bash
# Fake adb for the self-test: a phone that answers the soak's reads and writes the log lines the app writes for its actions.
# FAKE_FAIL_STEP=d makes the Home press leave the listening alone, so step d fails.
state="$FAKE_STATE"
mkdir -p "$state"
add() { tag="$1"; shift; printf '%s\n' "$*" >>"$state/log-$tag"; }
[ "$1" = "-s" ] && shift 2
cmd="$1"
shift
case "$cmd" in
  logcat)
    case "$1" in
      -c)
        : >"$state/log-UtubotStand"
        : >"$state/log-UtubotVoice"
        : >"$state/log-UtubotShell"
        ;;
      -d)
        tag=""
        for arg in "$@"; do case "$arg" in Utubot*) tag="${arg%%:*}" ;; esac; done
        cat "$state/log-$tag" 2>/dev/null
        ;;
    esac
    ;;
  get-state)
    printf '%s\n' "${FAKE_ADB_STATE:-device}"
    ;;
  shell)
    case "$*" in
      "am start"*"--es stand true"*)
        add UtubotStand "stand: Button -> on (Button)"
        add UtubotVoice "listen: Stopped -> Starting (app open)"
        add UtubotVoice "listen: Starting -> Listening (app open)"
        add UtubotVoice "selfcheck OK: captures live=1 loops=1 pausesLast60s=0 rms>0=true"
        add UtubotVoice "captures: 1 live, state Listening"
        ;;
      "am start"*"--es crash_renderer true"*)
        add UtubotShell "shell: RendererGone -> Recreate failures=1"
        add UtubotShell "shell: Loaded -> None failures=0"
        ;;
      "am start"*)
        add UtubotVoice "listen: Stopped -> Starting (app open)"
        add UtubotVoice "listen: Starting -> Listening (app open)"
        ;;
      "input keyevent KEYCODE_HOME"*)
        add UtubotStand "stand: AppHidden -> off (Button)"
        [ "${FAKE_FAIL_STEP:-}" = d ] || add UtubotVoice "listen: Listening -> Stopped (shutdown)"
        ;;
      # The page is loaded when Wi-Fi goes off, so the app logs nothing for the outage; on the way back the default-network
      # callback fires and the shell logs NetworkBack (nothing failed, so no retry).
      "svc wifi disable"*) : ;;
      "svc wifi enable"*) add UtubotShell "shell: NetworkBack -> None failures=0" ;;
      "dumpsys power"*) printf 'Display Power: state=ON\nmWakefulness=Awake\n' ;;
      "dumpsys battery"*) printf 'Current Battery Service state:\n  level: 87\n' ;;
      "dumpsys batterystats --reset"*) ;;
      "dumpsys batterystats"*) printf 'Uid 10042: dev.utubot.phone\n  +1m running 60s\n' ;;
      "dumpsys package"*) printf '    versionName=0.1.0\n    versionCode=12\n' ;;
      "getprop ro.product.model"*) printf 'FakePhone 7\n' ;;
      "pidof"*) printf '4321\n' ;;
    esac
    ;;
  exec-out)
    case "$*" in *screencap*) printf '\211PNG\r\n\032\nfake screenshot' ;; esac
    ;;
esac
exit 0
FAKE
  chmod +x "$fake"

  check() {
    total=$((total + 1))
    if [ "$2" -eq 0 ]; then pass=$((pass + 1)); ok "$1"; else fail "$1"; fi
  }

  outdir="$dir/pass"
  out="$(ADB="$fake" FAKE_STATE="$dir/state-pass" SLEEP_CMD=true SOAK_POLL_S=0 OUT_DIR="$outdir" bash "$0" selftest-serial --minutes 1 2>&1)"
  rc=$?
  [ "$rc" -eq 0 ]; check "the run where every step passes exits zero (rc $rc)" $?
  [ "$(printf '%s\n' "$out" | grep -c ': PASS (')" -eq 8 ]; check "all eight steps report PASS" $?
  [ "$(printf '%s\n' "$out" | grep -c ': FAIL (')" -eq 0 ]; check "no step reports FAIL" $?
  [ -f "$outdir/report.txt" ]; check "the report is written to the output directory" $?
  [ "$(grep -c ': PASS (' "$outdir/report.txt")" -eq 8 ]; check "the report file holds the eight PASS lines" $?
  grep -q 'model: FakePhone 7' "$outdir/report.txt" 2>/dev/null; check "the report names the phone model" $?
  grep -q 'version: 0.1.0 (code 12)' "$outdir/report.txt" 2>/dev/null; check "the report names the app version" $?
  grep -Eq 'started: [0-9]{4}-[0-9]{2}-[0-9]{2}T' "$outdir/report.txt" 2>/dev/null; check "the report holds the start time" $?
  grep -q 'result: PASS' "$outdir/report.txt" 2>/dev/null; check "the report ends with the result" $?
  [ "$(find "$outdir" -name 'screen-*.png' 2>/dev/null | wc -l)" -eq 2 ]; check "the screenshots of the start and the end are saved" $?
  grep -q 'h\. the screenshots of the run: PASS (2 files: screen-' "$outdir/report.txt" 2>/dev/null; check "the report lists the screenshot files" $?

  outdir="$dir/home-fail"
  out="$(ADB="$fake" FAKE_STATE="$dir/state-fail" FAKE_FAIL_STEP=d SLEEP_CMD=true SOAK_POLL_S=0 OUT_DIR="$outdir" bash "$0" selftest-serial --minutes 1 2>&1)"
  rc=$?
  [ "$rc" -eq 1 ]; check "the run where step d fails exits 1 (rc $rc)" $?
  [ "$(printf '%s\n' "$out" | grep -c ': PASS (')" -eq 7 ]; check "the other seven steps still pass" $?
  printf '%s\n' "$out" | grep -q '^d\. .*: FAIL ('; check "step d reports FAIL" $?
  printf '%s\n' "$out" | grep -q '^d\. .*on-screen only'; check "step d's FAIL names the setting the step needs" $?
  printf '%s\n' "$out" | grep -q '^h\. .*: PASS ('; check "the run goes on after the FAIL of step d" $?
  [ "$(grep -c ': \(PASS\|FAIL\) (' "$outdir/report.txt")" -eq 8 ]; check "the report of the failing run holds eight step lines" $?
  grep -q 'result: FAIL' "$outdir/report.txt" 2>/dev/null; check "the report of the failing run ends with FAIL" $?

  outdir="$dir/not-ready"
  out="$(ADB="$fake" FAKE_STATE="$dir/state-bad" FAKE_ADB_STATE=offline SLEEP_CMD=true SOAK_POLL_S=0 OUT_DIR="$outdir" bash "$0" selftest-serial --minutes 1 2>&1)"
  rc=$?
  [ "$rc" -eq 1 ]; check "the run on a phone that is not ready exits 1 (rc $rc)" $?
  printf '%s\n' "$out" | grep -q 'is not ready'; check "the run says the phone is not ready" $?
  [ ! -e "$outdir/report.txt" ]; check "no report is written for a phone that is not ready" $?

  log "self-test: $pass of $total checks passed"
  [ "$pass" -eq "$total" ]
}

main() {
  if [ "${1:-}" = "--self-test" ]; then
    self_test
    exit $?
  fi
  [ $# -ge 1 ] || usage
  SERIAL="$1"
  shift
  local flag
  while [ $# -gt 0 ]; do
    flag="$1"
    case "$flag" in --minutes | --out) ;; *) usage ;; esac
    [ $# -ge 2 ] || usage
    case "$flag" in
      --minutes) MINUTES="$2" ;;
      --out) OUT_DIR="$2" ;;
    esac
    shift 2
  done
  case "$MINUTES" in '' | *[!0-9]*) log "--minutes needs a number"; exit 2 ;; esac
  [ "$MINUTES" -gt 0 ] || { log "--minutes needs a number above zero"; exit 2; }
  # The phone must answer before the run: a wrong or disconnected serial would otherwise burn the whole --minutes loop first.
  if ! state="$(adb_s get-state 2>/dev/null)" || [ "$(printf '%s' "$state" | tr -d '\r')" != "device" ]; then
    log "the phone '$SERIAL' is not ready (adb get-state: ${state:-no answer})"
    exit 1
  fi
  OUT_DIR="${OUT_DIR:-$DEFAULT_OUT_DIR}"
  mkdir -p "$OUT_DIR" || { log "cannot create $OUT_DIR"; exit 1; }
  REPORT_FILE="$OUT_DIR/report.txt"
  : >"$REPORT_FILE"

  report_lines "u-tubot phone stand soak" \
    "serial: $SERIAL" \
    "model: $(phone_model)" \
    "version: $(app_version)" \
    "started: $(date -Is)" \
    "minutes: $MINUTES" \
    "out: $OUT_DIR"

  battery_start
  run_step "a. the app starts in the stand" step_stand_on
  screencap start
  run_step "c. one live capture and the self-check" step_one_capture
  run_step "b. the screen stays on for the whole run" step_screen_on
  run_step "d. Home stops listening and the stand" step_home
  run_step "e. Wi-Fi off and on, the page comes back" step_wifi
  run_step "f. the renderer crash and the stand" step_crash
  run_step "g. the battery of the run" step_battery
  screencap end
  run_step "h. the screenshots of the run" step_screenshots

  report_lines "ended: $(date -Is)"
  if [ "$FAILED" -eq 0 ]; then
    report_lines "result: PASS"
    exit 0
  fi
  report_lines "result: FAIL"
  exit 1
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
