"""Ready-made query specifications.  They are ordinary specs executed by the same engine;
they cover the cross-entity examples from the requirements and double as sample queries."""
from __future__ import annotations

S = "subject"


def st(relation, to, direction="forward", alias=None, **kw):
    d = dict(relation=relation, direction=direction, to=to, **kw)
    if alias:
        d["alias"] = alias
    return d


def eq(field, value):
    return {"field": field, "op": "eq", "value": value}


MACHINES_OF_PERSON = st("ASSOCIATED_WITH", "MACHINE", alias="machine")
MACHINES_IN_RAC = st("INSTALLED_IN", "MACHINE", "reverse", alias="machine")
RAC_OF_MACHINE = lambda frm="machine", alias="rac": dict(st("INSTALLED_IN", "RAC", alias=alias), **{"from": frm})  # noqa: E731
PDU_OF_MACHINE = lambda frm="machine", alias="pdu": dict(st("CONNECTED_TO_PDU", "PDU", alias=alias), **{"from": frm})  # noqa: E731
CHAIN = [st("CONNECTED_TO_PDU", "PDU", alias="pdu"), st("CONNECTED_TO_SOCKET", "SOCKET", alias="socket"),
         st("CONNECTED_TO_UPS", "UPS", alias="ups"), st("CONNECTED_TO_MCB", "MCB", alias="mcb"),
         st("CONNECTED_TO_DB", "DB", alias="db")]
RES = lambda a="machine": [  # noqa: E731
    {"name": "machines", "fn": "count", "alias": a},
    {"name": "ram_gb", "fn": "sum", "alias": a, "field": "memory_in_gb"},
    {"name": "storage_tb", "fn": "sum", "alias": a, "field": "storage_in_tb"},
    {"name": "power_w", "fn": "sum", "alias": a, "field": "power_watts"}]


