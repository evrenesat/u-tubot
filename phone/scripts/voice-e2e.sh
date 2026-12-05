#!/usr/bin/env bash
# Phone voice end-to-end test: a debug build of the phone app on a real phone, its microphone replaced by a WAV file.
#
#   phone/scripts/voice-e2e.sh <serial> <wav> <expected-substring>   tap flow with one fixture (PASS/FAIL)
#   phone/scripts/voice-e2e.sh <serial> --all                        every case, with the fixtures in $FIXTURES
#
# The serial is always passed in; the script never touches another device. It needs a debug build (the Injected source, the
# SET_MIC_SOURCE and PLAY_INJECTED receivers exist only there), adb, python3, and the app paired to a server. The token is read
# from the app's own store with run-as and is never printed. The microphone source is restored on exit.
set -u

PKG="dev.utubot.phone"
RECEIVER="$PKG/dev.utubot.phone.debug.SetMicSourceReceiver"
PLAY_RECEIVER="$PKG/dev.utubot.phone.debug.PlayInjectedReceiver"
INJECT_DIR="/sdcard/Android/data/$PKG/files/inject"
INJECT_FILE="$INJECT_DIR/current.wav"
FIXTURES="${FIXTURES:-/var/tmp/utubot-voice-fixtures}"
WORK="$(mktemp -d)"

SERIAL=""
FAILED=0
SKIPPED=()
PREVIOUS_SOURCE=""

log() { printf '%s\n' "$*"; }
fail() { FAILED=1; log "  FAIL: $*"; }
ok() { log "  ok: $*"; }
skip() { SKIPPED+=("$*"); log "  SKIP: $*"; }
adb_s() { adb -s "$SERIAL" "$@"; }

# shellcheck disable=SC2317  # the EXIT trap calls cleanup
cleanup() {
  local restore_failed=0
  if [ -n "$PREVIOUS_SOURCE" ] && [ -n "$SERIAL" ]; then
    if adb_s shell am broadcast -n "$RECEIVER" -a dev.utubot.phone.debug.SET_MIC_SOURCE --es source "$PREVIOUS_SOURCE" >"$WORK/restore.txt" 2>&1 &&
      grep -q "Broadcast completed" "$WORK/restore.txt"; then
      log "microphone source restored to $PREVIOUS_SOURCE"
    else
      restore_failed=1
      log "  FAIL: could not restore the microphone source to $PREVIOUS_SOURCE"
    fi
  fi
  rm -rf "$WORK"
  [ "$restore_failed" -eq 0 ] || exit 1
}
trap cleanup EXIT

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

# Stores the Injected source and remembers the one to restore on exit (VoiceRecognition when none is stored).
select_injected() {
  PREVIOUS_SOURCE="$(stored_voice_setting mic_source 2>/dev/null)"
  [ -n "$PREVIOUS_SOURCE" ] || PREVIOUS_SOURCE="VoiceRecognition"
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
  node="$(wait_node 'Tap the mic to ask|or tap the mic|Listening\. Tap to send|hit its limit|Tap to send' 20)" || { fail "no mic button on the page"; return 1; }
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
  local wav="$1" expected="$2" length before item heard ended speech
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

  if ended="$(wait_log 30 'recording end .* -> sending')"; then ok "log: ${ended##*recording end }"; else fail "log has no 'recording end ... -> sending'"; fi
  if speech="$(wait_log 30 'speech: [0-9]+ chars')"; then ok "log: $speech"; else fail "log has no 'speech: <n> chars'"; fi

  if heard="$(wait_node "Heard: .*$(python3 -c 'import re,sys; print(re.escape(sys.argv[1]))' "$expected")" 40)"; then
    ok "page: ${heard#*	}"
  else
    fail "the page never showed 'Heard:' with \"$expected\""
  fi

  new_tasks "$before" "$WORK/new.txt" || return 1
  if item="$(grep -i -- "$expected" "$WORK/new.txt" | head -1)" && [ -n "$item" ]; then
    ok "research task: ${item#*	}"
  else
    fail "no new research task with \"$expected\""
  fi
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
  if wait_log 30 'recording end reason=user .* -> sending' >/dev/null; then ok "the tap ended it and it was sent"; else fail "no sent recording after the tap"; fi
  if heard="$(wait_node "Heard: .*$(python3 -c 'import re,sys; print(re.escape(sys.argv[1]))' "$expected")" 40)"; then ok "page: ${heard#*	}"; else fail "the page never showed Heard: $expected"; fi
}

run_all() {
  local rc=0 wake="$FIXTURES/wake-capital.wav"
  case_tap_speech "$FIXTURES/speech-capital-quiet.wav" "capital of France" || rc=1
  case_wake_phrase "$wake" "capital of France" || rc=1
  case_room_noise "$FIXTURES/room-noise.wav" || rc=1
  case_silence_in_tap || rc=1
  return $rc
}

main() {
  [ $# -ge 2 ] || usage
  SERIAL="$1"
  if [ "$2" = "--all" ]; then
    run_all || FAILED=1
  else
    [ $# -eq 3 ] || usage
    [ -f "$2" ] || { log "no such WAV: $2"; exit 2; }
    case_tap_speech "$2" "$3" || FAILED=1
  fi
  local item
  for item in "${SKIPPED[@]+"${SKIPPED[@]}"}"; do log "SKIPPED: $item"; done
  if [ "$FAILED" -eq 0 ]; then log "PASS"; exit 0; fi
  log "FAIL"
  exit 1
}

main "$@"
