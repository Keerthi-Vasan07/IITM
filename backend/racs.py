"""RAC (= worksheet), machine, person and infrastructure-entity operations on the real workbook.

Every function here is a transaction on the central XLSX (WorkbookService.apply): the workbook is
changed, JSON is regenerated, IDs are re-mapped through the stable-ID registry and the change is
audited.  Nothing is stored only in SQLite / the browser.

Worksheet layout (as in the supplied workbook)
  row 1 = headers; one row per rack unit with its ``Position`` (P42 ... P1, top to bottom); a machine
  occupies consecutive rows; its machine / owner / power columns are merged across those rows.
  "Slot" columns (S.NO, Position, RAC meta) belong to the rack unit and never move with a machine.

Deletion policy (RAC/worksheet): the worksheet is *archived*, never silently destroyed - a backup of the whole
workbook is taken, the sheet is saved to ``storage/archive/*.xlsx`` with a JSON manifest (RAC id, placement,
machines), the RAC id is retired in the registry (never reused) and the 3D placement is kept so a
restore returns the RAC to the same spot.
"""
from __future__ import annotations

import json
import re
from copy import copy
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

import generate_json_v2 as gen

from . import config, connections, editing, sheets as sheets_mod
from .idregistry import Registry, _cf, machine_key, person_key
from .logging_config import get_logger, log_perf, now_ms
from .util import natural_key
from .workbook import EditError, WorkbookService

_wb_log = get_logger("WORKBOOK")

SLOT_COLUMNS = {"sno", "position", "racidracname", "totalu", "usedu", "remainingu", "zone"}
DEFAULT_HEADERS = [
    "S.NO", "DATE", "MACHINE NUMBER", "Position", "NAME", "DEPARTMENT", "hostname", "IP ADDRESS", "MACHINE NAME",
    "MACHINE MODEL", "U MODEL", "Nodes", "MOBILE NO", "MAIL ID", "Alternate contact", "Network port opened", "OS",
    "Storage in TB", "memory in GB", "CPU model", "CPU freq in MHz", "GPU Model", "GPU Details", "Power source",
    "Power in (Watts)", "Coonected PDU", "Connected PDU-2", "Connected socket", "Connected socket-2", "Connected MCB",
    "Connected MCB-2", "Connected DB", "Connected DB-2", "Connected UPS source", "Connected UPS source-2",
    "Connected battery bank", "Connected battery bank-2", "RAC ID / RAC Name", "Total U", "Used U", "Remaining U",
    "PDU total sockets", "MCB rating", "DB rating", "UPS capacity", "Battery bank ID", "Asset status", "ZONE"]
BAD_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")
POS_RE = re.compile(r"^\s*P?\s*(\d+)\s*$", re.I)
ENTITY_COLUMNS = {                       # entity type -> workbook headers that name it
    "PDU": ("Coonected PDU", "Connected PDU", "Connected PDU-2"),
    "SOCKET": ("Connected socket", "Connected socket-2"),
    "UPS": ("Connected UPS source", "Connected UPS source-2"),
    "MCB": ("Connected MCB", "Connected MCB-2"),
    "DB": ("Connected DB", "Connected DB-2"),
}
PERSON_HEADERS = {"name": "NAME", "department": "DEPARTMENT", "mobile_no": "MOBILE NO", "email": "MAIL ID",
                  "alternate_contact": "Alternate contact"}
MAX_U = 120


# ------------------------------------------------------------------ small helpers
def _h(v):
    return gen.norm_header(gen.clean(v))


def header_map(ws) -> dict:
    """normalised header -> 1-based column (first occurrence)."""
    out = {}
    for c in range(1, ws.max_column + 1):
        k = _h(ws.cell(1, c).value)
        if k and k not in out:
            out[k] = c
    return out


def col_of(ws, *names, create=False):
    hm = header_map(ws)
    for n in names:
        c = hm.get(_h(n))
        if c:
            return c
    if create:
        c = ws.max_column + 1
        ws.cell(1, c).value = names[0]
        src = ws.cell(1, 1)
        ws.cell(1, c)._style = copy(src._style)
        return c
    return None


def _anchor_map(ws) -> dict:
    a = {}
    for rng in ws.merged_cells.ranges:
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                a[(r, c)] = (rng.min_row, rng.min_col)
    return a


def eff(ws, r, c, anchors=None):
    anchors = anchors if anchors is not None else _anchor_map(ws)
    ar, ac = anchors.get((r, c), (r, c))
    return ws.cell(ar, ac).value


def slot_rows(ws) -> dict:
    """Rack unit number -> worksheet row, from the Position column."""
    pc = col_of(ws, "Position")
    out = {}
    if pc:
        for r in range(2, ws.max_row + 1):
            m = POS_RE.match(gen.clean(ws.cell(r, pc).value))
            if m:
                out.setdefault(int(m.group(1)), r)
    return out


def sheet_capacity(ws) -> int:
    tc = col_of(ws, "Total U")
    if tc:
        for r in range(2, ws.max_row + 1):
            n = gen.numeric(ws.cell(r, tc).value)
            if n:
                return int(n)
    return config.DEFAULT_RACK_U


def machine_columns(ws) -> list[int]:
    return [c for c in range(1, ws.max_column + 1)
            if ws.cell(1, c).value is not None and _h(ws.cell(1, c).value) not in SLOT_COLUMNS]


def occupancy(ws) -> dict:
    """U -> machine number for every rack unit that has a machine number (merged ranges expanded)."""
    mc = col_of(ws, "MACHINE NUMBER")
    anchors = _anchor_map(ws)
    out = {}
    if not mc:
        return out
    for u, r in slot_rows(ws).items():
        n = gen.clean(eff(ws, r, mc, anchors))
        if n:
            out[u] = n
    return out


def machine_rows_in(ws, number) -> list[int]:
    mc = col_of(ws, "MACHINE NUMBER")
    anchors = _anchor_map(ws)
    key = gen.clean(number).casefold()
    return [r for r in range(2, ws.max_row + 1) if mc and key and gen.clean(eff(ws, r, mc, anchors)).casefold() == key]


