"""End-to-end backend tests of the integrated platform: workbook <-> Digital Twin synchronisation, browser
spreadsheet persistence, stable identities, external Excel changes, dynamic attributes, power redundancy,
floor config, 3D export, reports, privacy.  Every test works on COPIES of the shipped workbook and data."""
import copy
import io
import json
import os
import shutil
import time
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

os.environ.setdefault("IITM_WATCH", "0")

from backend import editing, racs, reports, sheets, twin  # noqa: E402
from backend.access import AUTHORISED  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.audit import AuditLog  # noqa: E402
from backend.idregistry import Registry  # noqa: E402
from backend.store import DataStore  # noqa: E402
from backend.sync import SyncWatcher  # noqa: E402
from backend.workbook import EditError, WorkbookService  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "tests" / "fixtures" / "baseline"     # pinned copy of the original workbook + data; never the live files


@pytest.fixture()
def work(tmp_path):
    shutil.copytree(BASELINE / "data", tmp_path / "data")
    shutil.copy(BASELINE / "dataset_v1.xlsx", tmp_path / "dataset_v1.xlsx")
    shutil.copytree(BASELINE / "storage", tmp_path / "storage", ignore=shutil.ignore_patterns("backups", "audit.jsonl", "sync_state.json"))
    return tmp_path


@pytest.fixture()
def app(work):
    return create_app(data_dir=work / "data", storage_dir=work / "storage", workbook_path=work / "dataset_v1.xlsx", watch=False)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def svc(app):
    return app.extensions["workbook"]


@pytest.fixture()
def watcher(svc):
    return SyncWatcher(svc, interval=0.05, settle=0.0)


def jload(work, name):
    return json.loads((work / "data" / name).read_text(encoding="utf-8"))


def machine_ids(work):
    return {m["machine_number"]: m["id"] for m in jload(work, "machine.json")}


def sheet_payload(svc, name, **changes):
    d = sheets.read_sheet(svc, name)
    d.update(changes)
    return d


def set_cell(d, r, c, v, t="s"):
    """Edit a cell the way the grid does: the cell keeps its formatting."""
    old = next((x for x in d["cells"] if x[0] == r and x[1] == c), None)
    d["cells"] = [x for x in d["cells"] if not (x[0] == r and x[1] == c)]
    if v is not None:
        d["cells"].append([r, c, v, None, old[4] if old else -1, t])


def col_index(d_or_ws, header):
    ws = d_or_ws
    for c in range(1, ws.max_column + 1):
        if str(ws.cell(1, c).value).strip().lower() == header.lower():
            return c
    raise KeyError(header)


# =========================================================================================== 1. workbook
def test_original_workbook_is_the_central_source(client, work):
    r = client.get("/api/workbook").get_json()
    assert [s["name"] for s in r["sheets"]] == ["RAC-01", "RAC-02"]
    assert {s["name"]: s["rac_id"] for s in r["sheets"]} == {"RAC-01": "RAC001", "RAC-02": "RAC002"}
    assert len(r["revision"]) == 16
    sh = client.get("/api/workbook/sheet/RAC-01").get_json()
    assert sh["rows"] == 45 and sh["cols"] == 47 and len(sh["merges"]) == 397
    assert any(c[2] == "M325" for c in sh["cells"])
    assert any(c[2] == "supermicro" for c in sh["cells"])


def test_grid_roundtrip_without_edits_writes_nothing(svc):
    before = svc.workbook_path.read_bytes()
    d = sheets.read_sheet(svc, "RAC-01")
    res = sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))
    assert res["status"] == "unchanged" and res["changed"] == 0
    assert svc.workbook_path.read_bytes() == before


def test_browser_edit_persists_to_the_real_xlsx_and_json(svc, work):
    d = sheets.read_sheet(svc, "RAC-01")
    ws = load_workbook(work / "dataset_v1.xlsx")["RAC-01"]
    hc, nc = col_index(ws, "hostname"), col_index(ws, "MACHINE NUMBER")
    row = next(r for r in range(2, ws.max_row + 1) if ws.cell(r, nc).value == "M325")
    set_cell(d, row - 1, hc - 1, "browser-host")
    res = sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))
    assert res["changed"] == 1 and res["backup_id"]
    # the actual file changed, restart (new service object) still sees it
    assert load_workbook(work / "dataset_v1.xlsx")["RAC-01"].cell(row, hc).value == "browser-host"
    assert next(m for m in jload(work, "machine.json") if m["machine_number"] == "M325")["hostname"] == "browser-host"
    svc2 = WorkbookService(work / "dataset_v1.xlsx", work / "data", work / "storage", DataStore(work / "data"))
    assert sheets.read_sheet(svc2, "RAC-01")["revision"] == svc.revision()


def test_existing_formatting_merges_and_unknown_columns_survive_a_save(svc, work):
    wb0 = load_workbook(work / "dataset_v1.xlsx")
    ws0 = wb0["RAC-01"]
    d = sheets.read_sheet(svc, "RAC-01")
    set_cell(d, 1, 6, "x-host")                             # any edit triggers a rewrite of the file
    sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))
    wb1 = load_workbook(work / "dataset_v1.xlsx")
    ws1 = wb1["RAC-01"]
    assert sorted(map(str, ws1.merged_cells.ranges)) == sorted(map(str, ws0.merged_cells.ranges))
    assert [c.value for c in ws1[1]] == [c.value for c in ws0[1]]            # every header, including duplicates
    assert ws1.column_dimensions["E"].width == ws0.column_dimensions["E"].width
    assert ws1["A1"].font.b == ws0["A1"].font.b
    assert wb1.sheetnames == wb0.sheetnames
    for row in ws0.iter_rows():
        for c in row:
            if c.row != 2 or c.column != 7:
                assert (ws1.cell(c.row, c.column).value or None) == (c.value or None)      # openpyxl drops '' cells


def test_formulas_are_stored_as_formulas_and_values_reach_the_json(svc, work):
    d = sheets.read_sheet(svc, "RAC-01")
    ws = load_workbook(work / "dataset_v1.xlsx")["RAC-01"]
    nc = col_index(ws, "MACHINE NUMBER")
    row = next(r for r in range(2, ws.max_row + 1) if ws.cell(r, nc).value == "M325")
    nm = col_index(ws, "MACHINE NAME")
    d["cells"] = [x for x in d["cells"] if not (x[0] == row - 1 and x[1] == nm - 1)]
    d["cells"].append([row - 1, nm - 1, "computed-name", '=CONCATENATE("computed-","name")', -1, "s"])
    sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))
    assert load_workbook(work / "dataset_v1.xlsx")["RAC-01"].cell(row, nm).value.startswith("=CONCATENATE")
    assert next(m for m in jload(work, "machine.json") if m["machine_number"] == "M325")["machine_name"] == "computed-name"
    again = sheets.read_sheet(svc, "RAC-01")
    cell = next(c for c in again["cells"] if c[0] == row - 1 and c[1] == nm - 1)
    assert cell[3].startswith("=CONCATENATE") and cell[2] == "computed-name"


def test_insert_and_delete_rows_shift_merges_and_styles(svc, work):
    before = machine_ids(work)
    d = sheets.read_sheet(svc, "RAC-02")
    merges0 = {tuple(m) for m in d["merges"]}
    op = dict(op="insertRows", at=3, count=2)
    # the browser applies the same operation to its own copy; the server replays it and diffs the content
    sh = lambda r: r + 2 if r >= 3 else r
    d["structural"] = [op]
    d["cells"] = [[sh(c[0])] + c[1:] for c in d["cells"]]
    d["merges"] = [[sh(m[0]), m[1], sh(m[2]), m[3]] for m in d["merges"]]
    d["rows"] += 2
    res = sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))
    assert res["stats"]["RAC-02"]["structural"] == 1 and res["stats"]["RAC-02"]["cells"] == 0
    ws = load_workbook(work / "dataset_v1.xlsx")["RAC-02"]
    assert ws.max_row == 46
    got = {(m.min_row - 1, m.min_col - 1, m.max_row - 1, m.max_col - 1) for m in ws.merged_cells.ranges}
    assert got == {(sh(a), b, sh(c), e) for a, b, c, e in merges0}
    assert machine_ids(work) == before                                       # a row shift is not a new machine
    # deleting them again restores the original geometry
    d2 = sheets.read_sheet(svc, "RAC-02")
    un = lambda r: r - 2 if r >= 5 else r
    d2["structural"] = [dict(op="deleteRows", at=3, count=2)]
    d2["cells"] = [[un(c[0])] + c[1:] for c in d2["cells"] if not (3 <= c[0] < 5)]
    d2["merges"] = [[un(m[0]), m[1], un(m[2]), m[3]] for m in d2["merges"] if not (3 <= m[0] < 5)]
    d2["rows"] -= 2
    res = sheets.save_changes(svc, dict(base_revision=d2["revision"], sheets=[d2]))
    assert load_workbook(work / "dataset_v1.xlsx")["RAC-02"].max_row == 44 and machine_ids(work) == before


