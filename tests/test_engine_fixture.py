"""Traversal, aggregation, grouping, ranking, comparison, scope - hand-computed fixture answers.

Fixture truth table (tests/fixtures/mini):
  M101 RAC-A 2U  256GB 4TB 500W  owner P1(Alice)            PDU-1,PDU-3
  M102 RAC-A 4U  128GB 8TB 1000W owner P1                   PDU-1
  M103 RAC-B 2U  512GB 2TB 750W  owner P1                   PDU-2
  M104 RAC-A 1U  64GB  1TB (power MISSING, ip missing) P2    PDU-1
  M105 RAC-B 2U  RAM 'n/a' 1TB 300W owner P3                PDU-2
  M106 RAC-B U?  129GB 2TB 600W  owner P3                   PDU-2,PDU-3
  M107 RAC-A 2U  200GB 3TB 400W  owners P2 AND P4 (Bob x2)  PDU-1
  M108 no rack, no owner, no PDU, 32GB, 100W
"""
import pytest

from conftest import (MACHINES_IN_RAC, MACHINES_OF_PERSON, PDU_OF_MACHINE, RAC_OF_MACHINE, S, by, calc, col,
                      run, step)

PEOPLE_RAC_A = {"exists": {"path": [step("ASSOCIATED_WITH", "MACHINE"),
                                    step("INSTALLED_IN", "RAC", filter={"field": "rac_name", "op": "eq", "value": "RAC-A"})]}}


# --------------------------------------------------------------- traversal
def test_lookup_entity_attributes(mini):
    r = run(mini, {"from": {"entity": "MACHINE", "refs": ["M103"]},
                   "select": [{"alias": S, "field": "memory_in_gb"}, {"alias": S, "field": "gpu_model"}]})
    assert r["rows"][0]["subject.memory_in_gb"] == 512 and r["rows"][0]["subject.gpu_model"] == "AMD MI250"


def test_forward_traversal(mini):
    r = run(mini, {"from": {"entity": "PERSON", "refs": ["Alice Rao"]}, "expand": [MACHINES_OF_PERSON],
                   "select": [{"alias": "machine"}]})
    assert col(r, "machine") == ["M101", "M102", "M103"]


def test_reverse_traversal(mini):
    r = run(mini, {"from": {"entity": "RAC", "refs": ["RAC-A"]}, "expand": [MACHINES_IN_RAC],
                   "select": [{"alias": "machine"}]})
    assert col(r, "machine") == ["M101", "M102", "M104", "M107"]


def test_multi_level_traversal_to_db(mini):
    r = run(mini, {"from": {"entity": "MACHINE", "refs": ["M101"]},
                   "expand": [step("CONNECTED_TO_PDU", "PDU", alias="pdu"), step("CONNECTED_TO_SOCKET", "SOCKET", alias="socket"),
                              step("CONNECTED_TO_UPS", "UPS", alias="ups"), step("CONNECTED_TO_MCB", "MCB", alias="mcb"),
                              step("CONNECTED_TO_DB", "DB", alias="db")],
                   "select": [{"alias": S}, {"alias": "pdu"}, {"alias": "socket"}, {"alias": "ups"}, {"alias": "db"}]})
    rows = [(x[S], x["pdu"], x["socket"], x["ups"], x["db"]) for x in r["rows"]]
    # PDU-1 -> S1 -> UPS-1 -> MCB-1 -> DB-1 ; PDU-3 -> S2 -> UPS-1 -> MCB-1 -> DB-1
    assert rows == [("M101", "PDU-1", "S1", "UPS-1", "DB-1"), ("M101", "PDU-3", "S2", "UPS-1", "DB-1")]


def test_multiple_paths_branching_from_same_alias(mini):
    r = run(mini, {"from": {"entity": "PERSON", "refs": ["Alice Rao"]},
                   "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE, PDU_OF_MACHINE],
                   "group_by": [S], "measures": [
                       {"name": "machines", "fn": "count", "alias": "machine"},
                       {"name": "racs", "fn": "count_distinct", "alias": "rac"},
                       {"name": "pdus", "fn": "count_distinct", "alias": "pdu"}]})
    row = r["rows"][0]
    assert (row["machines"], row["racs"], row["pdus"]) == (3, 2, 3)   # fan-out does not inflate machines