def validate_sheet_name(name, existing, ignore=None):
    name = (name or "").strip()
    if not name:
        raise EditError("INVALID_NAME", "A RAC name is required.", 422)
    if len(name) > 31:
        raise EditError("INVALID_NAME", "A worksheet name can have at most 31 characters.", 422)
    if BAD_SHEET_CHARS.search(name) or name.startswith("'") or name.endswith("'"):
        raise EditError("INVALID_NAME", "A RAC name cannot contain  [ ] : * ? / \\  or start/end with an apostrophe.", 422)
    if name.startswith("_"):
        raise EditError("INVALID_NAME", "Names starting with '_' are reserved for system sheets.", 422)
    if any(e.casefold() == name.casefold() and e != ignore for e in existing):
        raise EditError("DUPLICATE_RAC", f"A worksheet/RAC named '{name}' already exists.", 409)
    return name


def validate_total_u(v):
    n = gen.numeric(v)
    if n is None or not float(n).is_integer() or not 1 <= n <= MAX_U:
        raise EditError("INVALID_CAPACITY", f"Total U must be a whole number between 1 and {MAX_U}.", 422)
    return int(n)


def _first_rac_sheet(wb):
    for ws in wb.worksheets:
        if not ws.title.startswith("_"):
            return ws
    return None


def _rac_by_id(svc, rac_id):
    ds = svc.store.get()
    if rac_id not in ds.records or ds.type(rac_id) != "RAC":
        raise EditError("NOT_FOUND", f"No RAC '{rac_id}'.", 404)
    return ds, ds.records[rac_id]


def _new_id(svc, kind, key):
    return Registry.load(svc.data_dir).ids.get(kind, {}).get(key)


def _fill_slots(ws, total_u, top=None):
    """Write S.NO / Position for rack units top..1 starting at the first free data row."""
    sc, pc = col_of(ws, "S.NO", create=True), col_of(ws, "Position", create=True)
    r = 2
    for u in range(top or total_u, 0, -1):
        ws.cell(r, sc).value = str(u)
        ws.cell(r, pc).value = f"P{u}"
        r += 1


def get_sheet_zone_value(ws) -> str | None:
    """Return the trimmed ZONE cell value (row 2) from a RAC worksheet, or None if missing/blank."""
    zc = col_of(ws, "ZONE", create=False)
    if not zc:
        return None
    v = gen.clean(ws.cell(2, zc).value)
    return v or None


def set_sheet_zone_value(ws, zone_name: str | None) -> bool:
    """Set the authoritative ZONE value on row 2 of a RAC worksheet WITHOUT modifying headers.

    Strict header preservation rule:
    - If a ZONE column already exists, update its row 2 data cell only.
    - If an existing worksheet does NOT have a ZONE column, never add or rename headers.
    """
    val = (zone_name or "").strip() or None
    zc = col_of(ws, "ZONE", create=False)
    if zc is None:
        if val is not None:
            _wb_log.debug("Sheet '%s' has no ZONE column; headers preserved unchanged", ws.title)
        return False
    cur = gen.clean(ws.cell(2, zc).value) or None
    changed = (cur != val)
    if changed:
        ws.cell(2, zc).value = val
    return changed


def sync_rac_zones_to_workbook(svc: WorkbookService, zone_by_sheet: dict[str, str | None]) -> bool:
    """Persist authoritative 3D zone names into existing Excel ZONE columns only (headers immutable)."""
    if not svc.available or not zone_by_sheet:
        return False
    t0 = now_ms()
    # Fast check against cached workbook to avoid unnecessary writes/transactions.
    try:
        wb_ro, _, _ = sheets_mod._workbooks(svc)
    except Exception:
        _wb_log.exception("Failed to read workbook while checking ZONE sync")
        return False
    needs_update = False
    for sh_name, zname in zone_by_sheet.items():
        if sh_name in wb_ro.sheetnames and not sh_name.startswith("_"):
            ws_ro = wb_ro[sh_name]
            if col_of(ws_ro, "ZONE", create=False) is None:
                continue  # preserve existing worksheet headers strictly
            cur = get_sheet_zone_value(ws_ro)
            desired = (zname or "").strip() or None
            if cur != desired:
                needs_update = True
                break
    if not needs_update:
        _wb_log.debug("Workbook ZONE sync skipped (no changes needed)")
        return False

    changed_sheets = []

    def mutate(wb):
        for sh_name, zname in zone_by_sheet.items():
            if sh_name in wb.sheetnames and not sh_name.startswith("_"):
                if set_sheet_zone_value(wb[sh_name], zname):
                    changed_sheets.append(sh_name)
        return dict(zone_synced_sheets=changed_sheets)

    try:
        svc.apply(mutate, source="digital-twin", action="rac.zone_sync",
                  summary_text="Synchronized ZONE attribute from 3D Digital Twin")
        if changed_sheets:
            _wb_log.info("Workbook ZONE updated for sheet(s): %s", ", ".join(changed_sheets))
        log_perf("Workbook ZONE sync", now_ms() - t0, f"sheets={len(changed_sheets)}")
        return bool(changed_sheets)
    except Exception:
        _wb_log.exception("Workbook ZONE sync FAILED")
        return False


