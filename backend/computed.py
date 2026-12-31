"""Derived fields that are *computed from recorded data* by trusted Python.

They behave like normal fields in the query engine (selectable, filterable,
sortable, aggregatable).  Each returns None when it cannot be computed from
recorded values - nothing is inferred or defaulted.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import config
from .util import is_ipv4, is_missing, to_number


@dataclass(frozen=True)
class ComputedField:
    name: str
    label: str
    type: str            # number | string | boolean | list
    unit: str | None
    description: str
    fn: Callable


def _num(ds, eid, field):
    return to_number(ds.records[eid].get(field))


def build_registry(ds) -> dict[str, dict[str, ComputedField]]:
    reg: dict[str, dict[str, ComputedField]] = {t: {} for t in config.ENTITY_FILES}

    def add(etype, name, label, typ, unit, desc, fn):
        reg[etype][name] = ComputedField(name, label, typ, unit, desc, fn)

    # ---- every entity ----------------------------------------------------
    for etype in config.ENTITY_FILES:
        add(etype, "display_name", "Display name", "string", None,
            "Human-facing label of the entity (e.g. machine number, RAC name).",
            lambda ds_, eid: ds_.display(eid))

    # ---- RAC capacity ------------------------------------------------------
    def rack_machines(ds_, eid):
        return ds_.walk(eid, [("INSTALLED_IN", "reverse", "MACHINE")])

    def rac_used(ds_, eid):
        return sum(v for m in rack_machines(ds_, eid)
                   if (v := _num(ds_, m, "u_size")) is not None)

    def rac_remaining(ds_, eid):
        total = _num(ds_, eid, "total_u")
        return None if total is None else total - rac_used(ds_, eid)

    def rac_util(ds_, eid):
        total = _num(ds_, eid, "total_u")
        if not total:
            return None
        return round(rac_used(ds_, eid) / total * 100, 2)

    def rac_positions(ds_, eid):
        pos = set()
        for m in rack_machines(ds_, eid):
            for p in ds_.records[m].get("positions") or []:
                pos.add(p)
        return len(pos)

    add("RAC", "machine_count", "Machines installed", "number", "machines",
        "Distinct machines with an INSTALLED_IN edge to this RAC.",
        lambda d, e: len(rack_machines(d, e)))
    add("RAC", "computed_used_u", "Used U (sum of machine U sizes)", "number", "U",
        "Sum of recorded u_size of machines in the rack. Machines without a "
        "recorded u_size contribute nothing (see machines_missing_u_size).", rac_used)
    add("RAC", "computed_remaining_u", "Remaining U", "number", "U",
        "total_u minus computed_used_u.", rac_remaining)
    add("RAC", "utilization_pct", "Rack utilisation", "number", "%",
        "computed_used_u / total_u x 100.", rac_util)
    add("RAC", "machines_missing_u_size", "Machines without recorded U size", "number", "machines",
        "Machines in the rack whose u_size is missing, so their U usage is unknown.",
        lambda d, e: sum(1 for m in rack_machines(d, e) if _num(d, m, "u_size") is None))
    add("RAC", "positions_used_u", "U positions recorded as occupied", "number", "U",
        "Number of distinct rack positions (P1..P42) listed on the rack's machines. "
        "Can exceed computed_used_u when a machine has positions but no u_size.", rac_positions)

    # ---- PDU sockets -------------------------------------------------------
    add("PDU", "linked_machine_count", "Connected machines", "number", "machines",
        "Distinct machines with a CONNECTED_TO_PDU edge to this PDU.",
        lambda d, e: len(d.walk(e, [("CONNECTED_TO_PDU", "reverse", "MACHINE")])))
    add("PDU", "linked_socket_count", "Linked sockets", "number", "sockets",
        "Distinct SOCKET entities this PDU is connected to.",
        lambda d, e: len(d.walk(e, [("CONNECTED_TO_SOCKET", "forward", "SOCKET")])))

    def avail_sockets(ds_, eid):
        total, used = _num(ds_, eid, "total_sockets"), _num(ds_, eid, "used_sockets")
        return None if total is None or used is None else total - used

    def sock_util(ds_, eid):
        total, used = _num(ds_, eid, "total_sockets"), _num(ds_, eid, "used_sockets")
        return None if not total or used is None else round(used / total * 100, 2)

    add("PDU", "available_sockets", "Available sockets", "number", "sockets",
        "total_sockets - used_sockets. NULL while total_sockets is not recorded.", avail_sockets)
    add("PDU", "socket_utilization_pct", "Socket utilisation", "number", "%",
        "used_sockets / total_sockets x 100. NULL while total_sockets is not recorded.", sock_util)

    # ---- SOCKET ------------------------------------------------------------
    add("SOCKET", "connected_pdu_count", "Connected PDUs", "number", "PDUs",
        "Distinct PDUs plugged into this socket (>1 is a duplicate socket assignment).",
        lambda d, e: len(d.walk(e, [("CONNECTED_TO_SOCKET", "reverse", "PDU")])))
    def socket_status(ds_, eid):
        n = len(ds_.walk(eid, [("CONNECTED_TO_SOCKET", "reverse", "PDU")]))
        return "unassigned" if n == 0 else ("assigned" if n == 1 else "duplicate")

    add("SOCKET", "assignment_status", "Assignment status", "string", None,
        "unassigned (no PDU) / assigned (one PDU) / duplicate (several PDUs).", socket_status)

    # ---- MACHINE completeness ---------------------------------------------
    def machine_zone(ds_, eid):
        racks = ds_.walk(eid, [("INSTALLED_IN", "forward", "RAC")])
        for r in racks:
            z = ds_.records[r].get("zone")
            if z:
                return z
        return None

    def machine_zone_id(ds_, eid):
        racks = ds_.walk(eid, [("INSTALLED_IN", "forward", "RAC")])
        for r in racks:
            zid = ds_.records[r].get("zone_id")
            if zid:
                return zid
        return None

    add("MACHINE", "zone", "ZONE", "string", None,
        "3D Digital Twin zone of the RAC where this machine is installed.", machine_zone)
    add("MACHINE", "zone_id", "Zone ID", "string", None,
        "Permanent ID of the 3D Digital Twin zone where this machine is installed.", machine_zone_id)

    def missing_fields(ds_, eid):
        rec = ds_.records[eid]
        miss = [f for f in config.MACHINE_COMPLETENESS_FIELDS if is_missing(rec.get(f))
                or (f == "u_size" and to_number(rec.get(f)) is None)]
        for name, path in config.MACHINE_COMPLETENESS_RELATIONS.items():
            if not ds_.walk(eid, path):
                miss.append(name)
        return miss

    add("MACHINE", "missing_fields", "Missing fields", "list", None,
        "Recorded-field and relationship gaps (see config.MACHINE_COMPLETENESS_*).", missing_fields)
    add("MACHINE", "missing_field_count", "Missing field count", "number", "fields",
        "Number of entries in missing_fields.", lambda d, e: len(missing_fields(d, e)))
    total_checks = len(config.MACHINE_COMPLETENESS_FIELDS) + len(config.MACHINE_COMPLETENESS_RELATIONS)
    add("MACHINE", "completeness_pct", "Record completeness", "number", "%",
        f"Share of the {total_checks} completeness checks that are satisfied.",
        lambda d, e: round((total_checks - len(missing_fields(d, e))) / total_checks * 100, 1))
    add("MACHINE", "ip_address_valid", "IP address is a valid IPv4", "boolean", None,
        "True/False for recorded values; NULL when no IP is recorded.",
        lambda d, e: None if is_missing(d.records[e].get("ip_address")) else is_ipv4(d.records[e].get("ip_address")))
    return reg