def test_distinct_entity_resolution_no_double_counting(mini):
    # M107 is reachable via two owners; counted once overall
    r = run(mini, {"from": {"entity": "PERSON"}, "where": {"field": "department", "op": "eq", "value": "EE"},
                   "expand": [MACHINES_OF_PERSON],
                   "measures": [{"name": "machines", "fn": "count", "alias": "machine"}]})
    assert r["rows"][0]["machines"] == 2


def test_optional_vs_required_steps(mini):
    spec = {"from": {"entity": "PERSON"}, "expand": [dict(MACHINES_OF_PERSON)],
            "group_by": [S], "measures": [{"name": "n", "fn": "count", "alias": "machine"}]}
    r = run(mini, spec)
    assert by(r, S, "n")["Dan Nair"] == 0                      # optional: person without machines still listed
    spec["expand"][0]["required"] = True
    assert "Dan Nair" not in col(run(mini, spec), S)


def test_reverse_relationship_existence_orphans(mini):
    r = run(mini, {"from": {"entity": "MACHINE"},
                   "where": {"op": "not", "conditions": [{"exists": {"path": [step("INSTALLED_IN", "RAC")]}}]},
                   "select": [{"alias": S}]})
    assert col(r, S) == ["M108"]


# --------------------------------------------------------------- aggregation
@pytest.fixture(scope="module")
def rac_totals(mini):
    return run(mini, {"from": {"entity": "RAC"}, "expand": [MACHINES_IN_RAC], "group_by": [S], "measures": [
        {"name": "machines", "fn": "count", "alias": "machine"},
        {"name": "power", "fn": "sum", "alias": "machine", "field": "power_watts"},
        {"name": "ram", "fn": "sum", "alias": "machine", "field": "memory_in_gb"},
        {"name": "storage", "fn": "sum", "alias": "machine", "field": "storage_in_tb"},
        {"name": "avg_ram", "fn": "avg", "alias": "machine", "field": "memory_in_gb"},
        {"name": "min_w", "fn": "min", "alias": "machine", "field": "power_watts"},
        {"name": "max_w", "fn": "max", "alias": "machine", "field": "power_watts"}]})


def test_counts(rac_totals):
    assert by(rac_totals, S, "machines") == {"RAC-A": 4, "RAC-B": 3, "RAC-C": 0}


def test_sums_and_missing_value_accounting(rac_totals):
    assert by(rac_totals, S, "power") == {"RAC-A": 1900, "RAC-B": 1650, "RAC-C": None}
    a = next(r for r in rac_totals["rows"] if r[S] == "RAC-A")["_calc"]["power"]
    assert (a["status"], a["n_scope"], a["n_included"], a["n_excluded"], a["unit"]) == ("partial", 4, 3, 1, "W")
    ex = [s for s in a["supporting"] if s["status"].startswith("excluded")]
    assert [(s["display"], s["status"]) for s in ex] == [("M104", "excluded_missing")]
    assert not a["verified"]


def test_non_numeric_value_excluded_and_reported(rac_totals):
    assert by(rac_totals, S, "ram") == {"RAC-A": 648, "RAC-B": 641, "RAC-C": None}
    b = next(r for r in rac_totals["rows"] if r[S] == "RAC-B")["_calc"]["ram"]
    assert [(s["display"], s["status"]) for s in b["supporting"] if s["status"] != "included"] == [("M105", "excluded_non_numeric")]


def test_empty_scope_is_unsupported_not_zero(rac_totals):
    c = next(r for r in rac_totals["rows"] if r[S] == "RAC-C")["_calc"]["power"]
    assert c["value"] is None and c["status"] == "unsupported" and c["verified"] is False


def test_avg_min_max_sum_storage(rac_totals):
    assert by(rac_totals, S, "storage") == {"RAC-A": 16, "RAC-B": 5, "RAC-C": None}
    assert by(rac_totals, S, "avg_ram")["RAC-A"] == 162
    assert by(rac_totals, S, "min_w")["RAC-A"] == 400 and by(rac_totals, S, "max_w")["RAC-A"] == 1000


def test_global_totals_use_distinct_entities(rac_totals):
    assert calc(rac_totals, "machines")["value"] == 7
    assert calc(rac_totals, "power")["value"] == 3550 and calc(rac_totals, "power")["n_excluded"] == 1


