#!/usr/bin/env bash
# Install or update the u-tubot release train on p100 from this checkout. Run as root.
# The code goes to /usr/local/lib/utubot-train (world readable: Conduktor's install step runs `utubot-train await` as an unprivileged
# user), the state to /var/lib/utubot-train. tv-install and phone-install (with the per-device install lock) go to /root/.local/bin. The timer is installed and enabled only with --enable, so the old watchdog keeps its
# gate and install duties until the train has done one full release.
set -euo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
DEST=/usr/local/lib/utubot-train
install -d -m 0755 "$DEST" /var/lib/utubot-train
install -m 0644 "$SRC/train.py" "$SRC/driver.py" "$SRC/deploy_check.py" "$SRC/self_update.py" "$SRC/../utubot_ci_changes.py" "$DEST/"
for tool in tv-install phone-install; do
  target=/root/.local/bin/$tool
  if [ -e "$target" ] && ! cmp -s "$SRC/device-tools/$tool" "$target" && [ ! -e "$target.before-sync" ]; then cp -p "$target" "$target.before-sync"; fi
  install -m 0755 "$SRC/device-tools/$tool" "$target"
done
cat > /usr/local/bin/utubot-train <<'WRAP'
#!/bin/sh
exec python3 -I /usr/local/lib/utubot-train/driver.py "$@"
WRAP
chmod 0755 /usr/local/bin/utubot-train
install -m 0644 "$SRC/systemd/utubot-train.service" "$SRC/systemd/utubot-train.timer" /etc/systemd/system/
systemctl daemon-reload
if [ "${1:-}" = "--enable" ]; then
  systemctl enable --now utubot-train.timer
  systemctl list-timers utubot-train.timer --no-pager | head -3
else
  echo "installed; the timer is not enabled (run again with --enable, or: utubot-train tick --dry-run)"
fi
