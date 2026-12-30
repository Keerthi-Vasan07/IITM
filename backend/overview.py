"""Overview metrics and analytics datasets.  Every number is produced by the query engine
(never by the frontend) so it carries the same included/excluded/scope accounting."""
from __future__ import annotations

from . import config
from .engine import execute

S = "subject"


def _run(ds, access, spec):
    return execute(ds, spec, access, page={"size": config.LIMITS["max_page_size"]}, include_supporting=False)


def _metric(res, name):
    return next(c for c in res["calculations"] if c["name"] == name)


def overview(ds, access) -> dict:
    cards = []
    for etype, label in [("PERSON", "People"), ("MACHINE", "Machines"), ("RAC", "RACs"), ("PDU", "PDUs"),
                         ("SOCKET", "Sockets"), ("UPS", "UPS systems"), ("MCB", "MCBs"), ("DB", "DBs")]:
        r = _run(ds, access, {"from": {"entity": etype}, "measures": [{"name": "n", "fn": "count"}]})
        c = _metric(r, "n")
        cards.append(dict(key=etype.lower() + "_count", label=label, value=c["value"], unit=None,
                          status=c["status"], note=None, entity=etype))
    rac = _run(ds, access, {"from": {"entity": "RAC"}, "measures": [
        {"name": "cap", "fn": "sum", "field": "total_u"},
        {"name": "used", "fn": "sum", "field": "computed_used_u"},
        {"name": "rem", "fn": "sum", "field": "computed_remaining_u"},
        {"name": "pos", "fn": "sum", "field": "positions_used_u"},
        {"name": "nou", "fn": "sum", "field": "machines_missing_u_size"}]})
    cap, used, rem, pos, nou = (_metric(rac, n) for n in ("cap", "used", "rem", "pos", "nou"))
    cards.append(dict(key="rack_capacity_u", label="Total rack capacity", value=cap["value"], unit="U",
                      status=cap["status"], note=f"Across {cap['n_included']} RAC(s)"))
    note = None
    if nou["value"]:
        note = (f"{nou['value']} machine(s) have no recorded U size; recorded rack positions suggest "
                f"{pos['value']}U may be occupied.")
    cards.append(dict(key="occupied_u", label="Total occupied U", value=used["value"], unit="U",
                      status="partial" if nou["value"] else used["status"], note=note))
    cards.append(dict(key="remaining_u", label="Total remaining U", value=rem["value"], unit="U",
                      status="partial" if nou["value"] else rem["status"], note=note))
    pw = _run(ds, access, {"from": {"entity": "MACHINE"}, "measures": [
        {"name": "w", "fn": "sum", "field": "power_watts"}]})
    w = _metric(pw, "w")
    cards.append(dict(key="recorded_power_w", label="Total recorded machine power rating", value=w["value"],
                      unit="W", status=w["status"],
                      note=(f"{w['n_included']} of {w['n_scope']} machines have a recorded rating. "
                            "Rated values, not measured consumption.")))
    soc = _run(ds, access, {"from": {"entity": "PDU"}, "measures": [
        {"name": "t", "fn": "sum", "field": "total_sockets"}]})
    t = _metric(soc, "t")
    cards.append(dict(key="pdu_total_sockets", label="PDU total sockets", value=t["value"], unit="sockets",
                      status=t["status"],
                      note="Not recorded for any PDU in the dataset." if t["status"] == "unsupported" else None))
    racs = _run(ds, access, {
        "from": {"entity": "RAC"}, "expand": [{"relation": "INSTALLED_IN", "direction": "reverse", "to": "MACHINE"}],
        "group_by": [S], "select": [{"alias": S, "field": f} for f in
                                    ("total_u", "computed_used_u", "computed_remaining_u", "utilization_pct",
                                     "machines_missing_u_size", "positions_used_u")],
        "measures": [{"name": "machines", "fn": "count", "alias": "machine"}]})
    return dict(data_version=ds.version, cards=cards, racks=racs["rows"], rack_columns=racs["columns"])


def _bar(title, desc, spec, label, values, kind="bar"):
    return dict(title=title, description=desc, spec=spec, chart=dict(type=kind, label=label, values=values))