# ------------------------------------------------------------------ RAC (worksheet) operations
def create_rac(svc: WorkbookService, name: str, total_u=42, source="digital-twin", expected_revision=None) -> dict:
    total_u = validate_total_u(total_u)
    created = {}

    def mutate(wb):
        nm = validate_sheet_name(name, wb.sheetnames)
        tmpl = _first_rac_sheet(wb)
        ws = wb.create_sheet(nm)
        headers = [tmpl.cell(1, c).value for c in range(1, tmpl.max_column + 1)] if tmpl else DEFAULT_HEADERS
        for c, h in enumerate(headers, start=1):
            ws.cell(1, c).value = h
            if tmpl:
                ws.cell(1, c)._style = copy(tmpl.cell(1, c)._style)
        if tmpl:
            for letter, dim in tmpl.column_dimensions.items():
                if dim.width:
                    nd = ws.column_dimensions[letter]
                    nd.width, nd.min, nd.max = dim.width, dim.min, dim.max
            ws.row_dimensions[1].height = tmpl.row_dimensions[1].height
        _fill_slots(ws, total_u)
        tc = col_of(ws, "Total U", create=True)
        ws.cell(2, tc).value = total_u
        created["sheet"] = nm
        return dict(sheet=nm)

    summary = svc.apply(mutate, expected_revision=expected_revision, source=source, action="rac.create",
                        summary_text=f"RAC {name.strip()} created ({total_u} U)", entity=dict(type="RAC", display=name.strip()))
    rid = _new_id(svc, "RAC", _cf(created["sheet"]))
    return dict(summary, rac_id=rid, sheet=created["sheet"], total_u=total_u, placed=False)


def update_rac(svc, rac_id, name=None, total_u=None, source="digital-twin", expected_revision=None) -> dict:
    ds, rec = _rac_by_id(svc, rac_id)
    old = rec["source_sheet"]
    if name is None and total_u is None:
        raise EditError("NOTHING_TO_DO", "Give a new name and/or a new capacity.", 400)
    if total_u is not None:
        total_u = validate_total_u(total_u)
    changes = []

    def mutate(wb):
        if old not in wb.sheetnames:
            raise EditError("ROW_NOT_FOUND", f"Worksheet '{old}' is missing from the workbook.", 409)
        ws = wb[old]
        if total_u is not None and total_u != sheet_capacity(ws):
            _resize_rack(ws, total_u)
            changes.append(f"capacity -> {total_u} U")
        if name is not None and name.strip() != old:
            ws.title = validate_sheet_name(name, wb.sheetnames, ignore=old)
            changes.append(f"renamed -> {ws.title}")
        return dict(changes=changes)

    def rekeys(reg):
        if name is not None and name.strip() != old:
            reg.rename_sheet(old, name.strip())

    if name is not None:
        validate_sheet_name(name, [s for s in _sheet_names(svc)], ignore=old)
    summary = svc.apply(mutate, expected_revision=expected_revision, rekeys=rekeys, source=source, action="rac.update",
                        summary_text=f"RAC {old} updated", entity=dict(type="RAC", id=rac_id, display=old))
    summary["rac_id"] = rac_id
    summary["changes"] = list(changes)
    return summary


def _sheet_names(svc):
    wb, _, _ = sheets_mod._workbooks(svc)
    return wb.sheetnames


def _resize_rack(ws, new_total):
    """Grow (add rack units at the top) or shrink (remove EMPTY top units); capacity lives in 'Total U'."""
    slots = slot_rows(ws)
    cur = max(slots) if slots else 0
    occ = occupancy(ws)
    if new_total < cur:
        blocked = sorted(occ[u] for u in occ if u > new_total)
        if blocked:
            raise EditError("CAPACITY_BELOW_USED", f"Cannot reduce to {new_total} U: machines are installed above it "
                            f"({', '.join(dict.fromkeys(blocked))}). Move them first.", 422, machines=list(dict.fromkeys(blocked)))
        rows = sorted(slots[u] for u in slots if u > new_total)
        for r in reversed(rows):
            sheets_mod._structural(ws, dict(op="deleteRows", at=r - 1, count=1))
    elif new_total > cur:
        add = new_total - cur
        first = min(slots.values()) if slots else 2
        sheets_mod._structural(ws, dict(op="insertRows", at=first - 1, count=add))
        sc, pc = col_of(ws, "S.NO", create=True), col_of(ws, "Position", create=True)
        for i, u in enumerate(range(new_total, cur, -1)):
            ws.cell(first + i, sc).value = str(u)
            ws.cell(first + i, pc).value = f"P{u}"
    tc = col_of(ws, "Total U", create=True)
    for r in range(2, ws.max_row + 1):
        ws.cell(r, tc).value = None
    ws.cell(2, tc).value = new_total


def archive_dir(svc) -> Path:
    return svc.storage_dir / "archive"


def delete_rac(svc, rac_id, confirm=False, source="digital-twin", expected_revision=None) -> dict:
    ds, rec = _rac_by_id(svc, rac_id)
    sheet = rec["source_sheet"]
    machines = [dict(id=m, number=ds.records[m].get("machine_number"), positions=ds.records[m].get("positions"))
                for m in ds.walk(rac_id, [("INSTALLED_IN", "reverse", "MACHINE")])]
    if not confirm:
        raise EditError("CONFIRM_REQUIRED", f"Deleting RAC {sheet} archives its worksheet and removes its "
                        f"{len(machines)} machine(s) from the live inventory (the archive and a backup are kept; "
                        "the RAC can be restored). Confirm to continue.", 409, machines=machines, archived_as=sheet)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    arch_name = f"{stamp}_{re.sub(r'[^A-Za-z0-9_.-]', '_', sheet)}"

    def mutate(wb):
        if sheet not in wb.sheetnames:
            raise EditError("ROW_NOT_FOUND", f"Worksheet '{sheet}' is missing from the workbook.", 409)
        if len([s for s in wb.sheetnames if not s.startswith("_")]) <= 1:
            raise EditError("LAST_RAC", "The workbook must keep at least one RAC worksheet.", 422)
        archive_dir(svc).mkdir(parents=True, exist_ok=True)
        out = Workbook()
        out.remove(out.active)
        copy_sheet(wb[sheet], out.create_sheet(sheet))
        out.save(archive_dir(svc) / (arch_name + ".xlsx"))
        manifest = dict(rac_id=rac_id, sheet=sheet, archived=datetime.now().isoformat(timespec="seconds"), machines=machines,
                        total_u=rec.get("total_u"), file=arch_name + ".xlsx")
        try:
            lay = json.loads((svc.storage_dir / "layout.json").read_text(encoding="utf-8")).get("racks", {}).get(rac_id)
        except (OSError, ValueError):
            lay = None
        manifest["layout"] = lay
        (archive_dir(svc) / (arch_name + ".json")).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        del wb[sheet]
        return dict(archive=arch_name)

    summary = svc.apply(mutate, expected_revision=expected_revision, confirm=True, source=source, action="rac.delete",
                        summary_text=f"RAC {sheet} archived (worksheet removed, {len(machines)} machine(s) archived)",
                        entity=dict(type="RAC", id=rac_id, display=sheet))
    return dict(summary, rac_id=rac_id, archive=arch_name, machines=machines)


