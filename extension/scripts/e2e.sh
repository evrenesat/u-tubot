#!/bin/sh
# The extension's one end-to-end command: the firefox-test build, the pinned tools and the pytest suite behind the
# refusing proxy (conftest.py sets the proxy up; no test contacts YouTube or any other real service).
#
#     sh extension/scripts/e2e.sh [pytest arguments...]
#
# The arguments go to pytest unchanged (the --shots option passes through and is used from checkpoint e04 on).
# Stops at the first failure; prints "e2e: ok" as its last line only when the suite passed.
set -eu

cd "$(dirname "$0")/.."

[ -d node_modules ] || npm ci
npm run build:firefox-test

cd tests/e2e
uv sync --frozen
python3 download_tools.py
uv run pytest -q "$@"

echo "e2e: ok"