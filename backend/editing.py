"""Validated edits of machines, their power connections and their owners.

The workbook is the source of truth, so each change is turned into cell writes on the
original rows (see workbook.py).  Only fields whose value actually changed are written;
everything else in the workbook is left exactly as it was.

Deliberately NOT editable here (and reported as such by the API):
  * RAC assignment and rack position - they define *which workbook row/sheet* a machine
    lives on; moving them means restructuring rows, which stays an explicit Excel task.
  * PDUs / sockets that do not exist yet - new infrastructure is added in the workbook.
"""
from __future__ import annotations

import ipaddress
import logging
import re

_log = logging.getLogger(__name__)

import generate_json_v2 as gen

from . import connections
from .access import Access
from .idregistry import machine_key, person_key
from .util import is_missing, to_number
from .workbook import EditError, Sheet, WorkbookService

# field -> candidate workbook headers
MACHINE_COLUMNS = {
    "machine_number": ("MACHINE NUMBER",),
    "machine_name": ("MACHINE NAME",),
    "machine_model": ("MACHINE MODEL",),
    "u_model": ("U MODEL",),
    "hostname": ("hostname",),
    "ip_address": ("IP ADDRESS",),
    "nodes": ("Nodes",),
    "network_port_opened": ("Network port opened",),
    "os": ("OS",),
    "storage_in_tb": ("Storage in TB",),
    "memory_in_gb": ("memory in GB",),
    "cpu_model": ("CPU model",),
    "cpu_freq_mhz": ("CPU freq in MHz",),
    "gpu_model": ("GPU Model",),
    "gpu_details": ("GPU Details",),
    "power_source": ("Power source",),
    "power_watts": ("Power in (Watts)",),
    "asset_status": ("Asset status",),
}
CONNECTION_COLUMNS = {                      # edit field -> (entity, workbook headers)
    "pdu_1": ("PDU", ("Coonected PDU", "Connected PDU")),
    "pdu_2": ("PDU", ("Connected PDU-2",)),
    "socket_1": ("SOCKET", ("Connected socket",)),
    "socket_2": ("SOCKET", ("Connected socket-2",)),
}
PERSON_COLUMNS = {
    "name": ("NAME",), "department": ("DEPARTMENT",), "mobile_no": ("MOBILE NO",),
    "email": ("MAIL ID",), "alternate_contact": ("Alternate contact",),
}
CONTACT_FIELDS = {"mobile_no", "email", "alternate_contact"}
NUMERIC = {"storage_in_tb": (0, 100000), "memory_in_gb": (0, 1_000_000), "cpu_freq_mhz": (0, 100000),
           "power_watts": (0, 100000)}
TEXT_MAX = {"machine_number": 40, "machine_name": 120, "machine_model": 120, "u_model": 30, "hostname": 253,
            "ip_address": 200, "nodes": 200, "network_port_opened": 200, "os": 120, "cpu_model": 160,
            "gpu_model": 160, "gpu_details": 300, "power_source": 160, "asset_status": 80,
            "name": 160, "department": 160, "mobile_no": 80, "email": 300, "alternate_contact": 300}
_U_RE = re.compile(r"(\d+(?:\.\d+)?)\s*U\b", re.I)
_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
_HOST_RE = re.compile(r"^[A-Za-z0-9_]([A-Za-z0-9_.-]*[A-Za-z0-9_])?$")


def machine_columns(ds=None) -> dict:
    """Editable machine fields -> workbook headers: the built-in ones plus every dynamic attribute the
    generator discovered in the workbook (first source column)."""
    cols = dict(MACHINE_COLUMNS)
    if ds is not None:
        for key, meta in getattr(ds, "attributes", {}).get("machine", {}).items():
            if meta.get("columns"):
                cols.setdefault(key, (meta["columns"][0],))
    return cols


def person_columns(ds=None) -> dict:
    cols = dict(PERSON_COLUMNS)
    if ds is not None:
        for key, meta in getattr(ds, "attributes", {}).get("person", {}).items():
            if meta.get("columns"):
                cols.setdefault(key, (meta["columns"][0],))
    return cols


