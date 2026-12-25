#!/usr/bin/env bash
# Phone voice end-to-end test: a debug build of the phone app on a real phone, its microphone replaced by a WAV file.
#
#   phone/scripts/voice-e2e.sh <serial> <wav> <expected-substring>   tap flow with one fixture (PASS/FAIL)
#   phone/scripts/voice-e2e.sh <serial> --all                        every case, with the fixtures in $FIXTURES
#   phone/scripts/voice-e2e.sh --self-test                           no phone: a fake adb proves the restore on every path
#
# The serial is always passed in; the script never touches another device. It needs a debug build (the Injected source, the
# SET_MIC_SOURCE and PLAY_INJECTED receivers exist only there), adb, python3, and the app paired to a server. The token is read
# from the app's own store with run-as and is never printed. The microphone source is restored on every exit (success, failure,
# Ctrl-C). ADB overrides the adb binary (the self-test uses a fake one).
#
# A `--all` run where every case passed and none was skipped writes the pass file $PASS_DIR/e2e-pass-<versionCode>.txt (three lines:
# date, serial, cases), the file the phone installer checks before it installs that build. A failed `--all` run removes the pass file
# of the build on the phone, so a regression on the same version code is visible. PASS_DIR overrides the directory and defaults to
# $HOME/.cache/utubot-phone-e2e.
set -u

ADB="${ADB:-adb}"

PKG="dev.utubot.phone"
RECEIVER="$PKG/dev.utubot.phone.debug.SetMicSourceReceiver"
PLAY_RECEIVER="$PKG/dev.utubot.phone.debug.PlayInjectedReceiver"
INJECT_DIR="/sdcard/Android/data/$PKG/files/inject"
INJECT_FILE="$INJECT_DIR/current.wav"
FIXTURES="${FIXTURES:-/var/tmp/utubot-voice-fixtures}"
PASS_DIR="${PASS_DIR:-$HOME/.cache/utubot-phone-e2e}"
WORK="$(mktemp -d)"

SERIAL=""
FAILED=0
SKIPPED=()
PREVIOUS_SOURCE=""
RESTORED=0

log() { printf '%s\n' "$*"; }
fail() { FAILED=1; log "  FAIL: $*"; }
ok() { log "  ok: $*"; }
skip() { SKIPPED+=("$*"); log "  SKIP: $*"; }
adb_s() { "$ADB" -s "$SERIAL" "$@"; }

# Restores the microphone source recorded before Injected was selected, once, and reads it back. Returns 1 (with a loud warning)
# when the phone does not read the previous source. Runs from the EXIT trap, so it covers every path.
# shellcheck disable=SC2317  # called from the trap in finish
restore_source() {
  local now
  [ "$RESTORED" -eq 0 ] || return 0
  [ -n "$PREVIOUS_SOURCE" ] && [ -n "$SERIAL" ] || return 0
  RESTORED=1
  if adb_s shell am broadcast -n "$RECEIVER" -a dev.utubot.phone.debug.SET_MIC_SOURCE --es source "$PREVIOUS_SOURCE" >"$WORK/restore.txt" 2>&1 &&
    grep -q "Broadcast completed" "$WORK/restore.txt"; then
    now="$(stored_voice_setting mic_source 2>/dev/null)"
    if [ "$now" = "$PREVIOUS_SOURCE" ]; then
      log "microphone source restored to $PREVIOUS_SOURCE"
      return 0
    fi
    log "WARNING: the microphone source reads back as '${now:-none}', not '$PREVIOUS_SOURCE'" >&2
  fi
  log "WARNING: THE MICROPHONE IS NOT RESTORED: set the phone's microphone source back to '$PREVIOUS_SOURCE' by hand" >&2
  return 1
}

# The one EXIT path: restores the source, removes the work dir and exits with the status (non-zero when the restore failed).
# shellcheck disable=SC2317  # called from the trap
finish() {
  local rc="$1"
  restore_source || rc=1
  rm -rf "$WORK"
  exit "$rc"
}
trap 'finish $?' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

usage() {
  log "usage: $0 <serial> <wav> <expected-substring>"
  log "       $0 <serial> --all"
  exit 2
}

wav_seconds() {
  python3 -c 'import sys,wave; w=wave.open(sys.argv[1]); print(round(w.getnframes()/w.getframerate(),3))' "$1"
}

# Writes $2 seconds of digital silence (16 kHz mono PCM16) to $1.
make_silence() {
  python3 -c 'import sys,wave; w=wave.open(sys.argv[1],"wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\x00\x00"*int(16000*float(sys.argv[2]))); w.close()' "$1" "$2"
}

