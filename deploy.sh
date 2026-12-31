#!/usr/bin/env bash
# Safe Ubuntu 24.04 deployment script for IITM Infrastructure Intelligence (DC-Infra).
# Never deletes or overwrites production storage/iitm.db or data/*.json.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_NAME="${SERVICE_NAME:-dc-infra}"
VENV_DIR="${VENV_DIR:-${APP_DIR}/venv}"
if [ ! -d "$VENV_DIR" ] && [ -d "${APP_DIR}/.venv" ]; then
  VENV_DIR="${APP_DIR}/.venv"
fi
BACKUP_DIR="${APP_DIR}/storage/backups"
STAMP="$(date +%Y%m%d_%H%M%S)"

cd "$APP_DIR"
echo "=== DC-Infra Deployment (${STAMP}) ==="
echo "App dir: ${APP_DIR}"
echo "Venv:    ${VENV_DIR}"

# 1. Timestamped safety backup of existing database (never destructive).
mkdir -p "$BACKUP_DIR" "${APP_DIR}/storage/logs"
if [ -f "${APP_DIR}/storage/iitm.db" ]; then
  echo "[1/6] Backing up existing SQLite database..."
  cp -p "${APP_DIR}/storage/iitm.db" "${BACKUP_DIR}/iitm_db_predeploy_${STAMP}.sqlite3"
  [ -f "${APP_DIR}/storage/iitm.db-wal" ] && cp -p "${APP_DIR}/storage/iitm.db-wal" "${BACKUP_DIR}/iitm_db_predeploy_${STAMP}.sqlite3-wal" || true
else
  echo "[1/6] No existing storage/iitm.db found; skipping backup."
fi

# 2. Ensure required directories exist.
echo "[2/6] Ensuring runtime directories exist..."
mkdir -p "${APP_DIR}/storage" "${APP_DIR}/storage/logs" "${APP_DIR}/storage/backups" "${APP_DIR}/data" "${APP_DIR}/data_backup"

# 3. Install Python dependencies (supports offline wheelhouse via WHEELHOUSE env var).
echo "[3/6] Installing Python dependencies..."
if [ ! -d "$VENV_DIR" ]; then
  python3 -m venv "$VENV_DIR"
fi
REQ_FILE="requirements-linux.txt"
[ ! -f "$REQ_FILE" ] && REQ_FILE="requirements.txt"
if [ -n "${WHEELHOUSE:-}" ] && [ -d "${WHEELHOUSE}" ]; then
  "${VENV_DIR}/bin/pip" install --no-index --find-links="${WHEELHOUSE}" -r "$REQ_FILE"
else
  "${VENV_DIR}/bin/pip" install -r "$REQ_FILE"
fi

# 4. Build frontend production bundle (if Node/npm available).
echo "[4/6] Checking frontend production build..."
if command -v npm >/dev/null 2>&1; then
  (cd "${APP_DIR}/frontend" && npm ci --no-audit --no-fund && npm run build)
elif [ -f "${APP_DIR}/frontend/dist/index.html" ]; then
  echo "npm not installed; keeping existing frontend/dist/index.html."
else
  echo "ERROR: frontend/dist/index.html missing and npm not available." >&2
  exit 1
fi

# 5. Run automated compatibility & startup checks BEFORE restarting the live service.
echo "[5/6] Running deployment_check.py..."
"${VENV_DIR}/bin/python" "${APP_DIR}/deployment_check.py"

# 6. Restart systemd service (only if checks passed).
echo "[6/6] Restarting systemd service '${SERVICE_NAME}'..."
if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files | grep -q "^${SERVICE_NAME}.service"; then
  sudo systemctl restart "$SERVICE_NAME"
  sleep 2
  sudo systemctl is-active --quiet "$SERVICE_NAME"
  echo "Service '${SERVICE_NAME}' is ACTIVE."
else
  echo "systemd unit '${SERVICE_NAME}.service' not installed yet. Install with:"
  echo "  sudo cp ${APP_DIR}/dc-infra.service /etc/systemd/system/"
  echo "  sudo systemctl daemon-reload && sudo systemctl enable --now ${SERVICE_NAME}"
fi

echo "=== Deployment completed successfully ==="
