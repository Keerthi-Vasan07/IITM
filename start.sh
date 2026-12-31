#!/usr/bin/env bash
# Production / local Linux startup for IITM Infrastructure Intelligence (DC-Infra).
set -euo pipefail
cd "$(dirname "$0")"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

# Detect virtual environment: prefer ./venv (Ubuntu production), fall back to ./.venv.
VENV_DIR="${VENV_DIR:-}"
if [ -z "$VENV_DIR" ]; then
  if [ -d "venv" ]; then
    VENV_DIR="venv"
  elif [ -d ".venv" ]; then
    VENV_DIR=".venv"
  else
    VENV_DIR="venv"
    echo "Creating virtual environment in ${VENV_DIR}..."
    python3 -m venv "$VENV_DIR"
    if [ -f requirements-linux.txt ]; then
      "${VENV_DIR}/bin/pip" install -q -r requirements-linux.txt
    else
      "${VENV_DIR}/bin/pip" install -q -r requirements.txt
    fi
  fi
fi

PY="${VENV_DIR}/bin/python"
HOST="${IITM_HOST:-0.0.0.0}"
PORT="${IITM_PORT:-5000}"

if [ ! -f frontend/dist/index.html ]; then
  if command -v npm >/dev/null 2>&1; then
    echo "frontend/dist is missing: building production frontend..."
    (cd frontend && npm ci --no-audit --no-fund && npm run build)
  else
    echo "WARNING: frontend/dist/index.html is missing and npm is not installed."
  fi
fi

# Use Gunicorn with 1 worker + 8 threads so SSE EventBus, in-memory cache, and rate limiter stay coherent.
if [ -x "${VENV_DIR}/bin/gunicorn" ] && [ "${IITM_USE_GUNICORN:-1}" = "1" ]; then
  echo "Starting DC-Infra with Gunicorn on ${HOST}:${PORT}..."
  exec "${VENV_DIR}/bin/gunicorn" \
    --workers 1 \
    --threads "${IITM_THREADS:-8}" \
    --timeout 120 \
    --bind "${HOST}:${PORT}" \
    --access-logfile - \
    --error-logfile - \
    "backend.app:create_app()"
fi

echo "Starting DC-Infra via run.py on ${HOST}:${PORT}..."
exec "$PY" run.py --host "$HOST" --port "$PORT" "$@"