# The size in bytes of a file on the phone: "app" is the app-private copy (run-as), anything else a path on the shared storage.
phone_size() {
  if [ "$1" = "app" ]; then
    adb_s shell "run-as $PKG sh -c 'wc -c < files/inject/current.wav' 2>/dev/null" | tr -d ' \r'
  else
    adb_s shell "wc -c < $1 2>/dev/null" | tr -d ' \r'
  fi
}

# Puts the WAV where the debug build reads it: the external files dir (adb-pushable, read first) and the app-private copy.
# Stale copies are removed first, and both copies must have the WAV's size, or the case fails.
push_wav() {
  local wav="$1" want external private
  want="$(wc -c <"$wav" | tr -d ' ')"
  adb_s shell rm -f "$INJECT_FILE" >/dev/null 2>&1
  adb_s shell mkdir -p "$INJECT_DIR" >/dev/null 2>&1
  if ! adb_s push "$wav" "$INJECT_FILE" >"$WORK/push.txt" 2>&1; then fail "could not push the WAV: $(tail -1 "$WORK/push.txt")"; return 1; fi
  if ! adb_s push "$wav" /data/local/tmp/utubot-current.wav >"$WORK/push.txt" 2>&1; then fail "could not stage the WAV: $(tail -1 "$WORK/push.txt")"; return 1; fi
  if ! adb_s shell "run-as $PKG sh -c 'mkdir -p files/inject && cat /data/local/tmp/utubot-current.wav > files/inject/current.wav'" >"$WORK/copy.txt" 2>&1; then
    fail "could not copy the WAV into the app's private files: $(tr -d '\r' <"$WORK/copy.txt" | tail -1)"; return 1
  fi
  external="$(phone_size "$INJECT_FILE")"
  private="$(phone_size app)"
  if [ "$external" != "$want" ] || [ "$private" != "$want" ]; then
    fail "the WAV on the phone is not the one pushed (want $want bytes, external ${external:-none}, private ${private:-none})"; return 1
  fi
  ok "pushed $(basename "$wav") ($want bytes) to $INJECT_FILE and the app's private copy"
}

# Reads one string preference of the voice store with run-as; prints the value or nothing.
stored_voice_setting() {
  adb_s exec-out run-as "$PKG" cat files/datastore/utubot_voice.preferences_pb >"$WORK/voice.pb" 2>/dev/null
  python3 - "$WORK/voice.pb" "$1" <<'PY'
import sys
data = open(sys.argv[1], "rb").read()
def varint(buf, i):
    shift = value = 0
    while True:
        b = buf[i]; i += 1
        value |= (b & 0x7f) << shift; shift += 7
        if not b & 0x80:
            return value, i
def fields(buf):
    i = 0
    while i < len(buf):
        key, i = varint(buf, i)
        num, wire = key >> 3, key & 7
        if wire == 2:
            n, i = varint(buf, i); yield num, buf[i:i + n]; i += n
        elif wire == 0:
            _, i = varint(buf, i)
        elif wire == 5:
            i += 4
        elif wire == 1:
            i += 8
        else:
            return
for num, entry in fields(data):
    if num != 1:
        continue
    key = value = None
    for n, body in fields(entry):
        if n == 1:
            key = body.decode("utf-8", "replace")
        elif n == 2:
            for vn, vb in fields(body):
                if vn == 5:
                    value = vb.decode("utf-8", "replace")
    if key == sys.argv[2] and value:
        print(value)
PY
}

# Stores the Injected source. The source to restore is read once, before the first Injected (VoiceRecognition when none is stored).
select_injected() {
  if [ -z "$PREVIOUS_SOURCE" ]; then
    PREVIOUS_SOURCE="$(stored_voice_setting mic_source 2>/dev/null)"
    [ -n "$PREVIOUS_SOURCE" ] || PREVIOUS_SOURCE="VoiceRecognition"
  fi
  adb_s shell am broadcast -n "$RECEIVER" -a dev.utubot.phone.debug.SET_MIC_SOURCE --es source Injected >"$WORK/bcast.txt" 2>&1
  if grep -q "Broadcast completed" "$WORK/bcast.txt"; then
    ok "microphone source set to Injected (was $PREVIOUS_SOURCE, restored on exit)"
  else
    fail "the debug receiver did not answer ($(tr -d '\r' <"$WORK/bcast.txt" | tail -1))"; return 1
  fi
}

# Starts the injected WAV from its first frame in the running recording (the debug PLAY_INJECTED broadcast).
play_injected() {
  adb_s shell am broadcast -n "$PLAY_RECEIVER" -a dev.utubot.phone.debug.PLAY_INJECTED >"$WORK/play.txt" 2>&1
  if grep -q "Broadcast completed" "$WORK/play.txt"; then
    ok "injected file started"
  else
    fail "the play receiver did not answer ($(tr -d '\r' <"$WORK/play.txt" | tail -1))"; return 1
  fi
}