def editable_schema(ds=None) -> dict:
    """Field lists the UI uses to build the editor (no hardcoded duplicates on the frontend)."""
    return dict(machine=sorted(machine_columns(ds)), connections=sorted(CONNECTION_COLUMNS),
                person=sorted(person_columns(ds)), contact_fields=sorted(CONTACT_FIELDS | {
                    k for k, m in getattr(ds, "attributes", {}).get("person", {}).items() if m.get("sensitive")}),
                numeric={k: dict(min=v[0], max=v[1]) for k, v in NUMERIC.items()},
                read_only_reasons=dict(
                    rac="RAC assignment is defined by the workbook sheet the machine is on. "
                        "Move the rows in the workbook (Data management) to relocate a machine.",
                    positions="Rack positions are defined by the workbook rows. Edit the Position column in the workbook.",
                    u_size="U size is derived from the 'U model' text (e.g. 2U); edit U model instead."))


EXTRA_RULES = None            # set by the app: a metadata.Overrides instance (administrator rules per field)

# ------------------------------------------------------------------ validation helpers
def _issue(field, code, message):
    return dict(field=field, code=code, message=message)


def _norm(v):
    return gen.clean(v) if v is not None else ""


def _same(old, new) -> bool:
    a, b = to_number(_norm(old)), to_number(_norm(new))
    if a is not None and b is not None:
        return a == b                        # "750.0" and "750" are the same recorded value
    return _norm(old) == _norm(new)


def validate_machine_value(field, value, warnings):
    """Return (normalised value for the workbook | None for blank, issue | None)."""
    text = _norm(value)
    if len(text) > TEXT_MAX.get(field, 500):
        return None, _issue(field, "TOO_LONG", f"At most {TEXT_MAX.get(field, 500)} characters.")
    if EXTRA_RULES is not None:
        msg = EXTRA_RULES.check("MACHINE", field, text)
        if msg:
            return None, _issue(field, "RULE", msg)
    if field in NUMERIC:
        if text == "":
            return None, None
        n = to_number(text)
        lo, hi = NUMERIC[field]
        if n is None:
            return None, _issue(field, "NOT_NUMERIC", "Enter a plain number (e.g. 750 or 2.4) or leave blank.")
        if not lo <= n <= hi:
            return None, _issue(field, "OUT_OF_RANGE", f"Must be between {lo} and {hi}.")
        return (int(n) if float(n).is_integer() else n), None
    if field == "machine_number" and text == "":
        return None, _issue(field, "REQUIRED", "Machine number cannot be empty (it is the machine's identifier).")
    if field == "ip_address" and text:
        first = re.split(r"[\s,;(]", text, maxsplit=1)[0]
        try:
            ipaddress.ip_address(first)
        except ValueError:
            return None, _issue(field, "BAD_IP", "Enter a valid IPv4/IPv6 address (notes after the address are allowed).")
        if first != text:
            warnings.append(f"IP address contains extra text after {first}; kept as typed.")
    if field == "hostname" and text and not _HOST_RE.match(text):
        return None, _issue(field, "BAD_HOSTNAME", "Hostnames may contain letters, digits, '.', '-' and '_' only (no spaces).")
    if field == "u_model" and text and not _U_RE.search(text):
        warnings.append("U model has no 'nU' size (e.g. 2U): the machine's U size will be shown as not recorded.")
    return (text or None), None


def validate_person_value(field, value, warnings):
    text = _norm(value)
    if len(text) > TEXT_MAX.get(field, 500):
        return None, _issue(field, "TOO_LONG", f"At most {TEXT_MAX.get(field, 500)} characters.")
    if EXTRA_RULES is not None:
        msg = EXTRA_RULES.check("PERSON", field, text)
        if msg:
            return None, _issue(field, "RULE", msg)
    if field == "name" and not text:
        return None, _issue(field, "REQUIRED", "Person name cannot be empty.")
    if field == "email" and text:
        tokens = [t for t in re.split(r"[,\s;]+", text) if "@" in t]
        if tokens and not all(_EMAIL_RE.match(t) for t in tokens):
            return None, _issue(field, "BAD_EMAIL", "That does not look like a valid e-mail address.")
        if not tokens:
            warnings.append("E-mail has no '@' (kept as typed, as in the source workbook).")
    if field == "mobile_no" and text and not re.search(r"\d{5,}", text):
        warnings.append("Mobile number has fewer than 5 digits.")
    return (text or None), None