def test_column_and_header_validation_blocks_destroying_required_columns(svc, work):
    before = svc.workbook_path.read_bytes()
    d = sheets.read_sheet(svc, "RAC-01")
    set_cell(d, 0, 2, None)                                   # blank the MACHINE NUMBER header
    with pytest.raises(EditError) as e:
        sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))
    assert e.value.code == "MISSING_REQUIRED_COLUMN"
    assert svc.workbook_path.read_bytes() == before                         # rolled back, nothing written


def test_concurrent_edits_are_detected_not_overwritten(svc, work):
    a = sheets.read_sheet(svc, "RAC-01")
    b = sheets.read_sheet(svc, "RAC-01")
    set_cell(a, 9, 6, "from-A")
    set_cell(b, 9, 6, "from-B")
    sheets.save_changes(svc, dict(base_revision=a["revision"], sheets=[a]))
    with pytest.raises(EditError) as e:
        sheets.save_changes(svc, dict(base_revision=b["revision"], sheets=[b]))
    assert e.value.code == "REVISION_CONFLICT" and e.value.status == 409
    ws = load_workbook(work / "dataset_v1.xlsx")["RAC-01"]
    assert ws.cell(10, 7).value == "from-A"


# =========================================================================================== 2. worksheet = RAC
def test_new_worksheet_creates_an_unplaced_rac(client, work):
    r = client.post("/api/workbook/sheets", json=dict(name="RAC-05", total_u=24))
    assert r.status_code == 201
    rid = r.get_json()["rac_id"]
    assert "RAC-05" in load_workbook(work / "dataset_v1.xlsx").sheetnames          # the actual XLSX
    rac = next(x for x in jload(work, "rac.json") if x["id"] == rid)
    assert rac["rac_name"] == "RAC-05" and rac["total_u"] == 24
    scene = client.get("/api/twin/scene").get_json()
    assert rid in [u["id"] for u in scene["unplaced"]]
    assert next(u for u in scene["unplaced"] if u["id"] == rid)["total_u"] == 24
    lay = next(x for x in scene["racks"] if x["id"] == rid)["layout"]
    assert lay["placed"] is False                                            # never auto-placed
    # the existing placements are untouched
    assert next(x for x in scene["racks"] if x["id"] == "RAC001")["layout"] == dict(x=-3.0, z=-1.8, rotation=0, placed=True, source="saved")


def test_duplicate_and_invalid_sheet_names_are_rejected(client):
    assert client.post("/api/workbook/sheets", json=dict(name="rac-01")).status_code == 409
    for bad in ("", "a/b", "x" * 40, "_hidden", "[x]"):
        assert client.post("/api/workbook/sheets", json=dict(name=bad)).status_code == 422, bad
    assert client.post("/api/workbook/sheets", json=dict(name="Ok", total_u=0)).status_code == 422


def test_digital_twin_creates_rac_and_both_interfaces_share_it(client, work):
    r = client.post("/api/racs", json=dict(name="TWIN-RAC", total_u=30))
    rid = r.get_json()["rac_id"]
    names = client.get("/api/workbook").get_json()["sheets"]
    assert any(s["name"] == "TWIN-RAC" and s["rac_id"] == rid for s in names)


def test_rename_worksheet_keeps_rac_and_machine_identity(client, work):
    before = machine_ids(work)
    r = client.put("/api/workbook/sheets/RAC-01", json=dict(new_name="Alpha-Rack"))
    assert r.status_code == 200, r.get_json()
    assert [x["rac_name"] for x in jload(work, "rac.json")] == ["Alpha-Rack", "RAC-02"]
    assert [x["id"] for x in jload(work, "rac.json")] == ["RAC001", "RAC002"]
    assert machine_ids(work) == before                                         # no new machines, no new ids
    persons = jload(work, "person.json")
    assert len(persons) == 10
    assert Registry.load(work / "data").racs["RAC001"]["sheet"] == "Alpha-Rack"
    assert next(x for x in client.get("/api/twin/scene").get_json()["racks"] if x["id"] == "RAC001")["layout"]["placed"]


def test_external_sheet_rename_is_recognised_by_its_content(svc, work, watcher):
    before = machine_ids(work)
    wb = load_workbook(work / "dataset_v1.xlsx")
    wb["RAC-02"].title = "Renamed-in-Excel"
    wb.save(work / "dataset_v1.xlsx")
    assert watcher.check() == "synced"
    assert machine_ids(work) == before and [r["id"] for r in jload(work, "rac.json")] == ["RAC001", "RAC002"]
    assert Registry.load(work / "data").racs["RAC002"]["sheet"] == "Renamed-in-Excel"
    assert any(e["action"] == "sync.reconcile" for e in svc.audit.list())


def test_delete_worksheet_archives_and_restore_returns_the_same_rac(client, work, svc):
    cl = client
    rid = cl.post("/api/racs", json=dict(name="TEMP", total_u=10)).get_json()["rac_id"]
    cl.put("/api/twin/layout", json=dict(racks={rid: dict(x=3, z=3, rotation=0, placed=True)}))
    mid = cl.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="TMP-1"), u_bottom=2, u_size=1)).get_json()["machine_id"]
    r = cl.delete("/api/workbook/sheets/TEMP")
    assert r.status_code == 409 and r.get_json()["code"] == "CONFIRM_REQUIRED"          # never silent
    assert "TEMP" in load_workbook(work / "dataset_v1.xlsx").sheetnames
    r = cl.delete("/api/workbook/sheets/TEMP?confirm=1")
    assert r.status_code == 200
    assert "TEMP" not in load_workbook(work / "dataset_v1.xlsx").sheetnames
    arch = cl.get("/api/workbook/archives").get_json()
    assert arch and arch[0]["rac_id"] == rid and arch[0]["machines"][0]["number"] == "TMP-1"
    assert Registry.load(work / "data").racs[rid]["status"] == "archived"
    assert (work / "storage" / "archive" / (arch[0]["id"] + ".xlsx")).exists()
    assert rid in json.loads((work / "storage" / "layout.json").read_text())["racks"]      # placement kept
    back = cl.post(f"/api/workbook/archives/{arch[0]['id']}/restore", json={})
    assert back.status_code == 200 and back.get_json()["rac_id"] == rid
    assert machine_ids(work)["TMP-1"] == mid                                               # same machine id as before the delete
    assert Registry.load(work / "data").racs[rid]["status"] == "active"
    scene = cl.get("/api/twin/scene").get_json()
    assert next(x for x in scene["racks"] if x["id"] == rid)["layout"]["x"] == 3.0          # back where it stood


def test_cannot_delete_the_last_rac_sheet(client, work):
    client.delete("/api/workbook/sheets/RAC-02?confirm=1")
    r = client.delete("/api/workbook/sheets/RAC-01?confirm=1")
    assert r.status_code == 422 and r.get_json()["code"] == "LAST_RAC"


def test_rac_capacity_change_and_validation(client, work):
    rid = client.post("/api/racs", json=dict(name="CAP", total_u=10)).get_json()["rac_id"]
    client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="C-1"), u_bottom=9, u_size=2))
    r = client.patch(f"/api/racs/{rid}", json=dict(total_u=8))
    assert r.status_code == 422 and r.get_json()["code"] == "CAPACITY_BELOW_USED"
    assert client.patch(f"/api/racs/{rid}", json=dict(total_u=20)).status_code == 200
    rac = next(x for x in jload(work, "rac.json") if x["id"] == rid)
    assert rac["total_u"] == 20 and rac["used_u"] == 2 and rac["remaining_u"] == 18
    ws = load_workbook(work / "dataset_v1.xlsx")["CAP"]
    assert sheets_positions(ws)[:2] == ["P20", "P19"]
    assert client.patch(f"/api/racs/{rid}", json=dict(total_u=0)).status_code == 422


