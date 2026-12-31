"""Guided queries: pick an entity, pick what you want to know, run.

Every guided question is turned into an ordinary query *spec* and executed by the same engine as the
advanced builder, so the results carry the same scope, included/excluded records and evidence.  The
spec is returned with the result so a user can open it in Advanced query and refine it.

Entity parameters always travel as internal IDs (never display names) so two people with the same name
can never be confused; the UI asks the user to choose between them.
"""
from __future__ import annotations

from . import config
from .access import Access
from .engine import execute
from .spec import SpecError
from .util import natural_key

S = "subject"


def _st(relation, to, direction="forward", alias=None, **kw):
    d = dict(relation=relation, direction=direction, to=to)
    if alias:
        d["alias"] = alias
    d.update(kw)
    return d


def _eq(field, value):
    return {"field": field, "op": "eq", "value": value}


M_OF_PERSON = _st("ASSOCIATED_WITH", "MACHINE", alias="machine")
M_IN_RAC = _st("INSTALLED_IN", "MACHINE", "reverse", alias="machine")
M_ON_PDU = _st("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine")
RAC_OF_M = lambda frm="machine": _st("INSTALLED_IN", "RAC", alias="rac", **{"from": frm})  # noqa: E731
OWNER_OF_M = lambda frm="machine": _st("ASSOCIATED_WITH", "PERSON", "reverse", alias="owner", **{"from": frm})  # noqa: E731
PDU_OF_M = lambda frm="machine": _st("CONNECTED_TO_PDU", "PDU", alias="pdu", **{"from": frm})  # noqa: E731


def _meas(alias="machine"):
    return [{"name": "machines", "fn": "count", "alias": alias},
            {"name": "power_w", "fn": "sum", "alias": alias, "field": "power_watts"},
            {"name": "ram_gb", "fn": "sum", "alias": alias, "field": "memory_in_gb"},
            {"name": "storage_tb", "fn": "sum", "alias": alias, "field": "storage_in_tb"}]


def _machine_cols(extra=()):
    cols = [{"alias": "machine"}, {"alias": "machine", "field": "hostname"}, {"alias": "machine", "field": "ip_address"},
            {"alias": "machine", "field": "positions"}, {"alias": "machine", "field": "power_watts"}]
    return cols + [{"alias": a} for a in extra]


# ---------------------------------------------------------------- parameter kinds
P_PERSON = dict(name="person", label="Person", kind="entity", entity="PERSON")
P_PERSON2 = dict(name="person2", label="Second person", kind="entity", entity="PERSON")
P_MACHINE = dict(name="machine", label="Machine", kind="entity", entity="MACHINE")
P_MACHINE2 = dict(name="machine2", label="Second machine", kind="entity", entity="MACHINE")
P_RAC = dict(name="rac", label="RAC", kind="entity", entity="RAC")
P_RAC2 = dict(name="rac2", label="Second RAC", kind="entity", entity="RAC")
P_PDU = dict(name="pdu", label="PDU", kind="entity", entity="PDU")
P_UPS = dict(name="ups", label="UPS", kind="entity", entity="UPS")
P_DB = dict(name="db", label="DB", kind="entity", entity="DB")
P_MCB = dict(name="mcb", label="MCB", kind="entity", entity="MCB")
P_SOCKET = dict(name="socket", label="Socket", kind="entity", entity="SOCKET")
P_DEPT = dict(name="department", label="Department", kind="choice", source="department")
P_ZONE = dict(name="zone", label="Zone", kind="choice", source="zone")
P_FIELD = dict(name="field", label="Missing information", kind="choice",
               options=[dict(value=f, label=config.FIELD_META.get(f, {}).get("label", f)) for f in config.MACHINE_COMPLETENESS_FIELDS])


# ---------------------------------------------------------------- spec builders
def _person_machines(p):
    return {"from": {"entity": "PERSON", "ids": [p["person"]]}, "expand": [M_OF_PERSON, RAC_OF_M()],
            "select": _machine_cols(["rac"]), "order_by": [{"by": "machine", "dir": "asc"}]}


def _person_count(p):
    return {"from": {"entity": "PERSON", "ids": [p["person"]]}, "expand": [M_OF_PERSON], "group_by": [S],
            "measures": [{"name": "machines", "fn": "count", "alias": "machine"}]}


