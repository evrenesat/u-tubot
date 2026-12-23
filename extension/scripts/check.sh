#!/bin/sh
# The extension's one check command: dependencies, lint, unit tests, the three release builds and the web-ext lint.
#
#     sh extension/scripts/check.sh
#
# Stops at the first failure; prints "check: ok" as its last line only when every step passed.
set -eu

cd "$(dirname "$0")/.."

npm ci
npm run lint
npm test
npm run build:firefox-unlisted
npm run build:firefox-test
npm run build:chromium
npx web-ext lint --source-dir dist/firefox-unlisted --self-hosted

echo "check: ok"