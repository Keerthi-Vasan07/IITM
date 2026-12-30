#!/usr/bin/env bash
# Backend (pytest) + frontend unit/UI tests + typecheck + production build.  Add E2E=1 for the real-browser 3D tests.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
echo "== backend =="; "$PY" -m pytest tests -q
echo "== frontend typecheck + build =="; (cd frontend && npm run typecheck && npm run build)
echo "== frontend UI tests (live API on a data copy) =="; bash tools/run_ui_tests.sh
if [ "${E2E:-0}" = "1" ]; then echo "== real-browser e2e (3D) =="; (cd frontend && npm run e2e); fi
