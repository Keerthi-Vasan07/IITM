#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
(cd "$ROOT/IITM-Infrastructure-Intelligence/frontend" && npm install && npm run build)
(cd "$ROOT/3d-twin/frontend" && npm install && npm run build)
echo "Build complete. Start production with: cd 3d-twin/backend && uvicorn app:app --host 0.0.0.0 --port 8000"