launch_app() {
  adb_s shell am force-stop "$PKG"
  adb_s shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1
  adb_s shell wm dismiss-keyguard >/dev/null 2>&1
  adb_s shell am start -n "$PKG/.MainActivity" >/dev/null 2>&1 || fail "could not launch the app"
  sleep 4
}

# Writes the current window to $WORK/window.xml (the page's accessibility nodes are in it).
dump_ui() {
  adb_s shell uiautomator dump /sdcard/utubot-e2e-window.xml >/dev/null 2>&1 || return 1
  adb_s exec-out cat /sdcard/utubot-e2e-window.xml >"$WORK/window.xml" 2>/dev/null
  [ -s "$WORK/window.xml" ]
}

# Prints "x y<TAB>text" of the first node whose text or content-description matches the regex; exit 1 when none does.
find_node() {
  python3 - "$WORK/window.xml" "$1" <<'PY'
import re, sys, xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1])
pattern = re.compile(sys.argv[2], re.IGNORECASE)
for node in tree.iter("node"):
    text = node.get("text", "") or ""
    desc = node.get("content-desc", "") or ""
    if pattern.search(text) or pattern.search(desc):
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        print(f"{(x1 + x2) // 2} {(y1 + y2) // 2}\t{text or desc}")
        sys.exit(0)
sys.exit(1)
PY
}

# Waits up to $2 seconds for a node matching $1; leaves the window in $WORK/window.xml. Prints the node like find_node.
wait_node() {
  local end=$(( $(date +%s) + $2 ))
  while [ "$(date +%s)" -lt "$end" ]; do
    if dump_ui && find_node "$1" 2>/dev/null; then return 0; fi
    sleep 0.5
  done
  return 1
}

tap_mic() {
  local node
  node="$(wait_node 'Tap the mic to ask|or tap the mic|Listening\. Tap to send|Tap to send' 20)" || { fail "no mic button on the page"; return 1; }
  local xy="${node%%	*}"
  adb_s shell input tap "${xy%% *}" "${xy##* }" >/dev/null 2>&1
  log "  tapped the mic at ${xy}"
}

# Waits until the page shows the recording state (the mic button reads "Listening. Tap to send."); fails the case otherwise.
wait_recording() {
  wait_node 'Listening\. Tap to send' 15 >/dev/null || { fail "the app did not show the recording state"; return 1; }
  ok "the app is recording"
}

clear_log() {
  adb_s logcat -c >/dev/null 2>&1
}

# Waits up to $1 seconds for a logcat line matching $2 (UtubotVoice tag); prints the matching lines.
wait_log() {
  local end=$(( $(date +%s) + $1 ))
  while [ "$(date +%s)" -lt "$end" ]; do
    adb_s logcat -d -s UtubotVoice:I 2>/dev/null >"$WORK/logcat.txt"
    if grep -Eq "$2" "$WORK/logcat.txt"; then grep -E "$2" "$WORK/logcat.txt"; return 0; fi
    sleep 1
  done
  return 1
}

# The paired server and the app's token, read from the app's own preferences with run-as; prints "server<TAB>token" or nothing.
pairing() {
  adb_s exec-out run-as "$PKG" cat files/datastore/utubot_phone.preferences_pb >"$WORK/prefs.pb" 2>/dev/null
  python3 - "$WORK/prefs.pb" <<'PY'
import sys
data = open(sys.argv[1], "rb").read()
def varint(buf, i):
    shift = value = 0
    while True:
        b = buf[i]; i += 1
        value |= (b & 0x7f) << shift; shift += 7
        if not b & 0x80:
            return value, i
def fields(buf):
    i = 0
    while i < len(buf):
        key, i = varint(buf, i)
        num, wire = key >> 3, key & 7
        if wire == 2:
            n, i = varint(buf, i); yield num, buf[i:i + n]; i += n
        elif wire == 0:
            _, i = varint(buf, i)
        elif wire == 5:
            i += 4
        elif wire == 1:
            i += 8
        else:
            return
found = {}
for num, entry in fields(data):
    if num != 1:
        continue
    key = value = None
    for n, body in fields(entry):
        if n == 1:
            key = body.decode("utf-8", "replace")
        elif n == 2:
            for vn, vb in fields(body):
                if vn == 5:
                    value = vb.decode("utf-8", "replace")
    if key in ("server", "token") and value:
        found[key] = value
if "server" in found and "token" in found:
    print(found["server"] + "\t" + found["token"])
PY
}