# ------------------------------------------------------------------ the edit
def save_machine(svc: WorkbookService, access: Access, machine_id: str, machine_changes: dict,
                 person_changes: dict | None = None, expected_version=None, confirm=False, dry_run=False,
                 source="digital-twin") -> dict:
    ds = svc.store.get()
    if machine_id not in ds.records or ds.type(machine_id) != "MACHINE":
        raise EditError("NOT_FOUND", f"No machine '{machine_id}'.", 404)
    rec = ds.records[machine_id]
    sheet_name, number = rec["source_sheet"], rec["machine_number"]
    machine_changes, person_changes = dict(machine_changes or {}), dict(person_changes or {})
    issues, warnings = [], []

    mcols, pcols = machine_columns(ds), person_columns(ds)
    unknown = [k for k in machine_changes if k not in mcols and k not in CONNECTION_COLUMNS]
    if unknown:
        raise EditError("FIELD_NOT_EDITABLE", "Not editable: " + ", ".join(sorted(unknown)), 400)

    # ---- machine / power fields
    plan_machine: dict[str, object] = {}
    for f, v in machine_changes.items():
        if f in CONNECTION_COLUMNS:
            etype, _ = CONNECTION_COLUMNS[f]
            current = _connected_name(ds, machine_id, f)
            text = _norm(v)
            if _same(current, text):
                continue
            if text:
                canon = _canonical_name(ds, etype, text)
                if canon is None:
                    issues.append(_issue(f, "UNKNOWN_" + etype, f"'{text}' is not an existing {etype}. "
                                                               f"New {etype}s are added in the workbook."))
                    continue
                text = canon
                if _rec_sheet(ds, etype, text) not in (None, sheet_name):
                    warnings.append(f"{text} is recorded in another RAC ({_rec_sheet(ds, etype, text)}).")
            plan_machine[f] = text or None
            continue
        if _same(rec.get(f), v):
            continue
        value, issue = validate_machine_value(f, v, warnings)
        if issue:
            issues.append(issue)
        else:
            plan_machine[f] = value
    p1 = plan_machine.get("pdu_1", _connected_name(ds, machine_id, "pdu_1"))
    p2 = plan_machine.get("pdu_2", _connected_name(ds, machine_id, "pdu_2"))
    if p1 and p2 and _norm(p1).casefold() == _norm(p2).casefold():
        issues.append(_issue("pdu_2", "DUPLICATE_PDU", "PDU 1 and PDU 2 are the same PDU; a machine connection is recorded once."))
    if "machine_number" in plan_machine:
        new_no = plan_machine["machine_number"]
        for other in ds.ids_by_type["MACHINE"]:
            o = ds.records[other]
            if other != machine_id and o["source_sheet"] == sheet_name and _norm(o["machine_number"]).casefold() == _norm(new_no).casefold():
                issues.append(_issue("machine_number", "DUPLICATE_MACHINE", f"{new_no} already exists in {sheet_name}."))
            elif other != machine_id and _norm(o["machine_number"]).casefold() == _norm(new_no).casefold():
                warnings.append(f"{new_no} also exists in {o['source_sheet']}.")

    # ---- person fields
    owners = set(ds.walk(machine_id, [("ASSOCIATED_WITH", "reverse", "PERSON")]))
    plan_person: dict[str, dict] = {}
    for pid, changes in person_changes.items():
        if pid not in owners:
            raise EditError("NOT_OWNER", f"{pid} is not recorded as an owner of {number}.", 400)
        prec = ds.records[pid]
        bad = [k for k in changes if k not in pcols]
        if bad:
            raise EditError("FIELD_NOT_EDITABLE", "Not editable: " + ", ".join(sorted(bad)), 400)
        plan: dict[str, object] = {}
        for f, v in changes.items():
            if _same(prec.get(f), v):
                continue
            value, issue = validate_person_value(f, v, warnings)
            if issue:
                issues.append(dict(issue, field=f"{pid}.{f}", person=pid))
            else:
                plan[f] = value
        if plan:
            new_name = plan.get("name", prec.get("name"))
            new_email = plan.get("email", prec.get("email"))
            new_key = person_key(sheet_name, new_name, new_email)
            if new_key != person_key(sheet_name, prec.get("name"), prec.get("email")):
                for other in ds.ids_by_type["PERSON"]:
                    o = ds.records[other]
                    if other != pid and person_key(o["source_sheet"], o.get("name"), o.get("email")) == new_key:
                        issues.append(dict(_issue(f"{pid}.name", "DUPLICATE_PERSON",
                                                  f"Another person record ({other}) in {sheet_name} already has this name and e-mail. "
                                                  "Records are never merged automatically."), person=pid))
            plan_person[pid] = plan
    if issues:
        raise EditError("VALIDATION", "Some values are not valid.", 422, issues=issues)
    if not plan_machine and not plan_person:
        return dict(changed=False, data_version=ds.version, warnings=warnings, written=[])

    written: list[str] = []

    def mutate(wb):
        if sheet_name not in wb.sheetnames:
            raise EditError("ROW_NOT_FOUND", f"Sheet '{sheet_name}' is missing from the workbook.", 409)
        sh = Sheet(wb[sheet_name])
        rows = sh.machine_rows(number)
        if not rows:
            raise EditError("ROW_NOT_FOUND", f"Machine {number} was not found in sheet '{sheet_name}'. "
                                              "Regenerate the data from the workbook.", 409)
        # person edits first (rows are located with the *old* name/e-mail)
        for pid, plan in plan_person.items():
            prec = ds.records[pid]
            prow = sh.person_rows(prec.get("name"), prec.get("email"))
            if not prow:
                raise EditError("ROW_NOT_FOUND", f"Rows for {prec.get('name')} not found in '{sheet_name}'.", 409)
            for f, v in plan.items():
                col = sh.col(*pcols[f])
                if not col:
                    raise EditError("NO_COLUMN", f"Workbook has no column for {f}.", 409)
                for r in prow:
                    sh.write(r, col, v)
                written.append(f"{pid}.{f}")
        for f, v in plan_machine.items():
            if f in CONNECTION_COLUMNS:
                col = sh.col(*CONNECTION_COLUMNS[f][1])
                targets = rows                      # branches are read from every row of the machine
            else:
                col = sh.col(*mcols[f])
                targets = rows if f == "machine_number" else rows[:1]   # generator reads attributes from the first row
            if not col:
                raise EditError("NO_COLUMN", f"Workbook has no column for {f}.", 409)
            for r in targets:
                sh.write(r, col, v)
            written.append(f)

    def rekeys(reg):
        if "machine_number" in plan_machine:
            reg.rekey_machine(machine_key(sheet_name, number), machine_key(sheet_name, plan_machine["machine_number"]))
        for pid, plan in plan_person.items():
            prec = ds.records[pid]
            reg.rekey("PERSON", person_key(sheet_name, prec.get("name"), prec.get("email")),
                      person_key(sheet_name, plan.get("name", prec.get("name")), plan.get("email", prec.get("email"))))

    summary = svc.apply(mutate, expected_version=expected_version, confirm=confirm, rekeys=rekeys, dry_run=dry_run,
                        source=source, action="machine.update", entity=dict(type="MACHINE", id=machine_id, display=number),
                        summary_text=f"Machine {number} updated: " + ", ".join(sorted(set(plan_machine) | {f"{p}.{k}" for p, pl in plan_person.items() for k in pl})))
    _log.info("save_machine entity=%s number=%s sheet=%s fields=%s status=%s",
              machine_id, number, sheet_name, written, "dry_run" if dry_run else "saved")
    return dict(summary, changed=not dry_run, written=written, warnings=warnings)


# ------------------------------------------------------------------ helpers
def _connected_name(ds, machine_id, field):
    """PDU 1/2 and socket 1/2 as recorded in the workbook columns of this machine's rows."""
    kind, branch = field.split("_")
    return connections.branches(ds, machine_id)[int(branch)].get("pdu" if kind == "pdu" else "socket", "")


def _canonical_name(ds, etype, text):
    field = {"PDU": "pdu_name", "SOCKET": "socket_name"}[etype]
    for eid in ds.ids_by_type[etype]:
        if _norm(ds.records[eid][field]).casefold() == text.casefold():
            return ds.records[eid][field]
    return None


def _rec_sheet(ds, etype, name):
    field = {"PDU": "pdu_name", "SOCKET": "socket_name"}[etype]
    for eid in ds.ids_by_type[etype]:
        if ds.records[eid][field] == name:
            return ds.records[eid].get("source_sheet")
    return None
