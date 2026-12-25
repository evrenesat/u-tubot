#!/usr/bin/env bash
# Install or update the owner's device installers (tv-install, phone-install) from this checkout into /root/.local/bin.
# tv-install --preview is the only install path of a preview build: the sources live here, not on the server by hand.
# scripts/train/install.sh installs the same two files (scripts/train/device-tools links here) for the release train.
set -euo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
DEST=${DEST:-/root/.local/bin}
mkdir -p "$DEST"
install -m 0755 "$SRC/tv-install" "$SRC/phone-install" "$DEST/"
bash -n "$DEST/tv-install"
bash -n "$DEST/phone-install"
echo "installed $DEST/tv-install $DEST/phone-install"