def _person_power(p):
    return {"from": {"entity": "PERSON", "ids": [p["person"]]}, "expand": [M_OF_PERSON], "group_by": [S], "measures": _meas()}


def _person_racs(p):
    return {"from": {"entity": "PERSON", "ids": [p["person"]]}, "expand": [M_OF_PERSON, RAC_OF_M()], "group_by": ["rac"],
            "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                         {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]}


def _compare_people(p):
    return {"from": {"entity": "PERSON", "ids": [p["person"], p["person2"]]}, "expand": [M_OF_PERSON, RAC_OF_M()],
            "group_by": [S], "measures": _meas() + [{"name": "racs", "fn": "collect", "alias": "rac", "field": "rac_name"}],
            "compare": True}


def _person_missing(p):
    incomplete = dict(M_OF_PERSON, required=True, filter={"field": "missing_field_count", "op": "gt", "value": 0})
    return {"from": {"entity": "PERSON", "ids": [p["person"]]}, "expand": [incomplete],
            "select": [{"alias": "machine"}, {"alias": "machine", "field": "missing_field_count"},
                       {"alias": "machine", "field": "missing_fields"}],
            "order_by": [{"by": "machine.missing_field_count", "dir": "desc"}]}


def _machine_details(p):
    return {"from": {"entity": "MACHINE", "ids": [p["machine"]]},
            "expand": [OWNER_OF_M(S) | {"from": S}, RAC_OF_M(S) | {"from": S}, PDU_OF_M(S) | {"from": S}],
            "select": [{"alias": S}, {"alias": "owner"}, {"alias": "rac"}, {"alias": "pdu"}] +
                      [{"alias": S, "field": f} for f in ("hostname", "ip_address", "machine_model", "os", "memory_in_gb",
                                                          "storage_in_tb", "gpu_model", "power_watts", "power_source")]}


def _machine_path(p):
    return {"from": {"entity": "MACHINE", "ids": [p["machine"]]},
            "expand": [OWNER_OF_M(S) | {"from": S}, RAC_OF_M(S) | {"from": S}, PDU_OF_M(S) | {"from": S},
                       _st("CONNECTED_TO_SOCKET", "SOCKET", alias="socket"), _st("CONNECTED_TO_UPS", "UPS", alias="ups"),
                       _st("CONNECTED_TO_MCB", "MCB", alias="mcb"), _st("CONNECTED_TO_DB", "DB", alias="db")],
            "select": [{"alias": a} for a in (S, "owner", "rac", "pdu", "socket", "ups", "mcb", "db")]}


def _compare_machines(p):
    return {"from": {"entity": "MACHINE", "ids": [p["machine"], p["machine2"]]},
            "select": [{"alias": S}] + [{"alias": S, "field": f} for f in
                                        ("machine_model", "u_size", "memory_in_gb", "storage_in_tb", "cpu_model", "gpu_model",
                                         "power_watts", "power_source", "ip_address", "hostname")], "compare": True}


def _machines_missing(p):
    f = p["field"]
    if f not in config.MACHINE_COMPLETENESS_FIELDS:
        raise SpecError([dict(code="INVALID_PARAM", path="/params/field", message=f"Unknown field {f}.")])
    return {"from": {"entity": "MACHINE"}, "where": {"field": f, "op": "is_null"},
            "expand": [RAC_OF_M(S) | {"from": S}, OWNER_OF_M(S) | {"from": S}],
            "select": [{"alias": S}, {"alias": "rac"}, {"alias": "owner"}, {"alias": S, "field": "missing_fields"}],
            "order_by": [{"by": S, "dir": "asc"}]}


def _rac_machines(p):
    return {"from": {"entity": "RAC", "ids": [p["rac"]]}, "expand": [M_IN_RAC, OWNER_OF_M()],
            "select": [{"alias": "machine"}, {"alias": "owner"}, {"alias": "machine", "field": "positions"},
                       {"alias": "machine", "field": "hostname"}, {"alias": "machine", "field": "power_watts"}],
            "order_by": [{"by": "machine", "dir": "asc"}]}


def _rac_totals(p):
    return {"from": {"entity": "RAC", "ids": [p["rac"]]}, "expand": [M_IN_RAC], "group_by": [S],
            "select": [{"alias": S, "field": f} for f in ("total_u", "computed_used_u", "computed_remaining_u", "utilization_pct")],
            "measures": _meas()}


def _rac_power(p):
    return {"from": {"entity": "RAC", "ids": [p["rac"]]}, "expand": [M_IN_RAC], "group_by": [S],
            "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                         {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]}


def _rac_owners_all_racs(p):
    """Selection: people with >=1 machine in the RAC.  Calculation: ALL their machines in every RAC."""
    name = _rac_name(p)
    return {"from": {"entity": "PERSON"},
            "where": {"exists": {"path": [_st("ASSOCIATED_WITH", "MACHINE"), _st("INSTALLED_IN", "RAC", filter=_eq("rac_name", name))]}},
            "expand": [M_OF_PERSON, RAC_OF_M()], "group_by": [S], "select": [{"alias": S, "field": "department"}],
            "measures": [{"name": "machines_all_racs", "fn": "count", "alias": "machine"},
                         {"name": "power_w_all_racs", "fn": "sum", "alias": "machine", "field": "power_watts"},
                         {"name": "racs", "fn": "collect", "alias": "rac", "field": "rac_name"},
                         {"name": "machines_in_selected_rac", "fn": "count", "alias": "machine",
                          "filter": {"exists": {"path": [_st("INSTALLED_IN", "RAC", filter=_eq("rac_name", name))]}}}]}


def _compare_racs(p):
    return {"from": {"entity": "RAC", "ids": [p["rac"], p["rac2"]]}, "expand": [M_IN_RAC], "group_by": [S],
            "select": [{"alias": S, "field": f} for f in ("total_u", "computed_used_u", "utilization_pct")],
            "measures": _meas(), "compare": True}


def _pdu_machines(p):
    return {"from": {"entity": "PDU", "ids": [p["pdu"]]}, "expand": [M_ON_PDU, OWNER_OF_M(), RAC_OF_M()],
            "select": [{"alias": "machine"}, {"alias": "machine", "field": "power_watts"}, {"alias": "owner"}, {"alias": "rac"}],
            "order_by": [{"by": "machine", "dir": "asc"}]}


def _pdu_power(p):
    return {"from": {"entity": "PDU", "ids": [p["pdu"]]}, "expand": [M_ON_PDU], "group_by": [S],
            "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                         {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]}


def _ups_racs(p):
    return {"from": {"entity": "UPS", "ids": [p["ups"]]},
            "expand": [_st("CONNECTED_TO_UPS", "SOCKET", "reverse", alias="socket"), _st("CONNECTED_TO_SOCKET", "PDU", "reverse", alias="pdu"),
                       _st("CONNECTED_TO_PDU", "MACHINE", "reverse", alias="machine"), RAC_OF_M()],
            "group_by": ["rac"], "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                                              {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]}


def _chain_downstream(first_type, first_relation_chain):
    def build(p):
        key = first_type.lower()
        steps, alias_by_type = [], {}
        for rel, to in first_relation_chain:
            alias = to.lower()
            steps.append(_st(rel, to, "reverse", alias=alias))
        return {"from": {"entity": first_type, "ids": [p[key]]}, "expand": steps,
                "select": [{"alias": S}] + [{"alias": t.lower()} for _, t in first_relation_chain]}
    return build


def _dept_infra(p):
    return {"from": {"entity": "PERSON"}, "where": _eq("department", p["department"]),
            "expand": [M_OF_PERSON, RAC_OF_M(), PDU_OF_M("machine") | {"from": "machine"}],
            "select": [{"alias": a} for a in (S, "machine", "rac", "pdu")]}


def _dept_resources(p):
    return {"from": {"entity": "PERSON"}, "where": _eq("department", p["department"]), "expand": [M_OF_PERSON],
            "group_by": [{"alias": S, "field": "department"}],
            "measures": [{"name": "people", "fn": "count", "alias": S}] + _meas()}


def _rac_name(p):
    return p["_rac_name"]


# ---------------------------------------------------------------- catalogue
OPS = {
    "PERSON": [
        dict(id="machines", label="View associated machines", description="Every machine linked to this person, in every RAC.", params=[P_PERSON], build=_person_machines),
        dict(id="count", label="Count machines", description="How many machines the person is associated with.", params=[P_PERSON], build=_person_count),
        dict(id="power", label="Calculate recorded power", description="Machine count, RAM, storage and total recorded power rating.", params=[P_PERSON], build=_person_power),
        dict(id="racs", label="Show RAC distribution", description="Machines and recorded power per RAC.", params=[P_PERSON], build=_person_racs),
        dict(id="compare", label="Compare people", description="Side by side: machines, RAM, storage, power and RACs.", params=[P_PERSON, P_PERSON2], build=_compare_people),
        dict(id="missing", label="Find missing information", description="Which of this person's machines have incomplete records.", params=[P_PERSON], build=_person_missing),
    ],
    "MACHINE": [
        dict(id="details", label="View details", description="Owner, RAC, PDUs and key hardware attributes.", params=[P_MACHINE], build=_machine_details),
        dict(id="path", label="Show power path", description="Machine → PDU → socket → UPS → MCB → DB as recorded.", params=[P_MACHINE], build=_machine_path),
        dict(id="compare", label="Compare two machines", description="Side-by-side recorded attributes.", params=[P_MACHINE, P_MACHINE2], build=_compare_machines),
        dict(id="missing", label="Find machines missing a value", description="All machines where the chosen value is not recorded.", params=[P_FIELD], build=_machines_missing),
    ],
    "RAC": [
        dict(id="machines", label="List installed machines", description="Machines with owner, rack positions and recorded power.", params=[P_RAC], build=_rac_machines),
        dict(id="totals", label="Capacity and totals", description="Total/used/remaining U, machines, RAM, storage and recorded power.", params=[P_RAC], build=_rac_totals),
        dict(id="power", label="Calculate recorded power", description="Total recorded power rating of the machines in the RAC.", params=[P_RAC], build=_rac_power),
        dict(id="owners", label="People here — totals across all RACs", description="People with a machine in this RAC; their machine count and power across EVERY RAC.", params=[P_RAC], build=_rac_owners_all_racs),
        dict(id="compare", label="Compare two RACs", description="Capacity, machines, RAM, storage and recorded power.", params=[P_RAC, P_RAC2], build=_compare_racs),
    ],
    "PDU": [
        dict(id="machines", label="Machines connected", description="Machines connected to this PDU with owner and RAC.", params=[P_PDU], build=_pdu_machines),
        dict(id="power", label="Calculate recorded power", description="Machines and total recorded power connected to the PDU.", params=[P_PDU], build=_pdu_power),
    ],
    "SOCKET": [
        dict(id="machines", label="Machines served", description="PDU → machines reached through this socket.", params=[P_SOCKET],
             build=_chain_downstream("SOCKET", [("CONNECTED_TO_SOCKET", "PDU"), ("CONNECTED_TO_PDU", "MACHINE")])),
    ],
    "UPS": [
        dict(id="racs", label="Which RACs depend on it", description="RACs containing machines associated with the UPS.", params=[P_UPS], build=_ups_racs),
        dict(id="machines", label="Machines served", description="Machines reached socket → PDU → machine.", params=[P_UPS],
             build=_chain_downstream("UPS", [("CONNECTED_TO_UPS", "SOCKET"), ("CONNECTED_TO_SOCKET", "PDU"), ("CONNECTED_TO_PDU", "MACHINE")])),
    ],
    "MCB": [
        dict(id="machines", label="Machines served", description="Machines reached through UPS, socket and PDU.", params=[P_MCB],
             build=_chain_downstream("MCB", [("CONNECTED_TO_MCB", "UPS"), ("CONNECTED_TO_UPS", "SOCKET"), ("CONNECTED_TO_SOCKET", "PDU"), ("CONNECTED_TO_PDU", "MACHINE")])),
    ],
    "DB": [
        dict(id="machines", label="Everything downstream", description="MCB, UPS, socket, PDU and machines downstream of the DB.", params=[P_DB],
             build=_chain_downstream("DB", [("CONNECTED_TO_DB", "MCB"), ("CONNECTED_TO_MCB", "UPS"), ("CONNECTED_TO_UPS", "SOCKET"),
                                            ("CONNECTED_TO_SOCKET", "PDU"), ("CONNECTED_TO_PDU", "MACHINE")])),
    ],
    "DEPARTMENT": [
        dict(id="infrastructure", label="Show all infrastructure", description="People → machines → RAC and PDU for a department.", params=[P_DEPT], build=_dept_infra),
        dict(id="resources", label="Total machines, RAM, storage, power", description="Resources used by the department's people.", params=[P_DEPT], build=_dept_resources),
    ],
}
ENTITY_LABELS = {"PERSON": "Person", "MACHINE": "Machine", "RAC": "RAC (rack)", "PDU": "PDU", "SOCKET": "Socket", "UPS": "UPS",
                 "MCB": "MCB", "DB": "DB (distribution board)", "DEPARTMENT": "Department"}


# ---------------------------------------------------------------- ready-made questions
def _rank_people_machines(p):
    return {"from": {"entity": "PERSON"}, "expand": [M_OF_PERSON], "group_by": [S],
            "measures": [{"name": "machines", "fn": "count", "alias": "machine"}],
            "order_by": [{"by": "machines", "dir": "desc"}], "rank": True}


def _rank_people_power(p):
    return {"from": {"entity": "PERSON"}, "expand": [M_OF_PERSON], "group_by": [S],
            "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                         {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}],
            "order_by": [{"by": "power_w", "dir": "desc"}], "rank": True}


def _rank_racs_machines(p):
    return {"from": {"entity": "RAC"}, "expand": [M_IN_RAC], "group_by": [S],
            "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                         {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}],
            "order_by": [{"by": "machines", "dir": "desc"}], "rank": True}


def _missing_ip(p):
    return _machines_missing({"field": "ip_address"})


def _multi_rac(p):
    return {"from": {"entity": "PERSON"}, "expand": [M_OF_PERSON, RAC_OF_M()], "group_by": [S],
            "measures": [{"name": "rac_count", "fn": "count_distinct", "alias": "rac"},
                         {"name": "racs", "fn": "collect", "alias": "rac", "field": "rac_name"},
                         {"name": "machines", "fn": "count", "alias": "machine"}],
            "having": {"field": "rac_count", "op": "gt", "value": 1}}


def _all_racs_compare(p):
    return {"from": {"entity": "RAC"}, "expand": [M_IN_RAC], "group_by": [S],
            "select": [{"alias": S, "field": f} for f in ("total_u", "computed_used_u", "utilization_pct")],
            "measures": _meas(), "compare": True}


def _top_power(p):
    return {"from": {"entity": "MACHINE"}, "expand": [RAC_OF_M(S) | {"from": S}],
            "select": [{"alias": S}, {"alias": S, "field": "power_watts"}, {"alias": "rac"}],
            "order_by": [{"by": "subject.power_watts", "dir": "desc"}], "rank": True, "limit": int(p.get("top_n") or 5)}


def _incomplete(p):
    return {"from": {"entity": "MACHINE"}, "where": {"field": "missing_field_count", "op": "gt", "value": 0},
            "select": [{"alias": S}, {"alias": S, "field": "missing_field_count"}, {"alias": S, "field": "missing_fields"}],
            "order_by": [{"by": "subject.missing_field_count", "dir": "desc"}]}


def _zone_racs(p):
    return {"from": {"entity": "RAC"}, "where": _eq("zone", p["zone"]),
            "select": [{"alias": S}, {"alias": S, "field": "zone"}, {"alias": S, "field": "total_u"}, {"alias": S, "field": "machine_count"}],
            "order_by": [{"by": S, "dir": "asc"}]}


def _zone_machines(p):
    return {"from": {"entity": "RAC"}, "where": _eq("zone", p["zone"]), "expand": [M_IN_RAC],
            "select": [{"alias": S, "field": "zone"}, {"alias": S}, {"alias": "machine"}, {"alias": "machine", "field": "hostname"},
                       {"alias": "machine", "field": "ip_address"}, {"alias": "machine", "field": "positions"}],
            "order_by": [{"by": "machine", "dir": "asc"}]}


def _zone_machine_counts(p):
    return {"from": {"entity": "RAC"}, "expand": [M_IN_RAC],
            "group_by": [{"alias": S, "field": "zone"}],
            "measures": [{"name": "racs", "fn": "count_distinct", "alias": S},
                         {"name": "machines", "fn": "count_distinct", "alias": "machine"}]}


def _unplaced_racs(p):
    return {"from": {"entity": "RAC"}, "where": _eq("placed", False),
            "select": [{"alias": S}, {"alias": S, "field": "zone"}, {"alias": S, "field": "total_u"}, {"alias": S, "field": "machine_count"}],
            "order_by": [{"by": S, "dir": "asc"}]}


def _zone_emails(p):
    return {"from": {"entity": "RAC"}, "where": _eq("zone", p["zone"]),
            "expand": [M_IN_RAC, OWNER_OF_M()],
            "group_by": [{"alias": S, "field": "zone"}],
            "measures": [{"name": "email_ids", "fn": "count_distinct", "alias": "owner", "field": "email"},
                         {"name": "emails", "fn": "collect", "alias": "owner", "field": "email"}]}


def _zone_ips(p):
    return {"from": {"entity": "RAC"}, "where": _eq("zone", p["zone"]),
            "expand": [M_IN_RAC],
            "select": [{"alias": S, "field": "zone"}, {"alias": S}, {"alias": "machine"}, {"alias": "machine", "field": "ip_address"}],
            "order_by": [{"by": "machine", "dir": "asc"}]}


def _zone_dept_machines(p):
    return {"from": {"entity": "RAC"}, "where": _eq("zone", p["zone"]),
            "expand": [M_IN_RAC, _st("ASSOCIATED_WITH", "PERSON", "reverse", alias="owner", **{"from": "machine", "where": _eq("department", p["department"])})],
            "select": [{"alias": S, "field": "zone"}, {"alias": S}, {"alias": "machine"}, {"alias": "owner"}, {"alias": "owner", "field": "department"}],
            "order_by": [{"by": "machine", "dir": "asc"}]}


P_TOPN = dict(name="top_n", label="How many", kind="number", default=5, min=1, max=100)
READY = [
    dict(id="most_machines", title="Which person owns the most machines?", category="People", params=[], build=_rank_people_machines),
    dict(id="highest_power_person", title="Which person has the highest total recorded power rating?", category="People", params=[], build=_rank_people_power),
    dict(id="rac_most_machines", title="Which RAC contains the most machines?", category="RACs", params=[], build=_rank_racs_machines),
    dict(id="rac_power", title="What is the total recorded machine power rating of a RAC?", category="RACs", params=[P_RAC], build=_rac_power),
    dict(id="pdu_machines", title="Which machines are connected to a PDU?", category="PDUs", params=[P_PDU], build=_pdu_machines),
    dict(id="ups_racs", title="Which RACs contain machines associated with a UPS?", category="UPS", params=[P_UPS], build=_ups_racs),
    dict(id="missing_ip", title="Which machines have missing IP addresses?", category="Data completeness", params=[], build=_missing_ip),
    dict(id="multi_rac_people", title="Which people have machines across multiple RACs?", category="People", params=[], build=_multi_rac),
    dict(id="compare_machines", title="Compare two machines", category="Machines", params=[P_MACHINE, P_MACHINE2], build=_compare_machines),
    dict(id="compare_racs", title="Compare two RACs", category="RACs", params=[P_RAC, P_RAC2], build=_compare_racs),
    dict(id="compare_all_racs", title="Compare all RACs", category="RACs", params=[], build=_all_racs_compare),
    dict(id="person_machines", title="Show all machines belonging to a person", category="People", params=[P_PERSON], build=_person_machines),
    dict(id="dept_infra", title="Show all infrastructure associated with a department", category="Departments", params=[P_DEPT], build=_dept_infra),
    dict(id="rac_owners_all", title="People who own machines in a RAC — with their totals across ALL RACs", category="Cross-RAC", params=[P_RAC], build=_rac_owners_all_racs),
    dict(id="top_power", title="Top machines by recorded power rating", category="Power", params=[P_TOPN], build=_top_power),
    dict(id="incomplete", title="Which machines have incomplete records?", category="Data completeness", params=[], build=_incomplete),
    dict(id="zone_racs", title="List all RACs in a zone", category="Zones", params=[P_ZONE], build=_zone_racs),
    dict(id="zone_machines", title="List all machines in a zone", category="Zones", params=[P_ZONE], build=_zone_machines),
    dict(id="zone_machine_counts", title="Count all machines in each zone", category="Zones", params=[], build=_zone_machine_counts),
    dict(id="unplaced_racs", title="Show all unplaced RACs", category="Zones", params=[], build=_unplaced_racs),
    dict(id="zone_emails", title="How many email IDs are there in a zone?", category="Zones", params=[P_ZONE], build=_zone_emails),
    dict(id="zone_ips", title="Show all IP addresses in a zone", category="Zones", params=[P_ZONE], build=_zone_ips),
    dict(id="zone_dept_machines", title="List machines belonging to a department in a zone", category="Zones", params=[P_ZONE, P_DEPT], build=_zone_dept_machines),
]


# ---------------------------------------------------------------- public API
def departments(ds) -> list[str]:
    return sorted({str(ds.records[p].get("department")).strip() for p in ds.ids_by_type["PERSON"]
                   if ds.records[p].get("department") not in (None, "")})


def zones(ds) -> list[str]:
    return sorted({str(ds.records[r].get("zone")).strip() for r in ds.ids_by_type["RAC"]
                   if ds.records[r].get("zone") not in (None, "")})


def _param_view(ds, p):
    out = {k: v for k, v in p.items()}
    if p.get("source") == "department":
        out["options"] = [dict(value=d, label=d) for d in departments(ds)]
    elif p.get("source") == "zone":
        out["options"] = [dict(value=z, label=z) for z in zones(ds)]
    return out


def catalog(ds) -> dict:
    ents = []
    for etype, ops in OPS.items():
        ents.append(dict(type=etype, label=ENTITY_LABELS[etype],
                         operations=[dict(id=o["id"], label=o["label"], description=o["description"],
                                          params=[_param_view(ds, p) for p in o["params"]]) for o in ops]))
    ready = [dict(id=r["id"], title=r["title"], category=r["category"], params=[_param_view(ds, p) for p in r["params"]])
             for r in READY]
    return dict(entities=ents, ready_made=ready)


def _check_params(ds, params_def, params):
    issues, clean = [], {}
    for pd in params_def:
        n, v = pd["name"], (params or {}).get(pd["name"])
        if pd["kind"] == "entity":
            if not v or v not in ds.records or ds.type(v) != pd["entity"]:
                issues.append(dict(code="PARAM_REQUIRED", path=f"/params/{n}", message=f"Choose a {pd['label'].lower()}."))
            else:
                clean[n] = v
        elif pd["kind"] == "choice":
            if pd.get("options"):
                opts = [o["value"] for o in pd["options"]]
            elif pd.get("source") == "zone":
                opts = zones(ds)
            else:
                opts = departments(ds)
            if v not in opts:
                issues.append(dict(code="PARAM_REQUIRED", path=f"/params/{n}", message=f"Choose a value for {pd['label'].lower()}."))
            else:
                clean[n] = v
        elif pd["kind"] == "number":
            try:
                num = int(v if v not in (None, "") else pd.get("default", 5))
                if not pd.get("min", 1) <= num <= pd.get("max", 100):
                    raise ValueError
                clean[n] = num
            except (TypeError, ValueError):
                issues.append(dict(code="PARAM_INVALID", path=f"/params/{n}", message=f"{pd['label']} must be a whole number between {pd.get('min', 1)} and {pd.get('max', 100)}."))
    for a, b in (("person", "person2"), ("machine", "machine2"), ("rac", "rac2")):
        if a in clean and b in clean and clean[a] == clean[b]:
            issues.append(dict(code="PARAM_DUPLICATE", path=f"/params/{b}", message="Choose two different records to compare."))
    if issues:
        raise SpecError(issues)
    return clean


def _find(entity, op_id):
    if entity == "READY":
        return next((r for r in READY if r["id"] == op_id), None)
    return next((o for o in OPS.get(entity, []) if o["id"] == op_id), None)


def run(ds, access: Access, entity: str, operation: str, params: dict | None, page=None) -> dict:
    op = _find(entity, operation)
    if op is None:
        raise SpecError([dict(code="UNKNOWN_OPERATION", path="/operation", message=f"Unknown guided question {entity}/{operation}.")])
    clean = _check_params(ds, op["params"], params)
    if "rac" in clean:
        clean["_rac_name"] = ds.records[clean["rac"]].get("rac_name")
    spec = op["build"](clean)
    spec = {k: v for k, v in spec.items() if v is not None}
    title = op.get("title") or op["label"]
    spec["title"] = title
    result = execute(ds, spec, access, page or {}, True)
    result["guided"] = dict(entity=entity, operation=operation, params={k: v for k, v in clean.items() if not k.startswith("_")},
                            title=title, summary=_summary(ds, clean, op))
    return result


def _summary(ds, clean, op) -> str:
    bits = []
    for k, v in clean.items():
        if k.startswith("_"):
            continue
        bits.append(ds.display(v) if v in ds.records else str(v))
    return (op.get("title") or op["label"]) + (": " + " · ".join(bits) if bits else "")