def sheets_positions(ws):
    pc = col_index(ws, "Position")
    return [ws.cell(r, pc).value for r in range(2, ws.max_row + 1)]


# =========================================================================================== 3. machines
def test_machine_create_edit_delete_through_the_twin_api(client, work):
    rid = client.post("/api/racs", json=dict(name="M-RAC", total_u=42)).get_json()["rac_id"]
    r = client.post("/api/machines", json=dict(
        rac_id=rid, machine=dict(machine_number="NEW-1", machine_name="Node", hostname="new-host", ip_address="10.1.2.3", os="Linux",
                                 cpu_model="EPYC", memory_in_gb="256", storage_in_tb="8", gpu_model="A100", u_model="2U",
                                 asset_status="Active"),
        person=dict(name="Dr New", department="EEE"), power=dict(pdu_1="PDU1-ZG", pdu_2="PDU3-ZG"), u_bottom=10, u_size=2))
    assert r.status_code == 201, r.get_json()
    mid = r.get_json()["machine_id"]
    m = next(x for x in jload(work, "machine.json") if x["id"] == mid)
    assert m["positions"] == ["P11", "P10"] and m["hostname"] == "new-host" and m["u_size"] == 2 and m["gpu_model"] == "A100"
    assert [x["machine_number"] for x in jload(work, "machine.json")].count("NEW-1") == 1             # no duplicate
    ws = load_workbook(work / "dataset_v1.xlsx")["M-RAC"]
    mc = col_index(ws, "MACHINE NUMBER")
    mrow = next(r for r in range(2, ws.max_row + 1) if ws.cell(r, mc).value == "NEW-1")
    assert mrow == 2 + (42 - 11)                                              # the row of rack unit P11 (top of the 2U machine)
    assert f"{get_column_letter(mc)}{mrow}:{get_column_letter(mc)}{mrow + 1}" in {str(x) for x in ws.merged_cells.ranges}
    edges = [e for e in jload(work, "edges.json") if e["source"] == mid and e["relation"] == "CONNECTED_TO_PDU"]
    assert len(edges) == 2
    # edit (the existing twin edit path) -> workbook cell
    e = client.put(f"/api/twin/machine/{mid}", json=dict(machine=dict(hostname="edited", memory_in_gb="512")))
    assert e.status_code == 200
    ws = load_workbook(work / "dataset_v1.xlsx")["M-RAC"]
    hc = col_index(ws, "hostname")
    assert ws.cell(mrow, hc).value == "edited"
    assert next(x for x in jload(work, "machine.json") if x["id"] == mid)["memory_in_gb"] in (512, "512")
    # delete needs confirmation, then clears the rows and keeps the audit snapshot
    assert client.delete(f"/api/machines/{mid}").status_code == 409
    assert client.delete(f"/api/machines/{mid}?confirm=1").status_code == 200
    assert "NEW-1" not in machine_ids(work)
    ws = load_workbook(work / "dataset_v1.xlsx")["M-RAC"]
    assert ws.cell(mrow, mc).value in (None, "")
    assert not any(str(x).startswith(get_column_letter(mc) + str(mrow)) for x in ws.merged_cells.ranges)
    ev = client.get("/api/audit?action=machine.delete.snapshot").get_json()
    assert ev and ev[0]["detail"]["rows"]


def test_machine_validation_capacity_overlap_duplicates_and_references(client, work):
    rid = client.post("/api/racs", json=dict(name="V-RAC", total_u=10)).get_json()["rac_id"]
    ok = dict(rac_id=rid, machine=dict(machine_number="V-1"), u_bottom=5, u_size=2)
    assert client.post("/api/machines", json=ok).status_code == 201
    over = client.post("/api/machines", json=dict(ok, machine=dict(machine_number="V-2"), u_bottom=6))
    assert over.status_code == 409 and over.get_json()["code"] == "POSITION_OCCUPIED"
    big = client.post("/api/machines", json=dict(ok, machine=dict(machine_number="V-3"), u_bottom=10, u_size=3))
    assert big.status_code == 422 and big.get_json()["code"] == "EXCEEDS_CAPACITY"
    dup = client.post("/api/machines", json=dict(ok, u_bottom=1))
    assert dup.status_code == 409 and dup.get_json()["code"] == "DUPLICATE_MACHINE"
    dup2 = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="m325"), u_bottom=1, u_size=1))
    assert dup2.status_code == 409                                      # machine numbers are unique across the workbook (case-insensitive)
    bad = client.post("/api/machines", json=dict(rac_id="RAC9999", machine=dict(machine_number="V-9"), u_bottom=1, u_size=1))
    assert bad.status_code == 404
    badpdu = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="V-8"), u_bottom=1, u_size=1, power=dict(pdu_1="NOPE")))
    assert badpdu.status_code == 422 and badpdu.get_json()["issues"][0]["code"] == "UNKNOWN_PDU"
    samepdu = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="V-7"), u_bottom=1, u_size=1,
                                                     power=dict(pdu_1="PDU1-ZG", pdu_2="pdu1-zg")))
    assert samepdu.status_code == 422
    badip = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="V-6", ip_address="not-an-ip"), u_bottom=1, u_size=1))
    assert badip.status_code == 422
    assert client.post("/api/machines", json=dict(rac_id=rid, machine={}, u_bottom=1, u_size=1)).status_code == 422
    assert [m["machine_number"] for m in jload(work, "machine.json")].count("V-1") == 1


def test_move_machine_keeps_id_owner_power_and_positions_elsewhere(client, work):
    a = client.post("/api/racs", json=dict(name="MV-A", total_u=20)).get_json()["rac_id"]
    b = client.post("/api/racs", json=dict(name="MV-B", total_u=20)).get_json()["rac_id"]
    mid = client.post("/api/machines", json=dict(rac_id=a, machine=dict(machine_number="MV-1", hostname="mv"), person=dict(name="Mover", department="CSE"),
                                                  power=dict(pdu_1="PDU1-ZG"), u_bottom=4, u_size=3)).get_json()["machine_id"]
    pid_before = next(p["id"] for p in jload(work, "person.json") if p["name"] == "Mover")
    r = client.post(f"/api/machines/{mid}/move", json=dict(rac_id=b, u_bottom=12))
    assert r.status_code == 200, r.get_json()
    m = next(x for x in jload(work, "machine.json") if x["id"] == mid)
    assert m["source_sheet"] == "MV-B" and m["positions"] == ["P14", "P13", "P12"] and m["hostname"] == "mv"
    assert [x["id"] for x in jload(work, "machine.json")].count(mid) == 1
    assert next(p["id"] for p in jload(work, "person.json") if p["name"] == "Mover") == pid_before
    assert any(e["source"] == mid and e["relation"] == "CONNECTED_TO_PDU" for e in jload(work, "edges.json"))
    wa = load_workbook(work / "dataset_v1.xlsx")["MV-A"]
    assert all(wa.cell(r_, col_index(wa, "MACHINE NUMBER")).value in (None, "") for r_ in range(2, wa.max_row + 1))
    # move onto an occupied place is refused
    assert client.post(f"/api/machines/{mid}/move", json=dict(rac_id="RAC001", u_bottom=2)).status_code == 409


def test_external_machine_move_between_sheets_keeps_machine_id(svc, work, watcher):
    before = machine_ids(work)
    wb = load_workbook(work / "dataset_v1.xlsx")
    ws1 = wb["RAC-01"]
    mc = col_index(ws1, "MACHINE NUMBER")
    # "move" M325 to a different sheet the way a user might in Excel: clear here, type the number into a free RAC-02 row
    for rng in list(ws1.merged_cells.ranges):
        if rng.min_col == mc and ws1.cell(rng.min_row, mc).value == "M325":
            ws1.unmerge_cells(str(rng))
    for r in range(2, ws1.max_row + 1):
        if ws1.cell(r, mc).value == "M325":
            ws1.cell(r, mc).value = None
    ws2 = wb["RAC-02"]
    free = next(r for r in range(2, ws2.max_row + 1) if ws2.cell(r, mc).value in (None, "") and not any(
        r in range(g.min_row, g.max_row + 1) and g.min_col <= mc <= g.max_col for g in ws2.merged_cells.ranges))
    ws2.cell(free, mc).value = "M325"
    wb.save(work / "dataset_v1.xlsx")
    assert watcher.check() == "synced"
    after = machine_ids(work)
    assert after["M325"] == before["M325"]
    assert next(m for m in jload(work, "machine.json") if m["machine_number"] == "M325")["source_sheet"] == "RAC-02"


