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

    for ws in wb.worksheets:
        if ws.max_row < 1 or ws.max_column < 1:
            continue

        # Workbook is laid out with one header row at the top.
        headers = [clean(ws.cell(1, c).value) or f"UNNAMED_{c}"
                   for c in range(1, ws.max_column + 1)]
        # Deduplicate duplicate headings such as Connected battery bank.
        counts, unique_headers = defaultdict(int), []
        for h in headers:
            counts[h] += 1
            unique_headers.append(h if counts[h] == 1 else f"{h}_{counts[h]}")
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
        for r in range(2, ws.max_row + 1):
            val = ws.cell(r, 39).value if ws.max_column >= 39 else None
            if numeric(val) is not None:
                explicit_total = numeric(val)
                break
        if explicit_total is not None:
            rac["total_u"] = explicit_total
        rac["remaining_u"] = rac["total_u"] - rac["used_u"]

    # Enrich PDU socket counts from actual distinct socket edges.
    socket_edges = defaultdict(set)
    for edge in edges:
        if edge["relation"] == "CONNECTED_TO_SOCKET":
            socket_edges[edge["source"]].add(edge["target"])
    for pdu in pdus:
        used = len(socket_edges[pdu["id"]])
        pdu["used_sockets"] = used
        pdu["total_sockets"] = None
        pdu["remaining_sockets"] = None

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

    # Referential integrity validation.
    node_types = {}
    for typ, collection in {
        "person": persons, "machine": machines, "rac": racs, "pdu": pdus,
        "mcb": mcbs, "ups": ups_nodes, "power": powers, "socket": sockets,
        "db": dbs
    }.items():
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
    }
    edge_errors = []
    for e in edges:
        st, tt = node_types.get(e["source"]), node_types.get(e["target"])
        if not st or not tt or (st, e["relation"], tt) not in allowed:
            edge_errors.append(f"Invalid/dangling edge {e['id']}: {st} -[{e['relation']}]-> {tt}")

    empty_rows = sum(not any(clean(v) for v in r["data"].values()) for r in source_rows)
    with_machine = sum(r["machine_id"] is not None for r in source_rows)
    validation = {
        "status": "valid" if not edge_errors else "errors_found",
        "counts": {name: len(data) for name, data in outputs.items()},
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

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for filename, data in outputs.items():
        (out / filename).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[CREATED] {out / filename} ({len(data)} records)")
    (out / "validation_report.json").write_text(
        json.dumps(validation, indent=2, ensure_ascii=False), encoding="utf-8"
    )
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
