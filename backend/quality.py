"""Data-quality validation over the loaded dataset (read-only; never modifies data)."""
from __future__ import annotations

import json
import re
from collections import defaultdict

from . import config
from .schema import build_schema
from .util import is_missing, natural_key, norm_text, to_number, token_key

SOURCE_WORDS = {"single": 1, "dual": 2, "double": 2, "triple": 3, "four": 4, "quad": 4}


def run_quality(ds) -> dict:
    issues = []

    def add(sev, cat, msg, eid=None, etype=None, **detail):
        issues.append(dict(severity=sev, category=cat, message=msg,
                           entity_id=eid, entity_type=etype or (ds.type(eid) if eid and ds.has(eid) else None),
                           entity_display=ds.display(eid) if eid and ds.has(eid) else None, detail=detail))

    # ---- identity / duplicates -------------------------------------------------
    for s in ds.shadowed:
        add("error", "duplicate_id", f"ID '{s['id']}' is used more than once; later record ignored by queries.",
            s["id"], s["type"], index=s["index"])
    mach = ds.ids_by_type["MACHINE"]
    by_num = defaultdict(list)
    for m in mach:
        v = ds.records[m].get("machine_number")
        if not is_missing(v):
            by_num[norm_text(v)].append(m)
    for key, ids in sorted(by_num.items()):
        if len(ids) > 1:
            add("error", "duplicate_record", f"Machine number '{ds.display(ids[0])}' appears on {len(ids)} machine records.",
                ids[0], "MACHINE", machine_ids=ids)
    by_ip = defaultdict(list)
    for m in mach:
        v = ds.records[m].get("ip_address")
        if not is_missing(v):
            by_ip[str(v).strip()].append(m)
    for ip, ids in sorted(by_ip.items()):
        if len(ids) > 1:
            add("warning", "duplicate_value", f"IP address value '{ip}' is recorded on {len(ids)} machines: "
                + ", ".join(ds.display(i) for i in ids), ids[0], "MACHINE", machine_ids=ids)
    by_host = defaultdict(list)
    for m in mach:
        v = ds.records[m].get("hostname")
        if not is_missing(v):
            by_host[norm_text(v)].append(m)
    for h, ids in sorted(by_host.items()):
        if len(ids) > 1:
            add("info", "duplicate_value", f"Hostname '{ds.records[ids[0]]['hostname']}' is shared by {len(ids)} machines.",
                ids[0], "MACHINE", machine_ids=ids)
    people = ds.ids_by_type["PERSON"]
    groups = defaultdict(list)
    for p in people:
        groups[token_key(ds.records[p].get("name", ""))].append(p)
    for k, ids in sorted(groups.items()):
        if k and len(ids) > 1:
            add("warning", "possible_duplicate_person",
                "Similar/identical person names on separate records (NOT merged): "
                + ", ".join(f"{ds.display(i)} [{i}]" for i in ids), ids[0], "PERSON", person_ids=ids)
    by_email = defaultdict(list)
    for p in people:
        v = ds.records[p].get("email")
        if not is_missing(v):
            by_email[norm_text(v)].append(p)
    for ids in (v for _, v in sorted(by_email.items())):
        if len(ids) > 1 and len({token_key(ds.records[i].get("name", "")) for i in ids}) > 1:
            add("warning", "possible_duplicate_person",
                "Different person records share one email address (NOT merged): "
                + ", ".join(f"{ds.display(i)} [{i}]" for i in ids), ids[0], "PERSON", person_ids=ids)
    for etype in ("PDU", "SOCKET", "UPS", "MCB", "DB"):
        disp = config.ENTITY_FILES[etype]["display"]
        g = defaultdict(list)
        for i in ds.ids_by_type[etype]:
            g[token_key(ds.records[i].get(disp, ""))].append(i)
        for k, ids in sorted(g.items()):
            if k and len(ids) > 1:
                add("info", "similar_names", f"{etype} records with names that differ only in order/punctuation "
                    "(NOT merged): " + ", ".join(ds.display(i) for i in ids), ids[0], etype, ids=ids)

    # ---- edges ------------------------------------------------------------------
    for b in ds.bad_edges:
        add("error", "missing_reference", f"Edge #{b['index']} cannot be used: {b['reason']}.",
            detail_edge=b["edge"])
    for d in ds.dup_edges:
        add("warning", "duplicate_edge", f"Edge {d['source']} -[{d['relation']}]-> {d['target']} is stored "
            "more than once (counted once).", d["source"], edge_ids=d["edge_ids"])
    expected = {(s, r, t) for s, r, t, _, _ in config.EXPECTED_RELATIONS}
    for triple, n in ds.relations.items():
        if triple not in expected:
            add("error", "invalid_connection", f"{n} edge(s) of type {triple[0]} -[{triple[1]}]-> {triple[2]} "
                "are not part of the documented relationship model.", None, None, triple=list(triple))
    for f in ds.missing_files:
        add("error", "missing_file", f"Data file {f} is missing.")

    # ---- machines -----------------------------------------------------------------
    for m in mach:
        miss = ds.value(m, "missing_fields")
        if miss:
            rel = [x for x in miss if x in config.MACHINE_COMPLETENESS_RELATIONS]
            sev = "warning" if any(x in miss for x in ("ip_address", "power_watts", "u_size", *rel)) else "info"
            add(sev, "missing_field", f"Incomplete record - missing: {', '.join(miss)}.", m, fields=miss)
        racs = ds.walk(m, [("INSTALLED_IN", "forward", "RAC")])
        if not racs:
            add("warning", "missing_relationship", "Machine is not installed in any RAC.", m, relation="INSTALLED_IN")
        elif len(racs) > 1:
            add("error", "duplicate_assignment", "Machine is installed in more than one RAC: "
                + ", ".join(ds.display(r) for r in racs), m)
        owners = ds.walk(m, [("ASSOCIATED_WITH", "reverse", "PERSON")])
        if not owners:
            add("warning", "missing_relationship", "Machine has no associated person.", m, relation="ASSOCIATED_WITH")
        elif len(owners) > 1:
            add("warning", "duplicate_assignment", "Machine is associated with several people: "
                + ", ".join(ds.display(p) for p in owners), m)
        pdus = ds.walk(m, [("CONNECTED_TO_PDU", "forward", "PDU")])
        if not pdus:
            add("warning", "missing_relationship", "Machine is not connected to any PDU.", m, relation="CONNECTED_TO_PDU")
        pw = ds.walk(m, [("POWERED_BY", "forward", "POWER")])
        if len(pw) != 1:
            add("warning", "missing_relationship", f"Machine has {len(pw)} power records (expected 1).", m)
        else:
            a, b = ds.records[m], ds.records[pw[0]]
            for fld in ("power_watts", "power_source"):
                if (a.get(fld) or "") != (b.get(fld) or ""):
                    add("warning", "inconsistent_resource", f"{fld} differs between machine record "
                        f"('{a.get(fld)}') and its power record ('{b.get(fld)}').", m, field=fld)
        src = str(ds.records[m].get("power_source") or "").lower()
        word = next((w for w in SOURCE_WORDS if w in src), None)
        if word and pdus and SOURCE_WORDS[word] != len(pdus):
            add("info", "inconsistent_resource", f"power_source says '{ds.records[m]['power_source']}' "
                f"({SOURCE_WORDS[word]} source) but {len(pdus)} PDU connection(s) are recorded - review.", m)
        for f in build_schema(ds)["entities"]["MACHINE"]["fields"]:
            if f["type"] == "number" and not f["computed"]:
                v = ds.records[m].get(f["name"])
                if not is_missing(v) and to_number(v) is None:
                    add("warning", "invalid_value", f"'{v}' in numeric field {f['name']} is not a number "
                        "(excluded from calculations).", m, field=f["name"], value=v)
        if ds.value(m, "ip_address_valid") is False:
            add("warning", "invalid_value", f"ip_address '{ds.records[m]['ip_address']}' is not a plain IPv4 address.",
                m, field="ip_address")

    # ---- racks ---------------------------------------------------------------------
    for r in ds.ids_by_type["RAC"]:
        rec = ds.records[r]
        used, rem = ds.value(r, "computed_used_u"), ds.value(r, "computed_remaining_u")
        if to_number(rec.get("used_u")) is not None and to_number(rec["used_u"]) != used:
            add("warning", "inconsistent_resource", f"Stored used_u={rec['used_u']} but machines add up to {used:g}U.", r)
        if to_number(rec.get("remaining_u")) is not None and rem is not None and to_number(rec["remaining_u"]) != rem:
            add("warning", "inconsistent_resource", f"Stored remaining_u={rec['remaining_u']} but computed {rem:g}U.", r)
        mm = ds.value(r, "machines_missing_u_size")
        if mm:
            add("warning", "missing_field", f"{mm} machine(s) have no recorded U size, so used U may be understated "
                f"(positions list shows {ds.value(r, 'positions_used_u')} occupied positions vs {used:g}U counted).", r)
        occupied = defaultdict(list)
        for m in ds.walk(r, [("INSTALLED_IN", "reverse", "MACHINE")]):
            pos = ds.records[m].get("positions") or []
            u = to_number(ds.records[m].get("u_size"))
            if u is not None and pos and len(pos) != int(u):
                add("warning", "inconsistent_resource", f"u_size={int(u)} but {len(pos)} rack position(s) listed.", m)
            for p in pos:
                occupied[p].append(m)
                n = re.match(r"^P(\d+)$", str(p))
                total = to_number(rec.get("total_u"))
                if n and total is not None and int(n.group(1)) > total:
                    add("error", "invalid_value", f"Position {p} is outside the rack's {int(total)}U.", m)
        for p, ms in sorted(occupied.items()):
            if len(ms) > 1:
                add("error", "duplicate_assignment", f"Rack position {p} in {ds.display(r)} is assigned to "
                    + ", ".join(ds.display(i) for i in ms) + ".", r, position=p)

    # ---- electrical chain ----------------------------------------------------------
    for p in ds.ids_by_type["PDU"]:
        if not ds.walk(p, [("INSTALLED_IN", "forward", "RAC")]):
            add("warning", "missing_relationship", "PDU is not installed in a RAC.", p)
        if not ds.walk(p, [("CONNECTED_TO_SOCKET", "forward", "SOCKET")]):
            add("warning", "missing_relationship", "PDU is not connected to a socket.", p)
    for s in ds.ids_by_type["SOCKET"]:
        pd = ds.walk(s, [("CONNECTED_TO_SOCKET", "reverse", "PDU")])
        if len(pd) > 1:
            add("warning", "duplicate_assignment", f"Socket is assigned to {len(pd)} PDUs: "
                + ", ".join(ds.display(i) for i in pd), s)
        elif not pd:
            add("info", "missing_relationship", "Socket is not connected to any PDU.", s)
        if not ds.walk(s, [("CONNECTED_TO_UPS", "forward", "UPS")]):
            add("warning", "missing_relationship", "Socket is not connected to a UPS.", s)
    for u in ds.ids_by_type["UPS"]:
        if not ds.walk(u, [("CONNECTED_TO_MCB", "forward", "MCB")]):
            add("warning", "missing_relationship", "UPS is not connected to an MCB.", u)
        if not (ds.records[u].get("battery_banks") or []):
            add("info", "missing_field", "UPS has no battery bank recorded.", u)
    for mc in ds.ids_by_type["MCB"]:
        dbs = ds.walk(mc, [("CONNECTED_TO_DB", "forward", "DB")])
        ups = ds.walk(mc, [("CONNECTED_TO_MCB", "reverse", "UPS")])
        if not dbs:
            add("warning", "missing_relationship", "MCB is not connected to a DB.", mc)
        if len(dbs) > 1:
            add("warning", "inconsistent_connection", f"MCB feeds {len(dbs)} DBs: "
                + ", ".join(ds.display(i) for i in dbs) + " (one MCB normally feeds one DB) - review.", mc)
        if len(ups) > 1:
            add("warning", "inconsistent_connection", f"MCB is fed by {len(ups)} UPS units: "
                + ", ".join(ds.display(i) for i in ups) + " - review.", mc)
    for d in ds.ids_by_type["DB"]:
        if not ds.walk(d, [("CONNECTED_TO_DB", "reverse", "MCB")]):
            add("info", "missing_relationship", "DB has no MCB connected.", d)

    # ---- not-recorded attributes & workbook rows that are not machines ---------------
    schema = build_schema(ds)
    coverage = []
    for etype, ent in schema["entities"].items():
        for f in ent["fields"]:
            if not f["computed"]:
                coverage.append(dict(entity=etype, field=f["name"], label=f["label"], type=f["type"],
                                     filled=f["filled"], missing=f["missing"], total=ent["count"],
                                     invalid_numeric=f["invalid_numeric"], sensitive=f["sensitive"]))
                if ent["count"] and f["filled"] == 0:
                    add("info", "unrecorded_attribute", f"{etype}.{f['name']} has no recorded value for any of "
                        f"{ent['count']} record(s); calculations that need it are reported as unsupported.", None, etype)
    for u in config.KNOWN_UNRECORDED:
        if not u.get("present_in_json_but_null"):
            add("info", "unrecorded_attribute", f"{u['entity']} {u['field']} is not recorded (source workbook column "
                f"'{u['workbook_column']}' is empty or absent).", None, u["entity"])
    sr = ds.data_dir / "source_rows.json"
    if sr.exists():
        try:
            rows = json.loads(sr.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            rows = []
        for r in rows:
            d = r.get("data", {})
            if not str(d.get("MACHINE NUMBER", "")).strip() and (str(d.get("MACHINE NAME", "")).strip()
                                                                  or str(d.get("NAME", "")).strip()):
                dev = str(d.get("MACHINE NAME", "")).strip() or str(d.get("NAME", "")).strip()
                add("info", "unmodelled_device", f"{r.get('source_sheet')} position {d.get('Position')}: '{dev}' "
                    "occupies a rack row but has no machine number (not a machine entity; its U is not counted).",
                    None, "RAC", sheet=r.get("source_sheet"), position=d.get("Position"), device=dev)

    sev_order = {"error": 0, "warning": 1, "info": 2}
    issues.sort(key=lambda i: (sev_order[i["severity"]], i["category"], natural_key(i["entity_id"] or "~"), i["message"]))
    for n, i in enumerate(issues, 1):
        i["id"] = f"DQ{n:04d}"
    by_sev, by_cat = defaultdict(int), defaultdict(int)
    for i in issues:
        by_sev[i["severity"]] += 1
        by_cat[i["category"]] += 1
    return dict(data_version=ds.version, total=len(issues), by_severity=dict(by_sev),
                by_category=dict(sorted(by_cat.items())), issues=issues, coverage=coverage,
                parse_status=dict(files=ds.file_counts, missing_files=ds.missing_files,
                                  bad_edges=len(ds.bad_edges), duplicate_edges=len(ds.dup_edges),
                                  duplicate_ids=len(ds.shadowed)))