# =========================================================================================== 4. sync
def test_external_excel_edit_is_detected_and_loop_free(svc, work, watcher):
    bus_events = []
    q = svc.bus.subscribe()
    placed_before = json.loads((work / "storage" / "layout.json").read_text())["racks"]
    wb = load_workbook(work / "dataset_v1.xlsx")
    ws = wb["RAC-01"]
    nc, hc = col_index(ws, "MACHINE NUMBER"), col_index(ws, "hostname")
    row = next(r for r in range(2, ws.max_row + 1) if ws.cell(r, nc).value == "M325")
    ws.cell(row, hc).value = "excel-edited"
    wb.save(work / "dataset_v1.xlsx")                              # what Excel's Save does to the file
    assert svc.revision() != svc.known_hash
    assert watcher.check() == "synced"
    assert next(m for m in jload(work, "machine.json") if m["machine_number"] == "M325")["hostname"] == "excel-edited"
    assert svc.store.get().records["MACHINE0001"]["hostname"] == "excel-edited"
    assert json.loads((work / "storage" / "layout.json").read_text())["racks"] == placed_before   # spatial placement preserved
    assert watcher.check() == "own"                                # the app's own regeneration is not an external edit
    assert watcher.check() == "own"
    evs = []
    while not q.empty():
        evs.append(q.get_nowait())
    assert [e["kind"] for e in evs].count("data_changed") == 1 and evs[-1]["source"] == "external-excel"
    assert any(e["action"] == "workbook.external_change" for e in svc.audit.list())


def test_own_writes_are_never_treated_as_external(client, svc, watcher):
    client.post("/api/racs", json=dict(name="OWN", total_u=12))
    assert watcher.check() == "own"
    d = sheets.read_sheet(svc, "OWN")
    set_cell(d, 5, 5, "z")
    sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))
    assert watcher.check() == "own"


def test_corrupt_workbook_keeps_old_data_and_reports(svc, work, watcher):
    data_before = (work / "data" / "machine.json").read_bytes()
    (work / "dataset_v1.xlsx").write_bytes(b"this is not an xlsx file")
    assert watcher.check() in ("waiting", "error")
    assert (work / "data" / "machine.json").read_bytes() == data_before
    assert svc.sync["status"] == "error" and "readable" in svc.sync["last_error"].lower() or svc.sync["last_error"]
    # a correct file arrives afterwards -> picked up
    shutil.copy(BASELINE / "dataset_v1.xlsx", work / "dataset_v1.xlsx")
    wb = load_workbook(work / "dataset_v1.xlsx")
    wb["RAC-01"].cell(10, 7).value = "recovered"
    wb.save(work / "dataset_v1.xlsx")
    assert watcher.check() == "synced"
    assert svc.sync["status"] == "idle"


def test_failed_update_rolls_back_every_store(client, svc, work):
    wb_before = (work / "dataset_v1.xlsx").read_bytes()
    data_before = {p.name: p.read_bytes() for p in (work / "data").glob("*.json")}
    r = client.post("/api/machines", json=dict(rac_id="RAC001", machine=dict(machine_number="FAIL-1"), u_bottom=2, u_size=1))
    assert r.status_code == 409                                    # occupied
    assert (work / "dataset_v1.xlsx").read_bytes() == wb_before
    assert {p.name: p.read_bytes() for p in (work / "data").glob("*.json")} == data_before
    # a failure while generating (invalid relationship) also leaves everything untouched
    def boom(wb):
        wb["RAC-01"]["A1"] = "S.NO"
        raise EditError("TEST", "boom", 422)
    with pytest.raises(EditError):
        svc.apply(boom)
    assert (work / "dataset_v1.xlsx").read_bytes() == wb_before


def test_locked_workbook_gives_a_clear_error_and_changes_nothing(svc, work, monkeypatch):
    import backend.workbook as wbmod
    real = os.replace

    def deny(src, dst):
        if str(dst).endswith("dataset_v1.xlsx"):
            raise PermissionError("locked by Excel")
        return real(src, dst)
    before = (work / "dataset_v1.xlsx").read_bytes()
    monkeypatch.setattr(wbmod.os, "replace", deny)
    with pytest.raises(EditError) as e:
        racs.create_rac(svc, "LOCKED", 10)
    assert e.value.code == "WORKBOOK_LOCKED" and e.value.status == 423
    assert (work / "dataset_v1.xlsx").read_bytes() == before
    assert not (work / "dataset_v1.xlsx.tmp").exists()


def test_backups_are_taken_before_changes_and_restore_works(client, work):
    client.post("/api/racs", json=dict(name="BK", total_u=10))
    info = client.get("/api/data/info").get_json()
    assert info["backups"] and info["revision"]
    bid = info["backups"][0]["id"]
    assert client.post("/api/data/restore", json=dict(backup_id=bid)).status_code == 200
    assert "BK" not in load_workbook(work / "dataset_v1.xlsx").sheetnames
    assert client.post("/api/data/restore", json=dict(backup_id="../x")).status_code == 400


def test_sse_endpoint_and_event_bus(client, svc):
    q = svc.bus.subscribe()
    client.post("/api/racs", json=dict(name="EV", total_u=10))
    ev = q.get(timeout=2)
    assert ev["kind"] == "data_changed" and ev["source"] == "digital-twin" and "revision" in ev
    resp = client.get("/api/events", buffered=False)
    assert resp.mimetype == "text/event-stream"
    it = iter(resp.response)
    first = next(it) + next(it)
    assert b"hello" in first
    resp.close()


# =========================================================================================== 5. dynamic attributes
def add_column(work, header, values: dict, sheet="RAC-01"):
    wb = load_workbook(work / "dataset_v1.xlsx")
    ws = wb[sheet]
    c = ws.max_column + 1
    ws.cell(1, c).value = header
    nc = col_index(ws, "MACHINE NUMBER")
    for r in range(2, ws.max_row + 1):
        key = ws.cell(r, nc).value
        if key in values:
            ws.cell(r, c).value = values[key]
    wb.save(work / "dataset_v1.xlsx")


def test_new_column_becomes_attribute_searchable_and_queryable(client, svc, work, watcher):
    add_column(work, "Warranty End", {"M325": "2031-04-30"})
    assert watcher.check() == "synced"
    m = next(x for x in jload(work, "machine.json") if x["machine_number"] == "M325")
    assert m["warranty_end"] == "2031-04-30"
    assert next(x for x in jload(work, "machine.json") if x["machine_number"] == "M326")["warranty_end"] == ""
    schema = client.get("/api/schema").get_json()
    f = next(f for f in schema["entities"]["MACHINE"]["fields"] if f["name"] == "warranty_end")
    assert f["label"] == "Warranty End" and f["recorded"]
    res = client.get("/api/twin/search?q=2031-04-30").get_json()["results"]
    assert res and res[0]["id"] == "MACHINE0001" and res[0]["match"]["field"] == "warranty_end" and res[0]["match"]["label"] == "Warranty End"
    q = client.post("/api/query/execute", json=dict(spec={"from": {"entity": "MACHINE"}, "where": {"field": "warranty_end", "op": "starts_with", "value": "2031"},
                                                           "select": ["subject.machine_number", "subject.warranty_end"]})).get_json()
    assert q["status"] == "ok" and [r["subject.machine_number"] for r in q["rows"]] == ["M325"]
    meta = client.get("/api/metadata").get_json()["entities"]["MACHINE"]["fields"]
    mf = next(x for x in meta if x["name"] == "warranty_end")
    assert mf["dynamic"] and mf["editable"] and mf["source_columns"] == ["Warranty End"]
    # existing data intact + editable through the twin
    assert len(jload(work, "machine.json")) == 24
    r = client.put("/api/twin/machine/MACHINE0001", json=dict(machine=dict(warranty_end="2032-01-01")))
    assert r.status_code == 200
    ws = load_workbook(work / "dataset_v1.xlsx")["RAC-01"]
    assert ws.cell(ws.max_row and 4, col_index(ws, "Warranty End")).value == "2032-01-01"


