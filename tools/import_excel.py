#!/usr/bin/env python3
"""Optional CLI tool to import an Excel reference workbook into the independent SQLite database.

Usage:
    python tools/import_excel.py [path/to/dataset_v1.xlsx]

After import completes, the application runs entirely from storage/iitm.db (and mirrored data/*.json)
and does not require the Excel file to exist.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db import DEFAULT_DB_NAME, Database
from backend.importer import import_excel_to_db


def main() -> int:
    xlsx = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dataset_v1.xlsx"
    db_path = ROOT / "storage" / DEFAULT_DB_NAME
    data_dir = ROOT / "data"
    db = Database(db_path, data_dir=data_dir)
    if not xlsx.exists():
        print(f"ERROR: workbook not found: {xlsx}", file=sys.stderr)
        return 1
    summary = import_excel_to_db(xlsx, db, data_dir=data_dir)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
