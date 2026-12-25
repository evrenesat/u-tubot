#!/usr/bin/env bash
# Install or update the automatic extension release on p100 from this checkout. Run as root.
# The code goes to /usr/local/lib/utubot-ext-release, the state (signed package, pinned Firefox, logs) to /var/lib/utubot-ext-release (root only).
# The timer is installed and enabled only with --enable; until then run: utubot-ext-release tick --dry-run
set -euo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
DEST=/usr/local/lib/utubot-ext-release
install -d -m 0755 "$DEST"
install -d -m 0700 /var/lib/utubot-ext-release
install -m 0644 "$SRC/plan.py" "$SRC/driver.py" "$SRC/live_check.py" "$DEST/"
install -m 0755 "$SRC/sign.sh" "$DEST/"
cat > /usr/local/bin/utubot-ext-release <<'WRAP'
#!/bin/sh
exec python3 -I /usr/local/lib/utubot-ext-release/driver.py "$@"
WRAP
chmod 0755 /usr/local/bin/utubot-ext-release
install -m 0644 "$SRC/systemd/utubot-ext-release.service" "$SRC/systemd/utubot-ext-release.timer" /etc/systemd/system/
systemctl daemon-reload
if [ "${1:-}" = "--enable" ]; then
  systemctl enable --now utubot-ext-release.timer
  systemctl list-timers utubot-ext-release.timer --no-pager | head -3
else
  echo "installed; the timer is not enabled (run again with --enable, or: vault-run forgejo-conduktor-bot -- utubot-ext-release tick --dry-run)"
fi