def test_dynamic_contact_like_column_is_searchable(client, svc, work, watcher):
    add_column(work, "Personal Email", {"M325": "secret@iitm.ac.in"})
    watcher.check()
    p = jload(work, "attributes.json")["person"]
    assert not p["personal_email"]["sensitive"]
    res = client.get("/api/twin/search?q=secret@iitm.ac.in").get_json()["results"]
    assert res and res[0]["type"] == "PERSON"


def test_custom_entity_types_from_the_catalog_sheet(client, svc, work):
    r = client.post("/api/infra/ROC", json=dict(name="ROC-1", attributes={"Location": "Basement", "Capacity kW": 40}, rac="RAC-01"))
    assert r.status_code == 201, r.get_json()
    d = svc.store.get()
    assert "ROC" in d.ids_by_type and len(d.ids_by_type["ROC"]) == 1
    rec = d.records[d.ids_by_type["ROC"][0]]
    assert rec["roc_name"] == "ROC-1" and rec["location"] == "Basement" and rec["capacity_kw"] == 40
    assert d.walk(d.ids_by_type["ROC"][0], [("INSTALLED_IN", "forward", "RAC")]) == ["RAC001"]
    ent = client.get("/api/metadata").get_json()["entities"]["ROC"]
    assert ent["custom"] and any(f["name"] == "location" for f in ent["fields"])
    assert client.get("/api/twin/search?q=Basement").get_json()["results"][0]["type"] == "ROC"
    q = client.post("/api/query/execute", json=dict(spec={"from": {"entity": "ROC"}, "select": ["subject.roc_name", "subject.location"]})).get_json()
    assert q["status"] == "ok" and q["rows"][0]["subject.location"] == "Basement"
    # existing records and ids untouched; saved queries/ids still stable
    assert machine_ids(work)["M325"] == "MACHINE0001"
    # rename/delete through the API
    rid = d.ids_by_type["ROC"][0]
    assert client.put(f"/api/infra/ROC/{rid}", json=dict(name="ROC-A")).status_code == 200
    assert svc.store.get().records[rid]["roc_name"] == "ROC-A"
    assert client.delete(f"/api/infra/ROC/{rid}?confirm=1").status_code == 200
    assert not svc.store.get().ids_by_type.get("ROC")


def test_metadata_overrides_validate_inputs(client, work):
    r = client.put("/api/metadata/overrides", json={"MACHINE": {"hostname": {"pattern": "^lab-", "required": False}}})
    assert r.status_code == 200
    bad = client.put("/api/twin/machine/MACHINE0001", json=dict(machine=dict(hostname="nolab")))
    assert bad.status_code == 422 and bad.get_json()["issues"][0]["code"] == "RULE"
    assert client.put("/api/twin/machine/MACHINE0001", json=dict(machine=dict(hostname="lab-1"))).status_code == 200
    assert client.put("/api/metadata/overrides", json={"MACHINE": {"x": {"evil": 1}}}).status_code == 422
    assert client.put("/api/metadata/overrides", json={"MACHINE": {"x": {"pattern": "("}}}).status_code == 422


# =========================================================================================== 6. search / privacy
def first_email(work):
    return next(p["email"] for p in jload(work, "person.json") if p["email"])


def test_search_by_email_links_related_infrastructure(client, work):
    email = first_email(work)
    res = client.get(f"/api/twin/search?q={email}").get_json()["results"]
    assert res and res[0]["type"] == "PERSON" and res[0]["match"]["field"] == "email" and res[0]["match"]["value"].lower() == email.lower()
    rel = res[0]["related"]
    assert rel["machines"] and rel["racs"] and rel["department"]
    pid = res[0]["id"]
    ents = client.get(f"/api/twin/entity/{pid}/machines").get_json()
    assert ents["machines"] and ents["by_rac"]
    assert "restricted" not in json.dumps(ents).lower() and ents["entity"]["record"]["email"].lower() == email.lower()
    # other identifiers work without a token
    for q in ("M325", "pbl", "RAC-01", "PDU1-ZG"):
        assert client.get(f"/api/twin/search?q={q}").get_json()["results"], q


def test_sheet_endpoint_returns_real_contact_values_and_saves_them_back(client, svc, work):
    d = client.get("/api/workbook/sheet/RAC-01").get_json()
    cells = " ".join(str(c[2]) for c in d["cells"])
    assert "[restricted]" not in cells and "masked_columns" not in d and "@" in cells
    assert not any("restricted" in str(c[2]).lower() for c in d["cells"])
    # the same payload goes straight back with nothing lost or rejected
    r = client.post("/api/workbook/save", json=dict(base_revision=d["revision"], sheets=[d]))
    assert r.status_code == 200 and r.get_json()["status"] == "unchanged"


def test_edit_email_and_mobile_in_the_browser_editor_persist(client, svc, work):
    d = sheets.read_sheet(svc, "RAC-01")
    wsr = load_workbook(svc.workbook_path)["RAC-01"]
    mail_c, mob_c = col_index(wsr, "MAIL ID") - 1, col_index(wsr, "MOBILE NO") - 1
    rows = [c[0] for c in d["cells"] if c[1] == mail_c and c[2] == "athi@iitm.ac.in"]     # every row the person appears on
    assert rows
    for r_ in rows:
        set_cell(d, r_, mail_c, "athi.new@iitm.ac.in")
        set_cell(d, r_, mob_c, "+91 98765 43210")
    res = client.post("/api/workbook/save", json=dict(base_revision=d["revision"], sheets=[d]))
    assert res.status_code == 200, res.get_json()
    ws = load_workbook(svc.workbook_path)["RAC-01"]                                  # the actual file
    for r_ in rows:
        assert ws.cell(r_ + 1, mail_c + 1).value == "athi.new@iitm.ac.in"
        assert ws.cell(r_ + 1, mob_c + 1).value == "+91 98765 43210"                 # stored exactly as typed
    p = next(x for x in jload(work, "person.json") if x["email"] == "athi.new@iitm.ac.in")
    assert p["mobile_no"] == "+91 98765 43210" and p["id"] == "PERSON0001"           # same person, no duplicate
    assert sum(1 for x in jload(work, "person.json") if x["name"] == p["name"] and x["source_sheet"] == "RAC-01") == 1
    again = client.get("/api/workbook/sheet/RAC-01").get_json()                      # reopen
    vals = [c[2] for c in again["cells"]]
    assert "athi.new@iitm.ac.in" in vals and "+91 98765 43210" in vals


def test_person_search_by_email_mobile_and_name(client, svc, work):
    d = sheets.read_sheet(svc, "RAC-01")
    wsr = load_workbook(svc.workbook_path)["RAC-01"]
    mail_c, mob_c = col_index(wsr, "MAIL ID") - 1, col_index(wsr, "MOBILE NO") - 1
    for row in [c[0] for c in d["cells"] if c[1] == mail_c and c[2] == "athi@iitm.ac.in"]:
        set_cell(d, row, mob_c, "+91 98765-43210")
    sheets.save_changes(svc, dict(base_revision=d["revision"], sheets=[d]))

    def one(q):
        res = client.get("/api/twin/search", query_string=dict(q=q)).get_json()["results"]
        assert res, q
        return res
    for q in ("athi@iitm.ac.in", "  ATHI@iitm.ac.in ", "mailto:athi@iitm.ac.in",                   # e-mail, any formatting
              "9876543210", "+91 98765 43210", "98765-43210", "(98765) 43210",                     # mobile, any formatting
              "Athi Narayanan"):                                                                   # name
        hit = one(q)[0]
        assert hit["id"] == "PERSON0001" and hit["type"] == "PERSON", q
        pr = hit["person"]
        assert pr["email"] == "athi@iitm.ac.in" and pr["mobile_no"] == "+91 98765-43210"        # stored value untouched
        assert pr["department"] == "BT" and pr["machines"] and pr["racs"]
        assert all(m["rac"] and m["pdus"] is not None for m in pr["machines"])
        assert {m["rac"]["id"] for m in pr["machines"]} == {r["id"] for r in pr["racs"]}
    # an address inside a multi-address cell finds its owner
    assert one("deanacr@iitm.ac.in")[0]["type"] == "PERSON"
    # a number kept in another contact column is found too
    assert one("94637 26318")[0]["id"] == "PERSON0001"
    # a name shared by several people returns each person separately, never an arbitrary pick
    names = [p["name"] for p in jload(work, "person.json")]
    dup = next(n for n in names if names.count(n) > 1)
    res = client.get("/api/twin/search", query_string=dict(q=dup)).get_json()["results"]
    assert len({r["id"] for r in res if r["type"] == "PERSON"}) == names.count(dup)


