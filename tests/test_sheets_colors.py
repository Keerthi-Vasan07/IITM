"""Tests for robust ARGB colour normalization, style application, and POST /api/workbook/save."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from backend import sheets as sheets_mod
from backend.app import create_app

ROOT = Path(__file__).resolve().parent.parent


def test_color_normalization_all_formats():
    assert sheets_mod._normalize_argb("#1f3a5f") == "FF1F3A5F"
    assert sheets_mod._normalize_argb("1f3a5f") == "FF1F3A5F"
    assert sheets_mod._normalize_argb("#FF1F3A5F") == "FF1F3A5F"
    assert sheets_mod._normalize_argb("80AABBCC") == "80AABBCC"
    assert sheets_mod._normalize_argb("#f0a") == "FFFF00AA"
    assert sheets_mod._normalize_argb("abc") == "FFAABBCC"
    assert sheets_mod._normalize_argb("rgb(31, 58, 95)") == "FF1F3A5F"
    assert sheets_mod._normalize_argb("rgba(255, 0, 0, 0.5)") == "80FF0000"
    assert sheets_mod._normalize_argb("black") == "FF000000"
    assert sheets_mod._normalize_argb(None) is None
    assert sheets_mod._normalize_argb("") is None
    assert sheets_mod._normalize_argb("not-a-color") is None
    assert sheets_mod._normalize_argb({"rgb": "#2563eb"}) == "FF2563EB"
    assert sheets_mod._color("#FF1F3A5F").rgb == "FF1F3A5F"
    assert sheets_mod._color("bad-color") is None


def test_workbook_save_with_varied_and_edge_case_styles(tmp_path):
    data = tmp_path / "data"
    storage = tmp_path / "storage"
    wb = tmp_path / "dataset_v1.xlsx"
    shutil.copytree(ROOT / "data", data)
    storage.mkdir()
    shutil.copy(ROOT / "dataset_v1.xlsx", wb)

    app = create_app(data_dir=data, storage_dir=storage, workbook_path=wb, watch=False)
    c = app.test_client()

    ov = c.get("/api/workbook").get_json()
    sheet_name = next(s["name"] for s in ov["sheets"] if not s["meta"])
    sh = c.get(f"/api/workbook/sheet/{sheet_name}").get_json()

    # Add multiple styles covering 3-digit, 6-digit, 8-digit ARGB, rgb(), missing border colour, and invalid optional colour
    styles = list(sh["styles"])
    s_idx_1 = len(styles)
    styles.append({
        "b": 1,
        "fc": "#FF1F3A5F",          # 8-digit ARGB (previously crashed with 10-char ValueError!)
        "bg": "#f0a",                # 3-digit shorthand
        "bd": {"t": ["thin", "rgb(0, 0, 0)"], "b": ["medium", ""], "l": ["thin"]},
    })
    s_idx_2 = len(styles)
    styles.append({
        "fc": "invalid-css-color",   # invalid optional colour -> safely omitted
        "bg": "AABBCC",              # 6-digit without '#'
        "bd": {"r": ["dashed", "80112233"]},
    })

    cells = list(sh["cells"])
    # Edit two cells with the new styles
    cells[0] = [cells[0][0], cells[0][1], cells[0][2], cells[0][3], s_idx_1, cells[0][5]]
    if len(cells) > 1:
        cells[1] = [cells[1][0], cells[1][1], cells[1][2], cells[1][3], s_idx_2, cells[1][5]]

    payload = {
        "base_revision": sh["revision"],
        "sheets": [{
            "name": sheet_name,
            "rows": sh["rows"],
            "cols": sh["cols"],
            "cells": cells,
            "styles": styles,
            "merges": sh["merges"],
            "colWidths": sh["colWidths"],
            "rowHeights": sh["rowHeights"],
            "structural": [],
        }],
    }
    res = c.post("/api/workbook/save", json=payload)
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["status"] == "saved"
    assert body["changed"] >= 1

    # Reload worksheet and verify saved styles & data persisted cleanly
    sh2 = c.get(f"/api/workbook/sheet/{sheet_name}").get_json()
    assert sh2["revision"] != sh["revision"]
    c0_style = sh2["styles"][sh2["cells"][0][4]]
    assert c0_style["fc"] == "#1F3A5F"
    assert c0_style["bg"] == "#FF00AA"
    assert c0_style["bd"]["t"] == ["thin", "#000000"]

    # Repeated save of the reloaded sheet with no further changes succeeds cleanly as unchanged
    payload2 = {
        "base_revision": sh2["revision"],
        "sheets": [{
            "name": sheet_name,
            "rows": sh2["rows"],
            "cols": sh2["cols"],
            "cells": sh2["cells"],
            "styles": sh2["styles"],
            "merges": sh2["merges"],
            "colWidths": sh2["colWidths"],
            "rowHeights": sh2["rowHeights"],
            "structural": [],
        }],
    }
    res2 = c.post("/api/workbook/save", json=payload2)
    assert res2.status_code == 200
    assert res2.get_json()["status"] == "unchanged"