# Prints "id<TAB>question" lines of the newest research tasks (up to 20). Fails with the reason on stderr.
research_items() {
  local pair server token
  pair="$(pairing)"
  if [ -z "$pair" ]; then log "no pairing in the app's preferences (is the app paired on a debug build?)" >&2; return 1; fi
  server="${pair%%	*}"
  token="${pair#*	}"
  python3 - "$server" "$token" <<'PY'
import json, sys, urllib.request
server, token = sys.argv[1].rstrip("/"), sys.argv[2]
req = urllib.request.Request(server + "/v1/me/research?limit=20", headers={"Authorization": "Bearer " + token})
try:
    with urllib.request.urlopen(req, timeout=15) as resp:
        items = json.load(resp).get("items", [])
except Exception as err:
    print(f"GET /v1/me/research failed: {err}", file=sys.stderr)
    sys.exit(1)
for item in items:
    print(f"{item.get('id')}\t{item.get('question', '')}")
PY
}

# Reads the research tasks into $1 (tab-separated id and question); a failed read fails the case with the reason.
read_research() {
  if ! research_items >"$1" 2>"$WORK/research-err.txt"; then
    fail "could not read the research tasks: $(tail -1 "$WORK/research-err.txt")"; return 1
  fi
}

# Writes the sorted ids of the research tasks now to $1.
snapshot_research() {
  read_research "$WORK/snapshot.txt" || return 1
  cut -f1 "$WORK/snapshot.txt" | sort >"$1"
}

# Writes the tasks not in $1 (a file of ids) to $2 ("id<TAB>question"); a failed read fails the case.
new_tasks() {
  local id question
  read_research "$WORK/now.txt" || return 1
  : >"$2"
  while IFS=$'\t' read -r id question; do
    [ -n "$id" ] || continue
    if ! grep -qx "$id" "$1"; then printf '%s\t%s\n' "$id" "$question" >>"$2"; fi
  done <"$WORK/now.txt"
}

# Waits up to $3 seconds for a new research task whose question matches $2: the question waits its "Send after"
# (3 s by default) before the task is created, so the read is polled, as wait_node polls nodes. Prints nothing and
# sets NEW_TASK to the found "id<TAB>question" line; returns 1 when none shows in time, 2 when a read failed
# (read_research failed the case with the reason already, so the run never reads a failure as "no new task").
wait_new_task() {
  local before="$1" expected="$2" seconds="${3:-10}" end item
  end=$(( $(date +%s) + seconds ))
  while :; do
    new_tasks "$before" "$WORK/new.txt" || return 2
    if item="$(grep -i -- "$expected" "$WORK/new.txt" | head -1)" && [ -n "$item" ]; then
      NEW_TASK="$item"
      return 0
    fi
    [ "$(date +%s)" -lt "$end" ] || return 1
    sleep 1
  done
}

# Opens the app on a fresh state: debug source, the WAV in place, launched, the page up.
prepare() {
  local wav="$1"
  push_wav "$wav" || return 1
  select_injected || return 1
  launch_app
  wait_node 'Tap the mic to ask|or tap the mic' 30 >/dev/null || { fail "the page did not show the mic button"; return 1; }
}

# The tap flow with a fixture: tap start, the app records, the file starts, tap stop, then check the log, the page and the task.
case_tap_speech() {
  local wav="$1" expected="$2" length before heard ended speech
  log "case tap-speech: $(basename "$wav") expects \"$expected\""
  length="$(wav_seconds "$wav")" || { fail "could not read the WAV length"; return 1; }
  prepare "$wav" || return 1
  before="$WORK/before.txt"
  snapshot_research "$before" || return 1
  clear_log
  tap_mic || return 1
  wait_recording || return 1
  play_injected || return 1
  sleep "$(python3 -c "print($length + 0.5)")"
  tap_mic || return 1

  # "Heard:" shows only in the grace bar, for the "Send after" time (3 s by default): the page is polled from the
  # moment the recording ends, before the log checks (the log buffer only grows), so a dump lands inside the hold
  # instead of after it — the bar is gone for good once the hold ends.
  if heard="$(wait_node "Heard: .*$(python3 -c 'import re,sys; print(re.escape(sys.argv[1]))' "$expected")" 40)"; then
    ok "page: ${heard#*	}"
  else
    fail "the page never showed 'Heard:' with \"$expected\""
  fi

  if ended="$(wait_log 30 'recording end .* -> sending')"; then ok "log: ${ended##*recording end }"; else fail "log has no 'recording end ... -> sending'"; fi
  if speech="$(wait_log 30 'speech: [0-9]+ chars')"; then ok "log: $speech"; else fail "log has no 'speech: <n> chars'"; fi

  # the question waits its "Send after" before the task exists: poll for it instead of one read
  wait_new_task "$before" "$expected" 10
  case $? in
    0) ok "research task: ${NEW_TASK#*	}" ;;
    2) ;; # the read failed and already failed the case with the reason
    *) fail "no new research task with \"$expected\"" ;;
  esac
}

