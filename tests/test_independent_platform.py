"""Comprehensive verification tests for the independent SQLite platform,
merged-cell Excel import, interactive floor zones & tile calculations,
3D export with zones, search, and reports."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from openpyxl import Workbook

from backend import zones as zones_mod
from backend.app import create_app
from backend.db import Database
from backend.importer import expand_worksheet_rows

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated(tmp_path):
    """Isolated environment with NO Excel workbook at all."""
    data = tmp_path / "data"
    storage = tmp_path / "storage"
    shutil.copytree(ROOT / "data", data)
    storage.mkdir()
    missing_wb = tmp_path / "NON_EXISTENT_WORKBOOK.xlsx"
    return data, storage, missing_wb


def make_app(data, storage, missing_wb):
    return create_app(data_dir=data, storage_dir=storage, workbook_path=missing_wb, watch=False)


# ------------------------------------------------------------------ 1. Independent DB without Excel
def test_platform_runs_and_persists_without_excel_workbook(isolated):
    data, storage, missing_wb = isolated
    assert not missing_wb.exists()

    app = make_app(data, storage, missing_wb)
    c = app.test_client()

    h = c.get("/api/health").get_json()
    assert h["status"] == "ok"
    assert h["editing"]["enabled"] is True
    assert h["editing"]["authorised"] is True
    assert h["editing"]["workbook"] is False
    assert h["editing"]["db_engine"] == "sqlite"

    db_info = c.get("/api/db/info").get_json()
    assert db_info["engine"] == "sqlite"
    assert db_info["total_entities"] > 0

    # Create RAC independently (no Excel!)
    r = c.post("/api/racs", json={"name": "RAC-IND-1", "total_u": 42})
    assert r.status_code == 201
    rac_id = r.get_json()["rac"]["id"]

    # Create Machine independently
    m = c.post("/api/machines", json={
        "rac_id": rac_id,
        "machine": {"machine_number": "M-IND-999", "hostname": "ind999.iitm", "u_model": "2U", "power_watts": 650},
        "person": {"name": "Dr. Independent", "email": "indep@iitm.ac.in", "mobile_no": "9998887776", "department": "CS"},
        "power": {"pdu_1": "PDU-IND-1"},
        "u_bottom": 5,
    })
    assert m.status_code == 201
    mid = m.get_json()["id"]

    # Edit Machine independently
    u = c.put(f"/api/twin/machine/{mid}", json={"machine": {"power_watts": 900}})
    assert u.status_code == 200 and u.get_json()["changed"] is True

    # Restart the app completely without Excel and verify persistence!
    app2 = make_app(data, storage, missing_wb)
    c2 = app2.test_client()
    det = c2.get(f"/api/twin/machine/{mid}").get_json()
    assert det is not None
    ent = c2.get(f"/api/entity/{mid}").get_json()
    assert ent["ref"]["display"] == "M-IND-999"
    assert ent["record"]["machine_number"] == "M-IND-999"
    assert float(ent["record"]["power_watts"]) == 900

    # Search by email, mobile, and name returns unmasked contact info + machine
    for q in ("indep@iitm.ac.in", "9998887776", "Dr. Independent"):
        sr = c2.get("/api/twin/search", query_string={"q": q}).get_json()
        assert len(sr["results"]) >= 1
        top = sr["results"][0]
        assert top["type"] == "PERSON"
        assert top["person"]["email"] == "indep@iitm.ac.in"
        assert top["person"]["mobile_no"] == "9998887776"
        assert any(mm["id"] == mid for mm in top["person"]["machines"])
        assert "[restricted]" not in str(top)

    # Delete machine and RAC cleanly
    assert c2.delete(f"/api/machines/{mid}").status_code == 200
    assert c2.delete(f"/api/racs/{rac_id}").status_code == 200


# ------------------------------------------------------------------ 2. Merged-cell inheritance
def test_merged_cell_inheritance_vertical_horizontal_rectangular():
    wb = Workbook()
    ws = wb.active
    ws.title = "RAC1"
    ws.append(["Person", "Email", "Machine", "Rack", "Notes"])
    ws.append(["Arun", "arun@example.com", "Machine A", "R1", "Shared"])
    ws.append([None, None, "Machine B", None, None])
    ws.append(["Bala", "bala@example.com", "Machine C", "R2", "Solo"])
    ws.merge_cells("A2:A3")   # vertical
    ws.merge_cells("B2:B3")   # vertical
    ws.merge_cells("D2:E3")   # rectangular (rows 2-3, cols D-E)

    headers, rows, merged = expand_worksheet_rows(ws)
    assert len(merged) == 3
    r1, r2, r3 = rows[0], rows[1], rows[2]

    # Row 3 inherits Person, Email, Rack, Notes from merged ranges
    assert r2["Person"] == "Arun"
    assert r2["Email"] == "arun@example.com"
    assert r2["Machine"] == "Machine B"
    assert r2["Rack"] == "R1"
    assert r2["Notes"] == "R1"  # top-left anchor of D2:E3 is D2 ("R1")

    # Values MUST NOT leak outside merged range to row 4 (Bala)
    assert r3["Person"] == "Bala"
    assert r3["Email"] == "bala@example.com"
    assert r3["Rack"] == "R2"
    assert r3["Notes"] == "Solo"


# ------------------------------------------------------------------ 3. Floor zone geometry & tile math
def test_zone_tile_calculations_rectangle_exact_prompt_example():
    # 40 ft x 30 ft = 1,200 sq ft -> 2 x 2 ft tiles = 300 tiles!
    w_m = 40.0 * zones_mod.FEET_TO_M
    l_m = 30.0 * zones_mod.FEET_TO_M
    pts = [[0, 0], [w_m, 0], [w_m, l_m], [0, l_m]]

    m2 = zones_mod.calculate_tiles(pts, 2.0, 2.0)
    assert abs(m2["area_sqft"] - 1200.0) < 0.2
    assert m2["full_tiles"] == 300
    assert m2["partial_tiles"] == 0
    assert m2["total_tiles"] == 300

    # 4 x 4 ft tiles: 40/4 = 10 cols, 30/4 = 7.5 rows -> 70 full + 10 partial = 80 physical tiles (75 theoretical)
    m4 = zones_mod.calculate_tiles(pts, 4.0, 4.0)
    assert m4["full_tiles"] == 70
    assert m4["partial_tiles"] == 10
    assert m4["total_tiles"] == 80
    assert m4["theoretical_tiles"] == 75.0

    # 3 x 3 ft tiles: 40/3 = 13.33, 30/3 = 10 -> 130 full + 10 partial = 140 total
    m3 = zones_mod.calculate_tiles(pts, 3.0, 3.0)
    assert m3["full_tiles"] == 130
    assert m3["partial_tiles"] == 10
    assert m3["total_tiles"] == 140


def test_zone_tile_calculations_irregular_polygon():
    # Right triangle: base 20 ft, height 20 ft -> area = 200 sq ft (50 theoretical 2x2 tiles)
    b = 20.0 * zones_mod.FEET_TO_M
    pts = [[0, 0], [b, 0], [0, b]]
    m = zones_mod.calculate_tiles(pts, 2.0, 2.0)
    assert abs(m["area_sqft"] - 200.0) < 0.2
    assert m["full_tiles"] == 45
    assert m["partial_tiles"] == 10
    assert m["total_tiles"] == 55


def test_shared_boundary_wall_deduplication():
    z1 = {"id": "ZONE001", "wall_visible": True, "points": [[0, 0], [4, 0], [4, 4], [0, 4]]}
    z2 = {"id": "ZONE002", "wall_visible": True, "points": [[4, 0], [8, 0], [8, 4], [4, 4]]}
    walls = zones_mod.deduplicate_walls([z1, z2])
    # Two adjacent rectangles: 4 + 4 = 8 edges minus 1 shared edge = 7 unique walls!
    assert len(walls) == 7


# ------------------------------------------------------------------ 4. Zone API CRUD, safety & persistence
def test_zone_crud_rename_resize_assign_delete_and_export(isolated):
    data, storage, missing_wb = isolated
    app = make_app(data, storage, missing_wb)
    c = app.test_client()

    racs_before = c.get("/api/health").get_json()["counts"]["RAC"]
    machines_before = c.get("/api/health").get_json()["counts"]["MACHINE"]

    # Create Zone 1 (40x30 ft)
    w_m = 40.0 * zones_mod.FEET_TO_M
    l_m = 30.0 * zones_mod.FEET_TO_M
    r = c.post("/api/twin/zones", json={
        "name": "Server Zone",
        "points": [[-w_m / 2, -l_m / 2], [w_m / 2, -l_m / 2], [w_m / 2, l_m / 2], [-w_m / 2, l_m / 2]],
        "tile_w_ft": 2.0,
        "tile_l_ft": 2.0,
    })
    assert r.status_code == 201
    z = r.get_json()["zone"]
    zid = z["id"]
    assert z["name"] == "Server Zone"
    assert z["metrics"]["full_tiles"] == 300

    # Rename keeps ID & geometry
    rn = c.patch(f"/api/twin/zones/{zid}", json={"name": "Primary Compute Zone"})
    assert rn.status_code == 200
    assert rn.get_json()["zone"]["id"] == zid
    assert rn.get_json()["zone"]["name"] == "Primary Compute Zone"
    assert rn.get_json()["zone"]["points"] == z["points"]

    # Resize updates actual geometry & tiles (20x20 ft = 100 tiles)
    rs = c.patch(f"/api/twin/zones/{zid}", json={"width_ft": 20, "length_ft": 20})
    assert rs.status_code == 200
    assert rs.get_json()["zone"]["metrics"]["total_tiles"] == 100

    # Verify included in scene & survives restart
    app2 = make_app(data, storage, missing_wb)
    c2 = app2.test_client()
    sc = c2.get("/api/twin/scene").get_json()
    assert len(sc["zones"]) == 1
    assert sc["zones"][0]["name"] == "Primary Compute Zone"
    assert len(sc["walls"]) == 4

    # 3D OBJ export succeeds with zones
    exp = c2.get("/api/twin/export?format=obj&scope=arena")
    assert exp.status_code == 200
    assert len(exp.data) > 500

    # Delete zone NEVER deletes RACs or machines
    dl = c2.delete(f"/api/twin/zones/{zid}")
    assert dl.status_code == 200
    h_after = c2.get("/api/health").get_json()["counts"]
    assert h_after["RAC"] == racs_before
    assert h_after["MACHINE"] == machines_before


# ------------------------------------------------------------------ 5. Reports (Excel & PDF)
def test_query_reports_excel_and_pdf(isolated):
    data, storage, missing_wb = isolated
    c = make_app(data, storage, missing_wb).test_client()
    spec = {"from": {"entity": "MACHINE"}, "select": [{"alias": "subject", "field": "machine_number"}, {"alias": "subject", "field": "power_watts"}]}

    rx = c.post("/api/query/report", json={"spec": spec, "format": "xlsx", "name": "Power Report"})
    assert rx.status_code == 200
    assert "spreadsheetml" in rx.content_type
    assert len(rx.data) > 1000

    rp = c.post("/api/query/report", json={"spec": spec, "format": "pdf", "name": "Power Report"})
    assert rp.status_code == 200
    assert rp.content_type == "application/pdf"
    assert rp.data[:4] == b"%PDF"


# ------------------------------------------------------------------ 6. DB Backup
def test_db_backup_endpoint(isolated):
    data, storage, missing_wb = isolated
    c = make_app(data, storage, missing_wb).test_client()
    b = c.post("/api/db/backup", json={})
    assert b.status_code == 200
    assert b.get_json()["status"] == "backed_up"
    assert Path(b.get_json()["path"]).exists()
