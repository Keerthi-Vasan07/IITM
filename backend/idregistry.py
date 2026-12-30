"""Stable internal IDs across regeneration of the JSON files from the Excel workbook.

The original generator (generate_json_v2.py) numbers entities in order of first
appearance in the workbook.  That is fine for a one-off conversion but means an
ordinary edit (for example a new PDU name that appears earlier in the sheet, or
a renamed person) could renumber everything after it.  Because the 3D scene,
saved queries, history and the relationship explorer all refer to IDs, we keep a
small registry  natural-key -> ID  and re-apply it to every regeneration:

  * a key already in the registry always keeps its ID;
  * a new key receives max(existing numbers)+1 for its prefix - IDs are never reused;
  * when the app itself changes a *key* (renaming a person, changing a machine
    number) it calls ``rekey`` first so the record keeps its ID.

Edge IDs (EDGE00001...) are intentionally *not* stable: nothing refers to them.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

REGISTRY_FILE = "id_registry.json"

# entity type -> (JSON file, ID prefix, name field or None)
KINDS = {
    "PERSON": ("person.json", "PERSON"),
    "MACHINE": ("machine.json", "MACHINE"),
    "RAC": ("rac.json", "RAC"),
    "PDU": ("pdu.json", "PDU"),
    "SOCKET": ("socket.json", "SOCKET"),
    "UPS": ("ups.json", "UPS"),
    "MCB": ("mcb.json", "MCB"),
    "DB": ("db.json", "DB"),
    "POWER": ("power.json", "POWER"),
}
_NAME_FIELD = {"PDU": "pdu_name", "SOCKET": "socket_name", "UPS": "ups_name", "MCB": "mcb_name", "DB": "db_name"}
_NUM = re.compile(r"(\d+)$")


def _cf(v) -> str:
    return re.sub(r"\s+", " ", str(v or "").strip()).casefold()


def person_key(sheet, name, email) -> str:
    return f"{_cf(sheet)}|{_cf(name)}|{_cf(email)}"


def machine_key(sheet, number) -> str:
    return f"{_cf(sheet)}|{_cf(number)}"


def _number(eid: str) -> int:
    m = _NUM.search(eid or "")
    return int(m.group(1)) if m else 0


def kinds_for(outputs: dict) -> dict:
    """Static kinds plus custom entity types declared in the workbook's ``_Catalog`` sheet."""
    kinds = dict(KINDS)
    for etype, meta in (outputs.get("entity_types.json") or {}).items():
        kinds[etype] = (meta["file"], etype)
    return kinds


def natural_keys(outputs: dict) -> dict:
    """Return {entity_type: {old_id: natural_key}} for a freshly generated output set."""
    keys: dict[str, dict[str, str]] = {k: {} for k in kinds_for(outputs)}
    machine_of_id = {}
    for m in outputs.get("machine.json", []):
        k = machine_key(m.get("source_sheet"), m.get("machine_number"))
        keys["MACHINE"][m["id"]] = k
        machine_of_id[m["id"]] = k
    for p in outputs.get("person.json", []):
        keys["PERSON"][p["id"]] = person_key(p.get("source_sheet"), p.get("name"), p.get("email"))
    for r in outputs.get("rac.json", []):
        keys["RAC"][r["id"]] = _cf(r.get("rac_name") or r.get("source_sheet"))
    for kind, field in _NAME_FIELD.items():
        for rec in outputs.get(KINDS[kind][0], []):
            keys[kind][rec["id"]] = _cf(rec.get(field))
    for etype, meta in (outputs.get("entity_types.json") or {}).items():
        for rec in outputs.get(meta["file"], []):
            keys[etype][rec["id"]] = _cf(rec.get(meta["display"]))
    # power records: one per machine in practice -> key by (machine, ordinal) so editing the
    # watts value does not change the identity of the record.
    counter: dict[str, int] = {}
    for e in outputs.get("edges.json", []):
        if e.get("relation") == "POWERED_BY" and e["source"] in machine_of_id:
            mk = machine_of_id[e["source"]]
            counter[mk] = counter.get(mk, 0) + 1
            keys["POWER"][e["target"]] = f"{mk}#{counter[mk]}"
    for p in outputs.get("power.json", []):           # orphan power records (no edge) keep a positional key
        keys["POWER"].setdefault(p["id"], f"orphan#{p['id']}")
    return keys