def list_archives(svc) -> list[dict]:
    out = []
    d = archive_dir(svc)
    if d.exists():
        for p in sorted(d.glob("*.json"), reverse=True):
            try:
                m = json.loads(p.read_text(encoding="utf-8"))
                m["id"] = p.stem
                out.append(m)
            except ValueError:
                continue
    return out


def restore_rac(svc, archive_id, source="digital-twin") -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", archive_id or ""):
        raise EditError("BAD_ARCHIVE", "Invalid archive id.", 400)
    man_p, x_p = archive_dir(svc) / (archive_id + ".json"), archive_dir(svc) / (archive_id + ".xlsx")
    if not man_p.exists() or not x_p.exists():
        raise EditError("NOT_FOUND", "No such archive.", 404)
    man = json.loads(man_p.read_text(encoding="utf-8"))

    def mutate(wb):
        if man["sheet"] in wb.sheetnames:
            raise EditError("DUPLICATE_RAC", f"A worksheet named '{man['sheet']}' exists; rename it before restoring.", 409)
        src = load_workbook(x_p)[man["sheet"]]
        copy_sheet(src, wb.create_sheet(man["sheet"]))

    summary = svc.apply(mutate, source=source, action="rac.restore", summary_text=f"RAC {man['sheet']} restored from archive",
                        entity=dict(type="RAC", display=man["sheet"]))
    return dict(summary, sheet=man["sheet"], rac_id=_new_id(svc, "RAC", _cf(man["sheet"])))


def copy_sheet(src, dst):
    for row in src.iter_rows():
        for c in row:
            if c.__class__.__name__ == "MergedCell":
                continue
            n = dst.cell(c.row, c.column)
            n.value = c.value
            if c.has_style:               # style *objects*: style ids are only valid inside one workbook
                n.font, n.fill, n.border = copy(c.font), copy(c.fill), copy(c.border)
                n.alignment, n.number_format, n.protection = copy(c.alignment), c.number_format, copy(c.protection)
    for rng in src.merged_cells.ranges:
        dst.merge_cells(str(rng))
    for letter, dim in src.column_dimensions.items():
        nd = dst.column_dimensions[letter]
        nd.width, nd.min, nd.max = dim.width, dim.min, dim.max
    for r, dim in src.row_dimensions.items():
        if dim.height:
            dst.row_dimensions[r].height = dim.height


# ------------------------------------------------------------------ machines
def _machine_values(fields: dict, person: dict | None, power: dict | None, ds=None, ws=None):
    """header -> value for the machine's columns, validated with the same rules as editing."""
    warnings, issues, out = [], [], {}
    colmap = editing.machine_columns(ds) if ds else editing.MACHINE_COLUMNS
    for f, v in (fields or {}).items():
        if f not in colmap:
            issues.append(editing._issue(f, "UNKNOWN_FIELD", f"'{f}' is not a known machine attribute."))
            continue
        val, issue = editing.validate_machine_value(f, v, warnings)
        if issue:
            issues.append(issue)
        elif val is not None:
            out[colmap[f]] = val
    for f, v in (person or {}).items():
        if f not in PERSON_HEADERS:
            issues.append(editing._issue(f, "UNKNOWN_FIELD", f"'{f}' is not a person attribute."))
            continue
        val, issue = editing.validate_person_value(f, v, warnings)
        if issue:
            issues.append(issue)
        elif val is not None:
            out[(PERSON_HEADERS[f],)] = val
    return out, issues, warnings


def _u_span(u_bottom, u_size, total):
    if not isinstance(u_bottom, int) or not isinstance(u_size, int) or u_size < 1 or u_bottom < 1:
        raise EditError("INVALID_POSITION", "u_bottom and u_size must be whole numbers >= 1.", 422)
    top = u_bottom + u_size - 1
    if top > total:
        raise EditError("EXCEEDS_CAPACITY", f"A {u_size}U machine at U{u_bottom} reaches U{top}, above the rack's {total} U.", 422)
    return list(range(top, u_bottom - 1, -1))        # rows go top -> bottom


def _chain_for(ds, pdu_name, branch):
    """Most common socket/UPS/MCB/DB recorded for machines on this PDU (inherited by a new machine)."""
    from collections import Counter
    pid = connections.name_to_id(ds, "PDU", pdu_name)
    if not pid:
        return {}
    c = Counter()
    for m in ds.walk(pid, [("CONNECTED_TO_PDU", "reverse", "MACHINE")]):
        for b in (1, 2):
            br = connections.branches(ds, m)[b]
            if br.get("pdu", "").casefold() == pdu_name.casefold():
                c[tuple(br.get(k, "") for k in ("socket", "ups", "mcb", "db"))] += 1
    if not c:
        return {}
    sock, ups, mcb, db = c.most_common(1)[0][0]
    return dict(socket=sock, ups=ups, mcb=mcb, db=db)


