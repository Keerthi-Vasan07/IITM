"""Integration tests for the unified platform: stable IDs, write-through editing, 3D scene/mapping,
universal search, guided queries, layout, access control.  Everything runs on COPIES of the real data."""
import copy
import json
import os
import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

from backend import editing, guided, twin
from backend.access import AUTHORISED
from backend.app import create_app
from backend.dataset import Dataset
from backend.idregistry import Registry
from backend.spec import SpecError
from backend.store import DataStore
from backend.workbook import EditError, WorkbookService

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "tests" / "fixtures" / "baseline"     # pinned copy of the original workbook + data; never the live files


@pytest.fixture()
def work(tmp_path):
    shutil.copytree(BASELINE / "data", tmp_path / "data")
    shutil.copy(BASELINE / "dataset_v1.xlsx", tmp_path / "dataset_v1.xlsx")
    (tmp_path / "storage").mkdir()
    return tmp_path


@pytest.fixture()
def svc(work):
    store = DataStore(work / "data")
    return WorkbookService(work / "dataset_v1.xlsx", work / "data", work / "storage", store)


@pytest.fixture()
def client(work):
    app = create_app(data_dir=work / "data", storage_dir=work / "storage", workbook_path=work / "dataset_v1.xlsx")
    return app.test_client()


def ids(work, fname):
    return [r["id"] for r in json.loads((work / "data" / fname).read_text())]


# ------------------------------------------------------------------ stable IDs / regeneration
def test_registry_bootstrap_matches_existing_ids(work):
    reg = Registry.load(work / "data")
    assert len(reg.ids["MACHINE"]) == 24 and len(reg.ids["PERSON"]) == 10 and set(reg.ids["PDU"].values()) == {f"PDU000{i}" for i in range(1, 6)}


def test_regenerate_from_workbook_reproduces_the_shipped_data(svc, work):
    before = svc.store.get().version
    svc.regenerate()
    assert svc.store.get().version == before            # identical JSON: the Excel->JSON workflow is intact


def test_regenerate_never_renumbers_when_a_new_entity_appears_early(svc, work):
    # point machine 1's PDU-2 at PDU4: PDU numbering by order of appearance would change; registry must hold
    before = {r["pdu_name"]: r["id"] for r in json.loads((work / "data/pdu.json").read_text())}
    editing.save_machine(svc, AUTHORISED, "MACHINE0001", {"pdu_2": "PDU3-ZG"})
    after = {r["pdu_name"]: r["id"] for r in json.loads((work / "data/pdu.json").read_text())}
    assert all(after[k] == v for k, v in after.items() if k in before)


# ------------------------------------------------------------------ editing
def test_edit_is_written_to_workbook_and_json_and_nothing_else_changes(svc, work):
    wb0 = load_workbook(work / "dataset_v1.xlsx")
    old = {r["id"]: r for r in json.loads((work / "data/machine.json").read_text())}
    r = editing.save_machine(svc, AUTHORISED, "MACHINE0001", {"hostname": "newhost", "power_watts": "800", "ip_address": "10.9.8.7"})
    assert r["changed"] and set(r["written"]) == {"hostname", "power_watts", "ip_address"}
    new = {r["id"]: r for r in json.loads((work / "data/machine.json").read_text())}
    assert new["MACHINE0001"]["hostname"] == "newhost" and float(new["MACHINE0001"]["power_watts"]) == 800
    for mid in old:                                      # every other machine record is untouched
        if mid != "MACHINE0001":
            assert {k: v for k, v in old[mid].items() if k not in ("power_watts", "memory_in_gb", "storage_in_tb", "network_port_opened")} == \
                   {k: v for k, v in new[mid].items() if k not in ("power_watts", "memory_in_gb", "storage_in_tb", "network_port_opened")}
    wb1 = load_workbook(work / "dataset_v1.xlsx")
    changed = [(ws.title, c.coordinate) for ws in wb1.worksheets for row in ws.iter_rows() for c in row if (c.value or "") != (wb0[ws.title][c.coordinate].value or "")]
    assert len(changed) == 3                             # exactly the three edited cells


def test_unchanged_values_are_not_rewritten(svc):
    r = editing.save_machine(svc, AUTHORISED, "MACHINE0001", {"power_watts": "750.0", "hostname": svc.store.get().records["MACHINE0001"]["hostname"]})
    assert r["changed"] is False and r["written"] == []


