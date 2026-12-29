#!/usr/bin/env bash
# Entry point for utubot-watchdog.service: read the Forgejo read token and the model gateway client
# token from the vault (values never printed), then run one watchdog pass.
# WATCHDOG_ENV_FILE and WATCHDOG_VAULT_RUN move the env file and the vault binary (the tests use them;
# the service runs with the defaults).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CONF=${WATCHDOG_ENV_FILE:-/root/.config/utubot-watchdog/env}
VAULT=${WATCHDOG_VAULT_RUN:-/usr/local/bin/vault-run}
[ -f "$CONF" ] && . "$CONF"
: "${GATEWAY_ITEM:?set GATEWAY_ITEM in the env file}" "${GATEWAY_FIELD:?set GATEWAY_FIELD in the env file}" \
  "${GATEWAY_URL:?set GATEWAY_URL in the env file}" "${BACKEND_HEALTH_URL:?set BACKEND_HEALTH_URL in the env file}" \
  "${FORGE_ITEM:=forgejo-ci-read}"
# Sourcing the env file sets shell variables; the pass reads the addresses from the environment, so they are exported here.
export WATCHDOG_MODEL GATEWAY_URL BACKEND_HEALTH_URL
exec "$VAULT" "$FORGE_ITEM" -- "$VAULT" "$GATEWAY_ITEM" -- \
  bash -c 'export GATEWAY_TOKEN="${!1}"; exec python3 -I "$2"' _ "$GATEWAY_FIELD" "$HERE/watchdog.py"
