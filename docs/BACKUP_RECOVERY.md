# Backup & Recovery Guide

## What Is Persisted

All application state lives inside two directories (no Excel workbook required):

- `storage/iitm.db` — Primary SQLite database (all entities, relationships, zones, floor settings, rack placements, audit log, metadata).
- `storage/layout.json` — Floor dimensions and rack placement mirror.
- `storage/audit.jsonl` — Append-only JSONL audit log.
- `storage/backups/` — Automatic SQLite backups created via API or CLI.
- `data/*.json` — Atomically synced JSON snapshots for the in-memory graph engine.

## Creating a Backup

Via the REST API:

```bash
curl -X POST http://127.0.0.1:5000/api/db/backup
```

This uses SQLite's online backup API to write a consistent timestamped snapshot to `storage/backups/iitm_db_YYYYMMDD_HHMMSS.sqlite3`.

## Restoring a Backup

1. Stop the Flask server.
2. Copy the desired backup file from `storage/backups/iitm_db_*.sqlite3` over `storage/iitm.db` (remove any stale `iitm.db-wal` / `iitm.db-shm` files).
3. Restart the server: `python run.py`.

## Re-importing an Optional Excel Reference Workbook

```bash
python tools/import_excel.py path/to/dataset_v1.xlsx
```

Once complete, the Excel file can be moved or deleted again.

## Windows Startup Instructions

```powershell
# 1. Create / activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install backend dependencies
pip install -r requirements.txt

# 3. Build frontend (only needed after UI changes)
cd frontend
npm install
npm run build
cd ..

# 4. Run the server (works without dataset_v1.xlsx)
python run.py
```

Open `http://127.0.0.1:5000` in your browser.