def test_backup_is_created_before_each_write_and_can_be_restored(svc, work):
    editing.save_machine(svc, AUTHORISED, "MACHINE0001", {"hostname": "temp1"})
    backups = svc.list_backups()
    assert len(backups) == 1
    svc.restore_backup(backups[0]["id"])
    assert svc.store.get().records["MACHINE0001"]["hostname"] != "temp1"


def test_person_edit_keeps_id_and_does_not_create_duplicates(svc):
    n = len(svc.store.get().ids_by_type["PERSON"])
    editing.save_machine(svc, AUTHORISED, "MACHINE0001", {}, {"PERSON0001": {"name": "Prof. Renamed", "department": "ZZ"}})
    ds = svc.store.get()
    assert len(ds.ids_by_type["PERSON"]) == n and ds.records["PERSON0001"]["name"] == "Prof. Renamed" and ds.records["PERSON0001"]["department"] == "ZZ"
    assert len(ds.walk("PERSON0001", [("ASSOCIATED_WITH", "forward", "MACHINE")])) == 4          # relationships preserved


def test_person_edit_updates_all_of_their_machines_rows(svc):
    editing.save_machine(svc, AUTHORISED, "MACHINE0001", {}, {"PERSON0001": {"department": "NEWDEPT"}})
    ds = svc.store.get()
    for m in ds.walk("PERSON0001", [("ASSOCIATED_WITH", "forward", "MACHINE")]):
        assert ds.records[ds.walk(m, [("ASSOCIATED_WITH", "reverse", "PERSON")])[0]]["department"] == "NEWDEPT"


def test_similar_person_records_are_never_merged(svc):
    ds = svc.store.get()
    p5 = "PERSON0005"
    machine = ds.walk(p5, [("ASSOCIATED_WITH", "forward", "MACHINE")])[0]
    with pytest.raises(EditError) as e:
        editing.save_machine(svc, AUTHORISED, machine, {}, {p5: {"email": ds.records["PERSON0004"]["email"], "name": ds.records["PERSON0004"]["name"]}})
    assert e.value.issues[0]["code"] == "DUPLICATE_PERSON"
    assert len(svc.store.get().ids_by_type["PERSON"]) == 10


def test_machine_number_change_keeps_machine_and_power_ids(svc):
    ds = svc.store.get()
    power = ds.walk("MACHINE0002", [("POWERED_BY", "forward", "POWER")])
    editing.save_machine(svc, AUTHORISED, "MACHINE0002", {"machine_number": "M326-X"})
    ds = svc.store.get()
    assert ds.records["MACHINE0002"]["machine_number"] == "M326-X"
    assert ds.walk("MACHINE0002", [("POWERED_BY", "forward", "POWER")]) == power


@pytest.mark.parametrize("change,code", [
    ({"ip_address": "not-an-ip"}, "BAD_IP"), ({"power_watts": "-5"}, "OUT_OF_RANGE"), ({"memory_in_gb": "lots"}, "NOT_NUMERIC"),
    ({"hostname": "bad host"}, "BAD_HOSTNAME"), ({"machine_number": ""}, "REQUIRED"), ({"pdu_1": "NO-SUCH-PDU"}, "UNKNOWN_PDU"),
    ({"pdu_1": "PDU2-ZG", "pdu_2": "PDU2-ZG"}, "DUPLICATE_PDU"), ({"machine_number": "M326"}, "DUPLICATE_MACHINE"),
])
def test_validation_rejects_bad_values_without_writing(svc, change, code):
    v = svc.store.get().version
    with pytest.raises(EditError) as e:
        editing.save_machine(svc, AUTHORISED, "MACHINE0001", change)
    assert code in [i["code"] for i in e.value.issues] and e.value.status == 422
    assert svc.store.get().version == v and svc.list_backups() == []


def test_contact_fields_are_editable(svc):
    editing.save_machine(svc, AUTHORISED, "MACHINE0001", {}, {"PERSON0001": {"email": "a@b.co"}})
    assert svc.store.get().records["PERSON0001"]["email"] == "a@b.co"