def create_machine(svc, rac_id, machine: dict, person: dict | None = None, power: dict | None = None, u_bottom=None,
                   u_size=None, source="digital-twin", expected_revision=None, create_missing=False) -> dict:
    """Add a machine to a RAC.  ``machine``: machine_number (required) + any machine attribute;
    ``power``: pdu_1, pdu_2, socket_1, socket_2 (chain inherited from the PDU when not given)."""
    ds, rac = _rac_by_id(svc, rac_id)
    machine = dict(machine or {})
    number = gen.clean(machine.get("machine_number"))
    if not number:
        raise EditError("VALIDATION", "A machine number is required.", 422,
                        issues=[editing._issue("machine_number", "REQUIRED", "Machine number cannot be empty.")])
    for other in ds.ids_by_type["MACHINE"]:
        if gen.clean(ds.records[other].get("machine_number")).casefold() == number.casefold():
            raise EditError("DUPLICATE_MACHINE", f"Machine number {number} already exists "
                            f"({ds.records[other].get('source_sheet')}). Machine IDs must be unique.", 409)
    if u_size is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*U\b", str(machine.get("u_model") or ""), re.I)
        u_size = int(float(m.group(1))) if m else 1
    if machine.get("u_model") in (None, ""):
        machine["u_model"] = f"{u_size}U"
    cols, issues, warnings = _machine_values(machine, person, power, ds)
    power = dict(power or {})
    p1, p2 = gen.clean(power.get("pdu_1")), gen.clean(power.get("pdu_2"))
    if p1 and p2 and p1.casefold() == p2.casefold():
        issues.append(editing._issue("pdu_2", "DUPLICATE_PDU", "PDU 1 and PDU 2 are the same PDU."))
    for fld, etype in (("pdu_1", "PDU"), ("pdu_2", "PDU"), ("socket_1", "SOCKET"), ("socket_2", "SOCKET")):
        nm = gen.clean(power.get(fld))
        if nm and not create_missing and editing._canonical_name(ds, etype, nm) is None:
            issues.append(editing._issue(fld, "UNKNOWN_" + etype, f"'{nm}' is not an existing {etype}."))
        elif nm and editing._canonical_name(ds, etype, nm):
            power[fld] = editing._canonical_name(ds, etype, nm)
    if issues:
        raise EditError("VALIDATION", "Some values are not valid.", 422, issues=issues)
    if u_bottom is None:
        raise EditError("VALIDATION", "Choose the rack unit (u_bottom) for the machine.", 422,
                        issues=[editing._issue("u_bottom", "REQUIRED", "A rack position is required.")])
    sheet = rac["source_sheet"]
    result = {}

    def mutate(wb):
        if sheet not in wb.sheetnames:
            raise EditError("ROW_NOT_FOUND", f"Worksheet '{sheet}' is missing from the workbook.", 409)
        ws = wb[sheet]
        total = sheet_capacity(ws)
        span = _u_span(u_bottom, u_size, total)
        slots = slot_rows(ws)
        missing = [u for u in span if u not in slots]
        if missing:
            raise EditError("NO_SLOT", f"The worksheet has no row for U{missing[0]}.", 422)
        occ = occupancy(ws)
        clash = sorted({occ[u] for u in span if u in occ})
        if clash:
            raise EditError("POSITION_OCCUPIED", f"U{min(span)}-U{max(span)} in {sheet} is already used by {', '.join(clash)}.", 409,
                            machines=clash)
        rows = [slots[u] for u in span]
        values = {}
        for key, v in cols.items():
            values[col_of(ws, *key, create=True)] = v
        # power connections (+ inherited chain)
        mapping = (("pdu_1", ENTITY_COLUMNS["PDU"][:2]), ("pdu_2", ENTITY_COLUMNS["PDU"][2:]),
                   ("socket_1", ENTITY_COLUMNS["SOCKET"][:1]), ("socket_2", ENTITY_COLUMNS["SOCKET"][1:]))
        for fld, hdrs in mapping:
            if gen.clean(power.get(fld)):
                values[col_of(ws, *hdrs, create=True)] = power[fld]
        for b, pf in ((1, "pdu_1"), (2, "pdu_2")):
            pn = gen.clean(power.get(pf))
            if pn:
                chain = _chain_for(ds, pn, b)
                for k, hdrs in (("socket", ENTITY_COLUMNS["SOCKET"][b - 1:b]), ("ups", ENTITY_COLUMNS["UPS"][b - 1:b]),
                                ("mcb", ENTITY_COLUMNS["MCB"][b - 1:b]), ("db", ENTITY_COLUMNS["DB"][b - 1:b])):
                    c = col_of(ws, *hdrs, create=True)
                    if chain.get(k) and c not in values:
                        values[c] = chain[k]
                        if k != "socket":
                            warnings.append(f"{k.upper()} for branch {b} inherited from machines on {pn}: {chain[k]}.")
        mc = col_of(ws, "MACHINE NUMBER", create=True)
        values[mc] = number
        _write_span(ws, rows, values)
        result.update(rows=rows, total_u=total)
        return dict(rows=rows)

    summary = svc.apply(mutate, expected_revision=expected_revision, source=source, action="machine.create",
                        summary_text=f"Machine {number} added to {sheet} at U{u_bottom}-U{u_bottom + u_size - 1}",
                        entity=dict(type="MACHINE", display=number))
    mid = _new_id(svc, "MACHINE", machine_key(sheet, number))
    return dict(summary, machine_id=mid, warnings=warnings + list(summary.get("warnings", [])), u_bottom=u_bottom, u_size=u_size)


def _write_span(ws, rows, values: dict):
    """Write column values on the first row of the span and merge the machine columns down the span
    (the supplied workbook merges them the same way)."""
    first, last = min(rows), max(rows)
    keep = {col_of(ws, "S.NO"), col_of(ws, "Position")}
    for c, v in values.items():
        ws.cell(first, c).value = v
    if last > first:
        for c in machine_columns(ws):
            if c in keep:
                continue
            for r in range(first + 1, last + 1):
                if ws.cell(r, c).value not in (None, ""):
                    ws.cell(r, c).value = None
            ws.merge_cells(start_row=first, start_column=c, end_row=last, end_column=c)