def test_global_aggregate_without_group_by(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "measures": [{"name": "w", "fn": "sum", "field": "power_watts"}]})
    assert r["rows"][0]["w"] == 3650 and calc(r, "w")["n_excluded"] == 1
    assert any(w["code"] == "PARTIAL_CALCULATION" for w in r["warnings"])


def test_global_aggregate_over_empty_set(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "where": {"field": "memory_in_gb", "op": "gt", "value": 1e6},
                   "measures": [{"name": "n", "fn": "count"}, {"name": "w", "fn": "sum", "field": "power_watts"}]})
    assert r["rows"][0]["n"] == 0 and r["rows"][0]["w"] is None


def test_count_distinct_and_count_with_field(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "measures": [
        {"name": "ips", "fn": "count_distinct", "field": "ip_address"},      # 10.0.0.1 shared by two machines
        {"name": "with_ip", "fn": "count", "field": "ip_address"},
        {"name": "gpus", "fn": "count_distinct", "field": "gpu_model"}]})
    assert (r["rows"][0]["ips"], r["rows"][0]["with_ip"], r["rows"][0]["gpus"]) == (5, 6, 4)


def test_collect(mini):
    r = run(mini, {"from": {"entity": "PERSON", "refs": ["Alice Rao"]}, "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE],
                   "group_by": [S], "measures": [{"name": "racs", "fn": "collect", "alias": "rac", "field": "rac_name"}]})
    assert r["rows"][0]["racs"] == ["RAC-A", "RAC-B"]


def test_measure_filter_conditional_aggregate(mini):
    r = run(mini, {"from": {"entity": "PERSON", "refs": ["Alice Rao"]}, "expand": [MACHINES_OF_PERSON], "group_by": [S],
                   "measures": [{"name": "all_m", "fn": "count", "alias": "machine"},
                                {"name": "gpu_nv", "fn": "count", "alias": "machine",
                                 "filter": {"field": "gpu_model", "op": "contains", "value": "NVIDIA"}}]})
    assert (r["rows"][0]["all_m"], r["rows"][0]["gpu_nv"]) == (3, 2)
    assert r["rows"][0]["_calc"]["gpu_nv"]["n_filtered_out"] == 1


# ------------------------------------------------------------------ grouping
def test_group_by_department_field_dimension(mini):
    r = run(mini, {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON],
                   "group_by": [{"alias": S, "field": "department"}],
                   "measures": [{"name": "people", "fn": "count", "alias": S},
                                {"name": "machines", "fn": "count", "alias": "machine"},
                                {"name": "ram", "fn": "sum", "alias": "machine", "field": "memory_in_gb"},
                                {"name": "storage", "fn": "sum", "alias": "machine", "field": "storage_in_tb"}]})
    k = "subject.department"
    assert by(r, k, "people") == {"CS": 2, "EE": 2, "ME": 1}
    assert by(r, k, "machines") == {"CS": 5, "EE": 2, "ME": 0}
    assert by(r, k, "ram") == {"CS": 1025, "EE": 264, "ME": None}
    assert by(r, k, "storage") == {"CS": 17, "EE": 4, "ME": None}


def test_group_by_multiple_dimensions(mini):
    r = run(mini, {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE], "group_by": [S, "rac"],
                   "measures": [{"name": "w", "fn": "sum", "alias": "machine", "field": "power_watts"}]})
    got = {(x[S], x["rac"]): x["w"] for x in r["rows"] if x["rac"]}
    assert got == {("Alice Rao", "RAC-A"): 1500, ("Alice Rao", "RAC-B"): 750, ("Bob Iyer", "RAC-A"): 400,
                   ("Carol Das", "RAC-B"): 900}
    assert len(r["rows"]) == 6          # two Bobs (one RAC-A row each) + Dan with no rack + Alice x2 + Carol


def test_group_by_machine_attribute(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "group_by": [{"alias": S, "field": "power_source"}],
                   "measures": [{"name": "n", "fn": "count"}]})
    assert by(r, "subject.power_source", "n") == {"DUAL SOURCE": 4, "SINGLE SOURCE": 3, None: 1}