# Room noise: the file never starts, the recording is dropped with the visible message and makes no research task.
case_room_noise() {
  local wav="$1" length before end
  log "case room-noise: $(basename "$wav") expects dropped and no research task"
  length="$(wav_seconds "$wav")" || { fail "could not read the WAV length"; return 1; }
  prepare "$wav" || return 1
  before="$WORK/before.txt"
  snapshot_research "$before" || return 1
  clear_log
  tap_mic || return 1
  wait_recording || return 1
  play_injected || return 1
  sleep "$(python3 -c "print($length + 0.5)")"
  tap_mic || return 1

  if end="$(wait_log 30 'recording end .* -> dropped')"; then ok "log: ${end##*recording end }"; else fail "log has no 'dropped' recording end"; fi
  if wait_node "I didn't hear words" 20 >/dev/null; then ok "page: I didn't hear words"; else fail "the page never showed \"I didn't hear words\""; fi
  sleep 5
  if adb_s logcat -d -s UtubotVoice:I 2>/dev/null | grep -Eq 'recording end .* -> sending'; then fail "room noise was sent to speech"; fi
  new_tasks "$before" "$WORK/new.txt" || return 1
  if [ -s "$WORK/new.txt" ]; then fail "room noise made a research task"; else ok "no new research task"; fi
}

# Twelve seconds of silence inside a tap capture: the capture stays open (there is no silence endpoint) and ends only on the tap.
case_silence_in_tap() {
  local silence="$WORK/silence-12s.wav"
  log "case silence-in-tap: 12 s of silence inside a tap: the capture stays open"
  make_silence "$silence" 12 || { fail "could not write the silence fixture"; return 1; }
  prepare "$silence" || return 1
  clear_log
  tap_mic || return 1
  wait_recording || return 1
  play_injected || return 1
  sleep 12
  if wait_node 'Listening\. Tap to send' 3 >/dev/null; then ok "still recording after 12 s of silence"; else fail "the capture ended during 12 s of silence"; fi
  if adb_s logcat -d -s UtubotVoice:I 2>/dev/null | grep -q 'recording end'; then fail "the log has a recording end before the tap"; else ok "no recording end before the tap"; fi
  tap_mic || return 1
  if wait_log 30 'recording end reason=user .* -> dropped' >/dev/null; then ok "ended by the tap, dropped as no voice"; else fail "the tap did not end the capture"; fi
}

# A wake-started recording: the wake phrase opens it and only the user's tap ends it. Skipped while no synthetic wake audio exists.
# The file is started right before the wake phrase, so the recording hears it from its first frame.
case_wake_phrase() {
  local wav="$1" expected="$2" length heard
  if [ ! -f "$wav" ]; then
    skip "wake-phrase: no synthetic wake audio at $wav (the XCover7 wake frames are levels only); not run"
    return 0
  fi
  log "case wake-phrase: $(basename "$wav") expects \"$expected\""
  length="$(wav_seconds "$wav")" || { fail "could not read the WAV length"; return 1; }
  prepare "$wav" || return 1
  if wait_log 40 'capture#[0-9]+ start' >/dev/null; then ok "wake listening started"; else fail "the wake word did not listen"; return 1; fi
  clear_log
  play_injected || return 1
  sleep "$(python3 -c "print($length + 0.5)")"
  if wait_node 'Listening\. Tap to send' 10 >/dev/null; then ok "the wake phrase started a recording"; else fail "the wake phrase did not start a recording"; fi
  tap_mic || return 1
  # "Heard:" shows only in the grace bar, for the "Send after" time: the page is polled from the moment the recording
  # ends, before the log check (the log buffer only grows), so a dump lands inside the hold instead of after it.
  if heard="$(wait_node "Heard: .*$(python3 -c 'import re,sys; print(re.escape(sys.argv[1]))' "$expected")" 40)"; then ok "page: ${heard#*	}"; else fail "the page never showed Heard: $expected"; fi
  if wait_log 30 'recording end reason=user .* -> sending' >/dev/null; then ok "the tap ended it and it was sent"; else fail "no sent recording after the tap"; fi
}

# The versionCode of the build on the phone (the same read phone-install does); empty when the phone does not answer.
app_version_code() {
  adb_s shell dumpsys package "$PKG" 2>/dev/null | sed -n 's/.*versionCode=\([0-9]*\).*/\1/p' | head -1
}

