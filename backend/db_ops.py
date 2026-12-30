"""Independent SQLite-backed CRUD operations.

Every mutation here operates directly on the independent SQLite database (``backend.db.Database``)
and refreshes ``data/*.json`` snapshots + ``DataStore`` immediately.  No Excel workbook is ever
opened or required.
"""
from __future__ import annotations

import re
from typing import Any

from . import config
from .db import Database
from .util import to_number

_U_RE = re.compile(r"(\d+(?:\.\d+)?)\s*U\b", re.I)


def _after_write(db: Database, store, bus=None, audit=None, source="api", action="", summary="", entity=None, detail=None):
    ver = db.sync_json(store.data_dir)
    store.reload()
    if audit is not None and action:
        audit.add(source, action, summary, entity=entity, detail=detail)
    if bus is not None:
        bus.publish("data_changed", data_version=ver, source=source)
    return ver


def _parse_u_size(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and val > 0:
        return int(val)
    m = _U_RE.search(str(val))
    return int(round(float(m.group(1)))) if m else None


def _positions_list(u_bottom: int | None, u_size: int | None) -> list[str]:
    if not u_bottom or not u_size or u_size <= 0:
        return []
    return [f"P{u}" for u in range(int(u_bottom), int(u_bottom) + int(u_size))]


def _normalize_numeric(rec: dict, keys: tuple[str, ...]) -> None:
    for k in keys:
        if k in rec and rec[k] not in (None, ""):
            n = to_number(rec[k])
            if n is not None:
                rec[k] = int(n) if float(n).is_integer() else float(n)


# ------------------------------------------------------------------ RACs
def create_rac(db: Database, store, name: str, total_u: int = 42, bus=None, audit=None, source="digital-twin") -> dict:
    clean = str(name or "").strip()
    if not clean:
        raise ValueError("RAC name is required.")
    tu = int(total_u or 42)
    if not (1 <= tu <= 120):
        raise ValueError("Total U must be between 1 and 120.")
    for existing in db.list_entities("RAC"):
        if str(existing.get("rac_name", "")).strip().casefold() == clean.casefold():
            raise ValueError(f"A RAC named '{clean}' already exists.")
    rid = db.next_id("RAC")
    rec = dict(
        id=rid,
        rac_name=clean,
        sheet=clean,
        total_u=tu,
        used_u=0,
        remaining_u=tu,
    )
    db.upsert_entity("RAC", rec, rid)
    ver = _after_write(db, store, bus, audit, source, "rac.create", f"Created RAC {clean} ({tu}U)", dict(type="RAC", id=rid, display=clean))
    return dict(status="created", rac=rec, data_version=ver)


def update_rac(db: Database, store, rid: str, name: str | None = None, total_u: int | None = None,
               bus=None, audit=None, source="digital-twin") -> dict:
    rec = db.get_entity(rid)
    if not rec:
        raise KeyError(f"No RAC '{rid}'.")
    if name is not None:
        clean = str(name).strip()
        if not clean:
            raise ValueError("RAC name cannot be empty.")
        rec["rac_name"] = clean
        rec["sheet"] = clean
    if total_u is not None:
        tu = int(total_u)
        if not (1 <= tu <= 120):
            raise ValueError("Total U must be between 1 and 120.")
        rec["total_u"] = tu
        rec["remaining_u"] = max(0, tu - int(rec.get("used_u") or 0))
    db.upsert_entity("RAC", rec, rid)
    ver = _after_write(db, store, bus, audit, source, "rac.update", f"Updated RAC {rec.get('rac_name', rid)}", dict(type="RAC", id=rid, display=rec.get("rac_name", rid)))
    return dict(status="updated", rac=rec, data_version=ver)


def delete_rac(db: Database, store, rid: str, bus=None, audit=None, source="digital-twin") -> dict:
    rec = db.get_entity(rid)
    if not rec:
        raise KeyError(f"No RAC '{rid}'.")
    name = rec.get("rac_name", rid)
    db.delete_entity(rid)
    ver = _after_write(db, store, bus, audit, source, "rac.delete", f"Deleted RAC {name}", dict(type="RAC", id=rid, display=name))
    return dict(status="deleted", id=rid, data_version=ver)


# ------------------------------------------------------------------ Machines
def create_machine(db: Database, store, rac_id: str, machine: dict | None = None, person: dict | None = None,
                   power: dict | None = None, u_bottom: int | None = None, u_size: int | None = None,
                   bus=None, audit=None, source="digital-twin") -> dict:
    m = dict(machine or {})
    number = str(m.get("machine_number") or m.get("number") or "").strip()
    if not number:
        raise ValueError("machine_number is required.")
    mid = db.next_id("MACHINE")
    size = _parse_u_size(u_size) or _parse_u_size(m.get("u_model")) or 1
    positions = _positions_list(int(u_bottom), size) if u_bottom else (m.get("positions") or [])
    rec = dict(m)
    rec.update(id=mid, machine_number=number, u_size=size, positions=positions)
    _normalize_numeric(rec, ("power_watts", "memory_in_gb", "storage_in_tb", "cpu_freq_mhz"))
    db.upsert_entity("MACHINE", rec, mid)

    if rac_id and db.get_entity(rac_id):
        db.add_edge(mid, "INSTALLED_IN", rac_id)

    if person and (person.get("name") or person.get("email")):
        pid = _find_or_create_person(db, person)
        db.add_edge(pid, "ASSOCIATED_WITH", mid)

    if power:
        for key in ("pdu_1", "pdu_2"):
            pname = str(power.get(key) or "").strip()
            if pname:
                pid = _find_or_create_named(db, "PDU", "pdu_name", pname)
                db.add_edge(mid, "CONNECTED_TO_PDU", pid)
        for key in ("socket_1", "socket_2"):
            sname = str(power.get(key) or "").strip()
            if sname:
                sid = _find_or_create_named(db, "SOCKET", "socket_name", sname)
                db.add_edge(mid, "CONNECTED_TO_SOCKET", sid)

    ver = _after_write(db, store, bus, audit, source, "machine.create", f"Created machine {number}", dict(type="MACHINE", id=mid, display=number))
    return dict(status="created", machine=rec, id=mid, data_version=ver)


def save_machine(db: Database, store, mid: str, machine_patch: dict | None = None, persons_patch: dict | None = None,
                 bus=None, audit=None, source="digital-twin") -> dict:
    rec = db.get_entity(mid)
    if not rec:
        raise KeyError(f"No machine '{mid}'.")
    changed = False
    written = []
    if machine_patch:
        for k, v in machine_patch.items():
            if k == "id":
                continue
            if k in ("pdu_1", "pdu_2"):
                pname = str(v or "").strip()
                if pname:
                    pid = _find_or_create_named(db, "PDU", "pdu_name", pname)
                    db.add_edge(mid, "CONNECTED_TO_PDU", pid)
                    changed = True
                    written.append(k)
                continue
            if k in ("socket_1", "socket_2"):
                sname = str(v or "").strip()
                if sname:
                    sid = _find_or_create_named(db, "SOCKET", "socket_name", sname)
                    db.add_edge(mid, "CONNECTED_TO_SOCKET", sid)
                    changed = True
                    written.append(k)
                continue
            if rec.get(k) != v:
                rec[k] = v
                changed = True
                written.append(k)
        _normalize_numeric(rec, ("power_watts", "memory_in_gb", "storage_in_tb", "cpu_freq_mhz"))
        if "u_model" in machine_patch:
            u = _parse_u_size(machine_patch["u_model"])
            if u:
                rec["u_size"] = u
        if changed:
            db.upsert_entity("MACHINE", rec, mid)

    if persons_patch:
        for pid, pfields in persons_patch.items():
            if not isinstance(pfields, dict):
                continue
            prec = db.get_entity(pid)
            if not prec:
                continue
            pchanged = False
            for k, v in pfields.items():
                if k == "id":
                    continue
                if prec.get(k) != v:
                    prec[k] = v
                    pchanged = True
                    written.append(f"{pid}.{k}")
            if pchanged:
                db.upsert_entity("PERSON", prec, pid)
                changed = True

    ver = _after_write(db, store, bus, audit, source, "machine.update", f"Updated machine {rec.get('machine_number', mid)}", dict(type="MACHINE", id=mid, display=rec.get("machine_number", mid)), dict(written=written)) if changed else (db.get_meta("data_version") or "")
    return dict(changed=changed, written=written, warnings=[], data_version=ver)


def delete_machine(db: Database, store, mid: str, bus=None, audit=None, source="digital-twin") -> dict:
    rec = db.get_entity(mid)
    if not rec:
        raise KeyError(f"No machine '{mid}'.")
    label = rec.get("machine_number", mid)
    db.delete_entity(mid)
    ver = _after_write(db, store, bus, audit, source, "machine.delete", f"Deleted machine {label}", dict(type="MACHINE", id=mid, display=label))
    return dict(status="deleted", id=mid, data_version=ver)


def move_machine(db: Database, store, mid: str, rac_id: str | None = None, u_bottom: int | None = None,
                 bus=None, audit=None, source="digital-twin") -> dict:
    rec = db.get_entity(mid)
    if not rec:
        raise KeyError(f"No machine '{mid}'.")
    if rac_id:
        if not db.get_entity(rac_id):
            raise KeyError(f"No RAC '{rac_id}'.")
        db.remove_edges(src=mid, relation="INSTALLED_IN")
        db.add_edge(mid, "INSTALLED_IN", rac_id)
    if u_bottom is not None:
        size = int(rec.get("u_size") or 1)
        rec["positions"] = _positions_list(int(u_bottom), size)
        db.upsert_entity("MACHINE", rec, mid)
    ver = _after_write(db, store, bus, audit, source, "machine.move", f"Moved machine {rec.get('machine_number', mid)}", dict(type="MACHINE", id=mid, display=rec.get("machine_number", mid)))
    return dict(status="moved", id=mid, machine=rec, data_version=ver)


# ------------------------------------------------------------------ Persons
def add_person(db: Database, store, mid: str, person: dict, bus=None, audit=None, source="digital-twin") -> dict:
    if not db.get_entity(mid):
        raise KeyError(f"No machine '{mid}'.")
    pid = _find_or_create_person(db, person)
    db.add_edge(pid, "ASSOCIATED_WITH", mid)
    prec = db.get_entity(pid) or {}
    ver = _after_write(db, store, bus, audit, source, "person.link", f"Linked person {prec.get('name', pid)} to {mid}", dict(type="PERSON", id=pid, display=prec.get("name", pid)))
    return dict(status="created", id=pid, person=prec, data_version=ver)


def delete_person(db: Database, store, pid: str, bus=None, audit=None, source="digital-twin") -> dict:
    rec = db.get_entity(pid)
    if not rec:
        raise KeyError(f"No person '{pid}'.")
    db.delete_entity(pid)
    ver = _after_write(db, store, bus, audit, source, "person.delete", f"Deleted person {rec.get('name', pid)}", dict(type="PERSON", id=pid, display=rec.get("name", pid)))
    return dict(status="deleted", id=pid, data_version=ver)


# ------------------------------------------------------------------ Infrastructure & departments
def _find_or_create_person(db: Database, person: dict) -> str:
    email = str(person.get("email") or "").strip().casefold()
    mobile = str(person.get("mobile_no") or "").strip()
    name = str(person.get("name") or "").strip()
    for p in db.list_entities("PERSON"):
        if email and str(p.get("email") or "").strip().casefold() == email:
            return p["id"]
        if mobile and str(p.get("mobile_no") or "").strip() == mobile:
            return p["id"]
    pid = db.next_id("PERSON")
    rec = dict(person)
    rec["id"] = pid
    if name:
        rec["name"] = name
    db.upsert_entity("PERSON", rec, pid)
    return pid


def _find_or_create_named(db: Database, etype: str, name_field: str, value: str) -> str:
    val = str(value).strip()
    for rec in db.list_entities(etype):
        if str(rec.get(name_field) or "").strip().casefold() == val.casefold():
            return rec["id"]
    eid = db.next_id(etype)
    db.upsert_entity(etype, {"id": eid, name_field: val}, eid)
    return eid


_NAME_FIELD = {
    "PDU": "pdu_name",
    "SOCKET": "socket_name",
    "UPS": "ups_name",
    "MCB": "mcb_name",
    "DB": "db_name",
    "POWER": "power_source",
    "RAC": "rac_name",
    "PERSON": "name",
    "MACHINE": "machine_number",
}


def upsert_infra(db: Database, store, etype: str, name: str, attributes: dict | None = None,
                 bus=None, audit=None, source="digital-twin") -> dict:
    et = etype.upper()
    if et not in config.ENTITY_FILES:
        raise ValueError(f"Unknown entity type '{etype}'.")
    nf = _NAME_FIELD.get(et, "name")
    eid = _find_or_create_named(db, et, nf, name)
    rec = db.get_entity(eid) or {"id": eid, nf: name}
    if attributes:
        for k, v in attributes.items():
            if k != "id":
                rec[k] = v
    db.upsert_entity(et, rec, eid)
    ver = _after_write(db, store, bus, audit, source, f"{et.lower()}.upsert", f"Saved {et} {name}", dict(type=et, id=eid, display=name))
    return dict(status="saved", id=eid, record=rec, data_version=ver)


def rename_infra(db: Database, store, etype: str, eid: str, new_name: str, bus=None, audit=None, source="digital-twin") -> dict:
    et = etype.upper()
    rec = db.get_entity(eid)
    if not rec:
        raise KeyError(f"No {et} '{eid}'.")
    nf = _NAME_FIELD.get(et, "name")
    rec[nf] = str(new_name).strip()
    db.upsert_entity(et, rec, eid)
    ver = _after_write(db, store, bus, audit, source, f"{et.lower()}.rename", f"Renamed {et} {eid} to {new_name}", dict(type=et, id=eid, display=new_name))
    return dict(status="renamed", id=eid, record=rec, data_version=ver)


def delete_infra(db: Database, store, etype: str, eid: str, bus=None, audit=None, source="digital-twin") -> dict:
    et = etype.upper()
    rec = db.get_entity(eid)
    if not rec:
        raise KeyError(f"No {et} '{eid}'.")
    db.delete_entity(eid)
    ver = _after_write(db, store, bus, audit, source, f"{et.lower()}.delete", f"Deleted {et} {eid}", dict(type=et, id=eid, display=eid))
    return dict(status="deleted", id=eid, data_version=ver)


def rename_department(db: Database, store, old_name: str, new_name: str, bus=None, audit=None, source="digital-twin") -> dict:
    old = str(old_name).strip()
    new = str(new_name).strip()
    if not old or not new:
        raise ValueError("Both old and new department names are required.")
    updated = 0
    for p in db.list_entities("PERSON"):
        if str(p.get("department") or "").strip().casefold() == old.casefold():
            p["department"] = new
            db.upsert_entity("PERSON", p, p["id"])
            updated += 1
    ver = _after_write(db, store, bus, audit, source, "department.rename", f"Renamed department '{old}' to '{new}' ({updated} person(s))")
    return dict(status="renamed", updated=updated, data_version=ver)