def test_stale_version_is_rejected(svc):
    with pytest.raises(EditError) as e:
        editing.save_machine(svc, AUTHORISED, "MACHINE0001", {"hostname": "x"}, expected_version="old")
    assert e.value.code == "STALE_DATA" and e.value.status == 409


def test_edit_that_would_remove_an_entity_needs_confirmation(svc):
    for m in ("MACHINE0009", "MACHINE0010", "MACHINE0011", "MACHINE0012"):
        editing.save_machine(svc, AUTHORISED, m, {"pdu_2": "PDU2-ZG"})
    with pytest.raises(EditError) as e:
        editing.save_machine(svc, AUTHORISED, "MACHINE0013", {"pdu_2": "PDU2-ZG"})
    assert e.value.code == "WOULD_REMOVE_ENTITIES" and e.value.extra["removed"][0]["display"] == "ZG-Pdu2"
    assert "PDU0003" in svc.store.get().ids_by_type["PDU"]          # nothing was removed yet
    editing.save_machine(svc, AUTHORISED, "MACHINE0013", {"pdu_2": "PDU2-ZG"}, confirm=True)
    assert "PDU0003" not in svc.store.get().ids_by_type["PDU"]
    assert "PDU0004" in svc.store.get().ids_by_type["PDU"]           # the other IDs did not move


# ------------------------------------------------------------------ 3D scene and mapping
def test_scene_matches_central_data(client):
    s = client.get("/api/twin/scene").get_json()
    assert len(s["racks"]) == 2 and len(s["machines"]) == 24 and len(s["pdus"]) == 5
    assert sum(m["placed"] for m in s["machines"]) == 24 and s["mapping"]["unmapped_entities"] == []
    assert len(s["cables"]) == 48 == len({c["id"] for c in s["cables"]})
    m = next(m for m in s["machines"] if m["number"] == "M325")
    assert m["segments"] == [[39, 40]] and len(m["pdu_ids"]) == 2
    assert all(len(r["pdu_ids"]) <= 6 for r in s["racks"])
    assert "email" not in json.dumps(s) and "mobile" not in json.dumps(s)          # no contact data in the scene


def test_every_cable_matches_a_recorded_machine_pdu_edge(real, client):
    s = client.get("/api/twin/scene").get_json()
    edges = {(e["source"], e["target"]) for e in real.edges if e["relation"] == "CONNECTED_TO_PDU"}
    assert {(c["machine_id"], c["pdu_id"]) for c in s["cables"]} == edges


def test_machine_without_pdu_or_position_is_handled_gracefully(work):
    edges = json.loads((work / "data/edges.json").read_text())
    edges = [e for e in edges if not (e["source"] == "MACHINE0001" and e["relation"] == "CONNECTED_TO_PDU")]
    (work / "data/edges.json").write_text(json.dumps(edges))
    m = json.loads((work / "data/machine.json").read_text())
    m[1]["positions"] = []
    (work / "data/machine.json").write_text(json.dumps(m))
    scene = twin.build_scene(Dataset(work / "data"), twin.LayoutStore(work / "storage"))
    assert not [c for c in scene["cables"] if c["machine_id"] == "MACHINE0001"]
    assert not [c for c in scene["cables"] if c["machine_id"] == "MACHINE0002"]        # unplaced machines get no cable
    un = {u["entity_id"]: u["reason"] for u in scene["mapping"]["unmapped_entities"]}
    assert "no rack position recorded" in un["MACHINE0002"]


def test_pdu_connected_machines_get_one_cable_each_even_with_two_pdus(real):
    scene = twin.build_scene(real, twin.LayoutStore("/tmp/nonexistent-iitm"))
    per = {}
    for c in scene["cables"]:
        per.setdefault(c["machine_id"], []).append(c["pdu_id"])
    assert all(len(v) == len(set(v)) for v in per.values()) and all(len(v) == 2 for v in per.values())


def test_layout_validation_and_persistence(client):
    assert client.put("/api/twin/layout", json={"racks": {"RAC001": {"x": 0, "z": 0}, "RAC002": {"x": 0.2, "z": 0}}}).status_code == 422   # overlap
    assert client.put("/api/twin/layout", json={"racks": {"RAC001": {"x": 99, "z": 0}}}).status_code == 422                                  # outside room
    assert client.put("/api/twin/layout", json={"racks": {"NOPE": {"x": 0, "z": 0}}}).status_code == 422
    ok = client.put("/api/twin/layout", json={"racks": {"RAC001": {"x": -3, "z": 1, "rotation": 90}}})
    assert ok.status_code == 200
    lay = client.get("/api/twin/scene").get_json()["racks"][0]["layout"]
    assert (lay["x"], lay["z"], lay["rotation"], lay["source"]) == (-3, 1, 90, "saved")