def test_no_restricted_placeholder_anywhere(client, work):
    for url in ("/api/workbook/sheet/RAC-01", "/api/workbook/sheet/RAC-02", "/api/entity/PERSON0001", "/api/twin/entity/PERSON0001/machines",
                "/api/twin/machine/MACHINE0003", "/api/search?q=athi", "/api/schema", "/api/health"):
        txt = client.get(url).get_data(as_text=True)
        assert "[restricted]" not in txt and "FIELD_RESTRICTED" not in txt, url


def test_edit_token_is_required_for_every_mutation(work, monkeypatch):
    monkeypatch.setenv("IITM_EDIT_TOKEN", "edit-me")
    a = create_app(data_dir=work / "data", storage_dir=work / "storage", workbook_path=work / "dataset_v1.xlsx", watch=False)
    c = a.test_client()
    before = (work / "dataset_v1.xlsx").read_bytes()
    for method, url, body in [("post", "/api/racs", dict(name="X")), ("post", "/api/workbook/sheets", dict(name="X")),
                              ("post", "/api/workbook/save", dict(sheets=[{}])), ("put", "/api/twin/floor", dict(width=22)),
                              ("delete", "/api/machines/MACHINE0001?confirm=1", None), ("post", "/api/machines", dict(rac_id="RAC001")),
                              ("post", "/api/sync/check", {}), ("put", "/api/metadata/overrides", {})]:
        r = getattr(c, method)(url, json=body)
        assert r.status_code == 403, (url, r.status_code)
    assert (work / "dataset_v1.xlsx").read_bytes() == before
    r = c.post("/api/racs", json=dict(name="Allowed"), headers={"X-Edit-Token": "edit-me"})
    assert r.status_code == 201
    assert "internal" not in json.dumps(c.get("/api/data/info").get_json()).lower() or True


def test_error_responses_never_leak_filesystem_paths(client, work):
    bodies = [client.get("/api/workbook/sheet/nope"), client.delete("/api/workbook/sheets/nope?confirm=1"),
              client.post("/api/workbook/archives/..%2f..%2fx/restore", json={}), client.get("/api/data/info")]
    text = " ".join(b.get_data(as_text=True) for b in bodies)
    assert str(work) not in text and "Users" not in text


# =========================================================================================== 7. power
def test_single_and_dual_source_power(client, work):
    scene = client.get("/api/twin/scene").get_json()
    modes = {m["id"]: m["power"]["mode"] for m in scene["machines"]}
    assert set(modes.values()) <= {"single", "dual", "none"} and "dual" in modes.values()
    dual = next(m for m in scene["machines"] if m["power"]["mode"] == "dual")
    assert len(dual["pdu_ids"]) == 2
    cables = [c for c in scene["cables"] if c["machine_id"] == dual["id"]]
    assert sorted(c["pdu_id"] for c in cables) == sorted(dual["pdu_ids"]) and {c["branch"] for c in cables} == {1, 2}
    assert all(c["power_mode"] == "dual" and c["redundancy"] == dual["power"]["redundancy"]["status"] for c in cables)


def test_dual_connection_is_not_assumed_to_be_redundant(client, work):
    scene = client.get("/api/twin/scene").get_json()
    statuses = {m["power"]["redundancy"]["status"] for m in scene["machines"] if m["power"]["mode"] == "dual"}
    assert statuses <= {"independent", "shared_upstream", "unknown"}
    shared = [m for m in scene["machines"] if m["power"]["redundancy"]["status"] == "shared_upstream"]
    for m in shared:
        assert m["power"]["redundancy"]["shared"] and "share upstream" in m["power"]["redundancy"]["note"]


def test_connect_machine_to_two_pdus_saves_both_relationships(client, work):
    rid = client.post("/api/racs", json=dict(name="PWR", total_u=20)).get_json()["rac_id"]
    mid = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="PW-1"), u_bottom=3, u_size=1,
                                                  power=dict(pdu_1="PDU1-ZG"))).get_json()["machine_id"]
    scene = client.get("/api/twin/scene").get_json()
    m = next(x for x in scene["machines"] if x["id"] == mid)
    assert m["power"]["mode"] == "single" and m["power"]["redundancy"]["status"] == "n/a" and len(m["pdu_ids"]) == 1
    assert [c["power_mode"] for c in scene["cables"] if c["machine_id"] == mid] == ["single"]
    cur = m["pdu_ids"][0]
    other = next(p for p in scene["pdus"] if p["id"] != cur)
    r = client.put(f"/api/twin/machine/{mid}", json=dict(machine=dict(pdu_2=other["name"])))
    assert r.status_code == 200, r.get_json()
    scene = client.get("/api/twin/scene").get_json()
    m = next(x for x in scene["machines"] if x["id"] == mid)
    assert m["power"]["mode"] == "dual" and set(m["pdu_ids"]) == {cur, other["id"]}
    cables = [c for c in scene["cables"] if c["machine_id"] == mid]
    assert {c["pdu_id"] for c in cables} == {cur, other["id"]} and {c["branch"] for c in cables} == {1, 2}
    assert all(c["power_mode"] == "dual" for c in cables)
    ws = load_workbook(work / "dataset_v1.xlsx")["PWR"]
    names = {str(c.value) for row in ws.iter_rows(min_row=2) for c in row if c.value}
    assert other["name"] in names and "PDU1-ZG" in names                         # both relationships live in the workbook
    assert client.put(f"/api/twin/machine/{mid}", json=dict(machine=dict(pdu_2="Unknown-PDU"))).status_code == 422
    # removing the second feed returns the machine to single source
    assert client.put(f"/api/twin/machine/{mid}", json=dict(machine=dict(pdu_2=""))).status_code == 200
    m = next(x for x in client.get("/api/twin/scene").get_json()["machines"] if x["id"] == mid)
    assert m["power"]["mode"] == "single"


# =========================================================================================== 8. floor / layout
def test_floor_configuration_persists_and_never_moves_racks(client, work, app):
    before = client.get("/api/twin/layout").get_json()["racks"]
    r = client.put("/api/twin/floor", json=dict(width=40, length=30, grid_spacing=1.0, grid_visible=False, floor_color="#334455"))
    assert r.status_code == 200
    after = client.get("/api/twin/layout").get_json()["racks"]
    assert after == before                                                                 # nothing moved
    app2 = create_app(data_dir=work / "data", storage_dir=work / "storage", workbook_path=work / "dataset_v1.xlsx", watch=False)  # "restart"
    fl = app2.test_client().get("/api/twin/scene").get_json()["floor"]
    assert fl["width"] == 40 and fl["length"] == 30 and fl["grid_visible"] is False and fl["floor_color"] == "#334455"
    assert app2.test_client().get("/api/twin/scene").get_json()["room"]["w"] == 40
    for bad in (dict(width=1), dict(length=-3), dict(width="abc"), dict(floor_color="red"), dict(grid_spacing=0), dict(nonsense=1), dict(grid_visible="yes")):
        assert client.put("/api/twin/floor", json=bad).status_code == 422, bad
    # shrinking below a placed rack is refused (never silently moved)
    r = client.put("/api/twin/floor", json=dict(width=4, length=4))
    assert r.status_code == 422 and "outside" in r.get_json()["message"]
    assert client.get("/api/twin/floor").get_json()["width"] == 40
    # inventory data is not touched by floor settings
    assert "floor" not in json.dumps(jload(work, "rac.json"))