# Writes the pass file $PASS_DIR/e2e-pass-<versionCode>.txt (date, serial, cases): the installer installs a build only when this
# file exists for its version code. Fails when the version code cannot be read or the file cannot be written.
write_pass_file() {
  local code path
  code="$(app_version_code)"
  if [ -z "$code" ]; then log "no versionCode on the phone: cannot write the pass file"; return 1; fi
  mkdir -p "$PASS_DIR" || { log "cannot create $PASS_DIR"; return 1; }
  path="$PASS_DIR/e2e-pass-$code.txt"
  if ! printf 'date=%s\nserial=%s\ncases=%s\n' "$(date -Is)" "$SERIAL" "$CASE_COUNT" >"$path"; then
    log "cannot write the pass file $path"; return 1
  fi
  log "pass file: $path"
}

# Removes the pass file of the build on the phone, so a failed run leaves no pass behind for that version code.
remove_pass_file() {
  local code path
  code="$(app_version_code)"
  if [ -z "$code" ]; then log "no versionCode on the phone: no pass file removed"; return 0; fi
  path="$PASS_DIR/e2e-pass-$code.txt"
  rm -f "$path"
  log "pass file removed: $path"
}

# The number of cases run_all runs; the pass file records it.
CASE_COUNT=4

run_all() {
  local rc=0 wake="$FIXTURES/wake-capital.wav"
  case_tap_speech "$FIXTURES/speech-capital-quiet.wav" "capital of France" || rc=1
  case_wake_phrase "$wake" "capital of France" || rc=1
  case_room_noise "$FIXTURES/room-noise.wav" || rc=1
  case_silence_in_tap || rc=1
  return $rc
}

# Proves the restore on every path with a fake adb (ADB): a fake phone whose microphone source lives in a file. Checks: --all with
# failing cases exits non-zero, runs the later cases and restores the source once (to the one read before the first Injected);
# a success restores it; a restore the phone does not confirm warns loudly and exits non-zero; write_pass_file writes the pass file
# of the version code the fake adb reports; a failing --all leaves no pass file and removes an older one. No device is touched.
self_test() {
  local dir fixtures fake state rc out pass_dir pass=0 total=0
  dir="$WORK/selftest"
  fixtures="$dir/fixtures"
  mkdir -p "$fixtures" || return 1
  make_silence "$fixtures/speech-capital-quiet.wav" 1 || return 1
  make_silence "$fixtures/room-noise.wav" 1 || return 1
  fake="$dir/fake-adb.sh"
  cat >"$fake" <<'FAKE'
#!/usr/bin/env bash
# Fake adb for the self-test. Phone paths (/sdcard, /data/local/tmp) live under $FAKE_STATE/fs, the app's files under $FAKE_STATE/app.
# The microphone source is kept in $FAKE_STATE/mic and the broadcasts are logged to $FAKE_STATE/calls.
state="$FAKE_STATE"
mkdir -p "$state/fs/sdcard" "$state/fs/data/local/tmp" "$state/app"
[ "$1" = "-s" ] && shift 2
cmd="$1"
shift
rebase() {
  local p="$1"
  p="${p//\/sdcard\//$state/fs/sdcard/}"
  p="${p//\/data\/local\/tmp\//$state/fs/data/local/tmp/}"
  printf '%s' "$p"
}
case "$cmd" in
  push)
    mkdir -p "$(dirname "$(rebase "$2")")"
    cp "$1" "$(rebase "$2")"
    ;;
  exec-out)
    case "$*" in
      *utubot_voice*)
        python3 -c '
import sys
def varint(n):
    out = b""
    while True:
        b = n & 0x7f
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            return out + bytes([b])
def ld(num, b):
    return varint((num << 3) | 2) + varint(len(b)) + b
entry = ld(1, b"mic_source") + ld(2, ld(5, sys.argv[1].encode()))
sys.stdout.buffer.write(ld(1, entry))
' "$(cat "$state/mic")"
        ;;
      *utubot_phone*) ;;
      *) cat "$(rebase "$(printf '%s' "$*" | sed 's/.*\(\/sdcard\/[^ ]*\).*/\1/')")" 2>/dev/null ;;
    esac
    ;;
  shell)
    line="$*"
    case "$line" in
      *"am broadcast"*SET_MIC_SOURCE*)
        src="${line##*--es source }"
        src="${src%% *}"
        echo "SET $src" >>"$state/calls"
        if [ "${FAKE_STUCK:-0}" != 1 ] || [ "$src" = Injected ]; then printf '%s' "$src" >"$state/mic"; fi
        echo "Broadcast completed"
        ;;
      "am broadcast"*) echo "Broadcast completed" ;;
      "run-as "*)
        rest="${line#run-as * }"
        (cd "$state/app" && eval "$(rebase "$rest")") 2>/dev/null
        ;;
      dumpsys\ package*) echo "    versionCode=12 minSdk=26" ;;
      rm\ *|mkdir\ *|wc\ *) eval "$(rebase "$line")" 2>/dev/null ;;
      *) ;;
    esac
    ;;
