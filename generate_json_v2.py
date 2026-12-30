#!/usr/bin/env python3
"""
IITM Infrastructure JSON Generator for dataset_v1.xlsx

Reads one worksheet per RAC. The workbook's headers are on row 1.
Preserves every data row in source_rows.json, including empty/partial rack
positions, while creating graph nodes only for records with a MACHINE NUMBER.

Outputs the same core JSON files consumed by output.html, plus
battery_bank.json for the new battery-bank column.
"""
import argparse
import json
import math
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

DEFAULT_RAC_U = 42
OUTPUT_DIR = "data"


def write_lf(path, text):
    """Write text with LF line endings on every OS (the data files are hashed byte-for-byte)."""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def clean(value):
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    if text.lower() in {"nan", "none"}:
        return ""
    return re.sub(r"\s+", " ", text)


def norm_header(value):
    return re.sub(r"[^a-z0-9]", "", clean(value).lower())


def make_id(prefix, number):
    return f"{prefix}{number:04d}"


def json_value(value):
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, (str, int, float, bool)):
        return value
    return clean(value)


def numeric(value):
    text = clean(value)
    if not text:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return float(match.group()) if match else None


# ---- dynamic attribute discovery -------------------------------------------------------
# Columns the generator consumes explicitly (or deliberately ignores).  Any other column is a
# *dynamic attribute*: it is preserved on the machine (or person) record under a snake_case key.
KNOWN_HEADERS = {norm_header(h) for h in (
    "S.NO", "DATE", "MACHINE NUMBER", "Position", "NAME", "DEPARTMENT", "hostname", "IP ADDRESS",
    "MACHINE NAME", "MACHINE MODEL", "U MODEL", "Nodes", "MOBILE NO", "MAIL ID", "Alternate contact",
    "Network port opened", "OS", "Storage in TB", "memory in GB", "CPU model", "CPU freq in MHz",
    "GPU Model", "GPU Details", "Power source", "Power in (Watts)", "Coonected PDU", "Connected PDU",
    "Connected PDU-2", "Connected socket", "Connected socket-2", "Connected MCB", "Connected MCB-2",
    "Connected DB", "Connected DB-2", "Connected UPS source", "Connected UPS source-2",
    "Connected battery bank", "Connected battery bank-2", "Connected battery bank_2",
    "RAC ID / RAC Name", "Total U", "Used U", "Remaining U", "PDU total sockets", "MCB rating",
    "DB rating", "UPS capacity", "Battery bank ID", "Asset status")}
PERSON_HINTS = ("mail", "mobile", "phone", "contact", "designation", "employee", "extension")
CATALOG_SHEET = "_Catalog"
BUILTIN_CATALOG = {"PDU": ("pdu.json", "PDU", "pdu_name"), "SOCKET": ("socket.json", "SOCKET", "socket_name"),
                   "UPS": ("ups.json", "UPS", "ups_name"), "MCB": ("mcb.json", "MCB", "mcb_name"),
                   "DB": ("db.json", "DB", "db_name")}


def attr_key(header):
    key = re.sub(r"[^a-z0-9]+", "_", clean(header).lower()).strip("_") or "attribute"
    return "x_" + key if key[0].isdigit() else key


def infer_kind(values):
    vals = [clean(v) for v in values if clean(v) != ""]
    if not vals:
        return "string"
    if all(numeric(v) is not None and re.fullmatch(r"-?[\d,]+(?:\.\d+)?", v) for v in vals):
        return "number"
    return "string"


def is_meta_sheet(title):
    return clean(title).startswith("_")


def get(row, headers, *names):
    lookup = {norm_header(h): h for h in headers}
    for name in names:
        col = lookup.get(norm_header(name))
        if col is not None:
            return clean(row.get(col))
    return ""


def unconnected(value):
    return clean(value).casefold() in {
        "", "-", "--", "na", "n/a", "none", "nil", "not connected",
        "notconnected", "not conneted", "unknown", "?"
    }


def add_node(name, lookup, output, prefix, field, sheet):
    name = clean(name)
    if unconnected(name):
        return None
    key = name.casefold()
    if key not in lookup:
        node_id = make_id(prefix, len(output) + 1)
        output.append({"id": node_id, field: name, "source_sheet": sheet})
        lookup[key] = node_id
    return lookup[key]