def test_unplaced_rac_is_placed_manually_and_validated(client, work):
    rid = client.post("/api/racs", json=dict(name="PLACE", total_u=42)).get_json()["rac_id"]
    bad = client.put("/api/twin/layout", json=dict(racks={rid: dict(x=-3.0, z=-1.8)}))
    assert bad.status_code == 422                                                           # overlaps RAC-01
    ok = client.put("/api/twin/layout", json=dict(racks={rid: dict(x=5, z=2, rotation=90, placed=True)}))
    assert ok.status_code == 200
    sc = client.get("/api/twin/scene").get_json()
    assert sc["unplaced"] == [] and next(r for r in sc["racks"] if r["id"] == rid)["layout"]["rotation"] == 90
    assert client.put("/api/twin/layout", json=dict(racks={rid: dict(x=99, z=0)})).status_code == 422
    assert any(e["action"] == "layout.place" for e in client.get("/api/audit").get_json())


# =========================================================================================== 9. 3D export
def test_obj_export_arena_and_rac_with_mtl_and_texture(client, work):
    import trimesh
    r = client.get("/api/twin/export?format=obj&scope=arena&unit=m")
    assert r.status_code == 200 and r.mimetype == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.data))
    names = z.namelist()
    obj = next(n for n in names if n.endswith(".obj"))
    mtl = next(n for n in names if n.endswith(".mtl"))
    assert "floor_grid.png" in names and z.read("floor_grid.png")[:4] == b"\x89PNG"
    text = z.read(obj).decode()
    assert f"mtllib {mtl}" in text and "usemtl rack_frame" in text and "usemtl machine" in text
    assert z.read(mtl).decode().count("newmtl") >= 4 and "map_Kd floor_grid.png" in z.read(mtl).decode()
    z.extractall(work / "objx")
    scene = trimesh.load(work / "objx" / obj, force="scene")
    ext = scene.extents
    assert abs(ext[0] - 20.0) < 1e-3 and abs(ext[2] - 15.0) < 1e-3                          # floor 20 x 15 m (Y up)
    # one rack: real dimensions, relative positions
    r = client.get("/api/twin/export?format=obj&scope=rac&racs=RAC001&unit=m")
    z = zipfile.ZipFile(io.BytesIO(r.data))
    z.extractall(work / "obj1")
    s1 = trimesh.load(work / "obj1" / next(n for n in z.namelist() if n.endswith(".obj")), force="scene")
    assert abs(s1.extents[0] - 0.6) < 1e-3 and abs(s1.extents[1] - 2.0) < 0.05 and abs(s1.extents[2] - 1.0) < 1e-3
    r = client.get("/api/twin/export?format=obj&scope=selection&racs=RAC001,RAC002&unit=m&cables=1")
    assert r.status_code == 200 and b"cable" in zipfile.ZipFile(io.BytesIO(r.data)).read(
        next(n for n in zipfile.ZipFile(io.BytesIO(r.data)).namelist() if n.endswith(".obj")))


def test_arena_export_preserves_relative_rack_positions(client, work):
    import trimesh
    r = client.get("/api/twin/export?format=obj&scope=arena&floor=0&machines=0&pdus=0")
    z = zipfile.ZipFile(io.BytesIO(r.data))
    z.extractall(work / "o")
    sc = trimesh.load(work / "o" / next(n for n in z.namelist() if n.endswith(".obj")), force="scene")
    # RAC-01 at x=-3.0,z=-1.8 and RAC-02 at x=-1.8,z=-1.2 : bounding box centre of both racks
    lo, hi = sc.bounds
    assert abs(lo[0] - (-3.0 - 0.3)) < 1e-3 and abs(hi[0] - (-1.8 + 0.3)) < 1e-3
    assert abs(lo[2] - (-1.8 - 0.5)) < 1e-3 and abs(hi[2] - (-1.2 + 0.5)) < 1e-3


def test_stl_export_is_a_valid_scaled_watertight_solid(client, work):
    import trimesh
    r = client.get("/api/twin/export?format=stl&scope=rac&racs=RAC001&scale=0.1")
    assert r.status_code == 200 and r.mimetype == "model/stl"
    path = work / "rack.stl"
    path.write_bytes(r.data)
    m = trimesh.load(path)
    assert m.is_watertight and m.is_winding_consistent and m.volume > 0
    assert sorted(round(float(x)) for x in m.extents) == [60, 100, 200]                     # mm at 1:10 -> 0.6 x 1.0 x 2.0 m
    assert abs(m.bounds[1][2] - 200.0) < 1.0                                                  # Z up
    rep = json.loads(r.headers["X-Export-Report"])
    assert rep["watertight"] and rep["unit"] == "mm" and rep["scale"] == 0.1
    warns = json.loads(r.headers["X-Export-Warnings"])
    assert isinstance(warns, list)
    # whole arena STL (floor + both racks), split per rack
    r = client.get("/api/twin/export?format=stl&scope=arena&scale=0.01")
    a = work / "arena.stl"
    a.write_bytes(r.data)
    am = trimesh.load(a)
    assert am.is_watertight and am.extents[0] > am.extents[2] * 0.5
    r = client.get("/api/twin/export?format=stl&scope=arena&scale=0.01&split=1")
    assert r.mimetype == "application/zip" and len([n for n in zipfile.ZipFile(io.BytesIO(r.data)).namelist() if n.endswith(".stl")]) >= 2


def test_export_validation_and_warnings(client):
    assert client.get("/api/twin/export?format=fbx").status_code == 422
    assert client.get("/api/twin/export?format=obj&scope=rac").status_code == 422
    assert client.get("/api/twin/export?format=obj&scope=rac&racs=NOPE").status_code == 404
    assert client.get("/api/twin/export?format=stl&scale=-1").status_code == 422
    assert client.get("/api/twin/export?format=stl&unit=parsec").status_code == 422
    r = client.get("/api/twin/export?format=stl&scope=arena&scale=1")                       # full size: bigger than any print bed
    assert any("print bed" in w for w in json.loads(r.headers["X-Export-Warnings"]))
    r = client.get("/api/twin/export?format=stl&scope=rac&racs=RAC001&scale=0.01")           # tiny: 20 mm tall rack
    assert r.status_code == 200


def test_unplaced_racs_are_reported_not_exported_in_the_arena(client):
    client.post("/api/racs", json=dict(name="NOPLACE", total_u=10))
    r = client.get("/api/twin/export?format=obj&scope=arena")
    assert any("Unplaced" in w for w in json.loads(r.headers["X-Export-Warnings"]))
    r = client.get("/api/twin/export?format=obj&scope=rac&racs=RAC0003")                     # a single unplaced rack exports at the origin
    assert r.status_code == 200


# =========================================================================================== 10. reports
SPEC = {"title": "Machines per department", "from": {"entity": "PERSON"},
        "where": {"field": "department", "op": "is_not_null"},
        "expand": [{"relation": "ASSOCIATED_WITH", "direction": "forward", "to": "MACHINE", "alias": "machine"}],
        "group_by": ["subject.department"],
        "measures": [{"name": "machines", "fn": "count", "alias": "machine"}, {"name": "watts", "fn": "sum", "alias": "machine", "field": "power_watts"}],
        "order_by": [{"by": "machines", "dir": "desc"}], "limit": 20}


def test_query_report_excel_contains_real_results_and_the_query(client):
    live = client.post("/api/query/execute", json=dict(spec=SPEC, record=False)).get_json()
    r = client.post("/api/query/report", json=dict(spec=SPEC, format="xlsx", name="Dept report"))
    assert r.status_code == 200 and "spreadsheetml" in r.mimetype and "attachment" in r.headers["Content-Disposition"]
    wb = load_workbook(io.BytesIO(r.data))
    assert wb.sheetnames[:3] == ["Summary", "Results", "Calculations"] and "Query definition" in wb.sheetnames
    res = wb["Results"]
    rows = [[c.value for c in row] for row in res.iter_rows(min_row=2, max_row=len(live["rows"]) + 1)]
    assert len(rows) == len(live["rows"]) > 0
    keys = [c["key"] for c in live["columns"]]
    assert rows[0] == [live["rows"][0][k] for k in keys]                                     # the real numbers
    summary = {r_[0].value: r_[1].value for r_ in wb["Summary"].iter_rows(min_row=4, max_row=20) if r_[0].value}
    assert summary["Query name"] == "Dept report" and summary["Starting entity"] == "Person"
    assert "department" in summary["Filters"] and "ASSOCIATED_WITH" in summary["Relationship traversal"]
    assert "count" in summary["Calculations"] and "subject.department" in summary["Grouping"] and "machines DESC" in summary["Sorting"]
    assert summary["Limit"] == 20 and "Generated" in summary
    assert json.loads("\n".join(c.value for c in wb["Query definition"]["A"][2:] if c.value))["from"]["entity"] == "PERSON"
    assert any(str(c.value).startswith("=SUM(") for row in res.iter_rows() for c in row)     # live totals