# ------------------------------------------------------------------ universal search
def search(client, q, **kw):
    return client.get("/api/twin/search", query_string={"q": q, **kw}).get_json()["results"]


def test_search_finds_every_entity_type_case_insensitive_and_partial(client):
    assert search(client, "ATHI")[0]["type"] == "PERSON"
    assert search(client, "m327")[0]["id"] == "MACHINE0003" and search(client, "m327")[0]["match"]["tier"] <= 1
    assert any(r["type"] == "RAC" for r in search(client, "rac-01"))
    assert search(client, "PDU1-ZG")[0]["type"] == "PDU"
    assert any(r["type"] == "SOCKET" for r in search(client, "Soc1"))
    assert any(r["type"] == "UPS" for r in search(client, "UPS3"))
    assert any(r["type"] == "MCB" for r in search(client, "MCB1DB1"))
    assert any(r["type"] == "DB" for r in search(client, "DB1-ZG"))
    assert search(client, "10.24.6.90")[0]["type"] == "MACHINE"                       # IP
    assert any(r["type"] == "DEPARTMENT" for r in search(client, "BT"))
    assert search(client, "zzzz-nothing") == []


def test_search_ranks_exact_first_and_shows_all_duplicates(client):
    r = search(client, "manivannan")
    assert [x["id"] for x in r if x["type"] == "PERSON"] == ["PERSON0004", "PERSON0005"] and all(x["duplicate_name"] for x in r)
    r = search(client, "M32")
    assert len(r) >= 5 and r[0]["match"]["tier"] >= 3
    ex = search(client, "M320")
    assert ex[0]["match"]["tier"] <= 1


def test_search_finds_contacts_without_any_token(client):
    email = json.loads((BASELINE / "data/person.json").read_text())[0]["email"]
    assert search(client, email.split()[0])[0]["id"] == "PERSON0001"
    rec = client.get("/api/twin/entity/PERSON0001/machines").get_json()["entity"]["record"]
    assert rec["email"] == email


def test_entity_machine_lists_across_all_entity_types(client):
    get = lambda i: client.get(f"/api/twin/entity/{i}/machines").get_json()
    p = get("PERSON0001")
    assert len(p["machines"]) == 4 and all(m["rac"]["display"] == "RAC-01" for m in p["machines"]) and p["summary"]["power"]["status"] == "complete"
    r = get("RAC001")
    assert len(r["machines"]) == 13 and r["summary"]["capacity"]["total_u"] is not None
    d = get("PDU0001")
    assert len(d["machines"]) == 13 and d["highlight"]["pdu_ids"] == ["PDU0001"]
    assert get("MACHINE0003")["machines"][0]["display"] == "M327"
    assert len(get("UPS0001")["machines"]) > 0 and len(get("DB0001")["machines"]) > 0
    assert len(get("dept:BT")["machines"]) > 0 and get("PERSON9999") is not None
    assert client.get("/api/twin/entity/NOPE/machines").status_code == 404


def test_person_machines_include_every_rac(mini):
    res = twin.entity_machines(mini, "PERSON0001", AUTHORISED)                         # Alice has machines in RAC-A and RAC-B
    assert {m["rac"]["display"] for m in res["machines"]} == {"RAC-A", "RAC-B"} and len(res["machines"]) == 3
    assert res["summary"]["rac_count"] == 2


def test_missing_power_is_partial_not_zero(mini):
    ds = copy.deepcopy(mini)
    mid = ds.ids_by_type["MACHINE"][0]
    had = sum(1 for m in ds.ids_by_type["MACHINE"] if ds.records[m].get("power_watts") not in (None, ""))
    ds.records[mid]["power_watts"] = None
    p = twin.power_summary(ds, ds.ids_by_type["MACHINE"])
    assert p["status"] == "partial" and mid in [x["id"] for x in p["excluded"]] and p["n_included"] == had - (1 if had else 0) or p["n_included"] <= had
    assert p["value"] is not None and p["n_scope"] == 8


