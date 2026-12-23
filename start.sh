#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
(cd "$ROOT/IITM-Infrastructure-Intelligence/frontend" && npm install && npm run build)
cd "$ROOT/3d-twin/backend"
python -m pip install -r requirements.txt
(uvicorn app:app --host 127.0.0.1 --port 8000) &
BACKEND_PID=$!
cleanup(){ kill "$BACKEND_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
cd "$ROOT/3d-twin/frontend"
npm install
npm run dev -- --host 127.0.0.1
