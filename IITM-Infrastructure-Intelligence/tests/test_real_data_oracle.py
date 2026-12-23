"""Engine results on the SUPPLIED dataset, compared with an independent plain-Python oracle
that reads the raw JSON directly (no engine code involved)."""
import math
from collections import defaultdict

import pytest

from backend.presets import presets
from conftest import MACHINES_IN_RAC, MACHINES_OF_PERSON, RAC_OF_MACHINE, S, by, calc, col, run, step


@pytest.fixture(scope="module")
def g(raw):
    """Tiny independent graph: dict of relation -> list[(source, target)]."""
    rel = defaultdict(list)
    for e in raw["edges"]:
        rel[e["relation"]].append((e["source"], e["target"]))
    m = {x["id"]: x for x in raw["machine"]}
    name = {x["id"]: x["rac_name"] for x in raw["rac"]}
    rac_of = {s: name[t] for s, t in rel["INSTALLED_IN"] if s in m}
    owner = defaultdict(list)
    for p, mid in rel["ASSOCIATED_WITH"]:
        owner[p].append(mid)
    return dict(rel=rel, m=m, rac_of=rac_of, owner=owner)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def test_total_power_all_machines(real, raw):
    expected = sum(num(m["power_watts"]) for m in raw["machine"] if num(m["power_watts"]) is not None)
    r = run(real, {"from": {"entity": "MACHINE"}, "measures": [{"name": "w", "fn": "sum", "field": "power_watts"}]})
    assert r["rows"][0]["w"] == expected == 25700
    assert calc(r, "w")["n_included"] == 24 and calc(r, "w")["status"] == "complete"


def test_total_power_rac01_is_13700(real, g):
    expected = sum(num(m["power_watts"]) for mid, m in g["m"].items() if g["rac_of"][mid] == "RAC-01")
    r = run(real, {"from": {"entity": "RAC", "refs": ["RAC-01"]}, "expand": [MACHINES_IN_RAC],
                   "measures": [{"name": "w", "fn": "sum", "alias": "machine", "field": "power_watts"},
                                {"name": "n", "fn": "count", "alias": "machine"}]})
    assert r["rows"][0]["w"] == expected == 13700 and r["rows"][0]["n"] == 13
    assert len(calc(r, "w")["supporting"]) == 13


def test_per_rac_resource_totals(real, g):
    r = run(real, {"from": {"entity": "RAC"}, "expand": [MACHINES_IN_RAC], "group_by": [S], "measures": [
        {"name": "n", "fn": "count", "alias": "machine"},
        {"name": "ram", "fn": "sum", "alias": "machine", "field": "memory_in_gb"},
        {"name": "sto", "fn": "sum", "alias": "machine", "field": "storage_in_tb"}]})
    for rac in ("RAC-01", "RAC-02"):
        ms = [m for mid, m in g["m"].items() if g["rac_of"][mid] == rac]
        row = next(x for x in r["rows"] if x[S] == rac)
        assert row["n"] == len(ms)
        assert row["ram"] == sum(num(m["memory_in_gb"]) for m in ms)
        assert row["sto"] == sum(num(m["storage_in_tb"]) for m in ms)


def test_per_person_totals_match_oracle(real, g, raw):
    r = run(real, {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON], "group_by": [S],
                   "measures": [{"name": "n", "fn": "count", "alias": "machine"},
                                {"name": "w", "fn": "sum", "alias": "machine", "field": "power_watts"}]})
    assert len(r["rows"]) == 10
    for row in r["rows"]:
        ms = g["owner"].get(row["_refs"][S], [])
        assert row["n"] == len(ms)
        exp = sum(num(g["m"][x]["power_watts"]) for x in ms) if ms else None
        assert row["w"] == exp


def test_scope_scenario_on_real_data(real, g):
    """People with a machine in RAC-01 -> totals over ALL their machines (every RAC)."""
    r = run(real, [p for p in presets() if p["id"] == "people_in_rac_totals"][0]["spec"])
    selected = {p for p, ms in g["owner"].items() if any(g["rac_of"][x] == "RAC-01" for x in ms)}
    assert {x["_refs"][S] for x in r["rows"]} == selected and len(selected) == 7
    for row in r["rows"]:
        ms = g["owner"][row["_refs"][S]]
        assert row["machines"] == len(ms)
        assert row["power_w"] == sum(num(g["m"][x]["power_watts"]) for x in ms)
        assert row["machines_in_selected_rac"] == sum(1 for x in ms if g["rac_of"][x] == "RAC-01")


def test_no_person_in_real_data_spans_multiple_racs(real, g):
    r = run(real, [p for p in presets() if p["id"] == "people_multi_rac"][0]["spec"])
    assert r["rows"] == [] and r["empty"]
    assert all(len({g["rac_of"][x] for x in ms}) == 1 for ms in g["owner"].values())