def test_group_by_pdu_overlap_warning(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "expand": [step("CONNECTED_TO_PDU", "PDU", alias="pdu")],
                   "group_by": ["pdu"], "measures": [{"name": "n", "fn": "count"},
                                                     {"name": "w", "fn": "sum", "field": "power_watts"}]})
    # M108 has no PDU: the optional step keeps it, in an explicit "no PDU" (None) group
    assert by(r, "pdu", "n") == {"PDU-1": 4, "PDU-2": 3, "PDU-3": 2, None: 1}
    assert by(r, "pdu", "w") == {"PDU-1": 1900, "PDU-2": 1650, "PDU-3": 1100, None: 100}
    assert any(w["code"] == "ENTITIES_IN_MULTIPLE_GROUPS" for w in r["warnings"])
    assert calc(r, "n")["value"] == 8          # distinct machines; 4+3+2+1=10 would double count M101 and M106


def test_having_clause(mini):
    r = run(mini, {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE], "group_by": [S],
                   "measures": [{"name": "racs", "fn": "count_distinct", "alias": "rac"}],
                   "having": {"field": "racs", "op": "gt", "value": 1}})
    assert col(r, S) == ["Alice Rao"]


# --------------------------------------------------- sorting / ranking / top-N
def test_order_desc_top_n_and_bottom_n(mini):
    base = {"from": {"entity": "MACHINE"}, "select": [{"alias": S}, {"alias": S, "field": "power_watts"}]}
    top = run(mini, dict(base, order_by=[{"by": "subject.power_watts", "dir": "desc"}], limit=3))
    assert col(top, S) == ["M102", "M103", "M106"]
    bottom = run(mini, dict(base, order_by=[{"by": "subject.power_watts", "dir": "asc"}], limit=2))
    assert col(bottom, S) == ["M108", "M105"]               # 100 W, 300 W; M104 (NULL) is always last


def test_nulls_last_both_directions(mini):
    for d in ("asc", "desc"):
        r = run(mini, {"from": {"entity": "MACHINE"}, "select": [{"alias": S}, {"alias": S, "field": "power_watts"}],
                       "order_by": [{"by": "subject.power_watts", "dir": d}]})
        assert col(r, S)[-1] == "M104"


def test_multi_key_order_and_tiebreak(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "select": [{"alias": S}, {"alias": S, "field": "u_size"}],
                   "order_by": [{"by": "subject.u_size", "dir": "desc"}, {"by": S, "dir": "desc"}]})
    assert col(r, S)[:4] == ["M102", "M107", "M105", "M103"] and col(r, S)[-1] == "M106"


def test_rank_competition_ranking_with_ties(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "select": [{"alias": S}, {"alias": S, "field": "u_size"}],
                   "order_by": [{"by": "subject.u_size", "dir": "desc"}], "rank": True})
    ranks = {x[S]: x["rank"] for x in r["rows"]}
    assert ranks["M102"] == 1 and ranks["M101"] == 2 and ranks["M103"] == 2 and ranks["M107"] == 2
    assert ranks["M104"] == 6 and ranks["M106"] is None


def test_natural_sort_of_machine_numbers(real):
    r = run(real, {"from": {"entity": "MACHINE"}, "select": [{"alias": S}], "order_by": [{"by": S, "dir": "asc"}]})
    assert col(r, S)[:3] == ["M288", "M304", "M305"] and col(r, S)[-1] == "M1035"


# ---------------------------------------------------------------- comparison
def test_compare_two_machines(mini):
    r = run(mini, {"from": {"entity": "MACHINE", "refs": ["M101", "M103"]},
                   "select": [{"alias": S}, {"alias": S, "field": "memory_in_gb"}, {"alias": S, "field": "os"},
                              {"alias": S, "field": "power_watts"}], "compare": True})
    cmp = r["comparison"]
    assert cmp["labels"] == ["M101", "M103"]
    mem = next(m for m in cmp["metrics"] if m["key"] == "subject.memory_in_gb")
    assert mem["values"] == [256, 512] and mem["numeric"]["difference"] == 256 and mem["numeric"]["max_labels"] == ["M103"]
    assert next(m for m in cmp["metrics"] if m["key"] == "subject.os")["all_equal"] is True
    assert "subject.os" not in cmp["differing"] and "subject.memory_in_gb" in cmp["differing"]


def test_compare_racs_and_needs_two_rows(mini):
    r = run(mini, {"from": {"entity": "RAC", "refs": ["RAC-A", "RAC-B"]}, "expand": [MACHINES_IN_RAC], "group_by": [S],
                   "measures": [{"name": "n", "fn": "count", "alias": "machine"}], "compare": True})
    assert next(m for m in r["comparison"]["metrics"] if m["key"] == "n")["values"] == [4, 3]
    one = run(mini, {"from": {"entity": "RAC", "refs": ["RAC-A"]}, "select": [{"alias": S}], "compare": True})
    assert "error" in one["comparison"]


