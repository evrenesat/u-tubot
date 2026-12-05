#!/usr/bin/env bash
# Phone voice end-to-end test: a debug build of the phone app on a real phone, its microphone replaced by a WAV file.
#
#   phone/scripts/voice-e2e.sh <serial> <wav> <expected-substring>   tap flow with one fixture (PASS/FAIL)
#   phone/scripts/voice-e2e.sh <serial> --all                        every case, with the fixtures in $FIXTURES
#
# The serial is always passed in; the script never touches another device. It needs a debug build (the Injected source and
# the SET_MIC_SOURCE receiver exist only there), adb, python3, and the app paired to a server. The token is read from the
# app's own store with run-as and is never printed.
set -u

PKG="dev.utubot.phone"
RECEIVER="$PKG/dev.utubot.phone.debug.SetMicSourceReceiver"
INJECT_DIR="/sdcard/Android/data/$PKG/files/inject"
INJECT_FILE="$INJECT_DIR/current.wav"
FIXTURES="${FIXTURES:-/var/tmp/utubot-voice-fixtures}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

SERIAL=""
FAILED=0
SKIPPED=()

log() { printf '%s\n' "$*"; }
fail() { FAILED=1; log "  FAIL: $*"; }
ok() { log "  ok: $*"; }
skip() { SKIPPED+=("$*"); log "  SKIP: $*"; }
adb_s() { adb -s "$SERIAL" "$@"; }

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

# Puts the WAV where the debug build reads it: the external files dir (adb-pushable), and the app-private copy when run-as works.
push_wav() {
  local wav="$1"
  adb_s shell mkdir -p "$INJECT_DIR" >/dev/null 2>&1
  adb_s push "$wav" "$INJECT_FILE" >/dev/null 2>&1 || log "  note: could not push to $INJECT_FILE"
  adb_s push "$wav" /data/local/tmp/utubot-current.wav >/dev/null 2>&1 &&
    adb_s shell run-as "$PKG" sh -c "mkdir -p files/inject && cat /data/local/tmp/utubot-current.wav > files/inject/current.wav" >/dev/null 2>&1
  adb_s shell ls "$INJECT_FILE" >/dev/null 2>&1 || { fail "the WAV is not on the phone"; return 1; }
  ok "pushed $(basename "$wav") to $INJECT_FILE"
}