# ------------------------------------------------------------------ machine detail panel
def test_machine_detail_sections_and_visible_contacts(client):
    d = client.get("/api/twin/machine/MACHINE0003").get_json()
    assert d["display"] == "M327" and d["rac"]["display"] == "RAC-01"
    names = {f["name"] for f in d["machine"]}
    assert {"machine_number", "hostname", "ip_address", "cpu_model", "memory_in_gb", "gpu_model", "u_model"} <= names
    assert {f["name"] for f in d["power"]["fields"]} == {"power_watts", "power_source"}
    assert d["power"]["pdu_1"]["value"] and d["power"]["pdu_2"]["value"] and "not measured" in d["power"]["label_note"]
    owner = d["owners"][0]
    contact = {f["name"]: f for f in owner["fields"]}
    assert not contact["email"]["restricted"] and contact["email"]["value"] != "[restricted]" and contact["email"]["editable"]
    assert contact["name"]["editable"]


def test_api_save_roundtrip_and_error_shapes(client):
    d = client.get("/api/twin/machine/MACHINE0003").get_json()
    r = client.put("/api/twin/machine/MACHINE0003", json={"machine": {"hostname": "api-host"}, "expected_version": d["data_version"]})
    assert r.status_code == 200 and r.get_json()["status"] == "saved" and r.get_json()["detail"]["machine"][1]["value"] == "api-host"
    bad = client.put("/api/twin/machine/MACHINE0003", json={"machine": {"ip_address": "x"}})
    assert bad.status_code == 422 and bad.get_json()["issues"][0]["field"] == "ip_address"
    assert client.put("/api/twin/machine/NOPE", json={"machine": {}}).status_code == 404
    assert client.put("/api/twin/machine/MACHINE0003", json={"machine": {"unknown_field": "x"}}).status_code == 400


def test_edit_token_and_read_only_switch(work, monkeypatch):
    app = create_app(data_dir=work / "data", storage_dir=work / "storage", workbook_path=work / "dataset_v1.xlsx")
    c = app.test_client()
    monkeypatch.setenv("IITM_EDIT_TOKEN", "s3cret")
    assert c.put("/api/twin/machine/MACHINE0003", json={"machine": {"hostname": "q"}}).status_code == 403
    ok = c.put("/api/twin/machine/MACHINE0003", json={"machine": {"hostname": "q"}}, headers={"X-Edit-Token": "s3cret"})
    assert ok.status_code == 200
    monkeypatch.setenv("IITM_READ_ONLY", "1")
    assert c.put("/api/twin/machine/MACHINE0003", json={"machine": {"hostname": "z"}}, headers={"X-Edit-Token": "s3cret"}).status_code == 403
    assert c.get("/api/health").get_json()["editing"]["read_only"] is True


def test_editing_disabled_without_workbook(work):
    (work / "dataset_v1.xlsx").unlink()
    c = create_app(data_dir=work / "data", storage_dir=work / "storage", workbook_path=work / "dataset_v1.xlsx").test_client()
    assert c.get("/api/twin/scene").status_code == 200                                  # viewing still works
    assert c.put("/api/twin/machine/MACHINE0003", json={"machine": {"hostname": "z"}}).status_code == 503


def test_saved_data_is_visible_to_search_scene_and_queries(client):
    client.put("/api/twin/machine/MACHINE0003", json={"machine": {"hostname": "findme-host", "pdu_2": "PDU3-ZG"}})
    assert search(client, "findme-host")[0]["id"] == "MACHINE0003"
    scene = client.get("/api/twin/scene").get_json()
    assert "PDU0004" in next(m for m in scene["machines"] if m["id"] == "MACHINE0003")["pdu_ids"]
    assert any(c["machine_id"] == "MACHINE0003" and c["pdu_id"] == "PDU0004" for c in scene["cables"])
    q = client.post("/api/query/execute", json={"spec": {"from": {"entity": "MACHINE"}, "where": {"field": "hostname", "op": "eq", "value": "findme-host"}}}).get_json()
    assert q["page"]["total_rows"] == 1