# --------------------------------------------------- CALCULATION SCOPE (critical)
@pytest.fixture(scope="module")
def scope_result(mini):
    return run(mini, {
        "from": {"entity": "PERSON"}, "where": PEOPLE_RAC_A,
        "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE], "group_by": [S],
        "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                     {"name": "power", "fn": "sum", "alias": "machine", "field": "power_watts"},
                     {"name": "racs", "fn": "collect", "alias": "rac", "field": "rac_name"},
                     {"name": "machines_in_a", "fn": "count", "alias": "machine",
                      "filter": {"exists": {"path": [step("INSTALLED_IN", "RAC", filter={"field": "rac_name", "op": "eq", "value": "RAC-A"})]}}}]})


def test_scope_selection_uses_filter_but_counts_all_racs(scope_result):
    rows = {(r[S], r["_refs"][S]): r for r in scope_result["rows"]}
    alice = rows[("Alice Rao", "PERSON0001")]
    # Alice has 2 machines in RAC-A (selection) and 1 in RAC-B: ALL THREE must be counted
    assert alice["machines"] == 3 and alice["power"] == 2250 and alice["racs"] == ["RAC-A", "RAC-B"]
    assert alice["machines_in_a"] == 2            # restricted scope available explicitly


def test_scope_selection_excludes_people_without_machine_in_rac(scope_result):
    ids = {r["_refs"][S] for r in scope_result["rows"]}
    assert ids == {"PERSON0001", "PERSON0002", "PERSON0004"}          # Carol (RAC-B only) and Dan excluded
    assert scope_result["scope"]["subjects_selected"] == 3 and scope_result["scope"]["subjects_considered"] == 5


def test_scope_partial_power_for_person_with_missing_value(scope_result):
    bob = next(r for r in scope_result["rows"] if r["_refs"][S] == "PERSON0002")
    c = bob["_calc"]["power"]
    assert bob["power"] == 400 and c["status"] == "partial" and (c["n_included"], c["n_excluded"]) == (1, 1)


def test_scope_totals_count_shared_machine_once(scope_result):
    assert calc(scope_result, "machines")["value"] == 5            # M101,M102,M103,M104,M107
    assert calc(scope_result, "power")["value"] == 2650            # not 2250+400+400 = 3050
    per_person_sum = sum(r["power"] for r in scope_result["rows"])
    assert per_person_sum == 3050 and per_person_sum != calc(scope_result, "power")["value"]


def test_scope_description_is_explicit(scope_result):
    text = calc(scope_result, "power")["scope"]
    assert "independent of any selection filter" in text and "rac_name equals 'RAC-A'" in text


def test_scope_step_filter_restricts_calculation_when_requested(mini):
    r = run(mini, {"from": {"entity": "PERSON"}, "where": PEOPLE_RAC_A,
                   "expand": [dict(MACHINES_OF_PERSON, filter={"exists": {"path": [
                       step("INSTALLED_IN", "RAC", filter={"field": "rac_name", "op": "eq", "value": "RAC-A"})]}})],
                   "group_by": [S], "measures": [{"name": "machines", "fn": "count", "alias": "machine"}]})
    assert by(r, S, "machines") == {"Alice Rao": 2, "Bob Iyer": 2} or sorted(col(r, "machines")) == [1, 2, 2]


def test_total_power_of_rac_lists_machines_and_missing(mini):
    r = run(mini, {"from": {"entity": "RAC", "refs": ["RAC-A"]}, "expand": [MACHINES_IN_RAC],
                   "measures": [{"name": "w", "fn": "sum", "alias": "machine", "field": "power_watts"}]})
    c = calc(r, "w")
    assert c["value"] == 1900 and c["unit"] == "W"
    assert [s["display"] for s in c["supporting"] if s["status"] == "included"] == ["M101", "M102", "M107"]
    assert [s["display"] for s in c["supporting"] if s["status"] == "excluded_missing"] == ["M104"]