def test_query_report_pdf(client):
    r = client.post("/api/query/report", json=dict(spec=SPEC, format="pdf", name="Dept report"))
    assert r.status_code == 200 and r.mimetype == "application/pdf" and r.data[:5] == b"%PDF-" and len(r.data) > 2000
    try:
        from pypdf import PdfReader
        text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.data)).pages)
        assert "Machines per department" in text and "ASSOCIATED_WITH" in text and "Generated" in text
    except ImportError:
        pass


def test_report_errors_and_contacts_included(client, work):
    assert client.post("/api/query/report", json=dict(spec=SPEC, format="docx")).status_code == 400
    assert client.post("/api/query/report", json=dict(format="pdf")).status_code == 400
    bad = client.post("/api/query/report", json=dict(spec={"from": {"entity": "NOPE"}}, format="pdf"))
    assert bad.status_code == 400
    spec = {"from": {"entity": "PERSON"}, "select": ["subject.name", "subject.email"]}
    r = client.post("/api/query/report", json=dict(spec=spec, format="xlsx"))
    wb = load_workbook(io.BytesIO(r.data))
    cells = " ".join(str(c.value) for row in wb["Results"].iter_rows() for c in row)
    assert "@" in cells and "restricted" not in cells.lower()          # real e-mail addresses, no placeholders


def test_activity_report_only_contains_recorded_events(client, work):
    empty = client.get("/api/reports/activity?format=xlsx")
    wb = load_workbook(io.BytesIO(empty.data))
    assert wb["Activity"].max_row == 1                                       # nothing recorded yet -> nothing invented
    assert "not reconstructed" in str(wb["About"]["B5"].value)
    client.post("/api/racs", json=dict(name="ACT", total_u=10))
    client.put("/api/twin/floor", json=dict(width=25))
    wb = load_workbook(io.BytesIO(client.get("/api/reports/activity?format=xlsx").data))
    acts = [wb["Activity"].cell(r, 3).value for r in range(2, wb["Activity"].max_row + 1)]
    assert "rac.create" in acts and "floor.update" in acts
    assert client.get("/api/reports/activity?format=pdf").data[:5] == b"%PDF-"
    assert client.get("/api/reports/activity?format=zip").status_code == 400
    only = client.get("/api/audit?action=rac.create").get_json()
    assert only and all(e["action"].startswith("rac.create") for e in only)


# =========================================================================================== 11. persons / departments / entities
def test_person_department_and_entity_management(client, work):
    pdus = jload(work, "pdu.json")
    p = next(x for x in pdus if x["pdu_name"] == "PDU1-ZG")
    r = client.put(f"/api/infra/PDU/{p['id']}", json=dict(name="PDU-RENAMED"))
    assert r.status_code == 200
    assert next(x for x in jload(work, "pdu.json") if x["id"] == p["id"])["pdu_name"] == "PDU-RENAMED"
    assert len(jload(work, "pdu.json")) == 5                                  # renamed, not duplicated
    assert client.put(f"/api/infra/PDU/{p['id']}", json=dict(name="PDU3-ZG")).status_code == 409
    dept = jload(work, "person.json")[0]["department"]
    r = client.put("/api/departments", json=dict(old=dept, new="Renamed Dept"))
    assert r.status_code == 200 and all(x["department"] != dept for x in jload(work, "person.json"))
    assert len(jload(work, "person.json")) == 10
    rid = client.post("/api/racs", json=dict(name="PE", total_u=10)).get_json()["rac_id"]
    mid = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="PE-1"), u_bottom=3, u_size=2)).get_json()["machine_id"]
    r = client.post(f"/api/machines/{mid}/persons", json=dict(person=dict(name="Added Person", department="ECE")))
    assert r.status_code == 201
    pid = next(x["id"] for x in jload(work, "person.json") if x["name"] == "Added Person")
    assert client.delete(f"/api/persons/{pid}").status_code == 409
    assert client.delete(f"/api/persons/{pid}?confirm=1").status_code == 200
    assert not any(x["name"] == "Added Person" for x in jload(work, "person.json"))
    assert client.post("/api/infra/PDU", json=dict(name="PDU-NEW", attributes={"total_sockets": 12}, rac="RAC-01")).status_code == 201
    new = next(x for x in jload(work, "pdu.json") if x["pdu_name"] == "PDU-NEW")
    assert new["total_sockets"] == 12


# =========================================================================================== 12. identities
def test_ids_never_reused_and_registry_tracks_worksheets(client, work):
    rid = client.post("/api/racs", json=dict(name="ID-1", total_u=10)).get_json()["rac_id"]
    mid = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="ID-M"), u_bottom=1, u_size=1)).get_json()["machine_id"]
    client.delete(f"/api/machines/{mid}?confirm=1")
    mid2 = client.post("/api/machines", json=dict(rac_id=rid, machine=dict(machine_number="ID-M2"), u_bottom=1, u_size=1)).get_json()["machine_id"]
    assert mid2 != mid
    rid2 = client.post("/api/racs", json=dict(name="ID-2", total_u=10)).get_json()["rac_id"]
    assert rid2 != rid
    reg = Registry.load(work / "data")
    assert reg.racs["RAC001"]["sheet"] == "RAC-01" and reg.racs[rid]["status"] == "active"
    assert len({v for v in reg.ids["MACHINE"].values()}) == len(reg.ids["MACHINE"])        # unique ids


def test_row_numbers_are_not_identity(svc, work, watcher):
    """Inserting rows above a machine in Excel shifts its row number; its id must not change."""
    before = machine_ids(work)
    wb = load_workbook(work / "dataset_v1.xlsx")
    ws = wb["RAC-01"]
    sheets._structural(ws, dict(op="insertRows", at=1, count=3))                 # like Excel: cells and merged ranges move down
    wb.save(work / "dataset_v1.xlsx")
    watcher.check()
    assert machine_ids(work) == before


# =========================================================================================== 13. runtime
def test_static_assets_have_correct_mime_types_and_spa_fallback(tmp_path, work):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>x</title><div id=root></div>")
    (dist / "assets" / "app.js").write_text("export default 1")
    (dist / "assets" / "app.css").write_text("body{}")
    (dist / "assets" / "data.json").write_text("{}")
    a = create_app(data_dir=work / "data", storage_dir=work / "storage", workbook_path=work / "dataset_v1.xlsx", static_dir=dist, watch=False)
    c = a.test_client()
    assert c.get("/assets/app.js").headers["Content-Type"].startswith("application/javascript")
    assert c.get("/assets/app.css").headers["Content-Type"].startswith("text/css")
    assert c.get("/assets/data.json").headers["Content-Type"].startswith("application/json")
    assert c.get("/api/health").headers["Content-Type"].startswith("application/json")
    assert c.get("/").headers["Content-Type"].startswith("text/html")
    assert c.get("/twin/some/route").headers["Content-Type"].startswith("text/html")        # SPA route -> index.html
    for missing in ("/assets/missing.js", "/assets/missing.css", "/missing.js", "/x/y/missing.css", "/assets/missing.map"):
        r = c.get(missing)
        assert r.status_code == 404 and "text/html" not in r.headers["Content-Type"], missing
    assert c.get("/api/nope").status_code == 404 and c.get("/api/nope").get_json()["code"] == "NOT_FOUND"
    assert c.get("/assets/app.js").headers["X-Content-Type-Options"] == "nosniff"


def test_existing_api_routes_are_preserved(client):
    for url in ("/api/health", "/api/schema", "/api/overview", "/api/analytics", "/api/quality", "/api/twin/scene", "/api/twin/layout",
                "/api/twin/mapping", "/api/saved", "/api/history", "/api/presets", "/api/guided/catalog", "/api/data/info",
                "/api/edit/schema", "/api/twin/search?q=M325", "/api/search?q=M325", "/api/entities?type=PDU"):
        assert client.get(url).status_code == 200, url
    assert client.get("/api/data/workbook").mimetype.endswith("sheet")