def test_pdu_connected_machines(real, g):
    r = run(real, {"from": {"entity": "PDU"}, "expand": [step("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine")],
                   "group_by": [S], "measures": [{"name": "n", "fn": "count", "alias": "machine"}]})
    exp = defaultdict(set)
    for mid, pdu in g["rel"]["CONNECTED_TO_PDU"]:
        exp[pdu].add(mid)
    for row in r["rows"]:
        assert row["n"] == len(exp[row["_refs"][S]])
    assert by(r, S, "n")["PDU1-ZG"] == 13


def test_electrical_paths_rac01(real):
    r = run(real, [p for p in presets() if p["id"] == "connectivity_paths_rac"][0]["spec"])
    assert r["page"]["total_rows"] == 78
    assert len({x[S] for x in r["rows"]}) == 13          # all 13 RAC-01 machines have complete chains
    assert all(x["db"] is not None for x in r["rows"])


def test_duplicate_socket_assignment(real):
    r = run(real, [p for p in presets() if p["id"] == "duplicate_sockets"][0]["spec"])
    assert {(x[S], x["pdu"]) for x in r["rows"]} == {("Soc3-ZG", "PDU2-ZG"), ("Soc3-ZG", "ZG-Pdu2")}


def test_downstream_of_db1(real):
    r = run(real, [p for p in presets() if p["id"] == "downstream_of_db"][0]["spec"])
    machines = {x["machine"] for x in r["rows"] if x["machine"]}
    assert len(machines) == 24                       # via MCB1DB1/MCB2DB1 chains every machine reaches DB1
    assert {x["ups"] for x in r["rows"]} == {"UPS3-ZG", "UPS4-ZG"}


def test_missing_ip_pdu_ups(real, raw):
    r = run(real, [p for p in presets() if p["id"] == "machines_missing_ip_pdu_ups"][0]["spec"])
    exp = {m["machine_number"] for m in raw["machine"] if not str(m["ip_address"]).strip()}
    assert set(col(r, S)) == exp == {"M325", "M326", "M328"}


def test_machines_ram_over_128_with_rtx_in_rac01(real, raw):
    r = run(real, [p for p in presets() if p["id"] == "machines_ram_gpu"][0]["spec"])
    exp = {m["machine_number"] for m in raw["machine"] if m["source_sheet"] == "RAC-01"
           and num(m["memory_in_gb"]) > 128 and "rtx" in m["gpu_model"].lower()}
    assert set(col(r, S)) == exp and len(exp) == 6


def test_department_storage_and_ram(real, g, raw):
    r = run(real, [p for p in presets() if p["id"] == "resources_per_department"][0]["spec"])
    people = {p["id"]: p for p in raw["person"]}
    ram, sto = defaultdict(float), defaultdict(float)
    for pid, ms in g["owner"].items():
        for mid in ms:
            ram[people[pid]["department"]] += num(g["m"][mid]["memory_in_gb"])
            sto[people[pid]["department"]] += num(g["m"][mid]["storage_in_tb"])
    for row in r["rows"]:
        d = row["subject.department"]
        assert row["ram_gb"] == ram.get(d) and row["storage_tb"] == sto.get(d)


def test_rack_capacity_real_data(real):
    r = run(real, [p for p in presets() if p["id"] == "rack_capacity"][0]["spec"])
    rows = {x[S]: x for x in r["rows"]}
    assert rows["RAC-01"]["subject.computed_used_u"] == 35 and rows["RAC-01"]["subject.computed_remaining_u"] == 7
    assert rows["RAC-02"]["subject.computed_used_u"] == 28 and rows["RAC-02"]["subject.machines_missing_u_size"] == 1
    assert rows["RAC-01"]["rank"] == 1 and rows["RAC-02"]["rank"] == 2


def test_pdu_total_sockets_reported_as_unsupported(real):
    r = run(real, {"from": {"entity": "PDU"}, "measures": [{"name": "t", "fn": "sum", "field": "total_sockets"}]})
    c = calc(r, "t")
    assert c["value"] is None and c["status"] == "unsupported" and c["n_included"] == 0 and c["n_excluded"] == 5
    assert any(w["code"] == "UNSUPPORTED_CALCULATION" for w in r["warnings"])


def test_top_5_power_ranking(real, raw):
    r = run(real, [p for p in presets() if p["id"] == "top_machines_power"][0]["spec"])
    exp = sorted(raw["machine"], key=lambda m: (-num(m["power_watts"])))[:5]
    assert [x["subject.power_watts"] for x in r["rows"]] == [num(m["power_watts"]) for m in exp]
    assert r["rows"][0]["rank"] == 1 and r["page"]["total_rows"] == 5


def test_avg_matches_oracle(real, raw):
    r = run(real, {"from": {"entity": "MACHINE"}, "measures": [{"name": "a", "fn": "avg", "field": "memory_in_gb"}]})
    vals = [num(m["memory_in_gb"]) for m in raw["machine"]]
    assert math.isclose(r["rows"][0]["a"], sum(vals) / len(vals), rel_tol=1e-4)


def test_all_presets_execute_on_real_data(real):
    for p in presets():
        r = run(real, p["spec"])
        assert r["status"] == "ok", p["id"]
