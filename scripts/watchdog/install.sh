#!/usr/bin/env bash
# Install or update the u-tubot watchdog on p100 from this checkout.
set -euo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
DEST=/root/.local/lib/utubot-watchdog
mkdir -p "$DEST" /root/.config/utubot-watchdog
install -m 0755 "$SRC/run.sh" "$SRC/wait.sh" "$SRC/watchdog.py" "$SRC/probe.py" "$DEST/"
install -m 0644 "$SRC/prompt.md" "$SRC/README.md" "$DEST/"
ln -sf "$DEST/wait.sh" /root/.local/bin/utubot-watchdog-wait
install -m 0644 "$SRC/systemd/utubot-watchdog.service" "$SRC/systemd/utubot-watchdog.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now utubot-watchdog.timer
systemctl list-timers utubot-watchdog.timer --no-pager | head -3