# -------------------------------------------------- capacity / sockets
def test_rack_capacity(mini):
    r = run(mini, {"from": {"entity": "RAC"}, "group_by": [S], "select": [
        {"alias": S, "field": f} for f in ("total_u", "computed_used_u", "computed_remaining_u", "utilization_pct",
                                           "machines_missing_u_size", "positions_used_u")]})
    rows = {x[S]: x for x in r["rows"]}
    assert (rows["RAC-A"]["subject.total_u"], rows["RAC-A"]["subject.computed_used_u"],
            rows["RAC-A"]["subject.computed_remaining_u"], rows["RAC-A"]["subject.utilization_pct"]) == (42, 9, 33, 21.43)
    assert (rows["RAC-B"]["subject.computed_used_u"], rows["RAC-B"]["subject.machines_missing_u_size"],
            rows["RAC-B"]["subject.positions_used_u"]) == (4, 1, 5)
    assert (rows["RAC-C"]["subject.total_u"], rows["RAC-C"]["subject.utilization_pct"]) == (20, 0)   # total_u is data, not a blanket 42


def test_capacity_totals(mini):
    r = run(mini, {"from": {"entity": "RAC"}, "measures": [
        {"name": "cap", "fn": "sum", "field": "total_u"}, {"name": "used", "fn": "sum", "field": "computed_used_u"},
        {"name": "rem", "fn": "sum", "field": "computed_remaining_u"}]})
    assert (r["rows"][0]["cap"], r["rows"][0]["used"], r["rows"][0]["rem"]) == (104, 13, 91)


def test_socket_utilization_and_unrecorded_totals(mini):
    r = run(mini, {"from": {"entity": "PDU"}, "group_by": [S], "select": [
        {"alias": S, "field": f} for f in ("total_sockets", "used_sockets", "available_sockets", "socket_utilization_pct")]})
    rows = {x[S]: x for x in r["rows"]}
    assert rows["PDU-1"]["subject.available_sockets"] == 9 and rows["PDU-1"]["subject.socket_utilization_pct"] == 10
    assert rows["PDU-3"]["subject.socket_utilization_pct"] == 25
    assert rows["PDU-2"]["subject.available_sockets"] is None      # total not recorded -> unsupported, never guessed


def test_socket_assignment_status_and_duplicates(mini):
    r = run(mini, {"from": {"entity": "SOCKET"}, "select": [{"alias": S}, {"alias": S, "field": "assignment_status"},
                                                            {"alias": S, "field": "connected_pdu_count"}]})
    assert {x[S]: (x["subject.assignment_status"], x["subject.connected_pdu_count"]) for x in r["rows"]} == {
        "S1": ("duplicate", 2), "S2": ("assigned", 1), "S3": ("unassigned", 0)}


# ------------------------------------------------------ cross-entity (fixture)
def test_people_whose_machines_span_multiple_racs(mini):
    r = run(mini, {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE], "group_by": [S],
                   "measures": [{"name": "racs", "fn": "count_distinct", "alias": "rac"}],
                   "having": {"field": "racs", "op": "gt", "value": 1}})
    assert col(r, S) == ["Alice Rao"] and col(r, "racs") == [2]


def test_people_whose_machines_connect_to_multiple_pdus(mini):
    r = run(mini, {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON, PDU_OF_MACHINE], "group_by": [S],
                   "measures": [{"name": "pdus", "fn": "count_distinct", "alias": "pdu"}],
                   "having": {"field": "pdus", "op": "gt", "value": 1}, "order_by": [{"by": "pdus", "dir": "desc"}]})
    assert [(x[S], x["pdus"]) for x in r["rows"]] == [("Alice Rao", 3), ("Carol Das", 2)]


def test_machines_on_pdu_with_owners_and_location(mini):
    r = run(mini, {"from": {"entity": "PDU", "refs": ["PDU-1"]},
                   "expand": [step("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine"),
                              dict(step("ASSOCIATED_WITH", "PERSON", "reverse", alias="owner"), **{"from": "machine"}),
                              RAC_OF_MACHINE],
                   "select": [{"alias": "machine"}, {"alias": "owner"}, {"alias": "rac"}]})
    got = [(x["machine"], x["owner"], x["rac"]) for x in r["rows"]]
    assert got == [("M101", "Alice Rao", "RAC-A"), ("M102", "Alice Rao", "RAC-A"), ("M104", "Bob Iyer", "RAC-A"),
                   ("M107", "Bob Iyer", "RAC-A"), ("M107", "Bob Iyer", "RAC-A")]
    assert len({x["_refs"]["owner"] for x in r["rows"] if x["machine"] == "M107"}) == 2    # two different Bob records