class Registry:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.ids: dict[str, dict[str, str]] = {k: {} for k in KINDS}
        self.racs: dict[str, dict] = {}        # RAC id -> {sheet, status, created, archived}

    # ---- persistence -------------------------------------------------------------
    @classmethod
    def load(cls, data_dir) -> "Registry":
        reg = cls(Path(data_dir) / REGISTRY_FILE)
        if reg.path.exists():
            raw = json.loads(reg.path.read_text(encoding="utf-8"))
            for k, v in raw.get("ids", {}).items():
                reg.ids[k] = dict(v)
            for k in KINDS:
                reg.ids.setdefault(k, {})
            reg.racs = {k: dict(v) for k, v in raw.get("racs", {}).items()}
        else:
            reg.bootstrap(data_dir)
        return reg

    def bootstrap(self, data_dir):
        """Seed from the JSON currently on disk so existing IDs are preserved."""
        outputs = {}
        for fn in [v[0] for v in KINDS.values()] + ["edges.json"]:
            p = Path(data_dir) / fn
            outputs[fn] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        for kind, mapping in natural_keys(outputs).items():
            for old_id, key in mapping.items():
                self.ids[kind][key] = old_id

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"version": 2, "ids": self.ids, "racs": self.racs}, indent=1, ensure_ascii=False))
        os.replace(tmp, self.path)

    # ---- operations --------------------------------------------------------------
    def rekey(self, kind: str, old_key: str, new_key: str):
        """The app changed a record's natural key: keep its ID under the new key."""
        if old_key == new_key:
            return
        if old_key in self.ids[kind]:
            if new_key in self.ids[kind] and self.ids[kind][new_key] != self.ids[kind][old_key]:
                # the new key used to belong to another (now retired) record: free it
                self.ids[kind].pop(new_key)
            self.ids[kind][new_key] = self.ids[kind].pop(old_key)

    def rekey_machine(self, old_number_key: str, new_number_key: str):
        """A machine number changed: the machine and its power record(s) keep their IDs."""
        self.rekey("MACHINE", old_number_key, new_number_key)
        for key in [k for k in self.ids["POWER"] if k.startswith(old_number_key + "#")]:
            self.rekey("POWER", key, new_number_key + key[len(old_number_key):])

    def rename_sheet(self, old: str, new: str):
        """A worksheet (= RAC) was renamed: the RAC, its machines and its people keep their IDs."""
        o, n = _cf(old), _cf(new)
        if o == n:
            return
        self.rekey("RAC", o, n)
        for kind in ("MACHINE", "PERSON", "POWER"):
            for key in [k for k in self.ids[kind] if k.startswith(o + "|")]:
                self.rekey(kind, key, n + key[len(o):])
        for rec in self.racs.values():
            if _cf(rec.get("sheet")) == o:
                rec["sheet"] = new

    def move_machine(self, number: str, old_sheet: str, new_sheet: str):
        self.rekey_machine(machine_key(old_sheet, number), machine_key(new_sheet, number))

    def reconcile(self, outputs: dict, previous: dict | None):
        """Detect renames/moves made outside the application (e.g. in Excel) by comparing the
        natural keys of the previous generation with the new one.  Only keys that *disappeared in
        this very sync* can be adopted, so identifiers of long-deleted records are never revived."""
        if not previous:
            return []
        cur = natural_keys(outputs)
        cur_keys = {k: set(v.values()) for k, v in cur.items()}
        prev_keys = {k: set(v.values()) for k, v in previous.items()}
        actions = []
        # --- worksheet renames: a RAC key vanished and a new one appeared with (mostly) the same machines
        gone = sorted(k for k in prev_keys.get("RAC", set()) - cur_keys.get("RAC", set()) if k in self.ids["RAC"])
        new = sorted(k for k in cur_keys.get("RAC", set()) - prev_keys.get("RAC", set()) if k not in self.ids["RAC"])
        if gone and new:
            def numbers(keys, sheet):
                return {k.split("|", 1)[1] for k in keys if k.startswith(sheet + "|")}
            prev_m = set(previous.get("MACHINE", {}).values())
            cur_m = cur_keys.get("MACHINE", set())
            pairs = []
            for g in gone:
                for n in new:
                    a, b = numbers(prev_m, g), numbers(cur_m, n)
                    if a and b:
                        pairs.append((len(a & b) / max(len(a), len(b)), g, n))
            used_g, used_n = set(), set()
            for score, g, n in sorted(pairs, reverse=True):
                if score >= 0.5 and g not in used_g and n not in used_n:
                    # find the display names for the audit trail
                    self.rename_sheet(g, n)
                    used_g.add(g); used_n.add(n)
                    actions.append(dict(kind="sheet_renamed", old=g, new=n))
            # a lone empty sheet replaced by a lone new sheet is not guessed: it becomes new + archived
        # --- machines moved between sheets: same machine number, vanished here, appeared there
        cur = natural_keys(outputs)
        cur_set = set(cur["MACHINE"].values())
        gone_m = [k for k in prev_keys.get("MACHINE", set()) if k not in cur_set and k in self.ids["MACHINE"]]
        new_m = [k for k in cur_set if k not in self.ids["MACHINE"]]
        by_no_new: dict[str, list[str]] = {}
        for k in new_m:
            by_no_new.setdefault(k.split("|", 1)[1], []).append(k)
        by_no_gone: dict[str, list[str]] = {}
        for k in gone_m:
            by_no_gone.setdefault(k.split("|", 1)[1], []).append(k)
        for no, olds in by_no_gone.items():
            news = by_no_new.get(no, [])
            if len(olds) == 1 and len(news) == 1:
                self.rekey_machine(olds[0], news[0])
                actions.append(dict(kind="machine_moved", number=no, old=olds[0], new=news[0]))
        # --- people whose e-mail (or name) was edited: same sheet + same name (or same e-mail), one-to-one
        cur_p = set(cur["PERSON"].values())
        gone_p = [k for k in prev_keys.get("PERSON", set()) if k not in cur_p and k in self.ids["PERSON"]]
        new_p = [k for k in cur_p if k not in self.ids["PERSON"]]

        def parts(k):
            sheet, name, email = (k.split("|") + ["", ""])[:3]
            return sheet, name, email
        for part_idx in (1, 2):                                   # 1 = same name (e-mail changed), 2 = same e-mail (name changed)
            for g in list(gone_p):
                gs, gn, ge = parts(g)
                ident = (gs, parts(g)[part_idx])
                if not ident[1]:
                    continue
                olds = [x for x in gone_p if (parts(x)[0], parts(x)[part_idx]) == ident]
                news = [x for x in new_p if (parts(x)[0], parts(x)[part_idx]) == ident]
                if len(olds) == 1 and len(news) == 1:
                    self.rekey("PERSON", g, news[0])
                    gone_p.remove(g)
                    new_p.remove(news[0])
                    actions.append(dict(kind="person_updated", old=g, new=news[0]))
        return actions

    def update_racs(self, outputs: dict, now: str):
        """Maintain the worksheet <-> RAC table (never forgets an id; deleted sheets become 'archived')."""
        active = {}
        for rec in outputs.get("rac.json", []):
            active[rec["id"]] = rec.get("source_sheet") or rec.get("rac_name")
        for rid, sheet in active.items():
            cur = self.racs.setdefault(rid, dict(created=now))
            cur.update(sheet=sheet, status="active")
            cur.pop("archived", None)
        for rid, cur in self.racs.items():
            if rid not in active and cur.get("status") != "archived":
                cur["status"] = "archived"
                cur["archived"] = now

    def _next_number(self, kind):
        return max([_number(i) for i in self.ids[kind].values()] + [0]) + 1

    def apply(self, outputs: dict) -> dict:
        """Remap IDs in a freshly generated output set (in place) and return {old: new}."""
        keys = natural_keys(outputs)
        kinds = kinds_for(outputs)
        for kind in kinds:
            self.ids.setdefault(kind, {})
        remap: dict[str, str] = {}
        for kind, (fname, prefix) in kinds.items():
            used = set()
            for old_id, key in sorted(keys[kind].items(), key=lambda kv: _number(kv[0])):
                new_id = self.ids[kind].get(key)
                if new_id is None or new_id in used:
                    new_id = f"{prefix}{self._next_number(kind):04d}"
                    self.ids[kind][key] = new_id
                used.add(new_id)
                remap[old_id] = new_id
        # a single pass over every structure that holds IDs
        for kind, (fname, _) in kinds.items():
            for rec in outputs.get(fname, []):
                rec["id"] = remap.get(rec["id"], rec["id"])
            outputs[fname] = sorted(outputs.get(fname, []), key=lambda r: (_number(r["id"]), r["id"]))
        for e in outputs.get("edges.json", []):
            e["source"] = remap.get(e["source"], e["source"])
            e["target"] = remap.get(e["target"], e["target"])
        for row in outputs.get("source_rows.json", []):
            if row.get("machine_id"):
                row["machine_id"] = remap.get(row["machine_id"], row["machine_id"])
        return remap
