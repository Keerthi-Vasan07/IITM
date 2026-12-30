#!/usr/bin/env bash
# Linux / macOS: set up (first run) and start the platform on http://127.0.0.1:5000
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] && set -a && . ./.env && set +a
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
if [ ! -f frontend/dist/index.html ]; then
  echo "frontend/dist is missing: building it (needs Node 18+)"; (cd frontend && npm install && npm run build)
fi
exec .venv/bin/python run.py "$@"