esac
exit 0
FAKE
  chmod +x "$fake"

  check() {
    total=$((total + 1))
    if [ "$2" -eq 0 ]; then pass=$((pass + 1)); ok "$1"; else fail "$1"; fi
  }

  state="$dir/all"
  mkdir -p "$state" && printf 'Camcorder' >"$state/mic"
  pass_dir="$dir/pass-dir"
  mkdir -p "$pass_dir" && printf 'date=2026-12-01T00:00:00+00:00\nserial=selftest-serial\ncases=4\n' >"$pass_dir/e2e-pass-12.txt"
  out="$(ADB="$fake" FAKE_STATE="$state" FIXTURES="$fixtures" PASS_DIR="$pass_dir" bash "$0" selftest-serial --all 2>&1)"
  rc=$?
  [ "$rc" -ne 0 ]; check "--all with failing cases exits non-zero (rc $rc)" $?
  printf '%s' "$out" | grep -q "case room-noise"; check "--all still ran the cases after the first failed" $?
  [ "$(grep -c "^SET Camcorder$" "$state/calls")" -eq 1 ]; check "the source was restored once, to the one read before Injected" $?
  [ "$(tail -1 "$state/calls")" = "SET Camcorder" ]; check "the restore is the last change of the source" $?
  [ "$(cat "$state/mic")" = Camcorder ]; check "the phone reads the previous source after --all" $?
  [ ! -e "$pass_dir/e2e-pass-12.txt" ]; check "a failing --all removed the pass file left for version 12" $?
  [ -z "$(ls -A "$pass_dir")" ]; check "a failing --all leaves the pass directory empty" $?

  state="$dir/pass"
  mkdir -p "$state" && printf 'Camcorder' >"$state/mic"
  pass_dir="$dir/pass-file"
  rm -rf "$pass_dir"
  out="$(ADB="$fake" FAKE_STATE="$state" PASS_DIR="$pass_dir" bash -c 'source "$1"; SERIAL=selftest-serial; write_pass_file' _ "$0" 2>&1)"
  rc=$?
  [ "$rc" -eq 0 ]; check "write_pass_file exits zero (rc $rc)" $?
  [ -f "$pass_dir/e2e-pass-12.txt" ]; check "write_pass_file wrote the pass file of version 12 ($pass_dir)" $?
  grep -Eq '^date=[0-9]{4}-[0-9]{2}-[0-9]{2}T' "$pass_dir/e2e-pass-12.txt" 2>/dev/null; check "the pass file holds an ISO date line" $?
  grep -qx 'serial=selftest-serial' "$pass_dir/e2e-pass-12.txt" 2>/dev/null; check "the pass file holds the serial line" $?
  grep -qx 'cases=4' "$pass_dir/e2e-pass-12.txt" 2>/dev/null; check "the pass file holds cases=4" $?
  [ -f "$pass_dir/e2e-pass-12.txt" ] && [ "$(wc -l <"$pass_dir/e2e-pass-12.txt")" -eq 3 ]; check "the pass file holds three lines" $?
  printf '%s' "$out" | grep -q "pass file: $pass_dir/e2e-pass-12.txt"; check "write_pass_file logged the pass file" $?

  state="$dir/success"
  mkdir -p "$state" && printf 'Camcorder' >"$state/mic"
  ADB="$fake" FAKE_STATE="$state" bash -c 'source "$1"; SERIAL=selftest-serial; select_injected && finish 0' _ "$0" >/dev/null 2>&1
  rc=$?
  [ "$rc" -eq 0 ]; check "a success exits zero (rc $rc)" $?
  [ "$(cat "$state/mic")" = Camcorder ] && [ "$(grep -c "^SET Camcorder$" "$state/calls")" -eq 1 ]; check "a success restores the previous source" $?

  state="$dir/stuck"
  mkdir -p "$state" && printf 'Camcorder' >"$state/mic"
  out="$(FAKE_STUCK=1 ADB="$fake" FAKE_STATE="$state" bash -c 'source "$1"; SERIAL=selftest-serial; select_injected && finish 0' _ "$0" 2>&1)"
  rc=$?
  [ "$rc" -ne 0 ]; check "an unconfirmed restore exits non-zero (rc $rc)" $?
  printf '%s' "$out" | grep -q "THE MICROPHONE IS NOT RESTORED"; check "an unconfirmed restore prints the loud warning" $?

  out="$(bash -c '