def presets(params: dict | None = None) -> list[dict]:
    p = dict(rac="RAC-01", rac2="RAC-02", pdu="PDU1-ZG", ups="UPS3-ZG", db="DB1-ZG", person="Prof. Athi Narayanan",
             department="AM", machine1="M325", machine2="M326")
    p.update(params or {})
    L = []

    def add(pid, title, cat, desc, spec):
        spec = dict(spec, title=title)
        L.append(dict(id=pid, title=title, category=cat, description=desc, spec=spec))

    add("people_in_rac_totals", f"People with machines in {p['rac']} - totals across ALL RACs", "Cross-entity",
        "Selection scope: people with >=1 machine in the RAC. Calculation scope: ALL of their machines, "
        "in every RAC (not only this one).",
        {"from": {"entity": "PERSON"},
         "where": {"exists": {"path": [st("ASSOCIATED_WITH", "MACHINE"),
                                       st("INSTALLED_IN", "RAC", filter=eq("rac_name", p["rac"]))]}},
         "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE()], "group_by": [S],
         "select": [{"alias": S, "field": "department"}],
         "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                      {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"},
                      {"name": "ram_gb", "fn": "sum", "alias": "machine", "field": "memory_in_gb"},
                      {"name": "storage_tb", "fn": "sum", "alias": "machine", "field": "storage_in_tb"},
                      {"name": "racs", "fn": "collect", "alias": "rac", "field": "rac_name"},
                      {"name": "machines_in_selected_rac", "fn": "count", "alias": "machine",
                       "filter": {"exists": {"path": [st("INSTALLED_IN", "RAC", filter=eq("rac_name", p["rac"]))]}}}]})
    add("power_per_person_by_rac", "Recorded power per person, grouped by RAC", "Power",
        "Sum of recorded power ratings of each person's machines inside each RAC.",
        {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE()], "group_by": [S, "rac"],
         "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                      {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]})
    add("machines_on_pdu", f"Machines connected to {p['pdu']} with owners and locations", "PDU",
        "Fact rows: PDU -> machine -> owner and rack.",
        {"from": {"entity": "PDU", "refs": [p["pdu"]]},
         "expand": [st("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine"),
                    dict(st("ASSOCIATED_WITH", "PERSON", "reverse", alias="owner"), **{"from": "machine"}),
                    RAC_OF_MACHINE()],
         "select": [{"alias": S}, {"alias": "machine"}, {"alias": "machine", "field": "power_watts"},
                    {"alias": "owner"}, {"alias": "rac"}],
         "order_by": [{"by": "machine", "dir": "asc"}]})
    add("racs_for_ups", f"RACs containing machines associated with {p['ups']}", "UPS",
        "UPS <- socket <- PDU <- machine -> RAC, grouped by RAC.",
        {"from": {"entity": "UPS", "refs": [p["ups"]]},
         "expand": [st("CONNECTED_TO_UPS", "SOCKET", "reverse", alias="socket"),
                    st("CONNECTED_TO_SOCKET", "PDU", "reverse", alias="pdu"),
                    st("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine"), RAC_OF_MACHINE()],
         "group_by": ["rac"], "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                                           {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]})
    add("people_multi_rac", "People whose machines are distributed across multiple RACs", "Person",
        "Distinct RAC count per person > 1.",
        {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE()], "group_by": [S],
         "measures": [{"name": "rac_count", "fn": "count_distinct", "alias": "rac"},
                      {"name": "racs", "fn": "collect", "alias": "rac", "field": "rac_name"},
                      {"name": "machines", "fn": "count", "alias": "machine"}],
         "having": {"field": "rac_count", "op": "gt", "value": 1}})
    add("machines_ram_gpu", f"Machines in {p['rac']} with RAM > 128 GB and a GPU model containing 'RTX'", "Machine",
        "gpu_model is free text (no vendor field), so the match is by substring.",
        {"from": {"entity": "MACHINE"},
         "where": {"op": "and", "conditions": [
             {"exists": {"path": [st("INSTALLED_IN", "RAC", filter=eq("rac_name", p["rac"]))]}},
             {"field": "memory_in_gb", "op": "gt", "value": 128},
             {"field": "gpu_model", "op": "contains", "value": "RTX"}]},
         "select": [{"alias": S}, {"alias": S, "field": "memory_in_gb"}, {"alias": S, "field": "gpu_model"},
                    {"alias": S, "field": "power_watts"}]})
    add("resources_per_department", "Total storage and RAM per department", "Department",
        "Departments come from the people associated with each machine.",
        {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON],
         "group_by": [{"alias": S, "field": "department"}],
         "measures": [{"name": "people", "fn": "count", "alias": S},
             {"name": "machines", "fn": "count", "alias": "machine"},
             {"name": "ram_gb", "fn": "sum", "alias": "machine", "field": "memory_in_gb"},
             {"name": "storage_tb", "fn": "sum", "alias": "machine", "field": "storage_in_tb"}],
         "order_by": [{"by": "storage_tb", "dir": "desc"}]})
    add("pdus_of_person", f"PDUs connected to machines owned by {p['person']}", "Person",
        "person -> machines -> PDUs.",
        {"from": {"entity": "PERSON", "refs": [p["person"]]}, "expand": [MACHINES_OF_PERSON, PDU_OF_MACHINE()],
         "group_by": ["pdu"], "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                                           {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]})
    add("connectivity_paths_rac", f"Electrical connectivity paths of all machines in {p['rac']}", "Machine",
        "One row per distinct machine -> PDU -> socket -> UPS -> MCB -> DB chain.",
        {"from": {"entity": "MACHINE"},
         "where": {"exists": {"path": [st("INSTALLED_IN", "RAC", filter=eq("rac_name", p["rac"]))]}},
         "expand": CHAIN, "select": [{"alias": a} for a in (S, "pdu", "socket", "ups", "mcb", "db")]})
    add("people_multi_pdu", "People whose machines connect to multiple PDUs", "Person",
        "Distinct PDU count per person > 1.",
        {"from": {"entity": "PERSON"}, "expand": [MACHINES_OF_PERSON, PDU_OF_MACHINE()], "group_by": [S],
         "measures": [{"name": "pdu_count", "fn": "count_distinct", "alias": "pdu"},
                      {"name": "pdus", "fn": "collect", "alias": "pdu", "field": "pdu_name"},
                      {"name": "machines", "fn": "count", "alias": "machine"}],
         "having": {"field": "pdu_count", "op": "gt", "value": 1}})
    add("compare_racs", "Compare RACs: machines, storage, RAM, recorded power", "RAC",
        "Side-by-side comparison of every RAC.",
        {"from": {"entity": "RAC"}, "expand": [MACHINES_IN_RAC], "group_by": [S],
         "select": [{"alias": S, "field": f} for f in ("total_u", "computed_used_u", "utilization_pct")],
         "measures": RES(), "compare": True})
    add("machines_missing_ip_pdu_ups", "Machines with missing IP, PDU or UPS information", "Data quality",
        "IP empty, OR no PDU, OR no PDU->socket->UPS path.",
        {"from": {"entity": "MACHINE"},
         "where": {"op": "or", "conditions": [
             {"field": "ip_address", "op": "is_null"},
             {"op": "not", "conditions": [{"exists": {"path": [st("CONNECTED_TO_PDU", "PDU")]}}]},
             {"op": "not", "conditions": [{"exists": {"path": [st("CONNECTED_TO_PDU", "PDU"),
                                                               st("CONNECTED_TO_SOCKET", "SOCKET"),
                                                               st("CONNECTED_TO_UPS", "UPS")]}}]}]},
         "select": [{"alias": S}, {"alias": S, "field": "ip_address"}, {"alias": S, "field": "missing_fields"}]})
    add("duplicate_sockets", "Duplicate socket assignments", "Socket",
        "Sockets connected to more than one PDU.",
        {"from": {"entity": "SOCKET"}, "where": {"field": "connected_pdu_count", "op": "gt", "value": 1},
         "expand": [st("CONNECTED_TO_SOCKET", "PDU", "reverse", alias="pdu", required=True)],
         "select": [{"alias": S}, {"alias": "pdu"}]})
    add("downstream_of_db", f"All infrastructure downstream of {p['db']}", "DB",
        "DB <- MCB <- UPS <- socket <- PDU <- machine (against edge direction).",
        {"from": {"entity": "DB", "refs": [p["db"]]},
         "expand": [st("CONNECTED_TO_DB", "MCB", "reverse", alias="mcb"), st("CONNECTED_TO_MCB", "UPS", "reverse", alias="ups"),
                    st("CONNECTED_TO_UPS", "SOCKET", "reverse", alias="socket"),
                    st("CONNECTED_TO_SOCKET", "PDU", "reverse", alias="pdu"),
                    st("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine")],
         "select": [{"alias": a} for a in (S, "mcb", "ups", "socket", "pdu", "machine")]})
    add("department_infrastructure", f"All infrastructure associated with department {p['department']}", "Department",
        "Department people -> machines -> RAC and the full electrical chain.",
        {"from": {"entity": "PERSON"}, "where": eq("department", p["department"]),
         "expand": [MACHINES_OF_PERSON, RAC_OF_MACHINE(),
                    dict(st("CONNECTED_TO_PDU", "PDU", alias="pdu"), **{"from": "machine"}),
                    st("CONNECTED_TO_SOCKET", "SOCKET", alias="socket"), st("CONNECTED_TO_UPS", "UPS", alias="ups")],
         "select": [{"alias": a} for a in (S, "machine", "rac", "pdu", "socket", "ups")]})
    add("rack_capacity", "Rack capacity report", "RAC", "Total / used / remaining U and utilisation per RAC.",
        {"from": {"entity": "RAC"}, "group_by": [S],
         "select": [{"alias": S, "field": f} for f in ("total_u", "computed_used_u", "computed_remaining_u",
                                                        "utilization_pct", "machines_missing_u_size", "positions_used_u")],
         "measures": [], "order_by": [{"by": "subject.utilization_pct", "dir": "desc"}], "rank": True})
    add("top_machines_power", "Top 5 machines by recorded power rating", "Power", "Ranking with rank column.",
        {"from": {"entity": "MACHINE"}, "expand": [RAC_OF_MACHINE("subject")],
         "select": [{"alias": S}, {"alias": S, "field": "power_watts"}, {"alias": "rac"}],
         "order_by": [{"by": "subject.power_watts", "dir": "desc"}], "rank": True, "limit": 5})
    add("incomplete_machines", "Machines with incomplete records", "Data quality",
        "Computed missing_fields list per machine.",
        {"from": {"entity": "MACHINE"}, "where": {"field": "missing_field_count", "op": "gt", "value": 0},
         "select": [{"alias": S}, {"alias": S, "field": "missing_field_count"}, {"alias": S, "field": "missing_fields"}],
         "order_by": [{"by": "subject.missing_field_count", "dir": "desc"}]})
    add("compare_machines", f"Compare machines {p['machine1']} and {p['machine2']}", "Machine",
        "Side-by-side comparison of recorded hardware attributes.",
        {"from": {"entity": "MACHINE", "refs": [p["machine1"], p["machine2"]]},
         "select": [{"alias": S}] + [{"alias": S, "field": f} for f in
                                     ("machine_model", "u_size", "memory_in_gb", "storage_in_tb", "cpu_model",
                                      "gpu_model", "power_watts", "power_source", "ip_address", "hostname")],
         "compare": True})
    add("complete_path_machine", f"Complete connectivity path of machine {p['machine1']}", "Machine",
        "Owner, location and every electrical chain row.",
        {"from": {"entity": "MACHINE", "refs": [p["machine1"]]},
         "expand": [dict(st("ASSOCIATED_WITH", "PERSON", "reverse", alias="owner"), **{"from": S}),
                    dict(RAC_OF_MACHINE(S), alias="rac")] + [dict(c, **{"from": S}) if c["alias"] == "pdu" else c for c in CHAIN],
         "select": [{"alias": a} for a in (S, "owner", "rac", "pdu", "socket", "ups", "mcb", "db")]})
    return L
