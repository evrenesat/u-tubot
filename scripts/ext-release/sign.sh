#!/usr/bin/env bash
# Sign the extension unlisted at Mozilla. Run as: vault-run "addons.mozilla.org api key" -- bash sign.sh EXTENSION_DIR VERSION OUT_DIR
# The outer vault-run gives the secret in SECURE_NOTE, the inner one the issuer; both go to release.mjs through the environment only.
set -euo pipefail
EXT=${1:?extension directory}
WANT=${2:?version}
OUT=${3:?output directory}
case "$WANT" in
  0.1.0) echo "0.1.0 is used up at Mozilla and is never signed again"; exit 3 ;;
esac
cd "$EXT"
[ "$(cat version)" = "$WANT" ] || { echo "version $(cat version) is not $WANT"; exit 3; }
export AMO_JWT_SECRET="$(printf %s "${SECURE_NOTE:?the api key item gave no SECURE_NOTE}" | tr -d '[:space:]')"
unset SECURE_NOTE
export UTUBOT_EXT_UPDATE_URL="${UTUBOT_EXT_UPDATE_URL:?}"
exec vault-run "addons.mozilla.org api user" -- bash -c 'export AMO_JWT_ISSUER="$(printf %s "${SECURE_NOTE:?}" | tr -d "[:space:]")"; unset SECURE_NOTE; exec node scripts/release.mjs --out "$1"' _ "$OUT"
