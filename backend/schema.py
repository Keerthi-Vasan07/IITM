"""Dynamic schema discovery.

Field lists, field types, value coverage and the relationship catalogue are
derived from the loaded dataset.  config.py only contributes labels/units/
privacy flags.  The frontend builds every dropdown from this output.
"""
from __future__ import annotations

from collections import Counter

from . import config
from .util import is_missing, natural_key, to_number

OPERATORS_BY_TYPE = {
    "string": ["eq", "ne", "contains", "starts_with", "ends_with", "gt", "gte", "lt", "lte",
               "between", "in", "not_in", "is_null", "is_not_null"],
    "number": ["eq", "ne", "gt", "gte", "lt", "lte", "between", "in", "not_in",
               "is_null", "is_not_null"],
    "boolean": ["eq", "ne", "is_null", "is_not_null"],
    "list": ["contains", "in", "is_null", "is_not_null"],
}
OPERATOR_LABELS = {
    "eq": "equals", "ne": "does not equal", "contains": "contains", "starts_with": "starts with",
    "ends_with": "ends with", "gt": "greater than", "gte": "greater than or equal",
    "lt": "less than", "lte": "less than or equal", "between": "between (inclusive)",
    "in": "is one of", "not_in": "is not one of", "is_null": "is empty / missing",
    "is_not_null": "is present",
}
AGG_LABELS = {
    "count": "Count", "count_distinct": "Distinct count", "sum": "Sum", "avg": "Average",
    "min": "Minimum", "max": "Maximum", "collect": "List distinct values",
}


def _infer_type(values):
    vals = [v for v in values if not is_missing(v)]
    if not vals:
        return "string"
    if all(isinstance(v, bool) for v in vals):
        return "boolean"
    if all(isinstance(v, list) for v in vals):
        return "list"
    if all(to_number(v) is not None for v in vals):
        return "number"
    return "string"


def default_label(name: str) -> str:
    return name.replace("_", " ").strip().capitalize()


def build_schema(ds) -> dict:
    cached = ds._cache.get("__schema__")
    if cached:
        return cached
    entities = {}
    identifiers_cfg = {t: m["identifiers"] for t, m in config.ENTITY_FILES.items()}
    for etype, meta in config.ENTITY_FILES.items():
        ids = ds.ids_by_type[etype]
        fields = []
        for fname in ds.field_order[etype]:
            fm = config.FIELD_META.get(fname, {})
            values = [ds.records[i].get(fname) for i in ids]
            ftype = fm.get("type") or _infer_type(values)
            filled = [v for v in values if not is_missing(v)]
            invalid_numeric = 0
            if ftype == "number":
                invalid_numeric = sum(1 for v in filled if to_number(v) is None)
            distinct = None
            if ftype != "list":
                distinct = len({str(v).strip() for v in filled})
            fields.append(dict(
                name=fname, label=fm.get("label") or default_label(fname), type=ftype,
                unit=fm.get("unit"), sensitive=bool(fm.get("sensitive")), computed=False,
                identifier=fname in identifiers_cfg[etype] or fname == "id",
                description=fm.get("note", ""),
                filled=len(filled), missing=len(values) - len(filled),
                recorded=len(filled) > 0, distinct=distinct, invalid_numeric=invalid_numeric,
            ))
        for cname, c in ds.computed_fields(etype).items():
            fields.append(dict(
                name=cname, label=c.label, type=c.type, unit=c.unit, sensitive=False,
                computed=True, identifier=False, description=c.description,
                filled=None, missing=None, recorded=True, distinct=None, invalid_numeric=0,
            ))
        entities[etype] = dict(
            type=etype, label=meta["label"], plural=meta["plural"], count=len(ids),
            display_field=meta["display"], source_file=meta["file"],
            identifier_fields=[f for f in meta["identifiers"] if f in ds.field_order[etype]],
            fields=fields,
        )
    expected = {(s, r, t): (fl, rl) for s, r, t, fl, rl in config.EXPECTED_RELATIONS}
    rels = []
    all_triples = set(expected) | set(ds.relations)
    for triple in sorted(all_triples):
        s, r, t = triple
        fl, rl = expected.get(triple, (r.lower().replace("_", " "), "reverse of " + r.lower().replace("_", " ")))
        rels.append(dict(key=f"{s}.{r}.{t}", relation=r, source=s, target=t,
                         edge_count=ds.relations.get(triple, 0), expected=triple in expected,
                         forward_label=fl, reverse_label=rl))
    schema = dict(
        data_version=ds.version,
        entities=entities,
        relationships=rels,
        operators=OPERATORS_BY_TYPE,
        operator_labels=OPERATOR_LABELS,
        aggregations=[dict(name=a, label=AGG_LABELS[a]) for a in config.AGG_FUNCTIONS],
        unrecorded=config.KNOWN_UNRECORDED,
        limits=config.LIMITS,
    )
    ds._cache["__schema__"] = schema
    return schema


def field_info(ds, etype: str, name: str):
    schema = build_schema(ds)
    ent = schema["entities"].get(etype)
    if not ent:
        return None
    idx = ds._cache.setdefault("__field_idx__", {})
    if etype not in idx:
        idx[etype] = {f["name"]: f for f in ent["fields"]}
    return idx[etype].get(name)


def field_values(ds, etype: str, name: str, limit: int = 200) -> dict:
    """Distinct values with counts for a (non-list) field - used for dynamic dropdowns."""
    info = field_info(ds, etype, name)
    if info is None:
        return None
    if info["type"] == "list":
        counts = Counter()
        for i in ds.ids_by_type[etype]:
            for v in ds.records[i].get(name) or []:
                counts[str(v)] += 1
    else:
        counts = Counter()
        for i in ds.ids_by_type[etype]:
            v = ds.value(i, name)
            if is_missing(v):
                continue
            counts[v if isinstance(v, (bool, int, float)) else str(v).strip()] += 1
    items = sorted(counts.items(), key=lambda kv: (-kv[1], natural_key(str(kv[0]))))
    return dict(entity=etype, field=name, total_distinct=len(items),
                values=[dict(value=v, count=c) for v, c in items[:limit]])


def type_paths(ds, src: str, dst: str, max_depth: int = 6) -> list[list[dict]]:
    """All SHORTEST type-level relationship paths src -> dst (for the UI path helper)."""
    from collections import deque
    best, found = None, []
    q = deque([(src, [])])
    while q:
        cur, path = q.popleft()
        if best is not None and len(path) > best:
            break
        if cur == dst and path:
            best = len(path); found.append(path); continue
        if len(path) >= max_depth:
            continue
        for direction in ("forward", "reverse"):
            for (s, r, t) in ds.triples_for(cur, None, direction):
                nxt = t if direction == "forward" else s
                if any(p["to"] == nxt and p["relation"] == r and p["direction"] == direction for p in path):
                    continue
                if len(path) and path[-1]["relation"] == r and path[-1]["to"] == cur and \
                        path[-1]["direction"] != direction:
                    continue  # do not walk straight back along the same edge type
                q.append((nxt, path + [dict(relation=r, direction=direction, to=nxt)]))
    return found