def _clear_span(ws, rows):
    first, last = min(rows), max(rows)
    for rng in list(ws.merged_cells.ranges):
        if rng.min_row <= last and rng.max_row >= first and rng.min_col not in {col_of(ws, "S.NO"), col_of(ws, "Position")}:
            if rng.min_row >= first and rng.max_row <= last:
                ws.unmerge_cells(str(rng))
            else:
                raise EditError("MERGE_CONFLICT", "A merged cell range extends beyond the machine's rows; "
                                "unmerge it in the Master Sheet first.", 422)
    for r in rows:
        for c in machine_columns(ws):
            ws.cell(r, c).value = None


def _locate_machine(svc, machine_id):
    ds = svc.store.get()
    if machine_id not in ds.records or ds.type(machine_id) != "MACHINE":
        raise EditError("NOT_FOUND", f"No machine '{machine_id}'.", 404)
    rec = ds.records[machine_id]
    return ds, rec, ds.walk(machine_id, [("INSTALLED_IN", "forward", "RAC")])


def delete_machine(svc, machine_id, confirm=False, source="digital-twin", expected_revision=None) -> dict:
    ds, rec, racs = _locate_machine(svc, machine_id)
    sheet, number = rec["source_sheet"], rec["machine_number"]
    owners = ds.walk(machine_id, [("ASSOCIATED_WITH", "reverse", "PERSON")])
    if not confirm:
        raise EditError("CONFIRM_REQUIRED", f"Delete machine {number} from {sheet}? Its rows are cleared in the workbook "
                        "(a backup is taken and the row data is kept in the activity log).", 409,
                        machine=dict(id=machine_id, number=number), owners=[ds.display(p) for p in owners])
    snapshot = {}

    def mutate(wb):
        ws = wb[sheet]
        rows = machine_rows_in(ws, number)
        if not rows:
            raise EditError("ROW_NOT_FOUND", f"Machine {number} was not found in '{sheet}'. Reload.", 409)
        hdr = {c: gen.clean(ws.cell(1, c).value) for c in machine_columns(ws)}
        anchors = _anchor_map(ws)
        snapshot["rows"] = [{h: gen.json_value(eff(ws, r, c, anchors)) for c, h in hdr.items()
                             if gen.clean(eff(ws, r, c, anchors)) != ""} for r in rows]
        _clear_span(ws, rows)
        return dict(rows=rows)

    summary = svc.apply(mutate, expected_revision=expected_revision, confirm=True, source=source, action="machine.delete",
                        summary_text=f"Machine {number} deleted from {sheet}", entity=dict(type="MACHINE", id=machine_id, display=number))
    if svc.audit:
        svc.audit.add(source, "machine.delete.snapshot", f"Row data of deleted machine {number}", dict(type="MACHINE", id=machine_id, display=number),
                      rows=snapshot.get("rows"))
    return dict(summary, machine_id=machine_id)


def move_machine(svc, machine_id, rac_id=None, u_bottom=None, source="digital-twin", expected_revision=None) -> dict:
    """Move a machine to another rack unit and/or another RAC; the machine keeps its ID, owner and power data."""
    ds, rec, _ = _locate_machine(svc, machine_id)
    sheet, number = rec["source_sheet"], rec["machine_number"]
    dst_rec = None
    if rac_id:
        _, dst_rec = _rac_by_id(svc, rac_id)
    dst_sheet = dst_rec["source_sheet"] if dst_rec else sheet
    if u_bottom is None:
        raise EditError("VALIDATION", "Choose the target rack unit (u_bottom).", 422)

    def mutate(wb):
        src, dst = wb[sheet], wb[dst_sheet]
        rows = machine_rows_in(src, number)
        if not rows:
            raise EditError("ROW_NOT_FOUND", f"Machine {number} was not found in '{sheet}'. Reload.", 409)
        size = len(rows)
        total = sheet_capacity(dst)
        span = _u_span(int(u_bottom), size, total)
        slots = slot_rows(dst)
        if any(u not in slots for u in span):
            raise EditError("NO_SLOT", "The target worksheet has no row for that rack unit.", 422)
        occ = occupancy(dst)
        own = set(rows) if dst is src else set()
        src_slots = slot_rows(src)
        own_u = {u for u, r in src_slots.items() if r in own}
        clash = sorted({occ[u] for u in span if u in occ and u not in own_u})
        if clash:
            raise EditError("POSITION_OCCUPIED", f"U{min(span)}-U{max(span)} in {dst_sheet} is used by {', '.join(clash)}.", 409, machines=clash)
        # capture (values + styles) per row/column, anchors resolved
        anchors = _anchor_map(src)
        cols = machine_columns(src)
        cap = []
        for r in rows:
            row = {}
            for c in cols:
                h = src.cell(1, c).value
                ar, ac = anchors.get((r, c), (r, c))
                cell = src.cell(ar, ac)
                row[h] = (cell.value if (ar, ac) == (r, c) or True else None, copy(cell._style))
            cap.append(row)
        _clear_span(src, rows)
        dst_rows = [slots[u] for u in span]
        for h in {h for row in cap for h in row}:
            col_of(dst, h, create=True)
        for row, r in zip(cap, dst_rows):
            for h, (v, sty) in row.items():
                c = col_of(dst, h)
                dst.cell(r, c).value = v
                dst.cell(r, c)._style = sty
        if len(dst_rows) > 1:
            for c in machine_columns(dst):
                if c in (col_of(dst, "S.NO"), col_of(dst, "Position")):
                    continue
                for r in dst_rows[1:]:
                    dst.cell(r, c).value = None
                dst.merge_cells(start_row=min(dst_rows), start_column=c, end_row=max(dst_rows), end_column=c)
        return dict(rows=dst_rows)

    def rekeys(reg):
        if dst_sheet != sheet:
            reg.move_machine(number, sheet, dst_sheet)
            for p in ds.walk(machine_id, [("ASSOCIATED_WITH", "reverse", "PERSON")]):
                prec = ds.records[p]
                reg.rekey("PERSON", person_key(sheet, prec.get("name"), prec.get("email")),
                          person_key(dst_sheet, prec.get("name"), prec.get("email")))

    summary = svc.apply(mutate, expected_revision=expected_revision, rekeys=rekeys, confirm=True, source=source,
                        action="machine.move", summary_text=f"Machine {number} moved to {dst_sheet} U{u_bottom}",
                        entity=dict(type="MACHINE", id=machine_id, display=number))
    return dict(summary, machine_id=machine_id)