def test_racs_for_ups(mini):
    r = run(mini, {"from": {"entity": "UPS", "refs": ["UPS-1"]},
                   "expand": [step("CONNECTED_TO_UPS", "SOCKET", "reverse", alias="socket"),
                              step("CONNECTED_TO_SOCKET", "PDU", "reverse", alias="pdu"),
                              step("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine"), RAC_OF_MACHINE],
                   "group_by": ["rac"], "measures": [{"name": "n", "fn": "count", "alias": "machine"}]})
    assert by(r, "rac", "n") == {"RAC-A": 4, "RAC-B": 3}


def test_downstream_of_db(mini):
    r = run(mini, {"from": {"entity": "DB", "refs": ["DB-1"]},
                   "expand": [step("CONNECTED_TO_DB", "MCB", "reverse", alias="mcb"),
                              step("CONNECTED_TO_MCB", "UPS", "reverse", alias="ups"),
                              step("CONNECTED_TO_UPS", "SOCKET", "reverse", alias="socket"),
                              step("CONNECTED_TO_SOCKET", "PDU", "reverse", alias="pdu"),
                              step("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine")],
                   "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                                {"name": "pdus", "fn": "count", "alias": "pdu"}, {"name": "ups", "fn": "count", "alias": "ups"}]})
    assert (r["rows"][0]["machines"], r["rows"][0]["pdus"], r["rows"][0]["ups"]) == (7, 3, 1)


def test_machines_with_missing_ip_pdu_or_ups(mini):
    where = {"op": "or", "conditions": [
        {"field": "ip_address", "op": "is_null"},
        {"op": "not", "conditions": [{"exists": {"path": [step("CONNECTED_TO_PDU", "PDU")]}}]},
        {"op": "not", "conditions": [{"exists": {"path": [step("CONNECTED_TO_PDU", "PDU"), step("CONNECTED_TO_SOCKET", "SOCKET"), step("CONNECTED_TO_UPS", "UPS")]}}]}]}
    r = run(mini, {"from": {"entity": "MACHINE"}, "where": where, "select": [{"alias": S}, {"alias": S, "field": "missing_fields"}]})
    assert col(r, S) == ["M104", "M108"]
    assert "ip_address" in r["rows"][0]["subject.missing_fields"] and "pdu" in r["rows"][1]["subject.missing_fields"]


def test_machines_ram_and_gpu_in_rac(mini):
    w = {"op": "and", "conditions": [
        {"exists": {"path": [step("INSTALLED_IN", "RAC", filter={"field": "rac_name", "op": "eq", "value": "RAC-A"})]}},
        {"field": "memory_in_gb", "op": "gt", "value": 128}, {"field": "gpu_model", "op": "contains", "value": "NVIDIA"}]}
    assert col(run(mini, {"from": {"entity": "MACHINE"}, "where": w, "select": [{"alias": S}]}), S) == ["M101"]


def test_department_infrastructure(mini):
    r = run(mini, {"from": {"entity": "PERSON"}, "where": {"field": "department", "op": "eq", "value": "EE"},
                   "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE, PDU_OF_MACHINE], "group_by": [],
                   "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                                {"name": "racs", "fn": "count", "alias": "rac"}, {"name": "pdus", "fn": "count", "alias": "pdu"}]})
    assert (r["rows"][0]["machines"], r["rows"][0]["racs"], r["rows"][0]["pdus"]) == (2, 1, 1)


def test_pagination_and_limit(mini):
    spec = {"from": {"entity": "MACHINE"}, "select": [{"alias": S}], "order_by": [{"by": S, "dir": "asc"}]}
    p1 = run(mini, spec, page={"offset": 0, "size": 3})
    p2 = run(mini, spec, page={"offset": 3, "size": 3})
    assert col(p1, S) == ["M101", "M102", "M103"] and col(p2, S) == ["M104", "M105", "M106"]
    assert p1["page"]["total_rows"] == 8 and p1["page"]["returned"] == 3
    limited = run(mini, dict(spec, limit=5), page={"offset": 4, "size": 10})
    assert col(limited, S) == ["M105"] and limited["page"]["total_rows"] == 5


def test_distinct_flag(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "select": [{"alias": S, "field": "os"}], "distinct": True})
    assert col(r, "subject.os") == ["linux"]
