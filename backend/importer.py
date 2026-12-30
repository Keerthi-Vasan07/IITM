"""Optional Excel reference importer with full merged-cell inheritance.

This module reads a supplied ``.xlsx`` workbook ONLY during initial import or explicit migration.
After import, the application runs entirely on its independent SQLite database (``backend.db``)
and never requires the Excel file to exist.

Merged-cell handling:
  - Supports vertical merged ranges (e.g. Person/Email spanning rows 5–6)
  - Supports horizontal merged ranges (e.g. grouped column headers or values across columns)
  - Supports rectangular merged ranges (spanning multiple rows AND multiple columns)
  - Supports multiple independent merged ranges per worksheet across arbitrary column layouts
  - Strictly expands each merged cell's top-left anchor value ONLY within its exact range bounds
  - Never classifies covered cells as missing data
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from . import config
from .db import Database
from .idregistry import Registry


def build_merged_anchor_map(ws) -> dict[tuple[int, int], tuple[int, int]]:
    """Return {(row, col): (anchor_row, anchor_col)} for every cell inside a merged range."""
    anchors: dict[tuple[int, int], tuple[int, int]] = {}
    for rng in ws.merged_cells.ranges:
        top_left = (rng.min_row, rng.min_col)
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                anchors[(r, c)] = top_left
    return anchors


def expand_worksheet_rows(ws) -> tuple[list[str], list[dict], list[dict]]:
    """Read a worksheet into complete logical records with all merged ranges expanded.

    Returns:
        (headers, logical_rows, merged_ranges_summary)
    """
    anchors = build_merged_anchor_map(ws)
    merged_summary = [
        dict(
            range=str(rng),
            min_row=rng.min_row,
            max_row=rng.max_row,
            min_col=rng.min_col,
            max_col=rng.max_col,
            kind=(
                "rectangular" if (rng.max_row > rng.min_row and rng.max_col > rng.min_col)
                else "vertical" if rng.max_row > rng.min_row
                else "horizontal"
            ),
            value=ws.cell(rng.min_row, rng.min_col).value,
        )
        for rng in ws.merged_cells.ranges
    ]

    def eff(r: int, c: int):
        ar, ac = anchors.get((r, c), (r, c))
        return ws.cell(ar, ac).value

    raw_headers = [
        str(eff(1, c)).strip() if eff(1, c) not in (None, "") else f"UNNAMED_{c}"
        for c in range(1, ws.max_column + 1)
    ]
    counts: dict[str, int] = {}
    headers: list[str] = []
    for h in raw_headers:
        counts[h] = counts.get(h, 0) + 1
        headers.append(h if counts[h] == 1 else f"{h}_{counts[h]}")

    logical_rows: list[dict] = []
    for r in range(2, ws.max_row + 1):
        rec: dict = {"_row": r, "_inherited": []}
        has_any = False
        for c, h in enumerate(headers, start=1):
            val = eff(r, c)
            if (r, c) in anchors and anchors[(r, c)] != (r, c):
                rec["_inherited"].append(h)
            if val is not None and str(val).strip() != "":
                has_any = True
            rec[h] = val
        if has_any:
            logical_rows.append(rec)

    return headers, logical_rows, merged_summary


def inspect_workbook(xlsx_path: str | Path) -> dict:
    """Preview worksheet structures, row counts, and merged-cell ranges without mutating the DB."""
    path = Path(xlsx_path)
    if not path.exists():
        raise FileNotFoundError(f"Workbook not found: {path}")
    wb = load_workbook(str(path), data_only=True)
    sheets = []
    total_merged = 0
    for name in wb.sheetnames:
        ws = wb[name]
        headers, rows, merged = expand_worksheet_rows(ws)
        total_merged += len(merged)
        sheets.append(
            dict(
                name=name,
                headers=headers,
                row_count=len(rows),
                merged_range_count=len(merged),
                merged_ranges=[m["range"] for m in merged],
            )
        )
    wb.close()
    return dict(
        path=str(path),
        sheet_count=len(sheets),
        total_merged_ranges=total_merged,
        sheets=sheets,
    )


def import_excel_to_db(xlsx_path: str | Path, db: Database, data_dir: str | Path | None = None) -> dict:
    """Import an Excel reference workbook into the independent SQLite database.

    Uses the project's existing ``generate_json_v2`` parser (which recognises RAC sheets,
    expands merged ranges, validates records, and extracts relationships) inside a temporary
    directory, applies stable IDs via ``Registry``, loads every record and edge into SQLite,
    and optionally refreshes ``data/*.json`` snapshots.

    Also computes a merged-cell expansion summary across all worksheets.
    """
    import generate_json_v2 as gen

    path = Path(xlsx_path)
    if not path.exists():
        raise FileNotFoundError(f"Workbook not found: {path}")

    wb_info = inspect_workbook(path)
    target_data = Path(data_dir) if data_dir else db.data_dir

    with tempfile.TemporaryDirectory(prefix="iitm_import_") as td:
        out_dir = Path(td)
        report = gen.run(str(path), str(out_dir)) if hasattr(gen, "run") else _run_generator(gen, path, out_dir)

        # Preserve stable IDs when a registry exists in the target data dir.
        if target_data and (target_data / "id_registry.json").exists():
            reg = Registry.load(target_data)
            try:
                reg.apply(out_dir)
            except Exception:
                pass

        # Load generated JSON into SQLite.
        res = db.bootstrap_from_json(out_dir, force=True)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db.set_meta("imported_from", path.name)
        db.set_meta("imported_at", now)

        # Mirror snapshots to data/*.json so the indexed graph stays synchronized.
        if target_data:
            ver = db.sync_json(target_data)
        else:
            ver = res.get("data_version", "")

    info = db.info()
    summary = dict(
        status="imported",
        source=path.name,
        imported_at=now,
        data_version=ver,
        sheets=wb_info["sheet_count"],
        merged_ranges_expanded=wb_info["total_merged_ranges"],
        counts=info["counts"],
        total_entities=info["total_entities"],
        edges=info["edges"],
        validation=report if isinstance(report, dict) else {},
    )
    db.add_audit("importer", "import.excel", f"Imported {path.name} ({info['total_entities']} entities, {wb_info['total_merged_ranges']} merged ranges expanded)", detail=summary)
    return summary


def _run_generator(gen, xlsx_path: Path, out_dir: Path) -> dict:
    """Invoke ``generate_json_v2.py`` programmatically into ``out_dir``."""
    old_argv = sys.argv[:]
    try:
        gen.OUTPUT_DIR = str(out_dir) if hasattr(gen, "OUTPUT_DIR") else None
        if hasattr(gen, "generate"):
            gen.generate(str(xlsx_path), str(out_dir))
        elif hasattr(gen, "main"):
            sys.argv = ["generate_json_v2.py", str(xlsx_path), str(out_dir)]
            gen.main()
    except TypeError:
        import subprocess
        subprocess.run(
            [sys.executable, str(ROOT / "generate_json_v2.py"), str(xlsx_path), str(out_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        sys.argv = old_argv

    vpath = out_dir / "validation_report.json"
    if vpath.exists():
        return json.loads(vpath.read_text(encoding="utf-8"))
    return {}