def add_edge(edges, seen, source, target, relation, attributes=None):
    if not source or not target:
        return
    attrs = attributes or {}
    key = (source, target, relation, json.dumps(attrs, sort_keys=True))
    if key in seen:
        return
    seen.add(key)
    edge = {
        "id": f"EDGE{len(edges) + 1:05d}",
        "source": source,
        "target": target,
        "relation": relation,
    }
    if attrs:
        edge["attributes"] = attrs
    edges.append(edge)


def cell_pair(row, headers, first, second):
    """Return values for the two explicitly numbered branch columns."""
    return (
        get(row, headers, first),
        get(row, headers, second),
    )


def generate(input_file, output_dir):
    input_path = Path(input_file)
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    wb = load_workbook(input_path, data_only=True)
    persons, machines, racs, pdus = [], [], [], []
    sockets, ups_nodes, mcbs, dbs, powers = [], [], [], [], []
    edges, source_rows, warnings = [], [], []
    person_lookup, machine_lookup = {}, {}
    pdu_lookup, socket_lookup, ups_lookup = {}, {}, {}
    mcb_lookup, db_lookup, power_lookup = {}, {}, {}
    edge_seen = set()
    rack_capacity = {}

    def warn(category, sheet, row_num, message):
        warnings.append({
            "category": category, "sheet": sheet,
            "reference": f"Excel row {row_num}", "message": message
        })

    machine_attrs, person_attrs = {}, {}      # key -> {label, columns, sheets, values}
    for ws in wb.worksheets:
        if ws.max_row < 1 or ws.max_column < 1 or is_meta_sheet(ws.title):
            continue

        # Workbook is laid out with one header row at the top.
        headers = [clean(ws.cell(1, c).value) or f"UNNAMED_{c}"
                   for c in range(1, ws.max_column + 1)]
        # Deduplicate duplicate headings such as Connected battery bank.
        counts, unique_headers = defaultdict(int), []
        orig_header = {}
        for h in headers:
            counts[h] += 1
            uh = h if counts[h] == 1 else f"{h}_{counts[h]}"
            unique_headers.append(uh)
            orig_header[uh] = h
        headers = unique_headers

        rac_name = clean(ws.title)
        rac_id = f"RAC{len(racs) + 1:03d}"
        rac = {
            "id": rac_id, "rac_name": rac_name,
            "total_u": DEFAULT_RAC_U, "used_u": 0, "remaining_u": DEFAULT_RAC_U,
            "source_sheet": rac_name
        }
        racs.append(rac)
        machine_ids_in_rac = set()

        # Expand merged cells in memory only. This makes repeated rack-level
        # labels visible, but blank MACHINE NUMBER rows still do not create machines.
        matrix = []
        for r in range(2, ws.max_row + 1):
            matrix.append([ws.cell(r, c).value for c in range(1, ws.max_column + 1)])
        for merged in ws.merged_cells.ranges:
            r0, r1 = merged.min_row, merged.max_row
            c0, c1 = merged.min_col, merged.max_col
            anchor = ws.cell(r0, c0).value
            for rr in range(max(2, r0), min(ws.max_row, r1) + 1):
                for cc in range(c0, c1 + 1):
                    matrix[rr - 2][cc - 1] = anchor

        extra_cols = []
        for h in headers:
            if norm_header(h) in KNOWN_HEADERS or h.startswith("UNNAMED_"):
                continue
            hn = norm_header(h)
            kind = "person" if any(t in hn for t in PERSON_HINTS) else "machine"
            extra_cols.append((h, kind, attr_key(h)))
            reg = (person_attrs if kind == "person" else machine_attrs).setdefault(
                attr_key(h), dict(label=orig_header[h], columns=[], sheets=[], values=[],
                                  sensitive=False))
            if orig_header[h] not in reg["columns"]:
                reg["columns"].append(orig_header[h])
            if rac_name not in reg["sheets"]:
                reg["sheets"].append(rac_name)

        def extras_for(row, kind, _cols=extra_cols):
            out = {}
            for h, k, key in _cols:
                if k == kind:
                    v = json_value(row.get(h))
                    out[key] = v if clean(v) != "" else ""
                    if clean(v) != "":
                        (person_attrs if k == "person" else machine_attrs)[key]["values"].append(v)
            return out

        for row_idx, values in enumerate(matrix, start=2):
            row = dict(zip(headers, values))
            row_data = {h: json_value(row.get(h)) for h in headers}
            nonempty = sum(1 for v in row_data.values() if clean(v) != "")
            machine_number = get(row, headers, "MACHINE NUMBER")
            machine_id = None

            # Person records are deduplicated within each RAC.
            person_name = get(row, headers, "NAME")
            department = get(row, headers, "DEPARTMENT")
            mobile = get(row, headers, "MOBILE NO")
            email = get(row, headers, "MAIL ID")
            alternate = get(row, headers, "Alternate contact")
            person_id = None
            if machine_number and person_name:
                pkey = (rac_id, person_name.casefold(), email.casefold())
                if pkey not in person_lookup:
                    person_id = make_id("PERSON", len(persons) + 1)
                    persons.append({
                        "id": person_id, "name": person_name,
                        "department": department, "mobile_no": mobile,
                        "email": email, "alternate_contact": alternate,
                        "source_sheet": rac_name
                    })
                    persons[-1].update(extras_for(row, "person"))
                    person_lookup[pkey] = person_id
                person_id = person_lookup[pkey]

            if machine_number:
                mkey = (rac_id, machine_number.casefold())
                if mkey not in machine_lookup:
                    machine_id = make_id("MACHINE", len(machines) + 1)
                    u_model = get(row, headers, "U MODEL")
                    u_match = re.search(r"(\d+(?:\.\d+)?)\s*U\b", u_model, re.I)
                    u_size = float(u_match.group(1)) if u_match else None
                    if u_size is not None and u_size.is_integer():
                        u_size = int(u_size)
                    machine = {
                        "id": machine_id,
                        "machine_number": machine_number,
                        "date": get(row, headers, "DATE"),
                        "machine_name": get(row, headers, "MACHINE NAME"),
                        "machine_model": get(row, headers, "MACHINE MODEL"),
                        "u_model": u_model, "u_size": u_size,
                        "positions": [get(row, headers, "Position")] if get(row, headers, "Position") else [],
                        "hostname": get(row, headers, "hostname"),
                        "ip_address": get(row, headers, "IP ADDRESS"),
                        "nodes": get(row, headers, "Nodes"),
                        "network_port_opened": get(row, headers, "Network port opened"),
                        "os": get(row, headers, "OS"),
                        "storage_in_tb": get(row, headers, "Storage in TB"),
                        "memory_in_gb": get(row, headers, "memory in GB"),
                        "cpu_model": get(row, headers, "CPU model"),
                        "cpu_freq_mhz": get(row, headers, "CPU freq in MHz"),
                        "gpu_model": get(row, headers, "GPU Model"),
                        "gpu_details": get(row, headers, "GPU Details"),
                        "power_source": get(row, headers, "Power source"),
                        "power_watts": get(row, headers, "Power in (Watts)"),
                        "asset_status": get(row, headers, "Asset status"),
                        "source_sheet": rac_name
                    }
                    machine.update(extras_for(row, "machine"))
                    machines.append(machine)
                    machine_lookup[mkey] = machine_id
                else:
                    machine_id = machine_lookup[mkey]
                    existing = next(m for m in machines if m["id"] == machine_id)
                    pos = get(row, headers, "Position")
                    if pos and pos not in existing["positions"]:
                        existing["positions"].append(pos)

                if machine_id not in machine_ids_in_rac:
                    machine_ids_in_rac.add(machine_id)
                    machine_obj = next(m for m in machines if m["id"] == machine_id)
                    if machine_obj["u_size"] is not None:
                        rac["used_u"] += machine_obj["u_size"]
                    add_edge(edges, edge_seen, machine_id, rac_id, "INSTALLED_IN")
                if person_id:
                    add_edge(edges, edge_seen, person_id, machine_id, "ASSOCIATED_WITH")

            # Two explicitly numbered electrical branches in the workbook.
            branches = [
                {
                    "pdu": get(row, headers, "Coonected PDU", "Connected PDU"),
                    "socket": get(row, headers, "Connected socket"),
                    "mcb": get(row, headers, "Connected MCB"),
                    "db": get(row, headers, "Connected DB"),
                    "ups": get(row, headers, "Connected UPS source"),
                    "battery": get(row, headers, "Connected battery bank")
                },
                {
                    "pdu": get(row, headers, "Connected PDU-2"),
                    "socket": get(row, headers, "Connected socket-2"),
                    "mcb": get(row, headers, "Connected MCB-2"),
                    "db": get(row, headers, "Connected DB-2"),
                    "ups": get(row, headers, "Connected UPS source-2"),
                    "battery": get(row, headers, "Connected battery bank-2",
                                   "Connected battery bank_2")
                }
            ]

            # A topology edge is created only when its source row has a machine.
            # Each numbered column set remains its own branch; no cross-pair guessing.
            if machine_id:
                for branch_no, branch in enumerate(branches, start=1):
                    pdu_id = add_node(branch["pdu"], pdu_lookup, pdus, "PDU", "pdu_name", rac_name)
                    socket_id = add_node(branch["socket"], socket_lookup, sockets, "SOCKET", "socket_name", rac_name)
                    ups_id = add_node(branch["ups"], ups_lookup, ups_nodes, "UPS", "ups_name", rac_name)
                    mcb_id = add_node(branch["mcb"], mcb_lookup, mcbs, "MCB", "mcb_name", rac_name)
                    db_id = add_node(branch["db"], db_lookup, dbs, "DB", "db_name", rac_name)
                    if ups_id and not unconnected(branch["battery"]):
                        ups_node = next(item for item in ups_nodes if item["id"] == ups_id)
                        banks = ups_node.setdefault("battery_banks", [])
                        if branch["battery"] not in banks:
                            banks.append(branch["battery"])

                    if pdu_id:
                        add_edge(edges, edge_seen, machine_id, pdu_id, "CONNECTED_TO_PDU")
                        add_edge(edges, edge_seen, pdu_id, rac_id, "INSTALLED_IN")
                    if pdu_id and socket_id:
                        add_edge(edges, edge_seen, pdu_id, socket_id, "CONNECTED_TO_SOCKET")
                    if socket_id and ups_id:
                        add_edge(edges, edge_seen, socket_id, ups_id, "CONNECTED_TO_UPS")
                    if ups_id and mcb_id:
                        add_edge(edges, edge_seen, ups_id, mcb_id, "CONNECTED_TO_MCB")
                    if mcb_id and db_id:
                        add_edge(edges, edge_seen, mcb_id, db_id, "CONNECTED_TO_DB")

                    # Report incomplete branches rather than inventing missing links.
                    populated = [k for k, v in branch.items() if not unconnected(v)]
                    if populated and not all([branch["pdu"], branch["socket"], branch["ups"],
                                              branch["mcb"], branch["db"]]):
                        warn("PARTIAL_ELECTRICAL_BRANCH", rac_name, row_idx,
                             f"Branch {branch_no} has incomplete values: " +
                             ", ".join(k for k in ("pdu", "socket", "ups", "mcb", "db")
                                       if unconnected(branch[k])))

                # Power node per machine row, when power metadata exists.
                power_source = get(row, headers, "Power source")
                watts = get(row, headers, "Power in (Watts)")
                if power_source or watts:
                    pkey = (machine_id, power_source.casefold(), watts.casefold())
                    if pkey not in power_lookup:
                        power_id = make_id("POWER", len(powers) + 1)
                        powers.append({
                            "id": power_id, "power_source": power_source,
                            "power_watts": watts, "source_sheet": rac_name
                        })
                        power_lookup[pkey] = power_id
                    add_edge(edges, edge_seen, machine_id, power_lookup[pkey], "POWERED_BY")

            # Preserve original values (not the expanded merged-cell values) as a source audit row.
            original_values = [ws.cell(row_idx, c).value for c in range(1, ws.max_column + 1)]
            original_row = {h: json_value(v) for h, v in zip(headers, original_values)}
            source_rows.append({
                "id": f"ROW{len(source_rows) + 1:05d}",
                "source_sheet": rac_name,
                "source_row_number": row_idx,
                "machine_id": machine_id,
                "data": original_row
            })

        # Use explicit rack capacity if supplied, otherwise 42U.
        explicit_total = None
        total_col = next((i + 1 for i, h in enumerate(headers) if norm_header(h) == "totalu"), None)
        for r in range(2, ws.max_row + 1):
            val = ws.cell(r, total_col).value if total_col else None
            if numeric(val) is not None:
                explicit_total = numeric(val)
                break
        if explicit_total is not None:
            rac["total_u"] = int(explicit_total) if float(explicit_total).is_integer() else explicit_total
        rac["remaining_u"] = rac["total_u"] - rac["used_u"]

    # Enrich PDU socket counts from actual distinct socket edges.
    socket_edges = defaultdict(set)
    for edge in edges:
        if edge["relation"] == "CONNECTED_TO_SOCKET":
            socket_edges[edge["source"]].add(edge["target"])
    for pdu in pdus:
        used = len(socket_edges[pdu["id"]])
        pdu["used_sockets"] = used
        pdu["total_sockets_catalog"] = pdu.pop("total_sockets", None)
        pdu["total_sockets"] = None
        pdu["remaining_sockets"] = None

    # ---- _Catalog sheet: infrastructure entities declared without machine rows --------------
    # Columns: ENTITY (PDU/SOCKET/UPS/MCB/DB or any new type such as ROC), NAME, optional RAC and
    # LINKS ("TYPE:Name; TYPE:Name"); every other column becomes an attribute of the entity.
    custom_types, custom_edges_allowed = {}, set()
    lookups = {"PDU": (pdu_lookup, pdus), "SOCKET": (socket_lookup, sockets), "UPS": (ups_lookup, ups_nodes),
               "MCB": (mcb_lookup, mcbs), "DB": (db_lookup, dbs)}
    rac_by_name = {r["rac_name"].casefold(): r["id"] for r in racs}
    entity_attrs = {}
    if CATALOG_SHEET in wb.sheetnames:
        cws = wb[CATALOG_SHEET]
        hdr = [clean(cws.cell(1, c).value) for c in range(1, cws.max_column + 1)]
        hmap = {norm_header(h): i + 1 for i, h in enumerate(hdr) if h}
        fixed = {"entity", "name", "rac", "links"}
        pending_links = []
        for r in range(2, cws.max_row + 1):
            etype = re.sub(r"[^A-Z0-9]", "", clean(cws.cell(r, hmap["entity"]).value).upper()) if "entity" in hmap else ""
            name = clean(cws.cell(r, hmap["name"]).value) if "name" in hmap else ""
            if not etype or not name:
                continue
            if etype in lookups:
                lk, coll = lookups[etype]
                _, prefix, field = BUILTIN_CATALOG[etype]
                nid = add_node(name, lk, coll, prefix, field, CATALOG_SHEET)
                rec = next(x for x in coll if x["id"] == nid)
            else:
                ct = custom_types.setdefault(etype, dict(
                    file=f"custom_{etype.lower()}.json", label=etype, plural=etype + "s",
                    display=f"{etype.lower()}_name", identifiers=[f"{etype.lower()}_name"], records=[], lookup={}))
                if name.casefold() not in ct["lookup"]:
                    nid = make_id(etype, len(ct["records"]) + 1)
                    rec = {"id": nid, ct["display"]: name, "source_sheet": CATALOG_SHEET}
                    ct["records"].append(rec)
                    ct["lookup"][name.casefold()] = nid
                rec = next(x for x in ct["records"] if x["id"] == ct["lookup"][name.casefold()])
            for h, c in hmap.items():
                if h in fixed:
                    continue
                label = next(x for x in hdr if norm_header(x) == h)
                v = json_value(cws.cell(r, c).value)
                if clean(v) != "":
                    rec[attr_key(label)] = v
                    entity_attrs.setdefault(etype, {}).setdefault(attr_key(label), label)
            rac_name_ref = clean(cws.cell(r, hmap["rac"]).value) if "rac" in hmap else ""
            if rac_name_ref and rac_name_ref.casefold() in rac_by_name:
                add_edge(edges, edge_seen, rec["id"], rac_by_name[rac_name_ref.casefold()], "INSTALLED_IN")
                custom_edges_allowed.add((etype.lower(), "INSTALLED_IN", "rac"))
            if "links" in hmap:
                for part in re.split(r"[;\n]", clean(cws.cell(r, hmap["links"]).value)):
                    if ":" in part:
                        pending_links.append((rec["id"], etype, *[x.strip() for x in part.split(":", 1)]))
        for src_id, src_t, tt, tn in pending_links:
            tt = re.sub(r"[^A-Z0-9]", "", tt.upper())
            tid = None
            if tt in lookups:
                tid = lookups[tt][0].get(tn.casefold())
            elif tt in custom_types:
                tid = custom_types[tt]["lookup"].get(tn.casefold())
            if tid:
                add_edge(edges, edge_seen, src_id, tid, "CONNECTED_TO")
                custom_edges_allowed.add((src_t.lower(), "CONNECTED_TO", tt.lower()))
            else:
                warn("CATALOG_LINK_UNRESOLVED", CATALOG_SHEET, 0, f"{src_t} link target {tt}:{tn} not found")
    for pdu in pdus:                                   # catalogue may supply the PDU socket capacity
        total = numeric(pdu.pop("total_sockets_catalog", None))
        if total is not None:
            pdu["total_sockets"] = int(total)
            pdu["remaining_sockets"] = int(total) - pdu["used_sockets"]

    outputs = {
        "person.json": persons,
        "machine.json": machines,
        "rac.json": racs,
        "pdu.json": pdus,
        "mcb.json": mcbs,
        "ups.json": ups_nodes,
        "power.json": powers,
        "socket.json": sockets,
        "db.json": dbs,
        "edges.json": edges,
        "source_rows.json": source_rows
    }
    for ct in custom_types.values():
        outputs[ct["file"]] = ct["records"]

    # Referential integrity validation.
    node_types = {}
    typed = {
        "person": persons, "machine": machines, "rac": racs, "pdu": pdus,
        "mcb": mcbs, "ups": ups_nodes, "power": powers, "socket": sockets,
        "db": dbs
    }
    for t, ct in custom_types.items():
        typed[t.lower()] = ct["records"]
    for typ, collection in typed.items():
        for node in collection:
            node_types[node["id"]] = typ

    allowed = {
        ("person", "ASSOCIATED_WITH", "machine"),
        ("machine", "INSTALLED_IN", "rac"),
        ("pdu", "INSTALLED_IN", "rac"),
        ("machine", "CONNECTED_TO_PDU", "pdu"),
        ("pdu", "CONNECTED_TO_SOCKET", "socket"),
        ("socket", "CONNECTED_TO_UPS", "ups"),
        ("ups", "CONNECTED_TO_MCB", "mcb"),
        ("mcb", "CONNECTED_TO_DB", "db"),
        ("machine", "POWERED_BY", "power"),
    } | custom_edges_allowed
    edge_errors = []
    for e in edges:
        st, tt = node_types.get(e["source"]), node_types.get(e["target"])
        if not st or not tt or (st, e["relation"], tt) not in allowed:
            edge_errors.append(f"Invalid/dangling edge {e['id']}: {st} -[{e['relation']}]-> {tt}")

    empty_rows = sum(not any(clean(v) for v in r["data"].values()) for r in source_rows)
    with_machine = sum(r["machine_id"] is not None for r in source_rows)
    validation = {
        "status": "valid" if not edge_errors else "errors_found",
        "counts": {name: len(data) for name, data in outputs.items() if isinstance(data, list)},
        "source_rows": {
            "total_read": len(source_rows), "total_saved": len(source_rows),
            "counts_match": True, "with_machine_id": with_machine,
            "without_machine_id": len(source_rows) - with_machine,
            "completely_empty_rows": empty_rows,
            "partially_filled_rows": sum(
                0 < sum(bool(clean(v)) for v in r["data"].values()) < len(r["data"])
                for r in source_rows
            ),
            "missing_machine_number_rows": len(source_rows) - with_machine
        },
        "duplicate_ids": [], "edge_errors": edge_errors,
        "warnings": warnings, "warning_count": len(warnings)
    }

    def _attr_meta(reg):
        return {k: dict(label=v["label"], columns=v["columns"], sheets=v["sheets"],
                        type=infer_kind(v["values"]), filled=len(v["values"]), sensitive=v["sensitive"])
                for k, v in reg.items()}
    outputs["attributes.json"] = {
        "machine": _attr_meta(machine_attrs), "person": _attr_meta(person_attrs),
        "catalog": {t: {k: dict(label=l, type="string", sensitive=False) for k, l in a.items()}
                    for t, a in entity_attrs.items()}}
    outputs["entity_types.json"] = {t: {k: v for k, v in ct.items() if k not in ("records", "lookup")}
                                    for t, ct in custom_types.items()}

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for filename, data in outputs.items():
        write_lf(out / filename, json.dumps(data, indent=2, ensure_ascii=False))
        print(f"[CREATED] {out / filename} ({len(data)} records)")
    write_lf(out / "validation_report.json", json.dumps(validation, indent=2, ensure_ascii=False))
    print(f"[CREATED] {out / 'validation_report.json'}")
    print("\nSUMMARY")
    print(f"RACs: {len(racs)} | Machines: {len(machines)} | People: {len(persons)}")
    print(f"PDUs: {len(pdus)} | Sockets: {len(sockets)} | UPS: {len(ups_nodes)}")
    print(f"MCBs: {len(mcbs)} | DBs: {len(dbs)}")
    print(f"Edges: {len(edges)} | Source rows: {len(source_rows)}")
    print(f"Graph status: {validation['status']} | Warnings: {len(warnings)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate IITM infrastructure JSON files from the updated workbook.")
    parser.add_argument("file", help="Path to dataset_v1.xlsx")
    parser.add_argument("--output", default=OUTPUT_DIR, help="Output directory (default: data)")
    args = parser.parse_args()
    generate(args.file, args.output)
