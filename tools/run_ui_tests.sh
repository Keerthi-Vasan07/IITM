#!/usr/bin/env bash
# Runs the React UI tests against a temporary live API server that works on a COPY of the
# data + workbook, so the edit tests never touch your real inventory.
# Usage: tools/run_ui_tests.sh        (needs `npm install` once in ./frontend)
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-5055}"
STORE="$(mktemp -d)"
B=tests/fixtures/baseline   # pinned original data, never the live workbook
cp -r "$B/data" "$STORE/data"; cp "$B/dataset_v1.xlsx" "$STORE/dataset_v1.xlsx"; mkdir -p "$STORE/storage"
PY="${PYTHON:-python3}"
STORE="$STORE" PORT="$PORT" "$PY" -c "
import os
from backend.app import create_app
s=os.environ['STORE']
create_app(data_dir=s+'/data', storage_dir=s+'/storage', workbook_path=s+'/dataset_v1.xlsx').run(host='127.0.0.1', port=int(os.environ['PORT']), threaded=True)" >/tmp/iitm_ui_test_server.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true; rm -rf "$STORE"' EXIT
for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.3; done
cd frontend && API_BASE="http://127.0.0.1:$PORT" npm test -- --reporter=verbose
