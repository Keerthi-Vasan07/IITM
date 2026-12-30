"""End-to-end tests for bidirectional 3D Digital Twin <-> Excel Workbook <-> SQLite synchronisation."""
from __future__ import annotations

import shutil
from pathlib import Path

from openpyxl import load_workbook
import pytest

from backend.app import create_app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def env(tmp_path):
    data = tmp_path / "data"
    storage = tmp_path / "storage"
    wb = tmp_path / "dataset_v1.xlsx"
    shutil.copytree(ROOT / "data", data)
    storage.mkdir()
    shutil.copy(ROOT / "dataset_v1.xlsx", wb)
    return data, storage, wb


def _cell_text(ws, row, col_name):
    for c in range(1, ws.max_column + 1):
        h = str(ws.cell(1, c).value or "").strip().lower()
        if h == col_name.lower():
            return ws.cell(row, c).value
    return None


def _find_machine_row(ws, machine_number):
    for c in range(1, ws.max_column + 1):
        if str(ws.cell(1, c).value or "").strip().lower() == "machine number":
            for r in range(2, ws.max_row + 1):
                if str(ws.cell(r, c).value or "").strip().lower() == machine_number.lower():
                    return r
    return None


def test_3d_edit_writes_to_excel_data_management_sqlite_and_search(env):
    data, storage, wb = env
    app = create_app(data_dir=data, storage_dir=storage, workbook_path=wb, watch=False)
    c = app.test_client()

    # Pick an existing machine (M325 or first available)
    machines = c.get("/api/entities?type=MACHINE").get_json()
    m0 = machines[0]
    mid = m0["id"]
    m_num = m0["display"]
    det0 = c.get(f"/api/twin/machine/{mid}").get_json()
    sheet_name = det0["rac"]["display"]

    # 1. Edit multiple machine fields from the 3D Digital Twin panel
    patch = {
        "hostname": "sync-test-node.iitm",
        "machine_name": "Sync Test Server",
        "ip_address": "10.22.33.44",
        "memory_in_gb": 512,
        "storage_in_tb": 16,
        "cpu_model": "AMD EPYC 9654",
        "gpu_model": "NVIDIA H100",
        "asset_status": "Active",
    }
    res = c.put(f"/api/twin/machine/{mid}", json={"machine": patch})
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["status"] == "saved"
    assert set(patch).issubset(set(body["written"]))

    # 2. Verify the actual Excel workbook file on disk was updated in the right sheet & row
    wb_disk = load_workbook(wb)
    ws = wb_disk[sheet_name]
    row = _find_machine_row(ws, m_num)
    assert row is not None
    assert _cell_text(ws, row, "hostname") == "sync-test-node.iitm"
    assert _cell_text(ws, row, "MACHINE NAME") == "Sync Test Server"
    assert _cell_text(ws, row, "IP ADDRESS") == "10.22.33.44"
    assert float(_cell_text(ws, row, "memory in GB")) == 512.0
    assert float(_cell_text(ws, row, "Storage in TB")) == 16.0
    assert _cell_text(ws, row, "CPU model") == "AMD EPYC 9654"
    assert _cell_text(ws, row, "GPU Model") == "NVIDIA H100"
    assert _cell_text(ws, row, "Asset status") == "Active"
    wb_disk.close()

    # 3. Verify Data Management's sheet API returns the updated values immediately
    sh_wire = c.get(f"/api/workbook/sheet/{sheet_name}").get_json()
    wire_vals = {(cell[0] + 1, cell[1] + 1): cell[2] for cell in sh_wire["cells"]}
    assert "sync-test-node.iitm" in wire_vals.values()
    assert "NVIDIA H100" in wire_vals.values()

    # 4. Verify SQLite and Graph Search reflect the updated values
    db_rec = app.extensions["db"].get_entity(mid)
    assert db_rec["hostname"] == "sync-test-node.iitm"
    g = c.get("/api/search/graph", query_string={"q": "sync-test-node.iitm"}).get_json()
    assert g["selected_start"]["id"] == mid

    # 5. Validation failure does not corrupt workbook or DB
    bad = c.put(f"/api/twin/machine/{mid}", json={"machine": {"ip_address": "not-an-ip"}})
    assert bad.status_code == 422
    assert app.extensions["db"].get_entity(mid)["ip_address"] == "10.22.33.44"


def test_data_management_edit_syncs_to_3d_viewer_and_persists_across_restart(env):
    data, storage, wb = env
    app = create_app(data_dir=data, storage_dir=storage, workbook_path=wb, watch=False)
    c = app.test_client()

    machines = c.get("/api/entities?type=MACHINE").get_json()
    mid = machines[0]["id"]
    m_num = machines[0]["display"]
    det0 = c.get(f"/api/twin/machine/{mid}").get_json()
    sheet_name = det0["rac"]["display"]

    sh = c.get(f"/api/workbook/sheet/{sheet_name}").get_json()
    # Locate the hostname column index (0-based) and machine row (0-based)
    host_col = next(cell[1] for cell in sh["cells"] if cell[0] == 0 and str(cell[2]).strip().lower() == "hostname")
    m_row = next(cell[0] for cell in sh["cells"] if str(cell[2]).strip().lower() == m_num.lower())

    new_cells = [list(cell) for cell in sh["cells"]]
    updated = False
    for cell in new_cells:
        if cell[0] == m_row and cell[1] == host_col:
            cell[2] = "from-data-mgmt.iitm"
            cell[4] = cell[4] if cell[4] is not None else -1
            cell[5] = "s"
            updated = True
            break
    if not updated:
        new_cells.append([m_row, host_col, "from-data-mgmt.iitm", None, -1, "s"])

    save_res = c.post("/api/workbook/save", json={
        "base_revision": sh["revision"],
        "sheets": [{
            "name": sheet_name,
            "rows": sh["rows"],
            "cols": sh["cols"],
            "cells": new_cells,
            "styles": sh["styles"],
            "merges": sh["merges"],
            "colWidths": sh["colWidths"],
            "rowHeights": sh["rowHeights"],
            "structural": [],
        }],
    })
    assert save_res.status_code == 200, save_res.get_json()
    assert save_res.get_json()["status"] == "saved"

    # 3D Twin detail API reflects the Data Management edit immediately
    det1 = c.get(f"/api/entity/{mid}").get_json()
    assert det1["record"]["hostname"] == "from-data-mgmt.iitm"

    # Restart backend and verify persistence in both 3D Twin and Data Management
    app2 = create_app(data_dir=data, storage_dir=storage, workbook_path=wb, watch=False)
    c2 = app2.test_client()
    assert c2.get(f"/api/entity/{mid}").get_json()["record"]["hostname"] == "from-data-mgmt.iitm"
    sh2 = c2.get(f"/api/workbook/sheet/{sheet_name}").get_json()
    assert any(cell[0] == m_row and cell[1] == host_col and cell[2] == "from-data-mgmt.iitm" for cell in sh2["cells"])