select_injected() {
  adb_s shell am broadcast -n "$RECEIVER" -a dev.utubot.phone.debug.SET_MIC_SOURCE --es source Injected >"$WORK/bcast.txt" 2>&1
  if grep -q "Broadcast completed" "$WORK/bcast.txt"; then ok "microphone source set to Injected"; else fail "the debug receiver did not answer ($(tr -d '\r' <"$WORK/bcast.txt" | tail -1))"; fi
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

# Waits until the page shows the recording state (the mic button reads "Listening. Tap to send.").
wait_recording() {
  wait_node 'Listening\. Tap to send' 15 >/dev/null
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

# Prints "id<TAB>question" lines of the newest research tasks (up to 20).
research_items() {
  local pair server token
  pair="$(pairing)"
  [ -n "$pair" ] || return 1
  server="${pair%%	*}"
  token="${pair#*	}"
  python3 - "$server" "$token" <<'PY'
import json, sys, urllib.request
server, token = sys.argv[1].rstrip("/"), sys.argv[2]
req = urllib.request.Request(server + "/v1/me/research?limit=20", headers={"Authorization": "Bearer " + token})
with urllib.request.urlopen(req, timeout=15) as resp:
    items = json.load(resp).get("items", [])
for item in items:
    print(f"{item.get('id')}\t{item.get('question', '')}")
PY
}

research_ids() {
  research_items 2>/dev/null | cut -f1 | sort
}

# The new research tasks since $1 (a file of ids) whose question contains $2 (case-insensitive).
new_question_matches() {
  local before="$1" expected="$2" id question
  while IFS=$'\t' read -r id question; do
    if ! grep -qx "$id" "$before" && printf '%s' "$question" | grep -qi -- "$expected"; then
      printf '%s\t%s\n' "$id" "$question"
      return 0
    fi
  done < <(research_items 2>/dev/null)
  return 1
}

# Opens the app on a fresh state: debug source, the WAV in place, launched, the page up.
prepare() {
  local wav="$1"
  push_wav "$wav" || return 1
  select_injected
  launch_app
  wait_node 'Tap the mic to ask|or tap the mic' 30 >/dev/null || { fail "the page did not show the mic button"; return 1; }
}

# The tap flow with a fixture: tap start, let the fixture play, tap stop, then check the log, the page and the research task.
case_tap_speech() {
  local wav="$1" expected="$2" length before
  log "case tap-speech: $(basename "$wav") expects \"$expected\""
  length="$(wav_seconds "$wav")"
  prepare "$wav" || return 1
  before="$WORK/before.txt"; research_ids >"$before"
  clear_log
  tap_mic || return 1
  wait_recording
  sleep "$(python3 -c "print($length + 0.5)")"
  tap_mic || return 1

  local ended
  if ended="$(wait_log 30 'recording end .* -> sending')"; then ok "log: ${ended##*recording end }"; else fail "log has no 'recording end ... -> sending'"; fi
  local speech
  if speech="$(wait_log 30 'speech: [0-9]+ chars')"; then ok "log: $speech"; else fail "log has no 'speech: <n> chars'"; fi

  local heard
  if heard="$(wait_node "Heard: .*$(python3 -c 'import re,sys; print(re.escape(sys.argv[1]))' "$expected")" 40)"; then
    ok "page: ${heard#*	}"
  else
    fail "the page never showed 'Heard:' with \"$expected\""
  fi

  local item
  if item="$(new_question_matches "$before" "$expected")"; then
    ok "research task: ${item#*	}"
  else
    fail "no new research task with \"$expected\""
  fi
}

# Room noise: the recording is dropped with the visible message and makes no research task.
case_room_noise() {
  local wav="$1" length before
  log "case room-noise: $(basename "$wav") expects dropped and no research task"
  length="$(wav_seconds "$wav")"
  prepare "$wav" || return 1
  before="$WORK/before.txt"; research_ids >"$before"
  clear_log
  tap_mic || return 1
  wait_recording
  sleep "$(python3 -c "print($length + 0.5)")"
  tap_mic || return 1

  local end
  if end="$(wait_log 30 'recording end .* -> dropped')"; then ok "log: ${end##*recording end }"; else fail "log has no 'dropped' recording end"; fi
  if wait_node "I didn't hear words" 20 >/dev/null; then ok "page: I didn't hear words"; else fail "the page never showed \"I didn't hear words\""; fi
  sleep 5
  if adb_s logcat -d -s UtubotVoice:I 2>/dev/null | grep -Eq 'recording end .* -> sending'; then fail "room noise was sent to speech"; fi
  if new_question_matches "$before" "." >/dev/null; then fail "room noise made a research task"; else ok "no new research task"; fi
}

# Twelve seconds of silence inside a tap capture: the capture stays open (there is no silence endpoint) and ends only on the tap.
case_silence_in_tap() {
  local silence="$WORK/silence-12s.wav"
  log "case silence-in-tap: 12 s of silence inside a tap: the capture stays open"
  make_silence "$silence" 12 || { fail "could not write the silence fixture"; return 1; }
  prepare "$silence" || return 1
  clear_log
  tap_mic || return 1
  wait_recording
  sleep 12
  if wait_node 'Listening\. Tap to send' 3 >/dev/null; then ok "still recording after 12 s of silence"; else fail "the capture ended during 12 s of silence"; fi
  if adb_s logcat -d -s UtubotVoice:I 2>/dev/null | grep -q 'recording end'; then fail "the log has a recording end before the tap"; else ok "no recording end before the tap"; fi
  tap_mic || return 1
  if wait_log 30 'recording end reason=user .* -> dropped' >/dev/null; then ok "ended by the tap, dropped as no voice"; else fail "the tap did not end the capture"; fi
}

# A wake-started recording: the wake phrase opens it and only the user's tap ends it. Skipped while no synthetic wake audio exists.
case_wake_phrase() {
  local wav="$1" expected="$2" length
  if [ ! -f "$wav" ]; then
    skip "wake-phrase: no synthetic wake audio at $wav (the XCover7 wake frames are levels only); not run"
    return 0
  fi
  log "case wake-phrase: $(basename "$wav") expects \"$expected\""
  length="$(wav_seconds "$wav")"
  prepare "$wav" || return 1
  if wait_log 40 'capture#[0-9]+ start' >/dev/null; then ok "wake listening started"; else fail "the wake word did not listen"; fi
  clear_log
  sleep "$(python3 -c "print($length + 0.5)")"
  if wait_node 'Listening\. Tap to send' 10 >/dev/null; then ok "the wake phrase started a recording"; else fail "the wake phrase did not start a recording"; fi
  tap_mic || return 1
  if wait_log 30 'recording end reason=user .* -> sending' >/dev/null; then ok "the tap ended it and it was sent"; else fail "no sent recording after the tap"; fi
  if wait_node "Heard: .*$(python3 -c 'import re,sys; print(re.escape(sys.argv[1]))' "$expected")" 40 >/dev/null; then ok "page showed Heard: $expected"; else fail "the page never showed Heard: $expected"; fi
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
    FAILED=0
    run_all || FAILED=1
  else
    [ $# -eq 3 ] || usage
    [ -f "$2" ] || { log "no such WAV: $2"; exit 2; }
    FAILED=0
    case_tap_speech "$2" "$3" || FAILED=1
  fi
  local item
  for item in "${SKIPPED[@]+"${SKIPPED[@]}"}"; do log "SKIPPED: $item"; done
  if [ "$FAILED" -eq 0 ]; then log "PASS"; exit 0; fi
  log "FAIL"
  exit 1
}

main "$@"