source "$1"
new_tasks() {
  n="${FAKE_CALLS:-0}"; n=$((n + 1)); FAKE_CALLS=$n
  if [ "$n" -ge 3 ]; then printf "42\tthe capital of France\n" >"$2"; else printf "41\tsomething else\n" >"$2"; fi
}
wait_new_task before "capital of France" 10
printf "rc=%s item=%s calls=%s\n" "$?" "$NEW_TASK" "$FAKE_CALLS"
' _ "$0" 2>&1)"
  printf '%s' "$out" | grep -q "rc=0 item=42"; check "wait_new_task waits for the task the hold creates" $?
  out="$(bash -c '
source "$1"
new_tasks() { printf "41\tsomething else\n" >"$2"; }
wait_new_task before "capital of France" 1
printf "rc=%s\n" "$?"
' _ "$0" 2>&1)"
  printf '%s' "$out" | grep -q "rc=1"; check "wait_new_task gives up when no task shows in time" $?
  out="$(bash -c '
source "$1"
new_tasks() { return 1; }
wait_new_task before "capital of France" 10
printf "rc=%s\n" "$?"
' _ "$0" 2>&1)"
  printf '%s' "$out" | grep -q "rc=2"; check "wait_new_task reports a failed read apart from no task" $?

  # The "Heard:" page capture runs before the log checks in both voice cases: the bar shows only during the hold,
  # so the page is polled from the moment the recording ends, not after the log polls. The stubs append their call
  # to a file (the asks run in command substitutions, whose variable would not survive); the check passes only when
  # the page capture precedes the first log check.
  seqfile="$(mktemp)"
  bash -c '
SEQF="$2"
source "$1"
: >"$SEQF"
record() { printf "%s\n" "$1" >>"$SEQF"; }
sleep() { :; }
prepare() { record prepare; }
snapshot_research() { record snapshot; }
clear_log() { record clear; }
tap_mic() { record tap; }
wait_recording() { record rec; }
play_injected() { record play; }
wav_seconds() { echo 1; }
wait_node() { case "$1" in *Heard*) record heard-page;; *) record node;; esac; return 0; }
wait_log() { case "$2" in *"recording end"*) record log-end;; *speech*) record log-speech;; *) record log;; esac; return 0; }
wait_new_task() { record task; NEW_TASK="42"; return 0; }
case_tap_speech fixture.wav "capital of France" >/dev/null 2>&1
' _ "$0" "$seqfile" >/dev/null 2>&1
  awk '/heard-page/{h=NR} /log-end/{l=NR} END{exit !(h && l && h < l)}' "$seqfile"; check "tap-speech captures the page during the hold, before the log checks" $?
  bash -c '
SEQF="$2"
source "$1"
: >"$SEQF"
record() { printf "%s\n" "$1" >>"$SEQF"; }
sleep() { :; }
prepare() { record prepare; }
clear_log() { record clear; }
wav_seconds() { echo 1; }
wait_log() { case "$2" in *"recording end"*) record log-end;; *capture*) record wake-start;; *) record log;; esac; return 0; }
wait_node() { case "$1" in *Heard*) record heard-page;; *Listening*) record listening;; *) record node;; esac; return 0; }
tap_mic() { record tap; }
play_injected() { record play; }
case_wake_phrase "$1" "capital of France" >/dev/null 2>&1
' _ "$0" "$seqfile" >/dev/null 2>&1
  awk '/heard-page/{h=NR} /log-end/{l=NR} END{exit !(h && l && h < l)}' "$seqfile"; check "wake-phrase captures the page during the hold, before the log check" $?
  rm -f "$seqfile"

  log "self-test: $pass of $total checks passed"
  [ "$pass" -eq "$total" ]
}

main() {
  if [ "${1:-}" = "--self-test" ]; then
    self_test
    exit $?
  fi
  [ $# -ge 2 ] || usage
  SERIAL="$1"
  local all=0 item
  if [ "$2" = "--all" ]; then
    all=1
    run_all || FAILED=1
    [ "$FAILED" -eq 0 ] || remove_pass_file
  else
    [ $# -eq 3 ] || usage
    [ -f "$2" ] || { log "no such WAV: $2"; exit 2; }
    case_tap_speech "$2" "$3" || FAILED=1
  fi
  for item in "${SKIPPED[@]+"${SKIPPED[@]}"}"; do log "SKIPPED: $item"; done
  if [ "$FAILED" -eq 0 ] && [ "$all" -eq 1 ] && [ "${#SKIPPED[@]}" -eq 0 ] && ! write_pass_file; then FAILED=1; fi
  if [ "$FAILED" -eq 0 ]; then log "PASS"; exit 0; fi
  log "FAIL"
  exit 1
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
