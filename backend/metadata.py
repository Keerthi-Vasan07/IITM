"""Entity / attribute metadata: one description of every entity type and field the application knows.

Built from (1) the static config (labels, units, privacy), (2) what the workbook actually contains
(dynamic attributes, ``_Catalog`` entity types) and (3) optional administrator overrides in
``storage/metadata_overrides.json``.  Search, the query builder, the editors and the validation all consume
this instead of hard-coded column lists, so a new column or a new entity type (e.g. ROC) needs no code change.

Overrides format::

    {"MACHINE": {"warranty_end": {"label": "Warranty end", "required": false, "searchable": true,
                                  "editable": true, "pattern": "^\\\\d{4}-\\\\d{2}-\\\\d{2}$", "min": null, "max": null}}}
"""
from __future__ import annotations

import json
import math
import re
import threading
from pathlib import Path

from . import config, editing
from .schema import build_schema

REQUIRED = {"MACHINE": ["machine_number"], "PERSON": ["name"], "RAC": ["rac_name"], "PDU": ["pdu_name"],
            "SOCKET": ["socket_name"], "UPS": ["ups_name"], "MCB": ["mcb_name"], "DB": ["db_name"]}
RULE_KEYS = {"label", "required", "searchable", "editable", "pattern", "min", "max", "type"}
_lock = threading.Lock()


class Overrides:
    def __init__(self, storage_dir):
        self.path = Path(storage_dir) / "metadata_overrides.json"
        self.data: dict = {}
        self._mtime = None
        self.reload()

    def reload(self):
        try:
            st = self.path.stat().st_mtime_ns
            if st != self._mtime:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
                self._mtime = st
        except (OSError, ValueError):
            self.data, self._mtime = {}, None
        return self.data

    def rule(self, etype, field):
        self.reload()
        return self.data.get(etype, {}).get(field, {})

    def save(self, data: dict):
        clean = {}
        for et, fields in (data or {}).items():
            if not isinstance(fields, dict):
                raise ValueError(f"{et}: expected an object of fields")
            for f, r in fields.items():
                bad = set(r) - RULE_KEYS
                if bad:
                    raise ValueError(f"{et}.{f}: unknown rule(s) {sorted(bad)}")
                if r.get("pattern"):
                    if len(r["pattern"]) > 200:
                        raise ValueError(f"{et}.{f}: pattern too long")
                    re.compile(r["pattern"])
                clean.setdefault(et, {})[f] = r
        with _lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(clean, indent=1), encoding="utf-8")
        self._mtime = None
        self.reload()
        return clean

    def check(self, etype, field, value):
        """Return an error message for a value that breaks an administrator rule, else None."""
        r = self.rule(etype, field)
        if not r:
            return None
        text = "" if value is None else str(value).strip()
        if r.get("required") and not text:
            return "This field is required."
        if text and r.get("pattern") and not re.search(r["pattern"], text):
            return f"Does not match the required format ({r['pattern']})."
        if text and (r.get("min") is not None or r.get("max") is not None):
            try:
                n = float(text)
            except ValueError:
                return "Must be a number."
            if not math.isfinite(n) or (r.get("min") is not None and n < r["min"]) or (r.get("max") is not None and n > r["max"]):
                return f"Must be between {r.get('min')} and {r.get('max')}."
        return None


def definitions(ds, overrides: Overrides | None = None) -> dict:
    schema = build_schema(ds)
    mcols, pcols = editing.machine_columns(ds), editing.person_columns(ds)
    attrs = getattr(ds, "attributes", {})
    dyn = {"MACHINE": attrs.get("machine", {}), "PERSON": attrs.get("person", {})}
    out = {}
    for etype, ent in schema["entities"].items():
        custom = etype in config._CUSTOM_TYPES
        editable_set = set()
        if etype == "MACHINE":
            editable_set = set(mcols)
        elif etype == "PERSON":
            editable_set = set(pcols)
        elif etype == "RAC":
            editable_set = {"rac_name", "total_u"}
        elif etype in ("PDU", "SOCKET", "UPS", "MCB", "DB") or custom:
            editable_set = {config.ENTITY_FILES[etype]["display"]} | {f["name"] for f in ent["fields"]
                                                                       if f["name"] not in ("id", "source_sheet", "battery_banks",
                                                                                            "used_sockets", "remaining_sockets")}
        fields = []
        for f in ent["fields"]:
            if f["computed"]:
                continue
            rule = overrides.rule(etype, f["name"]) if overrides else {}
            req = f["name"] in REQUIRED.get(etype, []) or (custom and f["name"] == config.ENTITY_FILES[etype]["display"])
            fields.append(dict(
                name=f["name"], label=rule.get("label") or f["label"], type=rule.get("type") or f["type"], unit=f["unit"],
                required=bool(rule.get("required", req)), sensitive=f["sensitive"],
                searchable=bool(rule.get("searchable", f["name"] not in ("source_sheet",) and f["type"] != "list" or True)),
                editable=bool(rule.get("editable", f["name"] in editable_set)) and f["name"] not in ("id", "source_sheet"),
                dynamic=f["name"] in dyn.get(etype, {}) or (custom and f["name"] != config.ENTITY_FILES[etype]["display"]),
                source_columns=dyn.get(etype, {}).get(f["name"], {}).get("columns"), pattern=rule.get("pattern"),
                min=rule.get("min"), max=rule.get("max"), filled=f["filled"], missing=f["missing"]))
        out[etype] = dict(type=etype, label=ent["label"], plural=ent["plural"], display_field=ent["display_field"], count=ent["count"],
                          defined_in=("worksheet rows" if etype in ("MACHINE", "PERSON", "POWER") else "worksheet" if etype == "RAC"
                                      else "workbook _Catalog sheet and/or worksheet columns"),
                          custom=custom, fields=fields)
    return dict(data_version=ds.version, entities=out, relationships=schema["relationships"],
                notes="Add a column to a worksheet (or a row to the _Catalog sheet) and it appears here, in search, "
                      "in the inventory and in the query builder after the next synchronisation.")