# ------------------------------------------------------------------ persons / departments / entities
def add_person(svc, machine_id, person: dict, source="digital-twin", expected_revision=None) -> dict:
    ds, rec, _ = _locate_machine(svc, machine_id)
    sheet, number = rec["source_sheet"], rec["machine_number"]
    if not gen.clean((person or {}).get("name")):
        raise EditError("VALIDATION", "A person needs a name.", 422, issues=[editing._issue("name", "REQUIRED", "Person name cannot be empty.")])
    cols, issues, warnings = _machine_values({}, person, None, ds)
    if issues:
        raise EditError("VALIDATION", "Some values are not valid.", 422, issues=issues)

    def mutate(wb):
        ws = wb[sheet]
        rows = machine_rows_in(ws, number)
        if not rows:
            raise EditError("ROW_NOT_FOUND", f"Machine {number} not found in '{sheet}'.", 409)
        nc = col_of(ws, "NAME")
        anchors = _anchor_map(ws)
        target = next((r for r in rows if not gen.clean(eff(ws, r, nc, anchors))), None)
        if target is None:
            raise EditError("NO_FREE_OWNER_ROW", "Every row of this machine already names an owner; "
                            "a machine can list one owner per rack-unit row.", 409)
        for key, v in cols.items():
            c = col_of(ws, *key, create=True)
            ar, ac = anchors.get((target, c), (target, c))
            ws.cell(ar, ac).value = v
        return dict(row=target)

    summary = svc.apply(mutate, expected_revision=expected_revision, source=source, action="person.create",
                        summary_text=f"Owner {person['name']} added to machine {number}", entity=dict(type="PERSON", display=person["name"]))
    return dict(summary, warnings=warnings)


def remove_person(svc, person_id, confirm=False, source="digital-twin", expected_revision=None) -> dict:
    ds = svc.store.get()
    if person_id not in ds.records or ds.type(person_id) != "PERSON":
        raise EditError("NOT_FOUND", f"No person '{person_id}'.", 404)
    prec = ds.records[person_id]
    sheet = prec["source_sheet"]
    machines = [ds.display(m) for m in ds.walk(person_id, [("ASSOCIATED_WITH", "forward", "MACHINE")])]
    if not confirm:
        raise EditError("CONFIRM_REQUIRED", f"Remove {prec.get('name')} as owner of {', '.join(machines) or 'no machine'}? "
                        "Their name and contact cells are cleared.", 409, machines=machines)

    def mutate(wb):
        ws = wb[sheet]
        nc, ec = col_of(ws, "NAME"), col_of(ws, "MAIL ID")
        anchors = _anchor_map(ws)
        hit = [r for r in range(2, ws.max_row + 1)
               if gen.clean(eff(ws, r, nc, anchors)).casefold() == gen.clean(prec.get("name")).casefold()
               and (not ec or gen.clean(eff(ws, r, ec, anchors)).casefold() == gen.clean(prec.get("email")).casefold())]
        if not hit:
            raise EditError("ROW_NOT_FOUND", "The person's rows were not found; reload.", 409)
        for h in PERSON_HEADERS.values():
            c = col_of(ws, h)
            if c:
                for r in hit:
                    ar, ac = anchors.get((r, c), (r, c))
                    ws.cell(ar, ac).value = None
        return dict(rows=hit)

    return svc.apply(mutate, expected_revision=expected_revision, confirm=True, source=source, action="person.delete",
                     summary_text=f"Person {prec.get('name')} removed", entity=dict(type="PERSON", id=person_id, display=prec.get("name")))


def rename_department(svc, old, new, source="browser-editor", expected_revision=None) -> dict:
    new = gen.clean(new)
    if not new or len(new) > 160:
        raise EditError("VALIDATION", "A department name (max 160 characters) is required.", 422)
    count = []

    def mutate(wb):
        for ws in wb.worksheets:
            if ws.title.startswith("_"):
                continue
            dc = col_of(ws, "DEPARTMENT")
            if not dc:
                continue
            for r in range(2, ws.max_row + 1):
                cell = ws.cell(r, dc)
                if cell.__class__.__name__ != "MergedCell" and gen.clean(cell.value).casefold() == gen.clean(old).casefold():
                    cell.value = new
                    count.append(1)
        if not count:
            raise EditError("NOT_FOUND", f"No department '{old}'.", 404)
        return dict(cells=len(count))

    return svc.apply(mutate, expected_revision=expected_revision, source=source, action="department.rename",
                     summary_text=f"Department {old} renamed to {new}", entity=dict(type="DEPARTMENT", display=new))


def _entity_field(etype):
    return config.ENTITY_FILES[etype]["display"]


