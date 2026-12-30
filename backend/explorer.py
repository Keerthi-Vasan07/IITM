"""Relationship explorer helpers: entity detail, neighbours, trees, connectivity paths, search.

All results come from the same indexed graph the query engine uses.
"""
from __future__ import annotations

from . import config
from .resolve import resolve
from .schema import build_schema, field_info
from .util import is_missing, natural_key

_CHAIN_RELATIONS = {r for _, r, _ in config.ELECTRICAL_CHAIN}
_REL_LABELS = {(s, r, t): (fl, rl) for s, r, t, fl, rl in config.EXPECTED_RELATIONS}


def _record(ds, eid, access):
    return dict(ds.records[eid])


def entity_detail(ds, eid, access):
    if not ds.has(eid):
        return None
    etype = ds.type(eid)
    computed = {}
    for name, c in ds.computed_fields(etype).items():
        computed[name] = dict(label=c.label, unit=c.unit, value=ds.value(eid, name))
    return dict(ref=ds.ref(eid), record=_record(ds, eid, access), computed=computed,
                fields={f["name"]: dict(label=f["label"], unit=f["unit"], type=f["type"], sensitive=f["sensitive"])
                        for f in build_schema(ds)["entities"][etype]["fields"] if not f["computed"]},
                relations=neighbors(ds, eid), degree=ds.degree(eid))


def neighbors(ds, eid, direction="both"):
    """Relationships grouped by (relation, direction, other type)."""
    groups = []
    for d in (("forward", "reverse") if direction == "both" else (direction,)):
        for triple in ds.triples_for(ds.type(eid), None, d):
            ids = ds.neighbors(eid, triple, d)
            other = triple[2] if d == "forward" else triple[0]
            fl, rl = _REL_LABELS.get(triple, (triple[1].lower(), "reverse " + triple[1].lower()))
            groups.append(dict(relation=triple[1], direction=d, other_type=other,
                               label=fl if d == "forward" else rl,
                               count=len(ids), items=[ds.ref(i) for i in ids]))
    return groups


def tree(ds, eid, direction="forward", depth=3, relations=None):
    """Nested tree with cycle protection. ``relations`` optionally restricts relation names."""
    def build(cur, d, path):
        node = dict(ref=ds.ref(cur), children=[])
        if d == 0:
            node["truncated"] = bool(_next(cur))
            return node
        for rel, direc, other, nid in _next(cur):
            if nid in path:
                continue
            child = build(nid, d - 1, path | {nid})
            child.update(relation=rel, direction=direc)
            node["children"].append(child)
        return node

    def _next(cur):
        out = []
        for dd in (("forward", "reverse") if direction == "both" else (direction,)):
            for triple in ds.triples_for(ds.type(cur), None, dd):
                if relations and triple[1] not in relations:
                    continue
                for n in ds.neighbors(cur, triple, dd):
                    out.append((triple[1], dd, triple[2] if dd == "forward" else triple[0], n))
        return sorted(out, key=lambda x: (x[0], x[1], natural_key(x[3])))
    return build(eid, max(0, min(depth, 8)), {eid})


def connectivity_paths(ds, eid, direction="upstream", cap=500):
    """Electrical chains through CONNECTED_TO_* edges.

    upstream   : consumer -> supplier (machine -> PDU -> socket -> UPS -> MCB -> DB)
    downstream : supplier -> consumer (DB -> MCB -> UPS -> socket -> PDU -> machine)
    Returns every maximal path (no cycles).
    """
    d = "forward" if direction == "upstream" else "reverse"
    paths = []

    def step(cur):
        out = []
        for triple in ds.triples_for(ds.type(cur), None, d):
            if triple[1] in _CHAIN_RELATIONS:
                out.extend(ds.neighbors(cur, triple, d))
        return sorted(set(out), key=natural_key)

    def dfs(cur, path):
        if len(paths) >= cap:
            return
        nxt = [n for n in step(cur) if n not in path]
        if not nxt:
            paths.append(path)
            return
        for n in nxt:
            dfs(n, path + [n])
    dfs(eid, [eid])
    paths = [p for p in paths if len(p) > 1] or ([[eid]] if not paths or paths == [[eid]] else paths)
    return dict(origin=ds.ref(eid), direction=direction, truncated=len(paths) >= cap,
                paths=[[ds.ref(i) for i in p] for p in paths],
                complete_chain=[p[-1] for p in paths if ds.type(p[-1]) == "DB"] != [] if paths else False)


def search(ds, q, access, limit=40):
    r = resolve(ds, q, access)
    if r["status"] == "none" and hasattr(ds, "attr_index") and ds.attr_index is not None:
        tier, raw_hits = ds.attr_index.lookup(q)
        if tier and raw_hits:
            ids = sorted(raw_hits, key=natural_key)
            r = dict(
                query=(q or "").strip(),
                status="unique" if len(ids) == 1 else "ambiguous",
                match_type=tier,
                matches=[dict(ds.ref(i), matched_fields=sorted(raw_hits[i]), match_type=tier) for i in ids],
            )
    return dict(query=q, status=r["status"], match_type=r["match_type"],
                total=len(r["matches"]), matches=r["matches"][:limit])