def analytics(ds, access) -> list[dict]:
    m_rev = {"relation": "INSTALLED_IN", "direction": "reverse", "to": "MACHINE"}
    own = {"relation": "ASSOCIATED_WITH", "direction": "forward", "to": "MACHINE"}
    meas = lambda a: [  # noqa: E731
        {"name": "machines", "fn": "count", "alias": a},
        {"name": "ram_gb", "fn": "sum", "alias": a, "field": "memory_in_gb"},
        {"name": "storage_tb", "fn": "sum", "alias": a, "field": "storage_in_tb"},
        {"name": "power_w", "fn": "sum", "alias": a, "field": "power_watts"}]
    defs = [
        _bar("RAC comparison", "Machines, RAM, storage, recorded power and U usage per RAC.",
             {"from": {"entity": "RAC"}, "expand": [dict(m_rev, alias="machine")], "group_by": [S],
              "select": [{"alias": S, "field": f} for f in ("total_u", "computed_used_u", "utilization_pct")],
              "measures": meas("machine")},
             f"{S}", ["machines", "ram_gb", "storage_tb", "power_w"]),
        _bar("Person-wise resources", "Machines, RAM, storage and recorded power per person.",
             {"from": {"entity": "PERSON"}, "expand": [dict(own, alias="machine")], "group_by": [S],
              "measures": meas("machine"), "order_by": [{"by": "power_w", "dir": "desc"}]},
             S, ["machines", "power_w", "ram_gb", "storage_tb"]),
        _bar("Department-wise resources", "Distinct machines per department of their associated people.",
             {"from": {"entity": "PERSON"}, "expand": [dict(own, alias="machine")],
              "group_by": [{"alias": S, "field": "department"}], "measures": meas("machine"),
              "order_by": [{"by": "power_w", "dir": "desc"}]},
             "subject.department", ["machines", "power_w", "ram_gb", "storage_tb"]),
        _bar("PDU utilisation", "Connected machines, linked sockets and recorded power per PDU.",
             {"from": {"entity": "PDU"},
              "expand": [{"alias": "machine", "relation": "CONNECTED_TO_PDU", "direction": "reverse", "to": "MACHINE"}],
              "group_by": [S], "select": [{"alias": S, "field": f} for f in
                                           ("linked_socket_count", "total_sockets", "socket_utilization_pct")],
              "measures": [{"name": "machines", "fn": "count", "alias": "machine"},
                           {"name": "power_w", "fn": "sum", "alias": "machine", "field": "power_watts"}]},
             S, ["machines", "power_w"]),
        _bar("Machine power ratings", "Recorded power rating of each machine (not measured consumption).",
             {"from": {"entity": "MACHINE"}, "expand": [{"alias": "rac", "relation": "INSTALLED_IN", "direction": "forward", "to": "RAC"}],
              "select": [{"alias": S}, {"alias": S, "field": "power_watts"}, {"alias": "rac"}],
              "order_by": [{"by": "subject.power_watts", "dir": "desc"}]},
             S, ["subject.power_watts"]),
    ]
    for fld, title in (("gpu_model", "GPU models"), ("cpu_model", "CPU models"), ("os", "Operating systems")):
        defs.append(_bar(f"Hardware: {title}", f"Number of machines per recorded {fld}.",
                         {"from": {"entity": "MACHINE"}, "group_by": [{"alias": S, "field": fld}],
                          "measures": [{"name": "machines", "fn": "count"}],
                          "order_by": [{"by": "machines", "dir": "desc"}]},
                         f"subject.{fld}", ["machines"]))
    defs.append(_bar("Storage and RAM per RAC", "Totals per RAC with included/excluded accounting.",
                     {"from": {"entity": "RAC"}, "expand": [dict(m_rev, alias="machine")], "group_by": [S],
                      "measures": [{"name": "ram_gb", "fn": "sum", "alias": "machine", "field": "memory_in_gb"},
                                   {"name": "storage_tb", "fn": "sum", "alias": "machine", "field": "storage_in_tb"}]},
                     S, ["ram_gb", "storage_tb"]))
    out = []
    for i, d in enumerate(defs):
        res = _run(ds, access, d["spec"])
        out.append(dict(id=f"A{i + 1:02d}", title=d["title"], description=d["description"],
                        chart=d["chart"], spec=d["spec"], columns=res["columns"], rows=res["rows"],
                        calculations=[{k: v for k, v in c.items() if k != "supporting"} for c in res["calculations"]],
                        warnings=res["warnings"]))
    return out
