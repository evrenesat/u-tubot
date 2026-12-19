#!/usr/bin/env bash
# Install or update the u-tubot final reviewer on p100 from this checkout. Needs root: /root/.local is root's.
set -euo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
DEST=/root/.local/lib/utubot-final-review
mkdir -p "$DEST" /root/.local/bin
install -m 0755 "$SRC/utubot-final-review" "$DEST/utubot-final-review"
install -m 0644 "$SRC/README.md" "$DEST/README.md"
ln -sf "$DEST/utubot-final-review" /root/.local/bin/utubot-final-review
"$DEST/utubot-final-review" --help | head -4