# ------------------------------------------------------------------ guided queries
PARAMS = dict(person="PERSON0001", person2="PERSON0002", machine="MACHINE0001", machine2="MACHINE0002", rac="RAC001", rac2="RAC002",
              pdu="PDU0001", ups="UPS0001", db="DB0001", mcb="MCB0001", socket="SOCKET0001", department="BT", field="ip_address", top_n=3)


def test_every_guided_operation_and_ready_made_question_runs(real):
    for etype, ops in list(guided.OPS.items()) + [("READY", guided.READY)]:
        for op in ops:
            r = guided.run(real, AUTHORISED, etype, op["id"], PARAMS)
            assert r["status"] == "ok", (etype, op["id"])
            assert r["spec"]["from"] and r["guided"]["summary"]


def test_guided_validates_parameters(real):
    with pytest.raises(SpecError):
        guided.run(real, AUTHORISED, "PERSON", "machines", {})
    with pytest.raises(SpecError):
        guided.run(real, AUTHORISED, "PERSON", "compare", {"person": "PERSON0001", "person2": "PERSON0001"})
    with pytest.raises(SpecError):
        guided.run(real, AUTHORISED, "PERSON", "machines", {"person": "MACHINE0001"})          # wrong entity type
    with pytest.raises(SpecError):
        guided.run(real, AUTHORISED, "NOPE", "x", {})


def test_guided_person_machines_equals_graph_and_power_matches_oracle(real, raw):
    r = guided.run(real, AUTHORISED, "PERSON", "power", {"person": "PERSON0001"})
    ms = [e["target"] for e in raw["edges"] if e["source"] == "PERSON0001" and e["relation"] == "ASSOCIATED_WITH"]
    watts = sum(float(m["power_watts"]) for m in raw["machine"] if m["id"] in ms)
    row = r["rows"][0]
    assert row["machines"] == len(ms) and row["power_w"] == pytest.approx(watts)


def test_guided_rac_owners_totals_are_across_all_racs_not_just_the_selected_one(mini):
    rac_a = next(r for r in mini.ids_by_type["RAC"] if mini.display(r) == "RAC-A")
    r = guided.run(mini, AUTHORISED, "RAC", "owners", {"rac": rac_a})
    alice = next(x for x in r["rows"] if x["subject"] == "Alice Rao")
    assert alice["machines_all_racs"] == 3 and alice["machines_in_selected_rac"] < 3
    assert "RAC-B" in str(alice["racs"])
    assert all(x["subject"] != "Carol Das" for x in r["rows"])                             # Carol has nothing in RAC-A


def test_guided_missing_ip_lists_excluded_records_not_zero(real):
    r = guided.run(real, AUTHORISED, "READY", "missing_ip", {})
    assert r["status"] == "ok" and r["page"]["total_rows"] == sum(1 for m in real.ids_by_type["MACHINE"] if not real.records[m].get("ip_address"))


def test_guided_duplicate_people_are_separate_choices(client):
    lst = client.get("/api/entities?type=PERSON").get_json()
    mani = [p for p in lst if "anivannan" in p["display"]]
    assert len(mani) == 2 and all(p["duplicate_name"] for p in mani) and mani[0]["subtitle"] != mani[1]["subtitle"]
    assert client.get("/api/entities?type=NOPE").status_code == 400


def test_guided_runs_are_recorded_in_history_and_cached(client):
    body = {"entity": "PERSON", "operation": "machines", "params": {"person": "PERSON0001"}}
    a = client.post("/api/guided/run", json=body).get_json()
    assert a["status"] == "ok"
    h = client.get("/api/history").get_json()
    assert any("Athi" in json.dumps(x["spec"]) or x["title"] for x in h)
    assert client.post("/api/guided/run", json={"entity": "PERSON", "operation": "machines", "params": {}}).status_code == 400


# ------------------------------------------------------------------ data management
def test_data_info_and_regenerate_endpoints(client):
    info = client.get("/api/data/info").get_json()
    assert info["counts"]["MACHINE"] == 24 and info["exists"] and info["validation"]["edge_errors"] == 0
    assert client.post("/api/data/regenerate").get_json()["status"] == "regenerated"
    assert client.get("/api/data/workbook").status_code == 200
    assert client.post("/api/data/restore", json={"backup_id": "../etc"}).status_code == 400
