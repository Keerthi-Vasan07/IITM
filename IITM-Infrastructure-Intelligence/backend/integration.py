"""Read-only 3D projection and guarded Excel-backed edits for the unified app.

The workbook remains the editable source of truth. JSON graph files are regenerated
from a temporary workbook before either the workbook or graph is replaced.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

from . import access, config

_EDIT_LOCK = threading.RLock()

MACHINE_COLUMNS = {
    "machine_number": "MACHINE NUMBER", "date": "DATE",
    "machine_name": "MACHINE NAME", "machine_model": "MACHINE MODEL",
    "u_model": "U MODEL", "hostname": "hostname", "ip_address": "IP ADDRESS",
    "nodes": "Nodes", "network_port_opened": "Network port opened", "os": "OS",
    "storage_in_tb": "Storage in TB", "memory_in_gb": "memory in GB",
    "cpu_model": "CPU model", "cpu_freq_mhz": "CPU freq in MHz",
    "gpu_model": "GPU Model", "gpu_details": "GPU Details",
    "power_source": "Power source", "power_watts": "Power in (Watts)",
    "asset_status": "Asset status",
}
PERSON_COLUMNS = {
    "name": "NAME", "department": "DEPARTMENT", "mobile_no": "MOBILE NO",
    "email": "MAIL ID", "alternate_contact": "Alternate contact",
}


def _norm(value: object) -> str:
    return "".join(ch.lower() for ch in str(value or "") if ch.isalnum())


def snapshot(dataset, contact_access):
    records = {}
    for kind, ids in dataset.ids_by_type.items():
        rows = []
        for eid in ids:
            rec = dict(dataset.records[eid])
            if not contact_access:
                for field in config.SENSITIVE_FIELDS:
                    if field in rec and rec[field] not in (None, ""):
                        rec[field] = access.MASK
            rows.append(rec)
        records[kind] = rows
    return {"data_version": dataset.version, "records": records, "edges": dataset.edges,
            "counts": {k: len(v) for k, v in records.items()}}


def _generator(root: Path):
    path = root / "generate_json_v2.py"
    spec = importlib.util.spec_from_file_location("iitm_generate_json_v2", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Infrastructure JSON generator is missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.generate


def update_from_workbook(data_dir: Path, dataset, machine_id: str, machine_updates: dict,
                         person_updates: dict | None = None, person_id: str | None = None):
    """Apply a narrow field update to source workbook and atomically regenerate JSON."""
    data_dir = Path(data_dir)
    project_root = Path(__file__).resolve().parent.parent
    workbook = Path(os.environ.get("IITM_WORKBOOK_PATH", project_root / "dataset_v1.xlsx"))
    if not workbook.is_file():
        raise FileNotFoundError(f"Source workbook not found: {workbook}")
    unknown = set(machine_updates) - set(MACHINE_COLUMNS) - {"connected_pdu_ids"}
    if unknown:
        raise ValueError("Unsupported machine fields: " + ", ".join(sorted(unknown)))
    person_updates = person_updates or {}
    unknown_person = set(person_updates) - set(PERSON_COLUMNS)
    if unknown_person:
        raise ValueError("Unsupported person fields: " + ", ".join(sorted(unknown_person)))
    if not machine_updates and not person_updates:
        raise ValueError("No editable fields were supplied")

    source_rows_path = data_dir / "source_rows.json"
    source_rows = json.loads(source_rows_path.read_text(encoding="utf-8"))
    machine_rows = [r for r in source_rows if r.get("machine_id") == machine_id]
    if not machine_rows:
        raise KeyError(f"No source workbook rows found for {machine_id}")
    machine_row = next((r for r in machine_rows if r.get("data", {}).get("MACHINE NUMBER")), machine_rows[0])
    if "machine_number" in machine_updates:
        target_number = str(machine_updates["machine_number"]).strip().casefold()
        rack_ids = {e["target"] for e in dataset.edges if e.get("source") == machine_id and e.get("relation") == "INSTALLED_IN"}
        for other_id in dataset.ids_by_type.get("MACHINE", []):
            if other_id == machine_id:
                continue
            other = dataset.records[other_id]
            other_racks = {e["target"] for e in dataset.edges if e.get("source") == other_id and e.get("relation") == "INSTALLED_IN"}
            if rack_ids & other_racks and str(other.get("machine_number", "")).strip().casefold() == target_number:
                raise ValueError("That machine number already exists in this RAC.")

    person_row_ids = set()
    if person_updates:
        if not person_id:
            raise ValueError("person_id is required when person fields are edited")
        machine_ids = {e["target"] for e in dataset.edges
                       if e.get("source") == person_id and e.get("relation") == "ASSOCIATED_WITH"}
        person_row_ids = {r.get("id") for r in source_rows if r.get("machine_id") in machine_ids}
        if not person_row_ids:
            raise KeyError(f"No source rows found for {person_id}")
        current_person = dataset.records.get(person_id, {})
        target_name = str(person_updates.get("name", current_person.get("name", ""))).strip().casefold()
        target_email = str(person_updates.get("email", current_person.get("email", ""))).strip().casefold()
        source_sheet = current_person.get("source_sheet")
        for other_id in dataset.ids_by_type.get("PERSON", []):
            if other_id == person_id:
                continue
            other = dataset.records[other_id]
            if other.get("source_sheet") == source_sheet and str(other.get("name", "")).strip().casefold() == target_name and str(other.get("email", "")).strip().casefold() == target_email:
                raise ValueError("This edit would collide with another Person record; records are never merged automatically.")

    pdu_names = {r["id"]: r.get("pdu_name", "") for r in dataset.records.values()
                 if dataset.type_of.get(r.get("id")) == "PDU"}
    connected_pdu_ids = machine_updates.get("connected_pdu_ids")
    if connected_pdu_ids is not None:
        if not isinstance(connected_pdu_ids, list) or len(connected_pdu_ids) > 2:
            raise ValueError("connected_pdu_ids must contain at most two PDU IDs")
        if len(set(connected_pdu_ids)) != len(connected_pdu_ids):
            raise ValueError("A PDU cannot be assigned twice to the same machine")
        if any(pid not in pdu_names for pid in connected_pdu_ids):
            raise ValueError("One or more PDU IDs do not exist")

    from openpyxl import load_workbook
    with _EDIT_LOCK, tempfile.TemporaryDirectory(prefix="iitm-update-", dir=workbook.parent) as tmp:
        tmp = Path(tmp)
        candidate_workbook = tmp / workbook.name
        shutil.copy2(workbook, candidate_workbook)
        wb = load_workbook(candidate_workbook)

        def set_cell(row_ref, header_label, value):
            ws = wb[row_ref["source_sheet"]]
            row_number = int(row_ref["source_row_number"])
            header_cells = { _norm(ws.cell(1, c).value): c for c in range(1, ws.max_column + 1) }
            col = header_cells.get(_norm(header_label))
            if col is None:
                raise KeyError(f"Workbook column not found: {header_label}")
            # Workbook uses merged cells for some owner/contact columns. Always
            # write the merged range's anchor cell rather than a read-only child.
            anchor_row, anchor_col = row_number, col
            for merged in ws.merged_cells.ranges:
                if merged.min_row <= row_number <= merged.max_row and merged.min_col <= col <= merged.max_col:
                    anchor_row, anchor_col = merged.min_row, merged.min_col
                    break
            ws.cell(anchor_row, anchor_col).value = value

        for field, value in machine_updates.items():
            if field == "connected_pdu_ids":
                names = [pdu_names[x] for x in connected_pdu_ids]
                set_cell(machine_row, "Coonected PDU", names[0] if names else "")
                set_cell(machine_row, "Connected PDU-2", names[1] if len(names) > 1 else "")
            else:
                set_cell(machine_row, MACHINE_COLUMNS[field], value)
        if person_updates:
            for row_ref in source_rows:
                if row_ref.get("id") in person_row_ids:
                    for field, value in person_updates.items():
                        set_cell(row_ref, PERSON_COLUMNS[field], value)
        wb.save(candidate_workbook)

        out_dir = tmp / "generated"
        _generator(project_root)(candidate_workbook, out_dir)
        # Stage graph files beside their destinations so final replacements are
        # atomic even when the workbook and JSON directory are on different volumes.
        staged = []
        for generated in out_dir.iterdir():
            target = data_dir / generated.name
            stage = data_dir / ("." + generated.name + ".pending")
            shutil.copy2(generated, stage)
            staged.append((stage, target))
        # Replace the source workbook only after the full graph has regenerated
        # and every output file has been staged successfully.
        os.replace(candidate_workbook, workbook)
        for stage, target in staged:
            os.replace(stage, target)

    return {"machine_id": machine_id, "person_id": person_id, "updated_machine_fields": sorted(machine_updates),
            "updated_person_fields": sorted(person_updates)}
