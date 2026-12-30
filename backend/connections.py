"""Per-machine electrical branches exactly as recorded in the workbook columns.

Branch 1 = columns "Connected PDU / socket / ...", branch 2 = the "-2" columns.  The graph (edges.json)
keeps only the relationships; the *branch number* is only visible in source_rows.json, so that is what
we read.  Nothing here is inferred.
"""
from __future__ import annotations

import json
from pathlib import Path

import generate_json_v2 as gen

_cache: dict[str, dict] = {}

BRANCH_COLUMNS = {
    1: dict(pdu=("Coonected PDU", "Connected PDU"), socket=("Connected socket",), ups=("Connected UPS source",),
            mcb=("Connected MCB",), db=("Connected DB",)),
    2: dict(pdu=("Connected PDU-2",), socket=("Connected socket-2",), ups=("Connected UPS source-2",),
            mcb=("Connected MCB-2",), db=("Connected DB-2",)),
}


def _norm_headers(data: dict) -> dict:
    return {gen.norm_header(k): v for k, v in data.items()}


def _index(ds) -> dict:
    """machine_id -> {branch: {pdu, socket, ups, mcb, db}} (first non-empty value over the machine's rows)."""
    if ds.version in _cache:
        return _cache[ds.version]
    path = Path(ds.data_dir) / "source_rows.json"
    rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    out: dict[str, dict] = {}
    for row in rows:
        mid = row.get("machine_id")
        if not mid:
            continue
        data = _norm_headers(row.get("data", {}))
        slot = out.setdefault(mid, {1: {}, 2: {}})
        for b, cols in BRANCH_COLUMNS.items():
            for key, names in cols.items():
                if slot[b].get(key):
                    continue
                for n in names:
                    v = gen.clean(data.get(gen.norm_header(n)))
                    if v and not gen.unconnected(v):
                        slot[b][key] = v
                        break
    _cache.clear()                     # keep only the current data version
    _cache[ds.version] = out
    return out


def branches(ds, machine_id: str) -> dict:
    return _index(ds).get(machine_id, {1: {}, 2: {}})


def name_to_id(ds, etype: str, name: str):
    field = {"PDU": "pdu_name", "SOCKET": "socket_name", "UPS": "ups_name", "MCB": "mcb_name", "DB": "db_name"}[etype]
    key = gen.clean(name).casefold()
    for eid in ds.ids_by_type[etype]:
        if gen.clean(ds.records[eid].get(field)).casefold() == key:
            return eid
    return None
