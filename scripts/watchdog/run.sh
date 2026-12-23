#!/usr/bin/env bash
# Entry point for utubot-watchdog.service: read the Forgejo read token and the modelgate client token
# from the vault (values never printed), then run one watchdog pass.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CONF=/root/.config/utubot-watchdog/env
[ -f "$CONF" ] && . "$CONF"
: "${MG_ITEM:=modelgate-client-utubot-dev}" "${MG_FIELD:=MG_TOKEN}" "${FORGE_ITEM:=forgejo-ci-read}"
export WATCHDOG_MODEL MODELGATE_URL
exec /usr/local/bin/vault-run "$FORGE_ITEM" -- /usr/local/bin/vault-run "$MG_ITEM" -- \
  bash -c 'export MG_TOKEN="${!1}"; exec python3 -I "$2"' _ "$MG_FIELD" "$HERE/watchdog.py"