def rename_entity(svc, etype, eid, new_name, source="digital-twin", expected_revision=None) -> dict:
    """Rename a PDU / socket / UPS / MCB / DB (or a catalogue entity) everywhere it is referenced."""
    ds = svc.store.get()
    if eid not in ds.records or ds.type(eid) != etype:
        raise EditError("NOT_FOUND", f"No {etype} '{eid}'.", 404)
    new = gen.clean(new_name)
    if not new or len(new) > 160:
        raise EditError("VALIDATION", "A name (max 160 characters) is required.", 422)
    field = _entity_field(etype)
    old = ds.records[eid][field]
    if any(gen.clean(ds.records[o][field]).casefold() == new.casefold() and o != eid for o in ds.ids_by_type[etype]):
        raise EditError("DUPLICATE_NAME", f"A {etype} named '{new}' already exists.", 409)
    touched = []

    def mutate(wb):
        for ws in wb.worksheets:
            heads = ENTITY_COLUMNS.get(etype) if not ws.title.startswith("_") else ("NAME",)
            if ws.title == sheets_catalog_name():
                heads = ("NAME",)
            for h in heads or ():
                c = col_of(ws, h)
                if not c:
                    continue
                for r in range(2, ws.max_row + 1):
                    cell = ws.cell(r, c)
                    if cell.__class__.__name__ != "MergedCell" and gen.clean(cell.value).casefold() == gen.clean(old).casefold():
                        if ws.title == sheets_catalog_name():
                            et = col_of(ws, "ENTITY")
                            if et and gen.clean(ws.cell(r, et).value).upper() != etype:
                                continue
                        cell.value = new
                        touched.append((ws.title, cell.coordinate))
        if not touched:
            raise EditError("ROW_NOT_FOUND", f"{etype} {old} is not referenced in the workbook.", 409)
        return dict(cells=len(touched))

    def rekeys(reg):
        reg.rekey(etype, _cf(old), _cf(new))

    return svc.apply(mutate, expected_revision=expected_revision, rekeys=rekeys, source=source, action=f"{etype.lower()}.rename",
                     summary_text=f"{etype} {old} renamed to {new}", entity=dict(type=etype, id=eid, display=new))


def delete_entity(svc, etype, eid, confirm=False, source="digital-twin", expected_revision=None) -> dict:
    ds = svc.store.get()
    if eid not in ds.records or ds.type(eid) != etype:
        raise EditError("NOT_FOUND", f"No {etype} '{eid}'.", 404)
    name = ds.records[eid][_entity_field(etype)]
    machines = [ds.display(m) for m in ds.walk(eid, [("CONNECTED_TO_PDU", "reverse", "MACHINE")])] if etype == "PDU" else []
    if not confirm:
        raise EditError("CONFIRM_REQUIRED", f"Delete {etype} {name}? Its references are cleared in the workbook"
                        + (f" (machines affected: {', '.join(machines)})" if machines else "") + ".", 409, machines=machines)

    def mutate(wb):
        n = 0
        for ws in wb.worksheets:
            if ws.title.startswith("_") and ws.title != sheets_catalog_name():
                continue
            if ws.title == sheets_catalog_name():
                nc, ec = col_of(ws, "NAME"), col_of(ws, "ENTITY")
                for r in range(ws.max_row, 1, -1):
                    if gen.clean(ws.cell(r, nc).value).casefold() == name.casefold() and gen.clean(ws.cell(r, ec).value).upper() == etype:
                        ws.delete_rows(r)
                        n += 1
                continue
            anchors = _anchor_map(ws)
            for h in ENTITY_COLUMNS.get(etype, ()):
                c = col_of(ws, h)
                if not c:
                    continue
                for r in range(2, ws.max_row + 1):
                    if gen.clean(eff(ws, r, c, anchors)).casefold() == name.casefold():
                        ar, ac = anchors.get((r, c), (r, c))
                        ws.cell(ar, ac).value = None
                        n += 1
        if not n:
            raise EditError("ROW_NOT_FOUND", f"{etype} {name} is not referenced in the workbook.", 409)
        return dict(cells=n)

    return svc.apply(mutate, expected_revision=expected_revision, confirm=True, source=source, action=f"{etype.lower()}.delete",
                     summary_text=f"{etype} {name} deleted", entity=dict(type=etype, id=eid, display=name))


def sheets_catalog_name():
    return gen.CATALOG_SHEET


def upsert_entity(svc, etype, name, attrs: dict | None = None, rac_name=None, links=None, source="digital-twin",
                  expected_revision=None) -> dict:
    """Declare / update an infrastructure entity (PDU, UPS, ... or a new type such as ROC) in the
    workbook's ``_Catalog`` sheet.  Extra attributes become columns of that sheet."""
    etype = re.sub(r"[^A-Z0-9]", "", (etype or "").upper())
    name = gen.clean(name)
    if not etype or not name:
        raise EditError("VALIDATION", "Entity type and name are required.", 422)
    if etype in ("MACHINE", "PERSON", "RAC", "POWER"):
        raise EditError("VALIDATION", f"{etype} entities are defined by worksheets/rows, not by the catalogue.", 422)
    attrs = {str(k): v for k, v in (attrs or {}).items()}
    if len(attrs) > 40:
        raise EditError("VALIDATION", "Too many attributes.", 422)

    def mutate(wb):
        if gen.CATALOG_SHEET not in wb.sheetnames:
            ws = wb.create_sheet(gen.CATALOG_SHEET)
            for i, h in enumerate(("ENTITY", "NAME", "RAC", "LINKS"), start=1):
                ws.cell(1, i).value = h
        ws = wb[gen.CATALOG_SHEET]
        ec, nc = col_of(ws, "ENTITY", create=True), col_of(ws, "NAME", create=True)
        row = next((r for r in range(2, ws.max_row + 1)
                    if gen.clean(ws.cell(r, ec).value).upper() == etype and gen.clean(ws.cell(r, nc).value).casefold() == name.casefold()), None)
        created = row is None
        if created:
            row = ws.max_row + 1
            ws.cell(row, ec).value, ws.cell(row, nc).value = etype, name
        if rac_name is not None:
            ws.cell(row, col_of(ws, "RAC", create=True)).value = rac_name or None
        if links is not None:
            ws.cell(row, col_of(ws, "LINKS", create=True)).value = links or None
        for k, v in attrs.items():
            if _h(k) in ("entity", "name", "rac", "links"):
                raise EditError("VALIDATION", f"'{k}' is reserved.", 422)
            ws.cell(row, col_of(ws, k, create=True)).value = v if v != "" else None
        return dict(created=created)

    return svc.apply(mutate, expected_revision=expected_revision, source=source, action=f"{etype.lower()}.upsert",
                     summary_text=f"{etype} {name} saved in the catalogue", entity=dict(type=etype, display=name))
