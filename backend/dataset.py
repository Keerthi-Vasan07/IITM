"""Immutable, indexed view of the infrastructure graph.

The JSON files are parsed ONCE per data version.  All adjacency / identifier
indexes are built at load time and shared by every query.  Source records are
never modified (they are kept exactly as loaded).
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from . import config
from .attribute_index import AttributeIndex
from .util import natural_key


class DatasetError(Exception):
    pass


class Dataset:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.records: dict[str, dict] = {}
        self.type_of: dict[str, str] = {}
        self.ids_by_type: dict[str, list[str]] = {t: [] for t in config.ENTITY_FILES}
        self.field_order: dict[str, list[str]] = {t: [] for t in config.ENTITY_FILES}
        self.shadowed: list[dict] = []        # records whose id was already taken
        self.missing_files: list[str] = []
        self.file_counts: dict[str, int] = {}
        self.edges: list[dict] = []
        self.bad_edges: list[dict] = []       # dangling / malformed edges (not traversable)
        self.dup_edges: list[dict] = []       # repeated (source,target,relation) edges
        self.relations: dict[tuple, int] = {}  # (src_type, relation, tgt_type) -> distinct edge count
        self.out_adj: dict[tuple, dict[str, list[str]]] = {}
        self.in_adj: dict[tuple, dict[str, list[str]]] = {}
        self._cache: dict[tuple, object] = {}
        self._load()
        self.attr_index = AttributeIndex(self.records, self.type_of)
        from . import computed  # local import avoids cycle
        self._computed = computed.build_registry(self)

    # ------------------------------------------------------------------ load
    def _read(self, name):
        p = self.data_dir / name
        if not p.exists():
            return None, b""
        raw = p.read_bytes()
        try:
            return json.loads(raw.decode("utf-8")), raw
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise DatasetError(f"{name} is not valid JSON: {exc}") from exc

    def _register_dynamic(self, h):
        """Custom entity types (workbook ``_Catalog``) and discovered attributes -> shared metadata."""
        types, attrs = {}, {}
        for name, target in (("entity_types.json", "types"), ("attributes.json", "attrs")):
            data, raw = self._read(name)
            if data is not None:
                h.update(name.encode()); h.update(raw)
                if target == "types" and isinstance(data, dict):
                    types = data
                elif isinstance(data, dict):
                    attrs = data
        config.sync_custom_entities(types)
        config.sync_dynamic_fields(attrs)
        self.attributes = attrs
        for t in types:
            self.ids_by_type.setdefault(t, [])
            self.field_order.setdefault(t, [])
        for t in list(self.ids_by_type):
            if t not in config.ENTITY_FILES:
                self.ids_by_type.pop(t, None)
                self.field_order.pop(t, None)

    def _load(self):
        h = hashlib.sha1()
        self.attributes = {}
        self._register_dynamic(h)
        for etype, meta in config.ENTITY_FILES.items():
            data, raw = self._read(meta["file"])
            h.update(meta["file"].encode()); h.update(raw)
            if data is None:
                self.missing_files.append(meta["file"])
                self.file_counts[meta["file"]] = 0
                continue
            if not isinstance(data, list):
                raise DatasetError(f"{meta['file']} must contain a JSON array")
            self.file_counts[meta["file"]] = len(data)
            seen_fields = self.field_order[etype]
            for idx, rec in enumerate(data):
                if not isinstance(rec, dict) or "id" not in rec:
                    raise DatasetError(f"{meta['file']}[{idx}] must be an object with an 'id'")
                for k in rec:
                    if k not in seen_fields:
                        seen_fields.append(k)
                eid = str(rec["id"])
                if eid in self.records:
                    self.shadowed.append(dict(id=eid, type=etype, index=idx, record=rec,
                                              first_type=self.type_of[eid]))
                    continue
                self.records[eid] = rec
                self.type_of[eid] = etype
                self.ids_by_type[etype].append(eid)
            self.ids_by_type[etype].sort(key=natural_key)

        edges, raw = self._read(config.EDGE_FILE)
        h.update(raw)
        self.edges = edges or []
        if edges is None:
            self.missing_files.append(config.EDGE_FILE)
        seen = {}
        out = defaultdict(lambda: defaultdict(list))
        inn = defaultdict(lambda: defaultdict(list))
        rel_count = defaultdict(int)
        for i, e in enumerate(self.edges):
            if not isinstance(e, dict) or not all(k in e for k in ("source", "target", "relation")):
                self.bad_edges.append(dict(index=i, edge=e, reason="malformed edge (needs source, target, relation)"))
                continue
            s, t, r = str(e["source"]), str(e["target"]), str(e["relation"])
            problems = []
            if s not in self.records:
                problems.append(f"source '{s}' does not exist")
            if t not in self.records:
                problems.append(f"target '{t}' does not exist")
            if problems:
                self.bad_edges.append(dict(index=i, edge=e, reason="; ".join(problems)))
                continue
            triple = (self.type_of[s], r, self.type_of[t])
            key = (s, t, r)
            if key in seen:
                self.dup_edges.append(dict(source=s, target=t, relation=r,
                                           edge_ids=[seen[key], e.get("id")]))
                continue                       # duplicate edges never double count
            seen[key] = e.get("id")
            out[triple][s].append(t)
            inn[triple][t].append(s)
            rel_count[triple] += 1
        for triple in out:
            for lst in out[triple].values():
                lst.sort(key=natural_key)
            for lst in inn[triple].values():
                lst.sort(key=natural_key)
        self.out_adj = {k: dict(v) for k, v in out.items()}
        self.in_adj = {k: dict(v) for k, v in inn.items()}
        self.relations = dict(sorted(rel_count.items()))
        self.version = h.hexdigest()[:16]

    # -------------------------------------------------------------- lookups
    def has(self, eid: str) -> bool:
        return eid in self.records

    def type(self, eid: str) -> str:
        return self.type_of[eid]

    def display(self, eid: str) -> str:
        etype = self.type_of.get(eid)
        if etype is None:
            return str(eid)
        field = config.ENTITY_FILES[etype]["display"]
        v = self.records[eid].get(field)
        return str(v) if v not in (None, "") else eid

    def ref(self, eid: str) -> dict:
        return {"id": eid, "type": self.type_of[eid], "display": self.display(eid)}

    def all_fields(self, etype: str) -> list[str]:
        """Stored fields followed by computed fields."""
        return list(self.field_order[etype]) + list(self._computed.get(etype, {}))

    def computed_fields(self, etype: str) -> dict:
        return self._computed.get(etype, {})

    def value(self, eid: str, field: str):
        """Raw stored value or computed value (computed values are memoised)."""
        etype = self.type_of[eid]
        comp = self._computed.get(etype, {}).get(field)
        if comp is not None:
            key = (eid, field)
            if key not in self._cache:
                self._cache[key] = comp.fn(self, eid)
            return self._cache[key]
        if field == "display_name":
            return self.display(eid)
        return self.records[eid].get(field)

    # ---------------------------------------------------------- relationships
    def triples_for(self, cur_type: str, relation=None, direction="forward", to=None):
        """All catalogue relationships usable from ``cur_type`` in a direction."""
        found = []
        for (s, r, t) in self.relations:
            if direction == "forward" and s == cur_type and (to is None or t == to) \
                    and (relation is None or r == relation):
                found.append((s, r, t))
            elif direction == "reverse" and t == cur_type and (to is None or s == to) \
                    and (relation is None or r == relation):
                found.append((s, r, t))
        return found

    def neighbors(self, eid: str, triple: tuple, direction: str) -> list[str]:
        table = self.out_adj if direction == "forward" else self.in_adj
        return table.get(triple, {}).get(eid, [])

    def walk(self, eid: str, path: list[tuple]) -> list[str]:
        """Distinct entities reached by a path of (relation, direction, to) steps."""
        frontier = [eid]
        for relation, direction, to in path:
            nxt, seen = [], set()
            for cur in frontier:
                for triple in self.triples_for(self.type_of[cur], relation, direction, to):
                    for n in self.neighbors(cur, triple, direction):
                        if n not in seen:
                            seen.add(n); nxt.append(n)
            frontier = nxt
        return sorted(frontier, key=natural_key)

    def degree(self, eid: str) -> dict:
        out_n = sum(len(self.out_adj[t].get(eid, [])) for t in self.out_adj)
        in_n = sum(len(self.in_adj[t].get(eid, [])) for t in self.in_adj)
        return {"out": out_n, "in": in_n}
