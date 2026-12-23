#!/usr/bin/env bash
# Block until the watchdog escalates (a new line in escalations.jsonl), print the new lines, exit 0.
# The Utubot chat starts this as a background command; its exit wakes the chat.
set -uo pipefail
DIR=${WATCHDOG_STATE_DIR:-/root/code/temp/utubot-watchdog}
F=$DIR/escalations.jsonl
OFF=$DIR/wait.offset
POLL_S=20
mkdir -p "$DIR"; touch "$F"
seen=$(cat "$OFF" 2>/dev/null || wc -l < "$F")
while true; do
  n=$(wc -l < "$F")
  if [ "$n" -gt "$seen" ]; then tail -n +"$((seen + 1))" "$F"; echo "$n" > "$OFF"; exit 0; fi
  echo "$seen" > "$OFF"
  sleep "$POLL_S"
done
