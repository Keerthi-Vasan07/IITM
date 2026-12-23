#!/usr/bin/env bash
# Runs the React UI smoke tests against a temporary live API server.
# Usage: tools/run_ui_tests.sh        (needs `npm install` once in ./frontend)
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-5055}"
STORE="$(mktemp -d)"
IITM_STORAGE_DIR="$STORE" python3 -c "
from backend.app import create_app
create_app().run(host='127.0.0.1', port=$PORT, threaded=True)" >/tmp/iitm_ui_test_server.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true; rm -rf "$STORE"' EXIT
for _ in $(seq 1 30); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.3; done
cd frontend && API_BASE="http://127.0.0.1:$PORT" npm test -- --reporter=verbose
