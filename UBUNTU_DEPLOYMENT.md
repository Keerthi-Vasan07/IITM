# Ubuntu 24.04 Production Deployment Guide (DC-Infra)

Target server:
- OS: **Ubuntu 24.04 LTS** (`x86_64`)
- Python: **3.12.3**
- Directory: `/home/iot/DC-Infra`
- User: `iot`
- Virtualenv: `/home/iot/DC-Infra/venv`
- Service: `dc-infra` (port `5000`, IP `10.24.8.149`)

---

## 1. Prerequisites (one-time on Ubuntu)

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip
# Optional (only if building frontend on the VM instead of copying frontend/dist):
# sudo apt install -y nodejs npm
```

## 2. Environment Configuration (`.env`)

Copy `.env.example` to `/home/iot/DC-Infra/.env` and set your real values (never commit `.env`):

```bash
cp /home/iot/DC-Infra/.env.example /home/iot/DC-Infra/.env
chmod 600 /home/iot/DC-Infra/.env
nano /home/iot/DC-Infra/.env
```

Required for first-time admin setup (if no `ADMIN` exists in `storage/iitm.db` yet):

```env
ADMIN_USERNAME=your_admin_username
ADMIN_PASSWORD=your_secure_password
IITM_HOST=0.0.0.0
IITM_PORT=5000
IITM_LOG_LEVEL=INFO
```

Or provision interactively without storing the password in any file:

```bash
cd /home/iot/DC-Infra
./venv/bin/python -m backend.auth create-admin --username your_admin_username
```

## 3. Standard Deployment / Update

```bash
cd /home/iot/DC-Infra
chmod +x start.sh deploy.sh
./deploy.sh
```

`deploy.sh` automatically:
1. Creates a timestamped backup of `storage/iitm.db` in `storage/backups/`.
2. Ensures `storage/`, `storage/logs/`, `storage/backups/`, `data/`, and `data_backup/` exist.
3. Installs Python dependencies from `requirements-linux.txt` (including `gunicorn`).
4. Builds `frontend/dist` if `npm` is installed (or preserves an uploaded `frontend/dist`).
5. Runs `deployment_check.py`.
6. Restarts the `dc-infra` systemd service only if every check passes.

## 4. Offline Wheel Installation (Air-Gapped VM)

On an internet-connected Linux x86_64 Python 3.12 machine:

```bash
mkdir -p wheelhouse
pip download -r requirements-linux.txt -d wheelhouse
```

Copy `wheelhouse/` to `/home/iot/DC-Infra/wheelhouse`, then run:

```bash
cd /home/iot/DC-Infra
WHEELHOUSE=/home/iot/DC-Infra/wheelhouse ./deploy.sh
```

## 5. Install & Manage `systemd` Service

One-time installation:

```bash
sudo cp /home/iot/DC-Infra/dc-infra.service /etc/systemd/system/dc-infra.service
sudo systemctl daemon-reload
sudo systemctl enable --now dc-infra
sudo ufw allow 5000/tcp
```

Common commands:

```bash
sudo systemctl status dc-infra
sudo systemctl restart dc-infra
sudo systemctl stop dc-infra
sudo journalctl -u dc-infra -f
tail -f /home/iot/DC-Infra/storage/logs/backend.log
```

## 6. Database Backup & Restore

Manual backup:

```bash
cp -p /home/iot/DC-Infra/storage/iitm.db "/home/iot/DC-Infra/storage/backups/iitm_db_$(date +%Y%m%d_%H%M%S).sqlite3"
```

Restore:

```bash
sudo systemctl stop dc-infra
cp -p /home/iot/DC-Infra/storage/backups/<backup_file>.sqlite3 /home/iot/DC-Infra/storage/iitm.db
sudo systemctl start dc-infra
```

## 7. Notes for Windows → Ubuntu Transfers

- Never overwrite `/home/iot/DC-Infra/storage/iitm.db`, `storage/layout.json`, or `/home/iot/DC-Infra/.env` when copying code from Windows.
- Exclude `venv/`, `.venv/`, `frontend/node_modules/`, `__pycache__/`, and `storage/logs/`.
- Use Unix LF line endings on `start.sh` and `deploy.sh` (`sed -i 's/\r$//' start.sh deploy.sh` if edited on Windows).
